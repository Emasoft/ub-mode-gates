"""Classify changed paths for the UB gates: test, source, other or none, plus the mutation-tool refusal rule.

Pure functions only: no process, no file read, no import of a sibling module.
"""

from pathlib import PurePosixPath

TEST_DIRS = frozenset({"test", "tests", "spec", "specs", "__tests__"})
SRC_TEST_DIRS = frozenset({"test", "tests"})
OTHER_SUFFIXES = frozenset(
    {".clj", ".cljc", ".cljs", ".bb", ".java", ".go", ".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".swift"}
)

_BUCKETS = {"test": "tests", "source": "sources", "other": "others", "none": "none"}


def collected_files(output: str) -> set[str]:
    """Return the file part (text before the first double colon) of every line of pytest --collect-only -q output."""
    return {line.partition("::")[0].strip() for line in output.splitlines() if "::" in line}


def _non_test_kind(path: str, name: str) -> str:
    """Classify a file that is not a test: source, other or none."""
    if name.endswith(".py"):
        return "source"
    if name.endswith(".d.ts"):
        return "none"
    if PurePosixPath(path).suffix in OTHER_SUFFIXES:
        return "other"
    return "none"


def kind(path: str, collected: set[str]) -> str:
    """Return test, source, other or none for one relative posix path."""
    name = PurePosixPath(path).name
    if name == "conftest.py" or path in collected:
        return "test"
    return _non_test_kind(path, name)


def _dir_refused(path: str) -> bool:
    """True when the first path part is a test dir, or the path is src/<test dir>/..."""
    first, second, *_ = (*PurePosixPath(path).parts, "", "")
    return first in TEST_DIRS or (first == "src" and second in SRC_TEST_DIRS)


def _name_refused(name: str) -> bool:
    """True when the file name marks a test file for the mutation tool."""
    return name == "conftest.py" or name.endswith("_test.py") or (name.startswith("test_") and name.endswith(".py"))


def refused(path: str) -> bool:
    """True when the mutation tool would refuse this Python source file."""
    return _dir_refused(path) or _name_refused(PurePosixPath(path).name)


def split(changed: list[str], collected: set[str]) -> dict[str, list[str]]:
    """Group the changed paths into tests, sources, others and none, keeping the given order."""
    result = {bucket: [] for bucket in _BUCKETS.values()}
    for path in changed:
        result[_BUCKETS[kind(path, collected)]].append(path)
    return result
