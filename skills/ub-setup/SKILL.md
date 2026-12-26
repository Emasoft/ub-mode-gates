---
name: ub-setup
description: >
  Build, check or repair the pinned crapper, dryer and mutator tools that the
  ub-mode gates run. Use when the user says "set up the ub tools", "ub setup",
  "install the gate tools", or when a gate run or /ub-mode status reports that
  the tool folder is missing or is not the proven one. Does not run the gates.
  Only the person runs it (/ub-setup); the model cannot load it.
disable-model-invocation: true
allowed-tools: Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/ub_gates/start_setup.py" --root "${CLAUDE_PLUGIN_DATA}/tools" --check), Bash(python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/ub_gates/start_setup.py" --root "${CLAUDE_PLUGIN_DATA}/tools")
---

# ub-setup

The gates run only with the three tools at the exact commits they were proven
against. This skill builds that tool folder in the plugin's data folder,
`${CLAUDE_PLUGIN_DATA}/tools`, which survives plugin updates. Nothing is
compiled: the tools are fetched at their pinned commits, the Python
dependencies come from a hash-pinned lock, and the grammar is a prebuilt bundle
whose hashes are recorded in the plugin.

## Prerequisites

- macOS on Apple silicon. This is the only platform the grammar lock was made
  on; any other platform is refused before anything is fetched.
- `git`, `uv` (it fetches Python 3.13 itself) and network access to GitHub and
  the Python package index. The folder is about 40 MB.
- `python3` is the one that the PATH gives in the project folder. When the PATH holds the
  shims of a version manager such as mise, the project chooses the version. The setup was
  tried with 3.9 and 3.13.

## Steps

Run both commands as they are written, with nothing before or after them: this form is
allowed without a question. `-I` keeps the project out: a package named `scripts` in the
current folder or on `PYTHONPATH` is not run.

1. Check first. Exit 0 means the folder is already the proven one; stop there.
   ```bash
   python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/ub_gates/start_setup.py" --root "${CLAUDE_PLUGIN_DATA}/tools" --check
   ```

2. Otherwise build it. It is safe to run again after an interruption.

   ```bash
   python3 -I -B "${CLAUDE_PLUGIN_ROOT}/scripts/ub_gates/start_setup.py" --root "${CLAUDE_PLUGIN_DATA}/tools"
   ```

3. Read the JSON it prints. `"ok": true` is success; `reasons` lists what is
   still wrong. Exit codes: 0 the folder is the proven one, 1 it is not (the
   reasons say why), 2 the platform or a step was refused.
4. If the reason about packages differing from the lock stays after step 2,
   tell the user to move `envs/ub` out of the tool folder, then run step 2 again.
5. A reason that names a site-packages file means it does not match the
   `RECORD` of its package. Step 2 reinstalls a changed or lost file; for a file
   that no `RECORD` lists or that cannot be read, or a reason that stays, tell the user to move
   `envs/ub` away, then run step 2 again. The check catches accidents only:
   whoever can write the tool folder can rewrite a `RECORD` too.
6. A reason that starts with `time limit:` means a check took over 60 seconds, not
   that the folder is wrong: run the same step again when the machine is less busy.
   The exit code is 1 from the check, also from the one that ends the build, and 2
   when the clone of a tool ran out of time.
7. If a reason says that a tool folder is not a clean clone, tell the user to move
   that folder away, then run step 2 again. An interrupted run can leave such a folder.
8. If step 2 reports that `uv venv` failed while `envs/ub` exists, its Python is
   probably gone: tell the user to move `envs/ub` away, then run step 2 again.

## When ub-mode uses another folder

The two commands above build the default folder, `${CLAUDE_PLUGIN_DATA}/tools`.
ub-mode can use another one: the folder given to `/ub-mode enable`, else the one in
`UB_GATES_TOOLS`. A block that says `the tool folder ... is not the proven one`
names the folder in use, and so does `/ub-mode status`, which only the user can
type. When it is not the default folder, building the default folder changes
nothing: ask the user to type `/ub-mode enable <absolute path of the default
folder>` (one path, no spaces). A plain `/ub-mode enable` keeps the folder given
before.

## What it never does

- It never deletes or replaces a folder it did not make: a tool folder with
  other content is reported, and you move it away yourself.
- It does not touch your project, your settings or any other plugin.
- It does not turn the automatic check on: you do that with the `/ub-mode`
  command (the `ub-mode-help` skill explains it).
