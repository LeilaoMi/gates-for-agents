#!/usr/bin/env python3
"""生产写快照门（the owner 2026-12-24 定）：生产写操作前必须有 1 小时内的线上快照。

用法（库）：from prod_gate import assert_fresh_snapshot, save_snapshot
- 写前先 GET 线上现行值，save_snapshot(name, payload) 落盘带时间戳。
- assert_fresh_snapshot(name) 在快照缺失或超过 3600 秒时抛错，写操作不得继续。
快照目录 ~/.gates-for-agents/snapshots/，只存配置结构，不存凭据。
"""
import json
import os
import re
import time

SNAP_DIR = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/snapshots")
MAX_AGE = 3600


def _path(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise SystemExit(f"prod-gate 拦截：快照名非法 {name!r}")
    return os.path.join(SNAP_DIR, name + ".json")


def save_snapshot(name, payload, source=""):
    import hashlib
    os.makedirs(SNAP_DIR, exist_ok=True)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True,
                                       ensure_ascii=False).encode()).hexdigest()
    with open(_path(name), "w", encoding="utf-8") as f:
        json.dump({"fetched_at": time.time(), "payload": payload,
                   "source": source, "payload_sha256": digest}, f, ensure_ascii=False)
    return _path(name)


def assert_fresh_snapshot(name, max_age=MAX_AGE):
    path = _path(name)
    if not os.path.exists(path):
        raise SystemExit(f"prod-gate 拦截：无线上快照 {name}，先 GET 线上现行值再写")
    max_age = min(max_age, MAX_AGE)
    try:
        snap = json.load(open(path, encoding="utf-8"))
        if not snap.get("source") or not snap.get("payload_sha256"):
            raise SystemExit(f"prod-gate 拦截：快照 {name} 无来源/哈希，疑似伪造，重新取线上值")
        fetched = snap["fetched_at"]
        age = time.time() - float(fetched)
    except Exception:
        raise SystemExit(f"prod-gate 拦截：快照 {name} 结构损坏，重新取线上值")
    if age < -60:
        raise SystemExit(f"prod-gate 拦截：快照 {name} 时间在未来，疑似伪造，重新取线上值")
    if age > max_age:
        raise SystemExit(f"prod-gate 拦截：快照 {name} 已 {int(age)} 秒，超过 {max_age} 秒，重新取线上值")
    return age
