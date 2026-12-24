#!/usr/bin/env python3
"""hook 共享判定：拦绕过包装器的 GitHub 写操作，Claude Code 与 Cursor 共用。

判定口径（fail-closed）：
- gh：只放行已知只读子命令（pr/issue view/list、api GET、search 等清单内）；
  写子命令（pr merge/close/create/edit/review/comment、issue
  close/create/edit/comment/delete、release create/delete、repo
  delete/edit、secret/variable set/delete 等）与清单外未知子命令一律拦。
  GitHub 写操作只走带 gh-gate 判定的包装器入口。
- curl/wget 直连 api.github.com（及 uploads.github.com）的写方法
  （POST/PATCH/PUT/DELETE，或带 data/form/upload 字段）拦；GET 放行。
- git push --force/-f/--force-with-lease/+refspec 拦；普通 push 放行。
- rm：逐个目标查 delete-gate 备份证明，无证明拦（保留旧 hook 的删除门，
  不因换共享脚本丢掉）。
- GitHub MCP 写工具（create_/update_/delete_/merge_/close_/add_/push_
  等，或名字带 github 且不在只读清单内）拦；只读 MCP 工具放行。
边界：这是工具入口拦截，不是沙箱。解释器里拼字符串调 API、
自写 HTTP 客户端等刻意绕过 hook 拦不全，靠包装器门与事后逃逸审计兜底；
文档里须明示禁用 MCP 写旁路，不能只靠本脚本猜工具名。

用法：
  hook-guard.py claude          # stdin 读 PreToolUse JSON，拦 exit 2 + stderr
  hook-guard.py cursor          # stdin 读 hooks JSON，stdout 输出
                                # {"permission": "allow"|"deny", ...}
  hook-guard.py --check "<命令>"     # 测 shell 命令，拦 exit 2，放行 exit 0
  hook-guard.py --check-tool "<工具名>"  # 测 MCP 工具名，同上退出码
stdin 不是合法 JSON / 事件里既无命令也无工具名时 fail-closed 拦截。
"""
import json
import os
import re
import shlex
import subprocess
import sys

WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}

# gh 已知只读子命令清单（组 -> 动作集合）；清单外一律拦。
GH_READONLY = {
    "pr": {"view", "list", "status", "checks", "diff", "checkout"},
    "issue": {"view", "list", "status"},
    "release": {"view", "list", "download", "verify"},
    "repo": {"view", "list", "clone", "credits"},
    "secret": {"list"},
    "variable": {"list", "get"},
    "workflow": {"view", "list"},
    "run": {"view", "list", "watch", "download"},
    "cache": {"list"},
    "label": {"list"},
    "milestone": {"list", "view"},
    "gist": {"view", "list", "clone"},
    "ssh-key": {"list"},
    "gpg-key": {"list"},
    "codespace": {"list", "view", "logs", "ports"},
    "extension": {"list", "search"},
    "config": {"get", "list"},
    "alias": {"list"},
    "auth": {"status"},
    "org": {"list"},
    "project": {"list", "view", "item-list", "field-list"},
    "ruleset": {"list", "view", "check"},
    "attestation": {"verify", "download"},
    "search": {"prs", "issues", "repos", "code", "commits", "users"},
}
GH_READONLY_TOP = {"help", "version", "--version", "--help", "-h",
                   "status", "browse", "completion", "search"}
# gh 标志中带值的（扫描位置参数时跳过其值，避免把值误认成子命令）
GH_VALUE_FLAGS = {"--repo", "-R", "--hostname", "--json", "--jq",
                  "--template", "-t", "--limit", "-L", "--state", "-s",
                  "--label", "-l", "--author", "--assignee", "--search",
                  "--body", "-b", "--title", "--base", "-B", "--head",
                  "-H", "--method", "-X", "--field", "-f", "--raw-field",
                  "-F", "--input", "--header", "--preview", "--env",
                  "-e", "--org", "-o", "--user", "-u", "--visibility",
                  "--description", "-d", "--homepage", "--topic",
                  "--notes", "-n", "--target", "--discussion-category"}

MCP_WRITE_VERBS = {"create", "update", "delete", "merge", "close", "add",
                   "remove", "edit", "push", "set", "rename", "transfer",
                   "lock", "unlock", "reopen", "assign", "submit",
                   "dismiss", "fork", "request", "reprioritize", "mark",
                   "enable", "disable", "rerun", "cancel", "dispatch"}
MCP_READ_VERBS = {"get", "list", "search", "read", "view", "check",
                  "download", "fetch"}
# 不带 github 前缀也认得出的 GitHub MCP 写工具（末段名）
MCP_KNOWN_WRITE = {
    "create_issue", "update_issue", "add_issue_comment",
    "create_pull_request", "update_pull_request", "merge_pull_request",
    "update_pull_request_branch", "create_or_update_file", "delete_file",
    "push_files", "create_branch", "create_repository", "fork_repository",
    "create_release", "assign_copilot_to_issue", "request_copilot_review",
    "add_sub_issue", "remove_sub_issue", "create_gist", "update_gist",
    "delete_gist", "create_label", "update_label", "delete_label",
    "close_issue", "reopen_issue", "submit_pull_request_review",
    "create_pull_request_review", "add_comment_to_pending_review",
}


def _block(reason):
    return True, reason


def _allow():
    return False, ""


# ---------- shell 切分 ----------

def _segments(cmd):
    """按 ; && || | & 换行切段（引号内不切）；命令替换内容另行递归查。"""
    parts, buf, quote, i = [], [], None, 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"' and i + 1 < len(cmd):
                buf.append(cmd[i + 1])
                i += 1
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if cmd.startswith("&&", i) or cmd.startswith("||", i):
            parts.append("".join(buf))
            buf = []
            i += 2
            continue
        if ch in ";|&\n":
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _tokens(segment):
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return None


_PREFIX_WORDS = {"sudo", "command", "exec", "nice", "nohup", "time",
                 "stdbuf", "builtin", "then", "do", "else", "!", "{",
                 "(", "xargs", "env"}
_PREFIX_VALUE_FLAGS = {"-u", "--user", "-g", "--group", "-C", "-n",
                       "-I", "-i", "-P", "-L", "--chdir", "--unset"}


def _strip_prefixes(tokens):
    """剥环境赋值与 sudo/env/xargs 等前缀，返回真正的 argv。"""
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            i += 1
            continue
        base = os.path.basename(tok).lower()
        if base in _PREFIX_WORDS:
            i += 1
            # 前缀自己的标志（带值的跳过值）
            while i < len(tokens) and tokens[i].startswith("-") \
                    and tokens[i] != "-":
                flag = tokens[i].split("=", 1)[0]
                i += 1
                if flag in _PREFIX_VALUE_FLAGS and "=" not in tokens[i - 1] \
                        and i < len(tokens):
                    i += 1
            continue
        break
    return tokens[i:]


# ---------- 各命令判定 ----------

def _check_gh(tokens):
    args = tokens[1:]
    if not args or args[0] in ("--help", "-h", "--version"):
        return _allow()
    # api 单独判：写方法/字段拦，GET 放行
    positionals = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok.startswith("-") and tok != "-":
            flag = tok.split("=", 1)[0]
            if flag in GH_VALUE_FLAGS and "=" not in tok:
                i += 2
            else:
                i += 1
            continue
        positionals.append(tok)
        i += 1
    if not positionals:
        return _allow()  # gh --repo x 这类无子命令，本身不写
    group = positionals[0].lower()
    if group in GH_READONLY_TOP and group != "search":
        return _allow()
    if group == "api":
        method, has_field = None, False
        j = 0
        while j < len(args):
            tok = args[j]
            if tok in ("-X", "--method") and j + 1 < len(args):
                method = args[j + 1].upper()
                j += 2
                continue
            m = re.match(r"^(?:-X=?|--method=)([A-Za-z]+)$", tok)
            if m:
                method = m.group(1).upper()
            elif tok in ("-f", "-F", "--field", "--raw-field", "--input") \
                    or re.match(r"^(-f|-F|--field=|--raw-field=|--input=)", tok):
                has_field = True
            j += 1
        if method in WRITE_METHODS:
            return _block(f"拦下：gh api {method} 是 GitHub 写操作，"
                          "请走带 gh-gate 判定的包装器入口，不要直连 API。")
        if has_field and method != "GET":
            return _block("拦下：gh api 带字段/--input 默认是写请求，"
                          "请走带 gh-gate 判定的包装器入口；只读请显式 -X GET。")
        return _allow()
    action = positionals[1].lower() if len(positionals) > 1 else ""
    if action in GH_READONLY.get(group, set()):
        return _allow()
    return _block(
        f"拦下：gh {group} {action or '(无动作)'} 不在只读清单内，"
        "按 GitHub 写操作处理，请走带 gh-gate 判定的包装器入口。")


def _check_curl(tokens, prog):
    text = " ".join(tokens)
    if not re.search(r"(api|uploads)\.github\.com", text):
        return _allow()
    method, has_data = None, False
    data_flags = {"-d", "--data", "--data-raw", "--data-binary",
                  "--data-urlencode", "--data-ascii", "-F", "--form",
                  "--form-string", "-T", "--upload-file", "--json",
                  "--post-data", "--post-file"}
    j = 1
    while j < len(tokens):
        tok = tokens[j]
        if tok in ("-X", "--request", "--method") and j + 1 < len(tokens):
            method = tokens[j + 1].upper()
            j += 2
            continue
        # 组合短标志：-sX POST（X 在末尾，值在下一参数）/ -sXPOST
        if re.match(r"^-[A-Za-z]*X$", tok) and j + 1 < len(tokens):
            method = tokens[j + 1].upper()
            j += 2
            continue
        m = re.match(r"^(?:-[A-Za-z]*X=?|--request=|--method=)"
                     r"([A-Za-z]+)$", tok)
        if m:
            method = m.group(1).upper()
        elif tok.split("=", 1)[0] in data_flags \
                or re.match(r"^-[A-Za-z]{0,16}[dFT](?:\S{1,512})?$", tok):
            has_data = True
        j += 1
    if method in WRITE_METHODS or has_data:
        return _block(f"拦下：{prog} 直连 GitHub API 写操作"
                      f"（method={method or '字段推定写'}），"
                      "请走带 gh-gate 判定的包装器入口，不要直连 API。")
    return _allow()


def _check_git(tokens):
    args = tokens[1:]
    i = 0
    while i < len(args):  # 跳过 git 全局标志（-C/-c 带值）
        tok = args[i]
        if tok in ("-C", "-c", "--git-dir", "--work-tree") and i + 1 < len(args):
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        break
    if i >= len(args) or args[i] != "push":
        return _allow()
    for tok in args[i + 1:]:
        if tok in ("--force", "-f", "--force-if-includes") \
                or tok.startswith("--force-with-lease") \
                or re.match(r"^-[A-Za-z]{0,16}f[A-Za-z]{0,16}$", tok) \
                or tok.startswith("+"):
            return _block("拦下：git push 强推（--force/-f/"
                          "--force-with-lease/+refspec）会改写远端历史，"
                          "须走包装器/人工确认，不在 hook 放行内。")
    return _allow()


def _check_rm(tokens):
    targets, seen_dashdash = [], False
    for tok in tokens[1:]:
        if not seen_dashdash and tok == "--":
            seen_dashdash = True
        elif not seen_dashdash and tok.startswith("-") and tok != "-":
            continue
        else:
            targets.append(tok)
    if not targets:
        return _allow()
    root = os.environ.get("GATES_REPO") or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    gate = os.path.join(root, "gates", "delete-gate", "gate.py")
    if not os.path.isfile(gate):
        return _block(f"拦下：找不到 delete-gate（{gate}），"
                      "无法核删除备份证明，fail-closed。")
    for target in targets:
        if re.search(r"[*?\[]", target):
            return _block(f"拦下：rm 目标含通配符 {target}，"
                          "无法逐个核备份证明，先展开清单逐个过 delete-gate。")
        r = subprocess.run([sys.executable, gate, "check", target],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return _block((r.stdout or r.stderr).strip()
                          or f"拦下：{target} 无备份证明，"
                             "先跑 delete-gate backup。")
    return _allow()


def _check_segment(segment):
    tokens = _tokens(segment)
    if tokens is None:
        # 引号不闭合等解析失败：原始文本命中写模式就拦，不静默放行
        if re.search(r"\bgh\s+(api\b.*\b(POST|PATCH|PUT|DELETE)\b|"
                     r"(pr|issue|release|repo|secret|variable)\s+"
                     r"(merge|close|create|edit|review|comment|delete|set)\b)",
                     segment, re.I) \
                or re.search(r"\bcurl\b.*api\.github\.com.*"
                             r"\b(POST|PATCH|PUT|DELETE)\b", segment, re.I):
            return _block("拦下：命令解析失败且命中 GitHub 写模式，"
                          "fail-closed，请走包装器入口。")
        return _allow()
    tokens = _strip_prefixes(tokens)
    if not tokens:
        return _allow()
    prog = os.path.basename(tokens[0]).lower()
    if prog.endswith(".exe"):
        prog = prog[:-4]
    if prog in ("bash", "sh", "zsh", "dash") and "-c" in tokens:
        inner = tokens[tokens.index("-c") + 1] \
            if tokens.index("-c") + 1 < len(tokens) else ""
        return check_command(inner)
    if prog == "gh":
        return _check_gh(tokens)
    if prog in ("curl", "wget"):
        return _check_curl(tokens, prog)
    if prog == "git":
        return _check_git(tokens)
    if prog == "rm":
        return _check_rm(tokens)
    if re.match(r"^(python|python3|node|ruby|perl)", prog):
        text = " ".join(tokens)
        if re.search(r"(api|uploads)\.github\.com", text) and re.search(
                r"\b(POST|PATCH|PUT|DELETE)\b|\.(post|patch|put|delete)\s*\(",
                text, re.I):
            return _block("拦下：解释器内直连 GitHub API 写操作，"
                          "请走带 gh-gate 判定的包装器入口。")
    return _allow()


def check_command(cmd):
    """输入命令字符串，返回 (是否拦截, 原因)。"""
    if not isinstance(cmd, str) or not cmd.strip():
        return _block("拦下：命令为空或不是字符串，无法判定，fail-closed。")
    # 命令替换 $(...) 与反引号内的命令同样查
    for inner in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", cmd):
        blocked, reason = check_command(inner[0] or inner[1])
        if blocked:
            return blocked, reason
    for segment in _segments(cmd):
        blocked, reason = _check_segment(segment)
        if blocked:
            return blocked, reason
    return _allow()


def check_tool(tool_name):
    """输入 MCP 工具名，返回 (是否拦截, 原因)。"""
    if not isinstance(tool_name, str) or not tool_name.strip():
        return _block("拦下：工具名为空，无法判定，fail-closed。")
    name = tool_name.strip().lower()
    last = re.split(r"__|::|/|\.", name)[-1]
    verb = last.split("_", 1)[0].split("-", 1)[0]
    if last in MCP_KNOWN_WRITE or verb in MCP_WRITE_VERBS and (
            "github" in name or last in MCP_KNOWN_WRITE
            or re.search(r"(issue|pull_request|repository|release|gist|"
                         r"label|branch|file)", last)):
        return _block(f"拦下：GitHub MCP 写工具 {tool_name} 是写旁路，"
                      "写操作只走带 gh-gate 判定的包装器入口；"
                      "MCP 只留只读工具。")
    if "github" in name and verb not in MCP_READ_VERBS \
            and not last.endswith(("_read", "_list", "_get")):
        return _block(f"拦下：GitHub MCP 工具 {tool_name} 不在只读清单内，"
                      "fail-closed，写操作只走包装器入口。")
    return _allow()


def check_event(event):
    """hook 事件 dict -> (是否拦截, 原因)。兼容 Claude/Cursor 字段形态。"""
    if not isinstance(event, dict):
        return _block("拦下：hook 事件不是 JSON 对象，无法判定，fail-closed。")
    tool_name = event.get("tool_name") or event.get("toolName") \
        or event.get("name")
    tool_input = event.get("tool_input") or event.get("toolInput") \
        or event.get("input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {}
    cmd = event.get("command") or tool_input.get("command")
    if isinstance(cmd, str) and cmd.strip():
        return check_command(cmd)
    if tool_name:
        return check_tool(str(tool_name))
    return _block("拦下：hook 事件里既无命令也无工具名，无法判定，fail-closed。")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) == 2 and args[0] == "--check":
        blocked, reason = check_command(args[1])
        print(reason if blocked else "放行")
        return 2 if blocked else 0
    if len(args) == 2 and args[0] == "--check-tool":
        blocked, reason = check_tool(args[1])
        print(reason if blocked else "放行")
        return 2 if blocked else 0
    if args == ["claude"]:
        try:
            event = json.load(sys.stdin)
        except Exception:
            print("拦下：hook stdin 不是合法 JSON，fail-closed。",
                  file=sys.stderr)
            return 2
        blocked, reason = check_event(event)
        if blocked:
            print(reason, file=sys.stderr)
            return 2
        return 0
    if args == ["cursor"]:
        try:
            event = json.load(sys.stdin)
            blocked, reason = check_event(event)
        except Exception:
            blocked, reason = True, "hook stdin 不是合法 JSON，fail-closed。"
        if blocked:
            print(json.dumps({"permission": "deny",
                              "user_message": reason,
                              "agent_message": reason}, ensure_ascii=False))
        else:
            print(json.dumps({"permission": "allow"}))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
