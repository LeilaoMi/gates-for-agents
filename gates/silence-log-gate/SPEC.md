# silence-log-gate

层级：通用核心。实现：`gates/silence-log-gate/gate.py`；对抗测试：`gates/silence-log-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

监控/watcher 报「安静、无异常」时把取数失败洗成真空。结果词表封闭：quiet 类与 non-quiet 类之外一律违规，新增词先改词表。quiet 必须分清真空、取数失败、无对象；真空须带同路径已知件探针且探针引得到；取数失败记成 quiet 是违规；quiet 且计数大于 0 自相矛盾。坏 JSON、重复键、空输入一律违规，不许以没数据冒充无异常。

## 触发

watcher 日志落盘前或夜跑审计时扫日志。

## 输入示例

输入 JSONL，每行如 `{"result": "quiet", "reason": "true-empty", "count": 0, "probe": {"known_item": "...", "result": "found"}}`。

```bash
python3 gates/silence-log-gate/gate.py watcher.jsonl
cat watcher.jsonl | python3 gates/silence-log-gate/gate.py
```

## 退出码

0 全过；1 有违规；2 用法错误。

## 边界

门查日志自洽与分类齐全，不查探针是否真的跑过；探针真实性靠 watcher 实现与抽查。

## 配置键

无环境变量。结果词表与 reason 词表在 `gate.py` 常量里，扩展先改词表并补对抗测试。
