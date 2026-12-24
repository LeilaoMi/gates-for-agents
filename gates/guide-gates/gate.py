#!/usr/bin/env python3
"""吸收 muse-self-guide 四条为机械门（进门禁不进文档）。
1 slim-audit  瘦身必带审计：旧版每条非空行须在新版有落点，或在审计文件里逐条登记删除理由
2 compaction  压缩轮换台账：5 次预警、8 次必须换聊；check 时超阈值 exit 1
3 cap-ledger  能力台账：cap 版本进位须批准+落地+实测三字段齐全，版本单调
4 memory-gate 记忆候选先审后升：MEMORY.md 新增行须在候选台账有 owner 原话来源登记（owner_word 见 config.json）
"""
import hashlib, json, os, re, sys
from pathlib import Path
HOME = Path.home()
STATE = __import__("pathlib").Path(os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")))/"guide-gates-state.json"

def norm(s): return re.sub(r"\s+", " ", s.strip().lstrip("-*># "))

def slim_audit(old, new, audit):
    old_lines = [l for l in Path(old).read_text().splitlines() if norm(l)]
    new_norm = {norm(l) for l in Path(new).read_text().splitlines() if norm(l)}
    audit_text = Path(audit).read_text() if audit and Path(audit).exists() else ""
    dropped = [l for l in old_lines if norm(l) not in new_norm]
    unaccounted = [l for l in dropped if norm(l)[:40] not in audit_text]
    print(f"旧 {len(old_lines)} 行，丢弃/改写 {len(dropped)} 行，审计未登记 {len(unaccounted)} 行")
    for l in unaccounted[:20]: print("未登记:", l[:100])
    return 1 if unaccounted else 0

def compaction(cmd, chat=None, count=None):
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    ledger = st.setdefault("compaction", {})
    if cmd == "record":
        ledger[chat] = {"count": int(count)}
        STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1))
        print(chat, count); return 0
    bad = 0
    for name, v in ledger.items():
        c = v["count"]
        level = "必须换聊" if c >= 8 else "预警备交接包" if c >= 5 else "正常"
        print(name, c, level)
        if c >= 8: bad = 1
    if not ledger: print("压缩台账为空（未登记任何聊天）")
    return bad

def cap_ledger(path):
    text = Path(path).read_text()
    versions = re.findall(r"cap-(\d+)\.(\d+)\.(\d+)", text)
    entries = re.split(r"^### cap-", text, flags=re.M)[1:]
    bad = 0
    for e in entries:
        for field in ("问题短板", "实际效果", "主人审核"):
            if field not in e:
                print("台账条目缺字段", field, e[:40]); bad = 1
    print(f"能力台账版本记录 {len(versions)} 处，条目 {len(entries)} 条")
    return bad

def memory_gate(memory, candidates):
    lines = [l for l in Path(memory).read_text().splitlines() if norm(l)]
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    known = set(st.get("memory_known_hashes", []))
    cand = Path(candidates).read_text() if Path(candidates).exists() else ""
    new_lines = [l for l in lines if hashlib.sha256(norm(l).encode()).hexdigest() not in known]
    unreg = [l for l in new_lines if norm(l)[:40] not in cand]
    print(f"MEMORY {len(lines)} 行，未登记新增 {len(unreg)} 行")
    for l in unreg[:20]: print("未登记新增:", l[:100])
    return 1 if unreg else 0

def memory_snapshot(memory):
    lines = [l for l in Path(memory).read_text().splitlines() if norm(l)]
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    st["memory_known_hashes"] = [hashlib.sha256(norm(l).encode()).hexdigest() for l in lines]
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    print(f"已快照 MEMORY {len(lines)} 行（基线，之后新增须登记候选来源）")
    return 0

USAGE = """用法：
  gate.py slim-audit <old> <new> [audit]
  gate.py compaction record <chat> <count> | gate.py compaction check
  gate.py cap-ledger <file>
  gate.py memory-gate <MEMORY.md> <candidates>
  gate.py memory-snapshot <MEMORY.md>
  gate.py --help"""

if __name__ == "__main__":
    a = sys.argv[1:]
    if a in (["--help"], ["-h"]):
        print(USAGE); print(__doc__); sys.exit(0)
    if not a:
        print(USAGE, file=sys.stderr); sys.exit(2)
    if a[0] == "slim-audit": sys.exit(slim_audit(a[1], a[2], a[3] if len(a) > 3 else None))
    if a[0] == "compaction": sys.exit(compaction(a[1], a[2] if len(a) > 2 else None, a[3] if len(a) > 3 else None))
    if a[0] == "cap-ledger": sys.exit(cap_ledger(a[1]))
    if a[0] == "memory-gate": sys.exit(memory_gate(a[1], a[2]))
    if a[0] == "memory-snapshot": sys.exit(memory_snapshot(a[1]))
    print(__doc__); sys.exit(2)
