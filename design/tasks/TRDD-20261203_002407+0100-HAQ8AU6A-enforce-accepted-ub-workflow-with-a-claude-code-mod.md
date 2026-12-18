---
trdd-id: HAQ8AU6A
title: Enforce accepted UB workflow with a Claude Code mod
column: todo
status: tasked
created: 2026-12-03T00:24:07+0100
updated: 2026-12-18T09:19:16+0100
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
- 2026-12-03 NOTE (closed by the DECIDED line below): an in-session hold with no separate launcher or broker (see the STATE block of TRDD-XGI4SIVN). The architecture above stays selected until the expert result is recorded there. If the in-session hold is proven, this section, the guarantee boundary and NPT 2 (TRDD-UN00T1V6) are rescoped in one edit.
- 2026-12-03 DECIDED (agent, under the owner order; details in the STATE block of TRDD-XGI4SIVN): the separate launcher process is dropped, because a mod lifted the block cap in session (spike 8c, headless; the main Stop also in a terminal TUI; Desktop and IDE unmeasured). Acceptance by receipt stays; where the receipt check for commit and push lives is a candidate (git hooks) owned by NPT 2. Whether a separate broker process and OS-level isolation are needed is open and stays with NPT 2 TRDD-UN00T1V6. The guarantee boundary is restated in the STATE block.

## Scope owned here
Step 4 of the plan: wire verified mod + runner + controller into one local opt-in profile; controller checks stamps at each acceptance operation; factual closeout; fresh full-tree evidence before protected merge/release; /ub-mode enable|disable|status owner-only toggle (paused, not unenrolled) and skills/ub-mode/SKILL.md companion.

## Exit gate
Fresh client session with no slash commands: edit source and add focused test; red blocks all four sinks automatically, repair, green completes exactly once. Exercise test-only and documentation-only turns, PASS to changed-source invalidation, pre-push-only policy, unhealthy dependencies, interruptions, Stop cap, hook conflict, external-write canary, full-tree vs changed-target comparison, moved merge base, every native/alternate path, direct owner enable/disable/status, persistence, idempotency, invalid input, cross-worktree isolation, forged toggles, unavailable controller, managed-policy denial. Missing runtime proof is a blocker, not a pass.

## Approval log

- 2026-12-03T00:24:07+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03 OWNER ORDER, verbatim: 'you must decide and solve all issues by yourself. don't say that something is impossible, since anthropic docs for claude code says the opposite. and even in the rare cases when there is an issue, the mods can fix those issues (just ask the mods-expert-development-agent ).' Recorded by the agent.
- 2026-12-13 OWNER ORDER, verbatim: 'resume the pending tasks and complete them all. complete all TRDDs and audit all functionalities and skills. ensure the skills are covering all functionalities, and are able to enable and disable them.  fix all open issues on the github repo. then publish and install the new version of the plugin on Emasoft/ub-mode-gates repo.' Recorded by the agent. This is the separate authorization that TRDD-C5JBSYY1 requires for push, release and install; scope of that authorization: the Emasoft/ub-mode-gates repo and this user's Claude install; no push to the upstream origin.
- 2026-12-18 BUILT and committed 5483bc1 (kit 25/25, node 28/28). Fixed before commit: commits made while the mode was OFF could be pushed after enable; with no usable receipt the check now also gates files in commits no remote-tracking branch has. LIVE PROBE (fresh terminal session, haiku, plugin from HEAD): enable ON with proven tools; a stop with a surviving mutant was BLOCKED (verdict FAIL, gate 3); after assertions were added the stop passed and wrote a receipt; status showed it current; disable then status showed OFF. NOT shown live yet: commit/push refusal (second probe running), disable releasing a held stop, Desktop and IDE.
2026-12-18 live probe 2 (haiku): git push refused with no receipt. The stop gated a commit made before enable on a clean tree, FAIL on a surviving mutant, then PASS after assertions were added. disable worked. It also showed a gap, fixed in b9a3e14: the receipt covers the work tree but a push sends commits, so a push is now refused while Python files differ from HEAD (shown by the test kit only, 26 of 26, not live).

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-03

- STATUS 2026-12-03: column todo; NPT 1 TRDD-XGI4SIVN is closed and archived (commit 71c0f91; red half shown once in headless bypass, green delivery unproven; see its STATE block); this card waits on NPT 3 TRDD-18E5NBUL, now in verify_assumptions, and on NPT 2 TRDD-UN00T1V6. No plugin code exists. CURRENT over the body: the separate launcher process is dropped for the headless host where the in-session hold was measured (the main Stop was also held in a terminal TUI probe; Desktop and IDE unmeasured); acceptance by receipt stays (the check for commit and push is a git hook candidate owned by NPT 2; task completion is a mod check); a broker process and OS-level isolation are undecided and stay with NPT 2 TRDD-UN00T1V6. GUARANTEE BOUNDARY, replacing the body text about a controlled client: the guarantee is for a session with the mod enabled; it does not cover the plugin disabled by the owner, a user interrupt, or a commit from another terminal, and no out-of-session check exists yet (see the BOUNDARY line of TRDD-XGI4SIVN). The owner order of 2026-12-03 is in the approval log.
- SUPERSEDED in the body: the controlled client sentence of the Guarantee boundary; the launcher as first client and broker-owned acceptance in Architecture; the controller in Scope owned here and in Exit gate (read it as the mod plus the git hooks, pending NPT 2). Candidate, not decided: the receipt check for commit and push in git hooks (reference-transaction limited to refs/heads, and pre-push), to be read from the git documentation and measured in NPT 2; shell command parsing is not the boundary.
- BUILD TESTS received from NPT 1 (not met there): task completion refused without a receipt; green delivers each sink exactly once in bypass and in auto, including auto after a denied handback; the review mod on both sides of the chain; the main turn when its own gate never turns green; whether the cap must be lifted at all (a block that asks for one tool call); the hold in a TUI with the main turn held until the subagent leaves background_tasks; Desktop and IDE sessions; an unchanged fingerprint passes with no block; a gate that runs for minutes. Also build tests: the RED verdict in auto mode headless; the give-up path for a subagent that returns inline as an Agent tool result; with the review mod loaded, no text of a held subagent is in the parent context; a guard on every other way to read the transcript of a held agent (the subagents folder path, globs, other tools; only Read and cat were tried in NPT 1). Accepted exposure: the red work is on disk, and the -p stream summary carries the last subagent text. CORRECTION to the archived TRDD-XGI4SIVN, which is frozen: its 8d history line lists run C records 0127, 0155 and 0213 as read by the main agent; record 0210 was read too, by one tldr read header in the session transcript for each of the four (a header shows the read command ran, not that the content was displayed), and pass 8 dropped it from the list.
- 2026-12-13 BUILD PLAN (agent, under the owner orders in the Approval log; scope LAZY per TRDD-UN00T1V6; the owner can veto). NPT 1 and NPT 3 are done enough to build on: the adapter at HEAD exits 0 for a PASS that rests on unverified kills (commit 4563ffd). WHAT THE MOD DOES. Default OFF per project. /ub-mode enable|disable|status is owner-typed only (the model cannot call it; a tool.call guard denies the model any write to the state and receipt files). When ON: at Stop, SubagentStop and TaskCompleted the hook module derives the changed Python files from git, and if no current receipt covers the exact tree it runs the adapter (python3 -m scripts.ub_gates.adapter --root <git root> --tools-root <tool env> --changed-from-git with the allow flags and --allow-mutation-sweep). Exit 0 writes a tree-bound receipt (sha256 of HEAD plus the tracked diff plus eligible untracked bytes, plus the report digest) under the plugin data folder and lets the stop through; exit 1 or 2 blocks with the compact reason from the report; a docs-only or no-Python change passes with a note. A tool.call guard refuses git commit and git push in a Bash call while ON and no current receipt exists (best effort, shell parsing is not a boundary; documented). DISABLE releases a held Stop. Gate runs are bounded by a timeout and one run at a time per project. FILES: the mod (mods dir per the mods docs), skills/ub-mode/SKILL.md (toggle companion, disable-model-invocation), skills/ub-setup/SKILL.md (fetch the pinned tools), tests under tests/mod. Tool fetch is scripts/ub_gates/setup_tools.py, owned by the main agent, not the mod builder. EXIT GATE for this build: a probe session with the plugin loaded shows red blocks, green releases exactly once, disable releases a held Stop, enable/status/disable persist and are idempotent, a forged or stale receipt is refused, an unavailable tool env is reported and never counted as a pass.
- 2026-12-18: supersedes the older lines above on build status. The mod is built (5483bc1, push guard b9a3e14), kit 26 of 26, two live probes. Remaining: NPT 18E5NBUL (mutant sweep), EHT S6T5ALD6 and C5JBSYY1. Load rule for the sweep: one job at a time (CURRENT 2026-12-12 on 18E5NBUL says load is far above the old 40 limit), so it starts when the viewer worker ends.
