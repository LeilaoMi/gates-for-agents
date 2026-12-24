"""copy-state-gate 对抗测试：完整标记放行，过期/缺字段/现行超龄拦截。
日期相对注入的 today 计算，不写死会过期的日期。"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = date(2030, 1, 15)


def load():
    spec = importlib.util.spec_from_file_location(
        "copy_state_gate", os.path.join(HERE, "gate.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def marker(days_ago=0, status="现行", source="example-readme"):
    d = (TODAY - timedelta(days=days_ago)).isoformat()
    return f"人数 3 〔副本 来源：{source} 日期：{d} 状态：{status}〕"


class T(unittest.TestCase):
    def test_check_text(self):
        m = load()
        violations, markers = m.check_text(marker(), "t.md", today=TODAY)
        self.assertEqual(violations, [])
        self.assertEqual(markers, 1)
        violations, markers = m.check_text("普通一行，没有副本。", "t.md",
                                           today=TODAY)
        self.assertEqual((violations, markers), ([], 0))
        # 状态不在白名单
        violations, _ = m.check_text(marker(status="过期"), "t.md", today=TODAY)
        self.assertTrue(any("白名单" in v for v in violations))
        # 缺状态字段
        d = TODAY.isoformat()
        violations, _ = m.check_text(f"x 〔副本 来源：a 日期：{d}〕", "t.md",
                                     today=TODAY)
        self.assertTrue(any("缺「状态」" in v for v in violations))
        # 现行超 90 天拦截，暂定超龄不拦年龄
        violations, _ = m.check_text(marker(days_ago=91), "t.md", today=TODAY)
        self.assertTrue(any("90" in v for v in violations))
        violations, _ = m.check_text(marker(days_ago=91, status="暂定"),
                                     "t.md", today=TODAY)
        self.assertEqual(violations, [])
        # 配置阈值：max_age_days 收紧后 10 天前的现行副本也违规
        violations, _ = m.check_text(marker(days_ago=10), "t.md",
                                     today=TODAY, max_age_days=7)
        self.assertTrue(any("> 7 天" in v for v in violations))
        violations, _ = m.check_text(marker(days_ago=10), "t.md",
                                     today=TODAY, max_age_days=30)
        self.assertEqual(violations, [])
        # 未闭合标记拦截
        violations, _ = m.check_text(marker()[:-1], "t.md", today=TODAY)
        self.assertTrue(any("未在同一行闭合" in v for v in violations))

    def test_fence_length_and_bad_input(self):
        m = load()
        # 长围栏内短围栏不闭合：其间过期标记仍是示例豁免
        text = ("````\n```\nx 〔副本 来源：a 日期：2020-01-01 状态：过期〕\n"
                "````\n")
        violations, markers = m.check_text(text, "t.md", today=TODAY)
        self.assertEqual((violations, markers), ([], 0))
        # 闭合围栏带信息串不算闭合，其后标记照查
        text = ("```\nx 〔副本 来源：a 日期：2020-01-01 状态：过期〕\n"
                "```python\n")
        violations, _ = m.check_text(text, "t.md", today=TODAY)
        self.assertTrue(violations)
        with tempfile.TemporaryDirectory() as d:
            cfg = os.path.join(d, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"timezone": "Asia/Shanghai"}, f)
            env = dict(os.environ, GATES_CONFIG=cfg)
            gate = os.path.join(HERE, "gate.py")
            # 非 UTF-8 干净退出 2，不抛 traceback 按违规处理
            bad = os.path.join(d, "bad.bin")
            with open(bad, "wb") as f:
                f.write(b"\xff\xfe")
            r = subprocess.run([sys.executable, gate, bad],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            # 坏 timezone 配置 --self-test 也干净退出 2
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"timezone": "No/Such_Zone"}, f)
            r = subprocess.run([sys.executable, gate, "--self-test"],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            # 日期口径与门一致：配置时区 Asia/Shanghai 的今天，
            # 不用系统时区 date.today()（跨时区凌晨会差一天）
            cfg = os.path.join(d, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"timezone": "Asia/Shanghai"}, f)
            env = dict(os.environ, GATES_CONFIG=cfg)
            today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
            good = os.path.join(d, "good.md")
            bad = os.path.join(d, "bad.md")
            with open(good, "w", encoding="utf-8") as f:
                f.write(f"x 〔副本 来源：a 日期：{today} 状态：现行〕\n")
            with open(bad, "w", encoding="utf-8") as f:
                f.write(f"x 〔副本 来源：a 日期：{today} 状态：过期〕\n")
            gate = os.path.join(HERE, "gate.py")
            r = subprocess.run([sys.executable, gate, good],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0)
            self.assertIn("violations=0", r.stdout)
            r = subprocess.run([sys.executable, gate, bad],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 1)
            self.assertIn("violations=1", r.stdout)


if __name__ == "__main__":
    unittest.main()
