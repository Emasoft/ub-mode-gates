---
trdd-id: 1WLJXXYX
title: Name the step in the time limit message with left files
column: complete
status: archived
created: 2026-12-25T10:04:52+0100
updated: 2026-12-25T13:00:27+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T10:04:52+0100
implementation-commits: [2d8ecf1, 7f697e7, fa299c1]
---

# Name the step in the time limit message with left files

## Goal
A tool that is stopped at its time limit and leaves files gives the reason "timed out after N s; left behind: ...", which names neither the step nor the program (known gap of TRDD-TV5SXWG6). Name the step in front of it. The corrected list of installed cases in skills/ub-mode/SKILL.md goes out with the same release, 0.4.1.

## Change
adapter.py: _sealed_run gets a name for its step and _recheck puts it before the text, for example "project tests: timed out after 540 s; left behind: ...". The hook files stay as they are, because their pattern for a time limit already allows such a name. hooks/runner-sums.mjs is made again, because adapter.py changes.

## Exit gate
A test for each step name, the hint of the hook still fits the new text, the three gates pass on adapter.py with a new mutation sweep, the release checks pass, and the owner approves the release.

## Approval log

- 2026-12-25T10:04:52+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T10:08:37+0100 — column → dev by main-agent@ub-mode-gates. proposal reviewed, building
- 2026-12-25T12:56:30+0100 THE OWNER'S WORD, given in a dialog. Question 1: may I release version 0.4.1, that is push one commit to the main branch of Emasoft/ub-mode-gates and then update the installed plugin. Answer, verbatim: "Release and install (Recommended)". Question 2: the refusal of an edited runner file was shown live only with the plugin loaded from a folder; try it on the installed copy, or accept it. Answer, verbatim: "Accept it as it is (Recommended)".
- 2026-12-25T13:00:27+0100 — COMPLETE by main-agent@ub-mode-gates. exit gate met, released and installed as 0.4.1 after the word of the owner.

## Progress

- 2026-12-25T12:49:31+0100 BUILT in 2d8ecf1 after a proposal and its review: _sealed_run takes the name of its step as a required argument, and _recheck puts it before the text. Names: test collection, project tests, crapper, mutation scan, mutation sweep, and for a helper its command (functions, walk or duplicates helper), because gates 1 and 2 share that function. The hook files needed no change but the checksum of adapter.py; a new hook test gives all eight names in the shape of a real report (preflight and three gates) and gets the hint for a time limit, not the one to fix the code. THE THREE GATES on adapter.py at 2d8ecf1: complexity under 10 with coverage, no duplicate in the file and in the root, 225 mutants, all killed by a failing test, 0 survived, 0 uncovered, no time limit; 23 controls and the two starting runs passed. The load limit of the sweep script was set aside, so the controls and the reading of the kills carry the proof: 216 kills equal one of the sweep on 15b4115 in mutation, source line and all kept failure lines, the other 9 were read one by one and fit. NOT TRIED in a real run: a step that hits its limit and leaves files; it rests on the tests.
- 2026-12-25T12:56:28+0100 SEEN IN A REAL RUN, replaces 'not tried' of the line before: the shipped runner on a small test project with a limit of 4 and of 6 seconds stopped crapper, and the preflight and all three gates said 'crapper: timed out after 4 s; left behind: undeclared manifest directory: target', with the hint for a time limit. At 14 seconds the same project passed. The other step names rest on the tests. GATE 1: the worst score is 9.1, _mutation_files, not changed here; the limit is 10. SLOW RUNS of the sweep count when a test failed with an error that fits the mutant, which the comparison or the reading showed for every kill; the slow controls passed; none is open. CORRECTS: the sweep on 15b4115 was itself compared for the most part with the one on 282877d, whose kills were read one by one. RELEASE CHECKS on 11de4f9: 23 of 23 pass.
- 2026-12-25T12:59:52+0100 RELEASED: 0.4.1 is commit fa299c1 on main of Emasoft/ub-mode-gates (one commit on 08ece64, no force; the server noted again that a rule asks for a pull request). It differs from the checked commit 11de4f9 in this card and in the one report left out on purpose; gitleaks and the search for names were repeated on fa299c1. INSTALLED: 0.4.1 at user scope, its files equal to the release, the checksum list holds on them, the tool folder is still the proven one. No live session was run on the installed 0.4.1: the hook logic is the one of 0.4.0, only a checksum in the list and the text of one runner message changed.

## Acceptance checklist

- [x] Each launch has a name in the message, checked by a test for every name, and the hint of the hook still fits.
- [x] The three gates pass on adapter.py with a new mutation sweep.
- [x] The corrected list of installed cases is in the skill.
- [x] The release checks pass on the release code.
- [x] Released and installed as 0.4.1 after the word of the owner, the installed files equal to the release.
