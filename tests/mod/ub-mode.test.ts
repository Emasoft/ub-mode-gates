// Wiring tests of hooks/ub-mode.mjs under the mods test kit (TRDD-HAQ8AU6A). Run from the plugin root:
//   claude plugin test
// Nothing real runs: git, python3 and the file system are answered by the fake below, so no process,
// file or socket is opened, and every held promise is released before its test returns.
import { expect, test as kitTest } from 'claude-code/testing'
import { RUNNER_SUMS } from '../../hooks/runner-sums.mjs'

const ROOT = '/work/project'
const DATA = '/data'
const KEY = 'ab'.repeat(32)

type Run = { exitCode: number; stdout: string; stderr: string; isStdoutTruncated: boolean; isStderrTruncated: boolean }
const out = (stdout = '', exitCode = 0): Run => ({ exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false })
const gates = (g1: unknown) => ({
  g1,
  g2: { status: 'PASS', reasons: [], details: {} },
  g3: { status: 'PASS', reasons: [], details: {} },
})
const PASS = JSON.stringify({ verdict: 'PASS', preflight: { status: 'PASS', reasons: [] }, gates: gates({ status: 'PASS', reasons: [], details: {} }) })
const FAIL = JSON.stringify({
  verdict: 'FAIL',
  preflight: { status: 'PASS', reasons: [] },
  gates: gates({ status: 'FAIL', reasons: ['calc.py: classify: CRAP 10 or more'], details: {} }),
})
const sleep = (ms: number) => new Promise((resolve) => (globalThis as any).setTimeout(resolve, ms))

// Each process call of the running test, checked when it ends: a throw inside a fake would only look like a failed
// command to the hooks module, which goes on. Literals on purpose, not values taken from the module under test, but for
// the plugin folder: here all calls only have to name the same one, and hooks.test.mjs checks which one it is.
const calls: [readonly string[], any][] = []
const INDEX = /^\/data\/ub-mode\/tmp\/[a-z0-9]+-[a-z0-9]+\.index$/
const GRANTS = ['--allow-project-python', '--allow-collection', '--allow-baseline', '--allow-crapper-coverage', '--allow-mutation-sweep']

function checkCalls() {
  // The hash call names the plugin folder, which the other calls must run from. Its value is the kit's own.
  const plugin = calls.find(([argv]) => argv[3]?.includes('hashlib'))?.[0][4]
  const fromPlugin = { cwd: plugin, env: { PYTHONPATH: plugin } }
  const open = new Map<string, boolean>() // temporary index -> true between its add -A and its write-tree
  for (const [argv, init] of calls) {
    const line = argv.join(' ')
    const same = (actual: unknown, wanted: unknown) => expect(actual, line).toEqual(wanted)
    if (argv[0] === 'git') {
      same(argv.slice(1, 3), ['-C', '/work/project'])
      const command = argv.slice(3).join(' ')
      if (command !== 'add -A' && command !== 'write-tree') {
        same(init, { timeoutMs: 60000 })
        continue
      }
      const index = String(init?.env?.GIT_INDEX_FILE)
      expect(index, line).toMatch(INDEX)
      same(init, { timeoutMs: 60000, env: { GIT_INDEX_FILE: index } })
      // Each snapshot has an index of its own, and writes the tree of the one it added to.
      same(open.get(index), command === 'add -A' ? undefined : true)
      open.set(index, command === 'add -A')
    } else if (argv.includes('scripts.ub_gates.adapter')) {
      same(init, { ...fromPlugin, timeoutMs: 600000 })
      same(argv.slice(-7), ['--seconds', '540', ...GRANTS])
    } else if (argv.includes('scripts.ub_gates.setup_tools')) {
      same(plugin !== undefined && plugin !== '/work/project', true)
      same(init, { ...fromPlugin, timeoutMs: 120000 })
    } else same(init, { timeoutMs: 20000 })
  }
}

const test = (name: string, body: ($: any, on: any) => Promise<void>) =>
  kitTest(name, async ($: any, on: any) => {
    calls.length = 0
    await body($, on)
    checkCalls()
  })

class World {
  files = new Map<string, { text: string; version: number }>()
  version = 1
  head = 'h1'
  tree = 't1'
  status = ' M calc.py\0'
  ancestor = true
  toolsOk = true
  adapter: Run = out(PASS)
  adapterRuns = 0
  hold: Promise<void> | null = null
  logs: string[] = []
  diff = ''
  diffExit = 0
  removed = '' // git diff --raw -z output: the files a base has and the tree lacks
  remotes = ''
  revList = ''
  revExit = 0
  adapterArgv: readonly string[] = []

  put(path: string, text: string) {
    this.version += 1
    this.files.set(path, { text, version: this.version })
  }

  stateFiles() {
    return [...this.files.keys()].filter((p) => p.endsWith('/state.json'))
  }

  receiptFiles() {
    return [...this.files.keys()].filter((p) => p.endsWith('/receipt.json'))
  }

  async run(argv: readonly string[]): Promise<Run> {
    const all = argv.join(' ')
    if (argv[0] === 'git') {
      const rest = argv.slice(3).join(' ')
      if (rest === 'rev-parse --show-toplevel') return out(ROOT + '\n')
      if (rest === 'rev-parse --verify -q HEAD') return this.head ? out(this.head + '\n') : out('', 1)
      if (rest.startsWith('rev-parse --path-format=absolute')) return out(ROOT + '/.git/index\n')
      if (rest === 'add -A') return out()
      if (rest === 'write-tree') return out(this.tree + '\n')
      if (rest.startsWith('status')) return out(this.status)
      if (rest.startsWith('merge-base --is-ancestor')) return out('', this.ancestor ? 0 : 1)
      if (rest.startsWith('diff --name-only -z')) return out(this.diff, this.diffExit)
      if (rest.startsWith('diff --raw -z')) return out(this.removed)
      if (rest.startsWith('for-each-ref')) return out(this.remotes)
      if (rest.startsWith('rev-list --boundary')) return out(this.revList, this.revExit)
    }
    if (all.includes('secrets.token_hex')) return out(KEY + '\n')
    if (all.includes('hashlib')) return out(JSON.stringify(RUNNER_SUMS))
    if (all.includes('scripts.ub_gates.setup_tools')) {
      return this.toolsOk ? out('{"ok": true, "reasons": []}') : out('{"ok": false, "reasons": ["crapper is missing"]}', 1)
    }
    if (all.includes('scripts.ub_gates.adapter')) {
      this.adapterRuns += 1
      this.adapterArgv = argv
      if (this.hold) await this.hold
      return this.adapter
    }
    return out('', 127)
  }
}

function install(on: any, w: World) {
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_DATA: DATA } }))
  on('env.get', ($: any, e: any) => ({ value: e.name === 'HOME' ? '/home/me' : undefined }))
  on('session.cwd', () => ({ value: ROOT }))
  on('ui.log', ($: any, e: any) => {
    w.logs.push(String(e.text))
    return { value: undefined }
  })
  on('command.register', () => ({ value: { command: 'ub-mode' } }))
  on('fs.read', ($: any, e: any) => {
    const f = w.files.get(e.path)
    return f ? { value: f.text } : { deny: 'ENOENT: no such file' }
  })
  on('fs.exists', ($: any, e: any) => ({ value: w.files.has(e.path) }))
  on('fs.write', ($: any, e: any) => {
    const f = w.files.get(e.path)
    if (e.ifVersion === 0 && f) return { value: { isSet: false, version: f.version } }
    w.put(e.path, e.text)
    return { value: e.ifVersion === undefined ? undefined : { isSet: true, version: w.version } }
  })
  on('fs.remove', ($: any, e: any) => {
    const f = w.files.get(e.path)
    if (e.ifVersion !== undefined && (!f || f.version !== e.ifVersion)) return { value: { isDeleted: false, version: f ? f.version : 0 } }
    if (!f) return { deny: 'ENOENT: no such file' }
    w.files.delete(e.path)
    return { value: e.ifVersion === undefined ? undefined : { isDeleted: true, version: 0 } }
  })
  on('fs.stat', ($: any, e: any) => {
    const f = w.files.get(e.path)
    return f ? { value: { kind: 'file', size: f.text.length, mtimeMs: 0, isLink: false, version: f.version } } : { deny: 'ENOENT' }
  })
  on('fs.copy', () => ({ value: undefined }))
  on('process.run', async ($: any, e: any) => {
    calls.push([e.argv, e.init])
    return { value: await w.run(e.argv) }
  })
  on('classic.Stop', () => ({}))
  on('classic.SubagentStop', () => ({}))
  on('classic.SubagentStart', () => ({}))
  on('agent.report', ($: any, e: any) => ({ text: e.text }))
  on('classic.TaskCompleted', () => ({}))
  on('tool.call', () => ({ result: 'ran' }))
}

const command = ($: any, args: string, kind = 'composer') =>
  $.command.run({ command: 'ub-mode', args, origin: { kind }, presentation: { layout: 'main', columns: 100 } })
const base = { session_id: 's1', transcript_path: '/t', cwd: ROOT }
const stop = ($: any) => $.classic.Stop({ ...base, hook_event_name: 'Stop', stop_hook_active: false })
const task = ($: any) => $.classic.TaskCompleted({ ...base, hook_event_name: 'TaskCompleted', task_id: '1', task_subject: 'x' })
const bash = ($: any, cmd: string) => $.tool.call({ tool: 'Bash', command: cmd })
/** A field that is there without a text is a fault: read as '' it would pass for "let through". */
const textField = (r: any, name: string): string => {
  if (!r) throw new Error('the hook gave no result, so nothing says that the event was let through')
  if (!(name in r)) return ''
  if (typeof r[name] !== 'string' || r[name] === '') throw new Error(`${name} without a text: ${JSON.stringify(r)}`)
  return r[name]
}
const blockOf = (r: any): string => textField(r, 'block')
const denyOf = (r: any): string => textField(r, 'deny')

test('off by default: a stop passes and nothing runs', async ($, on) => {
  const w = new World()
  install(on, w)
  expect(blockOf(await stop($))).toBe('')
  expect(w.adapterRuns).toBe(0)
  expect(w.stateFiles().length).toBe(0)
})

test('enable, status and disable persist and are idempotent', async ($, on) => {
  const w = new World()
  install(on, w)
  expect((await command($, 'enable')).text).toContain('ON for /work/project')
  const [statePath] = w.stateFiles()
  const first = w.files.get(statePath as string)?.version
  expect((await command($, 'enable')).text).toContain('already ON')
  expect(w.files.get(statePath as string)?.version).toBe(first)
  expect((await command($, 'status')).text).toContain('mode: ON\n')
  expect((await command($, 'disable')).text).toContain('OFF for /work/project')
  expect((await command($, 'disable')).text).toContain('already OFF')
  expect((await command($, 'status')).text).toContain('mode: OFF\n')
})

test('a toggle that is not typed at the terminal is refused; bad input changes nothing', async ($, on) => {
  const w = new World()
  install(on, w)
  for (const kind of ['sdk', 'plugin', 'unclassified']) expect((await command($, 'enable', kind)).text).toContain('refused')
  expect((await command($, 'on')).text).toContain('Nothing changed')
  expect((await command($, 'enable relative/path')).text).toContain('Nothing changed')
  expect(w.stateFiles().length).toBe(0)
  expect((await command($, 'status', 'sdk')).text).toContain('mode: OFF (default)')
})

test('red blocks, and the same tree is not rerun', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  const first = blockOf(await stop($))
  expect(first).toContain('verdict FAIL')
  expect(first).toContain('CRAP 10 or more')
  expect(blockOf(await stop($))).toContain('nothing was rerun')
  expect(w.adapterRuns).toBe(1)
  expect(w.receiptFiles().length).toBe(0)
})

test('green writes a receipt and releases once; an unchanged tree passes with no run', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  expect(blockOf(await stop($))).toBe('')
  expect(w.receiptFiles().length).toBe(1)
  expect(blockOf(await stop($))).toBe('')
  expect(w.adapterRuns).toBe(1)
  expect((await command($, 'status')).text).toContain('receipt: current')
})

test('a forged receipt is refused and the gates run', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  const statePath = w.stateFiles()[0] as string
  const forged = { v: 1, root: ROOT, base: 'h1', tree: 't1', verdict: 'PASS', report: '', at: 'x', mac: '0'.repeat(64) }
  w.put(statePath.replace('state.json', 'receipt.json'), JSON.stringify(forged))
  expect(blockOf(await stop($))).toContain('verdict FAIL')
  expect(w.adapterRuns).toBe(1)
  expect((await command($, 'status')).text).toContain('seal does not match')
})

test('a stale receipt is refused after the tree changes', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  expect(blockOf(await stop($))).toBe('')
  w.tree = 't2'
  w.adapter = out(FAIL, 1)
  expect(blockOf(await stop($))).toContain('verdict FAIL')
  expect(w.adapterRuns).toBe(2)
})

test('git commit and push: refused without a current receipt, allowed with one, also after the commit', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  expect(denyOf(await bash($, 'git commit -am wip'))).toContain('git commit refused')
  expect(blockOf(await stop($))).toBe('')
  expect(denyOf(await bash($, 'git commit -am wip'))).toBe('')
  w.head = 'h2'
  w.status = ''
  expect(denyOf(await bash($, 'git push origin main'))).toBe('')
  w.ancestor = false
  expect(denyOf(await bash($, 'git push origin main'))).toContain('git push refused')
})

test('the model cannot touch the state folder or call the toggle, even when the mode is off', async ($, on) => {
  const w = new World()
  install(on, w)
  expect(denyOf(await $.tool.call({ tool: 'Write', file_path: DATA + '/ub-mode/projects/x/state.json', content: '{}' } as any))).toContain('state folder')
  expect(denyOf(await bash($, 'cat "${CLAUDE_PLUGIN_DATA}/ub-mode/key"'))).toContain('state folder')
  expect(denyOf(await $.tool.call({ tool: 'Skill', skill: 'ub-mode-gates:ub-mode', args: 'disable' } as any))).toContain('only the owner')
  expect(denyOf(await $.tool.call({ tool: 'Read', file_path: ROOT + '/calc.py' } as any))).toBe('')
})

test('an unavailable tool folder blocks and is never a pass', async ($, on) => {
  const w = new World()
  install(on, w)
  w.toolsOk = false
  await command($, 'enable')
  const r = blockOf(await stop($))
  expect(r).toContain('could not run')
  expect(r).toContain('crapper is missing')
  expect(w.adapterRuns).toBe(0)
  expect(w.receiptFiles().length).toBe(0)
})

test('disable releases a stop held by a running gate', async ($, on) => {
  const w = new World()
  install(on, w)
  let release: () => void = () => undefined
  w.hold = new Promise<void>((resolve) => {
    release = resolve
  })
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  const held = stop($)
  for (let i = 0; i < 100 && w.adapterRuns === 0; i++) await sleep(5)
  expect(w.adapterRuns).toBe(1)
  expect((await command($, 'disable')).text).toContain('let go')
  try {
    expect(blockOf(await held)).toBe('')
  } finally {
    release()
  }
  await sleep(20)
  expect(w.receiptFiles().length).toBe(0)
})

test('a removed test file blocks until the owner accepts it, on the same tree', async ($, on) => {
  const w = new World()
  install(on, w)
  w.status = ' D test_a.py\0'
  w.removed = ':100644 000000 b1 0000 D\0test_a.py\0'
  w.adapter = out(JSON.stringify({ ...JSON.parse(PASS), verdict: 'INCOMPLETE', removed_unaccepted: ['test_a.py'] }), 2)
  await command($, 'enable')
  expect(blockOf(await stop($))).toContain('/ub-mode accept-removed test_a.py')
  expect((await command($, 'accept-removed test_a.py', 'sdk')).text).toContain('refused')
  expect((await command($, 'accept-removed test_a.py')).text).toContain('accepted')
  w.adapter = out(PASS)
  expect(blockOf(await stop($))).toBe('')
  expect(w.adapterArgv.join(' ')).toContain('--accept-removed test_a.py')
  expect(w.receiptFiles().length).toBe(1)
})

test('a change with no Python source passes with a note and a receipt', async ($, on) => {
  const w = new World()
  install(on, w)
  w.status = ' M README.md\0?? web/app.ts\0'
  await command($, 'enable')
  expect(blockOf(await stop($))).toBe('')
  expect(w.adapterRuns).toBe(0)
  expect(w.receiptFiles().length).toBe(1)
  expect(w.logs.join('\n')).toContain('web/app.ts')
})

test('a red task completion is never let through; a red stop is, unverified, after repeated blocks', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  for (let i = 0; i < 5; i++) expect(blockOf(await task($))).toContain('FAIL')
  await command($, 'enable')
  for (let i = 0; i < 3; i++) expect(blockOf(await stop($))).toContain('FAIL')
  expect(blockOf(await stop($))).toBe('')
  expect(w.logs.join('\n')).toContain('NOT verified')
  expect(denyOf(await bash($, 'git commit -m x'))).toContain('git commit refused')
})

test('a subagent that changed nothing is not held; one that changed the tree is', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  await $.classic.SubagentStart({ ...base, hook_event_name: 'SubagentStart', agent_id: 'a1', agent_type: 'Explore' } as any)
  const stopA = { ...base, hook_event_name: 'SubagentStop', stop_hook_active: false, agent_id: 'a1', agent_type: 'Explore', agent_transcript_path: '/t2' }
  expect(blockOf(await $.classic.SubagentStop(stopA as any))).toBe('')
  expect(w.adapterRuns).toBe(0)
  await $.classic.SubagentStart({ ...base, hook_event_name: 'SubagentStart', agent_id: 'a2', agent_type: 'general-purpose' } as any)
  w.tree = 't2'
  const stopB = { ...stopA, agent_id: 'a2', agent_type: 'general-purpose' }
  expect(blockOf(await $.classic.SubagentStop(stopB as any))).toContain('verdict FAIL')
})

test('the report of a subagent let through red is marked, one that passed is not', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  await $.classic.SubagentStart({ ...base, hook_event_name: 'SubagentStart', agent_id: 'r1', agent_type: 'x' } as any)
  w.tree = 't2'
  const end = () =>
    $.classic.SubagentStop({ ...base, hook_event_name: 'SubagentStop', stop_hook_active: false, agent_id: 'r1', agent_type: 'x', agent_transcript_path: '/t2' } as any)
  const report = async () => {
    const r = await $.agent.report({ agentId: 'r1', subagentType: 'x', provider: { plugin: 'engine', tier: 'core' }, status: 'completed', text: 'all done' } as any)
    return r.text ?? ''
  }
  for (let i = 0; i < 3; i++) expect(blockOf(await end())).toContain('FAIL')
  expect(blockOf(await end())).toBe('')
  expect(await report()).toContain('NOT VERIFIED')
  expect(await report()).toContain('all done')
  w.tree = 't3'
  w.adapter = out(PASS)
  expect(blockOf(await end())).toBe('')
  expect(await report()).toBe('all done')
})

test('each agent is blocked three times before its own stop goes', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  const agent = (id: string) =>
    $.classic.SubagentStop({ ...base, hook_event_name: 'SubagentStop', stop_hook_active: false, agent_id: id, agent_type: 'x', agent_transcript_path: '/t2' } as any)
  for (let i = 0; i < 3; i++) expect(blockOf(await agent('b1'))).toContain('FAIL')
  for (let i = 0; i < 3; i++) expect(blockOf(await stop($))).toContain('FAIL')
  expect(blockOf(await agent('b1'))).toBe('')
  expect(blockOf(await stop($))).toBe('')
  expect(w.receiptFiles().length).toBe(0)
})

test('one run at a time: a live lock of another session blocks without running', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  const statePath = w.stateFiles()[0] as string
  w.put(statePath.replace('state.json', 'run.lock'), JSON.stringify({ owner: 'other', startedAt: Date.now(), deadline: Date.now() + 600000 }))
  // A busy block does not count toward the release after repeated blocks: every one of these stays blocked.
  for (let i = 0; i < 5; i++) expect(blockOf(await stop($))).toContain('already in progress')
  expect(w.adapterRuns).toBe(0)
})

test('a hand-edited state file counts as ON', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  const statePath = w.stateFiles()[0] as string
  w.put(statePath, JSON.stringify({ ...JSON.parse(w.files.get(statePath)?.text ?? '{}'), enabled: false }))
  expect(blockOf(await stop($))).toContain('verdict FAIL')
  expect((await command($, 'status')).text).toContain('cannot be trusted')
})

test('a report whose exit code disagrees with its verdict is not trusted', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out(PASS, 1)
  await command($, 'enable')
  expect(blockOf(await stop($))).toContain('does not match its verdict')
  expect(w.receiptFiles().length).toBe(0)
})

test('a clean tree passes with no run and its receipt allows the push', async ($, on) => {
  const w = new World()
  install(on, w)
  w.status = ''
  await command($, 'enable')
  expect(denyOf(await bash($, 'git push'))).toContain('git push refused')
  expect(blockOf(await stop($))).toBe('')
  expect(w.adapterRuns).toBe(0)
  expect(denyOf(await bash($, 'git push'))).toBe('')
})

test('an edit and a commit in one command do not slip through: the next stop gates what changed since the receipt', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  expect(blockOf(await stop($))).toBe('')
  expect(denyOf(await bash($, 'sed -i s/1/2/ calc.py && git commit -am x'))).toBe('')
  w.tree = 't2'
  w.head = 'h2'
  w.status = ''
  w.diff = 'calc.py\0'
  w.adapter = out(FAIL, 1)
  expect(blockOf(await stop($))).toContain('verdict FAIL')
  expect(w.adapterArgv.join(' ')).toContain('--changed calc.py')
  expect(denyOf(await bash($, 'git push'))).toContain('git push refused')
})

test('the gate runner is the pinned interpreter of the tool folder', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable /opt/ub-tools')
  await stop($)
  expect(w.adapterArgv[0]).toBe('/opt/ub-tools/envs/ub/bin/python')
  expect((await command($, 'status')).text).toContain('gate runner interpreter: /opt/ub-tools/envs/ub/bin/python')
})

test('a file that only quotes the state folder path in its text can be written', async ($, on) => {
  const w = new World()
  install(on, w)
  const call = { tool: 'Write', file_path: ROOT + '/notes.md', content: 'state is in ${CLAUDE_PLUGIN_DATA}/ub-mode/ and ' + DATA + '/ub-mode/key' }
  expect(denyOf(await $.tool.call(call as any))).toBe('')
})

test('a cached run that could not finish is not reported as a code problem', async ($, on) => {
  const w = new World()
  install(on, w)
  w.adapter = out('', 1)
  await command($, 'enable')
  expect(blockOf(await stop($))).toContain('could not run')
  const again = blockOf(await stop($))
  expect(again).toContain('nothing was rerun')
  expect(again).not.toContain('Fix the code')
  expect(w.adapterRuns).toBe(1)
})

test('a failed diff since the receipt blocks, runs nothing and leaves the old receipt as it was', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  expect(blockOf(await stop($))).toBe('')
  const receipt = w.receiptFiles()[0] as string
  const before = w.files.get(receipt)!.text
  const runs = w.adapterRuns
  w.tree = 't2'
  w.head = 'h2'
  w.status = ''
  w.diffExit = 1
  expect(blockOf(await stop($))).toContain('could not list what changed since the last receipt')
  expect(w.files.get(receipt)!.text).toBe(before)
  expect(w.adapterRuns).toBe(runs)
  expect(denyOf(await bash($, 'git push'))).toContain('git push refused')
})

test('commits made while the mode was off are gated at the first stop after enable', async ($, on) => {
  const w = new World()
  install(on, w)
  w.status = ''
  w.remotes = 'refs/remotes/origin/main'
  w.revList = 'h1\n-h0\n'
  w.diff = 'calc.py\0'
  w.adapter = out(FAIL, 1)
  await command($, 'enable')
  expect(blockOf(await stop($))).toContain('verdict FAIL')
  expect(w.adapterArgv.join(' ')).toContain('--changed calc.py')
  expect(denyOf(await bash($, 'git push'))).toContain('git push refused')
})

test('when git cannot list the unpushed commits the stop blocks and writes no receipt', async ($, on) => {
  const w = new World()
  install(on, w)
  w.status = ''
  w.remotes = 'refs/remotes/origin/main'
  w.revExit = 128
  await command($, 'enable')
  expect(blockOf(await stop($))).toContain('could not run')
  expect(w.receiptFiles()).toEqual([])
  expect(w.adapterRuns).toBe(0)
})

test('a push is refused while gated files differ from HEAD, a commit is not', async ($, on) => {
  const w = new World()
  install(on, w)
  await command($, 'enable')
  expect(blockOf(await stop($))).toBe('')
  w.diff = 'calc.py\0'
  expect(denyOf(await bash($, 'git push'))).toContain('differ from HEAD')
  expect(denyOf(await bash($, 'git commit -am x'))).toBe('')
  w.diff = 'notes.md\0'
  expect(denyOf(await bash($, 'git push'))).toBe('')
})
