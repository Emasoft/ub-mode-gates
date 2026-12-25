"""Tests of the gate 1 decision: entries parsing, number text and the verdict."""

import pytest

from scripts.ub_gates import gate1, lcov, verdict

BOTH = "coverage lcov exited\nNo data was collected\n"
HALF = lcov.parse("SF:a.py\nDA:1,1\nDA:2,0\nend_of_record\n")
ZERO = lcov.parse("SF:a.py\nDA:1,0\nDA:2,0\nend_of_record\n")
STALE = "coverage data file is missing or not newer than the run"
NO_REPORT = "no lcov report and no sign that no data was collected"
INCOMPLETE_FILE = {"status": verdict.INCOMPLETE, "functions": []}


def fn(name="f", cx=1, start=1, end=2, ns="S"):
    return {"name": name, "namespace": ns, "complexity": cx, "start_line": start, "end_line": end}


def entry(name="f", cx=1, cov="50.0", ns="S"):
    return {"name": name, "namespace": ns, "complexity": cx, "coverage": cov, "crap": "1.0"}


def run(functions, entries, records, files=("a.py",), stderr="", fresh=True):
    return gate1.decide(list(files), functions, entries, records, stderr, fresh)


def detail(name="f", cx=1, covered=1, total=2, status=verdict.PASS):
    return {"name": name, "complexity": cx, "covered": covered, "total": total, "status": status}


def line(name="f", ns="S", cx="4", cov="99.5025", crap="4.0"):
    return f"""  {{:name "{name}", :namespace "{ns}", :complexity {cx}, :coverage {cov}, :crap {crap}}}"""


def framed(*rows):
    return "{:entries [\n" + "".join(row + "\n" for row in rows) + "]}\n"

@pytest.mark.parametrize("first_cov, second_cov, expected_reusable", [("0.0", "100.0", True), ("100.0", "0.0", False)])
def test_coverage_pairing_controls_reuse(first_cov, second_cov, expected_reusable):
    functions = {"a.py": [fn("f", 4, 1, 2), fn("f", 2, 3, 4)]}
    entries = [entry("f", 4, first_cov), entry("f", 2, second_cov)]
    records = lcov.parse("SF:a.py\nDA:1,0\nDA:2,0\nDA:3,1\nDA:4,1\nend_of_record\n")
    result, reusable = gate1.assess(["a.py"], functions, entries, records, "", True)
    assert result["status"] == verdict.FAIL
    assert reusable is expected_reusable
    assert ("a.py: f: stored coverage pairing differs" in result["reasons"]) is (not expected_reusable)


def test_no_data_is_not_reusable_and_keeps_verdict():
    result, reusable = gate1.assess(["a.py"], {"a.py": [fn(cx=2)]}, [entry(cx=2, cov="0.0")], None, BOTH, True)
    assert result["status"] == verdict.PASS
    assert reusable is False


def test_empty_inventory_with_lcov_is_not_reusable():
    result, reusable = gate1.assess(["a.py"], {"a.py": []}, [], HALF, "", True)
    assert result["status"] == verdict.NOT_APPLICABLE
    assert reusable is False


@pytest.mark.parametrize("second, expected_reusable", [(None, False), ([], True), ([fn(name="g")], False)])
def test_reuse_needs_valid_evidence_from_every_file(second, expected_reusable):
    functions = {"a.py": [fn()], "b.py": second}
    reusable = gate1.assess(["a.py", "b.py"], functions, [entry()], HALF, "", True)[1]
    assert reusable is expected_reusable


QUOTE = chr(34)
BACKSLASH = chr(92)


# --- parse_entries -----------------------------------------------------------


def test_parse_valid_rows_keep_order_and_nil():
    text = framed(line(), line(name="g", ns="T", cx="12", cov="nil", crap="nil"))
    assert gate1.parse_entries(text) == [
        {"name": "f", "namespace": "S", "complexity": 4, "coverage": "99.5025", "crap": "4.0"},
        {"name": "g", "namespace": "T", "complexity": 12, "coverage": None, "crap": None},
    ]


def test_parse_empty_form():
    assert gate1.parse_entries("{:entries []}\n") == []


INVALID = [
    "",
    "{:entries [\n]}\n",
    "\n",
    "{:entries []}",
    "{:entries []}\n\n",
    "{:entries [\n",
    "{:entries [\n" + line() + "\n",
    "{:entries [\n" + line() + "\n]}",
    "[\n" + line() + "\n]}\n",
    "{:entries [\n" + line() + "\n]\n",
    "{:entries [\n" + line() + "\n]}\n" + line() + "\n",
    framed(line(name="a" + BACKSLASH + "b")),
    framed(line(name="a" + QUOTE + "b")),
    framed(line(ns="a" + BACKSLASH + "b")),
    framed(line()[1:]),
    framed("   " + line().lstrip()),
    framed(line() + " "),
    framed(line(cx="x")),
    framed(line(cx="٤")),
    framed(line(cov="9")),
    framed(line(cov=".5")),
    framed(line(cov="5.")),
    framed(line(crap="nul")),
    framed(line(crap="9")),
    framed(line().replace(", :namespace", " :namespace")),
    framed("  {:namespace " + QUOTE + "S" + QUOTE + ", :name " + QUOTE + "f" + QUOTE + ", :complexity 4, :coverage 1.0, :crap 1.0}"),
]


@pytest.mark.parametrize("text", INVALID)
def test_parse_invalid_raises(text):
    with pytest.raises(ValueError):
        gate1.parse_entries(text)


# --- number_text -------------------------------------------------------------


@pytest.mark.parametrize(
    ("covered", "total", "text"),
    [(4, 4, "100.0"), (200, 201, "99.5025"), (0, 0, "0.0"), (1, 3, "33.3333"), (1, 2, "50.0"), (0, 5, "0.0"), (2, 3, "66.6667")],
)
def test_number_text(covered, total, text):
    assert gate1.number_text(covered, total) == text


# --- evidence ----------------------------------------------------------------


def test_valid_evidence_pass():
    result = run({"a.py": [fn()]}, [entry()], HALF)
    assert result == {
        "status": verdict.PASS,
        "reasons": [],
        "details": {"files": {"a.py": {"status": verdict.PASS, "functions": [detail()]}}},
    }


@pytest.mark.parametrize("marker", gate1.MARKERS)
def test_each_marker_alone(marker):
    result = run({"a.py": [fn()]}, [entry()], HALF, stderr="x " + marker + " y")
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["crapper stderr holds: " + marker + gate1.HINTS.get(marker, "")]
    assert result["details"] == {"files": {"a.py": INCOMPLETE_FILE}}


def test_markers_in_markers_order():
    result = run({"a.py": [fn()]}, [entry()], HALF, stderr="Python tests exited\ncoverage is missing")
    assert result["reasons"] == [
        "crapper stderr holds: coverage is missing (seen when a changed file is in a subfolder with its own"
        " pyproject.toml, setup.cfg, setup.py, pytest.ini or tox.ini: such a package cannot be judged from the project root)",
        "crapper stderr holds: Python tests exited",
    ]


def test_not_fresh():
    result = run({"a.py": [fn()]}, [entry()], HALF, fresh=False)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == [STALE]
    assert result["details"] == {"files": {"a.py": INCOMPLETE_FILE}}
    assert gate1.assess(["a.py"], {"a.py": [fn()]}, [entry()], HALF, "", False)[1] is False


def test_all_evidence_reasons_in_order():
    result = run({"a.py": [fn()]}, [entry()], None, stderr="Installing", fresh=False)
    assert result["reasons"] == [STALE, "crapper stderr holds: Installing", NO_REPORT]


def test_marker_beats_zero_case():
    result = run({"a.py": [fn(cx=2)]}, [entry(cx=2, cov="0.0")], None, stderr=BOTH + "Installing")
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["crapper stderr holds: Installing"]


@pytest.mark.parametrize("stderr", ["coverage lcov exited", "No data was collected", ""])
def test_no_report_without_both_texts(stderr):
    result = run({"a.py": [fn(cx=2)]}, [entry(cx=2, cov="0.0")], None, stderr=stderr)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == [NO_REPORT]
    assert result["details"] == {"files": {"a.py": INCOMPLETE_FILE}}


@pytest.mark.parametrize("stderr", ["coverage lcov exited", "No data was collected", ""])
def test_report_present_needs_no_texts(stderr):
    assert run({"a.py": [fn()]}, [entry()], HALF, stderr=stderr)["status"] == verdict.PASS


# --- zero coverage case ------------------------------------------------------


def test_zero_case_complexity_2_passes():
    result = run({"a.py": [fn(cx=2)]}, [entry(cx=2, cov="0.0")], None, stderr="x" + BOTH)
    assert result["status"] == verdict.PASS
    assert result["reasons"] == []
    assert result["details"]["files"]["a.py"]["functions"] == [detail(cx=2, covered=0, total=0)]


def test_zero_case_complexity_3_fails():
    result = run({"a.py": [fn(cx=3)]}, [entry(cx=3, cov="0.0")], None, stderr=BOTH)
    assert result["status"] == verdict.FAIL
    assert result["reasons"] == ["a.py: f: CRAP 10 or more"]
    assert result["details"]["files"]["a.py"]["functions"] == [detail(cx=3, covered=0, total=0, status=verdict.FAIL)]


def test_zero_case_complexity_4_fails():
    result = run({"a.py": [fn(cx=4)]}, [entry(cx=4, cov="0.0")], None, stderr=BOTH)
    assert result["status"] == verdict.FAIL
    assert result["reasons"] == ["a.py: f: CRAP 10 or more"]


def test_zero_case_stored_coverage_must_be_zero():
    result = run({"a.py": [fn(cx=2)]}, [entry(cx=2, cov="50.0")], None, stderr=BOTH)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: stored coverage differs"]


def test_zero_case_empty_list_is_not_applicable():
    result = run({"a.py": []}, [], None, stderr=BOTH)
    assert result["status"] == verdict.NOT_APPLICABLE


# --- per file ----------------------------------------------------------------


@pytest.mark.parametrize("functions", [{}, {"a.py": None}])
def test_no_functions_listed(functions):
    result = run(functions, [], HALF)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: no functions listed"]
    assert result["details"] == {"files": {"a.py": INCOMPLETE_FILE}}


def test_empty_list_is_not_applicable_even_without_record():
    result = run({"a.py": []}, [], {})
    assert result == {
        "status": verdict.NOT_APPLICABLE,
        "reasons": [],
        "details": {"files": {"a.py": {"status": verdict.NOT_APPLICABLE, "functions": []}}},
    }


def test_file_missing_in_records():
    other = lcov.parse("SF:b.py\nDA:1,1\nend_of_record\n")
    for records in (other, {}):
        result = run({"a.py": [fn()]}, [entry()], records)
        assert result["status"] == verdict.INCOMPLETE
        assert result["reasons"] == ["a.py: no lcov record"]
        assert result["details"] == {"files": {"a.py": INCOMPLETE_FILE}}


def test_missing_key_in_another_file_does_not_break_mates():
    result = run({"a.py": [fn()]}, [entry()], HALF, files=("a.py", "b.py"))
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["b.py: no functions listed"]
    assert result["details"]["files"]["a.py"]["status"] == verdict.PASS


def test_fail_by_coverage():
    result = run({"a.py": [fn(cx=4)]}, [entry(cx=4, cov="0.0")], ZERO)
    assert result["status"] == verdict.FAIL
    assert result["reasons"] == ["a.py: f: CRAP 10 or more"]
    assert result["details"]["files"]["a.py"] == {
        "status": verdict.FAIL,
        "functions": [detail(cx=4, covered=0, total=2, status=verdict.FAIL)],
    }


def test_fail_together_with_complexity_mismatch():
    result = run({"a.py": [fn(cx=4)]}, [entry(cx=5, cov="0.0")], ZERO)
    assert result["status"] == verdict.FAIL
    assert result["reasons"] == ["a.py: f: complexity differs", "a.py: f: CRAP 10 or more"]
    assert result["details"]["files"]["a.py"]["functions"][0]["status"] == verdict.FAIL


def test_complexity_mismatch_alone_is_incomplete():
    result = run({"a.py": [fn(cx=1)]}, [entry(cx=2)], HALF)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: complexity differs"]


@pytest.mark.parametrize("rows", [[], [entry(), entry()]])
def test_entry_count_differs(rows):
    result = run({"a.py": [fn()]}, rows, HALF)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: entry count differs", "a.py: f: complexity differs", "a.py: f: stored coverage differs"]
    assert result["details"]["files"]["a.py"]["functions"][0]["status"] == verdict.INCOMPLETE


def test_other_namespace_does_not_match():
    result = run({"a.py": [fn(ns="S")]}, [entry(ns="T")], HALF)
    assert result["reasons"] == ["a.py: f: entry count differs", "a.py: f: complexity differs", "a.py: f: stored coverage differs"]


def test_same_name_in_two_namespaces_each_matched():
    records = lcov.parse("SF:a.py\nDA:1,1\nDA:2,0\nDA:3,1\nDA:4,1\nend_of_record\n")
    functions = {"a.py": [fn(ns="S", start=1, end=2), fn(ns="T", start=3, end=4)]}
    result = run(functions, [entry(ns="T", cov="100.0"), entry(ns="S", cov="50.0")], records)
    assert result["status"] == verdict.PASS
    assert result["reasons"] == []


def test_nil_coverage_row_is_incomplete():
    result = run({"a.py": [fn()]}, [entry(cov=None)], HALF)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: stored coverage differs"]


def test_fail_with_nil_coverage_row():
    result = run({"a.py": [fn(cx=4)]}, [entry(cx=4, cov=None)], ZERO)
    assert result["status"] == verdict.FAIL
    assert result["reasons"] == ["a.py: f: stored coverage differs", "a.py: f: CRAP 10 or more"]


def test_bad_counts_is_incomplete():
    result = run({"a.py": [fn(cx=0)]}, [entry(cx=0)], HALF)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: bad counts"]
    assert result["details"]["files"]["a.py"]["functions"] == [detail(cx=0, status=verdict.INCOMPLETE)]


# --- groups of functions with one key ----------------------------------------

GROUP = lcov.parse("SF:a.py\nDA:1,1\nDA:2,0\nDA:3,1\nDA:4,1\nend_of_record\n")
TWO = {"a.py": [fn(start=1, end=2), fn(start=3, end=4)]}


def test_same_key_twice_matched_as_group_in_any_order():
    result = run(TWO, [entry(cov="100.0"), entry(cov="50.0")], GROUP)
    assert result["status"] == verdict.PASS
    assert result["reasons"] == []
    assert result["details"]["files"]["a.py"]["functions"] == [
        detail(covered=1, total=2),
        detail(covered=2, total=2),
    ]


def test_same_key_group_with_wrong_texts():
    result = run(TWO, [entry(cov="100.0"), entry(cov="100.0")], GROUP)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: stored coverage differs"] * 2


def test_same_key_group_with_one_wrong_complexity():
    result = run(TWO, [entry(cov="100.0", cx=2), entry(cov="50.0")], GROUP)
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: complexity differs"] * 2


def test_same_key_group_with_different_complexities_in_any_order():
    functions = {"a.py": [fn(cx=1, start=1, end=2), fn(cx=2, start=3, end=4)]}
    result = run(functions, [entry(cx=2, cov="100.0"), entry(cx=1, cov="50.0")], GROUP)
    assert result["status"] == verdict.PASS
    assert result["reasons"] == []


def test_same_key_group_over_two_files():
    records = lcov.parse("SF:a.py\nDA:1,1\nDA:2,0\nend_of_record\nSF:b.py\nDA:1,1\nDA:2,1\nend_of_record\n")
    functions = {"a.py": [fn()], "b.py": [fn()]}
    result = run(functions, [entry(cov="100.0"), entry(cov="50.0")], records, files=("a.py", "b.py"))
    assert result["status"] == verdict.PASS
    assert list(result["details"]["files"]) == ["a.py", "b.py"]


def test_mate_without_record_never_matches():
    records = lcov.parse("SF:a.py\nDA:1,1\nDA:2,0\nend_of_record\n")
    functions = {"a.py": [fn()], "b.py": [fn()]}
    result = run(functions, [entry(), entry()], records, files=("a.py", "b.py"))
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["a.py: f: stored coverage differs", "b.py: no lcov record"]


# --- combining ---------------------------------------------------------------


def test_fail_beats_pass_and_reasons_follow_file_order():
    records = lcov.parse("SF:a.py\nDA:1,1\nDA:2,0\nend_of_record\nSF:b.py\nDA:1,0\nDA:2,0\nend_of_record\n")
    functions = {"a.py": [fn()], "b.py": [fn(name="g", cx=4)]}
    result = run(functions, [entry(), entry(name="g", cx=4, cov="0.0")], records, files=("a.py", "b.py"))
    assert result["status"] == verdict.FAIL
    assert result["reasons"] == ["b.py: g: CRAP 10 or more"]
    assert result["details"]["files"]["a.py"]["status"] == verdict.PASS
    assert result["details"]["files"]["b.py"]["status"] == verdict.FAIL


def test_pass_with_not_applicable_file_is_pass():
    result = run({"a.py": [fn()], "b.py": []}, [entry()], HALF, files=("a.py", "b.py"))
    assert result["status"] == verdict.PASS


def test_functions_of_one_file_pass_and_fail():
    records = lcov.parse("SF:a.py\nDA:1,1\nDA:2,1\nDA:3,0\nDA:4,0\nend_of_record\n")
    functions = {"a.py": [fn(start=1, end=2), fn(name="g", cx=4, start=3, end=4)]}
    result = run(functions, [entry(cov="100.0"), entry(name="g", cx=4, cov="0.0")], records)
    assert result["status"] == verdict.FAIL
    assert [d["status"] for d in result["details"]["files"]["a.py"]["functions"]] == [verdict.PASS, verdict.FAIL]
    assert result["details"]["files"]["a.py"]["status"] == verdict.FAIL


def test_no_files():
    assert run({}, [], HALF, files=()) == {"status": verdict.INCOMPLETE, "reasons": [], "details": {"files": {}}}


def test_no_files_with_invalid_evidence():
    result = run({}, [], HALF, files=(), fresh=False)
    assert result == {"status": verdict.INCOMPLETE, "reasons": [STALE], "details": {"files": {}}}
