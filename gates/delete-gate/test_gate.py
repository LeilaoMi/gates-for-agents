import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_no_proof_blocks(self):
        m=load("delete-gate.py")
        self.assertFalse(m.has_proof("/tmp/definitely-not-backed-up-xyz.txt"))

class T2(unittest.TestCase):
    def test_cli_responds(self):
        r=run("delete-gate.py","--help")
        self.assertIn(r.returncode,(0,1,2))
        self.assertTrue((r.stdout+r.stderr).strip())
if __name__=="__main__": unittest.main()
