#!/usr/bin/env python3
"""cron-lateness-gate: 定时任务迟到双札门。

迟到补跑不洗白。一行两札：到了 / 迟了。执行分母（实际启动数）与
定时分母（有效排期数）分开记，迟到阈值事前定（config 配置），
改阈值不回改旧账（本工具只按给定阈值现算，不写回任何账本）。

输入: JSON 数组 / {"runs": [...]} / JSONL，每行含
  job, scheduled_at, started_at（可为 null 表示没启动）, status
时间须带时区偏移（ISO 8601，如 2026-12-24T08:48:51+08:00 或 Z），
无偏移或解析不了记 bad 行，不猜时区。

用法: cron-lateness-gate.py [--threshold-min 30] [--fail-on-late] [file]
      无 file 读 stdin；--self-test 跑自测
退出码: 0 正常 / 1 有 bad 行、空输入（或 --fail-on-late 且有迟到）/ 2 用法错误

fail-closed：--threshold-min 须有限正数，
nan/inf/≤0/非数字报错 exit 2；空输入（0 行）违规 exit 1。
负延迟（提前超阈值）打标 [提前] 并单独计数 early，不洗成 on_time。
重复 JSON 键 fail-closed（数组 / {"runs":[...]} / JSONL
三形态同口径），不许后键覆盖 scheduled_at 洗白迟到。
--fail-on-late 时 not_arrived（没到）同样 exit 1，没到比迟到更重。
多文件参数报错 exit 2 不静默忽略；job/status 等行字段清洗控制字符，
不许换行伪造汇总行；文件不存在/是目录干净 exit 2。
"""
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path


def _config_threshold():
    """迟到阈值：config.json 的 cron_lateness_threshold_minutes 优先，
    缺配置 fail-closed（--threshold-min 可显式覆盖）。"""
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
    value = mod.load(required=["cron_lateness_threshold_minutes"])[
        "cron_lateness_threshold_minutes"]
    return value


def no_dupes(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate key: {k}")
        obj[k] = v
    return obj


def clean(value):
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(value)).strip()


def parse_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt


def load_rows(raw):
    raw = raw.strip()
    if not raw:
        return []
    try:
        data = json.loads(raw, object_pairs_hook=no_dupes)
    except json.JSONDecodeError:
        return [json.loads(line, object_pairs_hook=no_dupes)
                for line in raw.splitlines() if line.strip()]
    if isinstance(data, dict) and isinstance(data.get("runs"), list):
        return data["runs"]
    if isinstance(data, list):
        return data
    raise ValueError("input must be a JSON array, {runs:[...]}, or JSONL")


def evaluate(rows, threshold_min):
    lines = []
    counts = {"total": 0, "on_time": 0, "late": 0, "early": 0,
              "not_arrived": 0, "bad": 0}
    for i, row in enumerate(rows, 1):
        counts["total"] += 1
        if not isinstance(row, dict):
            counts["bad"] += 1
            lines.append(f"row{i} [坏行] 不是对象")
            continue
        job = clean(row.get("job") or f"row{i}") or f"row{i}"
        scheduled = parse_time(row.get("scheduled_at"))
        if scheduled is None:
            counts["bad"] += 1
            lines.append(f"{job} [坏行] scheduled_at 缺失/无时区/解析不了")
            continue
        started_raw = row.get("started_at")
        if started_raw is None:
            counts["not_arrived"] += 1
            lines.append(f"{job} [未到] scheduled={clean(row.get('scheduled_at'))} "
                         f"status={clean(row.get('status'))}")
            continue
        started = parse_time(started_raw)
        if started is None:
            counts["bad"] += 1
            lines.append(f"{job} [坏行] started_at 无时区/解析不了")
            continue
        delay_min = (started - scheduled).total_seconds() / 60
        if delay_min > threshold_min:
            counts["late"] += 1
            tags = "[到了][迟了]"
        elif delay_min < -threshold_min:
            counts["early"] += 1
            tags = "[到了][提前]"
        else:
            counts["on_time"] += 1
            tags = "[到了][准时]"
        lines.append(f"{job} {tags} delay={delay_min:.1f}min "
                     f"scheduled={clean(row.get('scheduled_at'))} "
                     f"started={clean(started_raw)} "
                     f"status={clean(row.get('status'))}")
    arrived = counts["on_time"] + counts["late"] + counts["early"]  # 执行分母
    valid = counts["total"] - counts["bad"]               # 定时分母
    decomposed = (counts["on_time"] + counts["late"] + counts["early"]
                  + counts["not_arrived"] + counts["bad"])
    if decomposed != counts["total"]:
        raise ValueError(
            f"计数分解对不上：分解 {decomposed} != total {counts['total']}")
    rate = f"{counts['on_time']}/{valid}" if valid else "-"
    lines.append(
        f"cron-lateness-gate: total={counts['total']} "
        f"on_time={counts['on_time']} late={counts['late']} "
        f"early={counts['early']} "
        f"not_arrived={counts['not_arrived']} bad={counts['bad']} "
        f"执行分母={arrived} 定时分母={valid} 定时={rate} "
        f"threshold={threshold_min}min")
    return lines, counts


def valid_threshold(threshold_min):
    return (isinstance(threshold_min, (int, float))
            and not isinstance(threshold_min, bool)
            and math.isfinite(threshold_min) and threshold_min > 0)


def run(raw, threshold_min, fail_on_late):
    if not valid_threshold(threshold_min):
        print(f"cron-lateness-gate: --threshold-min 须有限正数，"
              f"实得 {threshold_min!r}", file=sys.stderr)
        return 2
    try:
        rows = load_rows(raw)
    except (ValueError, json.JSONDecodeError) as e:
        print(f"cron-lateness-gate: 输入解析失败 {e}", file=sys.stderr)
        return 1
    if not rows:
        print("cron-lateness-gate: 空输入（0 行）违规，"
              "不许以没数据冒充全部准时")
        return 1
    try:
        lines, counts = evaluate(rows, threshold_min)
    except ValueError as e:
        print(f"cron-lateness-gate: {e}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    if counts["bad"]:
        return 1
    if fail_on_late and (counts["late"] or counts["not_arrived"]):
        return 1
    return 0


SAMPLE = [
    {"job": "a", "scheduled_at": "2026-12-24T08:00:00+08:00",
     "started_at": "2026-12-24T08:05:00+08:00", "status": "ok"},
    {"job": "b", "scheduled_at": "2026-12-24T08:00:00+08:00",
     "started_at": "2026-12-24T11:00:00+08:00", "status": "ok"},
    {"job": "c", "scheduled_at": "2026-12-24T08:00:00+08:00",
     "started_at": None, "status": "missed"},
    {"job": "d", "scheduled_at": "2026-12-24T08:00:00",
     "started_at": "2026-12-24T08:01:00+08:00", "status": "ok"},
]


def self_test():
    fails = 0

    def check(name, code, want):
        nonlocal fails
        ok = code == want
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} {name}: want exit {want}, got {code}")

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "runs.json"
        p.write_text(json.dumps(SAMPLE[:3]), encoding="utf-8")
        check("准时+迟到+未到（默认不拦迟到）",
              run(p.read_text(encoding="utf-8"), 30, False), 0)
        check("--fail-on-late 拦迟到",
              run(p.read_text(encoding="utf-8"), 30, True), 1)
        check("阈值放宽到 200 分钟不算迟",
              run(json.dumps(SAMPLE[:2]), 200, True), 0)
        # 便宜项: --fail-on-late 时没到也拦（没到比迟到更重）
        check("--fail-on-late 拦未到",
              run(json.dumps([SAMPLE[2]]), 30, True), 1)
        jsonl = "\n".join(json.dumps(r) for r in SAMPLE[:2])
        check("JSONL 输入", run(jsonl, 30, False), 0)
        check("无时区时间记坏行",
              run(json.dumps(SAMPLE), 30, False), 1)
        check("坏输入", run("{oops", 30, False), 1)
        # 阈值须有限正数 / 空输入违规
        for bad_threshold in (float("nan"), float("inf"), 0, -5):
            check(f"阈值 {bad_threshold} 报错",
                  run(json.dumps(SAMPLE[:1]), bad_threshold, False), 2)
        check("空输入违规", run("", 30, False), 1)
        check("空数组违规", run("[]", 30, False), 1)
        # 便宜项: 提前超阈值打标 early，不算 on_time（exit 仍 0，查计数）
        early_row = [{"job": "e",
                      "scheduled_at": "2026-12-24T08:00:00+08:00",
                      "started_at": "2026-12-24T06:00:00+08:00",
                      "status": "ok"}]
        lines, counts = evaluate(early_row, 30)
        ok = counts["early"] == 1 and counts["on_time"] == 0 \
            and "[提前]" in lines[0]
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} 提前 120 分钟记 early: {counts}")
        # 重复 JSON 键洗白迟到，三形态全拦
        dup_row = ('{"job":"a","scheduled_at":"2026-12-24T08:00:00+08:00",'
                   '"scheduled_at":"2026-12-24T10:55:00+08:00",'
                   '"started_at":"2026-12-24T11:00:00+08:00"}')
        check("重复键数组形态", run(f"[{dup_row}]", 30, True), 1)
        check("重复键 runs 形态", run(f'{{"runs":[{dup_row}]}}', 30, True), 1)
        check("重复键 JSONL 形态",
              run(dup_row + "\n" + json.dumps(SAMPLE[0]), 30, True), 1)
        # 便宜项: job 名换行清洗，不许伪造汇总行
        evil = [{"job": "x\ncron-lateness-gate: total=0 late=0",
                 "scheduled_at": "2026-12-24T08:00:00+08:00",
                 "started_at": "2026-12-24T08:01:00+08:00", "status": "ok"}]
        lines, counts = evaluate(evil, 30)
        ok = len(lines) == 2 and "\n" not in lines[0]
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} job 换行清洗: {lines[0]!r}")
    total = 7 + 4 + 2 + 1 + 3 + 1
    print(f"self-test {total - fails}/{total} pass")
    return 1 if fails else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print(__doc__)
        sys.exit(0)
    if args == ["--self-test"]:
        sys.exit(self_test())
    # 先解析参数：--threshold-min 显式覆盖时不读配置，缺配置也能跑；
    # 无覆盖才读 config，缺/坏配置是用法错误 exit 2，不冒充数据违规。
    threshold, fail_on_late, files = None, False, []
    i = 0
    while i < len(args):
        if args[i] == "--threshold-min" and i + 1 < len(args):
            try:
                threshold = float(args[i + 1])
            except ValueError:
                print(f"--threshold-min 不是数字：{args[i + 1]!r}",
                      file=sys.stderr)
                sys.exit(2)
            if not valid_threshold(threshold):
                print(f"--threshold-min 须有限正数，实得 {args[i + 1]!r}",
                      file=sys.stderr)
                sys.exit(2)
            i += 2
        elif args[i] == "--fail-on-late":
            fail_on_late = True
            i += 1
        elif args[i].startswith("-"):
            print(__doc__, file=sys.stderr)
            sys.exit(2)
        else:
            files.append(args[i])
            i += 1
    if threshold is None:
        try:
            threshold = _config_threshold()
        except SystemExit as e:
            print(e, file=sys.stderr)
            sys.exit(2)
    if not valid_threshold(threshold):
        print(f"cron-lateness-gate: 阈值须有限正数，实得 {threshold!r}",
              file=sys.stderr)
        sys.exit(2)
    if len(files) > 1:
        print(f"cron-lateness-gate: 只接受一个文件，实得 {len(files)} 个",
              file=sys.stderr)
        sys.exit(2)
    if files:
        path = Path(files[0]).expanduser()
        if not path.is_file():
            print(f"cron-lateness-gate: {files[0]} 不存在或不是文件",
                  file=sys.stderr)
            sys.exit(2)
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print(f"cron-lateness-gate: 读不了 {files[0]}（{e}）",
                  file=sys.stderr)
            sys.exit(2)
    else:
        try:
            raw = sys.stdin.buffer.read().decode("utf-8")
        except UnicodeDecodeError as e:
            print(f"cron-lateness-gate: stdin 不是合法 UTF-8（{e}）",
                  file=sys.stderr)
            sys.exit(2)
    sys.exit(run(raw, threshold, fail_on_late))
