import importlib.util, pathlib
spec = importlib.util.spec_from_file_location("sbc", pathlib.Path(__file__).parent / "swarm-brief-check.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
BASE = "\n".join(f"- {f}：" + ("main abc1234" if f=="基线 head" else "实值内容足够长") for f in m.REQUIRED)
for variant in ["见上", "ΤΒD", "[T](x)[B](x)[D](x)", "之后迁移生产数据库"]:
    text = BASE.replace("- 目标：实值内容足够长", f"- 目标：{variant}")
    assert m._placeholder_problems(text), variant
assert not m._placeholder_problems(BASE)
print("corpus ok")
enc = "见上"
for _ in range(51):
    enc = enc.replace("%", "%25") if "%" in enc else "%54BD"
assert m._placeholder_problems(BASE.replace("- 目标：实值内容足够长", f"- 目标：{enc}"))
scope = BASE + "\n## 范围与不做\nS1 只改 README，\n本轮之后，迁移生产数据库；\n"
assert any("续行" in x for x in m.check(scope))
print("corpus2 ok")
assert any("占位" in x for x in m.check(BASE.replace("- 目标：实值内容足够长", "- 目标：见上")))
print("corpus3 ok")
