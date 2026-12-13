"""Tests of the work copy decisions, its collectors and its actions.

Real processes are few on purpose: every mutant run executes this whole file. Two real commands for run, one real git
repository for entries and one real process table; everything else fakes the process layer and uses a temporary folder.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.ub_gates import preflight, workcopy

GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
GIT_TEST = ("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false")
LIMITS = {"max_bytes": 5}
ENTRIES = [
    ("a.py", "file", 4),
    ("l", "link", 1),
    ("o", "outlink", 100),
    ("d", "other", 100),
    (".metrics/x", "file", 50),
    ("target/coverage/lcov.info", "file", 50),
    ("../x", "file", 100),
    ("/abs", "file", 100),
    ("u", "weird", 100),
]
REASONS = [
    "o: link whose text is absolute or whose target leaves the project root",
    "d: not a regular file or a link",
    "../x: path is absolute or has a part ..",
    "/abs: path is absolute or has a part ..",
    "u: unknown entry kind",
]


def _git_test(folder, *args):
    """The program is the fixed word git and no shell is used; only the arguments vary."""
    subprocess.run([*GIT_TEST, *args], cwd=folder, check=True, capture_output=True, text=True, timeout=60, env=GIT_ENV)


def _fake_output(monkeypatch, result):
    calls = []

    def fake(command, environment):
        calls.append((command, environment))
        return result

    monkeypatch.setattr(workcopy, "_output", fake)
    return calls


def _fake_subprocess(monkeypatch, result=None, error=None):
    calls = []

    def fake(command, **kwargs):
        calls.append((command, kwargs))
        if error is not None:
            raise error
        return result

    monkeypatch.setattr(subprocess, "run", fake)
    return calls


def _fake_group(monkeypatch, own, error=None):
    calls = []

    def killpg(pid, sent):
        calls.append((pid, sent))
        if error is not None:
            raise error

    monkeypatch.setattr(workcopy.os, "getpgrp", lambda: own)
    monkeypatch.setattr(workcopy.os, "killpg", killpg)
    return calls


class FakeProcess:
    """A process that records what is asked of it; outcomes holds None or an error per wait call."""

    pid = 4242

    def __init__(self, returncode, outcomes):
        self.returncode = returncode
        self.outcomes = list(outcomes)
        self.waits = []
        self.killed = False

    def wait(self, timeout=None):
        self.waits.append(timeout)
        outcome = self.outcomes.pop(0)
        if outcome is not None:
            raise outcome
        return self.returncode

    def kill(self):
        self.killed = True


def _fake_popen(monkeypatch, process, written=b""):
    seen = {}

    def fake(command, **kwargs):
        seen["command"] = command
        seen["kwargs"] = kwargs
        kwargs["stdout"].write(written)
        kwargs["stdout"].flush()
        return process

    monkeypatch.setattr(subprocess, "Popen", fake)
    return seen


def _spy_kill(monkeypatch):
    pids = []
    monkeypatch.setattr(workcopy, "_kill", pids.append)
    return pids


# ---- constants


def test_constants():
    assert workcopy.TEST_DIRS == {"test", "tests", "spec", "specs", "__tests__", "Tests"}
    assert workcopy.BAD_PARTS == preflight.SKIP_DIRS | workcopy.TEST_DIRS
    assert workcopy.WORK_PARENT == "/private/tmp"
    assert workcopy.PREFIX == "ub-gates-"
    assert workcopy.VENV_DIRS == (".venv", "venv")
    assert workcopy.COPYABLE == ("file", "link")
    assert workcopy.LS_ARGS == ("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    assert workcopy.PS_COMMAND == ("ps", "-axww", "-o", "command=")


def test_work_parent_has_no_bad_part():
    assert workcopy.bad_part(workcopy.WORK_PARENT) is None


# ---- bad_part


@pytest.mark.parametrize("name", sorted(workcopy.BAD_PARTS))
def test_bad_part_finds_every_skip_and_test_name(name):
    assert workcopy.bad_part(f"/x/{name}/y") == name


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/private/tmp", None),
        ("a/tests/b", "tests"),
        ("node_modules/tests", "node_modules"),
        ("a/tester/mytests/building", None),
        ("a/b/Tests", "Tests"),
        ("", None),
    ],
)
def test_bad_part_gives_the_first_bad_part_or_none(path, expected):
    assert workcopy.bad_part(path) == expected


def test_bad_part_takes_a_path_object():
    assert workcopy.bad_part(Path("/a/build/b")) == "build"


# ---- _unsafe


@pytest.mark.parametrize(
    "path, expected",
    [("/abs/x", True), ("a/../b", True), ("..", True), ("a/b", False), ("a/b..c", False), ("..x/y", False)],
)
def test_unsafe_is_an_absolute_path_or_a_dotdot_part(path, expected):
    assert workcopy._unsafe(path) is expected


# ---- _removed


@pytest.mark.parametrize(
    "path, expected",
    [
        (".metrics/a", True),
        ("x/.metrics/a", True),
        (".metrics", True),
        ("target/coverage/x", True),
        ("target/mutation-workers/w1/f", True),
        ("target/other", False),
        ("target/coverage-old/x", False),
        (".metricsx/a", False),
        ("coverage/lcov.info", True),
        ("a/coverage/b/lcov.info", True),
        ("coverage/other.txt", False),
        ("lcov.info", False),
        ("mycoverage/lcov.info", False),
        ("src/coverage_x/lcov.info", False),
    ],
)
def test_removed_marks_tool_output(path, expected):
    assert workcopy._removed(path) is expected


# ---- _reason and _verdict


@pytest.mark.parametrize(
    "entry, expected",
    [
        (("a", "file", 1), None),
        (("l", "link", 1), None),
        (("o", "outlink", 1), "o: link whose text is absolute or whose target leaves the project root"),
        (("d", "other", 1), "d: not a regular file or a link"),
        (("u", "weird", 1), "u: unknown entry kind"),
        (("/abs", "other", 1), "/abs: path is absolute or has a part .."),
        (("a/../b", "file", 1), "a/../b: path is absolute or has a part .."),
    ],
)
def test_reason(entry, expected):
    assert workcopy._reason(entry) == expected


@pytest.mark.parametrize(
    "entry, expected",
    [
        (("a", "file", 1), ("copy", "a")),
        (("l", "link", 1), ("copy", "l")),
        ((".metrics/a", "file", 1), ("removed", ".metrics/a")),
        (
            ("o", "outlink", 1),
            ("reasons", "o: link whose text is absolute or whose target leaves the project root"),
        ),
        (
            (".metrics/a", "outlink", 1),
            ("reasons", ".metrics/a: link whose text is absolute or whose target leaves the project root"),
        ),
    ],
)
def test_verdict(entry, expected):
    assert workcopy._verdict(entry) == expected


# ---- _total, _size_reasons, plan


def test_total_counts_only_the_copied_paths():
    entries = [("a", "file", 3), ("b", "file", 4), ("c", "link", 5)]
    assert workcopy._total(entries, ["a", "c"]) == 8
    assert workcopy._total(entries, []) == 0


@pytest.mark.parametrize("total, expected", [(4, False), (5, False), (6, True)])
def test_size_reasons_fire_only_above_the_limit(total, expected):
    reasons = workcopy._size_reasons(total, LIMITS)
    assert bool(reasons) is expected
    assert reasons == ([f"copy of {total} bytes is above the limit of 5 bytes"] if expected else [])


def test_plan_sorts_every_entry_and_counts_only_the_copy():
    assert workcopy.plan(ENTRIES, LIMITS) == {
        "copy": ["a.py", "l"],
        "removed": [".metrics/x", "target/coverage/lcov.info"],
        "reasons": REASONS,
    }


def test_plan_adds_the_size_reason_last():
    result = workcopy.plan(ENTRIES, {"max_bytes": 4})
    assert result["reasons"] == [*REASONS, "copy of 5 bytes is above the limit of 4 bytes"]
    assert result["copy"] == ["a.py", "l"]


def test_plan_of_nothing_is_empty():
    assert workcopy.plan([], LIMITS) == {"copy": [], "removed": [], "reasons": []}


# ---- _link_kind, _kind, _entry


def _root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "f").write_text("abc")
    return root


def test_entry_of_a_file_a_directory_and_a_missing_path(tmp_path):
    root = _root(tmp_path)
    (root / "d").mkdir()
    assert workcopy._entry(root, "f") == ("f", "file", 3)
    assert workcopy._entry(root, "d")[:2] == ("d", "other")
    assert workcopy._entry(root, "gone") is None


@pytest.mark.parametrize(
    "relative, target, expected",
    [
        ("l", "f", False),
        ("sub/l", "../f", False),
        ("sub/l", "x/../../f", False),
        ("l", "../f", True),
        ("sub/l", "../../f", True),
        ("l", "/abs/f", True),
        ("sub/l", "..x", False),
        ("l", ".", False),
    ],
)
def test_escapes_is_an_absolute_text_or_a_text_that_climbs_out(relative, target, expected):
    assert workcopy._escapes(relative, target) is expected


def test_links_inside_the_root_and_broken_links_are_links(tmp_path):
    root = _root(tmp_path)
    os.symlink("f", root / "rel")
    os.symlink(".", root / "self")
    os.symlink("nowhere", root / "dangling")
    for name in ("rel", "self", "dangling"):
        assert workcopy._entry(root, name)[:2] == (name, "link")
    assert workcopy._entry(root, "rel")[2] == len("f")


def test_a_link_with_absolute_text_or_a_climbing_text_is_an_outlink_also_when_broken(tmp_path):
    root = _root(tmp_path)
    os.symlink(str(root / "f"), root / "abs")
    os.symlink(str(tmp_path / "gone"), root / "gone_abs")
    os.symlink("../gone", root / "up")
    for name in ("abs", "gone_abs", "up"):
        assert workcopy._entry(root, name)[:2] == (name, "outlink")


def test_a_link_with_a_text_inside_to_a_link_that_resolves_outside_is_an_outlink(tmp_path):
    root = _root(tmp_path)
    os.symlink("f2", root / "hop")
    os.symlink(str(tmp_path), root / "f2")
    assert workcopy._link_kind(root, "hop") == "outlink"


def test_a_link_to_an_existing_target_outside_the_root_is_an_outlink(tmp_path):
    root = _root(tmp_path)
    os.symlink(str(tmp_path), root / "out")
    assert workcopy._entry(root, "out")[:2] == ("out", "outlink")


def test_link_kind_resolves_the_root_too(tmp_path):
    root = _root(tmp_path)
    os.symlink("f", root / "rel")
    alias = tmp_path / "alias"
    os.symlink(str(root), alias)
    assert workcopy._link_kind(alias, "rel") == "link"


# ---- _output


def test_output_returns_stdout_and_passes_the_arguments(monkeypatch):
    done = subprocess.CompletedProcess([], 0, stdout=b"out")
    calls = _fake_subprocess(monkeypatch, result=done)
    assert workcopy._output(["x", "y"], {"E": "1"}) == b"out"
    expected = {"capture_output": True, "env": {"E": "1"}, "timeout": preflight.TIMEOUT, "check": False}
    assert calls == [(["x", "y"], expected)]


def test_output_of_a_failed_command_is_an_error(monkeypatch):
    _fake_subprocess(monkeypatch, result=subprocess.CompletedProcess([], 2, stdout=b""))
    with pytest.raises(workcopy.WorkcopyError, match=r"\[.x.\] exited with 2"):
        workcopy._output(["x"], None)


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired("x", 60), OSError("no such program")])
def test_output_of_a_command_that_cannot_run_is_an_error(monkeypatch, error):
    _fake_subprocess(monkeypatch, error=error)
    with pytest.raises(workcopy.WorkcopyError, match=r"\[.x.\]") as caught:
        workcopy._output(["x"], None)
    assert caught.value.__cause__ is error


# ---- _listed and entries


def test_listed_names_the_git_directory_and_cuts_every_outside_setting(monkeypatch, tmp_path):
    monkeypatch.setenv("UB_MARK", "m")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/elsewhere")
    calls = _fake_output(monkeypatch, b"b.txt\0\0a.txt\0b.txt\0\xc3\xa9.txt\0")
    assert workcopy._listed(tmp_path) == ["a.txt", "b.txt", "é.txt"]
    [(command, environment)] = calls
    git_dir = tmp_path / ".git"
    assert command == ["git", f"--git-dir={git_dir}", f"--work-tree={tmp_path}", *workcopy.LS_ARGS]
    assert environment["UB_MARK"] == "m"
    assert environment["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert environment["GIT_CONFIG_NOSYSTEM"] == "1"


def test_listed_of_nothing_is_empty(monkeypatch, tmp_path):
    _fake_output(monkeypatch, b"")
    assert workcopy._listed(tmp_path) == []


def test_entries_keep_the_existing_paths_in_order(monkeypatch, tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.txt").write_text("abc")
    (tmp_path / "sub" / "b.txt").write_text("hello")
    (tmp_path / "é.txt").write_text("x")
    _fake_output(monkeypatch, b"sub/b.txt\0missing.txt\0a.txt\0\xc3\xa9.txt\0a.txt\0")
    assert workcopy.entries(tmp_path) == [
        ("a.txt", "file", 3),
        ("sub/b.txt", "file", 5),
        ("é.txt", "file", 1),
    ]


def test_entries_of_nothing_is_empty(monkeypatch, tmp_path):
    _fake_output(monkeypatch, b"")
    assert workcopy.entries(tmp_path) == []


def test_real_repository_entries_plan_and_fill(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git_test(repo, "init", "-q")
    (repo / "tracked.txt").write_text("t")
    (repo / "gone.txt").write_text("g")
    _git_test(repo, "add", "tracked.txt", "gone.txt")
    (repo / "gone.txt").unlink()
    (repo / "untracked.txt").write_text("u")
    (repo / ".gitignore").write_text("ignored.txt\n")
    (repo / "ignored.txt").write_text("i")
    os.symlink("tracked.txt", repo / "inlink")
    os.symlink(str(tmp_path), repo / "outlink")
    (repo / "nested").mkdir()
    _git_test(repo / "nested", "init", "-q")
    found = workcopy.entries(repo)
    assert {path: kind for path, kind, _size in found} == {
        ".gitignore": "file",
        "inlink": "link",
        "nested/": "other",
        "outlink": "outlink",
        "tracked.txt": "file",
        "untracked.txt": "file",
    }
    assert [size for path, _kind, size in found if path in ("tracked.txt", "untracked.txt")] == [1, 1]
    result = workcopy.plan(found, {"max_bytes": 10_000})
    assert result["copy"] == [".gitignore", "inlink", "tracked.txt", "untracked.txt"]
    assert result["removed"] == []
    assert len(result["reasons"]) == 2
    folder = tmp_path / "copy"
    folder.mkdir()
    workcopy.fill(repo, folder, result["copy"])
    assert (folder / "tracked.txt").read_text() == "t"
    assert os.readlink(folder / "inlink") == "tracked.txt"
    assert sorted(path.name for path in folder.iterdir()) == [".gitignore", "inlink", "tracked.txt", "untracked.txt"]


# ---- make


def test_make_creates_a_fresh_prefixed_folder(tmp_path):
    first = workcopy.make(tmp_path)
    second = workcopy.make(str(tmp_path))
    assert first.parent == tmp_path
    assert first.name.startswith(workcopy.PREFIX)
    assert first.is_dir()
    assert second.is_dir()
    assert first != second


def test_make_refuses_a_bad_parent_as_written_and_creates_nothing(tmp_path):
    with pytest.raises(ValueError, match="tests"):
        workcopy.make(tmp_path / "tests")
    assert not (tmp_path / "tests").exists()
    assert list(tmp_path.iterdir()) == []


def test_make_refuses_a_link_named_with_a_bad_part(tmp_path):
    clean = tmp_path / "clean"
    clean.mkdir()
    os.symlink(str(clean), tmp_path / "build")
    with pytest.raises(ValueError, match="build"):
        workcopy.make(tmp_path / "build")
    assert list(clean.iterdir()) == []


def test_make_refuses_a_link_that_resolves_to_a_bad_part(tmp_path):
    (tmp_path / "tests").mkdir()
    os.symlink(str(tmp_path / "tests"), tmp_path / "ok")
    with pytest.raises(ValueError, match="tests"):
        workcopy.make(tmp_path / "ok")
    assert list((tmp_path / "tests").iterdir()) == []


# ---- fill


def _project(tmp_path):
    root = tmp_path / "project"
    (root / "pkg").mkdir(parents=True)
    (root / "a.py").write_text("print(1)\n")
    (root / "pkg" / "b.py").write_text("b\n")
    (root / "pkg" / "c.py").write_text("c\n")
    os.symlink("a.py", root / "rel")
    os.symlink("nowhere", root / "dangling")
    folder = tmp_path / "copy"
    folder.mkdir()
    return root, folder


def test_fill_copies_files_and_links_keeping_the_layout(tmp_path):
    root, folder = _project(tmp_path)
    workcopy.fill(root, folder, ["a.py", "pkg/b.py", "pkg/c.py", "rel", "dangling"])
    assert (folder / "a.py").read_text() == "print(1)\n"
    assert (folder / "pkg" / "b.py").read_text() == "b\n"
    assert (folder / "pkg" / "c.py").read_text() == "c\n"
    assert os.readlink(folder / "rel") == "a.py"
    assert os.readlink(folder / "dangling") == "nowhere"
    assert sorted(path.name for path in folder.iterdir()) == ["a.py", "dangling", "pkg", "rel"]


def test_fill_makes_every_missing_folder_of_a_deep_path(tmp_path):
    root, folder = _project(tmp_path)
    (root / "deep" / "er").mkdir(parents=True)
    (root / "deep" / "er" / "d.py").write_text("d\n")
    workcopy.fill(root, folder, ["deep/er/d.py"])
    assert (folder / "deep" / "er" / "d.py").read_text() == "d\n"


def test_fill_of_nothing_copies_nothing(tmp_path):
    root, folder = _project(tmp_path)
    workcopy.fill(root, folder, [])
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("relative", ["../a.py", "/etc/hosts", "pkg/../../a.py"])
def test_fill_refuses_an_unsafe_path(tmp_path, relative):
    root, folder = _project(tmp_path)
    with pytest.raises(ValueError, match="path is absolute or has a part"):
        workcopy.fill(root, folder, [relative])
    assert list(folder.iterdir()) == []


def _venv(root, name, with_python=True):
    (root / name / "bin").mkdir(parents=True)
    if with_python:
        (root / name / "bin" / "python").write_text("")


@pytest.mark.parametrize(
    "present, expected",
    [
        ({".venv": True}, ".venv"),
        ({"venv": True}, "venv"),
        ({".venv": True, "venv": True}, ".venv"),
        ({".venv": False, "venv": True}, "venv"),
        ({".venv": False}, None),
        ({}, None),
    ],
)
def test_venv_names_the_first_folder_with_an_interpreter(tmp_path, present, expected):
    for name, with_python in present.items():
        _venv(tmp_path, name, with_python)
    assert workcopy._venv(tmp_path) == expected


@pytest.mark.parametrize("name", [".venv", "venv"])
def test_fill_links_the_venv_of_the_project(tmp_path, name):
    root, folder = _project(tmp_path)
    _venv(root, name)
    workcopy.fill(root, folder, [])
    assert [path.name for path in folder.iterdir()] == [name]
    assert os.readlink(folder / name) == str(root / name)


def test_fill_links_one_venv_only(tmp_path):
    root, folder = _project(tmp_path)
    _venv(root, ".venv", with_python=False)
    _venv(root, "venv")
    workcopy.fill(root, folder, [])
    assert [path.name for path in folder.iterdir()] == ["venv"]


# ---- _kill, _stop, _wait


def test_kill_signals_the_group_of_a_child_with_its_own_group(monkeypatch):
    calls = _fake_group(monkeypatch, own=5)
    workcopy._kill(6)
    assert calls == [(6, signal.SIGKILL)]


def test_kill_never_signals_the_group_of_the_caller(monkeypatch):
    calls = _fake_group(monkeypatch, own=5)
    workcopy._kill(5)
    assert calls == []


@pytest.mark.parametrize("error", [ProcessLookupError(), PermissionError()])
def test_kill_accepts_a_group_that_is_already_gone(monkeypatch, error):
    calls = _fake_group(monkeypatch, own=5, error=error)
    workcopy._kill(6)
    assert calls == [(6, signal.SIGKILL)]


def test_stop_kills_the_group_and_then_the_process(monkeypatch):
    process = FakeProcess(0, [])
    pids = _spy_kill(monkeypatch)
    workcopy._stop(process)
    assert pids == [4242]
    assert process.killed is True


def test_wait_tells_a_timeout_from_an_end():
    ended = FakeProcess(0, [None])
    running = FakeProcess(0, [subprocess.TimeoutExpired("x", 7)])
    assert workcopy._wait(ended, 7) is False
    assert workcopy._wait(running, 7) is True
    assert ended.waits == [7]
    assert running.waits == [7]


# ---- run


def test_run_starts_its_own_session_and_returns_the_merged_output(monkeypatch, tmp_path):
    process = FakeProcess(3, [None, None])
    pids = _spy_kill(monkeypatch)
    seen = _fake_popen(monkeypatch, process, written=b"data\xff")
    result = workcopy.run(["cmd", "arg"], tmp_path, {"E": "1"}, 5)
    assert result == (3, "data�", False)
    assert seen["command"] == ["cmd", "arg"]
    kwargs = dict(seen["kwargs"])
    sink = kwargs.pop("stdout")
    assert hasattr(sink, "name")
    assert kwargs == {"cwd": tmp_path, "env": {"E": "1"}, "stderr": subprocess.STDOUT, "start_new_session": True}
    assert process.waits == [5, None]
    assert pids == [4242]
    assert process.killed is True


def test_run_reports_a_timeout(monkeypatch, tmp_path):
    process = FakeProcess(-9, [subprocess.TimeoutExpired("x", 5), None])
    pids = _spy_kill(monkeypatch)
    _fake_popen(monkeypatch, process)
    assert workcopy.run(["cmd"], tmp_path, {}, 5) == (-9, "", True)
    assert pids == [4242]


def test_run_kills_at_the_end_also_when_the_wait_fails(monkeypatch, tmp_path):
    process = FakeProcess(0, [RuntimeError("boom")])
    pids = _spy_kill(monkeypatch)
    _fake_popen(monkeypatch, process)
    with pytest.raises(RuntimeError, match="boom"):
        workcopy.run(["cmd"], tmp_path, {}, 5)
    assert pids == [4242]
    assert process.killed is True


def test_real_command_that_ends(tmp_path):
    code = "import os, sys\nprint(os.getcwd())\nprint(os.environ[\"UB_MARK\"])\nprint(\"err\", file=sys.stderr)\nsys.exit(3)"
    command = [sys.executable, "-B", "-I", "-c", code]
    status, output, timed_out = workcopy.run(command, tmp_path, {"UB_MARK": "marker"}, 60)
    assert status == 3
    assert timed_out is False
    assert sorted(output.split()) == sorted([str(tmp_path.resolve()), "marker", "err"])


def test_real_command_that_times_out(tmp_path):
    command = [sys.executable, "-B", "-I", "-c", "import time; time.sleep(60)"]
    status, output, timed_out = workcopy.run(command, tmp_path, {}, 0.2)
    assert status == -signal.SIGKILL
    assert output == ""
    assert timed_out is True


# ---- leftovers and snapshot


@pytest.mark.parametrize("folder", [Path("/w/f"), "/w/f"])
def test_leftovers_counts_the_lines_that_name_the_folder(folder):
    text = "a /w/f x\nb\n/w/f/y /w/f\nc /w/other\n"
    assert workcopy.leftovers(text, folder) == 2


def test_leftovers_of_a_table_without_the_folder_is_zero():
    assert workcopy.leftovers("a\nb\n", "/w/f") == 0
    assert workcopy.leftovers("", "/w/f") == 0


def test_snapshot_reads_the_table_with_one_fixed_command(monkeypatch):
    calls = _fake_output(monkeypatch, b"a\nb\xff\n")
    assert workcopy.snapshot() == "a\nb�\n"
    assert calls == [(workcopy.PS_COMMAND, None)]


def test_real_snapshot_lists_the_processes():
    text = workcopy.snapshot()
    assert "python" in text.lower()
    assert workcopy.leftovers(text, "/no/such/work/folder") == 0
