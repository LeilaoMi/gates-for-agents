#!/usr/bin/env python3
"""删除门：删文件前必须有备份证明，无证明拦截。

证明须同时满足「备份内容非空」与「哈希绑定」，二选一（实现口径写死在此）：
① 备份文件哈希与源一致：~/.gates-for-agents/delete-backups/ 下同名备份
   非空，且 sha256(备份) == sha256(源文件)（目录则比对整树哈希）；
② manifest 含 sha256：delete-backups/manifest.txt 有一行
   「<绝对路径>\\tsha256=<hex>」，且该 hex 与源（源已删时与备份文件）
   的 sha256 一致，备份文件非空。
只有空文件、只有路径一行、哈希对不上，都不算证明。
配置（可选键，缺配置文件用默认值，文件损坏 fail-closed）：
  delete_backup_max_age_days（默认 30）：备份证明的最大年龄，超龄不算证明。
用法：gate.py check <路径>   # 无证明退出 1
      gate.py backup <路径>  # 先备份到 delete-backups 并写 manifest 再放行
      gate.py --help
"""
import hashlib
import os
import shutil
import sys
import time

BACKUP_DIR = os.path.expanduser(
    os.environ.get("GATES_HOME", "~/.gates-for-agents") + "/delete-backups")
DEFAULT_MAX_AGE_DAYS = 30
# 兼容旧引用名；真实阈值以 config 可选键为准，检查时现读。
MAX_AGE = DEFAULT_MAX_AGE_DAYS * 86400


def _optional_cfg():
    """读仓库根 config.py 的 load_optional：缺文件 {}，坏文件 fail-closed。"""
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    mod = sys.modules.get("config")
    if mod is None or getattr(mod, "ROOT", None) != root:
        spec = importlib.util.spec_from_file_location(
            "config", os.path.join(root, "config.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["config"] = mod
        spec.loader.exec_module(mod)
    return mod.load_optional()


def max_age_seconds(cfg=None):
    cfg = _optional_cfg() if cfg is None else cfg
    days = cfg.get("delete_backup_max_age_days", DEFAULT_MAX_AGE_DAYS)
    if not isinstance(days, (int, float)) or isinstance(days, bool) \
            or days <= 0:
        raise SystemExit(
            "delete-gate 拦截：delete_backup_max_age_days 须为正数，"
            f"实得 {days!r}")
    return days * 86400


def _proof_name(path):
    h = hashlib.sha256(os.path.abspath(path).encode()).hexdigest()[:12]
    return f"{os.path.basename(path)}.{h}"


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_sha256(path):
    """目录整树哈希：相对路径 + 各文件 sha256 排序后取 sha256。"""
    h = hashlib.sha256()
    entries = []
    for dirpath, _dirnames, filenames in os.walk(path):
        for name in filenames:
            full = os.path.join(dirpath, name)
            entries.append((os.path.relpath(full, path), full))
    for rel, full in sorted(entries):
        h.update(rel.encode())
        h.update(_file_sha256(full).encode())
    return h.hexdigest()


def _sha256_of(path):
    return _tree_sha256(path) if os.path.isdir(path) else _file_sha256(path)


def _nonempty(path):
    if os.path.isdir(path):
        return any(files for _d, _dn, files in os.walk(path))
    return os.path.isfile(path) and os.path.getsize(path) > 0


def _manifest_sha256(path):
    """manifest 中该路径登记的 sha256（无登记返回 None）。"""
    manifest = os.path.join(BACKUP_DIR, "manifest.txt")
    if not os.path.isfile(manifest):
        return None
    target = os.path.abspath(path)
    found = None
    with open(manifest, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 2 and parts[0] == target \
                    and parts[1].startswith("sha256="):
                found = parts[1][len("sha256="):].strip()
    return found


def has_proof(path):
    proof = os.path.join(BACKUP_DIR, _proof_name(path))
    if not os.path.exists(proof) or not _nonempty(proof):
        return False  # 备份不存在或内容为空，不算证明
    if time.time() - os.path.getmtime(proof) >= max_age_seconds():
        return False
    try:
        backup_hash = _sha256_of(proof)
        source_hash = _sha256_of(path) if os.path.exists(path) else None
    except OSError:
        return False
    # ① 备份哈希与源一致
    if source_hash is not None and backup_hash == source_hash:
        return True
    # ② manifest 含 sha256 且与源（源已删时与备份）一致
    manifest_hash = _manifest_sha256(path)
    if manifest_hash and manifest_hash == backup_hash and \
            (source_hash is None or manifest_hash == source_hash):
        return True
    return False


def backup(path):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dest = os.path.join(BACKUP_DIR, _proof_name(path))
    if os.path.isdir(path):
        if os.path.exists(dest):
            shutil.rmtree(dest)
        shutil.copytree(path, dest)
    else:
        shutil.copy2(path, dest)
    digest = _sha256_of(dest)
    manifest = os.path.join(BACKUP_DIR, "manifest.txt")
    with open(manifest, "a", encoding="utf-8") as f:
        f.write(f"{os.path.abspath(path)}\tsha256={digest}\n")
    return dest


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) != 2 or args[0] not in ("check", "backup"):
        print(__doc__, file=sys.stderr)
        return 2
    cmd, path = args
    if cmd == "backup":
        if not os.path.exists(path):
            print(f"拦下：{path} 不存在，无可备份", file=sys.stderr)
            return 1
        dest = backup(path)
        if not has_proof(path):
            print("拦下：备份后证明仍不成立（备份为空或哈希未绑定），不放行",
                  file=sys.stderr)
            return 1
        print(f"delete-gate: 已备份到 {dest}（哈希已绑定），可删")
        return 0
    if has_proof(path):
        print("delete-gate: 有备份证明（非空+哈希绑定），放行")
        return 0
    print(f"拦下：{path} 无合格备份证明。先跑 gate.py backup，或走回收站。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
