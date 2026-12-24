"""gh-wrapper 对抗测试：写被 gh-gate 拦时请求不发出、放行才发送、
读通道 fetch 契约、写无令牌不发送、path 校验。

发现方式：gates/gate-escape-audit/test_gate.py 子进程跑本文件
（与 test_hook_guard.py 同例），也可单独跑：
python3 tools/test_gh_wrapper.py
"""
import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(HERE, "gh-wrapper.example.py")

_spec = importlib.util.spec_from_file_location("gh_wrapper", SCRIPT)
wrapper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wrapper)


class FakeResp:
    def __init__(self, status, obj):
        self.status = status
        self._body = json.dumps(obj).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    """记录每个请求；按 (method, path) 返回预置响应，默认 200 {}。"""

    def __init__(self, responses=None):
        self.calls = []
        self.responses = responses or {}

    def __call__(self, req, timeout=None):
        body = req.data.decode() if req.data else None
        self.calls.append((req.method, req.full_url, body,
                           req.headers.get("Authorization")))
        status, obj = self.responses.get(
            (req.method, req.full_url.split("api.github.com", 1)[1]),
            (200, {}))
        return FakeResp(status, obj)


class T(unittest.TestCase):
    def setUp(self):
        # gh-gate 读配置：指向仓内示例配置，与 run-tests 口径一致
        self._old = os.environ.get("GATES_CONFIG")
        os.environ["GATES_CONFIG"] = os.path.join(ROOT, "config.example.json")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("GATES_CONFIG", None)
        else:
            os.environ["GATES_CONFIG"] = self._old

    def test_blocked_write_not_sent(self):
        # 裸引用门：body 含裸 #编号必拦，且一个请求都不许发出
        opener = FakeOpener()
        with self.assertRaises(wrapper.GateBlocked):
            wrapper.send("POST", "/repos/exampleowner/example-public-repo/issues",
                         {"title": "x", "body": "see #42"},
                         token="t", opener=opener)
        self.assertEqual(opener.calls, [])

    def test_graphql_write_blocked_not_sent(self):
        opener = FakeOpener()
        with self.assertRaises(wrapper.GateBlocked):
            wrapper.send("POST", "/graphql", {"query": "mutation { x }"},
                         token="t", opener=opener)
        self.assertEqual(opener.calls, [])

    def test_allowed_write_sent_once_with_token(self):
        opener = FakeOpener({("POST", "/repos/exampleowner/example-public-repo/issues"):
                             (201, {"number": 7})})
        code, obj = wrapper.send(
            "POST", "/repos/exampleowner/example-public-repo/issues",
            {"title": "hello", "body": "plain text"},
            token="secret-token", opener=opener)
        self.assertEqual((code, obj), (201, {"number": 7}))
        self.assertEqual(len(opener.calls), 1)
        method, url, body, auth = opener.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(json.loads(body)["title"], "hello")
        self.assertEqual(auth, "Bearer secret-token")

    def test_fetch_read_channel(self):
        opener = FakeOpener({("GET", "/repos/o/r/pulls/1"): (200, {"state": "open"})})
        code, obj = wrapper.fetch("/repos/o/r/pulls/1", token="t", opener=opener)
        self.assertEqual((code, obj["state"]), (200, "open"))
        self.assertEqual(opener.calls[0][0], "GET")

    def test_fetch_http_error_returns_code_not_raise(self):
        opener = FakeOpener({("GET", "/repos/o/r"): (404, {"message": "nf"})})
        code, obj = wrapper.fetch("/repos/o/r", opener=opener)
        self.assertEqual(code, 404)

    def test_send_rejects_get_and_bad_path(self):
        opener = FakeOpener()
        with self.assertRaises(ValueError):
            wrapper.send("GET", "/repos/o/r", token="t", opener=opener)
        with self.assertRaises(ValueError):
            wrapper.send("POST", "https://evil.example/x", {}, token="t",
                         opener=opener)
        with self.assertRaises(ValueError):
            wrapper.fetch("/repos/../user", opener=opener)
        self.assertEqual(opener.calls, [])

    def test_cli_write_without_token_not_sent(self):
        env = dict(os.environ)
        env.pop("GH_TOKEN", None)
        env.pop("GITHUB_TOKEN", None)
        r = subprocess.run(
            [sys.executable, SCRIPT, "POST",
             "/repos/exampleowner/example-public-repo/issues", '{"title":"x"}'],
            capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 1)
        self.assertIn("GH_TOKEN", r.stderr)

    def test_cli_help_and_usage(self):
        r = subprocess.run([sys.executable, SCRIPT, "--help"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("send", r.stdout)
        r = subprocess.run([sys.executable, SCRIPT],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
