# 原话块格式示例（original-block）

成员结论原文贴上黑板 / PR 时的格式。gh-gate 合并门与黑板关单门按此格式
机械核对：原话块的 sha256 必须能重算对得上，只有摘要、只有哈希字样不算。
格式口径以 `gates/gh-gate/gate.py` 的 `_original_block_hash` 与
`_evidence_verdict` 为准，本文件是可直接照抄的示例（占位值须换成真实值）。

## 格式规则

- 原话块三行起止：`<!-- original-begin sha256=<64 位小写 hex> -->`、
  原文、 `<!-- original-end -->`。哈希 = 原文（起止标记之间、不含标记行）
  的 UTF-8 字节 sha256；原文末尾多一个换行的算法门也认，示例按不带尾换行算。
- 成员头在正文前三行内，二选一：自贴头 `[成员名]`，或代贴头
  `代贴原话｜成员：成员名`。成员名须在 config 的 `members` 名单内。
- 合并证据还须在原话块内写明绑定的完整 head 与当前仓全称+PR 号
  （如 `审查 exampleowner/example-public#7`，跨行「仓名换行 PR #号」
  也认；或黑板评论头绑定且块内无他仓冲突），并附黑板评论链接
  （`https://github.com/<黑板仓>/issues/<号>#issuecomment-<评论号>`），
  门会取回黑板评论核对同一哈希的原话块。
- 原文逐字不改：改一字哈希就对不上。调度者的判断另条发布、排在原话之后，
  不写进原话块。

## 自贴示例（成员自己贴）

[MemberA] 独立审查
head: 0123456789abcdef0123456789abcdef01234567
黑板原话：https://github.com/exampleowner/example-swarm/issues/1#issuecomment-42
<!-- original-begin sha256=e38d9668c3c1e9fcc3cc2753fe8721684402357c161d657487ab1f0068765e79 -->
裁决：PASS+NOTES
绑定 head 0123456789abcdef0123456789abcdef01234567
审查 exampleowner/example-public#7
独立审查结论原文示例：逐项核过，阻塞项无，备注一条。
<!-- original-end -->

## 代贴示例（调度者逐字转发）

代贴原话｜成员：MemberB
head: 0123456789abcdef0123456789abcdef01234567
黑板原话：https://github.com/exampleowner/example-swarm/issues/1#issuecomment-43
<!-- original-begin sha256=1d19f8d88f21de32e5991e71d4e2befe8f272f2fe58a4171fb5836acf9fc6e68 -->
裁决：FAIL
绑定 head 0123456789abcdef0123456789abcdef01234567
审查 exampleowner/example-public#7
独立审查结论原文示例：发现一处阻塞，修复后重新送审。
<!-- original-end -->

## 重算验证

```bash
python3 - <<'EOF'
import hashlib, re
text = open("examples/original-block.md", encoding="utf-8").read()
for digest, inner in re.findall(
        r"<!-- original-begin sha256=([0-9a-f]{64}) -->\n(.*?)\n<!-- original-end -->",
        text, re.S):
    ok = hashlib.sha256(inner.encode()).hexdigest() == digest
    print(digest[:12], "OK" if ok else "MISMATCH")
EOF
```

预期：两行都输出 `OK`。示例里的 head、黑板链接、成员名都是占位值，
正式使用换成被审 PR 的真实 head、真实黑板评论链接与 config 名单内的成员名。
