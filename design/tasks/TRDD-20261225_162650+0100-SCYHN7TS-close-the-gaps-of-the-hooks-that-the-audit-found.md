---
trdd-id: SCYHN7TS
title: Close the gaps of the hooks that the audit found
column: dev
status: tasked
created: 2026-12-25T16:26:50+0100
updated: 2026-12-26T05:28:04+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T16:26:50+0100
---

# Close the gaps of the hooks that the audit found

Source: the audit of the whole plugin on 2026-12-25 (owner: "audit the whole plugin and improve it. fan out subagents and parallelize."), ten areas and the closed cards, each finding checked by a second reader. The findings are leads: read the code before each change.
## Goal
One batch for hooks/ub-mode.mjs and hooks/ub-mode-logic.mjs, so that each is swept once.
- 2026-12-26T05:01:01+0100 ADDED from the draft of AOJL33CP, part 5: a failing test is shown as the pytest header (the cut in the clean function of ub-mode-logic.mjs); a survivor report shows killed 0 (g3Lines and gateLines there); a red result that is kept after a setup problem. From the test fakes: the node fake passes a plain Error as next.error, the host passes kind and message.
## Change
(1) A stop after a cd out of the project passes unverified: judge by the project of the session. (2) The commit and push guard misses ordinary forms: git -C with a tilde or a variable, an apostrophe in a comment or a heredoc in front, timeout, if, while, until, env -u, nice -n. (3) Blocks whose cause is not the code say 'fix the code', and a failed preflight is kept as a red result. (4) A failing test is shown as the pytest header without its assertion. (5) The message on deleted test files loses its instructions when the list is long. (6) Error texts are dropped. (7) A stop held because the gate crashed arms no warning line, and the line says 'covers the work' too widely. (8) Small wording faults. OPEN LEADS to try in a scratch repository first: the copied git index can miss an edit of the same size in the same second; git add -A on an empty nested repository.
## Not included
Following cd inside one command and a rule for branch switches: both proposed fixes open new misses; the limits are documented instead.
## Exit gate
A test for each point, both mutation sweeps without a survivor, claude plugin test, a live session, and the release is approved by the owner.

## Approval log

- 2026-12-25T16:26:50+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T05:28:04+0100 — column → dev by main-agent@ub-mode-gates. workers draft the change in copies

## Files

- Will be changed: hooks/ub-mode.mjs, hooks/ub-mode-logic.mjs, tests/mod/. First drafts in copies under scripts_dev/hooks-try/ and design_dev/, then a proposal, then the change.
