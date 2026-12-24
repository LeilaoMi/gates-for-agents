#!/usr/bin/env python3
"""记忆过旧扫描门：注册表已关闭事项不得在记忆里仍写成待定。

扫 config.json 的 stale_memory_files（支持 glob）：行内同时命中已关闭事项
关键词与待定词（待定/未定/未确认/未拍板/搁置/等.*定），且不带关闭词，
列为过旧候选。关键词从待拍板注册表（pending_decisions_file）「已关闭」节
每行冒号前提取，外加 config.json 的 stale_aliases 手工别名表。
缺配置 fail-closed 报错。
用法：gate.py [--help]
"""
import glob
import os
import re
import sys


def _load_gate_config(required=("stale_aliases", "stale_memory_files")):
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


PENDING_WORDS = re.compile(r"待定|未定|未确认|未拍板|搁置|等[^，。]{0,6}定|尚未决定")
CLOSED_WORDS = re.compile(r"结案|已关闭|剔除|已吸收")


def closed_keywords(cfg=None):
    cfg = cfg or _load_gate_config()
    aliases = [a for a in cfg["stale_aliases"] if isinstance(a, str) and a]
    reg_path = os.path.expanduser(
        cfg.get("pending_decisions_file")
        or os.path.join(os.environ.get("GATES_HOME", "~/.gates-for-agents"),
                        "pending-decisions.md"))
    if not os.path.exists(reg_path):
        return sorted(set(aliases))
    with open(reg_path, encoding="utf-8") as f:
        reg = f.read()
    section = reg.split("## 已关闭")[1] if "## 已关闭" in reg else ""
    keys = set(aliases)
    for line in section.splitlines():
        if line.startswith("- "):
            head = re.sub(r"^- \d{4}-\d\d-\d\d ", "", line[2:])
            head = head.split("：")[0].split("（")[0].strip()
            if len(head) >= 3:
                keys.add(head)
    return sorted(keys)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if args:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        cfg = _load_gate_config()
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    keys = closed_keywords(cfg)
    files = []
    for pattern in cfg["stale_memory_files"]:
        files += sorted(glob.glob(os.path.expanduser(pattern)))
    problems, scanned = [], 0
    for path in files:
        if not os.path.exists(path):
            continue
        scanned += 1
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        for i, line in enumerate(lines, 1):
            if CLOSED_WORDS.search(line):
                continue
            for key in keys:
                if key.isascii():
                    if not re.search(r"(?<![A-Za-z])" + re.escape(key) +
                                     r"(?![A-Za-z])", line):
                        continue
                elif key not in line:
                    continue
                idx = line.find(key)
                seg_start = max(line.rfind(c, 0, idx) for c in "。；;") + 1
                ends = [line.find(c, idx) for c in "。；;"
                        if line.find(c, idx) != -1]
                seg_end = min(ends) if ends else len(line)
                if PENDING_WORDS.search(line[seg_start:seg_end]):
                    problems.append(
                        f"{os.path.basename(path)}:{i} 已关闭「{key}」仍写成待定: "
                        f"{line.strip()[:70]}")
                    break
    if scanned == 0:
        problems.append("被扫文件全不存在，取数失败不许报无过旧")
    print(f"stale-memory-gate: files={scanned} keywords={len(keys)} "
          f"problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
