import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_selftest(self):
        self.assertEqual(run("cron-lateness-gate.py","--self-test").returncode,0)
    def test_empty_fails(self):
        self.assertEqual(run("cron-lateness-gate.py",stdin="").returncode,1)

if __name__=="__main__": unittest.main()
