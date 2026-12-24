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



    def test_nonfinite_future_and_fifo(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, "home")
            config = os.path.join(d, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                json.dump({"prod_snapshot_max_age_seconds": 3600}, f)
            os.environ["GATES_HOME"] = home
            os.environ["GATES_CONFIG"] = config
            spec = importlib.util.spec_from_file_location(
                "prod_gate2", os.path.join(HERE, "gate.py"))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            env = dict(os.environ, GATES_HOME=home, GATES_CONFIG=config)

            def cli(name):
                return subprocess.run(
                    [sys.executable, os.path.join(HERE, "gate.py"),
                     "check", name],
                    capture_output=True, text=True, env=env, timeout=10)

            m.save_snapshot("svc", {"a": 1}, source="GET example")
            path = m._path("svc")
            with open(path, encoding="utf-8") as f:
                good = json.load(f)
            # 配置 NaN/Infinity/布尔不得使阈值失效
            for raw in ('{"prod_snapshot_max_age_seconds": NaN}',
                        '{"prod_snapshot_max_age_seconds": Infinity}',
                        '{"prod_snapshot_max_age_seconds": true}'):
                with open(config, "w", encoding="utf-8") as f:
                    f.write(raw)
                self.assertEqual(cli("svc").returncode, 1, raw)
            with open(config, "w", encoding="utf-8") as f:
                json.dump({"prod_snapshot_max_age_seconds": 3600}, f)
            # 传参 NaN/Infinity 同样拦截
            for bad in (float("nan"), float("inf"), True):
                with self.assertRaises(SystemExit):
                    m.assert_fresh_snapshot("svc", max_age=bad)
            # 未来时间一律拦截（SPEC 无容差），时间戳非有限/非数值拦截
            for fetched in (time.time() + 30, float("nan"),
                            float("inf"), True, "now"):
                snap = dict(good, fetched_at=fetched)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(snap, f)
                self.assertEqual(cli("svc").returncode, 1, repr(fetched))
            # FIFO 快照不得挂死，受控拦截
            os.remove(path)
            os.mkfifo(path)
            r = cli("svc")
            self.assertEqual(r.returncode, 1)
            self.assertIn("不是普通文件", r.stderr)

if __name__ == "__main__":
    unittest.main()
