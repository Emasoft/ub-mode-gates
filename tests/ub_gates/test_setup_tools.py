"""Tests of the tool setup: the commands it builds, its refusals, and its exit codes.

Real processes are few on purpose (every mutant run executes this whole file): _run is exercised once
for success, failure, a missing program and a timeout. Every other step fakes _run and asserts the exact
command list, so a changed pin, flag or path fails a test.
"""

import base64
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

from scripts.ub_gates import preflight, setup_tools

PINS = preflight.PINS


class _Runs:
    """Records every command and environment a step launches; returns the given output."""

    def __init__(self, output=""):
        self.calls, self.output = [], output

    def __call__(self, command, env=None):
        self.calls.append((command, env))
        return self.output


def test_platform_reason_accepts_only_the_supported_platform():
    assert setup_tools.platform_reason("darwin", "arm64") is None
    for system, machine in (("linux", "x86_64"), ("darwin", "x86_64"), ("linux", "arm64")):
        reason = setup_tools.platform_reason(system, machine)
        assert f"{system}/{machine}" in reason
        assert "darwin/arm64" in reason


def test_env_passes_path_and_git_settings_but_no_other_variable(monkeypatch):
    monkeypatch.setenv("UB_TEST_SECRET", "x")
    monkeypatch.setenv("PATH", "/a:/b")
    env = setup_tools._env()
    assert "UB_TEST_SECRET" not in env
    assert env["PATH"] == "/a:/b"
    assert env["HOME"] == str(Path.home())
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null" and env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert set(env) == {"PATH", "HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_TERMINAL_PROMPT"}


def test_run_returns_output_and_passes_the_given_environment():
    env = {"PATH": os.defpath, "UB_PROBE": "seen"}
    code = "import os; print(os.environ.get('UB_PROBE'))"
    assert setup_tools._run([sys.executable, "-c", code], env) == "seen\n"


def test_run_starts_in_the_plugin_folder_and_not_in_the_project(tmp_path, monkeypatch):
    # uv reads the settings of the folder it starts in; a uv.toml of the project once ended the setup.
    monkeypatch.chdir(tmp_path)
    folder = setup_tools._run([sys.executable, "-c", "import os; print(os.getcwd())"]).strip()
    # The folder of the module and not of this file: mutator runs the module from a copy.
    assert Path(folder) == Path(setup_tools.__file__).resolve().parents[2]


def test_run_turns_a_failing_command_into_setup_error_with_its_exit_and_stderr():
    code = "import sys; sys.stderr.write('boom'); sys.exit(3)"
    with pytest.raises(setup_tools.SetupError) as error:
        setup_tools._run([sys.executable, "-c", code])
    assert "exit 3" in str(error.value) and "boom" in str(error.value)


def test_run_turns_a_missing_program_into_setup_error():
    with pytest.raises(setup_tools.SetupError) as error:
        setup_tools._run(["/nonexistent/ub-program"])
    assert "/nonexistent/ub-program" in str(error.value)


def test_run_turns_a_timeout_into_setup_error(monkeypatch):
    monkeypatch.setattr(setup_tools, "TIMEOUT", 0.2)
    with pytest.raises(setup_tools.SetupError):
        setup_tools._run([sys.executable, "-c", "import time; time.sleep(5)"])


@pytest.mark.parametrize("entries", [[], [".git"]])
def test_require_free_accepts_an_absent_empty_or_git_only_folder(tmp_path, entries):
    folder = tmp_path / "tool"
    folder.mkdir()
    for entry in entries:
        (folder / entry).mkdir()
    setup_tools._require_free(folder, "pin")
    assert folder.is_dir()


def test_require_free_creates_an_absent_folder(tmp_path):
    setup_tools._require_free(tmp_path / "a" / "tool", "pin")
    assert (tmp_path / "a" / "tool").is_dir()


def test_require_free_refuses_a_folder_with_other_content_and_names_the_pin(tmp_path):
    folder = tmp_path / "tool"
    folder.mkdir()
    (folder / "mine.txt").write_text("x")
    with pytest.raises(setup_tools.SetupError) as error:
        setup_tools._require_free(folder, "abc123")
    assert str(folder) in str(error.value) and "abc123" in str(error.value)
    assert (folder / "mine.txt").read_text() == "x"


def test_fetch_tool_leaves_a_clean_clone_at_its_pin_alone(tmp_path, monkeypatch):
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    monkeypatch.setattr(preflight, "clone_head", lambda folder: PINS["dryer"])
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: False)
    setup_tools.fetch_tool(tmp_path, "dryer")
    assert runs.calls == []


def test_fetch_tool_runs_the_four_git_steps_in_order_and_checks_the_head(tmp_path, monkeypatch):
    runs, heads = _Runs(), iter([None, PINS["crapper"]])
    monkeypatch.setattr(setup_tools, "_run", runs)
    monkeypatch.setattr(preflight, "clone_head", lambda folder: next(heads))
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: True)
    setup_tools.fetch_tool(tmp_path, "crapper")
    base = ["git", "-C", str(tmp_path / "crapper")]
    assert [call[0] for call in runs.calls] == [
        [*base, "init", "-q"],
        [*base, "config", "remote.origin.url", "https://github.com/unclebob/crapper.git"],
        [*base, "fetch", "-q", "--depth", "1", "origin", PINS["crapper"]],
        [*base, "checkout", "-q", "--detach", "FETCH_HEAD"],
    ]


def test_fetch_tool_refuses_a_clone_that_is_not_at_the_pin_after_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_tools, "_run", _Runs())
    monkeypatch.setattr(preflight, "clone_head", lambda folder: "0" * 40)
    monkeypatch.setattr(preflight, "clone_dirty", lambda folder: False)
    with pytest.raises(setup_tools.SetupError) as error:
        setup_tools.fetch_tool(tmp_path, "mutator")
    assert "mutator" in str(error.value) and PINS["mutator"] in str(error.value)


def test_fetch_tool_refuses_a_dirty_clone_at_the_pin_without_touching_it(tmp_path, monkeypatch):
    folder = tmp_path / "dryer"
    folder.mkdir()
    (folder / "edited.py").write_text("x")
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    monkeypatch.setattr(preflight, "clone_head", lambda path: PINS["dryer"])
    monkeypatch.setattr(preflight, "clone_dirty", lambda path: True)
    with pytest.raises(setup_tools.SetupError):
        setup_tools.fetch_tool(tmp_path, "dryer")
    assert runs.calls == [] and (folder / "edited.py").read_text() == "x"


def _locked_env(root, *dist_infos):
    """An interpreter, a site folder holding the given dist-info folders, and a lock of two pins.

    Each dist-info folder holds a RECORD that lists only itself, as an intact install would.
    """
    python = root / preflight.TOOL_PYTHON
    python.parent.mkdir(parents=True)
    python.write_text("")
    site = root / "envs" / "ub" / "lib" / "python3.13" / "site-packages"
    site.mkdir(parents=True)
    for name in dist_infos:
        (site / name).mkdir()
        (site / name / "RECORD").write_text(f"{name}/RECORD,,\n")
    (root / "lock").mkdir()
    (root / "lock" / "requirements.lock").write_text("tree-sitter==0.27.0 \\\n    --hash=sha256:aa\nb==2\n")
    return site


def _listed_file(site, data):
    """b/__init__.py, listed in the b-2 RECORD with the sha256 of data."""
    file = site / "b" / "__init__.py"
    file.parent.mkdir()
    file.write_bytes(data)
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode("ascii").rstrip("=")
    with (site / "b-2.dist-info" / "RECORD").open("a", encoding="utf-8") as record:
        record.write(f"b/__init__.py,sha256={digest},{len(data)}\n")
    return file


def _sync(root, *extra):
    return ["uv", "pip", "sync", "--python", str(root / preflight.TOOL_PYTHON), "--require-hashes", "--link-mode", "copy",
            *extra, str(root / "lock" / "requirements.lock")]


def test_make_env_keeps_an_env_that_holds_exactly_the_locked_packages(tmp_path, monkeypatch):
    _listed_file(_locked_env(tmp_path, "tree_sitter-0.27.0.dist-info", "b-2.dist-info"), b"x = 1\n")
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert runs.calls == []


def test_make_env_leaves_an_unlisted_file_for_preflight_to_report(tmp_path, monkeypatch):
    site = _locked_env(tmp_path, "tree_sitter-0.27.0.dist-info", "b-2.dist-info")
    (site / "added.py").write_text("x = 1\n")
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert runs.calls == [] and (site / "added.py").exists()


def test_make_env_syncs_a_drifted_env_without_making_a_new_venv(tmp_path, monkeypatch):
    _locked_env(tmp_path, "tree_sitter-0.26.0.dist-info", "b-2.dist-info")
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert [call[0] for call in runs.calls] == [_sync(tmp_path)]


def test_make_env_reinstalls_without_the_cache_when_a_listed_file_differs(tmp_path, monkeypatch):
    file = _listed_file(_locked_env(tmp_path, "tree_sitter-0.27.0.dist-info", "b-2.dist-info"), b"x = 1\n")
    file.write_bytes(b"x = 2\n")
    runs = _Runs()

    def reinstall(command, env=None):
        file.write_bytes(b"x = 1\n")
        return runs(command, env)

    monkeypatch.setattr(setup_tools, "_run", reinstall)
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert [call[0] for call in runs.calls] == [_sync(tmp_path, "--reinstall", "--no-cache")]


def test_make_env_refuses_when_a_listed_file_is_still_bad_after_the_reinstall(tmp_path, monkeypatch):
    _listed_file(_locked_env(tmp_path, "tree_sitter-0.27.0.dist-info", "b-2.dist-info"), b"x = 1\n").unlink()
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    with pytest.raises(setup_tools.SetupError, match="b/__init__.py is still missing or differs"):
        setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert [call[0] for call in runs.calls] == [_sync(tmp_path, "--reinstall", "--no-cache")]


def test_make_env_creates_the_venv_then_syncs_the_hashed_requirements(tmp_path, monkeypatch):
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert [call[0] for call in runs.calls] == [
        ["uv", "venv", "--python", "3.13", str(tmp_path / "envs" / "ub")],
        _sync(tmp_path),
    ]


def test_make_env_takes_out_the_two_files_of_an_older_uv_and_nothing_else(tmp_path, monkeypatch):
    # uv 0.7.12 writes them, and moving the env away, the remedy of the preflight, brought them back.
    site = _locked_env(tmp_path, "tree_sitter-0.27.0.dist-info", "b-2.dist-info")
    for name in ("_virtualenv.py", "_virtualenv.pth", "other.pth"):
        (site / name).write_text("x = 1\n", encoding="utf-8")
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert not (site / "_virtualenv.py").exists() and not (site / "_virtualenv.pth").exists()
    assert (site / "other.pth").exists() and runs.calls == []


def test_make_env_takes_the_two_files_out_of_an_env_that_uv_has_just_made(tmp_path, monkeypatch):
    site = tmp_path / "envs" / "ub" / "lib" / "python3.13" / "site-packages"
    runs = _Runs()

    def older_uv(command, env=None):
        if command[:2] == ["uv", "venv"]:
            site.mkdir(parents=True)
            for name in ("_virtualenv.py", "_virtualenv.pth"):
                (site / name).write_text("x = 1\n", encoding="utf-8")
        return runs(command, env)

    monkeypatch.setattr(setup_tools, "_run", older_uv)
    (tmp_path / "lock").mkdir()
    (tmp_path / "lock" / "requirements.lock").write_text("b==2\n")
    setup_tools.make_env(tmp_path, tmp_path / "lock")
    assert list(site.iterdir()) == []
    assert [call[0][:3] for call in runs.calls] == [["uv", "venv", "--python"], ["uv", "pip", "sync"]]


def test_write_pth_lists_the_three_tool_source_folders(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    runs = _Runs(f"{site}\n")
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.write_pth(tmp_path)
    python = str(tmp_path / preflight.TOOL_PYTHON)
    assert runs.calls[0][0] == [python, "-B", "-I", "-c", setup_tools.SITE_CODE]
    expected = "".join(f"{tmp_path / name / 'src'}\n" for name in ("crapper", "dryer", "mutator"))
    assert (site / "ub-tools.pth").read_text(encoding="utf-8") == expected


def test_fetch_grammars_copies_the_lock_and_downloads_into_its_own_home(tmp_path, monkeypatch):
    lock = tmp_path / "lockdir"
    lock.mkdir()
    (lock / "grammar.lock.json").write_text('{"a": "b"}', encoding="utf-8")
    root = tmp_path / "root"
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.fetch_grammars(root, lock)
    home = str(root / "grammar-home")
    assert (root / "lock" / "grammar.lock.json").read_text(encoding="utf-8") == '{"a": "b"}'
    assert runs.calls == [
        ([str(root / preflight.TOOL_PYTHON), "-B", "-I", "-c", setup_tools.GRAMMAR_CODE],
         {"PATH": os.defpath, "HOME": home, "XDG_CACHE_HOME": home}),
    ]
    assert (root / "grammar-home").is_dir()


def test_fetch_grammars_runs_again_over_the_folders_it_made(tmp_path, monkeypatch):
    lock = tmp_path / "lockdir"
    lock.mkdir()
    (lock / "grammar.lock.json").write_text("{}", encoding="utf-8")
    root = tmp_path / "root"
    runs = _Runs()
    monkeypatch.setattr(setup_tools, "_run", runs)
    setup_tools.fetch_grammars(root, lock)
    setup_tools.fetch_grammars(root, lock)
    assert len(runs.calls) == 2


def test_setup_runs_every_step_in_order_and_returns_the_adapter_verdict(tmp_path, monkeypatch):
    order = []
    monkeypatch.setattr(setup_tools, "fetch_tool", lambda root, name: order.append(("tool", name)))
    monkeypatch.setattr(setup_tools, "make_env", lambda root, lock: order.append(("env", lock)))
    monkeypatch.setattr(setup_tools, "write_pth", lambda root: order.append(("pth",)))
    monkeypatch.setattr(setup_tools, "fetch_grammars", lambda root, lock: order.append(("grammar", lock)))
    monkeypatch.setattr(preflight, "tool_env_reasons", lambda root: ["why"])
    root = tmp_path / "new" / "root"
    assert setup_tools.setup(root, tmp_path / "lk") == ["why"]
    assert root.is_dir()
    assert order == [("tool", "crapper"), ("tool", "dryer"), ("tool", "mutator"), ("env", tmp_path / "lk"),
                     ("pth",), ("grammar", tmp_path / "lk")]


def test_setup_accepts_a_root_that_already_exists(tmp_path, monkeypatch):
    for step in ("fetch_tool", "make_env", "fetch_grammars"):
        monkeypatch.setattr(setup_tools, step, lambda *args: None)
    monkeypatch.setattr(setup_tools, "write_pth", lambda root: None)
    monkeypatch.setattr(preflight, "tool_env_reasons", lambda root: [])
    assert setup_tools.setup(tmp_path, tmp_path / "lk") == []


def _main(monkeypatch, capsys, argv, *, reason=None, setup=None, check=None):
    monkeypatch.setattr(setup_tools, "platform_reason", lambda: reason)
    monkeypatch.setattr(setup_tools, "setup", setup or (lambda root: []))
    monkeypatch.setattr(preflight, "tool_env_reasons", check or (lambda root: []))
    code = setup_tools.main(argv)
    return code, json.loads(capsys.readouterr().out)


def test_main_refuses_an_unsupported_platform_before_any_step(tmp_path, monkeypatch, capsys):
    def never(root):
        raise AssertionError("setup must not run")

    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path)], reason="no", setup=never)
    assert (code, report) == (2, {"ok": False, "reasons": ["no"]})


def test_main_reports_a_step_that_fails_as_exit_2(tmp_path, monkeypatch, capsys):
    def failing(root):
        raise setup_tools.SetupError("git broke")

    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path)], setup=failing)
    assert (code, report) == (2, {"ok": False, "reasons": ["git broke"]})


def test_main_reports_a_step_out_of_time_as_exit_2(tmp_path, monkeypatch, capsys):
    def late(root):
        raise preflight.TimeLimit("time limit: git did not finish in 60 s")

    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path)], setup=late)
    assert (code, report) == (2, {"ok": False, "reasons": ["time limit: git did not finish in 60 s"]})


def test_main_exit_1_lists_the_reasons_when_the_folder_is_not_the_proven_one(tmp_path, monkeypatch, capsys):
    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path)], setup=lambda root: ["r1", "r2"])
    assert (code, report) == (1, {"ok": False, "reasons": ["r1", "r2"]})


def test_main_exit_0_when_the_folder_is_the_proven_one_and_passes_the_resolved_root(tmp_path, monkeypatch, capsys):
    seen = []
    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path)], setup=lambda root: seen.append(root) or [])
    assert (code, report) == (0, {"ok": True, "reasons": []})
    assert seen == [tmp_path.resolve()]


def test_main_check_only_reports_and_skips_the_platform_and_every_step(tmp_path, monkeypatch, capsys):
    def never(root):
        raise AssertionError("setup must not run")

    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path), "--check"], reason="no", setup=never,
                         check=lambda root: ["missing"])
    assert (code, report) == (1, {"ok": False, "reasons": ["missing"]})
    code, report = _main(monkeypatch, capsys, ["--root", str(tmp_path), "--check"], reason="no", setup=never)
    assert (code, report) == (0, {"ok": True, "reasons": []})


def test_main_requires_a_root(monkeypatch):
    with pytest.raises(SystemExit):
        setup_tools.main([])


def test_help_shows_the_first_line_of_the_module_doc(capsys):
    with pytest.raises(SystemExit):
        setup_tools._arguments(["--help"])
    assert setup_tools.__doc__.splitlines()[0] in " ".join(capsys.readouterr().out.split())
