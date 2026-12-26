---
trdd-id: 8SI0UT1D
title: Make the test fakes strict before the hooks change
column: testing
status: tasked
created: 2026-12-25T16:26:47+0100
updated: 2026-12-26T05:27:50+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: refactor
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T16:26:47+0100
---

# Make the test fakes strict before the hooks change

Source: the audit of the whole plugin on 2026-12-25 (owner: "audit the whole plugin and improve it. fan out subagents and parallelize."), ten areas and the closed cards, each finding checked by a second reader. The findings are leads: read the code before each change.
## Goal
The fakes of tests/mod drop the options of a process call and the folder of git -C, and one test compares the grant flags with the list it came from, so a broken call would pass.
## Exit gate
The fakes check cwd, environment and time limit of each call and the folder of git -C; a wrong value fails a test (tried by hand); node tests and claude plugin test pass.

## Approval log

- 2026-12-25T16:26:47+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T17:58:52+0100 — column → dev by main-agent@ub-mode-gates. a worker starts on it
- 2026-12-26T05:27:50+0100 — column → testing by main-agent@ub-mode-gates. done and checked, waits for the live session and the release

## Files

- Only the worker of this card writes: every file in tests/mod/, its README.md too. hooks/ is read only here.

## Progress

- 2026-12-26T04:28:37+0100 BUILT in 0ec8e0e, 6059b91, 9c10367 and one more commit. Every process call is checked for folder, environment and time limit, git -C for its folder. A second reader found three more gaps (the matcher of /ub-mode, the destination of the index copy, its end); each has a test now that fails on the fault in a copy. Node 112 and 56 passed, kit 29 passed in a separate copy. claude plugin test needs such a copy: on the repository it also takes the old copies in the scratch folders.
