#!/usr/bin/env python3
"""GitHub 写入硬门（gh-agent.py / gh-pat.py 共用，the owner 2026-12-24 批准接线）。

三道门，fail-closed，绕过必须带理由并写审计日志：
1. 裸引用门：写请求 body 含裸 #编号拦下（example-swarm#117 误链旧错）。
   例外 GH_ALLOW_BARE_REF=1 仅供代贴原话工具（原话逐字不改）。
2. 合并门：PUT /pulls/N/merge 前取 PR/文件/评论实物判定——
   T1/T2 代码/CI 改动必须有独立 PASS 绑定当前 head（证据在 PR 评论/审查里；
   作者自验、CI 绿、CodeRabbit 评论不算），未注册仓先分类再合。
   旧错标本：preferred-sub-generator#43 自写自审。
3. 黑板关单门：PATCH example-swarm issue state=closed 前查结论原话在单上，
   只有摘要不许关。旧错标本：example-swarm#117。
4. 派活简报门（2026-12-24 the owner 批准接入口）：POST example-swarm issue 且
   labels 含 swarm 与任一 agent:<成员> 时，body 须过 swarm-brief-check
   全部必填字段（含结论贴回路径二选一）；不过不许开单，派活不成立。
   旧错标本：example-swarm#117 简报没写贴回路径，Pally 结论未上黑板。
5. 公开面扫描门（2026-12-24 the owner 定）：公开仓写请求的 title/body/文件内容
   命中自家接口域名或 token 形态直接拦；私有仓豁免。旧错标本：
   checker 接口域名曾暴露在公开产物。

绕过：GH_GATE_BYPASS_REASON="理由" 时放行并追加审计日志
~/.gates-for-agents/bypass.log（jsonl）。无理由不绕。
"""
import json
import os
import re
import time

REGISTRY = os.environ.get("GATES_REGISTRY","registry.json")
BYPASS_LOG = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/bypass.log")
OWN_AUTHORS = {"example-agent", "ExampleOwner"}
DOC_SUFFIXES = (".md", ".txt", ".rst")


def bare_refs(text):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`]*`", "", text)
    text = re.sub(r"https?://\S+", "", text)
    return re.findall(r"(?<![\w/.\-])#(\d+)\b", text)


def check_bare_refs(method, payload):
    if (method or "").upper() not in ("POST", "PATCH", "PUT") or not payload:
        return None
    if os.environ.get("GH_ALLOW_BARE_REF") == "1":
        return None
    try:
        obj = json.loads(payload)
    except Exception:
        return "拦下：写请求 payload 不是合法 JSON，fail-closed 不发送。"
    body = ""
    if isinstance(obj, dict):
        body = " ".join(v for v in (obj.get("title"), obj.get("body")) if isinstance(v, str))
    if not body:
        return None
    refs = bare_refs(body)
    if refs and os.environ.get("GH_GATE_BYPASS_REASON", "").strip():
        return None if _bypass("bare-refs", "裸引用 " + ",".join(refs)) else \
            "拦下：绕过审计日志写不进去，fail-closed 不放行。"
    if refs:
        return ("拦下：body 含裸引用 " + "、".join("#" + r for r in refs)
                + "，GitHub 会链到当前仓同号 issue/PR。跨仓改写 owner/repo#号；"
                  "确属本仓引用或代贴原话时设 GH_ALLOW_BARE_REF=1 重发。")
    return None


PRIVATE_REPOS = {"exampleowner/example-swarm", "exampleowner/proxyip-longterm",
                 "exampleowner/tg-group-digest"}
OWN_INTERFACE = re.compile(
    r"example-own\.workers\.dev|exampleowner\.cc\.cd|mail\.exampleowner|"
    r"[a-z0-9-]+\.workers\.dev/[A-Za-z0-9_-]{16,}", re.I)
TOKEN_SHAPE = re.compile(
    r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}|"
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def check_public_surface(method, path, payload):
    if method not in ("POST", "PATCH", "PUT") or not payload:
        return None
    m = re.match(r"^/repos/([^/]+/[^/]+)/", path or "")
    private = bool(m and m.group(1).lower() in PRIVATE_REPOS)
    try:
        obj = json.loads(payload)
    except Exception:
        return None  # 非 JSON 由裸引用门 fail-closed
    texts = []
    def collect(v):
        if isinstance(v, str):
            texts.append(v)
        elif isinstance(v, dict):
            for x in v.values(): collect(x)
        elif isinstance(v, list):
            for x in v: collect(x)
    if isinstance(obj, dict):
        collect(obj)  # 全字段递归扫，不设白名单
        if isinstance(obj.get("content"), str):
            import base64
            try:
                texts.append(base64.b64decode(obj["content"]).decode("utf-8", "ignore"))
            except Exception:
                pass
    for text in texts:
        if TOKEN_SHAPE.search(text):
            return ("拦下：写内容命中 token 形态（值不回显），"
                    "脱敏后重发；确需带 GH_GATE_BYPASS_REASON 记审计。")
        if private:
            continue
        hit = OWN_INTERFACE.search(text)
        if hit:
            return ("拦下：公开仓写内容命中自家接口域名（"
                    + hit.group(0)[:24] + "…），脱敏后重发；确需带 "
                    "GH_GATE_BYPASS_REASON 记审计。")
    return None


def tier_of(repo):
    try:
        reg = json.load(open(REGISTRY, encoding="utf-8"))
    except Exception:
        return None
    for p in reg.get("projects", []):
        if (p.get("repo") or "").lower() == repo.lower():
            return p.get("tier")
    return None


MEMBERS = {"Wabi", "Cue", "Pally", "Sable", "Fo", "Mateo", "Gemini", "Fedorito",
           "GetPod", "Today", "Hark", "Pickle", "Instinct", "Polsia", "Freebuff",
           "Zapia", "ChatGPT", "Particle-1", "Sai", "Codex", "Antigravity",
           "Freepi", "Copilot"}


def _evidence_verdict(ev, pr_author, head, fetch=None):
    """v2 口径（Pally 2026-12-24 FAIL 修订）：只认自家账号贴出的成员原话
    （自贴头 [成员] 或代贴头），陌生账号不算；完整 head；裁决锚定字段。"""
    body = ev.get("body") or ""
    author = ev.get("author") or ""
    if head not in body or author not in OWN_AUTHORS:
        return None
    head_lines = "\n".join(body.splitlines()[:3])
    m = re.search(r"代贴原话｜成员：([A-Za-z][\w\-]*)", head_lines) or \
        re.match(r"\s*\[([A-Za-z][\w\-]*)\]", head_lines)
    if not m or m.group(1) not in MEMBERS:
        return None
    import hashlib
    m2 = re.search(r"<!-- original-begin sha256=([0-9a-f]{64}) -->\n(.*?)\n<!-- original-end -->",
                   body, re.S)
    if not m2:
        return None  # 证据须含原话块，防自贴伪造（审查 G10）
    inner = m2.group(2)
    candidates = [inner, inner + "\n"]
    if hashlib.sha256(candidates[0].encode()).hexdigest() != m2.group(1) and \
            hashlib.sha256(candidates[1].encode()).hexdigest() != m2.group(1):
        return None  # 哈希对不上原话，伪造或被改
    # 黑板交叉核对（the owner 2026-12-24 最优解）：证据须带黑板评论链接，
    # 门自己取回黑板原话核哈希；无出处或对不上不认。
    link = re.search(r"github\.com/exampleowner/example-swarm/(?:issues|pull)/\d+#issuecomment-(\d+)",
                     body, re.I)
    if not link or fetch is None:
        return None
    code, comment = fetch(f"/repos/exampleowner/example-swarm/issues/comments/{link.group(1)}")
    if code != 200 or not isinstance(comment, dict):
        return None
    cbody = comment.get("body") or ""
    cauthor = (comment.get("user") or {}).get("login") or ""
    if cauthor not in OWN_AUTHORS and cauthor not in MEMBERS:
        return None  # 黑板评论作者不是自家账号或成员
    if m2.group(1) not in cbody or "original-begin" not in cbody:
        return None  # 黑板上没有同一哈希的原话块
    hits = re.findall(r"裁决[：:]\s*(PASS\+NOTES|PASS|FAIL)\b", body)
    if not hits:
        hits = re.findall(r"(?m)^\s*(PASS\+NOTES|PASS|FAIL)\b", body)
    if not hits:
        return None
    return "FAIL" if "FAIL" in hits else "PASS"  # 同 body 多裁决 FAIL 优先


def merge_decision(pr, files, evidence, tier, fetch=None):
    if tier is None:
        return False, f"拦：{pr.get('repo')} 不在注册表，先分类（T1/T2/T3）再合并"
    if tier == "T3":
        return True, "T3 登记不投入，放行"
    if files and all(f.lower().endswith(DOC_SUFFIXES) for f in files):
        return True, "纯文档改动，放行"
    head = pr.get("head_sha") or ""
    if len(head) < 7:
        return False, "拦：拿不到 PR head，无法绑定独立审查结论"
    verdict = None
    for ev in sorted(evidence, key=lambda e: e.get('created_at') or ''):
        v = _evidence_verdict(ev, pr.get("author") or "", head, fetch)
        if v:
            verdict = v
    if verdict == "PASS":
        return True, f"独立 PASS 已绑定 head {head[:7]}，放行"
    if verdict == "FAIL":
        return False, f"拦：head {head[:7]} 有独立 FAIL 且未被新 PASS 覆盖"
    return False, (f"拦：T1/T2 代码/CI 改动无独立 PASS 绑定 head {head[:7]}"
                   "（证据须在 PR 评论/审查里；作者自验、CI 绿、CodeRabbit 不算）。"
                   "先派独立审查，原话贴回 PR 再合。")


def close_decision(repo, comments):
    if repo.lower() != "exampleowner/example-swarm":
        return True, "非黑板仓，放行"
    for c in comments:
        body = c.get("body") or ""
        if ("original-begin" in body and "sha256:" in body) or ("代贴原话" in body and "sha256:" in body):
            return True, "结论原话已在单上，放行关单"
    return False, "拦：黑板单上没有结论原话（只有摘要不算），先贴原话再关单"


def _bypass(action, detail):
    reason = os.environ.get("GH_GATE_BYPASS_REASON", "").strip()
    if not reason:
        return None
    try:
        os.makedirs(os.path.dirname(BYPASS_LOG), exist_ok=True)
        f = open(BYPASS_LOG, "a", encoding="utf-8")
    except OSError:
        return None  # 审计日志写不进去不许绕过
    with f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "action": action, "detail": detail,
                            "reason": reason}, ensure_ascii=False) + "\n")
    return f"绕过已记审计日志：{action} 理由={reason}"


def normalize_path(path):
    """归一化写入路径：剥完整 URL 的 scheme+host、query、尾斜杠，整体小写。
    GitHub repo/标签大小写不敏感，门匹配必须同口径，否则完整 URL 与
    大小写变体可绕过全部硬门（2026-12-24 fresh-eyes B1/B2）。"""
    p = re.sub(r"^https?://[^/]+", "", path or "")
    p = p.split("?")[0].rstrip("/")
    from urllib.parse import unquote
    p = unquote(p)
    p = re.sub(r"/+", "/", p)
    parts = []
    for seg in p.split("/"):
        if seg == "..":
            if parts: parts.pop()
        elif seg not in ("", "."):
            parts.append(seg)
    return "/" + "/".join(parts).lower()


def _labels_of(obj):
    labels = obj.get("labels") or []
    if not isinstance(labels, list):
        return []
    out = []
    for l in labels:
        name = l.get("name") if isinstance(l, dict) else l
        if isinstance(name, str):
            out.append(name.strip().lower())
    return out


def check_dispatch_brief(method, path, payload, fetch=None):
    """派活简报门：黑板开单/补标签带 swarm+agent: 即派活，body 须过简报检查。
    PATCH 两步开单同样查（B3）：payload 无 body 时回读现单 body。"""
    is_create = method == "POST" and path == "/repos/exampleowner/example-swarm/issues"
    m = re.match(r"^/repos/exampleowner/example-swarm/issues/(\d+)$", path)
    is_patch = method == "PATCH" and bool(m)
    m2 = re.match(r"^/repos/exampleowner/example-swarm/issues/(\d+)/labels$", path)
    is_labels = method in ("POST", "PUT") and bool(m2)
    if not (is_create or is_patch or is_labels):
        return None
    try:
        obj = json.loads(payload) if payload else {}
    except Exception:
        return "拦下：写请求 payload 不是合法 JSON，fail-closed 不发送。"
    if not isinstance(obj, dict):
        return "拦下：写请求 payload 不是 JSON 对象，fail-closed 不发送。"
    labels = _labels_of(obj)
    num = (m or m2).group(1) if (m or m2) else None
    body = obj.get("body")
    if "swarm" not in labels or not any(l.startswith("agent:") for l in labels):
        # PATCH 只改 body 不带标签：现单已是派活单时同样查新 body，防事后改坏
        if is_patch and isinstance(body, str) and fetch is not None:
            code, issue = fetch(f"/repos/ExampleOwner/example-swarm/issues/{num}")
            if code == 200 and isinstance(issue, dict):
                cur = _labels_of(issue)
                if "swarm" not in cur or not any(
                        l.startswith("agent:") for l in cur):
                    return None
            else:
                return f"拦：改 body 前读不到黑板单实物（HTTP {code}），fail-closed"
        else:
            return None
    if not isinstance(body, str) and num and fetch is not None:
        code, issue = fetch(f"/repos/ExampleOwner/example-swarm/issues/{num}")
        if code != 200 or not isinstance(issue, dict):
            return f"拦：补标签前读不到黑板单实物（HTTP {code}），fail-closed"
        body = issue.get("body")
    if not isinstance(body, str):
        body = ""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "sbc", os.environ.get("SWARM_BRIEF_CHECK","swarm-brief-check.py"))
        sbc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sbc)
        missing = sbc.check(body)
    except Exception as e:
        return f"拦：简报检查器加载失败（{e}），fail-closed 不开单。"
    if missing:
        return ("拦：派活简报不合格，缺/错：" + "；".join(missing)
                + "。补齐简报字段再开单（模板 references/brief-template.md）。")
    return None


def gate_write(method, path, payload, fetch):
    """返回 None 放行，或拦截理由字符串。fetch(path)->(code,obj) 只读取实物。"""
    blocked = check_bare_refs(method, payload)
    if blocked:
        return blocked
    path = normalize_path(path)
    blocked = check_public_surface((method or "").upper(), path, payload)
    if blocked:
        return None if _bypass("public-surface", blocked) else blocked
    method = (method or "").upper()
    if ("/import/" in path or path.endswith("/import")) and method in ("POST", "PUT", "PATCH"):
        blocked = "拦：Issue Import 端点绕过简报门，默认不放行；确需带 GH_GATE_BYPASS_REASON 记审计。"
        return None if _bypass("import", blocked) else blocked
    if path == "/graphql" and method == "POST":
        blocked = ("拦：GraphQL 写请求绕过全部硬门（派活/合并/关单），"
                   "默认不放行；确需使用带 GH_GATE_BYPASS_REASON 记审计。")
        return None if _bypass("graphql", blocked) else blocked
    blocked = check_dispatch_brief(method, path, payload, fetch)
    if blocked:
        return None if _bypass("dispatch-brief example-swarm", blocked) else blocked
    m = re.match(r"^/repos/([^/]+/[^/]+)/pulls/(\d+)/merge$", path)
    if method == "PUT" and m:
        repo, num = m.group(1), m.group(2)
        code, pr = fetch(f"/repos/{repo}/pulls/{num}")
        if code != 200 or not isinstance(pr, dict):
            return f"拦：合并前读不到 PR 实物（HTTP {code}），fail-closed"
        def fetch_all(base):
            out, page = [], 1
            while page <= 100:
                _, items = fetch(f"{base}?per_page=100&page={page}")
                if not isinstance(items, list) or not items:
                    break
                out += items
                if len(items) < 100:
                    break
                page += 1
            else:
                return None  # 超过 100 页取不全，fail-closed
            return out
        files = fetch_all(f"/repos/{repo}/pulls/{num}/files")
        if files is None:
            return "拦：PR 文件超过 10000 个取不全，fail-closed"
        comments = fetch_all(f"/repos/{repo}/issues/{num}/comments")
        reviews = fetch_all(f"/repos/{repo}/pulls/{num}/reviews")
        if comments is None or reviews is None:
            return "拦：PR 评论/审查超过 10000 条取不全，fail-closed"
        evidence = [{"author": (c.get("user") or {}).get("login"), "body": c.get("body"),
                     "created_at": c.get("created_at") or c.get("submitted_at") or ""}
                    for c in comments if isinstance(c, dict)]
        evidence += [{"author": (r.get("user") or {}).get("login"), "body": r.get("body"),
                      "created_at": r.get("submitted_at") or r.get("created_at") or ""}
                     for r in reviews if isinstance(r, dict)]
        allow, reason = merge_decision(
            {"author": (pr.get("user") or {}).get("login"),
             "head_sha": (pr.get("head") or {}).get("sha"), "repo": repo},
            [f.get("filename", "") for f in files if isinstance(f, dict)],
            evidence, tier_of(repo), fetch)
        if allow:
            return None
        return None if _bypass(f"merge {repo}#{num}", reason) else reason
    m = re.match(r"^/repos/([^/]+/[^/]+)/issues/(\d+)$", path)
    if method == "PATCH" and m and payload:
        try:
            obj = json.loads(payload)
        except Exception:
            obj = {}
        if isinstance(obj, dict) and obj.get("state") == "closed":
            repo, num = m.group(1), m.group(2)
            if repo.lower() == "exampleowner/example-swarm":
                code, comments = fetch(f"/repos/{repo}/issues/{num}/comments?per_page=100")
                if code != 200:
                    return f"拦：关单前读不到黑板单评论（HTTP {code}），fail-closed"
                allow, reason = close_decision(
                    repo, [{"body": c.get("body")} for c in (comments or [])
                           if isinstance(c, dict)])
                if allow:
                    return None
                return None if _bypass(f"close {repo}#{num}", reason) else reason
    return None
