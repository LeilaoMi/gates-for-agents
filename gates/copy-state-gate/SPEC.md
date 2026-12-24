# copy-state-gate

层级：通用核心。实现：`gates/copy-state-gate/gate.py`；对抗测试：`gates/copy-state-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

抄录/摘要副本只抄正文、不带来源与状态，原状态过期后副本继续以「正确」的脸被引用。副本须带一行标记：`〔副本 来源：<出处> 日期：YYYY-MM-DD 状态：<现行/暂定/未决>〕`。三字段齐全且不重复，状态只认白名单，日期须合法且不在未来，状态为现行且超过阈值（默认 90 天）判违规（过期副本应降未决或删除）。

## 触发

改常驻文件后、夜跑审计时扫一遍带标记的副本。

## 输入示例

```bash
python3 gates/copy-state-gate/gate.py notes.md other.md
python3 gates/copy-state-gate/gate.py            # 无参数扫默认常驻文件
python3 gates/copy-state-gate/gate.py --self-test
```

## 退出码

0 全过；1 有违规；2 用法错误（含文件不存在/非普通文件/非 UTF-8、配置非法）。

## 边界

只查已用 `〔副本 …〕` 标记的副本，未标记的抄录查不出来，不等于不存在。围栏代码块与行内代码段是示例豁免（围栏按 CommonMark 口径：闭合围栏须同型、长度不小于开围栏且不带信息串，短围栏关不了长围栏），代价是真标记整体放进反引号也查不出来；未闭合围栏本身违规，其后标记照查，不许借围栏吞噬标记。标记靠写的人自觉，抽查未标记抄录是另一道工序。

## 配置键

`config.json` 可选键（缺配置文件用默认值，文件损坏 fail-closed）：`timezone`（默认 `Asia/Shanghai`，日期口径）、`copy_state_max_current_age_days`（默认 90）、`copy_state_files`（默认 `~/AGENTS.md`、`~/MEMORY.md`、`~/TOOLS.md`）。
