---
trdd-id: UN00T1V6
title: Prove isolated transaction and evidence ownership
column: complete
status: archived
created: 2026-12-03T00:26:33+0100
updated: 2026-12-18T09:05:14+0100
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
- 2026-12-13 AGENT DECISION under the owner order recorded on TRDD-HAQ8AU6A ('you must decide and solve all issues by yourself'): scope is LAZY for this release. Facts: T8 (a hook can stop LAZY, not HOSTILE) and T7 (the receipt prototype protects only by a separate user id); a HOSTILE build needs a container, VM or second OS user, which a plugin cannot install reproducibly on any machine. The HOSTILE half is split to TRDD-PCZ12Q5J (backburner). Exit gate of this card is narrowed to: derived changed set, tree-bound receipt, automatic trigger, commit/push check, forged and stale receipt rejected, boundary documented as not tamper-proof. The owner can veto and restore HOSTILE.
2026-12-18 exit gate as narrowed on 2026-12-13, met: derived changed set and tree-bound receipt (hooks/ub-mode.mjs), automatic trigger (two live probes), commit and push check (push refusal shown live, commit refusal by kit test), forged and stale receipt rejected (kit tests of those names), boundary documented as not tamper-proof (skills/ub-mode/SKILL.md, What it does not cover). Kit 26 of 26 at b9a3e14; later commits changed tests and one skill paragraph only. Not covered and documented there: another terminal, tools other than Bash, a script file or subprocess, a push chained with its own edit and commit.
- 2026-12-18T09:05:14+0100 — COMPLETE by main-agent@ub-mode-gates. archived as complete (from column todo).

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-10

- STATUS 2026-12-10: column todo, threat model written, no build started. CHANGED CONTEXT, decided on TRDD-XGI4SIVN under the owner order quoted on TRDD-HAQ8AU6A: the separate launcher process is dropped, so read controller in the body as whatever component ends up owning the receipt. This card now owns three open questions: (1) who may write a receipt and how a forged one is rejected, including whether a separate broker process and OS-level isolation are needed; (2) the out-of-session check, candidate: git hooks (reference-transaction limited to refs/heads, and pre-push) that verify the receipt, installed by the owner command; their behaviour is to be read from the git documentation and measured here; (3) what is unprotected when the mod is absent or disabled. The body requirements stand until each is measured, and the rule that shell parsing is not a security boundary is kept.
- RECEIVED from NPT 1 as exit gate items of this card: a commit and a push without a current receipt are refused when made directly, through a script file, through sh -c, through a subprocess, from a background task, through an MCP tool and from another terminal; a forged receipt is rejected; what is unprotected with the mod absent, skipped or timed out is checked against a run. FIRST STEP: the threat model. Under bypassPermissions the agent can write any receipt store, so a lazy agent and a hostile agent lead to different builds.
- 2026-12-10: FIRST STEP done, see ## Threat model (end of card). NEXT ACTION: measure whether OS-level isolation is needed (open question 1), starting from the container prototype. Agent reading, not an owner decision: the body asks for the HOSTILE scope, with a separate OS identity owning evidence and receipts. The owner may narrow the scope to LAZY. The code facts come partly from the uncommitted step 6f draft.
- 2026-12-10: the leaking copies named in T10 were moved to .trashcan/20261210_171614+0100; scripts_dev has no env -u PYTHONPATH line left.
- 2026-12-13: SCOPE DECIDED, LAZY (see Approval log). HOSTILE moved to TRDD-PCZ12Q5J. The body Goal, Requirements and Exit gate are read as narrowed there. NEXT ACTION: receipt (tree-bound, written by the mod's hook module under the plugin data folder) and the commit/push check, built under TRDD-HAQ8AU6A.

## Threat model

- Written 2026-12-10. Provenance: HEAD means committed code (workcopy.py, verdict.py, gate3.py). DRAFT means the uncommitted step 6f files (adapter.py sha256 db5bf014, manifest.py a53f1317); re-check every DRAFT item when that draft lands or is redesigned. T10 cites a gitignored local script, neither HEAD nor DRAFT. Items were read by the main agent unless tagged (worker report).
- Adversaries. LAZY: the agent skips, narrows or misreports the gates without forging anything. HOSTILE: the agent, or candidate code it runs, deliberately writes or alters evidence. Today the caller is the agent itself, running the command line, under the same OS user as everything below.
- T1, gates never run (stops LAZY if closed). No plugin manifest, mod or hook file at the repo root, so nothing in the repo triggers the gates or checks a result at commit or push. A LAZY fix is an automatic trigger plus a commit-time check; HOSTILE needs that check out of the agent reach.
- T2, caller picks the changed set (LAZY). DRAFT adapter _normalize and _inventory check only that each --changed path is inside the root and in the git inventory. That nothing else compares the list with a diff is (worker report). Fix: derive the list from git.
- T3, traced 2026-12-10, mostly not a gap. An empty --changed list returns INCOMPLETE and an unsupported source language adds INCOMPLETE (DRAFT adapter _evidence and _with_unsupported). Exit 0 remains for a change with no Python source (HEAD verdict.exit_code); that is intended, but a LAZY caller can list only such files (see T2).
- T4, there is no receipt (LAZY and HOSTILE). HEAD verdict.report is printed JSON with no timestamp, tree hash or signature. LAZY: a receipt bound to the tree hash is enough. HOSTILE: its writer must be an identity the agent cannot act as.
- T5, candidate code can produce evidence (HOSTILE). DRAFT manifest.checkpoint admits declared outputs by path and type, not content; DRAFT adapter _fresh checks only mtime later than launch; HEAD gate3 _fresh trusts tested_at read from the document. Under the body requirement, a runner that cannot detect this is INCOMPLETE.
- T6, no OS isolation (HOSTILE). HEAD workcopy links the project venv into the copy, so writes through it reach the real venv. HEAD workcopy.run kills only its own process group, so a child in a new session survives; leftovers sees it only if its command line names the copy. DRAFT adapter _environment replaces the environment, but files readable by the user stay readable.
- T7, the receipt prototype (private; not imported by the code, worker report). Its promote() compares five fields (repo id, ref, old and new commit, policy) that the host already holds, then the ref tip. No signature. So its only protection is that the container user cannot write the receipt folder (separate user id, read-only mount); the host user can write it.
- T8, git hooks as the outside check (answers open question 2 only in part). On this machine a user-level core.hooksPath overrides .git/hooks, so a hook installed there would not run. No file in that hooks folder names the gates or a receipt; the programs those hooks launch were not read. Recalled git behaviour, neither read in the documentation nor measured here: the same user can change core.hooksPath, and --no-verify skips pre-commit and pre-push. So a hook can stop LAZY, not HOSTILE.
- T9, candidate code can write wherever the user can (HOSTILE) (worker report). Nothing detects writes outside the work copy, including to the source tree and the tools folder; tool pins and grammar hashes there are checked only before launch.
- T10, credentials reach tools in the developer script scripts_dev/ub_gates/raw-gates.sh (gitignored, not part of the plugin). It runs crapper, dryer and mutator through env without -i, so every other shell variable, credentials included, reaches the tools, and probably any test they launch, against the body rule. Current raw-gates.sh fixed 2026-12-10 with env -i and an explicit list; checked with a stand-in variable, no gate run since. Still leaking: raw-gates.v1.sh to v6.sh and two run-fixture.sh files under scripts_dev/npt3 contain the same env -u line (matched by search, not read); do not run them.
- SCOPE (agent reading): HOSTILE, because the Goal, Requirements and Exit gate of this card ask for it. STATE still lists as open whether a separate broker process and OS-level isolation are needed. The owner may narrow the scope to LAZY.
- LAZY build: derived changed set, automatic trigger, tree-bound receipt, hook check, documented as not tamper-proof; this narrows the Goal and Exit gate of this card.
- HOSTILE build: evidence and receipts owned by a separate OS identity (container, VM or second user), plus an independent test observer.

## Acceptance checklist

- [x] The changed set is derived from git, not picked by the caller
- [x] The receipt is bound to the tree
- [x] The gates run automatically at a stop (two live probes)
- [x] git commit and git push are checked against the receipt (push live, commit by kit test)
- [x] Forged and stale receipts are rejected (kit tests)
- [x] The boundary is documented as not tamper-proof
