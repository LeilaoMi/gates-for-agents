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



    def test_nonfinite_thresholds(self):
        m = load()
        for cfg in ({"retry_window_seconds": float("nan")},
                    {"retry_window_seconds": float("inf")},
                    {"retry_limit": float("inf")},
                    {"retry_limit": float("nan")},
                    {"retry_changed_limit": True},
                    {"retry_limit": "2"}):
            with self.assertRaises(SystemExit, msg=repr(cfg)):
                m._thresholds(cfg)

    def test_rotation_preserves_recent_history(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            os.environ["GATES_CONFIG"] = os.path.join(d, "no-config.json")
            led = os.path.join(d, "ledger.jsonl")
            import hashlib
            import json as _json
            h = hashlib.sha256(b"cmd x").hexdigest()[:16]
            with open(led, "w", encoding="utf-8") as f:
                for _ in range(2):
                    f.write(_json.dumps(
                        {"ts": 10000, "hash": h, "cmd": "cmd x",
                         "changed": None}) + "\n")
                while f.tell() <= 1_000_000:
                    f.write(_json.dumps(
                        {"ts": 0, "hash": "0" * 16, "cmd": "y" * 500,
                         "changed": None}) + "\n")
            # 轮转后窗口内两次记录仍在，第三次起持续拦截，不被洗白
            for now in (10001, 10002, 10003):
                self.assertIsNotNone(m.check("cmd x", ledger=led, now=now))

    def test_malformed_record_and_fifo_block(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            os.environ["GATES_CONFIG"] = os.path.join(d, "no-config.json")
            led = os.path.join(d, "ledger.jsonl")
            for raw in ("[]\n", '{"ts": NaN, "hash": "x"}\n',
                        '{"ts": "now", "hash": "x"}\n', "not json\n"):
                with open(led, "w", encoding="utf-8") as f:
                    f.write(raw)
                self.assertIsNotNone(
                    m.check("cmd x", ledger=led, now=1000), raw)
            os.remove(led)
            os.mkfifo(led)
            self.assertIn("不是普通文件",
                          m.check("cmd x", ledger=led, now=1000))

    def test_cli_changed_missing_arg_is_usage_error(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=d,
                       GATES_CONFIG=os.path.join(d, "no-config.json"))
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "gate.py"),
                 "check", "make build", "--changed"],
                capture_output=True, text=True, env=env, timeout=10)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)

if __name__ == "__main__":
    unittest.main()
