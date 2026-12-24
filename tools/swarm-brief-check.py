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
import re
import os
import sys

REQUIRED = [
    "标签", "任务 ID", "分级",
    "路由卡-契约变化", "路由卡-独立切片", "路由卡-共享状态冲突", "路由卡-爆炸半径",
    "名单", "基线 head", "目标", "范围与不做", "完成标准", "深度必查",
    "状态表", "首轮锁定", "证据格式", "阅读游标", "价值验证日期", "脱敏确认", "结论贴回路径",
]
HEADINGS = ["严重度定义", "固定检查"]


def _field_value(text, field):
    m = re.search(
        rf"^[ \t]*(?:[-*][ \t]*)?{re.escape(field)}[：:][ \t]*(\S.*)?$",
        text, re.M,
    )
    return (m.group(1) or "").strip() if m else None


def check(text: str) -> list[str]:
    missing = []
    for field in REQUIRED:
        if not _field_value(text, field):
            missing.append(field)
    for heading in HEADINGS:
        if heading not in text:
            missing.append(heading)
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
