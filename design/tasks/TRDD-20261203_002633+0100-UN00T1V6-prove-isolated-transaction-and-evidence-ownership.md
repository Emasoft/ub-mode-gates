---
trdd-id: UN00T1V6
title: Prove isolated transaction and evidence ownership
column: todo
status: tasked
created: 2026-12-03T00:26:33+0100
updated: 2026-12-03T18:54:54+0100
current-owner: user
created-by: user
task-type: security
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:26:33+0100
---

# Prove isolated transaction and evidence ownership

## Goal
Prove that agent and test workers cannot alter protected sinks, and that only controller-owned evidence can accept a candidate.

## Requirements
- One protected edit transaction = one edit or a bounded coordinated batch (source + follow-up test). Batch closes on submit or on the next operation outside it. File/time cap. Sealing is immutable; writes rejected while pending. Red opens a repair transaction only.
- First prototype one local platform with real OS/VM isolation. Workers get separate draft and test roots; no protected worktree/index/refs/controller-state/evidence writes; no publication credentials.
- Controller snapshots immutably (index/base, tracked and eligible untracked bytes, tests, config, tool/policy versions, resolved env). Checks exact expected base under a lock. Invalidates on external edit, ref/base change, policy drift, active writer. No shell parsing, cwd, or child process as a security boundary.
- Evidence under trusted controller identity, inaccessible to candidate code. Candidate stdout, project-written coverage, exit strings, caches alone are not evidence. Independent test invocation/observer where feasible. Sandboxed Git tree does not make in-process coverage trustworthy. If a supported runner cannot detect forged evidence under the declared model, mark the adapter INCOMPLETE and do not enroll it. Model-service and Git credentials not inherited by test children.

## Exit gate
Direct edits, shell/background descendants, native agents/tools, absent or disabled mod cannot alter any protected sink. Reject forged coverage/mutation results/receipts, including current-looking ones. Test symlinks, nested repos, submodules, extra worktrees, cwd changes, spaces/option-like filenames, dirty baseline, rename/delete, mid-run writes, crash, concurrent candidates, stale acceptance, rollback without data loss. No writes escape, no child processes remain. Aggregate 4 GB ceiling and a lower default budget. An unfaithful snapshot is rejected, not trimmed.

## Approval log

- 2026-12-03T00:26:33+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-03

- STATUS 2026-12-03: column todo, not started. CHANGED CONTEXT, decided on TRDD-XGI4SIVN under the owner order quoted on TRDD-HAQ8AU6A: the separate launcher process is dropped, so read controller in the body as whatever component ends up owning the receipt. This card now owns three open questions: (1) who may write a receipt and how a forged one is rejected, including whether a separate broker process and OS-level isolation are needed; (2) the out-of-session check, candidate: git hooks (reference-transaction limited to refs/heads, and pre-push) that verify the receipt, installed by the owner command; their behaviour is to be read from the git documentation and measured here; (3) what is unprotected when the mod is absent or disabled. The body requirements stand until each is measured, and the rule that shell parsing is not a security boundary is kept.
- RECEIVED from NPT 1 as exit gate items of this card: a commit and a push without a current receipt are refused when made directly, through a script file, through sh -c, through a subprocess, from a background task, through an MCP tool and from another terminal; a forged receipt is rejected; what is unprotected with the mod absent, skipped or timed out is checked against a run. FIRST STEP: the threat model. Under bypassPermissions the agent can write any receipt store, so a lazy agent and a hostile agent lead to different builds.
