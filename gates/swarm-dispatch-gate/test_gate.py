"""swarm-dispatch-gate 对抗测试：合规简报+自贴成员放行，
贴回路径与注册表自贴能力对不上/未知成员/简报缺字段拦截。
注册表与配置用临时合成值，简报检查器用仓内 tools/。"""
import json
import os
import subprocess
import sys
import tempfile
import datetime
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIELDS = ["标签", "任务 ID", "分级", "路由卡-契约变化", "路由卡-独立切片",
          "路由卡-共享状态冲突", "路由卡-爆炸半径", "名单", "基线 head",
          "目标", "范围与不做", "完成标准", "深度必查", "状态表", "额度快照",
          "首轮锁定", "证据格式", "阅读游标", "价值验证日期", "脱敏确认"]

UNK = {"provider": "unknown", "model": "unknown", "quota_pool": "unknown", "evidence": "未核实", "checked": "2026-12-28"}


def brief(route):
    values = {"额度快照": "agent-a 可用，agent-b 可用，agent-c 可用，backup-cli-1 可用，重置 2026-12-29 08:00 北京时间，"
                          "核查 " + (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") + " 北京时间，来源 额度页", "基线 head": "main abc1234"}
    lines = [f"- {f}：{values.get(f, '示例值')}" for f in FIELDS]
    lines.append(f"- 结论贴回路径：{route}，先贴原话、调度者判断在后")
    lines += ["", "## 严重度定义", "- 阻塞：示例", "", "## 固定检查",
              "- 假绿：示例"]
    return "\n".join(lines) + "\n"


class T(unittest.TestCase):
    def run_gate(self, d, brief_text, members, registry_obj=None,
                 brief_path=None, registry_path=None, extra=()):
        registry = registry_path or os.path.join(d, "registry.json")
        if registry_path is None:
            with open(registry, "w", encoding="utf-8") as f:
                json.dump(registry_obj if registry_obj is not None else {
                    "members": [
                        {"name": "agent-a", "self_post": True, "status": "formal", "lineage": UNK},
                        {"name": "agent-c", "self_post": False, "status": "formal", "lineage": UNK}],
                    "backup_compute": [{"name": "backup-cli-1", "status": "backup", "lineage": UNK}]}, f)
        checker = os.path.join(ROOT, "tools", "swarm-brief-check.py")
        config = os.path.join(d, "config.json")
        with open(config, "w", encoding="utf-8") as f:
            json.dump({"brief_check_file": checker,
                       "registry_file": registry}, f)
        brief_file = brief_path or os.path.join(d, "brief.md")
        if brief_path is None:
            with open(brief_file, "w", encoding="utf-8") as f:
                f.write(brief_text)
        env = dict(os.environ, GATES_CONFIG=config,
                   GATES_REGISTRY=registry, SWARM_BRIEF_CHECK=checker)
        return subprocess.run(
            [sys.executable, os.path.join(HERE, "gate.py"), brief_file,
             "--members", members, *extra],
            capture_output=True, text=True, env=env, timeout=10)

    def test_dispatch_cases(self):
        with tempfile.TemporaryDirectory() as d:
            # 能自贴成员 + 自贴原话：放行
            r = self.run_gate(d, brief("自贴原话"), "agent-a")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("PASS", r.stdout)
            # 能自贴却走代贴：拦截
            r = self.run_gate(d, brief("代贴原话"), "agent-a")
            self.assertEqual(r.returncode, 1)
            self.assertIn("能自贴", r.stdout)
            # 不能自贴却写自贴：拦截；写代贴放行
            r = self.run_gate(d, brief("自贴原话"), "agent-c")
            self.assertEqual(r.returncode, 1)
            self.assertIn("不能自贴", r.stdout)
            r = self.run_gate(d, brief("代贴原话"), "backup-cli-1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # 未知成员拦截
            r = self.run_gate(d, brief("自贴原话"), "agent-unknown")
            self.assertEqual(r.returncode, 1)
            self.assertIn("不在注册表", r.stdout)
            # 简报缺字段拦截
            r = self.run_gate(d, "只有一句话\n", "agent-a")
            self.assertEqual(r.returncode, 1)
            self.assertIn("派活门拦下", r.stdout)
            # 混合名单两种都肯定写明：放行
            r = self.run_gate(d, brief("自贴原话+代贴原话"),
                              "agent-a,agent-c")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_negated_route_and_empty_members(self):
        with tempfile.TemporaryDirectory() as d:
            # 否定句不算肯定：能自贴成员被「不走自贴原话」拦下
            r = self.run_gate(d, brief("不走自贴原话，走代贴原话"),
                              "agent-a")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("能自贴", r.stdout)
            # 同一句对不能自贴成员是肯定代贴：放行
            r = self.run_gate(d, brief("不走自贴原话，走代贴原话"),
                              "agent-c")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # 反向否定：禁止代贴、走自贴
            r = self.run_gate(d, brief("禁止代贴原话，走自贴原话"),
                              "agent-a")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = self.run_gate(d, brief("禁止代贴原话，走自贴原话"),
                              "agent-c")
            self.assertEqual(r.returncode, 1)
            # 后置否定同样不算肯定
            r = self.run_gate(d, brief("自贴原话不走，走代贴原话"),
                              "agent-a")
            self.assertEqual(r.returncode, 1)
            # 空名单参数错误退出 2，不静默 PASS
            for members in ("", ",,,", " , "):
                r = self.run_gate(d, brief("自贴原话"), members)
                self.assertEqual(r.returncode, 2, members)
                self.assertNotIn("PASS", r.stdout)

    def test_negation_wordlist_and_suffix_false_positive(self):
        with tempfile.TemporaryDirectory() as d:
            # 否定词表补全：不是/无需/无须/不必/不需要 否定自贴，
            # 能自贴成员一律拦下；同一句对不能自贴成员肯定代贴放行
            for neg in ("不是", "无需", "无须", "不必", "不需要"):
                route = f"{neg}自贴原话，走代贴原话"
                r = self.run_gate(d, brief(route), "agent-a")
                self.assertEqual(r.returncode, 1, route)
                self.assertIn("能自贴", r.stdout)
                r = self.run_gate(d, brief(route), "agent-c")
                self.assertEqual(r.returncode, 0, route)
            # 回修误报：否定词管辖改写而非路径本身，肯定代贴不许误拦
            for route in ("走代贴原话不得改写原文",
                          "走代贴原话不许改写原文",
                          "代贴原话禁止改写原文",
                          "代贴原话不要改写原文"):
                r = self.run_gate(d, brief(route), "agent-c")
                self.assertEqual(r.returncode, 0,
                                 route + r.stdout + r.stderr)
            # 后置否定直接管辖路径本身仍算否定，不许因收紧而放行
            for route in ("自贴原话不走，走代贴原话",
                          "自贴原话不得使用，走代贴原话",
                          "自贴原话无需，走代贴原话",
                          "自贴原话被取消，走代贴原话"):
                r = self.run_gate(d, brief(route), "agent-a")
                self.assertEqual(r.returncode, 1, route)

    def test_negation_adjacency_and_suffix_words(self):
        with tempfile.TemporaryDirectory() as d:
            # 前缀否定补全：勿/请勿/不/不要走/禁止使用 紧邻路径词，
            # 能自贴成员一律拦下
            for route in ("勿自贴原话，走代贴原话",
                          "请勿自贴原话，走代贴原话",
                          "不自贴原话，走代贴原话",
                          "不要走自贴原话，走代贴原话",
                          "禁止使用自贴原话，走代贴原话",
                          "勿采用自贴原话，走代贴原话",
                          "不要再走自贴原话，走代贴原话"):
                r = self.run_gate(d, brief(route), "agent-a")
                self.assertEqual(r.returncode, 1, route)
                self.assertIn("能自贴", r.stdout)
            # 后置否定补全：不采用/不使用/勿用/不要 直接管辖路径
            for route in ("自贴原话不采用，走代贴原话",
                          "自贴原话不使用，走代贴原话",
                          "自贴原话勿用，走代贴原话",
                          "自贴原话不要，走代贴原话",
                          "自贴原话不走了，走代贴原话"):
                r = self.run_gate(d, brief(route), "agent-a")
                self.assertEqual(r.returncode, 1, route)
            # 否定词须紧邻路径词：无需管辖犹豫、不否定自贴，不误拦
            for route, member in (
                    ("无需犹豫直接自贴原话", "agent-a"),
                    ("不必犹豫直接自贴原话", "agent-a"),
                    ("无需犹豫直接代贴原话", "agent-c")):
                r = self.run_gate(d, brief(route), member)
                self.assertEqual(r.returncode, 0,
                                 route + r.stdout + r.stderr)

    def test_negation_wordlist_round4(self):
        with tempfile.TemporaryDirectory() as d:
            # 第四轮残留：紧邻否定词补全，能自贴成员一律拦下，
            # 同一句对不能自贴成员肯定代贴放行
            for route in ("严禁自贴原话，走代贴原话",
                          "不准自贴原话，走代贴原话",
                          "不应该自贴原话，走代贴原话",
                          "不要写自贴原话，走代贴原话",
                          "莫要自贴原话，走代贴原话",
                          "切莫自贴原话，走代贴原话",
                          "不通过自贴原话，走代贴原话",
                          "自贴原话不作数，走代贴原话"):
                r = self.run_gate(d, brief(route), "agent-a")
                self.assertEqual(r.returncode, 1, route)
                self.assertIn("能自贴", r.stdout)
                r = self.run_gate(d, brief(route), "agent-c")
                self.assertEqual(r.returncode, 0,
                                 route + r.stdout + r.stderr)
            # 肯定句不误拦：否定词管辖犹豫/改写而非路径本身
            for route, member in (
                    ("无需犹豫直接自贴原话", "agent-a"),
                    ("不应该犹豫直接自贴原话", "agent-a"),
                    ("严禁改写原文直接自贴原话", "agent-a"),
                    ("代贴原话严禁改写原文", "agent-c"),
                    ("走代贴原话不得改写原文", "agent-c")):
                r = self.run_gate(d, brief(route), member)
                self.assertEqual(r.returncode, 0,
                                 route + r.stdout + r.stderr)

    def test_registry_type_confusion(self):
        with tempfile.TemporaryDirectory() as d:
            bad_registries = [
                [],  # 注册表非对象
                {"members": [{"name": "agent-a"}]},  # 缺 self_post
                {"members": [{"name": "agent-a", "self_post": "false"}]},
                {"members": [{"name": "agent-a", "self_post": 1}]},
                {"members": "agent-a"},
                {"members": [{"self_post": True}]},
                {"members": [{"name": "agent-a", "self_post": True}],
                 "backup_compute": [{"name": "agent-a"}]},  # 重复登记
            ]
            for reg in bad_registries:
                r = self.run_gate(d, brief("自贴原话"), "agent-a",
                                  registry_obj=reg)
                self.assertEqual(r.returncode, 2, reg)
                self.assertNotIn("Traceback", r.stderr)
                self.assertNotIn("PASS", r.stdout)

    def test_fifo_and_non_utf8(self):
        with tempfile.TemporaryDirectory() as d:
            fifo = os.path.join(d, "fifo")
            os.mkfifo(fifo)
            # 简报为 FIFO：退出 2 不挂死
            r = self.run_gate(d, "", "agent-a", brief_path=fifo)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            # 注册表为 FIFO：退出 2 不挂死
            r = self.run_gate(d, brief("自贴原话"), "agent-a",
                              registry_path=fifo)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
            # 非 UTF-8 简报：退出 2 无回溯
            bad = os.path.join(d, "bad.md")
            with open(bad, "wb") as f:
                f.write(b"\xff\xfe")
            r = self.run_gate(d, "", "agent-a", brief_path=bad)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)


class DefaultConfigPath(unittest.TestCase):
    def test_example_config_paths_resolve(self):
        # 不注入 SWARM_BRIEF_CHECK/GATES_REGISTRY，走 config.example.json 默认路径
        root = os.path.dirname(os.path.dirname(HERE))
        env = {k: v for k, v in os.environ.items()
               if k not in ("SWARM_BRIEF_CHECK", "GATES_REGISTRY")}
        env["GATES_CONFIG"] = os.path.join(root, "config.example.json")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("标签：x\n"); brief = f.name
        r = subprocess.run([sys.executable, os.path.join(HERE, "gate.py"),
                            brief, "--members", "alice"],
                           capture_output=True, text=True, env=env, cwd="/tmp")
        self.assertNotIn("Traceback", r.stderr)
        self.assertNotIn("检查器不存在", r.stderr)
        self.assertNotIn("注册表读不了", r.stderr)


class TLineage(unittest.TestCase):
    def test_lineage_cases(self):
        lin = lambda p, m, q: {"provider": p, "model": m, "quota_pool": q, "evidence": "test" if p != "unknown" else "未核实", "checked": "2026-12-28"}
        reg = {"dispatcher": {"name": "boss",
                              "lineage": lin("Meta", "Muse Spark", "pool-a")},
               "members": [
                   {"name": "agent-a", "self_post": True, "status": "formal",
                    "lineage": lin("OpenAI", "GPT-6 Luna", "pool-b")},
                   {"name": "agent-b", "self_post": True, "status": "formal",
                    "lineage": lin(" openai ", "gpt 6 luna", "pool-c")},
                   {"name": "agent-c", "self_post": False, "status": "formal",
                    "lineage": lin("unknown", "unknown", "unknown")}],
               "backup_compute": [{"name": "backup-cli-1", "status": "backup", "lineage": UNK}]}
        with tempfile.TemporaryDirectory() as d:
            t = T()
            # 同血统变形同判拦截
            r = t.run_gate(d, brief("自贴原话"), "agent-b",
                           registry_obj=reg, extra=("--author", "agent-a"))
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("同血统", r.stdout)
            # unknown 明示未证多样，require-diverse 拦
            r = t.run_gate(d, brief("代贴原话"), "agent-c",
                           registry_obj=reg, extra=("--author", "boss"))
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn("未证多样", r.stdout)
            r = t.run_gate(d, brief("代贴原话"), "agent-c",
                           registry_obj=reg,
                           extra=("--author", "boss", "--require-diverse"))
            self.assertEqual(r.returncode, 1, r.stdout)
            # 已知异血统过 require-diverse；自审拦
            r = t.run_gate(d, brief("自贴原话"), "agent-a",
                           registry_obj=reg,
                           extra=("--author", "boss", "--require-diverse"))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = t.run_gate(d, brief("自贴原话"), "agent-a",
                           registry_obj=reg, extra=("--author", "agent-a"))
            self.assertEqual(r.returncode, 1, r.stdout)
            # lineage 畸形 exit 2
            bad = json.loads(json.dumps(reg))
            bad["members"][0]["lineage"] = {"provider": 123}
            r = t.run_gate(d, brief("自贴原话"), "agent-a",
                           registry_obj=bad, extra=("--author", "boss"))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


class TQuotaSnapshot(unittest.TestCase):
    def run_gate(self, d, brief_text, members):
        return T().run_gate(d, brief_text, members)

    def test_quota_required_exhausted_and_continuation(self):
        with tempfile.TemporaryDirectory() as d:
            good = brief("自贴原话")
            no_quota = "\n".join(
                l for l in good.splitlines()
                if not l.startswith("- 额度快照")) + "\n"
            r = self.run_gate(d, no_quota, "agent-a")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            exhausted = good.replace("agent-a 可用", "agent-a 耗尽")
            r = self.run_gate(d, exhausted, "agent-a")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            missing_member = good.replace("agent-c 可用，", "")
            r = self.run_gate(d, missing_member, "agent-c")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


class TMemberStatus(unittest.TestCase):
    def reg(self):
        return {"members": [
                    {"name": "agent-a", "self_post": True, "status": "formal", "lineage": UNK},
                    {"name": "agent-b", "self_post": True, "status": "bench", "lineage": UNK},
                    {"name": "agent-c", "self_post": True, "status": "observation", "lineage": UNK}],
                "backup_compute": [{"name": "backup-cli-1", "status": "backup", "lineage": UNK}]}

    def test_bench_observation_blocked_allow_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            t = T()
            for name in ("agent-b", "agent-c", "agent-a,agent-b"):
                r = t.run_gate(d, brief("自贴原话"), name, registry_obj=self.reg())
                self.assertEqual(r.returncode, 1, (name, r.stdout))
                self.assertIn("默认不派", r.stdout)
            r = t.run_gate(d, brief("自贴原话"), "agent-b",
                           registry_obj=self.reg(), extra=("--allow-nonformal",))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("放行非正式 ['agent-b']", r.stdout)
            r = t.run_gate(d, brief("代贴原话"), "backup-cli-1",
                           registry_obj=self.reg())
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_malformed_status_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            t = T()
            for bad in (None, "", "Formal", " formal", "retired", 1, True):
                reg = self.reg()
                if bad is None:
                    del reg["members"][0]["status"]
                else:
                    reg["members"][0]["status"] = bad
                r = t.run_gate(d, brief("自贴原话"), "agent-a", registry_obj=reg)
                self.assertEqual(r.returncode, 2, (bad, r.stdout + r.stderr))
                self.assertNotIn("PASS", r.stdout)
            reg = self.reg()
            reg["backup_compute"][0]["status"] = "formal"
            r = t.run_gate(d, brief("自贴原话"), "agent-a", registry_obj=reg)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


    def test_dispatcher_status_and_placeholder_brief(self):
        with tempfile.TemporaryDirectory() as d:
            t = T()
            reg = self.reg()
            reg["dispatcher"] = {"name": "boss", "status": "whatever", "lineage": UNK}
            r = t.run_gate(d, brief("自贴原话"), "agent-a", registry_obj=reg)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            bad = brief("自贴原话").replace("- 目标：示例值", "- 目标：待填")
            r = t.run_gate(d, bad, "agent-a", registry_obj=self.reg())
            self.assertEqual(r.returncode, 1, r.stdout)
            bad = brief("自贴原话").replace("- 基线 head：main abc1234", "- 基线 head：main")
            r = t.run_gate(d, bad, "agent-a", registry_obj=self.reg())
            self.assertEqual(r.returncode, 1, r.stdout)
            bad = brief("自贴原话").replace("- 状态表：示例值", "- 状态表：TBD")
            r = t.run_gate(d, bad, "agent-a", registry_obj=self.reg())
            self.assertEqual(r.returncode, 1, r.stdout)


    def test_placeholder_corpus(self):
        variants = ["待填", "待填写", "（待填）", "[待填]", "【待填】", '"待填"',
                    "「待填」", "TBD", "ｔｂｄ", "T\u2060BD", "T\ufe0fBD",
                    "未知/待补", "NA", "–", "（TBD）", "待填：说明", "见（TBD）", "待補",
                    "T&#x200b;BD", "T%42D", "ТBD", "待-填", "T/B/D", "稍后补充",
                    "见附件", "${target}", "TBC", "**TBD**"]
        with tempfile.TemporaryDirectory() as d:
            t = T()
            for v in variants:
                bad = brief("自贴原话").replace("- 目标：示例值", f"- 目标：{v}")
                r = t.run_gate(d, bad, "agent-a", registry_obj=self.reg())
                self.assertEqual(r.returncode, 1, (v, r.stdout))


if __name__ == "__main__":
    unittest.main()
