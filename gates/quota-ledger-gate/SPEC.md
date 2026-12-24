# quota-ledger-gate

层级：通用核心。实现：`gates/quota-ledger-gate/gate.py`；对抗测试：`gates/quota-ledger-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

报额度、剩余、百分比时凭印象算，分解对不上。报数前对账本机械重算：`total - sum(used_parts)` 须等于声称剩余，百分比重算误差不超 1；剩余与百分比至少声称一个，省略不许过；超支直接报。

## 触发

任何额度/配额汇报发出前跑一次。

## 输入示例

```bash
cat > ledger.json <<'EOF'
{"total": 100, "used_parts": {"a": 30, "b": 20},
 "claimed_remaining": 50, "claimed_percent_used": 50}
EOF
python3 gates/quota-ledger-gate/gate.py ledger.json
```

## 退出码

0 对账通过；1 对不上或输入不合规。无参数或文件不存在时抛异常以非 0 退出，按拦截处理。

## 边界

只验账本内部自洽，不验账本数字来源；`used_parts` 本身取错数，门查不出来，取数通道另行核对。

## 配置键

无环境变量、不读 `config.json`。
