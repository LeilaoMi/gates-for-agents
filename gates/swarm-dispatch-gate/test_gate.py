"""swarm-dispatch-gate 对抗测试：合规简报+自贴成员放行，
贴回路径与注册表自贴能力对不上/未知成员/简报缺字段拦截。
注册表与配置用临时合成值，简报检查器用仓内 tools/。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIELDS = ["标签", "任务 ID", "分级", "路由卡-契约变化", "路由卡-独立切片",
          "路由卡-共享状态冲突", "路由卡-爆炸半径", "名单", "基线 head",
          "目标", "范围与不做", "完成标准", "深度必查", "状态表", "首轮锁定",
          "证据格式", "阅读游标", "价值验证日期", "脱敏确认"]


def brief(route):
    lines = [f"- {f}：示例值" for f in FIELDS]
    lines.append(f"- 结论贴回路径：{route}，先贴原话、调度者判断在后")
    lines += ["", "## 严重度定义", "- 阻塞：示例", "", "## 固定检查",
              "- 假绿：示例"]
    return "\n".join(lines) + "\n"


class T(unittest.TestCase):
    def run_gate(self, d, brief_text, members):
        registry = os.path.join(d, "registry.json")
        with open(registry, "w", encoding="utf-8") as f:
            json.dump({"members": [
                {"name": "agent-a", "self_post": True},
                {"name": "agent-c", "self_post": False}],
                "backup_compute": [{"name": "backup-cli-1"}]}, f)
        checker = os.path.join(ROOT, "tools", "swarm-brief-check.py")
        config = os.path.join(d, "config.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump({"brief_check_file": checker,
                       "registry_file": registry}, f)
        brief_file = os.path.join(d, "brief.md")
        with open(brief_file, "w", encoding="utf-8") as f:
            f.write(brief_text)
        env = dict(os.environ, GATES_CONFIG=config,
                   GATES_REGISTRY=registry, SWARM_BRIEF_CHECK=checker)
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "gate.py"), brief_file,
             "--members", members],
            capture_output=True, text=True, env=env)

    def test_dispatch_cases(self):
        with tempfile.TemporaryDirectory() as d:
            # 能自贴成员 + 自贴原话：放行
            r = self.run_gate(d, brief("自贴原话"), "agent-a")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("PASS", r.stdout)
            # 能自贴却走代贴：拦截
            r = self.run_gate(d, brief("代贴原话"), "agent-a")
            self.assertEqual(r.returncode, 1)
            self.assertIn("能自贴", r.stdout)
            # 不能自贴却写自贴：拦截；写代贴放行
            r = self.run_gate(d, brief("自贴原话"), "agent-c")
            self.assertEqual(r.returncode, 1)
            self.assertIn("不能自贴", r.stdout)
            r = self.run_gate(d, brief("代贴原话"), "backup-cli-1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # 未知成员拦截
            r = self.run_gate(d, brief("自贴原话"), "agent-unknown")
            self.assertEqual(r.returncode, 1)
            self.assertIn("不在注册表", r.stdout)
            # 简报缺字段拦截
            r = self.run_gate(d, "只有一句话\n", "agent-a")
            self.assertEqual(r.returncode, 1)
            self.assertIn("派活门拦下", r.stdout)


class DefaultConfigPath(unittest.TestCase):
    def test_example_config_paths_resolve(self):
        # 不注入 SWARM_BRIEF_CHECK/GATES_REGISTRY，走 config.example.json 默认路径
        root = os.path.dirname(os.path.dirname(HERE))
        env = {k: v for k, v in os.environ.items()
               if k not in ("SWARM_BRIEF_CHECK", "GATES_REGISTRY")}
        env["GATES_CONFIG"] = os.path.join(root, "config.example.json")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("标签：x\n"); brief = f.name
        r = subprocess.run([sys.executable, os.path.join(HERE, "gate.py"),
                            brief, "--members", "alice"],
                           capture_output=True, text=True, env=env, cwd="/tmp")
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("检查器不存在", r.stderr)
        self.assertNotIn("注册表读不了", r.stderr)


if __name__ == "__main__":
    unittest.main()
