#!/usr/bin/env python3
"""派活入口门：简报检查 + 原话贴回方式与注册表自贴能力对账。
用法：swarm-dispatch-gate.py <简报文件> --members Wabi,Pally,GetPod
能自贴的成员必须走自贴原话；不能自贴的（GetPod/备用算力）必须走代贴原话；
混合名单两种都要写明。派活前跑，不过不派。"""
import argparse
import importlib.util
import json
import sys

spec = importlib.util.spec_from_file_location(
    "sbc", os.environ.get("SWARM_BRIEF_CHECK","swarm-brief-check.py"))
sbc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("brief")
    ap.add_argument("--members", required=True, help="逗号分隔本轮名单")
    args = ap.parse_args()
    text = open(args.brief, encoding="utf-8").read()
    problems = sbc.check(text)
    reg = json.load(open(os.environ.get("GATES_REGISTRY","registry.json"), encoding="utf-8"))
    capability = {m["name"]: m["self_post"] for m in reg["members"]}
    capability.update({b["name"]: False for b in reg["backup_compute"]})
    route = sbc._field_value(text, "结论贴回路径") or ""
    for name in [n.strip() for n in args.members.split(",") if n.strip()]:
        if name not in capability:
            problems.append(f"{name} 不在注册表，先登记自贴能力再派活")
        elif capability[name] and "自贴原话" not in route:
            problems.append(f"{name} 能自贴，简报须写明自贴原话（不许图方便走代贴/直回）")
        elif not capability[name] and "代贴原话" not in route:
            problems.append(f"{name} 不能自贴，简报须写明the agent代贴原话逐字")
    if problems:
        print("派活门拦下：" + "；".join(problems))
        return 1
    print(f"派活门 PASS：简报合规，名单 {args.members} 原话路径与注册表一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
