---
trdd-id: AOJL33CP
title: Let projects with common pytest settings pass, and judge modules with doctests
column: todo
status: tasked
created: 2026-12-25T16:26:52+0100
updated: 2026-12-25T18:00:39+0100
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

## Files

- Will be changed: scripts/ub_gates/adapter.py, scripts/ub_gates/classify.py if the doctest case needs it, their two test files, hooks/runner-sums.mjs. First the exact code as a draft in design_dev/, then a proposal, then the change.
