#!/usr/bin/env python3
"""GitHub 只读包装器示例：供 GH_WRAPPER 指向，满足 gate-escape-audit
对包装器的契约——`GET <path>` 并把响应 JSON 打到 stdout。

用法：
    GH_WRAPPER="python3 tools/gh-wrapper.example.py" \
        python3 gates/gate-escape-audit/gate.py ...
    python3 tools/gh-wrapper.example.py GET /repos/example/repo/pulls/1

凭据须自备，本文件不含任何凭据、也不落盘保存凭据：
- 默认从环境变量 GH_TOKEN（或 GITHUB_TOKEN）读令牌，只在请求头里用；
  令牌怎么注入环境（密钥管理器、连接器代用、CI secret）由你自己的
  通道负责，不要把令牌写进本文件或提交进仓库。
- 没有令牌也能跑（匿名只读，限流更紧、私有仓读不到）；需要别的
  凭据通道时改 fetch_token() 一处即可，契约不变。

只做只读 GET，主机固定 api.github.com，path 只许站内路径
（以 / 开头、无 scheme/host、无 .. 段），防被当成任意 URL 抓取器。
退出码：0 成功（stdout 为 JSON）；1 请求失败（HTTP 错误/网络错误，
原因写 stderr）；2 用法错误。
"""
import json
import os
import sys
import urllib.error
import urllib.request

API_BASE = "https://api.github.com"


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


def get_json(path, token=None, timeout=30):
    """GET api.github.com<path>，返回解析后的 JSON 对象。"""
    url = API_BASE + validate_path(path)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "gates-for-agents-gh-wrapper-example",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) != 2 or args[0] != "GET":
        print(__doc__, file=sys.stderr)
        return 2
    try:
        data = get_json(args[1], token=fetch_token())
    except ValueError as e:
        print(f"gh-wrapper: {e}", file=sys.stderr)
        return 2
    except urllib.error.HTTPError as e:
        print(f"gh-wrapper: HTTP {e.code} GET {args[1]}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"gh-wrapper: 请求失败 GET {args[1]}：{e}", file=sys.stderr)
        return 1
    print(json.dumps(data, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
