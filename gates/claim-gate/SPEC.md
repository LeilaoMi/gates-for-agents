# claim-gate

层级：通用核心。实现：`gates/claim-gate/gate.py`；对抗测试：`gates/claim-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

没有对齐证据就断言「已完成/已验证/可用」，或报「不存在/无异常」却没写清搜索范围。证据包分三级：L2 用户路径已验、L1 只有代理路径证据或仍有待确认项、L0 无对齐证据。断言的 subject/path/version/scope 四字段必填；证据 kind 是白名单（对齐类才支撑 L2，代理类封顶 L1，未知 kind 不支撑任何等级）；带失败标记的证据（状态非成功词、passed 非真、exit_code 非 0 等，类型严格判定）不支撑断言。`claim_type=absence` 须带搜索范围、未搜范围、阳性对照与停止条件；`claim_type=silence` 须分真空/取数失败/无对象，取数失败不能支撑无异常，真空须同路径已知件探针引得到。筛选/评估类报告（`report_type=screening|evaluation`）须带 criteria 并标明标准来源，自加标准封顶 L1；`report_type` 必填（screening/evaluation/other），缺失或未知值判 L0，不许省略绕门。absence 各字段须至少 2 个可见字符（合法短范围如 searched=["all"]、not_searched="none" 不误拒，单字符/纯标点/零宽填充判 L0）。`pending` 须为字符串数组、`channel_health` 出现时须为字符串，类型混淆一律 L0。

## 触发

汇报完成、可用、不存在、无异常之前，把断言与证据组装成证据包过门；等级决定汇报措辞，L0 不许写成结论。

## 输入示例

```bash
printf '%s' '{"claim":{"subject":"demo","path":"cli","version":"1","scope":"local"},"report_type":"other","evidence":[],"pending":[]}' | python3 gates/claim-gate/gate.py
# 输出 claim-gate: L0 ...（无对齐证据）
python3 gates/claim-gate/gate.py pack.json   # 或从文件读
```

## 退出码

L0 退出 1；L1/L2 退出 0；用法错误（参数过多、文件读不了）退出 2。畸形输入、重复 JSON 键一律判 L0，不崩溃、不半截输出裁决。

## 边界

门判的是证据包的结构与对齐关系，不判证据本身真伪：伪造一份字段齐全的证据包能过门，证据真实性靠取证通道与独立审查。L1 是「代理路径已验」，汇报时不许升级成用户路径已验。

## 配置键

无环境变量、不读 `config.json`。kind 白名单与成功词表在 `gate.py` 常量里，扩展词表先改代码并补对抗测试。
