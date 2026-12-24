# rule-ledger-gate

层级：通用核心。实现：`gates/rule-ledger-gate/gate.py`；对抗测试：`gates/rule-ledger-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

规则只加不删、越积越厚，最后没人执行。基线日期之后的每条新增规则须配对降级一条旧规则（一对一、名称全等、自配不算），或带批准豁免（批准人称呼、合法日期、引号原话齐全，否定语义不许冒充豁免）；每条降级须含墓碑五字段：防什么、最后拦住、降到、恢复信号、观察场面（按场面次数不按天数）。条目格式严格，标记出现在非规范行一律报格式违规，不静默跳过。

## 触发

往规则台账加规则或降级规则后跑；夜跑审计复核。

## 输入示例

台账条目格式：`- [add] YYYY-MM-DD <规则名> 配对降级：<旧规则名>`、`- [demote] YYYY-MM-DD <规则名> | 防什么：… | 最后拦住：… | 降到：… | 恢复信号：… | 观察场面：3`。

```bash
python3 gates/rule-ledger-gate/gate.py ledger.md
python3 gates/rule-ledger-gate/gate.py --self-test
```

## 退出码

0 全过；1 有违规；2 用法错误。

## 边界

豁免里批准人称呼读配置 `owner_word`（必填，缺配置 fail-closed），换成你自己的批准人称呼再用。闭合代码块内示例不计，未闭合代码块本身违规且其后条目照计。门查台账形式，不查规则本身是否合理。

## 配置键

`GATE_RULE_LEDGER` 指定默认台账路径（缺省当前目录 `rule-ledger.md`）；`config.json` 必填键 `owner_word`（缺配置 fail-closed）；可选键 `rule_ledger_baseline`（默认 `2026-12-24`，换成你的台账基线日）、`timezone`（默认 `Asia/Shanghai`，豁免日期口径）。
