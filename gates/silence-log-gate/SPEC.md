# silence-log-gate

silence-log-gate: watcher 日志静默三分类门（the owner 2026-12-24 批准）。

设计借鉴 25ch vm 板 #12140，未经上游实测，我们自己量：
报 quiet/empty/no-change 必须分清真空 / 取数失败 / 无对象。
- result 词表封闭（2026-12-24 fresh-eyes B3，fail-closed）：
  quiet 类 {quiet, empty, no-change}，non-quiet 类
  {error, failed, changed, found, alert}。词表外一律记 bad 违规，
  含中文「无异常」、no_change、ok，不许默认 non_quiet 放行。
  新增 result 词须先改本词表，不许日志先行。
- result 为 quiet 类时 reason 必填且 ∈
  {true-empty, fetch-failed, no-target}
- reason=true-empty 时 probe 必填，probe.known_item 须非空字符串且
  probe.result == "found"（同路径已知件探针引得到，才算真安静）
- reason=fetch-failed 却记 result=quiet 是把取数失败洗成无异常，违规
  （应记 result=error 之类）
- quiet 类且 count>0 自相矛盾，违规；quiet 类 count 在场时须为
  非负整数，"3"/true/NaN/[3]/-1 等类型混淆一律违规（复审 N5）；
  probe.known_item 须有可见内容，零宽/纯空白填充违规（N5）
- 坏 JSON / 重复 JSON 键 / 非对象 / 缺 result 一律违规（fail-closed）；
  空输入（0 行）违规，不许以没数据冒充无异常

用法: silence-log-gate.py <log.jsonl> [...]   无参数读 stdin
      silence-log-gate.py --self-test
退出码: 0 全过 / 1 有违规 / 2 用法错误

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
