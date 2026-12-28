#!/usr/bin/env python3
"""README 门数对账：README 里手写的门数与 gates/ 目录实物机械核对。

防的类：加门/删门后 README 计数漂移（英文摘要、层级标题、配置分类
各写各的，分解和对不上总数）。本检查器从目录数门，从 README 解析
全部计数声明，逐项对账：
- 英文摘要 set of N mechanical guard gates
- N 道门里 A 道读配置、B 道不读；必填 X + 可选 Y = A，不读 Z = B
- 三类配置名单逐名计数，且并集恰为全部 gate 目录（不重不漏）
- 通用核心 C 道 + 多 agent 协作 M 道 = N，两张表行数与标题一致，
  表内链接并集恰为全部 gate 目录
任一声明缺失、解析不到、或对不上，exit 1 并逐项列出；不静默放行。

用法：python3 tools/check-readme-counts.py [仓库根目录]
退出码：0 对平 / 1 漂移或声明缺失 / 2 用法或 IO 错误。
"""
import os
import re
import sys


def _claim(pattern, text, label, problems):
    hits = [tuple(int(g) for g in m.groups())
            for m in re.finditer(pattern, text)]
    if not hits:
        problems.append(f"README 缺计数声明：{label}")
        return None
    if len(set(hits)) > 1:
        problems.append(f"README 计数声明互相冲突：{label} {sorted(set(hits))}")
        return None
    return hits[0]


def _config_list(text, label, problems):
    """取「**label N 道**...：名单。」一行，返回 (声明数, [名字])。"""
    hits = list(re.finditer(rf"\*\*{label} (\d+) 道\*\*[^：\n]*：([^\n]+)", text))
    if not hits:
        problems.append(f"README 缺配置名单：{label}")
        return None, []
    if len({(h.group(1), h.group(2).strip()) for h in hits}) > 1:
        problems.append(f"README 配置名单互相冲突：{label}")
        return None, []
    m = hits[0]
    names = []
    for part in m.group(2).rstrip("。").split("、"):
        name = re.sub(r"（[^）]*）", "", part).strip().strip("`")
        name = re.sub(r"\(.*$", "", name).strip()
        if name:
            names.append(name.split("（")[0].strip())
    # 可选配置行尾带 rule-ledger 另有可选键的补充句，不算名单项
    names = [n for n in names if re.fullmatch(r"[a-z0-9][a-z0-9\-]*", n)]
    return int(m.group(1)), names


def _layer_rows(text, heading, problems):
    hits = list(re.finditer(rf"### {heading}（(\d+) 道）(.*?)(?=\n### |\n## |\Z)",
                            text, re.S))
    if not hits:
        problems.append(f"README 缺层级小节：{heading}")
        return None, []
    if len(hits) > 1:
        problems.append(f"README 层级小节重复：{heading}")
        return None, []
    m = hits[0]
    rows = re.findall(r"\]\(gates/([a-z0-9\-]+)/SPEC\.md\)", m.group(2))
    return int(m.group(1)), rows


def check(root):
    problems = []
    gates_dir = os.path.join(root, "gates")
    readme_path = os.path.join(root, "README.md")
    if not os.path.isdir(gates_dir):
        return [f"gates 目录不存在：{gates_dir}"]
    dirs = sorted(d for d in os.listdir(gates_dir)
                  if not d.startswith(".")
                  and os.path.isdir(os.path.join(gates_dir, d)))
    for d in dirs:
        for need in ("SPEC.md", "gate.py", "test_gate.py"):
            if not os.path.isfile(os.path.join(gates_dir, d, need)):
                problems.append(f"gates/{d} 缺 {need}，空目录不算门")
    if not dirs:
        return ["gates 目录为空，没有门可数"]
    try:
        with open(readme_path, encoding="utf-8") as f:
            text = f.read()
        text = re.sub(r"```.*?```", "", text, flags=re.S)
    except OSError as e:
        return [f"README 读不了：{e}"]

    total = len(dirs)
    english = _claim(r"set of (\d+) mechanical guard gates", text,
                     "英文摘要门数", problems)
    if english and english[0] != total:
        problems.append(f"英文摘要门数 {english[0]} != gates 目录 {total}")
    cfg = _claim(r"(\d+) 道门里 (\d+) 道读配置、(\d+) 道不读", text,
                 "读/不读配置分解", problems)
    if cfg:
        n, read_cfg, no_cfg = cfg
        if n != total:
            problems.append(f"「{n} 道门」!= gates 目录 {total}")
        if read_cfg + no_cfg != n:
            problems.append(f"读配置 {read_cfg} + 不读 {no_cfg} != {n}")

    lists = {}
    for label in ("必填配置", "可选配置", "不读配置"):
        declared, names = _config_list(text, label, problems)
        lists[label] = names
        if declared is not None and declared != len(names):
            problems.append(f"{label} 声明 {declared} 道，名单实数 {len(names)}")
    if cfg:
        req = len(lists["必填配置"])
        opt = len(lists["可选配置"])
        if req + opt != cfg[1]:
            problems.append(f"必填 {req} + 可选 {opt} != 读配置 {cfg[1]}")
        if len(lists["不读配置"]) != cfg[2]:
            problems.append(
                f"不读配置名单 {len(lists['不读配置'])} != 声明 {cfg[2]}")
    listed = []
    for names in lists.values():
        for name in names:
            listed.append(name if name in dirs else name + "-gate")
    if sorted(listed) != dirs:
        missing = sorted(set(dirs) - set(listed))
        extra = sorted(set(listed) - set(dirs))
        dup = sorted({x for x in listed if listed.count(x) > 1})
        problems.append(
            f"配置名单并集与 gates 目录对不上：漏 {missing} 多 {extra} 重 {dup}")

    core_declared, core_rows = _layer_rows(text, "通用核心", problems)
    multi_declared, multi_rows = _layer_rows(
        text, r"多 agent 协作", problems)
    for label, declared, rows in (("通用核心", core_declared, core_rows),
                                  ("多 agent 协作", multi_declared, multi_rows)):
        if declared is not None and declared != len(rows):
            problems.append(f"{label} 标题 {declared} 道，表内实数 {len(rows)}")
    if core_declared is not None and multi_declared is not None \
            and core_declared + multi_declared != total:
        problems.append(
            f"通用核心 {core_declared} + 多 agent 协作 {multi_declared}"
            f" != gates 目录 {total}")
    if sorted(core_rows + multi_rows) != dirs:
        missing = sorted(set(dirs) - set(core_rows + multi_rows))
        extra = sorted(set(core_rows + multi_rows) - set(dirs))
        problems.append(f"层级表并集与 gates 目录对不上：漏 {missing} 多 {extra}")
    return problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) > 1:
        print("用法: check-readme-counts.py [仓库根目录]", file=sys.stderr)
        return 2
    root = os.path.realpath(argv[0]) if argv else os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    cwd = os.path.realpath(os.getcwd())
    if root != cwd and not root.startswith(cwd + os.sep):
        print("check-readme-counts: 根目录须在工作目录内", file=sys.stderr)
        return 2
    if not os.path.isdir(root) or not os.path.isfile(
            os.path.join(root, "README.md")):
        print(f"check-readme-counts: 根目录不存在 {root}", file=sys.stderr)
        return 2
    problems = check(root)
    if problems:
        print("README 门数对账 FAIL：")
        for p in problems:
            print(f"- {p}")
        return 1
    total = len([d for d in os.listdir(os.path.join(root, "gates"))
                 if not d.startswith(".")
                 and os.path.isdir(os.path.join(root, "gates", d))])
    print(f"README 门数对账 PASS：{total} 道门，英文摘要/配置分类/层级表三处分解全对平")
    return 0


if __name__ == "__main__":
    sys.exit(main())
