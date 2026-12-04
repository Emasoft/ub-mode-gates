"""Gate 2 of the UB gates: the duplication verdict of the changed Python files from dryer facts.

Pure functions only: no process, no file read. It relies on the tool-side helper having filtered the
pairs at the gate threshold, so every pair it receives counts and no score is compared here.
"""

from itertools import chain
from pathlib import PurePosixPath
from typing import Any

from scripts.ub_gates import verdict

PYTHON_SUFFIX = ".py"
NOTHING = {"entries": 0, "below": 0}
BAD_RESULT = "helper output is not a duplicates result"
_SHAPE = (("files", dict), ("warnings", list), ("pairs", list))


def _is_python(path: str) -> bool:
    """True when the path ends in the Python suffix."""
    return PurePosixPath(path).suffix == PYTHON_SUFFIX


def selection(changed: list[str], walked: list[str]) -> dict:
    """Return the Python files to scan and the walked files left out of the scan."""
    scan = sorted(set(filter(_is_python, chain(changed, walked))))
    left_out = sorted(set(walked) - set(scan))
    return {"scan": scan, "left_out": left_out}


def _well_formed(result: Any) -> bool:
    """True when the result is a dict with a dict of files and lists of warnings and pairs."""
    return isinstance(result, dict) and all(isinstance(result.get(key), kind) for key, kind in _SHAPE)


def _entry(status: str, counts: tuple, pairs: list) -> dict:
    """Return the details of one changed file."""
    entries, below = counts
    return {"status": status, "entries": entries, "below": below, "pairs": pairs}


def _details(files: dict, plan: dict, other_pairs: list) -> dict:
    """Return the details of the gate."""
    return {"files": files, "scanned": len(plan["scan"]), "left_out": plan["left_out"], "other_pairs": other_pairs}


def _counts(summary: dict | None) -> tuple:
    """Return (entries, below) of a summary, or (None, None) when there is none."""
    if summary is None:
        return (None, None)
    return (summary["entries"], summary["below"])


def _status(pairs: list, evidence: list[str], summary: dict | None) -> str:
    """Return the status of one changed file: a pair beats missing evidence beats an empty summary."""
    if pairs:
        return verdict.FAIL
    if evidence:
        return verdict.INCOMPLETE
    if summary == NOTHING:
        return verdict.NOT_APPLICABLE
    return verdict.PASS


def _touches(pair: dict, file: str) -> bool:
    """True when either side of the pair is in the file."""
    return file in (pair["left"]["file"], pair["right"]["file"])


def _touching(pairs: list, file: str) -> list:
    """Return the pairs that touch the file, in result order."""
    return [pair for pair in pairs if _touches(pair, file)]


def _touches_any(pair: dict, files: list[str]) -> bool:
    """True when the pair touches at least one of the files."""
    return any(_touches(pair, file) for file in files)


def _hits(changed: list[str], pairs: list) -> list:
    """Return the pairs that touch at least one changed file, in result order."""
    return [pair for pair in pairs if _touches_any(pair, changed)]


def _others(changed: list[str], pairs: list) -> list:
    """Return the pairs that touch no changed file, in result order."""
    return [pair for pair in pairs if not _touches_any(pair, changed)]


def _span(side: dict) -> str:
    """Return file:start-end of one side of a pair."""
    file, start, end = side["file"], side["start_line"], side["end_line"]
    return f"{file}:{start}-{end}"


def _pair_reason(pair: dict) -> str:
    """Return the FAIL reason of one pair."""
    score = pair["score"]
    return f"{_span(pair['left'])} and {_span(pair['right'])} are duplicates at {score}"


def _warning_reasons(result: dict) -> list[str]:
    """Return one reason per dryer warning, in order."""
    return [f"dryer warning: {text}" for text in result["warnings"]]


def _missing_reasons(plan: dict, result: dict) -> list[str]:
    """Return one reason per asked file that has no scan summary, in plan order."""
    return [f"{file}: no scan summary" for file in plan["scan"] if file not in result["files"]]


def _extra_reasons(plan: dict, result: dict) -> list[str]:
    """Return one reason per scanned file that was not asked for, in sorted order."""
    return [f"{file}: scanned but not asked for" for file in sorted(result["files"]) if file not in plan["scan"]]


def _unknown_reasons(plan: dict, result: dict) -> list[str]:
    """Return one reason per asked file whose summary is None, in plan order."""
    files = result["files"]
    return [f"{file}: dryer knows no language" for file in plan["scan"] if file in files and files[file] is None]


def _not_scanned_reasons(changed: list[str], plan: dict) -> list[str]:
    """Return one reason per changed file that was not asked for, in changed order."""
    return [f"{file}: not scanned" for file in changed if file not in plan["scan"]]


def _evidence(changed: list[str], plan: dict, result: dict) -> list[str]:
    """Return the global evidence reasons in the order warnings, missing, extra, unknown, not scanned."""
    first = [*_warning_reasons(result), *_missing_reasons(plan, result), *_extra_reasons(plan, result)]
    return [*first, *_unknown_reasons(plan, result), *_not_scanned_reasons(changed, plan)]


def _file_outcome(file: str, result: dict, evidence: list[str]) -> dict:
    """Return the details of one changed file."""
    summary = result["files"].get(file)
    mine = _touching(result["pairs"], file)
    return _entry(_status(mine, evidence, summary), _counts(summary), mine)


def _combined(files: dict) -> str:
    """Return the combined status of the per-file details, in file order."""
    return verdict.combine(item["status"] for item in files.values())


def _decide_valid(changed: list[str], plan: dict, result: dict) -> dict:
    """Decide when the result has the right shape."""
    evidence = _evidence(changed, plan, result)
    files = {file: _file_outcome(file, result, evidence) for file in changed}
    hits = _hits(changed, result["pairs"])
    reasons = [*[_pair_reason(pair) for pair in hits], *evidence]
    details = _details(files, plan, _others(changed, result["pairs"]))
    return verdict.gate(_combined(files), reasons, details)


def _bad_shape(changed: list[str], plan: dict) -> dict:
    """Return the INCOMPLETE gate for a result of the wrong shape: every changed file INCOMPLETE."""
    files = {file: _entry(verdict.INCOMPLETE, (None, None), []) for file in changed}
    return verdict.gate(verdict.INCOMPLETE, [BAD_RESULT], _details(files, plan, []))


def decide(changed: list[str], plan: dict, result: Any) -> dict:
    """Return the gate 2 result for the changed Python files."""
    if not _well_formed(result):
        return _bad_shape(changed, plan)
    return _decide_valid(changed, plan, result)
