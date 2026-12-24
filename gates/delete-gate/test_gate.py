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


if __name__ == "__main__":
    unittest.main()
