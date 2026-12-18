---
name: ub-setup
description: >
  Build, check or repair the pinned crapper, dryer and mutator tools that the
  ub-mode gates run. Use when the user says "set up the ub tools", "ub setup",
  "install the gate tools", or when a gate run or /ub-mode status reports that
  the tool folder is missing or is not the proven one. Does not run the gates.
  Only the person runs it (/ub-setup); the model cannot load it.
disable-model-invocation: true
allowed-tools: Bash(PYTHONPATH="${CLAUDE_PLUGIN_ROOT}" python3 -m scripts.ub_gates.setup_tools *)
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

## Steps

1. Check first. Exit 0 means the folder is already the proven one; stop there.

   ```bash
   PYTHONPATH="${CLAUDE_PLUGIN_ROOT}" python3 -m scripts.ub_gates.setup_tools --root "${CLAUDE_PLUGIN_DATA}/tools" --check
   ```

2. Otherwise build it. It is safe to run again after an interruption.

   ```bash
   PYTHONPATH="${CLAUDE_PLUGIN_ROOT}" python3 -m scripts.ub_gates.setup_tools --root "${CLAUDE_PLUGIN_DATA}/tools"
   ```

3. Read the JSON it prints. `"ok": true` is success; `reasons` lists what is
   still wrong. Exit codes: 0 the folder is the proven one, 1 it is not (the
   reasons say why), 2 the platform or a step was refused.
4. If the reason about packages differing from the lock stays after step 2,
   tell the user to move `envs/ub` out of the tool folder, then run step 2 again.

## What it never does

- It never deletes or replaces a folder it did not make: a tool folder with
  other content is reported, and you move it away yourself.
- It does not touch your project, your settings or any other plugin.
- It does not turn the automatic check on: you do that with the `/ub-mode`
  command (the `ub-mode-help` skill explains it).
