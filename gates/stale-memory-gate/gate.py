#!/usr/bin/env python3
"""记忆过旧扫描门：注册表已关闭事项不得在记忆里仍写成待定。

扫 config.json 的 stale_memory_files（支持 glob）：同一句（。；; 分隔）
内同时命中已关闭事项关键词与待定词（待定/未定/未确认/未拍板/搁置/
等.*定），且该句不带关闭词，列为过旧候选——关闭词豁免按句不按整行，
同行另一句的「已结案」不豁免本句；关键词每处出现都查，不只首处。
关键词从待拍板注册表（pending_decisions_file）「已关闭」节
每行冒号前提取，外加 config.json 的 stale_aliases 手工别名表。
缺配置、配置类型不对（别名/文件表须为非空字符串数组）、注册表
缺失或不是普通文件，一律 fail-closed 报错（退出 2），不静默降级
成只用手工别名。被扫文件为 FIFO/目录/非 UTF-8 记取数失败（退出 1），
不挂死不抛回溯。
用法：gate.py [--help]
退出码：0 无候选 / 1 有过旧候选或被扫文件取数失败 / 2 配置或用法错误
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


def _str_list(cfg, key):
    value = cfg.get(key)
    if (not isinstance(value, list) or not value
            or any(not isinstance(v, str) or not v.strip() for v in value)):
        raise ValueError(
            f"配置键 {key} 须为非空字符串数组，实得 {value!r}，"
            "类型混淆不许按字符/真值降级放行")
    return value


def validate_config(cfg):
    """配置类型严格校验；不合规 raise ValueError（fail-closed）。"""
    _str_list(cfg, "stale_aliases")
    _str_list(cfg, "stale_memory_files")
    if "pending_decisions_file" in cfg:
        value = cfg["pending_decisions_file"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                f"配置键 pending_decisions_file 须为非空字符串，"
                f"实得 {value!r}")
    return cfg


def closed_keywords(cfg=None):
    cfg = validate_config(cfg or _load_gate_config())
    aliases = list(cfg["stale_aliases"])
    reg_path = os.path.expanduser(
        cfg.get("pending_decisions_file")
        or os.path.join(os.environ.get("GATES_HOME", "~/.gates-for-agents"),
                        "pending-decisions.md"))
    if not os.path.isfile(reg_path):
        raise ValueError(
            f"待拍板注册表不存在或不是普通文件 {reg_path}，"
            "取数失败不许只用手工别名静默降级")
    try:
        with open(reg_path, encoding="utf-8") as f:
            reg = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise ValueError(f"待拍板注册表读不了 {reg_path}：{e}")
    section = reg.split("## 已关闭", 1)[1] if "## 已关闭" in reg else ""
    # 截断到下一节（# / ## 标题）为止，后面章节的 "- " 行不是已关闭事项
    section = re.split(r"(?m)^#{1,2}\s", section, maxsplit=1)[0]
    keys = set(aliases)
    for line in section.splitlines():
        if line.startswith("- "):
            # 行格式 "- YYYY-MM-DD 事项：处置"；line[2:] 已去掉 "- "，
            # 日期剥离正则不许再要求行首 "- "（曾因此永不命中、关键词带日期）
            head = re.sub(r"^\d{4}-\d\d-\d\d\s+", "", line[2:])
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
        cfg = validate_config(_load_gate_config())
        keys = closed_keywords(cfg)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"stale-memory-gate 拦截：{e}", file=sys.stderr)
        return 2
    files = []
    for pattern in cfg["stale_memory_files"]:
        files += sorted(glob.glob(os.path.expanduser(pattern)))
    problems, scanned = [], 0
    for path in files:
        if not os.path.isfile(path):
            # FIFO/目录/悬空链接：记取数失败，不 open（防挂死/回溯）
            problems.append(f"{path} 不是普通文件，取数失败不许报无过旧")
            continue
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
        except (OSError, UnicodeDecodeError) as e:
            problems.append(f"{path} 读不了（{e}），取数失败不许报无过旧")
            continue
        scanned += 1
        for i, line in enumerate(lines, 1):
            hit = None
            for key in keys:
                if key.isascii():
                    starts = [m.start() for m in re.finditer(
                        r"(?<![A-Za-z])" + re.escape(key) +
                        r"(?![A-Za-z])", line)]
                else:
                    starts, pos = [], line.find(key)
                    while pos != -1:
                        starts.append(pos)
                        pos = line.find(key, pos + len(key))
                # 每处出现都查：首处在无待定词的句子里，不代表
                # 后面同句/另一句的同名出现也没写成待定
                for idx in starts:
                    seg_start = max(
                        line.rfind(c, 0, idx) for c in "。；;") + 1
                    ends = [line.find(c, idx) for c in "。；;"
                            if line.find(c, idx) != -1]
                    seg_end = min(ends) if ends else len(line)
                    seg = line[seg_start:seg_end]
                    # 关闭词豁免按句：本句带关闭词才豁免本处，
                    # 同行另一句的关闭词不豁免
                    if CLOSED_WORDS.search(seg):
                        continue
                    if PENDING_WORDS.search(seg):
                        hit = key
                        break
                if hit:
                    break
            if hit:
                problems.append(
                    f"{os.path.basename(path)}:{i} 已关闭「{hit}」仍写成待定: "
                    f"{line.strip()[:70]}")
    if scanned == 0 and not problems:
        problems.append("被扫文件全不存在，取数失败不许报无过旧")
    print(f"stale-memory-gate: files={scanned} keywords={len(keys)} "
          f"problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
