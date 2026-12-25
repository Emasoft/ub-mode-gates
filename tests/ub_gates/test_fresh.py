import contextlib
import os
import signal
import subprocess
import sys

import pytest

from scripts.ub_gates import adapter, fresh, verdict


def _write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _names(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


@pytest.fixture
def place(tmp_path):
    """A project copy, a scratch folder with a space in its path, and a folder outside that a link leads to."""
    root, scratch, outside = tmp_path / "copy", tmp_path / "my scratch", tmp_path / "outside"
    _write(root / "pkg/calc.py")
    _write(outside / "live.txt", "live")
    (root / ".venv").symlink_to(outside)
    scratch.mkdir()
    return root, scratch, outside


REAL_OWN_SESSION = fresh.own_session


@pytest.fixture(autouse=True)
def _nobody_is_ended_in_this_process(monkeypatch):
    """Runs in this process take a session without members for theirs: a program of the user could start in the real one."""
    monkeypatch.setattr(fresh, "own_session", lambda: -1)


def test_listing_takes_links_as_leaves_and_leaves_tool_results_out(place):
    root, _scratch, _outside = place
    _write(root / ".metrics/a.edn")
    _write(root / "pkg/target/b.txt")
    names = [".venv", "pkg", "pkg/calc.py"]
    assert sorted(fresh.listing(root, fresh.KEEP)) == [str(root / name) for name in names]
    assert len(fresh.listing(root, ())) == len(names) + 4


def test_tidy_notes_the_first_state_and_later_moves_new_entries_aside(place):
    root, scratch, outside = place
    left = scratch / "left"
    left.mkdir()
    fresh.tidy(root, fresh.KEEP, scratch, left)
    before = _names(root)
    _write(root / "out.d/deep/new.txt", "new")
    _write(root / "pkg/report.txt")
    (root / "pkg/link").symlink_to(outside)
    (root / "dangling").symlink_to("nowhere")
    outside.chmod(0o755)
    fresh.tidy(root, fresh.KEEP, scratch, left)
    assert _names(root) == before
    assert [path.read_text(encoding="utf-8") for path in left.rglob("new.txt")] == ["new"]
    # Nothing behind a link is touched, its permissions included.
    assert outside.stat().st_mode & 0o777 == 0o755
    assert (outside / "live.txt").read_text(encoding="utf-8") == "live"


def test_unexpected_tool_results_stay_in_the_copy_but_not_in_the_work_folder(place, tmp_path):
    root, scratch, _outside = place
    work = root / "target/mutation-workers/run-1/worker-0"
    work.mkdir(parents=True)
    program = _fake_tests(tmp_path, "Path(\"target\").mkdir(exist_ok=True); Path(\"target/t\").mkdir(); Path(\".metrics\").mkdir()")
    # The work folder holds no results of a tool, only what the tests made. In the copy the seal has to find them.
    assert [_run(root, scratch, program, work) for _ in range(3)] == [0, 0, 0]
    assert _names(work) == [] and fresh.runs(scratch) == 3
    assert [_run(root, scratch, program) for _ in range(2)] == [0, 1]
    assert (root / "target/t").exists() and (root / ".metrics").exists()


def test_the_copy_is_known_under_another_name_too(place, tmp_path):
    root, scratch, _outside = place
    other = tmp_path / "other-name"
    other.symlink_to(root)
    _write(root / ".metrics/crap.edn", "result")
    program = _fake_tests(tmp_path, "os.mkdir(\"out.d\")")
    assert [_run(other, scratch, program, root) for _ in range(2)] == [0, 0]
    assert (root / ".metrics/crap.edn").read_text(encoding="utf-8") == "result"


def test_the_scratch_folder_keeps_the_leftovers_of_one_run_only(place, tmp_path):
    root, scratch, _outside = place
    program = _fake_tests(tmp_path, "for place in (\"out.d\", os.environ[\"HOME\"] + \"/app\", os.environ[\"TMPDIR\"] + \"/t\"):\n"
                                    "    os.mkdir(place)\n    Path(place, \"big.bin\").write_text(\"x\")")
    counts = []
    for _ in range(3):
        assert _run(root, scratch, program) == 0
        counts.append(len(list(scratch.rglob("big.bin"))))
    assert counts == [3, 3, 3]


def test_a_folder_that_cannot_be_removed_is_used_again(tmp_path, monkeypatch):
    def refuse(folder):
        raise PermissionError(folder)

    monkeypatch.setattr(fresh, "discard", refuse)
    assert fresh.emptied(tmp_path / "left") == fresh.emptied(tmp_path / "left") == tmp_path / "left"
    assert (tmp_path / "left").is_dir()


def _fake_tests(tmp_path, body):
    """An executable that stands in for the interpreter of the project: it runs body and never starts pytest."""
    program = tmp_path / "python"
    _write(program, f"#!{sys.executable}\nimport os, sys\nfrom pathlib import Path\n{body}\n")
    program.chmod(0o755)
    return str(program)


def _run(root, scratch, program, cwd=None):
    """One run in the folder that mutator would use; in this process, so that its coverage is measured."""
    before = os.getcwd()
    os.chdir(cwd or root)
    try:
        return fresh.main(str(root), scratch, program)
    finally:
        os.chdir(before)


def test_every_run_starts_from_the_same_files_and_an_empty_home(place, tmp_path, monkeypatch):
    root, scratch, _outside = place
    monkeypatch.setenv("PYTEST_ADDOPTS", "-p x")
    program = _fake_tests(tmp_path, "home, temp = Path(os.environ[\"HOME\"]), Path(os.environ[\"TMPDIR\"])\n"
                                    "assert not list(home.iterdir()) and not list(temp.iterdir())\n"
                                    "assert os.environ[\"XDG_CACHE_HOME\"] == str(home) != str(temp)\n"
                                    "assert sys.argv[1:] == [\"-m\", \"pytest\"] and os.environ[\"PYTEST_ADDOPTS\"] == \"-p x\"\n"
                                    "os.mkdir(\"out.d\"); os.mkdir(home / \"app\"); os.mkdir(temp / \"t\")")
    before = _names(root)
    for number in (1, 2, 3):
        assert _run(root, scratch, program) == 0
        # Tidy right after the run too: mutator links what it finds here into its work folder.
        assert _names(root) == before
        assert fresh.runs(scratch) == number


def test_a_run_in_the_work_folder_tidies_the_project_copy_too(place, tmp_path):
    root, scratch, _outside = place
    (root / "tests").mkdir()
    work = root / "target/mutation-workers/run-1/worker-0"
    work.mkdir(parents=True)
    (work / "tests").symlink_to(root / "tests")
    program = _fake_tests(tmp_path, "os.mkdir(\"tests/made\"); os.mkdir(\"own\")")
    # The order of mutator: its baseline in the copy, then trial run and mutants in the work folder.
    assert [_run(root, scratch, program, cwd) for cwd in (root, work, work)] == [0, 0, 0]
    assert _names(work) == ["tests"] and _names(root / "tests") == []


@pytest.mark.parametrize("code", [0, 1, 5])
def test_it_starts_isolated_and_passes_the_exit_code_on(place, tmp_path, code):
    """The real start, as mutator makes it: by its path, isolated, from the folder of the mutant."""
    root, scratch, _outside = place
    command = [sys.executable, "-B", "-I", fresh.__file__, str(root), str(scratch), _fake_tests(tmp_path, f"sys.exit({code})")]
    done = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=60, check=False, env={"PATH": os.defpath},
                          start_new_session=True)
    assert (done.returncode, done.stdout, done.stderr) == (code, "", "")
    assert fresh.runs(scratch) == 1


def test_a_run_that_never_started_the_tests_is_not_counted(place, tmp_path):
    root, scratch, _outside = place
    with pytest.raises(FileNotFoundError):
        _run(root, scratch, str(tmp_path / "missing"))
    assert fresh.runs(scratch) == 0


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_a_run_from_an_untidy_folder_is_not_counted(place, tmp_path):
    root, scratch, _outside = place
    assert _run(root, scratch, _fake_tests(tmp_path, "pass")) == 0
    _write(root / "pkg/stuck.txt")
    (root / "pkg").chmod(0o500)
    # mutator takes the exit code of this for a killed mutant, so only the missing count tells the gate.
    try:
        with pytest.raises(PermissionError):
            _run(root, scratch, _fake_tests(tmp_path, "pass"))
    finally:
        (root / "pkg").chmod(0o700)
    assert fresh.runs(scratch) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_tests_keep_their_exit_code_when_their_files_cannot_be_moved(place, tmp_path):
    root, scratch, _outside = place
    program = _fake_tests(tmp_path, "os.mkdir(\"pkg/new\"); os.chmod(\"pkg\", 0o500)")
    try:
        assert _run(root, scratch, program) == 0
    finally:
        (root / "pkg").chmod(0o700)
    assert fresh.runs(scratch) == 1


def _read_only_tree(folder, outside):
    """What tests of file permissions leave: folders that a plain rmtree cannot empty, and a link that leads outside."""
    _write(folder / "deep/file.txt")
    (folder / "link").symlink_to(outside)
    (folder / "deep").chmod(0o000)
    folder.chmod(0o500)


def test_discard_deletes_read_only_folders_and_follows_no_link(tmp_path):
    outside = tmp_path / "outside"
    _write(outside / "live.txt", "live")
    outside.chmod(0o755)
    _read_only_tree(tmp_path / "left", outside)
    fresh.discard(tmp_path / "left")
    assert not (tmp_path / "left").exists()
    assert (outside / "live.txt").read_text(encoding="utf-8") == "live" and outside.stat().st_mode & 0o777 == 0o755
    with pytest.raises(FileNotFoundError):
        fresh.discard(tmp_path / "left")


def test_discard_goes_on_when_a_running_process_removes_a_folder_meanwhile(tmp_path, monkeypatch):
    left, chmod = tmp_path / "left", os.chmod
    for name in ("a", "b", "c"):
        _write(left / name / "deep/file.txt")

    def lose_one(path, mode):
        if str(path) == str(left / "b"):
            os.rename(path, tmp_path / "gone")
        chmod(path, mode)

    monkeypatch.setattr(fresh.os, "chmod", lose_one)
    fresh.discard(left)
    assert (tmp_path / "gone").exists() and not left.exists()


def test_discard_goes_on_when_a_folder_vanishes_during_the_deletion(tmp_path, monkeypatch):
    # The deletion itself lists each folder through a file descriptor; Python 3.13, the version of the tool folder, goes on
    # when a folder that it has listed is gone.
    left, scandir, lost = tmp_path / "left", os.scandir, []
    for name in ("a", "b"):
        _write(left / name / "file.txt")

    def lose_the_other(place):
        if isinstance(place, int) and not lost and not os.path.samestat(os.fstat(place), os.stat(left)):
            lost.append(next(name for name in ("a", "b") if not os.path.samestat(os.fstat(place), os.stat(left / name))))
            os.rename(left / lost[0], tmp_path / "gone")
        return scandir(place)

    monkeypatch.setattr(fresh.os, "scandir", lose_the_other)
    fresh.discard(left)
    assert lost and (tmp_path / "gone/file.txt").exists() and not left.exists()


def test_read_only_leftovers_stop_no_later_run(place, tmp_path):
    root, scratch, _outside = place
    program = _fake_tests(tmp_path, "for place in (\"out.d\", os.environ[\"TMPDIR\"] + \"/t\"):\n"
                                    "    os.makedirs(place + \"/deep\"); os.chmod(place + \"/deep\", 0); os.chmod(place, 0o500)")
    before = _names(root)
    for number in (1, 2, 3):
        assert _run(root, scratch, program) == 0
        assert _names(root) == before and fresh.runs(scratch) == number
    assert len(list(scratch.glob("left/tmp-*"))) == 1
    fresh.discard(scratch)


def test_no_run_is_counted_in_a_new_scratch_folder(tmp_path):
    assert fresh.runs(tmp_path) == 0


# Starts a process of its own, writes its id into the first argument, and becomes the command in the other arguments.
OLDER = "/bin/sleep 60 > /dev/null 2>&1 & echo $! > \"$1\"; shift; exec \"$@\""
SLEEPER = ("import subprocess; child = subprocess.Popen([\"/bin/sleep\", \"60\"], {options});"
           " Path({note!r}).write_text(str(child.pid))")


def _sleeper(note, options=""):
    return SLEEPER.format(options=options, note=str(note))


def _runs_on(note):
    """Whether the process whose id is in the note is still there."""
    try:
        os.kill(int(note.read_text(encoding="utf-8")), 0)
    except ProcessLookupError:
        return False
    return True


def _end(note):
    with contextlib.suppress(ProcessLookupError):
        os.kill(int(note.read_text(encoding="utf-8")), signal.SIGKILL)


@pytest.mark.parametrize("options, stays", [("", False), ("process_group=0", False), ("start_new_session=True", True)])
def test_what_a_test_leaves_in_its_session_is_ended_and_older_programs_live(place, tmp_path, options, stays):
    """The real start through a shell in a session of its own, as mutator makes it. A detached program is not found."""
    root, scratch, _outside = place
    old, new = tmp_path / "old", tmp_path / "new"
    # Without the output of the run: it would wait for a detached program that holds it.
    quiet = "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, "
    program = _fake_tests(tmp_path, _sleeper(new, quiet + options) + "\nsys.exit(3)")
    done = subprocess.run(["/bin/sh", "-c", OLDER, "sh", str(old), sys.executable, "-B", "-I", fresh.__file__, str(root), str(scratch), program],
                          cwd=root, capture_output=True, text=True, timeout=30, check=False, start_new_session=True)
    try:
        assert (done.returncode, done.stdout, done.stderr) == (3, "", "")
        assert _runs_on(new) == stays and _runs_on(old)
        assert fresh.runs(scratch) == 1
    finally:
        _end(old)
        _end(new)


def test_outside_a_session_of_its_own_nothing_is_ended_and_no_run_is_counted(place, tmp_path, monkeypatch):
    root, scratch, _outside = place
    note = tmp_path / "new"

    # The error itself and not a false getsid: with that, a mutant of own_session would end every new program of the user.
    def refuse():
        raise LookupError

    monkeypatch.setattr(fresh, "own_session", refuse)
    try:
        assert _run(root, scratch, _fake_tests(tmp_path, _sleeper(note))) == 0
        assert _runs_on(note) and fresh.runs(scratch) == 0
    finally:
        _end(note)


def test_the_session_is_its_own_when_it_or_its_shell_leads_it(monkeypatch):
    for leader in (os.getpid(), os.getppid()):
        monkeypatch.setattr(fresh.os, "getsid", lambda _process, leader=leader: leader)
        assert REAL_OWN_SESSION() == leader
    monkeypatch.setattr(fresh.os, "getsid", lambda _process: 1)
    with pytest.raises(LookupError, match="session 1 is not of this run"):
        REAL_OWN_SESSION()


def test_the_list_of_all_processes_holds_the_real_ones_and_never_zero():
    ids = fresh.everybody()
    assert {1, os.getpid(), os.getppid()} <= ids and 0 not in ids


def test_a_failed_list_of_all_processes_is_an_error(monkeypatch):
    # The real call without room for an answer: it writes nothing, as after an error.
    monkeypatch.setattr(fresh.ctypes, "sizeof", lambda _found: 0)
    with pytest.raises(OSError, match="no list of the processes"):
        fresh.everybody()


def test_of_session_takes_any_group_but_no_other_session():
    sleep = ["/bin/sleep", "60"]
    with subprocess.Popen(sleep, process_group=0) as near, subprocess.Popen(sleep, start_new_session=True) as far:
        try:
            assert os.getpgid(near.pid) != os.getpgrp()
            assert {os.getpid(), near.pid, far.pid} <= fresh.everybody()
            # The last one is no process: ids are 99999 at most on macOS.
            assert fresh.of_session({near.pid, far.pid, 10**7}, os.getsid(0)) == {near.pid}
            assert fresh.of_session({near.pid, far.pid}, None) == set()
        finally:
            near.kill()
            far.kill()


@pytest.mark.parametrize("problem", [PermissionError("no"), TimeoutError("stays"), LookupError("session"), ValueError("other")])
def test_no_pass_when_a_process_cannot_be_ended(place, tmp_path, monkeypatch, problem):
    root, scratch = place[0], adapter._scratch(tmp_path / "copy")
    scratch.mkdir()
    program = _fake_tests(tmp_path, "sys.exit(1)")
    counts = []

    def refuse(*_arguments):
        counts.append(fresh.runs(scratch))
        raise problem

    with monkeypatch.context() as patch:
        patch.setattr(fresh, "end_new", refuse)
        # The exit code of the tests stays; an error here would be one more killed mutant for mutator.
        assert _run(root, scratch, program) == 1
    # Marked before the attempt: on a timeout mutator can kill this file in the middle of it.
    assert counts == [0]
    assert [_run(root, scratch, program) for _ in range(2)] == [1, 1]
    assert fresh.runs(scratch) == 0
    result = verdict.gate(verdict.PASS, [], {"files": {"x.py": {"killed": 1, "survived": 0}}})
    assert adapter._require_fresh_runs(result, tmp_path / "copy")["status"] == verdict.INCOMPLETE


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_no_count_is_left_when_the_mark_cannot_be_written(tmp_path, monkeypatch):
    scratch, asked = tmp_path / "scratch", []
    _write(scratch / fresh.READY, "ready\n")
    (scratch / fresh.READY).chmod(0o400)
    # Never the real one here: with an empty set of older processes everything in this session would look new.
    monkeypatch.setattr(fresh, "end_new", lambda *_arguments: asked.append(1))
    fresh.settle(scratch, set())
    assert not scratch.exists() and fresh.runs(scratch) == 0 and asked == []


def _nobody(monkeypatch, listings):
    """No real process is looked for or ended: everybody() gives these listings, all of them of our session."""
    sent = []
    monkeypatch.setattr(fresh, "PAUSE", 0)
    monkeypatch.setattr(fresh, "everybody", lambda: listings.pop(0) if len(listings) > 1 else listings[0])
    monkeypatch.setattr(fresh, "of_session", lambda processes, _session: processes)
    monkeypatch.setattr(fresh.os, "kill", lambda process, signal_sent: sent.append((process, signal_sent)))
    return sent


def test_a_process_that_does_not_go_away_is_an_error(monkeypatch):
    sent = _nobody(monkeypatch, [{1, 2, 3, os.getpid(), os.getppid()}])
    with pytest.raises(TimeoutError, match=r"processes stay: \[3\]"):
        fresh.end_new({1, 2}, 7)
    assert sent == [(3, signal.SIGKILL)] * fresh.TRIES


def test_a_process_that_ends_by_itself_meanwhile_is_no_error(monkeypatch):
    _nobody(monkeypatch, [{4}, set()])

    def gone(_process, _sent):
        raise ProcessLookupError

    monkeypatch.setattr(fresh.os, "kill", gone)
    fresh.end_new(set(), 7)
