"""Gate 1 of the UB gates: the CRAP verdict of the changed Python files from crapper, LCOV and function data.

Pure functions only: no process, no file read.
"""

import re
from itertools import chain
from typing import NamedTuple

from scripts.ub_gates import lcov, verdict

MARKERS = (
    "coverage is missing",
    "Installing",
    "Python coverage exited",
    "pytest is missing",
    "Python tests exited",
)
# Why: the preflight has already imported coverage with the project .venv, so crapper misses it only when it took a
# subfolder as the project (its nearest settings file) and found no .venv there; the bare marker does not say so.
HINTS = {
    "coverage is missing": " (seen when a changed file is in a subfolder with its own pyproject.toml, setup.cfg, "
    "setup.py, pytest.ini or tox.ini: such a package cannot be judged from the project root)",
}
LCOV_FAILED = "coverage lcov exited"
NO_DATA = "No data was collected"
STALE = "coverage data file is missing or not newer than the run"
NO_REPORT = "no lcov report and no sign that no data was collected"
EMPTY = "{:entries []}\n"
OPEN = "{:entries ["
CLOSE = "]}"
NO_COUNTS = (0, 0)
NO_RECORD_TEXT = ""  # never equals a stored coverage text, so a mate without a record cannot match

_ROW = re.compile(
    r"""  \{:name "([^"\\]*)", :namespace "([^"\\]*)", :complexity ([0-9]+), """
    r""":coverage (nil|[0-9]+\.[0-9]+), :crap (nil|[0-9]+\.[0-9]+)\}"""
)


def _nil(text: str) -> str | None:
    """Map the crapper text nil to None."""
    return None if text == "nil" else text


def _row(line: str) -> dict:
    """Parse one entry row; any other form raises ValueError."""
    match = _ROW.fullmatch(line)
    if match is None:
        raise ValueError(f"bad entries row: {line!r}")
    name, namespace, complexity, coverage, crap = match.groups()
    return {
        "name": name,
        "namespace": namespace,
        "complexity": int(complexity),
        "coverage": _nil(coverage),
        "crap": _nil(crap),
    }


def _split(text: str) -> list[str]:
    """Split a result file into lines; the last line must end with a newline."""
    if not text.endswith("\n"):
        raise ValueError("entries file must end with a newline")
    return text.removesuffix("\n").split("\n")


def _frame(text: str) -> list[str]:
    """Return the row lines between the first and last frame lines; at least one row is required."""
    # fewer than two lines make the unpacking raise ValueError
    first, *rows, last = _split(text)
    if first != OPEN or last != CLOSE:
        raise ValueError("bad entries frame")
    if not rows:
        raise ValueError("entries frame holds no row")
    return rows


def parse_entries(text: str) -> list[dict]:
    """Parse a crapper result file into entry dicts in file order; any other form raises ValueError."""
    if text == EMPTY:
        return []
    return [_row(line) for line in _frame(text)]


def number_text(covered: int, total: int) -> str:
    """Return the text crapper writes for a coverage percentage."""
    value = round(100.0 * covered / total, 4) if total else 0.0
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text if "." in text else text + ".0"


class _Ctx(NamedTuple):
    """The inputs of one decision after the evidence check."""

    files: list
    functions: dict
    entries: list
    records: dict
    zero: bool


def _key(item: dict) -> tuple[str, str]:
    """Return the (namespace, name) key of a function or an entry."""
    return item["namespace"], item["name"]


def _listed(functions: dict, file: str) -> list:
    """Return the functions of a file, an empty list when none are known."""
    return functions.get(file) or []


def _located(functions: dict, files: list) -> list[tuple[str, dict]]:
    """Return (file, function) for every function of every changed file."""
    return [(file, fn) for file in files for fn in _listed(functions, file)]


def _rows(ctx: _Ctx, key: tuple[str, str]) -> list[dict]:
    """Return the entries with this key."""
    return [entry for entry in ctx.entries if _key(entry) == key]


def _mates(ctx: _Ctx, key: tuple[str, str]) -> list[tuple[str, dict]]:
    """Return (file, function) for the functions with this key over all changed files."""
    return [(file, fn) for file, fn in _located(ctx.functions, ctx.files) if _key(fn) == key]


def _counts(ctx: _Ctx, file: str, fn: dict) -> tuple[int, int] | None:
    """Return (covered, total) of a function, None when its file has no record."""
    if ctx.zero:
        return NO_COUNTS
    record = ctx.records.get(file)
    if record is None:
        return None
    return lcov.span_counts(record, fn["start_line"], fn["end_line"])


def _count_text(counts: tuple[int, int] | None) -> str:
    """Return the stored-coverage text for the counts of one function."""
    return NO_RECORD_TEXT if counts is None else number_text(*counts)


def _complexity_hit(rows: list[dict], mates: list[tuple[str, dict]]) -> bool:
    """True when the complexities of the entry rows differ, as a sorted list, from those of the mates."""
    # compared as a group: by crapper languages/python.py a property getter and its setter share namespace and name
    return sorted(row["complexity"] for row in rows) != sorted(fn["complexity"] for _, fn in mates)


def _stored_hit(ctx: _Ctx, rows: list[dict], mates: list[tuple[str, dict]]) -> bool:
    """True when the stored coverage texts differ from the texts computed for the mates."""
    expected = sorted(_count_text(_counts(ctx, file, fn)) for file, fn in mates)
    stored = sorted((row["coverage"] for row in rows), key=str)
    return expected != stored

def _pair_hit(ctx: _Ctx, rows: list[dict], mates: list[tuple[str, dict]]) -> bool:
    """True when stored complexity/coverage pairs do not match computed mate pairs."""
    stored = sorted((row["complexity"], str(row["coverage"])) for row in rows)
    expected = sorted((fn["complexity"], str(_count_text(_counts(ctx, file, fn)))) for file, fn in mates)
    return stored != expected


def _hit_reasons(ctx: _Ctx, file: str, fn: dict, rows: list[dict], mates: list[tuple[str, dict]]) -> list[str]:
    """Return one reason per failed consistency check of a function."""
    name = fn["name"]
    count_hit = len(rows) != len(mates)
    complexity_hit = _complexity_hit(rows, mates)
    stored_hit = _stored_hit(ctx, rows, mates)
    # Keep each check on its own statement so coverage can report it separately.
    pairing_hit = not any((count_hit, complexity_hit, stored_hit)) and _pair_hit(ctx, rows, mates)
    checks = (
        (count_hit, "entry count differs"),
        (complexity_hit, "complexity differs"),
        (stored_hit, "stored coverage differs"),
        (pairing_hit, "stored coverage pairing differs"),
    )
    return [f"{file}: {name}: {text}" for hit, text in checks if hit]


def _fails(complexity: int, covered: int, total: int) -> bool | None:
    """Return the CRAP fail flag, None when the counts are bad."""
    try:
        return lcov.crap_fails(complexity, covered, total)
    except ValueError:
        return None


def _crap_reasons(file: str, fn: dict, fails: bool | None) -> list[str]:
    """Return the reason of the CRAP check: bad counts, a failure, or nothing."""
    name = fn["name"]
    if fails is None:
        return [f"{file}: {name}: bad counts"]
    return [f"{file}: {name}: CRAP 10 or more"] if fails else []


def _status(fails: bool | None, reasons: list[str]) -> str:
    """FAIL when CRAP fails, else INCOMPLETE when any reason was found, else PASS."""
    if fails:
        return verdict.FAIL
    return verdict.INCOMPLETE if reasons else verdict.PASS


def _function_result(ctx: _Ctx, file: str, fn: dict) -> tuple[dict, list[str], bool]:
    """Return the detail dict, reasons and whether the function has evidence."""
    key = _key(fn)
    rows, mates = _rows(ctx, key), _mates(ctx, key)
    covered, total = _counts(ctx, file, fn)
    fails = _fails(fn["complexity"], covered, total)
    consistency = _hit_reasons(ctx, file, fn, rows, mates)
    reasons = consistency + _crap_reasons(file, fn, fails)
    detail = {"name": fn["name"], "complexity": fn["complexity"], "covered": covered, "total": total, "status": _status(fails, reasons)}
    return detail, reasons, fails is not None and not consistency


def _summarize(results: list[tuple[dict, list[str], bool]]) -> tuple[str, list[str], list[dict], bool]:
    """Fold function results into status, reasons, details and evidence validity."""
    details = [detail for detail, _, _ in results]
    reasons = list(chain.from_iterable(found for _, found, _ in results))
    usable = bool(results) and all(evidence for _, _, evidence in results)
    return verdict.combine(d["status"] for d in details), reasons, details, usable


def _evaluate(ctx: _Ctx, file: str, listed: list) -> tuple[str, list[str], list[dict], bool]:
    """Evaluate every function of a file."""
    return _summarize([_function_result(ctx, file, fn) for fn in listed])


def _no_record(ctx: _Ctx, file: str) -> bool:
    """True when a report exists and has no record of the file."""
    return not ctx.zero and file not in ctx.records


def _file_result(ctx: _Ctx, file: str) -> tuple[str, list[str], list[dict], bool]:
    """Return status, reasons, details and evidence validity of one changed file."""
    listed = ctx.functions.get(file)
    if listed is None:
        return verdict.INCOMPLETE, [f"{file}: no functions listed"], [], False
    if not listed:
        return verdict.NOT_APPLICABLE, [], [], True
    if _no_record(ctx, file):
        return verdict.INCOMPLETE, [f"{file}: no lcov record"], [], False
    return _evaluate(ctx, file, listed)


def _file_details(outcomes: dict) -> dict:
    """Return the per-file part of the details."""
    return {file: {"status": item[0], "functions": item[2]} for file, item in outcomes.items()}


def _all_reasons(outcomes: dict) -> list[str]:
    """Return the reasons of every file in file order."""
    return list(chain.from_iterable(item[1] for item in outcomes.values()))


def _decide_valid(ctx: _Ctx) -> tuple[dict, bool]:
    """Decide when evidence is valid and report whether it is reusable."""
    outcomes = {file: _file_result(ctx, file) for file in ctx.files}
    status = verdict.combine(item[0] for item in outcomes.values())
    reusable = not ctx.zero and any(item[2] for item in outcomes.values()) and all(item[3] for item in outcomes.values())
    result = verdict.gate(status, _all_reasons(outcomes), {"files": _file_details(outcomes)})
    return result, reusable


def _incomplete(files: list, reasons: list[str]) -> dict:
    """Return the INCOMPLETE gate for invalid evidence: every file INCOMPLETE."""
    shown = {file: {"status": verdict.INCOMPLETE, "functions": []} for file in files}
    status = verdict.combine(item["status"] for item in shown.values())
    return verdict.gate(status, reasons, {"files": shown})


def _marker_reasons(stderr: str) -> list[str]:
    """Return one reason per marker found in stderr, in MARKERS order, with its hint when it has one."""
    return [f"crapper stderr holds: {marker}{HINTS.get(marker, '')}" for marker in MARKERS if marker in stderr]


def _zero_data(stderr: str) -> bool:
    """True when stderr shows that lcov failed because no data was collected."""
    return LCOV_FAILED in stderr and NO_DATA in stderr


def _unexplained(records: dict | None, stderr: str) -> bool:
    """True when there is no report and no sign that no data was collected."""
    return records is None and not _zero_data(stderr)


def _evidence_reasons(records: dict | None, stderr: str, fresh: bool) -> list[str]:
    """Return the reasons why the evidence is invalid; empty when it is valid."""
    stale = [] if fresh else [STALE]
    absent = [NO_REPORT] if _unexplained(records, stderr) else []
    return stale + _marker_reasons(stderr) + absent


def decide(files: list, functions: dict, entries: list, records: dict | None, stderr: str, fresh: bool) -> dict:
    """Return the gate 1 result for the changed files."""
    return assess(files, functions, entries, records, stderr, fresh)[0]

def assess(files: list, functions: dict, entries: list, records: dict | None, stderr: str, fresh: bool) -> tuple[dict, bool]:
    """Return the gate 1 result and whether its evidence can be reused."""
    reasons = _evidence_reasons(records, stderr, fresh)
    if reasons:
        return _incomplete(files, reasons), False
    zero = records is None
    return _decide_valid(_Ctx(files, functions, entries, {} if zero else records, zero))
