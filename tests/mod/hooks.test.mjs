// Wiring tests of hooks/ub-mode.mjs under plain node (TRDD-HAQ8AU6A). Run from the repo root:
//   node --test tests/mod/hooks.test.mjs
// A port of tests/mod/ub-mode.test.ts (the mods test kit version) plus the error paths, so a coverage run with node
// alone reaches the hooks module. A fake `on` collects the hooks register() installs and a fake `$` answers git,
// python3 and the file system from memory: no process, file or socket is opened.
// The hooks module keeps session state at module level (caches, red results, block counts, the running gates) and
// one import serves every test here, so each test works in a project folder of its own (World.root). Tests run in
// file order: the first one needs the plugin data folder still unknown to the module, and no project ON yet.
import { after, test } from 'node:test'
import assert from 'node:assert/strict'
import { register } from '../../hooks/ub-mode.mjs'
import { projectPaths, sealAccepted } from '../../hooks/ub-mode-logic.mjs'
import { RUNNER_SUMS } from '../../hooks/runner-sums.mjs'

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

// ---------------------------------------------------------------- what each process call must carry

// Literals on purpose: a value taken from the hooks module would agree with whatever that module says.
const GIT_LIMIT = 60000
const INDEX = /^\/data\/ub-mode\/tmp\/[a-z0-9]+-[a-z0-9]+\.index$/
const GRANTS = ['--allow-project-python', '--allow-collection', '--allow-baseline', '--allow-crapper-coverage', '--allow-mutation-sweep']
const KEY_CALL = ['python3', '-I', '-c', 'import secrets; print(secrets.token_hex(32))']
const FROM_PLUGIN = { cwd: '/plugin', env: { PYTHONPATH: '/plugin' } }
const worlds = []

/** Both sides carry the command line, so that a failure says which call was wrong. */
const same = (argv, actual, wanted) => assert.deepStrictEqual([argv.join(' '), actual], [argv.join(' '), wanted])

/** A git call: the folder of -C, the time limit, and for the two calls that write an index, the temporary one. */
function checkGit(w, argv, init) {
  const [, flag, folder, ...rest] = argv
  const command = rest.join(' ')
  same(argv, flag, '-C')
  if (command === 'rev-parse --show-toplevel') same(argv, folder === w.root || w.tops.has(folder), true)
  else same(argv, folder, w.root)
  if (command !== 'add -A' && command !== 'write-tree') return same(argv, init, { timeoutMs: GIT_LIMIT })
  const index = String(init?.env?.GIT_INDEX_FILE)
  assert.match(index, INDEX, argv.join(' '))
  same(argv, init, { timeoutMs: GIT_LIMIT, env: { GIT_INDEX_FILE: index } })
  // Each snapshot has an index of its own, and writes the tree of the one it added to.
  same(argv, w.indexes.get(index), command === 'add -A' ? undefined : true)
  w.indexes.set(index, command === 'add -A')
}

/** A python3 or gate runner call: its command line, folder, environment and time limit. */
function checkPython(w, argv, init) {
  if (argv.includes('scripts.ub_gates.adapter')) {
    same(argv, init, { ...FROM_PLUGIN, timeoutMs: 600000 })
    same(argv, argv.slice(1, 6), ['-B', '-m', 'scripts.ub_gates.adapter', '--root', w.root])
    return same(argv, argv.slice(-7), ['--seconds', '540', ...GRANTS])
  }
  if (argv.includes('scripts.ub_gates.setup_tools')) {
    same(argv, init, { ...FROM_PLUGIN, timeoutMs: 120000 })
    return same(argv, [...argv.slice(0, 5), ...argv.slice(6)], ['python3', '-B', '-m', 'scripts.ub_gates.setup_tools', '--root', '--check'])
  }
  same(argv, init, { timeoutMs: 20000 })
  // The other call hashes the released files: -I keeps python3 off the files it judges.
  if (argv[3].includes('hashlib')) return same(argv, [...argv.slice(0, 3), argv[4]], ['python3', '-I', '-c', '/plugin'])
  return same(argv, argv, KEY_CALL)
}

/** Run outside the hooks, which catch what a process call throws and would go on as if git had failed. */
function checkCalls(w) {
  for (const [argv, init] of w.calls.splice(0)) (argv[0] === 'git' ? checkGit : checkPython)(w, argv, init)
}

// A run that goes on after its stop was answered makes calls that no later fire() sees.
after(() => worlds.forEach(checkCalls))

// ---------------------------------------------------------------- the fake `on`

const hooks = new Map()
register((event, ...rest) => {
  const entry = { main: rest[rest.length - 1], matcher: rest.length > 1 ? rest[0] : null, catch: null }
  hooks.set(event, entry)
  return {
    catch: (handler) => {
      entry.catch = handler
    },
  }
})

const DOWNSTREAM = { 'tool.call': { result: 'ran' } }
const ANSWER = { 'tool.call': 'deny', 'command.run': 'text', 'agent.report': 'text' } // the field of a hook's own answer, block for the classic events

/** Fires one hook as the host does: next() is the rest of the chain, and a throw goes to the .catch handler. */
async function fire(w, event, e, downstream = () => DOWNSTREAM[event] || {}) {
  let passed
  const next = (ev) => {
    next.called = true
    passed = downstream(ev)
    return passed
  }
  next.called = false
  const result = await answer(w, hooks.get(event), e, next)
  checkCalls(w)
  // A hook answers with a text in the field of its event, or lets the event go by returning what next() gave. Anything
  // else, such as { block: undefined } or no result, would read as let through in the tests below.
  const said = result ? result[ANSWER[event] || 'block'] : ''
  const hasAnswered = typeof said === 'string' && said !== ''
  assert.ok(hasAnswered || (next.called && result === passed), `${event} neither answered nor passed on: ${JSON.stringify(result)}`)
  return result
}

async function answer(w, entry, e, next) {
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
    this.removed = '' // git diff --raw -z output for the files a base has and the tree lacks
    this.removedExit = 0
    this.remotes = ''
    this.revList = ''
    this.revExit = 0
    this.git = {} // argv prefix (after `git -C <root>`) -> answer, ahead of the defaults
    this.keyRun = () => out(KEY + '\n')
    this.sums = {} // file name -> answer of the hash call in place of the released sum
    this.sumsRun = () => out(JSON.stringify({ ...RUNNER_SUMS, ...this.sums }))
    this.started = [] // the runner modules that were started, in order
    this.toolRun = () => (this.toolsOk ? out('{"ok": true, "reasons": []}') : out('{"ok": false, "reasons": ["crapper is missing"]}', 1))
    this.vars = {}
    this.hookEnv = { CLAUDE_PLUGIN_DATA: DATA }
    this.broken = new Map() // $ call name -> { err, when(arg) }
    this.frozen = () => false // path -> true when writes there are dropped
    this.calls = [] // [argv, init] of each process call that fire() has not checked yet
    this.tops = new Map() // folder given to git -C -> its top level, for folders other than the root
    this.indexes = new Map() // temporary index -> true between its add -A and its write-tree
    this.copies = [] // [from, to] of each file copy
    this.dropped = [] // each path given to fs.remove
    worlds.push(this)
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

  gitAnswer(rest, folder) {
    const answers = [
      ...Object.entries(this.git),
      ['rev-parse --show-toplevel', () => out((this.tops.get(folder) ?? this.root) + '\n')],
      ['rev-parse --verify -q HEAD', () => (this.head ? out(this.head + '\n') : out('', 1))],
      ['rev-parse --path-format=absolute', () => out(this.root + '/.git/index\n')],
      ['add -A', () => out()],
      ['write-tree', () => out(this.tree + '\n')],
      ['status', () => out(this.status)],
      ['merge-base --is-ancestor', () => out('', this.ancestor ? 0 : 1)],
      ['diff --name-only -z', () => out(this.diff, this.diffExit)],
      ['diff --raw -z', () => out(this.removed, this.removedExit)],
      ['for-each-ref', () => out(this.remotes)],
      ['rev-list --boundary', () => out(this.revList, this.revExit)],
      ['hash-object', () => out('4b825dc\n')],
    ]
    const hit = answers.find(([prefix]) => rest.startsWith(prefix))
    return hit ? hit[1](rest) : out('', 1)
  }

  async run(argv, init) {
    if (argv[0] === 'git') return this.gitAnswer(argv.slice(3).join(' '), argv[2])
    const all = argv.join(' ')
    if (all.includes('secrets.token_hex')) return this.keyRun()
    if (all.includes('hashlib')) return this.sumsRun()
    this.started.push(argv.find((word) => word.startsWith('scripts.ub_gates.')))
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
    return { kind: 'file', size: f.text.length, mtimeMs: 0, isLink: false, version: f.version }
  }

  dollar() {
    const w = this
    const call = (name, fn) => async (...args) => {
      w.trip(name, args[0])
      return fn(...args)
    }
    const runProcess = call('process.run', (argv, init) => w.run(argv, init))
    return {
      plugin: { root: '/plugin' },
      // Recorded ahead of trip(), so a call that a test makes fail is checked like any other.
      process: {
        hookEnv: call('hookEnv', () => w.hookEnv),
        run: (argv, init) => {
          w.calls.push([argv, init])
          return runProcess(argv, init)
        },
      },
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
        remove: call('fs.remove', (p, opts) => {
          w.dropped.push(p)
          return w.remove(p, opts)
        }),
        stat: call('fs.stat', (p) => w.stat(p)),
        copy: call('fs.copy', (from, to) => {
          w.copies.push([from, to])
        }),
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
const MARK = 'ub-mode: NOT VERIFIED. No passed gate result covers the work of this subagent, so treat its report as unchecked.\n\n'
const OLD = 'ub-mode: OLD TEXT. This subagent was blocked after it wrote this report and did not hand in a new one, so the report can miss what changed since.\n'
/** The text a parent gets for the report of a subagent. The review of the host has to come through as it was. */
async function reportOf(w, id, text = 'done') {
  const { text: got, ...rest } = await fire(w, 'agent.report', { agentId: id, status: 'completed', text }, (e) => ({ text: e.text, review: 'cleared' }))
  assert.deepEqual(rest, { review: 'cleared' })
  return got
}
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
  // A guard that breaks right after a toggle goes by the new state. Asked here, where no other project is ON: a broken
  // guard cannot tell which project a command is about, so one that is ON anywhere is enough for it to refuse.
  await command(later, 'disable')
  await command(w, 'disable')
  assert.deepEqual(await bash(w, 'git commit -m x'), { result: 'ran' })
  await command(w, 'enable')
  assert.match(await denyOf(bash(w, 'git commit -m x')), /receipt check for this git command failed/)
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
  assert.match(await textOf(command(w, 'accept-removed test_a.py', 'sdk')), /accept-removed refused: only the person at this terminal can do that/)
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

test('git -C is judged by the project of the folder it names, not by the session folder', async () => {
  const w = await enabled()
  const off = `${w.root}-off`
  const relative = `../${w.root.slice('/work/'.length)}`
  w.tops.set(off, off)
  w.tops.set(`${off}/${relative}`, w.root)
  w.cwd = off
  assert.deepEqual(await bash(w, 'git commit -m x'), { result: 'ran' })
  assert.match(await denyOf(bash(w, `git -C ${w.root} commit -m x`)), /git commit refused/)
  assert.match(await denyOf(bash(w, `git -C ${relative} push`)), /git push refused/)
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

const LATE = 'time limit: python did not finish in 60 s'
const lateRun = (...reasons) => out(JSON.stringify({ ...JSON.parse(report('INCOMPLETE', PASSING)), preflight: { status: 'INCOMPLETE', reasons } }), 2)

test('a preflight that ran out of time is no code problem and is run again after a pause', async () => {
  const w = await enabled((x) => {
    x.adapter = lateRun('preflight evidence failed: ' + LATE)
  })
  const realNow = Date.now
  let clock = realNow()
  Date.now = () => clock
  try {
    const first = await blockOf(stop(w))
    assert.match(first, /ran out of time/)
    assert.ok(first.includes('- ' + LATE))
    assert.match(first, /`sleep 100`/)
    assert.doesNotMatch(first, /Fix the code|ub-setup|nothing was rerun/)
    clock += 99999
    assert.match(await blockOf(stop(w)), /ran out of time[^]*less than 100 s ago; nothing was rerun/)
    assert.equal(w.adapterRuns, 1)
    assert.match(await textOf(command(w, 'status')), /last run in this session: red/)
    clock += 1
    assert.match(await textOf(command(w, 'status')), /last run in this session: no red result/)
    w.adapter = out(PASS)
    assert.equal(await blockOf(stop(w)), '')
    assert.equal(w.adapterRuns, 2)
  } finally {
    Date.now = realNow
  }
})

test('a time limit beside a real fault keeps the text and the keeping of that fault', async () => {
  const w = await enabled((x) => {
    x.adapter = lateRun('calc.py: does not parse with the project interpreter', LATE)
  })
  assert.match(await blockOf(stop(w)), /Fix the code/)
})

test('a tool check that ran out of time does not blame the tool folder and is asked again at the next stop', async () => {
  const w = await enabled()
  const quick = w.toolRun
  w.toolRun = () => out(JSON.stringify({ ok: false, reasons: [LATE] }), 1)
  const block = await blockOf(stop(w))
  assert.match(block, /ran out of time/)
  assert.doesNotMatch(block, /ub-setup|not the proven one/)
  const status = await textOf(command(w, 'status'))
  assert.match(status, /not checked: time limit/)
  assert.doesNotMatch(status, /ub-setup/)
  w.toolRun = quick
  assert.equal(await blockOf(stop(w)), '')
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

test('an expired or garbage lock is taken over, and so is the place of one that has just gone', async () => {
  const expired = JSON.stringify({ owner: 'other', startedAt: 1, deadline: 2 })
  const live = JSON.stringify({ owner: 'other', startedAt: Date.now(), deadline: Date.now() + 600000 })
  const goes = (w) => w.breakOp('fs.read', (p) => {
    if (p === w.paths.lock && w.adapterRuns === 0) w.files.delete(p)
    return false
  })
  for (const [name, lock, setup] of [['expired', expired, () => undefined], ['garbage', 'garbage', () => undefined], ['just gone', live, goes]]) {
    const w = await enabled()
    w.put(w.paths.lock, lock)
    setup(w)
    assert.equal(await blockOf(stop(w)), '', name)
    assert.deepEqual([w.adapterRuns, w.files.has(w.paths.lock)], [1, false], name)
  }
})

test('a lock that is not live and cannot be replaced holds a stop three times, not for good', async () => {
  const onLock = (w) => (p) => p === w.paths.lock
  for (const [op, isThere] of [['fs.stat', true], ['fs.remove', true], ['fs.write', true], ['fs.write', false]]) {
    const w = await enabled()
    if (isThere) w.put(w.paths.lock, JSON.stringify({ owner: 'other', startedAt: 1, deadline: 2 }))
    w.breakOp(op, onLock(w))
    for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /could not run[^]*the gate lock .* is unusable: .* could not be replaced/, op)
    assert.equal(await blockOf(stop(w)), '', op)
    assert.deepEqual([w.adapterRuns, w.receiptFiles().length], [0, 0], op)
  }
})

test('the block for an unusable lock names the file and a remedy that fits, and a task completion stays blocked', async () => {
  const w = await enabled((x) => x.breakOp('fs.write', (p) => p === x.paths.lock))
  const got = await blockOf(stop(w))
  assert.ok(got.includes(w.paths.lock))
  const steps = ['make room on the disk', '/ub-mode disable', 'wait 11 minutes', 'remove that file', '/ub-mode enable', 'in /plugin', 'no commit or push in between']
  const places = steps.map((step) => got.indexOf(step))
  assert.deepEqual([places.includes(-1), places], [false, [...places].sort((a, b) => a - b)])
  assert.doesNotMatch(got, /ub-setup/)
  for (let i = 0; i < 5; i++) assert.match(await blockOf(task(w)), /is unusable/)
  await command(w, 'disable')
  assert.equal(await blockOf(task(w)), '')
})

// Why the remedy starts with the folder: the toggle state is written next to the lock.
test('when the whole project folder cannot be written disable fails too, and repairing the folder is enough', async () => {
  const w = await enabled()
  w.put(w.paths.lock, JSON.stringify({ owner: 'other', startedAt: 1, deadline: 2 }))
  w.breakOp('fs.write', (p) => p.startsWith(w.paths.dir))
  assert.match(await blockOf(stop(w)), /is unusable/)
  assert.match(await textOf(command(w, 'disable')), /command failed/)
  assert.match(await textOf(command(w, 'status')), /mode: ON\n/)
  w.broken.clear()
  assert.equal(await blockOf(stop(w)), '')
  assert.deepEqual([w.adapterRuns, w.receiptFiles().length], [1, 1])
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

/** A promise and its opener, to stop one call of the fake world until a test lets it go on. */
function door() {
  let open = () => undefined
  const shut = new Promise((resolve) => {
    open = resolve
  })
  return { shut, open: () => open() }
}

test('a stop that comes while a finished run is still being stored waits for it', async () => {
  const { shut, open } = door()
  let storing = false
  const w = await enabled((x) => {
    x.duringRun = () => {
      x.duringRun = () => undefined // a wrongly repeated run must fail the count below, not hang here
      x.git['write-tree'] = async () => {
        x.git = {}
        storing = true
        await shut
        return out('t1\n')
      }
    }
  })
  const first = stop(w)
  await until(() => storing)
  try {
    assert.match(await blockOf(stop(w)), /already in progress/)
  } finally {
    open()
  }
  assert.equal(await blockOf(first), '')
  assert.deepEqual([w.adapterRuns, w.files.has(w.paths.lock)], [1, false])
})

/** The block of a stop held before it asks for the lock, while another stop runs the gates and stores its result. */
async function lateStop(adapter) {
  const w = await enabled((x) => Object.assign(x, { adapter }))
  const { shut, open } = door()
  let waiting = false
  const quick = w.toolRun
  w.toolRun = async () => {
    w.toolRun = quick
    waiting = true
    await shut
    return quick()
  }
  const late = stop(w)
  await until(() => waiting)
  await stop(w)
  open()
  const block = await blockOf(late)
  assert.deepEqual([w.adapterRuns, w.files.has(w.paths.lock)], [1, false])
  return block
}

test('a stop that gets the lock after another run stored a receipt passes with no run', async () => {
  assert.equal(await lateStop(out(PASS)), '')
})

test('a stop that gets the lock after another run stored a red result blocks with no run', async () => {
  assert.match(await lateStop(out(FAIL, 1)), /nothing was rerun/)
})

test('a tree that changes during the tool check is told so before a run of minutes starts on it', async () => {
  const w = await enabled()
  w.toolRun = () => {
    w.tree = 't9'
    return out('{"ok": true, "reasons": []}')
  }
  assert.match(await blockOf(stop(w)), /changed before the gates were done/)
  assert.equal(w.adapterRuns, 0)
  assert.equal(w.files.has(w.paths.lock), false)
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.adapterRuns, 1)
})

test('a tree git cannot read before or after the run is not called a changed one', async () => {
  const lose = (w) => {
    w.git['write-tree'] = () => out('', 1)
  }
  for (const [runs, setup] of [[0, (w) => (w.toolRun = () => (lose(w), out('{"ok": true, "reasons": []}')))], [1, (w) => (w.duringRun = () => lose(w))]]) {
    const w = await enabled()
    setup(w)
    assert.match(await blockOf(stop(w)), /could not fingerprint/)
    assert.deepEqual([w.adapterRuns, w.receiptFiles()], [runs, []])
  }
})

test('the lock goes when the result cannot be stored', async () => {
  const w = await enabled((x) => x.breakOp('fs.write', (p) => p === x.paths.receipt))
  assert.match(await blockOf(stop(w)), /gate check itself failed \(error\)/)
  assert.deepEqual([w.adapterRuns, w.files.has(w.paths.lock)], [1, false])
})

test('the lock of a session that took over is never removed, at whatever moment it comes', async () => {
  const other = JSON.stringify({ owner: 'other', startedAt: Date.now(), deadline: Date.now() + 600000 })
  const takeover = (w) => (p) => {
    if (p === w.paths.lock && w.adapterRuns > 0) w.put(p, other)
    return false
  }
  const moments = [
    ['during the run', (w) => (w.duringRun = () => w.put(w.paths.lock, other))],
    ['before the read', (w) => w.breakOp('fs.read', takeover(w))],
    ['before the removal', (w) => w.breakOp('fs.remove', takeover(w))],
  ]
  for (const [name, setup] of moments) {
    const w = await enabled(setup)
    assert.equal(await blockOf(stop(w)), '', name)
    assert.equal(w.files.get(w.paths.lock).text, other, name)
    assert.equal(w.logs.filter((l) => /could not remove/.test(l)).length, 0, name)
  }
  // The same on the taking side: the expired lock is replaced after this stop has judged it.
  const late = await enabled((w) => w.breakOp('fs.stat', (p) => {
    if (p === w.paths.lock) w.put(p, other)
    return false
  }))
  late.put(late.paths.lock, JSON.stringify({ owner: 'gone', startedAt: 1, deadline: 2 }))
  assert.match(await blockOf(stop(late)), /already in progress/)
  assert.deepEqual([late.adapterRuns, late.files.get(late.paths.lock).text], [0, other])
})

test('a lock that cannot be read is never taken over, and a stop is held three times for it, not for good', async () => {
  const live = JSON.stringify({ owner: 'other', startedAt: Date.now(), deadline: Date.now() + 600000 })
  const w = await enabled((x) => x.breakOp('fs.read', (p) => p === x.paths.lock))
  w.put(w.paths.lock, live)
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /could not run[^]*the gate lock .* is unusable: it cannot be read: fs\.read failed/)
  assert.equal(await blockOf(stop(w)), '')
  assert.deepEqual([w.adapterRuns, w.receiptFiles().length, w.files.get(w.paths.lock).text], [0, 0, live])
  assert.match(w.logs.at(-1), /NOT verified, no receipt/)
})

test('a removal of the lock that fails is tried three times, then the log says so', async () => {
  for (const [failures, kept] of [[2, false], [3, true]]) {
    for (const op of ['fs.stat', 'fs.read', 'fs.remove']) {
      let left = failures
      const w = await enabled((x) => x.breakOp(op, (p) => p === x.paths.lock && x.adapterRuns > 0 && left-- > 0))
      assert.equal(await blockOf(stop(w)), '')
      assert.equal(w.files.has(w.paths.lock), kept, `${op} ${failures}`)
      assert.equal(w.logs.some((l) => /could not remove the gate lock .*at most 11 min/.test(l)), kept, `${op} ${failures}`)
    }
  }
})

test('disable during a run lets the stop go, and the lock stays until the run ends', async () => {
  const w = await enabled()
  const release = holdAdapter(w)
  const held = stop(w)
  await until(() => w.adapterRuns > 0)
  try {
    await command(w, 'disable')
    assert.equal(await blockOf(held), '')
    assert.equal(w.files.has(w.paths.lock), true)
  } finally {
    release()
  }
  await until(() => !w.files.has(w.paths.lock))
  assert.deepEqual([w.files.has(w.paths.lock), w.receiptFiles().length], [false, 0])
})

test('a gate run that throws or ends on another tree writes no receipt', async () => {
  const w = await enabled((x) => {
    x.adapter = boom('spawn failed')
  })
  // The tool folder was proven right before, so /ub-setup is not the first thing to try, also when the result is kept.
  const advice = /tell the owner \(after a time limit the machine was too busy or the project tests are too slow for 10 minutes, and typing \/ub-mode enable lets the next stop try this work tree again; otherwise they check the tool folder with \/ub-setup\)/
  const first = await blockOf(stop(w))
  assert.match(first, /did not finish: spawn failed/)
  assert.match(first, advice)
  const again = await blockOf(stop(w))
  assert.match(again, /nothing was rerun/)
  assert.match(again, advice)
  const moved = await enabled((x) => {
    x.duringRun = () => {
      x.tree = 't9'
    }
    x.breakOp('fs.write', (p) => p === x.paths.report)
  })
  assert.match(await blockOf(stop(moved)), /changed before the gates were done/)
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

test('a runner file that is not the released one is named, and no runner file is started', async () => {
  const w = await enabled((x) => {
    x.sums = { 'scripts/ub_gates/gate1.py': 'ab'.repeat(32), 'scripts/ub_gates/lcov.py': 'FileNotFoundError' }
  })
  const block = await blockOf(stop(w))
  assert.match(block, /- scripts\/ub_gates\/gate1\.py is not the released file\n- scripts\/ub_gates\/lcov\.py could not be read \(FileNotFoundError\)\n/)
  assert.match(block, /tell the owner \(they update or reinstall the plugin\)/)
  assert.match(await textOf(command(w, 'status')), /not checked, and no gate runs: scripts\/ub_gates\/gate1\.py is not the released file; .*; update or reinstall the plugin\)/)
  assert.deepEqual([w.started, w.adapterRuns, w.receiptFiles().length], [[], 0, 0])
  // The released file is back: the next stop checks again and runs the gates.
  w.sums = {}
  assert.deepEqual(await stop(w), {})
  assert.deepEqual(w.started, ['scripts.ub_gates.setup_tools', 'scripts.ub_gates.adapter'])
})

test('a hash call that fails, answers wrongly or runs out of time blocks and starts no runner file', async () => {
  const setups = [
    [boom('no python'), /compared with the release: no python\n.*they check that python3 runs in a terminal/s],
    [() => out('', 1), /compared with the release: python3 gave no full list\n/],
    [() => out('not json'), /compared with the release: python3 gave no full list\n/],
    [() => out('{}'), /compared with the release: python3 gave no full list\n.*they check that python3 runs/s],
    [() => Promise.reject({ kind: 'timeout' }), /ran out of time.*sleep 100/s],
    [boom('timed out after 20000 ms'), /ran out of time.*compared with the release: timed out after 20000 ms/s],
  ]
  for (const [sumsRun, expected] of setups) {
    const w = await enabled((x) => {
      x.sumsRun = sumsRun
    })
    assert.match(await blockOf(stop(w)), expected)
    assert.deepEqual(w.started, [])
  }
})
/** The context a prompt goes on with. */
async function contextOf(w, e = {}) {
  let sent
  await fire(w, 'prompt.submit', { text: 'x', origin: { kind: 'peer' }, ...e }, (ev) => {
    sent = ev
    return {}
  })
  return sent.context
}

/** The module lives as long as the test file, so held subagents of earlier tests are still warned about: their prompts are used up. */
async function warnedOut(w) {
  for (let left = 10; left > 0; left--) {
    if (!(await contextOf(w))) return
  }
  assert.fail('the warnings about earlier subagents never end')
}
test('three prompts after a held stop or an unverified report warn about the subagent, a passed stop ends it', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await warnedOut(w)
  await subagent(w, 'Start', 'w1')
  assert.equal(await contextOf(w), undefined) // nothing is known against it yet
  w.tree = 't2'
  await subagent(w, 'Stop', 'w1', { last_assistant_message: 'done' })
  const [line, ...rest] = await contextOf(w)
  assert.match(line, /^ub-mode: NOT VERIFIED: no passed gate result covers the work of subagent w1\. .*, also where another tool says that it passed: that is not the verdict of the gates\.$/)
  assert.deepEqual(rest, [])
  // Its report starts the count again, also when a later plugin answers it without a text.
  assert.deepEqual(await fire(w, 'agent.report', { agentId: 'w1', status: 'completed', text: 'done' }, () => ({ text: undefined, review: 'x' })), { text: undefined, review: 'x' })
  assert.deepEqual(await contextOf(w, { context: ['kept'] }), ['kept', line])
  assert.deepEqual([await contextOf(w), await contextOf(w), await contextOf(w)], [[line], [line], undefined])
  // Held again and then green: no warning is left.
  await subagent(w, 'Stop', 'w1', { last_assistant_message: 'again' })
  w.adapter = out(PASS)
  w.tree = 't3'
  assert.deepEqual(await subagent(w, 'Stop', 'w1', { last_assistant_message: 'fixed' }), {})
  assert.equal(await contextOf(w), undefined)
})

test('one line names every subagent that is not verified, and none while the mode is OFF', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await warnedOut(w)
  for (const id of ['v1', 'v2']) await subagent(w, 'Start', id)
  w.tree = 't2'
  for (const id of ['v1', 'v2']) await subagent(w, 'Stop', id, { last_assistant_message: 'done' })
  assert.match((await contextOf(w))[0], /the work of subagent v1, v2\./)
  await command(w, 'disable')
  assert.equal(await contextOf(w), undefined)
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

test('an unchanged subagent passes with no block field at every stop, until the tree changes', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 'b1')
  assert.deepEqual(await subagent(w, 'Stop', 'b1'), {})
  // A subagent whose hand-in was refused stops twice (seen live on 2.1.354): the second stop is no less unchanged.
  assert.deepEqual(await subagent(w, 'Stop', 'b1'), {})
  assert.equal(w.adapterRuns, 0)
  w.tree = 't2'
  assert.match(await blockOf(subagent(w, 'Stop', 'b1')), /verdict FAIL/)
})

test('the report of a subagent is marked until a stop of it has passed', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 'r1')
  assert.equal(await reportOf(w, 'r1'), MARK + 'done') // failed or stopped by the user: no stop has run
  w.tree = 't2'
  for (let i = 0; i < 3; i++) assert.match(await blockOf(subagent(w, 'Stop', 'r1')), /FAIL/)
  assert.equal(await reportOf(w, 'r1'), MARK + 'done') // the host ends the hold by itself after its own cap
  assert.equal(await blockOf(subagent(w, 'Stop', 'r1')), '')
  assert.equal(await reportOf(w, 'r1', ''), MARK) // let through red
  Object.assign(w, { tree: 't3', adapter: out(PASS) })
  assert.equal(await blockOf(subagent(w, 'Stop', 'r1')), '')
  assert.equal(await reportOf(w, 'r1'), 'done')
  // It is resumed and works on: the pass before that says nothing about the new work, even where no stop follows.
  await toolCall(w, { tool: 'Read', file_path: '/x', agentId: 'other' })
  assert.equal(await reportOf(w, 'r1'), 'done')
  await toolCall(w, { tool: 'Read', file_path: '/x', agentId: 'r1' })
  assert.equal(await reportOf(w, 'r1'), MARK + 'done')
})

test('a subagent that is resumed keeps its first start until a stop of it has passed', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 's1')
  w.tree = 't2'
  for (let i = 0; i < 3; i++) assert.match(await blockOf(subagent(w, 'Stop', 's1')), /FAIL/)
  assert.deepEqual(await subagent(w, 'Stop', 's1'), {}) // let through red
  // Its background command ends and Claude Code starts it again (seen live on 2.1.354): the red change is no less its own.
  const seen = w.logs.length
  await subagent(w, 'Start', 's1')
  assert.deepEqual(await subagent(w, 'Stop', 's1'), {})
  assert.match(w.logs.slice(seen).join('\n'), /let through after 3 blocks/)
  assert.equal(await reportOf(w, 's1'), MARK + 'done')
  assert.equal(w.adapterRuns, 1)
})

test('a subagent that was stopped before any stop of its own is gated when it is resumed', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 's2')
  w.tree = 't2' // by the subagent or by someone else: nobody can say, so it is gated
  await subagent(w, 'Start', 's2')
  assert.match(await blockOf(subagent(w, 'Stop', 's2')), /verdict FAIL/)
  assert.equal(await reportOf(w, 's2'), MARK + 'done')
})

test('a pass in another work tree does not clear a subagent that is resumed there', async () => {
  const w = await enabled()
  await subagent(w, 'Start', 's4')
  w.tree = 't2' // left unchecked: the subagent was stopped
  const other = await enabled()
  await subagent(other, 'Start', 's4')
  assert.equal(await blockOf(subagent(other, 'Stop', 's4')), '')
  assert.equal(await reportOf(w, 's4'), MARK + 'done')
})

test('a subagent that is resumed after a passed stop starts anew', async () => {
  const w = await enabled()
  await subagent(w, 'Start', 's3')
  w.tree = 't2'
  assert.equal(await blockOf(subagent(w, 'Stop', 's3')), '')
  Object.assign(w, { tree: 't3', adapter: out(FAIL, 1) }) // another agent makes the tree red meanwhile
  await subagent(w, 'Start', 's3')
  assert.deepEqual(await subagent(w, 'Stop', 's3'), {})
  assert.equal(w.adapterRuns, 1)
  assert.equal(await reportOf(w, 's3'), 'done')
})

test('a report is not marked for an unchanged subagent, with the mode off, or for an agent the mode never saw', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(w, 'Start', 'q1')
  assert.equal(await blockOf(subagent(w, 'Stop', 'q1')), '')
  assert.equal(await reportOf(w, 'q1'), 'done')
  assert.equal(await reportOf(w, 'never-seen'), 'done')
  // Turned off while the subagent works: its stop is not gated, so its report is not judged either.
  await subagent(w, 'Start', 'q2')
  await command(w, 'disable')
  assert.equal(await blockOf(subagent(w, 'Stop', 'q2')), '')
  assert.equal(await reportOf(w, 'q2'), 'done')
  // A stop of the main agent or a task never makes a record that would mark a report.
  await command(w, 'enable')
  await stop(w)
  await task(w)
  assert.equal(await reportOf(w, ''), 'done')
})

test('a report is marked when the gate broke at the stop, or when ub-mode came ON after the subagent started', async () => {
  const w = await enabled()
  await subagent(w, 'Start', 'p1')
  w.tree = 't2'
  assert.equal(await blockOf(subagent(w, 'Stop', 'p1')), '')
  assert.equal(await reportOf(w, 'p1'), 'done')
  w.tree = 't3'
  w.breakOp('fs.write', (p) => p === w.paths.receipt)
  assert.match(await blockOf(subagent(w, 'Stop', 'p1')), /gate check itself failed/)
  assert.equal(await reportOf(w, 'p1'), MARK + 'done')
  const late = world((x) => {
    x.adapter = out(FAIL, 1)
  })
  await subagent(late, 'Start', 'p2')
  await command(late, 'enable')
  await subagent(late, 'Stop', 'p2')
  assert.equal(await reportOf(late, 'p2'), MARK + 'done')
})

test('a report is marked when the start hook broke with the mode ON, and not where the mode is not known ON', async () => {
  const w = await enabled()
  // No stop has run in this project: the start hook itself has to learn that the mode is ON.
  const { remove } = w.$.fs
  w.$.fs.remove = boom() // a synchronous throw while the start tree is read, which no .catch() on the call can absorb
  assert.deepEqual(await subagent(w, 'Start', 'n1'), {})
  assert.equal(await reportOf(w, 'n1'), MARK + 'done')
  w.$.fs.remove = remove
  // Resumed after a pass, and the start hook breaks: the old pass says nothing about this run.
  assert.equal(await blockOf(subagent(w, 'Stop', 'n1')), '')
  assert.equal(await reportOf(w, 'n1'), 'done')
  w.$.fs.remove = boom()
  await subagent(w, 'Start', 'n1')
  assert.equal(await reportOf(w, 'n1'), MARK + 'done')
  w.$.fs.remove = remove
  assert.equal(await blockOf(subagent(w, 'Stop', 'n1')), '')
  assert.equal(await reportOf(w, 'n1'), 'done')
  const off = world((x) => x.breakOp('fs.read'))
  off.breakOp('fs.exists')
  off.breakOp('session.cwd')
  assert.deepEqual(await subagent(off, 'Start', 'n2', { cwd: undefined }), {})
  assert.equal(await reportOf(off, 'n2'), 'done')
})

test('a hook that breaks right after a toggle goes by the new state', async () => {
  const w = await enabled()
  const { read, exists } = w.$.fs
  const breakReads = () => Object.assign(w.$.fs, { read: boom(), exists: boom() }) // synchronous throws: the state is never read
  breakReads()
  assert.deepEqual(await subagent(w, 'Start', 't1'), {})
  assert.equal(await reportOf(w, 't1'), MARK + 'done')
  assert.match(await blockOf(stop(w)), /gate check itself failed/)
  Object.assign(w.$.fs, { read, exists })
  await command(w, 'disable')
  breakReads()
  assert.deepEqual(await stop(w), {})
  assert.deepEqual(await subagent(w, 'Start', 't2'), {})
  assert.equal(await reportOf(w, 't2'), 'done')
})

test('a helper loop with an empty agent type is never held; one with no type is', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  assert.deepEqual(await subagent(w, 'Stop', 'h1', { agent_type: '' }), {})
  assert.equal(w.adapterRuns, 0)
  assert.match(await blockOf(subagent(w, 'Stop', 'h2')), /verdict FAIL/)
})

test('a stop in another project neither clears nor drops the mark of a subagent', async () => {
  const w = await enabled()
  await subagent(w, 'Start', 'm1')
  const off = world()
  assert.equal(await blockOf(subagent(off, 'Stop', 'm1')), '')
  assert.equal(await reportOf(w, 'm1'), MARK + 'done')
  const outside = world((x) => {
    x.git['rev-parse --show-toplevel'] = () => out('', 128)
  })
  assert.equal(await blockOf(subagent(outside, 'Stop', 'm1')), '')
  assert.equal(await reportOf(w, 'm1'), MARK + 'done')
  const green = await enabled()
  assert.equal(await blockOf(subagent(green, 'Stop', 'm1')), '')
  assert.equal(await reportOf(w, 'm1'), MARK + 'done')
  assert.equal(await blockOf(subagent(w, 'Stop', 'm1')), '')
  assert.equal(await reportOf(w, 'm1'), 'done')
})

test('a report that was refused and never replaced says so, also when the subagent then passes', async () => {
  const w = await enabled((x) => {
    x.adapter = out(FAIL, 1)
  })
  const end = (text) => blockOf(subagent(w, 'Stop', 'o2', { last_assistant_message: text }))
  await subagent(w, 'Start', 'o2')
  w.tree = 't2'
  // The host asks for a new hand-in after a block, and delivers the refused text when none comes.
  assert.match(await end(' first\n'), /verdict FAIL/)
  Object.assign(w, { tree: 't3', adapter: out(PASS) })
  assert.equal(await end('repaired, no new hand-in'), '')
  assert.equal(await reportOf(w, 'o2', 'first'), OLD + '\nfirst')
  assert.equal(await reportOf(w, 'o2', 'repaired, no new hand-in'), 'repaired, no new hand-in')
  // The same text handed in once more, and let through, is a current one.
  assert.equal(await end('first'), '')
  assert.equal(await reportOf(w, 'o2', 'first'), 'first')
})

test('a red subagent let go gets both lines only for a refused text, and an empty text is never an old one', async () => {
  const w = await redWorld()
  const end = (text) => blockOf(subagent(w, 'Stop', 'o3', { last_assistant_message: text }))
  assert.match(await end('report'), /FAIL/)
  assert.match(await end(undefined), /FAIL/)
  assert.match(await end('waiting'), /FAIL/)
  assert.equal(await end('waiting'), '')
  assert.equal(await reportOf(w, 'o3', 'report'), MARK.trimEnd() + '\n' + OLD + '\nreport')
  assert.equal(await reportOf(w, 'o3', 'waiting'), MARK + 'waiting')
  assert.equal(await reportOf(w, 'o3', ''), MARK)
})

test('a text refused by a broken stop hook or by a hook further down is an old one too', async () => {
  const w = await enabled()
  const e = (text) => base(w, { hook_event_name: 'SubagentStop', agent_id: 'o4', last_assistant_message: text })
  await subagent(w, 'Start', 'o4')
  assert.deepEqual(await fire(w, 'classic.SubagentStop', e('by another'), () => ({ block: 'not yet' })), { block: 'not yet' })
  const { read, exists } = w.$.fs
  Object.assign(w.$.fs, { read: boom(), exists: boom() })
  assert.match(await blockOf(fire(w, 'classic.SubagentStop', e('by a broken one'))), /gate check itself failed/)
  Object.assign(w.$.fs, { read, exists })
  assert.deepEqual(await fire(w, 'classic.SubagentStop', e('last')), {})
  for (const text of ['by another', 'by a broken one']) assert.equal(await reportOf(w, 'o4', text), OLD + '\n' + text)
  assert.equal(await reportOf(w, 'o4', 'last'), 'last')
})

test('a stop hook that breaks for a subagent with no record still leaves its report marked', async () => {
  const w = await enabled()
  Object.assign(w.$.fs, { read: boom(), exists: boom() })
  assert.match(await blockOf(subagent(w, 'Stop', 'o5', { last_assistant_message: 'x' })), /gate check itself failed/)
  assert.equal(await reportOf(w, 'o5', 'x'), MARK.trimEnd() + '\n' + OLD + '\nx')
  const off = world()
  await stop(off)
  Object.assign(off.$.fs, { read: boom(), exists: boom() })
  assert.deepEqual(await subagent(off, 'Stop', 'o6', { last_assistant_message: 'x' }), {})
  assert.equal(await reportOf(off, 'o6', 'x'), 'x')
})

test('a report another hook took away stays taken', async () => {
  const w = await enabled()
  await subagent(w, 'Start', 'o1')
  const taken = { consumed: 'kept by another plugin' }
  assert.equal(await fire(w, 'agent.report', { agentId: 'o1', status: 'completed', text: 'done' }, () => taken), taken)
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

test('the snapshot seeds its temporary index from the real one only when git names it, and leaves none behind', async () => {
  for (const named of [true, false]) {
    const w = await enabled((x) => {
      x.status = ''
    })
    if (!named) w.git['rev-parse --path-format=absolute'] = () => out('', 1)
    for (const seen of [w.copies, w.dropped]) seen.length = 0
    w.indexes.clear()
    await stop(w)
    const used = [...w.indexes.keys()]
    assert.ok(used.length > 0, String(named))
    assert.deepEqual(w.copies, named ? used.map((index) => [`${w.root}/.git/index`, index]) : [], String(named))
    assert.deepEqual(w.dropped.filter((path) => INDEX.test(path)), used, String(named))
  }
})

test('only the /ub-mode command is taken; every other hook sees each of its events', () => {
  const narrowed = [...hooks].filter(([, entry]) => entry.matcher !== null).map(([event, entry]) => [event, entry.matcher])
  assert.deepEqual(narrowed, [['command.run', { command: 'ub-mode' }]])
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
  const spec = { name: 'ub-mode', description: 'Owner switch for the automatic UB gates in this project', argumentHint: 'enable [tool folder] | disable | status | accept-removed <test file>', immediate: true }
  assert.deepEqual(seen, [spec])
})

// ---------------------------------------------------------------- whose blocks count toward letting a stop go

const redWorld = (setup = () => undefined) => enabled((x) => {
  x.adapter = out(FAIL, 1)
  setup(x)
})

test('each agent is told three times before its own stop goes, whatever the others used up', async () => {
  const w = await redWorld()
  const stops = [() => subagent(w, 'Stop', 'count-1'), () => subagent(w, 'Stop', 'count-2'), () => stop(w)]
  for (const one of stops) {
    for (let i = 1; i <= 3; i++) assert.match(await blockOf(one()), /FAIL/, `block ${i}`)
  }
  assert.equal(await blockOf(stops[0]()), '')
  // An agent that was let go can stop again with nothing new to tell it: it is not held again on the same tree.
  for (let i = 0; i < 2; i++) assert.equal(await blockOf(stops[0]()), '')
  assert.equal(await blockOf(stops[1]()), '')
  // A background task that wakes the main agent changes nothing about that; a prompt of a person has it told again.
  assert.equal(await blockOf(stops[2]()), '')
  const machine = ['task-notification', 'scheduled-trigger', 'peer'].map((kind) => ({ origin: { kind } }))
  for (const e of [...machine, { origin: { kind: 'unclassified' }, isMeta: true }]) {
    await fire(w, 'prompt.submit', { text: 'x', ...e })
    assert.equal(await blockOf(stops[2]()), '', JSON.stringify(e))
  }
  for (const kind of ['composer', 'unclassified']) {
    await fire(w, 'prompt.submit', { text: 'x', origin: { kind } })
    for (let i = 1; i <= 3; i++) assert.match(await blockOf(stops[2]()), /FAIL/, `${kind} ${i}`)
    assert.equal(await blockOf(stops[2]()), '')
    assert.equal(await blockOf(stops[0]()), '', 'a prompt says nothing to a subagent')
  }
  assert.deepEqual(w.receiptFiles(), [])
  assert.equal(w.adapterRuns, 1)
})

test('a subagent let through for one kind of block still gets its three for another, and none after that', async () => {
  const w = await redWorld((x) => {
    x.toolsOk = false
  })
  const end = () => blockOf(subagent(w, 'Stop', 'kinds'))
  for (let i = 0; i < 3; i++) assert.match(await end(), /could not run/)
  assert.equal(await end(), '')
  w.toolsOk = true
  for (let i = 0; i < 3; i++) assert.match(await end(), /FAIL/)
  for (let i = 0; i < 2; i++) assert.equal(await end(), '')
  w.tree = 't2'
  assert.match(await end(), /verdict FAIL/)
})

test('blocked task completions do not use up the blocks of a stop', async () => {
  const w = await redWorld()
  for (let i = 0; i < 4; i++) assert.match(await blockOf(task(w)), /FAIL/)
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /FAIL/)
  assert.equal(await blockOf(stop(w)), '')
})

test('runs that could not start do not use up the blocks of a red result on the same tree', async () => {
  const w = await redWorld((x) => {
    x.toolsOk = false
  })
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /could not run/)
  w.toolsOk = true
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /FAIL/)
  assert.equal(await blockOf(stop(w)), '')
})

test('blocks for a removed test do not use up the blocks of a red result, and nine is the most one agent gets', async () => {
  const w = await redWorld((x) => {
    Object.assign(x, { toolsOk: false, removed: gone('test_a.py') })
  })
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /could not run/)
  Object.assign(w, { toolsOk: true, adapter: UNACCEPTED('test_a.py') })
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /test files were removed/)
  // The owner's word typed in another session: this one keeps its counts, and the tree stays the same.
  w.put(w.paths.accepted, sealAccepted({ root: w.root, items: [{ path: 'test_a.py', blob: 'b1' }], at: 'x' }, KEY))
  w.adapter = out(FAIL, 1)
  for (let i = 0; i < 3; i++) assert.match(await blockOf(stop(w)), /FAIL/)
  assert.equal(await blockOf(stop(w)), '')
})

test('accept-removed and enable start every count again', async () => {
  const w = await redWorld((x) => {
    x.removed = gone('test_a.py')
  })
  for (const args of ['accept-removed test_a.py', 'enable']) {
    for (let i = 0; i < 3; i++) await stop(w)
    for (let i = 0; i < 3; i++) await subagent(w, 'Stop', 'count-3')
    await command(w, args)
    assert.match(await blockOf(stop(w)), /FAIL/, args)
    assert.match(await blockOf(subagent(w, 'Stop', 'count-3')), /FAIL/, args)
    await command(w, 'enable')
  }
})

// ---------------------------------------------------------------- removed files

const gone = (path, blob = 'b1') => `:100644 000000 ${blob} 0000 D\0${path}\0`
/** A report of the real adapter for test files that went away with nobody's word. */
const UNACCEPTED = (...paths) => out(JSON.stringify({ ...JSON.parse(report('INCOMPLETE', PASSING)), removed_unaccepted: paths }), 2)
const argvOf = (w) => w.adapterArgv.join(' ')

test('a change that only takes Python files away runs the gates and gets no clean receipt', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: ' D test_calc.py\0', removed: gone('test_calc.py'), adapter: UNACCEPTED('test_calc.py') })
  })
  const text = await blockOf(stop(w))
  assert.match(text, /test files were removed/)
  assert.match(text, /\/ub-mode accept-removed test_calc\.py/)
  assert.doesNotMatch(text, /Fix the code/)
  assert.match(argvOf(w), /--removed test_calc\.py/)
  assert.doesNotMatch(argvOf(w), /--accept-removed/)
  assert.deepEqual(w.receiptFiles(), [])
  assert.match(await denyOf(bash(w, 'git commit -am x')), /git commit refused/)
  assert.match(await blockOf(stop(w)), /test files were removed/)
  assert.equal(w.adapterRuns, 1)
})

test('accept-removed reruns the gates on the same tree, for that path and that content only', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: '', removed: gone('test_a.py') + gone('test_b.py'), adapter: UNACCEPTED('test_a.py', 'test_b.py') })
  })
  await stop(w)
  assert.match(await textOf(command(w, 'accept-removed ./test_a.py')), /test_a\.py accepted.*Still waiting for you: test_b\.py/)
  w.adapter = UNACCEPTED('test_b.py')
  assert.match(await blockOf(stop(w)), /- test_b\.py/)
  assert.match(argvOf(w), /--removed test_a\.py --removed test_b\.py --accept-removed test_a\.py --seconds/)
  assert.doesNotMatch(await textOf(command(w, 'accept-removed test_b.py')), /Still waiting/)
  w.adapter = out(PASS)
  assert.equal(await blockOf(stop(w)), '')
  assert.match(argvOf(w), /--accept-removed test_a\.py --accept-removed test_b\.py/)
  assert.equal(w.adapterRuns, 3)
  assert.equal(w.receiptFiles().length, 1)
  // The file came back with other content and was removed again: a new removal, so the word does not carry over.
  Object.assign(w, { tree: 't2', removed: gone('test_a.py', 'b2') })
  await stop(w)
  assert.doesNotMatch(argvOf(w), /--accept-removed/)
})

test('accept-removed: only the owner, only a path that is removed, and a broken git changes nothing', async () => {
  const w = await enabled((x) => {
    x.removed = gone('test_a.py')
  })
  assert.match(await textOf(command(w, 'accept-removed test_a.py', 'sdk')), /refused/)
  assert.match(await textOf(command(w, 'accept-removed other.py')), /not a removed Python file.*test_a\.py/)
  const early = await enabled((x) => {
    x.removed = gone('old.py')
  })
  assert.match(await textOf(command(early, 'accept-removed old.py')), /is not a test file.*Nothing changed/)
  assert.equal(early.files.has(early.paths.accepted), false)
  w.removed = ''
  assert.match(await textOf(command(w, 'accept-removed other.py')), /No Python file is removed/)
  w.removedExit = 128
  assert.match(await textOf(command(w, 'accept-removed test_a.py')), /could not list the removed files/)
  w.git['write-tree'] = () => out('', 1)
  assert.match(await textOf(command(w, 'accept-removed test_a.py')), /could not list the removed files/)
  assert.equal(w.files.has(w.paths.accepted), false)
})

test('two acceptances in a row, with no stop between them or before them, both count', async () => {
  const w = await enabled((x) => {
    x.removed = gone('test_a.py') + gone('tests/helper.py') + gone('old.py')
  })
  assert.match(await textOf(command(w, 'accept-removed test_a.py')), /Still waiting for you: tests\/helper\.py\.$/)
  assert.doesNotMatch(await textOf(command(w, 'accept-removed tests/helper.py')), /Still waiting|Nothing changed/)
  assert.equal(await blockOf(stop(w)), '')
  assert.match(argvOf(w), /--accept-removed test_a\.py --accept-removed tests\/helper\.py/)
})

test('a removed Python file beside a changed file of another language goes to the gates and blocks', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: ' D old.py\0 M web/app.ts\0', removed: gone('old.py') })
    x.adapter = out(report('INCOMPLETE', { status: 'INCOMPLETE', reasons: ['unsupported changed source language: web/app.ts'], details: {} }), 2)
  })
  assert.match(await blockOf(stop(w)), /unsupported changed source language: web\/app\.ts/)
  assert.match(argvOf(w), /--removed old\.py/)
  assert.deepEqual(w.receiptFiles(), [])
})

test('accept-removed says so when ub-mode is off', async () => {
  const w = world((x) => {
    x.removed = gone('test_a.py')
  })
  const text = await textOf(command(w, 'accept-removed test_a.py'))
  assert.match(text, /accepted\. ub-mode is OFF here/)
  assert.doesNotMatch(text, /reruns the gates/)
})

test('a removal gated and committed alone is not in the range of the next change', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { status: ' D old.py\0', removed: gone('old.py') })
  })
  assert.equal(await blockOf(stop(w)), '')
  // The commit keeps the tree; then only the other language changes, and neither t1 nor h2 has old.py.
  Object.assign(w, { tree: 't2', head: 'h2', status: ' M web/app.ts\0', diff: 'web/app.ts\0', removed: '' })
  assert.equal(await blockOf(stop(w)), '')
  assert.equal(w.adapterRuns, 1)
})

test('an acceptance file the mod did not seal counts for nothing', async () => {
  const w = await enabled((x) => {
    Object.assign(x, { removed: gone('test_a.py'), adapter: UNACCEPTED('test_a.py') })
  })
  w.put(w.paths.accepted, JSON.stringify({ v: 1, root: w.root, items: [{ path: 'test_a.py', blob: 'b1' }], at: 'x', mac: 'ab' }))
  await stop(w)
  assert.doesNotMatch(argvOf(w), /--accept-removed/)
})

test('a removal committed before the stop is read from the receipt tree, and an unreadable list blocks', async () => {
  const w = await enabled()
  assert.equal(await blockOf(stop(w)), '')
  Object.assign(w, { tree: 't2', head: 'h2', status: '', adapter: UNACCEPTED('test_a.py') })
  w.git['diff --raw -z --no-abbrev --no-renames --diff-filter=D t1 t2'] = () => out(gone('test_a.py'))
  assert.match(await blockOf(stop(w)), /test files were removed/)
  w.git['diff --raw -z --no-abbrev --no-renames --diff-filter=D h2 t2'] = () => out('', 128)
  const runs = w.adapterRuns
  assert.match(await blockOf(stop(w)), /could not list what changed since/)
  assert.equal(w.adapterRuns, runs)
})

// Last on purpose: the module keeps the first HOME it reads for the rest of the session.
test('the home spelling of the state folder is refused', async () => {
  const w = world((x) => {
    x.vars.HOME = DATA
  })
  assert.match(await denyOf(bash(w, 'cat ~/ub-mode/key')), /state folder/)
})
