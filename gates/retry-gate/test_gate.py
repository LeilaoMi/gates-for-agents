"""retry-gate 对抗测试：同命令第 3 次原样重跑拦截，带新变量放行，
换命令放行，--changed 说明太短拦截。账本用临时文件/临时 GATES_HOME。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    spec = importlib.util.spec_from_file_location(
        "retry_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_check(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            led = os.path.join(d, "ledger.jsonl")
            self.assertIsNone(m.check("cmd x", ledger=led, now=1000))
            self.assertIsNone(m.check("cmd x", ledger=led, now=1001))
            blocked = m.check("cmd x", ledger=led, now=1002)
            self.assertIsNotNone(blocked)
            self.assertIn("拦下", blocked)
            self.assertIsNone(m.check("cmd x", changed="换了执行路径",
                                      ledger=led, now=1003))
            self.assertIsNone(m.check("cmd y", ledger=led, now=1004))
            self.assertIsNotNone(m.check("cmd x", changed="短",
                                         ledger=led, now=1005))

    def test_config_thresholds(self):
        m = load()
        self.assertEqual(m._thresholds({}), (3600, 2, 3))
        self.assertEqual(
            m._thresholds({"retry_window_seconds": 60, "retry_limit": 5,
                           "retry_changed_limit": 1}), (60, 5, 1))
        with self.assertRaises(SystemExit):
            m._thresholds({"retry_limit": 0})

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=d)
            gate = os.path.join(HERE, "gate.py")

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env)

            self.assertEqual(cli("check", "make build").returncode, 0)
            self.assertEqual(cli("check", "make build").returncode, 0)
            r = cli("check", "make build")
            self.assertEqual(r.returncode, 1)
            self.assertIn("拦下", r.stdout)
            self.assertEqual(
                cli("check", "make build", "--changed", "换了工具链").returncode,
                0)


if __name__ == "__main__":
    unittest.main()
