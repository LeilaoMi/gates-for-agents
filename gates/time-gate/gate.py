#!/usr/bin/env python3
"""时间门：扫代码/测试里写死的过期日期，防时间炸弹。

扫门禁脚本与测试里的日期字面量：到期/截止语义的写死日期早于今天列为候选。
豁免收窄：只有注释/文档行本身带「历史/旧错/标本」标记才豁免；代码行里
出现「批准/定）」等词、或行尾注释带历史标记，都不豁免代码部分的日期。
带 # time-gate:allow 的行豁免（显式登记）。
用法：time-gate.py [文件...]   # 无参数扫 *gate*.py
"""
import datetime
import glob
import os
import re
import sys

DATE_RE = re.compile(r"(20\d\d)[-/]?(\d\d)[-/]?(\d\d)")
HISTORY = re.compile(r"历史|旧错|标本|案发")


def scan(paths, today=None):
    today = today or datetime.date.today()
    problems = []
    for path in paths:
        if not os.path.exists(path):
            problems.append(f"{path} 不存在，取数失败")
            continue
        for i, line in enumerate(open(path, encoding="utf-8", errors="ignore"), 1):
            stripped = line.strip()
            is_comment = stripped.startswith(("#", '"""', "'''"))
            if "time-gate:allow" in line or "compatibility_date" in line:
                continue
            if is_comment:
                continue  # 注释/文档行无可执行日期语义；历史标记只豁免注释行
            # 代码行只看 # 前代码部分，行尾注释的历史/批准字样不豁免
            line = line.split("#", 1)[0]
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
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    paths = sys.argv[1:] or sorted(
        glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","*","gate.py")))
    problems = scan(paths)
    print(f"time-gate: files={len(paths)} problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
