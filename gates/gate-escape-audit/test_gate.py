"""gate-escape-audit 对抗测试：假 GH_WRAPPER 喂合成数据——
代码 PR 无独立 PASS 计逃逸拦截，纯文档豁免放行，取数失败非零退出
不报无逃逸。配置/注册表/状态全用临时合成值。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

WRAPPER = '''
import datetime, json, os, sys
mode = os.environ.get("FAKE_GH_MODE", "escape")
if mode == "fetch-fail":
    sys.exit(3)
path = sys.argv[2]
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
if "/pulls?" in path:
    print(json.dumps([{"number": 7, "merged_at": now,
                       "user": {"login": "example-agent"},
                       "head": {"sha": "a" * 40}}]))
elif path.endswith("/files?per_page=100"):
    name = "README.md" if mode == "docs-only" else "code.py"
    print(json.dumps([{"filename": name}]))
elif "/comments" in path or "/reviews" in path:
    print(json.dumps([]))
elif "/issues?" in path:
    print(json.dumps([]))
else:
    print(json.dumps([]))
'''


class T(unittest.TestCase):
    def run_audit(self, d, mode):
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
        return subprocess.run([sys.executable, os.path.join(HERE, "gate.py")],
                              capture_output=True, text=True, env=env)

    def test_escape_docs_and_fetch_failure(self):
        with tempfile.TemporaryDirectory() as d:
            # T1 代码 PR 已合并、无独立 PASS 证据：逃逸 1，退出 1
            r = self.run_audit(d, "escape")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("逃逸 1 个", r.stdout)
            self.assertIn("ESCAPE exampleowner/example-public#7", r.stdout)
            # 纯文档 PR 豁免、无关单逃逸：放行
            r = self.run_audit(d, "docs-only")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("逃逸 0 个", r.stdout)
            self.assertIn("纯文档豁免 1", r.stdout)
            # 取数失败：退出 2 并明说取数失败处数，不许以 exit 0 报无逃逸
            r = self.run_audit(d, "fetch-fail")
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("取数失败 2 处", r.stdout)
            self.assertIn("FETCH-FAIL", r.stderr)


if __name__ == "__main__":
    unittest.main()
