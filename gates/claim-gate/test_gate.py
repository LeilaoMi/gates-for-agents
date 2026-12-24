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

    def test_absence_branches(self):
        m = load()
        entry = {"text": "not found anywhere", "searched": ["all"],
                 "not_searched": "none",
                 "positive_control": "known item found",
                 "stop_rule": "searched all pages"}

        def absence(e):
            return m.judge(pack([ev("live")], claim_type="absence",
                                absence_claims=[e]))[0]
        # 合法短范围（all/none）不误拒
        self.assertEqual(absence(entry), "L2")
        # 每字段缺失/畸形都 L0
        for key in entry:
            bad = {k: v for k, v in entry.items() if k != key}
            self.assertEqual(absence(bad), "L0", key)
        for key, val in (("searched", []), ("searched", ["x"]),
                         ("searched", ["..."]), ("not_searched", []),
                         ("not_searched", "\u200b\u2060"),
                         ("positive_control", "x"), ("stop_rule", 123),
                         ("text", "")):
            self.assertEqual(absence(dict(entry, **{key: val})), "L0",
                             (key, val))
        # 无 absence_claims / 空清单 / claim_type 不匹配
        self.assertEqual(m.judge(pack(
            [ev("live")], claim_type="absence"))[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], claim_type="absence", absence_claims=[]))[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], absence_claims=[entry]))[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], claim_type="absense",
            absence_claims=[entry]))[0], "L0")

    def test_silence_branches_and_type_confusion(self):
        m = load()

        def silence(s):
            return m.judge(pack([ev("live")], claim_type="silence",
                                silence=s))[0]
        self.assertEqual(silence({"reason": "no-target"}), "L1")
        self.assertEqual(silence({"reason": "unknown"}), "L0")
        self.assertEqual(silence({}), "L0")
        self.assertEqual(m.judge(pack([ev("live")],
                                      claim_type="silence"))[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], silence={"reason": "true-empty"}))[0], "L0")
        # probe known_item 非字符串不崩溃，封顶 L1；零宽填充同样
        self.assertEqual(silence(
            {"reason": "true-empty",
             "probe": {"known_item": 12345, "result": "found"}}), "L1")
        self.assertEqual(silence(
            {"reason": "true-empty",
             "probe": {"known_item": "\u200b\u2060\ufeff",
                       "result": "found"}}), "L1")
        self.assertEqual(silence(
            {"reason": "true-empty",
             "probe": {"known_item": "known-item-1",
                       "result": "missing"}}), "L1")
        # channel_health 类型混淆不绕过 known-broken
        self.assertEqual(m.judge(pack(
            [ev("live")], channel_health=["known-broken"]))[0], "L0")
        bad = pack([ev("live")])
        bad["claim"]["channel_health"] = ["known-broken"]
        self.assertEqual(m.judge(bad)[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], channel_health="known-broken"))[0], "L0")
        self.assertEqual(m.judge(pack(
            [ev("live")], channel_health="ok"))[0], "L2")
        # pending 非数组/条目畸形一律 L0
        self.assertEqual(m.judge(pack([ev("live")], pending="none"))[0], "L0")
        self.assertEqual(m.judge(pack([ev("live")], pending=[123]))[0], "L0")
        self.assertEqual(m.judge(pack([ev("live")], pending=[""]))[0], "L0")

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
