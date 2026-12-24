# gh-gate

层级：通用核心（合并/关单/派活三项属多 agent 协作）。实现：`gates/gh-gate/gate.py`；对抗测试：`gates/gh-gate/test_gate.py`。状态目录统一 `~/.gates-for-agents`（可用 `GATES_HOME` 改）。

## 防什么

GitHub 写入口的五类旧错：①裸引用——写请求 body 含裸 `#编号` 会链到当前仓同号 issue/PR，跨仓引用须写全 `owner/repo#号`；②合并——生产/工具仓（T1/T2）代码或 CI 改动无独立 PASS 绑定当前 head 就合并（作者自验、CI 绿、自动审查机器人评论不算，审查成员不得是 PR 作者本人——按 config 的 `member_logins` 把成员名绑定到 GitHub login 后与作者 login 比对，大小写不敏感；证据须含可核哈希的原话块与黑板评论链接，门自己取回核对；原话块还须块级绑定当前仓全称+PR 号，或黑板评论头绑定且块内无他仓冲突——含跨行「other/repo 换行 PR #N」形态，防原话块跨仓/跨 PR 复用），未注册仓先分类再合；③黑板关单——结论原话不在单上就关单，只有摘要不许关，原话块内须含结论锚点（裁决/PASS/FAIL/结论字样，英文锚点须词边界、PASSWORD 等子串不算；否定语境不算，否定检查到子句级不设距离上限、含「的」的长定语不设例外，如「还没有做出过任何裁决」「还没有任何经过确认的结论」「结论待定」；锚点后否定/非结论后缀跳过冒号/括号/【】/等号/破折号等前导符号与为/是/尚/仍/还等系词副词，「结论：待定」「结论为待定」「结论尚待确认」「结论：暂定/TBD/待给出/待完善」「结论【待定】」「结论——待定」「结论=待定」「结论：pending」「结论：贴回路径」「结论：请贴回路径/待贴回路径/请贴回原话」与紧贴形态同口径不算；正常结论原话如「裁决：PASS」「结论：已修复」不误拦），闲聊/无关原话块哈希再对也不能关单，且原话评论的实际发布账号须是登记作者（`member_logins` 绑定 login）或获准代贴者（`own_authors`/`authorized_posters`），陌生账号贴的真原话也不算；④派活简报——黑板开单带派活标签时 body 须过简报必填字段检查，不过不开单；⑤公开面扫描——公开仓写内容命中自有接口域名或 token 形态直接拦，私有仓豁免域名项。另：Issue Import 与 GraphQL 写端点绕过上述判定，默认不放行。

## 触发

焊在 GitHub 写包装器入口，每次写请求发送前调用 `gate_write(method, path, payload, fetch)`；`fetch` 是只读 GET 通道，门靠它取 PR/评论实物判定。包装器骨架见 `adopt/cli-agents.md`。

## 输入示例

```python
blocked = gate_write("PUT", "/repos/example/repo/pulls/1/merge",
                     '{"merge_method":"squash"}', fetch)
# blocked 为 None 放行；为字符串是拦截理由，包装器应退出非 0 且不发送
```

合并证据与黑板关单认的原话块格式（自贴头 `[成员名]`、代贴头
`代贴原话｜成员：成员名`、sha256 原话块、head 绑定、黑板评论链接）
见 [`examples/original-block.md`](../../examples/original-block.md)，
内含哈希真实可重算的两例与重算命令，贴结论时照抄格式、哈希现算现填。

## 退出码

库函数无退出码：返回 `None` 放行、返回字符串拦截。包装器须把拦截转成非 0 退出且不发送请求。

## 边界

自然语言否定/非结论词表为枚举式（见防什么③列举），未列形态属已知边界，可能漏检或误拦，靠调度者逐字核验兜底。只管经包装器发出的写请求；直连 API、换账号、网页操作都绕过本门，入口收敛靠 hook 与纪律（见 `adopt/`）。成员名单、私有仓、自有域名、黑板仓名都从 `config.json` 读，示例配置是占位值，不换成自己的值会误拦或漏拦；缺配置 fail-closed 报错，数组键写成字符串/数字等类型错误同样 fail-closed 明确报错（不拆字符集、不抛 traceback）。派活标签端点认 GitHub 标准数组请求体 `["swarm","agent:x"]` 与 `{"labels":[...]}` 两形态。合并证据作者 login 与 `own_authors` 大小写不敏感比对。合并证据的核对依赖黑板评论可达，取不到实物时 fail-closed 拦截。关单门的机械检查只核原话哈希与发布账号；调度者关单前与收到原文逐字比对的独立核验是另一层（状态表见 `adopt/hosted-assistants.md`），门放行不替代它。作者自审的命名域边界：成员名与 GitHub login 不是同一命名域，`member_logins` 未绑定某成员时门只能退回「成员名与作者 login 同名」比对，挡不住同账号多成员自贴（作者账号贴上另一个成员名的原话冒充独立审查）——建议 `member_logins` 对全体成员必填绑定，绑定后按 login 比对才算数；绑定值损坏（非对象、空值）时该证据 fail-closed 不认。

## 配置键

`config.json` 必填键：`own_interface_domains`、`private_repos`、`blackboard_repo`、`own_authors`、`members`；可选键 `member_logins`（成员名到 GitHub login 的映射，合并门作者自审比对与关单门发布账号核对用，建议全体成员必填绑定，见「边界」）、`authorized_posters`（获准代贴者 login 列表，与 `own_authors` 一起算获准代贴者，形态损坏 fail-closed）、`known_repos`、`registry_file`、`brief_check_file`。`GATES_REGISTRY`（注册表，读 `projects[].repo/tier`，缺省用配置 `registry_file`）；`GATES_HOME`（绕过审计日志 `$GATES_HOME/bypass.log`）；`SWARM_BRIEF_CHECK`（简报检查器路径，缺省用配置 `brief_check_file`，建议指向本仓 `tools/swarm-brief-check.py`）；`GH_ALLOW_BARE_REF=1` 仅供逐字代贴原话工具放行裸引用且必须写审计日志；`GH_GATE_BYPASS_REASON` 带理由绕过并记审计，无理由不绕、审计日志写不进去不许绕。
