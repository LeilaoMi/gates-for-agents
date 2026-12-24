"""prod-gate 对抗测试：无快照拦截，新鲜快照放行（库 + check CLI），
payload 被篡改（哈希对不上）与过期快照重新拦截。临时 config/状态。"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class T(unittest.TestCase):
    def test_snapshot_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, "home")
            config = os.path.join(d, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                json.dump({"prod_snapshot_max_age_seconds": 3600}, f)
            os.environ["GATES_HOME"] = home
            os.environ["GATES_CONFIG"] = config
            spec = importlib.util.spec_from_file_location(
                "prod_gate", os.path.join(HERE, "gate.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            env = dict(os.environ, GATES_HOME=home, GATES_CONFIG=config)

            def cli(name):
                return subprocess.run(
                    [sys.executable, os.path.join(HERE, "gate.py"),
                     "check", name],
                    capture_output=True, text=True, env=env)

            # 无快照拦截（库抛 SystemExit，CLI 退出 1）
            with self.assertRaises(SystemExit):
                m.assert_fresh_snapshot("example-service")
            self.assertEqual(cli("example-service").returncode, 1)
            # 新鲜快照放行
            m.save_snapshot("example-service", {"a": 1}, source="GET example")
            self.assertGreaterEqual(
                m.assert_fresh_snapshot("example-service"), 0)
            r = cli("example-service")
            self.assertEqual(r.returncode, 0)
            self.assertIn("新鲜", r.stdout)
            # 篡改 payload 不改哈希：重算对不上，拦截
            path = m._path("example-service")
            with open(path, encoding="utf-8") as f:
                snap = json.load(f)
            snap["payload"] = {"a": 999}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(snap, f)
            with self.assertRaises(SystemExit):
                m.assert_fresh_snapshot("example-service")
            self.assertEqual(cli("example-service").returncode, 1)
            # 过期快照拦截（哈希仍对，只改时间）
            m.save_snapshot("stale-service", {"b": 2}, source="GET example")
            path = m._path("stale-service")
            with open(path, encoding="utf-8") as f:
                snap = json.load(f)
            snap["fetched_at"] = time.time() - 7200
            with open(path, "w", encoding="utf-8") as f:
                json.dump(snap, f)
            with self.assertRaises(SystemExit):
                m.assert_fresh_snapshot("stale-service")


if __name__ == "__main__":
    unittest.main()
