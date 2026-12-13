"""Tests of the LCOV parser, the span counts and the integer CRAP decision."""

import pytest

from scripts.ub_gates import lcov

SAMPLE = (
    "TN:\n"
    "SF:a.py\n"
    "DA:1,2\n"
    "DA:2,0\n"
    "BRDA:1,0,0,3\n"
    "BRDA:1,0,1,-\n"
    "LF:2\n"
    "LH:1\n"
    "FN:1,2,f\n"
    "FNDA:1,f\n"
    "FNF:1\n"
    "FNH:1\n"
    "BRF:2\n"
    "BRH:1\n"
    "end_of_record\n"
)


def test_parse_reads_lines_and_branches_and_ignores_the_rest():
    assert lcov.parse(SAMPLE) == {
        "a.py": {"lines": [(1, 2), (2, 0)], "branches": [(1, 3), (1, 0)]}
    }


def test_parse_empty_text_gives_no_files():
    assert lcov.parse("") == {}


def test_parse_file_without_records_is_kept_empty():
    assert lcov.parse("SF:a.py\nend_of_record\n") == {"a.py": {"lines": [], "branches": []}}


def test_parse_two_files_in_one_text():
    text = "SF:a.py\nDA:1,1\nend_of_record\nSF:b.py\nDA:2,0\nBRDA:2,0,0,4\nend_of_record\n"
    assert lcov.parse(text) == {
        "a.py": {"lines": [(1, 1)], "branches": []},
        "b.py": {"lines": [(2, 0)], "branches": [(2, 4)]},
    }


def test_parse_same_path_twice_merges_records():
    text = "SF:a.py\nDA:1,1\nend_of_record\nSF:a.py\nDA:2,1\nend_of_record\n"
    assert lcov.parse(text) == {"a.py": {"lines": [(1, 1), (2, 1)], "branches": []}}


def test_parse_keeps_the_path_exactly_as_written():
    assert list(lcov.parse("SF:C:/x y/z,w.py\nend_of_record\n")) == ["C:/x y/z,w.py"]


def test_parse_file_without_end_of_record_is_kept():
    assert lcov.parse("SF:a.py\nDA:1,1\n") == {"a.py": {"lines": [(1, 1)], "branches": []}}


def test_parse_crlf_lines():
    assert lcov.parse("SF:a.py\r\nDA:1,1\r\nend_of_record\r\n") == {
        "a.py": {"lines": [(1, 1)], "branches": []}
    }


def test_parse_da_checksum_is_ignored():
    assert lcov.parse("SF:a.py\nDA:3,4,abcdef\nDA:5,6,\n")["a.py"]["lines"] == [(3, 4), (5, 6)]


def test_parse_brda_dash_counts_as_zero():
    assert lcov.parse("SF:a.py\nBRDA:7,1,2,-\nBRDA:7,1,3,0\n")["a.py"]["branches"] == [(7, 0), (7, 0)]


def test_parse_brda_taken_value_is_kept():
    assert lcov.parse("SF:a.py\nBRDA:7,1,2,9\n")["a.py"]["branches"] == [(7, 9)]


def test_parse_brda_accepts_the_text_labels_coverage_py_writes():
    text = "SF:a.py\nBRDA:2,0,jump to line 3,1\nBRDA:2,0,exit the module,-\nBRDA:2,0,0,4\n"
    assert lcov.parse(text)["a.py"]["branches"] == [(2, 1), (2, 0), (2, 4)]


def test_parse_ignores_keys_that_only_resemble_da_and_brda():
    text = "SF:a.py\nDAX:1,1\nBRDAX:1,0,0,1\nda:1,1\n"
    assert lcov.parse(text) == {"a.py": {"lines": [], "branches": []}}


@pytest.mark.parametrize(
    "line",
    [
        "DA:",
        "DA:1",
        "DA:1,2,3,4",
        "DA:x,1",
        "DA:1,x",
        "DA:1,-",
        "DA:1.5,1",
        "BRDA:",
        "BRDA:1,0,0",
        "BRDA:1,0,0,1,1",
        "BRDA:x,0,0,1",
        "BRDA:1,x,0,1",
        "BRDA:1,0,,1",
        "BRDA:1,0,0,x",
        "BRDA:1,0,0,",
        "DA:0,1",
        "DA:-1,1",
        "DA:1,-1",
        "BRDA:0,0,0,1",
        "BRDA:1,0,0,-1",
    ],
)
def test_parse_malformed_line_raises(line):
    with pytest.raises(ValueError):
        lcov.parse("SF:a.py\n" + line + "\n")


@pytest.mark.parametrize("line", ["DA:1,1", "BRDA:1,0,0,1"])
def test_parse_record_before_any_file_raises(line):
    with pytest.raises(ValueError):
        lcov.parse(line + "\n")


@pytest.mark.parametrize("line", ["DA:1,1", "BRDA:1,0,0,1"])
def test_parse_record_after_end_of_record_raises(line):
    with pytest.raises(ValueError):
        lcov.parse("SF:a.py\nend_of_record\n" + line + "\n")


WITH_BRANCHES = {
    "lines": [(1, 1), (2, 0), (3, 5), (4, 0)],
    "branches": [(2, 1), (2, 0), (3, 0), (5, 2)],
}
LINES_ONLY = {"lines": [(1, 1), (2, 0), (3, 2), (4, 0)], "branches": []}


@pytest.mark.parametrize(
    "first, last, expected",
    [
        (1, 1, (1, 1)),  # no branch in the span: line 1 has hits 1
        (4, 4, (0, 1)),  # no branch in the span: line 4 has hits 0
        (1, 4, (1, 3)),  # branches (2,1) (2,0) (3,0); branch on line 5 is outside
        (2, 2, (1, 2)),  # first_line is inclusive and last_line is inclusive
        (3, 3, (0, 1)),  # taken 0 is not covered
        (3, 5, (1, 2)),  # branch on line 5 is the last line and counts
        (5, 5, (1, 1)),
        (2, 3, (1, 3)),
        (6, 9, (0, 0)),  # nothing in the span
        (4, 1, (0, 0)),  # reversed span holds nothing
    ],
)
def test_span_counts_prefers_branch_records(first, last, expected):
    assert lcov.span_counts(WITH_BRANCHES, first, last) == expected


@pytest.mark.parametrize(
    "first, last, expected",
    [
        (1, 4, (2, 4)),
        (1, 1, (1, 1)),  # hits 1 is covered
        (2, 2, (0, 1)),  # hits 0 is not covered
        (3, 3, (1, 1)),
        (2, 3, (1, 2)),
        (3, 4, (1, 2)),
        (0, 0, (0, 0)),
    ],
)
def test_span_counts_falls_back_to_line_records(first, last, expected):
    assert lcov.span_counts(LINES_ONLY, first, last) == expected


def test_span_counts_on_parsed_records():
    records = lcov.parse(SAMPLE)["a.py"]
    assert lcov.span_counts(records, 1, 2) == (1, 2)
    assert lcov.span_counts(records, 2, 2) == (0, 1)


# Each case: complexity, covered, total, expected, arithmetic.
# Rule: fails when c*c*(t-k)^3 >= (10-c)*t^3; for t == 0 when c*c+c >= 10.
@pytest.mark.parametrize(
    "complexity, covered, total, expected",
    [
        (1, 0, 1, False),  # 1*1 = 1 >= 9*1 = 9 is false
        (2, 0, 1, False),  # 4*1 = 4 >= 8*1 = 8 is false
        (2, 0, 5, False),  # 4*125 = 500 >= 8*125 = 1000 is false
        (3, 0, 1, True),  # 9*1 = 9 >= 7*1 = 7 is true
        (3, 1, 1, False),  # 9*0 = 0 >= 7 is false
        (3, 1, 12, False),  # 9*11^3 = 9*1331 = 11979 >= 7*1728 = 12096 is false
        (3, 1, 13, True),  # 9*12^3 = 9*1728 = 15552 >= 7*2197 = 15379 is true
        (5, 3, 7, False),  # 25*4^3 = 1600 >= 5*343 = 1715 is false
        (5, 2, 7, True),  # 25*5^3 = 3125 >= 1715 is true
        (9, 4, 5, False),  # 81*1 = 81 >= 1*125 = 125 is false
        (9, 3, 4, True),  # 81*1 = 81 >= 1*64 = 64 is true
        (9, 10, 13, False),  # 81*3^3 = 2187 >= 1*2197 is false
        (9, 9, 13, True),  # 81*4^3 = 5184 >= 2197 is true
        (9, 1, 1, False),  # 81*0 = 0 >= 1*1 = 1 is false
        (10, 1, 1, True),  # 100*0 = 0 >= 0*1 = 0 is true: equality counts
        (10, 0, 1, True),  # 100*1 = 100 >= 0 is true
        (11, 1, 1, True),  # 121*0 = 0 >= -1*1 = -1 is true
        (1, 0, 0, False),  # t == 0: 1+1 = 2 >= 10 is false
        (2, 0, 0, False),  # 4+2 = 6 >= 10 is false
        (3, 0, 0, True),  # 9+3 = 12 >= 10 is true
        (9, 0, 0, True),  # 81+9 = 90 >= 10 is true
        (10, 0, 0, True),  # t == 0 counts as 0 of 1: 100*1 = 100 >= 0*1 = 0 is true
        (11, 0, 0, True),  # 121*1 = 121 >= -1*1 = -1 is true
        (12, 0, 0, True),  # 144 >= -2 is true
        (12, 0, 1, True),  # 144*1 = 144 >= -2*1 = -2 is true
        (12, 1, 1, True),  # 144*0 = 0 >= -2*1 = -2 is true
    ],
)
def test_crap_fails_decision(complexity, covered, total, expected):
    assert lcov.crap_fails(complexity, covered, total) is expected


def test_crap_fails_returns_a_bool_not_a_float():
    result = lcov.crap_fails(3, 0, 1)
    assert type(result) is bool


@pytest.mark.parametrize(
    "complexity, covered, total",
    [
        (0, 0, 1),  # complexity below 1
        (-1, 0, 1),
        (3, -1, 1),  # negative covered
        (3, 2, 1),  # covered above total
        (3, 0, -1),  # negative total
        (3, -1, -1),
    ],
)
def test_crap_fails_rejects_bad_counts(complexity, covered, total):
    with pytest.raises(ValueError):
        lcov.crap_fails(complexity, covered, total)
