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
  年龄按备份生成时刻计（backup 完成时备份根 mtime 置为当前时间），
  不继承源文件 mtime，旧源文件也能完成 backup。
用法：gate.py check <路径>   # 无证明退出 1
      gate.py backup <路径>  # 先备份到 delete-backups 并写 manifest 再放行
      gate.py --help
"""
import hashlib
import math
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
    # NaN/Infinity 须显式拒：NaN 比较恒假会静默关闭最大年龄校验
    if not isinstance(days, (int, float)) or isinstance(days, bool) \
            or not math.isfinite(days) or days <= 0:
        raise SystemExit(
            "delete-gate 拦截：delete_backup_max_age_days 须为正数，"
            f"实得 {days!r}")
    return days * 86400


def _proof_name(path):
    # 先 abspath 归一化：目录尾斜杠 /tmp/d/ 与 /tmp/d 同一证明名
    ap = os.path.abspath(path)
    h = hashlib.sha256(ap.encode()).hexdigest()[:12]
    return f"{os.path.basename(ap) or 'root'}.{h}"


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
        if not os.path.isfile(full):
            # 树内 FIFO/设备等特殊文件：不打开（防挂死），证明不成立
            raise OSError(f"特殊文件不算备份证明: {full}")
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
    try:
        f = open(manifest, encoding="utf-8")
    except OSError:
        return None
    with f:
        try:
            lines = f.readlines()
        except (OSError, UnicodeDecodeError):
            return None  # manifest 损坏不算证明，不崩溃
        for line in lines:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 2 and parts[0] == target \
                    and parts[1].startswith("sha256="):
                found = parts[1][len("sha256="):].strip()
    return found


def _is_regular(path):
    return os.path.isfile(path) or os.path.isdir(path)


def has_proof(path):
    # 源是 FIFO/设备等特殊文件：不打开哈希（防挂死），无证明拦截
    if os.path.lexists(path) and not _is_regular(path):
        return False
    proof = os.path.join(BACKUP_DIR, _proof_name(path))
    if not _is_regular(proof) or not _nonempty(proof):
        return False  # 备份不存在/特殊文件/内容为空，不算证明
    try:
        age = time.time() - os.path.getmtime(proof)
    except OSError:
        return False
    if age < -60 or age >= max_age_seconds():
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
    if not _is_regular(path):
        raise OSError(f"{path} 不存在或不是普通文件/目录，无可备份")
    if os.path.isdir(path):
        for dirpath, _dn, filenames in os.walk(path):
            for name in filenames:
                if not os.path.isfile(os.path.join(dirpath, name)):
                    raise OSError(
                        f"目录内含特殊文件 {os.path.join(dirpath, name)}，"
                        "不备份")
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dest = os.path.join(BACKUP_DIR, _proof_name(path))
    if os.path.lexists(dest):
        # 旧证明可能是文件也可能是目录树，按实际类型清掉再拷
        if os.path.isdir(dest) and not os.path.islink(dest):
            shutil.rmtree(dest)
        else:
            os.unlink(dest)
    if os.path.isdir(path):
        shutil.copytree(path, dest)
    else:
        shutil.copy2(path, dest)
    # 证明年龄按备份生成时刻计，不按源文件 mtime：copy2/copytree
    # 保留源 mtime，旧源文件（mtime 超最大年龄）刚备份就被判过期，
    # 永远过不了门。备份完成把备份根 mtime 置为现在（目录同理，
    # has_proof 只看备份根）；源 mtime 不动。
    now = time.time()
    os.utime(dest, (now, now))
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
    try:
        return _run(cmd, path)
    except SystemExit as e:  # 配置损坏/非法阈值：用法错误，不抛 traceback
        print(e, file=sys.stderr)
        return 2


def _run(cmd, path):
    if cmd == "backup":
        if not os.path.lexists(path):
            print(f"delete-gate: {path} 不存在，无可备份", file=sys.stderr)
            return 2
        if not _is_regular(path):
            print(f"delete-gate: {path} 是特殊文件（FIFO/设备等），不备份",
                  file=sys.stderr)
            return 2
        try:
            dest = backup(path)
        except (OSError, shutil.Error) as e:
            print(f"delete-gate: 备份失败 {path}（{e}）", file=sys.stderr)
            return 2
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
