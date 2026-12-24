# guide-gates

层级：通用核心。实现：`gates/guide-gates/gate.py`；对抗测试：`gates/guide-gates/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

四件容易只写进文档、实际没人执行的维护动作：①`slim-audit` 文档瘦身必带审计，旧版每条非空行须在新版有落点或在审计文件登记删除理由；②`compaction` 上下文压缩轮换台账，5 次预警备交接、8 次必须换聊；③`cap-ledger` 能力台账条目（任意标题层级的 `cap-` 标题，零条目不静默通过）须含问题短板、实际效果、主人审核三字段；④`memory-gate` 记忆文件新增行须先在候选台账登记来源，`memory-snapshot` 建基线。

## 触发

瘦身常驻文件、压缩计数变化、能力台账进位、记忆文件变更时分别跑对应子命令。

## 输入示例

```bash
python3 gates/guide-gates/gate.py slim-audit old.md new.md audit.md
python3 gates/guide-gates/gate.py compaction record <chat> <次数>
python3 gates/guide-gates/gate.py compaction check
python3 gates/guide-gates/gate.py cap-ledger ledger.md
python3 gates/guide-gates/gate.py memory-snapshot MEMORY.md
python3 gates/guide-gates/gate.py memory-gate MEMORY.md candidates.md
```

## 退出码

0 通过；1 有未登记行/压缩达 8 次/台账缺字段或零条目/记忆新增未登记；未知子命令（含 compaction 未知子命令）退出 2。无参数、参数缺失/多余、输入文件不存在或状态损坏打印用法/错误以 exit 2 退出，不抛 traceback。

## 边界

字段名与阈值（5/8 次）写死在实现里，改口径改代码并补测试。`memory-gate` 只查新增行是否在候选台账出现，不判来源真伪。登记判定（slim-audit 审计文件与 memory-gate 候选台账同口径）：登记行归一化空白后与目标行全等、以目标行开头后接分隔符、或分隔段与目标行全等才算登记，正文任意位置子串出现不算。

## 配置键

`GATES_HOME`（默认 `~/.gates-for-agents`），状态落 `$GATES_HOME/guide-gates-state.json`。
