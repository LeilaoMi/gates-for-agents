"""gh-gate 对抗测试（变异存活点）：裸 #123 引用拦截、全称
owner/repo#123 放行；公开面域名/token 拦截、私有仓域名豁免；
check CLI 与 gate_write 同口径。另覆盖合并门（作者自审命名域、
原话哈希、黑板链接、head 绑定）、黑板关单门、派活简报门与
绕过审计（临时 GATES_HOME，不污染真实目录）。配置用临时合成值。"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PUBLIC = "/repos/exampleowner/example-public/issues"
PRIVATE = "/repos/exampleowner/example-private/issues"


def write_config(d, member_logins="__omit__", projects=None,
                 authorized_posters="__omit__", overrides=None):
    registry = os.path.join(d, "registry.json")
    with open(registry, "w", encoding="utf-8") as f:
        json.dump({"projects": projects or [], "members": []}, f)
    cfg = {
        "own_interface_domains": ["example-own.workers.dev"],
        "private_repos": ["exampleowner/example-private"],
        "blackboard_repo": "exampleowner/example-swarm",
        "own_authors": ["example-agent"],
        "members": ["MemberA", "MemberB"],
        "known_repos": ["exampleowner/example-public"],
        "registry_file": registry,
        "brief_check_file": os.path.join(
            ROOT, "tools", "swarm-brief-check.py"),
    }
    if member_logins != "__omit__":
        cfg["member_logins"] = member_logins
    if authorized_posters != "__omit__":
        cfg["authorized_posters"] = authorized_posters
    if overrides:
        cfg.update(overrides)
    config = os.path.join(d, "config.json")
    with open(config, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    return config


def load(env):
    for k, v in env.items():
        os.environ[k] = v
    for k in ("GH_ALLOW_BARE_REF", "GH_GATE_BYPASS_REASON"):
        os.environ.pop(k, None)
    spec = importlib.util.spec_from_file_location(
        "gh_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def payload(body):
    return json.dumps({"title": "t", "body": body})


class T(unittest.TestCase):
    def test_gate_write(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"GATES_CONFIG": write_config(d),
                   "GATES_HOME": os.path.join(d, "home")}
            m = load(env)
            fetch = lambda p: (404, None)
            # 裸引用拦截，全称放行，干净放行
            blocked = m.gate_write("POST", PUBLIC, payload("see #123"), fetch)
            self.assertIsNotNone(blocked)
            self.assertIn("裸引用", blocked)
            self.assertIn("#123", blocked)
            self.assertIsNone(m.gate_write(
                "POST", PUBLIC,
                payload("see exampleowner/example-public#123"), fetch))
            self.assertIsNone(m.gate_write(
                "POST", PUBLIC, payload("clean body"), fetch))
            # 公开仓自家域名拦截；私有仓域名豁免但 token 照拦
            self.assertIsNotNone(m.gate_write(
                "POST", PUBLIC, payload("a.example-own.workers.dev"), fetch))
            self.assertIsNone(m.gate_write(
                "POST", PRIVATE, payload("a.example-own.workers.dev"), fetch))
            self.assertIsNotNone(m.gate_write(
                "POST", PRIVATE, payload("ghp_" + "A" * 30), fetch))

    def test_check_cli(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_CONFIG=write_config(d),
                       GATES_HOME=os.path.join(d, "home"))
            env.pop("GH_ALLOW_BARE_REF", None)
            env.pop("GH_GATE_BYPASS_REASON", None)

            def cli(body):
                req = json.dumps({"method": "POST", "path": PUBLIC,
                                  "payload": {"title": "t", "body": body}})
                return subprocess.run(
                    [sys.executable, os.path.join(HERE, "gate.py"), "check"],
                    input=req, capture_output=True, text=True, env=env)

            r = cli("see #123")
            self.assertEqual(r.returncode, 1)
            self.assertIn("裸引用", r.stdout)
            r = cli("see exampleowner/example-public#123")
            self.assertEqual(r.returncode, 0)
            self.assertIn("放行", r.stdout)
            # 缺配置 fail-closed：退出 2 不放行
            env["GATES_CONFIG"] = os.path.join(d, "no-such-config.json")
            req = json.dumps({"method": "POST", "path": PUBLIC,
                              "payload": {"title": "t", "body": "clean"}})
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "gate.py"), "check"],
                input=req, capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2)


HEAD = "0123456789abcdef0123456789abcdef01234567"
BLACKBOARD = "exampleowner/example-swarm"
MERGE_PATH = "/repos/exampleowner/example-public/pulls/7/merge"
T1_PROJECTS = [{"repo": "exampleowner/example-public", "tier": "T1"}]


def original_block(inner):
    digest = hashlib.sha256(inner.encode()).hexdigest()
    return ("<!-- original-begin sha256=%s -->\n%s\n<!-- original-end -->"
            % (digest, inner))


def evidence_body(reviewer="MemberA", verdict="PASS", head=HEAD,
                  inner=None, link=True, relay=False):
    """完整合并证据：成员头 + head + 黑板评论链接 + 原话块（哈希真算）。"""
    if inner is None:
        inner = ("裁决：%s\n绑定 head %s\n审查 exampleowner/example-public#7\n"
                 "独立审查结论原文。" % (verdict, head))
    head_line = ("代贴原话｜成员：%s" % reviewer if relay
                 else "[%s] 独立审查" % reviewer)
    lines = [head_line, "head: " + head]
    if link:
        lines.append("黑板原话：https://github.com/%s/issues/1"
                     "#issuecomment-42" % BLACKBOARD)
    lines.append(original_block(inner))
    return "\n".join(lines)


def merge_fetch(pr_author="example-agent", files=("gate.py",),
                comments=None, blackboard_body=None,
                blackboard_author="example-agent", pr_code=200):
    """合并门 fetch mock：PR 实物/文件/评论/审查/黑板评论全路由。"""
    if comments is None:
        comments = [{"user": {"login": "example-agent"},
                     "body": evidence_body(),
                     "created_at": "2026-12-24T00:00:00Z"}]
    if blackboard_body is None:
        blackboard_body = evidence_body()

    def fetch(path):
        if path == "/repos/exampleowner/example-public/pulls/7":
            if pr_code != 200:
                return pr_code, None
            return 200, {"user": {"login": pr_author},
                         "head": {"sha": HEAD}}
        if "/pulls/7/files" in path:
            return 200, [{"filename": f} for f in files]
        if "/issues/7/comments" in path:
            return 200, comments
        if "/pulls/7/reviews" in path:
            return 200, []
        if path == "/repos/%s/issues/comments/42" % BLACKBOARD:
            return 200, {"user": {"login": blackboard_author},
                         "body": blackboard_body}
        return 404, None

    return fetch


def load_in(d, **config_kw):
    return load({"GATES_CONFIG": write_config(d, **config_kw),
                 "GATES_HOME": os.path.join(d, "home")})


def try_merge(m, fetch):
    return m.gate_write("PUT", MERGE_PATH,
                        json.dumps({"merge_method": "squash"}), fetch)


class MergeGate(unittest.TestCase):
    def test_bound_login_equals_author_blocks(self):
        # 绑定 login == PR 作者 login（大小写不同也算同账号）→ 自审拦
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": "EXAMPLE-AGENT"})
            blocked = try_merge(m, merge_fetch(pr_author="example-agent"))
            self.assertIsNotNone(blocked)
            self.assertIn("无独立 PASS", blocked)

    def test_bound_login_differs_allows(self):
        # 绑定 login 与作者不同 → 完整证据放行（代贴头同样成立）
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": "member-a-login"})
            self.assertIsNone(try_merge(m, merge_fetch()))
            relay = [{"user": {"login": "example-agent"},
                      "body": evidence_body(relay=True),
                      "created_at": "2026-12-24T00:00:00Z"}]
            self.assertIsNone(try_merge(m, merge_fetch(
                comments=relay,
                blackboard_body=evidence_body(relay=True))))

    def test_unbound_same_name_blocks(self):
        # 无绑定：reviewer 名与 pr_author 同名（大小写不敏感）仍拦
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS)
            blocked = try_merge(m, merge_fetch(pr_author="membera"))
            self.assertIsNotNone(blocked)
            self.assertIn("无独立 PASS", blocked)
            # 无绑定且不同名放行——已知边界：同账号多成员自贴挡不住，
            # SPEC 明示建议 member_logins 必填，此断言锁定该口径不静默漂移
            self.assertIsNone(try_merge(
                m, merge_fetch(pr_author="example-agent")))

    def test_broken_binding_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": ""})
            self.assertIsNotNone(try_merge(m, merge_fetch()))
            m = load_in(d, projects=T1_PROJECTS, member_logins="oops")
            self.assertIsNotNone(try_merge(m, merge_fetch()))

    def test_evidence_defects_block(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": "member-a-login"})
            # FAIL 裁决拦；其后新 PASS 覆盖才放行
            fail = [{"user": {"login": "example-agent"},
                     "body": evidence_body(verdict="FAIL"),
                     "created_at": "2026-12-24T00:00:00Z"}]
            blocked = try_merge(m, merge_fetch(
                comments=fail,
                blackboard_body=evidence_body(verdict="FAIL")))
            self.assertIsNotNone(blocked)
            self.assertIn("FAIL", blocked)
            both = fail + [{"user": {"login": "example-agent"},
                            "body": evidence_body(),
                            "created_at": "2026-12-24T01:00:00Z"}]
            self.assertIsNone(try_merge(m, merge_fetch(comments=both)))
            # 原话块被改（哈希对不上）拦
            tampered = evidence_body().replace("独立审查结论原文", "改过的结论")
            self.assertIsNotNone(try_merge(m, merge_fetch(
                comments=[{"user": {"login": "example-agent"},
                           "body": tampered,
                           "created_at": "2026-12-24T00:00:00Z"}],
                blackboard_body=tampered)))
            # 无黑板链接拦；黑板上是另一份原话（哈希不同）拦
            self.assertIsNotNone(try_merge(m, merge_fetch(
                comments=[{"user": {"login": "example-agent"},
                           "body": evidence_body(link=False),
                           "created_at": "2026-12-24T00:00:00Z"}])))
            self.assertIsNotNone(try_merge(m, merge_fetch(
                blackboard_body=evidence_body(
                    inner="裁决：PASS\n绑定 head %s\n另一份原文。" % HEAD))))
            # 黑板评论是陌生账号贴的拦
            self.assertIsNotNone(try_merge(m, merge_fetch(
                blackboard_author="stranger")))
            # 证据绑定旧 head 拦；陌生账号贴的证据拦
            old = "f" * 40
            self.assertIsNotNone(try_merge(m, merge_fetch(
                comments=[{"user": {"login": "example-agent"},
                           "body": evidence_body(head=old),
                           "created_at": "2026-12-24T00:00:00Z"}],
                blackboard_body=evidence_body(head=old))))
            self.assertIsNotNone(try_merge(m, merge_fetch(
                comments=[{"user": {"login": "stranger"},
                           "body": evidence_body(),
                           "created_at": "2026-12-24T00:00:00Z"}])))

    def test_merge_tiers_and_fetch_failure(self):
        with tempfile.TemporaryDirectory() as d:
            # 未注册仓先分类再合；取不到 PR 实物 fail-closed
            m = load_in(d)
            blocked = try_merge(m, merge_fetch())
            self.assertIsNotNone(blocked)
            self.assertIn("先分类", blocked)
            m = load_in(d, projects=T1_PROJECTS)
            blocked = try_merge(m, merge_fetch(pr_code=404))
            self.assertIsNotNone(blocked)
            self.assertIn("fail-closed", blocked)
            # T3 与纯文档放行（无审查证据也不拦）
            m = load_in(d, projects=[{"repo": "exampleowner/example-public",
                                      "tier": "T3"}])
            self.assertIsNone(try_merge(m, merge_fetch(comments=[])))
            m = load_in(d, projects=T1_PROJECTS)
            self.assertIsNone(try_merge(m, merge_fetch(
                files=("README.md",), comments=[])))

    def test_crossline_conflicting_binding_blocks(self):
        # 块内跨行他仓绑定（仓名一行、PR 号下一行）不被黑板头
        # 绑定解锁；单号/见…变体同拦
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": "member-a-login"})
            for tail in ("other/unrelated\nPR #99",
                         "other/unrelated\n单号 99",
                         "见 other/unrelated\nPR #99"):
                inner = "head %s\n裁决：PASS\n%s" % (HEAD, tail)
                self.assertTrue(m._conflicting_binding(
                    inner, "exampleowner/example-public", 7, BLACKBOARD),
                    tail)
                body = evidence_body(inner=inner)
                board = ("[MemberA]\nexampleowner/example-public#7\n"
                         + original_block(inner))
                comments = [{"user": {"login": "example-agent"},
                             "body": body,
                             "created_at": "2026-12-24T00:00:00Z"}]
                blocked = try_merge(m, merge_fetch(
                    comments=comments, blackboard_body=board))
                self.assertIsNotNone(blocked, tail)
            # 同仓跨行绑定放行
            inner = ("head %s\n裁决：PASS\nexampleowner/example-public\n"
                     "PR #7" % HEAD)
            body = evidence_body(inner=inner)
            comments = [{"user": {"login": "example-agent"}, "body": body,
                         "created_at": "2026-12-24T00:00:00Z"}]
            self.assertIsNone(try_merge(m, merge_fetch(
                comments=comments, blackboard_body=body)))
            # 只提他仓名不带号不误伤：黑板头绑定解锁
            inner = "head %s\n裁决：PASS\n参考 other/unrelated 的做法" % HEAD
            self.assertFalse(m._conflicting_binding(
                inner, "exampleowner/example-public", 7, BLACKBOARD))
            body = evidence_body(inner=inner)
            board = ("[MemberA]\nexampleowner/example-public#7\n"
                     + original_block(inner))
            comments = [{"user": {"login": "example-agent"}, "body": body,
                         "created_at": "2026-12-24T00:00:00Z"}]
            self.assertIsNone(try_merge(m, merge_fetch(
                comments=comments, blackboard_body=board)))


class CloseGate(unittest.TestCase):
    def close(self, m, repo, fetch):
        return m.gate_write("PATCH", "/repos/%s/issues/9" % repo,
                            json.dumps({"state": "closed"}), fetch)

    def test_blackboard_close_needs_original_block(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            good = lambda p: (200, [{"user": {"login": "example-agent"},
                                        "body": evidence_body()}])
            self.assertIsNone(self.close(m, BLACKBOARD, good))
            # 只有摘要、只有 sha256 字样不许关
            for body in ("结论摘要：已通过。",
                         "sha256=" + "a" * 64 + " 原话哈希在此"):
                blocked = self.close(
                    m, BLACKBOARD,
                    lambda p, b=body: (200, [{"user": {"login": "example-agent"},
                                              "body": b}]))
                self.assertIsNotNone(blocked, body)
                self.assertIn("原话", blocked)
            # 原话块被改过（哈希重算对不上）不许关
            tampered = evidence_body().replace("独立审查结论原文", "改过的")
            self.assertIsNotNone(self.close(
                m, BLACKBOARD,
                lambda p: (200, [{"user": {"login": "example-agent"},
                                  "body": tampered}])))
            # 取数失败 fail-closed
            blocked = self.close(m, BLACKBOARD, lambda p: (500, None))
            self.assertIsNotNone(blocked)
            self.assertIn("fail-closed", blocked)

    def test_close_unknown_repo_blocks_known_allows(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            fetch = lambda p: (404, None)
            blocked = self.close(m, "stranger/unknown-repo", fetch)
            self.assertIsNotNone(blocked)
            self.assertIn("不在配置内", blocked)
            self.assertIsNone(self.close(
                m, "exampleowner/example-public", fetch))



class ClosePublisher(unittest.TestCase):
    """关单门发布账号机械核：登记作者/获准代贴者才算原话证据。"""

    def close_with(self, m, author, body):
        comment = {"body": body}
        if author is not None:
            comment["user"] = {"login": author}
        return m.gate_write(
            "PATCH", "/repos/%s/issues/9" % BLACKBOARD,
            json.dumps({"state": "closed"}),
            lambda p: (200, [comment]))

    def test_stranger_and_missing_author_block(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, member_logins={"MemberA": "member-a-login"})
            # 陌生账号贴的真原话块也不算
            blocked = self.close_with(m, "stranger", evidence_body())
            self.assertIsNotNone(blocked)
            self.assertIn("发布账号", blocked)
            # 缺发布账号无法核对，fail-closed
            blocked = self.close_with(m, None, evidence_body())
            self.assertIsNotNone(blocked)
            self.assertIn("发布账号", blocked)

    def test_bound_self_post_and_authorized_relay_allow(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, member_logins={"MemberA": "member-a-login",
                                          "MemberB": "member-b-login"},
                        authorized_posters=["dispatcher-bot"])
            # 自贴头 + 绑定 login 发布：放行
            self.assertIsNone(self.close_with(
                m, "member-a-login", evidence_body()))
            # 自贴头 + 获准代贴者发布：放行
            self.assertIsNone(self.close_with(
                m, "dispatcher-bot", evidence_body()))
            # 代贴头 + 获准代贴者：放行；代贴头 + 成员本人账号：拦
            self.assertIsNone(self.close_with(
                m, "dispatcher-bot", evidence_body(relay=True)))
            self.assertIsNotNone(self.close_with(
                m, "member-a-login", evidence_body(relay=True)))
            # 自贴头冒名：MemberB 的账号贴 MemberA 的原话，拦
            blocked = self.close_with(m, "member-b-login", evidence_body())
            self.assertIsNotNone(blocked)
            self.assertIn("绑定 login", blocked)

    def test_unbound_member_self_post_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)  # 无 member_logins 绑定
            # 未绑定成员自贴、发布者非获准代贴者：作者身份无法核对，拦
            blocked = self.close_with(m, "member-a-login", evidence_body())
            self.assertIsNotNone(blocked)
            self.assertIn("未绑定", blocked)
            # own_authors（调度者账号）贴：放行
            self.assertIsNone(self.close_with(
                m, "example-agent", evidence_body()))
            # authorized_posters 形态损坏：fail-closed
            m = load_in(d, authorized_posters="dispatcher-bot")
            blocked = self.close_with(m, "example-agent", evidence_body())
            self.assertIsNotNone(blocked)
            self.assertIn("authorized_posters", blocked)


BRIEF_FIELDS = ["标签", "任务 ID", "分级", "路由卡-契约变化",
                "路由卡-独立切片", "路由卡-共享状态冲突", "路由卡-爆炸半径",
                "名单", "基线 head", "目标", "范围与不做", "完成标准",
                "深度必查", "状态表", "首轮锁定", "证据格式", "阅读游标",
                "价值验证日期", "脱敏确认"]


def valid_brief():
    lines = ["%s：%s" % (f, "main abc1234" if f == "基线 head" else "示例值")
             for f in BRIEF_FIELDS]
    lines.append("额度快照：membera 可用，重置 未知，核查 2026-01-01 00:00，来源 示例")
    lines.append("结论贴回路径：自贴原话，先贴原话、调度者判断在后")
    lines += ["严重度定义：阻塞/重要/建议", "固定检查：逐项核对"]
    return "\n".join(lines)


class DispatchGate(unittest.TestCase):
    def create(self, m, repo, body, labels, fetch=lambda p: (404, None)):
        return m.gate_write(
            "POST", "/repos/%s/issues" % repo,
            json.dumps({"title": "派活", "body": body, "labels": labels}),
            fetch)

    def test_dispatch_brief_checked(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            labels = ["swarm", "agent:membera"]
            self.assertIsNone(self.create(m, BLACKBOARD, valid_brief(),
                                          labels))
            blocked = self.create(m, BLACKBOARD, "随便写写", labels)
            self.assertIsNotNone(blocked)
            self.assertIn("派活简报不合格", blocked)
            # 目标仓不在配置内：简报再合格也拦
            blocked = self.create(m, "stranger/unknown-repo",
                                  valid_brief(), labels)
            self.assertIsNotNone(blocked)
            self.assertIn("不在配置内", blocked)
            # 非派活单不查简报
            self.assertIsNone(self.create(m, BLACKBOARD, "随便写写",
                                          ["bug"]))

    def test_dispatch_two_step_and_patch(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            labels = ["swarm", "agent:membera"]
            # 两步开单：补标签时回读现单 body 判定
            ok_fetch = lambda p: (200, {"body": valid_brief(),
                                        "labels": labels})
            self.assertIsNone(m.gate_write(
                "POST", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps({"labels": labels}), ok_fetch))
            bad_fetch = lambda p: (200, {"body": "不合格", "labels": labels})
            self.assertIsNotNone(m.gate_write(
                "POST", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps({"labels": labels}), bad_fetch))
            # 回读不到现单 fail-closed
            blocked = m.gate_write(
                "POST", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps({"labels": labels}), lambda p: (500, None))
            self.assertIsNotNone(blocked)
            self.assertIn("fail-closed", blocked)
            # PATCH 只改 body：现单已是派活单时新 body 照查
            self.assertIsNotNone(m.gate_write(
                "PATCH", "/repos/%s/issues/9" % BLACKBOARD,
                json.dumps({"body": "改坏了"}), ok_fetch))
            self.assertIsNone(m.gate_write(
                "PATCH", "/repos/%s/issues/9" % BLACKBOARD,
                json.dumps({"body": valid_brief()}), ok_fetch))


class OriginalHash(unittest.TestCase):
    def test_hash_recompute(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            inner = "裁决：PASS\n原文一行。"
            digest = hashlib.sha256(inner.encode()).hexdigest()
            self.assertEqual(m._original_block_hash(original_block(inner)),
                             digest)
            # 块内改一字、只写哈希字样、无块：都不算
            self.assertIsNone(m._original_block_hash(
                original_block(inner).replace("原文", "改文")))
            self.assertIsNone(m._original_block_hash(
                "sha256=" + digest))
            self.assertIsNone(m._original_block_hash("没有原话块"))
            self.assertIsNone(m._original_block_hash(""))
            # 哈希按 inner+换行 算的写法同样认（块尾多一空行）
            digest_nl = hashlib.sha256((inner + "\n").encode()).hexdigest()
            block_nl = ("<!-- original-begin sha256=%s -->\n%s\n\n"
                        "<!-- original-end -->" % (digest_nl, inner))
            self.assertEqual(m._original_block_hash(block_nl), digest_nl)


class BypassAudit(unittest.TestCase):
    def setUp(self):
        for k in ("GH_ALLOW_BARE_REF", "GH_GATE_BYPASS_REASON"):
            os.environ.pop(k, None)

    def tearDown(self):
        for k in ("GH_ALLOW_BARE_REF", "GH_GATE_BYPASS_REASON"):
            os.environ.pop(k, None)

    def test_bypass_requires_reason_and_writes_audit(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            # BYPASS_LOG 是模块级常量：显式指向临时目录，勿污染真实目录
            log = os.path.join(d, "home", "bypass.log")
            m.BYPASS_LOG = log
            fetch = lambda p: (404, None)
            # 无理由不绕（GraphQL 写端点默认拦）
            self.assertIsNotNone(m.gate_write("POST", "/graphql",
                                              "{}", fetch))
            self.assertFalse(os.path.exists(log))
            # 带理由放行且审计落盘（jsonl 含 action 与 reason）
            os.environ["GH_GATE_BYPASS_REASON"] = "对抗测试绕过"
            self.assertIsNone(m.gate_write("POST", "/graphql",
                                           "{}", fetch))
            with open(log, encoding="utf-8") as f:
                rows = [json.loads(line) for line in f if line.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["action"], "graphql")
            self.assertEqual(rows[0]["reason"], "对抗测试绕过")

    def test_bypass_audit_unwritable_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            blocker = os.path.join(d, "a-file")
            with open(blocker, "w", encoding="utf-8") as f:
                f.write("占位文件，挡住 makedirs")
            m.BYPASS_LOG = os.path.join(blocker, "bypass.log")
            fetch = lambda p: (404, None)
            os.environ["GH_GATE_BYPASS_REASON"] = "有理由但日志写不进去"
            self.assertIsNotNone(m.gate_write("POST", "/graphql",
                                              "{}", fetch))
            # GH_ALLOW_BARE_REF 例外同样要审计，写不进去不放行
            os.environ.pop("GH_GATE_BYPASS_REASON", None)
            os.environ["GH_ALLOW_BARE_REF"] = "1"
            blocked = m.gate_write("POST", PUBLIC, payload("see #123"),
                                   fetch)
            self.assertIsNotNone(blocked)
            self.assertIn("审计", blocked)

    def test_allow_bare_ref_audited(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            log = os.path.join(d, "home", "bypass.log")
            m.BYPASS_LOG = log
            os.environ["GH_ALLOW_BARE_REF"] = "1"
            self.assertIsNone(m.gate_write(
                "POST", PUBLIC, payload("代贴原话 see #123"),
                lambda p: (404, None)))
            with open(log, encoding="utf-8") as f:
                rows = [json.loads(line) for line in f if line.strip()]
            self.assertEqual(rows[0]["action"], "allow-bare-ref")


class ConfigTypeAndCloseAnchor(unittest.TestCase):
    """全量审查回修：配置数组字符串化静默放行、关单无结论锚点、
    labels 数组误报、合并证据作者大小写、配置类型 traceback。"""

    def close(self, m, author, inner):
        body = "[MemberA] 原话\n" + original_block(inner)
        return m.gate_write(
            "PATCH", "/repos/%s/issues/9" % BLACKBOARD,
            json.dumps({"state": "closed"}),
            lambda p: (200, [{"user": {"login": author}, "body": body}]))

    def test_string_config_fails_closed_not_charset(self):
        with tempfile.TemporaryDirectory() as d:
            # own_authors/members 写成字符串：不得拆成字符集让
            # 单字符账号 e / 成员头 M 冒充，须 SystemExit 明确报错
            m = load_in(d, overrides={"own_authors": "example-agent",
                                      "members": "MemberA"})
            with self.assertRaises(SystemExit):
                self.close(m, "e", "裁决：PASS\n结论原文。")
            # own_interface_domains 写成数字：SystemExit 而非 TypeError
            m = load_in(d, overrides={"own_interface_domains": 5})
            with self.assertRaises(SystemExit):
                m.gate_write("POST", PUBLIC, payload("clean body"),
                             lambda p: (404, None))
            # private_repos/known_repos/blackboard_repo 类型错同样拦
            for overrides in ({"private_repos": "exampleowner/x"},
                              {"known_repos": "exampleowner/x"},
                              {"blackboard_repo": 7},
                              {"members": ["MemberA", 3]},
                              {"own_authors": []}):
                m = load_in(d, overrides=overrides)
                with self.assertRaises(SystemExit, msg=str(overrides)):
                    m.gate_write("POST", PUBLIC, payload("clean body"),
                                 lambda p: (404, None))

    def test_close_needs_conclusion_anchor(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, member_logins={"MemberA": "member-a-login"})
            # 闲聊块、否定语境「还没做结论/结论待定」不能关单
            for inner in ("今天天气不错，还没做结论",
                          "随便聊聊，明天再看",
                          "结论待定，先放着",
                          "尚未裁决，等数据"):
                blocked = self.close(m, "member-a-login", inner)
                self.assertIsNotNone(blocked, inner)
                self.assertIn("结论锚点", blocked, inner)
            # 正常结论原话（含裁决/PASS/FAIL/结论字样）不误拦
            for inner in ("裁决：PASS\n独立审查结论原文。",
                          "裁决：FAIL，阻塞未修",
                          "结论：修好了，可以关单",
                          "PASS\n全部检查通过",
                          "最终结论是放行，证据齐全"):
                self.assertIsNone(
                    self.close(m, "member-a-login", inner), inner)

    def test_close_anchor_clause_negation_and_word_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, member_logins={"MemberA": "member-a-login"})
            # 子句级长否定、英文子串、非结论语境：都不能关单
            for inner in ("还没有做出过任何裁决，先这样",
                          "还没有做出过任何结论",
                          "未曾在任何时候给出过裁决",
                          "尚未形成最终结论",
                          "结论尚未给出",
                          "本次改动只涉及 PASSWORD 配置",
                          "FAILURE 模式说明",
                          "结论贴回路径: /x",
                          "结论贴回路径：自贴原话，先贴原话",
                          "结论摘要：已通过",
                          "等复审后再裁决"):
                blocked = self.close(m, "member-a-login", inner)
                self.assertIsNotNone(blocked, inner)
                self.assertIn("结论锚点", blocked, inner)
            # 正常结论原话不误拦（含否定别的宾语、CJK 紧贴 PASS）
            for inner in ("裁决：PASS\n独立审查结论原文。",
                          "裁决：FAIL，阻塞未修",
                          "结论：修好了，可以关单",
                          "PASS+NOTES 全部通过",
                          "无阻塞，裁决：PASS",
                          "没有阻塞的结论是放行",
                          "未发现问题，结论：PASS",
                          "结论：未发现阻塞",
                          "复审PASS，可以关"):
                self.assertIsNone(
                    self.close(m, "member-a-login", inner), inner)

    def test_close_anchor_separator_and_long_negation(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, member_logins={"MemberA": "member-a-login"})
            # 否定/非结论后缀跳过 ：:（( 前导符号与空白，与紧贴同口径
            for inner in ("结论：待定", "裁决：待定", "结论:待定",
                          "结论（待定）", "结论 (pending)",
                          "结论：pending", "裁决：pending",
                          "结论：贴回路径 /tmp/x",
                          "结论 贴回路径 /tmp/x",
                          "结论：路径 /tmp/x",
                          "结论（贴回路径）",
                          # 子句级长否定不设距离上限（原 24 字窗口外）
                          "我目前还没有任何足够可靠并且经过双方确认"
                          "可以用来对外正式表达最终结论的材料"):
                blocked = self.close(m, "member-a-login", inner)
                self.assertIsNotNone(blocked, inner)
                self.assertIn("结论锚点", blocked, inner)
            # 正常裁决不误拦：冒号/括号后是 PASS/FAIL/实质结论
            for inner in ("裁决：PASS", "结论：PASS", "结论（PASS）",
                          "裁决（FAIL）", "结论：未发现阻塞",
                          "没有发现任何阻塞问题并且证据已经全部"
                          "齐全结论：PASS"):
                self.assertIsNone(
                    self.close(m, "member-a-login", inner), inner)

    def test_close_anchor_pending_variants_and_flow_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, member_logins={"MemberA": "member-a-login"})
            # 第四轮残留：系词/副词、前导符号、待定同义词、流程前缀
            # 形态与紧贴形态同口径，都不能关单
            for inner in ("结论为待定", "结论尚待确认", "结论：暂定",
                          "结论：TBD", "结论：待给出", "结论：待完善",
                          "结论【待定】", "结论——待定", "结论=待定",
                          "结论：请贴回路径 /tmp/x",
                          "结论：待贴回路径",
                          "结论：请贴回原话",
                          # 长否定含「的」无例外，照拦
                          "还没有任何经过确认的结论",
                          "我还没有任何经过确认的结论"):
                blocked = self.close(m, "member-a-login", inner)
                self.assertIsNotNone(blocked, inner)
                self.assertIn("结论锚点", blocked, inner)
            # 正常结论不误拦（系词后是实质结论、否定别的宾语）
            for inner in ("裁决：PASS", "结论：已修复",
                          "结论为已修复", "结论是放行",
                          "没有阻塞的结论是放行"):
                self.assertIsNone(
                    self.close(m, "member-a-login", inner), inner)

    def test_labels_array_payload_not_misreported(self):
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d)
            labels = ["swarm", "agent:membera"]
            ok_fetch = lambda p: (200, {"body": valid_brief(),
                                        "labels": labels})
            # GitHub labels 端点标准数组请求体：合格简报放行
            self.assertIsNone(m.gate_write(
                "POST", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps(labels), ok_fetch))
            self.assertIsNone(m.gate_write(
                "PUT", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps(labels), ok_fetch))
            # 数组形态派活但现单简报不合格：照拦，不因数组绕过
            bad_fetch = lambda p: (200, {"body": "不合格", "labels": labels})
            blocked = m.gate_write(
                "POST", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps(labels), bad_fetch)
            self.assertIsNotNone(blocked)
            self.assertIn("派活简报不合格", blocked)
            # 非派活标签数组直接放行（不查简报、不误报 payload 形态）
            self.assertIsNone(m.gate_write(
                "POST", "/repos/%s/issues/9/labels" % BLACKBOARD,
                json.dumps(["bug"]), lambda p: (404, None)))

    def test_newer_fail_not_overridden_by_older_pass(self):
        # 旧 PASS（审查数组在后）不得覆盖新 FAIL（评论在前）：
        # merge_decision 必须按 created_at 定最新裁决
        with tempfile.TemporaryDirectory() as d:
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": "member-a-login"})
            fail_new = {"user": {"login": "example-agent"},
                        "body": evidence_body(verdict="FAIL"),
                        "created_at": "2026-12-24T02:00:00Z"}
            pass_old = {"user": {"login": "example-agent"},
                        "body": evidence_body(),
                        "created_at": "2026-12-24T01:00:00Z"}
            # 黑板上须同时有两份原话块，fetch 按评论 id 区分不了，
            # 用含两块的黑板正文满足哈希核对
            board = evidence_body(verdict="FAIL") + "\n" + evidence_body()
            blocked = try_merge(m, merge_fetch(
                comments=[fail_new, pass_old], blackboard_body=board))
            self.assertIsNotNone(blocked)
            self.assertIn("FAIL", blocked)

    def test_evidence_author_case_insensitive(self):
        with tempfile.TemporaryDirectory() as d:
            # config 写 ExampleOwner，GitHub login 返回小写：
            # 合并证据不得因大小写被丢弃（与关单门口径一致）
            m = load_in(d, projects=T1_PROJECTS,
                        member_logins={"MemberA": "member-a-login"},
                        overrides={"own_authors": ["ExampleOwner"]})
            comments = [{"user": {"login": "exampleowner"},
                         "body": evidence_body(),
                         "created_at": "2026-12-24T00:00:00Z"}]
            self.assertIsNone(try_merge(m, merge_fetch(
                comments=comments, blackboard_author="exampleowner")))


if __name__ == "__main__":
    unittest.main()
