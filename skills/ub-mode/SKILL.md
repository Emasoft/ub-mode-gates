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
| `/ub-mode enable /abs/tool/folder` | Same, with the tool folder to use for this project (one absolute path, no spaces). A later plain `enable`, or a `disable`, keeps this folder. |
| `/ub-mode disable` | Turns it off. A stop that a gate run is holding is let go at once and that run's result is dropped. |
| `/ub-mode status` (or `/ub-mode`) | Prints the mode, the tool folder and whether it is the proven one, the receipt for the current work tree, and any run in progress. |
| `/ub-mode accept-removed <path>` | Accepts that one removed test file may go (path from the project root, spaces allowed). Everything else is still gated, and the next stop reruns the gates. Any other removed file needs no acceptance and is answered so. |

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
    reasons to the model, which fixes what is wrong in the code or the tests and
    stops again. When no code change can clear the block, it should tell you.
  - Python files removed: they are gated as well, even when nothing else
    changed. A removed test file blocks the stop until it is back or you type
    `/ub-mode accept-removed <path>`; a renamed one counts as removed under its
    old name, and so does one that a `git pull` took away. The acceptance holds
    for that path and that content only. Removed code is checked by running the
    tests that are left. Two cases stay blocked, and no acceptance clears them:
    a removed Python file beside a changed file of another language (as for a
    changed Python file), and removed code in a project that has no tests.
    To clear the first, gate and commit one of the two changes alone in the work
    tree, then make the other; to clear the second, add a test. `/ub-mode disable`
    only pauses the block: the same change is gated again after the next enable.
    When both changes are already committed (a `git pull`, or commits made while
    ub-mode was off), nothing clears the first case: work with ub-mode off there.
- **A tree the gates cannot check is never a pass**: a missing or unproven tool
  folder, a runner crash, a run over 10 minutes, or a report whose exit code
  disagrees with its verdict blocks the stop and writes no receipt.
- **A red tree that does not change** is not rerun: the stop is blocked with the
  last result. A repair in something that git ignores or outside the project (the
  `.venv`, the tool folder) leaves the tree as it is: type `/ub-mode enable` after
  it. After three blocks of the same agent on the same unchanged tree its
  stop (not a task completion) is let through, marked NOT verified, with no
  receipt. Each agent has its own three. Three kinds of block are counted apart (a
  run that could not give a result, a removed test file, a red result), so one agent
  gets at most nine on one tree. Blocked task completions use up none of them, and a
  task completion is never let through. The counts start again when the tree changes,
  with `/ub-mode enable`, `disable` or `accept-removed`, in a new session or after a
  plugin reload, and, for the main agent, with a prompt of a person: typed here, by
  Remote Control, from Slack or another channel, through the SDK (`claude -p`), by a
  click in the interface, or one whose sender Claude Code cannot name (its own marked
  notices do not count). A background task, a scheduled prompt, `/loop`, another
  session or a plugin (even one that submits a text as yours) does not start them
  again: an unattended main agent hears of the same red tree three times per kind of
  block, and then only the session log says so. Never counted, so blocked every time,
  up to the limit Claude Code sets itself: a gate run in progress, and a check that
  itself failed.
- **A check before the gates that ran out of time** (60 seconds each; 20 for the
  comparison of the runner and lock files with the release) judges nothing.
  The block says so and asks for `sleep 100`, and the next stop after that pause runs
  the gates again on the same tree. It counts as a run that could not give a result.
  The check of the tool folder has the same limit, but its result is never kept: every
  stop repeats it at once. `/ub-mode status` then calls the folder "not
  checked". The mod also stops the whole tool check after 2 minutes; the folder is then
  called not proven, with the reason `the tool check could not run`. Only these checks are
  tried again: a time limit of the project tests or
  of the mutation sweep is a kept result like any other. Its block asks the agent to
  tell you and not to weaken a test; `/ub-mode enable` lets the next stop try again.
- **A helper of Claude Code or of another plugin** (a side question to the model, a
  prompt suggestion) is never held: it stops like a subagent, but with an empty agent
  type. In a session started with `--agent` it carries the name of that agent, and is
  held like a subagent.
- **A subagent that changed nothing** (same tree at its start and its stop) is
  not held. One that Claude Code resumes, by a message or because its background
  command ended, keeps its first start until a stop of it has passed: a red change
  from before does not count as nothing, and its next report is marked again. This
  holds for one that was stopped before its first stop too, even when someone else
  changed the project meanwhile, because nobody can say who did.
- **`git commit` and `git push`** in a Bash call are refused while no receipt
  covers the current tree. A commit of a green tree keeps its receipt, so the
  push after it is allowed. A push is also refused while Python files differ
  from HEAD, because the commits would not be the gated work tree. A pass does
  not wake the agent: a refused commit is made only when the agent runs it again.
- **To fingerprint the work tree** the mod runs `git add -A` on a temporary index.
  The real index is not touched, but git stores a copy of each untracked file that
  it does not ignore in `.git/objects`, where it stays until git prunes it. This
  also happens at `/ub-mode status` when the mode is OFF. Add large or secret files
  to `.gitignore`.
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

The project itself needs a `.venv` with pytest and coverage (what the
runner's preflight looks for); without them the gates report INCOMPLETE.

## Where the state lives

Under `${CLAUDE_PLUGIN_DATA}/ub-mode/`: a seal key, and per project
(`projects/<id>/`) the toggle state, the receipt, the accepted removals, the run lock and the last
gate report. The state and the receipt are sealed with the key: a file not
written by the mod is refused. A state file that cannot be trusted counts as
ON; type `/ub-mode enable` or `/ub-mode disable` to rewrite it.

## What it does not cover

It judges the files that changed, not the whole project, and it has one policy: every
stop. There is no setting that checks only pushes. An organization can force the plugin
on, not the mode; with `allowManagedHooksOnly` or `allowManagedModsOnly` in its managed
settings it can also keep the mod from loading, and then nothing is checked.

A repository with a Python package in a subfolder that has its own `pyproject.toml` is not
supported: a change to that package is never PASS, so its stops are held and then let
through unverified, and commits stay refused. The same holds for every change in a project
with a git submodule or another repository inside it, a link that leads out of it or has an
absolute target, or more than 200 MiB of files. Leave the mode off there. A folder that git
ignores does not count: with `.claude/worktrees/` in `.gitignore`, the worktrees of subagents
do not get in the way.

The tests have to import the project from its own folder. With the code in `src`, install it
editable in its `.venv` (as `uv sync` does) or set `pythonpath = ["src"]` for pytest; with a
normal install gate 3 fails although the tests are good. The README of this plugin lists the
other limits in its section on the gate runner.

This is a hold for an agent that skips the gates, not a security boundary.
It does not cover: the plugin or its mods turned off, a user interrupt (no stop
fires, so no receipt is written), a commit or push from another terminal or
through a tool other than Bash (the Monitor tool or an MCP server), or one made through
a form the shell parser misses (a script file, `sh -c`, a subprocess, a prefix such as
`timeout`, `if` or `while`, or a command after a comment or a here-document that holds a
lone quote). The
`git commit` and `git push` check reads the command text and is best effort. An
edit and a commit chained in one command pass that check,
but the next stop gates every file changed since the last receipt. A push
chained into that same command (edit, commit and push) goes out before any
stop, so it is not covered.

More limits of this hold:

- The push check looks at the checked-out work tree and `HEAD`, not at the refs that the
  command pushes. `git push origin other-branch` or `git push --all` can send commits that
  no gate has seen.
- A branch switch counts as a change: every file that differs from the last receipt is
  judged, and a test file that the new branch does not have counts as removed. Switch back,
  or, if the file may be gone, type `/ub-mode accept-removed <path>`.
- The commit and push check does not read a `cd` inside the command. It takes the project of
  the current folder of the session, or of the `-C` folder. A `-C` folder written with `~`
  or a shell variable is not expanded, so that command is not checked. A stop is judged by
  the project of the folder that the stop event names.
- When git no longer has the tree and the base commit of the last receipt (after a new
  shallow clone at the same path, for example), the check cannot list what changed. Commit and push
  stay refused. See Troubleshooting for the way out.

The gate runner is a set of Python files in the plugin folder, read again at every run, and
the check of the tool folder goes by the versions in its lock files.
Before it starts one, the mod compares each with the checksums of the release and blocks
when one differs, is missing or cannot be read; `enable` and `status` say so too. That
catches a careless edit, not a deliberate one: the list lies in the same folder and can be
edited as well. It also misses an edit between the check and the run, a new file beside
the listed ones, and `/ub-setup`, which starts a runner file without this check.

A red stop is not held forever: after 3 blocks of one agent on an unchanged tree, its stop or
subagent stop is let through, marked unverified. No receipt is written, so
`git commit` and `git push` stay refused. A task completion is never let through.
An agent that was let through is not held for that kind of block again until the counts
start again (see above).
You see the release as a line in the session log, and the main agent sees it on top of the
report of such a subagent: NOT VERIFIED, no passed gate result covers its work. The
same line is on the report of a subagent that failed or was stopped before its gates
ran, when Claude Code delivers a result for it. A result with no text at all has nothing to
put the line on; a stopped subagent can come back like that. An empty text still gets the
line. It is missing where Claude Code raises no report event (agents that a workflow script
starts, teammates, remote agents, observers, runs with hooks off), for a subagent in a
linked worktree where the mode is OFF, when the main agent opens the transcript file of a
subagent, and for a subagent whose start check failed before the session had read the
ub-mode state of its project, when no stop of it was checked.

Another plugin can tell the main agent about a held subagent as well. One that reviews
subagents was seen to quote its texts, some under a heading that says "it passed", which
meant that review and not the gates. The mod cannot mark or remove such text. The next
three prompts after a held stop or an unverified report carry a line of its own that names
the subagent and says that nothing about it is verified. A passed stop of that subagent ends
that, not a passed stop of the main agent. A stop that was held because the gate check
itself failed sets no such line; the report of the subagent does. Text that another plugin
puts into the message of a stop hook comes with no such line of its own.

A turn that returns structured output (a JSON schema) can end although the gates block
it: the hooks docs of Claude Code say so. The release notes of 2.1.354 say the same of a
subagent: its structured output is not held by a stop hook.

In auto mode a subagent hands in its report with a tool call before it stops. Claude
Code holds that report back while the gates block the stop. This was tried on 2.1.354;
before 2.1.353 it did not, one reason why the plugin asks for 2.1.354 or later. A
subagent that never hands in again after a block is reported with the text that was
blocked. The main agent then sees OLD TEXT on top of it, unless the block came from a
plugin whose hook runs before this one.

The receipt covers what changed while the mode was ON, plus, when there is no
usable receipt (the first stop after you turn it on, or a receipt the mod
refuses), every file changed in commits that no remote-tracking branch has. In
a repository with no remote-tracking branch, commits made while it was OFF are
not checked.

Each git work tree is its own project: a linked worktree (`git worktree add`)
starts OFF even when its main checkout is ON. A guard on Bash tool calls was
reported to break worktree subagents (anthropics/claude-code issue 92533); in two
live sessions with this mod such a subagent ran its Bash command and reported.

Shown in live terminal sessions of Claude Code 2.1.354, last on 2026-12-25, in auto mode and
accept-edits mode: a red stop held, repaired and released once; a red subagent held, let
through after its blocks and marked, also after it was resumed, and a stopped one marked;
a removed test file held until `accept-removed`; `git commit` refused without a receipt.
In auto mode only: a refused report repaired and handed in again, or marked OLD TEXT; a
task completion refused; a session that starts with the mode already ON; a check that ran
out of time and was tried again; disable releasing a held stop; the Skill call of the agent
refused; a subagent in a linked worktree not gated; `git push` refused without a receipt;
other plugins before this one whose stop hooks failed, and one after it that failed or
blocked; an edited runner file and an edited lock file named and refused, and the gates
passing again with the released files back; the warning that names a held subagent, in the
same notice as the quotes of another plugin.

With the installed plugin, versions 0.3.0 and 0.4.0, these were shown: enable, status and
disable; a red stop, commit, push and subagent held or refused, and the report of that
subagent marked; commit and push let through with a receipt. With 0.3.0 also `/ub-setup`,
a pass of all gates on changed code, a call refused that names the state folder, the mark
OLD TEXT, and other plugins before it whose stop hooks failed. With 0.4.0 also the warning
that names a held subagent, in three prompts. All other cases, the edited runner file
among them, were shown with ub-mode loaded from a folder. Not shown live: bypass
permissions mode, the Desktop app and IDE extensions.

## Troubleshooting

- `/ub-mode` is not found: the mod did not load. Run `/plugin` and check that
  ub-mode-gates is enabled and shows a mod.
- Every stop is blocked with "could not run": run `/ub-mode status`, then build
  or repair the tool folder with `/ub-setup`. When the block says that the gate run
  did not finish, "still running after 600000ms", the folder is not the cause: the
  machine was too busy or the project tests are too slow. The result is kept for that
  work tree; type `/ub-mode enable` and the next stop tries it again.
- "is not the released file", or "could not be read", with a name in `scripts/ub_gates/` or `tools/lock/`: a
  file of the plugin was changed or is gone, so no gate runs. Reinstall the plugin, or
  update it when there is a newer version.
- A block names "A time limit stopped a gate": the code was not judged. The result is kept
  for that work tree too; when the machine is calmer, type `/ub-mode enable`: the next stop
  then tries it again.
- "changed path is not a regular file: .claude/worktrees/...": a worktree of a subagent
  lies in the project and git does not ignore it. Add `.claude/worktrees/` to `.gitignore`,
  as the Claude Code docs advise; keep the worktree until its work is merged.
- "The gate lock ... is unusable": the lock file named there cannot be read, or an
  old one cannot be replaced. First make room on the disk or repair the permissions
  of its folder; if that was the cause, the next stop runs the gates. If the block
  stays, type `/ub-mode disable`, so that no session starts a new run, wait 11
  minutes, the longest a run can hold a lock, remove that file from a terminal if it
  is there, and type `/ub-mode enable`. If `/ub-mode disable` itself fails, either
  that folder is still not writable or the seal key is damaged (next entry); turn
  the plugin off in `/plugin` until it is repaired; that applies when the panel is
  closed (type `/reload-plugins --force` if Claude Code warns that it held the
  reload back). Make no commit or push while ub-mode or the plugin is off: nothing
  is checked then. Until the repair a stop is let through unverified after three
  such blocks; a task completion is not.
- The seal key file is damaged: `/ub-mode enable` answers only `the command failed`,
  without the name of the file, and a stop that would write a receipt is blocked with
  `the gate check itself failed`. The file is named `key` (see "Where the state lives").
  Remove it from a terminal and type `/ub-mode enable` again.
- "git could not list what changed since the last receipt or push", and `/ub-setup` does
  not help: when git no longer has the tree and the base commit of the last receipt, delete
  the file `receipt.json` from a terminal, in the state folder that `/ub-mode status`
  prints. The next stop then judges only what git reports as changed and the commits that no
  remote-tracking branch has.
- `process snapshot failed` or `project inventory failed`, with `timed out after 60
  seconds`: the runner gives `ps` and `git` 60 seconds each. The tests are not at fault.
  Type `/ub-mode enable` when the machine is calmer.
- "git could not fingerprint the work tree" or "git could not list the changed files" can
  also mean that a git call of the mod took over 60 seconds. End the turn again.
