# time-gate

层级：通用核心。实现：`gates/time-gate/gate.py`；对抗测试：`gates/time-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

代码与测试里写死截止/到期日期，日期一过变成时间炸弹，测试假红或逻辑悄悄失效。只查带到期语义的写死日期（变量名或比较表达式带截止、到期、期限等语义），早于今天的列为候选；历史/旧错语境与带豁免注释的行不查。

## 触发

改门禁脚本与测试后、夜跑审计时扫一遍。

## 输入示例

```bash
python3 gates/time-gate/gate.py            # 无参数扫各门的 gate.py
python3 gates/time-gate/gate.py a.py b.py  # 指定文件
# 行尾加注释 time-gate:allow 可豁免单行
```

## 退出码

0 无候选；1 有写死过期日期或指定文件不存在。

## 边界

只查到期语义的日期字面量，普通历史日期不查；语义靠正则识别，换个命名可能漏检。候选由人确认是真炸弹还是历史标本。

## 配置键

无环境变量。豁免注释为 `time-gate:allow`，写在行内并注明理由。
