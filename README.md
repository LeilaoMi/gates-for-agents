# gates-for-agents

[![ci](https://github.com/LeilaoMi/gates-for-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/LeilaoMi/gates-for-agents/actions/workflows/ci.yml)

文档管不住 agent 犯错，必须加门禁。写进文件的规矩不算数，能机械拦截、对账、到期询问的才算数。

一套给 AI agent 用的通用门禁：每道门防一类真实犯过的错，fail-closed，绕过必须带理由记审计，逃逸可计数。参考实现 Python 标准库零依赖，个性化参数全部走配置，仓里不带任何个人值。

## 结构

- `gates/<name>/SPEC.md` — 防什么错、触发点、边界（半机械的写明半机械）
- `gates/<name>/gate.py` — 参考实现
- `gates/<name>/test_gate.py` — 对抗测试，没测试的门不算门
- `config.example.json` — 复制为 `config.json` 填自己的域名、名册、仓名、阈值
- `adopt/` — 各 agent 的接入方法：Claude Code / Cursor / Codex 与通用 CLI / 无 hook 的 agent
- `principles.md` — 门禁五原则

## 快速开始

1. 复制 `config.example.json` 为 `config.json`，填自己的值。
2. 按 `adopt/` 里你用的 agent 接入写入入口与夜跑审计。
3. 跑全部测试：`python3 run-tests.py`

## 门清单

写入入口：gh-gate（裸引用/公开面/派活简报/合并独立审查/关单原话）、brief-desensitize-gate、delete-gate、prod-gate、retry-gate
断言：claim-gate、message-escape-gate、quota-ledger-gate
状态对账：roster-count-gate、stale-memory-gate、copy-state-gate、wait-all-gate、time-gate
治理：rule-ledger-gate、cron-lateness-gate、silence-log-gate、gate-escape-audit、guide-gates、swarm-dispatch-gate

## 贡献规矩

新门进仓必须带：SPEC、对抗测试、独立审查记录（作者自写自测不算验证）。门也会错，所以门也要被审。
