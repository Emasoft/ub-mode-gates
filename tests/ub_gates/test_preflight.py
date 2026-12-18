"""Tests of the preflight decision and of every collector that feeds it.

Real processes are few on purpose: every mutant run executes this whole file. A real git repository,
a real interpreter and a real failing start are exercised once each; everything else fakes the
process layer (_run, _git, module_imports, _parses) and asserts the arguments and the handling.
"""

import copy
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.ub_gates import preflight

NAMES = ("crapper", "dryer", "mutator")
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}


def _tools(**overrides):
    tools = {
        name: {"placed": True, "imports": True, "head": preflight.PINS[name], "dirty": False} for name in NAMES
    }
    for name, fact in overrides.items():
        tools[name] = fact
    return tools


def _source(**changes):
    source = {"path": "a.py", "inside_root": True, "skip_part": None, "utf8": True, "parses": True}
    source.update(changes)
    return source


def _facts(**changes):
    facts = {
        "tests_allowed": True,
        "tools": _tools(),
        "grammar": {"expected": {"a.bin": "h1", "b.bin": "h2"}, "actual": {"a.bin": "h1", "b.bin": "h2"}},
        "interpreter": "/p/.venv/bin/python",
        "pytest_project": True,
        "imports": {"coverage": True, "pytest": True},
        "sources": [_source()],
    }
    facts.update(copy.deepcopy(changes))
    return facts


def _done(code, out=""):
    return subprocess.CompletedProcess([], code, stdout=out)


def _forbid_spawn(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no process may start here")

    monkeypatch.setattr(subprocess, "run", fail)


def _fake_run(monkeypatch, result):
    calls = []

    def fake(command, env=None):
        calls.append((command, env))
        return result

    monkeypatch.setattr(preflight, "_run", fake)
    return calls


def _fake_git(monkeypatch, result):
    calls = []

    def fake(folder, *args):
        calls.append((folder, args))
        return result

    monkeypatch.setattr(preflight, "_git", fake)
    return calls


# ---- constants


def test_pins_are_the_three_proven_commits():
    assert preflight.PINS == {
        "crapper": "fdd0c01387e4211c74b23c2cdd11c06d90883838",
        "dryer": "ad371d460854b937039410d2c3889a4da94a753a",
        "mutator": "264dc965fa79b60942018143e7e323b517635a69",
    }
    assert preflight.TOOL_NAMES == NAMES


ALL_SKIP = (
    ".git", ".hg", ".svn", ".idea", ".venv", "venv", "node_modules", "vendor", "target", "dist",
    "build", "out", "coverage", ".metrics", "testdata", "__pycache__", ".clj-kondo", ".build",
    ".swiftpm", "DerivedData",
)  # fmt: skip


def test_skip_dirs_are_the_union_of_the_two_tools():
    assert preflight.SKIP_DIRS == frozenset(ALL_SKIP)


def test_tool_layout_constants():
    assert preflight.TOOL_PYTHON == "envs/ub/bin/python"
    assert preflight.GRAMMAR_LOCK == "lock/grammar.lock.json"
    assert preflight.GRAMMAR_DIR == "grammar-home"


# ---- check: the decision


def test_check_passes_when_every_fact_holds():
    assert preflight.check(_facts()) == []


def test_check_with_no_sources_passes():
    assert preflight.check(_facts(sources=[])) == []


def test_check_policy_forbidding_tests_is_the_only_reason():
    bad = _facts(tests_allowed=False, interpreter=None, pytest_project=False)
    assert preflight.check(bad) == ["policy: tests are not allowed to run here"]


def test_check_policy_alone_needs_no_other_fact():
    assert preflight.check({"tests_allowed": False}) == ["policy: tests are not allowed to run here"]


@pytest.mark.parametrize("name", NAMES)
def test_check_tool_that_does_not_import(name):
    fact = {"imports": False, "head": preflight.PINS[name], "dirty": False}
    assert preflight.check(_facts(tools=_tools(**{name: fact}))) == [
        f"{name}: module does not import with the tool interpreter"
    ]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("head", ["0" * 40, None])
def test_check_tool_head_is_not_the_pin(name, head):
    fact = {"placed": True, "imports": True, "head": head, "dirty": False}
    assert preflight.check(_facts(tools=_tools(**{name: fact}))) == [
        f"{name}: clone head is not the pinned commit {preflight.PINS[name]}"
    ]


@pytest.mark.parametrize("name", NAMES)
def test_check_tool_clone_that_is_dirty(name):
    fact = {"placed": True, "imports": True, "head": preflight.PINS[name], "dirty": True}
    assert preflight.check(_facts(tools=_tools(**{name: fact}))) == [
        f"{name}: clone is dirty or its state cannot be read"
    ]


def test_check_tool_with_every_fact_missing_fails_all_three():
    tools = _tools()
    del tools["dryer"]
    pin = preflight.PINS["dryer"]
    assert preflight.check(_facts(tools=tools)) == [
        "dryer: module does not import with the tool interpreter",
        f"dryer: clone head is not the pinned commit {pin}",
        "dryer: clone is dirty or its state cannot be read",
    ]


def test_check_tool_without_a_dirty_fact_counts_as_dirty():
    tools = _tools(crapper={"placed": True, "imports": True, "head": preflight.PINS["crapper"]})
    assert preflight.check(_facts(tools=tools)) == ["crapper: clone is dirty or its state cannot be read"]


@pytest.mark.parametrize("name", NAMES)
def test_check_tool_module_outside_its_src_names_where_it_resolves(name):
    fact = {"location": "/alt/x/__init__.py", "placed": False, "imports": False, "head": preflight.PINS[name]}
    fact["dirty"] = False
    assert preflight.check(_facts(tools=_tools(**{name: fact}))) == [
        f"{name}: module resolves to /alt/x/__init__.py, outside {name}/src of the tool folder"
    ]


def test_check_tool_without_a_placed_fact_does_not_import():
    tools = _tools(dryer={"imports": True, "head": preflight.PINS["dryer"], "dirty": False})
    assert preflight.check(_facts(tools=tools)) == ["dryer: module does not import with the tool interpreter"]


def test_check_reasons_follow_the_tool_order():
    bad = {"imports": False, "head": None, "dirty": True}
    reasons = preflight.check(_facts(tools=_tools(mutator=bad, crapper=bad)))
    assert [reason.split(":")[0] for reason in reasons] == ["crapper"] * 3 + ["mutator"] * 3


def test_check_grammar_empty_record_is_a_reason_even_with_files():
    grammar = {"expected": {}, "actual": {"a.bin": "h1"}}
    assert preflight.check(_facts(grammar=grammar)) == ["grammar: no expected hashes are recorded"]


def test_check_grammar_empty_record_and_no_files_is_a_reason():
    grammar = {"expected": {}, "actual": {}}
    assert preflight.check(_facts(grammar=grammar)) == ["grammar: no expected hashes are recorded"]


def test_check_grammar_file_that_is_missing():
    grammar = {"expected": {"a.bin": "h1", "b.bin": "h2"}, "actual": {"a.bin": "h1"}}
    assert preflight.check(_facts(grammar=grammar)) == [
        "grammar: b.bin is missing or differs from its recorded sha256"
    ]


def test_check_grammar_files_that_differ_are_sorted():
    grammar = {
        "expected": {"b.bin": "h2", "a.bin": "h1", "c.bin": "h3"},
        "actual": {"a.bin": "x", "b.bin": "y", "c.bin": "h3"},
    }
    assert preflight.check(_facts(grammar=grammar)) == [
        "grammar: a.bin is missing or differs from its recorded sha256",
        "grammar: b.bin is missing or differs from its recorded sha256",
    ]


def test_check_grammar_extra_file_is_not_a_reason():
    grammar = {"expected": {"a.bin": "h1"}, "actual": {"a.bin": "h1", "z.bin": "h9"}}
    assert preflight.check(_facts(grammar=grammar)) == []


def test_check_project_without_interpreter():
    bad = _facts(interpreter=None)
    assert preflight.check(bad) == ["project: no .venv/bin/python or venv/bin/python"]


def test_check_project_that_is_not_pytest():
    assert preflight.check(_facts(pytest_project=False)) == ["project: not a pytest project"]


@pytest.mark.parametrize("name", ["coverage", "pytest"])
def test_check_project_module_that_does_not_import(name):
    imports = {"coverage": True, "pytest": True, name: False}
    assert preflight.check(_facts(imports=imports)) == [f"project: interpreter cannot import {name}"]


def test_check_project_module_with_no_import_fact_fails():
    assert preflight.check(_facts(imports={"coverage": True})) == ["project: interpreter cannot import pytest"]


def test_check_project_reasons_keep_their_order():
    bad = _facts(interpreter=None, pytest_project=False, imports={"coverage": False, "pytest": False})
    assert preflight.check(bad) == [
        "project: no .venv/bin/python or venv/bin/python",
        "project: not a pytest project",
        "project: interpreter cannot import coverage",
        "project: interpreter cannot import pytest",
    ]


def test_check_source_outside_the_root_has_one_reason():
    outside = _source(path="../x.py", inside_root=False, skip_part="build", utf8=False, parses=False)
    assert preflight.check(_facts(sources=[outside])) == ["../x.py: lies outside the project root"]


def test_check_source_under_a_skip_directory():
    under = _source(path="build/x.py", skip_part="build")
    assert preflight.check(_facts(sources=[under])) == ["build/x.py: is under skip directory build"]


def test_check_source_that_is_not_utf8_has_one_reason():
    bad = _source(path="x.py", utf8=False, parses=False)
    assert preflight.check(_facts(sources=[bad])) == ["x.py: is not readable UTF-8 text"]


def test_check_source_that_does_not_parse():
    bad = _source(path="x.py", parses=False)
    assert preflight.check(_facts(sources=[bad])) == ["x.py: does not parse with the project interpreter"]


def test_check_source_under_skip_that_does_not_parse_has_two_reasons():
    bad = _source(path="venv/x.py", skip_part="venv", parses=False)
    assert preflight.check(_facts(sources=[bad])) == [
        "venv/x.py: is under skip directory venv",
        "venv/x.py: does not parse with the project interpreter",
    ]


def test_check_every_source_is_judged():
    sources = [_source(path="a.py"), _source(path="b.py", parses=False), _source(path="c.py", utf8=False)]
    assert preflight.check(_facts(sources=sources)) == [
        "b.py: does not parse with the project interpreter",
        "c.py: is not readable UTF-8 text",
    ]


def test_check_sections_are_in_one_fixed_order():
    pin = preflight.PINS["dryer"]
    bad = _facts(
        tools=_tools(dryer={"imports": True, "head": None, "dirty": False}),
        grammar={"expected": {}, "actual": {}},
        pytest_project=False,
        sources=[_source(path="x.py", parses=False)],
    )
    assert preflight.check(bad) == [
        f"dryer: clone head is not the pinned commit {pin}",
        "grammar: no expected hashes are recorded",
        "project: not a pytest project",
        "x.py: does not parse with the project interpreter",
    ]


# ---- _run and _git


def test_run_of_a_program_that_does_not_exist_is_none():
    assert preflight._run(["/nonexistent/preflight-program"]) is None


def test_run_passes_the_limit_and_the_flags(monkeypatch):
    seen = {}

    def fake(command, **kwargs):
        seen.update(kwargs, command=command)
        return "result"

    monkeypatch.setattr(subprocess, "run", fake)
    assert preflight._run(["x", "y"], {"E": "1"}) == "result"
    assert seen == {
        "command": ["x", "y"],
        "capture_output": True,
        "text": True,
        "errors": "replace",
        "timeout": 60,
        "env": {"E": "1"},
        "check": False,
    }


def test_run_without_env_passes_none(monkeypatch):
    seen = {}
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: seen.update(kwargs))
    preflight._run(["x"])
    assert seen["env"] is None


def test_run_that_times_out_is_none(monkeypatch):
    def fake(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", fake)
    assert preflight._run(["x"]) is None


@pytest.mark.parametrize(
    "result, expected",
    [
        (None, False),
        (subprocess.CompletedProcess([], 0), True),
        (subprocess.CompletedProcess([], 1), False),
        (subprocess.CompletedProcess([], 3), False),
    ],
)
def test_succeeded(result, expected):
    assert preflight._succeeded(result) is expected


def test_git_names_the_git_directory_and_cuts_every_outside_setting(monkeypatch, tmp_path):
    calls = _fake_run(monkeypatch, None)
    monkeypatch.setenv("PREFLIGHT_MARK", "kept")
    (tmp_path / ".git").mkdir()
    preflight._git(tmp_path, "status", "--porcelain")
    command, env = calls[0]
    assert command == ["git", f"--git-dir={tmp_path}/.git", f"--work-tree={tmp_path}", "status", "--porcelain"]
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["PREFLIGHT_MARK"] == "kept"


def test_git_without_a_git_directory_runs_nothing(monkeypatch, tmp_path):
    _forbid_spawn(monkeypatch)
    assert preflight._git(tmp_path, "status") is None


# ---- clone_head and clone_dirty: faked git


@pytest.mark.parametrize(
    "result, expected",
    [(_done(0, " abc123\n"), "abc123"), (_done(1, "abc123\n"), None), (None, None)],
)
def test_clone_head_handles_the_git_result(monkeypatch, result, expected):
    calls = _fake_git(monkeypatch, result)
    assert preflight.clone_head(Path("/c")) == expected
    assert calls == [(Path("/c"), ("rev-parse", "HEAD"))]


@pytest.mark.parametrize(
    "result, expected",
    [
        (_done(0, ""), False),
        (_done(0, "\n"), False),
        (_done(0, " M f.txt\n"), True),
        (_done(0, "?? new.txt\n"), True),
        (_done(1, ""), True),
        (_done(128, "?? x\n"), True),
        (None, True),
    ],
)
def test_clone_dirty_handles_the_git_result(monkeypatch, result, expected):
    calls = _fake_git(monkeypatch, result)
    assert preflight.clone_dirty(Path("/c")) is expected
    assert calls == [(Path("/c"), ("status", "--porcelain"))]


# ---- clone_head and clone_dirty: one real repository


GIT_TEST = ("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")


def _git_test(folder, *args):
    """The program is the fixed word git and no shell is used; only the arguments vary."""
    subprocess.run([*GIT_TEST, *args], cwd=folder, check=True, capture_output=True, text=True, timeout=60, env=GIT_ENV)


@pytest.fixture(scope="module")
def clone(tmp_path_factory):
    """A repository with one empty commit and an untracked plain folder inside it."""
    folder = tmp_path_factory.mktemp("tools") / "json"
    (folder / "plain").mkdir(parents=True)
    _git_test(folder, "init", "-q")
    _git_test(folder, "commit", "-q", "--allow-empty", "-m", "m")
    return folder


def _head_from_files(folder):
    ref = (folder / ".git" / "HEAD").read_text().strip().removeprefix("ref: ")
    return (folder / ".git" / ref).read_text().strip()


def test_real_clone_head_is_the_commit(clone):
    head = _head_from_files(clone)
    assert len(head) == 40
    assert preflight.clone_head(clone) == head


def test_real_clone_head_of_a_folder_inside_a_repository_is_unknown(clone):
    assert preflight.clone_head(clone / "plain") is None


def test_real_clone_dirty_of_a_clean_clone_is_false(clone):
    assert preflight.clone_dirty(clone) is False


def test_real_clone_dirty_with_an_untracked_file_is_true(clone, tmp_path):
    shutil.copytree(clone, tmp_path / "json")
    (tmp_path / "json" / "new.txt").write_text("changed\n")
    assert preflight.clone_dirty(tmp_path / "json") is True


# ---- module_imports and tool_facts


@pytest.mark.parametrize("result, expected", [(_done(0), True), (_done(1), False), (None, False)])
def test_module_imports_runs_an_isolated_interpreter(monkeypatch, result, expected):
    calls = _fake_run(monkeypatch, result)
    assert preflight.module_imports(sys.executable, "json") is expected
    assert calls == [([sys.executable, "-B", "-I", "-c", "import json"], {"PATH": os.defpath})]


@pytest.mark.parametrize("interpreter, name", [("/no/such/python", "json"), (sys.executable, "json; evil()"), (sys.executable, "")])
def test_module_imports_refuses_a_bad_interpreter_or_name(monkeypatch, interpreter, name):
    _forbid_spawn(monkeypatch)
    assert preflight.module_imports(interpreter, name) is False


def test_real_module_imports_true():
    assert preflight.module_imports(sys.executable, "json") is True


def test_real_module_imports_is_false_for_a_folder_in_the_working_folder(tmp_path, monkeypatch):
    (tmp_path / "shadow_module_zz").mkdir()
    monkeypatch.chdir(tmp_path)
    assert preflight.module_imports(sys.executable, "shadow_module_zz") is False


def test_tool_facts_uses_the_tool_interpreter_and_the_clone_folder(tmp_path, monkeypatch):
    _forbid_spawn(monkeypatch)
    calls = []
    origin = str(tmp_path / "dryer" / "src" / "dryer" / "__init__.py")
    monkeypatch.setattr(preflight, "module_locations", lambda interpreter, name: calls.append(("locate", name)) or [origin])
    monkeypatch.setattr(preflight, "module_imports", lambda interpreter, name: calls.append((interpreter, name)) or True)
    monkeypatch.setattr(preflight, "clone_head", lambda folder: "head:" + folder.name)
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: folder.parent == tmp_path)
    assert preflight.tool_facts(tmp_path, "dryer") == {
        "location": origin, "placed": True, "imports": True, "head": "head:dryer", "dirty": True,
    }
    assert calls == [("locate", "dryer"), (str(tmp_path / "envs" / "ub" / "bin" / "python"), "dryer")]


def test_tool_facts_passes_on_an_import_that_fails(tmp_path, monkeypatch):
    _forbid_spawn(monkeypatch)
    origin = str(tmp_path / "mutator" / "src" / "mutator.py")
    monkeypatch.setattr(preflight, "module_locations", lambda interpreter, name: [origin])
    monkeypatch.setattr(preflight, "module_imports", lambda interpreter, name: False)
    monkeypatch.setattr(preflight, "clone_head", lambda folder: None)
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: False)
    assert preflight.tool_facts(tmp_path, "mutator") == {
        "location": origin, "placed": True, "imports": False, "head": None, "dirty": False,
    }


# ---- grammar


def test_folder_hashes_cover_nested_files_and_skip_folders(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.bin").write_bytes(b"one")
    (tmp_path / "sub" / "b.bin").write_bytes(b"two")
    assert preflight.folder_hashes(tmp_path) == {
        "a.bin": hashlib.sha256(b"one").hexdigest(),
        "sub/b.bin": hashlib.sha256(b"two").hexdigest(),
    }


def test_folder_hashes_of_empty_or_missing_folder_are_empty(tmp_path):
    assert preflight.folder_hashes(tmp_path) == {}
    assert preflight.folder_hashes(tmp_path / "none") == {}


def test_read_lock_reads_a_json_object(tmp_path):
    (tmp_path / "l.json").write_text("{\"a.bin\": \"h1\"}", encoding="utf-8")
    assert preflight.read_lock(tmp_path / "l.json") == {"a.bin": "h1"}


@pytest.mark.parametrize("content", [b"", b"not json", b"[1, 2]", b"\"text\"", b"\xff\xfe"])
def test_read_lock_of_anything_else_is_empty(tmp_path, content):
    (tmp_path / "l.json").write_bytes(content)
    assert preflight.read_lock(tmp_path / "l.json") == {}


def test_read_lock_of_a_missing_file_is_empty(tmp_path):
    assert preflight.read_lock(tmp_path / "none.json") == {}


def test_grammar_facts_read_the_lock_and_the_folder(tmp_path):
    (tmp_path / "grammar-home").mkdir()
    (tmp_path / "grammar-home" / "a.bin").write_bytes(b"one")
    (tmp_path / "lock").mkdir()
    (tmp_path / "lock" / "grammar.lock.json").write_text("{\"a.bin\": \"h1\"}", encoding="utf-8")
    assert preflight.grammar_facts(tmp_path) == {
        "expected": {"a.bin": "h1"},
        "actual": {"a.bin": hashlib.sha256(b"one").hexdigest()},
    }


# ---- project


def test_project_interpreter_none_when_neither_exists(tmp_path):
    assert preflight.project_interpreter(tmp_path) is None


def test_project_interpreter_prefers_dot_venv(tmp_path):
    for folder in (".venv", "venv"):
        (tmp_path / folder / "bin").mkdir(parents=True)
        (tmp_path / folder / "bin" / "python").write_text("")
    assert preflight.project_interpreter(tmp_path) == str(tmp_path / ".venv" / "bin" / "python")


def test_project_interpreter_falls_back_to_venv(tmp_path):
    (tmp_path / ".venv" / "bin" / "python").mkdir(parents=True)  # a folder is not an interpreter
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    (tmp_path / "venv" / "bin" / "python").write_text("")
    assert preflight.project_interpreter(tmp_path) == str(tmp_path / "venv" / "bin" / "python")


def test_project_interpreter_is_not_resolved(tmp_path):
    (tmp_path / "real").write_text("")
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").symlink_to(tmp_path / "real")
    assert preflight.project_interpreter(tmp_path) == str(tmp_path / ".venv" / "bin" / "python")


def test_pytest_project_empty_folder_is_not(tmp_path):
    assert preflight.pytest_project(tmp_path) is False


@pytest.mark.parametrize("name", ["pytest.ini", "conftest.py"])
def test_pytest_project_marker_file_is(tmp_path, name):
    (tmp_path / name).write_text("")
    assert preflight.pytest_project(tmp_path) is True


@pytest.mark.parametrize("name", ["pyproject.toml", "setup.cfg", "tox.ini"])
def test_pytest_project_settings_file_that_names_pytest_is(tmp_path, name):
    (tmp_path / name).write_bytes(b"\xff[tool.pytest]")
    assert preflight.pytest_project(tmp_path) is True


@pytest.mark.parametrize("name", ["pyproject.toml", "setup.cfg", "tox.ini"])
def test_pytest_project_settings_file_without_pytest_is_not(tmp_path, name):
    (tmp_path / name).write_text("[tool.other]")
    assert preflight.pytest_project(tmp_path) is False


def test_pytest_project_setup_py_naming_pytest_is_not(tmp_path):
    (tmp_path / "setup.py").write_text("pytest")
    assert preflight.pytest_project(tmp_path) is False


def test_pytest_project_marker_that_is_a_folder_is_not(tmp_path):
    (tmp_path / "pytest.ini").mkdir()
    (tmp_path / "conftest.py").mkdir()
    assert preflight.pytest_project(tmp_path) is False


def test_import_facts_follow_module_imports(monkeypatch):
    monkeypatch.setattr(preflight, "module_imports", lambda interpreter, name: name == "coverage")
    assert preflight._import_facts("x") == {"coverage": True, "pytest": False}


def test_import_facts_without_interpreter_import_nothing(monkeypatch):
    def fail(interpreter, name):
        raise AssertionError("nothing may run without an interpreter")

    monkeypatch.setattr(preflight, "module_imports", fail)
    assert preflight._import_facts(None) == {"coverage": False, "pytest": False}


# ---- sources


@pytest.mark.parametrize("name", ALL_SKIP)
def test_skip_part_names_every_skip_folder(name):
    assert preflight.skip_part(Path(name) / "x.py") == name


@pytest.mark.parametrize(
    "relative, expected",
    [
        ("x.py", None),
        ("build", None),  # a file named like a skip folder is not under one
        ("venv", None),
        ("src/ok/x.py", None),
        ("a/build/x.py", "build"),
        ("a/b/venv/c/x.py", "venv"),
        ("node_modules/build/x.py", "node_modules"),
    ],
)
def test_skip_part(relative, expected):
    assert preflight.skip_part(Path(relative)) == expected


@pytest.mark.parametrize("result, expected", [(_done(0), True), (_done(1), False), (None, False)])
def test_parses_runs_an_isolated_interpreter_on_the_file(monkeypatch, tmp_path, result, expected):
    calls = _fake_run(monkeypatch, result)
    source = tmp_path / "a.py"
    source.write_text("x = 1\n")
    assert preflight._parses(sys.executable, source) is expected
    assert calls == [([sys.executable, "-B", "-I", "-c", preflight.PARSE_CODE, str(source)], {"PATH": os.defpath})]


def test_parses_refuses_a_missing_interpreter_or_a_non_file(monkeypatch, tmp_path):
    _forbid_spawn(monkeypatch)
    source = tmp_path / "a.py"
    source.write_text("x = 1\n")
    assert preflight._parses("/no/such/python", source) is False
    assert preflight._parses(sys.executable, tmp_path / "missing.py") is False
    assert preflight._parses(sys.executable, tmp_path) is False


def test_launched_python_inherits_only_path(monkeypatch, tmp_path):
    """Both Python launches pass PATH only at the process boundary: a parent marker and a bogus parent PATH must not reach them."""
    monkeypatch.setenv("PREFLIGHT_PARENT_MARKER", "leaked")
    monkeypatch.setenv("PATH", "/nonexistent/parent/path")
    calls = []
    source = tmp_path / "a.py"
    source.write_text("x = 1\n")

    def fake(command, **kwargs):
        calls.append((command, kwargs["env"]))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake)
    imported = preflight.module_imports(sys.executable, "json")
    parsed = preflight._parses(sys.executable, source)
    assert calls == [
        ([sys.executable, "-B", "-I", "-c", "import json"], {"PATH": os.defpath}),
        ([sys.executable, "-B", "-I", "-c", preflight.PARSE_CODE, str(source)], {"PATH": os.defpath}),
    ]
    assert imported is True and parsed is True


def test_parses_without_interpreter_runs_nothing(monkeypatch, tmp_path):
    _forbid_spawn(monkeypatch)
    assert preflight._parses(None, tmp_path / "a.py") is False


def test_real_parses_good_and_bad_source(tmp_path):
    good = tmp_path / "good.py"
    bad = tmp_path / "bad.py"
    good.write_text("x = 1\n")
    bad.write_text("def (:\n")
    assert preflight._parses(sys.executable, good) is True
    assert preflight._parses(sys.executable, bad) is False


def test_is_utf8(tmp_path):
    (tmp_path / "ok.py").write_bytes("café".encode("utf-8"))
    (tmp_path / "bad.py").write_bytes(b"\xff\xfe")
    assert preflight._is_utf8(tmp_path / "ok.py") is True
    assert preflight._is_utf8(tmp_path / "bad.py") is False
    assert preflight._is_utf8(tmp_path / "none.py") is False
    assert preflight._is_utf8(tmp_path) is False


def test_source_facts_of_a_good_file(tmp_path, monkeypatch):
    _forbid_spawn(monkeypatch)
    (tmp_path / "a.py").write_text("x = 1\n")
    monkeypatch.setattr(preflight, "_parses", lambda interpreter, file: interpreter == "py" and file.name == "a.py")
    assert preflight.source_facts(tmp_path, "a.py", "py") == {
        "path": "a.py",
        "inside_root": True,
        "skip_part": None,
        "utf8": True,
        "parses": True,
    }


def test_source_facts_that_does_not_parse(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n")
    monkeypatch.setattr(preflight, "_parses", lambda interpreter, file: False)
    assert preflight.source_facts(tmp_path, "a.py", "py")["parses"] is False


def test_source_facts_is_not_utf8_so_it_is_never_parsed(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_bytes(b"# -*- coding: latin-1 -*-\nx = \"\xe9\"\n")
    monkeypatch.setattr(preflight, "_parses", lambda interpreter, file: True)
    facts = preflight.source_facts(tmp_path, "a.py", "py")
    assert facts["utf8"] is False
    assert facts["parses"] is False


def test_source_facts_under_a_skip_folder(tmp_path):
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "x.py").write_text("x = 1\n")
    assert preflight.source_facts(tmp_path, "build/x.py", None) == {
        "path": "build/x.py",
        "inside_root": True,
        "skip_part": "build",
        "utf8": True,
        "parses": False,
    }


def test_source_facts_keeps_the_path_as_given_for_an_absolute_path(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    given = str(tmp_path / "a.py")
    facts = preflight.source_facts(tmp_path, given, None)
    assert facts["path"] == given
    assert facts["inside_root"] is True


def test_source_facts_of_a_missing_file(tmp_path):
    facts = preflight.source_facts(tmp_path, "none.py", None)
    assert facts["inside_root"] is True
    assert facts["utf8"] is False
    assert facts["parses"] is False


def test_source_facts_outside_the_root_reads_nothing(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    (tmp_path / "out.py").write_text("x = 1\n")

    def fail(*args):
        raise AssertionError("a file outside the root must not be read")

    monkeypatch.setattr(preflight, "_is_utf8", fail)
    monkeypatch.setattr(preflight, "_parses", fail)
    assert preflight.source_facts(root, "../out.py", "py") == {
        "path": "../out.py",
        "inside_root": False,
        "skip_part": None,
        "utf8": False,
        "parses": False,
    }


def test_source_facts_symlink_that_leaves_the_root_is_outside(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (tmp_path / "out.py").write_text("x = 1\n")
    (root / "link.py").symlink_to(tmp_path / "out.py")
    assert preflight.source_facts(root, "link.py", None)["inside_root"] is False


# ---- collect: faked process layer only


def test_collect_with_tests_not_allowed_runs_nothing(tmp_path, monkeypatch):
    _forbid_spawn(monkeypatch)
    facts = preflight.collect(tmp_path / "proj", ["x.py"], tmp_path / "tools", False)
    assert facts == {"tests_allowed": False}
    assert preflight.check(facts) == ["policy: tests are not allowed to run here"]


def test_collect_builds_every_fact(tmp_path, monkeypatch):
    _forbid_spawn(monkeypatch)
    root = tmp_path / "proj"
    tools_root = tmp_path / "tools"
    (tools_root / "grammar-home").mkdir(parents=True)
    (tools_root / "grammar-home" / "a.bin").write_bytes(b"one")
    (tools_root / "lock").mkdir()
    (tools_root / "lock" / "grammar.lock.json").write_text("{\"a.bin\": \"h1\"}", encoding="utf-8")
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "bin" / "python").write_text("")
    (root / "pytest.ini").write_text("[pytest]\n")
    (root / "ok.py").write_text("x = 1\n")
    (tmp_path / "out.py").write_text("x = 1\n")

    imports = []

    def fake_imports(interpreter, name):
        imports.append((interpreter, name))
        return name in ("crapper", "coverage")

    monkeypatch.setattr(preflight, "module_imports", fake_imports)
    monkeypatch.setattr(preflight, "clone_head", lambda folder: "head:" + folder.name)
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: folder.name == "dryer")
    monkeypatch.setattr(preflight, "_parses", lambda interpreter, file: True)

    facts = preflight.collect(root, ["ok.py", str(tmp_path / "out.py")], tools_root, True)

    interpreter = str(root / ".venv" / "bin" / "python")
    tool_python = str(tools_root / "envs" / "ub" / "bin" / "python")
    assert imports == [
        (tool_python, "crapper"),
        (tool_python, "dryer"),
        (tool_python, "mutator"),
        (interpreter, "coverage"),
        (interpreter, "pytest"),
    ]
    assert facts == {
        "tests_allowed": True,
        "tools": {
            "crapper": {"imports": True, "head": "head:crapper", "dirty": False},
            "dryer": {"imports": False, "head": "head:dryer", "dirty": True},
            "mutator": {"imports": False, "head": "head:mutator", "dirty": False},
        },
        "grammar": {
            "expected": {"a.bin": "h1"},
            "actual": {"a.bin": hashlib.sha256(b"one").hexdigest()},
        },
        "interpreter": interpreter,
        "pytest_project": True,
        "imports": {"coverage": True, "pytest": False},
        "sources": [
            {"path": "ok.py", "inside_root": True, "skip_part": None, "utf8": True, "parses": True},
            {"path": str(tmp_path / "out.py"), "inside_root": False, "skip_part": None, "utf8": False, "parses": False},
        ],
    }


def test_collect_of_an_empty_project_has_no_interpreter_and_imports_nothing(tmp_path, monkeypatch):
    _forbid_spawn(monkeypatch)
    monkeypatch.setattr(preflight, "module_imports", lambda interpreter, name: interpreter is not None)
    monkeypatch.setattr(preflight, "clone_head", lambda folder: None)
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: True)
    root = tmp_path / "proj"
    root.mkdir()
    facts = preflight.collect(root, [], tmp_path / "tools", True)
    assert facts["interpreter"] is None
    assert facts["pytest_project"] is False
    assert facts["imports"] == {"coverage": False, "pytest": False}
    assert facts["sources"] == []
    assert facts["grammar"] == {"expected": {}, "actual": {}}


def test_changed_files_lists_untracked_and_staged_and_none_without_git(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "a b.py").write_text("x = 1\n")
    (repo / "c.py").write_text("y = 2\n")
    subprocess.run(["git", f"--git-dir={repo / '.git'}", f"--work-tree={repo}", "add", "c.py"], check=True)
    assert preflight.changed_files(repo) == ["a b.py", "c.py"]
    assert preflight.changed_files(tmp_path) is None


def test_changed_files_names_only_the_new_path_of_a_rename_or_copy(monkeypatch):
    _fake_git(monkeypatch, _done(0, "R  new.py\0old.py\0C  c.py\0o.py\0"))
    assert preflight.changed_files("repo") == ["c.py", "new.py"]


def test_changed_files_reads_a_last_entry_with_no_closing_nul(monkeypatch):
    _fake_git(monkeypatch, _done(0, "?? a.py"))
    assert preflight.changed_files("repo") == ["a.py"]


def test_tool_env_reasons_joins_the_tool_and_grammar_reasons_for_the_resolved_root(tmp_path, monkeypatch):
    seen = []

    def tools(root):
        seen.append(("tools", root))
        return _tools(dryer={"imports": False, "head": preflight.PINS["dryer"], "dirty": False})

    def grammar(root):
        seen.append(("grammar", root))
        return {"expected": {"a": "x"}, "actual": {"a": "y"}}

    monkeypatch.setattr(preflight, "_tools_facts", tools)
    monkeypatch.setattr(preflight, "grammar_facts", grammar)
    reasons = preflight.tool_env_reasons(str(tmp_path))
    assert reasons == ["dryer: module does not import with the tool interpreter",
                       preflight.GRAMMAR_MISMATCH.format("a")]
    assert seen == [("tools", tmp_path.resolve()), ("grammar", tmp_path.resolve())]


def test_tool_env_reasons_is_empty_when_every_tool_and_the_grammar_hold(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight, "_tools_facts", lambda root: _tools())
    monkeypatch.setattr(preflight, "grammar_facts", lambda root: {"expected": {"a": "x"}, "actual": {"a": "x"}})
    assert preflight.tool_env_reasons(tmp_path) == []
