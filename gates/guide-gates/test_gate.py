"""guide-gates 对抗测试：slim-audit 未登记删除拦截/登记放行，
compaction 超阈值拦截，cap-ledger 缺字段拦截，
memory-gate 未登记新增拦截/登记放行。状态文件指到临时目录。"""
import contextlib
import importlib.util
import io
import os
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


if __name__ == "__main__":
    unittest.main()
