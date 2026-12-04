"""Work copy of a project for the UB gates: pure decisions over collected facts, and the actions on a copy."""

import os
import posixpath
import shutil
import signal
import stat
import subprocess
import tempfile
from pathlib import Path, PurePath, PurePosixPath

from scripts.ub_gates import preflight

TEST_DIRS = frozenset({"test", "tests", "spec", "specs", "__tests__", "Tests"})
# A path with one of these parts is a folder the tools skip or read as tests: never a work folder parent.
BAD_PARTS = preflight.SKIP_DIRS | TEST_DIRS
WORK_PARENT = "/private/tmp"
PREFIX = "ub-gates-"
VENV_DIRS = (".venv", "venv")
LCOV_NAME = "lcov.info"
# Outputs of the tools themselves: a tool would trust or reuse them, so they never enter the copy.
REMOVED_MARKERS = ("/.metrics/", "/target/coverage/", "/target/mutation-workers/")
COPYABLE = ("file", "link")
UNSAFE_REASON = "path is absolute or has a part .."
KIND_REASONS = {
    "outlink": "link whose text is absolute or whose target leaves the project root",
    "other": "not a regular file or a link",
}
UNKNOWN_KIND = "unknown entry kind"
LS_ARGS = ("ls-files", "-z", "--cached", "--others", "--exclude-standard")
PS_COMMAND = ("ps", "-axww", "-o", "command=")


class WorkcopyError(RuntimeError):
    """A process of the work copy could not start, ran too long or failed."""


def bad_part(path):
    """The first part of the path that is a skip folder or a test folder name, else None."""
    return next((part for part in PurePath(path).parts if part in BAD_PARTS), None)


def _unsafe(path):
    """True for an absolute path or a path with a part .. ."""
    posix = PurePosixPath(path)
    return posix.is_absolute() or ".." in posix.parts


def _marked(path):
    """True when the path lies under a folder of tool output."""
    return any(marker in f"/{path}/" for marker in REMOVED_MARKERS)


def _stale_lcov(path):
    """True for a file named lcov.info under a folder named coverage."""
    posix = PurePosixPath(path)
    return posix.name == LCOV_NAME and "coverage" in posix.parent.parts


def _removed(path):
    """True for a file the tools would trust or reuse."""
    return _marked(path) or _stale_lcov(path)


def _reason(entry):
    """Why the entry cannot be copied, or None."""
    path, kind, _size = entry
    if _unsafe(path):
        return f"{path}: {UNSAFE_REASON}"
    if kind not in COPYABLE:
        return f"{path}: {KIND_REASONS.get(kind, UNKNOWN_KIND)}"
    return None


def _verdict(entry):
    """The bucket of one entry and the text for it: reasons first, then removed, else copy."""
    reason = _reason(entry)
    if reason is not None:
        return "reasons", reason
    path, _kind, _size = entry
    return ("removed" if _removed(path) else "copy"), path


def _total(entries, copy):
    """The bytes of the entries whose path is to be copied."""
    chosen = set(copy)
    return sum(size for path, _kind, size in entries if path in chosen)


def _size_reasons(total, limits):
    """One reason when the copy is above the byte limit."""
    limit = limits["max_bytes"]
    if total > limit:
        return [f"copy of {total} bytes is above the limit of {limit} bytes"]
    return []


def plan(entries, limits):
    """Split entries into copy, removed and reasons; an entry with a reason is never copied or counted."""
    buckets = {"copy": [], "removed": [], "reasons": []}
    for entry in entries:
        name, text = _verdict(entry)
        buckets[name].append(text)
    buckets["reasons"] += _size_reasons(_total(entries, buckets["copy"]), limits)
    return buckets


def _escapes(relative, target):
    """True when the text of a link is absolute or leads out of the root by its own words."""
    return _unsafe(posixpath.normpath(posixpath.join(posixpath.dirname(relative), target)))


def _link_kind(root, relative):
    """outlink for a link text that escapes or a target that resolves outside the root; a missing target is a link."""
    path = root / relative
    if _escapes(relative, os.readlink(path)):
        return "outlink"
    if not path.exists():
        return "link"
    return "link" if path.resolve().is_relative_to(root.resolve()) else "outlink"


def _kind(root, relative, mode):
    """file, link, outlink or other from the lstat mode of one path."""
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISLNK(mode):
        return _link_kind(root, relative)
    return "other"


def _entry(root, relative):
    """(relative path, kind, size) from lstat, or None when the listed path is gone."""
    try:
        info = (root / relative).lstat()
    except FileNotFoundError:
        return None
    return relative, _kind(root, relative, info.st_mode), info.st_size


def _output(command, environment):
    """Run to the end and return stdout bytes; WorkcopyError when it cannot start, runs too long or fails."""
    try:
        done = subprocess.run(
            command, capture_output=True, env=environment, timeout=preflight.TIMEOUT, check=False
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        raise WorkcopyError(f"{command}: {error}") from error
    if done.returncode:
        raise WorkcopyError(f"{command} exited with {done.returncode}")
    return done.stdout


def _listed(root):
    """The paths of one git ls-files call: tracked and untracked, never ignored, each once."""
    git_dir = root / ".git"
    command = ["git", f"--git-dir={git_dir}", f"--work-tree={root}", *LS_ARGS]
    data = _output(command, {**os.environ, **preflight.GIT_ENV})
    return sorted({os.fsdecode(name) for name in data.split(b"\0") if name})


def entries(root):
    """(relative posix path, kind, size) of every listed path that still exists under the root."""
    found = (_entry(root, relative) for relative in _listed(root))
    return [item for item in found if item is not None]


def make(parent):
    """Create the work folder under the parent; a parent with a bad part, as written or resolved, is refused."""
    bad = bad_part(parent) or bad_part(Path(parent).resolve())
    if bad is not None:
        raise ValueError(f"work parent {parent} has the part {bad}, which the tools skip or read as tests")
    return Path(tempfile.mkdtemp(prefix=PREFIX, dir=parent))


def _copy_one(root, folder, relative):
    """Copy one file, or one link as a link, keeping its place; an unsafe path is refused."""
    if _unsafe(relative):
        raise ValueError(f"{relative}: {UNSAFE_REASON}")
    target = folder / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / relative, target, follow_symlinks=False)


def _venv(root):
    """The name of the first venv folder of the project that holds an interpreter, else None."""
    return next((name for name in VENV_DIRS if (root / name / "bin" / "python").is_file()), None)


def _link_venv(root, folder):
    """Link the venv of the project into the copy; the copy never gets its own."""
    name = _venv(root)
    if name is not None:
        (folder / name).symlink_to(root / name)


def fill(root, folder, copy):
    """Copy the listed paths into the folder and link the venv of the project."""
    for relative in copy:
        _copy_one(root, folder, relative)
    _link_venv(root, folder)


def _kill(pid):
    """Kill the process group led by pid, never the group of the caller; a group already gone is fine."""
    if pid != os.getpgrp():
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def _stop(process):
    """Kill the group of the process, then the process itself."""
    _kill(process.pid)
    process.kill()


def _wait(process, seconds):
    """True when the process was still running after the limit."""
    try:
        process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        return True
    return False


def run(command, folder, environment, seconds):
    """Run in its own session: (code, merged output, timed out); the group is killed at the end."""
    with tempfile.NamedTemporaryFile() as sink:
        process = subprocess.Popen(
            command, cwd=folder, env=environment, stdout=sink, stderr=subprocess.STDOUT, start_new_session=True
        )
        try:
            timed_out = _wait(process, seconds)
        finally:
            _stop(process)
        process.wait()
        output = Path(sink.name).read_bytes().decode("utf-8", errors="replace")
    return process.returncode, output, timed_out


def leftovers(text, folder):
    """The number of lines of one process table snapshot that name the folder."""
    return sum(str(folder) in line for line in text.splitlines())


def snapshot():
    """One process table as text, with the full command line of every process."""
    return _output(PS_COMMAND, None).decode("utf-8", errors="replace")
