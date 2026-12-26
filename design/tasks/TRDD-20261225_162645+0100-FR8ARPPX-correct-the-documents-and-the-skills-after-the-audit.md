---
trdd-id: FR8ARPPX
title: Correct the documents and the skills after the audit
column: dev
status: tasked
created: 2026-12-25T16:26:45+0100
updated: 2026-12-25T18:00:27+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: docs
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T16:26:45+0100
---

# Correct the documents and the skills after the audit

Source: the audit of the whole plugin on 2026-12-25 (owner: "audit the whole plugin and improve it. fan out subagents and parallelize."), ten areas and the closed cards, each finding checked by a second reader. The findings are leads: read the code before each change.
## Goal
README.md, gates.md, AGENTS.md, tests/mod/README.md and the skills say things that are false, or leave out steps a new user needs.
## Change
Manual rule: a pass also needs 0 uncovered sites, exit 0 of mutator does not show them; append the block instead of overwriting a file; how to repeat a failed first run of a tool. Another language: the automatic check lets it through with a receipt, only the runner says INCOMPLETE. The runner sweeps every mutant and needs a score strictly under 10. First steps: what a new user has to do before the first pass, with files already tracked in .metrics. Skills: repair of the tool folder, the manual runner command, a manual pass writes no receipt, damaged key, the 20 s limit of the checksum call, ps and git time limits, copies of untracked files in .git/objects, when the NOT VERIFIED line is missing. Limits: push check, branch switch, cd, a lost receipt.
## Exit gate
Each changed sentence is compared with the code, the skills pass claude plugin validate, and the release is approved by the owner.

## Approval log

- 2026-12-25T16:26:45+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T16:53:56+0100 OWNER DECISIONS by dialog. Licence of the owner's own code: "MIT, copyright Emasoft (Recommended)", described there as: add the copyright line beside the original one and say that MIT covers the whole repository; the line of the original author and the note that the upstream tools keep their licences stay. GitHub issues of the public repository: "Switch them on", done on the same day; before that the order of 2026-12-13 to fix the open issues had nothing to act on, because issues were disabled.
- 2026-12-25T17:58:48+0100 — column → dev by main-agent@ub-mode-gates. a worker starts on it

## Files

- Only the worker of this card writes: README.md, gates.md, AGENTS.md, LICENSE, tests/README.md, skills/ub-mode/, skills/ub-gates/, skills/ub-setup/. The findings on tests/mod/README.md go to card 8SI0UT1D.
