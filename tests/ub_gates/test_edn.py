"""Tests of the reader for the mutation tool's EDN result file."""

import pytest

from scripts.ub_gates import edn

SAMPLE = (
    '{:version 1 :tested-at "2026-12-04T02:07:21+01:00" :source "scripts/ub_gates/lcov.py" '
    ':namespace "scripts.ub_gates.lcov" :outcomes {'
    r'"[\"scripts/ub_gates/lcov.py\",\"scripts.ub_gates.lcov\",\"defn-/_check\",2929,2930,\"<\",\"<=\"]" :killed '
    r'"[\"scripts/ub_gates/lcov.py\",\"scripts.ub_gates.lcov\",\"defn-/_in_span\",2355,2357,\"<=\",\"<\"]" :killed} '
    ':forms [{:id "defn-/_fields" :kind "defn-" :file "scripts/ub_gates/lcov.py" :line 8 :end-line 13 '
    ':hash "04e5d9fd1fb84d89392517038f0acadff79c1a2796021ce0c91e574b7971c8c6" '
    ':killed 0 :survived 0 :uncovered 0 :sites 0} '
    '{:id "defn-/_in_span" :kind "defn-" :file "scripts/ub_gates/lcov.py" :line 62 :end-line 64 '
    ':hash "87bb8977e88cdc72b0ffaaae5fa7a6559d5cdf6a22a4f3b8fca19cee6c500bbf" '
    ":killed 3 :survived 0 :uncovered 0 :sites 3}]}\n"
)

DOCUMENT = {
    "tested-at": '"t"',
    "source": '"s"',
    "namespace": '"n"',
    "outcomes": "{}",
    "forms": "[]",
}
FORM = {
    "id": '"f"',
    "file": '"p.py"',
    "line": "1",
    "end-line": "2",
    "killed": "3",
    "survived": "2",
    "uncovered": "1",
    "sites": "6",
}


def _edn(fields: dict[str, str]) -> str:
    return "{" + " ".join(f":{key} {value}" for key, value in fields.items()) + "}"


def _doc(**changes: str) -> str:
    return _edn({**DOCUMENT, **changes})


def _with_form(**changes: str) -> str:
    return _doc(forms="[" + _edn({**FORM, **changes}) + "]")


def test_parse_real_sample():
    assert edn.parse(SAMPLE) == {
        "tested_at": "2026-12-04T02:07:21+01:00",
        "source": "scripts/ub_gates/lcov.py",
        "namespace": "scripts.ub_gates.lcov",
        "outcomes": {
            '["scripts/ub_gates/lcov.py","scripts.ub_gates.lcov","defn-/_check",2929,2930,"<","<="]': "killed",
            '["scripts/ub_gates/lcov.py","scripts.ub_gates.lcov","defn-/_in_span",2355,2357,"<=","<"]': "killed",
        },
        "forms": [
            {"id": "defn-/_fields", "file": "scripts/ub_gates/lcov.py", "line": 8, "end_line": 13,
             "killed": 0, "survived": 0, "uncovered": 0, "sites": 0},
            {"id": "defn-/_in_span", "file": "scripts/ub_gates/lcov.py", "line": 62, "end_line": 64,
             "killed": 3, "survived": 0, "uncovered": 0, "sites": 3},
        ],
    }


def test_parse_survived_and_uncovered_counts_stay_ints():
    document = edn.parse(_with_form())
    assert document["forms"] == [
        {"id": "f", "file": "p.py", "line": 1, "end_line": 2, "killed": 3, "survived": 2, "uncovered": 1, "sites": 6}
    ]
    assert edn.totals(document) == (3, 2, 1, 6)
    assert edn.consistent(document) is True


def test_parse_outcome_statuses_other_than_killed():
    outcomes = '{"a" :killed "b" :survived "c" :uncovered}'
    assert edn.parse(_doc(outcomes=outcomes))["outcomes"] == {"a": "killed", "b": "survived", "c": "uncovered"}


def test_parse_commas_and_newlines_separate_like_spaces():
    text = '{:tested-at "t",:source "s"\n:namespace "n"\t,, :outcomes {},:forms []}'
    assert edn.parse(text)["forms"] == []


def test_parse_negative_integers():
    assert edn.parse(_with_form(line="-4"))["forms"][0]["line"] == -4


def test_parse_ignores_extra_keys():
    assert "version" not in edn.parse(_doc(version="1"))


def test_parse_escaped_quote_and_backslash_in_strings():
    document = edn.parse(_doc(source=r'"a\"b\\c"', outcomes=r'{"k\"\\" :killed}'))
    assert document["source"] == 'a"b\\c'
    assert document["outcomes"] == {'k"\\': "killed"}


def test_parse_backslash_right_before_the_closing_quote():
    assert edn.parse(_doc(source=r'"a\\"'))["source"] == "a\\"


def test_parse_other_escapes():
    assert edn.parse(_doc(source=r'"x\ny\tz\rw\qv"'))["source"] == "x\ny\tz\rwqv"


def test_parse_string_with_a_raw_newline_and_brackets():
    assert edn.parse(_doc(source='"a\n[{b}]"'))["source"] == "a\n[{b}]"


def test_document_nested_vectors_and_maps():
    text = '{:a [[1 -2] {:b-c [3 {:d-e "x"}]}] "k" :v-w, :empty [] :none {}}'
    assert edn._document(text) == {
        "a": [[1, -2], {"b-c": [3, {"d-e": "x"}]}],
        "k": "v-w",
        "empty": [],
        "none": {},
    }


def test_document_top_level_vector_and_atoms():
    assert edn._document("[1 :a]") == [1, "a"]
    assert edn._document('"s"') == "s"
    assert edn._document(" 7 ") == 7


def test_totals_sum_over_forms():
    forms = [
        {"killed": 3, "survived": 2, "uncovered": 1, "sites": 6},
        {"killed": 1, "survived": 4, "uncovered": 5, "sites": 10},
    ]
    assert edn.totals({"forms": forms}) == (4, 6, 6, 16)


def test_totals_of_no_forms_are_zero():
    assert edn.totals({"forms": []}) == (0, 0, 0, 0)


def test_consistent_needs_each_count_added():
    assert edn.consistent({"forms": [{"killed": 3, "survived": 2, "uncovered": 1, "sites": 6}]}) is True
    assert edn.consistent({"forms": [{"killed": 1, "survived": 0, "uncovered": 0, "sites": 2}]}) is False
    assert edn.consistent({"forms": [{"killed": 2, "survived": 3, "uncovered": 1, "sites": 7}]}) is False


def test_consistent_one_bad_form_among_good_ones_fails():
    good = {"killed": 1, "survived": 1, "uncovered": 1, "sites": 3}
    bad = {"killed": 1, "survived": 1, "uncovered": 1, "sites": 4}
    assert edn.consistent({"forms": [good, bad, good]}) is False
    assert edn.consistent({"forms": [good, good]}) is True


def test_consistent_of_no_forms_holds():
    assert edn.consistent({"forms": []}) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "{",
        "}",
        "]",
        "[",
        "{:a [1}",
        "[1 2}",
        "{:a 1",
        "{:a 1} {:b 2}",
        "{:a 1} 5",
        "{:a 1}}",
        "nil",
        "true",
        "1.5",
        "12ab",
        ":",
        "::a",
        ":a:b",
        "#{1}",
        "(1)",
        "; note",
        '"open',
        '"a\\',
        "{:a}",
        "{[1] 2}",
    ],
)
def test_document_malformed_text_raises(text):
    with pytest.raises(ValueError):
        edn._document(text)

@pytest.mark.parametrize("duplicate_entry", [":survived 0", '"survived" 0'])
def test_parse_duplicate_map_key_raises(duplicate_entry):
    text = _with_form().replace(":survived 2", f":survived 2 {duplicate_entry}")
    with pytest.raises(ValueError, match="duplicate map key"):
        edn.parse(text)


def test_map_with_a_key_and_no_value_is_not_called_a_duplicate():
    with pytest.raises(ValueError) as error:
        edn._document("{:a 1 :b}")
    assert "duplicate map key" not in str(error.value)


@pytest.mark.parametrize("text", ["{:a 1 :b}", "{:a [1}", "nil", "{[1] 2}", "[]", '"x"', ""])
def test_parse_malformed_text_raises(text):
    with pytest.raises(ValueError):
        edn.parse(text)


def test_parse_text_after_the_top_level_map_raises():
    with pytest.raises(ValueError):
        edn.parse(_doc() + " {}")


@pytest.mark.parametrize("key", list(DOCUMENT))
def test_parse_missing_document_key_raises(key):
    fields = {name: value for name, value in DOCUMENT.items() if name != key}
    with pytest.raises(ValueError):
        edn.parse(_edn(fields))


@pytest.mark.parametrize(
    "changes",
    [{"tested-at": "1"}, {"source": "[]"}, {"namespace": "2"}, {"outcomes": "[]"}, {"forms": "{}"}, {"forms": '"x"'}],
)
def test_parse_mistyped_document_key_raises(changes):
    with pytest.raises(ValueError):
        edn.parse(_doc(**changes))


@pytest.mark.parametrize("outcomes", ['{"a" 1}', '{1 :killed}', '{"a"}', '{[1] :killed}', '{"a" "killed" "b" 2}'])
def test_parse_bad_outcomes_raise(outcomes):
    with pytest.raises(ValueError):
        edn.parse(_doc(outcomes=outcomes))


@pytest.mark.parametrize("key", list(FORM))
def test_parse_form_missing_key_raises(key):
    fields = {name: value for name, value in FORM.items() if name != key}
    with pytest.raises(ValueError):
        edn.parse(_doc(forms="[" + _edn(fields) + "]"))


@pytest.mark.parametrize("key", [name for name in FORM if name not in ("id", "file")])
def test_parse_form_count_not_an_int_raises(key):
    with pytest.raises(ValueError):
        edn.parse(_with_form(**{key: '"3"'}))


@pytest.mark.parametrize("key", ["id", "file"])
def test_parse_form_text_field_not_a_string_raises(key):
    with pytest.raises(ValueError):
        edn.parse(_with_form(**{key: "3"}))


@pytest.mark.parametrize("form", ["[]", '"x"', "1"])
def test_parse_form_that_is_not_a_map_raises(form):
    with pytest.raises(ValueError):
        edn.parse(_doc(forms="[" + form + "]"))
