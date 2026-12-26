# handoff-return-gate

层级：多 agent 协作。实现：`gates/handoff-return-gate/gate.py`；对抗测试：`gates/handoff-return-gate/test_gate.py`。

## 防什么

子 agent 静默漏做一块，主 agent 看到「完成了」就往下走。交回结论必须带「我做了什么 + 我没做什么 + 置信度」三段，简报范围逐项编号 S1..Sn 对账：每项恰好出现在一段，两段都有、两段都无、同段重复、同行打包、藏未登记任务都拦截；置信度必须逐项绑证据类型（实测/读码/推测/未验证，每项编号所在行须带证据词），只有百分比不算。`--scope` 必填：无范围无法对账，按用法错误退出 2，不报 PASS。

## 触发

收子 agent / 审查者结论、计入等齐裁决之前跑。

## 输入示例

```bash
python3 gates/handoff-return-gate/gate.py conclusion.md --scope S1,S2,S3
```

## 退出码

0 通过；1 结构缺陷（缺段/空段/漏项/打包/置信度无证据）；2 用法或读取错误。

## 边界

只判结构，不做同义词穷举：谓词表只含最常见未做词，生僻说法靠独立审查补。围栏代码块与引用行不计入段内容，防模板冒充。
