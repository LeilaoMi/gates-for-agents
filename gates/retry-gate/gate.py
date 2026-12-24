#!/usr/bin/env python3
"""重试门（owner 2026-12-24 定）：同一命令同参数原样重跑超限拦截，逼换方法。

账本 ~/.gates-for-agents/retry-ledger.jsonl，每行 {ts, hash, cmd}。
用法：retry-gate.py check "<命令>"   # 记录一次尝试；1 小时内同命令第 3 次起拦截
      retry-gate.py check "<命令>" --changed "换了什么变量"  # 有新变量放行并记账
"""
import hashlib
import json
import os
import sys
import time

LEDGER = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/retry-ledger.jsonl")
WINDOW = 3600
LIMIT = 2


def check(cmd, changed=None, ledger=LEDGER, now=None):
    now = now or time.time()
    if changed is not None and len(changed.strip()) < 4:
        return "拦下：--changed 说明至少 4 字，写清换了什么变量。"
    norm = " ".join(cmd.lower().split())
    h = hashlib.sha256(norm.encode()).hexdigest()[:16]
    recent = []
    if os.path.exists(ledger):
        for line in open(ledger, encoding="utf-8"):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("hash") == h and now - r.get("ts", 0) < WINDOW and not r.get("changed"):
                recent.append(r)
    os.makedirs(os.path.dirname(ledger), exist_ok=True)
    if os.path.exists(ledger) and os.path.getsize(ledger) > 1_000_000:
        os.replace(ledger, ledger + ".1")
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now, "hash": h, "cmd": cmd[:200],
                            "changed": changed}, ensure_ascii=False) + "\n")
    changed_recent = []
    if os.path.exists(ledger):
        for line in open(ledger, encoding="utf-8"):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("hash") == h and now - r.get("ts", 0) < WINDOW and r.get("changed"):
                changed_recent.append(r)
    if changed and len(changed_recent) >= 3:
        return "拦下：同一命令 1 小时内已带新变量重试 3 次，停下来换路径或报 owner。"
    if len(recent) >= LIMIT and not changed:
        return f"拦下：同一命令 1 小时内已跑 {len(recent)} 次，原样重跑不放行；换证据/工具/路径后带 --changed 说明新变量。"
    return None


def main():
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(sys.argv) < 3 or sys.argv[1] != "check":
        print(__doc__)
        return 2
    changed = None
    if "--changed" in sys.argv:
        changed = sys.argv[sys.argv.index("--changed") + 1]
    blocked = check(sys.argv[2], changed)
    print(blocked or "retry-gate: 放行")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
