---
trdd-id: FR8ARPPX
title: Correct the documents and the skills after the audit
column: dev
status: tasked
created: 2026-12-25T16:26:45+0100
updated: 2026-12-26T10:45:12+0100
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
- 2026-12-26T05:27:56+0100 — column → testing by main-agent@ub-mode-gates. done and checked, waits for the live session and the release
- 2026-12-26T05:45:35+0100 — column → dev by main-agent@ub-mode-gates. sentences written after the check still need a second reader

## Files

- Only the worker of this card writes: README.md, gates.md, AGENTS.md, LICENSE, tests/README.md, skills/ub-mode/, skills/ub-gates/, skills/ub-setup/. The findings on tests/mod/README.md go to card 8SI0UT1D.
- 2026-12-26T02:01:23+0100 ADDED for the main agent, after the worker: README.md and skills/ub-setup/SKILL.md say that python3 is looked up from the project folder, so a version manager can take the Python version that the project asks for (tried with mise).

## Progress

- 2026-12-26T04:28:37+0100 BUILT by a worker, checked by a second reader: five faults, all corrected (.venv in .gitignore, the block that no code change clears, the licence note, the wording on test_setup_skill.py, the root of the manual command). Also added: the choice of python3 in the ub-setup skill. LEFT: the release.
- 2026-12-26T05:27:37+0100 CHECKED against the text: each point of the section Change stands in README.md, gates.md, AGENTS.md or a skill; claude plugin validate passes. Waits for the release with the other cards.
- 2026-12-26T05:45:26+0100 CORRECTS the line before: that check was a search of README.md and the skills with 12 patterns only. The full report of the second reader has now been read: it held the pass rule in README.md, gates.md, AGENTS.md and the skill, the first-run rule and the limits against the code and found them right. Its wording points are corrected, but for one: that mutator prints no table when a file has no function is left out as self-evident. The version manager was tried: with the shims of mise on the PATH the project chooses python3, without them it does not. LEFT before the release: a second reader for every sentence written after 03:31 of this night, and the release.
- 2026-12-26T10:45:04+0100 SECOND READER for the sentences written after 03:31: 30 sentences held against the code, six faults (two real: a change of documents alone still needs green project tests; the names that make a file with a doctest a test file). Five corrected. NOT changed: the licence note says that uml-viewer keeps its own licence although it ships none; the owner decided that this note stays.
