# Cursor 接入

Cursor 的 hooks 在 `.cursor/hooks.json` 注册，hook 命令从 stdin 收到 JSON 事件，向 stdout 输出 JSON 决定放行或拒绝。`beforeShellExecution` 是拦 shell 写命令的入口。

## 1. 放 hook 脚本

存为项目内 `.cursor/hooks/gate.py`（把 `GATES_REPO` 换成本仓实际路径）：

```python
#!/usr/bin/env python3
"""beforeShellExecution 门：输出 permission=deny 即拦截。"""
import json
import os
import re
import subprocess
import sys

GATES_REPO = os.environ.get("GATES_REPO", os.path.expanduser("~/gates-for-agents"))

def deny(msg):
    print(json.dumps({"permission": "deny",
                      "user_message": msg,
                      "agent_message": msg}, ensure_ascii=False))
    sys.exit(0)

def main():
    event = json.load(sys.stdin)
    cmd = event.get("command", "")
    if re.search(r"\bgh\s+api\b.*(-X|--method)\s*(POST|PATCH|PUT|DELETE)", cmd, re.I) \
            or re.search(r"\bcurl\b.*api\.github\.com", cmd):
        deny("GitHub 写操作请走带 gh-gate 判定的包装器入口，不要直连 API。")
    m = re.search(r"\brm\s+(?:-\w+\s+)*(\S+)", cmd)
    if m:
        gate = os.path.join(GATES_REPO, "gates/delete-gate/gate.py")
        r = subprocess.run([sys.executable, gate, "check", m.group(1)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            deny(r.stdout.strip() or "删除前无备份证明，先跑 delete-gate backup。")
    print(json.dumps({"permission": "allow"}))

if __name__ == "__main__":
    main()
```

## 2. 注册 hook

写入项目 `.cursor/hooks.json`：

```json
{
  "version": 1,
  "hooks": {
    "beforeShellExecution": [
      { "command": "python3 .cursor/hooks/gate.py" }
    ]
  }
}
```

## 3. 其余接法

- rules（`.cursor/rules/`）里写明门禁规矩只算文档层，真正的拦截靠上面的 hook 与包装脚本，不要只写 rules 就当接好了。
- GitHub 写操作统一走包装脚本，内嵌 gh-gate 判定（见 `adopt/cli-agents.md` 的包装器骨架）；不要让 agent 直接调 API。
- 提交前可加 git pre-commit hook 跑公开面扫描与 time-gate；夜跑审计同 Claude Code 页。

边界：Cursor hooks 的事件名与输出字段随版本演进，接入时以你所用版本的官方 hooks 文档核对一遍；hook 拦的是 shell/MCP 等工具入口，聊天断言仍靠 claim-gate 自检加事后逃逸计数。
