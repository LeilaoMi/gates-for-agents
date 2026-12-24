# gh-gate

GitHub 写入硬门（gh-agent.py / gh-pat.py 共用，the owner 2026-12-24 批准接线）。

三道门，fail-closed，绕过必须带理由并写审计日志：
1. 裸引用门：写请求 body 含裸 #编号拦下（example-swarm#117 误链旧错）。
   例外 GH_ALLOW_BARE_REF=1 仅供代贴原话工具（原话逐字不改）。
2. 合并门：PUT /pulls/N/merge 前取 PR/文件/评论实物判定——
   T1/T2 代码/CI 改动必须有独立 PASS 绑定当前 head（证据在 PR 评论/审查里；
   作者自验、CI 绿、CodeRabbit 评论不算），未注册仓先分类再合。
   旧错标本：preferred-sub-generator#43 自写自审。
3. 黑板关单门：PATCH example-swarm issue state=closed 前查结论原话在单上，
   只有摘要不许关。旧错标本：example-swarm#117。
4. 派活简报门（2026-12-24 the owner 批准接入口）：POST example-swarm issue 且
   labels 含 swarm 与任一 agent:<成员> 时，body 须过 swarm-brief-check
   全部必填字段（含结论贴回路径二选一）；不过不许开单，派活不成立。
   旧错标本：example-swarm#117 简报没写贴回路径，Pally 结论未上黑板。
5. 公开面扫描门（2026-12-24 the owner 定）：公开仓写请求的 title/body/文件内容
   命中自家接口域名或 token 形态直接拦；私有仓豁免。旧错标本：
   checker 接口域名曾暴露在公开产物。

绕过：GH_GATE_BYPASS_REASON="理由" 时放行并追加审计日志
~/workspace/gate-hardening-20261224/bypass.log（jsonl）。无理由不绕。

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
