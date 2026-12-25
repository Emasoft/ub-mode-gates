# Tests of the ub-mode mod

These tests cover `hooks/` (the ub-mode mod) only. The adapter tests are in
`tests/ub_gates/` and are described in `tests/README.md`.

## Run them

From the repo root, one file at a time:

```bash
node --test tests/mod/logic.test.mjs
node --test tests/mod/hooks.test.mjs
node --test tests/mod/runner-sums.test.mjs
```

The decisions in `hooks/ub-mode-logic.mjs` (hashing and seals, receipts, the
git output parsers, the `git commit`/`git push` detector, the state folder
guard, the messages). Plain Node 22 or later, no packages.

`hooks.test.mjs` runs the wiring in `hooks/ub-mode.mjs` under Node against a
hand-written fake of the mods API. Its first test must stay first in the file.

`runner-sums.test.mjs` compares `hooks/runner-sums.mjs` with the files in
`scripts/ub_gates/`. It fails when one of them was changed and the list was not;
it prints both lists, so the new sums can be copied from there.

```bash
claude plugin test
```

The wiring in `hooks/ub-mode.mjs`, through the mods test kit:
`tests/mod/ub-mode.test.ts` fires stops, task completions, subagent events,
tool calls and `/ub-mode` commands against a fake git, file system and
python. It runs every `*.test.ts` under the folder you run it in, so run it in
a folder that holds only the plugin's shipped files (a checkout without
`reports_dev/`, whose spike files also end in `.test.ts`).

No test file opens a real file, process or socket, except `runner-sums.test.mjs`
(it reads the runner files and starts `python3 -I`) and the logic test's one
synchronous read of the hooks module source.

## Limits, stated plainly

- No real git, python or gate run takes place here. A live session with the
  plugin loaded is the only proof of the hold itself.
- The kit fakes answer the mods API calls the way the generated types
  describe them; if a later Claude Code build changes a call, these tests may
  still pass while the live mod fails.
