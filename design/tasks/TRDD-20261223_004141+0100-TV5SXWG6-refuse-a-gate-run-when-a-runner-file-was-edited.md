---
trdd-id: TV5SXWG6
title: Refuse a gate run when a runner file was edited
column: blocked
status: tasked
created: 2026-12-23T00:41:41+0100
updated: 2026-12-24T20:43:21+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: feature
min-approval-requirement: user
approved: true
approval-judge: user
approval-datetime: 2026-12-23T16:08:34+0100
assignee: main-agent@ub-mode-gates
blocked-by: [18E5NBUL]
pre-block-column: todo
unblock-when: [trdd:18E5NBUL]
blocker-probe: git ls-files design
blocker-holds-if: not-match:archived/.*18E5NBUL
---

# Refuse a gate run when a runner file was edited

## Goal
Build step 0a below, the checksum list, and nothing else: the mod carries the sha256 of every runner file and refuses to run the gates when one differs. Approved by the owner on 2026-12-23, to be built after the release of TRDD-18E5NBUL. Steps 0b, 1 and 3 were dropped in the same answer, step 2 is built (TRDD-HAQ8AU6A); their text stays as the record of the proposal.

## Source
The consultation recorded on TRDD-HAQ8AU6A (2026-12-23), asked for by the owner. The expert advises against porting the Python scripts and names these steps instead.

## Proposed steps, each its own change
1. Start the gate runner with process.open instead of process.run: expected, not proven, that it has no ten-minute cap and that /ub-mode disable ends it. Live tests L1 and L2.
2. Mark the report of a subagent whose gates were red as unverified, with an agent.report hook. Named already in the architecture of TRDD-HAQ8AU6A and never built. Live test L6.
3. Run the gate runner inside the session sandbox, only where that is switched on. Not shown: that pytest, the tool folder and the work copy work under its policy. Live tests L3 and L4.
- 0a, first in value: runner integrity. The Python runner is read from disk at every gate run and nothing guards it, so an agent that edits scripts/ub_gates in the plugin folder changes the next verdict, while the mod itself is loaded once per session. Proposed: the mod carries the sha256 of every runner file and refuses to run when one differs. Porting the scripts into the mod would narrow the same gap, at the cost of a rewrite. Limits of both: an edit between the check and the run, and an edited mod after a reload.
- 0b: the seal key made in the mod with crypto.getRandomValues instead of one python3 call.
- NOTES on 0a: it is the main agent's idea, not the expert's; the expert's remedy for edited plugin files is the organization-managed install, which the agent cannot edit. The checksum list would sit in the same plugin folder, so an agent that means to cheat can edit it too and wait for a reload: it stops a careless edit, not a deliberate one. COST: any change of the hook files needs both sweeps again (198 and 433 mutants, 31 and 71 minutes on 2026-12-22), the plugin kit and a live session.
- NOTE on step 2: not optional as this list reads. It is part of what TRDD-XGI4SIVN decided on 2026-12-03 and handed to TRDD-HAQ8AU6A, so it belongs there unless the owner narrows that card. NOTE on the organization-managed install, not included here: expected to stop an agent from editing or turning off the plugin, not tried (live test L8 of the report); a new session with --safe-mode escapes it, and forged evidence or receipts by the same OS user stay possible (TRDD-PCZ12Q5J).

## Not included
Porting the Python scripts. An organization-managed install, which changes the owner's setup and is a separate question.

## Exit gate
Only step 0a counts; the live tests L1 to L4 belong to the dropped steps. The three gates pass on the changed hook files, claude plugin test passes, and one live session shows the refusal.
- 0a: a changed runner file is refused at the next stop with its name, an unchanged one is not, and every release updates the list.

## Approval log
- 2026-12-23T00:47:20+0100 COMPLETED by the agent, still not approved. ORIGIN: the owner had been asked whether to create this card and had not answered; it was created after an automatic stop-hook message asked for the safest reversible step, and it is cancelled if the owner does not want it. It is a parent idea: once approved, each step becomes its own card. STEP 0, left out above: the seal key can be made in the mod with crypto.getRandomValues instead of one python3 call, the only conversion the expert recommends. EXPECTED, NOT PROVEN: that process.open has no ten-minute cap and that disable ends the whole run (step 1); that pytest, the tool folder and the work copy work under the sandbox policy (step 3), which also needs the session sandbox switched on and may leave the project's own environment writable. STEP 2 is not new: the architecture of TRDD-HAQ8AU6A already names agent.report as a backstop. NOT INCLUDED, more ideas of the report: a gate tool the agent can call in the middle of a turn (convenience, no gap closed); core.hooksPath set through the environment for commits in shell forms the parser misses (it replaces the owner's own git hooks unless they are chained, and --no-verify skips it).
- 2026-12-23T00:47:20+0100 LIVE TESTS named above, none run. L1: a child started with spawn or open runs longer than ten minutes and is not killed, and the waiting Stop hook does not fail. L2: close or signal ends the runner with its pytest children; no process is left. L3: with sandbox true the runner makes its copy under /private/tmp, reads the tool folder and runs pytest, and a test that writes to the plugin data folder is refused. L4: the default Bash sandbox refuses the agent a write to the plugin data folder. L6: a report rewritten in agent.report reaches the parent after a subagent stop that was let through unverified. Source: a private report, not in git.
- 2026-12-23T01:50:43+0100 STEP 2 (the mark on a red subagent's report) is built on TRDD-HAQ8AU6A, commit 238fd3a, under XGI4SIVN DECIDED (c) and the owner order of 2026-12-13; it is no longer part of this proposal. L6 was run with a probe plugin and passed, not yet with the real mod. Steps 1, 3, 0a and 0b still wait for the owner.
- 2026-12-23T08:46:34+0100 USER by dialog: offered "Checksum list first" against "Accept them (Recommended)" for the release and chose to accept the limits. So step 0a is no release condition; whether it is built later is still open.
- 2026-12-23T16:07:37+0100 USER by dialog: "Checksum list only (Recommended)". So step 0a is approved, to be built AFTER the release of TRDD-18E5NBUL; steps 0b, 1 and 3 are dropped. Told in the question: it catches a careless edit of the runner files, not a deliberate one. The other choices were to refuse all or to build all four.
- 2026-12-23T16:08:34+0100 — APPROVED by user (min-approval-requirement: user). USER by dialog, 2026-12-23: Checksum list only (Recommended); only step 0a, after the release.
- 2026-12-23T16:08:38+0100 — column → todo. waits for the release of TRDD-18E5NBUL
- 2026-12-23T16:15:59+0100 — column → blocked. waits for the release, which TRDD-18E5NBUL closes with

## Plan for step 0a

- 2026-12-24T20:31:03+0100 PLAN, written before the release and not built; it goes through a proposal and its review before any code. (1) New file hooks/runner-sums.mjs with one frozen object: file name to sha256, for every .py in scripts/ub_gates (14 on 15b4115) and nothing else. (2) ub-mode-logic.mjs: a pure function that takes the list and the texts read and returns one line per file that differs, is missing or cannot be read; sha256Hex is there already. (3) ub-mode.mjs: read the files with $.fs.read, and call the function in gateRun BEFORE checkTools, because the tool check itself starts scripts.ub_gates.setup_tools from the same folder; on a difference block with unavailableMessage and a remedy of its own: the owner updates or reinstalls the plugin. enable and status start the same tool check, so they get the same call before it and show the reason. A red result that is reused needs no check. (4) KEEPING THE LIST TRUE: a test in tests/ub_gates compares it with the files byte by byte and names what to change, so the suite before a push fails when a runner file changed and the list did not. (5) TESTS: same, changed, missing, unreadable, one name too many in the list; one hook test that no Python starts after a difference. (6) COST: both hook files change, so both sweeps again (222 and 472 mutants, about 2 h 10 min on 2026-12-24), plugin test, validate and one live session for the exit gate. TO MEASURE: the time that hashing takes per stop. NOT COVERED: a deliberate edit, of the list too (told to the owner in the dialog of 2026-12-23), and, not told yet, an edit between check and run, a new file beside the listed ones, and /ub-setup, which the agent runs itself; tell the owner with the proposal. BESIDE IT, only if the owner agrees: the text 'timed out after N seconds' does not name the program; it is in the same files and would share the sweeps.
- 2026-12-24T20:36:30+0100 ADDS TO THE PLAN of 20:31. EXACT BYTES, open: the plan hashes the text of $.fs.read, and the test hashes the bytes. By the mods docs an earlier mod can rewrite the answer of fs.read, and whether it keeps a byte order mark is not known. Preferred instead: one short 'python3 -I -c' call of the mod that prints the sha256 of each file, as KEY_ARGV does for the seal key; it loads nothing from the plugin folder. LINE ENDINGS: all 14 files have LF in git and in the work tree, and there is no .gitattributes, so a git that converts to CRLF would make every file differ and refuse every run; add '*.py text eol=lf' for that folder and try an installed copy. WORDING: 'before any Python starts' is too wide, because of the seal key; the rule is that no RUNNER FILE is started before the check, and the hook test asks for that.
- 2026-12-24T20:43:17+0100 CORRECTS THE PLAN of 20:36. WHY THE PYTHON CALL: only because it hashes the bytes of the file; it is no protection against another mod, which can rewrite process.run as well as fs.read by the same sentence of the docs. A FAILED CALL: python3 missing, an error, a time limit or an answer with a file too few blocks the stop, never passes; a time limit is reported like the one of the tool check, so it is tried again after the pause; one test for each. It is one more program start at each gate run, on machines where a start can hang; measure it. LINE ENDINGS: the rule reads 'scripts/ub_gates/*.py text eol=lf', for that folder only.
