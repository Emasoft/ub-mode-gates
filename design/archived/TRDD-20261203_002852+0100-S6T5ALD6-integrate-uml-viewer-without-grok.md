---
trdd-id: S6T5ALD6
title: Integrate UML Viewer without Grok
column: cancelled
status: archived
created: 2026-12-03T00:28:52+0100
updated: 2026-12-22T22:59:24+0100
current-owner: user
created-by: user
task-type: feature
min-approval-requirement: none
assignee: main-agent@ub-mode-gates
mandate: true
mandated-by: user
approved: true
approval-judge: user
approval-datetime: 2026-12-03T00:28:52+0100
unblock-when: [decision: owner allows UML viewer windows for debugging]
review-after: 2027-01-18
pre-block-column: dev
---

# Integrate UML Viewer without Grok

## Goal
Fourth tool integration (not a gate): a UML Viewer path that never launches or contacts a Grok companion.

## Constraints
- Candidate pin ad6c36d964ef4dab07623ab98122d72010ecb5a6; no top-level LICENSE at that pin, so do not redistribute source. Use an independently obtained pinned checkout.
- src/uml_viewer/main/ir_generator.clj is the candidate companion-free IR generator: authorized policy, explicit output, no overwrite. Viewer reads Crapper and Mutator snapshots, not Dryer. Bind input to the expected metrics root (upstream can pick an ancestor with .metrics/).
- Ordinary launch starts a Grok tmux companion with --yolo --trust (Terminal via osascript on macOS). --restart attaches to an existing session. Upstream installer uses mutable master and mutates the project. Do not use those paths.
- Prefer a verified upstream viewer-only release; otherwise an original adapter on upstream document/rendering APIs with no Grok, tmux, mailbox or Terminal side effects. Launch only on explicit request. Java 21+ and Clojure CLI required.

## Exit gate
Pin and validate license boundary, IR, metrics joins, root and GUI prerequisites. Real GUI loads the diagram immediately and never launches, attaches, wakes or kills a companion on startup, reload, interaction or close. If no bounded safe GUI path works: report headless IR only if proven, keep four-tool acceptance blocked. Viewer never affects gate verdicts.

## Approval log

- 2026-12-03T00:28:52+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-13 PREREQUISITE CHECK (agent, read-only; no code built): the candidate repo unclebob/uml-viewer reports no license (GitHub license field empty; the card already says no top-level LICENSE at the pin), so its source cannot be redistributed in this plugin; java 23.0.1 is present but the Clojure CLI (clojure, clj) is not installed on this machine; the repo root holds .grok and a linux-install.sh, the paths the card forbids. No bounded safe GUI path has been shown to work, and no headless IR was produced, so by the card's own exit gate the four-tool acceptance stays blocked and the viewer is not part of the plugin. The README says so. Reopen only with a licensed viewer-only release or an owner-approved original adapter.
- 2026-12-18 AGENT DECISION under the owner orders: build it rather than drop it. Verified at the pin ad6c36d9: no LICENSE (source not redistributed; fetched at run time into the plugin data folder); core/start! calls open-in-terminal! (Grok --yolo --trust) unless --restart, and --restart attaches to a companion, so neither upstream launch path is allowed. Plan: an original viewer-only launcher on the upstream sketch/document APIs, the Clojure CLI installed into the plugin data folder (no system install), a user-invoked ub-uml skill, and proof by screenshot plus no new tmux session or grok process.
- 2026-12-18T09:05:45+0100 — column → dev by main-agent@ub-mode-gates.
2026-12-18 attempt (agent): a worker wrote setup_uml.py and viewer_only.clj. Both screenshots show a blank grey window, so no diagram was proven. The worker relaunched the window repeatedly while debugging, which disturbed the owner; it was stopped and its viewer process killed. No skill, no test, code unreviewed. Set aside uncommitted in scripts_dev/uml-wip. By the exit gate the viewer is not shipped and four-tool acceptance stays blocked. Resume needs the owner to allow viewer windows on screen while debugging.
- 2026-12-18T09:55:32+0100 — column → blocked by main-agent@ub-mode-gates.
- 2026-12-22T22:58:39+0100 OWNER DECISION, given in the question dialog. Question: what to do with this card, blocked since 2026-12-18. Answer, verbatim: 'Drop the viewer (Recommended)'. The option said: close the card as cancelled; the gates do not need the viewer, its source has no license so it cannot be shipped, and the README already says it is not included.
- 2026-12-22T22:59:24+0100 — CANCELLED by user. owner decision of 2026-12-22: drop the viewer.
