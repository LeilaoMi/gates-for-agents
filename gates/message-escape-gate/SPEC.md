# message-escape-gate

层级：通用核心。实现：`gates/message-escape-gate/gate.py`；对抗测试：`gates/message-escape-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

agent 发出的消息里三类逃逸：完成类断言（已完成/已验证/已部署等）同条无证据标记；总数断言同条无分解；任务交付消息首行无 playbook/裁决来源。聊天出口拦不住，事后机械计数，候选由夜审裁决，脚本只计数不判案。

## 触发

夜跑审计时喂入当日消息导出（JSONL）。

## 输入示例

输入 JSONL，每行 `{"ts": "...", "chat": "...", "body": "..."}`。

```bash
python3 gates/message-escape-gate/gate.py messages.jsonl
```

## 退出码

0 无逃逸；1 有逃逸候选、坏行或空输入（空输入不许报无逃逸）；2 用法错误。

## 边界

正则候选清单，误报与漏报都存在：换个说法就能绕过，带证据标记也不等于证据成立。它的价值是计数与抽查入口，不是逐条定罪。

## 配置键

无环境变量。断言词、证据标记、交付格式的正则在 `gate.py` 顶部，按自己的汇报格式调整。
