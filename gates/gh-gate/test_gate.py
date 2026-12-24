"""gh-gate 对抗测试（变异存活点）：裸 #123 引用拦截、全称
owner/repo#123 放行；公开面域名/token 拦截、私有仓域名豁免；
check CLI 与 gate_write 同口径。配置用临时合成值。"""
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


def write_config(d):
    registry = os.path.join(d, "registry.json")
    with open(registry, "w", encoding="utf-8") as f:
        json.dump({"projects": [], "members": []}, f)
    config = os.path.join(d, "config.json")
    with open(config, "w", encoding="utf-8") as f:
        json.dump({
            "own_interface_domains": ["example-own.workers.dev"],
            "private_repos": ["exampleowner/example-private"],
            "blackboard_repo": "exampleowner/example-swarm",
            "own_authors": ["example-agent"],
            "members": ["MemberA", "MemberB"],
            "known_repos": ["exampleowner/example-public"],
            "registry_file": registry,
            "brief_check_file": os.path.join(
                ROOT, "tools", "swarm-brief-check.py"),
        }, f)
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


if __name__ == "__main__":
    unittest.main()
