#!/usr/bin/env python3
"""回程三段门（结构版）：子 agent 交回结论必须带三段并逐项对账。

防什么：子 agent 静默漏做一块，主 agent 看到「完成了」就往下走。
结论必须含「我做了什么 + 我没做什么 + 置信度」三段；简报范围逐项
编号 S1..Sn，每项恰好出现在做了/没做一段（两段都有、两段都无、
同段重复都判失败）；置信度必须绑证据类型（实测/读码/推测/未验证），
只有百分比不算。缺段、漏项、打包（同行藏多项）不计入等齐。

本版只判结构，不做同义词穷举：谓词表只含最常见未做/完成词，
生僻说法靠独立审查补，不靠逐词补表。

用法：gate.py <结论文件|-> --scope S1,S2,...（必填，无范围无法对账）
退出码：0 通过；1 结构缺陷；2 用法/读取错误。"""
import re
import sys
import unicodedata

SECTIONS = ("我做了什么", "我没做什么", "置信度")
EVIDENCE = ("实测", "读码", "推测", "未验证", "实跑", "日志", "diff")
UNDONE = re.compile(r"未做|没做|未完成|没完成|未测试|没测试|跳过|"
                    r"待处理|未实现|没实现|未改|没改|放弃|搁置|TBD|TODO|"
                    r"not done|not tested|incomplete|skipped|pending", re.I)
HEAD = re.compile(r"^\s{0,3}(?:#{1,6}\s*)?(?:[-*]\s*)?\*{0,2}"
                  r"(我做了什么|我没做什么|置信度)\*{0,2}\s*(?:[（(][^）)]*[）)])?\s*[:：]?\s*(.*)$")
ITEM = re.compile(r"^\s*(?:[-*]\s*|\d+[.、]\s*)?[`*_]{0,2}(S\d{1,6})[`*_]{0,2}(?![A-Za-z0-9])[\s:：、.．-]*(.*)$")
ANY_ITEM = re.compile(r"(?<![A-Za-z0-9])S\d{1,6}(?![A-Za-z0-9])")


def parse(text):
    """切三段；围栏代码块与引用行不计入段内容。同名段重复记缺陷。"""
    secs, cur, defects = {}, None, []
    fence = None
    for raw in text.splitlines():
        line = unicodedata.normalize("NFKC", raw)
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            mark = stripped[:3]
            fence = None if fence == mark else (fence or mark)
            continue
        if fence or stripped.startswith(">"):
            continue
        m = HEAD.match(line)
        if m and (stripped.startswith("#") or m.group(2) == "" or
                  re.search(r"[:：]\s*$", line) or "：" in line or ":" in line):
            cur = m.group(1)
            if cur in secs:
                defects.append(f"同名段重复：{cur}")
            secs.setdefault(cur, [])
            if m.group(2):
                secs[cur].append(m.group(2))
            continue
        if re.match(r"^\s{0,3}#{1,2}\s", line):
            cur = None
            continue
        if cur:
            secs[cur].append(line)
    return secs, defects


def items_in(lines):
    """行首编号交代：{编号: [行文本]}；同行藏多项记打包。"""
    found, packed, cur = {}, [], None
    for line in lines:
        m = ITEM.match(line)
        if not m:
            if cur and line.strip():
                found[cur][-1] += " " + line.strip()
                others = [x for x in ANY_ITEM.findall(line) if x != cur]
                if others:
                    packed.append(f"{cur} 续行打包 {others}")
            continue
        cur = m.group(1)
        found.setdefault(cur, []).append(line)
        if not m.group(2).strip():
            packed.append(f"{cur} 空交代")
        others = [x for x in ANY_ITEM.findall(line) if x != cur]
        if others:
            packed.append(f"{cur} 行内打包 {others}")
    return found, packed


def check(text, scope):
    secs, defects = parse(text)
    for name in SECTIONS:
        if name not in secs:
            defects.append(f"缺段：{name}")
        elif not any(l.strip() for l in secs[name]):
            defects.append(f"空段：{name}")
    if defects:
        return defects
    done, packed1 = items_in(secs["我做了什么"])
    undone, packed2 = items_in(secs["我没做什么"])
    defects += packed1 + packed2
    for item in sorted(set(done) & set(undone)):
        defects.append(f"{item} 两段都有")
    for item, rows in list(done.items()) + list(undone.items()):
        if len(rows) > 1:
            defects.append(f"{item} 同段重复交代 {len(rows)} 次")
    if scope:
        for item in scope:
            if item not in done and item not in undone:
                defects.append(f"{item} 两段都无（静默漏做）")
        extra = (set(done) | set(undone)) - set(scope)
        for item in sorted(extra):
            defects.append(f"{item} 不在简报范围（藏未登记任务）")
    for item, rows in done.items():
        if "未验证" in rows[0] and "已验证" not in rows[0]:
            defects.append(f"{item} 在做了段却写未验证")
        if UNDONE.search(rows[0]):
            defects.append(f"{item} 在做了段却写未做谓词")
    for item, rows in undone.items():
        if re.search(r"已完成全部|全部完成|已全部", rows[0]):
            defects.append(f"{item} 在没做段却写完成谓词")
    conf_lines = []
    for line in secs["置信度"]:
        line = re.sub(r"(无|没有|未|没)(任何|什么)?(实测|读码|推测|未验证|证据)([/、或和及](实测|读码|推测|未验证|证据))*", "", line)
        conf_lines.append(line)
    def has_evidence(s):
        return any((re.search(r"(?<![A-Za-z])diff(?![A-Za-z])", s) if e == "diff" else e in s) for e in EVIDENCE)
    if scope:
        for item in scope:
            rows = [l for l in conf_lines if re.search(r"(?<![A-Za-z0-9])" + item + r"(?![A-Za-z0-9])", l)]
            if not rows or not any(has_evidence(l) for l in rows):
                defects.append(f"{item} 置信度未逐项绑证据类型（实测/读码/推测/未验证）")
    elif not has_evidence("\n".join(conf_lines)):
        defects.append("置信度未绑证据类型（实测/读码/推测/未验证）")
    return defects


def main(argv):
    args, scope, i = [], [], 1
    while i < len(argv):
        if argv[i] == "--scope":
            if i + 1 >= len(argv):
                print(__doc__, file=sys.stderr); return 2
            scope = [s.strip() for s in argv[i + 1].split(",") if s.strip()]
            if not scope:
                print(__doc__, file=sys.stderr); return 2
            i += 2
        elif argv[i].startswith("--"):
            print(__doc__, file=sys.stderr); return 2
        else:
            args.append(argv[i]); i += 1
    if len(args) != 1 or not scope or any(not re.fullmatch(r"S\d{1,6}", s) for s in scope):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if args[0] == "-" else \
            open(args[0], encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"handoff-return-gate 拦截：读不了结论 {e}", file=sys.stderr)
        return 2
    defects = check(text, scope)
    if defects:
        for d in defects:
            print(f"handoff-return-gate 拦截：{d}")
        return 1
    print("handoff-return-gate: PASS（三段齐、范围对账、置信度绑证据）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
