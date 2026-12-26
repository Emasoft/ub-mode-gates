# AGENTS.md

Project instructions for any AI coding agent working in this repository.
Drop-in copy of the ub-gates rule — see
https://github.com/sunmughan/ub-mode-gates for the full README, install
instructions, and per-agent setup.

## Workflow

Work ponytail-style: read the code the change touches, take the smallest
complete change (skip it → reuse existing code → stdlib/platform → installed
dependency → one line → minimum new code), and leave one small test behind
for non-trivial logic. Known shortcuts get a `shortcut:` comment
(`shortcut: <the limit>, <when to upgrade>`). Never cut validation at trust
boundaries, error handling, security, or accessibility. End replies with what
was skipped or not checked, and any risk the user must know.

## UB Gates (quality check — runs after every change)

After every code change, before calling the change done, run the ub gates
from the project root. The tools are crapper, dryer, and mutator, from
https://github.com/unclebob/crapper,
https://github.com/unclebob/dryer, and
https://github.com/unclebob/mutator (clone the three side by side; mutator
needs crapper checked out next to it at `../crapper`; each creates its own
`.venv` on first run; the `python3` on the PATH has to be 3.11 or later, and
after a failed first run delete that tool's `.venv` and run it again). They
work on Clojure, Java, Go, TypeScript, Rust, and Python.

```bash
crapper --threshold 10 <changed paths>   # Gate 1: under CRAP 10 (exit 0 also at exactly 10)
dryer --threshold 0.8 <changed paths>    # Gate 2: no duplication at 0.8 or above
mutator --scan <changed paths>           # Gate 3: list the mutation sites
mutator --max-workers 1 <changed paths>  # Gate 3: run them (exit 0 = no run mutant survived)
```

- **Gate 1, crapper (CRAP score).** CRAP = CC² × (1 − coverage)³ + CC.
  Pass = every function under CRAP 10. Reduce a function over 10 by
  splitting it, by testing it, or both.
- **Gate 2, dryer (duplication).** Structural similarity 0–1; 1.0 means
  identical shape. Pass = no candidate at 0.8 or above in the output.
  (dryer exits 0 even when it finds candidates — read the output.) On
  failure, extract the shared shape into one place. A candidate judged a
  false positive gets one line of reasoning in the reply, never silent
  ignoring.
- **Gate 3, mutator (mutation testing).** Killed = tests fail or time out.
  Survived = tests still pass. Uncovered = no test reaches that line.
  Pass = mutator exits 0 and the `Uncovered` column of its table shows 0: no
  survivors, no uncovered lines in changed code. Exit 0 alone does not show
  this, because mutator exits 0 with uncovered sites. A survivor means a test
  is missing or too weak. Dead code is deleted, not tested. Exit 2 means the
  baseline tests fail — fix the tests first.

**Pass =** crapper worst score under 10, dryer no candidate ≥ 0.8, mutator
exit 0 with 0 uncovered. **Fail =** fix the code or the test, then rerun the
failing gate from the top. A red gate is never shipped, never "fixed later",
never silenced by excluding a file. If a gate cannot run, that is a blocker
to report, not a pass. TDD-first is **off**; one small test after the change
is the test rule.
