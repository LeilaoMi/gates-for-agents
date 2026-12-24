#!/usr/bin/env python3
"""记忆新鲜度门：新会话开场只读落盘文件，状态不落盘等于没更新。

机械查四件，任一不过 exit 1：
1. 记忆文件（memory_file）存在、是普通文件且 <= memory_byte_cap 字节。
2. 待办注册表（pending_decisions_file）的 last_reconciled 恰一行、
   日期合法、不是未来日期、距今 <= memory_reconcile_max_age_days 天。
3. 记忆文件与 live-state 文件（live_state_file）的 mtime 距今
   <= memory_mtime_max_age_hours 小时。
4. 今日日记 diary_dir/YYYY-MM-DD.md 存在且是普通文件。
日期按 config 的 timezone 计算（缺省 Asia/Shanghai）。
路径与阈值全部从 config.json 读，缺配置/缺必填键 fail-closed exit 2。
边界（明说）：本门查文件被更新与一致性，查不了语义完整性——
某个决定漏写进记忆文件，本门看不见；mtime 也只证明时间戳新，
不证明内容新。本门是自律门，不是防故意伪造时间戳的安全边界。
用法：gate.py [--help] [--self-test]
--self-test 跑合成用例后仍跑正式检查，两者都过才 exit 0，
不许拿自测当门禁跑。时间注入 MF_NOW 仅 MF_TEST=1（精确匹配）时生效。
"""
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone

REQUIRED = ("memory_file", "memory_byte_cap", "pending_decisions_file",
            "live_state_file", "diary_dir",
            "memory_reconcile_max_age_days", "memory_mtime_max_age_hours")


def _load_gate_config():
    """把仓库根加入 sys.path 后动态 import 根 config.py（模块名就是 config）。"""
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = sys.modules.get("config")
    if mod is None or getattr(mod, "ROOT", None) != root:
        spec = importlib.util.spec_from_file_location(
            "config", os.path.join(root, "config.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["config"] = mod
        spec.loader.exec_module(mod)
    return mod.load(required=list(REQUIRED))


def _tz(cfg):
    name = cfg.get("timezone") or "Asia/Shanghai"
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        if name in ("Asia/Shanghai", "UTC+8", "+08:00"):
            return timezone(timedelta(hours=8))
        raise SystemExit(f"memory-freshness-gate 拦截：未知 timezone {name!r}")


def now(tz):
    v = os.environ.get("MF_NOW") if os.environ.get("MF_TEST") == "1" else None
    if v:
        try:
            d = datetime.fromisoformat(v)
        except ValueError:
            raise SystemExit(f"memory-freshness-gate 拦截：MF_NOW 非法 {v!r}")
        if d.tzinfo is None:
            d = d.replace(tzinfo=tz)
        return d.astimezone(tz)
    return datetime.now(tz)


def check(cfg, at):
    """cfg 为已加载配置 dict，at 为带时区 datetime。返回违规串列表。"""
    errs = []
    memory = os.path.expanduser(cfg["memory_file"])
    pending = os.path.expanduser(cfg["pending_decisions_file"])
    livestate = os.path.expanduser(cfg["live_state_file"])
    diary_dir = os.path.expanduser(cfg["diary_dir"])
    cap = cfg["memory_byte_cap"]
    if not os.path.isfile(memory):
        errs.append("memory_file 不存在或非普通文件")
    try:
        size = os.path.getsize(memory) if os.path.isfile(memory) else 0
        if size > cap:
            errs.append(f"memory_file {size} 字节超上限 {cap}")
    except (OSError, ValueError) as e:
        errs.append(f"memory_file 读不了（{e}）")
    text = None
    if not os.path.isfile(pending):
        errs.append("pending_decisions_file 不存在或非普通文件")
    else:
        try:
            with open(pending, encoding="utf-8-sig") as f:
                text = f.read(1_000_001)
            if len(text) > 1_000_000:
                errs.append("pending_decisions_file 过大（>1MB）")
                text = None
        except (OSError, ValueError) as e:
            errs.append(f"pending_decisions_file 读不了（{e}）")
    if text is not None:
        field_lines = re.findall(r"^last_reconciled:.*$", text, re.M)
        hits = re.findall(r"^last_reconciled:[ \t]*(\d{4}-\d{2}-\d{2})[ \t]*$",
                          text, re.M)
        if len(field_lines) != 1 or len(hits) != 1:
            errs.append(
                f"last_reconciled 应恰一行且日期格式合法，"
                f"字段行 {len(field_lines)}、合法日期行 {len(hits)}")
        else:
            try:
                d = datetime.fromisoformat(hits[0]).replace(tzinfo=at.tzinfo)
            except ValueError:
                errs.append(f"last_reconciled 日期非法 {hits[0]}")
            else:
                delta = (at.date() - d.date()).days
                if delta < 0:
                    errs.append(f"last_reconciled {hits[0]} 是未来日期")
                elif delta > cfg["memory_reconcile_max_age_days"]:
                    errs.append(
                        f"last_reconciled {hits[0]} 距今 {delta} 天，"
                        f"超上限 {cfg['memory_reconcile_max_age_days']} 天")
    if not os.path.isfile(livestate):
        errs.append("live_state_file 不存在或非普通文件")
    max_age_h = cfg["memory_mtime_max_age_hours"]
    for label, path in (("memory_file", memory), ("live_state_file", livestate)):
        try:
            age_h = (at.timestamp() - os.path.getmtime(path)) / 3600
            if age_h < -1 / 3600:
                errs.append(f"{label} mtime 在未来（{-age_h:.1f} 小时后）")
            elif age_h > max_age_h:
                errs.append(f"{label} 已 {age_h:.0f} 小时未更新（上限 {max_age_h}）")
        except (OSError, ValueError) as e:
            errs.append(f"{label} 读不了（{e}）")
    diary = os.path.join(diary_dir, at.strftime("%Y-%m-%d") + ".md")
    if not os.path.isfile(diary):
        errs.append(f"今日日记不存在或非普通文件 {diary}")
    return errs


def self_test():
    bad = []
    tz = timezone(timedelta(hours=8))
    with tempfile.TemporaryDirectory() as td:
        mem = os.path.join(td, "MEMORY.md")
        pen = os.path.join(td, "pending.md")
        liv = os.path.join(td, "live.md")
        at = datetime(2026, 12, 24, 22, 30, tzinfo=tz)
        cfg = {"memory_file": mem, "memory_byte_cap": 12288,
               "pending_decisions_file": pen, "live_state_file": liv,
               "diary_dir": td, "memory_reconcile_max_age_days": 1,
               "memory_mtime_max_age_hours": 36}
        with open(mem, "w") as f:
            f.write("x" * 100)
        with open(pen, "w") as f:
            f.write("last_reconciled: 2026-12-24\n")
        with open(liv, "w") as f:
            f.write("live\n")
        with open(os.path.join(td, "2026-12-24.md"), "w") as f:
            f.write("diary\n")
        for p in (mem, liv):
            os.utime(p, (at.timestamp(), at.timestamp()))
        if check(cfg, at) != []:
            bad.append("fresh 应过")
        with open(mem, "w") as f:
            f.write("x" * 12289)
        # 重设 mtime 到 at：否则重写后的真实 mtime 可能在 at 之后，
        # 断言会因「未来 mtime」违规通过而非真测字节上限（弱验证）
        os.utime(mem, (at.timestamp(), at.timestamp()))
        if not any("超上限" in e for e in check(cfg, at)):
            bad.append("超上限应拦（须命中字节上限违规）")
        with open(mem, "w") as f:
            f.write("x" * 100)
        os.utime(mem, (at.timestamp(), at.timestamp()))
        with open(pen, "w") as f:
            f.write("last_reconciled: 2026-12-20\n")
        if not check(cfg, at):
            bad.append("对账过期应拦")
        with open(pen, "w") as f:
            f.write("last_reconciled: 2026-12-25\n")
        if not check(cfg, at):
            bad.append("未来对账日应拦")
        with open(pen, "w") as f:
            f.write("last_reconciled: 2026-13-40\n")
        if not check(cfg, at):
            bad.append("非法日期应拦不崩")
        with open(pen, "w") as f:
            f.write("last_reconciled: 2026-12-24\n"
                    "last_reconciled: 2026-12-24\n")
        if not check(cfg, at):
            bad.append("重复字段应拦")
        with open(pen, "w") as f:
            f.write("last_reconciled: 2026-12-24\n")
        old = at.timestamp() - 40 * 3600
        os.utime(liv, (old, old))
        if not check(cfg, at):
            bad.append("live-state 陈旧应拦")
        os.utime(liv, (at.timestamp(), at.timestamp()))
        future = at.timestamp() + 86400
        os.utime(mem, (future, future))
        if not check(cfg, at):
            bad.append("未来 mtime 应拦")
        os.utime(mem, (at.timestamp(), at.timestamp()))
        with open(pen, "wb") as f:
            f.write(b"\xef\xbb\xbflast_reconciled: 2026-12-24\n")
        with open(os.path.join(td, "2026-12-24.md"), "w") as f:
            f.write("diary\n")
        if check(cfg, at) != []:
            bad.append("BOM 注册表应过")
        os.remove(os.path.join(td, "2026-12-24.md"))
        if not check(cfg, at):
            bad.append("无今日日记应拦")
    if bad:
        for b in bad:
            print("SELF-TEST FAIL", b)
        return 1
    print("memory-freshness-gate self-test OK")
    return 0


def _validate_cfg(cfg):
    """类型/范围校验：配置值类型不对按配置错误拦截，不抛 traceback。"""
    for key in ("memory_file", "pending_decisions_file",
                "live_state_file", "diary_dir"):
        if (not isinstance(cfg.get(key), str) or not cfg[key]
                or "\x00" in cfg[key]):
            raise SystemExit(
                f"memory-freshness-gate 拦截：配置 {key} 须是非空字符串")
    for key in ("memory_byte_cap", "memory_reconcile_max_age_days",
                "memory_mtime_max_age_hours"):
        v = cfg.get(key)
        if (isinstance(v, bool) or not isinstance(v, (int, float))
                or (isinstance(v, float) and not math.isfinite(v)) or v < 0):
            raise SystemExit(
                f"memory-freshness-gate 拦截：配置 {key} 须是非负数")
    if "timezone" in cfg and (not isinstance(cfg["timezone"], str)
                              or not cfg["timezone"]):
        raise SystemExit(
            "memory-freshness-gate 拦截：配置 timezone 须是非空字符串")


def main_real():
    try:
        cfg = _load_gate_config()
        _validate_cfg(cfg)
        at = now(_tz(cfg))
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    errs = check(cfg, at)
    for e in errs:
        print("VIOLATION", e)
    print(f"memory-freshness-gate: violations={len(errs)}")
    return 1 if errs else 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if args == ["--self-test"]:
        # 自测不豁免正式检查：两者都过才 exit 0，防拿自测当门禁跑。
        # 唯一例外：配置指向仓内 config.example.json（占位示例值）时
        # 正式检查无意义（路径是示例），明说跳过；真实 config.json 不跳。
        rc = self_test()
        if rc:
            return rc
        root = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        cfg_path = os.path.realpath(os.environ.get("GATES_CONFIG", ""))
        if cfg_path == os.path.realpath(
                os.path.join(root, "config.example.json")):
            print("memory-freshness-gate: 示例配置，正式检查跳过"
                  "（真实 config.json 不跳）")
            return 0
        return main_real()
    if args:
        print(__doc__, file=sys.stderr)
        return 2
    return main_real()


if __name__ == "__main__":
    sys.exit(main())
