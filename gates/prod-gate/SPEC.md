# prod-gate

生产写快照门（the owner 2026-12-24 定）：生产写操作前必须有 1 小时内的线上快照。

用法（库）：from prod_gate import assert_fresh_snapshot, save_snapshot
- 写前先 GET 线上现行值，save_snapshot(name, payload) 落盘带时间戳。
- assert_fresh_snapshot(name) 在快照缺失或超过 3600 秒时抛错，写操作不得继续。
快照目录 ~/workspace/gates/snapshots/，只存配置结构，不存凭据。

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
