"""Runs the project tests for mutator, each time from the same files, with an empty home and nothing left running (TRDD-18E5NBUL).

mutator starts this for its baseline, for one trial run in its work folder and for every mutant, always in the same
folder. What one run leaves there would decide about the next mutant: a test that makes a folder fails the second time,
and mutator takes every failure for a killed mutant. New entries go to a scratch folder and are deleted a run later.

Usage: python -B -I fresh.py <project copy> <scratch folder> <interpreter of the project>
It runs isolated and by its path, so it may import the standard library only.
"""

import contextlib
import ctypes
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Folders of tool results, at any depth: in the project copy an unexpected file there has to stop the run, so it stays.
KEEP = (".metrics", "target")
READY = "ready"
STAYS = "a process stays"
# macOS gives no process an id above 99999, so there are never more than that.
MOST = 100_000
# How often to look for processes of a run, and the pause between in seconds.
TRIES = 20
PAUSE = 0.05


def listing(folder, keep, known=None):
    """Every path below the folder, without entries that have a name in keep; a link is a leaf and never followed.

    With known, a folder that is not in it is a leaf too: it is new as a whole, and a test may have made it unreadable.
    """
    found, pending = [], [folder]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.name in keep:
                    continue
                found.append(entry.path)
                if entry.is_dir(follow_symlinks=False) and (known is None or entry.path in known):
                    pending.append(entry.path)
    return found


def tidy(folder, keep, scratch, left):
    """The first time note in scratch what is in the folder; later move everything new into the folder left."""
    note = scratch / f"{hashlib.sha256(str(folder).encode()).hexdigest()}.json"
    if not note.exists():
        note.write_text(json.dumps(listing(folder, keep)), encoding="utf-8")
        return
    known = set(json.loads(note.read_text(encoding="utf-8")))
    aside = Path(tempfile.mkdtemp(prefix="aside-", dir=left))
    for number, path in enumerate(sorted(set(listing(folder, keep, known)) - known)):
        if os.path.isdir(path) and not os.path.islink(path):
            # A read-only folder cannot be moved to another one.
            os.chmod(path, 0o700)
        os.rename(path, aside / str(number))


def discard(folder):
    """Delete a folder with everything in it, also what tests made read-only; a plain rmtree fails on that."""
    pending = [] if os.path.islink(folder) else [folder]
    while pending:
        place = pending.pop()
        # A process that a test left running may remove folders meanwhile. What really blocks the removal, rmtree reports.
        with contextlib.suppress(OSError):
            os.chmod(place, 0o700)
            with os.scandir(place) as entries:
                pending.extend(entry.path for entry in entries if entry.is_dir(follow_symlinks=False))
    # rmtree itself refuses a link.
    shutil.rmtree(folder)


def places(parent):
    """The settings for a new, empty home and temporary folder."""
    home, temporary = (tempfile.mkdtemp(prefix=name, dir=parent) for name in ("home-", "tmp-"))
    return {"HOME": home, "XDG_CACHE_HOME": home, "TMPDIR": temporary}


def emptied(folder):
    """The folder for what one run leaves, without that of the run before: kept for all, it could fill the disk."""
    with contextlib.suppress(OSError):
        discard(folder)
    folder.mkdir(exist_ok=True)
    return folder


def runs(scratch):
    """How many test runs started from tidy folders; 0 when a process of one of them could not be ended."""
    note = Path(scratch) / READY
    lines = note.read_text(encoding="utf-8").splitlines() if note.exists() else []
    return 0 if STAYS in lines else len(lines)


def own_session():
    """The session of this test run; LookupError when neither this process nor its parent, a shell, leads it.

    mutator starts every run in a new session, so what is new in it afterwards comes from the tests. Another session can
    hold processes of somebody else: nothing in it may be ended, and so nothing is known about what the tests left.
    """
    session = os.getsid(0)
    if session in (os.getpid(), os.getppid()):
        return session
    raise LookupError(f"session {session} is not of this run")


def everybody():
    """The ids of all processes, from the system itself: ps can hang for minutes, and this runs twice for every mutant.

    A list without this process is an error: after an empty one every program would look new.
    """
    found = (ctypes.c_int * MOST)()
    ctypes.CDLL(None).proc_listallpids(found, ctypes.sizeof(found))
    # Never 0: os.getsid takes it for the caller, and os.kill for the whole group of the caller.
    ids = set(filter(None, found))
    if os.getpid() not in ids:
        raise OSError("the system gave no list of the processes")
    return ids


def of_session(processes, session):
    """Those that are in the session.

    Sorted into sessions and not compared: a turned comparison, which is what mutator makes of one, would pick every
    other program of the user, and end_new would end it.
    """
    sessions = {}
    for process in processes:
        with contextlib.suppress(ProcessLookupError):
            sessions.setdefault(os.getsid(process), set()).add(process)
    return sessions.get(session, set())


def end_new(before, session):
    """End what is new in the session since the ids in before were taken; TimeoutError when a process stays.

    A program that a test starts and stops only when it passes would still hold its port in the next run. The test of
    the next mutant then fails for that reason alone, and mutator takes the mutant for killed.
    """
    for _ in range(TRIES):
        ours = of_session(everybody() - before - {os.getpid(), os.getppid()}, session)
        if not ours:
            return
        for process in ours:
            with contextlib.suppress(ProcessLookupError):
                os.kill(process, signal.SIGKILL)
        time.sleep(PAUSE)
    raise TimeoutError(f"processes stay: {sorted(ours)}")


def settle(scratch, before):
    """End what the tests left. Until that is done, runs() is 0: mutator can kill this file on a timeout meanwhile.

    An error here must not leave: it would be one more killed mutant for mutator. The mark stays instead.
    Not covered: a timeout before the mark is written, thus also during the tests. mutator then ends the process group
    of the run only. A program in a session of its own is never found here.
    """
    note = scratch / READY
    try:
        counted = note.read_text(encoding="utf-8")
        note.write_text(f"{counted}{STAYS}\n", encoding="utf-8")
    except OSError:
        # No mark, so the whole folder goes and the count with it.
        discard(scratch)
        return
    with contextlib.suppress(Exception):
        end_new(before, own_session())
        note.write_text(counted, encoding="utf-8")


def main(root, scratch, interpreter):
    """Run the project tests once and return their exit code.

    A run is counted only when the folders were tidy and the tests have started. Any failure before that ends with an
    exit code that mutator takes for a killed mutant, so the adapter compares this count with the runs of mutator.
    """
    left = emptied(scratch / "left")
    folders = {root: KEEP}
    # In the work folder of mutator nothing is kept: it holds no tool results, so a target folder comes from a test.
    if not os.path.samefile(os.curdir, root):
        folders[os.getcwd()] = ()
    for folder, keep in folders.items():
        tidy(folder, keep, scratch, left)
    before = everybody()
    # Why: starting the project tests is the purpose of this file; the adapter builds the path of the interpreter from
    # its own work copy, and it is a list without a shell. Allowed by the owner on 2026-12-23.
    # ubs:ignore[python.taint.command]
    tests = subprocess.Popen([interpreter, "-m", "pytest"], env={**os.environ, **places(left)})
    with open(scratch / READY, "a", encoding="utf-8") as note:
        note.write(f"{READY}\n")
    code = tests.wait()
    settle(scratch, before)
    # At once and not only before the next run: mutator links what it finds in the copy into its work folder.
    with contextlib.suppress(OSError):
        for folder, keep in folders.items():
            tidy(folder, keep, scratch, left)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2]), sys.argv[3]))
