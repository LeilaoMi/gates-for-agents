import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_missing_blocks(self):
        m=load("prod_gate.py")
        with self.assertRaises(SystemExit):
            m.assert_fresh_snapshot("no-such-snapshot-xyz")

if __name__=="__main__": unittest.main()
