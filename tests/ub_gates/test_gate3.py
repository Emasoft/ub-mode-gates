"""Focused tests for the pinned Mutator evidence contract."""

import json
from datetime import datetime

import pytest

from scripts.ub_gates import gate3, verdict

FILE = "src/one.py"
OTHER = "src/two.py"
STAMP = "2026-12-04T10:20:30+00:00"
LEGEND = "* marks a function whose text changed since the last snapshot."
WINDOW = ("2026-12-04T11:20:30.800+01:00", "2026-12-04T10:20:31.100+00:00")


def form(name="f", file=FILE, start=1, end=6, killed=1, survived=0, uncovered=0, sites=1):
    return {"id": name, "file": file, "line": start, "end-line": end, "killed": killed,
            "survived": survived, "uncovered": uncovered, "sites": sites}


def pairs(fields):
    return " ".join(f":{key} {json.dumps(value)}" for key, value in fields.items())


def snapshot(*forms, namespace="pkg.one", stamp=STAMP):
    meta = pairs({"source": FILE, "namespace": namespace, "tested-at": stamp})
    body = " ".join("{" + pairs(item) + "}" for item in forms)
    return f"{{{meta} :outcomes {{}} :forms [{body}]}}"


def row(line=3, name="f", file=FILE, mark=" ", description="replace op"):
    return f"{mark} {file}:{line} {description}  [{name}]"


def block(*rows, file=FILE, count=None):
    count = len(rows) if count is None else count
    return "\n".join((f"Scan: {count} mutation sites in {file}", *rows, ""))


def decide(output, snapshots=None, *, changed=(FILE,), scan_code=0, scan_timeout=False,
           sweep_code=0, sweep_output="", sweep_timeout=False, window=WINDOW, clean=True):
    return gate3.decide(changed, (scan_code, output, scan_timeout),
                        (sweep_code, sweep_output, sweep_timeout), snapshots or {},
                        tuple(map(datetime.fromisoformat, window)), clean)


def detail(result, file=FILE):
    return result["details"]["files"][file]


def has_reason(result, text):
    assert text in "\n".join(result["reasons"])


def test_positive_pass_preserves_repeated_rendered_rows_and_ignores_scan_mark():
    site = row(mark="*", description="replace op uncovered")
    result = decide(block(site, site, LEGEND), {"x.edn": snapshot(form(killed=2, sites=2))})
    # The legend is not a site, even when it follows two identical rows.
    assert result["status"] == verdict.INCOMPLETE
    has_reason(result, "scan declared 3 sites but listed 2")
    result = decide(block(site, site, LEGEND, count=2), {"x.edn": snapshot(form(killed=2, sites=2))})
    assert result == verdict.gate(verdict.PASS, [], {"files": {FILE: {
        "status": verdict.PASS, "scan_sites": 2, "killed": 2, "survived": 0,
        "uncovered": 0, "reasons": [],
    }}})


def test_same_file_total_does_not_prove_per_form_counts():
    output = block(row(), row(12, "g"))
    forms = snapshot(form(sites=2, killed=1, survived=1), form("g", start=10, end=15, sites=0, killed=0))
    result = decide(output, {"x.edn": forms})
    assert result["status"] == verdict.INCOMPLETE
    assert detail(result)["survived"] == 0
    has_reason(result, f"{FILE} [pkg.one/f]: assigned 1 scan sites but EDN reports 2")
    has_reason(result, f"{FILE} [pkg.one/g]: assigned 1 scan sites but EDN reports 0")


@pytest.mark.parametrize("end,status,reason", [(6, verdict.PASS, ""), (12, verdict.INCOMPLETE, "ambiguous")])
def test_spans_disambiguate_only_distinct_namespaces(end, status, reason):
    docs = {"one.edn": snapshot(form(end=end)),
            "two.edn": snapshot(form(start=10, end=14), namespace="pkg.two")}
    result = decide(block(row(), row(12)), docs)
    assert result["status"] == status
    assert detail(result)["killed"] == (2 if status == verdict.PASS else 0)
    has_reason(result, reason)


@pytest.mark.parametrize("split", [True, False])
def test_duplicate_identity_rejected_even_with_disjoint_spans(split):
    first, second = form(), form(start=10, end=14, killed=0, survived=1)
    docs = {"a.edn": snapshot(first), "b.edn": snapshot(second)}
    if not split:
        docs = {"a.edn": snapshot(first, second)}
    result = decide(block(row(), row(12)), docs)
    assert result["status"] == verdict.INCOMPLETE
    has_reason(result, f"{FILE} [pkg.one/f]: duplicate form identity")


def test_mixed_file_edn_uses_form_file_not_document_source_or_snapshot_filename():
    output = block(row()) + block(row(file=OTHER), file=OTHER)
    result = decide(output, {"nested/opaque.edn": snapshot(form(), form(file=OTHER))}, changed=(FILE, OTHER))
    assert result["status"] == verdict.PASS
    assert detail(result)["killed"] == detail(result, OTHER)["killed"] == 1


@pytest.mark.parametrize("counts", [
    {"killed": 0, "survived": 1},
    {"sites": 0, "killed": -1, "survived": 0},
    {"sites": 0, "killed": -1, "survived": 1},
])
def test_extra_nonzero_form_for_unrequested_file_is_incomplete(counts):
    docs = {"x.edn": snapshot(form(), form(file=OTHER, **counts))}
    result = decide(block(row()), docs)
    assert result["status"] == verdict.INCOMPLETE
    assert detail(result)["status"] == verdict.PASS
    assert result["reasons"] == [f"{OTHER}: unexpected nonzero EDN form"]


def test_extra_nonzero_form_does_not_hide_requested_survivor():
    docs = {"x.edn": snapshot(form(killed=0, survived=1), form(file=OTHER, killed=0, survived=1))}
    result = decide(block(row()), docs)
    assert result["status"] == verdict.FAIL
    has_reason(result, f"{OTHER}: unexpected nonzero EDN form")


def test_extra_all_zero_form_is_allowed():
    docs = {"x.edn": snapshot(form(), form(file=OTHER, sites=0, killed=0))}
    result = decide(block(row()), docs)
    assert result["status"] == verdict.PASS
    assert f"{OTHER}: unexpected nonzero EDN form" not in result["reasons"]


def test_site_on_inclusive_first_line_is_reconciled():
    result = decide(block(row(line=1)), {"x.edn": snapshot(form())})
    assert result["status"] == verdict.PASS
    assert detail(result)["killed"] == 1


@pytest.mark.parametrize("extra,status,reason", [
    (None, verdict.NOT_APPLICABLE, ""),
    (0, verdict.NOT_APPLICABLE, ""),
    (1, verdict.INCOMPLETE, "assigned 0 scan sites but EDN reports 1"),
])
def test_explicit_zero_sites(extra, status, reason):
    docs = {} if extra is None else {"x.edn": snapshot(form(sites=extra, killed=extra))}
    result = decide(block(), docs)
    assert result["status"] == status
    assert detail(result)["scan_sites"] == 0
    has_reason(result, reason)


@pytest.mark.parametrize("output,reason", [
    ("", "expected one scan header, got 0"),
    (block() + block(), "expected one scan header, got 2"),
    (block(file=OTHER) + block(), f"{OTHER}: unexpected scan header"),
    (row() + "\n" + block(), "outside a file header"),
    (block(row(0)), "malformed scan row"),
    (block(row(file="extra/" + FILE)), "malformed scan row"),
    (block(row(mark="+")), "malformed scan row"),
    (block("* marks something else", count=0), "malformed scan row"),
    (block("junk", count=0), "malformed scan row"),
    (block(row(), count=2), "scan declared 2 sites but listed 1"),
])
def test_scan_format_and_inventory(output, reason):
    result = decide(output)
    assert result["status"] == verdict.INCOMPLETE
    has_reason(result, reason)


@pytest.mark.parametrize("options,reason", [
    ({"scan_code": 2}, "scan: unexpected exit 2"),
    ({"scan_timeout": True}, "scan: timed out"),
    ({"sweep_code": 2}, "sweep: unexpected exit 2"),
    ({"sweep_code": 3}, "exit 3 without a corroborated survivor"),
    ({"sweep_code": 7}, "sweep: unexpected exit 7"),
    ({"sweep_timeout": True}, "sweep: timed out"),
    ({"clean": False}, "storage was not verified empty"),
])
def test_command_and_storage_evidence_required_despite_valid_rows_and_forms(options, reason):
    result = decide(block(row()), {"x.edn": snapshot(form())}, **options)
    assert result["status"] == verdict.INCOMPLETE
    has_reason(result, reason)


@pytest.mark.parametrize("in_sweep", [True, False])
def test_known_skip_blocks_green_and_advises_rename(in_sweep):
    skip = "Skipping test file /copy/src/one.py\n"
    output = block() if in_sweep else skip + block()
    result = decide(output + block(file=OTHER), changed=(FILE, OTHER), sweep_output=skip if in_sweep else "")
    assert result["status"] == verdict.INCOMPLETE
    assert detail(result)["status"] == verdict.INCOMPLETE
    assert detail(result, OTHER)["status"] == verdict.NOT_APPLICABLE
    assert "rename the changed source" in detail(result)["reasons"][0]


def test_other_skip_blocks_green():
    result = decide(block(), sweep_output="  Skipping src/one.py: unsupported\n")
    assert result["status"] == verdict.INCOMPLETE
    assert detail(result)["status"] == verdict.INCOMPLETE
    has_reason(result, "Skipping src/one.py: unsupported")


def test_attributable_skip_does_not_override_proven_fail():
    docs = {"x.edn": snapshot(form(killed=0, survived=1))}
    result = decide(block(row()), docs, sweep_code=3, sweep_output=f"Skipping {FILE}: unsupported\n")
    assert result["status"] == verdict.FAIL
    file_result = detail(result)
    assert file_result["status"] == verdict.FAIL
    assert f"sweep: Skipping {FILE}: unsupported" in file_result["reasons"]


def test_skip_like_source_path_is_not_a_skip_diagnostic():
    file = "Skipping test file name:part.py"
    result = decide(block(row(file=file), file=file), {"x.edn": snapshot(form(file=file))}, changed=(file,))
    assert result["status"] == verdict.PASS


@pytest.mark.parametrize("stamp,status", [
    ("2026-12-04T10:20:29+00:00", verdict.INCOMPLETE),
    ("2026-12-04T05:20:30-05:00", verdict.PASS),
    ("2026-12-04T11:20:31+01:00", verdict.PASS),
    ("2026-12-04T10:20:32+00:00", verdict.INCOMPLETE),
    ("2026-12-04T10:20:30", verdict.INCOMPLETE),
    ("bad", verdict.INCOMPLETE),
])
def test_freshness_uses_inclusive_utc_seconds(stamp, status):
    assert decide(block(row()), {"x.edn": snapshot(form(), stamp=stamp)})["status"] == status


@pytest.mark.parametrize("window,status,reason", [
    ((WINDOW[0], "2026-12-04T10:20:30.900Z"), verdict.PASS, ""),
    ((WINDOW[0], "2026-12-04T10:20:30.800Z"), verdict.PASS, ""),
    ((STAMP, STAMP), verdict.PASS, ""),
    ((WINDOW[0], "2026-12-04T10:20:30.100Z"), verdict.INCOMPLETE, "inverted sweep window"),
    (("2026-12-04T10:20:30.800", WINDOW[1]), verdict.INCOMPLETE, "naive timestamp"),
])
def test_window_validated_before_truncation(window, status, reason):
    result = decide(block(row()), {"x.edn": snapshot(form())}, window=window)
    assert result["status"] == status
    has_reason(result, reason)


@pytest.mark.parametrize("doc,reason", [
    (None, "unreadable or malformed EDN"),
    ("{:forms [", "unreadable or malformed EDN"),
    (snapshot(form(killed=-1, survived=2)), "negative or unbalanced mutation counts"),
    (snapshot(form(killed=1, survived=1)), "negative or unbalanced mutation counts"),
    (snapshot(form(start=0)), "invalid line span"),
    (snapshot(form(start=5, end=2)), "invalid line span"),
    (snapshot(form("other")), "missing EDN form join"),
])
def test_invalid_form_or_snapshot_cannot_prove_a_verdict(doc, reason):
    result = decide(block(row()), {"x.edn": doc})
    assert result["status"] == verdict.INCOMPLETE
    has_reason(result, reason)


def test_survivor_proves_fail_even_when_other_file_is_incomplete_and_sweep_exits_2():
    output = block(row()) + block(row(file=OTHER), file=OTHER)
    docs = {"survivor.edn": snapshot(form(killed=0, survived=1)), "bad.edn": "{"}
    result = decide(output, docs, changed=(FILE, OTHER), sweep_code=2)
    assert result["status"] == verdict.FAIL
    assert detail(result)["survived"] == 1
    assert detail(result)["status"] == verdict.FAIL
    assert detail(result, OTHER)["status"] == verdict.INCOMPLETE
    has_reason(result, "sweep: unexpected exit 2")
    has_reason(result, "bad.edn: unreadable or malformed EDN")


def test_survivor_proves_fail_with_an_independent_missing_form_in_the_same_file():
    result = decide(block(row(), row(8, "missing")),
                    {"x.edn": snapshot(form(killed=0, survived=1))}, sweep_code=3)
    assert result["status"] == verdict.FAIL
    has_reason(result, "missing EDN form join")
    assert "without a corroborated survivor" not in "\n".join(result["reasons"])


@pytest.mark.parametrize("output", [block(row(), "unreadable"), block(row(), count=2)])
def test_red_form_is_not_proven_if_its_scan_block_is_incomplete(output):
    docs = {"x.edn": snapshot(form(killed=0, survived=1))}
    result = decide(output, docs, sweep_code=2)
    assert result["status"] == verdict.INCOMPLETE
    assert detail(result)["survived"] == 0
    has_reason(result, "scan declared 2 sites but listed 1")


def test_incomplete_scan_block_does_not_taint_a_different_files_survivor():
    output = block(row()) + block(file=OTHER, count=1)
    docs = {"x.edn": snapshot(form(killed=0, survived=1))}
    result = decide(output, docs, changed=(FILE, OTHER), sweep_code=2)
    assert result["status"] == verdict.FAIL
    assert detail(result)["survived"] == 1
    assert detail(result, OTHER)["status"] == verdict.INCOMPLETE

def test_uncovered_is_fail_at_exit_zero_without_a_scan_mark():
    result = decide(block(row()), {"x.edn": snapshot(form(killed=0, uncovered=1))})
    assert result["status"] == verdict.FAIL
    assert detail(result)["uncovered"] == 1
    has_reason(result, f"{FILE} [pkg.one/f]: 1 uncovered mutation(s); check coverage")
    has_reason(result, "it may import another copy of the code than the one checked here (how the project has to be installed: ub-gates skill)")


@pytest.mark.parametrize("options,stamp", [({"clean": False}, STAMP), ({}, "bad")])
def test_form_without_proven_freshness_proves_no_survivor(options, stamp):
    docs = {"x.edn": snapshot(form(killed=0, survived=1), stamp=stamp)}
    assert decide(block(row()), docs, **options)["status"] == verdict.INCOMPLETE


def test_single_line_form_span_is_valid():
    result = decide(block(row()), {"x.edn": snapshot(form(start=3, end=3))})
    assert result["status"] == verdict.PASS

def unrun(output, *, changed=(FILE,), code=0):
    return gate3.decide_unrun(changed, (code, output, False))


def test_unrun_counts_every_scanned_site_as_uncovered():
    result = unrun(block(row(), row(12, "g")))
    assert result["status"] == verdict.FAIL
    assert detail(result)["uncovered"] == 2
    has_reason(result, f"{FILE}: 2 mutation sites uncovered: the test run collected no coverage data")


def test_unrun_file_without_sites_is_not_applicable():
    result = unrun(block())
    assert result["status"] == verdict.NOT_APPLICABLE
    assert detail(result)["uncovered"] == 0


@pytest.mark.parametrize("output, code, reason", [
    (block(), 1, "scan: unexpected exit 1"),
    (f"Skipping {FILE}: no supported forms\n", 0, f"scan: Skipping {FILE}"),
    (block(row(), count=2), 0, "scan declared 2 sites but listed 1"),
])
def test_unrun_is_incomplete_when_the_scan_cannot_be_trusted(output, code, reason):
    result = unrun(output, code=code)
    assert result["status"] == verdict.INCOMPLETE
    assert detail(result)["uncovered"] == 0
    has_reason(result, reason)
