"""wait-all-gate 对抗测试：没齐 report 拦截并列缺谁，齐了放行；
未知成员/重复 init/短豁免理由拦截。状态用临时 GATES_HOME。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    spec = importlib.util.spec_from_file_location(
        "wait_all_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_missing(self):
        m = load()
        s = {"roster": ["MemberA", "MemberB"],
             "received": {"MemberA": True}, "waivers": {}}
        self.assertEqual(m.missing(s), ["MemberB"])
        s["waivers"] = {"MemberB": "超时豁免理由"}
        self.assertEqual(m.missing(s), [])

    def test_cli_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=d)
            gate = os.path.join(HERE, "gate.py")

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env)

            self.assertEqual(
                cli("init", "task1", "MemberA,MemberB").returncode, 0)
            # 重复 init 不许收缩名册
            self.assertEqual(
                cli("init", "task1", "MemberA").returncode, 1)
            self.assertEqual(cli("add", "task1", "MemberA").returncode, 0)
            # 没齐拦截并列缺谁
            r = cli("report", "task1")
            self.assertEqual(r.returncode, 1)
            self.assertIn("MemberB", r.stdout)
            # 未知成员拦截
            self.assertEqual(cli("add", "task1", "MemberZ").returncode, 1)
            # 豁免理由太短拦截，够长放行后 report 通过
            self.assertEqual(cli("waive", "task1", "MemberB", "短").returncode, 1)
            self.assertEqual(
                cli("waive", "task1", "MemberB", "超时未回，豁免留痕").returncode,
                0)
            r = cli("report", "task1")
            self.assertEqual(r.returncode, 0)
            self.assertIn("缺 []", r.stdout)


if __name__ == "__main__":
    unittest.main()
