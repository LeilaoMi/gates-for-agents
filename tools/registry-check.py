#!/usr/bin/env python3
"""注册表检查器+生成器：计数分解、Watching、成员状态与自贴数机械核对；
GENERATED.md 由注册表生成，手改生成物或注册表计数对不上就红。
counts.members 只计 status=formal；bench/observation 单列不计正式，
backup_compute 只认 status=backup。status 缺失/非法直接红，不默认 formal。
用法：registry-check.py [registry.json] [--write] [--roster roster.md]"""
import json
import os
import sys
from collections import Counter

REG = "registry.json"
GEN = "GENERATED.md"
MEMBER_STATUSES = ("formal", "bench", "observation")
CIRCLES = ("core", "blackboard")
TIERS = ("T1", "T2", "T3")


def _by_status(reg, status):
    return [m for m in reg["members"] if m.get("status") == status]


def render(reg):
    c = Counter(p["tier"] for p in reg["projects"])
    formal = _by_status(reg, "formal")
    bench = _by_status(reg, "bench")
    observation = _by_status(reg, "observation")
    circles = Counter(m.get("circle") for m in formal)
    lines = ["# 注册表生成物（勿手改，改 registry.json 后跑 registry-check.py --write）", "",
             f"项目仓 {len(reg['projects'])} = T1 {c['T1']} + T2 {c['T2']} + T3 {c['T3']}；"
             f"Watching {sum(1 for p in reg['projects'] if p.get('watching'))}/{len(reg['projects'])}；"
             f"蜂群正式成员 {len(formal)}（核心圈 {circles['core']} + 黑板圈 {circles['blackboard']}，"
             f"能自贴 {sum(1 for m in formal if m['self_post'])}）；"
             f"观察位 {len(observation)}；备胎 {len(bench)}；"
             f"备用算力 {len(reg['backup_compute'])}。", ""]
    for tier in ("T1", "T2", "T3"):
        names = sorted(p["repo"].split("/")[1] for p in reg["projects"] if p["tier"] == tier)
        lines.append(f"- {tier}（{len(names)}）：{', '.join(names)}")
    lines.append("")
    lines.append("- 正式成员能自贴原话：" + ", ".join(m["name"] for m in formal if m["self_post"]))
    lines.append("- 糯米代贴原话：" + ", ".join(m["name"] for m in formal if not m["self_post"])
                 + " + 备用算力 " + ", ".join(b["name"] for b in reg["backup_compute"]))
    lines.append("- 观察位（不计正式）："
                 + (", ".join(m["name"] for m in observation) or "无"))
    lines.append("- 备胎（不排班）：" + (", ".join(m["name"] for m in bench) or "无"))
    return "\n".join(lines) + "\n"


def check(reg):
    fails = []
    if not isinstance(reg, dict):
        return ["注册表根须为对象"]
    for key in ("members", "backup_compute", "projects"):
        if not isinstance(reg.get(key), list):
            fails.append(f"{key} 须为列表")
    if fails:
        return fails
    names = []
    for m in reg["members"]:
        if not isinstance(m, dict) or not isinstance(m.get("name"), str) or not m["name"]:
            fails.append(f"成员条目结构非法 {m!r}")
            continue
        names.append(m["name"])
        if m.get("status") not in MEMBER_STATUSES:
            fails.append(f"成员 {m['name']} status 非法 {m.get('status')!r}")
        if m.get("status") == "formal" and m.get("circle") not in CIRCLES:
            fails.append(f"正式成员 {m['name']} circle 非法 {m.get('circle')!r}")
        if m.get("status") in ("bench", "observation") and m.get("circle") != m["status"]:
            fails.append(f"非正式成员 {m['name']} circle 须等于 status，实得 {m.get('circle')!r}")
        if not isinstance(m.get("self_post"), bool):
            fails.append(f"成员 {m['name']} self_post 须为布尔，实得 {m.get('self_post')!r}")
    for b in reg["backup_compute"]:
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"]:
            fails.append(f"备用算力条目结构非法 {b!r}")
            continue
        names.append(b["name"])
        if b.get("status") != "backup":
            fails.append(f"备用算力 {b['name']} status 非法 {b.get('status')!r}")
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        fails.append(f"成员/备用算力重名 {dup}")
    repos = []
    for pr in reg["projects"]:
        if not isinstance(pr, dict) or not isinstance(pr.get("repo"), str) \
                or pr["repo"].count("/") != 1 or not all(pr["repo"].split("/")):
            fails.append(f"项目条目结构非法 {pr!r}")
            continue
        repos.append(pr["repo"])
        if pr.get("tier") not in TIERS:
            fails.append(f"项目 {pr['repo']} tier 非法 {pr.get('tier')!r}")
        if not isinstance(pr.get("watching"), bool):
            fails.append(f"项目 {pr['repo']} watching 须为布尔")
    dupr = sorted({r for r in repos if repos.count(r) > 1})
    if dupr:
        fails.append(f"项目仓重复 {dupr}")
    if fails:
        return fails
    c = Counter(p["tier"] for p in reg["projects"])
    if sum(c.values()) != len(reg["projects"]):
        fails.append("tier 分解和 != 项目总数")
    counts = reg.get("counts", {})
    if not isinstance(counts, dict):
        return fails + ["counts 须为对象"]
    def _int_ok(v):
        return isinstance(v, int) and not isinstance(v, bool)
    if not _int_ok(counts.get("projects")) or counts["projects"] != len(reg["projects"]):
        fails.append("counts.projects 与实际不符")
    for tier in TIERS:
        if not _int_ok(counts.get(tier)) or counts[tier] != c[tier]:
            fails.append(f"counts.{tier} 与实际不符")
    if any(not p.get("watching") for p in reg["projects"]):
        fails.append("有项目仓未 Watching")
    formal = _by_status(reg, "formal")
    circles = Counter(m["circle"] for m in formal)
    if circles["core"] + circles["blackboard"] != len(formal):
        fails.append("正式成员圈层分解和 != 正式总数")
    expected = {
        "members": len(formal),
        "bench": len(_by_status(reg, "bench")),
        "observation": len(_by_status(reg, "observation")),
        "backup_compute": len(reg["backup_compute"]),
        "self_post": sum(1 for m in formal if m.get("self_post") is True),
        "watching": sum(1 for p in reg["projects"] if p.get("watching")),
    }
    for key, want in expected.items():
        if not isinstance(counts.get(key), int) or isinstance(counts.get(key), bool) \
                or counts.get(key) != want:
            fails.append(f"counts.{key}={counts.get(key)} != 实际 {want}")
    if len(formal) + expected["bench"] + expected["observation"] != len(reg["members"]):
        fails.append("成员状态分解和 != members 总数")
    return fails


def check_roster(reg, roster_text):
    """注册表 status 与黑板名册圈层交叉对账（Fo 2026-12-28 重要项）。"""
    want = {}
    for m in reg["members"]:
        want[m["name"]] = {"core": ("核心圈",), "blackboard": ("黑板圈",),
                           "observation": ("观察位",),
                           "bench": ("备胎（不排班）",)}[m["circle"]]
    seen = {}
    fails = []
    header_seen = False
    for line in roster_text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "成员":
            if header_seen:
                break
            header_seen = True
            continue
        if header_seen and len(cells) >= 2 and cells[0] and set(cells[0]) - set("-: "):
            if cells[1] not in ("核心圈", "黑板圈", "观察位", "备胎（不排班）"):
                fails.append(f"名册行 {cells[0]} 圈层非法 {cells[1]!r}")
            elif cells[0] in seen:
                fails.append(f"名册重复行 {cells[0]}")
            else:
                seen[cells[0]] = cells[1]
    for name in seen:
        if name not in want:
            fails.append(f"名册多余行 {name}（注册表无此成员）")
    for name, circles in want.items():
        if name not in seen:
            fails.append(f"名册缺成员 {name}")
        elif seen[name] not in circles:
            fails.append(f"{name} 注册表 status 与名册圈层 {seen[name]} 不符")
    return fails


def main():
    reg_path = next((a for a in sys.argv[1:] if not a.startswith("--")
                     and a.endswith(".json")), REG)
    cwd = os.path.realpath(os.getcwd())
    reg_path = os.path.realpath(reg_path)
    if not reg_path.startswith(cwd + os.sep):
        print("注册表检查 FAIL：注册表路径须在工作目录内")
        return 1
    try:
        reg = json.load(open(reg_path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"注册表检查 FAIL：读不了 {e}")
        return 1
    fails = check(reg)
    if "--roster" in sys.argv:
        try:
            roster_path = os.path.realpath(
                sys.argv[sys.argv.index("--roster") + 1])
            if not roster_path.startswith(cwd + os.sep):
                print("注册表检查 FAIL：名册路径须在工作目录内")
                return 1
            roster_text = open(roster_path, encoding="utf-8").read()
        except (OSError, IndexError) as e:
            print(f"注册表检查 FAIL：名册读不了 {e}")
            return 1
        if not fails:
            fails = check_roster(reg, roster_text)
    if fails:
        print("注册表检查 FAIL：" + "；".join(fails))
        return 1
    gen = render(reg)
    if "--write" in sys.argv:
        try:
            tmp = GEN + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(gen)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, GEN)
        except OSError as e:
            print(f"注册表检查 FAIL：生成物写入失败 {e}")
            return 1
        print("GENERATED.md 已重新生成")
    elif reg_path != os.path.realpath(REG):
        pass
    else:
        try:
            cur = open(GEN, encoding="utf-8").read()
        except OSError:
            cur = ""
        if cur != gen:
            fails.append("GENERATED.md 与注册表不一致（手改或未重新生成）")
    if fails:
        print("注册表检查 FAIL：" + "；".join(fails))
        return 1
    c = Counter(p["tier"] for p in reg["projects"])
    formal = _by_status(reg, "formal")
    print(f"注册表检查 PASS：{len(reg['projects'])} 仓（T1 {c['T1']}/T2 {c['T2']}/T3 {c['T3']}）、"  # cheat-scan-ok: 门裁决输出，检查逻辑在上方 fails 分支
          f"Watching 全、正式成员 {len(formal)}、观察 {len(_by_status(reg, 'observation'))}、"
          f"备胎 {len(_by_status(reg, 'bench'))}、备用 {len(reg['backup_compute'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
