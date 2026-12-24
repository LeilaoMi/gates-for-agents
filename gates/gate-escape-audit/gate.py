#!/usr/bin/env python3
"""门禁逃逸审计：机械扫最近合并/关单，数逃逸，不看自报。

扫三样：
1. T1/T2 仓最近合并的 PR：代码/CI 改动有没有独立 PASS 绑定 head
   （证据在 PR 评论/审查，判定复用 gates/gh-gate/gate.py 的 merge_decision）。
2. 黑板仓（config.json 的 blackboard_repo）最近关闭的 issue：
   单上有没有哈希重算对得上的结论原话（close_decision）。
3. 绕过日志条数（gh-gate 的 bypass.log）。
输出计数分解 + 逃逸清单。只读，不发写请求。
取数失败（wrapper 非零/输出非 JSON/注册表读不了/缺配置）一律非零退出，
不许把取数失败报成「逃逸 0」。
用法：gate.py [--days 7] [--help]
取数通道：环境变量 GH_WRAPPER 指向的 wrapper，调用形如
  python3 <wrapper> GET <path>   输出 JSON
"""
import argparse
import datetime
import importlib.util
import json
import os
import subprocess
import sys


def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def _load_gate_config(required=("blackboard_repo",)):
    """把仓库根加入 sys.path 后动态 import 根 config.py（模块名就是 config）。"""
    root = _repo_root()
    if root not in sys.path:
        sys.path.insert(0, root)
    mod = sys.modules.get("config")
    if mod is None or getattr(mod, "ROOT", None) != root:
        spec = importlib.util.spec_from_file_location(
            "config", os.path.join(root, "config.py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["config"] = mod
        spec.loader.exec_module(mod)
    return mod.load(required=list(required))


def _load_gh_gate():
    """按仓布局动态加载 gates/gh-gate/gate.py（不依赖外部 gh_gate 模块）。"""
    path = os.path.join(_repo_root(), "gates", "gh-gate", "gate.py")
    spec = importlib.util.spec_from_file_location("gh_gate", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"gate-escape-audit 拦截：找不到 gh-gate {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FETCH_FAILURES = []


def gh(path):
    env = dict(os.environ, GH_PAT_MAX_CHARS="0")
    wrapper = os.environ.get("GH_WRAPPER", "gh")
    try:
        r = subprocess.run(["python3", wrapper, "GET", path],
                           text=True, capture_output=True, env=env)
    except OSError as e:
        FETCH_FAILURES.append(f"{path}: wrapper 跑不起来（{e}）")
        return None
    if r.returncode != 0:
        FETCH_FAILURES.append(f"{path}: wrapper exit={r.returncode}")
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        FETCH_FAILURES.append(f"{path}: 输出不是 JSON")
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args(argv)
    try:
        cfg = _load_gate_config()
        gh_gate = _load_gh_gate()
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    blackboard = cfg["blackboard_repo"]
    registry = os.environ.get("GATES_REGISTRY") or \
        cfg.get("registry_file") or "tools/registry.example.json"
    if not os.path.isabs(registry):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        registry = os.path.join(root, registry)
    try:
        with open(registry, encoding="utf-8") as f:
            reg = json.load(f)
        repos = [p for p in reg["projects"] if p["tier"] in ("T1", "T2")]
    except Exception as e:
        print(f"gate-escape-audit 取数失败：注册表读不了 {registry}（{e}）",
              file=sys.stderr)
        return 2
    since = datetime.datetime.now(datetime.timezone.utc) - \
        datetime.timedelta(days=args.days)
    escapes, checked, exempt = [], 0, 0
    for p in repos:
        repo = p["repo"]
        pulls = gh(f"/repos/{repo}/pulls?state=closed&per_page=30"
                   "&sort=updated&direction=desc")
        if not isinstance(pulls, list):
            if pulls is not None:
                FETCH_FAILURES.append(f"{repo} pulls 输出不是列表")
            continue
        for pr in pulls:
            if not pr.get("merged_at"):
                continue
            merged = datetime.datetime.fromisoformat(
                pr["merged_at"].replace("Z", "+00:00"))
            if merged < since:
                continue
            num = pr["number"]
            files = gh(f"/repos/{repo}/pulls/{num}/files?per_page=100")
            if not isinstance(files, list):
                continue
            filenames = [f.get("filename", "") for f in files
                         if isinstance(f, dict)]
            if filenames and all(f.lower().endswith((".md", ".txt", ".rst"))
                                 for f in filenames):
                exempt += 1
                continue
            comments = gh(f"/repos/{repo}/issues/{num}/comments?per_page=100")
            reviews = gh(f"/repos/{repo}/pulls/{num}/reviews?per_page=100")
            if not isinstance(comments, list) or not isinstance(reviews, list):
                continue
            evidence = [{"author": (c.get("user") or {}).get("login"),
                         "body": c.get("body")}
                        for c in comments if isinstance(c, dict)]
            evidence += [{"author": (r.get("user") or {}).get("login"),
                          "body": r.get("body")}
                         for r in reviews if isinstance(r, dict)]

            def fetch(path):
                obj = gh(path)
                return (200, obj) if obj is not None else (0, None)

            try:
                allow, reason = gh_gate.merge_decision(
                    {"author": (pr.get("user") or {}).get("login"),
                     "head_sha": (pr.get("head") or {}).get("sha"),
                     "repo": repo},
                    filenames, evidence, p["tier"], fetch)
            except SystemExit as e:
                print(e, file=sys.stderr)
                return 2
            checked += 1
            if not allow:
                escapes.append(f"{repo}#{num} merged {pr['merged_at'][:10]}: "
                               f"{reason}")
    # 黑板关单
    issues = gh(f"/repos/{blackboard}/issues?state=closed&per_page=30"
                "&sort=updated&direction=desc")
    close_checked = 0
    if isinstance(issues, list):
        for iss in issues:
            if "pull_request" in iss or not iss.get("closed_at"):
                continue
            closed = datetime.datetime.fromisoformat(
                iss["closed_at"].replace("Z", "+00:00"))
            if closed < since:
                continue
            comments = gh(f"/repos/{blackboard}/issues/{iss['number']}"
                          "/comments?per_page=100")
            if not isinstance(comments, list):
                continue
            try:
                allow, reason = gh_gate.close_decision(
                    blackboard,
                    [{"body": c.get("body")} for c in comments
                     if isinstance(c, dict)])
            except SystemExit as e:
                print(e, file=sys.stderr)
                return 2
            close_checked += 1
            if not allow:
                escapes.append(f"{blackboard}#{iss['number']} closed "
                               f"{iss['closed_at'][:10]}: {reason}")
    elif issues is not None:
        FETCH_FAILURES.append("黑板 issues 输出不是列表")
    bypass = 0
    if os.path.exists(gh_gate.BYPASS_LOG):
        with open(gh_gate.BYPASS_LOG, encoding="utf-8") as f:
            bypass = sum(1 for ln in f if ln.strip())
    print(f"逃逸审计（近 {args.days} 天，北京时间 "
          f"{datetime.datetime.now():%Y-%m-%d %H:%M}）")
    print(f"合并检查 {checked} 个（纯文档豁免 {exempt}），"
          f"黑板关单检查 {close_checked} 个，绕过日志 {bypass} 条，"
          f"逃逸 {len(escapes)} 个，取数失败 {len(FETCH_FAILURES)} 处")
    for e in escapes:
        print("ESCAPE", e)
    for failure in FETCH_FAILURES:
        print("FETCH-FAIL", failure, file=sys.stderr)
    if FETCH_FAILURES:
        return 2  # 取数失败非零退出，不许报成无逃逸
    return 1 if escapes else 0


if __name__ == "__main__":
    sys.exit(main())
