#!/usr/bin/env python3
"""吸收 muse-self-guide 四条为机械门（进门禁不进文档）。
1 slim-audit  瘦身必带审计：旧版每条非空行须在新版有落点，或在审计文件里逐条登记删除理由
2 compaction  压缩轮换台账：5 次预警、8 次必须换聊；check 时超阈值 exit 1
3 cap-ledger  能力台账：cap 台账条目须问题短板+实际效果+主人审核三字段齐全
4 memory-gate 记忆候选先审后升：MEMORY.md 新增行须在候选台账有 owner 原话来源登记（来源登记在候选台账）
"""
import hashlib, json, os, re, sys
from pathlib import Path
HOME = Path.home()
STATE = __import__("pathlib").Path(os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")))/"guide-gates-state.json"

def norm(s): return re.sub(r"\s+", " ", s.strip().lstrip("-*># "))

def _registered(line_norm, registry_lines):
    """登记判定：登记文件某行归一化后与该行全等、以该行开头后接
    分隔符（理由/来源跟在后面），或以分隔符切出的某段与该行全等，
    才算登记。旧口径是 40 字符前缀子串匹配：短行在正文任意位置
    出现一次、或他行共享 40 字符前缀都算登记，等于没登记。
    登记行与旧行同做 norm，空白差异（a   b 逐字照抄）不误报。"""
    for reg in registry_lines:
        if reg == line_norm:
            return True
        if reg.startswith(line_norm) and \
                reg[len(line_norm):len(line_norm) + 1] in "：:，,；;、-—（( ":
            return True
        if line_norm in (seg.strip() for seg in re.split(r"[：:，,；;、|]", reg)):
            return True
    return False

def _registry_lines(path):
    if not path or not Path(path).exists():
        return []
    return [norm(l) for l in Path(path).read_text(
        encoding="utf-8").splitlines() if norm(l)]

def slim_audit(old, new, audit):
    old_lines = [l for l in Path(old).read_text(
        encoding="utf-8").splitlines() if norm(l)]
    new_norm = {norm(l) for l in Path(new).read_text(
        encoding="utf-8").splitlines() if norm(l)}
    audit_lines = _registry_lines(audit)
    dropped = [l for l in old_lines if norm(l) not in new_norm]
    unaccounted = [l for l in dropped
                   if not _registered(norm(l), audit_lines)]
    print(f"旧 {len(old_lines)} 行，丢弃/改写 {len(dropped)} 行，审计未登记 {len(unaccounted)} 行")
    for l in unaccounted[:20]: print("未登记:", l[:100])
    return 1 if unaccounted else 0

def compaction(cmd, chat=None, count=None):
    if cmd not in ("record", "check"):
        # 未知子命令按 SPEC 退出 2，不许当 check 静默通过
        print(f"未知 compaction 子命令 {cmd!r}，用法：compaction "
              "record <chat> <count> | compaction check", file=sys.stderr)
        return 2
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if not isinstance(st, dict):
        print("状态文件形态不对（须是 JSON 对象）", file=sys.stderr); return 2
    ledger = st.setdefault("compaction", {})
    if not isinstance(ledger, dict):
        print("状态文件 compaction 台账形态不对", file=sys.stderr); return 2
    if cmd == "record":
        try:
            n = int(count)
        except (TypeError, ValueError):
            print(f"compaction record 次数须是非负整数：{count!r}",
                  file=sys.stderr); return 2
        if not chat or n < 0:
            print("compaction record 须带 chat 与非负次数", file=sys.stderr)
            return 2
        ledger[chat] = {"count": n}
        STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        print(chat, n); return 0
    bad = 0
    for name, v in ledger.items():
        c = v.get("count") if isinstance(v, dict) else None
        if not isinstance(c, int) or isinstance(c, bool) or c < 0:
            print(name, "台账次数形态不对", v); bad = 1; continue
        level = "必须换聊" if c >= 8 else "预警备交接包" if c >= 5 else "正常"
        print(name, c, level)
        if c >= 8: bad = 1
    if not ledger: print("压缩台账为空（未登记任何聊天）")
    return bad

def cap_ledger(path):
    text = Path(path).read_text(encoding="utf-8")
    versions = re.findall(r"cap-(\d+)\.(\d+)\.(\d+)", text)
    # 任意标题层级的 cap- 条目都算条目：只认 ### 时改成 ##/####
    # 就零条目静默通过，整门被标题层级绕过
    entries = re.split(r"^#{1,6}[ \t]+cap-", text, flags=re.M)[1:]
    bad = 0
    if not entries:
        print("能力台账零条目：未找到 cap- 条目标题（任意层级），"
              "零条目不静默通过")
        bad = 1
    for e in entries:
        for field in ("问题短板", "实际效果", "主人审核"):
            if field not in e:
                print("台账条目缺字段", field, e[:40]); bad = 1
    print(f"能力台账版本记录 {len(versions)} 处，条目 {len(entries)} 条")
    return bad

def memory_gate(memory, candidates):
    lines = [l for l in Path(memory).read_text(
        encoding="utf-8").splitlines() if norm(l)]
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if not isinstance(st, dict):
        print("状态文件形态不对（须是 JSON 对象）", file=sys.stderr); return 2
    known = set(st.get("memory_known_hashes", []))
    cand_lines = _registry_lines(candidates)
    new_lines = [l for l in lines if hashlib.sha256(norm(l).encode()).hexdigest() not in known]
    unreg = [l for l in new_lines
             if not _registered(norm(l), cand_lines)]
    print(f"MEMORY {len(lines)} 行，未登记新增 {len(unreg)} 行")
    for l in unreg[:20]: print("未登记新增:", l[:100])
    return 1 if unreg else 0

def memory_snapshot(memory):
    lines = [l for l in Path(memory).read_text(
        encoding="utf-8").splitlines() if norm(l)]
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if not isinstance(st, dict):
        print("状态文件形态不对（须是 JSON 对象）", file=sys.stderr); return 2
    st["memory_known_hashes"] = [hashlib.sha256(norm(l).encode()).hexdigest() for l in lines]
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已快照 MEMORY {len(lines)} 行（基线，之后新增须登记候选来源）")
    return 0

USAGE = """用法：
  gate.py slim-audit <old> <new> [audit]
  gate.py compaction record <chat> <count> | gate.py compaction check
  gate.py cap-ledger <file>
  gate.py memory-gate <MEMORY.md> <candidates>
  gate.py memory-snapshot <MEMORY.md>
  gate.py --help"""

def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a in (["--help"], ["-h"]):
        print(USAGE); print(__doc__); return 0
    # 参数个数逐子命令核：缺参/多参/未知子命令一律用法错误 exit 2，
    # 输入文件不存在/状态损坏同样 exit 2，不抛 traceback
    routes = {
        "slim-audit": ((2, 3), lambda: slim_audit(
            a[1], a[2], a[3] if len(a) > 3 else None)),
        "compaction": ((1, 3), lambda: compaction(
            a[1], a[2] if len(a) > 2 else None,
            a[3] if len(a) > 3 else None)),
        "cap-ledger": ((1, 1), lambda: cap_ledger(a[1])),
        "memory-gate": ((2, 2), lambda: memory_gate(a[1], a[2])),
        "memory-snapshot": ((1, 1), lambda: memory_snapshot(a[1])),
    }
    if not a or a[0] not in routes:
        print(USAGE, file=sys.stderr); return 2
    (lo, hi), fn = routes[a[0]]
    if not lo <= len(a) - 1 <= hi:
        print(USAGE, file=sys.stderr); return 2
    if a[0] == "compaction" and (
            (a[1] == "record" and len(a) != 4)
            or (a[1] == "check" and len(a) != 2)):
        print(USAGE, file=sys.stderr); return 2
    try:
        return fn()
    except (OSError, ValueError) as e:
        print(f"guide-gates 用法/输入错误：{e}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    sys.exit(main())
