"""quota-ledger-gate 对抗测试：账平放行，剩余/百分比对不上、
省略声称、超支拦截。"""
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
        "quota_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_check(self):
        m = load()
        self.assertEqual(m.check({"total": 100, "used_parts": {"a": 30, "b": 20},
                                  "claimed_remaining": 50,
                                  "claimed_percent_used": 50}), [])
        self.assertTrue(any("剩余对不上" in p for p in m.check(
            {"total": 100, "used_parts": {"a": 30}, "claimed_remaining": 60})))
        self.assertTrue(any("百分比对不上" in p for p in m.check(
            {"total": 100, "used_parts": {"a": 30},
             "claimed_percent_used": 90})))
        # 省略声称不许过
        self.assertTrue(m.check({"total": 100, "used_parts": {"a": 30}}))
        # 超支拦截
        self.assertTrue(any("超支" in p for p in m.check(
            {"total": 100, "used_parts": {"a": 130},
             "claimed_remaining": -30})))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ledger.json")
            gate = os.path.join(HERE, "gate.py")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"total": 100, "used_parts": {"a": 30},
                           "claimed_remaining": 70}, f)
            r = subprocess.run([sys.executable, gate, p],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)
            self.assertIn("problems=0", r.stdout)
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"total": 100, "used_parts": {"a": 30},
                           "claimed_remaining": 60}, f)
            r = subprocess.run([sys.executable, gate, p],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("problems=1", r.stdout)



    def test_nonfinite_bool_and_shape(self):
        m = load()
        nan, inf = float("nan"), float("inf")
        bad = [
            {"total": 100, "used_parts": {"a": 30},
             "claimed_remaining": 70, "claimed_percent_used": nan},
            {"total": 100, "used_parts": {"a": 30},
             "claimed_remaining": nan},
            {"total": inf, "used_parts": {}, "claimed_remaining": 1},
            {"total": 100, "used_parts": {"a": nan},
             "claimed_remaining": 100},
            {"total": 100, "used_parts": {"a": inf},
             "claimed_remaining": 0},
            {"total": 1, "used_parts": {}, "claimed_remaining": True},
            {"total": True, "used_parts": {}, "claimed_remaining": 1},
            {"total": 100, "used_parts": {"a": True},
             "claimed_remaining": 99},
            {"total": 100, "used_parts": {},
             "claimed_remaining": "100"},
            [], "ledger", 42, None,
        ]
        for d in bad:
            self.assertTrue(m.check(d), repr(d))

    def test_cli_shape_and_fifo_no_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            gate = os.path.join(HERE, "gate.py")
            p = os.path.join(d, "ledger.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write("[]")
            r = subprocess.run([sys.executable, gate, p],
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 1)
            self.assertNotIn("Traceback", r.stderr)
            fifo = os.path.join(d, "fifo")
            os.mkfifo(fifo)
            r = subprocess.run([sys.executable, gate, fifo],
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 2)
            self.assertIn("不是普通文件", r.stderr)

if __name__ == "__main__":
    unittest.main()
