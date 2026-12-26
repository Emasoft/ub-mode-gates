---
trdd-id: 7UDOGD47
title: Runner faults of lower rank from the audit
column: backburner
status: tasked
created: 2026-12-25T16:26:54+0100
updated: 2026-12-26T05:01:09+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T16:26:54+0100
---

# Runner faults of lower rank from the audit

Source: the audit of the whole plugin on 2026-12-25 (owner: "audit the whole plugin and improve it. fan out subagents and parallelize."), ten areas and the closed cards, each finding checked by a second reader. The findings are leads: read the code before each change.
## Goal
For the next batch of preflight.py, workcopy.py and setup_tools.py: git setting core.excludesFile is ignored; a tool folder whose Python is gone cannot be repaired by /ub-setup; causes hidden for a broken .venv and for git failures. In the hooks, only when they change again: a waiting stop pays a full tool check each time; a receipt whose tree git has lost blocks for good.
- 2026-12-26T02:01:23+0100 ADDED: the comment above PLUGIN in scripts/ub_gates/setup_tools.py says 'every command'; it holds only for the commands that _run of that file starts. Correct it with the next change of the file, together with the checksum list.
- 2026-12-26T05:01:01+0100 ADDED from the draft of AOJL33CP, part 5: the text for a missing interpreter (preflight.py), and test_mod_rule.py does not compare GRANT_FLAGS of the mod with GRANTS of adapter.py.

## Approval log

- 2026-12-25T16:26:54+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
