"""Reconcile the pinned Mutator scan and fresh per-form sweep evidence."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

from . import edn, verdict

_HEADER = re.compile(r"Scan: ([0-9]+) mutation sites in (.+)")
_ROW = re.compile(r"([1-9][0-9]*) .+  \[(.+)\]")
_SKIP = re.compile(r"Skipping(?: |$)")
_LEGEND = "* marks a function whose text changed since the last snapshot."
_OUTCOMES = ("killed", "survived", "uncovered")


@dataclass
class _Block:
    file: str
    declared: int | None
    rows: list[tuple[int, str]] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


@dataclass
class _Form:
    namespace: str
    data: edn.Document
    fresh: bool


@dataclass
class _File:
    sites: int | None = None
    counts: Counter = field(default_factory=Counter)
    reasons: list[str] = field(default_factory=list)


def _decimal(text):
    try:
        return int(text)
    except ValueError:
        return None


def _skip_reason(line):
    if line.startswith("Skipping test file "):
        return f"{line}; rename the changed source so it is not treated as a test file"
    return line


def _parse_row(block, line):
    prefix = f"{block.file}:"
    if line[:2] not in ("  ", "* ") or not line[2:].startswith(prefix):
        return None
    return _ROW.fullmatch(line[2:].removeprefix(prefix))


def _add_row(block, line, reasons):
    if block is None:
        reasons.append(f"scan: unexpected line outside a file header: {line!r}")
        return
    match = _parse_row(block, line)
    number = _decimal(match[1]) if match else None
    if number is None:
        block.reasons.append(f"{block.file}: malformed scan row {line!r}")
        return
    block.rows.append((number, match[2]))


def _scan_line(line, block, reasons):
    if _SKIP.match(line):
        return  # Skip diagnostics are attributed once, after reconciling all files.
    if line.strip() and line != _LEGEND:
        _add_row(block, line, reasons)


def _scan_blocks(output, reasons):
    blocks = defaultdict(list)
    block = None
    for line in output.splitlines():
        header = _HEADER.fullmatch(line)
        if header is None:
            _scan_line(line, block, reasons)
            continue
        block = _Block(header[2], _decimal(header[1]))
        blocks[block.file].append(block)
    return blocks


def _scan_file(file, blocks, result):
    if len(blocks) != 1:
        result.reasons.append(f"{file}: expected one scan header, got {len(blocks)}")
        return []
    block = blocks[0]
    result.sites = block.declared
    result.reasons.extend(block.reasons)
    if block.declared != len(block.rows):
        result.reasons.append(f"{file}: scan declared {block.declared} sites but listed {len(block.rows)}")
    # An unreadable or unlisted row can belong to any form in this file.
    return [] if result.reasons else block.rows


def _utc(value):
    if value.utcoffset() is None:
        raise ValueError("naive timestamp")
    return value.astimezone(UTC)


def _window(window):
    start, end = map(_utc, window)
    if end < start:
        raise ValueError("inverted sweep window")
    # stamp is whole-second, so stamp <= end equals stamp <= end truncated: end stays exact.
    return start.replace(microsecond=0), end


def _fresh(document, bounds):
    stamp = _utc(datetime.fromisoformat(document["tested_at"])).replace(microsecond=0)
    if bounds is None:
        return False
    if not bounds[0] <= stamp <= bounds[1]:
        raise ValueError("timestamp outside sweep window")
    return True


def _snapshot(file, text, bounds, reasons):
    try:
        document = edn.parse(text)
    except (ValueError, TypeError, RecursionError) as error:
        reasons.append(f"{file}: unreadable or malformed EDN: {error}")
        return []
    try:
        fresh = _fresh(document, bounds)
    except (ValueError, OverflowError) as error:
        reasons.append(f"{file}: invalid tested-at: {error}")
        fresh = False
    return [_Form(document["namespace"], data, fresh) for data in document["forms"]]


def _forms_by_file(snapshots, bounds, reasons):
    forms = defaultdict(list)
    for file, text in sorted(snapshots.items()):
        for form in _snapshot(file, text, bounds, reasons):
            forms[form.data["file"]].append(form)
    return forms


def _contains(form, line):
    return form.data["line"] <= line <= form.data["end_line"]


def _matching_forms(candidates, line):
    return [index for index, form in candidates if _contains(form, line)]


def _join(file, row, candidates, assigned, ambiguous):
    line, name = row
    matches = _matching_forms(candidates, line)
    if len(matches) == 1:
        assigned.update(matches)
        return None
    # A contested row cannot be ignored to make a candidate appear reconciled.
    ambiguous.update(matches)
    why = "ambiguous" if matches else "missing"
    return f"{file}:{line} [{name}]: {why} EDN form join"


def _assign(file, rows, forms, reasons):
    candidates = defaultdict(list)
    for index, form in enumerate(forms):
        candidates[form.data["id"]].append((index, form))
    assigned, ambiguous = Counter(), set()
    for row in rows:
        issue = _join(file, row, candidates[row[1]], assigned, ambiguous)
        if issue:
            reasons.append(issue)
    return assigned, ambiguous


def _balanced(data):
    return min(data[key] for key in (*_OUTCOMES, "sites")) >= 0 and edn.consistent({"forms": [data]})


def _check_form(data, assigned, copies):
    if copies != 1:
        return "duplicate form identity"
    if not 0 < data["line"] <= data["end_line"]:
        return "invalid line span"
    if not _balanced(data):
        return "negative or unbalanced mutation counts"
    return _count_issue(data, assigned)


def _count_issue(data, assigned):
    sites = data["sites"]
    if assigned != sites:
        return f"assigned {assigned} scan sites but EDN reports {sites}"
    return None


def _outcomes(label, data, result):
    result.counts.update({key: data[key] for key in _OUTCOMES})
    survived, uncovered = data["survived"], data["uncovered"]
    if survived:
        result.reasons.append(f"{label}: {survived} survived mutation(s)")
    if uncovered:
        hint = ("check coverage; if a test does reach the line, it may import another copy of the code than the one"
                " checked here (how the project has to be installed: ub-gates skill)")
        result.reasons.append(f"{label}: {uncovered} uncovered mutation(s); {hint}")


def _form_key(form):
    return form.namespace, form.data["id"]


def _judge_form(file, form, assigned, copies, contested, result):
    namespace, name = _form_key(form)
    label = f"{file} [{namespace}/{name}]"
    issue = _check_form(form.data, assigned, copies)
    if issue:
        result.reasons.append(f"{label}: {issue}")
    if not any((issue, contested, not form.fresh)):
        _outcomes(label, form.data, result)


def _reconcile(file, blocks, forms):
    result = _File()
    rows = _scan_file(file, blocks, result)
    assigned, ambiguous = _assign(file, rows, forms, result.reasons)
    # Span locates sites, but does not make a split identity into independent evidence.
    copies = Counter(map(_form_key, forms))
    for index, form in enumerate(forms):
        _judge_form(file, form, assigned[index], copies[_form_key(form)], index in ambiguous, result)
    return result


def _file_status(result):
    if any((result.counts["survived"], result.counts["uncovered"])):
        return verdict.FAIL
    if result.reasons:
        return verdict.INCOMPLETE
    return verdict.PASS if result.sites else verdict.NOT_APPLICABLE


def _file_details(result):
    return {"status": _file_status(result), "scan_sites": result.sites,
            "reasons": result.reasons, **{key: result.counts[key] for key in _OUTCOMES}}


def _run_reasons(label, run, codes):
    code, _, timed_out = run
    reasons = []
    if timed_out:
        reasons.append(f"{label}: timed out")
    if code not in codes:
        reasons.append(f"{label}: unexpected exit {code}")
    return reasons


def _bounds(window, storage_clean, reasons):
    if storage_clean is not True:
        reasons.append("mutation storage was not verified empty before the sweep")
    try:
        bounds = _window(window)
    except (ValueError, OverflowError) as error:
        reasons.append(f"invalid sweep window: {error}")
        return None
    return bounds if storage_clean is True else None


def _run_details(scan, sweep):
    reasons = _run_reasons("scan", scan, (0,))
    reasons.extend(_run_reasons("sweep", sweep, (0, 3)))
    return reasons


def _skip_path(line):
    if line.startswith("Skipping test file "):
        return line.removeprefix("Skipping test file ")
    body = line.removeprefix("Skipping ")
    return re.split(r": |; it is outside ", body)[0]


def _skip_targets(file, results):
    if not file.startswith("/"):
        return [file] if file in results else []
    # The pure gate has no copy root. A suffix is attributable only when unique.
    return [changed for changed in results if file.endswith(f"/{changed}")]


def _attach_skip(label, line, reasons, results):
    if not _SKIP.match(line):
        return
    targets = _skip_targets(_skip_path(line), results)
    destination = results[targets[0]].reasons if len(targets) == 1 else reasons
    destination.append(f"{label}: {_skip_reason(line)}")


def _attach_skips(scan, sweep, reasons, results):
    for label, run in (("scan", scan), ("sweep", sweep)):
        for line in run[1].splitlines():
            _attach_skip(label, line.lstrip() if label == "sweep" else line, reasons, results)


def _has_nonzero_counts(forms):
    return any(form.data[key] != 0 for form in forms for key in (*_OUTCOMES, "sites"))


def _unexpected_forms(forms, requested):
    return [
        f"{file}: unexpected nonzero EDN form"
        for file in sorted(forms.keys() - set(requested))
        if _has_nonzero_counts(forms[file])
    ]


def decide(changed, scan, sweep, snapshots, window, storage_clean):
    """Judge mutation evidence only; baseline and work-copy checks belong to the caller."""
    files = sorted(set(changed))
    reasons = _run_details(scan, sweep)
    blocks = _scan_blocks(scan[1], reasons)
    reasons.extend(f"{file}: unexpected scan header" for file in sorted(blocks.keys() - set(files)))
    forms = _forms_by_file(snapshots, _bounds(window, storage_clean, reasons), reasons)
    reasons.extend(_unexpected_forms(forms, files))
    results = {file: _reconcile(file, blocks[file], forms[file]) for file in files}
    _attach_skips(scan, sweep, reasons, results)
    return _verdict(sweep[0], reasons, results)


def decide_unrun(changed, scan):
    """Judge a scan when the test run collected no coverage data, so no sweep ran.

    With no coverage every listed site is uncovered; the scan rows still have
    to reconcile with their header, or the file stays INCOMPLETE.
    """
    code, output, _ = scan
    files = sorted(set(changed))
    reasons = _run_reasons("scan", scan, (0,))
    blocks = _scan_blocks(output, reasons)
    reasons.extend(f"{file}: unexpected scan header" for file in sorted(blocks.keys() - set(files)))
    results = {file: _unrun_file(file, blocks[file]) for file in files}
    for line in output.splitlines():
        _attach_skip("scan", line, reasons, results)
    return _verdict(code, reasons, results)


def _unrun_file(file, blocks):
    result = _File()
    rows = _scan_file(file, blocks, result)
    result.counts["uncovered"] = len(rows)
    if rows:
        result.reasons.append(f"{file}: {len(rows)} mutation sites uncovered: the test run collected no coverage data")
    return result


def _survivor_issue(code, results, reasons):
    if code == 3 and not any(result.counts["survived"] for result in results.values()):
        reasons.append("sweep: exit 3 without a corroborated survivor")


def _verdict(code, reasons, results):
    _survivor_issue(code, results, reasons)
    files = {}
    statuses = [verdict.INCOMPLETE] if reasons else []
    for file, result in results.items():
        detail = _file_details(result)
        files[file] = detail
        statuses.append(detail["status"])
        reasons.extend(result.reasons)
    return verdict.gate(verdict.combine(statuses), reasons, {"files": files})
