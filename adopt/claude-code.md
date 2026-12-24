# Claude Code 接入

- 写入入口门：用 PreToolUse hook 拦 Bash 里的 GitHub 写命令，调用 `gates/gh-gate/gate.py` 的 `gate_write`；拦截时返回非零并把理由给模型。
- 派活简报发出前跑 `brief-desensitize-gate`；删文件前跑 `delete-gate check`。
- 夜跑审计：定时任务每晚跑 message-escape、roster-count、stale-memory、time、rule-ledger，结果进复盘。
- 能硬拦：写入入口类。只能事后数：聊天出口断言。
