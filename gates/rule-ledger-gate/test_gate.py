import os, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
class T(unittest.TestCase):
    def test_selftest(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "gate.py"), "--self-test"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertTrue((r.stdout + r.stderr).strip())
    def test_empty_ledger(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("# ledger\n"); p = f.name
        r = subprocess.run([sys.executable, os.path.join(HERE, "gate.py"), p],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("violations=0", r.stdout)
if __name__ == "__main__":
    unittest.main()
