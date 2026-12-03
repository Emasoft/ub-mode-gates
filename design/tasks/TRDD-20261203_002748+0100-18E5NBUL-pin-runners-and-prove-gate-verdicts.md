---
trdd-id: 18E5NBUL
title: Pin runners and prove gate verdicts
column: verify_assumptions
status: tasked
created: 2026-12-03T00:27:48+0100
updated: 2026-12-03T19:21:01+0100
current-owner: user
created-by: user
task-type: feature
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:27:48+0100
---

# Pin runners and prove gate verdicts

## Goal
Pin Crapper, Dryer and Mutator runtimes and prove PASS/FAIL/INCOMPLETE/NOT_APPLICABLE with live fixtures, including the negative cases.

## Pins (candidates, not proof)
- crapper fdd0c01387e4211c74b23c2cdd11c06d90883838
- dryer ad371d460854b937039410d2c3889a4da94a753a
- mutator 264dc965fa79b60942018143e7e323b517635a69
0BSD, Python >=3.11. Mutator resolves adjacent Crapper. Lock resolved dependencies incl. grammars. Store prepared tools outside the plugin install tree. No auto-install. Start with one verified Python adapter.

## Gate traps
- Crapper: make_entry rounds; use raw evidence; failed coverage can score low CRAP; _threshold_status rejects only >10.
- Dryer: exits 0 with warnings; compare exact score and complete inventory against the whole tree.
- Mutator: _finish ignores uncovered; _record omits skips; zero-site paths can return before baseline. Run only on an isolated copy.
- NOT_APPLICABLE requires positive scope evidence. Known violation stays FAIL. No self-waiver. Pre-push-only policy with unrun suite = INCOMPLETE.

## Exit gate
Fixtures: raw CRAP rounding to 10, failed coverage with low score, stale/forged coverage, partial scope, Dryer exactly 0.8 with exit 0, warnings with empty output, Mutator uncovered with exit 0, skipped baseline, no-site baseline failure, known kill and survivor, missing dependencies. Runtime must prove a true green path before integration.

## Approval log

- 2026-12-03T00:27:48+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03T19:06:44+0100 — column → verify_assumptions by main-agent@ub-mode-gates. Pulled after NPT 1 closed; the three tool repositories are cloned into the gitignored tools_dev folder and their pins and behaviour are being checked.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-03

- STATUS 2026-12-03: column verify_assumptions. The three tools are cloned into the gitignored tools_dev folder and each default-branch HEAD equals its candidate pin (by the situation report of the git guard and a rev-parse run by the review harness; the main agent did not run it). No tool has been run yet. No plugin code exists.
- READ in the pinned source by the main agent, crapper: cli.py 321-333 returns exit 2 only when the worst score is greater than the threshold, so a score of exactly 10 passes, and scores of None are left out of the check; cli.py 334-357 returns 0 when no source file is selected. crap.py 26-36 rounds coverage and score to 4 decimals. analyze.py 12-27 gives 0 percent to a function the coverage report does not mention, and None only with --no-coverage; so with no coverage at all a function of complexity 1 scores 2 and complexity 2 scores 6 (both pass), and complexity 3 scores 12. runners.py 338-345 and 395-408: Python tests run under .venv/bin/python or venv/bin/python of the project, else the first python3 on PATH, and crapper runs pip install coverage into that interpreter when the module is missing. discover.py 26-48 skips the directories .venv, venv, node_modules, vendor, target, dist, build, out, coverage, .metrics, testdata, __pycache__ and the test directories, so a source file under one of those names is not scored by a directory walk.
- READ, dryer: cli.py 284-316 returns 0 whenever a report is written (its help text lists 1 for a usage error and 2 for an unknown format, and a git status error has its own code). scan.py 64-91 drops a pair only when score < threshold, so a pair at exactly the threshold is reported. Defaults in cli.py 73-84: threshold 0.82, minimum 4 lines and 20 nodes. Warnings go to stderr. shape.py: the score is the Jaccard ratio over the printed subtrees and atoms of the normalized form.
- READ, mutator: cli.py 528-586 returns exit 2 when a baseline failed, 3 when any form has a survived count, else 0; skipped files and uncovered sites are not inputs (model.py 35-56 keeps uncovered as a separate count). cli.py 587-613 returns 2 also when crapper is missing, and cli.py 455-482 passes a non-zero coverage preparation code through; by default that preparation calls the coverage run of crapper, so the pip install of crapper can also happen from mutator (inferred: run_coverage itself was not read). engine.py 229-278: a file with no selected site runs no baseline. workers.py 360-390: a mutant is killed when the test command fails or times out, with no distinction between the two; the timeout is the larger of 2 seconds and baseline seconds times a factor (that computation is in engine.py 229-278); source bytes that moved count as survived. Mutants are written in worker overlays and the source stays put (docstring of run_mutants, workers.py 484-529); that the overlays live under target/mutation-workers is inferred from runner.py 28-39, and cli.py restores backups left by an interrupted run, a path that was not read. runner.py 156-179: tests run under .venv or venv of the project, else under the interpreter that runs mutator; pytest when pytest.ini, conftest.py or the word pytest in pyproject.toml is present, else unittest discover. runner.py 52-64: inside a worker PYTHONPATH gets the worker source folders first and keeps the inherited value. crapper_link.py imports crapper from the environment or from ../crapper/src and makes no shell call.
- NOT READ: how mutator counts survivors per form, the history carry-forward, the warnings of dryer extract.py, crapper coverage.py. Statements about those are predictions until a fixture runs.
- CONSEQUENCES for the later adapter proposal: AGENTS.md says mutator exit 0 means no uncovered lines; by the source read exit 0 does not show that (fixture M2 is to confirm). Gate 1 needs its own comparison on the raw score with greater-or-equal 10. The three launcher scripts are not to be run: each does an unlocked pip install -e under the host python3 (3.15.2) on first use.
- SETUP DECIDED: one tool venv on a uv-managed CPython 3.13, filled with uv pip sync --require-hashes from a hash lock (tree-sitter 0.27.0 and tree-sitter-language-pack 1.29.0, the same versions resolved for 3.13 and 3.15); the three src folders are listed in a .pth file inside that venv, so there is no PYTHONPATH and no pip install -e. Preflight per clone: HEAD equals the pin and git status --porcelain is empty. Grammar check: one parse with the network denied and HOME plus the cache variables pointed at an empty folder, then a listing of what appeared there. Every run works on a copy of the fixture outside this repository, in its own git repository with its own locked .venv (coverage and pytest); every command gets explicit existing source paths (crapper cli.py 249-291: an existing path is analysed, a path that does not exist becomes a substring filter and can leave nothing to analyse with exit 0; dryer cli.py 221-283 and mutator cli.py 387-446, read afterwards, select the same way; mutator also drops a file outside the project root and tests an explicit file with is_mutable_source, which was not read), and every run record must show a non-empty list of analysed files; the git status of this repository is checked after each run.
- FIXTURE INTEGRITY: all fixtures are written before any run, where run means a tool command on a fixture. Two things execute tool code before the digest exists and are logged as such: the environment and grammar checks, and the search that builds fixture D2 with the jaccard function of dryer. A sha256 manifest of every fixture file is made, and the digest of that manifest is appended to this card and committed before the first run. A fixture changed after that gets a new digest line with the reason.
- NEXT ACTION: a Sonnet worker writes the fixtures and the run script from the Predictions section; the digest is recorded and committed; the green fixture runs first, then the others; observed results are written beside the predictions.
- SUPERSEDED in the body: in Gate traps, failed coverage can score low CRAP (by the source a function missing from the report scores 0 percent; the low-score cases are low complexity with no coverage, and failing tests that still record coverage). The pins are confirmed as the current HEAD of each default branch, no longer only candidates; that they are a good runtime is still unproven.

## Predictions registered before any run

- Registered 2026-12-03 from the source read in STATE, before any tool command on a fixture. 21 fixtures, one run each, Python only. Where the source was not read the line says no prediction.
- G1 green: one function of complexity 2 whose tests cover every line and check every result. Predicted: crapper --threshold 10 exit 0 with every score under 10; dryer --threshold 0.8 exit 0 with no candidate; mutator --scan exit 0 with a site list; mutator exit 0 with every site killed and none uncovered.
- C1: one function of complexity 4 with no test. Predicted: coverage 0, score 20, crapper exit 2, stderr line starting with CRAP threshold exceeded.
- C2: one function of complexity 10, fully covered. Predicted: score 10.0 and exit 0, although 10 is not under 10.
- C3: one function of complexity 10 with one uncovered line out of about 200. Predicted: reported score 10.0 and exit 0 while the unrounded score is above 10. No prediction on how crapper counts the lines of a function; if the count differs the fixture is redone under a new digest.
- C4: one function of complexity 3 whose test executes it and then fails. Predicted: coverage is recorded, the score is under 10, crapper exit 0, stderr warning containing Python tests exited.
- C5: fixture C1 with --no-coverage. Predicted: no score for the function and exit 0.
- C6: one function of complexity 2 with no test. Predicted: score 6 and exit 0.
- C7: the coverage module is absent from a fixture .venv that has no pip, network denied. Predicted: stderr line containing Installing coverage for Python coverage, then a line containing coverage is missing; nothing is installed; functions score at 0 percent.
- C8: a source file under a directory named build. Predicted: not scored when the project root is the argument. No prediction when the file path is the argument. NOTE added after registration and before any run: by crapper cli.py 262-270 and dryer cli.py 251-259, read later, an explicit file path is analysed without the directory skip list; for mutator this is not read.
- D1: two functions of the same shape with different names, 6 lines each, over 20 nodes. Predicted: one candidate at or above 0.8, exit 0. No prediction on the exact score.
- D2: a pair built by search with the jaccard function of dryer itself to score exactly 0.8. Predicted: reported with --threshold 0.8, exit 0. If the search finds no exact pair, a pair with observed score s is run with --threshold s and recorded as the weaker form.
- D3: a Python file with a syntax error beside a clean file. Predicted: exit 0. No prediction on the warning text or on candidates.
- D4: two identical functions of 3 lines. Predicted: no candidate, exit 0.
- M1: a test that executes the function and checks nothing. Predicted: at least one survivor, exit 3.
- M2: one function whose tests kill every mutant and one function with no test. Predicted: uncovered sites in the report, exit 0.
- M3: a failing test. Predicted: exit 2 with a line starting Baseline failed. A different non-zero code from the coverage preparation is possible and would be recorded.
- M4: a file with no mutation site in a project whose test fails. Predicted: exit 0 and no baseline run. A non-zero code from the coverage preparation is possible here too and would be recorded.
- M5: a .py file that is not UTF-8. Predicted: stderr line starting Skipping, exit 0.
- M6: a mutant that makes the test loop forever beside a mutant that makes it fail. Predicted: both counted as killed, and the output does not tell them apart.
- M7: fixture M1 run a second time after the test is strengthened. No prediction (history code not read); observe whether the earlier survivor is run again.
- M8: mutator copied alone to a folder with no crapper beside it and none installed. Predicted: exit 2 and a message containing crapper is not installed.
