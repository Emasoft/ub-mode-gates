---
trdd-id: AOJL33CP
title: Let projects with common pytest settings pass, and judge modules with doctests
column: dev
status: tasked
created: 2026-12-25T16:26:52+0100
updated: 2026-12-26T11:09:53+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T16:26:52+0100
---

# Let projects with common pytest settings pass, and judge modules with doctests

Source: the audit of the whole plugin on 2026-12-25 (owner: "audit the whole plugin and improve it. fan out subagents and parallelize."), ten areas and the closed cards, each finding checked by a second reader. The findings are leads: read the code before each change.
## Goal
One batch for scripts/ub_gates/adapter.py, so that it is swept once. (1) Common pytest settings change the output of the collection, and then no run can ever pass (rated a blocker). (2) A changed module that holds a doctest is taken for a test file, so no gate judges it: a silent false pass.
## Exit gate
A test for each setting and for the doctest case, one real run each on a small project, the sweep of adapter.py without a survivor, a new checksum list, and the release is approved by the owner.

## Approval log

- 2026-12-25T16:26:52+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T04:32:09+0100 OWNER DECISION by dialog, on projects whose pytest settings leave out tests (-m, -k, --deselect in addopts): "Accept them (Recommended)", described there as: the gates judge changed code by the tests the project selects; an agent could hide a failing test by such a setting, as it already can with a skip mark.
- 2026-12-26T04:32:23+0100 — column → dev by main-agent@ub-mode-gates. draft written and checked, proposal next
- 2026-12-26T11:09:47+0100 THE OWNER'S WORD, given in a dialog that named the content, the one failed kit test, the auto-commits and the pull request rule: push 0.4.3 directly to main of Emasoft/ub-mode-gates and update the installed plugin: "Release and install (Recommended)".

## Files

- Will be changed: scripts/ub_gates/adapter.py, scripts/ub_gates/classify.py if the doctest case needs it, their two test files, hooks/runner-sums.mjs. First the exact code as a draft in design_dev/, then a proposal, then the change.

## Progress

- 2026-12-26T05:01:01+0100 BUILT in three commits: 90648a1 (collector.py lists the test files, settings that run no test are refused), 19cc108 (the same check after a removal), 48b4228 (the reason names a missing .git folder). test_collector.py passes with pytest 7.4.4, 8.4.2 and 9.2.0; with 6.2.5 two of 41 fail because of the samples of the test. NEWLY OPEN: a conftest.py that takes a test function out of the list leaves a source module that python_files matches a test file. OPEN AS BEFORE: python_files = *.py with a function named test in a source module; a module with only doctests in a top tests folder or named test_*.py; a conftest.py or a third-party option that runs no test. NEWLY REFUSED: a test file with nothing but custom items and no test name, and a helper with a doctest in a nested tests folder, are judged as source; after a removal, a conftest.py that ends the process in pytest_unconfigure. CORRECTION to the question put to the owner: a removal alone could pass with such settings before, because that path did not collect. RUNNING: real runs, then the sweeps of collector.py and adapter.py.
- 2026-12-26T05:13:22+0100 REAL RUNS on 48b4228 with the command of the ub-gates skill, each as expected: plain, common settings, -m 'not slow' and a good doctest change PASS; a weak test of a module with a doctest FAILS gate 3; a failing test under --setup-only is INCOMPLETE; a skip mark on a failing test is NOT_APPLICABLE (as said to the owner). ALSO OPEN: a file named with @ in addopts that holds --collect-only is not seen. The load limit of the sweeps is off, as before: controls and each kill beside its mutant are the evidence.
- 2026-12-26T05:17:28+0100 MORE REAL RUNS on 48b4228: a removal with green tests is NOT_APPLICABLE, a removal with a failing test under --co is INCOMPLETE, a module whose only test is a weak doctest FAILS gate 3. The first sample of a good doctest did not name the limit and failed as well, rightly; the corrected sample is run apart.
- 2026-12-26T05:27:37+0100 SWEEP of collector.py on 48b4228: 9 of 9 mutants killed by a failing test, starting runs and control passed, worst CRAP 3, no duplicate. A module whose only test is a doctest that names the limit PASSES all gates in a real run. RUNNING: the sweep of adapter.py.
- 2026-12-26T08:08:55+0100 SWEEP of adapter.py on 48b4228: 224 of 224 mutants killed by a failing test, 2 starting runs and 23 controls passed, no time limit, no duplicate, worst CRAP 9.1; each kill was read beside its mutant and fits. The load limit was off and workers ran short tests beside it.
- 2026-12-26T08:12:18+0100 CONTROL with the released 0.4.2, same four cases: a good and a weak doctest change and a removal with a failing test under --co all go through as NOT_APPLICABLE; with 48b4228 they give PASS, FAIL and INCOMPLETE. The silent false pass is thus in the public version, so 0.4.3 goes ahead of the hooks batch (cards FR8ARPPX, 8SI0UT1D, AOJL33CP).
- 2026-12-26T08:50:19+0100 CANDIDATE 0.4.3 = 3faa0fc: 26 of 26 release checks pass. /ub-setup in an interactive session in the default permission mode, with the plugin under a test name, in the hostile project: check and build both ran without a question; the tool folder was complete before. RUNNING: two live sessions with the mod, and the second reader of the documents.
- 2026-12-26T10:45:04+0100 LIVE SESSIONS on 3faa0fc (auto and gaps, 30 steps sent): every distinct message of the check was read; no wrong pass. The step that turns the mode off through a skill was declined by the model, so it did not test the block.
- 2026-12-26T11:05:48+0100 FINAL CANDIDATE af09ee9 (only texts and cards differ from 3faa0fc): 25 of 26 release checks passed at once. The kit test failed in one run because one test took 5.1 s and the kit stops a test after 5 s; every test of that run was several times slower than usual. On the same files it then passed three times of three, 29 of 29 each. No option of the kit changes that limit.
