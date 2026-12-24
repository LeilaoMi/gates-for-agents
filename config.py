"""通用配置加载：config.json（复制 config.example.json 填写）+ 环境变量覆盖。

所有个性化值（域名、仓名、名册、路径）只从这里读，仓里不带个人默认值。
环境变量：GATES_HOME（状态目录，默认 ~/.gates-for-agents）、
GATES_CONFIG（config.json 路径，默认仓库根 config.json）。
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
GATES_HOME = os.path.expanduser(os.environ.get("GATES_HOME", "~/.gates-for-agents"))


def load():
    path = os.environ.get("GATES_CONFIG", os.path.join(ROOT, "config.json"))
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    return {}


def state_path(*parts):
    return os.path.join(GATES_HOME, *parts)
