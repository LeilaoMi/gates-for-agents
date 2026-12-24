# Cursor 接入

Cursor 的 hooks 在 `.cursor/hooks.json` 注册，hook 命令从 stdin 收到 JSON 事件，向 stdout 输出 JSON 决定放行或拒绝。`beforeShellExecution` 是拦 shell 写命令的入口，`beforeMCPExecution` 是拦 MCP 工具调用的入口，两个都要注册（只注册 shell 等于给 MCP 写工具留旁路）。

判定逻辑不在本文内联脚本里，统一用本仓共享脚本 `tools/hook-guard.py`（Cursor 与 Claude Code 共用同一份判定，改一处两边生效，并有旁路回归测试 `tools/test_hook_guard.py`）。

## 1. hook-guard 拦什么、放什么

`tools/hook-guard.py cursor` 模式：stdin 读 hook 事件 JSON，stdout 输出 `{"permission": "allow"}` 放行，或 `{"permission": "deny", "user_message": ..., "agent_message": ...}` 拦截。判定口径 fail-closed：

- 拦：`gh api` 写方法（POST/PATCH/PUT/DELETE，含带字段默认写、`gh api graphql` 带字段）、`curl`/`wget` 直连 `api.github.com` 写、`gh pr merge/close/create/edit/review/comment`、`gh issue close/create/edit/comment/delete`、`gh release create/delete`、`gh repo delete/edit`、`gh secret/variable set/delete`、清单外未知 `gh` 子命令、`git push --force/-f/--force-with-lease/+refspec`、无备份证明的 `rm`（逐个目标查 delete-gate，保留旧 hook 的删除门）、GitHub MCP 写工具（见第 3 节）。`sudo`/`env` 前缀、绝对路径、`&&`/`;` 链式、`bash -c`、命令替换等形态同样判定。
- 放：只读 `gh pr view/list`、`gh issue view/list`、`gh api` GET、`gh search`、`curl` GET GitHub API、普通 `git push`、非 GitHub MCP 工具等。
- stdin 不是合法 JSON、事件里既无命令也无工具名时输出 `deny`，不静默放行。脚本兼容 `command` 与 `tool_name`/`tool_input` 两种事件字段形态。

先自测判定再注册：

```bash
python3 tools/hook-guard.py --check "gh pr merge 7"   # 拦，exit 2
python3 tools/hook-guard.py --check "gh pr view 7"    # 放行，exit 0
python3 tools/test_hook_guard.py                      # 旁路回归全集
```

## 2. 注册 hook

写入项目 `.cursor/hooks.json`，把 `<GATES_REPO>` 换成本仓实际路径：

```json
{
  "version": 1,
  "hooks": {
    "beforeShellExecution": [
      { "command": "python3 <GATES_REPO>/tools/hook-guard.py cursor" }
    ],
    "beforeMCPExecution": [
      { "command": "python3 <GATES_REPO>/tools/hook-guard.py cursor" }
    ]
  }
}
```

## 3. GitHub MCP 写调用不许成旁路

GitHub MCP 的写工具（`create_issue`、`merge_pull_request`、`create_or_update_file`、`push_files` 等）不经 shell，只注册 `beforeShellExecution` 拦不住。口径二选一，必须落到配置里、不能只写在文档里：

1. **hook 覆盖 MCP 工具**（推荐）：如上例同时注册 `beforeMCPExecution` 指向同一脚本，hook-guard 按工具名判定，GitHub 写工具 `deny`、只读工具（`get_*`/`list_*`/`search_*`/`*_read`）与非 GitHub MCP 工具放行。注册后用真实 MCP 写工具调用验一次确实被 deny，再算接好；也可用 `--check-tool` 预验工具名判定：

   ```bash
   python3 tools/hook-guard.py --check-tool "mcp__github__merge_pull_request"  # 拦，exit 2
   python3 tools/hook-guard.py --check-tool "mcp__github__get_issue"           # 放行，exit 0
   ```

2. **明示禁用 MCP 写旁路**：若所用 Cursor 版本没有 `beforeMCPExecution`、或事件字段与脚本兼容形态对不上且无法确认拦截生效，就在 MCP server 配置里只启用只读工具集、禁用全部写工具（或整台不接带写能力的 GitHub MCP）。禁用清单须覆盖该 server 的全部写工具，漏一个就是旁路；拿不准就整台禁用。

无论哪种，**GitHub 写操作只走带 gh-gate 判定的包装器入口**，不走 `gh` 直连、不走 API 直连、不走 MCP 写工具。

## 4. 其余接法

- rules（`.cursor/rules/`）里写明门禁规矩只算文档层，真正的拦截靠上面的 hook 与包装脚本，不要只写 rules 就当接好了。
- GitHub 写操作统一走包装脚本，内嵌 gh-gate 判定（见 `adopt/cli-agents.md` 的包装器骨架）；不要让 agent 直接调 API。
- 提交前可加 git pre-commit hook 跑公开面扫描与 time-gate；夜跑审计同 Claude Code 页。

边界：Cursor hooks 的事件名与输出字段随版本演进，接入时以你所用版本的官方 hooks 文档核对一遍，并实测一次写命令与一次 MCP 写工具确实被 deny；核对不上就按第 3 节第 2 条禁用 MCP 写旁路，不许默认当已覆盖。hook 拦的是 shell/MCP 等工具入口，聊天断言仍靠 claim-gate 自检加事后逃逸计数；解释器里拼字符串调 API 等刻意绕过 hook 拦不全，靠包装器门与事后逃逸审计兜底。
