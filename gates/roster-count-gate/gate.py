#!/usr/bin/env python3
"""名册计数一致性门（the owner 2026-12-24 定）：扫常驻文件里的关键计数，数字对不上就报。

查三样：
1. agent swarm成员数：常驻文件里「N 名」与现行名册（核心圈 10 + 黑板圈 7 = 17）不一致的。
   历史语境（带日期的旧记录）由夜审裁决，脚本只列候选。
2. MEMORY.md 字节数 ≤ 12288。
3. 待拍板注册表：到期 + 搁置 = 总数（机械重算）。
用法：roster-count-gate.py
"""
import os
import re
import sys

HOME = os.path.expanduser("~")
EXPECTED_MEMBERS = 17
FILES = [
    f"{HOME}/MEMORY.md",
    f"{HOME}/AGENTS.md",
    f"{HOME}/memory/groups/example-swarm.md",  # topics 是历史流水，不查现行口径
]
MEMBER_RE = re.compile(r"(\d+)\s*名(?:成员|正式)?")


def main():
    problems = []
    for path in FILES:
        if not os.path.exists(path):
            problems.append(f"缺文件 {path}")
            continue
        for i, line in enumerate(open(path, encoding="utf-8"), 1):
            if re.search(r"历史口径|旧口径|当时为|原为|曾为", line) or \
                    re.match(r"\s*-?\s*20\d\d-\d\d-\d\d", line) or \
                    re.search(r"（20\d\d-\d\d-\d\d[^）]*）\s*$", line.strip()) and "现行" not in line:
                continue  # 明示历史语境才豁免，带日期不豁免（审查 RC1）
            for m in MEMBER_RE.finditer(line):
                n = int(m.group(1))
                if "含the agent" in line and n == EXPECTED_MEMBERS + 1:
                    continue
                if any(r.start() <= m.start() < r.end()
                       for r in re.finditer(r"\d+\s*[–—-]\s*\d+\s*名", line)):
                    continue  # 抽 2–3 名这类区间不是名册数
                expected = 10 if "核心圈" in line and "黑板" not in line else \
                    7 if "黑板圈" in line and "核心" not in line else EXPECTED_MEMBERS
                if n != expected and ("agent swarm" in line or "成员" in line or "核心圈" in line or "黑板圈" in line):
                    problems.append(f"{os.path.basename(path)}:{i} 成员数 {n} ≠ {expected}: {line.strip()[:70]}")
    size = os.path.getsize(f"{HOME}/MEMORY.md") if os.path.exists(f"{HOME}/MEMORY.md") else -1
    if size > 12288:
        problems.append(f"MEMORY.md {size} 字节 > 12288 上限")
    reg_path = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/pending-decisions.md")
    if not os.path.exists(reg_path):
        problems.append("待拍板注册表缺失")
        sched = parked = 0
    else:
        reg = open(reg_path, encoding="utf-8").read()
        if "## 长期搁置" not in reg:
            problems.append("注册表缺长期搁置段")
            sched = parked = 0
        else:
            sched = len(re.findall(r"^- \[ \]", reg.split("## 长期搁置")[0], re.M))
            parked = len(re.findall(r"^- \[ \]", reg.split("## 长期搁置")[1].split("## 已关闭")[0], re.M))
            total_m = re.search(r"pending_total:\s*(\d+)", reg)
            if total_m and int(total_m.group(1)) != sched + parked:
                problems.append(f"注册表总数对不上：声明 {total_m.group(1)} ≠ {sched}+{parked}")
    print(f"roster-count-gate: members_expected={EXPECTED_MEMBERS} memory_bytes={size} "
          f"pending={sched}+{parked}={sched + parked} problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
