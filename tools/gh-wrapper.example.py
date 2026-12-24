#!/usr/bin/env python3
"""GitHub 包装器示例：读 fetch + 写 send，写前过 gh-gate 判定。

单一写入入口：CLI agent 的 GitHub 写操作只许经本包装器，
gates/gh-gate/gate.py 的 gate_write 判定拦截时不发送（退出 1）。

用法：
    python3 tools/gh-wrapper.example.py GET /repos/example/repo/pulls/1
    python3 tools/gh-wrapper.example.py POST /repos/example/repo/issues '{"title":"x","body":"y"}'
    python3 tools/gh-wrapper.example.py PUT /repos/example/repo/pulls/1/merge '{"merge_method":"squash"}'
    GH_WRAPPER="tools/gh-wrapper.example.py" \
        python3 gates/gate-escape-audit/gate.py ...   # 只填脚本路径：
        # 审计自己用 Python 调用 wrapper，带解释器会取数失败

凭据须自备，本文件不含任何凭据、也不落盘保存凭据：
- 默认从环境变量 GH_TOKEN（或 GITHUB_TOKEN）读令牌，只在请求头里用；
  令牌怎么注入环境（密钥管理器、连接器代用、CI secret）由你自己的
  通道负责，不要把令牌写进本文件或提交进仓库。
- 写操作没有令牌直接报错退出（不匿名试发）；只读 GET 无令牌可跑
  （匿名限流更紧、私有仓读不到）。换凭据通道改 fetch_token() 一处。

主机固定 api.github.com，path 只许站内路径（以 / 开头、无
scheme/host、无 .. 段），防被当成任意 URL 抓取/发送器。
退出码：0 成功（stdout 为响应 JSON）；1 门拦截或请求失败（原因写
stderr，拦截时请求根本不发出）；2 用法错误。
"""
import importlib.util
import json
import os
import sys
import urllib.error
import urllib.request

API_BASE = "https://api.github.com"
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


class GateBlocked(Exception):
    """gh-gate 拦截：写请求未发送。"""


def fetch_token():
    """自备凭据通道：默认读环境变量。换通道只改这里。"""
    return os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")


def validate_path(path):
    """只许 api.github.com 站内路径，返回规范化 path 或 raise ValueError。"""
    if not path or not path.startswith("/") or path.startswith("//"):
        raise ValueError(f"path 须以单个 / 开头：{path!r}")
    if any(c.isspace() or ord(c) < 0x20 for c in path):
        raise ValueError(f"path 含空白/控制字符：{path!r}")
    if "://" in path or "\\" in path:
        raise ValueError(f"path 不许带 scheme 或反斜杠：{path!r}")
    segments = path.split("?", 1)[0].split("/")
    if ".." in segments:
        raise ValueError(f"path 不许含 .. 段：{path!r}")
    return path


def _request(method, path, payload=None, token=None, timeout=30, opener=None):
    """发一个请求，返回 (状态码, JSON 对象或 None)。HTTP 错误不抛，
    以状态码返回，供 fetch 的 fail-closed 判定与 send 的错误报告共用。"""
    url = API_BASE + validate_path(path)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "gates-for-agents-gh-wrapper-example",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        if isinstance(payload, str):
            payload = json.loads(payload)
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, (json.loads(body) if body.strip() else None)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            obj = json.loads(body) if body.strip() else None
        except ValueError:
            obj = {"message": body[:500]}
        return e.code, obj


def fetch(path, token=None, opener=None):
    """只读 GET 实物，返回 (状态码, JSON 对象)。gh-gate 的 fetch 契约。"""
    return _request("GET", path, token=token, opener=opener)


def get_json(path, token=None, timeout=30, opener=None):
    """GET 并返回 JSON 对象；非 2xx 抛 HTTPError 兼容旧调用方。"""
    code, obj = _request("GET", path, token=token, timeout=timeout, opener=opener)
    if code >= 300:
        raise urllib.error.HTTPError(
            API_BASE + path, code, f"HTTP {code}", None, None)
    return obj


def _load_gh_gate():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "gh_gate", os.path.join(root, "gates/gh-gate/gate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def send(method, path, payload=None, token=None, opener=None, gate=None):
    """写通道：先过 gh-gate gate_write 判定，拦截 raise GateBlocked
    且请求不发出；放行才发送，返回 (状态码, JSON 对象)。

    gate 可注入（测试用），默认动态加载 gates/gh-gate/gate.py。
    判定所需的只读实物经 fetch() 取，与写请求同一凭据通道。
    """
    method = (method or "").upper()
    if method not in WRITE_METHODS:
        raise ValueError(f"send 只许写方法 {WRITE_METHODS}：{method!r}")
    validate_path(path)
    if isinstance(payload, str):
        payload = json.loads(payload) if payload.strip() else None
    gh_gate = gate or _load_gh_gate()
    # gate_write 的 payload 契约是 JSON 字符串（与 CLI 入口一致）
    blocked = gh_gate.gate_write(
        method, path,
        json.dumps(payload, ensure_ascii=False) if payload is not None else None,
        lambda p: fetch(p, token=token, opener=opener))
    if blocked:
        raise GateBlocked(blocked)
    return _request(method, path, payload, token=token, opener=opener)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) not in (2, 3) or args[0].upper() not in ("GET",) + WRITE_METHODS:
        print(__doc__, file=sys.stderr)
        return 2
    method, path = args[0].upper(), args[1]
    payload = args[2] if len(args) == 3 else None
    token = fetch_token()
    try:
        if method == "GET":
            code, data = fetch(path, token=token)
            if code >= 300:
                print(f"gh-wrapper: HTTP {code} GET {path}", file=sys.stderr)
                return 1
        else:
            if not token:
                print("gh-wrapper: 写操作需要 GH_TOKEN/GITHUB_TOKEN 环境变量，"
                      "未设置不发送", file=sys.stderr)
                return 1
            code, data = send(method, path, payload, token=token)
            if code >= 300:
                print(f"gh-wrapper: HTTP {code} {method} {path}："
                      f"{json.dumps(data, ensure_ascii=False)[:500]}",
                      file=sys.stderr)
                return 1
    except GateBlocked as e:
        print(f"gh-wrapper: {e}", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"gh-wrapper: {e}", file=sys.stderr)
        return 2
    except (urllib.error.URLError, OSError) as e:
        print(f"gh-wrapper: 请求失败 {method} {path}：{e}", file=sys.stderr)
        return 1
    print(json.dumps(data, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
