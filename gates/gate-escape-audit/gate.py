#!/usr/bin/env python3
"""门禁逃逸审计：机械扫最近合并/关单，数逃逸，不看自报。

扫三样（the owner 2026-12-24 第一期）：
1. T1/T2 仓最近合并的 PR：代码/CI 改动有没有独立 PASS 绑定 head（证据在 PR 评论/审查）。
2. example-swarm 最近关闭的 issue：单上有没有结论原话。
3. 绕过日志条数（gh_gate bypass.log）。
输出计数分解 + 逃逸清单。只读，不发写请求。
用法：gate-escape-audit.py [--days 7]
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

sys.path.insert(0, "/home/hatch/workspace/bin")
from gh_gate import merge_decision, close_decision, BYPASS_LOG, REGISTRY


def gh(path):
    env = dict(os.environ, GH_PAT_MAX_CHARS="0")
    r = subprocess.run(["python3", "/home/hatch/workspace/bin/gh-agent.py", "GET", path],
                       text=True, capture_output=True, env=env)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args()
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=args.days)
    reg = json.load(open(REGISTRY, encoding="utf-8"))
    repos = [p for p in reg["projects"] if p["tier"] in ("T1", "T2")]
    escapes, checked, exempt = [], 0, 0
    for p in repos:
        repo = p["repo"]
        pulls = gh(f"/repos/{repo}/pulls?state=closed&per_page=30&sort=updated&direction=desc") or []
        for pr in pulls:
            if not pr.get("merged_at"):
                continue
            merged = datetime.datetime.fromisoformat(pr["merged_at"].replace("Z", "+00:00"))
            if merged < since:
                continue
            num = pr["number"]
            files = gh(f"/repos/{repo}/pulls/{num}/files?per_page=100") or []
            filenames = [f.get("filename", "") for f in files if isinstance(f, dict)]
            if filenames and all(f.lower().endswith((".md", ".txt", ".rst")) for f in filenames):
                exempt += 1
                continue
            comments = gh(f"/repos/{repo}/issues/{num}/comments?per_page=100") or []
            reviews = gh(f"/repos/{repo}/pulls/{num}/reviews?per_page=100") or []
            evidence = [{"author": (c.get("user") or {}).get("login"), "body": c.get("body")}
                        for c in comments if isinstance(c, dict)]
            evidence += [{"author": (r.get("user") or {}).get("login"), "body": r.get("body")}
                         for r in reviews if isinstance(r, dict)]
            def fetch(path):
                obj = gh(path)
                return (200, obj) if obj is not None else (404, None)
            allow, reason = merge_decision(
                {"author": (pr.get("user") or {}).get("login"),
                 "head_sha": (pr.get("head") or {}).get("sha"), "repo": repo},
                filenames, evidence, p["tier"], fetch)
            checked += 1
            if not allow:
                escapes.append(f"{repo}#{num} merged {pr['merged_at'][:10]}: {reason}")
    # 黑板关单
    issues = gh("/repos/ExampleOwner/example-swarm/issues?state=closed&per_page=30&sort=updated&direction=desc") or []
    close_checked = 0
    for iss in issues:
        if "pull_request" in iss or not iss.get("closed_at"):
            continue
        closed = datetime.datetime.fromisoformat(iss["closed_at"].replace("Z", "+00:00"))
        if closed < since:
            continue
        comments = gh(f"/repos/ExampleOwner/example-swarm/issues/{iss['number']}/comments?per_page=100") or []
        allow, reason = close_decision(
            "ExampleOwner/example-swarm",
            [{"body": c.get("body")} for c in comments if isinstance(c, dict)])
        close_checked += 1
        if not allow:
            escapes.append(f"ExampleOwner/example-swarm#{iss['number']} closed {iss['closed_at'][:10]}: {reason}")
    bypass = 0
    if os.path.exists(BYPASS_LOG):
        bypass = sum(1 for ln in open(BYPASS_LOG, encoding="utf-8") if ln.strip())
    print(f"逃逸审计（近 {args.days} 天，北京时间 {datetime.datetime.now():%Y-%m-%d %H:%M}）")
    print(f"合并检查 {checked} 个（纯文档豁免 {exempt}），黑板关单检查 {close_checked} 个，"
          f"绕过日志 {bypass} 条，逃逸 {len(escapes)} 个")
    for e in escapes:
        print("ESCAPE", e)
    return 1 if escapes else 0


if __name__ == "__main__":
    sys.exit(main())
