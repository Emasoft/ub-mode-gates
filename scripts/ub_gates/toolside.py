"""Tool-side helper: run inside the interpreter that has crapper and dryer installed.

Started as `<interpreter> -B -I toolside.py <command> <root> <relative file>...`; prints one JSON object.
It imports no sibling module (-I gives it no project path) and the tool modules only inside functions.
"""

import importlib
import json
import sys
from pathlib import Path

MIN_LINES = 4
MIN_NODES = 20
THRESHOLD = 0.8

_FUNCTION_FIELDS = ("name", "namespace", "complexity", "start_line", "end_line")
_SPAN_FIELDS = ("file", "start_line", "end_line")


def _read(path: str) -> str:
    """Read a source file as UTF-8 text."""
    return Path(path).read_text(encoding="utf-8")


def _function_record(found) -> dict:
    """Copy the five fields of one crapper function object into a dict."""
    return {name: getattr(found, name) for name in _FUNCTION_FIELDS}


def _file_functions(language: str, root: Path, file: str) -> list[dict]:
    """List the functions crapper finds in one file, in the tool order."""
    path = (root / file).resolve().as_posix()
    found = importlib.import_module("crapper.languages").functions_in_file(
        language, _read(path), path, root.resolve().as_posix()
    )
    return [_function_record(item) for item in found]


def functions(root: Path, files: list[str]) -> dict:
    """Map each file to its crapper functions, or to None when crapper knows no language for it."""
    language_of = importlib.import_module("crapper.discover").language_of
    result = {}
    for file in files:
        language = language_of((root / file).resolve().as_posix())
        result[file] = None if language is None else _file_functions(language, root, file)
    return result


def keeps(entry) -> bool:
    """True when a dryer entry spans at least MIN_LINES lines and has at least MIN_NODES nodes."""
    return entry.end_line - entry.start_line + 1 >= MIN_LINES and entry.nodes >= MIN_NODES


def _kept(entries) -> list:
    """Keep the entries that pass keeps, in order."""
    return [entry for entry in entries if keeps(entry)]


def _warnings(file: str, warning) -> list[str]:
    """Return one file:warning text for a non-empty warning, else an empty list."""
    return [f"{file}:{warning}"] if warning else []


def _scan_file(language_of, root: Path, file: str) -> tuple:
    """Return (summary or None, warnings, kept entries) for one file."""
    path = (root / file).as_posix()
    language = language_of(path)
    if language is None:
        return None, [], []
    entries, warning = importlib.import_module("dryer.extract").entries_in_source(
        language, _read(path), path, file
    )
    kept = _kept(entries)
    summary = {"entries": len(kept), "below": len(entries) - len(kept)}
    return summary, _warnings(file, warning), kept


def _span(side) -> dict:
    """Copy the file and line range of one side of a duplicate pair."""
    return {name: getattr(side, name) for name in _SPAN_FIELDS}


def _pair(found) -> dict:
    """Turn one dryer duplicate into a plain dict."""
    return {"score": found.score, "left": _span(found.left), "right": _span(found.right)}


def duplicates(root: Path, files: list[str]) -> dict:
    """Scan the files with dryer and report per-file counts, warnings and the duplicate pairs."""
    language_of = importlib.import_module("dryer.discover").language_of
    summaries, warnings, kept = {}, [], []
    for file in files:
        summaries[file], found_warnings, found_kept = _scan_file(language_of, root, file)
        warnings.extend(found_warnings)
        kept.extend(found_kept)
    pairs = importlib.import_module("dryer.scan").find_duplicates(kept, THRESHOLD)
    return {"files": summaries, "warnings": warnings, "pairs": [_pair(item) for item in pairs]}


def _relative(root: Path, path: Path) -> str:
    """Return the posix text of a walked file relative to the resolved root; a path outside it raises ValueError."""
    return path.relative_to(root).as_posix()


def walk(root: Path, files: list[str]) -> dict:
    """List the source files dryer analyses when it is given the root alone, relative to the root; files is ignored."""
    resolved = root.resolve()
    found = importlib.import_module("dryer.discover").iter_source_files([resolved])
    return {"files": [_relative(resolved, path) for path in found]}


_COMMANDS = {"functions": functions, "duplicates": duplicates, "walk": walk}


def _usage() -> int:
    """Print the usage line to stderr and return the usage exit code."""
    print("usage: toolside.py functions|duplicates|walk <root> <relative file>...", file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    """Run one command and print its result as sorted-key JSON; return the exit code."""
    if len(argv) < 2:
        return _usage()
    command, root, *files = argv
    handler = _COMMANDS.get(command)
    if handler is None:
        return _usage()
    print(json.dumps(handler(Path(root), files), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
