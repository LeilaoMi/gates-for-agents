"""guide-gates 对抗测试：slim-audit 未登记删除拦截/登记放行，
compaction 超阈值拦截，cap-ledger 缺字段拦截，
memory-gate 未登记新增拦截/登记放行。状态文件指到临时目录。"""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    spec = importlib.util.spec_from_file_location(
        "guide_gates", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def quiet(fn, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


class T(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.m.STATE = self.d / "state.json"

    def write(self, name, text):
        p = self.d / name
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_slim_audit(self):
        old = self.write("old.md", "保留行\n删除行乙\n")
        new = self.write("new.md", "保留行\n")
        audit_empty = self.write("audit.md", "# 审计\n")
        audit_full = self.write("audit2.md", "删除行乙：已过时，登记删除\n")
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit_empty), 1)
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit_full), 0)

    def test_compaction(self):
        self.assertEqual(quiet(self.m.compaction, "record", "chat-a", 3), 0)
        self.assertEqual(quiet(self.m.compaction, "check"), 0)
        self.assertEqual(quiet(self.m.compaction, "record", "chat-b", 8), 0)
        self.assertEqual(quiet(self.m.compaction, "check"), 1)

    def test_cap_ledger(self):
        bad = self.write("cap-bad.md", "### cap-1.0.0\n问题短板：x\n")
        good = self.write(
            "cap-good.md",
            "### cap-1.0.0\n问题短板：x\n实际效果：y\n主人审核：已批准\n")
        self.assertEqual(quiet(self.m.cap_ledger, bad), 1)
        self.assertEqual(quiet(self.m.cap_ledger, good), 0)

    def test_memory_gate(self):
        mem = self.write("MEMORY.md", "基线行\n")
        cand = self.write("candidates.md", "# 候选\n")
        self.assertEqual(quiet(self.m.memory_snapshot, mem), 0)
        self.assertEqual(quiet(self.m.memory_gate, mem, cand), 0)
        # 新增行未登记来源拦截，登记后放行
        mem = self.write("MEMORY.md", "基线行\n新增事实行\n")
        self.assertEqual(quiet(self.m.memory_gate, mem, cand), 1)
        cand = self.write("candidates.md", "新增事实行 owner 原话登记\n")
        self.assertEqual(quiet(self.m.memory_gate, mem, cand), 0)


class FullReviewFixes(T):
    """全量审查回修：cap 零条目、compaction 未知子命令、空白归一化、
    登记前缀子串、参数缺失 traceback。"""

    def cli(self, *args):
        env = dict(os.environ, GATES_HOME=str(self.d))
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "gate.py"), *args],
            capture_output=True, text=True, env=env)

    def test_cap_ledger_any_heading_level_and_zero_entries(self):
        for heading in ("## cap-1.0.0", "#### cap-1.0.0", "# cap-1.0.0"):
            bad = self.write("cap.md", heading + "\n只有标题\n")
            self.assertEqual(quiet(self.m.cap_ledger, bad), 1, heading)
            good = self.write(
                "cap.md", heading + "\n问题短板：x\n实际效果：y\n"
                "主人审核：已批准\n")
            self.assertEqual(quiet(self.m.cap_ledger, good), 0, heading)
        empty = self.write("cap.md", "# 台账\n还没有条目\n")
        self.assertEqual(quiet(self.m.cap_ledger, empty), 1)

    def test_compaction_unknown_subcommand_exit2(self):
        self.assertEqual(quiet(self.m.compaction, "bogus"), 2)
        for args in (("compaction", "bogus"), ("compaction",),
                     ("compaction", "record", "chat-a"),
                     ("compaction", "record", "chat-a", "abc"),
                     ("compaction", "record", "chat-a", "-1"),
                     ("compaction", "check", "extra")):
            r = self.cli(*args)
            self.assertEqual(r.returncode, 2, args)
            self.assertNotIn("Traceback", r.stderr, args)

    def test_slim_audit_whitespace_and_registration(self):
        old = self.write("old.md", "a   b\n保留行\n")
        new = self.write("new.md", "保留行\n")
        # 审计文件逐字照抄 a   b：归一化口径一致，不误报
        audit = self.write("audit.md", "a   b\n")
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit), 0)
        audit = self.write("audit.md", "a b：登记删除，理由已过时\n")
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit), 0)
        # 短行只在正文任意位置出现不算登记
        old = self.write("old.md", "短\n保留行\n")
        audit = self.write("audit.md", "这行里有短字出现但没登记\n")
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit), 1)
        # 超 40 字符行只共享 40 字符前缀不算登记
        long_line = "甲" * 45 + "乙"
        old = self.write("old.md", long_line + "\n保留行\n")
        audit = self.write("audit.md", "甲" * 45 + "丙：另一行\n")
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit), 1)
        audit = self.write("audit.md", long_line + "：登记删除\n")
        self.assertEqual(quiet(self.m.slim_audit, old, new, audit), 0)

    def test_memory_gate_registration_not_substring(self):
        mem = self.write("MEMORY.md", "基线行\n")
        cand = self.write("candidates.md", "# 候选\n")
        self.assertEqual(quiet(self.m.memory_snapshot, mem), 0)
        mem = self.write("MEMORY.md", "基线行\n短\n")
        cand = self.write("candidates.md", "正文里提到短字不算登记\n")
        self.assertEqual(quiet(self.m.memory_gate, mem, cand), 1)
        cand = self.write("candidates.md", "短：owner 原话登记\n")
        self.assertEqual(quiet(self.m.memory_gate, mem, cand), 0)

    def test_missing_args_and_files_exit2_no_traceback(self):
        for args in (("slim-audit", "only"), ("slim-audit",),
                     ("cap-ledger",), ("memory-gate", "only"),
                     ("memory-snapshot",), ("bogus-cmd",),
                     ("cap-ledger", str(self.d / "no-such.md")),
                     ("slim-audit", str(self.d / "no-old.md"),
                      str(self.d / "no-new.md"))):
            r = self.cli(*args)
            self.assertEqual(r.returncode, 2, args)
            self.assertNotIn("Traceback", r.stderr, args)


if __name__ == "__main__":
    unittest.main()
