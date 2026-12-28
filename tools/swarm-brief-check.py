#!/usr/bin/env python3
"""多 agent 派活简报必填字段检查：缺一字段 exit 1 并列出缺项。

字段行可带 "- " 列表前缀（与 brief-template.md 一致）；
「严重度定义」「固定检查」为标题行，只查存在。

「结论贴回路径」不只查存在，还查取值——必须二选一写明
「自贴原话」或「代贴原话」，且写明先贴原话、调度者判断在后；
只写「直接回复」而无原话落点的简报直接拦下（结论原文没上
黑板、事后无从核对，是这类简报最常见的失效方式）。

用法：python3 tools/swarm-brief-check.py <简报文件>
退出码：0 合格 / 1 不合格 / 2 用法错误。
"""
import datetime
import re
import os
import sys

REQUIRED = [
    "标签", "任务 ID", "分级",
    "路由卡-契约变化", "路由卡-独立切片", "路由卡-共享状态冲突", "路由卡-爆炸半径",
    "名单", "基线 head", "目标", "范围与不做", "完成标准", "深度必查",
    "状态表", "额度快照", "首轮锁定", "证据格式", "阅读游标", "价值验证日期", "脱敏确认", "结论贴回路径",
]
HEADINGS = ["严重度定义", "固定检查"]


def _field_value(text, field):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"^[ \t]*(?:[-*][ \t]*)?{re.escape(field)}[：:][ \t]*(.*)$", line)
        if not m:
            continue
        parts = [m.group(1).strip()]
        for nxt in lines[i + 1:]:
            if re.match(r"^[ \t]*(?:[-*][ \t]*)?(?:"
                        + "|".join(re.escape(f) for f in REQUIRED)
                        + r")[：:]", nxt) \
                    or re.match(r"^\s*#{1,6}\s", nxt):
                break
            if nxt.strip():
                parts.append(nxt.strip().lstrip("-* ").strip())
        return "\n".join(p for p in parts if p) or None
    return None


def _quota_problems(quota):
    problems = []
    for label in ("重置", "核查", "来源"):
        if label not in quota:
            problems.append(
                "额度快照须写明%s（状态/重置/核查时刻/来源，未知明写未知）" % label)
    ms = re.findall(r"核查[：:\s]*(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})", quota)
    m = ms[0] if ms else None
    if "核查" in quota and not m and not re.search(r"核查[：:\s]*(未核查|未知)", quota):
        problems.append("额度快照核查须写时刻（YYYY-MM-DD HH:MM 北京时间）或明写未核查")
    if m:
        try:
            checked = datetime.datetime.strptime(
                "%s %s:%s" % m, "%Y-%m-%d %H:%M")
        except ValueError:
            problems.append("额度快照核查时刻不合法")
        else:
            now_bj = datetime.datetime.now(
                datetime.timezone.utc).replace(tzinfo=None) \
                + datetime.timedelta(hours=8)
            if checked > now_bj + datetime.timedelta(minutes=1):
                problems.append("额度快照核查时刻晚于当前时间，快照不可信")
            for extra in ms[1:]:
                try:
                    extra_dt = datetime.datetime.strptime(
                        "%s %s:%s" % extra, "%Y-%m-%d %H:%M")
                except ValueError:
                    problems.append("额度快照核查时刻不合法")
                else:
                    if extra_dt > now_bj + datetime.timedelta(minutes=1):
                        problems.append("额度快照核查时刻晚于当前时间，快照不可信")
    if "重置" in quota and not re.search(r"重置[：:\s]*([^\s；;，,]+)", quota):
        problems.append("额度快照重置须写值（未知明写未知），不许只有标签")
    src = re.search(r"来源[：:\s]*([^\s；;，,]+)", quota)
    if "来源" in quota and not src:
        problems.append("额度快照来源须写值（未知明写未知），不许只有标签")
    status_text = re.sub(r"(来源|重置|核查)[：:\s]*[^\n；;，,]*", "", quota)
    if not re.search(r"(?<![不未非没暂])(可用|耗尽)|未知", status_text):
        problems.append(
            "额度快照须写状态词（可用/耗尽/未知），否定词与来源段不算状态")
    return problems



PLACEHOLDER_VALUES = {"待填", "TBD", "未知", "-", "无", "待定", "待补充",
                      "暂无", "待确认", "未定", "TODO", "N/A", "—"}
STRICT_FIELDS = [f for f in REQUIRED if f not in ("额度快照", "结论贴回路径")]


def _norm_placeholder(value):
    import html as _html
    import unicodedata
    import urllib.parse as _up
    for _ in range(len(value) + 1):
        decoded = _up.unquote(_html.unescape(value))
        if decoded == value:
            break
        value = decoded
    value = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = value.replace("待補", "待补").replace("暫", "暂")
    v = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", value))
    v = "".join(c for c in v
                if unicodedata.category(c) not in
                ("Cf", "Mn", "Me", "Cc", "Cn", "Co")
                and c not in "\u3164\u2800\ufffd\u00a0\u3000\u2028\u2029").strip()
    v = v.translate(str.maketrans("ТВНАКМРОСХЕтвΤΒ", "TBHAKM POCXETBTB".replace(" ", "")))
    v = v.translate(str.maketrans("＜＞ＴＢＤＯＡ／Ｎ（）–", "<>TBDOA/N()\u2013"))
    return v.strip("。．.，,；;：:、 ")


def _placeholder_problems(text):
    problems = []
    for field in STRICT_FIELDS:
        value = _field_value(text, field)
        if not value:
            continue
        first = _norm_placeholder(value.splitlines()[0])
        first = re.sub(r"^[-*]\s*" + re.escape(field) + r"[:：]\s*", "", first)
        head_word = re.split(r"[（(\s]", first)[0]
        lines = [_norm_placeholder(x) for x in value.splitlines()]
        bare = first.strip("()[]【】{}<>《》「」『』\"\'“”‘’ ")
        if not bare:
            bare = first
        segments = re.split(r"[^0-9A-Za-z\u4e00-\u9fff]+", bare)
        joined = "".join(segments)
        if first.upper() in PLACEHOLDER_VALUES or first.upper() in ("NA", "\u2013") \
                or re.match(r"^(待填|待补|占位|TBD|TODO)", bare, re.I) \
                or any(re.match(r"^(待填|待补|占位|未知|待定|待核实|未填|待完善|稍后|延后|之后|见附件|详见|群聊|见上|见下|同上|暂缺|留白)", seg, re.I)
                       for seg in segments if seg) \
                or re.match(r"^(待填|待补|TBD|TODO|TBC|pending)$", joined, re.I) \
                or any(seg.upper() in ("TBD", "TBC") for seg in segments) \
                or any(any(w in seg for w in ("之后", "延后", "稍后")) for seg in segments) \
                or "${" in first or "{{" in first \
                or bare.upper() in PLACEHOLDER_VALUES or bare in ("---", "--", "……", "。。。") \
                or any(re.match(r"^(待填|待补|待定|延后|稍后|之后|见上|见下|TBD|TODO|NA|N/A|未知|无|-|—)",
                                x.strip("()[]【】{}<>《》「」 \"'"), re.I)
                       for x in lines[1:] if x) \
                or (value.strip() and not first) \
                or (head_word.upper() in PLACEHOLDER_VALUES and len(first) <= 12) \
                or re.fullmatch(r"<[^>]+>", first) \
                or re.search(r"<[^>]{0,40}(填|成员名|YYYY|SHA|日期|结果)[^>]{0,40}>", first):
            problems.append(f"{field} 是占位值 {first!r}，须填实值")
    head = _field_value(text, "基线 head")
    sha = re.search(r"\b[0-9a-f]{7,40}\b", head or "")
    if head and (not sha or sha.group(0).isdigit()
                 or sha.group(0) in ("deadbeef", "0000000", "facefeed", "cafebabe")
                 or "待填" in head or "待补" in head or "TODO" in head.upper() or "TBD" in head.upper()) \
            and "非代码" not in head and "无基线" not in head:
        problems.append("基线 head 须含 7-40 位 SHA 或明写非代码/无基线")
    return problems

def check(text: str) -> list[str]:
    missing = _placeholder_problems(text)
    for field in REQUIRED:
        if not _field_value(text, field):
            missing.append(field)
    for heading in HEADINGS:
        if heading not in text:
            missing.append(heading)
    for line in text.splitlines():
        if re.search(r"(之后|以后|此后|其后|往后|然后|随后|下一步|接下来)[，。；;、]?", line) and not re.match(r"\s*S\d", line) and "范围" not in line and "判断" not in line and "原话" not in line:
            if re.search(r"(迁移|部署|删除|更新|生产)", line):
                missing.append("续行藏任务：" + line.strip()[:40])
    in_scope = False
    for line in text.splitlines():
        if "范围与不做" in line: in_scope = True; continue
        if in_scope and line.startswith("## "): in_scope = False
        if in_scope and line.strip() and not re.match(r"\s*S\d", line) and re.search(r"(迁移|部署|删除|更新|生产|数据库)", line):
            missing.append("裸续行藏任务：" + line.strip()[:40])
    quota = _field_value(text, "额度快照")
    if quota:
        missing.extend(_quota_problems(quota))
    route = _field_value(text, "结论贴回路径")
    if route:
        if "自贴原话" not in route and "代贴原话" not in route:
            missing.append("结论贴回路径须二选一写明「自贴原话」或「代贴原话」")
        if "先贴原话" not in route and "原话先于" not in route:
            missing.append("结论贴回路径须写明先贴原话、调度者判断在后")
        if "直接回复" in route and "原话" not in route:
            missing.append("不许只写「直接回复」，原话必须有落点")
    return missing


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法: swarm-brief-check.py <简报文件>（工作目录内的相对路径）")
        sys.exit(2)
    # 路径穿越防护：只接受工作目录内的相对路径，拒绝绝对路径与 ..
    rel = sys.argv[1]
    parts = rel.replace("\\", "/").split("/")
    if "\x00" in rel or os.path.isabs(rel) or ".." in parts:
        print("简报路径只接受工作目录内的相对路径")
        sys.exit(2)
    base = os.path.realpath(os.getcwd())
    brief = os.path.realpath(os.path.join(base, *parts))
    prefix = base if base.endswith(os.sep) else base + os.sep
    if not brief.startswith(prefix) or not os.path.isfile(brief):
        print("简报文件不存在或不是普通文件")
        sys.exit(2)
    with open(brief, encoding="utf-8") as f:
        missing = check(f.read())
    total = len(REQUIRED) + len(HEADINGS)
    if missing:
        print("简报不合格：" + "；".join(missing))
        sys.exit(1)
    print("简报字段齐全（%d/%d），原话贴回路径合规" % (total, total))
