# roster-count-gate

层级：多 agent 协作。实现：`gates/roster-count-gate/gate.py`；对抗测试：`gates/roster-count-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

常驻文件里的关键计数各写各的，名册变了旧数字还留着。查三样：文件里「N 名」与配置名册（核心圈、黑板圈、总数，且核心加黑板须等于总数）不一致的；记忆文件字节数超配置上限；待办注册表声明总数与到期加搁置的机械重算对不上。

## 触发

夜跑审计；名册人数变化后全量扫一遍带数字的文件再宣布登记完成。

## 输入示例

```bash
python3 gates/roster-count-gate/gate.py
```

## 退出码

0 全部对上；1 有不一致、缺被扫文件/记忆文件或注册表缺失；2 用法错误（多余参数）或配置缺失/损坏/缺必填键（fail-closed 报错）。

## 边界

历史语境（明示旧口径、带日期的旧记录）由夜审裁决，脚本只列候选；区间写法（如 2–3 名）不算名册数。期望值全部从配置读，示例配置是占位人数，不换成自己的名册口径会误报；缺配置 fail-closed 报错。

## 配置键

`config.json` 必填键：`roster.core`、`roster.blackboard`、`roster.total`、`memory_byte_cap`、`memory_file`、`memory_files`；可选键 `pending_decisions_file`（缺省 `$GATES_HOME/pending-decisions.md`）。
