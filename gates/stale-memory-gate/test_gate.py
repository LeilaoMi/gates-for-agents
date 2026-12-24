"""stale-memory-gate 对抗测试（变异存活点）：已关闭关键词仍写成待定
拦截，写明结案/无待定词放行，注册表已关闭节关键词同样拦截，
缺配置 fail-closed。全部临时合成文件。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class T(unittest.TestCase):
    def run_gate(self, d, memory_text, config="__write__",
                 pending_text="## 已关闭\n- ClosedThingXYZ：已处理完毕\n"):
        memory_file = os.path.join(d, "memory.md")
        with open(memory_file, "w", encoding="utf-8") as f:
            f.write(memory_text)
        pending_file = os.path.join(d, "pending.md")
        with open(pending_file, "w", encoding="utf-8") as f:
            f.write(pending_text)
        if config == "__write__":
            config = os.path.join(d, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                json.dump({
                    "stale_aliases": ["ExampleClosedItem"],
                    "stale_memory_files": [memory_file],
                    "pending_decisions_file": pending_file,
                }, f)
        env = dict(os.environ, GATES_CONFIG=config)
        return subprocess.run([sys.executable, os.path.join(HERE, "gate.py")],
                              capture_output=True, text=True, env=env)

    def test_keyword_hit_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            # 别名关键词 + 待定词同行：拦截
            r = self.run_gate(d, "ExampleClosedItem 仍待定，等确认\n")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("problems=1", r.stdout)
            self.assertIn("ExampleClosedItem", r.stdout)
            # 注册表已关闭节提取的关键词 + 待定词：同样拦截
            r = self.run_gate(d, "ClosedThingXYZ 尚未决定\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("ClosedThingXYZ", r.stdout)

    def test_closed_or_clean_passes(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(d, "ExampleClosedItem 已结案，不再跟进\n")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("problems=0", r.stdout)
            r = self.run_gate(d, "ExampleClosedItem 现行说明，无待办\n")
            self.assertEqual(r.returncode, 0)
            self.assertIn("problems=0", r.stdout)
            # 缺配置 fail-closed
            r = self.run_gate(d, "ExampleClosedItem 仍待定\n",
                              config=os.path.join(d, "no-config.json"))
            self.assertEqual(r.returncode, 2)
            self.assertIn("拦截", r.stderr)

    def test_dated_closed_line_and_next_section_truncation(self):
        # 注册表真实格式带日期前缀：关键词须剥日期后命中（曾因
        # line[2:] 后正则仍要求行首 "- " 永不命中，fail-open）
        pending = ("## 已关闭\n"
                   "- 2020-01-01 ClosedItem：已拍板\n"
                   "- 2026-12-24 示例事项丙：已拍板并执行\n"
                   "\n## 维护规矩\n"
                   "- GarbageKeyXYZ：下一节的说明行，不是已关闭事项\n")
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(d, "ClosedItem 仍待定\n",
                              pending_text=pending)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("「ClosedItem」", r.stdout)
            self.assertNotIn("2020-01-01 ClosedItem", r.stdout)
            # 中文事项名同样剥日期命中
            r = self.run_gate(d, "示例事项丙 仍待定\n",
                              pending_text=pending)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            # 下一节的 "- " 行不许被吞成垃圾关键词误报
            r = self.run_gate(d, "GarbageKeyXYZ 仍待定\n",
                              pending_text=pending)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("problems=0", r.stdout)
            self.assertIn("keywords=3", r.stdout)  # 别名+两条已关闭，无垃圾词
            # 两者同现只报已关闭节那条，不报下一节垃圾词
            r = self.run_gate(
                d, "ClosedItem 仍待定\nGarbageKeyXYZ 仍待定\n",
                pending_text=pending)
            self.assertEqual(r.returncode, 1)
            self.assertIn("problems=1", r.stdout)
            self.assertIn("ClosedItem", r.stdout)
            self.assertNotIn("GarbageKeyXYZ", r.stdout)

    def test_closed_exemption_per_sentence_and_every_occurrence(self):
        with tempfile.TemporaryDirectory() as d:
            # 关闭词在同行另一句：不豁免本句的待定（按句不按整行）
            for text in ("ExampleClosedItem 仍待定。另一事项已结案\n",
                         "ExampleClosedItem 仍待定；另一事项已关闭\n",
                         "另一事项已结案。ExampleClosedItem 仍待定\n"):
                r = self.run_gate(d, text)
                self.assertEqual(r.returncode, 1, text + r.stdout)
                self.assertIn("ExampleClosedItem", r.stdout)
            # 关键词每处出现都查：首处无待定/已结案，后处待定照拦
            for text in (
                    "ExampleClosedItem 现状说明。"
                    "ExampleClosedItem 仍待定\n",
                    "ExampleClosedItem 已结案。"
                    "ExampleClosedItem 仍待定\n"):
                r = self.run_gate(d, text)
                self.assertEqual(r.returncode, 1, text + r.stdout)
            # 同一句带关闭词仍豁免；无待定词的正常行文不误报
            for text in ("ExampleClosedItem 已结案，旧文曾写待定\n",
                         "另一事项已结案。ExampleClosedItem 现行说明\n",
                         "ExampleClosedItem 现状说明。"
                         "ExampleClosedItem 已结案\n"):
                r = self.run_gate(d, text)
                self.assertEqual(r.returncode, 0, text + r.stdout)
                self.assertIn("problems=0", r.stdout)

    def run_cfg(self, d, cfg, env_extra=None):
        config = os.path.join(d, "config.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        env = dict(os.environ, GATES_CONFIG=config, **(env_extra or {}))
        return subprocess.run([sys.executable, os.path.join(HERE, "gate.py")],
                              capture_output=True, text=True, env=env,
                              timeout=10)

    def test_config_type_confusion_and_missing_registry(self):
        with tempfile.TemporaryDirectory() as d:
            mem = os.path.join(d, "memory.md")
            with open(mem, "w", encoding="utf-8") as f:
                f.write("ClosedItem 仍待定\n")
            reg = os.path.join(d, "pending.md")
            with open(reg, "w", encoding="utf-8") as f:
                f.write("## 已关闭\n- ClosedItem：已处理\n")
            base = {"stale_aliases": ["ClosedItem"],
                    "stale_memory_files": [mem],
                    "pending_decisions_file": reg}
            # 别名写成字符串：不许按字符迭代静默放行
            r = self.run_cfg(d, dict(base, stale_aliases="ClosedItem"))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            # 文件表写成字符串 / 别名含非字符串 / 注册表路径非字符串
            for bad in (dict(base, stale_memory_files=mem),
                        dict(base, stale_aliases=["ClosedItem", 1]),
                        dict(base, stale_aliases=[]),
                        dict(base, pending_decisions_file=[reg]),
                        dict(base, pending_decisions_file="")):
                r = self.run_cfg(d, bad)
                self.assertEqual(r.returncode, 2, bad)
                self.assertNotIn("Traceback", r.stderr)
            # 配置的注册表不存在：fail-closed，不只用手工别名降级
            r = self.run_cfg(d, dict(
                base, pending_decisions_file=os.path.join(d, "nope.md")))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("注册表", r.stderr)
            # 未配置注册表且缺省路径也不存在：同样 fail-closed
            cfg = {k: v for k, v in base.items()
                   if k != "pending_decisions_file"}
            r = self.run_cfg(d, cfg, env_extra={"GATES_HOME": d})
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            # 注册表为目录 / 非 UTF-8：干净退出 2
            r = self.run_cfg(d, dict(base, pending_decisions_file=d))
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            with open(reg, "wb") as f:
                f.write(b"\xff\xfe")
            r = self.run_cfg(d, base)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)

    def test_memory_file_fifo_dir_non_utf8(self):
        with tempfile.TemporaryDirectory() as d:
            reg = os.path.join(d, "pending.md")
            with open(reg, "w", encoding="utf-8") as f:
                f.write("## 已关闭\n- ClosedItem：已处理\n")
            fifo = os.path.join(d, "fifo")
            os.mkfifo(fifo)
            bad_utf8 = os.path.join(d, "bad.md")
            with open(bad_utf8, "wb") as f:
                f.write(b"\xff\xfe")
            for target in (fifo, d, bad_utf8):
                r = self.run_cfg(d, {
                    "stale_aliases": ["ClosedItem"],
                    "stale_memory_files": [target],
                    "pending_decisions_file": reg})
                # 取数失败记 problems 退出 1，不挂死不回溯
                self.assertEqual(r.returncode, 1, target)
                self.assertIn("取数失败", r.stdout)
                self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
