"""cron-lateness-gate 对抗测试：准时/迟到/未到/坏行计数分解，
--fail-on-late 与空输入拦截。"""
import importlib.util
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = [
    {"job": "a", "scheduled_at": "2030-01-01T08:00:00+08:00",
     "started_at": "2030-01-01T08:05:00+08:00", "status": "ok"},
    {"job": "b", "scheduled_at": "2030-01-01T08:00:00+08:00",
     "started_at": "2030-01-01T11:00:00+08:00", "status": "ok"},
    {"job": "c", "scheduled_at": "2030-01-01T08:00:00+08:00",
     "started_at": None, "status": "missed"},
    {"job": "d", "scheduled_at": "2030-01-01T08:00:00",
     "started_at": "2030-01-01T08:01:00+08:00", "status": "ok"},
]


def load():
    spec = importlib.util.spec_from_file_location(
        "cron_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def cli(stdin, *args):
    return subprocess.run(
        [sys.executable, os.path.join(HERE, "gate.py"),
         "--threshold-min", "30", *args],
        input=stdin, capture_output=True, text=True)


class T(unittest.TestCase):
    def test_evaluate_counts(self):
        m = load()
        lines, counts = m.evaluate(ROWS, 30)
        self.assertEqual(counts, {"total": 4, "on_time": 1, "late": 1,
                                  "early": 0, "not_arrived": 1, "bad": 1})
        # 迟到双札：到了 + 迟了同行，不洗白
        self.assertTrue(any("[到了][迟了]" in ln for ln in lines))
        self.assertTrue(any("[未到]" in ln for ln in lines))

    def test_cli(self):
        on_time = json.dumps([ROWS[0]])
        late = json.dumps([ROWS[1]])
        # 准时放行；迟到默认只记账，--fail-on-late 才拦截
        self.assertEqual(cli(on_time).returncode, 0)
        r = cli(late)
        self.assertEqual(r.returncode, 0)
        self.assertIn("late=1", r.stdout)
        self.assertEqual(cli(late, "--fail-on-late").returncode, 1)
        # 未到在 --fail-on-late 下同样拦截
        self.assertEqual(
            cli(json.dumps([ROWS[2]]), "--fail-on-late").returncode, 1)
        # 坏行（无时区）与空输入拦截，不冒充全部准时
        self.assertEqual(cli(json.dumps([ROWS[3]])).returncode, 1)
        self.assertEqual(cli("").returncode, 1)


if __name__ == "__main__":
    unittest.main()
