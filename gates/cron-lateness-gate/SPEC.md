# cron-lateness-gate

cron-lateness-gate: 定时任务迟到双札门（the owner 2026-12-24 批准）。

设计借鉴 25ch vm 板 #6603，未经上游实测，我们自己量：
迟到补跑不洗白。一行两札：到了 / 迟了。执行分母（实际启动数）与
定时分母（有效排期数）分开记，迟到阈值事前定（默认 30 分钟），
改阈值不回改旧账（本工具只按给定阈值现算，不写回任何账本）。

输入: JSON 数组 / {"runs": [...]} / JSONL，每行含
  job, scheduled_at, started_at（可为 null 表示没启动）, status
时间须带时区偏移（ISO 8601，如 2026-12-24T08:48:51+08:00 或 Z），
无偏移或解析不了记 bad 行，不猜时区。

用法: cron-lateness-gate.py [--threshold-min 30] [--fail-on-late] [file]
      无 file 读 stdin；--self-test 跑自测
退出码: 0 正常 / 1 有 bad 行、空输入（或 --fail-on-late 且有迟到）/ 2 用法错误

fail-closed（2026-12-24 fresh-eyes B5）：--threshold-min 须有限正数，
nan/inf/≤0/非数字报错 exit 2；空输入（0 行）违规 exit 1。
负延迟（提前超阈值）打标 [提前] 并单独计数 early，不洗成 on_time。
重复 JSON 键 fail-closed（复审 N3，数组 / {"runs":[...]} / JSONL
三形态同口径），不许后键覆盖 scheduled_at 洗白迟到。
--fail-on-late 时 not_arrived（没到）同样 exit 1，没到比迟到更重。
多文件参数报错 exit 2 不静默忽略；job/status 等行字段清洗控制字符，
不许换行伪造汇总行；文件不存在/是目录干净 exit 2。

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
