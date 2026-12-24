# gate-escape-audit

门禁逃逸审计：机械扫最近合并/关单，数逃逸，不看自报。

扫三样（the owner 2026-12-24 第一期）：
1. T1/T2 仓最近合并的 PR：代码/CI 改动有没有独立 PASS 绑定 head（证据在 PR 评论/审查）。
2. example-swarm 最近关闭的 issue：单上有没有结论原话。
3. 绕过日志条数（gh_gate bypass.log）。
输出计数分解 + 逃逸清单。只读，不发写请求。
用法：gate-escape-audit.py [--days 7]

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
