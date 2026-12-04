import json

import pytest

from scripts.ub_gates import verdict as v


def g(status):
    return v.gate(status, [])


def gates(s1, s2, s3):
    return {"g1": g(s1), "g2": g(s2), "g3": g(s3)}


PF_OK = {"status": "PASS", "reasons": []}


def test_constants():
    assert (v.PASS, v.FAIL, v.INCOMPLETE, v.NOT_APPLICABLE) == (
        "PASS", "FAIL", "INCOMPLETE", "NOT_APPLICABLE")
    assert v.STATUSES == frozenset({"PASS", "FAIL", "INCOMPLETE", "NOT_APPLICABLE"})
    assert isinstance(v.STATUSES, frozenset)


@pytest.mark.parametrize("items,expected", [
    (["PASS", "PASS"], "PASS"),
    (["PASS"], "PASS"),
    (["PASS", "NOT_APPLICABLE"], "PASS"),
    (["NOT_APPLICABLE", "PASS", "NOT_APPLICABLE"], "PASS"),
    (["NOT_APPLICABLE"], "NOT_APPLICABLE"),
    (["NOT_APPLICABLE", "NOT_APPLICABLE", "NOT_APPLICABLE"], "NOT_APPLICABLE"),
    (["FAIL"], "FAIL"),
    (["PASS", "FAIL", "PASS"], "FAIL"),
    (["INCOMPLETE", "FAIL"], "FAIL"),
    (["FAIL", "INCOMPLETE"], "FAIL"),
    (["INCOMPLETE"], "INCOMPLETE"),
    (["PASS", "INCOMPLETE"], "INCOMPLETE"),
    (["NOT_APPLICABLE", "INCOMPLETE"], "INCOMPLETE"),
    ([], "INCOMPLETE"),
    (["bogus"], "INCOMPLETE"),
    (["PASS", "bogus"], "INCOMPLETE"),
    (["NOT_APPLICABLE", "bogus"], "INCOMPLETE"),
    (["pass"], "INCOMPLETE"),
    (["bogus", "FAIL"], "FAIL"),
    (["PASS", "bogus", "FAIL"], "FAIL"),
])
def test_combine(items, expected):
    assert v.combine(items) == expected


def test_combine_accepts_generator():
    assert v.combine(s for s in ["PASS", "FAIL"]) == "FAIL"
    assert v.combine(s for s in []) == "INCOMPLETE"


def test_combine_unhashable_item():
    assert v.combine(["PASS", ["x"]]) == "INCOMPLETE"
    assert v.combine([{}, "FAIL"]) == "FAIL"


def test_gate_without_details():
    assert v.gate("PASS", ["ok"]) == {"status": "PASS", "reasons": ["ok"], "details": {}}


def test_gate_with_details_copies():
    d = {"score": 3}
    out = v.gate("FAIL", ("a", "b"), d)
    assert out == {"status": "FAIL", "reasons": ["a", "b"], "details": {"score": 3}}
    assert isinstance(out["reasons"], list)
    assert out["details"] is not d


def test_gate_none_and_empty_details():
    assert v.gate("INCOMPLETE", [], None)["details"] == {}
    assert v.gate("NOT_APPLICABLE", [], {})["details"] == {}


@pytest.mark.parametrize("status", ["bogus", "", "pass", None, [], {}])
def test_gate_unknown_status(status):
    with pytest.raises(ValueError):
        v.gate(status, [])


@pytest.mark.parametrize("status", sorted(v.STATUSES))
def test_gate_known_statuses(status):
    assert v.gate(status, [])["status"] == status


def test_report_preflight_pass_all_pass():
    rep = v.report(PF_OK, gates("PASS", "PASS", "PASS"), ["b"], ["x"], {"k": 1})
    assert rep["verdict"] == "PASS"
    assert set(rep) == {"verdict", "preflight", "gates", "changed", "removed", "limits"}
    assert rep["preflight"] == {"status": "PASS", "reasons": []}
    assert rep["limits"] == {"k": 1}
    assert set(rep["gates"]) == {"g1", "g2", "g3"}


@pytest.mark.parametrize("which", ["g1", "g2", "g3"])
def test_report_each_gate_counts(which):
    for bad, expected in [("FAIL", "FAIL"), ("INCOMPLETE", "INCOMPLETE")]:
        s = {"g1": "PASS", "g2": "PASS", "g3": "PASS"}
        s[which] = bad
        rep = v.report(PF_OK, gates(s["g1"], s["g2"], s["g3"]), [], [], {})
        assert rep["verdict"] == expected


def test_report_not_applicable_gates():
    assert v.report(PF_OK, gates("NOT_APPLICABLE", "NOT_APPLICABLE", "NOT_APPLICABLE"),
                    [], [], {})["verdict"] == "NOT_APPLICABLE"
    assert v.report(PF_OK, gates("NOT_APPLICABLE", "PASS", "NOT_APPLICABLE"),
                    [], [], {})["verdict"] == "PASS"


def test_report_fail_beats_incomplete():
    assert v.report(PF_OK, gates("INCOMPLETE", "FAIL", "PASS"), [], [], {})["verdict"] == "FAIL"


@pytest.mark.parametrize("status", ["INCOMPLETE", "FAIL", "NOT_APPLICABLE"])
def test_report_preflight_not_pass_is_incomplete(status):
    pf = {"status": status, "reasons": ["no tools"]}
    rep = v.report(pf, gates("PASS", "PASS", "PASS"), [], [], {})
    assert rep["verdict"] == "INCOMPLETE"
    assert rep["preflight"] == {"status": status, "reasons": ["no tools"]}


def test_report_preflight_incomplete_even_with_failing_gates():
    pf = {"status": "INCOMPLETE", "reasons": ["r"]}
    assert v.report(pf, gates("FAIL", "FAIL", "FAIL"), [], [], {})["verdict"] == "INCOMPLETE"


@pytest.mark.parametrize("bad", [
    {"g1": g("PASS"), "g2": g("PASS")},
    {"g1": g("PASS"), "g3": g("PASS")},
    {"g2": g("PASS"), "g3": g("PASS")},
    {},
    {"g1": g("PASS"), "g2": g("PASS"), "g3": g("PASS"), "g4": g("PASS")},
    {"g1": g("PASS"), "g2": g("PASS"), "gx": g("PASS")},
])
def test_report_bad_gate_keys(bad):
    with pytest.raises(ValueError):
        v.report(PF_OK, bad, [], [], {})


def test_report_sorts_changed_and_removed():
    rep = v.report(PF_OK, gates("PASS", "PASS", "PASS"),
                   {"b.py", "a.py", "c.py"}, ("z", "m", "a"), {})
    assert rep["changed"] == ["a.py", "b.py", "c.py"]
    assert rep["removed"] == ["a", "m", "z"]
    assert isinstance(rep["changed"], list) and isinstance(rep["removed"], list)


def test_report_changed_removed_not_swapped():
    rep = v.report(PF_OK, gates("PASS", "PASS", "PASS"), ["c"], ["r"], {})
    assert rep["changed"] == ["c"]
    assert rep["removed"] == ["r"]


def test_to_json_round_trip_and_format():
    rep = v.report(PF_OK, gates("PASS", "FAIL", "PASS"), ["b", "a"], [], {"z": 1, "a": 2})
    text = v.to_json(rep)
    assert json.loads(text) == rep
    assert text == json.dumps(rep, sort_keys=True, indent=2)
    assert text.startswith("{\n  \"changed\"")
    assert "\n    \"" in text


def test_to_json_key_order():
    text = v.to_json({"b": 1, "a": {"d": 1, "c": 2}})
    assert text == "{\n  \"a\": {\n    \"c\": 2,\n    \"d\": 1\n  },\n  \"b\": 1\n}"
    assert list(json.loads(v.to_json({"b": 1, "a": 2}))) == ["a", "b"]


@pytest.mark.parametrize("verdict,code", [
    ("PASS", 0), ("NOT_APPLICABLE", 0), ("FAIL", 1), ("INCOMPLETE", 2),
    ("bogus", 2), ("", 2), ("pass", 2),
])
def test_exit_code(verdict, code):
    assert v.exit_code(verdict) == code
    assert isinstance(v.exit_code(verdict), int)
