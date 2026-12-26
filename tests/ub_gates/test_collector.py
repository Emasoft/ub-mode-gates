"""collector.py: in process with stand-ins, then with a real pytest for each kind of project setting (TRDD-AOJL33CP).

Apart from test_adapter.py because every mutant of adapter.py runs that whole file, and the real runs take seconds.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.ub_gates import adapter, collector

_MODULE = 'def add(a, b):\n    """\n    >>> add(1, 2)\n    3\n    """\n    return a + b\n'
_TESTS = ("import pytest\n\ndef test_one():\n    assert True\n\n"
          "@pytest.mark.slow\ndef test_two():\n    assert True\n")
_LINT = ("import pytest\n\n"
         "class LintItem(pytest.Item):\n    def runtest(self):\n        pass\n\n"
         "class LintFile(pytest.File):\n    def collect(self):\n"
         "        yield LintItem.from_parent(self, name='lint')\n\n"
         "def pytest_collect_file(file_path, parent):\n"
         "    if file_path.name == 'mod.py':\n        return LintFile.from_parent(parent, path=file_path)\n")


def _config(addopts=(), **options):
    return SimpleNamespace(getini=lambda _name: list(addopts), option=SimpleNamespace(**options))


@pytest.mark.parametrize("config, idle", [
    (_config(["-q"], setuponly=False), []),
    (_config(["--co", "-q"]), ["--co"]),
    (_config(["--collect-only"]), ["--collect-only"]),
    (_config(["--collectonly"]), ["--collectonly"]),
    (_config(setuponly=True, setupplan=True), ["setuponly", "setupplan"]),
    (_config(showfixtures=True), ["showfixtures"]),
    (_config(show_fixtures_per_test=True), ["show_fixtures_per_test"]),
])
def test_idle_names_the_settings_under_which_no_test_runs(config, idle):
    assert collector._idle(config) == idle


class _Function:
    def __init__(self, path):
        self.path = path


def test_recorder_lists_files_with_a_test_function_apart_from_files_with_other_items():
    recorder = collector.Recorder(_Function)
    recorder.pytest_itemcollected(_Function("/p/test_a.py"))
    recorder.pytest_itemcollected(SimpleNamespace(path="/p/mod.py"))
    recorder.pytest_itemcollected(SimpleNamespace(path="/p/test_a.py"))  # a doctest in a test file
    recorder.pytest_itemcollected(SimpleNamespace(fspath="/p/old.py"))  # pytest before version 7
    assert not recorder.finished
    recorder.pytest_collection_finish(SimpleNamespace(config=_config()))
    assert recorder.finished
    assert recorder.line().startswith(collector.MARKER)
    listing = json.loads(recorder.line().removeprefix(collector.MARKER))
    assert listing == {"functions": ["/p/test_a.py"], "others": ["/p/mod.py", "/p/old.py"], "idle": []}


@pytest.mark.parametrize("finishes", [True, False])
def test_main_prints_the_list_only_after_a_finished_collection(tmp_path, monkeypatch, capfd, finishes):
    seen = []

    def fake_main(args, plugins):
        seen.append((args, sys.path[0], sys.argv))
        if finishes:
            plugins[0].pytest_collection_finish(SimpleNamespace(config=_config()))
        return 3

    monkeypatch.setattr(pytest, "main", fake_main)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", ["collector.py", "--collect-only"])
    monkeypatch.chdir(tmp_path)
    assert collector.main(["--collect-only"]) == 3
    program = str(Path(pytest.__file__).with_name("__main__.py"))
    assert seen == [(["--collect-only"], os.getcwd(), [program, "--collect-only"])]
    printed = capfd.readouterr().out
    assert [line for line in printed.splitlines() if line.startswith(collector.MARKER)] == (
        [collector.MARKER + '{"functions": [], "others": [], "idle": []}'] if finishes else [])


def _collected(root, addopts="", ini="", extra=None):
    """What the adapter reads from a real collection in a small project with a doctest module."""
    files = {"pytest.ini": f"[pytest]\nmarkers = slow: slow test\n{ini}\naddopts = {addopts}\n",
             "tests/test_a.py": _TESTS, "pkg/__init__.py": "", "pkg/mod.py": _MODULE, **(extra or {})}
    for name, text in files.items():
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    env = {"HOME": str(root), "PATH": os.defpath, "PYTEST_ADDOPTS": "-p no:cacheprovider", "PYTHONDONTWRITEBYTECODE": "1"}
    command = [sys.executable, "-B", collector.__file__, "--collect-only", "-q"]
    done = subprocess.run(command, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          timeout=120, check=False)
    assert done.returncode == 0, done.stdout
    return adapter._collect_shape(done.stdout, root)


@pytest.mark.parametrize("addopts, ini", [
    ("", ""), ("-q", ""), ("-ra -q", ""), ("-qq", ""), ("-v", ""), ("-vv", ""), ("", "verbosity_test_cases = 2"),
    ("-m 'not slow'", ""), ("-k one", ""), ("--deselect tests/test_a.py::test_one", ""), ("--color=yes", ""),
    ("--strict-markers --strict-config", "filterwarnings = error"), ("-p no:terminal", ""), ("--rootdir=tests", ""),
    ("--junitxml=report.xml", ""), ("--doctest-modules", ""), ("--doctest-modules -q", ""),
    ("--tb=short", ""), ("-s -rA --durations=3", ""), ("-p no:warnings --log-cli-level=DEBUG", ""),
])
def test_the_list_does_not_depend_on_the_pytest_settings(tmp_path, addopts, ini):
    assert _collected(tmp_path, addopts, ini) == {"tests/test_a.py"}


def test_warnings_skipped_modules_and_project_summaries_do_not_disturb_the_list(tmp_path):
    extra = {"tests/test_w.py": "import warnings\nwarnings.warn('old', DeprecationWarning)\n\ndef test_w():\n    assert True\n",
             "tests/test_s.py": "import pytest\npytest.importorskip('no_such_package_xyz')\n",
             "conftest.py": "def pytest_terminal_summary(terminalreporter):\n    terminalreporter.write_line('my summary')\n"}
    assert _collected(tmp_path, "-ra", extra=extra) == {"tests/test_a.py", "tests/test_w.py"}


@pytest.mark.parametrize("addopts, extra", [("--doctest-modules", {}), ("", {"conftest.py": _LINT})])
def test_a_module_with_only_doctests_or_linter_items_is_judged(tmp_path, addopts, extra):
    collected = _collected(tmp_path, addopts, extra=extra)
    assert collected == {"tests/test_a.py"}
    assert adapter._classify(["pkg/mod.py"], collected)[1] == ["pkg/mod.py"]


def test_a_test_file_with_only_doctests_stays_a_test_file(tmp_path):
    extra = {"tests/test_doc.py": '"""\n>>> 1 + 1\n2\n"""\n'}
    assert _collected(tmp_path, "--doctest-modules", extra=extra) == {"tests/test_a.py", "tests/test_doc.py"}


def test_a_file_whose_tests_are_all_deselected_stays_a_test_file(tmp_path):
    # Counted as source it would be judged by gates that no test file can pass.
    extra = {"tests/test_slow.py": "import pytest\n\n@pytest.mark.slow\ndef test_s():\n    assert True\n"}
    assert _collected(tmp_path, "-m 'not slow'", extra=extra) == {"tests/test_a.py", "tests/test_slow.py"}


@pytest.mark.parametrize("addopts", [
    "--collect-only", "--co", "--setup-only", "--setup-plan", "--fixtures", "--fixtures-per-test",
])
def test_a_setting_under_which_no_test_runs_is_refused(tmp_path, addopts):
    with pytest.raises(ValueError, match="run no test"):
        _collected(tmp_path, addopts)
