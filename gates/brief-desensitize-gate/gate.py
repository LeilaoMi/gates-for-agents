#!/usr/bin/env python3
"""简报脱敏门（the owner 2026-12-24 定）：派活简报发出前扫凭据/自家接口/个人信息。

用法：brief-desensitize-gate.py <简报文件>   # 命中退出 1，值不回显
"""
import re
import sys

PATTERNS = [
    ("token 形态", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
                              r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|"
                              r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("自家接口域名", re.compile(r"example-own\.workers\.dev|exampleowner\.cc\.cd|mail\.exampleowner", re.I)),
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("邮箱", re.compile(r"[\w.+-]+\s*(?:@|\[at\]|\(at\))\s*[\w-]+\.[\w.]+", re.I)),
    ("身份证", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")),
    ("IP", re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")),
]


def scan(text):
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    return [name for name, pat in PATTERNS if pat.search(text)]


def main():
    text = open(sys.argv[1], encoding="utf-8").read()
    hits = scan(text)
    print(f"brief-desensitize-gate: hits={hits}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
