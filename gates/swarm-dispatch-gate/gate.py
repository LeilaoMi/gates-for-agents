#!/usr/bin/env python3
"""派活入口门：简报检查 + 原话贴回方式与注册表自贴能力对账。

用法：gate.py <简报文件> --members MemberA,MemberB
能自贴的成员必须走自贴原话；不能自贴的（备用算力等）必须走代贴原话；
混合名单两种都要写明。派活前跑，不过不派。
简报检查器路径：环境变量 SWARM_BRIEF_CHECK，或 config.json 的
brief_check_file；注册表：环境变量 GATES_REGISTRY，或 config.json 的
registry_file。缺配置/检查器/注册表 fail-closed 报错（退出 2）。
注册表结构严格校验：须为对象，members/backup_compute 须为数组，
成员 name 须非空字符串、self_post 须为布尔（"false" 字符串不算），
同名重复登记报错。简报/注册表为 FIFO/目录/非 UTF-8 退出 2 不挂死。
空名单（--members "" 或 ",,,") 是参数错误退出 2，不静默放行。
结论贴回路径按肯定语义判：「不走/不是/无需/不必/勿/严禁/不准/
不应该/不要写/莫要/切莫/不通过自贴原话，走代贴原话」「自贴
原话不作数」不算写明自贴原话，否定子串不许冒充肯定路径；
自然语言否定词表为枚举式，未列形态属已知边界（见 SPEC）；
前缀否定词须紧邻路径词（中间只许走/用/采用/直接等连接词），
「无需犹豫直接自贴原话」里无需管辖犹豫、不否定自贴，不误拦；
后置否定只认直接管辖路径本身的（「自贴原话不走/不得使用/
不采用」），「走代贴原话不得改写原文」里不得管辖改写，不误拦
肯定路径。
退出码：0 合规 / 1 不合格或名单不在注册表 / 2 参数、配置、IO 错误
"""
import argparse
import importlib.util
import json
import os
import re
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


def _cfg_path(cfg, key, env_value, default):
    value = env_value or cfg.get(key) or default
    if not isinstance(value, str) or not value.strip():
        raise SystemExit(
            f"swarm-dispatch-gate 拦截：{key} 须为非空字符串路径，"
            f"实得 {value!r}")
    return value


def _load_brief_checker(cfg):
    checker = _cfg_path(cfg, "brief_check_file",
                        os.environ.get("SWARM_BRIEF_CHECK"),
                        "tools/swarm-brief-check.py")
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


# 前缀否定须紧邻路径词：否定词（可带走/用/采用/直接等连接词）
# 须正好结束在路径词之前。同分句里离得远的否定词管辖的是别的
# 宾语（「无需犹豫直接自贴原话」的无需管辖犹豫），不算否定路径。
_NEG_PREFIX = re.compile(
    r"(?:不走|不用|不许|不得|不要|不采用|不使用|不选|不经|不是"
    r"|不应该|不准|不通过|不作数"
    r"|无需|无须|不必|不需要|没必要|不能|不会|不应|不该|不可|不再"
    r"|别走|别用|别选|禁止|严禁|拒绝|取消|放弃|勿走|勿用"
    r"|绝不|决不|永不|莫要|切莫"
    r"|勿|别|非|(?<!得)不)"
    r"(?:采用|使用|直接|走|用|选|经|再|写){0,2}\s*$")
# 后置否定只认否定词直接管辖路径本身：「自贴原话不走/不得使用/
# 不采用/勿用/被取消」算否定；「走代贴原话不得改写原文」里不得
# 管辖的是改写，不是代贴，否定词后接改写类动词（或任意其他
# 宾语）不算对路径的否定，不许误拦。
_NEG_SUFFIX = re.compile(
    r"^\s*(?:被)?(?:不走|不用|不选|不经|不采用|不使用|勿走|勿用"
    r"|不作数|不通过"
    r"|(?:不要|不得|不许|不准|不应该|无需|无须|不必|不需要|不能"
    r"|不会|不应|不该|不可|不再|禁止|严禁|拒绝|取消|放弃"
    r"|莫要|切莫|勿|别)"
    r"(?:使用|采用|走|用|选|再|写){0,2}"
    r"|不是(?:首选|选项|办法)?)了?"
    r"(?=$|[\s：:）)。！？；，、.!?;,])")


def route_affirms(route, term):
    """route 是否肯定写明 term（自贴原话/代贴原话）。

    否定句里的子串不算肯定：「不走自贴原话，走代贴原话」只肯定
    代贴原话。逐处出现判定：同分句（逗号/分号/顿号分隔）内
    紧邻 term 之前是否定词（中间只许连接词）、或紧跟其后是
    直接管辖路径的否定词，该处不算肯定；任一处肯定即算写明。
    """
    start = 0
    while True:
        idx = route.find(term, start)
        if idx == -1:
            return False
        clause_start = max(route.rfind(c, 0, idx) for c in "，,；;、") + 1
        prefix = route[clause_start:idx]
        rest = route[idx + len(term):]
        ends = [rest.find(c) for c in "，,；;、" if rest.find(c) != -1]
        suffix = rest[:min(ends)] if ends else rest
        if not _NEG_PREFIX.search(prefix) \
                and not _NEG_SUFFIX.search(suffix):
            return True
        start = idx + len(term)


def _registry_capability(reg):
    """注册表结构严格校验，返回 {name: self_post}；不合规 raise ValueError。"""
    if not isinstance(reg, dict):
        raise ValueError(f"注册表须为 JSON 对象，实得 {type(reg).__name__}")
    capability = {}
    for key in ("members", "backup_compute"):
        entries = reg.get(key, [])
        if not isinstance(entries, list):
            raise ValueError(f"注册表 {key} 须为数组，实得 {entries!r}")
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError(f"注册表 {key} 条目须为对象，实得 {entry!r}")
            name = entry.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"注册表 {key} 条目 name 须非空字符串，"
                                 f"实得 {name!r}")
            if name in capability:
                raise ValueError(f"注册表成员 {name} 重复登记，能力口径冲突")
            if key == "members":
                self_post = entry.get("self_post")
                if not isinstance(self_post, bool):
                    raise ValueError(
                        f"注册表成员 {name} self_post 须为布尔，"
                        f"实得 {self_post!r}，字符串/数字不按真值判断")
                capability[name] = self_post
            else:
                capability[name] = False
    return capability


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("brief")
    ap.add_argument("--members", required=True, help="逗号分隔本轮名单")
    args = ap.parse_args(argv)
    members = [n.strip() for n in args.members.split(",") if n.strip()]
    if not members:
        print("swarm-dispatch-gate: --members 名单为空，参数错误不派活",
              file=sys.stderr)
        return 2
    try:
        cfg = _load_gate_config()
        sbc = _load_brief_checker(cfg)
        registry = _cfg_path(cfg, "registry_file",
                             os.environ.get("GATES_REGISTRY"),
                             "tools/registry.example.json")
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    if not os.path.isfile(args.brief):
        print(f"swarm-dispatch-gate: 简报不存在或不是普通文件 {args.brief}",
              file=sys.stderr)
        return 2
    try:
        with open(args.brief, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"swarm-dispatch-gate: 读不了简报 {args.brief}（{e}）",
              file=sys.stderr)
        return 2
    problems = list(sbc.check(text))
    if not os.path.isabs(registry):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        registry = os.path.join(root, registry)
    if not os.path.isfile(registry):
        print(f"swarm-dispatch-gate 拦截：注册表不存在或不是普通文件 "
              f"{registry}，fail-closed 不派活", file=sys.stderr)
        return 2
    try:
        with open(registry, encoding="utf-8") as f:
            reg = json.load(f)
        capability = _registry_capability(reg)
    except (OSError, ValueError) as e:
        print(f"swarm-dispatch-gate 拦截：注册表读不了或结构不合规 "
              f"{registry}（{e}），fail-closed 不派活", file=sys.stderr)
        return 2
    route = sbc._field_value(text, "结论贴回路径") or ""
    for name in members:
        if name not in capability:
            problems.append(f"{name} 不在注册表，先登记自贴能力再派活")
        elif capability[name] and not route_affirms(route, "自贴原话"):
            problems.append(f"{name} 能自贴，简报须肯定写明自贴原话（不许图方便走代贴/直回，否定句不算）")
        elif not capability[name] and not route_affirms(route, "代贴原话"):
            problems.append(f"{name} 不能自贴，简报须肯定写明调度者代贴原话逐字（否定句不算）")
    if problems:
        print("派活门拦下：" + "；".join(problems))
        return 1
    print(f"派活门 PASS：简报合规，名单 {args.members} 原话路径与注册表一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
