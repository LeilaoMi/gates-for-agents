"""hook-guard 旁路回归测试：清单内 GitHub 写操作全拦、只读全放，
含前缀/链式/子 shell/组合标志等旁路形态，及 claude/cursor 两种
hook 协议与 MCP 写工具判定。

发现方式：run-tests.py 只 glob gates/*/test_gate.py，
gates/gate-escape-audit/test_gate.py 会子进程跑本文件，
故本测试能被 run-tests.py 发现执行（不改 run-tests.py）。
也可单独跑：python3 tools/test_hook_guard.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "hook-guard.py")

_spec = importlib.util.spec_from_file_location("hook_guard", SCRIPT)
hook_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook_guard)

BLOCKED = [
    # gh api 写方法（各种写法）
    "gh api repos/o/r/issues -X POST -f title=x",
    "gh api repos/o/r/issues/1 --method PATCH",
    "gh api repos/o/r/issues/1 --method=DELETE",
    "gh api repos/o/r/issues -XPOST",
    "gh api repos/o/r/issues -f title=x",  # 带字段默认写
    "gh api graphql -f query='mutation { x }'",
    # curl/wget 直连 API 写
    "curl -X POST https://api.github.com/repos/o/r/issues -d '{}'",
    "curl -sX POST https://api.github.com/repos/o/r/issues",
    "curl -sXPOST https://api.github.com/repos/o/r/issues",
    "curl https://api.github.com/repos/o/r/issues -d '{\"title\":\"x\"}'",
    "curl --data-raw '{}' https://api.github.com/repos/o/r/issues",
    "curl -F file=@x https://uploads.github.com/repos/o/r/releases/1/assets",
    "wget --method=DELETE https://api.github.com/repos/o/r/issues/1",
    # gh 写子命令（任务清单逐项）
    "gh pr merge 7", "gh pr close 7", "gh pr create --title x",
    "gh pr edit 7 --title x", "gh pr review 7 --approve",
    "gh pr comment 7 --body x",
    "gh issue close 7", "gh issue create --title x",
    "gh issue edit 7 --title x", "gh issue comment 7 --body x",
    "gh issue delete 7 --yes",
    "gh release create v1", "gh release delete v1 --yes",
    "gh repo delete o/r --yes", "gh repo edit o/r --description x",
    "gh secret set TOKEN", "gh secret delete TOKEN",
    "gh variable set X --body y", "gh variable delete X",
    # 清单外写/未知子命令 fail-closed
    "gh workflow run ci.yml", "gh label create bug",
    "gh auth login", "gh repo fork o/r", "gh frobnicate thing",
    # git 强推
    "git push --force origin main", "git push -f",
    "git push --force-with-lease origin main",
    "git push origin +main", "git -C /tmp/x push --force",
    # 旁路形态：前缀、绝对路径、链式、子 shell、命令替换、全局标志
    "sudo gh pr merge 7",
    "FOO=bar gh issue close 7",
    "env FOO=bar gh pr create",
    "/usr/bin/gh pr merge 7",
    "echo hi && gh pr merge 7",
    "gh pr view 7; gh issue delete 7",
    "bash -c 'gh pr merge 7'",
    "sh -c \"curl -X DELETE https://api.github.com/repos/o/r\"",
    "echo $(gh pr merge 7)",
    "gh --repo o/r pr merge 7",
    "gh pr --repo o/r merge 7",
    "xargs gh issue close",
    "python3 -c \"import requests; requests.post('https://api.github.com/x')\"",
]

ALLOWED = [
    "gh pr view 7", "gh pr list", "gh pr list --state open --limit 5",
    "gh pr checks 7", "gh pr diff 7",
    "gh issue view 7", "gh issue list --label bug",
    "gh api repos/o/r", "gh api repos/o/r/pulls -X GET",
    "gh api repos/o/r -f per_page=5 --method GET",
    "gh release view v1", "gh release list",
    "gh repo view o/r", "gh repo list",
    "gh secret list", "gh variable list", "gh variable get X",
    "gh search prs --repo o/r fix", "gh auth status",
    "gh --version", "gh pr view 7 --json title,state",
    "curl https://api.github.com/repos/o/r",
    "curl -s https://api.github.com/repos/o/r/pulls",
    "curl -X GET https://api.github.com/repos/o/r",
    "curl -X POST https://example.com/hook -d '{}'",  # 非 GitHub API
    "git push origin main", "git status", "git commit -m x",
    "echo 'gh pr merge 7'",  # 引号里只是文本
    "ls -la", "python3 tools/hook-guard.py --help",
]


class TestCheckCommand(unittest.TestCase):
    def test_blocked(self):
        for cmd in BLOCKED:
            with self.subTest(cmd=cmd):
                blocked, reason = hook_guard.check_command(cmd)
                self.assertTrue(blocked, f"应拦未拦：{cmd}")
                self.assertTrue(reason)

    def test_allowed(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                blocked, reason = hook_guard.check_command(cmd)
                self.assertFalse(blocked, f"应放未放：{cmd}（{reason}）")

    def test_curl_combined_long_data_blocked(self):
        # 回归：组合短选项粘连长数据（>512）不得绕过写判定
        for flag in ("-sSd", "-sT", "-sF@"):
            cmd = f"curl {flag}{'A' * 600} https://api.github.com/repos/a/b/issues"
            with self.subTest(flag=flag):
                self.assertTrue(hook_guard.check_command(cmd)[0], cmd[:40])

    def test_empty_fail_closed(self):
        self.assertTrue(hook_guard.check_command("")[0])
        self.assertTrue(hook_guard.check_command(None)[0])


class TestCheckTool(unittest.TestCase):
    def test_mcp_write_blocked(self):
        for name in ("mcp__github__create_issue",
                     "mcp__github__merge_pull_request",
                     "mcp__github__add_issue_comment",
                     "mcp__github__create_or_update_file",
                     "mcp__github__delete_file",
                     "mcp__github__push_files",
                     "mcp__github__frobnicate_thing",  # github 未知工具
                     "create_pull_request", "update_issue"):
            with self.subTest(name=name):
                self.assertTrue(hook_guard.check_tool(name)[0], name)

    def test_mcp_read_allowed(self):
        for name in ("mcp__github__get_issue",
                     "mcp__github__list_pull_requests",
                     "mcp__github__search_code",
                     "mcp__github__pull_request_read",
                     "mcp__other__create_note"):  # 非 GitHub MCP 不归本门
            with self.subTest(name=name):
                self.assertFalse(hook_guard.check_tool(name)[0], name)


class TestProtocols(unittest.TestCase):
    def run_guard(self, args, stdin="", env_extra=None):
        env = dict(os.environ)
        env.pop("GATES_REPO", None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run([sys.executable, SCRIPT] + args, input=stdin,
                              capture_output=True, text=True, env=env)

    def test_check_cli(self):
        r = self.run_guard(["--check", "gh pr merge 7"])
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.run_guard(["--check", "gh pr view 7"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_guard(["--check-tool", "mcp__github__create_issue"])
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_claude_mode(self):
        event = {"tool_name": "Bash",
                 "tool_input": {"command": "gh issue close 7"}}
        r = self.run_guard(["claude"], json.dumps(event))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("包装器", r.stderr)
        event["tool_input"]["command"] = "gh issue view 7"
        r = self.run_guard(["claude"], json.dumps(event))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # MCP 写工具事件同样拦
        event = {"tool_name": "mcp__github__merge_pull_request",
                 "tool_input": {"pullNumber": 7}}
        r = self.run_guard(["claude"], json.dumps(event))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        # 非法 JSON fail-closed
        r = self.run_guard(["claude"], "not json")
        self.assertEqual(r.returncode, 2)

    def test_cursor_mode(self):
        r = self.run_guard(["cursor"],
                           json.dumps({"command": "gh pr merge 7"}))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["permission"], "deny")
        r = self.run_guard(["cursor"],
                           json.dumps({"command": "gh pr view 7"}))
        self.assertEqual(json.loads(r.stdout)["permission"], "allow")
        # MCP 事件形态（tool_name/tool_input）
        r = self.run_guard(["cursor"], json.dumps(
            {"tool_name": "mcp__github__create_issue", "tool_input": {}}))
        self.assertEqual(json.loads(r.stdout)["permission"], "deny")
        # 非法 JSON 输出 deny，不静默放行
        r = self.run_guard(["cursor"], "not json")
        self.assertEqual(json.loads(r.stdout)["permission"], "deny")

    def test_rm_without_backup_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "victim.txt")
            with open(target, "w", encoding="utf-8") as f:
                f.write("data")
            r = self.run_guard(["--check", f"rm {target}"],
                               env_extra={"GATES_HOME": os.path.join(d, "h")})
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertTrue(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()
