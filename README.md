# gates-for-agents

> English summary: gates-for-agents is a set of 21 mechanical guard gates for AI coding agents. Each gate blocks one class of real, previously-observed mistake (unsupported completion claims, leaked secrets in briefs, merges without independent review, silent fetch failures reported as "all quiet", and so on). Gates are fail-closed: missing evidence blocks instead of passing. Bypasses require a written reason and are audit-logged; what cannot be blocked at write time (e.g. chat assertions) is counted afterwards as escapes. Reference implementations are dependency-free Python 3 (standard library only), each with adversarial tests. Gates split into a general core usable by a single agent, and a multi-agent collaboration layer (dispatch briefs, roster reconciliation, wait-for-all review). See `adopt/` for Claude Code, Cursor, Codex/CLI, and hosted-assistant integration, and `GLOSSARY.md` for terms.

文档管不住 agent 犯错，必须加门禁。写进文件的规矩不算数，能机械拦截、对账、到期询问的才算数。

一套给 AI agent 用的通用门禁：每道门防一类真实犯过的错，fail-closed，绕过必须带理由记审计，逃逸可计数。参考实现 Python 标准库零依赖，个性化参数走配置与环境变量，仓里只放占位示例值。

## 60 秒演示

在仓库根目录直接跑（演示用示例配置，正式使用先复制为 `config.json` 填自己的值；缺配置时门 fail-closed 报错、不放行）：

```bash
printf '请审查 example/repo 的公开代码，只看逻辑。\n' > /tmp/brief-ok.md
printf '联系电话 13812345678，接口 example-own.workers.dev\n' > /tmp/brief-bad.md
GATES_CONFIG=config.example.json python3 gates/brief-desensitize-gate/gate.py /tmp/brief-ok.md; echo "exit=$?"
GATES_CONFIG=config.example.json python3 gates/brief-desensitize-gate/gate.py /tmp/brief-bad.md; echo "exit=$?"
```

预期输出（实测）：

```text
brief-desensitize-gate: hits=[]
exit=0
brief-desensitize-gate: hits=['手机号', '自家接口域名']
exit=1
```

干净简报放行（退出码 0），带手机号与自有接口域名的简报被拦（退出码 1），且只报命中类别、不回显命中的值。这就是每道门的共同形状：一条命令、一个退出码、拦截理由可读。

## 要求与快速开始

- Python 3.12（CI 口径；实现只用标准库，3.10+ 一般可跑，未在更低版本上验证）。
- 零第三方依赖，不需要 `pip install`。

1. 复制 `config.example.json` 为 `config.json`，填自己的域名、仓名、名册、阈值。
2. 复制 `tools/registry.example.json` 为 `registry.json`（多 agent 协作层用），用 `GATES_REGISTRY` 指向它。
3. 按 `adopt/` 里你用的 agent 接入写入入口与夜跑审计。
4. 跑全部对抗测试：`python3 run-tests.py`。

## 结构

- `gates/<name>/SPEC.md` — 防什么错、触发点、输入示例、退出码、边界、配置键（统一六段）
- `gates/<name>/gate.py` — 参考实现
- `gates/<name>/test_gate.py` — 对抗测试，没测试的门不算门
- `tools/swarm-brief-check.py` — 派活简报必填字段检查器（派活门与黑板开单门的依赖）
- `tools/gh-wrapper.example.py` — `GH_WRAPPER` 只读包装器示例（`GET <path>` 输出 JSON，凭据通道自备、不含凭据）
- `tools/brief-template.md` — 与检查器字段对齐的简报模板
- `tools/registry.example.json` — 成员/项目注册表示例（占位值）
- `tools/check-readme-counts.py` — README 门数对账：手写计数与 `gates/` 目录实物机械核对，漂移 exit 1（CI 经 run-tests.py 覆盖）
- `config.example.json` — 复制为 `config.json` 填自己的值
- `adopt/` — 各 agent 的接入方法：Claude Code / Cursor / Codex 与通用 CLI / 无 hook 的托管助理
- `reviews/` — 独立审查记录存放处，见 `reviews/README.md`
- `principles.md` — 门禁五原则；`GLOSSARY.md` — 术语表

## 环境变量

| 变量 | 默认 | 用途 |
|---|---|---|
| `GATES_HOME` | `~/.gates-for-agents` | 状态目录：绕过审计日志、快照、账本、等齐状态等都落这里 |
| `GATES_CONFIG` | 仓库根 `config.json` | `config.py` 读取的配置文件路径 |
| `GATES_REGISTRY` | `config.json` 的 `registry_file` | 成员/项目注册表路径，gh-gate、swarm-dispatch-gate、gate-escape-audit 读 |
| `SWARM_BRIEF_CHECK` | `config.json` 的 `brief_check_file` | 简报检查器路径，建议指向本仓 `tools/swarm-brief-check.py` |
| `GH_WRAPPER` | `gh` | gate-escape-audit 调用的 GitHub 读包装器脚本路径（只填路径、审计自己用 Python 调用；须支持 `GET <path>` 并输出 JSON）；示例实现见 `tools/gh-wrapper.example.py`，凭据通道自备 |
| `GH_ALLOW_BARE_REF` | 未设 | 设为 `1` 时裸引用门放行，仅供逐字代贴原话的工具使用 |
| `GH_GATE_BYPASS_REASON` | 未设 | gh-gate 绕过理由；带理由才放行并写审计日志，无理由不绕 |
| `GATE_RULE_LEDGER` | `rule-ledger.md`（当前目录） | rule-ledger-gate 的默认台账路径 |

注意：个性化值统一从 `config.json` 读。21 道门里 13 道读配置、8 道不读（机械统计口径：`gate.py` 里有配置加载调用）：

- **必填配置 10 道**（缺文件、坏 JSON、缺必填键一律 fail-closed 报错，不静默按空名单放行）：brief-desensitize、cron-lateness、gate-escape-audit、gh-gate、prod-gate、roster-count、memory-freshness、rule-ledger、stale-memory、swarm-dispatch。
- **可选配置 3 道**（缺配置文件用代码默认值，文件在但损坏仍 fail-closed）：copy-state（`timezone`、`copy_state_max_current_age_days`、`copy_state_files`）、delete-gate（`delete_backup_max_age_days`）、retry-gate（`retry_window_seconds`、`retry_limit`、`retry_changed_limit`）。rule-ledger 另有可选键 `timezone`、`rule_ledger_baseline`。
- **不读配置 8 道**：claim、guide-gates、handoff-return、message-escape、quota-ledger、silence-log、time-gate、wait-all（只用环境变量与参数）。

每道门实际读什么以其 SPEC 的「配置键」段为准，改值前先读那一段。

**绕过环境变量的取舍（写明）**：`GH_GATE_BYPASS_REASON` 与 `GH_ALLOW_BARE_REF` 是普通环境变量，agent 自己就能设置——它们不是防恶意 agent 的安全边界，而是「绕过必须留痕」的摩擦设计：带理由才放行、放行必写审计日志，靠事后审计与夜跑逃逸计数兜底（绕过率异常升高本身就是信号）。需要硬边界时，在包装器/hook 层剥掉这两个变量、或把写凭据放到 agent 拿不到的通道里，不要指望环境变量本身拦人。

**执行位**：`gates/*/gate.py` 与 `tools/*.py` 带 shebang 可直接执行；但经 GitHub Contents API 等渠道推送/下载的文件不保留执行位，clone 或解压后先 `chmod +x gates/*/gate.py tools/*.py`，或统一用 `python3 <gate.py>` 调用（本文示例即如此，不依赖执行位）。

## 门清单

分两层：**通用核心**单 agent 就能用；**多 agent 协作**依赖名册、黑板与派活流程。每门一句人话，细节看各自 SPEC。

### 通用核心（16 道）

| 门 | 防什么（一句话） |
|---|---|
| [brief-desensitize-gate](gates/brief-desensitize-gate/SPEC.md) | 派活简报发出前扫凭据、自有接口域名与个人信息，命中就拦且不回显值。 |
| [claim-gate](gates/claim-gate/SPEC.md) | 「已完成/不存在/无异常」类断言必须带对齐证据包，证据不够只给低等级或直接拦。 |
| [copy-state-gate](gates/copy-state-gate/SPEC.md) | 抄录副本必须带来源、日期、状态标记，过期副本不许继续冒充现行。 |
| [cron-lateness-gate](gates/cron-lateness-gate/SPEC.md) | 定时任务迟到补跑不洗白，到没到、迟没迟分开记账。 |
| [delete-gate](gates/delete-gate/SPEC.md) | 删文件前必须有备份或清单证明，无证明不许删。 |
| [gh-gate](gates/gh-gate/SPEC.md) | GitHub 写入口硬门：裸引用、公开面泄漏、未审合并、黑板关单无原话、派活简报不合格，逐项拦（后三项属多 agent 协作层）。 |
| [guide-gates](gates/guide-gates/SPEC.md) | 文档瘦身带审计、上下文压缩计数、能力台账、记忆新增先登记来源，四件小事机械化。 |
| [memory-freshness-gate](gates/memory-freshness-gate/SPEC.md) | 记忆文件字节上限、对账日期、mtime 与今日日记机械查，大脑不落盘就报。 |
| [message-escape-gate](gates/message-escape-gate/SPEC.md) | 事后扫 agent 发出的消息，数「完成断言无证据、总数无分解」等逃逸候选。 |
| [prod-gate](gates/prod-gate/SPEC.md) | 生产写操作前必须有一小时内的线上快照，凭记忆改生产配置直接抛错。 |
| [quota-ledger-gate](gates/quota-ledger-gate/SPEC.md) | 报额度前对账本机械重算，分解对不上不许报。 |
| [retry-gate](gates/retry-gate/SPEC.md) | 同一命令原样重跑超限就拦，逼换证据、工具或路径再试。 |
| [rule-ledger-gate](gates/rule-ledger-gate/SPEC.md) | 规则只加不删会膨胀：新规则须配对降级旧规则或带批准豁免，降级留墓碑。 |
| [silence-log-gate](gates/silence-log-gate/SPEC.md) | 监控报「安静」必须分清真空、取数失败、无对象，取数失败不许洗成无异常。 |
| [stale-memory-gate](gates/stale-memory-gate/SPEC.md) | 已关闭事项不许在记忆文件里继续写成待定。 |
| [time-gate](gates/time-gate/SPEC.md) | 扫代码里写死的过期截止日期，防时间炸弹。 |

### 多 agent 协作（5 道）

| 门 | 防什么（一句话） |
|---|---|
| [swarm-dispatch-gate](gates/swarm-dispatch-gate/SPEC.md) | 派活前查简报字段齐全，且原话贴回方式与成员自贴能力对得上。 |
| [wait-all-gate](gates/wait-all-gate/SPEC.md) | 多 agent 审查先登记全集名单，结论没齐不许汇总裁决。 |
| [handoff-return-gate](gates/handoff-return-gate/SPEC.md) | 交回结论带三段、范围逐项编号对账、置信度绑证据，缺段漏项不计入等齐。 |
| [roster-count-gate](gates/roster-count-gate/SPEC.md) | 常驻文件里的成员数、记忆字节数、待办总数与现行名册对账。 |
| [gate-escape-audit](gates/gate-escape-audit/SPEC.md) | 夜跑机械扫近期合并与关单，数绕过门禁的逃逸，不看自报。 |

## 与 guardrails 类方案的差异

市面上的 guardrails 多数拦的是模型输入输出内容（敏感词、越狱、格式合规），判定靠模型或分类器，拦在对话层。本仓的门拦的是 agent 的**动作与断言**：写请求、合并、关单、删除、重跑、报数，判定靠确定性代码与对账，不靠模型自律。差异在三点：

1. **证据而非自报**：claim-gate 不问模型「你确定吗」，它查证据包的字段、类型与对齐关系；合并门不看作者自述，取 PR 实物核审查原话与 head 绑定。
2. **fail-closed 与绕过审计**：取数失败、结构损坏默认拦截；绕过必须带理由并落审计日志，日志写不进去就不许绕。
3. **逃逸计数**：拦不住的出口（聊天断言）不假装拦住，事后机械计数进复盘，用逃逸数驱动补门。

代价也明确：接入成本高于加一段提示词，每道门都要接进真实写入入口才有效；判定是机械的，语义层面的错误（目标本身定错）它查不出来。

## 边界与局限

- **只拦接进来的入口**：门焊在哪个入口，就只管那个入口。agent 若能绕过包装器直连 API、换账号、换工具，门看不见。接入时先把写操作收敛到单一入口。
- **半机械的写明半机械**：聊天出口断言、未标记的抄录副本、历史语境里的旧计数，这类只能事后计数或列候选由人裁决，SPEC 里逐道标注，不装全自动。
- **示例配置是占位值**：`config.example.json` 与 `tools/registry.example.json` 里的域名、仓名、成员、名册人数都是占位，复制后必须换成自己的值；没换的值会让门误拦或漏拦。
- **外部依赖要自备**：`gate-escape-audit` 与 gh-gate 的实物取证依赖你自己的 GitHub 只读包装器（`GH_WRAPPER` / `fetch` 通道，见各自 SPEC 配置键），不是开箱即跑。
- **门也会错**：误报会训练使用者绕过门。绕过率与逃逸数要一起看；新门上线前须独立对抗审查，见 `reviews/README.md`。
- **静态分析告警的取舍**：状态目录内的路径拼接（wait-all 任务名、prod-gate 快照名）已做白名单校验防路径遍历；生产代码不用 `assert` 做校验（`-O` 下会消失），计数分解对不上显式报错；扫描正则的量词尽量有界（邮箱、JWT、私钥头、GitHub 链接段）防灾难性回溯。仍保留的宽松形态（如 token 前缀切断形态）是刻意的：简报里出现疑似凭据残片宁可误报拦截、改写材料，也不漏放；被扫文件由操作者自己指定路径，门按设计读取它，这不是路径遍历面。

## 路线图（只登记，未实现）

以下四道门已登记方向，尚无实现，不要当成可用功能：

- `null-evidence-gate`：证据为空、为 null 或只有占位符时不许支撑完成断言。
- `mutation-binding-gate`：审查结论绑定的 head 之后若有新提交，旧结论自动失效。
- `engine-parity-gate`：同一判定在不同执行引擎/入口下结果须一致，防入口间口径漂移。
- `spec-conflict-gate`：SPEC 与实现不一致（退出码、配置键、字段）时机械报警。

## 卸载与回滚

本仓不装系统服务、不写注册表、不需要 pip 包，卸载就是拆接入 + 删文件：

1. **先拆接入**：移除 agent 配置里指向本仓的 hook、把写包装器里的门判定调用摘掉、取消夜跑审计的定时任务——否则入口还在调用已删的门，会把正常操作全拦下。
2. **清环境变量**：取消 `GATES_HOME`、`GATES_CONFIG`、`GATES_REGISTRY`、`SWARM_BRIEF_CHECK`、`GH_WRAPPER`、`GH_ALLOW_BARE_REF`、`GH_GATE_BYPASS_REASON`、`GATE_RULE_LEDGER` 的设置（shell profile、CI 配置、agent 配置里都查一遍）。
3. **处理状态与配置**：状态目录（默认 `~/.gates-for-agents`，含绕过审计日志、快照、账本、等齐状态）与仓库根 `config.json`、`registry.json` 先归档再删——审计日志是事后追责的证据，删了不可恢复；确认不需要了再整目录删除。
4. **删仓库副本**：删除 clone 目录即完成卸载，没有残留进程。

回滚到旧版本：门是纯文件、无数据库迁移，直接切回旧版代码（`git checkout <旧版本>` 或换回旧副本）即可；新增的配置键都是可选键，旧版不读、忽略无害；必填键与状态文件格式在同一大版本内保持兼容。回滚后先跑 `python3 run-tests.py` 确认全绿，再恢复 hook/包装器接入。

## 贡献规矩

新门进仓必须带：SPEC（统一六段）、对抗测试、独立审查记录（存 `reviews/`，作者自写自测不算验证）。门也会错，所以门也要被审。细则见 `CONTRIBUTING.md`。
