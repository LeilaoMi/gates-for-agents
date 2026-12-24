# swarm-dispatch-gate

层级：多 agent 协作。实现：`gates/swarm-dispatch-gate/gate.py`；对抗测试：`gates/swarm-dispatch-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

派活简报字段不全就发出，或结论贴回方式与成员能力对不上：能自贴原话的成员被安排代贴/直回，原文不上黑板；不能自贴的没安排代贴，结论无落点。本门先跑简报必填字段检查，再按注册表核对每名成员的自贴能力与简报写的贴回路径，混合名单两种都要写明。

## 触发

派活发出前跑，不过不派。简报模板见 `tools/brief-template.md`，注册表示例见 `tools/registry.example.json`。

## 输入示例

```bash
SWARM_BRIEF_CHECK=tools/swarm-brief-check.py GATES_REGISTRY=registry.json \
  python3 gates/swarm-dispatch-gate/gate.py brief.md --members agent-a,agent-c
```

## 退出码

0 简报合规且贴回路径与注册表一致；1 不合格或名单不在注册表；参数错误由 argparse 退出 2。

## 边界

门查简报与注册表对账，不查成员实际执行时是否照做，执行结果靠黑板原话与夜审。缺配置、检查器或注册表 fail-closed 报错，不派活。

## 配置键

`SWARM_BRIEF_CHECK`（简报检查器路径，缺省用配置 `brief_check_file`，建议指向本仓 `tools/swarm-brief-check.py`）；`GATES_REGISTRY`（注册表路径，缺省用配置 `registry_file`，读 `members[].name/self_post` 与 `backup_compute[].name`，备用算力默认不能自贴）。
