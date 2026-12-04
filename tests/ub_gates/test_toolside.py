"""Tests of the tool-side helper, with fake crapper and dryer modules planted in sys.modules."""

import json
import runpy
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.ub_gates import toolside

SCRIPT = Path(toolside.__file__)


def _plant(monkeypatch, name, **attrs):
    """Plant a fake module (and its fake parent package) in sys.modules."""
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    parent = name.partition(".")[0]
    monkeypatch.setitem(sys.modules, parent, types.ModuleType(parent))
    monkeypatch.setitem(sys.modules, name, module)


def _fn(name, namespace, complexity, start, end):
    """Build a fake crapper function object that also carries an extra attribute."""
    return SimpleNamespace(
        name=name, namespace=namespace, complexity=complexity, start_line=start, end_line=end, extra="x"
    )


@pytest.fixture
def crapper(monkeypatch):
    """Fake crapper: .py has a language, anything else has none; every call is recorded."""
    calls = {"language_of": [], "functions_in_file": []}

    def language_of(path):
        calls["language_of"].append(path)
        return "python" if path.endswith(".py") else None

    def functions_in_file(language, source, path, root):
        calls["functions_in_file"].append((language, source, path, root))
        return [_fn("zeta", "ns", 3, 10, 20), _fn("alpha", None, 1, 1, 5)]

    _plant(monkeypatch, "crapper.discover", language_of=language_of)
    _plant(monkeypatch, "crapper.languages", functions_in_file=functions_in_file)
    return calls


def _entry(file, start, end, nodes):
    """Build a fake dryer entry that also carries an extra attribute."""
    return SimpleNamespace(file=file, start_line=start, end_line=end, nodes=nodes, extra="e")


def _side(file, start, end):
    """Build a fake dryer pair side with an extra attribute."""
    return SimpleNamespace(file=file, start_line=start, end_line=end, extra="s")


@pytest.fixture
def dryer(monkeypatch):
    """Fake dryer: per-file entries and warnings come from the dict `table`; calls are recorded."""
    calls = {"language_of": [], "entries": [], "find": []}
    table = {}
    pairs = []

    def language_of(path):
        calls["language_of"].append(path)
        return "python" if path.endswith(".py") else None

    def entries_in_source(language, source, path, file):
        calls["entries"].append((language, source, path, file))
        return table[file]

    def find_duplicates(entries, threshold):
        calls["find"].append((list(entries), threshold))
        return pairs

    _plant(monkeypatch, "dryer.discover", language_of=language_of)
    _plant(monkeypatch, "dryer.extract", entries_in_source=entries_in_source)
    _plant(monkeypatch, "dryer.scan", find_duplicates=find_duplicates)
    return SimpleNamespace(calls=calls, table=table, pairs=pairs)


def test_constants():
    assert (toolside.MIN_LINES, toolside.MIN_NODES, toolside.THRESHOLD) == (4, 20, 0.8)


@pytest.mark.parametrize(
    ("start", "end", "nodes", "expected"),
    [
        (1, 4, 20, True),
        (1, 3, 20, False),
        (10, 12, 20, False),
        (10, 13, 20, True),
        (1, 4, 19, False),
        (1, 4, 100, True),
        (1, 100, 20, True),
        (1, 100, 19, False),
        (1, 3, 100, False),
        (5, 5, 0, False),
    ],
)
def test_keeps_needs_four_lines_and_twenty_nodes(start, end, nodes, expected):
    assert toolside.keeps(_entry("f", start, end, nodes)) is expected


def test_functions_maps_languages_and_none_in_one_call(tmp_path, crapper):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_bytes("# café\nx = 1\n".encode("utf-8"))
    (tmp_path / "notes.md").write_text("hi", encoding="utf-8")
    result = toolside.functions(tmp_path, ["pkg/a.py", "notes.md"])
    assert result == {
        "pkg/a.py": [
            {"name": "zeta", "namespace": "ns", "complexity": 3, "start_line": 10, "end_line": 20},
            {"name": "alpha", "namespace": None, "complexity": 1, "start_line": 1, "end_line": 5},
        ],
        "notes.md": None,
    }
    root = tmp_path.resolve().as_posix()
    assert crapper["functions_in_file"] == [
        ("python", "# café\nx = 1\n", f"{root}/pkg/a.py", root)
    ]
    assert crapper["language_of"] == [f"{root}/pkg/a.py", f"{root}/notes.md"]


def test_functions_with_no_files_is_empty(tmp_path, crapper):
    assert toolside.functions(tmp_path, []) == {}
    assert crapper["language_of"] == []


def test_functions_resolves_a_symlinked_root(tmp_path, crapper):
    real = tmp_path / "real"
    real.mkdir()
    (real / "a.py").write_text("x = 1\n", encoding="utf-8")
    link = tmp_path / "link"
    link.symlink_to(real)
    toolside.functions(link, ["a.py"])
    resolved = real.resolve().as_posix()
    assert crapper["functions_in_file"] == [("python", "x = 1\n", f"{resolved}/a.py", resolved)]
    assert crapper["language_of"] == [f"{resolved}/a.py"]


def test_functions_without_functions_gives_an_empty_list(tmp_path, monkeypatch):
    _plant(monkeypatch, "crapper.discover", language_of=lambda path: "python")
    _plant(monkeypatch, "crapper.languages", functions_in_file=lambda *args: [])
    (tmp_path / "a.py").write_text("", encoding="utf-8")
    assert toolside.functions(tmp_path, ["a.py"]) == {"a.py": []}


def _populate(root):
    """Write the three files of the duplicates tests."""
    (root / "a.py").write_text("aaa\n", encoding="utf-8")
    (root / "b.py").write_text("béb\n", encoding="utf-8")
    (root / "notes.md").write_text("md", encoding="utf-8")


def test_duplicates_reports_files_warnings_and_pairs(tmp_path, dryer):
    _populate(tmp_path)
    a_keep, a_low = _entry("a.py", 1, 8, 30), _entry("a.py", 9, 11, 30)
    b_one, b_two, b_few = _entry("b.py", 1, 4, 20), _entry("b.py", 5, 9, 25), _entry("b.py", 10, 20, 19)
    dryer.table["a.py"] = ((a_keep, a_low), "")
    dryer.table["b.py"] = ([b_one, b_two, b_few], "bad parse")
    dryer.pairs.extend(
        [
            SimpleNamespace(score=0.91, left=_side("a.py", 1, 8), right=_side("b.py", 1, 4), extra=1),
            SimpleNamespace(score=0.85, left=_side("b.py", 5, 9), right=_side("a.py", 1, 8), extra=2),
        ]
    )
    result = toolside.duplicates(tmp_path, ["a.py", "notes.md", "b.py"])
    assert result == {
        "files": {
            "a.py": {"entries": 1, "below": 1},
            "notes.md": None,
            "b.py": {"entries": 2, "below": 1},
        },
        "warnings": ["b.py:bad parse"],
        "pairs": [
            {
                "score": 0.91,
                "left": {"file": "a.py", "start_line": 1, "end_line": 8},
                "right": {"file": "b.py", "start_line": 1, "end_line": 4},
            },
            {
                "score": 0.85,
                "left": {"file": "b.py", "start_line": 5, "end_line": 9},
                "right": {"file": "a.py", "start_line": 1, "end_line": 8},
            },
        ],
    }
    root = tmp_path.as_posix()
    assert dryer.calls["language_of"] == [f"{root}/a.py", f"{root}/notes.md", f"{root}/b.py"]
    assert dryer.calls["entries"] == [
        ("python", "aaa\n", f"{root}/a.py", "a.py"),
        ("python", "béb\n", f"{root}/b.py", "b.py"),
    ]
    (searched, threshold), = dryer.calls["find"]
    assert threshold == 0.8
    assert len(searched) == 3
    assert searched[0] is a_keep and searched[1] is b_one and searched[2] is b_two


def test_duplicates_warning_texts_keep_file_order_and_skip_none(tmp_path, dryer):
    _populate(tmp_path)
    dryer.table["a.py"] = ([], "first")
    dryer.table["b.py"] = ([], "second")
    result = toolside.duplicates(tmp_path, ["b.py", "a.py"])
    assert result["warnings"] == ["b.py:second", "a.py:first"]
    dryer.table["a.py"] = ([], None)
    assert toolside.duplicates(tmp_path, ["a.py"])["warnings"] == []


def test_duplicates_with_no_files_still_asks_for_pairs(tmp_path, dryer):
    assert toolside.duplicates(tmp_path, []) == {"files": {}, "warnings": [], "pairs": []}
    assert dryer.calls["find"] == [([], 0.8)]


def test_duplicates_does_not_resolve_a_symlinked_root(tmp_path, dryer):
    real = tmp_path / "real"
    real.mkdir()
    (real / "a.py").write_text("x\n", encoding="utf-8")
    link = tmp_path / "link"
    link.symlink_to(real)
    dryer.table["a.py"] = ([], None)
    toolside.duplicates(link, ["a.py"])
    assert dryer.calls["entries"] == [("python", "x\n", f"{link.as_posix()}/a.py", "a.py")]


def test_main_functions_prints_sorted_json_and_returns_zero(tmp_path, crapper, capsys):
    (tmp_path / "a.py").write_text("x\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("y\n", encoding="utf-8")
    assert toolside.main(["functions", str(tmp_path), "b.md", "a.py"]) == 0
    captured = capsys.readouterr()
    expected = toolside.functions(tmp_path, ["b.md", "a.py"])
    assert captured.out == json.dumps(expected, sort_keys=True) + "\n"
    assert captured.out.index("a.py") < captured.out.index("b.md")
    assert captured.err == ""
    assert [call[2] for call in crapper["functions_in_file"]] == [
        f"{tmp_path.resolve().as_posix()}/a.py"
    ] * 2


def test_main_hands_a_path_root_and_the_files_in_order(monkeypatch, capsys):
    seen = []
    monkeypatch.setitem(toolside._COMMANDS, "functions", lambda root, files: seen.append((root, files)) or {})
    assert toolside.main(["functions", "/some/root", "z.py", "a.py"]) == 0
    assert seen == [(Path("/some/root"), ["z.py", "a.py"])]
    assert capsys.readouterr().out == "{}\n"


def test_main_duplicates_runs_the_duplicates_command(tmp_path, dryer, capsys):
    (tmp_path / "a.py").write_text("x\n", encoding="utf-8")
    dryer.table["a.py"] = ([_entry("a.py", 1, 9, 40)], None)
    assert toolside.main(["duplicates", str(tmp_path), "a.py"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "files": {"a.py": {"entries": 1, "below": 0}},
        "warnings": [],
        "pairs": [],
    }


def test_main_with_a_root_and_no_files_succeeds(tmp_path, crapper, capsys):
    assert toolside.main(["functions", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "{}\n"


@pytest.mark.parametrize("argv", [[], ["functions"], ["bogus", "/root", "a.py"], ["Functions", "/r"]])
def test_main_usage_errors_return_two(argv, capsys):
    assert toolside.main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("usage:")
    assert captured.err.count("\n") == 1


def test_script_exits_with_the_main_return_code(monkeypatch, tmp_path, crapper):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "functions", str(tmp_path)])
    with pytest.raises(SystemExit) as ok:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ok.value.code == 0
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "bogus", str(tmp_path)])
    with pytest.raises(SystemExit) as bad:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert bad.value.code == 2


def test_importing_the_module_does_not_run_main():
    assert runpy.run_path(str(SCRIPT), run_name="not_main")["MIN_LINES"] == 4


def _plant_walk(monkeypatch, found):
    """Plant a fake dryer.discover whose iter_source_files returns found; record its calls."""
    calls = []

    def iter_source_files(paths):
        calls.append(paths)
        return found

    _plant(monkeypatch, "dryer.discover", iter_source_files=iter_source_files)
    return calls


def test_walk_lists_relative_posix_paths_in_the_order_returned(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    _plant_walk(monkeypatch, [root / "b.py", root / "pkg" / "a.py"])
    assert toolside.walk(tmp_path, []) == {"files": ["b.py", "pkg/a.py"]}
    _plant_walk(monkeypatch, [root / "pkg" / "a.py", root / "b.py"])
    assert toolside.walk(tmp_path, []) == {"files": ["pkg/a.py", "b.py"]}


def test_walk_hands_dryer_the_resolved_root_alone(tmp_path, monkeypatch):
    calls = _plant_walk(monkeypatch, [])
    toolside.walk(tmp_path / "sub" / "..", [])
    assert calls == [[tmp_path.resolve()]]


def test_walk_ignores_the_files_argument(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    _plant_walk(monkeypatch, [root / "b.py"])
    assert toolside.walk(tmp_path, ["x.py"]) == toolside.walk(tmp_path, []) == {"files": ["b.py"]}


def test_walk_rejects_a_path_outside_the_root(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    _plant_walk(monkeypatch, [root / "b.py", root.parent / "elsewhere.py"])
    with pytest.raises(ValueError):
        toolside.walk(tmp_path, [])


def test_walk_of_nothing_is_an_empty_list(tmp_path, monkeypatch):
    _plant_walk(monkeypatch, [])
    assert toolside.walk(tmp_path, []) == {"files": []}


def test_main_walk_prints_sorted_json_and_returns_zero(tmp_path, monkeypatch, capsys):
    root = tmp_path.resolve()
    _plant_walk(monkeypatch, [root / "b.py", root / "a.py"])
    assert toolside.main(["walk", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == json.dumps({"files": ["b.py", "a.py"]}, sort_keys=True) + "\n"
    assert captured.err == ""


def test_usage_text_names_the_three_commands(capsys):
    assert toolside.main(["bogus", "/root"]) == 2
    assert capsys.readouterr().err == (
        "usage: toolside.py functions|duplicates|walk <root> <relative file>...\n"
    )
