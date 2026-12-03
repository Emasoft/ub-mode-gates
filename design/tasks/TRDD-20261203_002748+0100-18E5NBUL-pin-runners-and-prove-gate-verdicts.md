---
trdd-id: 18E5NBUL
title: Pin runners and prove gate verdicts
column: verify_assumptions
status: tasked
created: 2026-12-03T00:27:48+0100
updated: 2026-12-03T19:06:44+0100
current-owner: user
created-by: user
task-type: feature
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:27:48+0100
---

# Pin runners and prove gate verdicts

## Goal
Pin Crapper, Dryer and Mutator runtimes and prove PASS/FAIL/INCOMPLETE/NOT_APPLICABLE with live fixtures, including the negative cases.

## Pins (candidates, not proof)
- crapper fdd0c01387e4211c74b23c2cdd11c06d90883838
- dryer ad371d460854b937039410d2c3889a4da94a753a
- mutator 264dc965fa79b60942018143e7e323b517635a69
0BSD, Python >=3.11. Mutator resolves adjacent Crapper. Lock resolved dependencies incl. grammars. Store prepared tools outside the plugin install tree. No auto-install. Start with one verified Python adapter.

## Gate traps
- Crapper: make_entry rounds; use raw evidence; failed coverage can score low CRAP; _threshold_status rejects only >10.
- Dryer: exits 0 with warnings; compare exact score and complete inventory against the whole tree.
- Mutator: _finish ignores uncovered; _record omits skips; zero-site paths can return before baseline. Run only on an isolated copy.
- NOT_APPLICABLE requires positive scope evidence. Known violation stays FAIL. No self-waiver. Pre-push-only policy with unrun suite = INCOMPLETE.

## Exit gate
Fixtures: raw CRAP rounding to 10, failed coverage with low score, stale/forged coverage, partial scope, Dryer exactly 0.8 with exit 0, warnings with empty output, Mutator uncovered with exit 0, skipped baseline, no-site baseline failure, known kill and survivor, missing dependencies. Runtime must prove a true green path before integration.

## Approval log

- 2026-12-03T00:27:48+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03T19:06:44+0100 — column → verify_assumptions by main-agent@ub-mode-gates. Pulled after NPT 1 closed; the three tool repositories are cloned into the gitignored tools_dev folder and their pins and behaviour are being checked.
