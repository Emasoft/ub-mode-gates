# Tests of the adapter and the tool setup

These tests cover `scripts/ub_gates/`. The tests of the ub-mode mod are in
`tests/mod/` and are described in `tests/mod/README.md`. `test_setup_skill.py`
runs the check command of the ub-setup skill and compares both of its commands with
the ones the skill allows. The other texts of the skills and the
rule block (`gates.md`) have no tests.

## Run one test file

From the repo root, with `pytest` installed (the project `.venv`, or any
Python 3 that has it):

```bash
PYTHONPATH=$PWD python3 -m pytest -q -p no:cacheprovider --rootdir=$PWD tests/ub_gates/test_adapter.py
```

Run the files one at a time. `test_adapter.py` has about 230 cases and takes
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
| `test_manifest.py` | `manifest.py` (the drift seal, and the removal of what the project tests leave) |
| `test_fresh.py` | `fresh.py` (each test run of mutator from the same files; it starts and ends real `sleep` processes, only its own) |
| `test_workcopy.py` | `workcopy.py` (copy plan, fill, process kill) |
| `test_gate1.py`, `test_gate2.py`, `test_gate3.py` | the three verdict modules |
| `test_removals.py` | `adapter.py` on removed files, with real git and pytest runs |
| `test_collector.py` | `collector.py`, in process and with a real pytest under many project settings |
| `test_mod_rule.py` | one Python rule and one reason text that `hooks/ub-mode-logic.mjs` copies: both sides must agree |
| `test_setup_skill.py` | the check command of `skills/ub-setup/SKILL.md` and the tool check of the mod: they run the plugin code, whatever the project holds; the build command only as text |
| `test_start_setup.py` | `start_setup.py` (it takes the setup of its own plugin) |
| `test_lcov.py`, `test_edn.py`, `test_classify.py`, `test_toolside.py`, `test_verdict.py` | the helpers |

## Limits, stated plainly

- The end-to-end cases in `test_adapter.py` stub the producer launches
  (crapper, dryer, mutator). A live run is a manual step (see the README).
- `test_removals.py` runs real git and the real pytest of the interpreter that
  runs the tests; the tool preflight is stubbed. Each of its cases takes
  seconds. Whether other files start a real tool was not checked.
- Mutation results are not kept here: they are recorded, per module and
  commit, on card `TRDD-18E5NBUL` under `design/`.
- That tests write only inside `tmp_path` was not checked.
