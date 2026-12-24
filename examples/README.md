# examples

可直接照抄的格式示例。示例里的仓名、成员名、head、日期都是占位值，
复制使用时换成自己的真实值；格式口径以对应门的 `gate.py` 实际读取的为准，
示例与代码不一致时以代码为准并修示例。

| 文件 | 用途 | 对应门 |
|---|---|---|
| `original-block.md` | 成员结论原话块格式：自贴头 `[MemberA]`、代贴头、sha256 原话块、head 绑定与黑板评论链接；两例哈希均为真实可重算值，文件内附重算命令 | gh-gate（合并门、黑板关单门） |
| `pending-decisions.example.md` | 待拍板注册表格式：`pending_total` 与必问 + 长期搁置未勾选项数机械对账，已关闭段供过旧扫描 | roster-count-gate、stale-memory-gate |

用法：

- 原话块：贴结论时按 `original-block.md` 拼正文，哈希对原文 UTF-8 字节
  现算现填（不要手抄示例哈希，原文一改哈希就变）；贴前用文件内的重算命令
  自查一遍，输出 `OK` 再发。
- 待拍板注册表：复制 `pending-decisions.example.md` 为
  `pending-decisions.md` 放到 config 的 `pending_decisions_file` 指向的路径
  （缺省 `$GATES_HOME/pending-decisions.md`），删示例事项、填真实事项，
  每次增删同步重算 `pending_total`。

其余占位示例不在本目录：配置见仓库根 `config.example.json`，成员/项目
注册表见 `tools/registry.example.json`，派活简报模板见
`tools/brief-template.md`。
