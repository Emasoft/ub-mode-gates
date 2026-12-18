// Wiring tests of hooks/ub-mode.mjs under plain node (TRDD-HAQ8AU6A). Run from the repo root:
//   node --test tests/mod/hooks.test.mjs
// A port of tests/mod/ub-mode.test.ts (the mods test kit version) plus the error paths, so a coverage run with node
// alone reaches the hooks module. A fake `on` collects the hooks register() installs and a fake `$` answers git,
// python3 and the file system from memory: no process, file or socket is opened.
// The hooks module keeps session state at module level (caches, red results, block counts, the running gates) and
// one import serves every test here, so each test works in a project folder of its own (World.root). Tests run in
// file order: the first one needs the plugin data folder still unknown to the module, and no project ON yet.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { register } from '../../hooks/ub-mode.mjs'
import { projectPaths } from '../../hooks/ub-mode-logic.mjs'

const DATA = '/data'
const KEY = 'ab'.repeat(32)
const PASSING = { status: 'PASS', reasons: [], details: {} }
const report = (verdict, g1) => JSON.stringify({ verdict, preflight: { status: 'PASS', reasons: [] }, gates: { g1, g2: PASSING, g3: PASSING } })
const PASS = report('PASS', PASSING)
const FAIL = report('FAIL', { status: 'FAIL', reasons: ['calc.py: classify: CRAP 10 or more'], details: {} })
const out = (stdout = '', exitCode = 0) => ({ exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false })
const boom = (message = 'boom') => () => {
  throw new Error(message)
}
const tick = () => new Promise((resolve) => setImmediate(resolve))
let serial = 0

// ---------------------------------------------------------------- the fake `on`

const hooks = new Map()
register((event, ...rest) => {
  const entry = { main: rest[rest.length - 1], catch: null }
  hooks.set(event, entry)
  return {
    catch: (handler) => {
      entry.catch = handler
    },
  }
})

const DOWNSTREAM = { 'tool.call': { result: 'ran' } }

/** Fires one hook as the host does: next() is the rest of the chain, and a throw goes to the .catch handler. */
async function fire(w, event, e, downstream = () => DOWNSTREAM[event] || {}) {
  const entry = hooks.get(event)
  const next = (ev) => {
    next.called = true
    return downstream(ev)
  }
  next.called = false
  try {
    return await entry.main(w.$, e, next)
  } catch (err) {
    if (!entry.catch) throw err
    next.error = err
    return entry.catch(w.$, e, next)
  }
}

// ---------------------------------------------------------------- the fake world behind `$`

class World {
  constructor() {
    serial += 1
    this.root = `/work/p${serial}`
    this.cwd = this.root
    this.paths = projectPaths(DATA, this.root)
    this.files = new Map()
    this.version = 1
    this.head = 'h1'
    this.tree = 't1'
    this.status = ' M calc.py\0'
    this.ancestor = true
    this.toolsOk = true
    this.adapter = out(PASS) // a run result, or a function that returns or throws one
    this.adapterRuns = 0
    this.adapterArgv = []
    this.hold = null
    this.duringRun = () => undefined
    this.logs = []
    this.diff = ''
    this.diffExit = 0
    this.remotes = ''
    this.revList = ''
    this.revExit = 0
    this.git = {} // argv prefix (after `git -C <root>`) -> answer, ahead of the defaults
    this.keyRun = () => out(KEY + '\n')
    this.toolRun = () => (this.toolsOk ? out('{"ok": true, "reasons": []}') : out('{"ok": false, "reasons": ["crapper is missing"]}', 1))
    this.vars = {}
    this.hookEnv = { CLAUDE_PLUGIN_DATA: DATA }
    this.broken = new Map() // $ call name -> { err, when(arg) }
    this.frozen = () => false // path -> true when writes there are dropped
    this.$ = this.dollar()
  }

  breakOp(name, when = () => true, err = new Error(`${name} failed`)) {
    this.broken.set(name, { err, when })
  }

  trip(name, arg) {
    const b = this.broken.get(name)
    if (b && b.when(arg)) throw b.err
  }

  put(path, text) {
    this.version += 1
    this.files.set(path, { text, version: this.version })
  }

  stateFiles() {
    return [...this.files.keys()].filter((p) => p.endsWith('/state.json'))
  }

  receiptFiles() {
    return [...this.files.keys()].filter((p) => p.endsWith('/receipt.json'))
  }

  gitAnswer(rest) {
    const answers = [
      ...Object.entries(this.git),
      ['rev-parse --show-toplevel', () => out(this.root + '\n')],
      ['rev-parse --verify -q HEAD', () => (this.head ? out(this.head + '\n') : out('', 1))],
      ['rev-parse --path-format=absolute', () => out(this.root + '/.git/index\n')],
      ['add -A', () => out()],
      ['write-tree', () => out(this.tree + '\n')],
      ['status', () => out(this.status)],
      ['merge-base --is-ancestor', () => out('', this.ancestor ? 0 : 1)],
      ['diff --name-only -z', () => out(this.diff, this.diffExit)],
      ['for-each-ref', () => out(this.remotes)],
      ['rev-list --boundary', () => out(this.revList, this.revExit)],
      ['hash-object', () => out('4b825dc\n')],
    ]
    const hit = answers.find(([prefix]) => rest.startsWith(prefix))
    return hit ? hit[1](rest) : out('', 1)
  }

  async run(argv) {
    if (argv[0] === 'git') return this.gitAnswer(argv.slice(3).join(' '))
    const all = argv.join(' ')
    if (all.includes('secrets.token_hex')) return this.keyRun()
    if (all.includes('scripts.ub_gates.setup_tools')) return this.toolRun()
    if (all.includes('scripts.ub_gates.adapter')) return this.runAdapter(argv)
    return out('', 127)
  }

  async runAdapter(argv) {
    this.adapterRuns += 1
    this.adapterArgv = argv
    if (this.hold) await this.hold
    this.duringRun()
    return typeof this.adapter === 'function' ? this.adapter() : this.adapter
  }

  read(path) {
    const f = this.files.get(path)
    if (!f) throw new Error('ENOENT: no such file')
    return f.text
  }

  write(path, text, opts = {}) {
    const f = this.files.get(path)
    if (opts.ifVersion === 0 && f) return { isSet: false, version: f.version }
    if (!this.frozen(path)) this.put(path, String(text))
    return opts.ifVersion === undefined ? undefined : { isSet: true, version: this.version }
  }

  remove(path, opts = {}) {
    const f = this.files.get(path)
    if (opts.ifVersion !== undefined && (!f || f.version !== opts.ifVersion)) return { isDeleted: false, version: f ? f.version : 0 }
    if (!f) throw new Error('ENOENT: no such file')
    this.files.delete(path)
    return opts.ifVersion === undefined ? undefined : { isDeleted: true, version: 0 }
  }

  stat(path) {
    const f = this.files.get(path)
    if (!f) throw new Error('ENOENT: no such file')
    return { version: f.version, size: f.text.length, isFile: true, isDirectory: false, isLink: false }
  }

  dollar() {
    const w = this
    const call = (name, fn) => async (...args) => {
      w.trip(name, args[0])
      return fn(...args)
    }
    return {
      plugin: { root: '/plugin' },
      process: { hookEnv: call('hookEnv', () => w.hookEnv), run: call('process.run', (argv) => w.run(argv)) },
      env: {
        get: (name) => {
          w.trip('env.sync', name) // a synchronous throw, which no .catch() on the call can absorb
          return call('env.get', (n) => w.vars[n])(name)
        },
      },
      session: { cwd: call('session.cwd', () => w.cwd) },
      ui: {
        log: (text) => {
          w.logs.push(String(text))
        },
      },
      command: { register: call('command.register', () => ({ command: 'ub-mode' })) },
      fs: {
        read: call('fs.read', (p) => w.read(p)),
        exists: call('fs.exists', (p) => w.files.has(p)),
        write: call('fs.write', (p, text, opts) => w.write(p, text, opts)),
        remove: call('fs.remove', (p, opts) => w.remove(p, opts)),
        stat: call('fs.stat', (p) => w.stat(p)),
        copy: call('fs.copy', () => undefined),
      },
    }
  }
}

// ---------------------------------------------------------------- helpers

const world = (setup = () => undefined) => {
  const w = new World()
  setup(w)
  return w
}
const command = (w, args, kind = 'composer') => fire(w, 'command.run', { command: 'ub-mode', args, origin: { kind } })
async function enabled(setup, args = 'enable') {
  const w = world(setup)
  await command(w, args)
  return w
}
const base = (w, extra) => ({ session_id: 's1', transcript_path: '/t', cwd: w.root, ...extra })
const stop = (w, extra) => fire(w, 'classic.Stop', base(w, { hook_event_name: 'Stop', stop_hook_active: false, ...extra }))
const task = (w) => fire(w, 'classic.TaskCompleted', base(w, { hook_event_name: 'TaskCompleted', task_id: '1', task_subject: 'x' }))
const subagent = (w, phase, id, extra) => fire(w, `classic.Subagent${phase}`, base(w, { hook_event_name: `Subagent${phase}`, agent_id: id, ...extra }))
const toolCall = (w, e) => fire(w, 'tool.call', e)
const bash = (w, cmd) => toolCall(w, { tool: 'Bash', command: cmd })
const textOf = async (pending) => (await pending).text
/** The named string field of a hook result, '' when it has none. */
const fieldOf = (name) => async (pending) => {
  const r = await pending
  return r && typeof r[name] === 'string' ? r[name] : ''
}
const blockOf = fieldOf('block')
const denyOf = fieldOf('deny')
async function until(done) {
  for (let i = 0; i < 500 && !done(); i++) await tick()
}
function holdAdapter(w) {
  let release = () => undefined
  w.hold = new Promise((resolve) => {
    release = resolve
  })
  return () => release()
}

// ---------------------------------------------------------------- first: no data folder, nothing ON

test('with no plugin data folder nothing is gated, guarded or toggled', async () => {
  const w = world((x) => x.breakOp('hookEnv'))
  assert.deepEqual(await stop(w), {})
  // A hook that throws while ub-mode is not known to be ON passes the event on.
  w.breakOp('session.cwd')
  assert.deepEqual(await stop(w, { cwd: undefined }), {})
  assert.deepEqual(await subagent(w, 'Start', 'a0', { cwd: undefined }), {})
  assert.deepEqual(await bash(w, 'git commit -m x'), { result: 'ran' })
  w.broken.clear()
  w.hookEnv = { CLAUDE_PLUGIN_DATA: 7 }
  assert.match(await textOf(command(w, 'status')), /not inside a git repository/)
})

// Second on purpose: the module makes its tmp folder at the first snapshot of the session, and no hook has seen
// ub-mode ON before this test.
test('the first snapshot of the session makes the tmp folder once, and the git guard alone marks the mode ON', async () => {
  const w = await enabled()
  assert.match(await denyOf(bash(w, 'git commit -m x')), /git commit refused/)
  assert.equal(w.files.has(`${w.paths.tmp}/.keep`), true)
  // Only the guard saw ub-mode ON, so a guard that then fails still refuses git.
  w.breakOp('env.sync')
  assert.match(await denyOf(bash(w, 'git commit -m x')), /receipt check for this git command failed/)
  const later = await enabled()
  assert.match(await denyOf(bash(later, 'git commit -m x')), /git commit refused/)
  assert.equal(later.files.has(`${later.paths.tmp}/.keep`), false)
})

test('outside a git repository a stop passes and the command changes nothing', async () => {
  const setups = [
    (w) => {
      w.git['rev-parse --show-toplevel'] = () => out('', 128)
    },
    (w) => {
      w.git['rev-parse --show-toplevel'] = boom()
    },
    (w) => {
      w.cwd = ''
    },
  ]
  for (const setup of setups) {
    const w = world(setup)
    assert.deepEqual(await stop(w, { cwd: undefined }), {})
    assert.match(await textOf(command(w, 'enable')), /not inside a git repository/)
    assert.equal(w.files.size, 0)
  }
})

// ---------------------------------------------------------------- the cases of tests/mod/ub-mode.test.ts

test('off by default: a stop passes and nothing runs', async () => {
  const w = world()
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.adapterRuns, 0)
  assert.equal(w.stateFiles().length, 0)
})

test('enable, status and disable persist and are idempotent', async () => {
  const w = world()
  assert.match(await textOf(command(w, 'enable')), new RegExp(`ON for ${w.root}`))
  const first = w.files.get(w.paths.state).version
  assert.match(await textOf(command(w, 'enable')), /already ON/)
  assert.equal(w.files.get(w.paths.state).version, first)
  assert.match(await textOf(command(w, 'status')), /mode: ON\n/)
  assert.match(await textOf(command(w, 'disable')), new RegExp(`OFF for ${w.root}`))
  assert.match(await textOf(command(w, 'disable')), /already OFF/)
  assert.match(await textOf(command(w, 'status')), /mode: OFF\n/)
})

test('a toggle that is not typed at the terminal is refused; bad input changes nothing', async () => {
  const w = world()
  for (const kind of ['sdk', 'plugin', 'unclassified']) assert.match(await textOf(command(w, 'enable', kind)), /refused/)
  assert.match(await textOf(command(w, 'on')), /Nothing changed/)
  assert.match(await textOf(command(w, 'enable relative/path')), /Nothing changed/)
  assert.equal(w.stateFiles().length, 0)
  assert.match(await textOf(command(w, 'status', 'sdk')), /mode: OFF \(default\)/)
  // No origin at all counts as unknown, which may neither toggle nor read the status.
  assert.match(await textOf(fire(w, 'command.run', { command: 'ub-mode', args: 'enable' })), /enable refused.*from unknown/)
  assert.match(await textOf(fire(w, 'command.run', { command: 'ub-mode', args: '' })), /status refused for a request from unknown/)
})

test('red blocks, and the same tree is not rerun', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const first = await blockOf(stop(w))
  assert.match(first, /verdict FAIL/)
  assert.match(first, /CRAP 10 or more/)
  assert.match(await blockOf(stop(w)), /nothing was rerun/)
  assert.equal(w.adapterRuns, 1)
  assert.equal(w.receiptFiles().length, 0)
})

test('green writes a receipt and releases once; an unchanged tree passes with no run', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.receiptFiles().length, 1)
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.adapterRuns, 1)
  assert.match(await textOf(command(w, 'status')), /receipt: current/)
})

test('a forged receipt is refused and the gates run', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const forged = { v: 1, root: w.root, base: 'h1', tree: 't1', verdict: 'PASS', report: '', at: 'x', mac: '0'.repeat(64) }
  w.put(w.paths.receipt, JSON.stringify(forged))
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.equal(w.adapterRuns, 1)
  assert.match(await textOf(command(w, 'status')), /seal does not match/)
})

test('a stale receipt is refused after the tree changes', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  w.tree = 't2'
  w.adapter = out(FAIL, 1)
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.equal(w.adapterRuns, 2)
})

test('git commit and push: refused without a current receipt, allowed with one, also after the commit', async () => {
  const w = await enabled()
  assert.match(await denyOf(bash(w, 'git commit -am wip')), /git commit refused/)
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(await denyOf(bash(w, 'git commit -am wip')), '')
  w.head = 'h2'
  w.status = ''
  assert.equal(await denyOf(bash(w, 'git push origin main')), '')
  // HEAD is not a descendant of the receipt base, whether git says so or cannot say.
  for (const answer of [() => out('', 1), boom()]) {
    w.git['merge-base'] = answer
    assert.match(await denyOf(bash(w, 'git push origin main')), /git push refused/)
  }
})

test('the model cannot touch the state folder or call the toggle, even when the mode is off', async () => {
  const w = world()
  assert.match(await denyOf(toolCall(w, { tool: 'Write', file_path: DATA + '/ub-mode/projects/x/state.json', content: '{}' })), /state folder/)
  assert.match(await denyOf(bash(w, 'cat "${CLAUDE_PLUGIN_DATA}/ub-mode/key"')), /state folder/)
  assert.match(await denyOf(toolCall(w, { tool: 'Skill', skill: 'ub-mode-gates:ub-mode', args: 'disable' })), /only the owner/)
  assert.equal(await denyOf(toolCall(w, { tool: 'Read', file_path: w.root + '/calc.py' })), '')
  assert.equal(await denyOf(bash(w, 'ls')), '')
})

test('an unavailable tool folder blocks and is never a pass', async () => {
  const w = await enabled((x) => {
    x.toolsOk = false
  })
  const r = await blockOf(stop(w))
  assert.match(r, /could not run/)
  assert.match(r, /crapper is missing/)
  assert.equal(w.adapterRuns, 0)
  assert.equal(w.receiptFiles().length, 0)
})

test('disable releases a stop held by a running gate', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const release = holdAdapter(w)
  const held = stop(w)
  await until(() => w.adapterRuns > 0)
  assert.equal(w.adapterRuns, 1)
  try {
    assert.match(await textOf(command(w, 'disable')), /let go/)
    assert.equal(await blockOf(held), '')
  } finally {
    release()
  }
  await until(() => !w.files.has(w.paths.lock))
  assert.equal(w.receiptFiles().length, 0)
})

test('a change with no Python source passes with a note and a receipt', async () => {
  const w = await enabled((x) => {
    x.status = ' M README.md\0?? web/app.ts\0'
  })
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.adapterRuns, 0)
  assert.equal(w.receiptFiles().length, 1)
  assert.match(w.logs.join('\n'), /web\/app\.ts/)
})

test('a red task completion is never let through; a red stop is, unverified, after repeated blocks', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  for (let i = 0; i < 5; i++) assert.match(await blockOf(task(w)), /FAIL/)
  await command(w, 'enable')
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /FAIL/)
  assert.equal(await blockOf(stop(w)), '')
  assert.match(w.logs.join('\n'), /NOT verified/)
  assert.match(await denyOf(bash(w, 'git commit -m x')), /git commit refused/)
})

test('a subagent that changed nothing is not held; one that changed the tree is', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 'a1')
  assert.equal(await blockOf(subagent(w, 'Stop', 'a1')), '')
  assert.equal(w.adapterRuns, 0)
  await subagent(w, 'Start', 'a2')
  w.tree = 't2'
  assert.match(await blockOf(subagent(w, 'Stop', 'a2')), /verdict FAIL/)
})

test('one run at a time: a live lock of another session blocks without running', async () => {
  const w = await enabled()
  w.put(w.paths.lock, JSON.stringify({ owner: 'other', startedAt: Date.now(), deadline: Date.now() + 600000 }))
  // A busy block does not count toward the release after repeated blocks: every one of these stays blocked.
  for (let i = 0; i < 5; i++) assert.match(await blockOf(stop(w)), /already in progress/)
  assert.equal(w.adapterRuns, 0)
})

test('a hand-edited state file counts as ON, and disable rewrites it', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  w.put(w.paths.state, JSON.stringify({ ...JSON.parse(w.files.get(w.paths.state).text), enabled: false }))
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.match(await textOf(command(w, 'status')), /cannot be trusted/)
  assert.match(await textOf(command(w, 'disable')), /OFF for/)
  assert.match(await textOf(command(w, 'status')), /mode: OFF\n/)
})

test('a report whose exit code disagrees with its verdict is not trusted', async () => {
  const w = await enabled((x) => {
    x.adapter = out(PASS, 1)
  })
  assert.match(await blockOf(stop(w)), /does not match its verdict/)
  assert.equal(w.receiptFiles().length, 0)
})

test('a clean tree passes with no run and its receipt allows the push', async () => {
  const w = await enabled((x) => {
    x.status = ''
  })
  assert.match(await denyOf(bash(w, 'git push')), /git push refused/)
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.adapterRuns, 0)
  assert.equal(await denyOf(bash(w, 'git push')), '')
})

test('an edit and a commit in one command do not slip through: the next stop gates what changed since the receipt', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(await denyOf(bash(w, 'sed -i s/1/2/ calc.py && git commit -am x')), '')
  Object.assign(w, { tree: 't2', head: 'h2', status: '', diff: 'calc.py\0', adapter: out(FAIL, 1) })
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.match(w.adapterArgv.join(' '), /--changed calc\.py/)
  assert.match(await denyOf(bash(w, 'git push')), /git push refused/)
})

test('the gate runner is the pinned interpreter of the tool folder', async () => {
  const w = await enabled(undefined, 'enable /opt/ub-tools')
  await stop(w)
  assert.equal(w.adapterArgv[0], '/opt/ub-tools/envs/ub/bin/python')
  assert.match(await textOf(command(w, 'status')), /gate runner interpreter: \/opt\/ub-tools\/envs\/ub\/bin\/python/)
})

test('a file that only quotes the state folder path in its text can be written', async () => {
  const w = world()
  const call = { tool: 'Write', file_path: w.root + '/notes.md', content: 'state is in ${CLAUDE_PLUGIN_DATA}/ub-mode/ and ' + DATA + '/ub-mode/key' }
  assert.equal(await denyOf(toolCall(w, call)), '')
})

test('a cached run that could not finish is not reported as a code problem', async () => {
  const w = await enabled((x) => {
    x.adapter = out('', 1)
  })
  assert.match(await blockOf(stop(w)), /could not run/)
  const again = await blockOf(stop(w))
  assert.match(again, /nothing was rerun/)
  assert.doesNotMatch(again, /Fix the code/)
  assert.equal(w.adapterRuns, 1)
})

test('a failed diff since the receipt blocks, runs nothing and leaves the old receipt as it was', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  const before = w.files.get(w.paths.receipt).text
  const runs = w.adapterRuns
  Object.assign(w, { tree: 't2', head: 'h2', status: '', diffExit: 1 })
  assert.match(await blockOf(stop(w)), /could not list what changed since the last receipt/)
  assert.equal(w.files.get(w.paths.receipt).text, before)
  assert.equal(w.adapterRuns, runs)
  assert.match(await denyOf(bash(w, 'git push')), /git push refused/)
})

test('commits made while the mode was off are gated at the first stop after enable', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: '', remotes: 'refs/remotes/origin/main', revList: 'h1\n-h0\n', diff: 'calc.py\0', adapter: out(FAIL, 1) })
  })
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.match(w.adapterArgv.join(' '), /--changed calc\.py/)
  assert.match(await denyOf(bash(w, 'git push')), /git push refused/)
})

test('when git cannot list the unpushed commits the stop blocks and writes no receipt', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: '', remotes: 'refs/remotes/origin/main', revExit: 128 })
  })
  assert.match(await blockOf(stop(w)), /could not run/)
  assert.deepEqual(w.receiptFiles(), [])
  assert.equal(w.adapterRuns, 0)
})

test('a push is refused while gated files differ from HEAD, a commit is not', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  w.diff = 'calc.py\0'
  assert.match(await denyOf(bash(w, 'git push')), /differ from HEAD/)
  assert.equal(await denyOf(bash(w, 'git commit -am x')), '')
  w.diff = 'notes.md\0'
  assert.equal(await denyOf(bash(w, 'git push')), '')
  w.diffExit = 1
  assert.match(await denyOf(bash(w, 'git push')), /could not compare HEAD/)
})

// ---------------------------------------------------------------- error paths and races

test('the range to gate when no receipt can say: unpushed commits, the empty tree, or a git failure', async () => {
  const remotes = 'refs/remotes/origin/main'
  const cases = [
    { name: 'remote refs unreadable', git: { 'for-each-ref': () => out('', 1) }, expect: /could not list what changed since/ },
    { name: 'no commit shared with a remote', remotes, revList: 'h1\n', diff: 'calc.py\0', expect: /verdict FAIL/ },
    { name: 'empty tree unknown', remotes, revList: 'h1\n', git: { 'hash-object': () => out('', 1) }, expect: /could not list what changed since/ },
    { name: 'a base diff fails', remotes, revList: 'h1\n-h0\n', diffExit: 1, expect: /could not list what changed since/ },
    { name: 'everything pushed', remotes, revList: '', expect: null },
  ]
  for (const { name, expect, ...knobs } of cases) {
    const w = await enabled((x) => Object.assign(x, { status: '', adapter: out(FAIL, 1) }, knobs))
    const got = await blockOf(stop(w))
    if (expect) assert.match(got, expect, name)
    else assert.deepEqual([got, w.receiptFiles().length], ['', 1], name)
  }
})

test('a stale receipt whose tree git no longer has is diffed from its base commit', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  Object.assign(w, { tree: 't2', head: 'h2', status: '', diff: 'calc.py\0', adapter: out(FAIL, 1) })
  w.git['diff --name-only -z --no-renames --diff-filter=d t1'] = () => out('', 128)
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.match(w.adapterArgv.join(' '), /--changed calc\.py/)
})

test('an expired or unreadable lock is taken over; when the takeover fails the stop waits', async () => {
  const expired = JSON.stringify({ owner: 'other', startedAt: 1, deadline: 2 })
  const cases = [
    ['expired', expired, () => undefined, false],
    ['not JSON', 'garbage', () => undefined, false],
    ['stat fails', expired, (w) => w.breakOp('fs.stat'), true],
    ['the takeover loses', expired, (w) => w.breakOp('fs.remove', (p) => p === w.paths.lock), true],
    ['write fails', expired, (w) => w.breakOp('fs.write', (p) => p === w.paths.lock), true],
  ]
  for (const [name, lock, setup, busy] of cases) {
    const w = await enabled()
    w.put(w.paths.lock, lock)
    setup(w)
    const got = await blockOf(stop(w))
    assert.equal(/already in progress/.test(got), busy, `${name}: ${got}`)
    assert.equal(w.adapterRuns, busy ? 0 : 1, name)
  }
})

test('a second stop during a run waits, and status shows the run and then the red result', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const release = holdAdapter(w)
  const first = stop(w)
  await until(() => w.adapterRuns > 0)
  try {
    assert.match(await blockOf(stop(w)), /already in progress/)
    assert.match(await textOf(command(w, 'status')), /gate run: in progress for \d+ s/)
  } finally {
    release()
  }
  assert.match(await blockOf(first), /verdict FAIL/)
  assert.match(await textOf(command(w, 'status')), /red for this work tree/)
})

test('a run stopped while the mode stays ON blocks, and its lock goes when the run ends', async () => {
  const w = await enabled()
  const release = holdAdapter(w)
  const held = stop(w)
  await until(() => w.adapterRuns > 0)
  w.frozen = (p) => p === w.paths.state // the OFF write is lost, as if another terminal turned it back ON
  try {
    assert.match(await textOf(command(w, 'disable')), /let go/)
    assert.match(await blockOf(held), /stopped before it finished/)
    assert.equal(w.files.has(w.paths.lock), true)
  } finally {
    release()
  }
  await until(() => !w.files.has(w.paths.lock))
  assert.equal(w.files.has(w.paths.lock), false)
  assert.equal(w.receiptFiles().length, 0)
})

test('a gate run that throws or ends on another tree writes no receipt', async () => {
  const w = await enabled((x) => {
    x.adapter = boom('spawn failed')
  })
  assert.match(await blockOf(stop(w)), /did not finish: spawn failed/)
  assert.match(await blockOf(stop(w)), /nothing was rerun/)
  const moved = await enabled((x) => {
    x.duringRun = () => {
      x.tree = 't9'
    }
    x.breakOp('fs.write', (p) => p === x.paths.report)
  })
  assert.match(await blockOf(stop(moved)), /changed while the gates ran/)
  assert.equal(moved.receiptFiles().length + w.receiptFiles().length, 0)
})

test('a work tree git cannot fingerprint blocks the stop and refuses git commit', async () => {
  const breaks = [
    ['rev-parse --verify -q HEAD', boom()],
    ['add -A', () => out('', 1)],
    ['add -A', boom()],
    ['write-tree', () => out('', 1)],
  ]
  for (const [prefix, answer] of breaks) {
    const w = await enabled()
    w.git[prefix] = answer
    await subagent(w, 'Start', `s-${w.root}`)
    assert.match(await blockOf(stop(w)), /could not fingerprint/, prefix)
    assert.match(await denyOf(bash(w, 'git commit -m x')), /could not be fingerprinted/, prefix)
    assert.match(await textOf(command(w, 'status')), /receipt: unknown/, prefix)
  }
})

test('a repository with no commit gates its status; index copy and cleanup failures do not matter', async () => {
  const setups = [
    (x) => {
      x.head = ''
      x.git['rev-parse --path-format=absolute'] = () => out('', 1)
      x.breakOp('fs.remove')
    },
    (x) => x.breakOp('fs.copy'),
  ]
  for (const setup of setups) {
    const w = await enabled(setup)
    assert.equal(await blockOf(stop(w)), '')
    assert.deepEqual([w.adapterRuns, w.receiptFiles().length], [1, 1])
  }
})

test('a state or receipt file that exists but cannot be read is never trusted', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  w.breakOp('fs.read', (p) => p === w.paths.state || p === w.paths.receipt)
  w.breakOp('fs.exists', (p) => p === w.paths.receipt)
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  const status = await textOf(command(w, 'status'))
  assert.match(status, /the state file cannot be read/)
  assert.match(status, /receipt: unreadable/)
})

test('a tool check that cannot run blocks the stop', async () => {
  const w = await enabled((x) => {
    x.toolRun = boom('no python')
  })
  assert.match(await blockOf(stop(w)), /the tool check could not run: no python/)
  assert.equal(w.adapterRuns, 0)
})

test('a seal key that cannot be made or read fails the command and writes no state', async () => {
  const setups = [
    [(w) => (w.keyRun = () => out('', 1)), /command failed \(error\)/],
    [(w) => (w.keyRun = () => Promise.reject({ kind: 'timeout' })), /command failed \(timeout\)/],
    [(w) => w.put(w.paths.key, 'junk\n'), /command failed \(error\)/],
  ]
  for (const [setup, expected] of setups) {
    const w = world(setup)
    assert.match(await textOf(command(w, 'enable')), expected)
    assert.equal(w.stateFiles().length, 0)
  }
})

test('a hook that fails while the mode is ON blocks the stop and refuses git, the guard included', async () => {
  const w = await enabled((x) => {
    x.status = ''
  })
  // No key: the state seal cannot be checked (so ON) and the receipt cannot be sealed (so the hook throws).
  w.files.delete(w.paths.key)
  w.keyRun = () => out('', 1)
  assert.match(await blockOf(stop(w)), /gate check itself failed \(error\)/)
  w.breakOp('env.sync')
  assert.match(await denyOf(bash(w, 'git commit -m x')), /receipt check for this git command failed/)
  assert.match(await denyOf(toolCall(w, { tool: 'Write', file_path: `${DATA}/ub-mode/key`, content: 'x' })), /state folder/)
  assert.deepEqual(await toolCall(w, { tool: 'Read', file_path: `${w.root}/calc.py` }), { result: 'ran' })
})

test('a failure further down the chain is passed on, not reported as a ub-mode failure', async () => {
  const w = world()
  const once = (value) => {
    let thrown = false
    return () => {
      if (thrown) return value
      thrown = true
      throw new Error('downstream')
    }
  }
  assert.deepEqual(await fire(w, 'classic.Stop', base(w), once({})), {})
  assert.deepEqual(await fire(w, 'classic.SubagentStart', base(w, { agent_id: 'd1' }), once({})), {})
  assert.deepEqual(await fire(w, 'tool.call', { tool: 'Read', file_path: '/x' }, once({ result: 'ran' })), { result: 'ran' })
})

test('session start registers /ub-mode, and a failed registration is logged, not fatal', async () => {
  for (const broken of [false, true]) {
    const w = world((x) => broken && x.breakOp('command.register'))
    assert.deepEqual(await fire(w, 'session.start', {}), {})
    assert.equal(w.logs.some((l) => l.includes('could not register /ub-mode')), broken)
  }
})

test('enable keeps the pinned tool folder until a new one is named; UB_GATES_TOOLS is the fallback', async () => {
  const w = world((x) => {
    x.vars.UB_GATES_TOOLS = '/env/tools'
  })
  const steps = [
    ['enable', /tool folder: \/env\/tools/],
    ['enable /opt/a', /ON for/],
    ['enable', /already ON/],
    ['status', /interpreter: \/opt\/a\/envs\/ub\/bin\/python/],
    ['disable', /OFF for/],
    ['enable', /ON for/],
    ['status', /interpreter: \/opt\/a\/envs\/ub\/bin\/python/],
  ]
  for (const [args, expected] of steps) assert.match(await textOf(command(w, args)), expected, args)
})

// ---------------------------------------------------------------- exact results and effects

test('a green run lets the stop go with no block field, logs the run and keeps the report; the next stop passes on the receipt', async () => {
  const w = await enabled()
  assert.deepEqual(await stop(w), {})
  assert.ok(w.logs.includes(`running the UB gates on ${w.root} (at most 10 min)`), w.logs.join('\n'))
  assert.ok(w.logs.includes('UB gates PASS: receipt written for this work tree.'), w.logs.join('\n'))
  assert.equal(w.files.get(w.paths.report).text, PASS)
  assert.deepEqual(await stop(w), {})
  assert.equal(w.adapterRuns, 1)
})

test('the receipt of a tree with nothing to gate names why: CLEAN or NO_PYTHON', async () => {
  for (const [status, verdict] of [['', 'CLEAN'], [' M README.md\0', 'NO_PYTHON']]) {
    const w = await enabled((x) => {
      x.status = status
    })
    assert.deepEqual(await stop(w), {})
    assert.equal(JSON.parse(w.files.get(w.paths.receipt).text).verdict, verdict)
  }
})

test('stops that wait on a run of this session are never let through, however many, and status shows the run age in seconds', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const realNow = Date.now
  let clock = 1000000
  Date.now = () => clock
  const release = holdAdapter(w)
  try {
    const first = stop(w)
    await until(() => w.adapterRuns > 0)
    for (let i = 0; i < 5; i++) assert.match(await blockOf(stop(w)), /already in progress/, `stop ${i}`)
    clock += 7000
    assert.match(await textOf(command(w, 'status')), /\ngate run: in progress for 7 s\n/)
    release()
    assert.match(await blockOf(first), /verdict FAIL/)
  } finally {
    release()
    Date.now = realNow
  }
})

test('a stop released by disable passes with no block field and logs why; the disable text is exact', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const release = holdAdapter(w)
  const held = stop(w)
  await until(() => w.adapterRuns > 0)
  try {
    assert.equal(await textOf(command(w, 'disable')), `ub-mode: OFF for ${w.root}. A gate run that held a stop was let go; its result is dropped.`)
    assert.deepEqual(await held, {})
  } finally {
    release()
  }
  await until(() => !w.files.has(w.paths.lock))
  assert.ok(w.logs.includes('ub-mode was turned off during the gate run; its result was dropped.'), w.logs.join('\n'))
  const quiet = await enabled()
  assert.equal(await textOf(command(quiet, 'disable')), `ub-mode: OFF for ${quiet.root}.`)
})

test('a red stop let through names the number of blocks it took', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /FAIL/)
  assert.deepEqual(await stop(w), {})
  assert.ok(w.logs.some((l) => l.startsWith('stop let through after 3 blocks on an unchanged work tree')), w.logs.join('\n'))
})

test('an unchanged subagent passes with no block field, once: its start tree is then dropped', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 'b1')
  assert.deepEqual(await subagent(w, 'Stop', 'b1'), {})
  assert.match(await blockOf(subagent(w, 'Stop', 'b1')), /verdict FAIL/)
})

test('a subagent started while ub-mode was off is gated at its stop', async () => {
  const w = world((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 'c1')
  await command(w, 'enable')
  assert.match(await blockOf(subagent(w, 'Stop', 'c1')), /verdict FAIL/)
})

test('a stop reads the folder its event names, and an empty one as the session folder', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  w.breakOp('session.cwd')
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  w.broken.clear()
  assert.match(await blockOf(stop(w, { cwd: '' })), /nothing was rerun/)
})

test('a seal key from a key run that did not exit 0 is not used', async () => {
  const w = world((x) => {
    x.keyRun = () => out(KEY + '\n', 1)
  })
  assert.match(await textOf(command(w, 'enable')), /command failed \(error\)/)
  assert.deepEqual([w.stateFiles().length, w.files.has(w.paths.key)], [0, false])
})

test('the snapshot seeds its temporary index from the real one only when git names it', async () => {
  for (const named of [true, false]) {
    const w = await enabled((x) => {
      x.status = ''
    })
    if (!named) w.git['rev-parse --path-format=absolute'] = () => out('', 1)
    const copies = []
    w.breakOp('fs.copy', (src) => {
      copies.push(src)
      return false
    })
    await stop(w)
    assert.deepEqual(copies, named ? [`${w.root}/.git/index`] : [], String(named))
  }
})

test('unpushed commits are diffed from the boundary commit itself', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: '', remotes: 'refs/remotes/origin/main', revList: 'h1\n-h0\n', adapter: out(FAIL, 1) })
    x.git['diff --name-only -z --no-renames --diff-filter=d h0 '] = () => out('calc.py\0')
  })
  assert.match(await blockOf(stop(w)), /verdict FAIL/)
  assert.match(w.adapterArgv.join(' '), /--changed calc\.py/)
})

test('a stop event with no payload is passed on', async () => {
  assert.deepEqual(await fire(world(), 'classic.Stop', null), {})
})

test('the git guard: off or outside a repository allows git; only a Bash command that commits or pushes is read', async () => {
  assert.deepEqual(await bash(world(), 'git commit -m x'), { result: 'ran' })
  const outside = world((x) => {
    x.git['rev-parse --show-toplevel'] = () => out('', 128)
  })
  assert.deepEqual(await bash(outside, 'git commit -m x'), { result: 'ran' })
  const on = await enabled()
  assert.deepEqual(await toolCall(on, { tool: 'Task', command: 'git commit -m x' }), { result: 'ran' })
  // A Bash command with no commit or push makes no guard lookup at all.
  const lookups = []
  on.breakOp('session.cwd', (arg) => {
    lookups.push(arg)
    return false
  })
  assert.deepEqual(await bash(on, 'ls'), { result: 'ran' })
  assert.equal(lookups.length, 0)
  // A guard that fails refuses only a Bash command that commits or pushes.
  on.breakOp('env.sync')
  assert.deepEqual(await bash(on, 'ls'), { result: 'ran' })
  assert.deepEqual(await toolCall(on, { tool: 'Task', command: 'git push' }), { result: 'ran' })
})

test('session start registers /ub-mode as an immediate command', async () => {
  const w = world()
  const seen = []
  w.breakOp('command.register', (spec) => {
    seen.push(spec)
    return false
  })
  await fire(w, 'session.start', {})
  const spec = { name: 'ub-mode', description: 'Owner switch for the automatic UB gates in this project', argumentHint: 'enable [tool folder] | disable | status', immediate: true }
  assert.deepEqual(seen, [spec])
})

// Last on purpose: the module keeps the first HOME it reads for the rest of the session.
test('the home spelling of the state folder is refused', async () => {
  const w = world((x) => {
    x.vars.HOME = DATA
  })
  assert.match(await denyOf(bash(w, 'cat ~/ub-mode/key')), /state folder/)
})
