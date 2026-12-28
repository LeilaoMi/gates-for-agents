#!/usr/bin/env python3
"""跑全部门的对抗测试：各门 test_gate.py + tools/test_*.py +
README 门数对账（tools/check-readme-counts.py）+ 支持 --self-test 的门的自测。

锚定 __file__ 找仓库根，仓外（如 cd /tmp）跑也能找到测试。
未设 GATES_CONFIG 时自动指向仓根 config.example.json（合成示例值，
不依赖个人 config.json）；未设 GATES_HOME 时用临时状态目录，
不读写个人 ~/.gates-for-agents。已设的环境变量尊重原值。

--self-test 探测：先跑 gate.py --help，输出含 "self-test" 才跑
--self-test 并计入总数；不含的注明跳过、不计入总数（直接盲跑
--self-test 会把参数当文件名的门误判失败）。--help 本身非零退出
视为探测失败计入失败，不静默跳过。

退出码：全过 0；任一失败或 total=0（没找到任何测试）退出 1。
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TIMEOUT = 120


def run_one(argv, env):
    """跑一个子进程，返回 (returncode, 合并输出)；超时记失败。"""
    try:
        r = subprocess.run(argv, capture_output=True, text=True,
                           env=env, timeout=TIMEOUT)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(
            e.stdout, bytes) else (e.stdout or "")
        return 1, out + f"\nrun-tests: 超时 {TIMEOUT}s 未结束，判失败"


def main():
    env = dict(os.environ)
    if not env.get("GATES_CONFIG"):
        env["GATES_CONFIG"] = str(ROOT / "config.example.json")

    test_files = sorted(ROOT.glob("gates/*/test_gate.py")) \
        + sorted(ROOT.glob("tools/test_*.py"))
    gate_files = sorted(ROOT.glob("gates/*/gate.py"))

    fails = []
    self_test_total = 0
    skipped = []

    # 未设 GATES_HOME 时给全程一个临时状态目录，跑完即删；
    # 各 test 内部需要隔离状态时还会再设自己的临时目录。
    tmp_home = None
    if not env.get("GATES_HOME"):
        tmp_home = tempfile.TemporaryDirectory(prefix="gates-test-home-")
        env["GATES_HOME"] = tmp_home.name
    try:
        for t in test_files:
            code, out = run_one([sys.executable, str(t)], env)
            rel = t.relative_to(ROOT)
            print(rel, "OK" if code == 0 else "FAIL")
            if code != 0:
                fails.append(str(rel))
                print(out[-2000:])

        # README 门数对账：手写计数漂移在 CI 直接红，不靠人肉同步
        checker = ROOT / "tools" / "check-readme-counts.py"
        code, out = run_one([sys.executable, str(checker), str(ROOT)], env)
        print("tools/check-readme-counts.py", "OK" if code == 0 else "FAIL")
        self_test_total += 1
        if code != 0:
            fails.append("tools/check-readme-counts.py")
            print(out[-2000:])

        for g in gate_files:
            rel = g.relative_to(ROOT)
            code, out = run_one([sys.executable, str(g), "--help"], env)
            if code != 0:
                self_test_total += 1
                fails.append(f"{rel} --help 探测")
                print(rel, "--help FAIL（探测失败，不跳过）")
                print(out[-2000:])
                continue
            if "self-test" not in out:
                skipped.append(str(rel))
                print(rel, "--self-test SKIP（--help 未声明支持）")
                continue
            self_test_total += 1
            code, out = run_one([sys.executable, str(g), "--self-test"], env)
            print(rel, "--self-test", "OK" if code == 0 else "FAIL")
            if code != 0:
                fails.append(f"{rel} --self-test")
                print(out[-2000:])
    finally:
        if tmp_home is not None:
            tmp_home.cleanup()

    total = len(test_files) + self_test_total
    if total == 0:
        fails.append("total=0（没找到任何测试）")
    print(f"total={total} (test_files={len(test_files)} + "
          f"self_tests={self_test_total}) fails={len(fails)} "
          f"skipped_self_tests={len(skipped)}")
    if fails:
        print("failed:", ", ".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
