"""Focused safety tests for the adapter orchestration."""


import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.ub_gates import adapter, collector, manifest, verdict, workcopy


def _listed(functions, others=(), idle=()):
    """The output of a collection, as collector.py ends it."""
    listing = {"functions": list(functions), "others": list(others), "idle": list(idle)}
    return f"some pytest text\n\n{collector.MARKER}{json.dumps(listing)}\n"


def test_normalize_rejects_option_and_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    (root / "-x.py").write_text("x = 1\n")
    with pytest.raises(ValueError):
        adapter._normalize(root, ["--help"])
    with pytest.raises(ValueError):
        adapter._normalize(root, ["../outside.py"])
    with pytest.raises(ValueError):
        adapter._normalize(root, ["./-x.py"])
    with pytest.raises(ValueError):
        adapter._normalize(root, [str(root / "-x.py")])


def test_normalize_resolves_and_deduplicates_paths(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    assert adapter._normalize(root, ["a.py", str(root / "a.py")]) == ["a.py"]


def test_requested_missing_path_fails_closed_without_deletion_grant(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setattr(workcopy, "entries", lambda _root: [])
    missing, found = adapter._inventory(root, ["gone.py"])
    assert found == set()
    assert missing == ["gone.py: requested path missing from inventory; deletions are not authenticated"]

@pytest.mark.parametrize("change", [Path.unlink, lambda source: source.write_text("x = 2\n")],
                         ids=["deleted", "rewritten"])
def test_verified_copy_loss_blocks_inputs_after_runner(tmp_path, monkeypatch, change):
    folder = tmp_path / "copy"
    folder.mkdir()
    source = folder / "x.py"
    source.write_text("x = 1\n")

    def change_copy(*_args):
        change(source)
        return 0, "", False

    monkeypatch.setattr(adapter.workcopy, "run", change_copy)
    result = adapter._run(["runner"], folder, {}, 1, ["x.py"])
    assert result == ((0, "", False), "candidate input changed during subprocess", True)


def test_copy_loss_blocks_helper_before_launch(tmp_path, monkeypatch):
    folder = tmp_path / "copy"
    folder.mkdir()
    launches = []
    monkeypatch.setattr(adapter.workcopy, "run", lambda *args: launches.append(args))
    result = adapter._run(["runner"], folder, {}, 1, ["lost.py"])
    assert result == (None, "candidate input missing before subprocess", False)
    assert launches == []


def test_collection_names_test_files_by_their_test_functions(tmp_path):
    """A module with nothing but doctests or linter items is judged; a file with a test name stays a test."""
    for name in ("mod.py", "check_a.py", "test_doc.py", "tests/helper.py"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("x = 1\n")
    output = _listed(["check_a.py"], others=["mod.py", str(tmp_path / "test_doc.py"), "tests/helper.py"])
    assert adapter._collect_shape(output, tmp_path) == {"check_a.py", "test_doc.py", "tests/helper.py"}


@pytest.mark.parametrize("output, count", [("3 tests collected\n", 0), (_listed([]) + _listed([]), 2)])
def test_collection_needs_exactly_one_list(tmp_path, output, count):
    with pytest.raises(ValueError, match=f"pytest gave {count} lists of collected files"):
        adapter._collect_shape(output, tmp_path)


def test_collection_refuses_settings_under_which_no_test_runs(tmp_path):
    (tmp_path / "test_x.py").write_text("def test_x(): pass\n")
    with pytest.raises(ValueError, match="run no test: .*setuponly"):
        adapter._collect_shape(_listed(["test_x.py"], idle=["setuponly"]), tmp_path)


def test_grant_denial_is_separate_and_strict():
    assert adapter._denied({"project_python": True}) == [
        "policy: collection grant is not exactly true",
        "policy: baseline grant is not exactly true",
        "policy: crapper_coverage grant is not exactly true",
        "policy: mutation_sweep grant is not exactly true",
    ]
    assert adapter._denied({name: 1 for name in adapter.GRANTS}) == [
        f"policy: {name} grant is not exactly true" for name in adapter.GRANTS
    ]

def test_grant_denied_does_not_run_collect_or_baseline(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    calls = []
    monkeypatch.setattr(adapter, "_inventory", lambda *_args: ([], {"a.py"}))
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: {"status": verdict.PASS, "reasons": []})
    monkeypatch.setattr(adapter, "_collect", lambda *_args: calls.append("collect"))
    monkeypatch.setattr(adapter, "_baseline", lambda *_args: calls.append("baseline"))
    report = adapter.run(root, ["a.py"], tmp_path, {"project_python": True})
    assert report["verdict"] == verdict.INCOMPLETE
    assert calls == []

def test_collection_grant_denial_launches_nothing(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n")
    launches = []
    monkeypatch.setattr(adapter, "_inventory", lambda *_args: ([], {"a.py"}))
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: {"status": verdict.PASS, "reasons": []})
    monkeypatch.setattr(adapter.workcopy, "run", lambda *args: launches.append(args))
    report = adapter.run(root, ["a.py"], tmp_path, {"project_python": True})
    assert report["verdict"] == verdict.INCOMPLETE
    assert report["gates"]["g1"]["status"] == verdict.INCOMPLETE
    assert launches == []


def test_missing_candidate_rejected_before_preflight_or_runner(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    launches = []
    monkeypatch.setattr(adapter, "_inventory", lambda *_args: (["gone.py: requested path missing from inventory; deletions are not authenticated"], set()))
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: launches.append("preflight"))
    monkeypatch.setattr(adapter.workcopy, "run", lambda *args: launches.append(args))
    report = adapter.run(root, ["gone.py"], tmp_path, {})
    assert report["verdict"] == verdict.INCOMPLETE
    assert report["changed"] == ["gone.py"]
    assert launches == []


def test_baseline_nonzero_completed_is_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter, "_sealed_run", lambda *args, **kwargs: ((1, "two failed", False), None, False))
    status, reason = adapter._baseline(tmp_path, "python", {}, {"seconds": 3}, ["x.py"], None)
    assert status == verdict.FAIL
    assert "two failed" in reason


def test_baseline_timeout_is_incomplete(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter, "_sealed_run", lambda *args, **kwargs: ((-9, "", True), None, False))
    status, _reason = adapter._baseline(tmp_path, "python", {}, {"seconds": 3}, ["x.py"], None)
    assert status == verdict.INCOMPLETE


def test_unsupported_mixed_scope_preserves_baseline_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter.classify, "split", lambda *_args: {
        "tests": [], "sources": ["x.py"], "others": ["x.ts"], "none": []
    })
    monkeypatch.setattr(adapter, "_g1", lambda *_args: (adapter._gate(verdict.FAIL, "python CRAP failure"), ("fresh-digest", {"x.py": [{"namespace": "x"}]})))
    monkeypatch.setattr(adapter, "_g2", lambda *_args: adapter._gate(verdict.PASS, "python duplication checked"))
    monkeypatch.setattr(adapter, "_g3", lambda *_args: adapter._gate(verdict.FAIL, "python mutation failure"))
    gates = adapter._run_gates(tmp_path, ["x.py", "x.ts"], set(), tmp_path,
                               {"seconds": 3, "max_workers": 1}, {"crapper_coverage": True}, verdict.FAIL, None)
    assert gates["g1"]["status"] == verdict.FAIL
    assert gates["g2"]["status"] == verdict.INCOMPLETE
    assert gates["g3"]["status"] == verdict.FAIL
    assert gates["g1"]["details"]["unsupported_sources"] == ["x.ts"]
    assert gates["g2"]["details"]["unsupported_sources"] == ["x.ts"]

def test_sweep_requires_existing_coverage_and_never_uses_scan_as_evidence(tmp_path, monkeypatch):
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / "x.py").write_text("x = 1\n")
    monkeypatch.setattr(adapter, "_present", lambda *_args: True)
    launches = []
    monkeypatch.setattr(adapter, "_sealed_run", lambda _seal, command, *_args, **_kwargs: launches.append(command))
    calls = []
    fake_gate = type("Gate", (), {"decide": staticmethod(lambda *args: calls.append(args) or {"status": verdict.PASS, "reasons": [], "details": {}})})
    monkeypatch.setattr(adapter, "gate3", fake_gate)
    result = adapter._g3(folder, ["x.py"], tmp_path, {"seconds": 1, "max_workers": 1},
                         {"mutation_sweep": True}, verdict.PASS, None, None)
    assert result["status"] == verdict.INCOMPLETE
    assert launches == []
    assert calls == []


def test_sweep_rechecks_exact_coverage_after_scan(tmp_path, monkeypatch):
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / "x.py").write_text("x = 1\n")
    report = folder / "target/coverage/python/lcov.info"
    report.parent.mkdir(parents=True)
    report.write_bytes(b"fresh lcov")
    digest = adapter.hashlib.sha256(report.read_bytes()).hexdigest()
    functions = {"x.py": [{"namespace": "x"}]}
    commands = []
    seal = _passthrough_seal(folder)

    def run(_seal, command, *_args, **_kwargs):
        commands.append(command)
        if "--scan" in command:
            extra = folder / "coverage/another/lcov.info"
            extra.parent.mkdir(parents=True)
            extra.write_bytes(b"overlay")
        return (0, "Scan: 0 mutation sites in x.py\n", False), None, False

    monkeypatch.setattr(adapter, "_present", lambda *_args: True)
    monkeypatch.setattr(adapter, "_sealed_run", run)
    result = adapter._g3(folder, ["x.py"], tmp_path, {"seconds": 1, "max_workers": 1},
                         {"mutation_sweep": True}, verdict.PASS, (digest, functions), seal)
    assert result["status"] == verdict.INCOMPLETE
    assert len(commands) == 1
    assert commands[0] == [str((tmp_path / "envs/ub/bin/python").resolve()), "-B", "-I", "-m", "mutator", "--scan", "x.py"]

@pytest.mark.parametrize("swapped", [False, True])
def test_coverage_pairing_controls_sweep_digest(tmp_path, monkeypatch, swapped):
    import json
    import os
    import time
    from pathlib import Path

    sources = ["x.py"]
    (tmp_path / "x.py").write_text("def f():\n    return 0\ndef f():\n    return 1\n")
    coverage = tmp_path / "target/coverage/python/lcov.info"
    coverage.parent.mkdir(parents=True)
    data = b"SF:x.py\nDA:1,0\nDA:2,0\nDA:3,1\nDA:4,1\nend_of_record\n"
    coverage.write_bytes(data)
    metrics = tmp_path / ".metrics/crap.edn"
    metrics.parent.mkdir()
    first, second = ("100.0", "0.0") if swapped else ("0.0", "100.0")
    metrics.write_text(
        "{:entries [\n"
        f"  {{:name \"f\", :namespace \"x\", :complexity 4, :coverage {first}, :crap 20.0}}\n"
        f"  {{:name \"f\", :namespace \"x\", :complexity 2, :coverage {second}, :crap 2.0}}\n"
        "]}\n",
        encoding="utf-8",
    )
    functions = {"x.py": [
        {"name": "f", "namespace": "x", "start_line": 1, "end_line": 2, "complexity": 4},
        {"name": "f", "namespace": "x", "start_line": 3, "end_line": 4, "complexity": 2},
    ]}
    prefix = [str(tmp_path / "envs/ub/bin/python"), "-B", "-I"]
    crapper = [*prefix, "-m", "crapper", "--threshold", "10", *sources]
    helper = [*prefix, str(Path(adapter.__file__).with_name("toolside.py")), "functions", str(tmp_path), *sources]
    scan = [*prefix, "-m", "mutator", "--scan", *sources]
    sweep = [*prefix, "-m", "mutator", "--mutate-all", "--use-existing-coverage", "--max-workers", "1",
             "--test-command", adapter._fresh_command(tmp_path, tmp_path), *sources]
    calls = []

    def run(_seal, command, *_args, **_kwargs):
        if command == crapper:
            fresh = time.time() + 1
            os.utime(coverage, (fresh, fresh))
            os.utime(metrics, (fresh, fresh))
            return (2, "", False), None, False
        if command == helper:
            return (0, json.dumps(functions), False), None, False
        if command == scan:
            calls.append(command)
            return (0, "", False), None, False
        if command == sweep:
            calls.append(command)
            return (0, "", False), "stubbed sweep", False
        raise AssertionError(command)

    monkeypatch.setattr(adapter, "_sealed_run", run)
    limits = {"seconds": 1, "max_workers": 1}
    gate, reuse = adapter._g1(tmp_path, sources, tmp_path, limits, True, _passthrough_seal(tmp_path))
    assert gate["status"] == verdict.FAIL, gate["reasons"]
    assert ("x.py: f: stored coverage pairing differs" in gate["reasons"]) is swapped
    assert (reuse is None) is swapped
    result = adapter._g3(tmp_path, sources, tmp_path, limits, {"mutation_sweep": True}, verdict.PASS, reuse, _passthrough_seal(tmp_path))
    reason = "verified fresh coverage is required for --use-existing-coverage" if swapped else "stubbed sweep"
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == [reason]
    assert calls == ([] if swapped else [scan, sweep])

def test_limits_reject_workers_or_cap_over_4_gib():
    with pytest.raises(ValueError, match="max_workers"):
        adapter._limits({"max_workers": 2})
    with pytest.raises(ValueError, match="4 GiB"):
        adapter._limits({"max_bytes": 4 * 1024**3 + 1})



def test_coverage_rejects_target_symlink(tmp_path):
    target = tmp_path / "target"
    target.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        adapter._coverage_bytes(tmp_path)


def test_coverage_rejects_alternate_only_report(tmp_path):
    report = tmp_path / "coverage/python/lcov.info"
    report.parent.mkdir(parents=True)
    report.write_bytes(b"alternate")
    with pytest.raises(ValueError):
        adapter._coverage_bytes(tmp_path)


def test_coverage_propagates_nested_lstat_error(tmp_path, monkeypatch):
    base = tmp_path / "target/coverage/child"
    base.mkdir(parents=True)
    entry = base / "broken"
    entry.write_text("x")
    original = type(entry).lstat

    def fail_lstat(path):
        if path == entry:
            raise PermissionError("lstat denied")
        return original(path)

    monkeypatch.setattr(type(entry), "lstat", fail_lstat)
    with pytest.raises(PermissionError, match="lstat denied"):
        adapter._coverage_bytes(tmp_path)


def test_bad_coverage_digest_prevents_sweep_launch(tmp_path, monkeypatch):
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / "x.py").write_text("x = 1\\n")
    report = folder / "target/coverage/python/lcov.info"
    report.parent.mkdir(parents=True)
    report.write_bytes(b"fresh lcov")
    launches = []
    monkeypatch.setattr(adapter, "_present", lambda *_args: True)
    monkeypatch.setattr(adapter, "_sealed_run", lambda _seal, command, *_args, **_kwargs: launches.append(command))
    result = adapter._g3(folder, ["x.py"], tmp_path, {"seconds": 1, "max_workers": 1},
                         {"mutation_sweep": True}, verdict.PASS, ("bad digest", {"x.py": [{"namespace": "x"}]}), _passthrough_seal(folder))
    assert result["status"] == verdict.INCOMPLETE
    assert launches == []

def test_child_environment_suppresses_pytest_artifacts(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys

    tools_root = tmp_path / "tools"
    root = tools_root.resolve()
    monkeypatch.setenv("UB_CHILD_ENV_MARKER", "parent-only")
    env = adapter._test_environment(tools_root, tmp_path)
    bin_dir = (root / adapter.preflight.TOOL_PYTHON).parent
    home, temporary = env.pop("HOME"), env.pop("TMPDIR")
    assert env.pop("XDG_CACHE_HOME") == home != temporary
    assert [Path(place).parent for place in (home, temporary)] == [adapter._scratch(tmp_path)] * 2
    assert env == {
        "PATH": os.pathsep.join([str(bin_dir), *os.defpath.split(os.pathsep)]),
        "PYTEST_ADDOPTS": "-p no:cacheprovider",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    assert "UB_CHILD_ENV_MARKER" not in env

    probe = tmp_path / "probe"
    probe.mkdir()
    (probe / "probe_helper.py").write_text("VALUE = 4242\n", encoding="utf-8")
    (probe / "test_probe.py").write_text(
        "from probe_helper import VALUE\n"
        "\n"
        "\n"
        "def test_value():\n"
        "    assert VALUE == 4242\n",
        encoding="utf-8",
    )
    before = sorted(str(item.relative_to(probe)) for item in probe.rglob("*"))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "test_probe.py"],
        cwd=probe,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    after = sorted(str(item.relative_to(probe)) for item in probe.rglob("*"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert after == before

@pytest.mark.parametrize("name, text, installed, options", [
    ("pytest.ini", "addopts = --cov=pkg --cov-report=html", ("pytest_cov",), " --no-cov"),
    ("pyproject.toml", "addopts = [\"--strict\", \"-n\", \"auto\"]", ("xdist",), " -n0"),
    ("setup.cfg", "addopts = -n2", ("xdist",), " -n0"),
    ("tox.ini", "addopts = -n 4 --cov", ("pytest_cov", "xdist"), " --no-cov -n0"),
    ("pytest.toml", "addopts = [\"--numprocesses=logical\"]", ("xdist",), " -n0"),
    ("pytest.ini", "addopts = --cov=pkg -n 2", (), ""),
    ("pytest.ini", "addopts = -q", ("pytest_cov", "xdist"), ""),
    ("pytest.ini", "addopts = -p no:xdist -p no:cov", ("pytest_cov", "xdist"), ""),
    ("pytest.ini", "addopts = --no-name 3 --covers", ("pytest_cov", "xdist"), ""),
    ("notes.ini", "addopts = --cov=pkg -n 2", ("pytest_cov", "xdist"), ""),
])
@pytest.mark.parametrize("venv", [".venv", "venv"])
def test_child_environment_switches_off_a_plugin_that_the_project_uses(tmp_path, venv, name, text, installed, options):
    live = tmp_path / "live"
    for package in installed:
        (live / "lib/python3.13/site-packages" / package).mkdir(parents=True)
        (live / "lib/python3.13/site-packages" / package / "__init__.py").write_text("", encoding="utf-8")
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / venv).symlink_to(live)
    (folder / name).write_text(text, encoding="utf-8")
    assert adapter._environment(tmp_path / "tools", folder)["PYTEST_ADDOPTS"] == f"-p no:cacheprovider{options}"


def test_child_environment_imports_the_copy_and_not_the_editable_original(tmp_path):
    import os
    import subprocess
    import sys
    import venv

    project, folder = tmp_path / "proj", tmp_path / "copy"
    for place, value in ((project, "original"), (folder, "copy")):
        (place / "src").mkdir(parents=True)
        (place / "src" / "own_probe.py").write_text(f"VALUE = {value!r}\n", encoding="utf-8")
    venv.create(project / ".venv", symlinks=True)
    site = project / ".venv" / f"lib/python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    (site / "own.pth").write_text(f"{project / 'src'}\n", encoding="utf-8")
    (folder / ".venv").symlink_to(project / ".venv")

    def imported(env, start=folder):
        command = [str(folder / ".venv/bin/python"), "-c", "import own_probe; print(own_probe.VALUE)"]
        return subprocess.run(command, cwd=start, env=env, capture_output=True, text=True, timeout=30, check=True).stdout.strip()

    env = adapter._environment(tmp_path / "tools", folder)
    assert env["PYTHONPATH"] == os.pathsep.join(["src", str(folder / "src")])
    assert imported(env) == "copy"
    # A program that a test starts from another folder must not fall back to the original code.
    assert imported(env, tmp_path) == "copy"
    assert imported({**env, "PYTHONPATH": ""}) == "original"

def test_a_tool_gets_a_copy_of_the_grammar_as_its_home_and_the_tests_an_empty_one(tmp_path):
    tools, folder = tmp_path / "tools", tmp_path / "copy"
    grammar = tools / adapter.preflight.GRAMMAR_DIR / "Library/x.dylib"
    grammar.parent.mkdir(parents=True)
    grammar.write_text("grammar", encoding="utf-8")
    first, second = (Path(adapter._environment(tools, folder)["HOME"]) for _ in range(2))
    (first / "Library/x.dylib").write_text("changed by a test", encoding="utf-8")
    (first / "app").mkdir()
    assert (second / "Library/x.dylib").read_text(encoding="utf-8") == "grammar" and not (second / "app").exists()
    assert grammar.read_text(encoding="utf-8") == "grammar"
    assert not list(Path(adapter._test_environment(tools, folder)["HOME"]).iterdir())


def test_the_test_command_of_mutator_survives_a_shell(tmp_path):
    import shlex

    folder = tmp_path / "my copy"
    (folder / ".venv/bin").mkdir(parents=True)
    (folder / ".venv/bin/python").write_text("", encoding="utf-8")
    tools = tmp_path / "tool folder; $HOME"
    assert shlex.split(adapter._fresh_command(tools, folder)) == [
        str(tools.resolve() / adapter.preflight.TOOL_PYTHON), "-B", "-I", adapter.fresh.__file__,
        str(folder), str(adapter._scratch(folder)), str(folder / ".venv/bin/python")]


@pytest.mark.parametrize("status, files, found, expected", [
    (verdict.PASS, {"x.py": (2, 0)}, 4, verdict.PASS),
    (verdict.PASS, {"x.py": (2, 0)}, 3, verdict.INCOMPLETE),
    (verdict.PASS, {"x.py": (2, 0)}, 5, verdict.INCOMPLETE),
    (verdict.PASS, {"x.py": (2, 0), "y.py": (1, 0), "z.py": (0, 0)}, 6, verdict.PASS),
    (verdict.PASS, {"x.py": (2, 0), "y.py": (1, 0), "z.py": (0, 0)}, 0, verdict.INCOMPLETE),
    (verdict.FAIL, {"x.py": (1, 1)}, 0, verdict.FAIL),
    (verdict.PASS, {"x.py": (0, 0)}, 0, verdict.PASS),
    (verdict.NOT_APPLICABLE, {}, 0, verdict.NOT_APPLICABLE),
])
def test_a_pass_needs_every_test_run_from_tidy_folders(tmp_path, status, files, found, expected):
    folder = tmp_path / "copy"
    adapter._scratch(folder).mkdir()
    (adapter._scratch(folder) / adapter.fresh.READY).write_text("ready\n" * found, encoding="utf-8")
    details = {"files": {name: {"killed": killed, "survived": survived} for name, (killed, survived) in files.items()}}
    result = adapter._require_fresh_runs(verdict.gate(status, ["as before"], details), folder)
    assert (result["status"], result["details"], result["reasons"][0]) == (expected, details, "as before")
    assert any(f"{found} of " in reason for reason in result["reasons"]) == (expected != status)


def test_the_scratch_folder_is_private_new_and_removed_with_the_copy(tmp_path, monkeypatch):
    root, folder = _production_root(tmp_path), tmp_path / "copy"
    monkeypatch.setattr(adapter.workcopy, "make", lambda _parent: folder)
    plan, limits = {"copy": ["x.py"], "removed": [], "reasons": []}, {"max_bytes": 1000}
    adapter._fill_copy(root, plan, limits, {})
    assert adapter._scratch(folder).stat().st_mode & 0o777 == 0o700
    with pytest.raises(FileExistsError):
        adapter._fill_copy(root, plan, limits, {})
    report = {"kept": True}
    assert adapter._released(report, folder) is report
    assert not folder.exists() and not adapter._scratch(folder).exists()

def test_read_only_leftovers_do_not_spoil_the_report(tmp_path):
    folder = tmp_path / "copy"
    for place in (folder, adapter._scratch(folder)):
        (place / "left/deep").mkdir(parents=True)
        (place / "left/deep").chmod(0)
        (place / "left").chmod(0o500)
    report = {"kept": True}
    assert adapter._released(report, folder) is report
    assert not folder.exists() and not adapter._scratch(folder).exists()


def test_only_a_work_copy_that_stays_changes_the_verdict(tmp_path):
    folder = tmp_path / "copy"
    before = verdict.report({"status": verdict.PASS, "reasons": []},
                            {name: adapter._gate(verdict.PASS, "fine") for name in ("g1", "g2", "g3")}, ["x.py"], [], {})
    # The copy cannot be removed here because it is not there; the scratch folder has to go all the same.
    adapter._scratch(folder).mkdir()
    report = adapter._released(before, folder)
    assert report["verdict"] == verdict.INCOMPLETE and "scratch_left" not in report
    assert not adapter._scratch(folder).exists()
    assert [reason for reason in report["gates"]["g1"]["reasons"] if "cleanup failed" in reason and str(folder) in reason]
    # The gates have read all they need from the scratch folder, and a process that a test left running may still write there.
    # A file in its place stands in for a folder that cannot be removed.
    adapter._scratch(folder).write_text("", encoding="utf-8")
    folder.mkdir()
    report = adapter._released(before, folder)
    assert {**report, "scratch_left": None} == {**before, "scratch_left": None}
    assert str(adapter._scratch(folder)) in report["scratch_left"] and not folder.exists()


def test_a_scratch_folder_that_was_never_made_is_not_named(tmp_path):
    (tmp_path / "copy").mkdir()
    report = {"verdict": verdict.PASS}
    assert adapter._released(report, tmp_path / "copy") == report


def test_a_process_that_names_the_scratch_folder_only_is_none_of_the_copy(tmp_path):
    # A helper that a test left running, such as gpg-agent --homedir, names its folder in the process table.
    folder = tmp_path / "ub-gates-x"
    assert workcopy.leftovers(f"helper --home {adapter._scratch(folder)}/left/tmp-1\n", folder) == 0
    assert workcopy.leftovers(f"python fresh.py {folder} {adapter._scratch(folder)}\n", folder) == 1
    # Beside the copy, with the prefix that the README names for the folders of a stopped run.
    assert adapter._scratch(folder).parent == folder.parent and adapter._scratch(folder).name.startswith(workcopy.PREFIX)


def _refused_helper(folder, tools, limits, command="functions"):
    folder.mkdir()
    (folder / "x.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="stopped by the test"):
        adapter._tool_result(folder, command, ["x.py"], tools, limits, None)


@pytest.mark.parametrize("step, kind, launches", [
    (lambda folder, tools, limits: adapter._collect_and_baseline(folder, ["x.py"], "python", {"collection": True, "baseline": True}, (tools, limits, None)), "tests in", 2),
    (lambda folder, tools, limits: adapter._removal_gates(folder, "python", {"baseline": True}, (tools, limits, None), []), "tests in", 1),
    (lambda folder, tools, limits: adapter._g3_scan(folder, ["x.py"], tools, limits, None), "copy", 1),
    (_refused_helper, "copy", 1),
])
def test_every_other_launch_gets_the_environment_of_the_work_copy(tmp_path, monkeypatch, step, kind, launches):
    seen = []

    def sealed_run(_seal, _command, folder, env, *_args, **_kwargs):
        seen.append((folder, env))
        return None, "stopped by the test", None

    monkeypatch.setattr(adapter, "_environment", lambda _tools, folder: {"copy": folder})
    monkeypatch.setattr(adapter, "_test_environment", lambda _tools, folder: {"tests in": folder})
    monkeypatch.setattr(adapter, "_sealed_run", sealed_run)
    copy = tmp_path / "copy"
    step(copy, tmp_path / "tools", {"seconds": 1})
    assert seen == [(copy, {kind: copy})] * launches


class _PassthroughSeal:
    """A Seal stand-in that reads bytes directly; these cases test decision logic.

    Only the pre-existing decision tests use this: they assert what a gate
    decides, not what sealing detects, so a passthrough keeps their original
    assertion intact instead of turning every one of them into a seal test.
    """

    def __init__(self, folder):
        self._folder = folder

    def check(self, *_args, **_kwargs):
        return None

    def before(self, *_args, **_kwargs):
        return None

    def drop_new(self, *_args):
        return None

    def read_bytes(self, name):
        return (self._folder / name).read_bytes()


def _passthrough_seal(folder):
    return _PassthroughSeal(folder)


def _sealed_folder(tmp_path):
    """One sealed work-copy folder holding a single producer source file."""
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / "x.py").write_text("x = 1\n", encoding="utf-8")
    seal = manifest.Seal(folder, 100_000, manifest.expected(folder, ["x.py"], 100_000))
    return folder, seal


def test_sealed_run_source_mutation_then_exception_still_latches(tmp_path, monkeypatch):
    folder, seal = _sealed_folder(tmp_path)

    def mutate_then_raise(*_args):
        (folder / "x.py").write_text("x = 2\n", encoding="utf-8")
        (folder / "leak.txt").write_text("stray\n", encoding="utf-8")
        raise RuntimeError("runner exploded")

    monkeypatch.setattr(adapter.workcopy, "run", mutate_then_raise)
    with pytest.raises(manifest.DriftError) as caught:
        adapter._sealed_run(seal, ["runner"], folder, {}, 1, ["x.py"], ("out/result.txt",), step="runner")
    # The latched drift must win over the runner exception, and the later
    # re-check must refuse without ever observing again.
    assert "runner exploded" not in str(caught.value)
    with pytest.raises(manifest.DriftError, match=str(caught.value)):
        seal.check()


def test_sealed_run_source_mutation_then_timeout_result_latches(tmp_path, monkeypatch):
    folder, seal = _sealed_folder(tmp_path)

    def mutate_then_timeout(*_args):
        (folder / "x.py").write_text("x = 2\n", encoding="utf-8")
        return -9, "", True

    monkeypatch.setattr(adapter.workcopy, "run", mutate_then_timeout)
    with pytest.raises(manifest.DriftError, match="^sealed manifest entry changed or missing: x.py$"):
        adapter._sealed_run(seal, ["runner"], folder, {}, 1, ["x.py"], ("out/result.txt",), step="runner")
    # A timed-out result is evidence too, so the drift must replace it rather
    # than be reported in place of it.
    with pytest.raises(manifest.DriftError):
        seal.check()


@pytest.mark.parametrize("outcome, reason", [
    ((-9, "", True), "walk helper: timed out after 7 s; left behind: undeclared manifest directory: target"),
    ((1, "", False), "undeclared manifest directory: target"),
    (OSError("no fork"), "undeclared manifest directory: target"),
])
def test_sealed_run_names_the_time_limit_before_what_the_stopped_tool_left(tmp_path, monkeypatch, outcome, reason):
    # Seen in real runs: the block named only the half-written folder of a stopped sweep, never the limit.
    folder, seal = _sealed_folder(tmp_path)

    def leave_half(*_args):
        (folder / "target").mkdir()
        if isinstance(outcome, OSError):
            raise outcome
        return outcome

    monkeypatch.setattr(adapter.workcopy, "run", leave_half)
    with pytest.raises(manifest.DriftError) as caught:
        adapter._sealed_run(seal, ["runner"], folder, {}, 7, ["x.py"], ("target/result.txt",), step="walk helper")
    assert str(caught.value) == reason


def test_sealed_run_clean_exact_producer_output_returns_result(tmp_path, monkeypatch):
    folder, seal = _sealed_folder(tmp_path)
    launches = []

    def clean_producer(*args):
        launches.append(args)
        (folder / "out").mkdir()
        (folder / "out/result.txt").write_text("ok\n", encoding="utf-8")
        return 0, "clean", False

    monkeypatch.setattr(adapter.workcopy, "run", clean_producer)
    assert adapter._sealed_run(seal, ["runner"], folder, {}, 1, ["x.py"], ("out/result.txt",), step="runner") == (
        (0, "clean", False), None, False)
    assert len(launches) == 1
    assert seal.read_bytes("out/result.txt") == b"ok\n"
    with pytest.raises(manifest.DriftError):
        adapter._sealed_run(seal, ["runner"], folder, {}, 1, ["x.py"], ("out/result.txt",), step="runner")
    assert len(launches) == 1

@pytest.fixture(autouse=True)
def _tool_folder_on_demand(monkeypatch):
    """Most tests here call one step on its own, with neither the scratch folder nor a grammar folder on disk."""
    places, copytree = adapter.fresh.places, adapter.shutil.copytree

    def made(scratch):
        scratch.mkdir(parents=True, exist_ok=True)
        return places(scratch)

    def copied(source, target, *rest, **options):
        return copytree(source, target, *rest, **options) if os.path.exists(source) else target

    monkeypatch.setattr(adapter.fresh, "places", made)
    monkeypatch.setattr(adapter.shutil, "copytree", copied)


def _messy_run(folder):
    """A run whose tests leave a report, a cache folder and a file among the tool results."""
    def run(*_args):
        (folder / ".coverage").write_text("x", encoding="utf-8")
        (folder / ".hypothesis").mkdir()
        (folder / "out").mkdir(exist_ok=True)
        (folder / "out/result.txt").write_text("ok\n", encoding="utf-8")
        return 0, "done", False
    return run


def test_sealed_run_of_project_tests_drops_the_files_they_left(tmp_path, monkeypatch):
    folder, seal = _sealed_folder(tmp_path)
    monkeypatch.setattr(adapter.fresh, "KEEP", ("out",))
    monkeypatch.setattr(adapter.workcopy, "run", _messy_run(folder))
    result = adapter._sealed_run(seal, ["pytest"], folder, {}, 1, ["x.py"], ("out/result.txt",), runs_tests=True, step="tests")
    assert result == ((0, "done", False), None, False)
    assert sorted(path.name for path in folder.iterdir()) == ["out", "x.py"]
    assert seal.read_bytes("out/result.txt") == b"ok\n"


def test_sealed_run_of_a_tool_still_refuses_a_new_file(tmp_path, monkeypatch):
    folder, seal = _sealed_folder(tmp_path)
    monkeypatch.setattr(adapter.workcopy, "run", _messy_run(folder))
    with pytest.raises(manifest.DriftError, match="undeclared manifest entry: .coverage"):
        adapter._sealed_run(seal, ["scan"], folder, {}, 1, ["x.py"], ("out/result.txt",), step="scan")


@pytest.mark.parametrize("step, expected, name", [
    (lambda folder, tools, limits: adapter._collect(folder, ["x.py"], "python", {}, limits, None), True, "test collection"),
    (lambda folder, tools, limits: adapter._baseline_run(folder, "python", {}, limits, ["x.py"], None), True, "project tests"),
    (lambda folder, tools, limits: adapter._crapper_launch(folder, ["x.py"], tools, limits, None), True, "crapper"),
    (lambda folder, tools, limits: adapter._g3_sweep(folder, ["x.py"], tools, limits, None, ("digest", (), None)), True, "mutation sweep"),
    (lambda folder, tools, limits: adapter._g3_scan(folder, ["x.py"], tools, limits, None), False, "mutation scan"),
    (_refused_helper, False, "functions helper"),
    (lambda *place: _refused_helper(*place, "walk"), False, "walk helper"),
    (lambda *place: _refused_helper(*place, "duplicates"), False, "duplicates helper"),
])
def test_only_a_launch_that_runs_project_tests_may_leave_files_and_each_has_a_name(tmp_path, monkeypatch, step, expected, name):
    seen = []

    def sealed_run(*_args, step, runs_tests=False, **_kwargs):
        seen.append((runs_tests, step))
        return None, "stopped by the test", None

    monkeypatch.setattr(adapter, "_require_clean_storage", lambda *_args: None)
    monkeypatch.setattr(adapter, "_require_coverage", lambda *_args: None)
    monkeypatch.setattr(adapter, "_sealed_run", sealed_run)
    step(tmp_path / "copy", tmp_path / "tools", {"seconds": 1, "max_workers": 1})
    assert seen == [(expected, name)]


def _production_root(tmp_path):
    """A project root with one real source file and a real venv interpreter."""
    root = tmp_path / "root"
    (root / ".venv/bin").mkdir(parents=True)
    (root / ".venv/bin/python").write_text("", encoding="utf-8")
    (root / "x.py").write_text("def f():\n    return 0\n", encoding="utf-8")
    return root


def _production_limits():
    return {"max_bytes": 1_000_000, "seconds": 5, "max_workers": 1,
            "project_python": True, "collection": True, "baseline": True,
            "crapper_coverage": True, "mutation_sweep": True}


def _production_run(tmp_path, monkeypatch, process):
    """Drive run() with a real fill; only the processes and preflight are stubbed."""
    root = _production_root(tmp_path)
    monkeypatch.setattr(adapter, "_inventory", lambda _root, _changed: ([], {"x.py"}))
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: {"status": verdict.PASS, "reasons": []})
    monkeypatch.setattr(adapter.preflight, "project_interpreter", lambda _folder: "python")
    monkeypatch.setattr(adapter.workcopy, "make", lambda _parent: tmp_path / "copy")
    monkeypatch.setattr(adapter.workcopy, "run", process)
    # The plan is stubbed only because it shells out to git; the fill and the
    # Seal that verifies it are the real ones this regression is about.
    monkeypatch.setattr(adapter, "_copy_plan", lambda _root, _limits: (
        [("x.py", "file", 27)], {"copy": ["x.py"], "removed": ["old/lcov.info"], "reasons": []}))
    return adapter.run(root, ["x.py"], tmp_path, _production_limits())


def test_run_induce_drift_then_cleanup_error_keeps_first_reason(tmp_path, monkeypatch):
    launches = []

    def process(command, folder, _env, _seconds):
        launches.append(command)
        (folder / "stray.txt").write_text("drift\n", encoding="utf-8")
        (folder / "x.py").write_text("tampered\n", encoding="utf-8")
        return 0, "", False

    def fail_cleanup(_path):
        raise OSError("device busy")

    monkeypatch.setattr(adapter.shutil, "rmtree", fail_cleanup)
    report = _production_run(tmp_path, monkeypatch, process)

    assert report["verdict"] == verdict.INCOMPLETE
    assert all(item["status"] == verdict.INCOMPLETE for item in report["gates"].values())
    # Exactly one launch: the latched drift stops the run before collection.
    assert len(launches) == 1
    reasons = report["gates"]["g1"]["reasons"]
    # The drift reason is retained FIRST; the cleanup failure is reported separately.
    assert reasons[0] == "sealed manifest entry changed or missing: x.py"
    assert any("work copy cleanup failed: device busy" in reason for reason in reasons)
    assert "cleanup failed" not in reasons[0]
    # The removed list is retained alongside the first reason.
    assert report["removed"] == ["old/lcov.info"]


def test_run_late_drift_after_clean_collection_stops_baseline(tmp_path, monkeypatch):
    launches = []

    def process(command, folder, _env, _seconds):
        launches.append(command)
        if "--collect-only" in command:
            (folder / "x.py").write_text("late drift\n", encoding="utf-8")
            return 0, "x.py::test_x\n1 test collected\n", False
        return 0, "", False

    monkeypatch.setattr(adapter, "_collect_shape", lambda *_args: {"x.py"})
    report = _production_run(tmp_path, monkeypatch, process)

    assert report["verdict"] == verdict.INCOMPLETE
    assert all(item["status"] == verdict.INCOMPLETE for item in report["gates"].values())
    # Collection ran once; the baseline was refused by the latched drift.
    assert sum("--collect-only" in command for command in launches) == 1
    assert len(launches) == 1


def test_run_write_then_exception_makes_all_gates_incomplete(tmp_path, monkeypatch):
    launches = []

    def process(command, folder, _env, _seconds):
        launches.append(command)
        (folder / "x.py").write_text("drift\n", encoding="utf-8")
        raise RuntimeError("runner exploded")

    report = _production_run(tmp_path, monkeypatch, process)

    assert report["verdict"] == verdict.INCOMPLETE
    assert all(item["status"] == verdict.INCOMPLETE for item in report["gates"].values())
    assert len(launches) == 1
    assert all("runner exploded" not in reason
               for item in report["gates"].values() for reason in item["reasons"])


def test_run_write_then_timeout_makes_all_gates_incomplete(tmp_path, monkeypatch):
    launches = []

    def process(command, folder, _env, _seconds):
        launches.append(command)
        (folder / "x.py").write_text("drift\n", encoding="utf-8")
        return -9, "", True

    report = _production_run(tmp_path, monkeypatch, process)

    assert report["verdict"] == verdict.INCOMPLETE
    assert all(item["status"] == verdict.INCOMPLETE for item in report["gates"].values())
    assert len(launches) == 1


DRIFT_AFTER_REPORT = "undeclared manifest entry: stray.txt"


@pytest.mark.parametrize("mode", ["control", "write"])
def test_run_clean_later_launch_on_same_seal_needs_no_redeclaration(tmp_path, monkeypatch, mode):
    launches = []
    injected = []

    def process(command, folder, _env, _seconds):
        launches.append(command)
        if "--collect-only" in command:
            return 0, "x.py::test_x\n1 test collected\n", False
        return 0, "", False

    real_report = verdict.report

    def drifting_report(*args, **kwargs):
        result = real_report(*args, **kwargs)
        # Inject a new path into the filled copy ONLY after a passing report was
        # built from it: the seal must be re-verified by run() itself, or that
        # report escapes while the copy it describes is no longer the sealed one.
        if mode == "write" and result["verdict"] == verdict.PASS:
            injected.append(result)
            (tmp_path / "copy" / "stray.txt").write_text("late drift\n", encoding="utf-8")
        return result

    monkeypatch.setattr(adapter, "_collect_shape", lambda *_args: {"x.py"})
    monkeypatch.setattr(adapter, "_run_gates", lambda *args: {
        name: adapter._gate(verdict.PASS, "stubbed gate") for name in ("g1", "g2", "g3")})
    monkeypatch.setattr(verdict, "report", drifting_report)
    report = _production_run(tmp_path, monkeypatch, process)

    # Collection and baseline both launched on the ONE seal with no re-declaration
    # error: an empty declaration list admits nothing and refuses nothing.
    assert len(launches) == 2
    assert len(injected) == (1 if mode == "write" else 0)
    if mode == "control":
        assert report["verdict"] == verdict.PASS
        return
    # The drift landed after the gates read the copy, so the discarded report is
    # replaced by all gates INCOMPLETE keeping the FIRST reason and the same
    # removed list, and no PASS evidence survives.
    assert report["verdict"] == verdict.INCOMPLETE
    assert all(item["status"] == verdict.INCOMPLETE for item in report["gates"].values())
    for item in report["gates"].values():
        assert item["reasons"][0] == DRIFT_AFTER_REPORT
    assert report["removed"] == ["old/lcov.info"]

def test_run_early_report_drift_invalidates_all_gates(tmp_path, monkeypatch):
    launches = []
    injected = []

    def process(command, folder, _env, _seconds):
        launches.append(command)
        return 0, "", False

    real_report = verdict.report

    def drifting_report(*args, **kwargs):
        result = real_report(*args, **kwargs)
        # Inject a path into the filled copy ONLY after the early report was
        # built from it, so the seal re-check in run() must discard that report.
        reasons = result["gates"]["g1"]["reasons"]
        if reasons and reasons[0] == "candidate input missing from work copy":
            injected.append(result)
            (tmp_path / "copy" / "stray.txt").write_text("late drift\n", encoding="utf-8")
        return result

    monkeypatch.setattr(adapter, "_present", lambda *_args: False)
    monkeypatch.setattr(verdict, "report", drifting_report)
    report = _production_run(tmp_path, monkeypatch, process)

    assert len(injected) == 1
    assert launches == []
    assert report["verdict"] == verdict.INCOMPLETE
    assert all(item["status"] == verdict.INCOMPLETE for item in report["gates"].values())
    for item in report["gates"].values():
        assert item["reasons"][0] == DRIFT_AFTER_REPORT
    assert report["removed"] == ["old/lcov.info"]


def _write_crapper_evidence(folder, lcov_bytes, entry):
    """Land the Crapper outputs in a work copy with mtimes newer than the launch."""
    coverage, metrics = folder / "target/coverage/python/lcov.info", folder / ".metrics/crap.edn"
    coverage.parent.mkdir(parents=True)
    coverage.write_bytes(lcov_bytes)
    metrics.parent.mkdir()
    metrics.write_text(entry, encoding="utf-8")
    fresh = time.time() + 1
    for item in (coverage, metrics):
        os.utime(item, (fresh, fresh))


@pytest.mark.parametrize("crapping_exit", [0, 99])
def test_crapper_failure_stops_before_scan_or_sweep(tmp_path, monkeypatch, crapping_exit):
    """Identical matching evidence, varied only by the Crapper exit code.

    Exit 0 is the control: it must reach the stubbed scan and sweep. An
    unexpected nonzero exit must reach neither, because reuse is None and the
    sweep digest guard refuses before the first launch. The seal is real, so
    the evidence the gate reads back is sealed exactly as it lands.
    """
    sources = ["x.py"]
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / "x.py").write_text("def f():\n    return 0\n")
    seal = manifest.Seal(folder, 100_000, manifest.expected(folder, ["x.py"], 100_000))
    data = b"SF:x.py\nDA:1,1\nDA:2,1\nend_of_record\n"
    entry = (
        "{:entries [\n"
        "  {:name \"f\", :namespace \"x\", :complexity 1, :coverage 100.0, :crap 1.0}\n"
        "]}\n"
    )
    functions = {"x.py": [{"name": "f", "namespace": "x", "start_line": 1, "end_line": 2, "complexity": 1}]}
    prefix = [str(tmp_path / "envs/ub/bin/python"), "-B", "-I"]
    crapper = [*prefix, "-m", "crapper", "--threshold", "10", *sources]
    helper = [*prefix, str(Path(adapter.__file__).with_name("toolside.py")), "functions", str(folder), *sources]
    scan = [*prefix, "-m", "mutator", "--scan", *sources]
    sweep = [*prefix, "-m", "mutator", "--mutate-all", "--use-existing-coverage", "--max-workers", "1",
             "--test-command", adapter._fresh_command(tmp_path, folder), *sources]
    launches = []

    def run(command, _folder, _env, _seconds):
        if command == crapper:
            # The producer writes the identical matching evidence, then reports
            # its exit code; freshness comes from the mtimes the helper sets.
            _write_crapper_evidence(folder, data, entry)
            return crapping_exit, "", False
        if command == helper:
            return 0, json.dumps(functions), False
        if command in (scan, sweep):
            launches.append(command)
            return 0, "", False
        raise AssertionError(command)

    fake_gate = type("Gate", (), {"decide": staticmethod(lambda *args: {"status": verdict.PASS, "reasons": [], "details": {}})})
    monkeypatch.setattr(adapter.workcopy, "run", run)
    monkeypatch.setattr(adapter, "_observe", lambda _folder: ("", None))
    monkeypatch.setattr(adapter, "gate3", fake_gate)
    limits = {"seconds": 1, "max_workers": 1}
    gate, reuse = adapter._g1(folder, sources, tmp_path, limits, True, seal)
    result = adapter._g3(folder, sources, tmp_path, limits, {"mutation_sweep": True}, verdict.PASS, reuse, seal)
    # The declared evidence landed inside the one real seal and is readable in
    # both branches, whichever exit code the producer reported.
    assert seal.read_bytes("target/coverage/python/lcov.info") == data
    assert seal.read_bytes(".metrics/crap.edn") == entry.encode("utf-8")
    if crapping_exit == 0:
        assert gate["status"] == verdict.PASS, gate["reasons"]
        assert reuse is not None
        assert result["status"] == verdict.PASS, result["reasons"]
        assert launches == [scan, sweep]
        return
    # The producer wrote valid-looking evidence and then failed unexpectedly:
    # the independent G1 verdict is INCOMPLETE naming that exit, reuse is
    # refused, and neither mutation command ever launches.
    assert gate["status"] == verdict.INCOMPLETE, gate["reasons"]
    assert gate["reasons"] == [f"crapper failed (exit {crapping_exit}, timeout=False): "]
    assert reuse is None
    assert result["status"] == verdict.INCOMPLETE
    assert result["reasons"] == ["verified fresh coverage is required for --use-existing-coverage"]
    assert launches == []


def test_mutation_files_deduplicates_namespaces_and_rejects_collisions():
    functions = {"x.py": [{"namespace": "pkg::module"}, {"namespace": "pkg::module"}]}
    assert adapter._mutation_files(functions, ["x.py"]) == (".metrics/mutate/pkg/module.edn",)

    functions["y.py"] = [{"namespace": "pkg/module"}]
    with pytest.raises(ValueError, match="map to one mutation path"):
        adapter._mutation_files(functions, ["x.py", "y.py"])

@pytest.mark.parametrize("scenario", ["helper", "guess", "collision"])
def test_run_gates_reads_declared_mutation_evidence(tmp_path, monkeypatch, scenario):
    """G1 stays FAIL while G3 trusts only the helper-derived mutation path.

    A real Seal wraps the sweep, so a declared EDN the gate delivers is
    sealed bytes, an undeclared filename guess latches drift, and two
    namespaces folding onto one path are refused before any launch.
    """
    import hashlib

    folder = tmp_path / "copy"
    folder.mkdir()
    for name in ("x.py", "y.py"):
        (folder / name).write_text("def f():\n    return 0\n")
    lcov_bytes = b"SF:x.py\nDA:1,1\nDA:2,1\nend_of_record\nSF:y.py\nDA:1,1\nDA:2,1\nend_of_record\n"
    lcov = folder / "target/coverage/python/lcov.info"
    lcov.parent.mkdir(parents=True)
    lcov.write_bytes(lcov_bytes)
    crap = folder / ".metrics/crap.edn"
    crap.parent.mkdir()
    crap.write_text("{:entries []}\n", encoding="utf-8")
    sealed = ["x.py", "y.py", "target/coverage/python/lcov.info", ".metrics/crap.edn"]
    seal = manifest.Seal(folder, 100_000, manifest.expected(folder, sealed, 100_000))

    python = str((tmp_path / "tools").resolve() / "envs/ub/bin/python")
    sources = ["x.py", "y.py"]
    scan = [python, "-B", "-I", "-m", "mutator", "--scan", *sources]
    sweep = [python, "-B", "-I", "-m", "mutator", "--mutate-all", "--use-existing-coverage", "--max-workers", "1",
             "--test-command", adapter._fresh_command(tmp_path / "tools", folder), *sources]
    limits = {"seconds": 1, "max_workers": 1}
    grants = {"crapper_coverage": True, "mutation_sweep": True}
    written = b"{:survivors [1]}\n"
    launches = []
    decisions = []

    def run(command, _folder, _env, _seconds):
        if command == scan:
            launches.append("scan")
            return 0, "", False
        if command == sweep:
            launches.append("sweep")
            leaf = "x.edn" if scenario == "guess" else "pkg/module.edn"
            target = folder / ".metrics/mutate" / leaf
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(written)
            return 0, "", False
        raise AssertionError(command)

    records = {"x.py": [{"name": "f", "namespace": "pkg::module"}], "y.py": []}
    if scenario == "collision":
        records["y.py"] = [{"name": "g", "namespace": "pkg/module"}]

    def fake_g1(_folder, _sources, _tools, _limits, _grant, _seal):
        reuse = (hashlib.sha256(lcov_bytes).hexdigest(), records)
        return verdict.gate(verdict.FAIL, ["independent crapper failure"], {}), reuse

    class FakeGate3:
        @staticmethod
        def decide(_changed, _scan, _sweep, snapshots, _window, _clean):
            decisions.append(dict(snapshots))
            assert ".metrics/mutate/pkg/module.edn" in snapshots
            assert snapshots[".metrics/mutate/pkg/module.edn"].encode("utf-8") == written
            return verdict.gate(verdict.PASS, [], {})

    monkeypatch.setattr(adapter, "_g1", fake_g1)
    monkeypatch.setattr(adapter, "_g2", lambda *args: verdict.gate(verdict.PASS, [], {}))
    monkeypatch.setattr(adapter, "_observe", lambda _folder: ("", None))
    monkeypatch.setattr(adapter, "gate3", FakeGate3)
    monkeypatch.setattr(adapter.workcopy, "run", run)

    if scenario == "collision":
        result = adapter._run_gates(folder, sources, set(), tmp_path / "tools", limits, grants, verdict.PASS, seal)
        assert result["g1"]["status"] == verdict.FAIL, result["g1"]["reasons"]
        assert result["g3"]["status"] == verdict.INCOMPLETE
        assert any("map to one mutation path" in reason for reason in result["g3"]["reasons"])
        assert launches == []
        assert decisions == []
        return
    if scenario == "guess":
        with pytest.raises(manifest.DriftError, match=r"undeclared manifest (entry|directory): \.metrics/mutate"):
            adapter._run_gates(folder, sources, set(), tmp_path / "tools", limits, grants, verdict.PASS, seal)
        assert launches == ["scan", "sweep"]
        assert decisions == []
        return
    result = adapter._run_gates(folder, sources, set(), tmp_path / "tools", limits, grants, verdict.PASS, seal)
    assert result["g1"]["status"] == verdict.FAIL, result["g1"]["reasons"]
    assert result["g2"]["status"] == verdict.PASS
    assert result["g3"]["status"] == verdict.PASS, result["g3"]["reasons"]
    assert launches == ["scan", "sweep"]
    assert len(decisions) == 1
    assert seal.read_bytes("target/coverage/python/lcov.info") == lcov_bytes

MUTATION_KILL_REASON = "Mutator does not distinguish test failures from timeouts or failed launches"


def _mutation_form(name, line, end, killed=0, survived=0, uncovered=0, sites=1):
    import json

    fields = {"id": name, "file": "x.py", "line": line, "end-line": end,
              "killed": killed, "survived": survived, "uncovered": uncovered, "sites": sites}
    return "{" + " ".join(f":{key} {json.dumps(value)}" for key, value in fields.items()) + "}"


def _mutation_snapshot(*forms):
    import json

    meta = {"source": "x.py", "namespace": "pkg.one", "tested-at": "2026-12-04T10:20:30+00:00"}
    pairs = " ".join(f":{key} {json.dumps(value)}" for key, value in meta.items())
    return "{" + pairs + " :outcomes {} :forms [" + " ".join(forms) + "]}"


@pytest.mark.parametrize("case", [
    "kills", "kills-survivor", "kills-uncovered", "kills-sweep-exit", "zero-sites",
    "zero-sites-sweep-exit",
])
def test_g3_qualifies_kills_before_proving_a_verdict(tmp_path, monkeypatch, case):
    """Real gate3.decide; kills are reported as unverified, never move a red count, never block a PASS."""
    from datetime import UTC, datetime

    specs = {
        "kills": dict(forms=[("f", 1, 6, 1, 0, 0, 1)], rows="  x.py:3 replace op  [f]\n", sites=1,
                      sweep_code=0, status=verdict.PASS, detail_status=verdict.PASS,
                      detail={"killed": 0, "unverified_kills": 1, "survived": 0, "uncovered": 0},
                      kill_reason=True, sweep_reason=None),
        "kills-survivor": dict(forms=[("f", 1, 6, 1, 0, 0, 1), ("g", 10, 15, 0, 1, 0, 1)],
                               rows="  x.py:3 replace op  [f]\n  x.py:12 replace op  [g]\n", sites=2,
                               sweep_code=0, status=verdict.FAIL, detail_status=verdict.FAIL,
                               detail={"killed": 0, "unverified_kills": 1, "survived": 1,
                                       "uncovered": 0},
                               kill_reason=True, sweep_reason=None),
        "kills-uncovered": dict(forms=[("f", 1, 6, 1, 0, 0, 1), ("g", 10, 15, 0, 0, 1, 1)],
                                rows="  x.py:3 replace op  [f]\n  x.py:12 replace op  [g]\n", sites=2,
                                sweep_code=0, status=verdict.FAIL, detail_status=verdict.FAIL,
                                detail={"killed": 0, "unverified_kills": 1, "survived": 0,
                                        "uncovered": 1},
                                kill_reason=True, sweep_reason=None),
        "kills-sweep-exit": dict(forms=[("f", 1, 6, 1, 0, 0, 1)], rows="  x.py:3 replace op  [f]\n",
                                 sites=1, sweep_code=2, status=verdict.INCOMPLETE,
                                 detail_status=verdict.PASS,
                                 detail={"killed": 0, "unverified_kills": 1, "survived": 0,
                                         "uncovered": 0},
                                 kill_reason=True, sweep_reason="sweep: unexpected exit 2"),
        "zero-sites": dict(forms=[], rows="", sites=0, sweep_code=0,
                           status=verdict.NOT_APPLICABLE, detail_status=verdict.NOT_APPLICABLE,
                           detail={"scan_sites": 0}, kill_reason=False, sweep_reason=None),
        "zero-sites-sweep-exit": dict(forms=[], rows="", sites=0, sweep_code=2,
                                      status=verdict.INCOMPLETE,
                                      detail_status=verdict.NOT_APPLICABLE,
                                      detail={"scan_sites": 0}, kill_reason=False,
                                      sweep_reason="sweep: unexpected exit 2"),
    }
    spec = specs[case]
    folder = tmp_path / "copy"
    folder.mkdir()
    (folder / "x.py").write_text("x = 1\n")
    scan_output = f"Scan: {spec['sites']} mutation sites in x.py\n" + spec["rows"]
    snapshots = ({"x.edn": _mutation_snapshot(*(_mutation_form(*form) for form in spec["forms"]))}
                 if spec["forms"] else {})
    fixed = datetime(2026, 12, 4, 10, 20, 30, tzinfo=UTC)

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    launches, runs = [], [(0, scan_output, False), (spec["sweep_code"], "", False)]

    def run(_seal, command, *_args, **_kwargs):
        launches.append(command)
        return runs.pop(0), None, False

    monkeypatch.setattr(adapter, "datetime", _Clock)
    monkeypatch.setattr(adapter, "_present", lambda *_args: True)
    monkeypatch.setattr(adapter, "_sealed_digest", lambda *_args: "fresh-digest")
    monkeypatch.setattr(adapter, "_sealed_run", run)
    monkeypatch.setattr(adapter, "_snapshots", lambda *_args: (snapshots, True))
    # One baseline, one trial run and one mutant, as fresh.py counts them.
    monkeypatch.setattr(adapter.fresh, "runs", lambda _scratch: 3)
    reuse = ("fresh-digest", {"x.py": [{"namespace": "pkg::module"}]})
    result = adapter._g3(folder, ["x.py"], tmp_path, {"seconds": 1, "max_workers": 1},
                         {"mutation_sweep": True}, verdict.PASS, reuse, None)
    assert launches == [
        adapter._tool_command(tmp_path, "mutator", "--scan", "x.py"),
        adapter._tool_command(tmp_path, "mutator", "--mutate-all", "--use-existing-coverage",
                              "--max-workers", "1", "--test-command", adapter._fresh_command(tmp_path, folder), "x.py"),
    ]
    assert result["status"] == spec["status"]
    file_detail = result["details"]["files"]["x.py"]
    assert file_detail["status"] == spec["detail_status"]
    for key, value in spec["detail"].items():
        assert file_detail[key] == value
    if spec["kill_reason"]:
        assert file_detail["reasons"].count(MUTATION_KILL_REASON) == 1
        assert "\n".join(result["reasons"]).count(MUTATION_KILL_REASON) == 1
    else:
        assert "unverified_kills" not in file_detail
        assert MUTATION_KILL_REASON not in "\n".join(result["reasons"])
    if spec["sweep_reason"]:
        assert spec["sweep_reason"] in "\n".join(result["reasons"])


# ---- end-to-end group E1-E9: adapter.main driven from argv to JSON and exit code ----

_E2E_OK = (0, "", False)
_E2E_COLLECT = (0, _listed(["tests/test_x.py"]), False)
_E2E_LCOV = b"SF:x.py\nDA:1,1\nDA:2,1\nend_of_record\n"
_E2E_WALK = ["x.py", "tests/test_x.py"]
_E2E_ORDER = ["collect", "baseline", "crapper", "functions", "walk", "duplicates"]
_E2E_POLICY = "policy: mutation sweep grant is not exactly true"
_E2E_UNSUPPORTED = "unsupported changed source language: y.ts"
_E2E_DRIFT = "sealed manifest entry changed or missing: x.py"
_E2E_PAIR = {"score": 0.8, "left": {"file": "x.py", "start_line": 1, "end_line": 2},
             "right": {"file": "y.py", "start_line": 1, "end_line": 2}}
_E2E_GATES = ("g1", "g2", "g3")


def _e2e_json(value):
    return lambda _folder: (0, json.dumps(value), False)


def _e2e_dups(files=("tests/test_x.py", "x.py"), pairs=(), warnings=()):
    return {"files": {name: {"entries": 2, "below": 1} for name in files},
            "warnings": list(warnings), "pairs": list(pairs)}


def _e2e_crapper(complexity):
    """Crapper evidence for one function at full coverage: its CRAP equals its complexity."""
    entry = ("{:entries [\n  {:name \"f\", :namespace \"x\", :complexity %d, "
             ":coverage 100.0, :crap %d.0}\n]}\n" % (complexity, complexity))

    def crapper(folder):
        _write_crapper_evidence(folder, _E2E_LCOV, entry)
        return _E2E_OK
    return crapper


def _e2e_functions(complexity):
    return {"x.py": [{"name": "f", "namespace": "x", "start_line": 1, "end_line": 2, "complexity": complexity}]}


def _e2e_complex(complexity):
    return {"crapper": _e2e_crapper(complexity), "functions": _e2e_json(_e2e_functions(complexity))}


def _e2e_sweep(folder):
    target = folder / ".metrics/mutate/x.edn"
    target.parent.mkdir(parents=True)
    target.write_text("{}\n", encoding="utf-8")
    return _E2E_OK


def _e2e_tamper(folder):
    (folder / "x.py").write_text("tampered\n", encoding="utf-8")
    return 0, json.dumps(_e2e_dups()), False


def _e2e_fakes(**overrides):
    fakes = {"collect": lambda _folder: _E2E_COLLECT, "baseline": lambda _folder: _E2E_OK,
             "crapper": _e2e_crapper(1), "functions": _e2e_json(_e2e_functions(1)),
             "walk": _e2e_json({"files": _E2E_WALK}), "duplicates": _e2e_json(_e2e_dups()),
             "scan": lambda _folder: _E2E_OK, "sweep": _e2e_sweep}
    return {**fakes, **overrides}


def _e2e_gate3(status, killed, survived):
    detail = {"status": status, "killed": killed, "survived": survived, "uncovered": 0, "reasons": []}
    decision = {"status": status, "reasons": [], "details": {"files": {"x.py": detail}}}
    return type("Gate", (), {"decide": staticmethod(lambda *_args: decision)})


def _e2e_shapes(tools, folder):
    base = [str(tools / "envs/ub/bin/python"), "-B", "-I"]
    helper = [*base, str(Path(adapter.__file__).with_name("toolside.py"))]
    return {"collect": ["python", "-B", collector.__file__, "--collect-only", "-q"],
            "baseline": ["python", "-B", "-m", "pytest"],
            "crapper": [*base, "-m", "crapper", "--threshold", "10", "x.py"],
            "functions": [*helper, "functions", str(folder), "x.py"],
            "walk": [*helper, "walk", str(folder)],
            "duplicates": [*helper, "duplicates", str(folder)],
            "scan": [*base, "-m", "mutator", "--scan", "x.py"],
            "sweep": [*base, "-m", "mutator", "--mutate-all", "--use-existing-coverage",
                      "--max-workers", "1", "--test-command", adapter._fresh_command(tools, folder), "x.py"]}


def _e2e_run(shapes, fakes, launches, unexpected):
    def match(command):
        return [name for name, shape in shapes.items()
                if command == shape or (name == "duplicates" and command[:len(shape)] == shape)]

    def run(command, folder, _env, _seconds):
        names = match(command)
        if not names:
            unexpected.append(command)
            return 1, "unexpected", False
        launches.append(names[0])
        return fakes[names[0]](Path(folder))
    return run


def _main_case(tmp_path, monkeypatch, capsys, fakes, extra_argv=(), check_reasons=(), extra_files=None):
    """Drive adapter.main for real; only the producers, git inventory, make and preflight facts are stubbed."""
    root = _production_root(tmp_path)
    for name, text in {"tests/test_x.py": "def test_f():\n    assert True\n", **(extra_files or {})}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    names = sorted(item.relative_to(root).as_posix() for item in root.rglob("*")
                   if item.is_file() and ".venv" not in item.parts)
    tools, copy = tmp_path.resolve() / "tools", tmp_path / "copy"
    launches, unexpected, made = [], [], []
    monkeypatch.setattr(adapter, "_inventory", lambda _root, _changed: ([], set(names)))
    monkeypatch.setattr(adapter, "_copy_plan",
                        lambda _root, _limits: ([], {"copy": names, "removed": [], "reasons": []}))
    monkeypatch.setattr(adapter, "_observe", lambda _folder: ("", None))
    monkeypatch.setattr(adapter.preflight, "collect", lambda *_args: {})
    monkeypatch.setattr(adapter.preflight, "check", lambda _facts: list(check_reasons))
    monkeypatch.setattr(adapter.preflight, "project_interpreter", lambda _folder: "python")
    monkeypatch.setattr(adapter.workcopy, "make", lambda _parent: made.append(copy) or copy)
    monkeypatch.setattr(adapter.workcopy, "run", _e2e_run(_e2e_shapes(tools, copy), fakes, launches, unexpected))
    before = hashlib.sha256((root / "x.py").read_bytes()).hexdigest()
    code = adapter.main(["--root", str(root), "--tools-root", str(tools), "--changed", "x.py",
                         "--allow-project-python", "--allow-collection", "--allow-baseline",
                         "--allow-crapper-coverage", *extra_argv])
    report = json.loads(capsys.readouterr().out)
    intact = hashlib.sha256((root / "x.py").read_bytes()).hexdigest() == before
    return SimpleNamespace(code=code, report=report, launches=launches, unexpected=unexpected,
                           made=made, intact=intact)


def _e2e_reasons(case, name):
    return "\n".join(case.report["gates"][name]["reasons"])


def _assert_e2e(case, code, statuses):
    assert case.code == code
    assert case.report["verdict"] == {0: verdict.PASS, 1: verdict.FAIL, 2: verdict.INCOMPLETE}[code]
    assert [case.report["gates"][name]["status"] for name in _E2E_GATES] == list(statuses)
    assert case.unexpected == []
    assert case.intact


_E2E_GRID = [
    pytest.param({}, {}, (), 2, (verdict.PASS, verdict.PASS, verdict.INCOMPLETE), ("g3",), _E2E_POLICY, id="E1"),
    pytest.param({"walk": _e2e_json({"files": [*_E2E_WALK, "y.py"]}),
                  "duplicates": _e2e_json(_e2e_dups(("tests/test_x.py", "x.py", "y.py"), [_E2E_PAIR]))},
                 {"y.py": "def g():\n    return 0\n"}, (), 1,
                 (verdict.PASS, verdict.FAIL, verdict.INCOMPLETE), ("g2",),
                 "x.py:1-2 and y.py:1-2 are duplicates at 0.8", id="E2"),
    pytest.param(_e2e_complex(10), {}, (), 1,
                 (verdict.FAIL, verdict.PASS, verdict.INCOMPLETE), ("g1",), "x.py: f: CRAP 10 or more", id="E3"),
    pytest.param({"duplicates": _e2e_json(_e2e_dups(warnings=["w"]))}, {}, (), 2,
                 (verdict.PASS, verdict.INCOMPLETE, verdict.INCOMPLETE), ("g2",), "dryer warning: w",
                 id="E4-warning"),
    pytest.param({"duplicates": _e2e_json({"pairs": "bad"})}, {}, (), 2,
                 (verdict.PASS, verdict.INCOMPLETE, verdict.INCOMPLETE), ("g2",),
                 "helper output is not a duplicates result", id="E4-malformed"),
    pytest.param(_e2e_complex(20), {"y.ts": "const a = 1;\n"}, ("--changed", "y.ts"), 1,
                 (verdict.FAIL, verdict.INCOMPLETE, verdict.INCOMPLETE), _E2E_GATES, _E2E_UNSUPPORTED, id="E8"),
    pytest.param({"duplicates": _e2e_tamper}, {}, (), 2,
                 (verdict.INCOMPLETE,) * 3, _E2E_GATES, _E2E_DRIFT, id="E9"),
]


@pytest.mark.parametrize("overrides, extra_files, extra_argv, code, statuses, where, reason", _E2E_GRID)
def test_main_end_to_end_verdict_and_exit(tmp_path, monkeypatch, capsys, overrides, extra_files,
                                          extra_argv, code, statuses, where, reason):
    case = _main_case(tmp_path, monkeypatch, capsys, _e2e_fakes(**overrides), extra_argv, (), extra_files)
    _assert_e2e(case, code, statuses)
    assert case.launches == _E2E_ORDER
    assert all(reason in _e2e_reasons(case, name) for name in where)
    if reason == _E2E_DRIFT:
        assert all(case.report["gates"][name]["reasons"][0] == reason for name in where)


def test_main_end_to_end_failed_preflight_launches_nothing(tmp_path, monkeypatch, capsys):
    """E5: a failed preflight stops before the copy is made or any producer runs."""
    reason = "crapper: HEAD is not the pin"
    case = _main_case(tmp_path, monkeypatch, capsys, _e2e_fakes(), check_reasons=[reason])
    _assert_e2e(case, 2, (verdict.INCOMPLETE,) * 3)
    assert reason in case.report["preflight"]["reasons"]
    assert case.launches == []
    assert case.made == []


@pytest.mark.parametrize("stubbed, code, status, expected", [
    pytest.param((verdict.PASS, 1, 0), 0, verdict.PASS,
                 {"killed": 0, "unverified_kills": 1, "survived": 0}, id="E6"),
    pytest.param((verdict.FAIL, 0, 1), 1, verdict.FAIL, {"killed": 0, "survived": 1}, id="E7"),
])
def test_main_end_to_end_sweep_qualifies_kills(tmp_path, monkeypatch, capsys, stubbed, code, status, expected):
    monkeypatch.setattr(adapter, "gate3", _e2e_gate3(*stubbed))
    # One baseline, one trial run and one mutant, as fresh.py counts them.
    monkeypatch.setattr(adapter.fresh, "runs", lambda _scratch: 3)
    case = _main_case(tmp_path, monkeypatch, capsys, _e2e_fakes(), ("--allow-mutation-sweep",))
    _assert_e2e(case, code, (verdict.PASS, verdict.PASS, status))
    assert case.launches == [*_E2E_ORDER, "scan", "sweep"]
    detail = case.report["gates"]["g3"]["details"]["files"]["x.py"]
    assert {key: detail[key] for key in expected} == expected
    assert (MUTATION_KILL_REASON in _e2e_reasons(case, "g3")) == ("unverified_kills" in expected)


def test_main_changed_from_git_unreadable_is_incomplete(tmp_path, monkeypatch, capsys):
    """T2: when git cannot list the changed files the run is INCOMPLETE, never an empty pass."""
    monkeypatch.setattr(adapter.preflight, "git_changes", lambda _folder: None)
    code = adapter.main(["--root", str(tmp_path), "--tools-root", str(tmp_path / "tools"), "--changed-from-git"])
    report = json.loads(capsys.readouterr().out)
    assert (code, report["verdict"]) == (2, verdict.INCOMPLETE)
    assert "git could not list the changed files" in json.dumps(report)


@pytest.mark.parametrize("git_folder, tail", [
    (True, ""),
    (False, ": the root has no .git folder (a linked worktree, a submodule or a subfolder is not supported)"),
])
def test_main_changed_from_git_says_when_the_root_has_no_git_folder(tmp_path, monkeypatch, capsys, git_folder, tail):
    if git_folder:
        (tmp_path / ".git").mkdir()
    monkeypatch.setattr(adapter.preflight, "git_changes", lambda _folder: None)
    adapter.main(["--root", str(tmp_path), "--tools-root", str(tmp_path / "tools"), "--changed-from-git"])
    report = json.loads(capsys.readouterr().out)
    assert report["preflight"]["reasons"] == ["git could not list the changed files" + tail]


def test_main_changed_from_git_out_of_time_says_so(tmp_path, monkeypatch, capsys):
    """The mod tries a time limit again after a pause; it knows one by this single preflight reason."""

    def late(_folder):
        raise adapter.preflight.TimeLimit("time limit: git did not finish in 60 s")

    monkeypatch.setattr(adapter.preflight, "git_changes", late)
    code = adapter.main(["--root", str(tmp_path), "--tools-root", str(tmp_path / "tools"), "--changed-from-git"])
    report = json.loads(capsys.readouterr().out)
    assert (code, report["verdict"]) == (2, verdict.INCOMPLETE)
    assert report["preflight"]["reasons"] == ["time limit: git did not finish in 60 s"]


def test_main_changed_from_git_adds_the_listed_files_to_the_given_ones(tmp_path, monkeypatch, capsys):
    seen = []

    def fake_run(_root, changed, _tools, limits, removals):
        seen.append((changed, removals))
        return verdict.report({"status": verdict.INCOMPLETE, "reasons": ["stub"]}, adapter._incomplete("stub"), [], [], limits)

    monkeypatch.setattr(adapter.preflight, "git_changes", lambda _folder: (["b.py", "c.py"], ["old.py"]))
    monkeypatch.setattr(adapter, "run", fake_run)
    base = ["--root", str(tmp_path), "--tools-root", str(tmp_path), "--changed", "a.py", "--removed", "gone.py",
            "--accept-removed", "test_gone.py"]
    adapter.main([*base, "--changed-from-git"])
    adapter.main(base)
    capsys.readouterr()
    assert seen == [(["a.py", "b.py", "c.py"], (["gone.py", "old.py"], ["test_gone.py"])),
                    (["a.py"], (["gone.py"], ["test_gone.py"]))]


def _removal_git(root, *args):
    # The machine's own hooks and signing must not decide a throwaway repository's commit.
    own = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "-C", str(root), *own, *args], check=True)


def _removal_pytest(command, folder, _env, _seconds):
    """What pytest answers in the project of _removal_repo: exit 5 with no tests, 2 without calc.py, 1 with test_bad.py."""
    tests = sorted(path.name for path in Path(folder).glob("test_*.py"))
    if "--collect-only" in command:
        return 0, _listed(tests), False
    if not tests:
        return 5, "no tests ran", False
    if not (Path(folder) / "calc.py").exists():
        return 2, "ModuleNotFoundError: No module named 'calc'", False
    return (1, "1 failed", False) if "test_bad.py" in tests else (0, "passed", False)


def _removal_repo(tmp_path, monkeypatch):
    """A committed project whose test_bad.py fails; the tool preflight, the interpreter and pytest are stubbed.

    Every mutant of adapter.py runs this file, so pytest is played by _removal_pytest; tests/ub_gates/test_removals.py
    runs the same cases that matter most with the real one.
    """
    root = tmp_path / "root"
    root.mkdir()
    files = {"calc.py": "def one():\n    return 2\n", "old.py": "X = 1\n",
             "test_ok.py": "def test_ok():\n    assert True\n",
             "test_bad.py": "import calc\n\n\ndef test_one():\n    assert calc.one() == 1\n"}
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    for args in (["init", "-q"], ["add", *files], ["commit", "-qm", "start"]):
        _removal_git(root, *args)
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: {"status": verdict.PASS, "reasons": []})
    monkeypatch.setattr(adapter, "_observe", lambda _folder: ("", None))
    monkeypatch.setattr(adapter.preflight, "project_interpreter", lambda _folder: "python")
    monkeypatch.setattr(adapter.workcopy, "run", _removal_pytest)
    return root


def _drop(root, *names, commit=False):
    for name in names:
        (root / name).unlink()
    if commit:
        _removal_git(root, "commit", "-aqm", "drop")


def _removal_run(root, capsys, *argv):
    code = adapter.main(["--root", str(root), "--tools-root", str(root), "--changed-from-git",
                         "--allow-project-python", "--allow-baseline", "--allow-collection", *argv])
    return code, json.loads(capsys.readouterr().out)


def test_removing_a_failing_test_is_never_a_pass_until_the_owner_accepts_it(tmp_path, monkeypatch, capsys):
    """The defect of releases 0.2.0 to 0.2.4 (card 18E5NBUL): the failing test is gone and nothing notices."""
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_bad.py")
    code, report = _removal_run(root, capsys)
    assert (code, report["verdict"]) == (2, verdict.INCOMPLETE)
    assert report["preflight"]["reasons"] == ["test_bad.py: test file removed, and the owner has not accepted that"]
    assert (report["removed_sources"], report["removed_unaccepted"]) == (["test_bad.py"], ["test_bad.py"])

    code, report = _removal_run(root, capsys, "--accept-removed", "test_bad.py")
    assert (code, report["verdict"]) == (0, verdict.NOT_APPLICABLE)
    assert (report["removed_sources"], report["removed_unaccepted"]) == (["test_bad.py"], [])
    assert report["gates"]["g3"]["reasons"] == ["the project tests pass without the removed files"]


def test_a_removed_test_is_refused_when_other_python_files_changed_too(tmp_path, monkeypatch, capsys):
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_bad.py")
    (root / "calc.py").write_text("def one():\n    return 3\n", encoding="utf-8")
    code, report = _removal_run(root, capsys)
    assert (code, report["changed"], report["removed_unaccepted"]) == (2, ["calc.py"], ["test_bad.py"])


def test_removed_code_that_breaks_the_tests_left_fails(tmp_path, monkeypatch, capsys):
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "calc.py")
    code, report = _removal_run(root, capsys)
    assert (code, report["verdict"], report["gates"]["g3"]["status"]) == (1, verdict.FAIL, verdict.FAIL)
    assert "No module named 'calc'" in report["gates"]["g3"]["reasons"][0]


def test_a_removed_source_beside_a_changed_file_of_another_language_is_incomplete(tmp_path, monkeypatch, capsys):
    """The rule for a changed .py file holds for a removed one: the runner has no gates for the other language."""
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_bad.py", commit=True)
    _drop(root, "old.py")
    (root / "app.ts").write_text("export const a = 1\n", encoding="utf-8")
    code, report = _removal_run(root, capsys, "--allow-collection")
    assert (code, report["verdict"]) == (2, verdict.INCOMPLETE)
    assert "unsupported changed source language: app.ts" in json.dumps(report)


def test_removing_the_last_tests_needs_the_owner_and_then_passes(tmp_path, monkeypatch, capsys):
    """pytest exits 5 when no test is left: with every removal accepted that is no failure."""
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_ok.py", "test_bad.py")
    (root / "notes.md").write_text("no tests\n", encoding="utf-8")
    code, report = _removal_run(root, capsys, "--accept-removed", "test_ok.py")
    assert (code, report["removed_unaccepted"]) == (2, ["test_bad.py"])
    code, report = _removal_run(root, capsys, "--accept-removed", "test_ok.py", "--accept-removed", "test_bad.py")
    assert (code, report["verdict"]) == (0, verdict.NOT_APPLICABLE)
    assert report["gates"]["g3"]["reasons"] == ["no tests are left; the owner accepted the test removal"]


def test_a_removed_source_with_no_tests_to_check_it_is_incomplete(tmp_path, monkeypatch, capsys):
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_ok.py", "test_bad.py", commit=True)
    _drop(root, "old.py")
    code, report = _removal_run(root, capsys)
    assert (code, report["gates"]["g3"]["reasons"]) == (2, ["the project has no tests to check the removal"])


def test_adding_a_first_test_clears_the_block_on_removed_code(tmp_path, monkeypatch, capsys):
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_ok.py", "test_bad.py", commit=True)
    _drop(root, "old.py")
    (root / "test_new.py").write_text("import calc\n\n\ndef test_one():\n    assert calc.one() == 2\n", encoding="utf-8")
    code, report = _removal_run(root, capsys, "--allow-collection", "--allow-crapper-coverage", "--allow-mutation-sweep")
    assert (code, report["verdict"]) == (0, verdict.NOT_APPLICABLE)


def test_a_committed_removal_is_judged_when_named_and_a_path_still_there_is_refused(tmp_path, monkeypatch, capsys):
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "test_bad.py", commit=True)
    assert "changed path list is empty" in json.dumps(_removal_run(root, capsys)[1])
    code, report = _removal_run(root, capsys, "--removed", "test_bad.py", "--removed", "notes.md")
    assert (code, report["removed_unaccepted"]) == (2, ["test_bad.py"])
    code, report = _removal_run(root, capsys, "--removed", "calc.py")
    assert (code, report["preflight"]["reasons"]) == (2, ["calc.py: given as removed but still in the project"])


def test_removals_need_the_baseline_grant(tmp_path, monkeypatch, capsys):
    root = _removal_repo(tmp_path, monkeypatch)
    _drop(root, "old.py")
    code = adapter.main(["--root", str(root), "--tools-root", str(root), "--changed-from-git", "--allow-project-python"])
    assert code == 2
    assert "baseline grant is not exactly true" in capsys.readouterr().out


@pytest.mark.parametrize("flags, reason", [
    (("--allow-collection",), "the pytest settings of the project run no test: ['--co']"),
    ((), "policy: collection grant is not exactly true"),
])
def test_a_green_baseline_after_a_removal_needs_a_collection_that_runs_tests(tmp_path, monkeypatch, capsys, flags, reason):
    """With --collect-only in addopts pytest exits 0 and runs nothing, so a failing test would pass."""

    def idle(command, folder, env, seconds):
        if "--collect-only" in command:
            return 0, _listed([], idle=["--co"]), False
        return _removal_pytest(command, folder, env, seconds)

    root = _removal_repo(tmp_path, monkeypatch)
    monkeypatch.setattr(adapter.workcopy, "run", idle)
    _drop(root, "test_bad.py", commit=True)
    _drop(root, "old.py")
    adapter.main(["--root", str(root), "--tools-root", str(root), "--changed-from-git",
                  "--allow-project-python", "--allow-baseline", *flags])
    report = json.loads(capsys.readouterr().out)
    assert (report["verdict"], report["gates"]["g3"]["reasons"]) == (verdict.INCOMPLETE, [reason])


@pytest.mark.parametrize("normalized, gone, expected", [
    ([], ["a.py"], True), (["README.md"], ["a.py"], True), ([], [], False),
    (["b.py"], ["a.py"], False), (["conftest.py"], ["a.py"], False), (["web/app.ts"], ["a.py"], False),
])
def test_only_removals_means_no_changed_source_or_test(normalized, gone, expected):
    assert adapter._only_removals(normalized, gone) is expected


def test_g3_input_gate_names_every_refused_test_like_path_and_passes_clean_ones():
    refused = adapter._g3_input_gate(["pkg/ok.py", "tests/x.py", "pkg/test_y.py"])
    assert refused["status"] == verdict.INCOMPLETE
    assert "rename: tests/x.py, pkg/test_y.py" in "\n".join(refused["reasons"])
    assert adapter._g3_input_gate([])["status"] == verdict.NOT_APPLICABLE
    assert adapter._g3_input_gate(["pkg/ok.py"]) is None


@pytest.mark.parametrize("scan, issue, expected", [
    ((0, "", False), None, None),
    ((0, "", False), "drift", "drift"),
    ((2, "boom", False), None, "mutator scan failed (exit 2, timeout=False): boom"),
    ((0, "", True), None, "mutator scan failed (exit 0, timeout=True): "),
])
def test_scan_problem_names_the_issue_or_the_failed_scan(scan, issue, expected):
    assert adapter._scan_problem(scan, issue) == expected


def test_require_clean_storage_refuses_a_used_or_linked_store_and_a_missing_source(tmp_path):
    (tmp_path / "x.py").write_text("x = 1\n")
    adapter._require_clean_storage(tmp_path, ["x.py"])
    with pytest.raises(ValueError, match="candidate input missing before sweep"):
        adapter._require_clean_storage(tmp_path, ["gone.py"])
    store = tmp_path / ".metrics/mutate"
    store.mkdir(parents=True)
    (store / "old.edn").write_text("{}\n")
    with pytest.raises(ValueError, match="not clean before sweep"):
        adapter._require_clean_storage(tmp_path, ["x.py"])
    (store / "old.edn").unlink()
    store.rmdir()
    store.symlink_to(tmp_path)
    with pytest.raises(ValueError, match="symlink"):
        adapter._require_clean_storage(tmp_path, ["x.py"])


def test_g3_policy_and_missing_gates_each_stop_the_run_and_clear_when_met(tmp_path):
    (tmp_path / "x.py").write_text("x = 1\n")
    reuse = ("digest", {})
    grants = {"mutation_sweep": True}
    assert adapter._g3_policy_gate(grants, verdict.PASS, reuse) is None
    for args, reason in [(({}, verdict.PASS, reuse), "grant"), ((grants, verdict.FAIL, reuse), "baseline"),
                         ((grants, verdict.PASS, None), "coverage")]:
        gate = adapter._g3_policy_gate(*args)
        assert gate["status"] == verdict.INCOMPLETE and reason in "\n".join(gate["reasons"])
    assert adapter._g3_missing_gate(tmp_path, ["x.py"]) is None
    assert adapter._g3_missing_gate(tmp_path, ["gone.py"])["status"] == verdict.INCOMPLETE


def test_g1_blocked_names_each_missing_precondition(tmp_path):
    (tmp_path / "x.py").write_text("x = 1\n")
    assert adapter._g1_blocked(tmp_path, ["x.py"], True) is None
    assert adapter._g1_blocked(tmp_path, [], True)["status"] == verdict.NOT_APPLICABLE
    policy = adapter._g1_blocked(tmp_path, ["x.py"], "yes")
    assert policy["status"] == verdict.INCOMPLETE and "grant" in "\n".join(policy["reasons"])
    missing = adapter._g1_blocked(tmp_path, ["gone.py"], True)
    assert missing["status"] == verdict.INCOMPLETE and "missing" in "\n".join(missing["reasons"])


@pytest.mark.parametrize("entry_fresh, coverage_fresh, report, zero_data, expected", [
    (True, True, b"lcov", False, True),
    (False, True, b"lcov", False, False),
    (True, False, b"lcov", True, False),
    (True, False, None, True, True),
    (True, False, None, False, False),
])
def test_crap_fresh_needs_fresh_entries_and_fresh_coverage_or_a_run_with_no_data(
        monkeypatch, entry_fresh, coverage_fresh, report, zero_data, expected):
    monkeypatch.setattr(adapter, "_fresh", lambda *_args: entry_fresh)
    monkeypatch.setattr(adapter.gate1, "_zero_data", lambda _output: zero_data)
    assert adapter._crap_fresh("folder", 0.0, coverage_fresh, report, "out") is expected


@pytest.mark.parametrize("code, timed_out, issue, expected", [
    (0, False, None, None),
    (2, False, None, None),
    (1, False, None, "crapper failed (exit 1, timeout=False): out"),
    (0, True, None, "crapper failed (exit 0, timeout=True): out"),
    (0, False, "drift", "drift"),
])
def test_crapper_launch_accepts_exit_zero_or_two_and_names_any_other_problem(
        tmp_path, monkeypatch, code, timed_out, issue, expected):
    def sealed_run(_seal, _command, folder, env, *_args, **_kwargs):
        assert folder == tmp_path / "copy" and env == {"copy": folder}
        return (code, "out", timed_out), issue, None

    monkeypatch.setattr(adapter, "_sealed_run", sealed_run)
    monkeypatch.setattr(adapter, "_tool_command", lambda *_args: ["crapper"])
    monkeypatch.setattr(adapter, "_environment", lambda _tools, folder: {"copy": folder})
    started, result, problem = adapter._crapper_launch(tmp_path / "copy", ["x.py"], tmp_path / "tools", {"seconds": 1}, None)
    assert problem == expected
    assert started > 0 and result == (code, "out", timed_out)


@pytest.mark.parametrize("name", ["", "-x.py", "ABSOLUTE", "../up.py", "pkg/../x.py"])
def test_present_refuses_an_unsafe_name(tmp_path, name):
    # The names that stay inside the folder point at real files, so only the name check can refuse them.
    (tmp_path / "x.py").write_text("x = 1\n")
    (tmp_path / "-x.py").write_text("x = 1\n")
    (tmp_path / "pkg").mkdir()
    name = name.replace("ABSOLUTE", str(tmp_path.resolve() / "x.py"))
    assert adapter._present(tmp_path, ["x.py"]) is True
    assert adapter._present(tmp_path, ["x.py", name]) is False


def test_present_is_false_when_the_file_system_cannot_answer(tmp_path, monkeypatch):
    (tmp_path / "x.py").write_text("x = 1\n")

    def broken(_self):
        raise OSError("unreadable")

    monkeypatch.setattr(Path, "is_file", broken)
    assert adapter._present(tmp_path, ["x.py"]) is False


def test_changed_inputs_sees_a_change_a_deletion_and_no_change(tmp_path):
    (tmp_path / "x.py").write_text("x = 1\n")
    before = adapter._digest(tmp_path, ["x.py"])
    assert adapter._changed_inputs(tmp_path, ["x.py"], before) is False
    (tmp_path / "x.py").write_text("x = 2\n")
    assert adapter._changed_inputs(tmp_path, ["x.py"], before) is True
    (tmp_path / "x.py").unlink()
    assert adapter._changed_inputs(tmp_path, ["x.py"], before) is True


def test_run_reports_a_launch_that_cannot_be_verified(tmp_path, monkeypatch):
    (tmp_path / "x.py").write_text("x = 1\n")

    def broken(*_args):
        raise OSError("no such program")

    monkeypatch.setattr(adapter.workcopy, "run", broken)
    result, issue, modified = adapter._run(["tool"], tmp_path, {}, 1, ["x.py"])
    assert result is None and modified is False
    assert issue == "subprocess could not be verified: no such program"


def test_fresh_is_false_for_a_missing_file_and_true_only_after_the_start(tmp_path):
    target = tmp_path / "e.edn"
    assert adapter._fresh(tmp_path, "e.edn", 0.0) is False
    target.write_text("{}\n")
    stamp = target.stat().st_mtime
    assert adapter._fresh(tmp_path, "e.edn", stamp - 1) is True
    assert adapter._fresh(tmp_path, "e.edn", stamp + 1) is False
    assert adapter._fresh(tmp_path, "e.edn", stamp) is False


def test_coverage_facts_of_a_missing_report_are_four_empty_facts(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, "_sealed_bytes", lambda *_args: None)
    assert adapter._coverage_facts(tmp_path, ["x.py"], None, 0.0) == (None, None, None, False)


@pytest.mark.parametrize("name, good, bad", [
    ("max_bytes", [1, 4 * 1024**3], [0, 4 * 1024**3 + 1, True, "1", 1.0]),
    ("seconds", [1, 600], [0, 601, True, "1"]),
    ("max_workers", [1], [0, 2, True, "1"]),
])
def test_limits_accept_only_whole_numbers_inside_their_bounds(name, good, bad):
    for value in good:
        assert adapter._limits({name: value})[name] == value
    for value in bad:
        with pytest.raises(ValueError):
            adapter._limits({name: value})


def test_limits_fold_the_short_grant_keys_and_refuse_a_conflict_or_an_unknown_key():
    assert adapter._limits({"allow_baseline": True})["baseline"] is True
    assert "allow_baseline" not in adapter._limits({"allow_baseline": True})
    assert adapter._limits({"baseline": True, "allow_baseline": True})["baseline"] is True
    with pytest.raises(ValueError, match="conflicting grants for baseline"):
        adapter._limits({"baseline": True, "allow_baseline": False})
    with pytest.raises(ValueError, match="unsupported"):
        adapter._limits({"surprise": 1})
    assert adapter._limits(None)["max_workers"] == 1


@pytest.mark.parametrize("status, statuses, overridden", [
    (verdict.FAIL, (verdict.FAIL,), True),
    (verdict.INCOMPLETE, (verdict.FAIL,), False),
    (verdict.INCOMPLETE, (verdict.FAIL, verdict.INCOMPLETE), True),
    (verdict.PASS, (verdict.FAIL, verdict.INCOMPLETE), False),
])
def test_override_g3_takes_the_baseline_only_for_the_listed_statuses(status, statuses, overridden):
    gates = {"g3": adapter._gate(verdict.PASS, "kept")}
    adapter._override_g3(gates, status, "baseline said so", statuses)
    reasons = "\n".join(gates["g3"]["reasons"])
    assert ("baseline said so" in reasons) is overridden
    assert ("kept" in reasons) is (not overridden)


def test_late_failure_reports_a_missing_candidate_and_a_missing_interpreter(tmp_path, monkeypatch):
    (tmp_path / "x.py").write_text("x = 1\n")
    pre = {"status": verdict.PASS, "reasons": []}
    plan = {"removed": []}
    limits = {"max_bytes": 1, "seconds": 1, "max_workers": 1}
    monkeypatch.setattr(adapter.preflight, "project_interpreter", lambda _folder: None)
    gone, none_yet = adapter._late_failure(tmp_path, ["gone.py"], pre, plan, limits)
    assert none_yet is None and "candidate input missing from work copy" in json.dumps(gone)
    nointerp, none_yet = adapter._late_failure(tmp_path, ["x.py"], pre, plan, limits)
    assert none_yet is None and adapter.preflight.INTERPRETER_REASON in json.dumps(nointerp)
    monkeypatch.setattr(adapter.preflight, "project_interpreter", lambda _folder: "python")
    assert adapter._late_failure(tmp_path, ["x.py"], pre, plan, limits) == (None, "python")


def test_plan_stage_stops_on_an_empty_list_a_missing_path_and_a_refused_plan(tmp_path, monkeypatch):
    limits, grants, holder = adapter._limits(None), {}, {}
    report, pre, plan = adapter._plan_stage(tmp_path, [], tmp_path, limits, grants, holder)
    assert plan is None and report["verdict"] == verdict.INCOMPLETE
    assert "changed path list is empty" in json.dumps(report)
    monkeypatch.setattr(adapter, "_inventory", lambda _root, _changed: (["x.py: requested path missing"], []))
    report, pre, plan = adapter._plan_stage(tmp_path, ["x.py"], tmp_path, limits, grants, holder)
    assert plan is None and "x.py: requested path missing" in json.dumps(report)
    monkeypatch.setattr(adapter, "_inventory", lambda _root, _changed: ([], {"x.py"}))
    monkeypatch.setattr(adapter, "_preflight", lambda *_args: {"status": verdict.PASS, "reasons": []})
    plan_in = {"removed": ["old/lcov.info"], "reasons": ["copy is too big"], "copy": []}
    monkeypatch.setattr(adapter, "_copy_plan", lambda _root, _limits: ([], plan_in))
    report, pre, plan = adapter._plan_stage(tmp_path, ["x.py"], tmp_path, limits, grants, holder)
    assert plan is plan_in and holder["removed"] == ["old/lcov.info"]
    assert "copy is too big" in json.dumps(report) and report["removed"] == ["old/lcov.info"]
    monkeypatch.setattr(adapter, "_copy_plan", lambda _root, _limits: ([], {**plan_in, "reasons": []}))
    assert adapter._plan_stage(tmp_path, ["x.py"], tmp_path, limits, grants, holder)[0] is None


@pytest.mark.parametrize("raw, message", [
    (5, "invalid changed path: 5"),
    ("", "invalid changed path: ''"),
    ("-x.py", "invalid changed path: '-x.py'"),
    ("a/../b.py", "unsafe changed path: a/../b.py"),
    ("sub", "changed path is not a regular file: sub"),
])
def test_normalize_names_the_first_reason_a_path_is_refused(tmp_path, raw, message):
    (tmp_path / "sub").mkdir()
    with pytest.raises(ValueError) as caught:
        adapter._normalize(tmp_path, [raw])
    assert str(caught.value) == message


def test_normalize_refuses_an_absolute_path_outside_the_root_and_keeps_inside_ones(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.py").write_text("a = 1\n")
    outside = tmp_path / "other.py"
    outside.write_text("b = 2\n")
    with pytest.raises(ValueError, match="lies outside the root"):
        adapter._normalize(root, [str(outside)])
    assert adapter._normalize(root, [str(root / "a.py"), "a.py", "new.py"]) == ["a.py", "new.py"]


def test_node_file_gives_a_relative_path_and_refuses_a_file_outside_or_a_directory(tmp_path):
    base = tmp_path / "copy"
    (base / "tests").mkdir(parents=True)
    (base / "tests/test_x.py").write_text("def test_f():\n    pass\n")
    other = tmp_path / "other.py"
    other.write_text("x = 1\n")
    assert adapter._node_file(base, "tests/test_x.py::test_f") == "tests/test_x.py"
    assert adapter._node_file(base, str(base / "tests/test_x.py") + "::test_f") == "tests/test_x.py"
    with pytest.raises(ValueError, match="outside the work copy"):
        adapter._node_file(base, str(other) + "::test_f")
    with pytest.raises(ValueError, match="outside the work copy"):
        adapter._node_file(base, "tests::test_f")
    with pytest.raises(FileNotFoundError):
        adapter._node_file(base, "tests/test_gone.py::test_f")


def _sweep_stubs(monkeypatch, changed_answers, run_result=((0, "", False), None, None)):
    answers = iter(changed_answers)
    monkeypatch.setattr(adapter, "_require_clean_storage", lambda *_args: None)
    monkeypatch.setattr(adapter, "_coverage_changed", lambda *_args: next(answers))
    monkeypatch.setattr(adapter, "_tool_command", lambda *_args: ["mutator"])
    monkeypatch.setattr(adapter, "_environment", lambda _tools, folder: {"copy": folder})

    def sealed_run(_seal, _command, folder, env, *_args, **_kwargs):
        assert folder.name == "copy" and env == {"copy": folder}
        return run_result

    monkeypatch.setattr(adapter, "_sealed_run", sealed_run)


def _sweep(tmp_path):
    return adapter._g3_sweep(tmp_path / "copy", ["x.py"], tmp_path / "tools", {"max_workers": 1, "seconds": 1}, None,
                             ("digest", (), (0, "", False)))


def test_g3_sweep_refuses_coverage_that_changed_after_the_scan(tmp_path, monkeypatch):
    _sweep_stubs(monkeypatch, [True])
    with pytest.raises(ValueError, match="verified coverage input changed after mutation scan"):
        _sweep(tmp_path)


def test_g3_sweep_is_incomplete_when_the_sealed_run_reports_an_issue(tmp_path, monkeypatch):
    _sweep_stubs(monkeypatch, [False], run_result=(None, "seal drift during the sweep", None))
    gate = _sweep(tmp_path)
    assert gate["status"] == verdict.INCOMPLETE
    assert "seal drift during the sweep" in "\n".join(gate["reasons"])


def test_g3_sweep_is_incomplete_when_coverage_changed_during_the_sweep(tmp_path, monkeypatch):
    _sweep_stubs(monkeypatch, [False, True])
    gate = _sweep(tmp_path)
    assert gate["status"] == verdict.INCOMPLETE
    assert "verified coverage input changed during mutation sweep" in "\n".join(gate["reasons"])


def test_normalize_needs_an_existing_root(tmp_path):
    with pytest.raises(FileNotFoundError):
        adapter._normalize(tmp_path / "missing", ["a.py"])


def test_inventory_matches_changed_paths_by_their_relative_name(tmp_path, monkeypatch):
    monkeypatch.setattr(workcopy, "entries", lambda _root: [("a.py", "file", 6)])
    assert adapter._inventory(tmp_path, ["a.py"]) == ([], {"a.py"})


@pytest.mark.parametrize("namespace", ["", 5, None])
def test_mutation_files_refuses_a_record_without_a_text_namespace(namespace):
    with pytest.raises(ValueError, match="has no namespace"):
        adapter._mutation_files({"x.py": [{"namespace": namespace}]}, ["x.py"])


@pytest.mark.parametrize("canonical, sealed", [(None, b"x"), (b"x", None)])
def test_sealed_digest_calls_a_report_missing_on_either_side_absent(monkeypatch, canonical, sealed):
    monkeypatch.setattr(adapter, "_coverage_bytes", lambda _folder: canonical)
    monkeypatch.setattr(adapter, "_sealed_bytes", lambda *_args: sealed)
    with pytest.raises(ValueError, match="sealed coverage report is absent"):
        adapter._sealed_digest(None, "folder", "target/coverage/python/lcov.info")


def test_preflight_lets_the_granted_run_touch_the_project(monkeypatch):
    allowed = []
    monkeypatch.setattr(adapter.preflight, "collect", lambda *args: allowed.append(args[3]) or {})
    monkeypatch.setattr(adapter.preflight, "check", lambda _facts: [])
    assert adapter._preflight("root", ["a.py"], "tools", {"project_python": True}) == {
        "status": verdict.PASS, "reasons": []}
    assert allowed == [True]


@pytest.mark.parametrize("code, timed_out", [(1, False), (0, True)])
def test_collect_and_helpers_refuse_a_failed_or_timed_out_launch(tmp_path, monkeypatch, code, timed_out):
    monkeypatch.setattr(adapter, "_sealed_run", lambda *_args, **_kwargs: ((code, "out", timed_out), None, False))
    assert adapter._collect(tmp_path, [], "python", {}, {"seconds": 1}, None) == (
        None, f"pytest collection failed (exit {code}, timeout={timed_out}): out")
    with pytest.raises(ValueError, match="walk helper failed"):
        adapter._tool_result(tmp_path, "walk", [], tmp_path, {"seconds": 1}, None)


@pytest.mark.parametrize("item, unsafe", [
    (5, True), ("-x.py", True), ("/abs.py", True), ("a/../b.py", True), ("a/b.py", False),
])
def test_unsafe_walk_item_refuses_each_unsafe_kind_alone(item, unsafe):
    assert adapter._unsafe_walk_item(item) is unsafe


@pytest.mark.parametrize("command, files, parsed", [
    ("functions", ["a.py"], {"a.py": []}),
    ("walk", [], {"files": ["a.py"]}),
    ("duplicates", ["a.py"], {"pairs": []}),
])
def test_check_parsed_accepts_each_helper_output_of_the_right_shape(command, files, parsed):
    assert adapter._check_parsed(command, files, parsed) is None


@pytest.mark.parametrize("command, files, parsed, error", [
    ("functions", ["a.py"], {"b.py": []}, ValueError),
    ("walk", [], {"files": "a.py"}, TypeError),
    ("walk", [], {"files": [], "extra": 1}, TypeError),
    ("walk", [], {"files": ["../a.py"]}, ValueError),
])
def test_check_parsed_refuses_each_helper_output_of_the_wrong_shape(command, files, parsed, error):
    with pytest.raises(error):
        adapter._check_parsed(command, files, parsed)


@pytest.mark.parametrize("fresh, key, expected", [
    (False, "x.py", False),
    (True, "ABSOLUTE", True),
    (True, "y.py", False),
])
def test_coverage_facts_need_a_fresh_report_naming_every_source(tmp_path, monkeypatch, fresh, key, expected):
    (tmp_path / "x.py").write_text("x = 1\n")
    name = key.replace("ABSOLUTE", str((tmp_path / "x.py").resolve()))
    monkeypatch.setattr(adapter, "_sealed_bytes", lambda *_args: b"lcov")
    monkeypatch.setattr(adapter.lcov, "parse", lambda _text: {name: {}})
    monkeypatch.setattr(adapter, "_fresh", lambda *_args: fresh)
    assert adapter._coverage_facts(tmp_path, ["x.py"], None, 0.0)[3] is expected


def test_snapshots_read_declared_edn_and_refuse_a_linked_one(tmp_path):
    seal = _passthrough_seal(tmp_path)
    assert adapter._snapshots(tmp_path, seal) == ({}, True)
    store = tmp_path / ".metrics/mutate/pkg"
    store.mkdir(parents=True)
    (store / "m.edn").write_text("{}\n")
    assert adapter._snapshots(tmp_path, seal) == ({".metrics/mutate/pkg/m.edn": "{}\n"}, True)
    (store / "link.edn").symlink_to(store / "m.edn")
    with pytest.raises(OSError, match="unsafe mutation evidence path"):
        adapter._snapshots(tmp_path, seal)


@pytest.mark.parametrize("sources, statuses", [
    ([], [verdict.NOT_APPLICABLE] * 3),
    (["a.py"], [verdict.INCOMPLETE, verdict.PASS, verdict.PASS]),
])
def test_run_gates_runs_the_gates_only_when_a_change_has_sources(monkeypatch, sources, statuses):
    buckets = {"none": ["README.md"], "sources": sources, "others": []}
    monkeypatch.setattr(adapter, "_classify", lambda *_args: (buckets, sources))
    monkeypatch.setattr(adapter, "_g2", lambda *_args: adapter._gate(verdict.PASS, "ran"))
    monkeypatch.setattr(adapter, "_g3", lambda *_args: adapter._gate(verdict.PASS, "ran"))
    gates = adapter._run_gates("folder", ["README.md", *sources], set(), "tools", {}, {}, verdict.PASS, None)
    assert [gates[name]["status"] for name in ("g1", "g2", "g3")] == statuses


def test_arguments_require_the_project_root():
    with pytest.raises(SystemExit):
        adapter._arguments([])

ZERO_DATA = "coverage lcov exited 1: No data was collected.\n"


def _zero_data_run(tmp_path, monkeypatch, sources, *, report=None, fresh_entries=True, scan_output="", listed=None):
    """Fake crapper, helper and mutator launches for a test run that collected no coverage.

    listed names the sources that hold a function; crapper writes one entry for each.
    """
    listed = sources if listed is None else listed
    for name in sources:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("def f():\n    return 0\n" if name in listed else "X = 1\n")
    metrics = tmp_path / ".metrics/crap.edn"
    metrics.parent.mkdir()
    rows = "".join(f"  {{:name \"f\", :namespace \"{Path(name).stem}\", :complexity 1, :coverage 0.0, :crap 2.0}}\n"
                   for name in listed)
    metrics.write_text("{:entries [\n" + rows + "]}\n", encoding="utf-8")
    coverage = tmp_path / "target/coverage/python/lcov.info"
    if report is not None:
        coverage.parent.mkdir(parents=True)
        coverage.write_bytes(report)
    functions = {name: [{"name": "f", "namespace": Path(name).stem, "start_line": 1, "end_line": 2, "complexity": 1}]
                 if name in listed else [] for name in sources}
    launches = []

    def run(_seal, command, *_args, **_kwargs):
        launches.append(command)
        if "crapper" in command:
            stamp = time.time() + 1
            for item in (metrics, coverage) if fresh_entries else ():
                if item.exists():
                    os.utime(item, (stamp, stamp))
            return (2, ZERO_DATA, False), None, False
        if "functions" in command:
            return (0, json.dumps(functions), False), None, False
        if "--scan" in command:
            return (0, scan_output, False), None, False
        raise AssertionError(command)

    monkeypatch.setattr(adapter, "_sealed_run", run)
    return launches


def test_no_coverage_data_lets_the_scan_alone_fail_gate_3(tmp_path, monkeypatch):
    sources = ["x.py"]
    launches = _zero_data_run(tmp_path, monkeypatch, sources,
                              scan_output="Scan: 1 mutation sites in x.py\n  x.py:2 replace op  [f]\n")
    limits = {"seconds": 1, "max_workers": 1}
    seal = _passthrough_seal(tmp_path)
    gate, reuse = adapter._g1(tmp_path, sources, tmp_path, limits, True, seal)
    assert gate["status"] != verdict.INCOMPLETE, gate["reasons"]
    assert reuse == adapter.NO_COVERAGE_DATA
    result = adapter._g3(tmp_path, sources, tmp_path, limits, {"mutation_sweep": True}, verdict.PASS, reuse, seal)
    assert result["status"] == verdict.FAIL, result["reasons"]
    assert result["details"]["files"]["x.py"]["uncovered"] == 1
    assert any("--scan" in command for command in launches)
    assert not any("--mutate-all" in command for command in launches)


@pytest.mark.parametrize("sources, options, judged", [
    (["x.py"], {"report": b"SF:other.py\nDA:1,1\nend_of_record\n"}, False),
    (["x.py"], {"fresh_entries": False}, False),
    # Judged by gate 1, so only the test-named exclusion keeps NO_COVERAGE_DATA out.
    (["pkg/tests/helper.py", "calc.py"], {"listed": ["calc.py"]}, True),
])
def test_no_coverage_data_needs_no_report_a_judged_run_and_no_test_named_source(tmp_path, monkeypatch, sources, options, judged):
    _zero_data_run(tmp_path, monkeypatch, sources, **options)
    gate, reuse = adapter._g1(tmp_path, sources, tmp_path, {"seconds": 1, "max_workers": 1}, True,
                              _passthrough_seal(tmp_path))
    assert (gate["status"] != verdict.INCOMPLETE) is judged, gate["reasons"]
    if not judged:
        assert "coverage data file is missing or not newer than the run" in gate["reasons"]
    assert reuse != adapter.NO_COVERAGE_DATA


@pytest.mark.parametrize("sources, report, fresh, output, status, expected", [
    (["x.py"], None, True, ZERO_DATA, verdict.PASS, True),
    (["x.py"], b"lcov", True, ZERO_DATA, verdict.PASS, False),
    (["x.py"], None, False, ZERO_DATA, verdict.PASS, False),
    (["x.py"], None, True, "", verdict.PASS, False),
    (["x.py"], None, True, ZERO_DATA, verdict.INCOMPLETE, False),
    (["pkg/tests/helper.py", "calc.py"], None, True, ZERO_DATA, verdict.PASS, False),
])
def test_no_coverage_needs_every_condition(sources, report, fresh, output, status, expected):
    assert adapter._no_coverage(sources, report, fresh, output, {"status": status}) is expected


@pytest.mark.parametrize("name, skipped", [
    ("conftest.py", True), ("a/calc_test.py", True), ("test_calc.py", True), ("test/calc.py", True),
    ("pkg/tests/calc.py", True), ("spec/calc.py", True), ("specs/calc.py", True), ("__tests__/calc.py", True),
    ("calc.py", False), ("pkg/testing/calc.py", False), ("contest.py", False),
])
def test_crapper_skips_follows_the_crapper_test_rule(name, skipped):
    assert adapter._crapper_skips(name) is skipped


@pytest.mark.parametrize("grants, baseline", [({}, verdict.PASS), ({"mutation_sweep": True}, verdict.FAIL)])
def test_no_coverage_data_still_needs_the_grant_and_a_green_baseline(tmp_path, monkeypatch, grants, baseline):
    (tmp_path / "x.py").write_text("x = 1\n")
    launches = []
    monkeypatch.setattr(adapter, "_sealed_run", lambda _seal, command, *_args, **_kwargs: launches.append(command))
    result = adapter._g3(tmp_path, ["x.py"], tmp_path, {"seconds": 1, "max_workers": 1}, grants, baseline,
                         adapter.NO_COVERAGE_DATA, _passthrough_seal(tmp_path))
    assert result["status"] == verdict.INCOMPLETE
    assert launches == []
