"""LCOV tracefile parsing and the CRAP decision, in integers only."""

LIMIT = 10
Pairs = list[tuple[int, int]]
Records = dict[str, Pairs]


def _fields(payload: str, allowed: tuple[int, ...]) -> list[str]:
    """Split a record payload on commas and check the field count."""
    fields = payload.split(",")
    if len(fields) not in allowed:
        raise ValueError(f"bad record payload: {payload!r}")
    return fields

def _valid_record(line: int, count: int) -> tuple[int, int]:
    """Reject a line number below 1 or a negative count: such a record would fall outside every span."""
    if line < 1 or count < 0:
        raise ValueError(f"bad record numbers: {line}, {count}")
    return line, count


def _parse_da(payload: str) -> tuple[int, int]:
    """Read a DA record into (line, hits); an optional checksum is ignored."""
    fields = _fields(payload, (2, 3))
    return _valid_record(int(fields[0]), int(fields[1]))


def _parse_brda(payload: str) -> tuple[int, int]:
    """Read a BRDA record into (line, taken); a dash counts as 0.

    Why: coverage.py writes the branch field as free text ("jump to line 3", "exit the module"), not the integer of
    the LCOV format, and crapper reads that report, so a stricter parse made every project with branch coverage
    INCOMPLETE (live row A-BRANCH, 2026-12-13). Only a missing label is refused; line, block and taken stay integers.
    """
    fields = _fields(payload, (4,))
    if not fields[2]:
        raise ValueError(f"bad branch label: {payload!r}")
    line, _block = int(fields[0]), int(fields[1])
    taken = 0 if fields[3] == "-" else int(fields[3])
    return _valid_record(line, taken)


_ADDERS = {"DA": ("lines", _parse_da), "BRDA": ("branches", _parse_brda)}


def _add(current: Records | None, key: str, payload: str) -> None:
    """Append one DA or BRDA record to the open source file."""
    if current is None:
        raise ValueError(f"{key} record outside a source file: {payload!r}")
    name, parser = _ADDERS[key]
    current[name].append(parser(payload))


def parse(text: str) -> dict[str, Records]:
    """Parse LCOV text into {SF path: {lines: [(line, hits)], branches: [(line, taken)]}}."""
    files: dict[str, Records] = {}
    current: Records | None = None
    for raw in text.splitlines():
        key, _, payload = raw.partition(":")
        if key == "SF":
            current = files.setdefault(payload, {"lines": [], "branches": []})
        elif key == "end_of_record":
            current = None
        elif key in _ADDERS:
            _add(current, key, payload)
    return files


def _in_span(items: Pairs, first_line: int, last_line: int) -> Pairs:
    """Keep the records whose line lies in first_line..last_line inclusive."""
    return [item for item in items if first_line <= item[0] <= last_line]


def span_counts(records: Records, first_line: int, last_line: int) -> tuple[int, int]:
    """Return (covered, total) from the branch records of the span, else its line records."""
    chosen = _in_span(records["branches"], first_line, last_line)
    chosen = chosen or _in_span(records["lines"], first_line, last_line)
    return sum(1 for item in chosen if item[1] > 0), len(chosen)


def _check(complexity: int, covered: int, total: int) -> None:
    """Reject complexity below 1, negative covered, or covered above total."""
    if complexity < 1 or covered < 0 or covered > total:
        raise ValueError(f"bad counts: {complexity}, {covered}, {total}")


def crap_fails(complexity: int, covered: int, total: int) -> bool:
    """True when the function fails gate 1; the formula already fails complexity 10 or more."""
    _check(complexity, covered, total)
    if total == 0:
        # No record means coverage 0, the same as one record that was not hit. A separate
        # comparison here would hold a mutant no test can kill (c*c+c is never exactly 10).
        total = 1
    return complexity * complexity * (total - covered) ** 3 >= (LIMIT - complexity) * total**3
