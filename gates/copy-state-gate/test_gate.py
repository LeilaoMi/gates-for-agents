import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_bad_copy(self):
        with tempfile.NamedTemporaryFile("w",suffix=".md",delete=False) as f:
            f.write("〔副本 来源：x 日期：2020-01-01 状态：现行〕\n"); p=f.name
        self.assertEqual(run("copy-state-gate.py",p).returncode,1)

class T2(unittest.TestCase):
    def test_cli_responds(self):
        r=run("copy-state-gate.py","--help")
        self.assertIn(r.returncode,(0,1,2))
        self.assertTrue((r.stdout+r.stderr).strip())
if __name__=="__main__": unittest.main()
