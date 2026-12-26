"""Lists the test files of a project: runs pytest and prints the files of what it collected (TRDD-AOJL33CP).

The text that pytest prints depends on the settings of the project, so it is not read: hooks see the items themselves.

Usage: python -B collector.py <pytest arguments>, from the project folder, with the interpreter of the project.
It runs by its path, so it imports the standard library only until the project folder is first on the import path.
"""

import json
import os
import sys

# The start of the one output line that lists the files.
MARKER = "ub-collected "
# Settings under which pytest runs no test and still exits 0, so the baseline would pass whatever the tests say.
# --collect-only is looked up in addopts: this file is given it on its command line, so the option alone does not tell.
IDLE_OPTIONS = ("setuponly", "setupplan", "showfixtures", "show_fixtures_per_test")
IDLE_WORDS = ("--collect-only", "--collectonly", "--co")


def _idle(config):
    """The settings of the project that keep pytest from running any test."""
    words = [word for word in IDLE_WORDS if word in config.getini("addopts")]
    return words + [name for name in IDLE_OPTIONS if getattr(config.option, name, False)]


class Recorder:
    """A pytest plugin: files with a test function, and files with any item. Items are seen before deselection."""

    def __init__(self, function):
        self.function = function
        self.functions, self.files = set(), set()
        self.idle = []
        self.finished = False

    def pytest_itemcollected(self, item):
        # pytest before version 7 has no path on an item.
        path = str(getattr(item, "path", None) or item.fspath)
        self.files.add(path)
        # A doctest or the item of a linter plugin is no test function: its file may be source code.
        if isinstance(item, self.function):
            self.functions.add(path)

    def pytest_collection_finish(self, session):
        self.idle = _idle(session.config)
        self.finished = True

    def line(self):
        files = {"functions": sorted(self.functions), "others": sorted(self.files - self.functions)}
        return MARKER + json.dumps({**files, "idle": self.idle})


def main(args):
    """Run pytest and print the list; without a finished collection nothing is printed."""
    # As `python -m pytest` has it: the project folder first, not the folder of this file.
    sys.path[0] = os.getcwd()
    import pytest

    # A conftest.py can look at the name of the program: it has to see what a normal run shows.
    sys.argv = [os.path.join(os.path.dirname(pytest.__file__), "__main__.py"), *args]

    recorder = Recorder(pytest.Function)
    code = pytest.main(args, plugins=[recorder])
    if recorder.finished:
        print(f"\n{recorder.line()}", file=sys.__stdout__, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
