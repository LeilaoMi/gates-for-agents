#!/usr/bin/env python3
"""跑全部门的对抗测试。"""
import glob
import subprocess
import sys

fails = []
for t in sorted(glob.glob("gates/*/test_gate.py")):
    r = subprocess.run([sys.executable, t], capture_output=True, text=True)
    print(t, "OK" if r.returncode == 0 else "FAIL")
    if r.returncode != 0:
        fails.append(t)
        print((r.stdout + r.stderr)[-500:])
print(f"total={len(glob.glob('gates/*/test_gate.py'))} fails={len(fails)}")
sys.exit(1 if fails else 0)
