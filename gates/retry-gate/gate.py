#!/usr/bin/env python3
"""重试门：同一命令同参数原样重跑超限拦截，逼换方法。

账本 ~/.gates-for-agents/retry-ledger.jsonl，每行 {ts, hash, cmd}；
超 1MB 轮转只丢窗口外记录，窗口内历史全保留；账本损坏/非普通文件拦截。
配置（可选键，缺配置文件用默认值，文件损坏 fail-closed）：
  retry_window_seconds（默认 3600）、retry_limit（默认 2，窗口内原样
  重跑达到该次数后拦截）、retry_changed_limit（默认 3，带新变量重试上限）。
用法：retry-gate.py check "<命令>"   # 记录一次尝试；1 小时内同命令第 3 次起拦截
      retry-gate.py check "<命令>" --changed "换了什么变量"  # 有新变量放行并记账
"""
import hashlib
import json
import math
import os
import sys
import time

LEDGER = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/retry-ledger.jsonl")
DEFAULT_WINDOW = 3600
DEFAULT_LIMIT = 2
DEFAULT_CHANGED_LIMIT = 3
# 兼容旧引用名；真实阈值以 config 可选键为准，检查时现读。
WINDOW = DEFAULT_WINDOW
LIMIT = DEFAULT_LIMIT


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


def _thresholds(cfg=None):
    cfg = _optional_cfg() if cfg is None else cfg
    window = cfg.get("retry_window_seconds", DEFAULT_WINDOW)
    limit = cfg.get("retry_limit", DEFAULT_LIMIT)
    changed_limit = cfg.get("retry_changed_limit", DEFAULT_CHANGED_LIMIT)
    for name, value in (("retry_window_seconds", window),
                        ("retry_limit", limit),
                        ("retry_changed_limit", changed_limit)):
        if not isinstance(value, (int, float)) \
                or isinstance(value, bool) or not math.isfinite(value) \
                or value <= 0:
            raise SystemExit(
                f"retry-gate 拦截：{name} 须为正数，实得 {value!r}")
    return window, limit, changed_limit


def check(cmd, changed=None, ledger=LEDGER, now=None):
    window, limit, changed_limit = _thresholds()
    now = time.time() if now is None else now
    if not isinstance(now, (int, float)) or isinstance(now, bool) \
            or not math.isfinite(now):
        return "拦下：当前时间非法，账本计数不可信。"
    if changed is not None and len(changed.strip()) < 4:
        return "拦下：--changed 说明至少 4 字，写清换了什么变量。"
    norm = " ".join(cmd.lower().split())
    h = hashlib.sha256(norm.encode()).hexdigest()[:16]
    records = []
    if os.path.lexists(ledger):
        if not os.path.isfile(ledger):
            return "拦下：重试账本不是普通文件，计数不可信，先修复账本。"
        try:
            with open(ledger, encoding="utf-8") as fh:
                lines = fh.readlines()
        except OSError as e:
            return f"拦下：重试账本读不了（{e}），计数不可信。"
        for line in lines:
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except Exception:
                return "拦下：重试账本有损坏记录，计数不可信，先修复账本。"
            if not isinstance(r, dict) \
                    or not isinstance(r.get("hash"), str) \
                    or not isinstance(r.get("ts"), (int, float)) \
                    or isinstance(r.get("ts"), bool) \
                    or not math.isfinite(r["ts"]):
                return "拦下：重试账本有非法记录，计数不可信，先修复账本。"
            records.append(r)
    def in_window(r):
        return now - r["ts"] < window
    recent = [r for r in records
              if r["hash"] == h and in_window(r) and not r.get("changed")]
    try:
        os.makedirs(os.path.dirname(ledger) or ".", exist_ok=True)
        if os.path.isfile(ledger) and os.path.getsize(ledger) > 1_000_000:
            # 轮转只丢窗口外记录，窗口内历史全保留，不许借轮转洗掉计数
            kept = [r for r in records if in_window(r)]
            tmp = ledger + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                for r in kept:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            os.replace(tmp, ledger)
            records = kept
        current = {"ts": now, "hash": h, "cmd": cmd[:200],
                   "changed": changed}
        with open(ledger, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(current, ensure_ascii=False) + "\n")
    except OSError as e:
        return f"拦下：重试账本写不了（{e}），计数不可信。"
    changed_recent = [r for r in records + [current]
                      if r["hash"] == h and in_window(r) and r.get("changed")]
    if changed and len(changed_recent) >= changed_limit:
        return (f"拦下：同一命令窗口内已带新变量重试 {changed_limit} 次，"
                "停下来换路径或报负责人。")
    if len(recent) >= limit and not changed:
        return f"拦下：同一命令窗口内已跑 {len(recent)} 次，原样重跑不放行；换证据/工具/路径后带 --changed 说明新变量。"
    return None


def main():
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(sys.argv) < 3 or sys.argv[1] != "check":
        print(__doc__)
        return 2
    changed = None
    if len(sys.argv) == 5 and sys.argv[3] == "--changed":
        changed = sys.argv[4]
    elif len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    blocked = check(sys.argv[2], changed)
    print(blocked or "retry-gate: 放行")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
