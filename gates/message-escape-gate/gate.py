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
import os
import re
import stat
import sys

CLAIM = re.compile(r"已完成|已验证|已部署|已生效|已同步|已结案|结案了|已落地|已接通|验证通过|实测通过")
EVIDENCE = re.compile(
    # GitHub 链接段长有界，避免长 URL 上 \S+ 回溯
    r"读回|实测[:：]?[ \t\u3000]{0,4}\d|exit=\d|http=\d|字节|"
    r"https?://github\.com/[^\s/]{1,100}/[^\s/]{1,100}/(?:pull|issues)/\d+|"
    r"PR ?#\d|commit [0-9a-f]{7}|0 违规|"
    r"\d{1,18}[ \t\u3000]{0,4}\+[ \t\u3000]{0,4}\d{1,18}[ \t\u3000]{0,4}=[ \t\u3000]{0,4}\d{1,18}|sha256|哈希|丢包率?[ \t\u3000]{0,4}\d")
TOTAL = re.compile(r"总数[ \t\u3000]{0,4}(\d{1,18})|共[ \t\u3000]{0,4}(\d{1,18})[ \t\u3000]{0,4}件")
DELIVERY = re.compile(r"\*\*已完成\*\*|\*\*已验证据\*\*")
FIRSTLINE = re.compile(r"pstack|playbook|裁决来源|路由")
MAX_INPUT_BYTES = 64 * 1024 * 1024


def _has_decomp(body, total, total_span):
    """总数分解判定：同条消息里除总数本身外，须有数字能对上总数
    ——某个分项等于总数，或两个分项相加等于总数（如「必问 3、
    搁置 16」对总数 19、「1 + 2 = 3」对总数 3）。旧口径把
    「到期 N」「搁置 N」任意出现都当分解，「总数 19 件，到期 1」
    即可绕过；单个无关数字对不上总数不算分解。"""
    numbers = [int(m.group(0)) for m in re.finditer(r"\d{1,18}", body)
               if not (total_span[0] <= m.start() < total_span[1])]
    if total in numbers:
        return True
    seen = set()
    for n in numbers:
        if total - n in seen:
            return True
        seen.add(n)
    return False


def check(msg):
    body = msg.get("body")
    if body is None:
        body = ""
    if not isinstance(body, str):
        return ["body 非字符串（类型损坏）"]
    hits = []
    if CLAIM.search(body) and not EVIDENCE.search(body):
        hits.append("完成断言无证据标记")
    for m in TOTAL.finditer(body):
        total = int(m.group(1) or m.group(2))
        span = m.span(1) if m.group(1) else m.span(2)
        if not _has_decomp(body, total, span):
            hits.append("总数无分解")
            break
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
    path = sys.argv[1]
    try:
        st = os.stat(path)
    except OSError as e:
        print(f"message-escape-gate: 输入读不了 {path}（{e}）",
              file=sys.stderr)
        return 2
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_INPUT_BYTES:
        print(f"message-escape-gate: 输入须是普通文件且不超 "
              f"{MAX_INPUT_BYTES} 字节（FIFO/超大不读）", file=sys.stderr)
        return 2
    msgs, bad = [], 0
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                # 坏行逐行计数不整批崩：非对象、body 非字符串都记坏行，
                # 其余行照常统计（SPEC：坏行计数并退出 1）
                if not isinstance(obj, dict) or (
                        obj.get("body") is not None
                        and not isinstance(obj.get("body"), str)):
                    bad += 1
                    continue
                msgs.append(obj)
    except (OSError, UnicodeDecodeError) as e:
        print(f"message-escape-gate: 输入读不了/非 UTF-8 {path}（{e}）",
              file=sys.stderr)
        return 2
    if not msgs:
        print(f"message-escape-gate: scanned=0 bad_lines={bad}，"
              "取数失败不许报无逃逸")
        return 1
    escapes = []
    for m in msgs:
        for hit in check(m):
            body = m.get("body") if isinstance(m.get("body"), str) else ""
            escapes.append((m.get("ts", "?"), m.get("chat", "?"), hit,
                            body[:60].replace("\n", " ")))
    print(f"message-escape-gate: scanned={len(msgs)} bad_lines={bad} escapes={len(escapes)}")
    for ts, chat, hit, excerpt in escapes:
        print(f"- [{ts}] [{chat}] {hit}: {excerpt}")
    return 1 if escapes or bad else 0


if __name__ == "__main__":
    sys.exit(main())
