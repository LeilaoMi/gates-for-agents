"""wait-all-gate 对抗测试：没齐 report 拦截并列缺谁，齐了放行；
未知成员/重复 init/短豁免理由拦截。状态用临时 GATES_HOME。"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    spec = importlib.util.spec_from_file_location(
        "wait_all_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(unittest.TestCase):
    def test_missing(self):
        m = load()
        s = {"roster": ["MemberA", "MemberB"],
             "received": {"MemberA": True}, "waivers": {}}
        self.assertEqual(m.missing(s), ["MemberB"])
        s["waivers"] = {"MemberB": "超时豁免理由"}
        self.assertEqual(m.missing(s), [])

    def test_cli_lifecycle(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=d)
            gate = os.path.join(HERE, "gate.py")

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env)

            self.assertEqual(
                cli("init", "task1", "MemberA,MemberB,MemberC").returncode, 0)
            # 重复 init 不许收缩名册
            self.assertEqual(
                cli("init", "task1", "MemberA").returncode, 1)
            self.assertEqual(cli("add", "task1", "MemberA").returncode, 0)
            # 没齐拦截并列缺谁
            r = cli("report", "task1")
            self.assertEqual(r.returncode, 1)
            self.assertIn("MemberB", r.stdout)
            # 未知成员拦截
            self.assertEqual(cli("add", "task1", "MemberZ").returncode, 1)
            # 豁免理由太短拦截；3 人名册豁免 1 人未达半数，放行
            self.assertEqual(cli("waive", "task1", "MemberB", "短").returncode, 1)
            self.assertEqual(
                cli("waive", "task1", "MemberB", "超时未回，豁免留痕").returncode,
                0)
            self.assertEqual(cli("add", "task1", "MemberC").returncode, 0)
            r = cli("report", "task1")
            self.assertEqual(r.returncode, 0)
            self.assertIn("缺 []", r.stdout)
            # 路径遍历任务名全子命令拦截，不写到状态目录外
            for args in (("init", "../evil", "MemberA"),
                         ("add", "../evil", "MemberA"),
                         ("report", "../evil"),
                         ("report", "a/b")):
                self.assertEqual(cli(*args).returncode, 1, args)
            self.assertFalse(os.path.exists(os.path.join(d, "evil.json")))
            # 未登记任务干净退出 1，不抛 traceback
            r = cli("report", "no-such-task")
            self.assertEqual(r.returncode, 1)
            self.assertNotIn("Traceback", r.stderr)
            # 未知子命令 / 参数缺失退出 2
            self.assertEqual(cli("bogus", "task1").returncode, 2)
            self.assertEqual(cli("add", "task1").returncode, 2)
            self.assertEqual(cli("waive", "task1", "MemberA").returncode, 2)

    def test_waiver_half_cap_and_empty_roster(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=d)
            gate = os.path.join(HERE, "gate.py")

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env,
                                      timeout=10)

            # 4 人名册：豁免第 1 人放行，第 2 人达半数拦截
            self.assertEqual(cli("init", "t4", "A,B,C,D").returncode, 0)
            self.assertEqual(cli("waive", "t4", "A", "超时未回理由").returncode, 0)
            r = cli("waive", "t4", "B", "超时未回理由")
            self.assertEqual(r.returncode, 1)
            self.assertIn("半数", r.stdout)
            # 2 人名册豁免 1 人即达半数，拦截（旧测试曾固化放行）
            self.assertEqual(cli("init", "t2", "A,B").returncode, 0)
            self.assertEqual(
                cli("waive", "t2", "A", "超时未回理由").returncode, 1)
            # 1 人名册不许豁免唯一成员后 report 通过
            self.assertEqual(cli("init", "solo", "A").returncode, 0)
            self.assertEqual(
                cli("waive", "solo", "A", "超时未回理由").returncode, 1)
            self.assertEqual(cli("report", "solo").returncode, 1)
            # 5 人名册可豁免 2 人，第 3 人达半数拦截
            self.assertEqual(cli("init", "t5", "A,B,C,D,E").returncode, 0)
            self.assertEqual(cli("waive", "t5", "A", "超时未回理由").returncode, 0)
            self.assertEqual(cli("waive", "t5", "B", "超时未回理由").returncode, 0)
            self.assertEqual(
                cli("waive", "t5", "C", "超时未回理由").returncode, 1)
            # 空名册/重复名 init 拦截，不登记 0 人跳过等齐
            for roster in ("", ",,,", "A,A"):
                r = cli("init", "tempty", roster)
                self.assertEqual(r.returncode, 1, roster)
            self.assertEqual(cli("report", "tempty").returncode, 1)

    def test_corrupt_state_clean_exit(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, GATES_HOME=d)
            gate = os.path.join(HERE, "gate.py")
            state_dir = os.path.join(d, "wait-all")
            os.makedirs(state_dir)

            def cli(*args):
                return subprocess.run([sys.executable, gate, *args],
                                      capture_output=True, text=True, env=env,
                                      timeout=10)

            bad_states = [
                "[]",  # 合法 JSON 非对象
                json.dumps({"roster": "A,B", "received": {},
                            "waivers": {}}),  # roster 字符串类型混淆
                json.dumps({"roster": [], "received": {}, "waivers": {}}),
                json.dumps({"roster": ["A", "A"], "received": {},
                            "waivers": {}}),
                json.dumps({"roster": ["A", "B"], "received": [],
                            "waivers": {}}),
                json.dumps({"roster": ["A", "B"],
                            "received": {"Z": True}, "waivers": {}}),
                # 手工改状态达半数豁免，report 不许通过
                json.dumps({"roster": ["A", "B"], "received": {"B": True},
                            "waivers": {"A": "超时未回理由"}}),
                json.dumps({"roster": ["A"], "received": {},
                            "waivers": {"A": "超时未回理由"}}),
                "{not json",
            ]
            for i, text in enumerate(bad_states):
                task = f"bad{i}"
                with open(os.path.join(state_dir, task + ".json"),
                          "w", encoding="utf-8") as f:
                    f.write(text)
                for args in (("report", task), ("add", task, "A")):
                    r = cli(*args)
                    self.assertEqual(r.returncode, 1, (text, args))
                    self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
