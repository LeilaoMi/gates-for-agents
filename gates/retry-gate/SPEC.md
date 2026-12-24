# retry-gate

重试门（the owner 2026-12-24 定）：同一命令同参数原样重跑超限拦截，逼换方法。

账本 ~/workspace/gates/retry-ledger.jsonl，每行 {ts, hash, cmd}。
用法：retry-gate.py check "<命令>"   # 记录一次尝试；1 小时内同命令第 3 次起拦截
      retry-gate.py check "<命令>" --changed "换了什么变量"  # 有新变量放行并记账

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
