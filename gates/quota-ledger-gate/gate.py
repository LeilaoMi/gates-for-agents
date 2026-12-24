#!/usr/bin/env python3
"""额度账门（owner 2026-12-24 定）：报额度必须对账本重算，分解对不上不许报。

输入 JSON 文件：{"total": 100, "used_parts": {"a": 30, "b": 20},
"claimed_remaining": 50, "claimed_percent_used": 50}
校验：total - sum(used_parts) == claimed_remaining；百分比重算误差 ≤1。
用法：quota-ledger-gate.py ledger.json
"""
import json
import sys


def check(d):
    problems = []
    if d.get("claimed_remaining") is None and d.get("claimed_percent_used") is None:
        problems.append("claimed_remaining 与 claimed_percent_used 至少给一个，省略不许过")
    total = d.get("total")
    if not isinstance(total, (int, float)) or isinstance(total, bool) or total <= 0:
        return problems + ["total 须为正数"]
    parts = d.get("used_parts", {})
    if not isinstance(parts, dict):
        return problems + ["used_parts 须为对象"]
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0 for v in parts.values()):
        problems.append("used_parts 须为非负数值")
    used = sum(v for v in parts.values() if isinstance(v, (int, float)))
    remaining = total - used
    if d.get("claimed_remaining") is not None and abs(remaining - d["claimed_remaining"]) > 1e-9:
        problems.append(f"剩余对不上：total {total} - used {used} = {remaining}，声称 {d['claimed_remaining']}")
    if d.get("claimed_percent_used") is not None and total:
        pct = used / total * 100
        if abs(pct - d["claimed_percent_used"]) > 1:
            problems.append(f"百分比对不上：重算 {pct:.1f}%，声称 {d['claimed_percent_used']}%")
    if remaining < 0:
        problems.append(f"已超支：used {used} > total {total}")
    return problems


def main():
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        print(f"quota-ledger-gate: 读不了账本 {sys.argv[1]}（{e}）", file=sys.stderr)
        return 2
    problems = check(d)
    print(f"quota-ledger-gate: problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
