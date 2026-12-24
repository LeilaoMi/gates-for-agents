# retry-gate

层级：通用核心。实现：`gates/retry-gate/gate.py`；对抗测试：`gates/retry-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

同一命令同参数原样重跑，烧额度烧时间还不换方法。1 小时内同命令（归一化后哈希）第 3 次起拦截；带 `--changed` 说明换了什么变量可放行并记账，但带新变量重试满 3 次同样拦，停下来换路径。

## 触发

失败命令重跑前先过门；接入方式是在执行包装器里重跑前调用。

## 输入示例

```bash
python3 gates/retry-gate/gate.py check "<命令>"
python3 gates/retry-gate/gate.py check "<命令>" --changed "换了什么变量"
```

## 退出码

0 放行；1 拦截；2 用法错误。`--changed` 说明至少 4 字，太短按拦截处理。

## 边界

只认命令文本归一化后的相同，改个空格大小写仍算同命令，换参数值算新命令。账本是本地文件，换机器不共享计数。

## 配置键

`GATES_HOME`（默认 `~/.gates-for-agents`），账本 `$GATES_HOME/retry-ledger.jsonl`；窗口与上限常量 `WINDOW=3600` 秒、`LIMIT=2`。
