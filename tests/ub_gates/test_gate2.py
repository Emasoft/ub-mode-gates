"""Tests of gate 2 of the UB gates."""

import pytest

from scripts.ub_gates import gate2, toolside, verdict

PASS = verdict.PASS
FAIL = verdict.FAIL
INC = verdict.INCOMPLETE
NA = verdict.NOT_APPLICABLE
BAD = "helper output is not a duplicates result"


def summ(entries: int = 2, below: int = 1) -> dict:
    return {"entries": entries, "below": below}


def side(file: str, start: int, end: int) -> dict:
    return {"file": file, "start_line": start, "end_line": end}


def pair(left: tuple, right: tuple, score=1.0) -> dict:
    return {"score": score, "left": side(*left), "right": side(*right)}


def result(files: dict, pairs=(), warnings=()) -> dict:
    return {"files": files, "warnings": list(warnings), "pairs": list(pairs)}


def plan(scan, left_out=()) -> dict:
    return {"scan": list(scan), "left_out": list(left_out)}


def fe(status: str, entries, below, pairs=()) -> dict:
    return {"status": status, "entries": entries, "below": below, "pairs": list(pairs)}


def want(status: str, reasons, files: dict, scanned: int, left_out=(), other=()) -> dict:
    details = {"files": files, "scanned": scanned, "left_out": list(left_out), "other_pairs": list(other)}
    return {"status": status, "reasons": list(reasons), "details": details}


# ---- selection ----


def test_selection_mixed_sorted_without_repeats():
    got = gate2.selection(["b.py", "a.py", "x.ts", "b.py"], ["c.py", "a.py", "n.txt", "x.ts", "n.txt", "c.py"])
    assert got == {"scan": ["a.py", "b.py", "c.py"], "left_out": ["n.txt", "x.ts"]}


def test_selection_suffix_must_be_exactly_py():
    names = [".py", "a.PY", "a.pyi", "a.ts", "a"]
    got = gate2.selection(names, ["dir/q.py", *names])
    assert got == {"scan": ["dir/q.py"], "left_out": [".py", "a", "a.PY", "a.pyi", "a.ts"]}


def test_selection_changed_python_is_scanned_not_left_out():
    assert gate2.selection(["a.py"], []) == {"scan": ["a.py"], "left_out": []}


def test_selection_changed_non_python_is_in_neither_list():
    assert gate2.selection(["only.ts"], []) == {"scan": [], "left_out": []}


def test_selection_empty():
    assert gate2.selection([], []) == {"scan": [], "left_out": []}


# ---- decide: clean outcomes ----


def test_clean_pass_with_exact_details():
    got = gate2.decide(["a.py"], plan(["a.py", "b.py"], ["n.txt"]), result({"a.py": summ(2, 1), "b.py": summ(3, 0)}))
    assert got == want(PASS, [], {"a.py": fe(PASS, 2, 1)}, 2, ["n.txt"])


@pytest.mark.parametrize(
    "entries, below, status",
    [(0, 0, NA), (0, 2, PASS), (1, 0, PASS)],
)
def test_summary_equal_to_nothing_is_not_applicable(entries, below, status):
    got = gate2.decide(["a.py"], plan(["a.py"]), result({"a.py": summ(entries, below)}))
    assert got == want(status, [], {"a.py": fe(status, entries, below)}, 1)


def test_nothing_constant_is_zero_zero():
    assert gate2.NOTHING == {"entries": 0, "below": 0}
    assert gate2.PYTHON_SUFFIX == ".py"
    assert gate2.BAD_RESULT == BAD


def test_not_applicable_and_pass_give_pass():
    files = {"a.py": summ(0, 0), "b.py": summ(2, 1)}
    got = gate2.decide(["a.py", "b.py"], plan(["a.py", "b.py"]), result(files))
    assert got == want(PASS, [], {"a.py": fe(NA, 0, 0), "b.py": fe(PASS, 2, 1)}, 2)


def test_two_not_applicable_give_not_applicable():
    files = {"a.py": summ(0, 0), "b.py": summ(0, 0)}
    got = gate2.decide(["a.py", "b.py"], plan(["a.py", "b.py"]), result(files))
    assert got == want(NA, [], {"a.py": fe(NA, 0, 0), "b.py": fe(NA, 0, 0)}, 2)


def test_no_changed_files_is_incomplete():
    assert gate2.decide([], plan([]), result({})) == want(INC, [], {}, 0)


# ---- decide: pairs ----


def test_pair_inside_one_changed_file_fails():
    p = pair(("a.py", 3, 8), ("a.py", 20, 30), 1.0)
    got = gate2.decide(["a.py"], plan(["a.py"]), result({"a.py": summ()}, [p]))
    reason = "a.py:3-8 and a.py:20-30 are duplicates at 1.0"
    assert got == want(FAIL, [reason], {"a.py": fe(FAIL, 2, 1, [p])}, 1)


@pytest.mark.parametrize("score, text", [(0.8, "0.8"), (0.0, "0.0"), (1, "1")])
def test_every_pair_counts_whatever_its_score(score, text):
    p = pair(("a.py", 1, 5), ("b.py", 7, 12), score)
    got = gate2.decide(["a.py"], plan(["a.py", "b.py"]), result({"a.py": summ(), "b.py": summ()}, [p]))
    reason = f"a.py:1-5 and b.py:7-12 are duplicates at {text}"
    assert got == want(FAIL, [reason], {"a.py": fe(FAIL, 2, 1, [p])}, 2)


def test_changed_file_on_the_left_only_fails():
    p = pair(("a.py", 1, 5), ("b.py", 7, 12), 0.9)
    got = gate2.decide(["a.py"], plan(["a.py", "b.py"]), result({"a.py": summ(), "b.py": summ()}, [p]))
    reason = "a.py:1-5 and b.py:7-12 are duplicates at 0.9"
    assert got == want(FAIL, [reason], {"a.py": fe(FAIL, 2, 1, [p])}, 2)


def test_changed_file_on_the_right_only_fails():
    p = pair(("b.py", 7, 12), ("a.py", 1, 5), 0.9)
    got = gate2.decide(["a.py"], plan(["a.py", "b.py"]), result({"a.py": summ(), "b.py": summ()}, [p]))
    reason = "b.py:7-12 and a.py:1-5 are duplicates at 0.9"
    assert got == want(FAIL, [reason], {"a.py": fe(FAIL, 2, 1, [p])}, 2)


def test_pair_between_unchanged_files_is_only_listed():
    p = pair(("b.py", 1, 5), ("c.py", 7, 12), 0.9)
    files = {"a.py": summ(), "b.py": summ(), "c.py": summ()}
    got = gate2.decide(["a.py"], plan(["a.py", "b.py", "c.py"]), result(files, [p]))
    assert got == want(PASS, [], {"a.py": fe(PASS, 2, 1)}, 3, other=[p])


def test_pair_between_two_changed_files_gives_one_reason():
    p = pair(("a.py", 1, 5), ("b.py", 7, 12), 0.95)
    got = gate2.decide(["a.py", "b.py"], plan(["a.py", "b.py"]), result({"a.py": summ(), "b.py": summ()}, [p]))
    reason = "a.py:1-5 and b.py:7-12 are duplicates at 0.95"
    files = {"a.py": fe(FAIL, 2, 1, [p]), "b.py": fe(FAIL, 2, 1, [p])}
    assert got == want(FAIL, [reason], files, 2)


def test_two_pairs_on_one_changed_file_keep_result_order():
    p1 = pair(("a.py", 1, 5), ("b.py", 7, 12), 0.9)
    p0 = pair(("b.py", 20, 25), ("c.py", 30, 35), 0.85)
    p2 = pair(("c.py", 40, 45), ("a.py", 50, 55), 0.8)
    files = {"a.py": summ(), "b.py": summ(), "c.py": summ()}
    got = gate2.decide(["a.py"], plan(["a.py", "b.py", "c.py"]), result(files, [p1, p0, p2]))
    reasons = ["a.py:1-5 and b.py:7-12 are duplicates at 0.9", "c.py:40-45 and a.py:50-55 are duplicates at 0.8"]
    assert got == want(FAIL, reasons, {"a.py": fe(FAIL, 2, 1, [p1, p2])}, 3, other=[p0])


# ---- decide: evidence reasons ----

ALONE = [
    ("warning", plan(["a.py"]), result({"a.py": summ()}, warnings=["w1"]), ["dryer warning: w1"], 1),
    ("missing", plan(["a.py", "b.py"]), result({"a.py": summ()}), ["b.py: no scan summary"], 2),
    (
        "extra",
        plan(["a.py"]),
        result({"a.py": summ(), "z.py": summ()}),
        ["z.py: scanned but not asked for"],
        1,
    ),
    (
        "unknown",
        plan(["a.py", "b.py"]),
        result({"a.py": summ(), "b.py": None}),
        ["b.py: dryer knows no language"],
        2,
    ),
]


@pytest.mark.parametrize("name, the_plan, the_result, reasons, scanned", ALONE, ids=[c[0] for c in ALONE])
def test_each_evidence_kind_alone_makes_the_file_incomplete(name, the_plan, the_result, reasons, scanned):
    got = gate2.decide(["a.py"], the_plan, the_result)
    assert got == want(INC, reasons, {"a.py": fe(INC, 2, 1)}, scanned)


def test_changed_file_not_scanned_is_incomplete():
    got = gate2.decide(["a.py"], plan(["b.py"]), result({"b.py": summ()}))
    assert got == want(INC, ["a.py: not scanned"], {"a.py": fe(INC, None, None)}, 1)


def test_all_five_evidence_kinds_come_in_order():
    the_plan = plan(["m2.py", "m1.py", "n2.py", "n1.py", "ok.py"])
    files = {"ok.py": summ(), "n2.py": None, "n1.py": None, "x2.py": summ(), "x1.py": summ()}
    got = gate2.decide(["z.py", "y.py"], the_plan, result(files, warnings=["w1", "w2"]))
    reasons = [
        "dryer warning: w1",
        "dryer warning: w2",
        "m2.py: no scan summary",
        "m1.py: no scan summary",
        "x1.py: scanned but not asked for",
        "x2.py: scanned but not asked for",
        "n2.py: dryer knows no language",
        "n1.py: dryer knows no language",
        "z.py: not scanned",
        "y.py: not scanned",
    ]
    shown = {"z.py": fe(INC, None, None), "y.py": fe(INC, None, None)}
    assert got == want(INC, reasons, shown, 5)


def test_evidence_beats_an_empty_summary():
    got = gate2.decide(["a.py"], plan(["a.py"]), result({"a.py": summ(0, 0)}, warnings=["w"]))
    assert got == want(INC, ["dryer warning: w"], {"a.py": fe(INC, 0, 0)}, 1)


def test_pair_and_evidence_give_fail_reason_then_evidence_reason():
    p = pair(("a.py", 1, 5), ("b.py", 7, 12), 0.9)
    got = gate2.decide(["a.py"], plan(["a.py", "b.py"]), result({"a.py": summ(), "b.py": summ()}, [p], ["w"]))
    reasons = ["a.py:1-5 and b.py:7-12 are duplicates at 0.9", "dryer warning: w"]
    assert got == want(FAIL, reasons, {"a.py": fe(FAIL, 2, 1, [p])}, 2)


def test_untouched_changed_file_is_incomplete_when_another_is_failed_and_a_warning_exists():
    p = pair(("a.py", 1, 5), ("c.py", 7, 12), 0.9)
    files = {"a.py": summ(), "b.py": summ(), "c.py": summ()}
    got = gate2.decide(["a.py", "b.py"], plan(["a.py", "b.py", "c.py"]), result(files, [p], ["w"]))
    reasons = ["a.py:1-5 and c.py:7-12 are duplicates at 0.9", "dryer warning: w"]
    shown = {"a.py": fe(FAIL, 2, 1, [p]), "b.py": fe(INC, 2, 1)}
    assert got == want(FAIL, reasons, shown, 3)


def test_untouched_changed_file_passes_when_another_is_failed_and_no_evidence():
    p = pair(("a.py", 1, 5), ("c.py", 7, 12), 0.9)
    files = {"a.py": summ(), "b.py": summ(), "c.py": summ()}
    got = gate2.decide(["a.py", "b.py"], plan(["a.py", "b.py", "c.py"]), result(files, [p]))
    reasons = ["a.py:1-5 and c.py:7-12 are duplicates at 0.9"]
    shown = {"a.py": fe(FAIL, 2, 1, [p]), "b.py": fe(PASS, 2, 1)}
    assert got == want(FAIL, reasons, shown, 3)


def test_changed_file_missing_from_files_has_no_counts():
    got = gate2.decide(["a.py"], plan(["a.py"]), result({}))
    assert got == want(INC, ["a.py: no scan summary"], {"a.py": fe(INC, None, None)}, 1)


def test_changed_file_with_no_summary_has_no_counts():
    got = gate2.decide(["a.py"], plan(["a.py"]), result({"a.py": None}))
    assert got == want(INC, ["a.py: dryer knows no language"], {"a.py": fe(INC, None, None)}, 1)


# ---- decide: result of the wrong shape ----

BAD_RESULTS = [
    None,
    [],
    "text",
    {},
    {"files": [], "warnings": [], "pairs": []},
    {"files": None, "warnings": [], "pairs": []},
    {"files": {}, "warnings": (), "pairs": []},
    {"files": {}, "warnings": None, "pairs": []},
    {"files": {}, "warnings": {}, "pairs": []},
    {"files": {}, "warnings": [], "pairs": ()},
    {"files": {}, "warnings": [], "pairs": None},
    {"files": {}, "warnings": [], "pairs": {}},
    {"warnings": [], "pairs": []},
    {"files": {}, "pairs": []},
    {"files": {}, "warnings": []},
]


@pytest.mark.parametrize("bad", BAD_RESULTS, ids=[str(i) for i in range(len(BAD_RESULTS))])
def test_result_of_the_wrong_shape_is_incomplete_for_every_changed_file(bad):
    got = gate2.decide(["a.py", "b.py"], plan(["a.py", "c.py"], ["t.txt"]), bad)
    shown = {"a.py": fe(INC, None, None), "b.py": fe(INC, None, None)}
    assert got == want(INC, [BAD], shown, 2, ["t.txt"])


# ---- the helper contract ----


def test_helper_filters_at_the_threshold_this_module_relies_on():
    assert toolside.THRESHOLD == 0.8
    assert toolside.MIN_LINES == 4
    assert toolside.MIN_NODES == 20
