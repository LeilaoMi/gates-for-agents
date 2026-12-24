# Codex 与通用 CLI agent 接入

- 所有对外写操作收敛到包装器入口（一个脚本），门判定焊在入口里，agent 绕不过去。
- 失败命令重跑前过 retry-gate；报额度前过 quota-ledger-gate；多 agent 审查用 wait-all-gate 登记全集。
- 无 hook 的 agent（网页版、托管助理）：靠派活简报门加黑板原话门加夜跑逃逸审计，半机械，边界写明。
