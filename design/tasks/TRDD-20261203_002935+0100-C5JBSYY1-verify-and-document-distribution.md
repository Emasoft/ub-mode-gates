---
trdd-id: C5JBSYY1
title: Verify and document distribution
column: blocked
status: tasked
created: 2026-12-03T00:29:35+0100
updated: 2026-12-23T16:55:01+0100
current-owner: user
created-by: user
task-type: audit
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:29:35+0100
blocked-by: [18E5NBUL]
pre-block-column: todo
unblock-when: [trdd:18E5NBUL]
blocker-probe: git ls-files design
blocker-holds-if: not-match:archived/.*18E5NBUL
---

# Verify and document distribution

## Goal
Package, document and locally accept the plugin as an install reproducible outside this checkout.

## Scope
- Update skills/ub-gates/SKILL.md, README.md, tests/README.md. Preserve gates.md, MIT attribution, .DS_Store and .janitor state.
- Document supported host and trusted-runtime prerequisites, control boundaries, supported languages, failure semantics, and drafts vs accepted results.
- Keep generated state and private logs out of tracked output.
- Plugin validate, type-check the hooks, fresh load, real red/green canary.
- Report UBS and this repo's own UB results as permitted.
- No push/release/marketplace registration, user setting changes, or install into the current session without separate authorization.

## Exit gate
Install reproduces outside the checkout; every prior proof linked; unsupported platforms/hosts explicit. Parent cannot complete while an EHT or any hard enforcement path is unresolved.

## Approval log

- 2026-12-03T00:29:35+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-13 OWNER ORDER, verbatim: 'resume the pending tasks and complete them all. complete all TRDDs and audit all functionalities and skills. ensure the skills are covering all functionalities, and are able to enable and disable them.  fix all open issues on the github repo. then publish and install the new version of the plugin on Emasoft/ub-mode-gates repo.' Recorded by the agent. This is the separate authorization that TRDD-C5JBSYY1 requires for push, release and install; scope of that authorization: the Emasoft/ub-mode-gates repo and this user's Claude install; no push to the upstream origin.
- 2026-12-13 PROGRESS: scripts/ub_gates/setup_tools.py (commit 32cd06e) builds the pinned tool folder from tools/lock (hash-pinned wheels, pinned tool commits, prebuilt grammar with recorded hashes); live run into an empty folder gave ok:true, all three heads at their pins, and the adapter preflight accepted it. skills/ub-setup added, skills/ub-gates rewritten around the runner. .claude-plugin/marketplace.json (self-referential, source ./) added for the Emasoft/ub-mode-gates install. Supported platform: macOS on Apple silicon only; other platforms are refused before any fetch. Still open here: the mod and its skill (TRDD-HAQ8AU6A), plugin validate, fresh load, canary, README distribution section, publish and install.
2026-12-18 AGENT DECISION: before publishing, push from a new branch that omits commit c91acad (a worker report with harness notes, which belongs in reports_dev). feat/ub-mode-mod keeps its history unrewritten. A copy of the report is in reports_dev/sonnet-worker.
2026-12-18 published: Emasoft/ub-mode-gates main at 19edc77, installed 0.2.0. Live run 1 of the installed files (loaded as a plugin folder, probe session, haiku): enable ON, git push refused without a receipt, stop held on a surviving mutant, then PASS and receipt. Its tool folder and fixture .venv came from the checkout; no push after the PASS; user-level enablement and the plugin data folder not exercised. Setup script of the installed copy built a tool folder from empty outside the checkout (ok true).
2026-12-18 hooks type check (tsc --checkJs on the two .mjs files, no mods API types, so no host call is checked): passes with --strict false after fcaef52 (a comment-only type annotation, not in the published 0.2.0). With --noImplicitAny false it reports 20 possibly-undefined or possibly-null errors; agent reading: narrowing limits, not defects. Full strict mode also reports implicit-any errors, not reviewed. Gates on fcaef52: crapper exit 0 (worst 8.0), dryer no candidate, mutator 177 of 177 killed. claude plugin test not rerun for this comment-only commit. Second live run of the installed copy (fresh tool folder, own .venv, push after PASS): no report received.
2026-12-18 correction and follow-up: the second live run reported; its first setup step did not finish in 300 s and no transcript was written, so it tested nothing (load high). The gates on fcaef52 ran on a scratch copy; Gate 3 reran hooks/ub-mode.mjs only (ub-mode-logic.mjs unchanged since its 384/384 run). The 20 null-check errors: changesToGate and utf8 read, the flagged values are always defined.
2026-12-18 correction of the entry above: in the lost second live run the first prompt was typed but never submitted (no Bash call, no transcript), so the setup command never ran. The cause is unknown; high load is only a guess.
- 2026-12-18T21:01:55+0100 SKILL AUDIT (read the three SKILL.md files and the command handlers of hooks/ub-mode.mjs): ub-gates runs the gates, ub-mode-help documents enable, disable, status and matches enable/disable/statusReport, ub-setup builds and checks tools. Gap fixed: ub-setup did not say what to do when the lock refusal stays. ub-mode-help lists disable releasing a held stop as not shown live. STILL OWED here: a live in-session run of the installed 0.2.2 (none was run), including the plugin-data tool folder, user-level enablement and push after PASS.
- 2026-12-18T22:27:04+0100 the 2026-12-18 probe of installed 0.2.3 (launched about 22:13) never reported: treat it as lost, nothing shown by it. Still owed: live run of 0.2.3 with a changed README.md beside a Python file, a push before any receipt, the plugin-data tool folder and user-level enablement.
- 2026-12-18T22:31:59+0100 CORRECTION: the 0.2.3 probe was not lost; its report arrived later. Live in a fresh session with the installed 0.2.3 folder (haiku): enable ON with a proven tool folder; a change of calc.py plus test_calc.py ran the gates, PASS, receipt current; a chained add, commit and push was refused because Python files differed from HEAD, and nothing was committed or pushed. Not shown: a changed README.md, a red result, a successful push after commit, the plugin-data tool folder (tool folder was under /private/tmp; plugin loaded from a folder, inline data), user-level enablement.
- 2026-12-18T22:35:30+0100 still owed, omitted from the previous Not shown list: a push refused for lack of a receipt (the refusal seen was the differ-from-HEAD rule). Also owed before publishing e9fe460: claude plugin test and the three gates on hooks/ub-mode-logic.mjs.
- 2026-12-18T22:38:08+0100 e9fe460: claude plugin test 26 pass 0 fail and validate exit 0 on a clean copy. The three gates on hooks/ub-mode-logic.mjs are still owed.
- 2026-12-18T22:53:31+0100 a second probe of 0.2.3 (push without receipt, README.md change, commit then push) was launched about 22:36 and has not reported.
- 2026-12-18T23:06:02+0100 refusal check for the live run (read from installed 0.2.4 hooks, not seen live): edit a Python file by hand, ask only for a commit, expect 'ub-mode: git commit refused: no current gate receipt covers this work tree (<reason>)'. A chained commit and push draws a different refusal (Python files differ from HEAD) and proves nothing about receipts.
- 2026-12-18T23:57:34+0100 RESULT of the second 0.2.3 probe (launched about 22:36, before the 0.2.4 commit at 22:53; report arrived late; haiku, plugin loaded from a folder, tool folder under /private/tmp). SHOWN live: a push before any receipt was refused (no receipt yet); the gates then ran on the committed, unpushed state and passed; calc.py with test_calc.py and a new README.md passed the gates with a current receipt; ub-mode then let the commit and the push command run. NOT shown: a successful push (the step text the agent wrote ended with a stray ' .', so git failed with invalid refspec), a commit refused for lack of a receipt, a red result, the plugin-data tool folder, user-level enablement, any of this on 0.2.4. The third probe (installed 0.2.4, one.py moved away, then /ub-mode status; launched about 23:15) has not reported.
- 2026-12-19T00:05:20+0100 The third probe (installed 0.2.4, one.py moved away, then /ub-mode status) did not finish: the probe runner aborted it at its 600000 ms limit and gave no report. No probe folder or probe transcript folder was found afterwards. It shows nothing, so a removal through ub-mode is still only read from code. Not retried.
- 2026-12-19T00:05:52+0100 CORRECTION to the line above: the failure message names no probe. It may belong to the third probe or to the first one (launched about 22:13), which also never reported. Neither shows anything either way.
- 2026-12-19T00:56:00+0100 claude plugin validate on installed 0.2.4: passed, exit 0, one directory warning (no icon); a note says network.hosts is not declared. The directory's module rules, safety scan and policy review are not run by that command. Next: one live probe of 0.2.4 for a successful push and a commit refused without a receipt.
- 2026-12-19T06:57:47+0100 The planned live probe of 0.2.4 (successful push, commit refused without a receipt) did NOT run: a wait of six hours for a quiet time gave up. Both rows stay open.
- 2026-12-22T21:15:00+0100 DOCS AUDIT on 882a76b: README.md and the three SKILL.md files read whole against the commands and the runner. tests/README.md was out of date and is fixed (23bc39c). /ub-setup without the plugin prefix is valid: the Claude Code docs say the bare skill name works unless another command has it. Still owed: the live list in skills/ub-mode/SKILL.md after live session 6, and the open live rows on the new version.
- 2026-12-22T21:22:00+0100 DOCS AUDIT, correction: when the entry before this one was written, README lines 28 to 40 and the command handlers had not been read. Both are read now: enable, disable, status and accept-removed in hooks/ub-mode.mjs do what skills/ub-mode/SKILL.md says. Its live list is updated from live session 6. Live rows now shown on 0a23515 (loaded from a folder): commit refused without a receipt, successful push to a local remote. Still open: the plugin-data tool folder and user-level enablement.
- 2026-12-22T22:47:00+0100 PLAN for the two open live rows (plugin-data tool folder, user-level enablement): both are done once, on the installed new version, right after its release. Reason: user-level enablement needs the plugin installed, and the installed copy has its own data folder; a copy loaded from a folder uses another one (ub-mode-gates-inline), so doing the row there would not prove the installed case. The release waits for TRDD-18E5NBUL.
- 2026-12-23T06:11:12+0100 OPEN ROWS on the installed new version, PROVISIONAL until the list of open items of TRDD-18E5NBUL is checked: the typed /ub-setup command building the tool folder in the plugin data folder (until now only setup_tools was called directly, 2026-12-22); user-level enablement; /ub-mode enable with that folder; commit and push refused without a receipt and allowed with one; another hook plugin in the same hook chain, with no text of a held subagent reaching the main agent through it. They come from TRDD-18E5NBUL and TRDD-HAQ8AU6A and are done once, right after the release is installed.
- 2026-12-23T16:34:57+0100 — column → blocked. its open rows need the released version installed
