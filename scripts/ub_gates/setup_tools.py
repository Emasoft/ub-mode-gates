"""Build the pinned tool folder the adapter's preflight checks.

Why: the adapter refuses any tool folder that is not the proven pins (preflight.PINS), so a plugin
install needs one reproducible way to make that folder on a user's machine. It needs git and uv and
compiles nothing: the dependencies are hash-pinned wheels and the grammar is a prebuilt bundle whose
hashes are recorded in tools/lock/grammar.lock.json. The grammar lock was made on macOS with Apple
silicon, so that is the only supported platform; any other one is refused before anything is fetched.
A folder it did not make is reported, never deleted or replaced. Inside the tool env it repairs what it installs
and deletes the two files of STRAY.
"""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import preflight

REPOS = {name: f"https://github.com/unclebob/{name}.git" for name in preflight.PINS}
# Every command starts here and not in the project: uv takes its settings from the uv.toml or pyproject.toml it finds
# from the current folder upwards, so a project could choose where the packages and the Python come from.
PLUGIN = Path(__file__).resolve().parents[2]
LOCK_DIR = PLUGIN / "tools" / "lock"
PYTHON_VERSION = "3.13"
TIMEOUT = 900
SUPPORTED = ("darwin", "arm64")
PTH_NAME = "ub-tools.pth"
GRAMMAR_CODE = "import tree_sitter_language_pack as t; t.download(['python']); t.get_parser('python')"
SITE_CODE = "import site; print(site.getsitepackages()[0])"


class SetupError(Exception):
    """A step that cannot be done or did not give the expected result."""


def platform_reason(system=None, machine=None):
    """Why this platform is refused, or None when it is the supported one."""
    found = (system or sys.platform, machine or platform.machine())
    if found == SUPPORTED:
        return None
    return f"unsupported platform {found[0]}/{found[1]}: the grammar lock was made on {SUPPORTED[0]}/{SUPPORTED[1]}"


def _env():
    """PATH and the git settings only: no credential of the calling shell reaches git, uv or the tools."""
    return {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(Path.home()), **preflight.GIT_ENV,
            "GIT_TERMINAL_PROMPT": "0"}


def _run(command, env=None):
    """Run one command with a time limit; its output on success, SetupError on any failure."""
    try:
        # Why: every caller passes a list built from fixed names and paths this module resolved; no shell.
        # ubs:ignore[python.taint.command]
        done = subprocess.run(command, capture_output=True, errors="replace", timeout=TIMEOUT,
                              env=env or _env(), cwd=PLUGIN, check=False)
    except (subprocess.TimeoutExpired, OSError) as error:
        raise SetupError(f"{command[0]}: {error}") from error
    if done.returncode:
        raise SetupError(f"{' '.join(command)}: exit {done.returncode}: {done.stderr.strip()}")
    return done.stdout


def _require_free(folder, pin):
    """A tool folder that is not the clean clone at the pin must be empty, absent or hold only a git directory.

    The git directory alone is what an interrupted fetch leaves behind; anything else is never replaced.
    """
    if folder.exists() and {entry.name for entry in folder.iterdir()} - {".git"}:
        raise SetupError(f"{folder} exists and is not a clean clone at {pin}; move it away and run again")
    folder.mkdir(parents=True, exist_ok=True)


def fetch_tool(root, name):
    """Clone one tool at its pin; a clean clone already at the pin is left alone."""
    folder, pin = root / name, preflight.PINS[name]
    if preflight.clone_head(folder) == pin and not preflight.clone_dirty(folder):
        return
    _require_free(folder, pin)
    steps = (["init", "-q"], ["config", "remote.origin.url", REPOS[name]],
             ["fetch", "-q", "--depth", "1", "origin", pin], ["checkout", "-q", "--detach", "FETCH_HEAD"])
    for step in steps:
        _run(["git", "-C", str(folder), *step])
    if preflight.clone_head(folder) != pin:
        raise SetupError(f"{name}: the clone is not at the pinned commit {pin}")


# An older uv (seen with 0.7.12, not with 0.13.9) writes these into each new env, and no package RECORD lists them,
# so the preflight would refuse the env for good.
STRAY = ("_virtualenv.py", "_virtualenv.pth")


def _site_without_stray(root):
    """The site-packages folder of the tool env with the files of STRAY taken out; None when it is not one folder.

    Only those files are deleted: uv itself puts them in, and moving the env away brings them back. Any other
    unlisted file is left for preflight.tool_env_reasons to report.
    """
    site, _ = preflight._site_listing(root)
    if site is not None:
        for name in STRAY:
            (site / name).unlink(missing_ok=True)
    return site


def make_env(root, lock=LOCK_DIR):
    """The tool interpreter holding exactly the hash-pinned requirements; an env already locked and intact is kept.

    Why: an interpreter that is already there may hold other package versions, and preflight refuses
    that env; sync installs the pins and removes every other distribution, so a drifted env is repaired.
    uv pip sync takes the lock as a positional file: it refuses -r (uv 0.13.9). --link-mode copy gives the
    env its own copy of every file, so an edit in the env never reaches uv's cache and the reverse. A listed
    file that is missing or differs from its RECORD needs --reinstall --no-cache: a plain --reinstall was
    tested and put the altered file back from uv's cache.
    """
    python = root / preflight.TOOL_PYTHON
    if not python.is_file():
        _run(["uv", "venv", "--python", PYTHON_VERSION, str(root / "envs" / "ub")])
    requirements = lock / "requirements.lock"
    site = _site_without_stray(root)
    listed_bad = preflight.files_intact(site)[0] if site is not None else None
    if site is not None and listed_bad is None and preflight.packages_locked(site, requirements):
        return
    repair = ["--reinstall", "--no-cache"] if listed_bad else []
    _run(["uv", "pip", "sync", "--python", str(python), "--require-hashes", "--link-mode", "copy", *repair,
          str(requirements)])
    if listed_bad:
        _require_intact(root)


def _require_intact(root):
    """SetupError when a listed file of the tool env is still missing or differs after the reinstall."""
    site, _ = preflight._site_listing(root)
    bad = preflight.files_intact(site)[0] if site is not None else "site-packages"
    if bad is not None:
        raise SetupError(f"tool env: {bad} is still missing or differs from its package RECORD after a reinstall; "
                         "move envs/ub out of the tool folder and run /ub-setup again")


def write_pth(root):
    """Make the three tool source folders importable in the tool environment, as the proven folder has it."""
    site = Path(_run([str(root / preflight.TOOL_PYTHON), "-B", "-I", "-c", SITE_CODE]).strip())
    lines = [str(root / name / "src") for name in preflight.TOOL_NAMES]
    (site / PTH_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")


def fetch_grammars(root, lock=LOCK_DIR):
    """Record the expected hashes and download the grammar bundle into a cache folder of its own."""
    target = root / preflight.GRAMMAR_LOCK
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(lock / "grammar.lock.json", target)
    home = root / preflight.GRAMMAR_DIR
    home.mkdir(exist_ok=True)
    env = {"PATH": os.defpath, "HOME": str(home), "XDG_CACHE_HOME": str(home)}
    _run([str(root / preflight.TOOL_PYTHON), "-B", "-I", "-c", GRAMMAR_CODE], env)


def setup(root, lock=LOCK_DIR):
    """Every step in order, then the verdict the adapter would reach on the folder."""
    root.mkdir(parents=True, exist_ok=True)
    for name in preflight.TOOL_NAMES:
        fetch_tool(root, name)
    make_env(root, lock)
    write_pth(root)
    fetch_grammars(root, lock)
    return preflight.tool_env_reasons(root)


def _report(ok, reasons):
    print(json.dumps({"ok": ok, "reasons": reasons}, indent=2))
    return 0 if ok else 1


def _arguments(argv):
    parser = argparse.ArgumentParser(prog="setup_tools", description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True, type=Path, help="the tool folder to make or check")
    parser.add_argument("--check", action="store_true", help="only report whether the folder is the proven one")
    return parser.parse_args(argv)


def main(argv=None):
    """Exit 0 when the folder is the proven one, 1 when it is not, 2 when the platform or a step refuses."""
    args = _arguments(argv)
    root = args.root.resolve()
    if args.check:
        reasons = preflight.tool_env_reasons(root)
        return _report(not reasons, reasons)
    reason = platform_reason()
    if reason:
        print(json.dumps({"ok": False, "reasons": [reason]}, indent=2))
        return 2
    try:
        reasons = setup(root)
    except (SetupError, preflight.TimeLimit) as error:
        print(json.dumps({"ok": False, "reasons": [str(error)]}, indent=2))
        return 2
    return _report(not reasons, reasons)


if __name__ == "__main__":
    sys.exit(main())
