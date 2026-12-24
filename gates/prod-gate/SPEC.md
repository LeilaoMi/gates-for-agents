# prod-gate

层级：通用核心。实现：`gates/prod-gate/gate.py`；对抗测试：`gates/prod-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

凭记忆改生产配置，线上现行值与以为的不一致，一写就覆盖。生产写操作前必须有 1 小时内的线上快照：写前先 GET 线上现行值落盘，写前断言快照新鲜，缺失、过期、结构损坏、无来源或哈希、时间在未来，一律抛错拦截。

## 触发

焊在生产写路径里：取线上值后 `save_snapshot`，真正写入前 `assert_fresh_snapshot`。

## 输入示例

```python
from gate import save_snapshot, assert_fresh_snapshot  # gates/prod-gate/gate.py
save_snapshot("service-config", payload, source="GET /config")
assert_fresh_snapshot("service-config")  # 不新鲜直接抛 SystemExit，写操作不得继续
```

## 退出码

库函数断言失败抛 `SystemExit` 带拦截理由，调用方不得捕获后继续写；CLI `gate.py check <name>` 新鲜退出 0、否则退出 1。快照名只许字母数字与 `-_`，非法名同样拦截。

## 边界

快照只存配置结构、不存凭据。快照真实性取决于调用方真的 GET 了线上值；门能查新鲜度与结构，查不了调用方拿假数据落盘，取数通道要可信。

## 配置键

`GATES_HOME`（默认 `~/.gates-for-agents`），快照落 `$GATES_HOME/snapshots/`；最大年龄读 `config.json` 必填键 `prod_snapshot_max_age_seconds`（示例 3600），缺配置 fail-closed，传参只能收紧不能放宽。
