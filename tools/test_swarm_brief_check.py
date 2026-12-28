import importlib.util, pathlib
spec = importlib.util.spec_from_file_location("sbc", pathlib.Path(__file__).parent / "swarm-brief-check.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
BASE = "\n".join(f"- {f}：" + ("main abc1234" if f=="基线 head" else "实值内容足够长") for f in m.REQUIRED)
for variant in ["见上", "ΤΒD", "[T](x)[B](x)[D](x)", "之后迁移生产数据库"]:
    text = BASE.replace("- 目标：实值内容足够长", f"- 目标：{variant}")
    assert m._placeholder_problems(text), variant
assert not m._placeholder_problems(BASE)
print("corpus ok")
