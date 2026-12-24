import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_third_blocked(self):
        m=load("retry-gate.py")
        with tempfile.TemporaryDirectory() as d:
            led=os.path.join(d,"l.jsonl")
            self.assertIsNone(m.check("cmd x",ledger=led,now=1000))
            self.assertIsNone(m.check("cmd x",ledger=led,now=1001))
            self.assertIsNotNone(m.check("cmd x",ledger=led,now=1002))
            self.assertIsNone(m.check("cmd x",changed="换了执行路径",ledger=led,now=1003))

if __name__=="__main__": unittest.main()
