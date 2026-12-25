"""Bounded snapshots for detecting persistent drift after trusted tests.

These path-based checks do not isolate concurrent writers or verify the
contents of external targets referenced by symlinks.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import stat
from collections.abc import Iterable, Mapping
from pathlib import Path

from scripts.ub_gates import fresh

_ENTRY_LIMIT = 100_000
_CHUNK_SIZE = 64 * 1024
_DIRECTORY = ("dir", None)
_Entry = tuple[str, str | tuple[str, int] | None]


def _check_entry_limit(entries: Mapping[str, object]) -> None:
    if len(entries) >= _ENTRY_LIMIT:
        raise ValueError("manifest entry limit exceeded")


def _require_directory(directory: Path) -> None:
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError(f"manifest ancestor is not a directory: {directory}")


def _plan_name(plan: dict[str, bool], name: str) -> None:
    parts = name.split("/")
    if "\x00" in name or any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"invalid relative POSIX manifest name: {name!r}")
    parent = ""
    for part in parts[:-1]:
        parent = f"{parent}/{part}" if parent else part
        if parent not in plan:
            _check_entry_limit(plan)
            plan[parent] = True
        elif not plan[parent]:
            raise ValueError(f"manifest ancestor is also a leaf: {parent!r}")
    if name in plan:
        raise ValueError(f"duplicate manifest name: {name!r}")
    _check_entry_limit(plan)
    plan[name] = False


def _regular_file(path: Path, remaining: int) -> tuple[_Entry, int]:
    # NONBLOCK keeps a last-component swap to a FIFO from blocking the open.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(mode):
            raise ValueError(f"not a regular manifest file: {path}")
        digest = hashlib.sha256()
        with os.fdopen(fd, "rb", closefd=False) as stream:
            # read1 avoids hidden read-ahead; one extra byte distinguishes EOF
            # at the exact limit from a nonempty remainder.
            while chunk := stream.read1(min(_CHUNK_SIZE, remaining + 1)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError("manifest byte limit exceeded")
                digest.update(chunk)
        return ("file", (digest.hexdigest(), stat.S_IMODE(mode))), remaining
    finally:
        os.close(fd)


def _leaf(path: Path, mode: int, remaining: int) -> tuple[_Entry, int]:
    if stat.S_ISLNK(mode):
        return ("symlink", os.readlink(path)), remaining
    if stat.S_ISREG(mode):
        return _regular_file(path, remaining)
    raise ValueError(f"unsupported manifest leaf: {path}")


def expected(
    root: str | os.PathLike[str],
    paths: Iterable[str | os.PathLike[str]],
    max_bytes: int,
    links: Mapping[str, str] | None = None,
) -> dict[str, _Entry]:
    """Snapshot planned source leaves and their real directory ancestors.

    Synthetic symlink leaves are described by their link text, not read from
    the source. The root itself is not a manifest entry.
    """
    if max_bytes < 0:
        raise ValueError("manifest byte limit must be nonnegative")
    root = Path(root)
    _require_directory(root)
    synthetic = {} if links is None else links
    plan = _plan(paths, synthetic)
    result: dict[str, _Entry] = {}
    remaining = max_bytes
    # Plan insertion order puts each parent before every child.
    for name, is_directory in plan.items():
        result[name], remaining = _planned_entry(root / name, name, is_directory, synthetic, remaining)
    return result


def _plan(paths: Iterable[str | os.PathLike[str]], synthetic: Mapping[str, str]) -> dict[str, bool]:
    plan: dict[str, bool] = {}
    for path in paths:
        _plan_name(plan, os.fspath(path))
    for name in synthetic:
        _plan_name(plan, name)
    return plan


def _link_entry(name: str, text: object) -> _Entry:
    if not isinstance(text, str) or not text or "\x00" in text:
        raise ValueError(f"invalid manifest link text: {name!r}")
    return ("symlink", text)


def _planned_entry(path: Path, name: str, is_directory: bool, synthetic: Mapping[str, str],
                   remaining: int) -> tuple[_Entry, int]:
    if is_directory:
        _require_directory(path)
        return _DIRECTORY, remaining
    if name in synthetic:
        return _link_entry(name, synthetic[name]), remaining
    return _leaf(path, path.lstat().st_mode, remaining)


def observe(root: str | os.PathLike[str], max_bytes: int) -> dict[str, _Entry]:
    """Snapshot every leaf and directory below root without following links."""
    if max_bytes < 0:
        raise ValueError("manifest byte limit must be nonnegative")
    root = Path(root)
    result: dict[str, _Entry] = {}
    pending = [""]
    remaining = max_bytes
    while pending:
        parent = pending.pop()
        directory = root / parent
        _require_directory(directory)
        with os.scandir(directory) as entries:
            for entry in entries:
                _check_entry_limit(result)
                name = f"{parent}/{entry.name}" if parent else entry.name
                path = directory / entry.name
                mode = path.lstat().st_mode
                if stat.S_ISDIR(mode):
                    result[name] = _DIRECTORY
                    pending.append(name)
                else:
                    result[name], remaining = _leaf(path, mode, remaining)
    return result

def _allowed_name(name: str | os.PathLike[str]) -> str:
    text = os.fspath(name)
    if not isinstance(text, str):
        raise TypeError(f"invalid declared manifest name: {text!r}")
    _plan_name({}, text)
    return text


def _add_ancestors(target: set[str], name: str) -> None:
    # Every prefix that ends right before a "/" is an ancestor; no index bound to get wrong.
    target.update(name[:index] for index, char in enumerate(name) if char == "/")


def _require_sealed(observed: Mapping[str, _Entry], sealed: Mapping[str, _Entry]) -> None:
    for name in sorted(sealed):
        if name not in observed or observed[name] != sealed[name]:
            raise ValueError(f"sealed manifest entry changed or missing: {name}")


def _declared(
    allowed_files: Iterable[str | os.PathLike[str]],
    allowed_dirs: Iterable[str | os.PathLike[str]],
) -> tuple[set[str], set[str]]:
    """The declared files and directories; a name in both sets or a file that is an ancestor is refused."""
    files = {_allowed_name(name) for name in allowed_files}
    directories = {_allowed_name(name) for name in allowed_dirs}
    clash = files & directories
    if clash:
        raise ValueError(f"declared manifest path is file and directory: {min(clash)}")
    ancestors: set[str] = set()
    for name in files | directories:
        _add_ancestors(ancestors, name)
    clash = ancestors & files
    if clash:
        raise ValueError(f"declared manifest file is an ancestor: {min(clash)}")
    return files, directories


def _require_file_types(observed: Mapping[str, _Entry], sealed: Mapping[str, _Entry], files: set[str]) -> None:
    for name in sorted(files):
        if name in observed and name not in sealed and observed[name][0] != "file":
            raise ValueError(f"declared manifest file is not regular: {name}")


def _require_directory_types(observed: Mapping[str, _Entry], sealed: Mapping[str, _Entry],
                             directories: set[str]) -> None:
    for name in sorted(directories):
        if name in observed and name not in sealed and observed[name] != _DIRECTORY:
            raise ValueError(f"declared manifest directory is not a directory: {name}")


def _admitted_directories(observed: Mapping[str, _Entry], files: set[str], directories: set[str]) -> set[str]:
    # Admission derives ancestors ONLY from observed declared outputs whose type
    # matches: an absent optional file must not authorize its orphan parent, and
    # a child of the wrong type must not widen the admitted set either.
    admitted: set[str] = set()
    for name in sorted(files):
        entry = observed.get(name)
        if entry is not None and entry[0] == "file":
            _add_ancestors(admitted, name)
    for name in sorted(directories):
        if observed.get(name) == _DIRECTORY:
            _add_ancestors(admitted, name)
    return admitted


def _require_no_undeclared(observed: Mapping[str, _Entry], sealed: Mapping[str, _Entry],
                           declared: set[str], admitted: set[str]) -> None:
    for name in sorted(observed):
        if name in sealed or name in declared:
            continue
        if observed[name] != _DIRECTORY:
            raise ValueError(f"undeclared manifest entry: {name}")
        if name not in admitted:
            raise ValueError(f"undeclared manifest directory: {name}")


def _require_ancestors(root: Path, target: str) -> None:
    directory = root
    _require_directory(directory)
    # Why: the root itself may be a symlink to a real directory, and the
    # ancestor loop below never visits it, so a swapped root would be read.
    for part in target.split("/")[:-1]:
        directory = directory / part
        _require_directory(directory)


def _read_verified(path: Path, target: str, limit: int) -> tuple[bytes, _Entry]:
    """The bytes of one regular file opened without following a final link, and their sealed form."""
    buffer = bytearray()
    hasher = hashlib.sha256()
    # NONBLOCK keeps a leaf swapped to a FIFO from blocking the open;
    # NOFOLLOW refuses a final symlink, so a link target is never read.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        actual_mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(actual_mode):
            raise ValueError(f"not a regular sealed file: {target}")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            # Bounded read1 chunks avoid one oversized preallocation and
            # stop at the cap instead of loading a huge file first.
            while chunk := stream.read1(_CHUNK_SIZE):
                buffer += chunk
                if len(buffer) > limit:
                    raise ValueError(f"sealed file exceeds byte limit: {target}")
                hasher.update(chunk)
    finally:
        os.close(fd)
    return bytes(buffer), ("file", (hasher.hexdigest(), stat.S_IMODE(actual_mode)))


def checkpoint(
    root: str | os.PathLike[str],
    max_bytes: int,
    sealed: Mapping[str, _Entry],
    allowed_files: Iterable[str | os.PathLike[str]] = (),
    allowed_dirs: Iterable[str | os.PathLike[str]] = (),
) -> dict[str, _Entry]:
    """Verify a sealed manifest and admit only exact declared additions.

    Callers must precheck that every allowed path is absent before the trusted
    work runs, and latch the first error: a checkpoint retried after admitted
    writes cannot tell a fresh addition from a rewritten admitted entry.

    A directory is admitted only as an ancestor of a declared output that is
    itself observed with its declared type (a regular file, or an explicit
    directory); an absent declaration admits nothing, so an optional file that
    never materializes cannot authorize its parent. Every other entry inside an
    admitted directory is still rejected one by one.
    """
    observed = observe(root, max_bytes)
    _require_sealed(observed, sealed)
    files, directories = _declared(allowed_files, allowed_dirs)
    _require_file_types(observed, sealed, files)
    _require_directory_types(observed, sealed, directories)
    admitted = _admitted_directories(observed, files, directories)
    _require_no_undeclared(observed, sealed, files | directories, admitted)
    return observed

def _entries(directory: Path) -> list[os.DirEntry[str]]:
    """The entries of one folder; none when it cannot be read, which the next check reports."""
    try:
        with os.scandir(directory) as found:
            return list(found)
    except OSError:
        return []


def _remove(entry: os.DirEntry[str]) -> None:
    """Remove a leaf or a whole folder, never through a link; what stays is reported by the next check."""
    if entry.is_dir(follow_symlinks=False):
        with contextlib.suppress(OSError):
            fresh.discard(entry.path)
        return
    with contextlib.suppress(OSError):
        os.unlink(entry.path)


class DriftError(RuntimeError):
    """Raised when a Seal observes drift, including a latched earlier reason."""


class Seal:
    """Persistent drift detection over a sealed manifest.

    This is not a sandbox: it never isolates concurrent writers and cannot
    protect an ancestor swapped while a read is in flight. It only detects,
    and latches permanently, any difference observed after trusted work.
    """

    def __init__(
        self,
        root: str | os.PathLike[str],
        max_bytes: int,
        sealed: Mapping[str, _Entry],
    ) -> None:
        self._root = Path(root)
        self._max_bytes = max_bytes
        self._sealed = dict(sealed)
        self._first: str | None = None

    def _latch(self, error: BaseException) -> DriftError:
        if self._first is None:
            self._first = str(error)
        return DriftError(self._first)

    def drop_new(self, keep: Iterable[str]) -> None:
        """Remove every entry that is not in the seal, except folders with a name in keep, at any depth.

        Why: project tests often leave files behind (.coverage, .hypothesis, reports), and each one would make
        the run INCOMPLETE. A sealed entry is never touched, so a changed file still counts as drift. Folders of
        tool results are kept as they are: an unexpected file there has to stop the run, not vanish.
        """
        kept = frozenset(keep)
        # A copy that became a link leads to files that are not ours; the next check refuses it.
        pending = [] if self._root.is_symlink() else [""]
        while pending:
            parent = pending.pop()
            for entry in _entries(self._root / parent):
                name = f"{parent}/{entry.name}" if parent else entry.name
                if entry.name in kept:
                    continue
                if name not in self._sealed:
                    _remove(entry)
                elif entry.is_dir(follow_symlinks=False):
                    pending.append(name)

    def check(
        self,
        allowed_files: Iterable[str | os.PathLike[str]] = (),
        allowed_dirs: Iterable[str | os.PathLike[str]] = (),
    ) -> None:
        """Verify the seal with the existing checkpoint and keep the result.

        Once latched, every later call refuses with the first reason and never
        observes again: a retried check cannot tell reset drift from drift.
        """
        if self._first is not None:
            raise DriftError(self._first)
        try:
            observed = checkpoint(
                self._root,
                self._max_bytes,
                self._sealed,
                allowed_files,
                allowed_dirs,
            )
        except (OSError, ValueError, TypeError) as error:
            raise self._latch(error) from error
        self._sealed = observed

    def before(
        self,
        allowed_files: Iterable[str | os.PathLike[str]] = (),
        allowed_dirs: Iterable[str | os.PathLike[str]] = (),
    ) -> None:
        """Prove the seal is intact and every declared output is still absent.

        Declarations are validated by the existing checkpoint rules; a path
        already inside the seal means the output existed before trusted work.
        """
        self.check()
        try:
            declared = [
                _allowed_name(name) for name in (*allowed_files, *allowed_dirs)
            ]
            for name in declared:
                if name in self._sealed:
                    raise ValueError(
                        f"declared manifest path is already sealed: {name}"
                    )
        except (OSError, ValueError, TypeError) as error:
            raise self._latch(error) from error

    def read_bytes(self, name: str | os.PathLike[str]) -> bytes:
        """Return the verified bytes of one sealed regular evidence file.

        Every directory component must be the real declared ancestor, the leaf
        is opened without following a final symlink, and the content is checked
        against the sealed SHA-256 and permission mode before it is returned.
        A venv symlink target is never read because only a sealed regular file
        of the exact recorded type is returned.
        """
        if self._first is not None:
            raise DriftError(self._first)
        try:
            target = _allowed_name(name)
            entry = self._sealed.get(target)
            if entry is None or entry[0] != "file":
                raise ValueError(f"sealed manifest has no regular file: {target}")
            _require_ancestors(self._root, target)
            content, verified = _read_verified(self._root / target, target, self._max_bytes)
            if verified != entry:
                raise ValueError(f"sealed manifest entry changed or missing: {target}")
        except (OSError, ValueError, TypeError) as error:
            raise self._latch(error) from error
        return content
