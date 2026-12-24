#!/usr/bin/env python3
"""门禁逃逸审计：机械扫最近合并/关单，数逃逸，不看自报。

扫三样：
1. T1/T2 仓最近合并的 PR：代码/CI 改动有没有独立 PASS 绑定 head
   （证据在 PR 评论/审查，判定复用 gates/gh-gate/gate.py 的 merge_decision）。
2. 黑板仓（config.json 的 blackboard_repo）最近关闭的 issue：
   单上有没有哈希重算对得上的结论原话（close_decision）。
3. 绕过日志条数（gh-gate 的 bypass.log）。
输出计数分解 + 覆盖计数 + 逃逸清单。只读，不发写请求。

分页：pulls/issues/files/comments/reviews 五类列表一律
per_page=100&page=N 全遍历，直到某页不足 100 条；最多 MAX_PAGES 页，
到上限仍是满页登记取数失败（部分数据不冒充全集）。合法 JSON 但
不是列表、列表单项不是 dict、关键字段形态不对，一律登记
FETCH_FAILURES 并计入覆盖「失败」，不静默跳过。

文件清单完整性：GitHub PR 文件接口最多返回 3000 个文件，短页结束
不证明清单完整。每个合并 PR 另取 PR 详情的 changed_files 权威总数
与 files 清单条数对账：总数取不到/形态不对/与清单条数不一致
（含 changed_files>3000 清单必然截断），登记取数失败，该 PR 不做
纯文档豁免、不计已查。

覆盖计数口径（打印时同行给出，分解须对账）：
- 应查：窗口内识别到的待判对象 = T1/T2 仓合并 PR + 黑板关闭 issue
  （含形态损坏、无法判定窗口的对象，宁可多计不漏计）；
- 已查：完成判定（含纯文档豁免判定）的对象；
- 失败：应查中因取数失败/数据形态损坏未完成判定的对象；
- 未覆盖：应查 - 已查 - 失败，正常应为 0，非 0 即审计不完整。
列表级取数失败（pulls/issues 整表拿不到）时应查只是已识别下限，
真实未覆盖未知，单独打印警告，退出码非 0，不许报「逃逸 0」。

取数失败（wrapper 非零/输出非 JSON/非列表/注册表读不了/缺配置）
一律非零退出。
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

PER_PAGE = 100
MAX_PAGES = 100  # 每类列表上限 100 页 = 10000 条，超限登记取数失败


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


def _page_path(base, page):
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}per_page={PER_PAGE}&page={page}"


def gh_list(base, label, fetch=None):
    """全分页取列表：per_page=100&page=N 直到不足一页。

    返回完整列表；任一页取数失败（fetch 已登记）/合法 JSON 非列表/
    单页超过 per_page/到 MAX_PAGES 仍满页，登记 FETCH_FAILURES 并
    返回 None——部分页数据不冒充全集，调用方按失败计数。
    fetch 可注入（测试 mock），签名同 gh(path) -> 解析后 JSON 或 None。
    """
    fetch = fetch or gh
    items = []
    for page in range(1, MAX_PAGES + 1):
        failures_before = len(FETCH_FAILURES)
        obj = fetch(_page_path(base, page))
        if obj is None:
            if len(FETCH_FAILURES) == failures_before:
                FETCH_FAILURES.append(
                    f"{label} 第{page}页取数返回 None 且未登记原因，"
                    "按取数失败处理")
            return None
        if not isinstance(obj, list):
            FETCH_FAILURES.append(
                f"{label} 第{page}页输出不是列表"
                f"（实际 {type(obj).__name__}），按取数失败处理")
            return None
        if len(obj) > PER_PAGE:
            FETCH_FAILURES.append(
                f"{label} 第{page}页返回 {len(obj)} 条超过 "
                f"per_page={PER_PAGE}，分页口径不可信，按取数失败处理")
            return None
        items.extend(obj)
        if len(obj) < PER_PAGE:
            return items
    FETCH_FAILURES.append(
        f"{label} 分页超过上限 {MAX_PAGES} 页"
        f"（{MAX_PAGES * PER_PAGE} 条）仍是满页，"
        "未覆盖部分未知，按取数失败处理")
    return None


def _parse_time(value):
    """ISO 时间字符串 -> aware datetime；形态不对返回 None。"""
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def _sub_dict(obj, key):
    value = obj.get(key)
    return value if isinstance(value, dict) else {}


def _evidence(items, label):
    """评论/审查列表 -> 证据列表；单项非 dict 登记失败并返回 None，
    不把坏项过滤掉后拿残缺证据判定。"""
    evidence = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            FETCH_FAILURES.append(
                f"{label} 第{i + 1}项不是 dict"
                f"（实际 {type(item).__name__}），证据不完整，按取数失败处理")
            return None
        evidence.append({"author": _sub_dict(item, "user").get("login"),
                         "body": item.get("body")})
    return evidence


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args(argv)
    FETCH_FAILURES.clear()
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
        registry = os.path.join(_repo_root(), registry)
    try:
        with open(registry, encoding="utf-8") as f:
            reg = json.load(f)
        projects = reg["projects"]
        if not isinstance(projects, list) or any(
                not isinstance(p, dict) or not isinstance(p.get("repo"), str)
                or "tier" not in p for p in projects):
            raise ValueError("projects 须为含 repo/tier 的 dict 列表")
        repos = [p for p in projects if p["tier"] in ("T1", "T2")]
    except Exception as e:
        print(f"gate-escape-audit 取数失败：注册表读不了 {registry}（{e}）",
              file=sys.stderr)
        return 2
    since = datetime.datetime.now(datetime.timezone.utc) - \
        datetime.timedelta(days=args.days)
    escapes = []
    checked = exempt = close_checked = 0
    expected = failed = list_failures = 0
    for p in repos:
        repo = p["repo"]
        pulls = gh_list(
            f"/repos/{repo}/pulls?state=closed&sort=updated&direction=desc",
            f"{repo} pulls")
        if pulls is None:
            list_failures += 1
            continue
        for pr in pulls:
            if not isinstance(pr, dict):
                expected += 1
                failed += 1
                FETCH_FAILURES.append(
                    f"{repo} pulls 单项不是 dict"
                    f"（实际 {type(pr).__name__}），无法判定，按取数失败处理")
                continue
            if not pr.get("merged_at"):
                continue  # 关单未合并，不在应查内
            merged = _parse_time(pr.get("merged_at"))
            if merged is not None and merged < since:
                continue  # 窗口外，不在应查内
            expected += 1
            num = pr.get("number")
            if merged is None or not isinstance(num, int) \
                    or isinstance(num, bool):
                failed += 1
                FETCH_FAILURES.append(
                    f"{repo} pulls 单项 merged_at/number 形态不对"
                    f"（merged_at={pr.get('merged_at')!r} "
                    f"number={num!r}），按取数失败处理")
                continue
            files = gh_list(f"/repos/{repo}/pulls/{num}/files",
                            f"{repo}#{num} files")
            if files is None:
                failed += 1
                continue
            # 文件清单完整性对账：PR 文件接口上限 3000，短页不证明完整；
            # 拿 PR 详情 changed_files 权威总数核条数，不一致即截断/取数
            # 失败，不做纯文档豁免、不计已查。
            failures_before = len(FETCH_FAILURES)
            detail = gh(f"/repos/{repo}/pulls/{num}")
            total = detail.get("changed_files") \
                if isinstance(detail, dict) else None
            if detail is None:
                if len(FETCH_FAILURES) == failures_before:
                    FETCH_FAILURES.append(
                        f"{repo}#{num} PR 详情取数返回 None 且未登记原因，"
                        "文件清单完整性无法证明，按取数失败处理")
                failed += 1
                continue
            if not isinstance(total, int) or isinstance(total, bool) \
                    or total < 0:
                FETCH_FAILURES.append(
                    f"{repo}#{num} PR 详情 changed_files 形态不对"
                    f"（{total!r}），文件清单完整性无法证明，"
                    "按取数失败处理")
                failed += 1
                continue
            if len(files) != total:
                FETCH_FAILURES.append(
                    f"{repo}#{num} files 清单 {len(files)} 条与 PR 详情 "
                    f"changed_files={total} 不一致（文件接口上限 3000，"
                    "清单可能截断），完整性无法证明，按取数失败处理，"
                    "不做纯文档豁免")
                failed += 1
                continue
            filenames = []
            bad_file = False
            for i, item in enumerate(files):
                if not isinstance(item, dict) \
                        or not isinstance(item.get("filename"), str):
                    FETCH_FAILURES.append(
                        f"{repo}#{num} files 第{i + 1}项不是 dict "
                        "或缺 filename 字符串"
                        f"（实际 {type(item).__name__}），按取数失败处理")
                    bad_file = True
                    break
                filenames.append(item["filename"])
            if bad_file:
                failed += 1
                continue
            if filenames and all(f.lower().endswith((".md", ".txt", ".rst"))
                                 for f in filenames):
                exempt += 1
                continue
            comments = gh_list(f"/repos/{repo}/issues/{num}/comments",
                               f"{repo}#{num} comments")
            reviews = gh_list(f"/repos/{repo}/pulls/{num}/reviews",
                              f"{repo}#{num} reviews")
            if comments is None or reviews is None:
                failed += 1
                continue
            evidence = _evidence(comments, f"{repo}#{num} comments")
            if evidence is not None:
                review_evidence = _evidence(reviews, f"{repo}#{num} reviews")
                evidence = None if review_evidence is None \
                    else evidence + review_evidence
            if evidence is None:
                failed += 1
                continue

            def fetch(path):
                obj = gh(path)
                return (200, obj) if obj is not None else (0, None)

            try:
                allow, reason = gh_gate.merge_decision(
                    {"author": _sub_dict(pr, "user").get("login"),
                     "head_sha": _sub_dict(pr, "head").get("sha"),
                     "repo": repo, "number": num},
                    filenames, evidence, p["tier"], fetch)
            except SystemExit as e:
                print(e, file=sys.stderr)
                return 2
            checked += 1
            if not allow:
                escapes.append(f"{repo}#{num} merged {pr['merged_at'][:10]}: "
                               f"{reason}")
    # 黑板关单
    issues = gh_list(
        f"/repos/{blackboard}/issues?state=closed&sort=updated&direction=desc",
        f"{blackboard} issues")
    if issues is None:
        list_failures += 1
    else:
        for iss in issues:
            if not isinstance(iss, dict):
                expected += 1
                failed += 1
                FETCH_FAILURES.append(
                    f"{blackboard} issues 单项不是 dict"
                    f"（实际 {type(iss).__name__}），无法判定，按取数失败处理")
                continue
            if "pull_request" in iss:
                continue  # PR 不是黑板关单对象，不在应查内
            closed = _parse_time(iss.get("closed_at"))
            if closed is not None and closed < since:
                continue
            expected += 1
            num = iss.get("number")
            if closed is None or not isinstance(num, int) \
                    or isinstance(num, bool):
                failed += 1
                FETCH_FAILURES.append(
                    f"{blackboard} issues 单项 closed_at/number 形态不对"
                    f"（closed_at={iss.get('closed_at')!r} "
                    f"number={num!r}），按取数失败处理")
                continue
            comments = gh_list(f"/repos/{blackboard}/issues/{num}/comments",
                               f"{blackboard}#{num} comments")
            if comments is None:
                failed += 1
                continue
            evidence = _evidence(comments, f"{blackboard}#{num} comments")
            if evidence is None:
                failed += 1
                continue
            try:
                allow, reason = gh_gate.close_decision(blackboard, evidence)
            except SystemExit as e:
                print(e, file=sys.stderr)
                return 2
            close_checked += 1
            if not allow:
                escapes.append(f"{blackboard}#{num} closed "
                               f"{iss['closed_at'][:10]}: {reason}")
    bypass = 0
    if os.path.exists(gh_gate.BYPASS_LOG):
        try:
            with open(gh_gate.BYPASS_LOG, encoding="utf-8") as f:
                bypass = sum(1 for ln in f if ln.strip())
        except OSError as e:
            FETCH_FAILURES.append(f"绕过日志读不了 {gh_gate.BYPASS_LOG}（{e}）")
    checked_total = checked + exempt + close_checked
    uncovered = expected - checked_total - failed
    print(f"逃逸审计（近 {args.days} 天，北京时间 "
          f"{datetime.datetime.now():%Y-%m-%d %H:%M}）")
    print(f"合并检查 {checked} 个（纯文档豁免 {exempt}），"
          f"黑板关单检查 {close_checked} 个，绕过日志 {bypass} 条，"
          f"逃逸 {len(escapes)} 个，取数失败 {len(FETCH_FAILURES)} 处")
    print(f"覆盖计数：应查 {expected} = 已查 {checked_total} + "
          f"失败 {failed} + 未覆盖 {uncovered}"
          "（应查=窗口内合并 PR+黑板关单；已查=完成判定含纯文档豁免；"
          "失败=应查中因取数/形态未完成判定；未覆盖=应查-已查-失败，"
          "正常应为 0）")
    if list_failures:
        print(f"警告：列表级取数失败 {list_failures} 处，应查 {expected} "
              "只是已识别下限，真实未覆盖未知，不得报无逃逸")
    for e in escapes:
        print("ESCAPE", e)
    for failure in FETCH_FAILURES:
        print("FETCH-FAIL", failure, file=sys.stderr)
    if FETCH_FAILURES or uncovered:
        return 2  # 取数失败/未覆盖非零退出，不许报成无逃逸
    return 1 if escapes else 0


if __name__ == "__main__":
    sys.exit(main())
