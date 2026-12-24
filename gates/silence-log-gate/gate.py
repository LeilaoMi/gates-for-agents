#!/usr/bin/env python3
"""silence-log-gate: watcher 日志静默三分类门。

报 quiet/empty/no-change 必须分清真空 / 取数失败 / 无对象。
- result 词表封闭（fail-closed）：
  quiet 类 {quiet, empty, no-change}，non-quiet 类
  {error, failed, changed, found, alert}。词表外一律记 bad 违规，
  含中文「无异常」、no_change、ok，不许默认 non_quiet 放行。
  新增 result 词须先改本词表，不许日志先行。
- result 为 quiet 类时 reason 必填且 ∈
  {true-empty, fetch-failed, no-target}
- reason=true-empty 时 probe 必填，probe.known_item 须非空字符串且
  probe.result == "found"（同路径已知件探针引得到，才算真安静）
- reason=fetch-failed 却记 result=quiet 是把取数失败洗成无异常，违规
  （应记 result=error 之类）
- quiet 类且 count>0 自相矛盾，违规；quiet 类 count 在场时须为
  非负整数，"3"/true/NaN/[3]/-1 等类型混淆一律违规；
  probe.known_item 须有可见内容，零宽/纯空白填充违规
- 坏 JSON / 重复 JSON 键 / 非对象 / 缺 result 一律违规（fail-closed）；
  空输入（0 行）违规，不许以没数据冒充无异常

用法: silence-log-gate.py <log.jsonl> [...]   无参数读 stdin
      silence-log-gate.py --self-test
退出码: 0 全过 / 1 有违规 / 2 用法错误
"""
import json
import re
import sys
import tempfile
from pathlib import Path

ZERO_WIDTH = re.compile(r"[​‌‍﻿\s]")

QUIET_RESULTS = {"quiet", "empty", "no-change"}
NON_QUIET_RESULTS = {"error", "failed", "changed", "found", "alert"}
REASONS = {"true-empty", "fetch-failed", "no-target"}


def no_dupes(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate key: {k}")
        obj[k] = v
    return obj


def check_lines(lines, source):
    """Return (violations, counts). counts 分解之和 = 总行数（非空行）。"""
    violations = []
    counts = {"total": 0, "quiet": 0, "non_quiet": 0, "bad": 0}
    for lineno, raw in enumerate(lines, 1):
        if not raw.strip():
            continue
        counts["total"] += 1
        try:
            row = json.loads(raw, object_pairs_hook=no_dupes)
        except (json.JSONDecodeError, ValueError) as e:
            violations.append(f"{source}:{lineno} 不是合法 JSON 或重复键（{e}）")
            counts["bad"] += 1
            continue
        if not isinstance(row, dict) or not isinstance(row.get("result"), str):
            violations.append(f"{source}:{lineno} 缺 result 字段")
            counts["bad"] += 1
            continue
        result = row["result"].strip().lower()
        if result in NON_QUIET_RESULTS:
            counts["non_quiet"] += 1
            continue
        if result not in QUIET_RESULTS:
            violations.append(
                f"{source}:{lineno} result={row['result']!r} 不在封闭词表内"
                "（quiet/empty/no-change/error/failed/changed/found/alert），"
                "新增词须先改词表")
            counts["bad"] += 1
            continue
        counts["quiet"] += 1
        if "count" in row:
            count = row["count"]
            if (isinstance(count, bool) or not isinstance(count, int)
                    or count < 0):
                violations.append(
                    f"{source}:{lineno} result={result} 的 count 须非负整数，"
                    f"实得 {count!r}")
            elif count > 0:
                violations.append(
                    f"{source}:{lineno} result={result} 却 count={count}，"
                    "自相矛盾")
        reason = row.get("reason")
        if not isinstance(reason, str) or reason not in REASONS:
            violations.append(
                f"{source}:{lineno} result={result} 缺 reason 三分类"
                f"（true-empty/fetch-failed/no-target），实得 {reason!r}")
            continue
        if reason == "fetch-failed":
            violations.append(
                f"{source}:{lineno} 取数失败不得记 result={result}，应记错误")
        if reason == "true-empty":
            probe = row.get("probe")
            probe_ok = (isinstance(probe, dict)
                        and isinstance(probe.get("known_item"), str)
                        and bool(ZERO_WIDTH.sub("", probe["known_item"]))
                        and probe.get("result") == "found")
            if not probe_ok:
                violations.append(
                    f"{source}:{lineno} true-empty 缺已知件探针或探针未引到"
                    "（probe.known_item 须非空且 probe.result 须为 found）")
    if counts["total"] == 0:
        violations.append(f"{source} 空输入（0 行），不许以没数据冒充无异常")
    return violations, counts


def run(paths):
    all_violations = []
    totals = {"total": 0, "quiet": 0, "non_quiet": 0, "bad": 0}
    # 流式逐行扫，不整读入内存；非 UTF-8/IO 错误干净退出 2，不抛回溯
    sources = [("<stdin>", None)] if not paths else [(p, p) for p in paths]
    for source, p in sources:
        try:
            if p is None:
                violations, counts = check_lines(sys.stdin, source)
            else:
                path = Path(p).expanduser()
                if not path.is_file():
                    print(f"silence-log-gate: {p} 不存在或不是文件",
                          file=sys.stderr)
                    return 2
                with open(path, encoding="utf-8") as f:
                    violations, counts = check_lines(f, source)
        except (OSError, UnicodeDecodeError) as e:
            print(f"silence-log-gate: {source} 读不了（{e}）",
                  file=sys.stderr)
            return 2
        all_violations.extend(violations)
        for k in totals:
            totals[k] += counts[k]
    for v in all_violations:
        print(v)
    print(f"silence-log-gate: total={totals['total']} "
          f"quiet={totals['quiet']} non_quiet={totals['non_quiet']} "
          f"bad={totals['bad']} violations={len(all_violations)}")
    if totals["quiet"] + totals["non_quiet"] + totals["bad"] \
            != totals["total"]:
        print("silence-log-gate: 计数分解对不上总数，判违规",
              file=sys.stderr)
        return 1
    return 1 if all_violations else 0


GOOD = [
    '{"result": "quiet", "reason": "true-empty", "probe": {"known_item": "x", "result": "found"}}',
    '{"result": "no-change", "reason": "no-target"}',
    '{"result": "error", "reason": "fetch-failed"}',
    '{"result": "changed", "count": 3}',
]
BAD_CASES = [
    ('quiet 无 reason', ['{"result": "quiet"}']),
    ('quiet reason 拼错', ['{"result": "quiet", "reason": "true_empty"}']),
    ('true-empty 无探针', ['{"result": "empty", "reason": "true-empty"}']),
    ('true-empty 探针没引到',
     ['{"result": "empty", "reason": "true-empty", "probe": {"result": "missing"}}']),
    ('fetch-failed 洗成 quiet',
     ['{"result": "quiet", "reason": "fetch-failed"}']),
    ('坏 JSON', ['{not json']),
    ('缺 result', ['{"reason": "no-target"}']),
    # 词表封闭，词表外记 bad
    ('result 中文无异常不在词表', ['{"result": "无异常"}']),
    ('result no_change 不在词表', ['{"result": "no_change"}']),
    ('result ok 不在词表', ['{"result": "ok"}']),
    # 重复键 / 空输入 / probe known_item
    ('重复 JSON 键', ['{"result": "error", "result": "quiet"}']),
    ('空输入 0 行', []),
    ('probe 缺 known_item',
     ['{"result": "quiet", "reason": "true-empty", "probe": {"result": "found"}}']),
    ('probe known_item 空串',
     ['{"result": "quiet", "reason": "true-empty",'
      ' "probe": {"known_item": "  ", "result": "found"}}']),
    # 便宜项: quiet 且 count>0
    ('quiet 且 count>0 自相矛盾',
     ['{"result": "quiet", "reason": "no-target", "count": 3}']),
    # count 类型混淆 / known_item 零宽
    ('quiet count 字符串',
     ['{"result": "quiet", "reason": "no-target", "count": "3"}']),
    ('quiet count 布尔',
     ['{"result": "quiet", "reason": "no-target", "count": true}']),
    ('quiet count NaN',
     ['{"result": "quiet", "reason": "no-target", "count": NaN}']),
    ('quiet count 数组',
     ['{"result": "quiet", "reason": "no-target", "count": [3]}']),
    ('quiet count 负数',
     ['{"result": "quiet", "reason": "no-target", "count": -1}']),
    ('probe known_item 零宽',
     ['{"result": "quiet", "reason": "true-empty",'
      ' "probe": {"known_item": "​", "result": "found"}}']),
    # reason 类型混淆（不可哈希类型不得抛回溯终止扫描）
    ('quiet reason 数组', ['{"result": "quiet", "reason": []}']),
    ('quiet reason 对象', ['{"result": "quiet", "reason": {}}']),
    ('quiet reason 数字', ['{"result": "quiet", "reason": 1}']),
]


def self_test():
    fails = 0
    with tempfile.TemporaryDirectory() as td:
        good = Path(td) / "good.jsonl"
        good.write_text("\n".join(GOOD) + "\n", encoding="utf-8")
        code = run([str(good)])
        ok = code == 0
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} 好样本: want exit 0, got {code}")
        for name, lines in BAD_CASES:
            bad = Path(td) / "bad.jsonl"
            bad.write_text("\n".join(lines) + "\n", encoding="utf-8")
            code = run([str(bad)])
            ok = code == 1
            fails += 0 if ok else 1
            print(f"{'PASS' if ok else 'FAIL'} {name}: want exit 1, got {code}")
    total = 1 + len(BAD_CASES)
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
    sys.exit(run(args))
