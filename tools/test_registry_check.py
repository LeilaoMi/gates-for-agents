"""registry-check 对抗测试：畸形注册表不得假绿（2026-12-28 P0 审查 F1）。"""
import copy
import importlib.util
import json
import unittest

import os
_HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "registry_check", os.path.join(_HERE, "registry-check.py"))
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
BASE = json.load(open(os.path.join(_HERE, "registry.example.json")))


def mutated(fn):
    reg = copy.deepcopy(BASE)
    fn(reg)
    return rc.check(reg)


class T(unittest.TestCase):
    def test_real_passes(self):
        self.assertEqual(rc.check(copy.deepcopy(BASE)), [])

    def test_circle_tier_dup_selfpost(self):
        self.assertTrue(mutated(lambda r: r["members"][0].update(circle="bench")))
        self.assertTrue(mutated(lambda r: r["members"][0].pop("circle")))
        self.assertTrue(mutated(lambda r: r["projects"][0].update(tier="T4")))
        self.assertTrue(mutated(lambda r: r["members"].append(dict(r["members"][0]))))
        self.assertTrue(mutated(lambda r: r["members"][0].update(self_post="false")))
        self.assertTrue(mutated(lambda r: r["members"].append("junk")))
        self.assertTrue(mutated(lambda r: r.update(members={})))
        self.assertTrue(mutated(lambda r: r["counts"].update(members=99)))

    def test_roster_xcheck(self):
        roster = "| 成员 | 圈层 |\n|---|---|\n" + "\n".join(
            f"| {m['name']} | " + {"core": "核心圈", "blackboard": "黑板圈", "bench": "备胎（不排班）",
                                   "observation": "观察位"}[m["circle"]] + " |"
            for m in BASE["members"]) + "\n"
        self.assertEqual(rc.check_roster(BASE, roster), [])
        bench = next(m["name"] for m in BASE["members"] if m["status"] == "bench")
        bad = roster.replace(f"| {bench} | 备胎（不排班） |", f"| {bench} | 核心圈 |")
        self.assertTrue(rc.check_roster(BASE, bad))


    def test_each_guard_named(self):
        cases = [
            (lambda r: r["counts"].update(projects=True), "counts.projects"),
            (lambda r: r["counts"].update(T1=True), "counts.T1"),
            (lambda r: r["counts"].update(members=True), "counts.members"),
            (lambda r: r["members"].append(dict(r["members"][0])), "重名"),
            (lambda r: r["projects"].append(dict(r["projects"][0])), "重复"),
            (lambda r: r["members"][-1].update(circle="core"), "circle"),
            (lambda r: r["members"][0].update(self_post="false"), "self_post"),
            (lambda r: r["members"][0].update(status="retired"), "status"),
            (lambda r: r["projects"][0].update(watching=False), "Watching"),
            (lambda r: r["backup_compute"][0].update(status="formal"), "备用算力"),
            (lambda r: r["projects"][0].update(repo="a/b/c"), "结构非法"),
        ]
        for fn, needle in cases:
            fails = mutated(fn)
            self.assertTrue(any(needle in f for f in fails), (needle, fails))
        roster = "| 成员 | 圈层 |\n|---|---|\n| ghost | 幽灵 |\n"
        self.assertTrue(any("圈层非法" in f for f in rc.check_roster(BASE, roster)))
        dup = "| 成员 | 圈层 |\n|---|---|\n| agent-a | 黑板圈 |\n| agent-a | 核心圈 |\n"
        self.assertTrue(any("重复行" in f for f in rc.check_roster(BASE, dup)))


if __name__ == "__main__":
    unittest.main()
