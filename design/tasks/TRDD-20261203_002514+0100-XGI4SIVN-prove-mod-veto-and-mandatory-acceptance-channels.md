---
trdd-id: XGI4SIVN
title: Prove mod veto and mandatory acceptance channels
column: todo
status: tasked
created: 2026-12-03T00:25:14+0100
updated: 2026-12-03T00:25:14+0100
current-owner: user
created-by: user
task-type: spike
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:25:14+0100
---

# Prove mod veto and mandatory acceptance channels

## Goal
A disposable forced-red/forced-green spike proving, on the selected CLI/SDK host, that the mod loads and that red is blocked while green advances each authoritative sink exactly once.

## Layout
.claude-plugin/plugin.json, hooks/hooks.json with modules, hooks/register.ts, minimal launcher/controller stub. Not hot-loaded into the current session. Stub verdicts only, labeled as stubs.

## Requirements
- Mod runs classic.Stop + task guards; deny unchecked SubagentHandback in tool.call before execution; agent.report as delivery backstop where available.
- Compose with Agentlens (next(e) once), no duplicated measurement. Do not change permissions or raise continuation limits.
- Controlled client treats native stream/final text as draft. accepted_reply binds client/session, task, candidate fingerprint, current receipt, reply bytes. accepted_handback enforced independently before the parent sees anything. Broker task state authoritative. Replay protection, separate service identity.

## Exit gate
Native and controlled paths side by side: red blocked on normal mod path; broker rejects fake done, fake handback, fake completed task, promotion when mod absent/skipped/timed out/Stop cap. No raw result reaches the parent through native notifications, tools, or transcript reads in the enrolled host. Green advances each sink exactly once. Agentlens tested on both sides. If the host leaks an authoritative path or cannot enforce separation, STOP at the spike.

## Approval log

- 2026-12-03T00:25:14+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
