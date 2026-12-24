#!/usr/bin/env python3
"""删除门（the owner 2026-12-24 定）：删文件前必须有备份或回收站证明，无证明拦截。

证明二选一：① ~/.gates-for-agents/delete-backups/ 下有同名备份文件；
② 备份清单 ~/.gates-for-agents/delete-backups/manifest.txt 含该路径一行。
用法：delete-gate.py check <路径>   # 无证明退出 1
      delete-gate.py backup <路径>  # 先备份到 delete-backups 再放行
"""
import os
import shutil
import sys

BACKUP_DIR = os.path.expanduser(os.environ.get("GATES_HOME","~/.gates-for-agents")+"/delete-backups")


def _proof_name(path):
    import hashlib
    h = hashlib.sha256(os.path.abspath(path).encode()).hexdigest()[:12]
    return f"{os.path.basename(path)}.{h}"


def has_proof(path):
    proof = os.path.join(BACKUP_DIR, _proof_name(path))
    if os.path.exists(proof):
        import time
        fresh = time.time() - os.path.getmtime(proof) < 30 * 86400
        nonempty = os.path.isdir(proof) or os.path.getsize(proof) > 0
        if fresh and nonempty:
            return True
    manifest = os.path.join(BACKUP_DIR, "manifest.txt")
    if os.path.exists(manifest):
        lines = {l.strip() for l in open(manifest, encoding="utf-8")}
        return os.path.abspath(path) in lines
    return False


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "backup":
        os.makedirs(BACKUP_DIR, exist_ok=True)
        dest = os.path.join(BACKUP_DIR, _proof_name(path))
        if os.path.isdir(path):
            shutil.copytree(path, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(path, dest)
        print(f"delete-gate: 已备份到 {dest}，可删")
        return 0
    if cmd == "check":
        if has_proof(path):
            print("delete-gate: 有备份证明，放行")
            return 0
        print(f"拦下：{path} 无备份证明。先跑 delete-gate.py backup，或走回收站。")
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
