"""claim-gate 对抗测试：judge 判定 L0/L1/L2 三档真实断言（变异存活点），
外加 CLI 退出码与等级输出一致。"""
import importlib.util
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CLAIM = {"subject": "example-service", "path": "user-login",
         "version": "v1.2.3", "scope": "all-users"}


def load():
    spec = importlib.util.spec_from_file_location(
        "claim_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def pack(evidence, **extra):
    p = {"claim": dict(CLAIM), "evidence": evidence, "pending": [],
         "report_type": "other"}
    p.update(extra)
    return p


def ev(kind, **extra):
    e = dict(CLAIM, kind=kind)
    e.update(extra)
    return e


class T(unittest.TestCase):
    def test_judge_levels(self):
        m = load()
        # L2：对齐路径证据（live）+ 无 pending
        level, _ = m.judge(pack([ev("live")]))
        self.assertEqual(level, "L2")
        # L1：只有代理路径证据（ci），封顶 L1
        level, _ = m.judge(pack([ev("ci")]))
        self.assertEqual(level, "L1")
        # L1：对齐证据但仍有 pending
        level, _ = m.judge(pack([ev("live")], pending=["user-confirm"]))
        self.assertEqual(level, "L1")
        # L0：无证据
        level, _ = m.judge(pack([]))
        self.assertEqual(level, "L0")
        # L0：证据带失败标记，对齐 kind 也不支撑
        level, _ = m.judge(pack([ev("live", status="failed")]))
        self.assertEqual(level, "L0")
        level, _ = m.judge(pack([ev("live", exit_code=1)]))
        self.assertEqual(level, "L0")
        # L0：未知 kind 不支撑任何等级
        level, _ = m.judge(pack([ev("made-up-kind")]))
        self.assertEqual(level, "L0")
        # L0：claim 字段缺失 / report_type 缺失（不许省略绕门）
        bad = pack([ev("live")])
        del bad["claim"]["scope"]
        self.assertEqual(m.judge(bad)[0], "L0")
        bad = pack([ev("live")])
        del bad["report_type"]
        self.assertEqual(m.judge(bad)[0], "L0")
        # L0：screening 报告无 criteria；自加标准封顶 L1
        self.assertEqual(
            m.judge(pack([ev("live")], report_type="screening"))[0], "L0")
        level, _ = m.judge(pack(
            [ev("live")], report_type="screening",
            criteria=[{"text": "free-tier", "source": "self-added"}]))
        self.assertEqual(level, "L1")
        # silence：fetch-failed 不许支撑无异常（L0），
        # true-empty 无探针封顶 L1，有探针 found 才可 L2
        self.assertEqual(m.judge(pack(
            [ev("live")], claim_type="silence",
            silence={"reason": "fetch-failed"}))[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], claim_type="silence",
            silence={"reason": "true-empty"}))[0], "L1")
        self.assertEqual(m.judge(pack(
            [ev("live")], claim_type="silence",
            silence={"reason": "true-empty",
                     "probe": {"known_item": "known-item-1",
                               "result": "found"}}))[0], "L2")

    def test_cli_exit_codes(self):
        def cli(p):
            return subprocess.run(
                [sys.executable, os.path.join(HERE, "gate.py")],
                input=json.dumps(p), capture_output=True, text=True)
        r = cli(pack([ev("live")]))
        self.assertEqual(r.returncode, 0)
        self.assertIn("claim-gate: L2", r.stdout)
        r = cli(pack([]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("claim-gate: L0", r.stdout)
        r = cli(pack([ev("ci")]))
        self.assertEqual(r.returncode, 0)
        self.assertIn("claim-gate: L1", r.stdout)


if __name__ == "__main__":
    unittest.main()
