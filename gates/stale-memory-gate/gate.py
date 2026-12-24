#!/usr/bin/env python3
"""记忆过旧扫描门（the owner 2026-12-24 定）：注册表已关闭事项不得在记忆里仍写成待定。

扫 MEMORY.md、live-state、memory/topics/*.md：行内同时命中已关闭事项关键词
与待定词（待定/未定/未确认/未拍板/搁置/等.*定），且不带关闭词，列为过旧候选。
关键词从待拍板注册表「已关闭」节每行冒号前提取，外加手工别名表。
用法：stale-memory-gate.py
"""
import glob
import os
import re
import sys

HOME = os.path.expanduser("~")
PENDING_WORDS = re.compile(r"待定|未定|未确认|未拍板|搁置|等[^，。]{0,6}定|尚未决定")
CLOSED_WORDS = re.compile(r"结案|已关闭|剔除|已吸收")
ALIASES = ["Read Frog", "Hark 连 Wabi", "Altare", "Cohere", "Pythe", "VECTA",
           "CyIME", "quackr", "Aside", "webhook", "GCP 绑卡", "CFData"]


def closed_keywords():
    reg_path = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/pending-decisions.md")
    if not os.path.exists(reg_path):
        return sorted(set(ALIASES))
    reg = open(reg_path, encoding="utf-8").read()
    section = reg.split("## 已关闭")[1] if "## 已关闭" in reg else ""
    keys = set(ALIASES)
    for line in section.splitlines():
        if line.startswith("- "):
            head = re.sub(r"^- \d{4}-\d\d-\d\d ", "", line[2:])
            head = head.split("：")[0].split("（")[0].strip()
            if len(head) >= 3:
                keys.add(head)
    return sorted(keys)


def main():
    keys = closed_keywords()
    files = [f"{HOME}/MEMORY.md",
             f"{HOME}/dreams/alignment/topics/live-state-and-pending-decisions.md"]
    files += sorted(glob.glob(f"{HOME}/memory/topics/*.md"))
    problems, scanned = [], 0
    for path in files:
        if not os.path.exists(path):
            continue
        scanned += 1
        for i, line in enumerate(open(path, encoding="utf-8"), 1):
            if CLOSED_WORDS.search(line):
                continue
            for key in keys:
                if key.isascii():
                    if not re.search(r"(?<![A-Za-z])" + re.escape(key) + r"(?![A-Za-z])", line):
                        continue
                elif key not in line:
                    continue
                idx = line.find(key)
                seg_start = max(line.rfind(c, 0, idx) for c in "。；;") + 1
                ends = [line.find(c, idx) for c in "。；;" if line.find(c, idx) != -1]
                seg_end = min(ends) if ends else len(line)
                if PENDING_WORDS.search(line[seg_start:seg_end]):
                    problems.append(f"{os.path.basename(path)}:{i} 已关闭「{key}」仍写成待定: {line.strip()[:70]}")
                    break
    if scanned == 0:
        problems.append("被扫文件全不存在，取数失败不许报无过旧")
    print(f"stale-memory-gate: files={scanned} keywords={len(keys)} problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
