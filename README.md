# ub-mode-gates

**The ub-mode quality gates as a runnable rule for any AI coding agent, paired with the ponytail workflow: smallest change first, gates green before done.**

After every code change, three tools check the work — complexity, duplication,
and test strength — and the change is not done until all three are green.
This repo is the complete instruction set: what each gate does, how to install
the tools, the exact commands, and how to wire the rule into Antigravity,
Muse, Xiaomi Mimo, OpenCode, Cursor, Claude Code, Codex, Trae IDE, Solo,
Superbrains, or any other coding agent.

It is also a Claude Code plugin with an opt-in automatic check; see
[Use it as a Claude Code plugin](#use-it-as-a-claude-code-plugin).

> **Origin.** The gates come from
> [ub-mode](https://github.com/unclebob/ub-mode) by Robert C. Martin
> (Uncle Bob): *First Make it Work, Then Make it Right, Follow Practice.*
> The workflow they are paired with here is
> [ponytail](https://github.com/DietrichGebert/ponytail) by Dietrich Gebert
> (v5.3.3, MIT): the lazy senior dev — the smallest complete change, one small
> test for non-trivial logic. This repo is our own documentation, wrapper
> guidance, and integration instructions. We do not own the tools; the tools
> keep their own licenses (see [Attribution](#attribution)).

## The rule, in one paragraph

Every change follows ponytail: read the code the change touches, take the
smallest complete change (skip it, reuse existing code, use the stdlib, use an
installed dependency, one line, and only then the minimum new code), and leave
one small test behind for non-trivial logic. **Then the gates run, on every
change, before the change is called done.** If any gate is red, fix the code
(or the test) and rerun the gates until they are green. TDD-first is **off**
in this setup — the test comes after the change, with the gates as the check.
A change with a red gate is not finished, no matter how good it looks.

```mermaid
flowchart LR
    A[Change request] --> B[Ponytail ladder:\nskip → reuse → stdlib →\ndependency → one line →\nminimum new code]
    B --> C[One small test\nfor non-trivial logic]
    C --> D[Gate 1: crapper\nCRAP < 10]
    D -->|pass| E[Gate 2: dryer\nno dup ≥ 0.8]
    D -->|fail| X[Fix the code\nor the test]
    E -->|pass| F[Gate 3: mutator\nno survivors]
    E -->|fail| X
    F -->|pass| G[✅ Done:\nall gates green]
    F -->|fail| X
    X --> D
```

## The three gates

All three tools work on **Clojure, Java, Go, TypeScript, Rust, and Python**,
detecting the language of each source file. All three write snapshots under
`.metrics/` in the project root.

### Gate 1 — crapper: complexity × coverage (CRAP score)

What it catches: functions that are too complex **and** under-tested — the
places where the next bug will hide.

The formula, from [crap4j](https://github.com/unclebob/crap4j) lineage:

```text
CRAP = CC² × (1 − coverage)³ + CC
```

`CC` is cyclomatic complexity; `coverage` is the fraction of the function
exercised by tests. A score of 1–5 is low risk, 5–30 is worth a look, 30+ is
complex and under-tested.

**The gate: every function must score under CRAP 10.** Reduce a function over
10 by splitting it, by testing it, or both. Consider whether `case`/`switch`
statements are worth reducing.

| Command | What it does |
|---|---|
| `crapper --no-coverage` | Complexity only; coverage is N/A. The quick gate. |
| `crapper` | Full run: also regenerates coverage (runs the project's test command per language) and scores CRAP. |
| `crapper --threshold 10` | Exit 2 when the worst score is over 10. **This is the gate command.** |
| `crapper --changed` | Only git additions and edits. |
| `crapper <path>` | Only that file or directory. |

Output: a table on stdout, worst score first, plus `.metrics/crap.edn`
(a snapshot the uml-viewer can read). A function the coverage report does
not mention scores 0%.

**On failure:** split the function, or add tests that cover its branches,
then rerun. Do not silence the gate by excluding the file.

### Gate 2 — dryer: duplication

What it catches: code that was copied instead of shared — two functions with
the same shape under different names.

The score is Jaccard similarity of structural fingerprints (names, locals,
literals, and keywords normalize away; what stays is the call/method name,
the operator, and the shape of the tree). A score of `1.0` means the
normalized structures are identical.

**The gate: eliminate duplication that scores 0.8 or above.**
(dryer's own default threshold is 0.82; the ub-mode gate is stricter at 0.8.)

| Command | What it does |
|---|---|
| `dryer --threshold 0.8` | Report candidates at 0.8 or above. **This is the gate command.** |
| `dryer --changed` | Only git additions and edits. |
| `dryer <path>` | Only that file or directory. |

Output: a report on stdout, closest match first, plus `.metrics/dry.edn`.
Note: dryer exits `0` after a report even when it finds candidates — the
gate is **no candidates at or above 0.8 in the output**, not the exit code.

**On failure:** extract the shared shape into one place and call it from
both sites, then rerun. A candidate the agent judges to be a false positive
(coincidental shape, different domain meaning) is logged with one line of
reasoning — never silently ignored.

### Gate 3 — mutator: mutation testing

What it catches: tests that pass without actually checking anything. A mutant
is a small change to the code (`+` → `-`, `<` → `<=`, `true` → `false`,
`&&` → `||`, and similar per language). A mutant is **killed** when the tests
fail or time out; it **survives** when the tests still pass. A site on a line
the coverage report never hits is **uncovered** and is not run.

**The gate: cover the uncovered, kill the survivors, delete dead code.**
Zero survivors, zero uncovered lines in changed code.

| Command | What it does |
|---|---|
| `mutator --scan <path>` | List mutation sites, do not run tests. Start here to see the scope. |
| `mutator --max-workers 1 <path>` | Run mutants for that file or directory. Keep one worker: with more, a test that fails only in another worker counts as a kill. |
| `mutator --max-workers 1 --changed` | Only git additions and edits. |
| `mutator --max-workers 1 --mutate-all` | Rerun killed mutants too (normal runs are differential: survivors + changed functions only). |

Exit codes: `0` = every executed mutant was killed; `2` = the baseline tests
fail (fix the tests first); `3` = a mutant survives. A failed baseline does
not rewrite the snapshot.

**On failure:** a survivor means a test is missing or too weak — strengthen
the test until it kills the mutant. An uncovered site means no test reaches
that line — add one. Dead code (a function nothing calls) is deleted, not
tested.

> **Setup note:** mutator needs crapper checked out next to it
> (`../crapper`), because function names and namespaces come from crapper.

### Supporting tool — uml-viewer (not part of this plugin)

[uml-viewer](https://github.com/unclebob/uml-viewer) draws a project as a UML
diagram, colored by the CRAP and mutation snapshots in `.metrics/`. It is a
visualization aid, not a gate: nothing in the gate rule depends on it.

This plugin does not integrate it, and you should not expect it to: the repo
carries no license at the commit checked here, and its normal launch opens a
Grok companion session in a terminal (card `TRDD-S6T5ALD6`). A viewer-only
launcher was tried on 2026-12-18 and showed a blank window, so none is shipped.

## Install the gate tools

Prerequisites: **Python 3** (the tools create their own `.venv` on first run)
and **git**.

As a Claude Code plugin you do not clone anything by hand: the `ub-setup` skill
builds a pinned copy of the three tools (see
[Use it as a Claude Code plugin](#use-it-as-a-claude-code-plugin)).

```bash
# 1. Clone the three gate tools side by side.
#    (mutator must sit next to crapper: ../crapper)
mkdir -p ~/tools && cd ~/tools
git clone https://github.com/unclebob/crapper
git clone https://github.com/unclebob/dryer
git clone https://github.com/unclebob/mutator

# 2. Put them on PATH (adjust the directory to where you cloned them).
export PATH="$HOME/tools/crapper:$HOME/tools/dryer:$HOME/tools/mutator:$PATH"
```

The first run of each tool creates its `.venv` and installs itself — no manual
`pip install` step. Run all three **from the project root**; each walks the
tree and skips `test`, `spec`, `vendor`, `node_modules`, and `target`.

> **No network on the machine that runs the gates?** Clone once on a machine
> that has network, then copy the three directories over. The `.venv`
> directories are created on first run, so copy before the first run or
> re-create them.

## The gate rule (exact)

Run after **every** change, before calling the change done. Scope the run to
the change when you can (`--changed` or the touched paths); run the full
tree at least before a release or a merge.

```bash
# from the project root, after the change and its test exist:
crapper --no-coverage --threshold 10 <changed paths>   # Gate 1 (quick, complexity only)
# — or the full run with coverage:
crapper --threshold 10 <changed paths>                 # Gate 1 (full)
dryer --threshold 0.8 <changed paths>                  # Gate 2
mutator --scan <changed paths>                         # Gate 3: see the sites
mutator --max-workers 1 <changed paths>               # Gate 3: run them
```

**Pass =** crapper's worst score under 10 (exit 0 with `--threshold 10`),
dryer reports no candidate at 0.8 or above, mutator exits 0 (no survivors,
no uncovered lines in changed code).

**Fail =** fix the code or the test, then rerun the failing gate from the
top. A red gate is never shipped, never "fixed later", never silenced by
excluding a file. If a gate cannot run (tool missing, baseline tests fail),
that is a blocker to report, not a pass.

## Using the gates with ponytail

Ponytail does the change; the gates check it. The two do not overlap:
ponytail decides *what* to write, the gates decide *whether it is good
enough to keep*.

1. **Before you write** — read the task and the code it touches (ponytail).
2. **Smallest complete change** — take the first option that fully works:
   skip it → reuse existing code → stdlib/platform → installed dependency →
   one line → minimum new code. Never cut validation at trust boundaries,
   error handling, security, or accessibility.
3. **One small test** — new non-trivial logic (a branch, a loop, a parser,
   money, security, a whole new script/app) leaves one small test or an
   assert-based self-check behind. Trivial changes need none. Known
   shortcuts get a `shortcut:` comment (`shortcut: <the limit>, <when to
   upgrade>`).
4. **Run the gates** — the three commands above, on the changed scope.
5. **Fix until green** — a red gate means the change is not done. Split a
   complex function (crapper), extract a duplicate (dryer), strengthen or
   add a test (mutator). Repeat step 4.
6. **Report** — end with what was skipped or not checked, and any risk the
   user must know (ponytail's closing lines). Add the gate result: which
   gates ran and that all three are green.

TDD-first stays **off** in this combination. That is the deliberate
difference from plain ub-mode, which demands the failing test before the
change. Here the test comes after the change (ponytail), and the gates are
the proof the change is sound.

## Using the gates in any coding agent

The gate rule is plain text plus three commands, so it works in any agent
that reads a standing-instructions file. Drop the copy-paste block from
[`gates.md`](gates.md) into the file your agent reads. The table below
gives the exact location per agent. Sections marked **verified** were checked
against the agent's own docs on 2026-11-12; sections marked **unverified**
could not be confirmed from public docs and fall back to the generic
`AGENTS.md` drop-in — do not trust an unverified mechanism without checking
the agent's current docs first.

| Agent | Where the gate instructions live | Verified |
|---|---|---|
| Antigravity | `AGENTS.md` in the project root (or `GEMINI.md`); rules also in `.agents/rules/` or `.gemini/rules/` | ✅ |
| Muse (Meta Muse Code) | `AGENTS.md` in the project root (`muse init` seeds it); skills in `.agents/skills/<id>/SKILL.md` | ✅ |
| Xiaomi Mimo (MiMo Code) | `AGENTS.md` in the project root (`/init` generates it); global `~/.config/mimocode/AGENTS.md`; extra files via the `instructions` array in `.mimocode/mimocode.json` | ✅ |
| OpenCode | `AGENTS.md` in the project root (`/init` generates it); global `~/.config/opencode/AGENTS.md`; extra files via `instructions` in `opencode.json` | ✅ |
| Cursor | `.cursor/rules/ub-gates.mdc` with `alwaysApply: true`; `AGENTS.md` at the root also works | ✅ |
| Claude Code | `CLAUDE.md` in the project root (or `.claude/CLAUDE.md`); `~/.claude/CLAUDE.md` for global; skills in `.claude/skills/`; also reads `AGENTS.md` | ✅ |
| Codex | `AGENTS.md` in the project root; `~/.codex/AGENTS.md` for global (combined chain capped at 32 KiB) | ✅ |
| Trae IDE | `.trae/rules/<name>.md`; also reads `AGENTS.md` / `CLAUDE.md` as rule sources (toggleable in Settings → Rules) | ✅ |
| Solo | No distinct product found — see note below | ❌ unverified |
| Superbrains | No public coding-agent rules file found — see note below | ❌ unverified |
| Any other agent | `AGENTS.md` in the project root (the cross-tool standard) | Generic fallback |

### Antigravity

Google's agent-first IDE. Since v1.20.5 it reads `AGENTS.md` in addition to
its own `GEMINI.md`.

```bash
cp gates.md AGENTS.md        # project root; or append the block to your AGENTS.md
# Alternative: put the block in .agents/rules/ub-gates.md (or .gemini/rules/)
# Global (every project): ~/.gemini/AGENTS.md
```

Rules files are capped at 12,000 characters each — the block in `gates.md`
fits. Skills (a `SKILL.md` like the one in [`skills/ub-gates/`](skills/ub-gates/))
also work in Antigravity.

### Muse (Meta Muse Code)

Meta's terminal coding agent. `AGENTS.md` is the preferred rules file; at
each directory level up to the git boundary it checks `AGENTS.md`,
`CLAUDE.md`, `.agents/AGENTS.md`, then `.claude/CLAUDE.md`, first match
wins, deeper files win over shallower ones.

```bash
muse init                    # seeds AGENTS.md in the project root
# then append the block from gates.md to AGENTS.md
# Full skill install: cp -r skills/ub-gates .agents/skills/ub-gates
```

### Xiaomi Mimo (MiMo Code)

Xiaomi's terminal coding agent; it is an OpenCode distribution, so it follows
OpenCode's conventions with MiMo paths. `/init` generates or updates
`AGENTS.md` from the codebase.

```bash
# project: AGENTS.md in the project root (run /init once, then append gates.md)
# global: ~/.config/mimocode/AGENTS.md
# extra instruction files: "instructions" array in .mimocode/mimocode.json
# full skill install: cp -r skills/ub-gates .mimocode/skills/ub-gates
```

### OpenCode

Open-source terminal coding agent. Loads the global `AGENTS.md` plus every
`AGENTS.md` from the current directory up to the project root, combined.

```bash
# project: AGENTS.md in the project root (run /init, then append gates.md)
# global: ~/.config/opencode/AGENTS.md
# extra instruction files: "instructions" array in opencode.json
# full skill install: cp -r skills/ub-gates ~/.config/opencode/skills/ub-gates
```

### Cursor

Project rules live in `.cursor/rules/` as `.mdc` files (frontmatter +
Markdown). A plain `.md` there is ignored — use the `.mdc` extension with
`alwaysApply: true`, or use `AGENTS.md` at the root instead.

```bash
mkdir -p .cursor/rules
# create .cursor/rules/ub-gates.mdc with this frontmatter, then the gates.md block:
# ---
# description: ub-mode quality gates — run crapper, dryer, mutator after every change
# alwaysApply: true
# ---
```

Cursor also reads `AGENTS.md` in the project root and subdirectories, and
can import rules from a GitHub repo into `.cursor/rules/imported/`.

### Claude Code

`CLAUDE.md` is the persistent memory file, loaded at the start of every
session. Project file at the root (or `.claude/CLAUDE.md`), global at
`~/.claude/CLAUDE.md`. Scoped rules go in `.claude/rules/`.

```bash
# append the gates.md block to CLAUDE.md (project root)
# full skill install: cp -r skills/ub-gates .claude/skills/ub-gates
# or: cp -r skills/ub-gates ~/.claude/skills/ub-gates   (global)
```

Claude Code also reads a repo's `AGENTS.md` when no `CLAUDE.md` exists.

### Codex

OpenAI's coding agent. Builds an instruction chain: `~/.codex/AGENTS.md`
first, then one file per folder from the repo root down to the working
directory (nearer files take precedence). `AGENTS.override.md` replaces
`AGENTS.md` at the same level.

```bash
# project: AGENTS.md in the repo root (append the gates.md block)
# global: ~/.codex/AGENTS.md
```

Keep the combined chain under the 32 KiB default cap (`project_doc_max_bytes`
in `~/.codex/config.toml`) — the gates block is small, but a long global
file can push project files out.

### Trae IDE

ByteDance's AI IDE. Project rules live under `.trae/rules/` as `.md` files
(filenames are user-defined; create via Settings → Rules). Trae also reads
`AGENTS.md`, `CLAUDE.md`, and `CLAUDE.local.md` from the project root as
rule sources (toggleable in Settings → Rules).

```bash
mkdir -p .trae/rules
cp gates.md .trae/rules/ub-gates.md
# or simply: AGENTS.md in the project root (also read by Trae)
```

### Solo — unverified

No distinct product named "Solo" was found as an AI coding agent in public
docs as of 2026-11-12. One possibility: **Trae IDE's "SOLO Mode"** — if
that is what you mean, use the Trae section above, it covers it. Otherwise
use the generic `AGENTS.md` fallback below and check Solo's current docs
for its rules-file mechanism before trusting it.

### Superbrains — unverified

No public coding-agent rules file was found for a product called
"Superbrains" as of 2026-11-12. What exists under similar names:
[superbrains.ai](https://www.superbrains.ai/) is an enterprise AI platform
for regulated industries (governance-first, no public coding-agent rules
file), and Gigabrain's "SuperAgents" use `soul.md` plus the Agent Skills
open standard (`SKILL.md`). If your Superbrains is the Gigabrain one, drop
[`skills/ub-gates/`](skills/ub-gates/) in as a skill. Otherwise use the
generic `AGENTS.md` fallback below.

### Generic fallback (any other agent)

If your agent is not listed, or its mechanism could not be verified: put
the block from [`gates.md`](gates.md) in an `AGENTS.md` file at the project
root. `AGENTS.md` is the cross-tool standard now read by Antigravity,
Cursor, Codex, Claude Code, OpenCode, MiMo Code, Muse, Trae, and most other
agents. If the agent ignores files entirely, paste the block into its
custom-instructions / system-prompt box once per session. The repo's own
[`AGENTS.md`](AGENTS.md) is a ready-made drop-in copy.

## The copy-paste gate block

The full block lives in [`gates.md`](gates.md) — copy it verbatim into your
agent's rules file. Short version:

> After every code change, before calling the change done, run the ub gates
> from the project root: `crapper --threshold 10`, `dryer --threshold 0.8`,
> `mutator` on the changed paths. Pass = every function under CRAP 10, no
> duplication at 0.8 or above, no surviving or uncovered mutants. On any
> failure, fix the code or the test and rerun until green. Never ship a red
> gate. TDD-first is off; one small test after the change is the test rule.

## Use it as a Claude Code plugin

This fork (`Emasoft/ub-mode-gates`) is also a Claude Code plugin and its own
marketplace. Install it, build the tool folder once, then switch the automatic
check on in each project where you want it:

```text
/plugin install ub-mode-gates --marketplace Emasoft/ub-mode-gates
/ub-mode-gates:ub-setup        # once: builds the pinned tool folder (user-invoked only)
/ub-mode enable                # per project, typed by you: turns the automatic check on
```

Prerequisites: Claude Code 2.1.275 or later; macOS on Apple silicon (the only
platform the grammar lock was made on, any other is refused before a fetch);
`git`, `uv` and `python3`; network access for the one-time setup. Nothing is
compiled. The runner and the automatic check cover Python projects with a
pytest suite; a changed file in any other language makes the run INCOMPLETE,
never PASS. The bare tools still work on Clojure, Java, Go, TypeScript, Rust
and Python by hand.

### What each part does, and how to switch it

| Part | What it does | Skill | Switch on | Switch off |
| --- | --- | --- | --- | --- |
| The rule and the manual gates | tells the agent to run the three gates after every change and what green means | `ub-gates` | the plugin is enabled | `/plugin disable ub-mode-gates` |
| The tool setup | fetches the three tools at their pinned commits, a hash-pinned Python environment and the prebuilt grammar into the plugin data folder | `ub-setup` (user-invoked only) | `/ub-mode-gates:ub-setup` | never run it, or delete `${CLAUDE_PLUGIN_DATA}/tools` |
| The runner | runs the gates in a throwaway copy of the project and prints one JSON verdict | described in `ub-gates` | run on request, or by the automatic check | it runs only when called |
| The automatic check | when a turn, a subagent or a task ends, runs the runner unless a receipt already covers the exact tree, and blocks that end on a red, missing or stale result (a stop is let through unverified after 3 blocks on an unchanged tree); also refuses `git commit` and `git push` with no current receipt, and a push while Python files differ from HEAD | `ub-mode-help` | `/ub-mode enable` (you type it; the model cannot) | `/ub-mode disable` pauses it without removing anything; `/ub-mode status` shows the state |
| The UML viewer | not shipped: no license at the pinned commit, and a viewer-only launcher tried on 2026-12-18 showed a blank window (card `TRDD-S6T5ALD6`) | none | none | none |

The automatic check is **off until you turn it on**, in every project.

### What the automatic check guarantees, and what it does not

It holds an agent that skips the gates. It is **not tamper-proof**: it does not
cover a session without the plugin, you pressing Esc, a commit or push made from
another terminal or through a tool other than Bash, a shell form its guard does
not parse, or code that deliberately writes where you can write (cards
`TRDD-UN00T1V6` and `TRDD-PCZ12Q5J`). A red stop is let through, marked
unverified and with no receipt, after 3 blocks on an unchanged tree; commit and
push stay refused, and a task completion is never let through. A missing tool
folder, a missing runner or a failed run is reported as such and is never counted
as a pass. With no usable receipt, the check also gates every file changed in
commits that no remote-tracking branch has; in a repository with no
remote-tracking branch, commits made while it was off are not checked.

## The runner

`scripts/ub_gates/adapter.py` checks the gate results instead of trusting an
agent's report. It copies the changed files and their project to a throwaway
folder, runs crapper, dryer and (with a grant) mutator there, and prints one
JSON report and an exit code. Everything the skills and the automatic check say
about it is stated here.

- Exit codes: 0 pass or not applicable, 1 a gate failed, 2 incomplete.
- Gate 3 (mutator) runs only with `--allow-mutation-sweep`; without that grant,
  code that has mutation sites exits 2. With it, a PASS can rest on kills: the
  mutator cannot tell a failing test from a timeout, so the report lists them as
  `unverified_kills` and does not block on them. This follows the rule block
  above, which counts timeouts as kills (agent decision of 2026-12-13, card
  `TRDD-18E5NBUL`; the owner can overrule it). Run the sweep on a quiet machine:
  a test run that times out under load counts as a kill.
- It needs the pinned tool folder (`ub-setup`), passed with `--tools-root`. A
  tool clone off its pin or dirty, or a grammar file with another hash, makes the
  run INCOMPLETE before any tool starts.
- An untracked binary file such as `.coverage` makes the run INCOMPLETE at the
  preflight; keep such files in `.gitignore`.
- The tool environment must hold exactly the package versions of
  `tools/lock/requirements.lock`, or the run is INCOMPLETE. `ub-setup` repairs a
  missing package; a repair of a wrong version is not tested. If the refusal
  stays, move `envs/ub` out of the tool folder and run `ub-setup` again.
- Not detected: tool files altered in place, a package without a `dist-info`
  folder, a change in a tool clone that git ignores, a `sitecustomize` in the
  base Python, and the `home` line of `pyvenv.cfg`. The tool interpreter starts
  before the tool clones are checked.
- When the tests collect no coverage data, gate 3 runs no mutant: every listed
  site counts as uncovered.
- Changed files must parse as Python unless they end in `.md`, `.rst`, `.txt`,
  `.toml`, `.cfg`, `.ini`, `.json`, `.yaml`, `.yml` or `.lock` (lower case), or
  are `.gitignore` or `LICENSE`. `CMakeLists.txt` is parsed. Any other text that
  does not parse, and any binary file, makes the run INCOMPLETE.
- A changed helper in a nested test folder (`pkg/tests/helper.py`) makes the run
  INCOMPLETE when there are other changed source files and all are outside its top folder.
  A changed source file that pytest does not collect leaves gate 3 INCOMPLETE
  when it is under a top-level `test`, `tests`, `spec`, `specs` or `__tests__`
  folder or `src/test(s)`, or is named `test_*.py` or `*_test.py`.
- Isolation is for a careless agent, not a hostile one.

Run it by hand from outside the project, with the plugin on `PYTHONPATH`:

```bash
cd /tmp && PYTHONPATH=<plugin folder> python3 -m scripts.ub_gates.adapter \
  --root <project> --tools-root <tool folder> --changed-from-git \
  --allow-project-python --allow-collection --allow-baseline \
  --allow-crapper-coverage --allow-mutation-sweep
```

`--changed-from-git` adds every file git reports as changed or untracked. In a
linked worktree it reports incomplete, because `.git` is not a folder there.

## Attribution

- **ub-mode** and the gate tools **crapper, dryer, mutator, uml-viewer** —
  Robert C. Martin (Uncle Bob), <https://github.com/unclebob/ub-mode>,
  <https://github.com/unclebob/crapper>, <https://github.com/unclebob/dryer>,
  <https://github.com/unclebob/mutator>,
  <https://github.com/unclebob/uml-viewer>.
  crapper, dryer, and mutator are BSD Zero Clause licensed (0BSD), © 2026
  Robert C. Martin. uml-viewer ships no LICENSE file in its checkout; see
  its repo for its terms.
- **ponytail** — Dietrich Gebert, MIT, v5.3.3,
  <https://github.com/DietrichGebert/ponytail>.
- **This repo's own content** (README, `gates.md`, `AGENTS.md`,
  `skills/ub-gates/`) — MIT, © 2026 Sunmughan Swamy. See [LICENSE](LICENSE).
  Upstream tools keep their own licenses; this repo does not relicense them.

## License

MIT for this repo's own content. See [LICENSE](LICENSE).
