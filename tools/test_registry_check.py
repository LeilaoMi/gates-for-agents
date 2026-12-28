"""registry-check 对抗测试：畸形注册表不得假绿（2026-12-28 P0 审查 F1）。"""
import copy
import importlib.util
import json
import unittest

spec = importlib.util.spec_from_file_location(
    "registry_check", "tools/registry-check.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)
BASE = json.load(open("tools/registry.example.json"))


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


if __name__ == "__main__":
    unittest.main()
