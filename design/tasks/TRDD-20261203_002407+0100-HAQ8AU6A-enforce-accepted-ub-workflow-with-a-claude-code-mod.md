---
trdd-id: HAQ8AU6A
title: Enforce accepted UB workflow with a Claude Code mod
column: todo
status: tasked
created: 2026-12-03T00:24:07+0100
updated: 2026-12-03T17:48:37+0100
current-owner: user
created-by: user
task-type: feature
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:24:07+0100
npt: XGI4SIVN,UN00T1V6,18E5NBUL
eht: S6T5ALD6,C5JBSYY1
---

# Enforce accepted UB workflow with a Claude Code mod

## Goal
Make the ub-gates skill (Crapper <10, Dryer <0.8, Mutator zero surviving/uncovered) run automatically after every code change, with a red, missing, stale, skipped or failed check unable to advance accepted final replies, worker handbacks, tasks, or protected files/refs.

## Guarantee boundary
The guarantee is for a controlled client and protected destinations, not native Claude chat or a directly writable Git checkout. A native turn can end without acceptance. Do not enroll or market a client that treats native text, notifications or task state as accepted.

## Architecture (selected)
Mod (hooks: classic.Stop, classic.SubagentStop, classic.TaskCompleted, tool.call denial, agent.report backstop) + isolated edit transactions + broker-owned acceptance (accepted_reply / accepted_handback bound to fingerprint + receipt). First client: a local controlled launcher wrapping a documented Claude CLI/SDK host.
- 2026-12-03 NOTE, under test and not decided: an in-session hold with no separate launcher or broker (see the STATE block of TRDD-XGI4SIVN). The architecture above stays selected until the expert result is recorded there. If the in-session hold is proven, this section, the guarantee boundary and NPT 2 (TRDD-UN00T1V6) are rescoped in one edit.

## Scope owned here
Step 4 of the plan: wire verified mod + runner + controller into one local opt-in profile; controller checks stamps at each acceptance operation; factual closeout; fresh full-tree evidence before protected merge/release; /ub-mode enable|disable|status owner-only toggle (paused, not unenrolled) and skills/ub-mode/SKILL.md companion.

## Exit gate
Fresh client session with no slash commands: edit source and add focused test; red blocks all four sinks automatically, repair, green completes exactly once. Exercise test-only and documentation-only turns, PASS to changed-source invalidation, pre-push-only policy, unhealthy dependencies, interruptions, Stop cap, hook conflict, external-write canary, full-tree vs changed-target comparison, moved merge base, every native/alternate path, direct owner enable/disable/status, persistence, idempotency, invalid input, cross-worktree isolation, forged toggles, unavailable controller, managed-policy denial. Missing runtime proof is a blocker, not a pass.

## Approval log

- 2026-12-03T00:24:07+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03 OWNER ORDER, verbatim: 'you must decide and solve all issues by yourself. don't say that something is impossible, since anthropic docs for claude code says the opposite. and even in the rare cases when there is an issue, the mods can fix those issues (just ask the mods-expert-development-agent ).' Recorded by the agent.
