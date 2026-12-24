# Codex 与通用 CLI agent 接入

## Codex：PreToolUse hook

Codex 的 hook 协议与 Claude Code 同形：`PreToolUse` 在工具执行前运行，stdin 收 JSON 事件，退出码 2 拦截且 stderr 反馈给模型，退出码 0 放行。`adopt/claude-code.md` 的 hook 脚本可直接复用，只需换注册位置。

写入 `~/.codex/hooks.json`（或项目 `.codex/hooks.json`）：

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python3 ~/.gates-for-agents/hooks/pretooluse.py"
          }
        ]
      }
    ]
  }
}
```

或在 `~/.codex/config.toml` 里声明：

```toml
[[hooks.PreToolUse]]
matcher = "Bash"

[[hooks.PreToolUse.hooks]]
type = "command"
command = "python3 ~/.gates-for-agents/hooks/pretooluse.py"
```

注意：不同 Codex 版本的 hook 配置位置与 matcher 语义可能不同，接入时以所用版本的官方文档核对；hook 未生效时先用一条必拦命令（如直连 GitHub 写 API）实测拦截，不要凭配置存在就宣布接好。

## 通用 CLI：写操作收敛到包装器

没有 hook 的 CLI agent，靠「单一写入入口」：所有对外写操作只许经一个包装器脚本，门判定焊在入口里，agent 绕不过去（前提是它没有别的直连通道，见 README 边界章）。

GitHub 包装器仓内有真实现：`tools/gh-wrapper.example.py`，读 `fetch()` + 写 `send()` 齐全，写前过 `gates/gh-gate/gate.py` 的 `gate_write` 判定，拦截退出 1 且请求不发出；令牌从环境变量 `GH_TOKEN`/`GITHUB_TOKEN` 读、不落盘，写操作无令牌直接报错不发送。

可复制用法：

```bash
export GH_TOKEN=...   # 经你的密钥通道注入，不要写进脚本或仓库
# 读
python3 tools/gh-wrapper.example.py GET /repos/example/repo/pulls/1
# 写（先过 gh-gate：裸引用/公开面/派活简报/合并/关单五道门）
python3 tools/gh-wrapper.example.py POST /repos/example/repo/issues '{"title":"x","body":"y"}'
python3 tools/gh-wrapper.example.py PUT /repos/example/repo/pulls/1/merge '{"merge_method":"squash"}'
```

退出码：0 成功（stdout 为响应 JSON）；1 门拦截或请求失败；2 用法错误。`gate_write` 返回 `None` 放行、返回字符串为拦截理由；绕过走 `GH_GATE_BYPASS_REASON` 并记审计（见 gh-gate SPEC）。凭据通道不同时改包装器 `fetch_token()` 一处，契约不变。对抗测试在 `tools/test_gh_wrapper.py`（写被拦不发送、放行才发送、读通道）。

## 其余门的接法

- 失败命令重跑前过 retry-gate；报额度前过 quota-ledger-gate；多 agent 审查用 wait-all-gate 登记全集，结论没齐不汇总。
- 派活简报发出前跑 brief-desensitize-gate 与 `tools/swarm-brief-check.py`。
- 夜跑审计定时跑 message-escape、roster-count、stale-memory、time、rule-ledger、gate-escape-audit。
