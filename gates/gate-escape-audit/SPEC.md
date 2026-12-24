# gate-escape-audit

层级：多 agent 协作。实现：`gates/gate-escape-audit/gate.py`；对抗测试：`gates/gate-escape-audit/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

门禁被绕过却没人计数，逃逸长期不可见。夜跑机械扫三样：生产/工具仓（分级 T1/T2，见术语表）近期合并的 PR 有没有独立 PASS 绑定 head；黑板仓近期关闭的 issue 上有没有结论原话；绕过审计日志条数。输出计数分解加逃逸清单，只读不发写请求。

## 触发

夜跑审计定时跑，逃逸数进复盘；同类逃逸反复出现就补机械门。

## 输入示例

```bash
python3 gates/gate-escape-audit/gate.py --days 7
```

## 退出码

0 无逃逸；1 有逃逸（绕过日志有条数即计逃逸）。取数失败、注册表读不了、缺配置一律非 0 退出，按审计失败处理、不许报无逃逸。`--days` 须 1..3650，负数/0 用法错误退出 2。单次取数有超时与输出上限，注册表/绕过日志须普通文件（FIFO 不读），超时/超限登记取数失败。

## 边界

取数失败（包装器非零、输出非 JSON、注册表读不了、缺配置）一律非零退出，不许把取数失败报成逃逸 0。只扫近期窗口与注册表登记的仓，未登记仓不在审计范围。判定复用 gh-gate 的合并/关单判定，取数依赖自备 GitHub 读包装器，不是开箱即跑（见配置键）。PR 文件清单另与 PR 详情 `changed_files` 权威总数对账：GitHub 文件接口上限 3000，清单条数与总数不一致（含超上限截断）或总数取不到，登记取数失败，该 PR 不做纯文档豁免、不计已查。

## 配置键

`GH_WRAPPER`：GitHub 读包装器脚本路径（默认 `gh`；审计自己用 Python 调用，只填脚本路径、不要带解释器，调用形如 `python3 <wrapper> GET <path>` 输出 JSON）；`config.json` 必填键 `blackboard_repo`，注册表路径用 `GATES_REGISTRY` 或配置 `registry_file`；绕过日志在 `$GATES_HOME/bypass.log`。
