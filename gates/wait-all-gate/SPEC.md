# wait-all-gate

层级：多 agent 协作。实现：`gates/wait-all-gate/gate.py`；对抗测试：`gates/wait-all-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

多 agent 审查结论没齐就汇总裁决、派活修复，来一条派一条，最后口径打架。先登记全集名单，逐份记到齐，超时豁免须带理由留痕且豁免数不许达名册半数；报告时没齐直接拦截并列缺谁。已登记的任务不许重新 init 收缩名册。

## 触发

多 agent 审查/复核派活时 init，结论回流时 add，汇总前 report。

## 输入示例

```bash
python3 gates/wait-all-gate/gate.py init task-1 agent-a,agent-b,agent-c
python3 gates/wait-all-gate/gate.py add task-1 agent-a
python3 gates/wait-all-gate/gate.py waive task-1 agent-c "超时无响应，理由留痕"
python3 gates/wait-all-gate/gate.py report task-1
```

## 退出码

0 成功或已等齐；1 没齐、名单外成员、豁免理由太短、豁免达半数、重复 init、任务名非法（只许字母数字-_，防路径遍历）、任务未登记或状态文件损坏；2 未知子命令或参数缺失。

## 边界

记的是「结论到齐」这个事实，不判结论质量；add 的真实性靠调度者登记，结论原文仍须上黑板核对。状态是本地 JSON 文件，多机调度不共享。

## 配置键

`GATES_HOME`（默认 `~/.gates-for-agents`），状态落 `$GATES_HOME/wait-all/<task>.json`，结构 `{roster, received, waivers}`。
