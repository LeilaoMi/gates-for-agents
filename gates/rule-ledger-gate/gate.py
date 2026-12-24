#!/usr/bin/env python3
"""rule-ledger-gate: 规则加一删一 + 墓碑降级门。

- 台账默认当前目录 rule-ledger.md（GATE_RULE_LEDGER 可改）；基线日期读
  config 可选键 rule_ledger_baseline（默认 2026-12-24，换成你的台账基线日），
  基线前日期的 [add] 不要求配对，基线当日及之后要求
- 每条须配对的 [add] 须有「配对降级：<规则名>」且与某条 [demote]
  条目名全等（子串不算），配对一对一：一条 demote 最多配一条 add，
  复用违规；add 与配对同名自配违规。或有豁免字段：须含独立词 owner_word（config.json 配置，默认 owner；
  与批准词粘连的子串不算独立词，词形随配置）、合法且不在未来的日期（配置时区）、
  引号原话且原话有可见内容；豁免字段（原话之外）含否定词
  （没有/不是/不能/尚未/无/未/拒绝/否决/不批准/没批准/不予等）违规，
  「没有<owner_word>批准」类否定语义不许冒充豁免
- 规范条目格式：行首（可缩进）「- [add] YYYY-MM-DD …」或
  「- [demote] YYYY-MM-DD …」。凡行内出现 [add]/[demote] 标记而
  不合规范格式（* [add]、-\\t[add]、-  [add]、> - [add]、1. [add]、
  全角－等）一律报格式违规，不静默跳过；标记只许出现在
  规范条目或闭合代码块示例里
- 每条 [demote] 须含墓碑五字段：防什么 / 最后拦住 / 降到 /
  恢复信号 / 观察场面，五字段各自独立成段（| 分隔，一段串两字段违规）；
  观察场面须正整数且不带「天」（按场面次数不按天数）
- 未知条目类型、缺日期、日期非法一律违规（fail-closed）
- 缩进条目照常识别计数；闭合代码块内示例不计，未闭合代码块本身
  违规且其后条目按真实条目计数，不许借未闭合围栏隐形

配置：owner_word 必填；timezone 可选（默认 Asia/Shanghai）、
  rule_ledger_baseline 可选（默认 2026-12-24）。
用法: rule-ledger-gate.py [ledger.md]   默认当前目录 rule-ledger.md
      rule-ledger-gate.py --self-test
退出码: 0 全过 / 1 有违规 / 2 用法错误
"""
import os
import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT = os.environ.get("GATE_RULE_LEDGER", "rule-ledger.md")
DEFAULT_BASELINE = date(2026, 12, 24)
DEFAULT_TIMEZONE = "Asia/Shanghai"
# 兼容旧引用名；真实基线以 config 可选键为准，检查时现读。
BASELINE = DEFAULT_BASELINE
ENTRY = re.compile(r"^- \[(add|demote)\][ \t\u3000]{1,16}(\d{4}-\d{2}-\d{2})[ \t\u3000]{1,16}(\S.*)$")
ANY_ENTRY = re.compile(r"^- \[")
TOMBSTONE = ("防什么", "最后拦住", "降到", "恢复信号", "观察场面")
def _cfg():
    """读 config.json（owner_word 必填，缺配置 fail-closed）；结果缓存。"""
    if "cfg" in _CFG_CACHE:
        return _CFG_CACHE["cfg"]
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = sys.modules.get("config")
    if mod is None or getattr(mod, "ROOT", None) != root:
        spec = importlib.util.spec_from_file_location(
            "config", os.path.join(root, "config.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["config"] = mod
        spec.loader.exec_module(mod)
    cfg = mod.load(required=["owner_word"])
    _CFG_CACHE["cfg"] = cfg
    return cfg


_CFG_CACHE = {}


def owner_word():
    """豁免批准词从 config.json 的 owner_word 读（必填）。"""
    value = _cfg()["owner_word"]
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(
            f"rule-ledger-gate 拦截：owner_word 须为非空字符串，实得 {value!r}")
    return value


def _ow():
    return owner_word()


def baseline():
    value = _cfg().get("rule_ledger_baseline",
                       DEFAULT_BASELINE.isoformat())
    parsed = valid_date(str(value))
    if parsed is None:
        raise SystemExit(
            "rule-ledger-gate 拦截：rule_ledger_baseline 须为 "
            f"YYYY-MM-DD，实得 {value!r}")
    return parsed


class _OwnerWord:
    def search(self, text):
        ow = _ow()
        # 独立词：ASCII 批准词左侧粘汉字/字母/数字/下划线（如「老板owner」）
        # 不算独立；右侧粘字母/数字/下划线不算，右侧接汉字动词
        # （owner批准）是正常中文语序，算。批准词本身是汉字时左侧
        # 只拦 ASCII 粘连，不拦汉字修饰（副老板之类）。
        if ow[0].isascii() and (ow[0].isalnum() or ow[0] == "_"):
            before = r"(?<![A-Za-z0-9_\u3400-\u9fff\uf900-\ufaff])"
        else:
            before = r"(?<![A-Za-z0-9_])"
        return re.search(before + re.escape(ow) + r"(?![A-Za-z0-9_])", text)


OW = _OwnerWord()
OWNER_WORD = OW
QUOTED = re.compile(r"「([^」]*)」|“([^”]*)”|\"([^\"]*)\"")
DATE_IN_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}")
# 豁免字段否定语义。原话引号内不查（原话可含「未」等字），
# 引号外出现任一否定词即违规，fail-closed，合法豁免改写措辞即可。
NEGATION = re.compile(
    r"没有|不是|不能|不可|不得|不许|不准|不会|不曾|尚未|还没|未能|没能"
    r"|无权|禁止|驳回|不同意|不通过|没同意|不认可|不接受|拒绝|否决"
    r"|不批准|没批准|不予|无|未")
ZERO_WIDTH = re.compile(r"[​‌‍﻿\s]")


def configured_today():
    name = _cfg().get("timezone", DEFAULT_TIMEZONE)
    try:
        return datetime.now(ZoneInfo(str(name))).date()
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise SystemExit(
            f"rule-ledger-gate 拦截：timezone 配置非法 {name!r}（{e}）")


def valid_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def field(body, name):
    m = re.search(name + r"\s*[:：]\s*([^|]+)", body)
    return m.group(1).strip() if m else None


def check_text(text, source):
    violations = []
    adds, demotes = [], []  # (lineno, date_obj_or_None, body)
    lines = text.splitlines()
    # 围栏预扫：只有闭合代码块内的行豁免；未闭合围栏违规，其后条目照常计数
    exempt = set()
    fence_start = None
    fence_char = ""
    fence_len = 0
    for lineno, line in enumerate(lines, 1):
        stripped_fence = line.strip()
        run = re.match(r"(`{3,}|~{3,})(.*)$", stripped_fence)
        if fence_start is None:
            # 开围栏：反引号围栏的信息串不许含反引号（行内代码不算围栏）
            if run and not (run.group(1)[0] == "`" and "`" in run.group(2)):
                fence_start = lineno
                fence_char = run.group(1)[0]
                fence_len = len(run.group(1))
        elif run and run.group(1)[0] == fence_char \
                and len(run.group(1)) >= fence_len \
                and not run.group(2).strip():
            # 闭围栏：同字符、长度不短于开围栏、无信息串；
            # 四反引号块内嵌的三反引号示例不闭合外层
            exempt.update(range(fence_start, lineno + 1))
            fence_start = None
    if fence_start is not None:
        violations.append(
            f"{source}:{fence_start} 代码块未闭合，其后条目按真实条目计数")
    for lineno, line in enumerate(lines, 1):
        if lineno in exempt:
            continue
        stripped = line.strip()  # 缩进条目照常识别，不许隐形
        # 行内出现 [add]/[demote] 标记却不合规范格式 → 格式违规，
        # 不许换个列表写法（* / 1. / > / 全角－等）就隐形
        if "[add]" in line or "[demote]" in line:
            m = ENTRY.match(stripped)
            if not m:
                violations.append(
                    f"{source}:{lineno} 条目标记格式不规范"
                    f"（须「- [add] YYYY-MM-DD …」）：{stripped[:60]}")
                continue
        elif ANY_ENTRY.match(stripped):
            violations.append(f"{source}:{lineno} 条目格式不对或类型未知：{stripped[:60]}")
            continue
        else:
            continue
        kind, date_str, body = m.groups()
        parsed = valid_date(date_str)
        if parsed is None:
            violations.append(f"{source}:{lineno} 条目日期非法：{date_str}")
        (adds if kind == "add" else demotes).append((lineno, parsed, body))

    def entry_name(body):
        return body.split("|")[0].strip()

    FIELD_LABEL = re.compile(
        r"^(?:豁免|配对降级|防什么|最后拦住|降到|恢复信号|观察场面)\s*[:：]")
    for lineno, _, body in adds + demotes:
        name = entry_name(body)
        if not name or FIELD_LABEL.match(name) \
                or not re.search(r"[0-9A-Za-z\u3400-\u9fff]", name):
            violations.append(
                f"{source}:{lineno} 条目规则名为空"
                f"（格式须「- [add]/[demote] YYYY-MM-DD <规则名> …」）："
                f"{body.strip()[:60]}")

    for lineno, _, body in demotes:
        segments = body.split("|")[1:]
        seen = {}
        for seg in segments:
            hits = [name for name in TOMBSTONE
                    if re.search(name + r"\s*[:：]", seg)]
            if len(hits) > 1:
                violations.append(
                    f"{source}:{lineno} 墓碑字段 {'/'.join(hits)} 串在同一段，"
                    "须各自独立成段")
            for name in hits:
                m = re.search(name + r"\s*[:：]\s*(.*)$", seg)
                seen[name] = m.group(1).strip() if m else ""
        for name in TOMBSTONE:
            if not seen.get(name):
                violations.append(f"{source}:{lineno} demote 缺墓碑字段「{name}」")
        scenes = seen.get("观察场面")
        if scenes:
            m = re.fullmatch(r"(\d+)\s*(?:场面|次)?", scenes)
            if "天" in scenes or not m or int(m.group(1)) <= 0:
                violations.append(
                    f"{source}:{lineno} 观察场面须正整数且不带天，实得 {scenes!r}")

    demote_pool = [entry_name(body) for _, _, body in demotes]
    for lineno, parsed, body in adds:
        if parsed is not None and parsed < baseline():
            continue  # 基线前 add 不要求配对
        exemption = field(body, "豁免")
        pairing = field(body, "配对降级")
        if exemption:
            dates = DATE_IN_TEXT.findall(exemption)
            if not OWNER_WORD.search(exemption):
                violations.append(
                    f"{source}:{lineno} 豁免字段须含独立词 {_ow()}，实得 {exemption!r}")
            # 否定语义不许冒充豁免（引号原话内不查）
            outside_quotes = QUOTED.sub("", exemption)
            neg = NEGATION.search(outside_quotes)
            if neg:
                violations.append(
                    f"{source}:{lineno} 豁免字段含否定词「{neg.group(0)}」，"
                    f"否定语义不算豁免，实得 {exemption!r}")
            if not dates or any(valid_date(d) is None for d in dates):
                violations.append(
                    f"{source}:{lineno} 豁免字段须含合法日期，实得 {exemption!r}")
            elif any(valid_date(d) > configured_today() for d in dates):
                violations.append(
                    f"{source}:{lineno} 豁免日期在未来，实得 {exemption!r}")
            quoted = [g for m in QUOTED.finditer(exemption)
                      for g in m.groups() if g is not None]
            if not quoted or not any(ZERO_WIDTH.sub("", q) for q in quoted):
                violations.append(
                    f"{source}:{lineno} 豁免字段须含引号原话且原话有可见内容，"
                    f"实得 {exemption!r}")
        elif pairing:
            if pairing == entry_name(body):
                violations.append(
                    f"{source}:{lineno} add 与配对降级同名自配：{pairing}")
            elif pairing in demote_pool:
                demote_pool.remove(pairing)  # 一对一，消费一条 demote
            elif any(pairing == entry_name(b) for _, _, b in demotes):
                violations.append(
                    f"{source}:{lineno} 配对降级「{pairing}」已被别的 add "
                    "配走，一条 demote 最多配一条 add")
            else:
                violations.append(
                    f"{source}:{lineno} 配对降级「{pairing}」与台账 demote "
                    "条目名无全等（子串不算）")
        else:
            violations.append(
                f"{source}:{lineno} add 无配对降级也无 {_ow()} 豁免（加一删一）")
    counts = {"add": len(adds), "demote": len(demotes)}
    return violations, counts


def run(paths):
    _ow()  # 入口强制配置 fail-closed，空台账也不放行
    all_violations, totals = [], {"add": 0, "demote": 0}
    for p in paths:
        path = Path(p).expanduser()
        if not path.is_file():
            print(f"rule-ledger-gate: {p} 不存在或不是文件", file=sys.stderr)
            return 2
        violations, counts = check_text(path.read_text(encoding="utf-8"), str(path))
        all_violations.extend(violations)
        for k in totals:
            totals[k] += counts[k]
    for v in all_violations:
        print(v)
    print(f"rule-ledger-gate: add={totals['add']} demote={totals['demote']} "
          f"violations={len(all_violations)}")
    return 1 if all_violations else 0


GOOD = """# 台账
```text
- [add] 2026-12-25 示例不计 | 无配对
```
- [add] 2026-12-24 五条新门禁 | 豁免：__OWNER__ 2026-12-24「五条全落成门」
- [demote] 2026-12-25 旧规则甲 | 防什么：漏报 | 最后拦住：2026-12-20 一次 | 降到：索引层 | 恢复信号：同类逃逸再现 | 观察场面：10
- [add] 2026-12-25 新规则乙 | 配对降级：旧规则甲
"""
BAD_CASES = [
    ("add 无配对无豁免", "- [add] 2026-12-25 新规则\n"),
    ("豁免缺 __OWNER__ 日期", "- [add] 2026-12-25 新规则 | 豁免：老板点头\n"),
    ("配对降级找不到",
     "- [add] 2026-12-25 新规则 | 配对降级：不存在的旧规则\n"),
    ("demote 缺墓碑字段",
     "- [demote] 2026-12-25 旧规则 | 防什么：x | 降到：索引层\n"),
    ("观察场面无数字",
     "- [demote] 2026-12-25 旧规则 | 防什么：x | 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：一段时间\n"),
    ("未知条目类型", "- [delete] 2026-12-25 旧规则\n"),
    # 一对一 / 全等 / 自配
    ("一条 demote 配两条 add 复用",
     "- [demote] 2026-12-25 旧规则甲 | 防什么：x | 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：10\n"
     "- [add] 2026-12-25 新规则乙 | 配对降级：旧规则甲\n"
     "- [add] 2026-12-25 新规则丙 | 配对降级：旧规则甲\n"),
    ("配对名子串不算全等",
     "- [demote] 2026-12-25 旧规则甲 | 防什么：x | 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：10\n"
     "- [add] 2026-12-25 新规则乙 | 配对降级：旧规则\n"),
    ("add 与 demote 同名自配",
     "- [demote] 2026-12-25 新规则乙 | 防什么：x | 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：10\n"
     "- [add] 2026-12-25 新规则乙 | 配对降级：新规则乙\n"),
    # 豁免独立词/合法日期/引号原话；墓碑分段；观察场面
    ("豁免 __OWNER__nardo 不是独立词 __OWNER__",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__nardo 2026-12-24「原话」\n"),
    ("豁免 不是__OWNER__ 不是独立词",
     "- [add] 2026-12-25 新规则 | 豁免：不是__OWNER__批准 2026-12-24「原话」\n"),
    ("豁免日期非法",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__ 2026-99-99「原话」\n"),
    ("豁免无引号原话",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__ 2026-12-25 点头了\n"),
    ("条目日期非法",
     "- [add] 2026-99-99 新规则 | 豁免：__OWNER__ 2026-12-24「原话」\n"),
    ("墓碑两字段串一段",
     "- [demote] 2026-12-25 旧规则 | 防什么：x 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：10\n"),
    ("观察场面 0",
     "- [demote] 2026-12-25 旧规则 | 防什么：x | 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：0\n"),
    ("观察场面带天",
     "- [demote] 2026-12-25 旧规则 | 防什么：x | 最后拦住：y | 降到：索引层"
     " | 恢复信号：z | 观察场面：10天\n"),
    # 缩进/未闭合围栏不得隐形
    ("缩进 add 无配对照常计数", "  - [add] 2026-12-25 新规则\n"),
    ("未闭合代码块后 add 照常计数",
     "```text\n- [add] 2026-12-25 新规则\n"),
    # 豁免否定语义 / 未来日期 / 原话无可见内容
    ("豁免 没有__OWNER__批准",
     "- [add] 2026-12-25 新规则 | 豁免：没有__OWNER__批准 2026-12-24「原话」\n"),
    ("豁免 不是由__OWNER__批准",
     "- [add] 2026-12-25 新规则 | 豁免：不是由__OWNER__批准 2026-12-24「原话」\n"),
    ("豁免 无__OWNER__批准",
     "- [add] 2026-12-25 新规则 | 豁免：无__OWNER__批准 2026-12-24「原话」\n"),
    ("豁免 未获__OWNER__批准",
     "- [add] 2026-12-25 新规则 | 豁免：未获__OWNER__批准 2026-12-24「原话」\n"),
    ("豁免 __OWNER__未批准",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__未批准 2026-12-24「原话」\n"),
    ("豁免 __OWNER__拒绝",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__拒绝 2026-12-24「原话」\n"),
    ("豁免日期在未来",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__ 2999-01-01「原话」\n"),
    ("豁免原话只有空格",
     "- [add] 2026-12-25 新规则 | 豁免：__OWNER__ 2026-12-24「 」\n"),
    # 条目隐形变体一律格式违规
    ("星号列表 add 隐形", "* [add] 2026-12-25 新规则\n"),
    ("制表符 add 隐形", "-\t[add] 2026-12-25 新规则\n"),
    ("双空格 add 隐形", "-  [add] 2026-12-25 新规则\n"),
    ("引用块 add 隐形", "> - [add] 2026-12-25 新规则\n"),
    ("有序列表 add 隐形", "1. [add] 2026-12-25 新规则\n"),
    ("全角横线 add 隐形", "－ [add] 2026-12-25 新规则\n"),
]
GOOD_CASES = [
    ("基线前 add 不要求配对", "- [add] 2026-12-20 基线前旧规则\n"),
    ("缩进合法条目计数通过",
     "  - [add] 2026-12-25 新规则 | 豁免：__OWNER__ 2026-12-24「原话」\n"),
]


def self_test():
    fails = 0
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "ledger.md"
        p.write_text(GOOD.replace("__OWNER__", _ow()), encoding="utf-8")
        code = run([str(p)])
        ok = code == 0
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} 好样本: want exit 0, got {code}")
        for name, text in BAD_CASES:
            name = name.replace("__OWNER__", _ow())
            p.write_text(text.replace("__OWNER__", _ow()), encoding="utf-8")
            code = run([str(p)])
            ok = code == 1
            fails += 0 if ok else 1
            print(f"{'PASS' if ok else 'FAIL'} {name}: want exit 1, got {code}")
        for name, text in GOOD_CASES:
            name = name.replace("__OWNER__", _ow())
            p.write_text(text.replace("__OWNER__", _ow()), encoding="utf-8")
            code = run([str(p)])
            ok = code == 0
            fails += 0 if ok else 1
            print(f"{'PASS' if ok else 'FAIL'} {name}: want exit 0, got {code}")
    total = 1 + len(BAD_CASES) + len(GOOD_CASES)
    print(f"self-test {total - fails}/{total} pass")
    return 1 if fails else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print(__doc__)
        sys.exit(0)
    if args == ["--self-test"]:
        sys.exit(self_test())
    if any(a.startswith("-") for a in args):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(run(args or [DEFAULT]))
