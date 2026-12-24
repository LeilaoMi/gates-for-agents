#!/usr/bin/env python3
"""名册计数一致性门：扫常驻文件里的关键计数，数字对不上就报。

期望值全部从仓库根 config.json 读，缺配置 fail-closed 报错：
- roster{core,blackboard,total}：名册计数（核心圈/黑板圈/总数，须 core+blackboard=total）
- memory_byte_cap / memory_file：记忆文件字节上限
- memory_files：要扫的常驻文件清单
- pending_decisions_file：待拍板注册表（到期 + 搁置 = 总数，机械重算）
历史豁免只罩被历史标记管辖的数字，不罩整行；含调度无豁免；
注册表缺 pending_total 声明即报。
用法：gate.py [--help]
"""
import math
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
HISTORY_RE = re.compile(r"历史口径|旧口径|当时为|原为|曾为")
CURRENT_RE = re.compile(r"现行|现在|目前|现已")
STRONG_DELIM = "；;。"
SOFT_DELIM = "，,、"


def _clause_bounds(line, pos, delims):
    start = max(line.rfind(c, 0, pos) for c in delims) + 1
    ends = [line.find(c, pos) for c in delims]
    ends = [e for e in ends if e != -1]
    return start, (min(ends) if ends else len(line))


def _is_historical(line, m):
    """历史豁免只罩住被历史标记管辖的那个数字，不罩整行。

    强分隔（；。)重置语境；软分隔（，、)内的名单继承历史语境，
    直到现行/现在/目前/现已出现为止。行首日期、数字后括号日期
    只豁免其所在子句的数字，现行标记在数字前出现则不豁免。
    """
    strong_start, _ = _clause_bounds(line, m.start(), STRONG_DELIM)
    prefix = line[strong_start:m.start()]
    hist = [x.start() for x in HISTORY_RE.finditer(prefix)]
    cur = [x.start() for x in CURRENT_RE.finditer(prefix)]
    if cur and (not hist or cur[-1] > hist[-1]):
        return False
    if hist:
        return True
    if re.match(r"[ \t\u3000]{0,16}-?[ \t\u3000]{0,16}20\d\d-\d\d-\d\d",
                line[strong_start:]):
        return True
    # 数字后同子句括号日期 / 历史标记（父注式），且数字前无现行标记
    _, clause_end = _clause_bounds(line, m.start(), STRONG_DELIM + SOFT_DELIM)
    suffix = line[m.end():clause_end]
    nxt = MEMBER_RE.search(suffix)
    if nxt:
        suffix = suffix[:nxt.start()]
    if HISTORY_RE.search(suffix):
        return True
    return bool(re.search(r"（20\d\d-\d\d-\d\d[^）]{0,256}）", suffix))


def _expected(line, m, core, blackboard, total):
    """按数字就近的圈名定期望；共/合计/总数管辖时按总数。"""
    strong_start, _ = _clause_bounds(line, m.start(), STRONG_DELIM)
    prefix = line[strong_start:m.start()]
    core_at = prefix.rfind("核心圈")
    bb_at = prefix.rfind("黑板圈")
    last_circle = max(core_at, bb_at)
    tail = prefix[last_circle:] if last_circle != -1 else prefix
    if re.search(r"合计|总计|总数", tail):
        return total
    # 「核心圈共 2 名」是核心圈的数；「核心圈与黑板圈共 3 名」、或
    # 前面已报过数再以分隔引出「共 N 名」才是总数
    if "共" in tail and last_circle != -1:
        before_gong = prefix[:prefix.rfind("共")]
        joined = core_at != -1 and bb_at != -1 \
            and not MEMBER_RE.search(before_gong)
        attached = bool(re.fullmatch(r"(?:核心圈|黑板圈)共有?\s*", tail))
        if joined or (not attached and MEMBER_RE.search(before_gong)):
            return total
    if last_circle != -1:
        return core if core_at > bb_at else blackboard
    # 圈名在数字后（父注式）：看同子句、下一个数字之前
    _, clause_end = _clause_bounds(line, m.start(), STRONG_DELIM + SOFT_DELIM)
    suffix = line[m.end():clause_end]
    nxt = MEMBER_RE.search(suffix)
    if nxt:
        suffix = suffix[:nxt.start()]
    if "核心圈" in suffix and "黑板圈" not in suffix:
        return core
    if "黑板圈" in suffix and "核心圈" not in suffix:
        return blackboard
    return total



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
    if not isinstance(roster, dict) \
            or not isinstance(cfg["memory_file"], str) \
            or not isinstance(cfg["memory_files"], list) \
            or not all(isinstance(p, str) for p in cfg["memory_files"]) \
            or not isinstance(cfg["memory_byte_cap"], (int, float)) \
            or isinstance(cfg["memory_byte_cap"], bool) \
            or not math.isfinite(cfg["memory_byte_cap"]) \
            or cfg["memory_byte_cap"] <= 0 \
            or (cfg.get("pending_decisions_file") is not None
                and not isinstance(cfg["pending_decisions_file"], str)):
        print("roster-count-gate 拦截：配置类型非法（roster/memory_file/"
              "memory_files/pending_decisions_file 须为对象/字符串/字符串"
              f"清单，memory_byte_cap 须为有限正数），实得 roster={roster!r} "
              f"memory_byte_cap={cfg['memory_byte_cap']!r}", file=sys.stderr)
        return 2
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
        if not os.path.isfile(path):
            problems.append(f"缺文件或不是普通文件 {path}")
            continue
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
        for i, line in enumerate(lines, 1):
            for m in MEMBER_RE.finditer(line):
                n = int(m.group(1))
                if any(r.start() <= m.start() < r.end()
                       for r in re.finditer(r"\d+\s*[–—-]\s*\d+\s*名", line)):
                    continue  # 抽 2–3 名这类区间不是名册数
                if _is_historical(line, m):
                    continue
                clause_start, clause_end = _clause_bounds(
                    line, m.start(), STRONG_DELIM + SOFT_DELIM)
                clause = line[clause_start:clause_end]
                if not ("成员" in clause or "核心圈" in clause
                        or "黑板圈" in clause or "agent swarm" in clause
                        or "成员" in m.group(0)):
                    continue
                expected = _expected(line, m, core, blackboard, total)
                if n != expected:
                    problems.append(
                        f"{os.path.basename(path)}:{i} 成员数 {n} ≠ {expected}: "
                        f"{line.strip()[:70]}")
    memory_file = os.path.expanduser(cfg["memory_file"])
    cap = cfg["memory_byte_cap"]
    size = os.path.getsize(memory_file) if os.path.isfile(memory_file) else -1
    if size < 0:
        problems.append(f"缺记忆文件或不是普通文件 {memory_file}")
    elif size > cap:
        problems.append(f"{os.path.basename(memory_file)} {size} 字节 > {cap} 上限")
    reg_path = os.path.expanduser(
        cfg.get("pending_decisions_file")
        or os.path.join(os.environ.get("GATES_HOME", "~/.gates-for-agents"),
                        "pending-decisions.md"))
    if not os.path.isfile(reg_path):
        problems.append("待拍板注册表缺失或不是普通文件")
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
            if not total_m:
                problems.append("注册表缺 pending_total 声明，"
                                "总数无从对账")
            elif int(total_m.group(1)) != sched + parked:
                problems.append(f"注册表总数对不上：声明 {total_m.group(1)} "
                                f"≠ {sched}+{parked}")
    print(f"roster-count-gate: members_expected={total} memory_bytes={size} "
          f"pending={sched}+{parked}={sched + parked} problems={len(problems)}")
    for p in problems:
        print(f"- {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
