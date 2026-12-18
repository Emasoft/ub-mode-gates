---
name: ub-mode-help
description: >
  Explains the /ub-mode switch that makes the UB gates (crapper, dryer,
  mutator) run by themselves at every stop in this project, and how to turn
  it on, off or check it. Use when the user asks "turn on ub mode", "make the
  gates automatic", "ub-mode status", "why was my stop blocked by ub-mode", or
  "turn the automatic gates off". The model never toggles it: only the person
  at the terminal does, by typing the command.
disable-model-invocation: true
---

# ub-mode

`/ub-mode` is a slash command of the ub-mode-gates mod. It is OFF in every
project until you turn it on, and it stays as you set it, per project, across
sessions.

This skill (`/ub-mode-help`) only explains the switch; its command name differs
from the switch on purpose, so that `/ub-mode` reaches the mod. It changes
nothing: type the command yourself at the prompt. A request to toggle that does
not come from your own Enter at the terminal (a `-p` run, another plugin, the
model) is refused.

## Commands

| Type | What it does |
| --- | --- |
| `/ub-mode enable` | Turns the automatic gates on for the git repository of this session. Running it again changes nothing, but clears a cached red result so the next stop reruns the gates. |
| `/ub-mode enable /abs/tool/folder` | Same, with the tool folder to use for this project (one absolute path, no spaces). |
| `/ub-mode disable` | Turns it off. A stop that a gate run is holding is let go at once and that run's result is dropped. |
| `/ub-mode status` (or `/ub-mode`) | Prints the mode, the tool folder and whether it is the proven one, the receipt for the current work tree, and any run in progress. |

Anything else prints the usage line and changes nothing.

## What happens while it is ON

- **At every stop, subagent stop and task completion**, the mod checks the
  whole work tree (tracked and untracked files, not ignored ones). If a
  receipt already covers that exact tree, the stop goes through with no run.
  Otherwise:
  - no change at all, or no Python file changed: the stop goes through and a
    receipt is written (non-Python source, such as TypeScript, is named in a
    note as not gated, because the runner has no gates for it yet);
  - Python files changed: the gate runner (`scripts.ub_gates.adapter`, all
    three gates, mutation sweep included) runs on them. PASS writes a receipt
    and lets the stop through. FAIL or INCOMPLETE blocks the stop and hands the
    reasons to the model, which must fix the code and stop again.
- **A tree the gates cannot check is never a pass**: a missing or unproven tool
  folder, a runner crash, a run over 10 minutes, or a report whose exit code
  disagrees with its verdict blocks the stop and writes no receipt.
- **A red tree that does not change** is not rerun: the stop is blocked with the
  last result. After three blocks on the same unchanged tree a stop (not a task
  completion) is let through, marked NOT verified, with no receipt.
- **A subagent that changed nothing** (same tree at its start and its stop) is
  not held.
- **`git commit` and `git push`** in a Bash call are refused while no receipt
  covers the current tree. A commit of a green tree keeps its receipt, so the
  push after it is allowed. A push is also refused while Python files differ
  from HEAD, because the commits would not be the gated work tree.
- **One run at a time per project**, across sessions. A stop that finds a run in
  progress is blocked and told to wait.
- **The state folder is off limits to the model**: any tool call that names it
  is refused, whether the mode is on or off.

## The tool folder

The gates need the pinned tool folder that the `ub-setup` skill builds. The mod
looks for it in this order: the folder given to `/ub-mode enable`, the
`UB_GATES_TOOLS` environment variable, then `${CLAUDE_PLUGIN_DATA}/tools`.
`/ub-mode status` says whether it is the proven one. The gate runner runs with
that folder's own pinned interpreter (`envs/ub/bin/python`), not the first
`python3` on the PATH. The tool folder check and the seal key use the `python3`
on the PATH, since the pinned interpreter is one of the things the check proves.

A whole gate run is stopped after 10 minutes and then counts as not verified.
The mutation sweep is one step and gets up to 9 of those minutes.

The project itself needs a Python interpreter with pytest at `.venv` (what the
runner's preflight looks for); without it the gates report INCOMPLETE.

## Where the state lives

Under `${CLAUDE_PLUGIN_DATA}/ub-mode/`: a seal key, and per project
(`projects/<id>/`) the toggle state, the receipt, the run lock and the last
gate report. The state and the receipt are sealed with the key: a file not
written by the mod is refused. A state file that cannot be trusted counts as
ON; type `/ub-mode enable` or `/ub-mode disable` to rewrite it.

## What it does not cover

This is a hold for an agent that skips the gates, not a security boundary.
It does not cover: the plugin or its mods turned off, a user interrupt (no stop
fires, so no receipt is written), a commit or push from another terminal or
through a tool other than Bash (the Monitor tool or an MCP server), or one made through
a form the shell parser misses (a script file, `sh -c`, a subprocess). The
`git commit` and `git push` check reads the command text and is best effort. An
edit and a commit chained in one command pass that check,
but the next stop gates every file changed since the last receipt. A push
chained into that same command (edit, commit and push) goes out before any
stop, so it is not covered.

A red stop is not held forever: after 3 blocks on an unchanged tree, a stop or
subagent stop is let through, marked unverified. No receipt is written, so
`git commit` and `git push` stay refused. A task completion is never let through.

The receipt covers what changed while the mode was ON, plus, when there is no
usable receipt (the first stop after you turn it on, or a receipt the mod
refuses), every file changed in commits that no remote-tracking branch has. In
a repository with no remote-tracking branch, commits made while it was OFF are
not checked.

Each git work tree is its own project: a linked worktree (`git worktree add`)
starts OFF even when its main checkout is ON. A guard on Bash tool calls was
reported to break worktree subagents (anthropics/claude-code issue 92533); that
is not tested with this mod.

Shown in a live terminal session (2026-12-18): enable; a red stop blocked on a
surviving mutant and released once a test killed it; `git push` refused without
a receipt; a commit made before enable gated at the first stop; status and
disable. Not shown live: disable releasing a held stop, the push refusal for
uncommitted gated files (test kit only), the Desktop app and IDE extensions.

## Troubleshooting

- `/ub-mode` is not found: the mod did not load. Run `/plugin` and check that
  ub-mode-gates is enabled and shows a mod.
- Every stop is blocked with "could not run": run `/ub-mode status`, then build
  or repair the tool folder with the `ub-setup` skill.
- The seal key file is damaged: `/ub-mode enable` reports it with its path.
  Remove that file from a terminal and type `/ub-mode enable` again.
