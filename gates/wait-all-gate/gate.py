#!/usr/bin/env python3
"""等齐门：多 agent 审查名册全集登记，结论没齐不许汇总裁决。

状态文件 ~/.gates-for-agents/wait-all/<task>.json：{roster, received, waivers}
用法：
  wait-all-gate.py init <task> 名1,名2,...     # 登记全集
  wait-all-gate.py add <task> <名>             # 记一份结论到齐
  wait-all-gate.py waive <task> <名> <理由>    # 超时豁免留痕
  wait-all-gate.py report <task>               # 没齐退出 1 并列缺谁

豁免数不许达名册半数（严格小于半数）：4 人名册至多豁免 1 人，
2 人/1 人名册不许豁免任何人。空名册/重复名 init 拦截。状态文件
结构严格校验（对象、roster 非空字符串数组、received/waivers 为
对象且键在名册内、豁免未达半数），损坏/类型混淆干净退出 1，
不抛回溯、不按字符串成员判断放行。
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


def _validate(state):
    """状态结构严格校验；不合规 raise ValueError（干净退出 1）。"""
    if not isinstance(state, dict):
        raise ValueError(f"状态须为 JSON 对象，实得 {type(state).__name__}")
    roster = state.get("roster")
    if (not isinstance(roster, list) or not roster
            or any(not isinstance(n, str) or not n.strip() for n in roster)
            or len(set(roster)) != len(roster)):
        raise ValueError(f"roster 须为非空不重复字符串数组，实得 {roster!r}")
    for key in ("received", "waivers"):
        value = state.get(key)
        if not isinstance(value, dict):
            raise ValueError(f"{key} 须为对象，实得 {value!r}")
        outside = [n for n in value if n not in roster]
        if outside:
            raise ValueError(f"{key} 含名册外成员 {outside}")
    if any(v is not True for v in state["received"].values()):
        raise ValueError("received 值须为 true")
    if any(not isinstance(v, str) or len(v.strip()) < 4
           for v in state["waivers"].values()):
        raise ValueError("waivers 理由须为至少 4 字字符串")
    overlap = set(state["received"]) & set(state["waivers"])
    if overlap:
        raise ValueError(f"成员同时记到齐与豁免 {sorted(overlap)}")
    if 2 * len(state["waivers"]) >= len(roster) and state["waivers"]:
        raise ValueError(
            f"豁免 {len(state['waivers'])} 已达名册 {len(roster)} 半数")
    return state


def _load(task):
    path = _path(task)
    if not os.path.isfile(path):
        raise ValueError(f"状态文件不存在或不是普通文件 {path}")
    with open(path, encoding="utf-8") as f:
        return _validate(json.load(f))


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
        if not roster:
            print("拦下：名册为空，空名册不许登记跳过等齐约束"); return 1
        if len(set(roster)) != len(roster):
            print("拦下：名册有重复名"); return 1
        try:
            _save(task, {"roster": roster, "received": {}, "waivers": {}})
        except OSError as e:
            print(f"拦下：状态写不了：{e}"); return 1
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
        # 豁免后结论真到了：豁免转到齐，不留同时在两边的状态
        state["waivers"].pop(sys.argv[3], None)
        state["received"][sys.argv[3]] = True
    elif cmd == "waive":
        if sys.argv[3] not in state["roster"] or len(sys.argv[4].strip()) < 4:
            print("拦下：豁免对象须在名册且理由至少 4 字"); return 1
        if sys.argv[3] in state["received"]:
            print("拦下：该成员结论已到齐，不许再记豁免"); return 1
        # 豁免数不许达半数：新增后须严格小于名册半数
        # （4 人至多 1、3 人至多 1、2 人/1 人一个都不许）
        new_waivers = len(state["waivers"]) + (
            0 if sys.argv[3] in state["waivers"] else 1)
        if 2 * new_waivers >= len(state["roster"]):
            print("拦下：豁免将达名册半数，不许达半数豁免"); return 1
        state["waivers"][sys.argv[3]] = sys.argv[4]
    elif cmd == "report":
        miss = missing(state)
        print(f"wait-all-gate: {task} 到齐 {len(state['received'])}+豁免 {len(state['waivers'])}"
              f"/{len(state['roster'])}，缺 {miss}")
        return 1 if miss else 0
    try:
        _save(task, state)
    except OSError as e:
        print(f"拦下：状态写不了：{e}"); return 1
    miss = missing(state)
    print(f"wait-all-gate: {task} 还缺 {miss}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
