# Tests of the adapter and the tool setup

These tests cover `scripts/ub_gates/` only. The skills and the rule block
(`skills/`, `gates.md`) have no tests: they are text.

## Run one test file

From the repo root, with `pytest` installed (the project `.venv`, or any
Python 3 that has it):

```bash
PYTHONPATH=$PWD python3 -m pytest -q -p no:cacheprovider --rootdir=$PWD tests/ub_gates/test_adapter.py
```

Run the files one at a time. `test_adapter.py` has about 110 cases and takes
a few seconds. The full suite is meant to run once before a push, not after
every edit.

Do not use `python3 -I`: it drops `PYTHONPATH` and the import of `scripts`
fails.

## What each file covers

| file | module |
| --- | --- |
| `test_adapter.py` | `adapter.py` (arguments, order of checks, end-to-end cases E1 to E9 with the producers stubbed) |
| `test_preflight.py` | `preflight.py` (pins, clean clones, interpreter, git, changed files) |
| `test_setup_tools.py` | `setup_tools.py` (the git, uv and grammar commands it builds, its refusals, its exit codes; every step but `_run` is faked) |
| `test_manifest.py` | `manifest.py` (the drift seal) |
| `test_workcopy.py` | `workcopy.py` (copy plan, fill, process kill) |
| `test_gate1.py`, `test_gate2.py`, `test_gate3.py` | the three verdict modules |
| `test_lcov.py`, `test_edn.py`, `test_classify.py`, `test_toolside.py`, `test_verdict.py` | the helpers |

## Limits, stated plainly

- The end-to-end cases in `test_adapter.py` stub the producer launches
  (crapper, dryer, mutator). A live run is a manual step (see the README).
  Whether other files start a real tool was not checked.
- No mutation sweep has been run on these modules. Mutation results are open.
- That tests write only inside `tmp_path` was not checked.
