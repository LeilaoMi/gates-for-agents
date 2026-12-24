# quota-ledger-gate

额度账门（the owner 2026-12-24 定）：报额度必须对账本重算，分解对不上不许报。

输入 JSON 文件：{"total": 100, "used_parts": {"a": 30, "b": 20},
"claimed_remaining": 50, "claimed_percent_used": 50}
校验：total - sum(used_parts) == claimed_remaining；百分比重算误差 ≤1。
用法：quota-ledger-gate.py ledger.json

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
