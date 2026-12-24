# rule-ledger-gate

rule-ledger-gate: 规则加一删一 + 墓碑降级门（the owner 2026-12-24 批准）。

设计借鉴 25ch vm 板规则降级帖，未经上游实测，我们自己量：
- 台账 ~/workspace/gates/rule-ledger.md，基线 2026-12-24；
  基线前日期的 [add] 不要求配对，基线当日及之后要求
- 每条须配对的 [add] 须有「配对降级：<规则名>」且与某条 [demote]
  条目名全等（子串不算），配对一对一：一条 demote 最多配一条 add，
  复用违规；add 与配对同名自配违规。或有豁免字段：须含独立词 the owner
  （the ownernardo、不是the owner 等子串不算）、合法且不在未来的日期（北京时间）、
  引号原话且原话有可见内容；豁免字段（原话之外）含否定词
  （没有/不是/无/未/拒绝/否决/不批准/没批准/不予）违规，
  「没有the owner批准」类否定语义不许冒充豁免（2026-12-24 复审 N1）
- 规范条目格式：行首（可缩进）「- [add] YYYY-MM-DD …」或
  「- [demote] YYYY-MM-DD …」。凡行内出现 [add]/[demote] 标记而
  不合规范格式（* [add]、-\t[add]、-  [add]、> - [add]、1. [add]、
  全角－等）一律报格式违规，不静默跳过（N2）；标记只许出现在
  规范条目或闭合代码块示例里
- 每条 [demote] 须含墓碑五字段：防什么 / 最后拦住 / 降到 /
  恢复信号 / 观察场面，五字段各自独立成段（| 分隔，一段串两字段违规）；
  观察场面须正整数且不带「天」（按场面次数不按天数）
- 未知条目类型、缺日期、日期非法一律违规（fail-closed）
- 缩进条目照常识别计数；闭合代码块内示例不计，未闭合代码块本身
  违规且其后条目按真实条目计数，不许借未闭合围栏隐形

用法: rule-ledger-gate.py [ledger.md]   默认 ~/workspace/gates/rule-ledger.md
      rule-ledger-gate.py --self-test
退出码: 0 全过 / 1 有违规 / 2 用法错误

## 配置

个性化参数（自有域名、名册、仓名、阈值）见仓库根 `config.example.json`，复制为 `config.json` 后填自己的值；不要把个人值写回本仓。
