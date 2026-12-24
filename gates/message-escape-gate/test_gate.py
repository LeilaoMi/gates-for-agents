import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_claim_without_evidence(self):
        m=load("message-escape-gate.py")
        self.assertTrue(m.check({"body":"结案了，已同步"}))
        self.assertFalse(m.check({"body":"已完成，读回验证 exit=0"}))

if __name__=="__main__": unittest.main()
