"""time-gate 对抗测试：写死过期到期日拦截，未来日期/注释行/
显式 allow 放行，缺文件记取数失败。today 注入保证确定性。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = date(2030, 1, 15)


def load():
    spec = importlib.util.spec_from_file_location(
        "time_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_scan(self):
        m = load()
        with tempfile.TemporaryDirectory() as d:
            def write(name, text):
                p = os.path.join(d, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                return p

            expired = write("expired.py", "END_DATE = '2020-01-01'\n")
            problems = m.scan([expired], today=TODAY)
            self.assertEqual(len(problems), 1)
            self.assertIn("写死过期日期", problems[0])
            future = write("future.py", "END_DATE = '2099-01-01'\n")
            self.assertEqual(m.scan([future], today=TODAY), [])
            comment = write("comment.py", "# 历史：END_DATE = '2020-01-01'\n")
            self.assertEqual(m.scan([comment], today=TODAY), [])
            allowed = write(
                "allowed.py",
                "END_DATE = '2020-01-01'  # time-gate:allow 标本\n")
            self.assertEqual(m.scan([allowed], today=TODAY), [])
            problems = m.scan([os.path.join(d, "missing.py")], today=TODAY)
            self.assertEqual(len(problems), 1)
            self.assertIn("取数失败", problems[0])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            gate = os.path.join(HERE, "gate.py")
            bad = os.path.join(d, "bad.py")
            good = os.path.join(d, "good.py")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("DEADLINE = '2020-01-01'\n")
            with open(good, "w", encoding="utf-8") as f:
                f.write("DEADLINE = '2099-01-01'\n")
            r = subprocess.run([sys.executable, gate, bad],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("problems=1", r.stdout)
            r = subprocess.run([sys.executable, gate, good],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0)
            self.assertIn("problems=0", r.stdout)


if __name__ == "__main__":
    unittest.main()
