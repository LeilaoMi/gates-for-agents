#!/usr/bin/env python3
"""时间门：扫代码/测试里写死的过期日期，防时间炸弹。

扫门禁脚本与测试里的日期字面量：到期/截止语义的写死日期早于今天列为候选。
豁免收窄：多行 docstring/三引号字符串的续行是文档语境，不查；注释行
本身带「历史/旧错/标本/案发」标记才豁免，无标记注释行照查；代码行里
出现「批准/定）」等词、或行尾注释带历史标记，都不豁免代码部分的日期。
带 # time-gate:allow 的行豁免（显式登记，须写在注释里，字符串字面量
里的 time-gate:allow 不算）。compatibility_date 只豁免真实赋值语句
（compatibility_date = "YYYY-MM-DD"、带类型标注、字典键形式，配置
兼容日期本就是历史值）赋值位置的那个日期；注释里、普通字符串字面量
内部仅出现该词不豁免，同行其他到期日期照查。到期语义识别含类型
标注赋值（END_DATE: str = ...）与多行赋值（括号/反斜杠/行尾等号
续行里的日期照查）；比较语义含 == 与日期在左侧的比较
（END_DATE == "2020-01-01"、"2020-01-01" < deadline 照查，
比较运算符为枚举式 < > <= >= ==，未列形态属已知边界）。
docstring 内反斜杠转义的三引号不算闭合，
不误报文档续行。注释或单引号字符串里的三引号不开启文档态，不吞
后续代码。日期须有数字边界，长数字串内嵌的
20200101 不误报。指定文件为 FIFO/目录/非 UTF-8 记取数失败，不挂死
不抛回溯。
用法：time-gate.py [文件...]   # 无参数扫 *gate*.py
退出码：0 无候选 / 1 有写死过期日期或指定文件取数失败
"""
import datetime
import glob
import os
import re
import sys

DATE_RE = re.compile(r"(?<!\d)(20\d\d)[-/]?(\d\d)[-/]?(\d\d)(?!\d)")
HISTORY = re.compile(r"历史|旧错|标本|案发")
SEMANTIC_RE = re.compile(
    # 赋值（含类型标注 END_DATE: str = ...）/字典键（"END_DATE": "20.."）
    r"(END|EXPIR|DEADLINE|UNTIL|CUTOFF|LIMIT|VALID|截止|到期|期限)\w*"
    r"(?:\s+[\w-]+)?\s*(?::[^=;\n]+)?=(?!=)"
    r"|[\"']?(?:END|EXPIR|DEADLINE|UNTIL|CUTOFF|LIMIT|VALID)\w*[\"']?"
    r"\s*:\s*[\"']20"
    # 比较表达式：日期在右侧（deadline < "20.."、END_DATE == "20.."）
    # 与日期在左侧（"20.." < deadline、"20.." == END_DATE）同口径；
    # 运算符枚举 < > <= >= ==，未列形态（如 !=）属已知边界
    r"|(?:>=?|<=?|==)\s*[\"']20"
    r"|[\"']20\d\d[-/]?\d\d[-/]?\d\d[\"']\s*(?:>=?|<=?|==)", re.I)
# 注释行语义：注释里出现到期关键词本身即语义（无须等号），
# 如注释里到期关键词后跟 compatibility_date 与过期日期照查
_COMMENT_SEMANTIC_RE = re.compile(
    r"(?<![A-Za-z])(?:END|EXPIR\w*|DEADLINE|UNTIL|CUTOFF|LIMIT|VALID\w*"
    r"|截止|到期|期限)", re.I)


def _comment_start(line):
    """返回注释 # 的下标（字符串字面量外的第一个 #），无则 -1。"""
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 1
            elif line.startswith(quote, i):
                i += len(quote) - 1
                quote = None
        elif line.startswith(('"""', "'''"), i):
            quote = line[i:i + 3]
            i += 2
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return i
        i += 1
    return -1


def _triple_quote_at(line):
    """返回代码区第一个三引号的 (下标, 定界符)，无则 None。

    注释（字符串外的 #）之后、单/双引号字符串之内的三引号不算：
    注释里写 \"\"\" 不许开启文档态吞掉后续代码。
    """
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif line.startswith(('"""', "'''"), i):
            return i, line[i:i + 3]
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return None
        i += 1
    return None


def _find_unescaped_delim(text, delim, start=0):
    """找未被反斜杠转义的三引号定界符下标，无则 -1。

    docstring 内转义三引号不算闭合；偶数个反斜杠（转义的反斜杠
    本身）后的定界符照常闭合。
    """
    pos = text.find(delim, start)
    while pos != -1:
        backslashes = 0
        i = pos - 1
        while i >= 0 and text[i] == "\\":
            backslashes += 1
            i -= 1
        if backslashes % 2 == 0:
            return pos
        pos = text.find(delim, pos + 1)
    return -1


def _string_spans(code):
    """单行代码里字符串字面量的 (起, 止, 引号) 跨度清单。"""
    spans, i = [], 0
    while i < len(code):
        if code.startswith(('"""', "'''"), i):
            delim = code[i:i + 3]
            end = _find_unescaped_delim(code, delim, i + 3)
            end = len(code) if end == -1 else end + 3
            spans.append((i, end, delim))
            i = end
        elif code[i] in "\"'":
            quote, j = code[i], i + 1
            while j < len(code):
                if code[j] == "\\":
                    j += 1
                elif code[j] == quote:
                    break
                j += 1
            spans.append((i, min(j + 1, len(code)), quote))
            i = j + 1
        else:
            i += 1
    return spans


# compatibility_date 豁免收窄：只遮蔽真实赋值语句赋值位置紧跟的
# 那个日期值。注释行不遮蔽（调用方传 comment=True）；普通字符串
# 字面量内部出现的 compatibility_date = 日期不遮蔽；同行其他
# 变量的日期不豁免。字典键形式（"compatibility_date": "日期"）
# 与带类型标注的赋值是真实赋值，照常豁免。
_COMPAT_DATE = re.compile(
    r"([\"']?[\w-]*compatibility_date[\"']?"
    r"(?:\s*:\s*[A-Za-z_][\w\[\], ]*)?\s*[:=]\s*[\"']?)"
    r"(20\d\d[-/]?\d\d[-/]?\d\d)(?!\d)")
_COMPAT_LHS_TAIL = re.compile(
    r"[\w-]*compatibility_date\s*(?::[^=;\n]+)?=\s*[\(\[]?\s*$")


def _mask_compat(code):
    spans = _string_spans(code)

    def repl(m):
        for start, end, _quote in spans:
            if start < m.start() < end:
                return m.group(0)  # 字符串内部出现，不是赋值语句
            if m.start() == start:
                # 引号起头只认字典键：引号内须恰为 compatibility_date
                # 类键名，键后冒号/等号接日期才算真实赋值
                key = code[start:end].strip("\"'")
                if not re.fullmatch(r"[\w-]*compatibility_date", key):
                    return m.group(0)
        before = code[:m.start()].rstrip()
        # 真实赋值语句位置：行首，或 ; { , ( [ . = - 之后，
        # 或 export/const/let/var/return 等声明词之后；
        # 「END_DATE compatibility_date = 日期」类拼凑不认
        if before and before[-1] not in ";{,([.=-" and not re.search(
                r"\b(?:export|const|let|var|return)$", before):
            return m.group(0)
        return m.group(1) + "x" * len(m.group(2))

    return _COMPAT_DATE.sub(repl, code)


def _bracket_delta(code):
    """代码行括号净增量（字符串内容不计），判多行赋值续行。"""
    chars = list(code)
    for start, end, _quote in _string_spans(code):
        chars[start:end] = " " * (end - start)
    text = "".join(chars)
    return sum(text.count(c) for c in "([{") - sum(
        text.count(c) for c in ")]}")


def _compat_continuation(code):
    """本行是否为 compatibility_date 赋值开多行（续行日期豁免）。

    前面另有到期语义赋值（如 END_DATE = compatibility_date = (）
    时不算纯 compat 赋值，续行照查。
    """
    m = _COMPAT_LHS_TAIL.search(code.rstrip())
    return bool(m) and not SEMANTIC_RE.search(code[:m.start()])


def _scan_code(path, lineno, code, today, problems,
               comment=False, force=False):
    """扫一行，返回是否命中到期语义（供多行赋值续行判定）。"""
    if not comment:
        code = _mask_compat(code)
    semantic = force or SEMANTIC_RE.search(code) or (
        comment and _COMMENT_SEMANTIC_RE.search(code))
    if not semantic:
        return False  # 只查到期/截止语义的写死日期，普通日期不查
    for m in DATE_RE.finditer(code):
        try:
            d = datetime.date(int(m.group(1)), int(m.group(2)),
                              int(m.group(3)))
        except ValueError:
            continue
        if d < today:
            problems.append(
                f"{os.path.basename(path)}:{lineno} 写死过期日期 {d}: "
                f"{code.strip()[:70]}")
    return True


def scan(paths, today=None):
    today = today or datetime.date.today()
    problems = []
    for path in paths:
        if not os.path.isfile(path):
            problems.append(f"{path} 不存在或不是普通文件，取数失败")
            continue
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
        except (OSError, UnicodeDecodeError) as e:
            problems.append(f"{path} 读不了（{e}），取数失败")
            continue
        doc_delim = None  # 处于多行三引号字符串/docstring 内时的定界符
        pending_depth = None  # 多行到期赋值续行中：未闭合括号深度
        for i, line in enumerate(lines, 1):
            rest = line
            if doc_delim:
                end = _find_unescaped_delim(rest, doc_delim)
                if end == -1:
                    continue  # 文档续行不查（转义三引号不算闭合）
                rest = rest[end + len(doc_delim):]
                doc_delim = None
                if not rest.strip():
                    continue
                # 定界符之后同行还有代码，照查该段
            stripped = rest.strip()
            # 三引号开闭：整行是 docstring（以三引号开头且同行闭合）
            # 或开而未闭（续行进入文档语境）都不查本行文档部分；
            # 代码中同行开闭的三引号字符串照查整行。
            found = _triple_quote_at(rest)
            if found is not None:
                first, delim = found
                second = _find_unescaped_delim(
                    rest, delim, first + len(delim))
                if second == -1:
                    # 开而未闭：docstring 开头行不查；代码行赋值三引号
                    # 字符串的，开启行整行照查（日期可能在开启行），
                    # 续行进入文档语境不查。注释/字符串内的三引号
                    # 已被 _triple_quote_at 排除，不开启文档态。
                    if not stripped.startswith(delim):
                        semantic = _scan_code(
                            path, i, rest, today, problems,
                            force=pending_depth is not None)
                        if semantic and pending_depth is None \
                                and _bracket_delta(rest) > 0 \
                                and not _compat_continuation(rest):
                            pending_depth = _bracket_delta(rest)
                    doc_delim = delim
                    rest = None
                elif stripped.startswith(delim):
                    rest = rest[second + len(delim):]
                    if not rest.strip():
                        rest = None
            if rest is None:
                continue
            stripped = rest.strip()
            comment_at = _comment_start(rest)
            comment = rest[comment_at:] if comment_at != -1 else ""
            if "time-gate:allow" in comment:
                continue
            if stripped.startswith("#"):
                if HISTORY.search(rest):
                    continue  # 带历史/旧错标记的注释行豁免
                # 无标记注释行照查注释内容；注释里出现
                # compatibility_date 不豁免（comment=True 不遮蔽）
                _scan_code(path, i, rest.lstrip("#"), today, problems,
                           comment=True)
                continue
            # 代码行只看 # 前代码部分，行尾注释的历史/批准字样不豁免
            code = rest[:comment_at] if comment_at != -1 else rest
            if not code.strip():
                continue  # 空行不结束多行赋值续行状态
            force = pending_depth is not None
            semantic = _scan_code(path, i, code, today, problems,
                                  force=force)
            tail = code.rstrip()
            continues = tail.endswith("\\") or bool(
                re.search(r"(?:=|>=|<=|>|<)\s*$", tail))
            if force:
                pending_depth += _bracket_delta(code)
                if pending_depth <= 0 and not continues:
                    pending_depth = None
            elif semantic and not _compat_continuation(code):
                # 多行赋值：括号未闭合、反斜杠续行或行尾等号/
                # 比较符时，续行里的日期按到期语义照查
                if _bracket_delta(code) > 0:
                    pending_depth = _bracket_delta(code)
                elif continues:
                    pending_depth = 0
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
