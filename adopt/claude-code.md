# Claude Code 接入

Claude Code 的 `PreToolUse` hook 在工具执行前运行：hook 命令从 stdin 收到 JSON（`tool_name`、`tool_input` 等字段），退出码 0 放行，退出码 2 拦截且 stderr 内容会反馈给模型，其余非零为非阻塞错误。把门焊在这里，写入类动作就能硬拦。

判定逻辑不在本文内联脚本里，统一用本仓共享脚本 `tools/hook-guard.py`（Claude Code 与 Cursor 共用同一份判定，改一处两边生效，并有旁路回归测试 `tools/test_hook_guard.py`）。

## 1. hook-guard 拦什么、放什么

`tools/hook-guard.py claude` 模式：stdin 读 `PreToolUse` 事件 JSON，拦截时 exit 2 并把原因写 stderr，放行 exit 0。判定口径 fail-closed：

- 拦：`gh api` 写方法（POST/PATCH/PUT/DELETE，含带字段默认写、`gh api graphql` 带字段）、`curl`/`wget` 直连 `api.github.com` 写、`gh pr merge/close/create/edit/review/comment`、`gh issue close/create/edit/comment/delete`、`gh release create/delete`、`gh repo delete/edit`、`gh secret/variable set/delete`、清单外未知 `gh` 子命令、`git push --force/-f/--force-with-lease/+refspec`、无备份证明的 `rm`（逐个目标查 delete-gate，保留旧 hook 的删除门）、GitHub MCP 写工具（见第 3 节）。`sudo`/`env` 前缀、绝对路径、`&&`/`;` 链式、`bash -c`、命令替换等形态同样判定。
- 放：只读 `gh pr view/list`、`gh issue view/list`、`gh api` GET、`gh search`、`curl` GET GitHub API、普通 `git push` 等清单内只读命令。
- stdin 不是合法 JSON、事件里既无命令也无工具名时 fail-closed 拦截，不静默放行。

先自测判定再注册：

```bash
python3 tools/hook-guard.py --check "gh pr merge 7"   # 拦，exit 2
python3 tools/hook-guard.py --check "gh pr view 7"    # 放行，exit 0
python3 tools/test_hook_guard.py                      # 旁路回归全集
```

## 2. 注册 hook

写入项目 `.claude/settings.json`（或用户级 `~/.claude/settings.json`），把 `<GATES_REPO>` 换成本仓实际路径：

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|mcp__github__.*",
        "hooks": [
          {
            "type": "command",
            "command": "python3 <GATES_REPO>/tools/hook-guard.py claude"
          }
        ]
      }
    ]
  }
}
```

## 3. GitHub MCP 写调用不许成旁路

只拦 `Bash` 不够：GitHub MCP 的写工具（`create_issue`、`merge_pull_request`、`create_or_update_file`、`push_files` 等）不经 shell，matcher 不覆盖就等于留了写旁路。口径二选一，必须落到配置里、不能只写在文档里：

1. **matcher 覆盖 MCP 工具**（推荐）：如上例 `matcher` 同时匹配 `Bash` 与 GitHub MCP 全部工具 `mcp__github__.*`，hook-guard 按工具名判定，写工具拦、只读工具（`get_*`/`list_*`/`search_*`/`*_read`）放。MCP server 名不是 `github` 时，把 `mcp__github__` 换成实际 server 名的 `mcp__<server>__.*`，并用 `--check-tool` 逐个验写工具名被拦：

   ```bash
   python3 tools/hook-guard.py --check-tool "mcp__github__merge_pull_request"  # 拦，exit 2
   python3 tools/hook-guard.py --check-tool "mcp__github__get_issue"           # 放行，exit 0
   ```

2. **明示禁用 MCP 写旁路**：若所用版本/配置无法确认 matcher 能覆盖 MCP 工具，就在 MCP server 配置里只启用只读工具集、禁用全部写工具（或整台不接带写能力的 GitHub MCP）。禁用清单须覆盖该 server 的全部写工具，漏一个就是旁路；拿不准就整台禁用。

无论哪种，**GitHub 写操作只走带 gh-gate 判定的包装器入口**，不走 `gh` 直连、不走 API 直连、不走 MCP 写工具。

## 4. 其余门的接法

- 派活简报发出前跑 `python3 gates/brief-desensitize-gate/gate.py <简报文件>` 与 `python3 tools/swarm-brief-check.py <简报文件>`，退出码非 0 不发。
- 失败命令重跑前过 `gates/retry-gate/gate.py check "<命令>"`；报额度前过 `gates/quota-ledger-gate/gate.py <账本.json>`。
- 夜跑审计：定时任务每晚跑 message-escape、roster-count、stale-memory、time、rule-ledger、gate-escape-audit，结果进复盘。

边界：能硬拦的是工具调用入口（Bash、MCP 等）；聊天出口的断言 hook 拦不住，只能靠 claim-gate 在汇报前自检加 message-escape-gate 事后计数。hook 脚本本身崩溃时 Claude Code 按非阻塞错误处理，所以 hook-guard 保持无第三方依赖并自带对抗测试；改判定后先跑 `tools/test_hook_guard.py` 再上线。解释器里拼字符串调 API 等刻意绕过 hook 拦不全，靠包装器门与事后逃逸审计兜底。
