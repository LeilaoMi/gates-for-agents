#!/usr/bin/env python3
"""等齐门：多 agent 审查名册全集登记，结论没齐不许汇总裁决。

状态文件 ~/.gates-for-agents/wait-all/<task>.json：{roster, received, waivers}
用法：
  wait-all-gate.py init <task> 名1,名2,...     # 登记全集
  wait-all-gate.py add <task> <名>             # 记一份结论到齐
  wait-all-gate.py waive <task> <名> <理由>    # 超时豁免留痕
  wait-all-gate.py report <task>               # 没齐退出 1 并列缺谁
"""
import json
import os
import re
import sys

DIR = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/wait-all")


TASK_RE = re.compile(r"[A-Za-z0-9_-]+")


def _path(task):
    # 任务名拼进状态文件路径：只许字母数字-_，防 ../ 路径遍历
    # 写到状态目录之外（init/add/waive/report 全口径校验）。
    if not TASK_RE.fullmatch(task or ""):
        raise ValueError(f"任务名非法：{task!r}（只许字母数字-_）")
    return os.path.join(DIR, task + ".json")


def _load(task):
    with open(_path(task), encoding="utf-8") as f:
        return json.load(f)


def _save(task, state):
    os.makedirs(DIR, exist_ok=True)
    with open(_path(task), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)


def missing(state):
    done = set(state["received"]) | set(state["waivers"])
    return [n for n in state["roster"] if n not in done]


def main():
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, task = sys.argv[1], sys.argv[2]
    if cmd not in ("init", "add", "waive", "report"):
        print(__doc__, file=sys.stderr)
        return 2
    if cmd in ("init", "add") and len(sys.argv) < 4 or \
            cmd == "waive" and len(sys.argv) < 5:
        print(__doc__, file=sys.stderr)
        return 2
    if not TASK_RE.fullmatch(task):
        print("拦下：任务名只许字母数字-_"); return 1
    if cmd == "init":
        if os.path.exists(_path(task)):
            print(f"拦下：{task} 已登记，init 不许收缩/重置名册"); return 1
        roster = [n.strip() for n in sys.argv[3].split(",") if n.strip()]
        _save(task, {"roster": roster, "received": {}, "waivers": {}})
        print(f"wait-all-gate: {task} 名册 {len(roster)} 名已登记")
        return 0
    try:
        state = _load(task)
    except (OSError, ValueError) as e:
        print(f"拦下：任务 {task} 状态读不了（未登记或文件损坏）：{e}")
        return 1
    if cmd == "add":
        if sys.argv[3] not in state["roster"]:
            print(f"拦下：{sys.argv[3]} 不在名册"); return 1
        state["received"][sys.argv[3]] = True
    elif cmd == "waive":
        if sys.argv[3] not in state["roster"] or len(sys.argv[4].strip()) < 4:
            print("拦下：豁免对象须在名册且理由至少 4 字"); return 1
        if len(state["waivers"]) >= max(1, len(state["roster"]) // 2):
            print("拦下：豁免已达名册半数，不许全员豁免"); return 1
        state["waivers"][sys.argv[3]] = sys.argv[4]
    elif cmd == "report":
        miss = missing(state)
        print(f"wait-all-gate: {task} 到齐 {len(state['received'])}+豁免 {len(state['waivers'])}"
              f"/{len(state['roster'])}，缺 {miss}")
        return 1 if miss else 0
    _save(task, state)
    miss = missing(state)
    print(f"wait-all-gate: {task} 还缺 {miss}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
