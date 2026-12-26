---
name: ub-gates
description: >
  Run the ub-mode quality gates (crapper, dryer, mutator) after every code
  change and do not call the change done until all three are green. Use when
  the user says "gates", "run the gates", "ub gates", "quality gates", or
  asks for a quality check after a change. Pairs with ponytail: ponytail
  makes the smallest change, the gates prove it is sound.
---

# ub-gates

After every code change, before calling the change done, run the three ub
gates from the project root. The tools are crapper, dryer, and mutator
(https://github.com/unclebob/crapper,
https://github.com/unclebob/dryer,
https://github.com/unclebob/mutator). Run by hand they work on Clojure, Java,
Go, TypeScript, Rust, and Python. The plugin keeps its own pinned copy of the
three tools in `${CLAUDE_PLUGIN_DATA}/tools`; the owner builds and checks it
with `/ub-setup`. If you run the bare commands instead, install the tools first:
clone the three repos side by side (mutator needs crapper at `../crapper`),
each creates its own `.venv` on first run. The `python3` on the PATH has to be
3.11 or later; after a failed first run delete that tool's `.venv` and run it again.

```bash
crapper --threshold 10 <changed paths>   # Gate 1: under CRAP 10 (exit 0 also at exactly 10)
dryer --threshold 0.8 <changed paths>    # Gate 2: no duplication at 0.8 or above
mutator --scan <changed paths>           # Gate 3: list the mutation sites
mutator --max-workers 1 <changed paths>  # Gate 3: run them (exit 0 = no run mutant survived)
```

## Proving a run (Python projects)

The plugin ships a runner that runs the same three gates in a throwaway copy
of the project and prints one JSON verdict. Exit 0 = PASS or NOT_APPLICABLE,
1 = a gate failed, 2 = incomplete (a gate or a prerequisite could not run).
Start it as written in the project: it takes the repository from there and changes into the plugin
folder by itself, so that no code of the project stands in for the runner:

```bash
ROOT="$(git rev-parse --show-toplevel)" && (cd "${CLAUDE_PLUGIN_ROOT}" && PYTHONPATH="${CLAUDE_PLUGIN_ROOT}" "${CLAUDE_PLUGIN_DATA}/tools/envs/ub/bin/python" -B -m scripts.ub_gates.adapter \
  --root "$ROOT" --tools-root "${CLAUDE_PLUGIN_DATA}/tools" \
  --changed-from-git --allow-project-python --allow-collection --allow-baseline \
  --allow-crapper-coverage --allow-mutation-sweep)
```

- Claude Code cannot check a command in parentheses before it runs, so the owner may have to
  approve this one. In a session that has to ask and where nobody can answer, it is refused.
- It needs the pinned tool folder: ask the owner to build or check it with `/ub-setup`.
  Start it with that folder's own Python as above: it needs 3.11 or later, and the
  `python3` of a Mac can be 3.9.
- Python projects only. A changed file in any other language makes the run
  INCOMPLETE, never PASS. So does a changed source file in a subfolder with its own
  `pyproject.toml` (or `setup.cfg`, `setup.py`, `pytest.ini`, `tox.ini` when no
  `pyproject.toml` is above it): the runner judges one Python project per repository.
- The tests have to import the project from its own folder. With the code in `src`, install
  it editable in its `.venv` (as `uv sync` does) or set `pythonpath = ["src"]` for pytest.
  With a normal install they import the installed copy, and gate 3 fails with uncovered
  mutants. Never work around that in the code; the README lists more limits.
- Gate 3 follows the rule below: the mutator cannot tell a failing test from
  a timeout, so the report lists its kills as `unverified_kills` and a PASS may
  rest on them. A survivor or an uncovered line still fails the run.
- Without `--allow-mutation-sweep`, code that has mutation sites exits 2.
- A reason that names a `time limit:` (60 seconds for each check before the gates)
  means that nothing was judged, not that something is wrong: run it again when the
  machine is less busy.
- A reason that says `timed out` means that a gate tool ran longer than `--seconds`
  allows (540 in the automatic check, 600 at most). That gate gave no verdict on the
  code either. Never shorten, skip or remove a test for it: run it again when the
  machine is less busy, and tell the owner when it stays.
- A `timed out` reason that names `ps` or `git` (`process snapshot failed`, `project
  inventory failed`) is a limit of 60 seconds that the runner has for those programs,
  not `--seconds`: run it again.
- A removed test file makes the run INCOMPLETE. Never remove or rename a test to
  get a green run: put it back, or ask the owner. Pass `--accept-removed <path>`
  only when they said that file may go. When only Python files were removed, the
  tests that are left decide.
- The command judges the repository of the folder it is started in, so start it in the
  tree you changed. In a linked worktree the run is INCOMPLETE.
- Only uncommitted changes are judged, as git reports them. After a commit, name the
  files with `--changed <path>` (a removal with `--removed <path>`). With nothing to
  judge at all, the run is INCOMPLETE (`changed path list is empty`). A change of documents
  alone (`.md`, `.rst`, `.txt`, in no build folder such as `dist` or `out`) is
  NOT_APPLICABLE when the project tests pass.
- The run includes the mutation sweep and can take many minutes. The runner limits
  each step (`--seconds`), not the whole run: run it in the background.
- A PASS of a run by hand writes no receipt. Only the automatic check writes one.

## Automatic check

The `/ub-mode` command switches the automatic check on and off per project
(the `ub-mode-help` skill explains it to the person; you cannot load it, and
only the person types the command). While it is on, the plugin runs this check
when a turn, a subagent or a task ends, and a red, missing or stale result
blocks that end. It is off until the owner turns it on, and turning it off
pauses it without removing anything.

While it is on:

- `git commit` is refused until a receipt covers the work tree. A pass does not
  wake you: it only writes a line in the session log. Before you end your turn,
  say that the commit is still to be made.
- A block can tell you to fix the code although no code change clears it: a
  changed file of another language beside Python, a Python project in a
  subfolder, or a new or changed binary file that git does not ignore. Do not delete or move a
  file to get past such a block: tell the owner.

## The gates

- **Gate 1, crapper.** CRAP = CC² × (1 − coverage)³ + CC. Pass = every
  function under CRAP 10. Reduce a function over 10 by splitting it, by
  testing it, or both. `crapper --no-coverage` is the complexity-only quick
  run.
- **Gate 2, dryer.** Structural similarity 0–1; 1.0 means identical shape.
  Pass = no candidate at 0.8 or above in the output. dryer exits 0 even when
  it finds candidates, so read the output. On failure, extract the shared
  shape into one place. A candidate judged a false positive gets one line of
  reasoning in the reply, never silent ignoring.
- **Gate 3, mutator.** Killed = tests fail or time out. Survived = tests
  still pass. Uncovered = no test reaches that line. Pass = mutator exits 0 and
  the `Uncovered` column of its table shows 0: no survivors, no uncovered
  lines in changed code. Exit 0 alone does not show this, because mutator exits
  0 with uncovered sites. A survivor means a test is missing or too weak —
  strengthen it until it kills the mutant. Dead code
  is deleted, not tested. Exit 2 means the baseline tests fail — fix the
  tests first.

## The rule

- Run the gates after **every** change. Scope to the change with the changed
  paths (or `--changed`; every mutation run takes `--max-workers 1`, `--scan` does not); run the full tree before a release or a merge.
- **Fail =** fix the code or the test, then rerun the failing gate from the
  top. A red gate is never shipped, never "fixed later", never silenced by
  excluding a file. If a gate cannot run, that is a blocker to report, not
  a pass.
- TDD-first is **off**. One small test after the change, for non-trivial
  logic, is the test rule. The gates are the proof the change is sound.

End the reply with the gate result: which gates ran and that all three are
green, plus what was skipped or not checked and any risk.
