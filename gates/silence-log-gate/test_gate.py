"""silence-log-gate 对抗测试：true-empty 带探针放行，fetch-failed 洗成
quiet、无探针、词表外 result、空输入拦截。"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GOOD = {"result": "quiet", "reason": "true-empty", "count": 0,
        "probe": {"known_item": "known-item-1", "result": "found"}}


def load():
    spec = importlib.util.spec_from_file_location(
        "silence_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_check_lines(self):
        m = load()
        violations, counts = m.check_lines([json.dumps(GOOD)], "t")
        self.assertEqual(violations, [])
        self.assertEqual(counts["quiet"], 1)
        # 取数失败记 quiet 是洗白，拦截
        bad = dict(GOOD, reason="fetch-failed")
        violations, _ = m.check_lines([json.dumps(bad)], "t")
        self.assertTrue(any("取数失败" in v for v in violations))
        # true-empty 无探针拦截
        bad = {"result": "quiet", "reason": "true-empty", "count": 0}
        violations, _ = m.check_lines([json.dumps(bad)], "t")
        self.assertTrue(any("探针" in v for v in violations))
        # 词表外 result 拦截并记 bad
        violations, counts = m.check_lines(
            [json.dumps({"result": "ok"})], "t")
        self.assertTrue(violations)
        self.assertEqual(counts["bad"], 1)
        # non-quiet 放行；空输入拦截
        violations, counts = m.check_lines(
            [json.dumps({"result": "error"})], "t")
        self.assertEqual(violations, [])
        self.assertEqual(counts["non_quiet"], 1)
        violations, _ = m.check_lines([], "t")
        self.assertTrue(any("空输入" in v for v in violations))

    def test_cli(self):
        gate = os.path.join(HERE, "gate.py")
        r = subprocess.run([sys.executable, gate],
                           input=json.dumps(GOOD) + "\n",
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("violations=0", r.stdout)
        r = subprocess.run(
            [sys.executable, gate],
            input=json.dumps({"result": "quiet",
                              "reason": "fetch-failed"}) + "\n",
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("violations=1", r.stdout)

    def test_reason_type_confusion_and_non_utf8(self):
        m = load()
        # reason 为数组/对象/数字：记违规，不抛 TypeError 终止扫描，
        # 后续行仍被扫到（汇总计数完整）
        for bad_reason in ([], {}, 1, True, None):
            violations, counts = m.check_lines(
                [json.dumps({"result": "quiet", "reason": bad_reason}),
                 json.dumps(GOOD)], "t")
            self.assertEqual(counts["total"], 2, bad_reason)
            self.assertTrue(any("reason" in v for v in violations),
                            bad_reason)
        gate = os.path.join(HERE, "gate.py")
        r = subprocess.run([sys.executable, gate],
                           input='{"result": "quiet", "reason": []}\n',
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("violations=1", r.stdout)
        # 非 UTF-8 文件：干净退出 2，无回溯
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bad.jsonl")
            with open(p, "wb") as f:
                f.write(b"\xff\xfe\n")
            r = subprocess.run([sys.executable, gate, p],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            # FIFO 不是普通文件：退出 2 不挂死
            fifo = os.path.join(d, "fifo")
            os.mkfifo(fifo)
            r = subprocess.run([sys.executable, gate, fifo],
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
