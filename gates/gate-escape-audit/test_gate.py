"""gate-escape-audit 对抗测试：假 GH_WRAPPER 喂合成数据——
代码 PR 无独立 PASS 计逃逸拦截，纯文档豁免放行，取数失败非零退出
不报无逃逸；五类列表全分页（第二页对象必须被查到），合法 JSON
非列表、单项非 dict 登记取数失败，覆盖计数分解对账。
配置/注册表/状态全用临时合成值。

另：run-tests.py 只 glob gates/*/test_gate.py，tools/test_hook_guard.py
不在发现范围内，故本文件子进程串跑它，使 hook-guard 回归测试能被
run-tests.py 发现执行（不改 run-tests.py、不另建门目录）。"""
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

WRAPPER = '''
import datetime, json, os, re, sys
from urllib.parse import urlparse, parse_qs
mode = os.environ.get("FAKE_GH_MODE", "escape")
if mode == "fetch-fail":
    sys.exit(3)
if mode == "sleep":
    import time; time.sleep(30)
parsed = urlparse(sys.argv[2])
path = parsed.path
page = int(parse_qs(parsed.query).get("page", ["1"])[0])
now = datetime.datetime.now(datetime.timezone.utc).isoformat()

def pr(num):
    return {"number": num, "merged_at": now,
            "user": {"login": "example-agent"},
            "head": {"sha": "a" * 40}}

def out(obj):
    print(json.dumps(obj))
    sys.exit(0)

if re.search(r"/pulls$", path):
    if mode == "pulls-nonlist":
        out({"message": "not a list"})
    if mode == "pulls-nondict":
        out(["not-a-dict"])
    if mode == "cross-page-pulls":
        out([pr(1000 + i) for i in range(100)] if page == 1 else [pr(999)])
    if mode == "cross-page-issues":
        out([])
    out([pr(7)])
elif re.search(r"/pulls/\\d+/files$", path):
    num = int(re.search(r"/pulls/(\\d+)/files$", path).group(1))
    if mode == "files-nonlist":
        out({"message": "not a list"})
    if mode == "files-nondict":
        out([123])
    if mode == "files-page2":
        out([{"filename": f"doc{i}.md"} for i in range(100)]
            if page == 1 else [{"filename": "code.py"}])
    name = "README.md" if mode in ("docs-only", "files-truncated",
                                   "files-count-mismatch") or num >= 1000 \
        else "code.py"
    out([{"filename": name}])
elif re.search(r"/pulls/\\d+$", path):
    num = int(re.search(r"/pulls/(\\d+)$", path).group(1))
    if mode == "pr-detail-fail":
        sys.exit(3)
    if mode == "files-truncated":
        out({"number": num, "changed_files": 3001})
    if mode == "files-count-mismatch":
        out({"number": num, "changed_files": 5})
    if mode == "files-page2":
        out({"number": num, "changed_files": 101})
    if mode == "cross-page-pulls":
        out({"number": num, "changed_files": 1})
    out({"number": num, "changed_files": 1})
elif re.search(r"/pulls/\\d+/reviews$", path):
    if mode == "reviews-page2-bad":
        out([{"user": {"login": "x"}, "body": ""} for _ in range(100)]
            if page == 1 else ["not-a-dict"])
    out([])
elif re.search(r"/issues/\\d+/comments$", path):
    if mode == "comments-nonlist":
        out({"message": "not a list"})
    if mode == "comments-nondict":
        out([None])
    if mode == "comments-page2-bad" and "example-public" in path:
        out([{"user": {"login": "x"}, "body": ""} for _ in range(100)]
            if page == 1 else ["not-a-dict"])
    out([])
elif re.search(r"/issues$", path):
    if mode == "issues-nonlist":
        out({"message": "not a list"})
    if mode == "issues-nondict":
        out([["not-a-dict"]])
    if mode == "cross-page-issues":
        if page == 1:
            out([{"number": 2000 + i, "closed_at": now,
                  "pull_request": {"url": "x"}} for i in range(100)])
        out([{"number": 555, "closed_at": now}])
    out([])
else:
    out([])
'''


def _load_gate():
    spec = importlib.util.spec_from_file_location(
        "gate_escape_audit", os.path.join(HERE, "gate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestPaginationUnit(unittest.TestCase):
    """注入假 fetch 直接测 gh_list 分页口径（不经 wrapper）。"""

    def setUp(self):
        self.gate = _load_gate()
        self.gate.FETCH_FAILURES.clear()

    def test_second_page_fetched(self):
        calls = []

        def fetch(path):
            calls.append(path)
            page = int(path.rsplit("&page=", 1)[1])
            if page == 1:
                return [{"n": i} for i in range(100)]
            if page == 2:
                return [{"n": 100}, {"n": 101}]
            return []

        items = self.gate.gh_list("/repos/o/r/pulls?state=closed",
                                  "o/r pulls", fetch=fetch)
        self.assertEqual(len(items), 102)
        self.assertEqual(items[-1], {"n": 101})  # 第二页对象在全集里
        self.assertTrue(all("per_page=100" in c for c in calls))
        self.assertEqual(self.gate.FETCH_FAILURES, [])

    def test_exact_multiple_then_empty_page(self):
        pages = {1: [{"n": i} for i in range(100)],
                 2: [{"n": i} for i in range(100)], 3: []}
        items = self.gate.gh_list(
            "/x", "x", fetch=lambda p: pages[int(p.rsplit("=", 1)[1])])
        self.assertEqual(len(items), 200)
        self.assertEqual(self.gate.FETCH_FAILURES, [])

    def test_non_list_is_fetch_failure(self):
        items = self.gate.gh_list("/x", "x comments",
                                  fetch=lambda p: {"message": "oops"})
        self.assertIsNone(items)
        self.assertEqual(len(self.gate.FETCH_FAILURES), 1)
        self.assertIn("不是列表", self.gate.FETCH_FAILURES[0])

    def test_none_without_reason_still_registered(self):
        items = self.gate.gh_list("/x", "x", fetch=lambda p: None)
        self.assertIsNone(items)
        self.assertEqual(len(self.gate.FETCH_FAILURES), 1)

    def test_page_cap_is_fetch_failure(self):
        calls = []

        def fetch(path):
            calls.append(path)
            return [{"n": i} for i in range(100)]  # 永远满页

        items = self.gate.gh_list("/x", "x", fetch=fetch)
        self.assertIsNone(items)  # 部分数据不冒充全集
        self.assertEqual(len(calls), self.gate.MAX_PAGES)
        self.assertIn("上限", self.gate.FETCH_FAILURES[-1])


class T(unittest.TestCase):
    def run_audit(self, d, mode, extra_env=None, argv=()):
        wrapper = os.path.join(d, "fake-gh.py")
        with open(wrapper, "w", encoding="utf-8") as f:
            f.write(WRAPPER)
        registry = os.path.join(d, "registry.json")
        with open(registry, "w", encoding="utf-8") as f:
            json.dump({"projects": [
                {"repo": "exampleowner/example-public", "tier": "T1"}]}, f)
        config = os.path.join(d, "config.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump({
                "own_interface_domains": ["example-own.workers.dev"],
                "private_repos": ["exampleowner/example-private"],
                "blackboard_repo": "exampleowner/example-swarm",
                "own_authors": ["example-agent"],
                "members": ["MemberA"],
                "known_repos": ["exampleowner/example-public"],
                "registry_file": registry,
            }, f)
        env = dict(os.environ, GATES_CONFIG=config,
                   GATES_HOME=os.path.join(d, "home"),
                   GATES_REGISTRY=registry, GH_WRAPPER=wrapper,
                   FAKE_GH_MODE=mode)
        env.pop("GH_GATE_BYPASS_REASON", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "gate.py"), *argv],
            capture_output=True, text=True, env=env, timeout=60)

    def test_escape_docs_and_fetch_failure(self):
        with tempfile.TemporaryDirectory() as d:
            # T1 代码 PR 已合并、无独立 PASS 证据：逃逸 1，退出 1
            r = self.run_audit(d, "escape")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("逃逸 1 个", r.stdout)
            self.assertIn("ESCAPE exampleowner/example-public#7", r.stdout)
            self.assertIn("覆盖计数：应查 1 = 已查 1 + 失败 0 + 未覆盖 0",
                          r.stdout)
            # 纯文档 PR 豁免、无关单逃逸：放行
            r = self.run_audit(d, "docs-only")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("逃逸 0 个", r.stdout)
            self.assertIn("纯文档豁免 1", r.stdout)
            self.assertIn("覆盖计数：应查 1 = 已查 1 + 失败 0 + 未覆盖 0",
                          r.stdout)
            # 取数失败：退出 2 并明说取数失败处数，不许以 exit 0 报无逃逸；
            # 列表级失败时应查只是下限，须打印警告
            r = self.run_audit(d, "fetch-fail")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("取数失败 2 处", r.stdout)
            self.assertIn("FETCH-FAIL", r.stderr)
            self.assertIn("列表级取数失败 2 处", r.stdout)
            self.assertIn("真实未覆盖未知", r.stdout)

    def test_cross_page_objects_checked(self):
        with tempfile.TemporaryDirectory() as d:
            # pulls 第二页的 PR999 必须被查（第一页 100 个纯文档豁免）
            r = self.run_audit(d, "cross-page-pulls")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("ESCAPE exampleowner/example-public#999", r.stdout)
            self.assertIn("纯文档豁免 100", r.stdout)
            self.assertIn("覆盖计数：应查 101 = 已查 101 + 失败 0 + 未覆盖 0",
                          r.stdout)
            # files 第二页出现 code.py：不许按第一页纯文档豁免
            r = self.run_audit(d, "files-page2")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("纯文档豁免 0", r.stdout)
            self.assertIn("ESCAPE exampleowner/example-public#7", r.stdout)
            # issues 第二页的黑板关单 555 必须被查
            r = self.run_audit(d, "cross-page-issues")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("ESCAPE exampleowner/example-swarm#555", r.stdout)
            self.assertIn("覆盖计数：应查 1 = 已查 1 + 失败 0 + 未覆盖 0",
                          r.stdout)
            # comments/reviews 第二页的坏项必须被读到并登记失败
            for mode, label in (("comments-page2-bad", "comments"),
                                ("reviews-page2-bad", "reviews")):
                r = self.run_audit(d, mode)
                self.assertEqual(r.returncode, 2, mode + r.stdout + r.stderr)
                self.assertIn(f"{label} 第101项不是 dict", r.stderr)
                self.assertIn("覆盖计数：应查 1 = 已查 0 + 失败 1 + 未覆盖 0",
                              r.stdout)

    def test_non_list_and_non_dict_fail(self):
        with tempfile.TemporaryDirectory() as d:
            # 合法 JSON 非列表：五类入口逐个登记取数失败、exit 非零
            for mode in ("pulls-nonlist", "issues-nonlist", "files-nonlist",
                         "comments-nonlist"):
                r = self.run_audit(d, mode)
                self.assertEqual(r.returncode, 2, mode + r.stdout + r.stderr)
                self.assertIn("不是列表", r.stderr, mode)
                self.assertIn("FETCH-FAIL", r.stderr, mode)
            # 单项非 dict：登记失败计入覆盖「失败」，不静默跳过
            for mode in ("pulls-nondict", "issues-nondict",
                         "files-nondict", "comments-nondict"):
                r = self.run_audit(d, mode)
                self.assertEqual(r.returncode, 2, mode + r.stdout + r.stderr)
                self.assertIn("不是 dict", r.stderr, mode)
                self.assertIn("失败 1", r.stdout, mode)



class TestFilesCompleteness(T):
    """文件清单完整性：changed_files 总数对账，截断不豁免不计已查。"""

    def test_truncated_and_mismatch_fail(self):
        with tempfile.TemporaryDirectory() as d:
            # changed_files=3001 超接口上限、清单只有文档前缀：
            # 不许纯文档豁免，登记取数失败 exit 2
            r = self.run_audit(d, "files-truncated")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("changed_files=3001", r.stderr)
            self.assertIn("不做纯文档豁免", r.stderr)
            self.assertIn("纯文档豁免 0", r.stdout)
            self.assertIn("覆盖计数：应查 1 = 已查 0 + 失败 1 + 未覆盖 0",
                          r.stdout)
            # 清单条数与总数不一致：同样失败
            r = self.run_audit(d, "files-count-mismatch")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("不一致", r.stderr)
            # PR 详情取不到：完整性无法证明，失败不豁免
            r = self.run_audit(d, "pr-detail-fail")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("覆盖计数：应查 1 = 已查 0 + 失败 1 + 未覆盖 0",
                          r.stdout)



class TestHandoverChain(T):
    """串联验收：限权助理提交 → 独立读回核作者与原文 → 关单 → 夜审。

    四条路径分别断言状态推进条件、关单结果与审计退出码：
    自贴（绑定 login）、只可写不可读回（回执无直链先待核验、
    调度者读回后才关）、授权代贴、取数不全（夜审 exit 2）。"""

    def _gh_gate(self, d):
        config = os.path.join(d, "config.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump({
                "own_interface_domains": ["example-own.workers.dev"],
                "private_repos": ["exampleowner/example-swarm"],
                "blackboard_repo": "exampleowner/example-swarm",
                "own_authors": ["example-agent"],
                "authorized_posters": ["dispatcher-bot"],
                "members": ["MemberA"],
                "member_logins": {"MemberA": "member-a-login"},
                "known_repos": ["exampleowner/example-public"],
            }, f)
        os.environ["GATES_CONFIG"] = config
        os.environ["GATES_HOME"] = os.path.join(d, "home")
        spec = importlib.util.spec_from_file_location(
            "gh_gate_chain", os.path.join(ROOT, "gates", "gh-gate", "gate.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    @staticmethod
    def _body(head_line):
        inner = "裁决：PASS\n独立审查结论原文。"
        digest = hashlib.sha256(inner.encode()).hexdigest()
        return ("%s\n<!-- original-begin sha256=%s -->\n%s\n"
                "<!-- original-end -->" % (head_line, digest, inner))

    def _close(self, m, comments):
        return m.gate_write(
            "PATCH", "/repos/exampleowner/example-swarm/issues/9",
            json.dumps({"state": "closed"}),
            lambda p: (200, comments))

    def test_chain(self):
        with tempfile.TemporaryDirectory() as d:
            m = self._gh_gate(d)
            self_body = self._body("[MemberA] 独立审查")
            # 1 自贴：绑定 login 发布原话，独立读回核过后关单放行
            self.assertIsNone(self._close(m, [
                {"user": {"login": "member-a-login"}, "body": self_body}]))
            # 2 只可写不可读回：只有回执、无评论直链、黑板尚无可读回
            #   原话时状态停「已提交待读回」，关单门拦（无原话证据）；
            #   调度者读回确认发布账号与原文后，同一单关单放行
            blocked = self._close(m, [
                {"user": {"login": "member-a-login"},
                 "body": "已提交，链接取不到。"}])
            self.assertIsNotNone(blocked)
            self.assertIsNone(self._close(m, [
                {"user": {"login": "member-a-login"}, "body": self_body}]))
            # 3 授权代贴：代贴头 + 获准代贴者放行；陌生账号代贴拦
            relay_body = self._body("代贴原话｜成员：MemberA")
            self.assertIsNone(self._close(m, [
                {"user": {"login": "dispatcher-bot"}, "body": relay_body}]))
            self.assertIsNotNone(self._close(m, [
                {"user": {"login": "stranger"}, "body": relay_body}]))
            # 4 取数不全：夜审文件清单截断 exit 2，不报无逃逸
            r = self.run_audit(d, "files-truncated")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("未覆盖 0", r.stdout)
            self.assertIn("失败 1", r.stdout)


class TestHookGuardDiscovered(unittest.TestCase):
    """串跑 tools/test_hook_guard.py（发现规则见文件头注释）。"""

    def test_hook_guard_suite(self):
        r = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "test_hook_guard.py")],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stderr)

    def test_gh_wrapper_suite(self):
        r = subprocess.run(
            [sys.executable, os.path.join(ROOT, "tools", "test_gh_wrapper.py")],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stderr)


class TestFullReviewFixes(T):
    """全量审查回修：时间戳、绕过日志退出码、--days、超时/FIFO/输出上限。"""

    def test_evidence_keeps_timestamps(self):
        gate = _load_gate()
        gate.FETCH_FAILURES.clear()
        comments = [{"user": {"login": "a"}, "body": "FAIL",
                     "created_at": "2026-12-24T02:00:00Z"}]
        reviews = [{"user": {"login": "b"}, "body": "PASS",
                    "submitted_at": "2026-12-24T01:00:00Z"}]
        evidence = gate._evidence(comments, "c") + \
            gate._evidence(reviews, "r")
        self.assertEqual([e["created_at"] for e in evidence],
                         ["2026-12-24T02:00:00Z", "2026-12-24T01:00:00Z"])
        # merge_decision 按 created_at 排序：旧 PASS 在前、新 FAIL
        # 在后定最新裁决，不被数组顺序（评论在前审查在后）覆盖
        ordered = sorted(evidence, key=lambda e: e["created_at"])
        self.assertEqual([e["body"] for e in ordered], ["PASS", "FAIL"])
        # 时间戳形态不对登记取数失败，不拿残缺顺序判定
        bad = gate._evidence(
            [{"user": {"login": "a"}, "body": "x", "created_at": 5}], "c")
        self.assertIsNone(bad)
        self.assertTrue(gate.FETCH_FAILURES)

    def test_bypass_log_counts_as_escape(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, "home")
            os.makedirs(home)
            with open(os.path.join(home, "bypass.log"), "w",
                      encoding="utf-8") as f:
                f.write('{"action": "merge", "reason": "x"}\n')
            # 纯文档豁免本无逃逸，但绕过日志 1 条须计逃逸 exit 1
            r = self.run_audit(d, "docs-only")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("绕过日志 1 条", r.stdout)
            self.assertIn("逃逸 1 个", r.stdout)
            self.assertIn("bypass.log", r.stdout)

    def test_days_range_validated(self):
        with tempfile.TemporaryDirectory() as d:
            for argv in (("--days", "-5"), ("--days", "0"),
                         ("--days", "99999"), ("--days", "abc")):
                r = self.run_audit(d, "docs-only", argv=argv)
                self.assertEqual(r.returncode, 2, argv)
                self.assertNotIn("逃逸 0", r.stdout, argv)

    def test_wrapper_timeout_is_fetch_failure(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_audit(d, "sleep",
                               extra_env={"GH_WRAPPER_TIMEOUT": "0.2"})
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("超时", r.stderr)

    def test_fifo_registry_rejected_not_hung(self):
        with tempfile.TemporaryDirectory() as d:
            fifo = os.path.join(d, "registry-fifo")
            os.mkfifo(fifo)
            r = self.run_audit(d, "docs-only",
                               extra_env={"GATES_REGISTRY": fifo})
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("注册表读不了", r.stderr)

    def test_output_cap_is_fetch_failure(self):
        gate = _load_gate()
        gate.FETCH_FAILURES.clear()
        gate.GH_MAX_OUTPUT = 16
        with tempfile.TemporaryDirectory() as d:
            wrapper = os.path.join(d, "big.py")
            with open(wrapper, "w", encoding="utf-8") as f:
                f.write("import json; print(json.dumps(['x' * 1000]))\n")
            old = os.environ.get("GH_WRAPPER")
            os.environ["GH_WRAPPER"] = wrapper
            try:
                self.assertIsNone(gate.gh("/repos/o/r/pulls"))
            finally:
                if old is None:
                    os.environ.pop("GH_WRAPPER", None)
                else:
                    os.environ["GH_WRAPPER"] = old
            self.assertTrue(any("超上限" in x
                                for x in gate.FETCH_FAILURES))


if __name__ == "__main__":
    unittest.main()
