"""rule-ledger-gate 对抗测试：空台账放行，无配对 add 拦截，
add+demote 配对（墓碑五字段齐）放行，demote 缺墓碑字段拦截。
日期用今天（基线之后），配置用临时 owner_word。"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date.today().isoformat()
DEMOTE = (f"- [demote] {TODAY} 旧规则乙 | 防什么：误报 | 最后拦住：上周 | "
          "降到：提示 | 恢复信号：再犯 | 观察场面：3\n")


class T(unittest.TestCase):
    def run_gate(self, d, text, extra_config=None):
        config = os.path.join(d, "config.json")
        cfg = {"owner_word": "owner"}
        cfg.update(extra_config or {})
        with open(config, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        ledger = os.path.join(d, "ledger.md")
        with open(ledger, "w", encoding="utf-8") as f:
            f.write(text)
        env = dict(os.environ, GATES_CONFIG=config)
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "gate.py"), ledger],
            capture_output=True, text=True, env=env)

    def test_ledger_cases(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_gate(d, "# ledger\n")
            self.assertEqual(r.returncode, 0)
            self.assertIn("violations=0", r.stdout)
            # 无配对降级、无豁免的 add 拦截（加一删一）
            r = self.run_gate(d, f"- [add] {TODAY} 新规则甲 | 说明\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("无配对降级", r.stdout)
            # 配对齐全放行
            r = self.run_gate(
                d, f"- [add] {TODAY} 新规则甲 | 配对降级：旧规则乙\n" + DEMOTE)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("add=1 demote=1 violations=0", r.stdout)
            # demote 缺墓碑字段拦截
            r = self.run_gate(
                d, f"- [add] {TODAY} 新规则甲 | 配对降级：旧规则乙\n"
                   f"- [demote] {TODAY} 旧规则乙 | 防什么：误报\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("缺墓碑字段", r.stdout)
            # 配置基线在未来时，基线前的 add 不要求配对
            r = self.run_gate(
                d, f"- [add] {TODAY} 基线前旧规则\n",
                extra_config={"rule_ledger_baseline": "2999-01-01",
                              "timezone": "UTC"})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # 基线格式非法 fail-closed（非 0 退出）
            r = self.run_gate(
                d, f"- [add] {TODAY} 新规则甲 | 配对降级：旧规则乙\n"
                   + DEMOTE,
                extra_config={"rule_ledger_baseline": "not-a-date"})
            self.assertNotEqual(r.returncode, 0)



    def test_exemption_bypasses_block(self):
        with tempfile.TemporaryDirectory() as d:
            bad = [
                # 批准词与汉字粘连不是独立词
                f"- [add] {TODAY} 新规则 | 豁免：老板owner {TODAY}「同意」\n",
                f"- [add] {TODAY} 新规则 | 豁免：xowner {TODAY}「同意」\n",
                # 规则名为空（add / demote / 只有字段标签）
                f"- [add] {TODAY} | 豁免：owner {TODAY}「同意」\n",
                f"- [demote] {TODAY} | 防什么：x | 最后拦住：y | 降到：z"
                " | 恢复信号：w | 观察场面：3\n",
                f"- [add] {TODAY} 豁免：owner {TODAY}「同意」\n",
                # 否定词冒充豁免
                f"- [add] {TODAY} 新规则 | 豁免：owner {TODAY}「同意」"
                " owner不能批准\n",
                f"- [add] {TODAY} 新规则 | 豁免：owner {TODAY}「同意」"
                " 尚未批准\n",
            ]
            for text in bad:
                r = self.run_gate(d, text)
                self.assertEqual(r.returncode, 1, text + r.stdout)

    def test_nested_fence_and_legit_exemption_pass(self):
        with tempfile.TemporaryDirectory() as d:
            # 四反引号块内嵌三反引号示例，示例不计
            r = self.run_gate(
                d, "````text\n```\n"
                   f"- [add] {TODAY} 示例规则\n```\n````\n")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("add=0", r.stdout)
            # 波浪线围栏同理
            r = self.run_gate(
                d, "~~~~\n~~~\n"
                   f"- [add] {TODAY} 示例规则\n~~~\n~~~~\n")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # owner 后接汉字动词是正常语序，合法豁免放行
            r = self.run_gate(
                d, f"- [add] {TODAY} 新规则 | 豁免：owner批准 {TODAY}「同意」\n")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # FIFO 台账受控拦截不挂死
            config = os.path.join(d, "config.json")
            with open(config, "w", encoding="utf-8") as f:
                json.dump({"owner_word": "owner"}, f)
            fifo = os.path.join(d, "fifo.md")
            os.mkfifo(fifo)
            r = subprocess.run(
                [sys.executable, os.path.join(HERE, "gate.py"), fifo],
                capture_output=True, text=True, timeout=10,
                env=dict(os.environ, GATES_CONFIG=config))
            self.assertEqual(r.returncode, 2)

if __name__ == "__main__":
    unittest.main()
