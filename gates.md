# UB Gates — copy-paste block

Copy everything below the line into your coding agent's standing-instructions
file (`AGENTS.md`, `CLAUDE.md`, `.cursor/rules/*.mdc`, `.trae/rules/*.md`,
`GEMINI.md`, or the agent's custom-instructions box). See the README in
https://github.com/sunmughan/ub-mode-gates for the per-agent locations.

---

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

### What each gate means

- **Gate 1, crapper (CRAP score).** CRAP = CC² × (1 − coverage)³ + CC, where
  CC is cyclomatic complexity and coverage is the fraction of the function
  exercised by tests. Pass = every function under CRAP 10. Reduce a function
  over 10 by splitting it, by testing it, or both. Use
  `crapper --no-coverage` for a complexity-only quick run.
- **Gate 2, dryer (duplication).** Score is structural similarity (0–1);
  1.0 means the normalized structures are identical. Pass = no candidate at
  0.8 or above in the output. (dryer exits 0 even when it finds candidates,
  so read the output — the gate is "no candidates ≥ 0.8", not the exit code.)
  On failure, extract the shared shape into one place and call it from both
  sites. A candidate judged a false positive gets one line of reasoning in
  the reply, never silent ignoring.
- **Gate 3, mutator (mutation testing).** A mutant is a small change to the
  code (`+` → `-`, `<` → `<=`, `true` → `false`, `&&` → `||`, and similar).
  Killed = tests fail or time out. Survived = tests still pass. Uncovered =
  no test reaches that line. Pass = mutator exits 0 and the `Uncovered`
  column of its table shows 0: no survivors, no uncovered lines in changed
  code. Exit 0 alone does not show this, because mutator exits 0 with
  uncovered sites. A survivor means a test is missing or too weak —
  strengthen it until it kills the mutant. Dead code (a function nothing
  calls) is deleted, not tested. Exit 2 means the baseline tests fail — fix
  the tests first.

### The rule

- Run the gates after **every** change. Scope to the change with the
  changed paths (or `--changed`; every mutation run takes `--max-workers 1`, `--scan` does not); run the full tree before a release or
  a merge.
- **Pass =** crapper worst score under 10, dryer no candidate ≥ 0.8,
  mutator exit 0 with 0 uncovered.
- **Fail =** fix the code or the test, then rerun the failing gate from the
  top. A red gate is never shipped, never "fixed later", never silenced by
  excluding a file. If a gate cannot run (tool missing, baseline tests fail),
  that is a blocker to report, not a pass.
- TDD-first is **off**. One small test after the change, for non-trivial
  logic, is the test rule (ponytail). The gates are the proof the change is
  sound.
