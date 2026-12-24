"""memory-freshness-gate 对抗测试：新鲜放行；超字节上限、对账过期/
未来/非法/重复字段、mtime 陈旧、无今日日记拦截；缺配置 fail-closed；
MF_TEST 非精确 "1" 时 MF_NOW 注入不生效；--self-test 不豁免正式检查。
全部临时合成文件，时间经 MF_TEST=1 + MF_NOW 注入固定。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = timezone(timedelta(hours=8))
AT = datetime(2026, 12, 24, 22, 30, tzinfo=TZ)


class T(unittest.TestCase):
    def setup_files(self, d, reconciled="2026-12-24", mem_bytes=100,
                    diary=True, live_age_h=0):
        mem = os.path.join(d, "MEMORY.md")
        with open(mem, "wb") as f:
            f.write(b"x" * mem_bytes)
        pen = os.path.join(d, "pending.md")
        with open(pen, "w", encoding="utf-8") as f:
            f.write(f"last_reconciled: {reconciled}\n"
                     if "\n" not in reconciled else reconciled)
        liv = os.path.join(d, "live.md")
        with open(liv, "w", encoding="utf-8") as f:
            f.write("live\n")
        if diary:
            with open(os.path.join(d, "2026-12-24.md"), "w") as f:
                f.write("diary\n")
        os.utime(mem, (AT.timestamp(), AT.timestamp()))
        old = AT.timestamp() - live_age_h * 3600
        os.utime(liv, (old, old))
        cfg = os.path.join(d, "config.json")
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump({
                "memory_file": mem, "memory_byte_cap": 12288,
                "pending_decisions_file": pen, "live_state_file": liv,
                "diary_dir": d, "memory_reconcile_max_age_days": 1,
                "memory_mtime_max_age_hours": 36,
                "timezone": "Asia/Shanghai",
            }, f)
        return cfg

    def run_gate(self, cfg, *args, **env_extra):
        env = dict(os.environ, GATES_CONFIG=cfg,
                   MF_TEST="1", MF_NOW=AT.isoformat())
        env.update(env_extra)
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "gate.py"), *args],
            capture_output=True, text=True, env=env)

    def test_fresh_passes(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(self.setup_files(d))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("violations=0", r.stdout)

    def test_violations_block(self):
        cases = [
            ({"mem_bytes": 12289}, "超上限"),
            ({"reconciled": "2026-12-20"}, "距今"),
            ({"reconciled": "2026-12-25"}, "未来日期"),
            ({"reconciled": "2026-13-40"}, "日期非法"),
            ({"reconciled": "last_reconciled: 2026-12-24\n"
                             "last_reconciled: 2026-12-24\n"}, "恰一行"),
            ({"reconciled": "last_reconciled: 2026-12-24\n"
                             "last_reconciled: nonsense\n"}, "恰一行"),
            ({"reconciled": "last_reconciled:\n2026-12-24\n"}, "恰一行"),
            ({"live_age_h": 40}, "未更新"),
            ({"diary": False}, "今日日记"),
        ]
        for kw, needle in cases:
            with tempfile.TemporaryDirectory() as d:
                r = self.run_gate(self.setup_files(d, **kw))
                self.assertEqual(r.returncode, 1, (kw, r.stdout, r.stderr))
                self.assertIn(needle, r.stdout)

    def test_missing_config_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(os.path.join(d, "no-config.json"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("拦截", r.stderr)

    def test_mf_test_exact_match(self):
        # MF_TEST=0 时 MF_NOW 注入不生效：文件按真实今日+10 天布置，
        # 注入若被采纳会全过；按真实时钟跑则 last_reconciled 是
        # 未来日期必拦。相对真实日期构造，不写死日期防时间炸弹。
        future = datetime.now(TZ) + timedelta(days=10)
        with tempfile.TemporaryDirectory() as d:
            cfg = self.setup_files(
                d, reconciled=future.strftime("%Y-%m-%d"), diary=False)
            with open(os.path.join(
                    d, future.strftime("%Y-%m-%d") + ".md"), "w") as f:
                f.write("diary\n")
            for name in ("MEMORY.md", "live.md"):
                p = os.path.join(d, name)
                os.utime(p, (future.timestamp(), future.timestamp()))
            r = self.run_gate(cfg, MF_TEST="0",
                              MF_NOW=future.isoformat())
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("未来日期", r.stdout)
            # 对照：MF_TEST=1 精确匹配时注入生效，同一套文件全过
            r = self.run_gate(cfg, MF_NOW=future.isoformat())
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_bad_config_types_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = self.setup_files(d)
            data = json.load(open(cfg))
            data["memory_byte_cap"] = float("nan")
            json.dump(data, open(cfg, "w"))
            r = self.run_gate(cfg)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("拦截", r.stderr)

    def test_self_test_skip_only_repo_example(self):
        # 任意目录下同名 config.example.json 不许触发跳过正式检查
        with tempfile.TemporaryDirectory() as d:
            cfg = self.setup_files(d, diary=False)
            fake = os.path.join(d, "config.example.json")
            os.rename(cfg, fake)
            r = self.run_gate(fake, "--self-test")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def test_self_test_not_exempt(self):
        # 配置指向真实（合成）config.json 且正式检查有违规时，
        # --self-test 合成用例过也不能 exit 0。
        with tempfile.TemporaryDirectory() as d:
            cfg = self.setup_files(d, diary=False)
            r = self.run_gate(cfg, "--self-test")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("self-test OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
