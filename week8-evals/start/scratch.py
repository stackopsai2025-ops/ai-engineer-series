from evals import find_regressions

before = {"a": True, "b": True, "c": False}
after = {"a": True, "b": False, "c": True, "d": False}
print(find_regressions(before, after))