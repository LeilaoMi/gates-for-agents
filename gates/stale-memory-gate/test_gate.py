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
    def run_gate(self, d, memory_text, config="__write__"):
        memory_file = os.path.join(d, "memory.md")
        with open(memory_file, "w", encoding="utf-8") as f:
            f.write(memory_text)
        pending_file = os.path.join(d, "pending.md")
        with open(pending_file, "w", encoding="utf-8") as f:
            f.write("## 已关闭\n- ClosedThingXYZ：已处理完毕\n")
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


if __name__ == "__main__":
    unittest.main()
