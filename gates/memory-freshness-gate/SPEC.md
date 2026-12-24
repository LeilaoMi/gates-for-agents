# memory-freshness-gate

层级：通用核心。实现：`gates/memory-freshness-gate/gate.py`；对抗测试：`gates/memory-freshness-gate/test_gate.py`。

## 防什么

新会话（或压缩后的会话）开场只读落盘文件。状态变化只留在聊天里、没写进记忆文件，下一会话读到的就是旧大脑，还会照旧状态继续干。本门机械查记忆表面有没有被更新、账对不对得上：

1. 记忆文件存在、是普通文件、字节数不超上限（上限逼瘦身，防记忆膨胀到读不完）。
2. 待办注册表的 `last_reconciled` 恰一行、日期合法、不是未来日期、距今不超配置天数（对账过期说明待办清单没人维护）。
3. 记忆文件与 live-state 文件的 mtime 距今不超配置小时数（有活动的日子大脑必须被碰过）。
4. 今日日记文件存在且是普通文件。

## 触发

夜跑审计；或每次会话收尾、状态变化落盘后顺手跑。

## 输入示例

```bash
python3 gates/memory-freshness-gate/gate.py
```

## 退出码

0 无违规；1 有违规（逐条打印 `VIOLATION ...`）；2 用法错误或缺配置/缺必填键（fail-closed，不静默放行）。`--self-test` 跑合成用例后仍跑正式检查，两者都过才 0；仅当配置指向仓内 `config.example.json` 占位示例时明说跳过正式检查。

## 边界

查更新与一致性，查不了语义完整性：某个决定漏写进记忆文件，本门看不见，那部分靠事后逃逸计数与审查。mtime 只证明时间戳新，不证明内容新；本门是自律门，不是防故意伪造时间戳的安全边界。日期按配置 `timezone` 计算（缺省 `Asia/Shanghai`）。

## 配置键

`config.json` 必填键：`memory_file`、`memory_byte_cap`、`pending_decisions_file`、`live_state_file`、`diary_dir`、`memory_reconcile_max_age_days`、`memory_mtime_max_age_hours`；可选键 `timezone`。路径支持 `~` 展开。时间注入环境变量 `MF_NOW` 仅 `MF_TEST=1`（精确匹配）时生效，供测试用，正式运行忽略。
