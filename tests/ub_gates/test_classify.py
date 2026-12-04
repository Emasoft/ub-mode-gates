"""Tests of the classify module: pure path classification for the UB gates adapter."""

import pytest

from scripts.ub_gates import classify

SUFFIXES = (
    ".clj",
    ".cljc",
    ".cljs",
    ".bb",
    ".java",
    ".go",
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".rs",
    ".swift",
)

COLLECT_OUTPUT = "\n".join(
    [
        "tests/ub_gates/test_verdict.py::test_combine[statuses0-PASS]",
        "tests/x.py::TestC::test_m",
        "",
        "3 tests collected in 0.01s",
        "  tests/y.py::test_a  ",
        "tests/w.py",
        "tests/z.py::A::b",
    ]
)


def test_constants():
    assert classify.TEST_DIRS == frozenset({"test", "tests", "spec", "specs", "__tests__"})
    assert classify.SRC_TEST_DIRS == frozenset({"test", "tests"})
    assert classify.OTHER_SUFFIXES == frozenset(SUFFIXES)


def test_collected_files_takes_text_before_first_double_colon():
    assert classify.collected_files(COLLECT_OUTPUT) == {
        "tests/ub_gates/test_verdict.py",
        "tests/x.py",
        "tests/y.py",
        "tests/z.py",
    }


def test_collected_files_empty_text_gives_empty_set():
    assert classify.collected_files("") == set()


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_kind_other_for_every_listed_suffix(suffix):
    assert classify.kind("pkg/a" + suffix, set()) == "other"


@pytest.mark.parametrize(
    ("path", "collected", "expected"),
    [
        ("conftest.py", set(), "test"),
        ("pkg/conftest.py", set(), "test"),
        ("tests/test_a.py", {"tests/test_a.py"}, "test"),
        ("a.ts", {"a.ts"}, "test"),
        ("test_helpers.py", set(), "source"),
        ("test_helpers.py", {"tests/test_helpers.py"}, "source"),
        ("a.py", set(), "source"),
        ("pkg/mod.py", {"other.py"}, "source"),
        ("types.d.ts", set(), "none"),
        ("pkg/types.d.ts", set(), "none"),
        ("a.ts", set(), "other"),
        ("pkg/a.swift", set(), "other"),
        ("README.md", set(), "none"),
        ("Makefile", set(), "none"),
        ("a.pyc", set(), "none"),
        ("", set(), "none"),
    ],
)
def test_kind_table(path, collected, expected):
    assert classify.kind(path, collected) == expected


@pytest.mark.parametrize(
    "path",
    [
        "tests/a.py",
        "test/a.py",
        "spec/a.py",
        "specs/a.py",
        "__tests__/a.py",
        "tests",
        "./tests/a.py",
        "tests/src/a.py",
        "src/tests/a.py",
        "src/test/a.py",
        "src/test",
        "conftest.py",
        "pkg/conftest.py",
        "a_test.py",
        "pkg/a_test.py",
        "_test.py",
        "test_a.py",
        "pkg/test_a.py",
    ],
)
def test_refused_true(path):
    assert classify.refused(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "src",
        "src/main/x.py",
        "src/a/tests/b.py",
        "a/src/tests/b.py",
        "pkg/tests/helper.py",
        "src/spec/a.py",
        "src/specs/a.py",
        "a/spec/b.py",
        "testing/a.py",
        "a.py",
        "pkg/mod.py",
        "test_a.txt",
        "pkg/test_a.txt",
        "a_test.txt",
        "tests.py",
    ],
)
def test_refused_false(path):
    assert classify.refused(path) is False


def test_split_groups_in_given_order():
    changed = ["src/a.py", "tests/test_a.py", "conftest.py", "a.ts", "README.md", "types.d.ts", "test_helpers.py", "b.go"]
    result = classify.split(changed, {"tests/test_a.py"})
    assert result == {
        "tests": ["tests/test_a.py", "conftest.py"],
        "sources": ["src/a.py", "test_helpers.py"],
        "others": ["a.ts", "b.go"],
        "none": ["README.md", "types.d.ts"],
    }
    assert list(result) == ["tests", "sources", "others", "none"]


def test_split_empty_list_gives_four_empty_lists():
    assert classify.split([], set()) == {"tests": [], "sources": [], "others": [], "none": []}
