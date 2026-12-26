"""handoff-return-gate 结构版对抗测试。"""
import os, subprocess, sys, tempfile, unittest
GATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gate.py")
GOOD = """## 我做了什么
- S1 写了门并实测
- S2 跑了测试
## 我没做什么
- S3 未做部署
## 置信度
S1 实测，S2 实测，S3 未验证。
"""

def run(text, scope="S1,S2,S3"):
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                     encoding="utf-8") as f:
        f.write(text); path = f.name
    try:
        return subprocess.run([sys.executable, GATE, path, "--scope", scope],
                              capture_output=True, text=True)
    finally:
        os.unlink(path)

class T(unittest.TestCase):
    def test_good_passes(self):
        self.assertEqual(run(GOOD).returncode, 0)
    def test_missing_section(self):
        r = run(GOOD.replace("## 我没做什么\n- S3 未做部署\n", ""))
        self.assertEqual(r.returncode, 1); self.assertIn("缺段", r.stdout)
    def test_silent_omission(self):
        r = run(GOOD.replace("- S2 跑了测试\n", ""))
        self.assertEqual(r.returncode, 1); self.assertIn("静默漏做", r.stdout)
    def test_both_sections(self):
        r = run(GOOD.replace("- S3 未做部署", "- S2 也在这里\n- S3 未做部署"))
        self.assertEqual(r.returncode, 1); self.assertIn("两段都有", r.stdout)
    def test_percent_only_confidence(self):
        r = run(GOOD.replace("S1 实测，S2 实测，S3 未验证。", "90%"))
        self.assertEqual(r.returncode, 1); self.assertIn("证据类型", r.stdout)
    def test_packed_items(self):
        r = run(GOOD.replace("- S1 写了门并实测", "- S1 写了门，S2 也做了"))
        self.assertEqual(r.returncode, 1); self.assertIn("打包", r.stdout)
    def test_fence_not_counted(self):
        text = "```\n## 我做了什么\n- S1 假\n```\n" + GOOD
        self.assertEqual(run(text).returncode, 0)
    def test_extra_item(self):
        r = run(GOOD.replace("- S2 跑了测试", "- S2 跑了测试\n- S9 藏的活"))
        self.assertEqual(r.returncode, 1); self.assertIn("未登记", r.stdout)
    def test_same_section_duplicate(self):
        r = run(GOOD.replace("- S2 跑了测试", "- S2 跑了测试\n- S2 又交代一次"))
        self.assertEqual(r.returncode, 1); self.assertIn("同段重复", r.stdout)
    def test_confidence_per_item(self):
        r = run(GOOD.replace("S1 实测，S2 实测，S3 未验证。", "S1 实测。"))
        self.assertEqual(r.returncode, 1); self.assertIn("逐项绑", r.stdout)
    def test_no_scope_exit2(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(GOOD); path = f.name
        try:
            r = subprocess.run([sys.executable, GATE, path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
        finally:
            os.unlink(path)
    def test_missing_file_exit2(self):
        r = subprocess.run([sys.executable, GATE, "/nonexistent/x.md"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

if __name__ == "__main__":
    unittest.main()
