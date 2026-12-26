---
trdd-id: SPF7NC18
title: Set up the tools from the plugin and not from the project folder
column: complete
status: archived
created: 2026-12-25T16:26:43+0100
updated: 2026-12-26T01:54:21+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T16:26:43+0100
implementation-commits: [1506715, f897428, e8c4b4d, f47a1b1]
---

# Set up the tools from the plugin and not from the project folder

Source: the audit of the whole plugin on 2026-12-25 (owner: "audit the whole plugin and improve it. fan out subagents and parallelize."), ten areas and the closed cards, each finding checked by a second reader. The findings are leads: read the code before each change.
## Goal
/ub-setup and its check run python3 -m scripts.ub_gates.setup_tools with the plugin on PYTHONPATH, but -m puts the current folder first, so a project with its own scripts/ub_gates package runs that code instead. Rated high by the audit; done first on the judgement of the main agent, because the code of any project can run.
## Change
skills/ub-setup/SKILL.md only: start both steps from the plugin folder in a subshell, and fit allowed-tools to it. The mod itself starts its calls in the plugin folder already.
## Exit gate
A project with a package of that name no longer supplies the code (tried by hand), /ub-setup works once in a live session, and the release is approved by the owner.

## Approval log

- 2026-12-25T16:26:43+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T16:45:28+0100 — column → dev by main-agent@ub-mode-gates. proposal reviewed; done first and alone, because it is public and needs no sweep
- 2026-12-25T16:53:56+0100 THE OWNER'S WORD, given in a dialog, on releasing 0.4.2 now, before the larger improvements (push to main of Emasoft/ub-mode-gates and update of the installed plugin, only if the release checks and a live run of /ub-setup pass; the six new cards become public): "Release and install (Recommended)".
- 2026-12-26T01:39:40+0100 THE OWNER'S WORD, given in a dialog that named the wider content (setup script, checksum list, start file, manual command, tests) and the limit on the Python version: push 0.4.2 to main of Emasoft/ub-mode-gates and update the installed plugin: "Release and install (Recommended)".
- 2026-12-26T01:54:21+0100 — COMPLETE by main-agent@ub-mode-gates. released in 0.4.2 and installed.

## Progress

- 2026-12-25T16:45:35+0100 REPRODUCED on the released 0.4.1: a project with its own scripts/ub_gates/setup_tools.py had that file run by the command of the skill; an installed package named scripts wins as well, also from the plugin folder. FIX: both commands run in a subshell from the plugin folder with -B, and scripts/__init__.py makes the plugin's folder a regular package. tests/ub_gates/test_setup_skill.py runs the command of the skill from such a project; it fails with either half missing. THE MOD ITSELF was not open to the first case: the tool check and the runner start in the plugin folder, the key call and the checksum call use python3 -I, which ignores the project folder. It was open to an installed package named scripts, closed by the package file.
- 2026-12-25T17:03:52+0100 NOT PUSHED: the live run of /ub-setup (auto mode, a hostile project) ran the code of the plugin, so this fix holds, but the build failed for another reason, see the card 'Let a fresh setup pass with an older uv'. Both go out as 0.4.2. CORRECTS the section Change: scripts/__init__.py and a test belong to the fix too. The second way in, another package named scripts, was found by the audit. Whether /ub-setup asks for permission in the default mode is not tried.
- 2026-12-25T19:08:24+0100 DEFAULT PERMISSION MODE tried live on f8f115a, headless, in a hostile project: refused, 'A group of commands in parentheses or braces can't be checked before it runs'. The two commands tried were altered by the model (an echo added; the parentheses taken off), so the exact command of the skill was not seen refused; the text of the refusal holds for every group. A plain command, python3 -I with a start file, ran without a question from a scratch copy, did not run the code of the project and repaired the broken folder. NEW DESIGN after a proposal and its review: scripts/ub_gates/start_setup.py, named with the exact --root in allowed-tools; one test runs the command of the skill, one the command of the mod (it guards scripts/__init__.py), one the start file in the test process. Written after the workers on the documents and the test fakes have finished.
- 2026-12-25T19:27:35+0100 THE NEW DESIGN IN A SCRATCH COPY, headless session, default mode: both commands of the skill ran without a question, the code of the project did not run, the check ended with exit 0. For this run the fault was put back by hand (two empty files with the names that the older uv writes); the run before it, with an earlier name of the start file, repaired the folder that had really failed. Five faults put into copies are each seen by a test. NOT TRIED: an interactive session in default mode. OPEN: a control run without allowed-tools, because another plugin could have allowed the command.
- 2026-12-26T01:15:40+0100 CONTROL RUN: the same skill without its allowed-tools line, in the same headless session, was refused ('This command requires approval'), so that line is what allows the two commands. BUILT in f897428: start_setup.py, one plain command. Gates on it: no duplicate; it has no function and no mutation site, so gates 1 and 3 have nothing to judge, and the proof is five faults put in by hand, each seen by a test. 25 of 25 release checks passed on f897428, and so did a setup with a fresh home folder and an empty package cache, with uv 0.7.12 and with 0.14.0. A FAULT OF f897428, found by the review: python3 -I keeps the modules of the project out, but uv then started in the project folder and read its uv.toml; a project could change or end the setup (reproduced). The form before it had started uv in the plugin folder. FIXED in e8c4b4d: every command of the setup starts in the plugin folder, with a test; tried with a hostile uv.toml and both uv versions. LIMIT: python3 itself is still chosen in the project folder, so a version manager such as pyenv follows the .python-version of the project; not tried. RUNNING: sweep, release checks and a live first setup on e8c4b4d.
- 2026-12-26T01:38:18+0100 RESULTS on f47a1b1: worst CRAP 8.0, no duplicate, 53 of 53 mutants killed by a failing test with every control run passed, 25 of 25 release checks. The first sweep, on e8c4b4d, had ended before its first mutant because of the new test; f47a1b1 corrects that test. LIVE FIRST SETUP of e8c4b4d (only a test differs in f47a1b1), headless, default mode, empty data folder, uv 0.7.12, a project with its own scripts package and a uv.toml that refuses every uv: passed without a question. The plugin ran under a test name to get the empty folder. With cwd=PLUGIN taken out in a copy, the new test fails. NARROWER THAN WRITTEN ABOVE: only the commands of _run in setup_tools.py start in the plugin folder, uv among them; the checks of preflight.py start in the current folder, git with its folder named and python with -I. LIMIT, a step back from the form with parentheses: python3 is chosen in the project folder; tried with mise, a project that asks for Python 3.9 gets that one, and the setup has passed with 3.9.6.

## Acceptance checklist

- [x] A package of the project named scripts no longer supplies the code of /ub-setup, and a uv.toml of the project has no effect (tests, and by hand).
- [x] /ub-setup works in a live session, headless, in the default permission mode, as a repair and as a first setup. An interactive session was not tried.
- [x] The release was approved by the owner and is public: 0.4.2 = 16f9d88. The installed files are the same.
