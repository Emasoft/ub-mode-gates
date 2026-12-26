"""Removed files judged with real git and a real pytest run; only the tool preflight and the interpreter are stubbed.

Apart from test_adapter.py because every mutant of adapter.py runs that whole file, and these take seconds each.
"""

import json
import subprocess
import sys

from scripts.ub_gates import adapter, verdict


def _git(root, *args):
    # The machine's own hooks and signing must not decide a throwaway repository's commit.
    own = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "-C", str(root), *own, *args], check=True)


def _project(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "calc.py").write_text("def one():\n    return 2\n", encoding="utf-8")
    (root / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (root / "test_bad.py").write_text("import calc\n\n\ndef test_one():\n    assert calc.one() == 1\n", encoding="utf-8")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "start"]):
        _git(root, *args)
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: {"status": verdict.PASS, "reasons": []})
    monkeypatch.setattr(adapter.preflight, "project_interpreter", lambda _folder: sys.executable)
    return root


def _run(root, capsys, *argv):
    code = adapter.main(["--root", str(root), "--tools-root", str(root), "--changed-from-git",
                         "--allow-project-python", "--allow-baseline", "--allow-collection", *argv])
    return code, json.loads(capsys.readouterr().out)


def test_a_failing_test_that_is_removed_waits_for_the_owner_and_then_the_rest_decides(tmp_path, monkeypatch, capsys):
    """Releases 0.2.0 to 0.2.4 left the removed file out of sight (card 18E5NBUL)."""
    root = _project(tmp_path, monkeypatch)
    code, report = _run(root, capsys, "--removed", "gone.py")
    assert (code, report["verdict"]) == (1, verdict.FAIL)  # the control: with test_bad.py there the tests do fail
    (root / "test_bad.py").unlink()
    code, report = _run(root, capsys)
    assert (code, report["removed_unaccepted"]) == (2, ["test_bad.py"])
    code, report = _run(root, capsys, "--accept-removed", "test_bad.py")
    assert (code, report["verdict"]) == (0, verdict.NOT_APPLICABLE)


def test_pytest_exits_5_when_the_last_accepted_tests_are_gone(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path, monkeypatch)
    for name in ("test_ok.py", "test_bad.py"):
        (root / name).unlink()
    code, report = _run(root, capsys, "--accept-removed", "test_ok.py", "--accept-removed", "test_bad.py")
    assert (code, report["gates"]["g3"]["reasons"]) == (0, ["no tests are left; the owner accepted the test removal"])


def test_removed_code_that_a_test_imports_fails(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path, monkeypatch)
    (root / "calc.py").unlink()
    code, report = _run(root, capsys)
    assert (code, report["verdict"]) == (1, verdict.FAIL)
    assert "No module named 'calc'" in report["gates"]["g3"]["reasons"][0]


def test_removed_code_without_tests_is_held_until_a_first_test_exists(tmp_path, monkeypatch, capsys):
    """The remedy the ub-mode skill gives an owner for this block."""
    root = _project(tmp_path, monkeypatch)
    (root / "old.py").write_text("X = 1\n", encoding="utf-8")
    for name in ("test_ok.py", "test_bad.py"):
        (root / name).unlink()
    for args in (["add", "-A"], ["commit", "-qm", "no tests"]):
        _git(root, *args)
    (root / "old.py").unlink()
    code, report = _run(root, capsys)
    assert (code, report["gates"]["g3"]["reasons"]) == (2, ["the project has no tests to check the removal"])
    (root / "test_new.py").write_text("import calc\n\n\ndef test_one():\n    assert calc.one() == 2\n", encoding="utf-8")
    code, report = _run(root, capsys, "--allow-collection", "--allow-crapper-coverage", "--allow-mutation-sweep")
    assert (code, report["verdict"]) == (0, verdict.NOT_APPLICABLE)
