# stale-memory-gate

层级：通用核心。实现：`gates/stale-memory-gate/gate.py`；对抗测试：`gates/stale-memory-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

事项已经关闭，记忆文件里还写成待定，后续 agent 照着旧状态继续跟进。从待办注册表「已关闭」节提取关键词（行格式 `- YYYY-MM-DD 事项：处置`，日期前缀剥离后取冒号前事项名；只取该节、截断到下一节为止，后面章节的列表行不算已关闭事项；外加配置的手工别名表），扫配置指定的记忆文件（支持 glob）：同一句（。；; 分隔）里同时命中已关闭关键词与待定词、且该句不带关闭词的，列为过旧候选——关闭词豁免按句不按整行（同行另一句的「已结案」不豁免本句），关键词每处出现都查、不只首处。

## 触发

夜跑审计；关闭事项后顺手扫一遍记忆表面。

## 输入示例

```bash
python3 gates/stale-memory-gate/gate.py
```

## 退出码

0 无候选；1 有过旧候选，或被扫文件取数失败（全不存在、FIFO/目录/非 UTF-8，取数失败不许报无过旧）；2 配置或用法错误（缺配置、配置类型不对、注册表缺失或读不了，fail-closed 不静默降级）。

## 边界

候选清单不是定罪：历史叙述里提到已关闭事项可能误报，由夜审裁决。被扫文件与别名表从配置读，示例是占位值，按自己的记忆布局调整；缺配置 fail-closed 报错。

## 配置键

`config.json` 必填键：`stale_aliases`、`stale_memory_files`；可选键 `pending_decisions_file`（缺省 `$GATES_HOME/pending-decisions.md`）。
