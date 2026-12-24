#!/usr/bin/env python3
"""简报脱敏门：派活简报发出前扫凭据/自家接口/个人信息。

自家接口域名从仓库根 config.json 的 own_interface_domains 读，缺配置
fail-closed 报错（不按空域名表放行）。
用法：gate.py <简报文件>   # 命中退出 1，值不回显
      gate.py --help
"""
import os
import re
import sys


def _load_gate_config(required=("own_interface_domains",)):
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


# 凭据形态：覆盖常见 token 前缀与结构。ghp_ 等切断形态（前缀后被空格/换行
# 截断、长度不足完整 token）同样拦——简报里出现前缀本身即疑似泄漏。
# 全部已知 token 前缀（切断形态共用一份，新增前缀只改这里）
_TOKEN_PREFIX = (
    r"gh[pousr]_|github_pat_|sk-(?:proj-)?|sk_live_|sk_test_|"
    r"rk_live_|rk_test_|AKIA|ASIA|hf_|pypi-|xox[baprs]-|glpat-|npm_|AIza")
# 同一份前缀的逐字展开版：空白切进前缀内部（ghp<NBSP>_本体、
# gh<NBSP>p_本体）也认，只接 >=8 本体时拦，短词行文不误报。
_PREFIX_PLAIN = (
    "github_pat_", "sk-proj-", "sk_live_", "sk_test_", "rk_live_",
    "rk_test_", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "AKIA",
    "ASIA", "pypi-", "glpat-", "xoxb-", "xoxa-", "xoxp-", "xoxr-",
    "xoxs-", "npm_", "AIza", "sk-", "hf_")
_PREFIX_SPACED = "|".join(
    r"\s*".join(re.escape(c) for c in p) for p in _PREFIX_PLAIN)
TOKEN_PATTERNS = [
    ("token 形态", re.compile(
        r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
        r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}")),
    # 私钥头大小写不敏感：小写/混合大小写写法同样拦，词数有界防回溯
    ("私钥头", re.compile(
        r"(?i)-----begin\s+(?:[a-z]+\s+){0,3}private\s+key(?:-----)?|"
        r"-----begin\b")),
    ("JWT", re.compile(
        # 段长有界，避免长串无点字符上回溯
        r"eyJ[A-Za-z0-9_-]{8,2000}\.[A-Za-z0-9_-]{8,2000}\."
        r"[A-Za-z0-9_-]{8,2000}")),
    ("Bearer 凭据", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}")),
    ("支付/云 token 形态", re.compile(
        r"sk_live_[A-Za-z0-9]{8,}|rk_live_[A-Za-z0-9]{8,}|"
        r"xox[baprs]-[A-Za-z0-9-]{8,}|AIza[A-Za-z0-9_-]{20,}|"
        r"glpat-[A-Za-z0-9_-]{8,}|npm_[A-Za-z0-9]{20,}|"
        r"pypi-[A-Za-z0-9_-]{16,}|hf_[A-Za-z0-9]{20,}|"
        r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}")),
    # 切断形态覆盖上面全部前缀：前缀后只剩 1 个以上 token 字符也拦
    # （ghp_ab、sk-abc、AKIA123456 这类残片同样疑似泄漏）；
    # 前缀后被空白切断再接足够长本体（>=8 字符）也拦。空白用 \s，
    # 覆盖 NBSP/U+2028/U+2029/U+3000/换页/垂直制表等全部 Unicode
    # 空白，不只 ASCII 空格。零宽/tag 切断在 scan 里先剥不可见字符，
    # 剥完即还原成直连形态，同样命中。
    # 收误报：切断后只接短词（hf_ note、AKIA prefix、pypi- hosted）
    # 不拦——本体不够长不像 token；纯小写英文单词形态（直连
    # sk-learn、npm_install、pypi-hosted 与空格切断 AKIA
    # documentation、hf_ tokenizer、sk- learn-more 同口径）是
    # 包名/行文，不拦。
    # 裸前缀后无 token 字符（如行文里提「sk- 开头」）不拦。
    # 代价：直连 4+ 纯小写字母的中间长度残片会漏（完整长度仍被
    # 上面完整形态拦），换正常行文不误报。
    ("token 前缀切断形态", re.compile(
        r"\b(?:" + _TOKEN_PREFIX + r")"
        r"(?![a-z]{4,}(?:-[a-z]+)*(?![A-Za-z0-9_-]))[A-Za-z0-9_-]|"
        r"\b(?:" + _TOKEN_PREFIX + r")\s+"
        r"(?![a-z]{4,}(?:-[a-z]+)*(?![A-Za-z0-9_-]))[A-Za-z0-9_-]{8,}|"
        r"\b(?:" + _PREFIX_SPACED + r")\s*"
        r"(?![a-z]{4,}(?:-[a-z]+)*(?![A-Za-z0-9_-]))"
        r"[A-Za-z0-9_-]{8,}")),
]

PATTERNS = TOKEN_PATTERNS + [
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    # 各段长度有界，避免长串词字符上灾难性回溯
    ("邮箱", re.compile(
        r"[\w.+-]{1,64}\s{0,3}(?:@|\[at\]|\(at\))\s{0,3}"
        r"[\w-]{1,63}(?:\.[\w-]{1,63})+", re.I)),
    ("身份证", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("IP", re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")),
]


def _own_interface_pattern(domains=None):
    if domains is None:
        domains = _load_gate_config()["own_interface_domains"]
    # 类型严格校验：对象/字符串/整数等混淆配置一律 fail-closed，
    # 不许把对象按 key 迭代、字符串拆成单字符正则静默放行或误报。
    if not isinstance(domains, list) or not domains or not all(
            isinstance(d, str) and d.strip() == d and d
            and not re.search(r"[\s\x00-\x1f\x7f]", d) for d in domains):
        raise SystemExit(
            "brief-desensitize-gate 拦截：own_interface_domains 须为"
            f"非空域名字符串清单，实得 {type(domains).__name__}，无配置不放行")
    return re.compile("|".join(re.escape(d) for d in domains), re.I)


# 零宽/不可见格式字符：含 WORD JOINER U+2060、软连字符 U+00AD、
# 双向控制（含隔离符 U+2066-U+2069）、变体选择符、蒙古文变体
# 选择符 U+180B-U+180D、tag 区 U+E0000-U+E007F 等，插入 token
# 中间同样剥掉再扫。
_INVISIBLE = re.compile(
    "[\u00ad\u034f\u061c\u180b-\u180e\u200b-\u200f\u202a-\u202e"
    "\u2060-\u2064\u2066-\u2069\u206a-\u206f\ufe00-\ufe0f\ufeff"
    "\U000e0000-\U000e007f\U000e0100-\U000e01ef]")


def scan(text, domains=None):
    """返回命中类别名列表。domains 缺省从 config.json 读，缺配置 raise SystemExit。"""
    text = _INVISIBLE.sub("", text)
    hits = [name for name, pat in PATTERNS if pat.search(text)]
    if _own_interface_pattern(domains).search(text):
        hits.append("自家接口域名")
    return hits


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    if not os.path.isfile(args[0]):
        # FIFO/目录/不存在干净报错，不在 open 上挂死
        print(f"brief-desensitize-gate: {args[0]} 不存在或不是普通文件",
              file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"brief-desensitize-gate: 读不了 {args[0]}（{e}）", file=sys.stderr)
        return 2
    try:
        hits = scan(text)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    print(f"brief-desensitize-gate: hits={hits}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
