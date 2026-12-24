#!/usr/bin/env python3
"""消息逃逸门：机械扫 agent发出的消息，数三类逃逸候选。

输入 JSONL，每行 {"ts": "...", "chat": "...", "body": "..."}（夜审从聊天记录导出）。
查三样：
1. 完成类断言（已完成/已验证/已部署/已生效/结案/已同步…）同条消息无证据标记
   （读回/实测/链接/字节数/退出码/计数分解等）。
2. 总数断言（总数 N / 共 N 件）同条无分解（a + b = N 或分项列举）。
3. 任务交付（带「已完成/已验证据」四栏）首行无 playbook/裁决来源。
输出计数分解 + 逃逸候选清单。候选由夜审裁决，脚本只计数不判案。
用法：message-escape-gate.py messages.jsonl
"""
import json
import re
import sys

CLAIM = re.compile(r"已完成|已验证|已部署|已生效|已同步|已结案|结案了|已落地|已接通|验证通过|实测通过")
EVIDENCE = re.compile(
    # GitHub 链接段长有界，避免长 URL 上 \S+ 回溯
    r"读回|实测[:：]?[ \t\u3000]{0,4}\d|exit=\d|http=\d|字节|"
    r"https?://github\.com/[^\s/]{1,100}/[^\s/]{1,100}/(?:pull|issues)/\d+|"
    r"PR ?#\d|commit [0-9a-f]{7}|0 违规|"
    r"\d{1,18}[ \t\u3000]{0,4}\+[ \t\u3000]{0,4}\d{1,18}[ \t\u3000]{0,4}=[ \t\u3000]{0,4}\d{1,18}|sha256|哈希|丢包率?[ \t\u3000]{0,4}\d")
TOTAL = re.compile(r"总数[ \t\u3000]{0,4}(\d{1,18})|共[ \t\u3000]{0,4}(\d{1,18})[ \t\u3000]{0,4}件")
DECOMP = re.compile(r"\d{1,18}[ \t\u3000]{0,4}\+[ \t\u3000]{0,4}\d{1,18}[ \t\u3000]{0,4}=[ \t\u3000]{0,4}\d{1,18}|\d{1,18}[ \t\u3000]{0,4}件[（(]|到期[ \t\u3000]{0,4}\d{1,18}|搁置[ \t\u3000]{0,4}\d{1,18}")
DELIVERY = re.compile(r"\*\*已完成\*\*|\*\*已验证据\*\*")
FIRSTLINE = re.compile(r"pstack|playbook|裁决来源|路由")


def check(msg):
    body = msg.get("body") or ""
    hits = []
    if CLAIM.search(body) and not EVIDENCE.search(body):
        hits.append("完成断言无证据标记")
    if TOTAL.search(body) and not DECOMP.search(body):
        hits.append("总数无分解")
    if DELIVERY.search(body):
        first = body.strip().splitlines()[0] if body.strip() else ""
        if not FIRSTLINE.search(first):
            hits.append("任务交付首行无 playbook/裁决来源")
    return hits


def main():
    if sys.argv[1:] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    msgs, bad = [], 0
    for line in open(sys.argv[1], encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                obj = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if not isinstance(obj, dict):
                bad += 1
                continue
            msgs.append(obj)
    if not msgs:
        print("message-escape-gate: scanned=0，取数失败不许报无逃逸")
        return 1
    escapes = []
    for m in msgs:
        for hit in check(m):
            escapes.append((m.get("ts", "?"), m.get("chat", "?"), hit,
                            (m.get("body") or "")[:60].replace("\n", " ")))
    print(f"message-escape-gate: scanned={len(msgs)} bad_lines={bad} escapes={len(escapes)}")
    for ts, chat, hit, excerpt in escapes:
        print(f"- [{ts}] [{chat}] {hit}: {excerpt}")
    return 1 if escapes or bad else 0


if __name__ == "__main__":
    sys.exit(main())
