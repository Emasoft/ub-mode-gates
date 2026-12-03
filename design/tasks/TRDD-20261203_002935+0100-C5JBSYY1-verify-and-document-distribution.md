---
trdd-id: C5JBSYY1
title: Verify and document distribution
column: todo
status: tasked
created: 2026-12-03T00:29:35+0100
updated: 2026-12-03T00:29:35+0100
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
