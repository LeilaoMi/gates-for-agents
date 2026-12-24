"""message-escape-gate 对抗测试：完成断言无证据/总数无分解/
交付首行无 playbook 三类逃逸拦截，带证据与分解的放行，空输入拦截。"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    spec = importlib.util.spec_from_file_location(
        "message_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_check(self):
        m = load()
        self.assertIn("完成断言无证据标记",
                      m.check({"body": "结案了，已同步"}))
        self.assertEqual(m.check({"body": "已完成，读回验证 exit=0"}), [])
        self.assertIn("总数无分解", m.check({"body": "总数 19 件都处理了"}))
        self.assertEqual(m.check({"body": "总数 3 件，分解 1 + 2 = 3"}), [])
        delivery = "**已完成**\n**已验证据**\n内容"
        self.assertIn("任务交付首行无 playbook/裁决来源",
                      m.check({"body": delivery}))
        delivery_ok = "playbook: x，裁决来源：独立审查\n**已完成** exit=0\n内容"
        self.assertEqual(m.check({"body": delivery_ok}), [])
        # GitHub PR 链接算证据标记
        self.assertEqual(m.check(
            {"body": "已完成 https://github.com/example/repo/pull/12"}), [])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            gate = os.path.join(HERE, "gate.py")

            def cli(lines):
                p = os.path.join(d, "msgs.jsonl")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(lines)
                return subprocess.run([sys.executable, gate, p],
                                      capture_output=True, text=True)

            bad = json.dumps({"ts": "t1", "chat": "c", "body": "已部署上线"},
                             ensure_ascii=False) + "\n"
            r = cli(bad)
            self.assertEqual(r.returncode, 1)
            self.assertIn("escapes=1", r.stdout)
            good = json.dumps({"ts": "t1", "chat": "c",
                               "body": "已部署，读回 exit=0"},
                              ensure_ascii=False) + "\n"
            r = cli(good)
            self.assertEqual(r.returncode, 0)
            self.assertIn("escapes=0", r.stdout)
            # 非对象 JSON 行记 bad，不崩溃
            r = cli("[1,2]\n" + good)
            self.assertEqual(r.returncode, 1)
            self.assertIn("bad_lines=1", r.stdout)
            # 空输入不许报无逃逸
            r = cli("")
            self.assertEqual(r.returncode, 1)
            self.assertIn("scanned=0", r.stdout)


if __name__ == "__main__":
    unittest.main()
