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
    ("token 前缀切断形态", re.compile(
        r"\b(?:gh[pousr]_|github_pat_|sk_live_|sk-proj-|xox[baprs]-|"
        r"glpat-|npm_|AIza)[A-Za-z0-9_-]{4,}|"
        # 前缀后被空格切断再接 token 本体（零宽切断在 scan 里先剥零宽，
        # 剥完即还原成上面第一种形态，同样命中）
        r"\b(?:gh[pousr]_|github_pat_)[ \t]+[A-Za-z0-9_-]{4,}")),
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
    parts = [re.escape(d) for d in domains if isinstance(d, str) and d]
    if not parts:
        raise SystemExit("brief-desensitize-gate 拦截：own_interface_domains 为空，"
                         "无配置不放行")
    return re.compile("|".join(parts), re.I)


def scan(text, domains=None):
    """返回命中类别名列表。domains 缺省从 config.json 读，缺配置 raise SystemExit。"""
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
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
    try:
        with open(args[0], encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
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
