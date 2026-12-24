"""delete-gate 对抗测试：无备份拦截，备份后放行，源被改（哈希对不上）
与空备份重新拦截。状态目录用临时 GATES_HOME。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class T(unittest.TestCase):
    def test_backup_proof_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=os.path.join(d, "home"))
            gate = os.path.join(HERE, "gate.py")

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env)

            target = os.path.join(d, "victim.txt")
            with open(target, "w", encoding="utf-8") as f:
                f.write("important content\n")
            # 无证明拦截
            r = cli("check", target)
            self.assertEqual(r.returncode, 1)
            self.assertIn("无合格备份证明", r.stdout)
            # 备份后放行
            self.assertEqual(cli("backup", target).returncode, 0)
            r = cli("check", target)
            self.assertEqual(r.returncode, 0)
            self.assertIn("放行", r.stdout)
            # 源内容被改、备份哈希对不上，重新拦截（哈希绑定）
            with open(target, "w", encoding="utf-8") as f:
                f.write("tampered after backup\n")
            self.assertEqual(cli("check", target).returncode, 1)
            # 空文件备份不算证明
            empty = os.path.join(d, "empty.txt")
            open(empty, "w").close()
            self.assertEqual(cli("backup", empty).returncode, 1)
            self.assertEqual(cli("check", empty).returncode, 1)

    def test_nan_inf_dir_slash_fifo_and_usage(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, "home")
            cfg = os.path.join(d, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                f.write("{}")
            env = dict(os.environ, GATES_HOME=home, GATES_CONFIG=cfg)
            gate = os.path.join(HERE, "gate.py")

            def cli(*args, **kw):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True,
                                      env=kw.get("env", env), timeout=10)
            victim = os.path.join(d, "victim.txt")
            with open(victim, "w", encoding="utf-8") as f:
                f.write("x\n")
            self.assertEqual(cli("backup", victim).returncode, 0)
            # 备份做旧到 2020 年：默认配置拦，NaN/Infinity 配置
            # 不许静默关闭年龄校验放行（须干净报错 exit 2）
            backups = os.path.join(home, "delete-backups")
            for name in os.listdir(backups):
                if name.startswith("victim.txt."):
                    os.utime(os.path.join(backups, name), (0, 0))
            self.assertEqual(cli("check", victim).returncode, 1)
            for bad in ("NaN", "Infinity", "-Infinity"):
                with open(cfg, "w", encoding="utf-8") as f:
                    f.write('{"delete_backup_max_age_days": %s}' % bad)
                r = cli("check", victim)
                self.assertEqual(r.returncode, 2, bad)
                self.assertNotIn("Traceback", r.stderr)
            with open(cfg, "w", encoding="utf-8") as f:
                f.write("{}")
            # 目录尾斜杠与无斜杠同一证明名，双向都通
            tree = os.path.join(d, "tree")
            os.makedirs(tree)
            with open(os.path.join(tree, "f.txt"), "w",
                      encoding="utf-8") as f:
                f.write("hi\n")
            self.assertEqual(cli("backup", tree + "/").returncode, 0)
            self.assertEqual(cli("check", tree).returncode, 0)
            self.assertEqual(cli("check", tree + "/").returncode, 0)
            # 备份不存在路径是用法错误 exit 2
            self.assertEqual(
                cli("backup", os.path.join(d, "nope")).returncode, 2)
            # manifest 非 UTF-8 不崩溃（哈希证明仍成立则放行）
            with open(os.path.join(backups, "manifest.txt"), "wb") as f:
                f.write(b"\xff\xfe\n")
            r = cli("check", tree)
            self.assertEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)
            if hasattr(os, "mkfifo"):
                fifo = os.path.join(d, "fifo")
                os.mkfifo(fifo)
                # FIFO backup 干净 exit 2 不挂死不 traceback
                r = cli("backup", fifo)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn("Traceback", r.stderr)
                # FIFO check 即使有同名证明文件也不打开源、不挂死
                spec = importlib.util.spec_from_file_location(
                    "delete_gate_fifo", gate)
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                proof = os.path.join(backups, m._proof_name(fifo))
                with open(proof, "w", encoding="utf-8") as f:
                    f.write("planted\n")
                r = cli("check", fifo)
                self.assertEqual(r.returncode, 1)

    def test_old_source_backup_uses_backup_time(self):
        # 源 mtime 很旧（2020）也能 backup：证明年龄按备份生成
        # 时刻计，不继承源 mtime；文件与目录同口径
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=os.path.join(d, "home"))
            gate = os.path.join(HERE, "gate.py")

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env)
            old = 1577836800  # 2020-01-01 UTC
            victim = os.path.join(d, "victim.txt")
            with open(victim, "w", encoding="utf-8") as f:
                f.write("x\n")
            os.utime(victim, (old, old))
            self.assertEqual(cli("backup", victim).returncode, 0)
            self.assertEqual(cli("check", victim).returncode, 0)
            # 源 mtime 不被 backup 改动
            self.assertEqual(int(os.path.getmtime(victim)), old)
            tree = os.path.join(d, "tree")
            os.makedirs(tree)
            with open(os.path.join(tree, "f.txt"), "w",
                      encoding="utf-8") as f:
                f.write("hi\n")
            os.utime(os.path.join(tree, "f.txt"), (old, old))
            os.utime(tree, (old, old))
            self.assertEqual(cli("backup", tree).returncode, 0)
            self.assertEqual(cli("check", tree).returncode, 0)
            self.assertEqual(int(os.path.getmtime(tree)), old)

    def test_config_max_age(self):
        spec = importlib.util.spec_from_file_location(
            "delete_gate", os.path.join(HERE, "gate.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.max_age_seconds({}), 30 * 86400)
        self.assertEqual(
            m.max_age_seconds({"delete_backup_max_age_days": 7}),
            7 * 86400)
        with self.assertRaises(SystemExit):
            m.max_age_seconds({"delete_backup_max_age_days": -1})
        for bad in (float("nan"), float("inf"), float("-inf"), True, "30"):
            with self.assertRaises(SystemExit, msg=repr(bad)):
                m.max_age_seconds({"delete_backup_max_age_days": bad})


if __name__ == "__main__":
    unittest.main()
