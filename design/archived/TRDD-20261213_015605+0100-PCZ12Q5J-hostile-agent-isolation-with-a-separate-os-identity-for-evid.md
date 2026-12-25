---
trdd-id: PCZ12Q5J
title: Hostile agent isolation with a separate OS identity for evidence and receipts
column: cancelled
status: archived
created: 2026-12-13T01:56:05+0100
updated: 2026-12-23T16:07:42+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: security
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-13T01:56:05+0100
---

# Hostile agent isolation with a separate OS identity for evidence and receipts

Split out of TRDD-UN00T1V6 on 2026-12-13. The HOSTILE half of the threat model (T5, T6, T7, T9): an agent or candidate code that deliberately writes or alters evidence or receipts. Needs a separate OS identity (container, VM or second user) owning evidence and receipts, an independent test observer, and write-escape detection. Not buildable as a reproducible plugin install on any machine; deferred until the owner asks for it. The LAZY build (derived changed set, automatic trigger, tree-bound receipt, hook check) is owned by TRDD-UN00T1V6 and documented as not tamper-proof.

## Approval log

- 2026-12-13T01:56:05+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-23T16:07:37+0100 USER by dialog: "Cancel it (Recommended)". The other choices were to keep it for later or to build it. The limit stays documented (the plugin is not tamper-proof); the owner can order it again.
- 2026-12-23T16:07:42+0100 — CANCELLED by user. USER by dialog, 2026-12-23: Cancel it (Recommended).
