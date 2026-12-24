#!/usr/bin/env python3
"""GitHub 写入硬门（写入 wrapper 共用）。

个性化值（自家账号、私有仓、黑板仓、成员名单、自家接口域名）全部从仓库根
config.json 读（见 config.example.json），缺配置 fail-closed 报错，不静默放行。

五道门，fail-closed，绕过必须带理由并写审计日志：
1. 裸引用门：写请求 body 含裸 #编号拦下（跨仓误链旧错）。
   例外 GH_ALLOW_BARE_REF=1 仅供代贴原话工具（原话逐字不改），
   使用时必须写审计日志，写不进去不放行。
2. 合并门：PUT /pulls/N/merge 前取 PR/文件/评论实物判定——
   T1/T2 代码/CI 改动必须有独立 PASS 绑定当前 head（证据在 PR 评论/审查里，
   审查成员不得是 PR 作者本人——按 config 的 member_logins 绑定 login 比对，
   未绑定时退回成员名与作者 login 同名比对；作者自验、CI 绿、机器人评论不算），
   未注册/不在配置内的仓先分类再合。取数非 200 一律 fail-closed 拦截。
3. 黑板关单门：PATCH 黑板仓 issue state=closed 前查结论原话在单上，
   原话块 sha256 必须重算对得上，只有摘要/只有哈希字样不许关；
   且原话评论的实际发布账号须是登记作者（member_logins 绑定 login）
   或获准代贴者（own_authors/authorized_posters），陌生账号贴的原话
   不算。机械检查只核「原话在单上+发布账号合规」；调度者关单前与
   收到原文逐字比对的独立核验是另一层（见 adopt/hosted-assistants.md
   状态表），门不替代它、也不因门放行而免除。
   目标仓不在配置内（private_repos/blackboard_repo/known_repos/注册表）时拦截。
4. 派活简报门：开单/补标签带 swarm 与任一 agent:<成员> 标签即派活，
   body 须过简报检查全部必填字段（含结论贴回路径）；目标仓不在配置内拦截。
5. 公开面扫描门：公开仓写请求的 title/body/文件内容命中自家接口域名或
   token 形态直接拦；私有仓只豁免域名，token 形态照拦。

绕过：GH_GATE_BYPASS_REASON="理由" 时放行并追加审计日志
~/.gates-for-agents/bypass.log（jsonl）。无理由不绕，日志写不进去不绕。

CLI：
  gate.py --help
  gate.py check < request.json   # {"method":"POST","path":"/repos/o/r/issues",
                                  #  "payload":{...}} 判定，拦截 exit 1
  无参打印用法 exit 2，不静默 exit 0。
"""
import hashlib
import json
import os
import re
import sys
import time

BYPASS_LOG = os.path.expanduser(
    os.environ.get("GATES_HOME", "~/.gates-for-agents") + "/bypass.log")
DOC_SUFFIXES = (".md", ".txt", ".rst")
_REQUIRED = ["own_interface_domains", "private_repos", "blackboard_repo",
             "own_authors", "members"]


def _load_gate_config(required=_REQUIRED):
    """把仓库根加入 sys.path 后动态 import 根 config.py（模块名就是 config；
    门自身模块名不是 config，不冲突）。已有同名模块但不是本仓的，强制按路径加载。"""
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = sys.modules.get("config")
    if mod is None or getattr(mod, "ROOT", None) != root:
        spec = importlib.util.spec_from_file_location(
            "config", os.path.join(root, "config.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["config"] = mod
        spec.loader.exec_module(mod)
    return mod.load(required=list(required))


def _validate_cfg(cfg):
    """配置类型校验（fail-closed）：数组键写成字符串会把名单拆成
    字符集静默放行（如 own_authors:"example-agent" 让单字符账号
    冒充自家账号），类型不对一律 SystemExit 明确报错，不抛
    traceback、不按字符集/空集放行。只查本门用到的键；
    member_logins/authorized_posters 形态损坏由各自调用方
    fail-closed（见 _member_login/_authorized_posters）。"""
    if not isinstance(cfg, dict):
        raise SystemExit("gh-gate 拦截：配置须是 JSON 对象，fail-closed 不放行")
    for key in ("own_interface_domains", "private_repos",
                "own_authors", "members"):
        value = cfg.get(key)
        if not isinstance(value, list) or not value or any(
                not isinstance(v, str) or not v.strip() for v in value):
            raise SystemExit(
                f"gh-gate 拦截：配置键 {key} 须是非空字符串列表"
                f"（实际 {type(value).__name__}），fail-closed 不放行")
    bb = cfg.get("blackboard_repo")
    if not isinstance(bb, str) or "/" not in bb.strip():
        raise SystemExit(
            "gh-gate 拦截：配置键 blackboard_repo 须是 owner/repo 字符串，"
            "fail-closed 不放行")
    known = cfg.get("known_repos")
    if known is not None and (not isinstance(known, list) or any(
            not isinstance(v, str) or not v.strip() for v in known)):
        raise SystemExit(
            "gh-gate 拦截：配置键 known_repos 须是字符串列表，"
            "fail-closed 不放行")
    for key in ("registry_file", "brief_check_file"):
        value = cfg.get(key)
        if value is not None and (not isinstance(value, str)
                                  or not value.strip()):
            raise SystemExit(
                f"gh-gate 拦截：配置键 {key} 须是非空字符串路径，"
                "fail-closed 不放行")
    return cfg


def _cfg():
    return _validate_cfg(_load_gate_config())


def _own_authors(cfg=None):
    return {a.strip() for a in _validate_cfg(cfg or _cfg())["own_authors"]}


def _private_repos(cfg=None):
    return {r.strip().lower()
            for r in _validate_cfg(cfg or _cfg())["private_repos"]}


def _blackboard_repo(cfg=None):
    return _validate_cfg(cfg or _cfg())["blackboard_repo"].strip()


def _members(cfg=None):
    return {m.strip() for m in _validate_cfg(cfg or _cfg())["members"]}


def _member_login(reviewer, cfg=None):
    """成员名 -> GitHub login 绑定（config 可选键 member_logins）。
    返回 (login, ok)：未绑定 login=None、ok=True；绑定值损坏 ok=False
    （调用方 fail-closed，不按未绑定放行）。键名大小写不敏感。"""
    raw = (cfg or _cfg()).get("member_logins")
    if raw is None:
        return None, True
    if not isinstance(raw, dict):
        return None, False
    for name, login in raw.items():
        if isinstance(name, str) and name.lower() == reviewer.lower():
            if isinstance(login, str) and login.strip():
                return login.strip(), True
            return None, False
    return None, True


def _authorized_posters(cfg=None):
    """获准代贴者 login 集合（小写）：own_authors（调度者/自家账号）
    + config 可选键 authorized_posters。返回 (set, ok)：authorized_posters
    形态损坏（非列表/含非字符串）ok=False，调用方 fail-closed。"""
    cfg = _validate_cfg(cfg or _cfg())
    posters = {a.strip().lower() for a in cfg["own_authors"]}
    raw = cfg.get("authorized_posters")
    if raw is None:
        return posters, True
    if not isinstance(raw, list) or any(
            not isinstance(a, str) or not a.strip() for a in raw):
        return posters, False
    posters |= {a.strip().lower() for a in raw}
    return posters, True


def _member_head(body):
    """原话评论成员头：返回 (kind, member)，kind 为 relay/self；
    无成员头返回 (None, None)。只看正文前三行。"""
    head_lines = "\n".join(
        (body if isinstance(body, str) else "").splitlines()[:3])
    m = re.search(r"代贴原话｜成员：([A-Za-z][\w\-]*)", head_lines)
    if m:
        return "relay", m.group(1)
    m = re.match(r"\s*\[([A-Za-z][\w\-]*)\]", head_lines)
    if m:
        return "self", m.group(1)
    return None, None


def _publisher_ok(comment, cfg=None):
    """原话评论发布账号机械核对。返回 (ok, reason)。

    - 发布账号缺失/陌生账号：不算原话证据；
    - 代贴头：成员须在 members 名单，发布账号须是获准代贴者
      （own_authors/authorized_posters）；
    - 自贴头：成员须在名单，发布账号须是该成员 member_logins 绑定
      login 或获准代贴者；成员未绑定且发布者非获准代贴者时无法核对
      作者身份，fail-closed 不算；
    - 无成员头：发布账号须是获准代贴者或任一成员绑定 login。
    配置损坏（authorized_posters/member_logins 形态不对）fail-closed。"""
    cfg = _validate_cfg(cfg or _cfg())
    raw_author = comment.get("author")
    author = raw_author.strip() if isinstance(raw_author, str) else ""
    if not author:
        return False, "原话评论缺发布账号，无法核对作者，不算证据"
    posters, ok = _authorized_posters(cfg)
    if not ok:
        return False, "authorized_posters 配置损坏，fail-closed 不认原话"
    kind, member = _member_head(comment.get("body") or "")
    if kind is not None and member not in _members(cfg):
        return False, f"原话成员头 {member} 不在 members 名单，不算证据"
    if kind == "relay":
        if author.lower() in posters:
            return True, ""
        return False, (f"代贴原话发布账号 {author} 不在获准代贴名单"
                       "（own_authors/authorized_posters），不算证据")
    if kind == "self":
        bound, binding_ok = _member_login(member, cfg)
        if not binding_ok:
            return False, f"成员 {member} 的 member_logins 绑定损坏，fail-closed"
        if bound is not None and author.lower() == bound.lower():
            return True, ""
        if author.lower() in posters:
            return True, ""
        if bound is None:
            return False, (f"成员 {member} 未绑定 member_logins，发布账号 "
                           f"{author} 又非获准代贴者，作者身份无法核对，不算证据")
        return False, (f"自贴原话发布账号 {author} 不是成员 {member} 的"
                       f"绑定 login {bound}，也不在获准代贴名单，不算证据")
    if author.lower() in posters:
        return True, ""
    raw = cfg.get("member_logins")
    if isinstance(raw, dict) and any(
            isinstance(v, str) and v.strip().lower() == author.lower()
            for v in raw.values()):
        return True, ""
    return False, (f"原话发布账号 {author} 不是登记作者（member_logins）"
                   "也不是获准代贴者（own_authors/authorized_posters），不算证据")


def _registry_path(cfg=None):
    if os.environ.get("GATES_REGISTRY"):
        return os.environ["GATES_REGISTRY"]
    cfg = _validate_cfg(cfg or _cfg())
    raw = cfg.get("registry_file") or "tools/registry.example.json"
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return raw if os.path.isabs(raw) else os.path.join(root, raw)


def _registry_projects(cfg=None):
    try:
        with open(_registry_path(cfg), encoding="utf-8") as f:
            reg = json.load(f)
    except Exception:
        return []
    return reg.get("projects", []) if isinstance(reg, dict) else []


def _known_repos(cfg=None):
    """配置内仓全集：私有仓 + 黑板仓 + known_repos + 注册表项目仓。"""
    cfg = _validate_cfg(cfg or _cfg())
    known = _private_repos(cfg)
    known.add(cfg["blackboard_repo"].strip().lower())
    known |= {r.strip().lower() for r in cfg.get("known_repos", [])}
    known |= {(p.get("repo") or "").lower()
              for p in _registry_projects(cfg) if p.get("repo")}
    return known


def _own_interface_re(cfg=None):
    domains = _validate_cfg(cfg or _cfg())["own_interface_domains"]
    parts = [re.escape(d.strip()) for d in domains]
    parts.append(r"[a-z0-9-]+\.workers\.dev/[A-Za-z0-9_-]{16,}")
    return re.compile("|".join(parts), re.I)


TOKEN_SHAPE = re.compile(
    r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{16,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|AIza[A-Za-z0-9_-]{30,}|"
    r"glpat-[A-Za-z0-9_-]{16,}|npm_[A-Za-z0-9]{30,}|"
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}|"
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def _audit(action, detail, reason=""):
    """写审计日志；成功返回 True，写不进去返回 False（调用方 fail-closed）。"""
    try:
        os.makedirs(os.path.dirname(BYPASS_LOG), exist_ok=True)
        with open(BYPASS_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(
                {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "action": action, "detail": detail, "reason": reason},
                ensure_ascii=False) + "\n")
    except OSError:
        return False
    return True


def _bypass(action, detail):
    reason = os.environ.get("GH_GATE_BYPASS_REASON", "").strip()
    if not reason:
        return None
    if not _audit(action, detail, reason):
        return None  # 审计日志写不进去不许绕过
    return f"绕过已记审计日志：{action} 理由={reason}"


def bare_refs(text):
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`]*`", "", text)
    text = re.sub(r"https?://\S+", "", text)
    return re.findall(r"(?<![\w/.\-])#(\d+)\b", text)


def check_bare_refs(method, payload):
    if (method or "").upper() not in ("POST", "PATCH", "PUT") or not payload:
        return None
    try:
        obj = json.loads(payload)
    except Exception:
        return "拦下：写请求 payload 不是合法 JSON，fail-closed 不发送。"
    body = ""
    if isinstance(obj, dict):
        body = " ".join(v for v in (obj.get("title"), obj.get("body"))
                        if isinstance(v, str))
    if not body:
        return None
    refs = bare_refs(body)
    if not refs:
        return None
    if os.environ.get("GH_ALLOW_BARE_REF") == "1":
        # 代贴原话例外也要留痕：审计日志写不进去不放行
        if _audit("allow-bare-ref", "裸引用 " + ",".join(refs),
                  "GH_ALLOW_BARE_REF=1"):
            return None
        return "拦下：GH_ALLOW_BARE_REF 绕过审计日志写不进去，fail-closed 不放行。"
    if os.environ.get("GH_GATE_BYPASS_REASON", "").strip():
        return None if _bypass("bare-refs", "裸引用 " + ",".join(refs)) else \
            "拦下：绕过审计日志写不进去，fail-closed 不放行。"
    return ("拦下：body 含裸引用 " + "、".join("#" + r for r in refs)
            + "，GitHub 会链到当前仓同号 issue/PR。跨仓改写 owner/repo#号；"
              "确属本仓引用或代贴原话时设 GH_ALLOW_BARE_REF=1 重发（会记审计）。")


def check_public_surface(method, path, payload):
    if method not in ("POST", "PATCH", "PUT") or not payload:
        return None
    cfg = _cfg()  # 缺配置 fail-closed，不按空域名表放行
    m = re.match(r"^/repos/([^/]+/[^/]+)/", path or "")
    private = bool(m and m.group(1).lower() in _private_repos(cfg))
    try:
        obj = json.loads(payload)
    except Exception:
        return None  # 非 JSON 由裸引用门 fail-closed
    texts = []

    def collect(v):
        if isinstance(v, str):
            texts.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                collect(x)
        elif isinstance(v, list):
            for x in v:
                collect(x)

    if isinstance(obj, (dict, list)):
        collect(obj)  # 全字段递归扫，不设白名单（labels 数组同样扫）
        if isinstance(obj, dict) and isinstance(obj.get("content"), str):
            import base64
            try:
                texts.append(base64.b64decode(obj["content"]).decode(
                    "utf-8", "ignore"))
            except Exception:
                pass
    own_interface = _own_interface_re(cfg)
    for text in texts:
        if TOKEN_SHAPE.search(text):
            return ("拦下：写内容命中 token 形态（值不回显），"
                    "脱敏后重发；确需带 GH_GATE_BYPASS_REASON 记审计。")
        if private:
            continue
        hit = own_interface.search(text)
        if hit:
            return ("拦下：公开仓写内容命中自家接口域名（"
                    + hit.group(0)[:24] + "…），脱敏后重发；确需带 "
                    "GH_GATE_BYPASS_REASON 记审计。")
    return None


def tier_of(repo, cfg=None):
    for p in _registry_projects(cfg):
        if (p.get("repo") or "").lower() == repo.lower():
            return p.get("tier")
    return None


_ORIGINAL_BLOCK = re.compile(
    r"<!-- original-begin sha256=([0-9a-f]{64}) -->\n(.*?)\n<!-- original-end -->",
    re.S)


def _original_block_hash(body):
    """原话块哈希重算校验：块存在且 sha256(块内容) 与声明一致才返回哈希，
    否则 None。只写哈希字样、块被改过都不算。"""
    m = _ORIGINAL_BLOCK.search(body if isinstance(body, str) else "")
    if not m:
        return None
    inner = m.group(2)
    for cand in (inner, inner + "\n"):
        if hashlib.sha256(cand.encode()).hexdigest() == m.group(1):
            return m.group(1)
    return None



def _original_blocks(body):
    """全部哈希重算对得上的非空原话块 [(hash, inner)]。"""
    if not isinstance(body, str):
        return []
    out = []
    for m in _ORIGINAL_BLOCK.finditer(body):
        inner = m.group(2)
        if not inner.strip():
            continue
        for cand in (inner, inner + "\n"):
            if hashlib.sha256(cand.encode()).hexdigest() == m.group(1):
                out.append((m.group(1), inner))
                break
    return out


# 绑定子句否定标记：绑定出现在否定语境（与 X 无关/已撤回/搁置…）
# 不算关联当前仓/PR（AUDIT3 B-01 残余）。
_BIND_NEGATED = re.compile(
    r"无关|并非|不是本|不是该|不审|未审|已撤回|撤回|搁置|不在本条|"
    r"不在此条|不要审|别审")
_REPO_TOKEN = re.compile(
    r"(?<![\w.\-/])([A-Za-z][\w.\-]*/[A-Za-z0-9][\w.\-]*)"
    r"(?![\w\-/])(?!\.[\w\-])")


def _clause_around(text, start, end):
    """取 [start,end) 所在子句（以 ，；;。\n 为界）。"""
    lo = max(text.rfind(c, 0, start) for c in "，,；;。\n") + 1
    cuts = [text.find(c, end) for c in "，,；;。\n"]
    cuts = [c for c in cuts if c != -1]
    hi = min(cuts) if cuts else len(text)
    return text[lo:hi]


def _repo_pr_bound(text, repo, number, blackboard=None):
    """文本是否把当前仓全称 owner/repo 与当前 PR 号绑定在一起
    （B-01 复核 + AUDIT3 残余）：认 owner/repo#N、
    github.com/owner/repo/pull/N、owner/repo/pull/N、同行或下一行
    「owner/repo … PR #N / 单号 N / #N」（号也可写在仓名前同行）。
    边界：foo/owner/repo#7（仓名前还有路径段）、
    evilgithub.com/owner/repo/pull/7（假域名）不算；仓名子串、
    号前缀（#70 冒充 #7）不算。串扰：PR 号与仓名之间隔着另一个
    仓名 token、子句分隔（；。）、或否定标记（搁置/无关/撤回…）
    时，该 PR 号不归当前仓（other/x PR #7 不能拼到 owner/repo 上）。
    绑定本身处在否定子句（与 owner/repo#7 无关）不算。
    黑板评论链接本身先剥掉，不拿黑板单号冒充当前 PR 号。"""
    if not isinstance(text, str) or not isinstance(repo, str) \
            or "/" not in repo:
        return False
    if isinstance(number, str) and number.isdigit():
        number = int(number)
    if not isinstance(number, int) or isinstance(number, bool) \
            or number <= 0:
        return False
    if blackboard:
        text = re.sub(
            r"(?<![\w.\-])(?:https?://)?(?:www\.)?github\.com/"
            + re.escape(blackboard)
            + r"/(?:issues|pull)/\d+#issuecomment-\d+",
            "", text, flags=re.I)
    # 仓名边界：前不得是词字符/点/连字符/斜杠（foo/owner/repo 拒），
    # 后不得续接仓名字符或路径段（owner/repo-x、owner/repo/pull
    # 走下面的显式 pull 形态），句末点号放行。
    repo_re = (r"(?<![\w.\-/])" + re.escape(repo)
               + r"(?![\w\-/])(?!\.[\w\-])")
    direct = [
        re.compile(repo_re + r"\s*#\s*" + str(number) + r"(?!\d)", re.I),
        re.compile(r"(?<![\w.\-])(?:www\.)?github\.com/"
                   + re.escape(repo) + r"/(?:pull|issues)/"
                   + str(number) + r"(?!\d)", re.I),
        re.compile(r"(?<![\w.\-/])" + re.escape(repo)
                   + r"/(?:pull|issues)/" + str(number) + r"(?!\d)",
                   re.I),
    ]
    for pat in direct:
        for m in pat.finditer(text):
            if not _BIND_NEGATED.search(
                    _clause_around(text, m.start(), m.end())):
                return True
    pr_ref = re.compile(
        r"(?<![\w/.\-])#\s*" + str(number) + r"(?!\d)"
        r"|(?<![A-Za-z])(?:PR|pull\s+request|单号|编号)\s*(?:号)?"
        r"\s*[:：]?\s*#?\s*" + str(number) + r"(?!\d)", re.I)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        for rm in re.finditer(repo_re, line, re.I):
            if _BIND_NEGATED.search(
                    _clause_around(line, rm.start(), rm.end())):
                continue  # 仓名处在否定子句（与 X 无关/已搁置…）
            # 号在仓名之后：同行子句内或下一行，且中间无他仓 token、
            # 无子句分隔（；。）、无否定标记
            segments = [line[rm.end():]]
            if i + 1 < len(lines) and not re.search(
                    r"[；;。]", line[rm.end():]):
                segments.append(lines[i + 1])
            for seg in segments:
                seg = re.split(r"[；;。]", seg, maxsplit=1)[0]
                for pm in pr_ref.finditer(seg):
                    between = seg[:pm.start()]
                    if _REPO_TOKEN.search(between):
                        continue  # 号归中间那个仓，不归当前仓
                    if _BIND_NEGATED.search(between):
                        continue
                    if _BIND_NEGATED.search(_clause_around(
                            seg, pm.start(), pm.end())):
                        continue
                    return True
            # 号在仓名之前同行（PR #7（owner/repo）形态）
            before = re.split(r"[；;。]", line[:rm.start()])[-1]
            for pm in pr_ref.finditer(before):
                between = before[pm.end():]
                if _REPO_TOKEN.search(between):
                    continue
                if _BIND_NEGATED.search(between):
                    continue
                return True
    return False


def _conflicting_binding(text, repo, number, blackboard=None):
    """文本内是否声明了指向其它仓/PR 的绑定（AUDIT3 B-01 残余：
    原话块内已声明他仓/错号时，黑板头绑定不得覆盖放行）。
    认 owner/repo#N（含 foo/owner/repo#N 三段形态）、
    github 形态 URL /pull|issues/N（假域名 evilgithub.com 同算
    冲突）、同子句「other/repo … PR #N/单号 N」，含跨行形态
    「other/repo\nPR #N/单号 N」（与 _repo_pr_bound 的跨行绑定
    同口径，AUDIT4 残余）。与当前仓/PR 一致的不算冲突；
    只提仓名不带号不算。"""
    if not isinstance(text, str) or not isinstance(repo, str):
        return False
    if isinstance(number, str) and number.isdigit():
        number = int(number)
    cur = (repo.lower(), number)
    if blackboard:
        text = re.sub(
            r"(?<![\w.\-])(?:https?://)?(?:www\.)?github\.com/"
            + re.escape(blackboard)
            + r"/(?:issues|pull)/\d+#issuecomment-\d+",
            "", text, flags=re.I)
    for m in re.finditer(
            r"(?<![\w.\-/])([\w.\-]+(?:/[\w.\-]+)+)\s*#\s*(\d+)"
            r"(?!\d)", text):
        # 黑板仓引用是出处不是审查对象（当前仓就是黑板仓时除外）
        if m.group(1).lower() == (blackboard or "").lower() \
                and cur[0] != (blackboard or "").lower():
            continue
        if (m.group(1).lower(), int(m.group(2))) != cur:
            return True
    for m in re.finditer(
            r"([\w.\-]*github\.com)/([\w.\-]+/[\w.\-]+)"
            r"/(?:pull|issues)/(\d+)(?!\d)", text, re.I):
        host = m.group(1).lower()
        if host not in ("github.com", "www.github.com"):
            return True  # 假域名链接冒充当前仓/PR
        if m.group(2).lower() == (blackboard or "").lower() \
                and cur[0] != (blackboard or "").lower():
            continue
        if (m.group(2).lower(), int(m.group(3))) != cur:
            return True
    pr_any = re.compile(
        r"(?<![A-Za-z])(?:PR|pull\s+request|单号|编号)\s*(?:号)?"
        r"\s*[:：]?\s*#?\s*(\d+)(?!\d)", re.I)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        for rm in _REPO_TOKEN.finditer(line):
            # 号在仓名之后：同行子句内或下一行（跨行绑定同口径），
            # 中间隔着另一个仓名 token 时号归那个仓，不归本仓名；
            # 仓名所在行已句号收尾的，下一行的号不归本仓名
            segments = [line[rm.end():]]
            if i + 1 < len(lines) and not re.search(
                    r"[；;。]", line[rm.end():]):
                segments.append(lines[i + 1])
            for seg in segments:
                seg = re.split(r"[；;。]", seg, maxsplit=1)[0]
                pm = pr_any.search(seg)
                if pm and not _REPO_TOKEN.search(seg[:pm.start()]):
                    if rm.group(1).lower() == (blackboard or "").lower() \
                            and cur[0] != (blackboard or "").lower():
                        continue
                    if (rm.group(1).lower(), int(pm.group(1))) != cur:
                        return True
    return False


def _board_header_bound(cbody, repo, number, blackboard=None):
    """黑板评论头绑定（AUDIT3 B-01 残余：评论级 board_bound 改
    块级）：只认首段/成员头附近——首个原话块之前的前 5 个非空行
    内的当前仓/PR 绑定；块后/文末/其它段落的绑定不解锁任何块。
    头部同时声明他仓绑定冲突时不算（顺带提及当前仓不解锁）。"""
    if not isinstance(cbody, str):
        return False
    head = cbody.split("<!-- original-begin", 1)[0]
    lines = [ln for ln in head.splitlines() if ln.strip()][:5]
    header = "\n".join(lines)
    if _conflicting_binding(header, repo, number, blackboard):
        return False
    return _repo_pr_bound(header, repo, number, blackboard)


def _evidence_verdict(ev, pr_author, head, fetch=None, repo=None,
                      number=None):
    """只认自家账号贴出的成员原话（自贴头 [成员] 或代贴头），陌生账号不算；
    审查成员不得是 PR 作者本人；完整 head；原话块哈希重算；裁决锚定字段；
    黑板评论链接取回核同一哈希原话块。块级仓/PR 绑定：原话块内须绑
    当前仓全称+PR 号，或黑板评论头绑定且块内无他仓冲突（含跨行
    「other/repo\nPR #N」形态），防原话块跨仓/跨 PR 复用。"""
    cfg = _cfg()
    body = ev.get("body") if isinstance(ev.get("body"), str) else ""
    author = ev.get("author") if isinstance(ev.get("author"), str) else ""
    # GitHub login 大小写不敏感：config 写 ExampleOwner、评论 login
    # 返回 exampleowner 是同一账号，与关单门 _authorized_posters 同口径
    if head not in body or author.strip().lower() not in {
            a.lower() for a in _own_authors(cfg)}:
        return None
    head_lines = "\n".join(body.splitlines()[:3])
    m = re.search(r"代贴原话｜成员：([A-Za-z][\w\-]*)", head_lines) or \
        re.match(r"\s*\[([A-Za-z][\w\-]*)\]", head_lines)
    if not m or m.group(1) not in _members(cfg):
        return None
    reviewer = m.group(1)
    # 作者自审比对须同命名域：成员名与 GitHub login 不是一回事。
    # 有 member_logins 绑定时比绑定 login 与 pr_author login（大小写不敏感）；
    # 无绑定时退回成员名与 pr_author 同名比对——这挡不住同账号多成员自贴
    # （作者账号贴上另一个成员名的原话），故 SPEC 建议绑定必填。
    bound_login, binding_ok = _member_login(reviewer, cfg)
    if not binding_ok:
        return None  # 绑定配置损坏，fail-closed 不认这份证据
    if pr_author:
        if bound_login is not None:
            if bound_login.lower() == pr_author.lower():
                return None  # 审查成员绑定的就是作者账号：自写自审
        elif reviewer.lower() == pr_author.lower():
            return None  # 未绑定且同名：自写自审不算独立审查
    blocks = _original_blocks(body)
    if not blocks:
        return None  # 证据须含非空原话块且哈希重算对得上，防自贴伪造
    blackboard = _blackboard_repo(cfg)
    link = re.search(r"github\.com/" + re.escape(blackboard) +
                     r"/(?:issues|pull)/\d+#issuecomment-(\d+)", body, re.I)
    if not link or fetch is None:
        return None
    code, comment = fetch(
        f"/repos/{blackboard}/issues/comments/{link.group(1)}")
    if code != 200 or not isinstance(comment, dict):
        return None
    cbody = comment.get("body") or ""
    cauthor = (comment.get("user") or {}).get("login") or ""
    ok, _ = _publisher_ok({"author": cauthor, "body": cbody}, cfg)
    if not ok:
        return None  # 黑板评论发布账号不是登记作者或获准代贴者
    board_hashes = {h for h, _inner in _original_blocks(cbody)}
    board_bound = _board_header_bound(cbody, repo, number, blackboard)
    head_re = re.compile(
        r"(?<![0-9A-Za-z])" + re.escape(head) + r"[0-9a-fA-F]*"
        r"(?![0-9A-Za-z])", re.I)
    hits = []
    for block_hash, inner in blocks:
        if block_hash not in board_hashes or not head_re.search(inner):
            continue
        if not _repo_pr_bound(inner, repo, number, blackboard) and not (
                board_bound and not _conflicting_binding(
                    inner, repo, number, blackboard)):
            continue  # 块级绑定：块内绑当前仓/PR，或黑板头绑定且
            # 块内无他仓冲突；评论其它位置的绑定不解锁本块
        found = re.findall(r"裁决[：:]\s*(PASS\+NOTES|PASS|FAIL)\b", inner)
        if not found:
            found = re.findall(r"(?m)^\s*(PASS\+NOTES|PASS|FAIL)\b", inner)
        hits.extend(found)
    if not hits:
        return None
    return "FAIL" if "FAIL" in hits else "PASS"  # 多块/多裁决 FAIL 优先


def merge_decision(pr, files, evidence, tier, fetch=None):
    if tier is None:
        return False, f"拦：{pr.get('repo')} 不在注册表/配置内，先分类（T1/T2/T3）再合并"
    if tier == "T3":
        return True, "T3 登记不投入，放行"
    if files and all(f.lower().endswith(DOC_SUFFIXES) for f in files):
        return True, "纯文档改动，放行"
    head = pr.get("head_sha") or ""
    if len(head) < 7:
        return False, "拦：拿不到 PR head，无法绑定独立审查结论"
    repo = pr.get("repo")
    number = pr.get("number", pr.get("pr_number"))
    if not isinstance(repo, str) or "/" not in repo or not (
            (isinstance(number, int) and not isinstance(number, bool)
             and number > 0)
            or (isinstance(number, str) and number.isdigit()
                and int(number) > 0)):
        return False, ("拦：拿不到当前仓全称/PR 号，无法核原话块"
                       "关联当前仓/PR，fail-closed")
    verdict = None
    for ev in sorted(evidence or [],
                     key=lambda e: e.get('created_at')
                     if isinstance(e, dict)
                     and isinstance(e.get('created_at'), str) else ''):
        if not isinstance(ev, dict):
            continue
        v = _evidence_verdict(ev, pr.get("author") or "", head, fetch,
                              repo, number)
        if v:
            verdict = v
    if verdict == "PASS":
        return True, f"独立 PASS 已绑定 head {head[:7]}，放行"
    if verdict == "FAIL":
        return False, f"拦：head {head[:7]} 有独立 FAIL 且未被新 PASS 覆盖"
    return False, (f"拦：T1/T2 代码/CI 改动无独立 PASS 绑定 head {head[:7]}"
                   "（证据须在 PR 评论/审查里，审查者不得是作者本人；"
                   "作者自验、CI 绿、机器人评论不算）。"
                   "先派独立审查，原话贴回 PR 再合。")


# 结论锚点：原话块内须含裁决/PASS/FAIL/结论字样才算「结论原话」，
# 普通闲聊块（哈希再对）不能关单，防旧原话/无关原话复用关单。
# 否定语境不算锚点：「还没做结论」「结论待定」「未裁决」是没结论，
# 不是结论——只认字样会让这类块照样放行。否定检查扩到子句级：
# 同一子句（，。；;、换行等分隔）内锚点前的否定词都算，不设
# 距离上限（长否定句隔几十字也拦，只靠子句分隔与别的宾语豁免
# 收误报；含「的」的长定语不设例外，「还没有任何经过确认的
# 结论」照拦）。锚点后否定/非结论后缀跳过 ：:（(【=—— 等前导
# 符号与空白、可带为/是/尚/仍/还 等系词副词，「结论：待定」
# 「结论为待定」「结论尚待确认」「结论【待定】」「结论——待定」
# 「结论=待定」「结论：暂定/TBD/待给出/待完善」「结论：pending」
# 「结论：贴回路径」「结论：请贴回路径/待贴回路径/请贴回原话」
# 与紧贴形态同口径拦；正常「裁决：PASS」「结论：已修复」后缀
# 不是待定/流程词，不误拦。自然语言否定/非结论词表为枚举式，
# 未列形态属已知边界（见 SPEC）。
# 英文锚点加词边界（PASSWORD/FAILURE 里的子串不算，CJK 紧贴
# PASS 算）。「结论贴回路径」类非结论语境不算。
_CONCLUSION_ANCHOR = re.compile(
    r"裁决|结论|(?<![A-Za-z0-9_])(?:PASS\+NOTES|PASS|FAIL)"
    r"(?![A-Za-z0-9_])")
# 子句分隔符：冒号不算分隔（「还没有裁决：PASS」否定须跨冒号生效）
_CLAUSE_DELIM = "，。；;、\n.!?！？()（）【】「」『』"
_ANCHOR_NEGATION = re.compile(
    r"还没|还未|尚未|未曾|仍未|并未|暂无|尚无|没有|不做|别做|暂不|"
    r"先不|无法给出|不能给出|拒绝给出|等待|"
    r"没|未(?!来)|无(?!论)|(?<!期)待|等(?![于同级])|不是|并非|"
    r"非(?![常])|(?i:\bnot\b|\bno\b|\bnever\b|\bwithout\b)")
# 否定词与锚点之间隔着别的宾语（没有阻塞/未发现问题）时，否定
# 的不是结论本身，不算否定语境，防正常结论原话误拦。
_NEGATION_OTHER_OBJECT = re.compile(
    r"阻塞|问题|异议|风险|错误|异常|失败|缺陷|漏洞|FAIL")
# 锚点与后缀之间的前导符号（冒号/括号/等号/破折号等）与系词
# 副词（为/是/尚/仍/还）不改变后缀语义，一并跳过再判后缀词。
_ANCHOR_AFTER_LEAD = r"^[\s：:（(【\[(=—\-–~·/]*(?:为|是|尚|仍|还)?[\s：:（(【\[(=—\-–~·/]*"
_ANCHOR_NEGATED_AFTER = re.compile(
    _ANCHOR_AFTER_LEAD +
    r"(待定|未定|暂定|待出|待补|待确认|待给出|待完善|待复审|"
    r"还没|尚未|仍未|未给出|未形成|未做出|暂无|尚无|"
    r"没有给出|没有形成|没有做出|"
    r"(?i:pending\b|tbd\b|not\s+yet\b))")
# 结论/裁决后接这些词是流程语境，不是结论本身（同样跳过前导
# 符号；请/待/须/需/要 + 贴回/贴 也是流程语境，如「请贴回
# 路径」「待贴回路径」「请贴回原话」）
_ANCHOR_NON_CONCLUSION_AFTER = re.compile(
    _ANCHOR_AFTER_LEAD +
    r"(?:请|待|须|需|要)?(贴回|贴|路径|链接|出处|位置|来源|摘要|锚点|字段|栏)")


def _anchor_negated_before(inner, start):
    """锚点所在子句内、锚点之前是否有否定词（子句级检查）。"""
    clause_start = start
    while clause_start > 0 and inner[clause_start - 1] not in _CLAUSE_DELIM:
        clause_start -= 1
    prefix = inner[clause_start:start]
    for neg in _ANCHOR_NEGATION.finditer(prefix):
        between = prefix[neg.end():]
        if _NEGATION_OTHER_OBJECT.search(between):
            continue  # 否定的是阻塞/问题等别的宾语
        # 含「的」的长定语不设例外：「还没有任何经过确认的结论」
        # 里否定管辖的正是结论，照拦（子句级、不设距离上限）。
        return True
    return False


def _has_conclusion_anchor(inner):
    """原话块内是否有非否定语境的结论锚点（裁决/PASS/FAIL/结论）。"""
    if not isinstance(inner, str):
        return False
    for m in _CONCLUSION_ANCHOR.finditer(inner):
        after = inner[m.end():]
        if m.group(0) in ("裁决", "结论") and \
                _ANCHOR_NON_CONCLUSION_AFTER.match(after):
            continue  # 「结论贴回路径」类流程语境，不是结论
        if _anchor_negated_before(inner, m.start()):
            continue
        if _ANCHOR_NEGATED_AFTER.match(after):
            continue
        return True
    return False


def close_decision(repo, comments):
    cfg = _cfg()
    if not isinstance(repo, str) or not repo.strip():
        return False, "拦：关单目标仓缺失/形态不对，fail-closed 不放行"
    if repo.lower() != _blackboard_repo(cfg).lower():
        if repo.lower() not in _known_repos(cfg):
            return False, (f"拦：关单目标仓 {repo} 不在配置内"
                           "（private_repos/blackboard_repo/known_repos/注册表），"
                           "先登记配置再关单，不静默放行")
        return True, "配置内非黑板仓，放行"
    publisher_reasons = []
    anchor_missing = False
    for c in comments or []:
        if not isinstance(c, dict):
            continue
        for _hash, inner in _original_blocks(c.get("body")):
            if not _has_conclusion_anchor(inner):
                anchor_missing = True
                continue  # 哈希对但无结论锚点：闲聊/无关原话不算结论
            ok, reason = _publisher_ok(c, cfg)
            if ok:
                return True, ("结论原话已在单上、sha256 重算对得上、"
                              "含结论锚点、发布账号是登记作者或获准"
                              "代贴者，放行关单")
            publisher_reasons.append(reason)
    if publisher_reasons:
        return False, ("拦：黑板单上有结论原话块但发布账号核对不过——"
                       + "；".join(publisher_reasons)
                       + "。先由登记作者自贴或获准代贴者代贴再关单")
    if anchor_missing:
        return False, ("拦：黑板单上的原话块哈希对得上但无结论锚点"
                       "（块内须含裁决/PASS/FAIL/结论字样，否定语境"
                       "如「还没做结论」不算），闲聊/无关原话不能关单，"
                       "先贴结论原话再关单")
    return False, ("拦：黑板单上没有哈希重算对得上的结论原话块"
                   "（只有摘要或只有 sha256 字样不算），先贴原话再关单")


def normalize_path(path):
    """归一化写入路径：剥完整 URL 的 scheme+host、query、尾斜杠，整体小写。
    GitHub repo/标签大小写不敏感，门匹配必须同口径，否则完整 URL 与
    大小写变体可绕过全部硬门。"""
    p = re.sub(r"^https?://[^/]+", "", path or "")
    p = p.split("?")[0].rstrip("/")
    from urllib.parse import unquote
    p = unquote(p)
    p = re.sub(r"/+", "/", p)
    parts = []
    for seg in p.split("/"):
        if seg == "..":
            if parts:
                parts.pop()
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
    """派活简报门：任一仓开单/补标签带 swarm+agent: 即派活，body 须过简报检查；
    目标仓不在配置内直接拦截。PATCH 两步开单同样查：payload 无 body 时回读现单。"""
    m = re.match(r"^/repos/([^/]+/[^/]+)/issues(?:/(\d+)(/labels)?)?$", path)
    if not m:
        return None
    repo, num, labels_suffix = m.group(1), m.group(2), m.group(3)
    is_create = method == "POST" and num is None
    is_patch = method == "PATCH" and num is not None and not labels_suffix
    is_labels = method in ("POST", "PUT") and bool(labels_suffix)
    if not (is_create or is_patch or is_labels):
        return None
    try:
        obj = json.loads(payload) if payload else {}
    except Exception:
        return "拦下：写请求 payload 不是合法 JSON，fail-closed 不发送。"
    if is_labels and isinstance(obj, list):
        # GitHub labels 端点标准请求体是字符串数组 ["swarm","agent:x"]，
        # 与 {"labels":[...]} 同口径判定，不误报合法用法
        obj = {"labels": obj}
    if not isinstance(obj, dict):
        return "拦下：写请求 payload 不是 JSON 对象，fail-closed 不发送。"
    labels = _labels_of(obj)
    body = obj.get("body")
    is_dispatch = "swarm" in labels and any(
        l.startswith("agent:") for l in labels)
    if not is_dispatch:
        # PATCH 只改 body 不带标签：现单已是派活单时同样查新 body，防事后改坏
        if is_patch and isinstance(body, str) and fetch is not None:
            code, issue = fetch(f"/repos/{repo}/issues/{num}")
            if code == 200 and isinstance(issue, dict):
                cur = _labels_of(issue)
                if "swarm" not in cur or not any(
                        l.startswith("agent:") for l in cur):
                    return None
            else:
                return f"拦：改 body 前读不到派活单实物（HTTP {code}），fail-closed"
        else:
            return None
    cfg = _cfg()
    if repo.lower() not in _known_repos(cfg):
        return (f"拦：派活目标仓 {repo} 不在配置内"
                "（private_repos/blackboard_repo/known_repos/注册表），"
                "先登记配置再派活，不静默放行")
    if not isinstance(body, str) and num and fetch is not None:
        code, issue = fetch(f"/repos/{repo}/issues/{num}")
        if code != 200 or not isinstance(issue, dict):
            return f"拦：补标签前读不到派活单实物（HTTP {code}），fail-closed"
        body = issue.get("body")
    if not isinstance(body, str):
        body = ""
    try:
        import importlib.util
        checker = os.environ.get("SWARM_BRIEF_CHECK") or \
            cfg.get("brief_check_file") or "tools/swarm-brief-check.py"
        if not os.path.isabs(checker):
            root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            checker = os.path.join(root, checker)
        if not os.path.isfile(checker):
            return f"拦：简报检查器不存在 {checker}，fail-closed 不开单。"
        spec = importlib.util.spec_from_file_location("sbc", checker)
        sbc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sbc)
        missing = sbc.check(body)
    except Exception as e:
        return f"拦：简报检查器加载失败（{e}），fail-closed 不开单。"
    if missing:
        return ("拦：派活简报不合格，缺/错：" + "；".join(missing)
                + "。补齐简报字段再开单。")
    return None


def _fetch_all(fetch, base):
    """分页取全；任一页非 200 / 非列表 / 超 100 页返回 None（fail-closed，
    取数失败不许当成空集放行）。"""
    out, page = [], 1
    while page <= 100:
        code, items = fetch(f"{base}?per_page=100&page={page}")
        if code != 200 or not isinstance(items, list):
            return None
        out += items
        if len(items) < 100:
            return out
        page += 1
    return None


def gate_write(method, path, payload, fetch):
    """返回 None 放行，或拦截理由字符串。fetch(path)->(code,obj) 只读取实物。
    缺配置 raise SystemExit（fail-closed）。"""
    cfg = _cfg()
    blocked = check_bare_refs(method, payload)
    if blocked:
        return blocked
    path = normalize_path(path)
    blocked = check_public_surface((method or "").upper(), path, payload)
    if blocked:
        return None if _bypass("public-surface", blocked) else blocked
    method = (method or "").upper()
    if ("/import/" in path or path.endswith("/import")) and \
            method in ("POST", "PUT", "PATCH"):
        blocked = "拦：Issue Import 端点绕过简报门，默认不放行；确需带 GH_GATE_BYPASS_REASON 记审计。"
        return None if _bypass("import", blocked) else blocked
    if path == "/graphql" and method == "POST":
        blocked = ("拦：GraphQL 写请求绕过全部硬门（派活/合并/关单），"
                   "默认不放行；确需使用带 GH_GATE_BYPASS_REASON 记审计。")
        return None if _bypass("graphql", blocked) else blocked
    blocked = check_dispatch_brief(method, path, payload, fetch)
    if blocked:
        return None if _bypass("dispatch-brief", blocked) else blocked
    m = re.match(r"^/repos/([^/]+/[^/]+)/pulls/(\d+)/merge$", path)
    if method == "PUT" and m:
        repo, num = m.group(1), m.group(2)
        code, pr = fetch(f"/repos/{repo}/pulls/{num}")
        if code != 200 or not isinstance(pr, dict):
            return f"拦：合并前读不到 PR 实物（HTTP {code}），fail-closed"
        files = _fetch_all(fetch, f"/repos/{repo}/pulls/{num}/files")
        if files is None:
            return "拦：PR 文件取数失败或超过 10000 个取不全，fail-closed"
        comments = _fetch_all(fetch, f"/repos/{repo}/issues/{num}/comments")
        reviews = _fetch_all(fetch, f"/repos/{repo}/pulls/{num}/reviews")
        if comments is None or reviews is None:
            return "拦：PR 评论/审查取数失败或超过 10000 条取不全，fail-closed"
        evidence = [{"author": (c.get("user") or {}).get("login"),
                     "body": c.get("body"),
                     "created_at": c.get("created_at") or
                     c.get("submitted_at") or ""}
                    for c in comments if isinstance(c, dict)]
        evidence += [{"author": (r.get("user") or {}).get("login"),
                      "body": r.get("body"),
                      "created_at": r.get("submitted_at") or
                      r.get("created_at") or ""}
                     for r in reviews if isinstance(r, dict)]
        allow, reason = merge_decision(
            {"author": (pr.get("user") or {}).get("login"),
             "head_sha": (pr.get("head") or {}).get("sha"), "repo": repo,
             "number": int(num)},
            [f.get("filename", "") for f in files if isinstance(f, dict)],
            evidence, tier_of(repo, cfg), fetch)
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
            if repo.lower() not in _known_repos(cfg):
                blocked = (f"拦：关单目标仓 {repo} 不在配置内"
                           "（private_repos/blackboard_repo/known_repos/注册表），"
                           "先登记配置再关单，不静默放行")
                return None if _bypass(f"close {repo}#{num}", blocked) \
                    else blocked
            if repo.lower() == _blackboard_repo(cfg).lower():
                comments = _fetch_all(
                    fetch, f"/repos/{repo}/issues/{num}/comments")
                if comments is None:
                    return "拦：关单前读不到黑板单评论（取数失败），fail-closed"
                allow, reason = close_decision(
                    repo, [{"author": (c.get("user") or {}).get("login"),
                            "body": c.get("body")} for c in comments
                           if isinstance(c, dict)])
                if allow:
                    return None
                return None if _bypass(f"close {repo}#{num}", reason) \
                    else reason
    return None


USAGE = """用法：
  gate.py --help            显示本用法
  gate.py check             stdin 读 JSON {"method","path","payload"} 判定一次写请求
                            payload 可为对象或 JSON 字符串；放行 exit 0，拦截 exit 1
  无参/未知参数打印本用法 exit 2（不静默 exit 0）"""


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(USAGE)
        print(__doc__)
        return 0
    if args == ["check"]:
        try:
            req = json.load(sys.stdin)
            method, path = req["method"], req["path"]
            payload = req.get("payload")
            if isinstance(payload, (dict, list)):
                payload = json.dumps(payload, ensure_ascii=False)
        except Exception as e:
            print(f"gh-gate: stdin 不是合法判定请求 JSON（{e}）", file=sys.stderr)
            print(USAGE, file=sys.stderr)
            return 2

        def fetch(_path):
            return 0, None  # CLI 无取数通道：需实物的门 fail-closed 拦截

        try:
            blocked = gate_write(method, path, payload, fetch)
        except SystemExit as e:
            print(f"gh-gate: {e}", file=sys.stderr)
            return 2
        except Exception as e:
            # 配置类型错误等一律 fail-closed 明确报错 exit 2，
            # 不抛 traceback 让包装器误判/泄露栈
            print(f"gh-gate: 判定失败 fail-closed（{type(e).__name__}: {e}）",
                  file=sys.stderr)
            return 2
        if blocked:
            print(blocked)
            return 1
        print("gh-gate: 放行")
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
