#!/usr/bin/env python3
"""名册计数一致性门：扫常驻文件里的关键计数，数字对不上就报。

期望值全部从仓库根 config.json 读，缺配置 fail-closed 报错：
- roster{core,blackboard,total}：名册计数（核心圈/黑板圈/总数，须 core+blackboard=total）
- memory_byte_cap / memory_file：记忆文件字节上限
- memory_files：要扫的常驻文件清单
- pending_decisions_file：待拍板注册表（到期 + 搁置 = 总数，机械重算）
历史语境（带日期的旧记录）由人工裁决，脚本只列候选。
用法：gate.py [--help]
"""
import os
import re
import sys


def _load_gate_config(required=("roster.core", "roster.blackboard",
                                "roster.total", "memory_byte_cap",
                                "memory_file", "memory_files")):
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


MEMBER_RE = re.compile(r"(\d+)\s*名(?:成员|正式)?")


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
    roster = cfg["roster"]
    core, blackboard, total = roster["core"], roster["blackboard"], roster["total"]
    problems = []
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0
               for v in (core, blackboard, total)):
        problems.append(f"roster 配置须为非负整数，实得 {roster!r}")
    elif core + blackboard != total:
        problems.append(f"roster 配置对不上：core {core} + blackboard "
                        f"{blackboard} != total {total}")
    files = [os.path.expanduser(p) for p in cfg["memory_files"]]
    for path in files:
        if not os.path.exists(path):
            problems.append(f"缺文件 {path}")
            continue
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        for i, line in enumerate(lines, 1):
            if re.search(r"历史口径|旧口径|当时为|原为|曾为", line) or \
                    re.match(r"[ \t\u3000]{0,16}-?[ \t\u3000]{0,16}20\d\d-\d\d-\d\d", line) or \
                    re.search(r"（20\d\d-\d\d-\d\d[^）]{0,256}）[ \t\u3000]{0,16}$",
                              line.strip()) and "现行" not in line:
                continue  # 明示历史语境才豁免，带日期不豁免
            for m in MEMBER_RE.finditer(line):
                n = int(m.group(1))
                if "含调度" in line and n == total + 1:
                    continue
                if any(r.start() <= m.start() < r.end()
                       for r in re.finditer(r"\d+\s*[–—-]\s*\d+\s*名", line)):
                    continue  # 抽 2–3 名这类区间不是名册数
                expected = core if "核心圈" in line and "黑板" not in line else \
                    blackboard if "黑板圈" in line and "核心" not in line \
                    else total
                if n != expected and ("成员" in line or "核心圈" in line
                                      or "黑板圈" in line
                                      or "agent swarm" in line):
                    problems.append(
                        f"{os.path.basename(path)}:{i} 成员数 {n} ≠ {expected}: "
                        f"{line.strip()[:70]}")
    memory_file = os.path.expanduser(cfg["memory_file"])
    cap = cfg["memory_byte_cap"]
    size = os.path.getsize(memory_file) if os.path.exists(memory_file) else -1
    if size < 0:
        problems.append(f"缺记忆文件 {memory_file}")
    elif size > cap:
        problems.append(f"{os.path.basename(memory_file)} {size} 字节 > {cap} 上限")
    reg_path = os.path.expanduser(
        cfg.get("pending_decisions_file")
        or os.path.join(os.environ.get("GATES_HOME", "~/.gates-for-agents"),
                        "pending-decisions.md"))
    if not os.path.exists(reg_path):
        problems.append("待拍板注册表缺失")
        sched = parked = 0
    else:
        with open(reg_path, encoding="utf-8") as f:
            reg = f.read()
        if "## 长期搁置" not in reg:
            problems.append("注册表缺长期搁置段")
            sched = parked = 0
        else:
            sched = len(re.findall(r"^- \[ \]", reg.split("## 长期搁置")[0], re.M))
            parked = len(re.findall(
                r"^- \[ \]", reg.split("## 长期搁置")[1].split("## 已关闭")[0],
                re.M))
            total_m = re.search(r"pending_total:\s*(\d+)", reg)
            if total_m and int(total_m.group(1)) != sched + parked:
                problems.append(f"注册表总数对不上：声明 {total_m.group(1)} "
                                f"≠ {sched}+{parked}")
    print(f"roster-count-gate: members_expected={total} memory_bytes={size} "
          f"pending={sched}+{parked}={sched + parked} problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
