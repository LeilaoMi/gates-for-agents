#!/usr/bin/env python3
"""时间门（the owner 2026-12-24 定）：扫代码/测试里写死的过期日期，防时间炸弹。

扫门禁脚本与测试里的日期字面量：20xx-xx-xx 早于今天且不在注释/文档
「历史/旧错/标本」语境，列为候选。带 # time-gate:allow 的行豁免。
用法：time-gate.py [文件...]   # 无参数扫 *gate*.py
"""
import datetime
import glob
import os
import re
import sys

DATE_RE = re.compile(r"(20\d\d)[-/]?(\d\d)[-/]?(\d\d)")
HISTORY = re.compile(r"历史|旧错|标本|the owner 20|定）|批准|案发")


def scan(paths, today=None):
    today = today or datetime.date.today()
    problems = []
    for path in paths:
        if not os.path.exists(path):
            problems.append(f"{path} 不存在，取数失败")
            continue
        for i, line in enumerate(open(path, encoding="utf-8", errors="ignore"), 1):
            stripped = line.strip()
            if ("time-gate:allow" in line or HISTORY.search(line)
                    or stripped.startswith(("#", '"""', "'''"))
                    or "compatibility_date" in line):
                continue
            if not re.search(r"(END|EXPIR|DEADLINE|UNTIL|CUTOFF|LIMIT|VALID|截止|到期|期限)\w*\s*=|>=?\s*[\"']20|<=?\s*[\"']20",
                             line, re.I):
                continue  # 只查到期/截止语义的写死日期，普通日期字面量不查
            for m in DATE_RE.finditer(line):
                try:
                    d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    continue
                if d < today:
                    problems.append(f"{os.path.basename(path)}:{i} 写死过期日期 {d}: {line.strip()[:70]}")
    return problems


def main():
    paths = sys.argv[1:] or sorted(
        glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","*","gate.py")))
    problems = scan(paths)
    print(f"time-gate: files={len(paths)} problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
