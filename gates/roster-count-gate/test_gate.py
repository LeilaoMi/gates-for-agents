"""roster-count-gate 对抗测试（变异存活点）：临时文件写对计数放行、
写错计数拦截；config 名册分解对不上拦截；缺配置 fail-closed。
全部临时合成文件，不扫个人常驻文件。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GOOD_ROSTER = "核心圈 2 名成员\n黑板圈 1 名成员\n正式成员共 3 名\n"
PENDING = ("pending_total: 2\n- [ ] 到期项甲\n"
           "## 长期搁置\n- [ ] 搁置项乙\n## 已关闭\n- 已关闭项\n")


class T(unittest.TestCase):
    def run_gate(self, d, roster_text=GOOD_ROSTER, roster_cfg=None,
                 config="__write__", cap=12288, pending_text=PENDING):
        roster_file = os.path.join(d, "roster.md")
        with open(roster_file, "w", encoding="utf-8") as f:
            f.write(roster_text)
        memory_file = os.path.join(d, "memory.md")
        with open(memory_file, "w", encoding="utf-8") as f:
            f.write("small memory\n")
        pending_file = os.path.join(d, "pending.md")
        with open(pending_file, "w", encoding="utf-8") as f:
            f.write(pending_text)
        if config == "__write__":
            config = os.path.join(d, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                json.dump({
                    "roster": roster_cfg or {"core": 2, "blackboard": 1,
                                             "total": 3},
                    "memory_byte_cap": cap,
                    "memory_file": memory_file,
                    "memory_files": [roster_file],
                    "pending_decisions_file": pending_file,
                }, f)
        env = dict(os.environ, GATES_CONFIG=config)
        return subprocess.run([sys.executable, os.path.join(HERE, "gate.py")],
                              capture_output=True, text=True, env=env)

    def test_counts_match_passes(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("problems=0", r.stdout)
            self.assertIn("members_expected=3", r.stdout)

    def test_wrong_count_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            # 总数写错：99 ≠ 3 拦截
            r = self.run_gate(d, "核心圈 2 名成员\n黑板圈 1 名成员\n"
                                 "正式成员共 99 名\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("成员数 99 ≠ 3", r.stdout)
            # 核心圈写错：5 ≠ 2 拦截
            r = self.run_gate(d, "核心圈 5 名成员\n黑板圈 1 名成员\n"
                                 "正式成员共 3 名\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("成员数 5 ≠ 2", r.stdout)

    def test_config_decomposition_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            # config 里 core+blackboard ≠ total 拦截
            r = self.run_gate(d, roster_cfg={"core": 2, "blackboard": 2,
                                             "total": 3})
            self.assertEqual(r.returncode, 1)
            self.assertIn("roster 配置对不上", r.stdout)
            # 缺配置 fail-closed，不按空期望放行
            r = self.run_gate(d, config=os.path.join(d, "no-config.json"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("拦截", r.stderr)



    def test_nonfinite_cap_blocks_as_config_error(self):
        with tempfile.TemporaryDirectory() as d:
            for cap in (float("nan"), float("inf"), True, "12288", 0):
                r = self.run_gate(d, cap=cap)
                self.assertEqual(r.returncode, 2, repr(cap))
                self.assertIn("memory_byte_cap", r.stderr)

    def test_historical_scope_does_not_hide_current(self):
        with tempfile.TemporaryDirectory() as d:
            # 合法历史行不误报：旧口径与现行同行、旧名单软分隔继承、
            # 行首日期旧记录、同行核心圈+黑板圈各自对账
            for text in (
                    "旧口径 9 名成员；现行核心圈 2 名成员\n"
                    "黑板圈 1 名成员\n正式成员共 3 名\n",
                    "旧口径核心圈 9 名，黑板圈 8 名\n" + GOOD_ROSTER,
                    "2026-12-20 核心圈 9 名成员\n" + GOOD_ROSTER,
                    "核心圈 2 名成员与黑板圈 1 名成员，合计 3 名成员\n",
                    "核心圈共 2 名成员，黑板圈共 1 名成员\n",
                    "核心圈与黑板圈共 3 名成员\n"):
                r = self.run_gate(d, text)
                self.assertEqual(r.returncode, 0, text + r.stdout)
            # 历史标记不罩整行：现行错数、强分隔后错数照拦
            for text in (
                    "旧口径 2 名成员；现行核心圈 9 名成员\n",
                    "旧口径 2 名成员；核心圈 9 名成员\n",
                    "旧口径 2 名成员，现行核心圈 9 名成员\n"):
                r = self.run_gate(d, text)
                self.assertEqual(r.returncode, 1, text)
                self.assertIn("成员数 9 ≠ 2", r.stdout)
            # 含调度无静默豁免（SPEC 未写）
            r = self.run_gate(d, "核心圈 4 名成员（含调度）\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("成员数 4 ≠ 2", r.stdout)

    def test_pending_total_required_and_fifo(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(
                d, pending_text="- [ ] 甲\n## 长期搁置\n- [ ] 乙\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("缺 pending_total", r.stdout)
            # 被扫文件是 FIFO 不得挂死
            fifo = os.path.join(d, "fifo")
            os.mkfifo(fifo)
            memory_file = os.path.join(d, "memory.md")
            pending_file = os.path.join(d, "pending.md")
            config = os.path.join(d, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                json.dump({"roster": {"core": 2, "blackboard": 1,
                                      "total": 3},
                           "memory_byte_cap": 12288,
                           "memory_file": memory_file,
                           "memory_files": [fifo],
                           "pending_decisions_file": pending_file}, f)
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "gate.py")],
                capture_output=True, text=True, timeout=10,
                env=dict(os.environ, GATES_CONFIG=config))
            self.assertEqual(r.returncode, 1)
            self.assertIn("不是普通文件", r.stdout)

if __name__ == "__main__":
    unittest.main()
