import importlib.util, json, os, subprocess, sys, tempfile, unittest
HERE=os.path.dirname(os.path.abspath(__file__))
def load(name):
    spec=importlib.util.spec_from_file_location(name.replace("-","_"), os.path.join(HERE,"gate.py"))
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
def run(script, *args, stdin=None):
    return subprocess.run([sys.executable, os.path.join(HERE,"gate.py"), *args],
                          input=stdin, capture_output=True, text=True)

class T(unittest.TestCase):
    def test_surface(self):
        m=load("gh_gate.py"); fetch=lambda p:(404,None)
        bad=json.dumps({"title":"x","body":"a.example-own.workers.dev"})
        self.assertIsNotNone(m.gate_write("POST","/repos/ExampleOwner/doh-server/issues",bad,fetch))
        tok=json.dumps({"title":"x","body":"ghp_"+"A"*30})
        self.assertIsNotNone(m.gate_write("POST","/repos/ExampleOwner/agent-swarm/issues",tok,fetch))
        ok=json.dumps({"title":"x","body":"clean"})
        self.assertIsNone(m.gate_write("POST","/repos/ExampleOwner/doh-server/issues",ok,fetch))

if __name__=="__main__": unittest.main()
