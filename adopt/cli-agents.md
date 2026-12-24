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

GitHub 写包装器骨架（凭据注入方式按你自己的连接器/令牌管理填，骨架不处理凭据）：

```python
#!/usr/bin/env python3
"""gh 写包装器：先过 gh-gate，拦下就退出 1 不发送。"""
import importlib.util
import json
import os
import sys

GATES_REPO = os.environ.get("GATES_REPO", os.path.expanduser("~/gates-for-agents"))
spec = importlib.util.spec_from_file_location(
    "gh_gate", os.path.join(GATES_REPO, "gates/gh-gate/gate.py"))
gh_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gh_gate)

def fetch(path):
    """只读 GET 实物，返回 (状态码, JSON 对象)。用你自己的只读通道实现。"""
    raise NotImplementedError("接你的 GitHub 只读 GET 通道")

def send(method, path, payload):
    """真正发送写请求。用你自己的写通道实现。"""
    raise NotImplementedError("接你的 GitHub 写通道")

if __name__ == "__main__":
    method, path = sys.argv[1], sys.argv[2]
    payload = sys.argv[3] if len(sys.argv) > 3 else None
    blocked = gh_gate.gate_write(method, path, payload, fetch)
    if blocked:
        print(blocked)
        sys.exit(1)
    print(send(method, path, payload))
```

用法：`python3 gh-write.py PUT /repos/example/repo/pulls/1/merge '{"merge_method":"squash"}'`。
`gate_write` 返回 `None` 放行、返回字符串为拦截理由；绕过走 `GH_GATE_BYPASS_REASON` 并记审计（见 gh-gate SPEC）。

## 其余门的接法

- 失败命令重跑前过 retry-gate；报额度前过 quota-ledger-gate；多 agent 审查用 wait-all-gate 登记全集，结论没齐不汇总。
- 派活简报发出前跑 brief-desensitize-gate 与 `tools/swarm-brief-check.py`。
- 夜跑审计定时跑 message-escape、roster-count、stale-memory、time、rule-ledger、gate-escape-audit。
