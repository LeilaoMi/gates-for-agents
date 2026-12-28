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
成员状态校验：members 每条须带 status，只认 formal/bench/observation，
backup_compute 只认 backup；缺失/非法/大小写变形一律退出 2，不默认
formal。bench（备胎不排班）与 observation（观察位不计正式）进
--members 默认拦（退出 1），调度者明示派才加 --allow-nonformal。
血统校验：--author 给出作者时，作者与审查者已知同
provider/model/quota_pool 任一即拦（同源不计独立）；血统 unknown
明示未证多样，不冒充异血统，也不误判同源；--require-diverse 时
须至少一名已知异血统审查者；作者自审拦；lineage 结构畸形退出 2。
作者可为 members/backup_compute/dispatcher 任一登记名。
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
import unicodedata
import datetime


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


_MEMBER_STATUSES = ("formal", "bench", "observation")


def _registry_capability(reg):
    """注册表结构严格校验，返回 ({name: self_post}, {name: status})；
    不合规 raise ValueError。status 缺失/非法不默认 formal，fail-closed。"""
    if not isinstance(reg, dict):
        raise ValueError(f"注册表须为 JSON 对象，实得 {type(reg).__name__}")
    capability = {}
    statuses = {}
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
            status = entry.get("status")
            if key == "members":
                if status not in _MEMBER_STATUSES:
                    raise ValueError(
                        f"注册表成员 {name} status 须为 "
                        f"{'/'.join(_MEMBER_STATUSES)}，实得 {status!r}，"
                        f"缺失/非法不默认 formal")
                self_post = entry.get("self_post")
                if not isinstance(self_post, bool):
                    raise ValueError(
                        f"注册表成员 {name} self_post 须为布尔，"
                        f"实得 {self_post!r}，字符串/数字不按真值判断")
                capability[name] = self_post
            else:
                if status != "backup":
                    raise ValueError(
                        f"注册表备用算力 {name} status 须为 backup，"
                        f"实得 {status!r}")
                capability[name] = False
            statuses[name] = status
    return capability, statuses


_LINEAGE_FIELDS = ("provider", "model", "quota_pool")
_UNKNOWN_WORDS = frozenset({
    "", "unknown", "未知", "未核实", "未核", "待核", "不明", "无",
    "na", "none", "null", "tbd", "unspecified", "unverified", "待核查", "暂无", "待定", "未验证",
})


def _norm_lineage(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    text = "".join(ch for ch in text
                   if unicodedata.category(ch) not in ("Cf", "Mn", "Me"))
    return re.sub(r"[\s\-_/\\|+·・—–―:：;；,，.。()（）\[\]【】]+", "", text)


def _lineage_known(value):
    return _norm_lineage(value) not in _UNKNOWN_WORDS


def _entry_lineage(entry, where):
    if "lineage" not in entry:
        raise ValueError(f"注册表 {where} 缺 lineage 登记，先登记血统再派活")
    raw = entry["lineage"]
    if not isinstance(raw, dict):
        raise ValueError(f"注册表 {where} lineage 须为对象，实得 {raw!r}")
    out = {}
    for f in _LINEAGE_FIELDS:
        if f not in raw:
            raise ValueError(f"注册表 {where} lineage 缺 {f} 字段")
        v = raw[f]
        if not isinstance(v, str) or not v.strip():
            raise ValueError(
                f"注册表 {where} lineage.{f} 须非空字符串，实得 {v!r}")
        if _lineage_known(v) and not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9 .\-/_+]*", v.strip()):
            raise ValueError(
                f"注册表 {where} lineage.{f} 已知值须 ASCII 标识形态，"
                f"实得 {v!r}，同形字/全角混写不登记")
        out[f] = v
    evidence = raw.get("evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError(f"注册表 {where} lineage.evidence 须非空字符串")
    if any(_lineage_known(out[f]) for f in _LINEAGE_FIELDS) \
            and _norm_lineage(evidence) in _UNKNOWN_WORDS:
        raise ValueError(
            f"注册表 {where} lineage 有已知字段但 evidence 是占位词，"
            "已知血统须带证据")
    checked = raw.get("checked")
    if not isinstance(checked, str) \
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", checked.strip()):
        raise ValueError(
            f"注册表 {where} lineage.checked 须 YYYY-MM-DD，实得 {checked!r}")
    try:
        checked_date = datetime.date.fromisoformat(checked.strip())
    except ValueError:
        raise ValueError(
            f"注册表 {where} lineage.checked 日期不合法，实得 {checked!r}")
    if checked_date > datetime.date.today():
        raise ValueError(
            f"注册表 {where} lineage.checked {checked} 晚于今天，证据日期不可信")
    out["evidence"] = evidence
    out["checked"] = checked.strip()
    return out


def _registry_lineage(reg):
    lineage = {}
    for key in ("members", "backup_compute"):
        for entry in reg.get(key, []):
            lineage[entry["name"]] = _entry_lineage(
                entry, f"{key} {entry['name']}")
    disp = reg.get("dispatcher")
    if disp is not None:
        if not isinstance(disp, dict) \
                or not isinstance(disp.get("name"), str) \
                or not disp["name"].strip():
            raise ValueError(f"注册表 dispatcher 须为带 name 的对象，实得 {disp!r}")
        if "status" in disp and disp["status"] != "dispatcher":
            raise ValueError(
                f"注册表 dispatcher status 须为 dispatcher 或不写，实得 {disp['status']!r}")
        if disp["name"] in lineage:
            raise ValueError(f"注册表 dispatcher {disp['name']} 与成员重名")
        lineage[disp["name"]] = _entry_lineage(disp, "dispatcher")
    return lineage


def lineage_relation(author_lin, reviewer_lin):
    shared = [f for f in _LINEAGE_FIELDS
              if _lineage_known(author_lin[f])
              and _lineage_known(reviewer_lin[f])
              and _norm_lineage(author_lin[f])
              == _norm_lineage(reviewer_lin[f])]
    diverse = not shared and any(
        _lineage_known(author_lin[f]) and _lineage_known(reviewer_lin[f])
        and _norm_lineage(author_lin[f]) != _norm_lineage(reviewer_lin[f])
        for f in _LINEAGE_FIELDS)
    return shared, diverse



def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("brief")
    ap.add_argument("--members", required=True, help="逗号分隔本轮名单")
    ap.add_argument("--author", help="作者登记名，给出则查审查者血统多样性")
    ap.add_argument("--require-diverse", action="store_true",
                    help="须至少一名已知异血统审查者（须配合 --author）")
    ap.add_argument("--allow-nonformal", action="store_true",
                    help="明示放行 bench/observation 进名单（点名派才用）")
    args = ap.parse_args(argv)
    if args.require_diverse and not args.author:
        print("swarm-dispatch-gate: --require-diverse 须配合 --author",
              file=sys.stderr)
        return 2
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
            reg = json.load(f)  # preflight-ok: PF06 类型由 _registry_capability/_registry_lineage 严格校验，畸形 exit 2
        capability, statuses = _registry_capability(reg)
        lineage = _registry_lineage(reg)
    except (OSError, ValueError) as e:
        print(f"swarm-dispatch-gate 拦截：注册表读不了或结构不合规 "
              f"{registry}（{e}），fail-closed 不派活", file=sys.stderr)
        return 2
    route = sbc._field_value(text, "结论贴回路径") or ""
    for name in members:
        if name not in capability:
            problems.append(f"{name} 不在注册表，先登记自贴能力再派活")
        elif statuses[name] in ("bench", "observation") \
                and not args.allow_nonformal:
            problems.append(
                f"{name} 状态为 {statuses[name]}"
                f"（{'备胎不排班' if statuses[name] == 'bench' else '观察位不计正式'}），"
                f"默认不派；明示派才加 --allow-nonformal")
        elif capability[name] and not route_affirms(route, "自贴原话"):
            problems.append(f"{name} 能自贴，简报须肯定写明自贴原话（不许图方便走代贴/直回，否定句不算）")
        elif not capability[name] and not route_affirms(route, "代贴原话"):
            problems.append(f"{name} 不能自贴，简报须肯定写明调度者代贴原话逐字（否定句不算）")
    quota_text = sbc._field_value(text, "额度快照") or ""
    quota_segments = re.split(r"[；;\n，,]", quota_text)
    for name in members:
        name_re = re.compile(
            r"(?<![A-Za-z0-9_-])" + re.escape(name) + r"(?![A-Za-z0-9_-])")
        segs = [s for s in quota_segments if name_re.search(s)]
        if not segs:
            problems.append(f"额度快照缺 {name} 的状态，逐名成员都要写")
        elif any(re.search(r"不可用|非可用|(?<!未)耗尽|用完|用尽|没额度|exhausted|unavailable", s) for s in segs):
            problems.append(f"{name} 额度快照写耗尽/不可用，不派已耗尽通道")
        elif not any(re.search(r"(?<![不未非没暂])可用|未知", s) for s in segs):
            problems.append(f"额度快照 {name} 段缺状态词（可用/未知），状态须绑本人段")
    warnings = []
    if args.author:
        if args.author not in lineage:
            problems.append(f"作者 {args.author} 不在注册表，先登记血统再派活")
        else:
            if args.author in members:
                problems.append(f"作者 {args.author} 在审查名单内，自审不计独立")
            diverse_names = []
            for name in members:
                if name == args.author or name not in lineage:
                    continue
                shared, diverse = lineage_relation(
                    lineage[args.author], lineage[name])
                if shared:
                    problems.append(
                        f"{name} 与作者 {args.author} 已知同血统"
                        f"（{'/'.join(shared)} 相同），不计独立审查，须补异血统审查者")
                elif diverse:
                    diverse_names.append(name)
                else:
                    warnings.append(f"{name} 血统未证多样（登记含 unknown）")
            if args.require_diverse and not diverse_names:
                problems.append(
                    "本轮要求异血统审查，但名单内无已知异血统审查者"
                    "（unknown 不算异血统）")
    if problems:
        print("派活门拦下：" + "；".join(problems))
        if warnings:
            print("血统提示：" + "；".join(warnings))
        return 1
    released = [n for n in members
                if statuses.get(n) in ("bench", "observation")] \
        if args.allow_nonformal else []
    print(f"派活门 PASS：简报合规，名单 {args.members} 原话路径与注册表一致"
          + (f"；--allow-nonformal 放行非正式 {released}（留痕）" if released else ""))
    if warnings:
        print("血统提示：" + "；".join(warnings) + "，不冒充异血统")
    return 0


if __name__ == "__main__":
    sys.exit(main())
