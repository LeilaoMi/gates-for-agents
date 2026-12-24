#!/usr/bin/env python3
"""通用配置加载：config.json（复制 config.example.json 填写）。

所有个性化值（域名、仓名、名册、路径、阈值）只从这里读，仓里不带个人默认值。
fail-closed：配置文件缺失、JSON 损坏、必填键缺失/为空一律 raise SystemExit
明确报错，绝不静默返回空配置让各门按空名单放行。

环境变量：GATES_HOME（状态目录，默认 ~/.gates-for-agents）、
GATES_CONFIG（config.json 路径，默认仓库根 config.json）。

用法：
    cfg = load()                                   # 无参兼容，但缺文件报错
    cfg = load(required=["blackboard_repo", "roster.total"])  # 点号查嵌套键
    cfg = load_optional()                          # 可选键门用：缺文件返回 {}
                                                   # 文件在但损坏仍 fail-closed，
                                                   # 调用方 cfg.get(键, 默认值)
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
GATES_HOME = os.path.expanduser(os.environ.get("GATES_HOME", "~/.gates-for-agents"))


def config_path():
    return os.environ.get("GATES_CONFIG", os.path.join(ROOT, "config.json"))


def _lookup(cfg, dotted):
    cur = cfg
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True


def _is_empty(value):
    return value is None or value == "" or value == [] or value == {}


def load(required=None):
    """读 config.json；缺文件/坏 JSON/缺必填键 raise SystemExit（fail-closed）。"""
    path = config_path()
    if not os.path.isfile(path):
        raise SystemExit(
            f"gates config 拦截：配置文件不存在 {path}。"
            "先复制仓库根 config.example.json 为 config.json 并填自己的值"
            "（或设 GATES_CONFIG 指向配置文件），无配置不放行。")
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise SystemExit(f"gates config 拦截：配置文件读不了/JSON 损坏 {path}：{e}")
    if not isinstance(cfg, dict):
        raise SystemExit(f"gates config 拦截：配置文件须是 JSON 对象 {path}")
    missing = []
    for key in required or []:
        value, found = _lookup(cfg, key)
        if not found or _is_empty(value):
            missing.append(key)
    if missing:
        raise SystemExit(
            f"gates config 拦截：配置文件 {path} 缺必填键 {missing}，"
            "对照 config.example.json 补齐，无配置不放行。")
    return cfg


def state_path(*parts):
    return os.path.join(GATES_HOME, *parts)


def resolve(path):
    """相对路径按仓库根解析，绝对路径原样。"""
    if os.path.isabs(path):
        return path
    return os.path.join(ROOT, path)


def load_optional():
    """可选配置：文件不存在返回 {}（调用方用 cfg.get 带默认值）；
    文件存在但读不了/JSON 损坏/不是对象仍 fail-closed 报错，
    不静默按默认放行——配置写坏了要让人知道。"""
    if not os.path.isfile(config_path()):
        return {}
    return load()
