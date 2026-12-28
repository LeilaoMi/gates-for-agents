"""check-readme-counts 对抗测试：合成小仓，计数对平放行，
任一处漂移/声明缺失/名单漏重/空目录拦截。"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKER = os.path.join(HERE, "check-readme-counts.py")

README = """# demo

> English summary: demo is a set of 3 mechanical guard gates.

注意：3 道门里 2 道读配置、1 道不读：

- **必填配置 1 道**（说明）：alpha。
- **可选配置 1 道**（说明）：beta（`key`）。
- **不读配置 1 道**：gamma（只用参数）。

### 通用核心（2 道）

| 门 | 说明 |
|---|---|
| [alpha-gate](gates/alpha-gate/SPEC.md) | a |
| [beta-gate](gates/beta-gate/SPEC.md) | b |

### 多 agent 协作（1 道）

| 门 | 说明 |
|---|---|
| [gamma-gate](gates/gamma-gate/SPEC.md) | g |
"""


def make_root(d, readme=README, gates=("alpha-gate", "beta-gate", "gamma-gate")):
    for g in gates:
        os.makedirs(os.path.join(d, "gates", g), exist_ok=True)
        for need in ("SPEC.md", "gate.py", "test_gate.py"):
            open(os.path.join(d, "gates", g, need), "w").write("x\n")
    if readme is not None:
        with open(os.path.join(d, "README.md"), "w", encoding="utf-8") as f:
            f.write(readme)
    return d


def run(root):
    return subprocess.run([sys.executable, CHECKER, root], cwd=root if os.path.isdir(root) else None,
                          capture_output=True, text=True, timeout=10)


class T(unittest.TestCase):
    def test_aligned_passes(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("PASS", r.stdout)

    def test_each_drift_blocked(self):
        drifts = [
            README.replace("set of 3", "set of 2"),
            README.replace("3 道门里 2 道读配置", "3 道门里 1 道读配置"),
            README.replace("必填配置 1 道", "必填配置 2 道"),
            README.replace("通用核心（2 道）", "通用核心（3 道）"),
            README.replace("多 agent 协作（1 道）", "多 agent 协作（2 道）"),
            README.replace("alpha。", "alpha、beta。"),  # 名单重复+计数不符
            README.replace("gamma（只用参数）", "delta（只用参数）"),  # 名单外名字
            README.replace("[gamma-gate](gates/gamma-gate/SPEC.md)",
                           "[gamma-gate](gates/gamma-gate/README.md)"),
        ]
        for text in drifts:
            with tempfile.TemporaryDirectory() as d:
                r = run(make_root(d, readme=text))
                self.assertEqual(r.returncode, 1, text[:60] + r.stdout)
                self.assertNotIn("PASS", r.stdout)

    def test_missing_declaration_and_empty_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, readme="# demo\n没有计数声明\n"))
            self.assertEqual(r.returncode, 1, r.stdout)
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, readme=None))
            self.assertEqual(r.returncode, 2, r.stdout)
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, gates=()))
            self.assertEqual(r.returncode, 1, r.stdout)
        r = run("/nonexistent-root-xyz")
        self.assertEqual(r.returncode, 2)


    def test_conflicting_and_codeblock_and_empty_gate(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, readme=README + "\nset of 99 mechanical guard gates\n"))
            self.assertEqual(r.returncode, 1, r.stdout)
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, readme="```\nset of 99 mechanical guard gates\n```\n" + README))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with tempfile.TemporaryDirectory() as d:
            root = make_root(d)
            os.makedirs(os.path.join(root, "gates", "phantom-gate"))
            r = run(root)
            self.assertEqual(r.returncode, 1, r.stdout)


    def test_conflict_list_layer_and_phantom_synced(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, readme=README + "\n- **必填配置 19 道**：cron-lateness。\n"))
            self.assertEqual(r.returncode, 1, r.stdout)
        with tempfile.TemporaryDirectory() as d:
            r = run(make_root(d, readme=README + "\n### 通用核心（21 道）\n\n| x |\n"))
            self.assertEqual(r.returncode, 1, r.stdout)
        with tempfile.TemporaryDirectory() as d:
            root = make_root(d, gates=("alpha-gate", "beta-gate", "gamma-gate", "phantom-gate"))
            os.remove(os.path.join(root, "gates", "phantom-gate", "gate.py"))
            r = run(root)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("缺 gate.py", r.stdout)


if __name__ == "__main__":
    unittest.main()
