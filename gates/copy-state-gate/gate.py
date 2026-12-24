#!/usr/bin/env python3
"""copy-state-gate: 副本带状态同行门。

抄录/摘要副本须带来源+日期+状态，只抄正文的副本会在原状态过期后
继续以“正确”的脸活着。标记格式（写在副本旁，一行内闭合）：
  〔副本 来源：<出处> 日期：2026-12-24 状态：<现行/暂定/未决…>〕
校验：
- 三字段齐全，同一标记内字段不得重复；标记容忍 〔 后空格
- 状态白名单 {现行, 暂定, 未决}，其余（含过期了/作废）违规；
  过期副本应降未决或删除，不得继续当现行引用
- 日期只认 YYYY-MM-DD（20261224 违规），须为合法日期、不得在未来；
  状态=现行且日期距今超过阈值违规（config 可选键
  copy_state_max_current_age_days，默认 90 天）
- 围栏代码块（``` 或 ~~~）内与行内代码段是示例，豁免不查；
  未闭合围栏本身违规，其后标记按真实标记查（与
  rule-ledger 同口径），不许借未闭合围栏吞噬标记
- 每个 〔副本 起头都须在同一行有对应 〕 闭合，同行好标记后跟
  未闭合标记同样违规；来源字段须有可见内容，零宽填充违规

诚实标注局限：本门只查已用 〔副本 …〕 标记的副本；
未标记的抄录查不出来，不等于不存在。行内代码豁免的代价是
把真标记整体放进反引号也查不出来，这是已知局限，不假装解决。
标记靠写的人自觉，夜审抽查未标记抄录是另一道工序，本工具不冒充。

配置（可选键，缺配置文件用默认值，文件损坏 fail-closed）：
  timezone（默认 Asia/Shanghai）、copy_state_max_current_age_days（默认 90）、
  copy_state_files（默认 ~/AGENTS.md、~/MEMORY.md、~/TOOLS.md）
用法: copy-state-gate.py [file.md ...]
      无参数扫 copy_state_files 列的默认常驻文件（只读）
      --self-test 跑自测
退出码: 0 全过 / 1 有违规 / 2 用法错误
"""
import os
import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE = "Asia/Shanghai"
DEFAULT_MAX_CURRENT_AGE_DAYS = 90


def _optional_cfg():
    """读仓库根 config.py 的 load_optional：缺文件 {}，坏文件 fail-closed。"""
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    mod = sys.modules.get("config")
    if mod is None or getattr(mod, "ROOT", None) != root:
        spec = importlib.util.spec_from_file_location(
            "config", os.path.join(root, "config.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["config"] = mod
        spec.loader.exec_module(mod)
    return mod.load_optional()


def configured_today(cfg=None):
    # 日期口径按配置时区；系统时区可能是 UTC，凌晨会差一天。
    cfg = _optional_cfg() if cfg is None else cfg
    name = cfg.get("timezone", DEFAULT_TIMEZONE)
    try:
        return datetime.now(ZoneInfo(str(name))).date()
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise SystemExit(
            f"copy-state-gate 拦截：timezone 配置非法 {name!r}（{e}）")


def max_current_age_days(cfg=None):
    cfg = _optional_cfg() if cfg is None else cfg
    value = cfg.get("copy_state_max_current_age_days",
                    DEFAULT_MAX_CURRENT_AGE_DAYS)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise SystemExit(
            "copy-state-gate 拦截：copy_state_max_current_age_days "
            f"须为正整数，实得 {value!r}")
    return value


def default_files(cfg=None):
    cfg = _optional_cfg() if cfg is None else cfg
    files = cfg.get("copy_state_files", DEFAULT_FILES)
    if not isinstance(files, list) or not files \
            or not all(isinstance(f, str) and f for f in files):
        raise SystemExit(
            "copy-state-gate 拦截：copy_state_files 须为非空字符串清单，"
            f"实得 {files!r}")
    return files

DEFAULT_FILES = ["~/AGENTS.md", "~/MEMORY.md", "~/TOOLS.md"]
MARKER = re.compile(r"〔\s*副本([^〕]*)〕")
MARKER_START = re.compile(r"〔\s*副本")
FIELD_NAMES = ("来源", "日期", "状态")
# 值不得吞下一字段标签：空来源后跟「日期：…」时捕获组会抓走日期 token
# 冒充来源值，故值开头排除字段标签；标签出现次数另数，
# 防「来源：来源：b」借吞噬隐藏重复字段。
FIELD = {name: re.compile(
    name + r"\s*[:：]\s*(?!(?:" + "|".join(FIELD_NAMES) + r")\s*[:：])([^\s〕]+)")
    for name in FIELD_NAMES}
LABEL = {name: re.compile(name + r"\s*[:：]") for name in FIELD_NAMES}
STATUS_WHITELIST = {"现行", "暂定", "未决"}
# 兼容旧引用名；真实阈值以 config 可选键为准，检查时现读。
MAX_CURRENT_AGE_DAYS = DEFAULT_MAX_CURRENT_AGE_DAYS
DATE_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_text(text, source, today=None, max_age_days=None):
    violations = []
    markers = 0
    cfg = None
    if today is None or max_age_days is None:
        cfg = _optional_cfg()
    today = today or configured_today(cfg)
    if max_age_days is None:
        max_age_days = max_current_age_days(cfg)
    lines = text.splitlines()
    # 围栏预扫（CommonMark 口径）：只有闭合代码块内的行豁免；
    # 闭合围栏须同型、长度 >= 开围栏且不带信息串，短围栏关不了长围栏；
    # 未闭合围栏本身违规，其后标记按真实标记查
    exempt = set()
    fence_start, fence_char, fence_len = None, None, 0
    for lineno, line in enumerate(lines, 1):
        m = re.match(r"(`{3,}|~{3,})(.*)$", line.strip())
        if not m:
            continue
        fence, info = m.group(1), m.group(2)
        if fence_start is None:
            if fence[0] == "`" and "`" in info:
                continue  # 反引号围栏信息串不得含反引号，不是围栏
            fence_start, fence_char, fence_len = lineno, fence[0], len(fence)
        elif (fence[0] == fence_char and len(fence) >= fence_len
              and not info.strip()):
            exempt.update(range(fence_start, lineno + 1))
            fence_start, fence_char, fence_len = None, None, 0
    if fence_start is not None:
        violations.append(
            f"{source}:{fence_start} 代码块未闭合，其后标记按真实标记查")
    for lineno, line in enumerate(lines, 1):
        if lineno in exempt:
            continue
        line = re.sub(r"`[^`]*`", "", line)  # 行内代码段是示例，不查
        starts = len(MARKER_START.findall(line))
        closed = len(MARKER.findall(line))
        if starts > closed:
            violations.append(
                f"{source}:{lineno} 〔副本 标记未在同一行闭合"
                f"（起头 {starts} 个，闭合 {closed} 个）")
        for m in MARKER.finditer(line):
            markers += 1
            body = m.group(1)
            fields = {}
            for name, pattern in FIELD.items():
                hits = pattern.findall(body)
                labels = len(LABEL[name].findall(body))
                if labels == 0:
                    violations.append(
                        f"{source}:{lineno} 副本标记缺「{name}」字段")
                elif labels > 1:
                    violations.append(
                        f"{source}:{lineno} 副本标记「{name}」字段重复"
                        f"（{labels} 次）")
                    if hits:
                        fields[name] = hits[0]
                elif not hits:
                    violations.append(
                        f"{source}:{lineno} 副本标记「{name}」字段为空")
                elif len(hits) > 1:
                    violations.append(
                        f"{source}:{lineno} 副本标记「{name}」字段重复"
                        f"（{len(hits)} 次）")
                    fields[name] = hits[0]
                else:
                    fields[name] = hits[0]
            if "来源" in fields and not re.search(
                    r"[^\u200b\u200c\u200d\ufeff\s]", fields["来源"]):
                violations.append(
                    f"{source}:{lineno} 副本来源无可见内容（零宽填充）")
            parsed = None
            if "日期" in fields:
                if not DATE_FORMAT.match(fields["日期"]):
                    violations.append(
                        f"{source}:{lineno} 副本日期格式须 YYYY-MM-DD："
                        f"{fields['日期']}")
                else:
                    try:
                        parsed = date.fromisoformat(fields["日期"])
                    except ValueError:
                        violations.append(
                            f"{source}:{lineno} 副本日期不是合法日期："
                            f"{fields['日期']}")
            if parsed is not None and parsed > today:
                violations.append(
                    f"{source}:{lineno} 副本日期在未来：{fields['日期']}"
                    f"（今天 {today.isoformat()}）")
            status = fields.get("状态")
            if status is not None and status not in STATUS_WHITELIST:
                violations.append(
                    f"{source}:{lineno} 副本状态「{status}」不在白名单"
                    "（现行/暂定/未决），过期副本应降未决或删除")
            if (status == "现行" and parsed is not None
                    and (today - parsed).days > max_age_days):
                violations.append(
                    f"{source}:{lineno} 副本状态现行但日期距今 "
                    f"{(today - parsed).days} 天 > {max_age_days} 天，"
                    "须复核后更新日期或降级")
    return violations, markers


def run(paths):
    all_violations, total_markers = [], 0
    for p in paths:
        path = Path(p).expanduser()
        if not path.is_file():
            print(f"copy-state-gate: {p} 不存在或不是文件", file=sys.stderr)
            return 2
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print(f"copy-state-gate: 读不了 {p}（{e}）", file=sys.stderr)
            return 2
        violations, markers = check_text(text, str(path))
        all_violations.extend(violations)
        total_markers += markers
    for v in all_violations:
        print(v)
    print(f"copy-state-gate: files={len(paths)} markers={total_markers} "
          f"violations={len(all_violations)}"
          "（只查已标记副本，未标记抄录查不出）")
    return 1 if all_violations else 0


def self_test():
    from datetime import timedelta
    today = configured_today()
    d = lambda delta: (today + timedelta(days=delta)).isoformat()
    cases = [
        ("完整标记", f"人数 3 〔副本 来源：example README 日期：{d(0)} 状态：现行〕", 0),
        ("无标记文本", "普通一行，没有副本。", 0),
        ("代码段示例不查", "格式 `〔副本 来源：… 日期：… 状态：…〕`", 0),
        ("缺状态", f"x 〔副本 来源：a 日期：{d(0)}〕", 1),
        ("缺来源", f"x 〔副本 日期：{d(0)} 状态：现行〕", 1),
        ("日期非法", "x 〔副本 来源：a 日期：2026-13-40 状态：现行〕", 1),
        ("状态过期", f"x 〔副本 来源：a 日期：{d(-10)} 状态：过期〕", 1),
        ("标记未闭合", f"x 〔副本 来源：a 日期：{d(0)} 状态：现行", 1),
        # 对抗用例
        ("状态过期了不在白名单", f"x 〔副本 来源：a 日期：{d(0)} 状态：过期了〕", 1),
        ("状态作废不在白名单", f"x 〔副本 来源：a 日期：{d(0)} 状态：作废〕", 1),
        ("同标记重复字段",
         f"x 〔副本 来源：a 来源：b 日期：{d(0)} 状态：现行〕", 1),
        ("〔 后空格容忍", f"x 〔 副本 来源：a 日期：{d(0)} 状态：暂定〕", 0),
        ("日期在未来", f"x 〔副本 来源：a 日期：{d(1)} 状态：暂定〕", 1),
        ("现行超 90 天", f"x 〔副本 来源：a 日期：{d(-91)} 状态：现行〕", 1),
        ("暂定超 90 天不拦年龄", f"x 〔副本 来源：a 日期：{d(-91)} 状态：暂定〕", 0),
        ("围栏代码块示例豁免",
         "```text\nx 〔副本 来源：a 日期：2020-01-01 状态：过期〕\n```", 0),
        ("日期无连字符违规", "x 〔副本 来源：a 日期：20261224 状态：现行〕", 1),
        # 同行未闭合标记 / 未闭合围栏吞噬
        ("好标记后跟未闭合标记",
         f"x 〔副本 来源：a 日期：{d(0)} 状态：现行〕"
         " 〔副本 来源：b 日期：2020-01-01 状态：过期", 1),
        ("未闭合围栏后过期标记照查",
         "```text\nx 〔副本 来源：a 日期：2020-01-01 状态：过期〕", 1),
        ("未闭合围栏本身违规", "```text\n普通文本", 1),
        # 便宜项: ~~~ 围栏豁免 / 来源零宽
        ("~~~ 围栏示例豁免",
         "~~~text\nx 〔副本 来源：a 日期：2020-01-01 状态：过期〕\n~~~", 0),
        ("来源零宽填充",
         "x 〔副本 来源：​‌ 日期：" + d(0) + " 状态：现行〕", 1),
        # P1: 空字段被下一字段标签吞噬
        ("空来源在首位被日期吞噬",
         f"x 〔副本 来源： 日期：{d(0)} 状态：现行〕", 1),
        ("空来源无空格直连日期",
         f"x 〔副本 来源：日期：{d(0)} 状态：现行〕", 1),
        ("空来源在中位被状态吞噬",
         f"x 〔副本 日期：{d(0)} 来源： 状态：现行〕", 1),
        ("重复来源借吞噬隐藏",
         f"x 〔副本 来源：来源：b 日期：{d(0)} 状态：现行〕", 1),
        ("空日期被状态吞噬",
         "x 〔副本 来源：a 日期： 状态：现行〕", 1),
        ("空状态在末位",
         f"x 〔副本 来源：a 日期：{d(0)} 状态：〕", 1),
    ]
    fails = 0
    with tempfile.TemporaryDirectory() as td:
        for name, text, want in cases:
            p = Path(td) / "t.md"
            p.write_text(text + "\n", encoding="utf-8")
            code = run([str(p)])
            ok = code == want
            fails += 0 if ok else 1
            print(f"{'PASS' if ok else 'FAIL'} {name}: want exit {want}, got {code}")
    print(f"self-test {len(cases) - fails}/{len(cases)} pass")
    return 1 if fails else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print(__doc__)
        sys.exit(0)
    if any(a.startswith("-") and a != "--self-test" for a in args):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    try:
        if args == ["--self-test"]:
            code = self_test()
        else:
            paths = args or default_files()
            code = run(paths)
    except SystemExit as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    sys.exit(code)
