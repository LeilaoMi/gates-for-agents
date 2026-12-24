#!/usr/bin/env python3
"""派活入口门：简报检查 + 原话贴回方式与注册表自贴能力对账。

用法：gate.py <简报文件> --members MemberA,MemberB
能自贴的成员必须走自贴原话；不能自贴的（备用算力等）必须走代贴原话；
混合名单两种都要写明。派活前跑，不过不派。
简报检查器路径：环境变量 SWARM_BRIEF_CHECK，或 config.json 的
brief_check_file；注册表：环境变量 GATES_REGISTRY，或 config.json 的
registry_file。缺配置/检查器/注册表 fail-closed 报错。
"""
import argparse
import importlib.util
import json
import os
import sys


def _load_gate_config(required=()):
    """把仓库根加入 sys.path 后动态 import 根 config.py（模块名就是 config）。"""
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


def _load_brief_checker(cfg):
    checker = os.environ.get("SWARM_BRIEF_CHECK") or \
        cfg.get("brief_check_file") or "tools/swarm-brief-check.py"
    if not os.path.isabs(checker):
        root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        checker = os.path.join(root, checker)
    if not os.path.isfile(checker):
        raise SystemExit(f"swarm-dispatch-gate 拦截：简报检查器不存在 {checker}")
    spec = importlib.util.spec_from_file_location("sbc", checker)
    if spec is None or spec.loader is None:
        raise SystemExit(f"swarm-dispatch-gate 拦截：简报检查器不存在 {checker}")
    sbc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sbc)
    return sbc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("brief")
    ap.add_argument("--members", required=True, help="逗号分隔本轮名单")
    args = ap.parse_args(argv)
    try:
        cfg = _load_gate_config()
        sbc = _load_brief_checker(cfg)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    try:
        with open(args.brief, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"swarm-dispatch-gate: 读不了简报 {args.brief}（{e}）",
              file=sys.stderr)
        return 2
    problems = list(sbc.check(text))
    registry = os.environ.get("GATES_REGISTRY") or \
        cfg.get("registry_file") or "tools/registry.example.json"
    if not os.path.isabs(registry):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        registry = os.path.join(root, registry)
    try:
        with open(registry, encoding="utf-8") as f:
            reg = json.load(f)
    except (OSError, ValueError) as e:
        print(f"swarm-dispatch-gate 拦截：注册表读不了 {registry}（{e}），"
              "fail-closed 不派活", file=sys.stderr)
        return 2
    capability = {m["name"]: m["self_post"] for m in reg.get("members", [])}
    capability.update({b["name"]: False
                       for b in reg.get("backup_compute", [])})
    route = sbc._field_value(text, "结论贴回路径") or ""
    for name in [n.strip() for n in args.members.split(",") if n.strip()]:
        if name not in capability:
            problems.append(f"{name} 不在注册表，先登记自贴能力再派活")
        elif capability[name] and "自贴原话" not in route:
            problems.append(f"{name} 能自贴，简报须写明自贴原话（不许图方便走代贴/直回）")
        elif not capability[name] and "代贴原话" not in route:
            problems.append(f"{name} 不能自贴，简报须写明调度者代贴原话逐字")
    if problems:
        print("派活门拦下：" + "；".join(problems))
        return 1
    print(f"派活门 PASS：简报合规，名单 {args.members} 原话路径与注册表一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
