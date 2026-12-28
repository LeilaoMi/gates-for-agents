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

0 简报合规且贴回路径与注册表一致；1 不合格或名单不在注册表；2 参数错误（含空名单）、缺配置/检查器/注册表、注册表结构不合规（`self_post` 须为布尔）、简报或注册表为 FIFO/目录/非 UTF-8。贴回路径按肯定语义判，否定句（如「不走/不是/无需/不必/勿/严禁/不准/不应该/不要写/莫要/切莫/不通过自贴原话，走代贴原话」「自贴原话不作数」）不算写明被否定的一方，前缀否定词须紧邻路径词（「无需犹豫直接自贴原话」的无需管辖犹豫，不误拦）；后置否定只认直接管辖路径本身的（「自贴原话不走/不得使用/不采用」），「走代贴原话不得改写原文」里不得管辖改写，不误拦肯定路径。

## 边界

自然语言否定词表为枚举式（见退出码列举），未列形态属已知边界，可能漏检或误拦。门查简报与注册表对账，不查成员实际执行时是否照做，执行结果靠黑板原话与夜审。缺配置、检查器或注册表 fail-closed 报错，不派活。

## 配置键

`SWARM_BRIEF_CHECK`（简报检查器路径，缺省用配置 `brief_check_file`，建议指向本仓 `tools/swarm-brief-check.py`）；`GATES_REGISTRY`（注册表路径，缺省用配置 `registry_file`，读 `members[].name/self_post/status` 与 `backup_compute[].name/status`，备用算力默认不能自贴）。

## 血统多样性与额度快照（2026-12-28）

- 注册表每条 lineage 五字段必填：provider/model/quota_pool/evidence/checked；unknown 明写，unknown 同义词一律按 unknown。
- `--author` 给出时查审查者血统：已知同 provider/model/quota_pool 任一不计独立；unknown 明示未证多样；`--require-diverse` 须至少一名已知异血统。
- 简报必填额度快照（逐名状态/重置/核查时刻/来源），耗尽或不可用拦派；快照只代表派活时点，跨日重核。

## 成员状态（status）

- `members[].status` 必填，只认 `formal`/`bench`/`observation`；`backup_compute[].status` 只认 `backup`。缺失、非法、大小写或空格变形一律退出 2，不默认 formal。
- `bench`（备胎不排班）与 `observation`（观察位不计正式）进 `--members` 默认拦截退出 1；调度者明示派才加 `--allow-nonformal`。
- 计数口径：正式成员数只数 `formal`，bench/observation 单列，不混进正式分母。
