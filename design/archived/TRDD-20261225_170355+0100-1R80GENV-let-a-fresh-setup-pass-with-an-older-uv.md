---
trdd-id: 1R80GENV
title: Let a fresh setup pass with an older uv
column: complete
status: archived
created: 2026-12-25T17:03:55+0100
updated: 2026-12-26T01:54:24+0100
current-owner: main-agent@ub-mode-gates
created-by: main-agent@ub-mode-gates
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ub-mode-gates
approval-datetime: 2026-12-25T17:03:55+0100
implementation-commits: [28d7d85, f8f115a]
---

# Let a fresh setup pass with an older uv

## Goal
A first /ub-setup fails for good when uv is older: uv 0.7.12 puts _virtualenv.py and _virtualenv.pth into each new environment, no package RECORD lists them, and the preflight refuses the tool folder. uv 0.13.9 writes neither. Moving envs/ub away, the remedy that the message names, brings them back. Found on 2026-12-25 in the live run of /ub-setup for 0.4.2.
## Change
setup_tools.py, make_env: take these two files out of the environment that it builds, before the check. hooks/runner-sums.mjs is made again and also gets scripts/__init__.py, new in 0.4.2, which every start of the runner loads. The manual runner command in README.md and skills/ub-gates/SKILL.md starts in the plugin folder and no longer in /tmp, which others can write to.
## Exit gate
A test with both kinds of environment, a real build with each uv version into an empty folder, the sweep of setup_tools.py without a survivor, the release checks, and /ub-setup in a live session with the older uv.

## Approval log

- 2026-12-25T17:03:55+0100 — MANDATE issued by main-agent@ub-mode-gates (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T01:54:24+0100 — COMPLETE by main-agent@ub-mode-gates. released in 0.4.2 and installed.

## Progress

- 2026-12-25T17:25:02+0100 BUILT in 28d7d85 after a proposal and its review. REAL BUILDS from an empty folder pass with uv 0.7.12 and with 0.13.9; versions between them were not tried. RUNNING: the sweep of setup_tools.py and the release checks. LIVE NEXT: /ub-setup in the data folder where the build of the last probe had failed (repair), then from nothing. THE CONTENT OF 0.4.2 IS WIDER than what the owner approved (then: no gate or hook change), so it goes to the owner again before the push.
- 2026-12-25T17:58:24+0100 GATE 1 FAILED on 28d7d85: make_env had CRAP 10.0 and the rule is under 10; crapper exits 0 at exactly 10. Its sweep was clean (53 of 53 killed). f8f115a moves the loop into _site_without_stray and adds the missing test of a first setup; the sweep and the release checks run again on f8f115a.
- 2026-12-25T19:27:35+0100 f8f115a: worst CRAP 8.0, 53 of 53 mutants killed by a failing test, no duplicate, 24 of 24 release checks. FIRST SETUP into an empty folder with uv 0.7.12, by the start file of card SPF7NC18 in a scratch copy: passes with Python 3.13 and with the 3.9.6 of the Apple Command Line Tools; the package cache of uv was not emptied.
- 2026-12-26T01:38:18+0100 All exit gates but the approval of the release are met: tests with both kinds of environment, real builds with uv 0.7.12, 0.13.9 and 0.14.0 into empty folders, a clean sweep, the release checks, and /ub-setup live with the older uv, as a repair and as a first setup. Results: card SPF7NC18.

## Acceptance checklist

- [x] A test for an environment with the two files and for one that uv has just made.
- [x] Real builds into empty folders with uv 0.7.12, 0.13.9 and 0.14.0.
- [x] Sweep of setup_tools.py: 53 of 53 mutants killed. 25 of 25 release checks.
- [x] /ub-setup live with uv 0.7.12, as a repair and as a first setup.
- [x] Released in 0.4.2 = 16f9d88.
