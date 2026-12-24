# cron-lateness-gate

层级：通用核心。实现：`gates/cron-lateness-gate/gate.py`；对抗测试：`gates/cron-lateness-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

定时任务迟到补跑后被洗成「正常执行」，或没启动被算进分母稀释。一行两札：到了/迟了分开记，执行分母（实际启动数）与定时分母（有效排期数）分开，迟到阈值事前定（默认 30 分钟），改阈值不回改旧账。提前超阈值单独计数，不洗成准时。

## 触发

定时任务对账、夜跑审计时喂入运行记录。

## 输入示例

输入为 JSON 数组、`{"runs": [...]}` 或 JSONL，每行含 `job`、`scheduled_at`、`started_at`（可为 null 表示没启动）、`status`；时间须带时区偏移的 ISO 8601，无偏移记 bad 行不猜时区。

```bash
python3 gates/cron-lateness-gate/gate.py --threshold-min 30 --fail-on-late runs.jsonl
cat runs.jsonl | python3 gates/cron-lateness-gate/gate.py
```

## 退出码

0 正常；1 有 bad 行或空输入（加 `--fail-on-late` 时有迟到/没到也退出 1）；2 用法错误（阈值非有限正数、缺/坏配置且无 `--threshold-min` 覆盖、多文件参数、文件不存在/非普通文件/非 UTF-8 等）。

## 边界

只按给定阈值现算，不写回任何账本；输入记录本身的真实性（排期是否被改）不在本门范围。重复 JSON 键判违规，不许后键覆盖排期时间洗白迟到。

## 配置键

阈值读 config.json 的 cron_lateness_threshold_minutes，缺配置 fail-closed（exit 2）；--threshold-min 可显式覆盖，覆盖时不读配置，缺配置也能跑。
