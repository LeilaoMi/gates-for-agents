#!/usr/bin/env python3
"""生产写快照门：生产写操作前必须有新鲜的线上快照。

用法（库）：assert_fresh_snapshot(name) / save_snapshot(name, payload, source)
- 写前先 GET 线上现行值，save_snapshot 落盘带时间戳与 payload 的 sha256。
- assert_fresh_snapshot 在快照缺失/过期/摘要重算对不上时抛 SystemExit，
  写操作不得继续。摘要校验：存盘的 payload_sha256 必须等于现算
  sha256(json.dumps(payload, sort_keys=True))，改 payload 不改哈希即拦截。
- 最大年龄从仓库根 config.json 的 prod_snapshot_max_age_seconds 读，
  缺配置 fail-closed 报错；调用方传的 max_age 只能收紧不能放宽。
快照目录 ~/.gates-for-agents/snapshots/，只存配置结构，不存凭据。
CLI：gate.py --help / gate.py check <name>（新鲜 exit 0，否则 exit 1）
"""
import hashlib
import json
import math
import os
import re
import sys
import time

SNAP_DIR = os.path.expanduser(
    os.environ.get("GATES_HOME", "~/.gates-for-agents") + "/snapshots")


def _load_gate_config(required=("prod_snapshot_max_age_seconds",)):
    """把仓库根加入 sys.path 后动态 import 根 config.py（模块名就是 config）。"""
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
    return mod.load(required=list(required))


def max_age_seconds():
    value = _load_gate_config()["prod_snapshot_max_age_seconds"]
    if not isinstance(value, (int, float)) or isinstance(value, bool) \
            or not math.isfinite(value) or value <= 0:
        raise SystemExit("prod-gate 拦截：prod_snapshot_max_age_seconds "
                         f"须为正数，实得 {value!r}")
    return value


# 兼容旧引用名；真实阈值以 config 为准，assert 时现读。
MAX_AGE = None


def _path(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise SystemExit(f"prod-gate 拦截：快照名非法 {name!r}")
    return os.path.join(SNAP_DIR, name + ".json")


def _digest(payload):
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save_snapshot(name, payload, source=""):
    path = _path(name)
    if os.path.lexists(path) and not os.path.isfile(path):
        raise SystemExit(f"prod-gate 拦截：快照路径不是普通文件 {path}")
    os.makedirs(SNAP_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": time.time(), "payload": payload,
                   "source": source, "payload_sha256": _digest(payload)},
                  f, ensure_ascii=False)
    return _path(name)


def assert_fresh_snapshot(name, max_age=None):
    cap = max_age_seconds()  # 缺配置先 fail-closed
    if max_age is not None:
        if not isinstance(max_age, (int, float)) \
                or isinstance(max_age, bool) \
                or not math.isfinite(max_age) or max_age <= 0:
            raise SystemExit(
                f"prod-gate 拦截：max_age 须为有限正数，实得 {max_age!r}")
        cap = min(cap, max_age)  # 调用方只能收紧
    path = _path(name)
    if not os.path.isfile(path):
        if os.path.lexists(path):
            raise SystemExit(
                f"prod-gate 拦截：快照 {name} 不是普通文件，重新取线上值")
        raise SystemExit(f"prod-gate 拦截：无线上快照 {name}，先 GET 线上现行值再写")
    try:
        with open(path, encoding="utf-8") as f:
            snap = json.load(f)
        if not isinstance(snap, dict) or not snap.get("source") \
                or not snap.get("payload_sha256") or "payload" not in snap:
            raise SystemExit(f"prod-gate 拦截：快照 {name} 无来源/哈希/payload，"
                             "疑似伪造，重新取线上值")
        # 摘要重算校验：payload 被改而哈希未同步（或哈希伪造）即拦截
        if _digest(snap["payload"]) != snap["payload_sha256"]:
            raise SystemExit(f"prod-gate 拦截：快照 {name} payload_sha256 重算"
                             "对不上，疑似篡改，重新取线上值")
        fetched = snap["fetched_at"]
        if not isinstance(fetched, (int, float)) \
                or isinstance(fetched, bool) \
                or not math.isfinite(fetched):
            raise SystemExit(f"prod-gate 拦截：快照 {name} 时间戳非法，"
                             "重新取线上值")
    except SystemExit:
        raise
    except Exception:
        raise SystemExit(f"prod-gate 拦截：快照 {name} 结构损坏，重新取线上值")
    age = time.time() - fetched
    if age < 0:  # SPEC：时间在未来一律拦截，不留容差
        raise SystemExit(f"prod-gate 拦截：快照 {name} 时间在未来，疑似伪造，重新取线上值")
    if age > cap:
        raise SystemExit(f"prod-gate 拦截：快照 {name} 已 {int(age)} 秒，"
                         f"超过 {cap} 秒，重新取线上值")
    return age


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) == 2 and args[0] == "check":
        try:
            age = assert_fresh_snapshot(args[1])
        except SystemExit as e:
            print(e, file=sys.stderr)
            return 1
        print(f"prod-gate: 快照 {args[1]} 新鲜，age={int(age)}s")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
