# Claude Code 接入

Claude Code 的 `PreToolUse` hook 在工具执行前运行：hook 命令从 stdin 收到 JSON（`tool_name`、`tool_input` 等字段），退出码 0 放行，退出码 2 拦截且 stderr 内容会反馈给模型，其余非零为非阻塞错误。把门焊在这里，写入类动作就能硬拦。

## 1. 放 hook 脚本

存为 `~/.gates-for-agents/hooks/pretooluse.py`（把 `GATES_REPO` 换成本仓实际路径）：

```python
#!/usr/bin/env python3
"""PreToolUse 门：拦绕过包装器的 GitHub 写命令与无备份删除。"""
import json
import os
import re
import subprocess
import sys

GATES_REPO = os.environ.get("GATES_REPO", os.path.expanduser("~/gates-for-agents"))

def block(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)  # 退出码 2 = 拦截，stderr 反馈给模型

def main():
    event = json.load(sys.stdin)
    if event.get("tool_name") != "Bash":
        return
    cmd = (event.get("tool_input") or {}).get("command", "")
    # GitHub 写操作必须走带 gh-gate 的包装器，不许直连
    if re.search(r"\bgh\s+api\b.*(-X|--method)\s*(POST|PATCH|PUT|DELETE)", cmd, re.I) \
            or re.search(r"\bcurl\b.*api\.github\.com", cmd):
        block("拦下：GitHub 写操作请走带 gh-gate 判定的包装器入口，不要直连 API。")
    # 删除文件前查备份证明
    m = re.search(r"\brm\s+(?:-\w+\s+)*(\S+)", cmd)
    if m:
        gate = os.path.join(GATES_REPO, "gates/delete-gate/gate.py")
        r = subprocess.run([sys.executable, gate, "check", m.group(1)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            block(r.stdout.strip() or "拦下：删除前无备份证明，先跑 delete-gate backup。")

if __name__ == "__main__":
    main()
```

## 2. 注册 hook

写入项目 `.claude/settings.json`（或用户级 `~/.claude/settings.json`）：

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

## 3. 其余门的接法

- 派活简报发出前跑 `python3 gates/brief-desensitize-gate/gate.py <简报文件>` 与 `python3 tools/swarm-brief-check.py <简报文件>`，退出码非 0 不发。
- 失败命令重跑前过 `gates/retry-gate/gate.py check "<命令>"`；报额度前过 `gates/quota-ledger-gate/gate.py <账本.json>`。
- 夜跑审计：定时任务每晚跑 message-escape、roster-count、stale-memory、time、rule-ledger，结果进复盘。

边界：能硬拦的是工具调用入口（Bash 等）；聊天出口的断言 hook 拦不住，只能靠 claim-gate 在汇报前自检加 message-escape-gate 事后计数。hook 脚本本身出错时 Claude Code 按非阻塞错误处理，所以 hook 要保持简单并自带对抗测试。
