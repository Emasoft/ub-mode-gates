// Unit tests of hooks/ub-mode-logic.mjs (TRDD-HAQ8AU6A). Run with: node --test tests/mod/logic.test.mjs
// The logic module is pure, so these tests open no file, process or socket; the one file read below
// (the hooks module source, for the import rule) is a synchronous read that leaves nothing open.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash, createHmac } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import * as L from '../../hooks/ub-mode-logic.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const KEY = 'ab'.repeat(32)
const OTHER_KEY = 'cd'.repeat(32)
const ROOT = '/work/project'
const AT = '2026-12-13T10:00:00.000Z'

test('sha256Hex matches node:crypto across padding edges and unicode', () => {
  const inputs = ['', 'abc', 'x'.repeat(55), 'x'.repeat(56), 'x'.repeat(63), 'x'.repeat(64), 'x'.repeat(65), 'y'.repeat(1000), 'caffè ☕ 𝄞 done']
  for (const s of inputs) assert.equal(L.sha256Hex(s), createHash('sha256').update(s, 'utf8').digest('hex'), JSON.stringify(s.slice(0, 20)))
})

test('utf8 writes a lone surrogate as U+FFFD, as TextEncoder does', () => {
  assert.deepEqual(L.utf8('a\ud800b'), [...new TextEncoder().encode('a\ud800b')])
})

test('hmacHex matches node:crypto for a hex key, a short text key and a long text key', () => {
  assert.equal(L.hmacHex(KEY, 'message'), createHmac('sha256', Buffer.from(KEY, 'hex')).update('message').digest('hex'))
  assert.equal(L.hmacHex('key', 'The quick brown fox'), createHmac('sha256', 'key').update('The quick brown fox').digest('hex'))
  const long = 'k'.repeat(100)
  assert.equal(L.hmacHex(long, 'm'), createHmac('sha256', long).update('m').digest('hex'))
})

test('interpretSums passes only the exact list, and names what differs', () => {
  const sums = { 'a.py': KEY, 'b.py': OTHER_KEY }
  const run = (found, exitCode = 0, stderr = '') => ({ exitCode, stdout: JSON.stringify(found), stderr })
  assert.deepEqual(L.interpretSums(run(sums), sums), { ok: true, reasons: [] })
  assert.deepEqual(L.interpretSums(run({ ...sums, 'c.py': KEY }), sums).ok, true)
  assert.deepEqual(L.interpretSums(run({ 'a.py': OTHER_KEY, 'b.py': 'IsADirectoryError' }), sums), {
    ok: false,
    reasons: ['a.py is not the released file', 'b.py could not be read (IsADirectoryError)'],
    fix: 'update or reinstall the plugin',
  })
  for (const bad of [null, run(sums, 1, 'x\nboom\n'), run(null), run({ 'a.py': KEY })]) {
    const got = L.interpretSums(bad, sums)
    assert.deepEqual([got.ok, got.late, got.fix], [false, false, 'check that python3 runs in a terminal'])
  }
  assert.deepEqual(L.interpretSums(run(sums, 1, 'x\nboom\n'), sums).reasons, ['the runner files could not be compared with the release: python3 gave no full list: boom'])
})

test('sumsArgv starts an isolated python with the plugin folder and every name of the list', () => {
  const argv = L.sumsArgv('/plugin', { 'a.py': KEY, 'b/c.lock': KEY })
  assert.deepEqual([argv.slice(0, 3), argv.slice(4)], [['python3', '-I', '-c'], ['/plugin', 'a.py', 'b/c.lock']])
})
test('isTimeout goes by the kind or the message', () => {
  assert.deepEqual([null, new Error('no python'), { kind: 'error' }].map(L.isTimeout), [false, false, false])
  assert.deepEqual([{ kind: 'timeout' }, new Error('timed out after 5 ms')].map(L.isTimeout), [true, true])
})
test('sameText and isKey', () => {
  assert.equal(L.sameText('abc', 'abc'), true)
  assert.equal(L.sameText('abc', 'abd'), false)
  assert.equal(L.sameText('abc', 'abcd'), false)
  assert.equal(L.isKey(KEY), true)
  assert.equal(L.isKey(KEY.toUpperCase()), false)
  assert.equal(L.isKey('ab'), false)
})

test('projectPaths keeps every file of a project under <data>/ub-mode/projects/<id>', () => {
  const p = L.projectPaths('/data/', ROOT)
  assert.equal(p.base, '/data/ub-mode')
  assert.equal(p.id, L.sha256Hex(ROOT).slice(0, 16))
  assert.equal(p.state, `/data/ub-mode/projects/${p.id}/state.json`)
  assert.equal(p.receipt, `/data/ub-mode/projects/${p.id}/receipt.json`)
  assert.equal(p.lock, `/data/ub-mode/projects/${p.id}/run.lock`)
  assert.equal(p.key, '/data/ub-mode/key')
  assert.notEqual(L.projectId('/work/other'), p.id)
})

test('pickToolsRoot: the owner path from enable, then UB_GATES_TOOLS, then <data>/tools', () => {
  assert.equal(L.pickToolsRoot('/owner/tools', '/env/tools', '/data'), '/owner/tools')
  assert.equal(L.pickToolsRoot(null, '/env/tools', '/data'), '/env/tools')
  assert.equal(L.pickToolsRoot(null, '  ', '/data/'), '/data/tools')
  assert.equal(L.pickToolsRoot(null, undefined, '/data'), '/data/tools')
})

test('state: no file is OFF, a sealed file is read back, anything else counts as ON with a reason', () => {
  assert.deepEqual(L.readState(null, KEY, ROOT), { status: 'absent', enabled: false, toolsRoot: null })
  const on = L.sealState({ root: ROOT, enabled: true, toolsRoot: '/t', at: AT }, KEY)
  assert.deepEqual(L.readState(on, KEY, ROOT), { status: 'valid', enabled: true, toolsRoot: '/t', at: AT })
  const off = L.sealState({ root: ROOT, enabled: false, toolsRoot: null, at: AT }, KEY)
  assert.equal(L.readState(off, KEY, ROOT).enabled, false)
  const forgedOff = JSON.stringify({ ...JSON.parse(on), enabled: false })
  const forged = L.readState(forgedOff, KEY, ROOT)
  assert.equal(forged.status, 'invalid')
  assert.equal(forged.enabled, true)
  assert.match(forged.reason, /seal does not match/)
  assert.equal(L.readState(on, OTHER_KEY, ROOT).status, 'invalid')
  assert.equal(L.readState(on, '', ROOT).status, 'invalid')
  assert.match(L.readState(on, KEY, '/elsewhere').reason, /another folder/)
  assert.equal(L.readState('not json', KEY, ROOT).status, 'invalid')
  assert.equal(L.readState('{"v":1}', KEY, ROOT).status, 'invalid')
})

test('receipts: sealed round trip; edited, hand-written or wrong-key receipts are refused', () => {
  const text = L.sealReceipt({ root: ROOT, base: 'h1', tree: 't1', verdict: 'PASS', report: 'd', at: AT }, KEY)
  const ok = L.parseReceipt(text, KEY)
  assert.equal(ok.status, 'sealed')
  assert.equal(ok.receipt.tree, 't1')
  assert.deepEqual(L.parseReceipt(null, KEY), { status: 'absent' })
  const edited = JSON.stringify({ ...JSON.parse(text), tree: 't2' })
  assert.match(L.parseReceipt(edited, KEY).reason, /seal does not match/)
  const handWritten = JSON.stringify({ v: 1, root: ROOT, base: 'h1', tree: 't1', verdict: 'PASS', report: '', at: AT, mac: '0'.repeat(64) })
  assert.equal(L.parseReceipt(handWritten, KEY).status, 'invalid')
  assert.equal(L.parseReceipt(text, OTHER_KEY).status, 'invalid')
  assert.equal(L.parseReceipt(text, '').status, 'invalid')
  const red = L.sealReceipt({ root: ROOT, base: 'h1', tree: 't1', verdict: 'FAIL', report: '', at: AT }, KEY)
  assert.equal(L.parseReceipt(red, KEY).status, 'invalid')
  assert.equal(L.parseReceipt('{', KEY).status, 'invalid')
})

test('receiptCurrent: same tree and a base at or below HEAD; anything else is stale', () => {
  const r = { root: ROOT, base: 'h1', tree: 't1' }
  assert.equal(L.receiptCurrent(r, { root: ROOT, tree: 't1', head: 'h1', baseIsAncestor: false }).current, true)
  assert.equal(L.receiptCurrent(r, { root: ROOT, tree: 't1', head: 'h2', baseIsAncestor: true }).current, true)
  assert.match(L.receiptCurrent(r, { root: ROOT, tree: 't2', head: 'h1', baseIsAncestor: true }).reason, /tree changed/)
  assert.match(L.receiptCurrent(r, { root: ROOT, tree: 't1', head: 'h2', baseIsAncestor: false }).reason, /descendant/)
  assert.equal(L.receiptCurrent(r, { root: ROOT, tree: 't1', head: '', baseIsAncestor: true }).current, false)
  assert.equal(L.receiptCurrent({ ...r, base: '' }, { root: ROOT, tree: 't1', head: 'h9', baseIsAncestor: false }).current, true)
  assert.equal(L.receiptCurrent(r, { root: '/other', tree: 't1', head: 'h1', baseIsAncestor: true }).current, false)
  assert.equal(L.needsAncestorCheck(r, 'h2'), true)
  assert.equal(L.needsAncestorCheck(r, 'h1'), false)
  assert.equal(L.needsAncestorCheck(r, ''), false)
  assert.equal(L.needsAncestorCheck({ ...r, base: '' }, 'h2'), false)
})

test('parsePorcelainZ keeps added, modified, renamed (new name) and untracked paths, not deletions', () => {
  const out = [' M a.py', '?? new.py', 'R  b2.py', 'b1.py', ' D gone.py', 'A  docs/x.md', 'C  c2.py', 'c1.py', ''].join('\0')
  assert.deepEqual(L.parsePorcelainZ(out), ['a.py', 'b2.py', 'c2.py', 'docs/x.md', 'new.py'])
  assert.deepEqual(L.parsePorcelainZ(''), [])
})

test('changeKind: clean, no-python (other source named), gate', () => {
  assert.equal(L.changeKind([]).kind, 'clean')
  const docs = L.changeKind(['README.md', 'web/app.ts', 'types/x.d.ts'])
  assert.equal(docs.kind, 'no-python')
  assert.deepEqual(docs.otherSource, ['web/app.ts'])
  assert.equal(L.changeKind(['README.md', 'pkg/m.py']).kind, 'gate')
})

test('adapterArgv runs the pinned interpreter, grants every step and adds the paths changed since the receipt', () => {
  const argv = L.adapterArgv('/tools/envs/ub/bin/python', ROOT, '/tools', ['pkg/a.py', 'b.py'])
  assert.deepEqual(argv.slice(0, 4), ['/tools/envs/ub/bin/python', '-B', '-m', 'scripts.ub_gates.adapter'])
  for (const flag of L.GRANT_FLAGS) assert.ok(argv.includes(flag), flag)
  assert.ok(argv.includes('--changed-from-git'))
  assert.equal(argv[argv.indexOf('--root') + 1], ROOT)
  assert.equal(argv[argv.indexOf('--tools-root') + 1], '/tools')
  assert.equal(argv[argv.indexOf('--seconds') + 1], String(L.LAUNCH_SECONDS))
  assert.deepEqual(argv.filter((_, i) => argv[i - 1] === '--changed'), ['pkg/a.py', 'b.py'])
  assert.equal(L.adapterArgv('p', ROOT, '/t').includes('--changed'), false)
  assert.ok(L.LAUNCH_SECONDS * 1000 < L.RUN_TIMEOUT_MS, 'one launch fits inside the run timeout')
  assert.ok(L.RUN_TIMEOUT_MS <= 600000, 'within the $.process.run cap')
  assert.equal(L.toolPython('/tools/'), '/tools/envs/ub/bin/python')
  assert.deepEqual(L.toolCheckArgv('/tools'), ['python3', '-B', '-m', 'scripts.ub_gates.setup_tools', '--root', '/tools', '--check'])
})

test('parseRemovedZ reads the path and the removed content id of each Python file', () => {
  const raw = ':100644 000000 aaa1 0000 D\0a b.py\0:100755 000000 bbb2 0000 D\0notes.md\0:100644 000000 ccc3 0000 D\0pkg/test_x.py\0'
  assert.deepEqual(L.parseRemovedZ(raw), [{ path: 'a b.py', blob: 'aaa1' }, { path: 'pkg/test_x.py', blob: 'ccc3' }])
  assert.deepEqual(L.parseRemovedZ(''), [])
})

test('acceptances hold for one path and content, and only while the seal, key and folder are ours', () => {
  const a = { path: 'test_a.py', blob: '1' }
  const a2 = { path: 'test_a.py', blob: '2' }
  const b = { path: 'test_b.py', blob: '1' }
  assert.deepEqual(L.acceptedPaths([a, b], [a]), ['test_a.py'])
  assert.deepEqual(L.acceptedPaths([a, a2], [a]), [], 'one of two removed contents is not enough')
  assert.deepEqual(L.acceptedPaths([a, a2], [a, a2]), ['test_a.py'])
  assert.deepEqual(L.acceptItems([a, a2, b], [b, { path: 'back.py', blob: '9' }], 'test_a.py'), [a, a2, b])
  const text = L.sealAccepted({ root: ROOT, items: [{ ...a, extra: 1 }], at: AT }, KEY)
  assert.deepEqual(L.readAccepted(text, KEY, ROOT), [a])
  const parsed = JSON.parse(text)
  const forged = JSON.stringify({ ...parsed, items: [b] })
  for (const [t, k, root] of [[null, KEY, ROOT], ['{', KEY, ROOT], ['{"items":1}', KEY, ROOT], [forged, KEY, ROOT], [text, OTHER_KEY, ROOT], [text, '', ROOT], [text, KEY, '/else']]) {
    assert.deepEqual(L.readAccepted(t, k, root), [])
  }
})

test('isTestPath follows classify.refused', () => {
  const yes = ['conftest.py', 'pkg/conftest.py', 'test_a.py', 'pkg/a_test.py', 'tests/helper.py', 'test/x.py', 'spec/x.py', 'specs/x.py', '__tests__/x.py', 'src/test/x.py', 'src/tests/x.py']
  const no = ['a.py', 'pkg/tests/helper.py', 'src/spec/x.py', 'lib/test/x.py', 'testing.py', 'latest.py']
  assert.deepEqual([...yes, ...no].filter(L.isTestPath), yes)
})

test('parseArgs takes the rest of the line after accept-removed as one path', () => {
  assert.deepEqual(L.parseArgs('  accept-removed  ./my tests/test_a.py '), { action: 'accept-removed', path: 'my tests/test_a.py' })
  assert.equal(L.parseArgs('accept-removed').action, 'usage')
})

test('parseNameZ lists git diff --name-only -z paths once each', () => {
  assert.deepEqual(L.parseNameZ('b.py\0a.py\0b.py\0'), ['a.py', 'b.py'])
  assert.deepEqual(L.parseNameZ(''), [])
})

test('cachedMessage keeps a run that could not finish apart from a red verdict', () => {
  assert.match(L.cachedMessage({ kind: 'unavailable', verdict: 'UNAVAILABLE', lines: ['timed out'] }), /could not run/)
  assert.doesNotMatch(L.cachedMessage({ kind: 'unavailable', verdict: 'UNAVAILABLE', lines: ['timed out'] }), /Fix the code/)
  assert.match(L.cachedMessage({ kind: 'red', verdict: 'FAIL', lines: ['x'] }), /still FAIL/)
})

test('a block asks for no change of code or tests when only a time limit stopped the gates', () => {
  const FIX = /Fix the code or its tests/
  const TIME = /A time limit stopped a gate, so that gate gave no verdict on the code: .* Do not shorten, skip or remove a test to get through\. Tell the owner, who can type \/ub-mode enable/
  const KEEP = /Do not edit the ub-mode state or receipt files and do not try to turn ub-mode off; only the owner can\.$/
  const block = (verdict, ...lines) => L.blockMessage({ verdict, lines, cached: false })
  const drift = 'preflight INCOMPLETE: timed out after 540 s; left behind: undeclared manifest directory: target/mutation-workers/run-1'
  // The first three were seen in real runs at a short limit, the others are the runner's own texts.
  const timed = [
    drift,
    'Gate 2 dryer (similarity under 0.8) INCOMPLETE: pytest collection failed (exit -9, timeout=True):',
    'Gate 1 crapper (CRAP under 10) INCOMPLETE: crapper failed (exit -9, timeout=True): + python -m coverage run',
    'Gate 1 crapper (CRAP under 10) INCOMPLETE: crapper evidence invalid: functions helper failed (exit -9, timeout=True): ',
    'Gate 3 mutator (no survivors, no uncovered lines) INCOMPLETE: baseline timed out: collected 3 items',
    'Gate 3 mutator (no survivors, no uncovered lines) INCOMPLETE: mutator scan failed (exit 0, timeout=True): ',
    'Gate 3 mutator (no survivors, no uncovered lines) INCOMPLETE: sweep: timed out',
    'Gate 3 mutator (no survivors, no uncovered lines) INCOMPLETE: scan: timed out',
  ]
  for (const line of timed) {
    const text = block('INCOMPLETE', line, '  calc.py: survived 0, uncovered 0, killed 3')
    assert.match(text, TIME, line)
    assert.doesNotMatch(text, FIX, line)
    assert.match(text, KEEP)
  }
  assert.match(L.cachedMessage({ kind: 'red', verdict: 'INCOMPLETE', lines: [drift] }), TIME)
  // The runner names the step that ran out of time and gives that one reason to the preflight and to all three gates.
  for (const step of ['test collection', 'project tests', 'functions helper', 'walk helper', 'duplicates helper', 'crapper', 'mutation scan', 'mutation sweep']) {
    const reasons = [`${step}: timed out after 540 s; left behind: undeclared manifest directory: target`]
    const part = { status: 'INCOMPLETE', reasons }
    const text = block('INCOMPLETE', ...L.summarizeReport({ verdict: 'INCOMPLETE', preflight: part, gates: { g1: part, g2: part, g3: part } }))
    assert.equal(text.split(`INCOMPLETE: ${reasons[0]}`).length, 5, text)
    assert.match(text, TIME, step)
    assert.doesNotMatch(text, FIX, step)
  }
  // Gate 3 cannot start without the coverage of gate 1. That is no reason of its own, unless it stands alone.
  const follows = 'Gate 3 mutator (no survivors, no uncovered lines) INCOMPLETE: verified fresh coverage is required for --use-existing-coverage'
  assert.doesNotMatch(block('INCOMPLETE', timed[2], follows), FIX)
  assert.match(block('INCOMPLETE', timed[2], follows), TIME)
  assert.match(block('INCOMPLETE', follows), FIX)
  assert.doesNotMatch(block('INCOMPLETE', follows), TIME)
  // Another reason stands beside it: both are said.
  const both = block('INCOMPLETE', drift, 'Gate 1 crapper (CRAP under 10) INCOMPLETE: no data for x.py')
  assert.match(both, TIME)
  assert.match(both, FIX)
  // A test of the project that prints such words is a finding on the code, and so is every other line.
  const own = [
    'Gate 3 mutator (no survivors, no uncovered lines) FAIL: baseline failed with exit 1: E TimeoutError: timed out',
    'Gate 1 crapper (CRAP under 10) INCOMPLETE: crapper failed (exit 1, timeout=False): E socket timed out',
    'Gate 3 mutator (no survivors, no uncovered lines) FAIL: Mutator does not distinguish test failures from timeouts or failed launches',
  ]
  for (const line of own) {
    assert.doesNotMatch(block('FAIL', line), /time limit/, line)
    assert.match(block('FAIL', line), FIX, line)
  }
  assert.match(block('FAIL', 'x'), KEEP)
  assert.match(block('FAIL'), FIX)
})
function report(verdict, gates, preflight = { status: 'PASS', reasons: [] }) {
  const pass = { status: 'PASS', reasons: [], details: {} }
  return JSON.stringify({ verdict, preflight, gates: { g1: pass, g2: pass, g3: pass, ...gates }, changed: [], removed: [], limits: {} })
}

test('interpretAdapter trusts only a JSON verdict that matches the exit code', () => {
  const pass = L.interpretAdapter({ exitCode: 0, stdout: report('PASS', {}), stderr: '' })
  assert.equal(pass.kind, 'pass')
  assert.equal(pass.digest, L.sha256Hex(report('PASS', {})))
  assert.equal(L.interpretAdapter({ exitCode: 0, stdout: report('NOT_APPLICABLE', {}), stderr: '' }).kind, 'pass')
  const g1 = { status: 'FAIL', reasons: ['calc.py: classify: CRAP 10 or more'], details: { files: { 'calc.py': { functions: [{ name: 'classify', complexity: 10, covered: 20, total: 20, status: 'FAIL' }] } } } }
  const fail = L.interpretAdapter({ exitCode: 1, stdout: report('FAIL', { g1 }), stderr: '' })
  assert.equal(fail.kind, 'fail')
  assert.ok(fail.lines.some((l) => l.includes('Gate 1 crapper') && l.includes('CRAP 10 or more')))
  assert.ok(fail.lines.some((l) => l.includes('calc.py: classify: complexity 10, covered 20/20')))
  const g3 = { status: 'FAIL', reasons: ['m.py: survived'], details: { files: { 'm.py': { survived: 2, uncovered: 1, killed: 3 } } } }
  assert.ok(L.interpretAdapter({ exitCode: 1, stdout: report('FAIL', { g3 }), stderr: '' }).lines.some((l) => l.includes('survived 2, uncovered 1')))
  const inc = L.interpretAdapter({ exitCode: 2, stdout: report('INCOMPLETE', {}, { status: 'INCOMPLETE', reasons: ['tool folder missing'] }), stderr: '' })
  assert.equal(inc.kind, 'incomplete')
  assert.ok(inc.lines.some((l) => l.includes('preflight INCOMPLETE: tool folder missing')))
  for (const bad of [
    { exitCode: 1, stdout: report('PASS', {}), stderr: '' },
    { exitCode: 0, stdout: report('FAIL', {}), stderr: '' },
    { exitCode: 0, stdout: report('MAYBE', {}), stderr: '' },
    { exitCode: 0, stdout: report('PASS', {}), stderr: '', isStdoutTruncated: true },
    { exitCode: 1, stdout: '', stderr: 'Traceback\nImportError: cannot import name UTC' },
    null,
  ]) assert.equal(L.interpretAdapter(bad).kind, 'unavailable', JSON.stringify(bad))
  assert.match(L.interpretAdapter({ exitCode: 1, stdout: '', stderr: 'Traceback\nImportError: cannot import name UTC\n' }).lines[0], /ImportError: cannot import name UTC/)
})

test('only an INCOMPLETE run is called late, and a report without a preflight part is read too', () => {
  const late = { status: 'INCOMPLETE', reasons: ['time limit: git did not finish in 60 s'] }
  assert.equal(L.interpretAdapter({ exitCode: 2, stdout: report('INCOMPLETE', {}, late), stderr: '' }).late, true)
  assert.equal(L.interpretAdapter({ exitCode: 1, stdout: report('FAIL', {}, late), stderr: '' }).kind, 'fail')
  assert.equal(L.interpretAdapter({ exitCode: 2, stdout: report('INCOMPLETE', {}, null), stderr: '' }).kind, 'incomplete')
})

test('interpretToolCheck: only exit 0 with ok true is the proven folder', () => {
  assert.deepEqual(L.interpretToolCheck({ exitCode: 0, stdout: '{"ok": true, "reasons": []}', stderr: '' }), { ok: true, reasons: [] })
  assert.deepEqual(L.interpretToolCheck({ exitCode: 1, stdout: '{"ok": false, "reasons": ["crapper missing"]}', stderr: '' }), { ok: false, reasons: ['crapper missing'] })
  assert.equal(L.interpretToolCheck({ exitCode: 0, stdout: 'garbage', stderr: '' }).ok, false)
  assert.match(L.interpretToolCheck({ exitCode: 1, stdout: '', stderr: 'No module named scripts' }).reasons[0], /No module named scripts/)
  assert.equal(L.interpretToolCheck(null).ok, false)
  const late = 'time limit: git did not finish in 60 s'
  assert.deepEqual(L.interpretToolCheck({ exitCode: 1, stdout: JSON.stringify({ ok: false, reasons: [late] }), stderr: '' }), { ok: false, reasons: [late], late: true })
})

test('lockInfo: a fresh lock holds, an old or unreadable one has expired', () => {
  const text = L.lockText('s1', 1000)
  assert.deepEqual(L.lockInfo(text, 2000), { expired: false, owner: 's1', startedAt: 1000 })
  assert.equal(L.lockInfo(text, 1000 + L.LOCK_TTL_MS + 1).expired, true)
  assert.equal(L.lockInfo('{', 0).expired, true)
})

test('nextBlocks counts blocks per kind on one tree and restarts on another', () => {
  assert.deepEqual(L.nextBlocks(undefined, 't1', 'red'), { tree: 't1', counts: { red: 1 } })
  const two = { tree: 't1', counts: { red: 2 } }
  assert.deepEqual(L.nextBlocks(two, 't1', 'red'), { tree: 't1', counts: { red: 3 } })
  assert.deepEqual(L.nextBlocks(two, 't1', 'unavailable'), { tree: 't1', counts: { red: 2, unavailable: 1 } })
  assert.deepEqual(L.nextBlocks(two, 't2', 'red'), { tree: 't2', counts: { red: 1 } })
  assert.deepEqual(two, { tree: 't1', counts: { red: 2 } })
})

test('parseArgs: enable, disable, status; anything else is usage and changes nothing', () => {
  assert.deepEqual(L.parseArgs(''), { action: 'status' })
  assert.deepEqual(L.parseArgs('  status '), { action: 'status' })
  assert.deepEqual(L.parseArgs('enable'), { action: 'enable', toolsRoot: null })
  assert.deepEqual(L.parseArgs('enable /opt/ub-tools/'), { action: 'enable', toolsRoot: '/opt/ub-tools' })
  assert.deepEqual(L.parseArgs('disable'), { action: 'disable' })
  for (const bad of ['enable tools', 'enable /a /b', 'disable now', 'on', 'ENABLE', 'status x']) assert.equal(L.parseArgs(bad).action, 'usage', bad)
  assert.match(L.usageText(L.parseArgs('on').error), /Nothing changed/)
})

test('only the person at the terminal toggles; status is also open to bridge and sdk', () => {
  assert.equal(L.canToggle('composer'), true)
  for (const kind of ['sdk', 'bridge', 'plugin', 'unclassified', 'task-notification', 'peer', 'unknown']) assert.equal(L.canToggle(kind), false, kind)
  for (const kind of ['composer', 'bridge', 'sdk']) assert.equal(L.canReadStatus(kind), true, kind)
  assert.equal(L.canReadStatus('plugin'), false)
})

test('a prompt may be from a person unless its origin names a machine or the host marks it as its own notice', () => {
  const yes = ['composer', 'bridge', 'sdk', 'channel', 'slack-ping', 'auto-continuation', 'unclassified']
  for (const kind of yes) assert.equal(L.mayBeFromPerson({ origin: { kind } }), true, kind)
  assert.equal(L.mayBeFromPerson({}), true)
  assert.equal(L.mayBeFromPerson({ origin: { kind: '' } }), true)
  const no = ['task-notification', 'scheduled-trigger', 'peer', 'peer-send-message', 'projects-relay', 'coordinator', 'observer', 'observer-activity', 'plugin']
  for (const kind of no) assert.equal(L.mayBeFromPerson({ origin: { kind } }), false, kind)
  assert.equal(L.mayBeFromPerson({ origin: { kind: 'unclassified' }, isMeta: true }), false)
})

test('guardedGitCalls finds git commit and git push in common shell forms', () => {
  const subs = (cmd) => L.guardedGitCalls(cmd).map((c) => c.sub)
  assert.deepEqual(subs('git commit -m "fix: x"'), ['commit'])
  assert.deepEqual(subs('git push origin main'), ['push'])
  assert.deepEqual(subs('cd sub && git add . && git commit -am wip'), ['commit'])
  assert.deepEqual(subs('git -c user.name=x commit'), ['commit'])
  assert.deepEqual(subs('/usr/bin/git push'), ['push'])
  assert.deepEqual(subs('GIT_AUTHOR_NAME=x git commit'), ['commit'])
  assert.deepEqual(subs('sudo git push'), ['push'])
  assert.deepEqual(subs('env -i git push'), ['push'])
  assert.deepEqual(subs('x=$(git push)'), ['push'])
  assert.deepEqual(subs('git status\ngit push'), ['push'])
  assert.deepEqual(subs('git \\\n commit'), ['commit'])
  assert.deepEqual(subs('git commit; git push'), ['commit', 'push'])
  assert.deepEqual(L.guardedGitCalls('git -C a -C b push')[0], { sub: 'push', dir: 'a/b' })
  assert.deepEqual(L.guardedGitCalls('git -C /abs commit')[0], { sub: 'commit', dir: '/abs' })
})

test('guardedGitCalls leaves other commands alone', () => {
  for (const cmd of ['git status', 'git log --grep commit', 'git commit-tree x', 'echo "git push"', "echo 'a; git push'", 'ls git commit', 'grep -r "git commit" .', 'gitk push']) {
    assert.deepEqual(L.guardedGitCalls(cmd), [], cmd)
  }
})

test('resolveDir reads a -C folder against the session folder', () => {
  assert.equal(L.resolveDir('/w', null), '/w')
  assert.equal(L.resolveDir('/w/', 'sub'), '/w/sub')
  assert.equal(L.resolveDir('/w', '/abs'), '/abs')
})

test('mentionsProtected catches every spelling of the state folder and nothing else', () => {
  const needles = L.protectedNeedles('/Users/me/.claude/plugins/data/ub-mode-gates-inline', '/Users/me')
  const hit = (e) => L.mentionsProtected(L.guardText(e), needles)
  assert.equal(hit({ tool: 'Write', file_path: '/Users/me/.claude/plugins/data/ub-mode-gates-inline/ub-mode/projects/x/receipt.json', content: '{}' }), true)
  assert.equal(hit({ tool: 'Bash', command: 'rm -rf ~/.claude/plugins/data/ub-mode-gates-inline/ub-mode' }), true)
  assert.equal(hit({ tool: 'Bash', command: 'cat $HOME/.claude/plugins/data/ub-mode-gates-inline/ub-mode/key' }), true)
  assert.equal(hit({ tool: 'Bash', command: 'ls "${CLAUDE_PLUGIN_DATA}/ub-mode"' }), true)
  assert.equal(hit({ tool: 'Bash', command: 'ls ~/.claude/plugins/data/*/ub-mode/projects' }), true)
  assert.equal(hit({ tool: 'Bash', command: 'cat /USERS/ME/.claude/plugins/data/UB-MODE-GATES-INLINE//ub-mode/key' }), true)
  assert.equal(hit({ tool: 'Grep', pattern: 'x', path: '/Users/me/.claude/plugins/data/ub-mode-gates-inline/ub-mode' }), true)
  assert.equal(hit({ tool: 'Glob', pattern: '~/.claude/plugins/data/ub-mode-gates-inline/ub-mode/**' }), true)
  assert.equal(hit({ tool: 'Read', file_path: '/Users/me/.claude/plugins/data/ub-mode-gates-inline/tools/lock/x' }), false)
  assert.equal(hit({ tool: 'Read', file_path: '/Users/me/.claude/plugins/data/ub-mode-gates-inline/ub-mode-extra/x' }), false)
  assert.equal(hit({ tool: 'Read', file_path: '/repo/ub-mode-gates/hooks/ub-mode.mjs' }), false)
  assert.equal(hit({ tool: 'Bash', command: 'grep -r ub-mode skills' }), false)
  // A data folder whose path has no plugins/data part: only the spelled-out needles can match it.
  const plain = L.protectedNeedles('/srv/data', '')
  assert.equal(L.mentionsProtected('/srv/data/ub-mode/key', plain), true)
  assert.equal(L.mentionsProtected('cd /srv && ls data/ub-mode', plain), true)
  assert.equal(L.mentionsProtected('/srv/data/ub-mode-old/key', plain), false)
  // Text a model writes may quote the path (this plugin's own docs do); only path and command fields count.
  assert.equal(hit({ tool: 'Write', file_path: '/repo/SKILL.md', content: 'state lives in ${CLAUDE_PLUGIN_DATA}/ub-mode/ here' }), false)
  assert.equal(hit({ tool: 'Edit', file_path: '/repo/a.md', old_string: 'x', new_string: '~/.claude/plugins/data/ub-mode-gates-inline/ub-mode' }), false)
})

test('guardText keeps the path and command fields only', () => {
  assert.equal(L.guardText({ tool: 'Write', file_path: '/a', content: 'secret' }), '/a')
  assert.equal(L.guardText({ tool: 'Bash', command: 'ls', description: 'list' }), 'ls')
  assert.equal(L.guardText({ tool: 'X', paths: ['/a', 3, '/b'] }), '/a\n/b')
  assert.equal(L.guardText(null), '')
})

test('isToggleToolCall refuses the model a Skill or SlashCommand call of ub-mode', () => {
  assert.equal(L.isToggleToolCall({ tool: 'Skill', skill: 'ub-mode' }), true)
  assert.equal(L.isToggleToolCall({ tool: 'Skill', skill: 'ub-mode-gates:ub-mode', args: 'disable' }), true)
  assert.equal(L.isToggleToolCall({ tool: 'SlashCommand', command: '/ub-mode disable' }), true)
  assert.equal(L.isToggleToolCall({ tool: 'Skill', skill: 'ub-mode-gates:ub-gates' }), false)
  assert.equal(L.isToggleToolCall({ tool: 'SlashCommand', command: '/ub-modes' }), false)
  assert.equal(L.isToggleToolCall({ tool: 'Bash', command: '/ub-mode disable' }), false)
})

test('a program that hung counts as a time limit, however long its command is', () => {
  const root = `/srv/${'p'.repeat(200)}`
  const ls = `['git', '--git-dir=${root}/.git', '--work-tree=${root}', 'ls-files', '-z', '--cached', '--others', '--exclude-standard']`
  const block = (reason) => {
    const failed = { status: 'INCOMPLETE', reasons: [reason] }
    const lines = L.summarizeReport({ preflight: failed, gates: { g1: failed } })
    return L.blockMessage({ verdict: 'INCOMPLETE', lines, cached: false })
  }
  // The first was seen in a live session on 2026-12-24, the second in a run with a git that hangs: longer than a line may be.
  const ps = "('ps', '-axww', '-o', 'command=')"
  const full = ls.replace("'git'", "'/usr/local/my tools/git-2.50'")
  const hung = [
    [`process snapshot failed: ${ps}: Command '${ps}' timed out after 60 seconds`, 'ps'],
    [`project inventory failed: ${ls}: Command '${ls}' timed out after 60 seconds`, 'git'],
    [`project inventory failed: ${full}: Command '${full}' timed out after 60 seconds`, 'git-2.50'],
  ]
  for (const [reason, name] of hung) {
    assert.match(block(reason), / failed: (\S+) timed out after 60 seconds\nA time limit stopped a gate/, reason)
    assert.equal(block(reason).match(/ failed: (\S+) timed out/)[1], name)
    assert.doesNotMatch(block(reason), /Fix the code/, reason)
  }
  // A test of the project may print such words: its line stays whole and is a fault.
  const own = L.summarizeReport({ preflight: { status: 'PASS' }, gates: { g3: { status: 'FAIL', reasons: ["baseline failed with exit 1: E login failed: x: Command 'y' timed out after 5 seconds"] } } })
  assert.match(own[0], /login failed: x: Command 'y' timed out after 5 seconds$/)
  assert.doesNotMatch(L.blockMessage({ verdict: 'FAIL', lines: own, cached: false }), /time limit/)
  // The same program missing or failing is no time limit.
  for (const reason of [`process snapshot failed: ${ps}: [Errno 2] No such file or directory: 'ps'`, `project inventory failed: ${ls} exited with 128`]) {
    assert.doesNotMatch(block(reason), /time limit/, reason)
  }
})

test('a repository inside the project is not to be deleted, and no code change is asked for', () => {
  const NESTED = /Do not delete it: its work may not be merged\. If it is under \.claude\/worktrees\/, add the line \.claude\/worktrees\/ to \.gitignore; for any other folder ask the owner\./
  const block = (...lines) => L.blockMessage({ verdict: 'INCOMPLETE', lines, cached: false })
  const why = 'changed path is not a regular file: .claude/worktrees/agent-a782b89ad62cba641/'
  // The lines of a live session of 2026-12-24, where a subagent had left its worktree.
  const seen = [
    `preflight INCOMPLETE: adapter evidence unavailable: ${why}`,
    `Gate 1 crapper (CRAP under 10) INCOMPLETE: ${why}`,
    `Gate 2 dryer (similarity under 0.8) INCOMPLETE: ${why}`,
    `Gate 3 mutator (no survivors, no uncovered lines) INCOMPLETE: ${why}`,
  ]
  assert.match(block(...seen), NESTED)
  assert.doesNotMatch(block(...seen), /Fix the code|time limit/)
  // Beside another reason both are said. A path that is no folder, and a test that prints the words, are not this case.
  const fault = 'Gate 1 crapper (CRAP under 10) INCOMPLETE: no data for x.py'
  assert.match(block(...seen, fault), NESTED)
  assert.match(block(...seen, fault), /Fix the code/)
  for (const line of ['preflight INCOMPLETE: adapter evidence unavailable: changed path is not a regular file: sub', `Gate 3 mutator (no survivors, no uncovered lines) FAIL: baseline failed with exit 1: E ${why}`]) {
    assert.doesNotMatch(block(line), NESTED, line)
    assert.match(block(line), /Fix the code/, line)
  }
})

test('a long report never cuts off what to do about it', () => {
  const reasons = Array.from({ length: 6 }, (_, i) => `changed path is not a regular file: ${'x'.repeat(500)}${i}/`)
  const late = 'baseline timed out: ' + 'y'.repeat(500)
  const gate = (...own) => ({ status: 'INCOMPLETE', reasons: own })
  const lines = L.summarizeReport({ preflight: gate(...reasons), gates: { g1: gate(...reasons), g2: gate(...reasons), g3: gate(late, 'changed path is not a regular file: vendor/') } })
  const text = L.blockMessage({ verdict: 'INCOMPLETE', lines, cached: true })
  assert.equal(text.length, L.MAX_MESSAGE_CHARS)
  assert.match(text, /^ub-mode: the UB gates are still INCOMPLETE/)
  assert.match(text, /\.\.\.\nA time limit stopped a gate, .* Do not delete it: .* Fix the code or its tests .* only the owner can\.$/)
})

test('messages stay short, name the verdict and never claim a pass', () => {
  const many = Array.from({ length: 500 }, (_, i) => `reason ${i}`)
  const block = L.blockMessage({ verdict: 'FAIL', lines: many, cached: false })
  assert.ok(block.length <= L.MAX_MESSAGE_CHARS)
  assert.match(block, /verdict FAIL/)
  assert.match(L.blockMessage({ verdict: 'FAIL', lines: [], cached: true }), /nothing was rerun/)
  assert.match(L.unavailableMessage(['x']), /not verified and no receipt was written/)
  assert.match(L.busyMessage(1000, 31000), /started 30 s ago/)
  assert.match(L.noPythonNote(['a.ts']), /a\.ts/)
  assert.match(L.releaseNote(3), /NOT verified/)
  assert.match(L.gitDenyMessage('push', 'no receipt yet'), /git push refused/)
  assert.match(L.refusedText('disable', 'sdk'), /Nothing changed/)
  assert.equal(L.clean('a\u0000b\u202ec\nd'), 'a b c d')
  const st = { root: ROOT, tools: '/t', check: { ok: false, reasons: ['missing'] }, receipt: { label: 'none', reason: 'no receipt yet' }, lastRed: false, running: null, folder: '/d' }
  assert.match(L.statusText({ ...st, state: { status: 'absent' } }), /mode: OFF \(default\)/)
  assert.match(L.statusText({ ...st, state: { status: 'valid', enabled: true } }), /mode: ON\n/)
  assert.match(L.statusText({ ...st, state: { status: 'invalid', reason: 'bad seal' } }), /ON, because the state file cannot be trusted \(bad seal\)/)
  assert.match(L.statusText({ ...st, state: { status: 'absent' } }), /NOT proven: missing/)
})

test('the hooks module imports only its own logic file (a hooks module may not import node: or packages)', () => {
  for (const file of ['ub-mode.mjs', 'ub-mode-logic.mjs']) {
    const source = readFileSync(join(HERE, '..', '..', 'hooks', file), 'utf8')
    const specifiers = [...source.matchAll(/^\s*import\s[^'"]*['"]([^'"]+)['"]/gm)].map((m) => m[1])
    for (const s of specifiers) assert.ok(s.startsWith('./'), `${file} imports ${s}`)
  }
})

test('a red Gate 2 lists its similar pairs, and a failed hook names its error kind or "error"', () => {
  const g2 = { status: 'FAIL', reasons: ['a.py: similar'], details: { files: { 'a.py': { pairs: [{}, {}] }, 'b.py': { pairs: [] } } } }
  const lines = L.interpretAdapter({ exitCode: 1, stdout: report('FAIL', { g2 }), stderr: '' }).lines
  assert.ok(lines.includes('  a.py: 2 similar pair(s)'), lines.join('\n'))
  assert.ok(!lines.some((l) => l.includes('b.py')))
  assert.match(L.failedHookMessage({ kind: 'timeout' }), /failed \(timeout\)/)
  assert.match(L.guardFailedMessage(null), /failed \(error\)/)
  assert.match(L.guardFailedMessage({ kind: 7 }), /failed \(error\)/)
})

test('safeJson and trimSlash at their edges; a quoted escape or a git call with no subcommand', () => {
  const loop = {}
  loop.self = loop
  for (const [value, text] of [[{ a: 1 }, '{"a":1}'], [undefined, ''], [loop, '']]) assert.equal(L.safeJson(value), text)
  for (const [path, trimmed] of [['/', '/'], ['/a//', '/a'], ['', ''], ['a/', 'a']]) assert.equal(L.trimSlash(path), trimmed, path)
  const subs = (cmd) => L.guardedGitCalls(cmd).map((c) => c.sub)
  assert.deepEqual(L.guardedGitCalls('git --no-pager push'), [{ sub: 'push', dir: null }])
  for (const cmd of ['git --no-pager', 'git -C']) assert.deepEqual(subs(cmd), [], cmd)
  assert.deepEqual(subs('git commit -m "say \\"hi; git push\\"" && git push'), ['commit', 'push'])
  assert.deepEqual(subs("echo 'a\\b' && git push"), ['push'])
  assert.deepEqual(subs('git push "a\\'), ['push'])
})

test('utf8 matches TextEncoder at every encoding boundary', () => {
  for (const s of ['\u007f', '\u0080', '\u07ff', '\u0800', '\ud7ff', '\ud800', '\udfff', '\ue000', '\uffff', '\u{10000}', '\u{10ffff}']) {
    assert.deepEqual(L.utf8(s), [...new TextEncoder().encode(s)], s.codePointAt(0).toString(16))
  }
})

test('hexBytes reads each pair once, a 64-byte key is used as it is, and sameText compares the first character', () => {
  assert.deepEqual(L.hexBytes('0aff'), [10, 255])
  assert.equal(L.hexBytes('abc'), null)
  const key64 = 'k'.repeat(64)
  assert.equal(L.hmacHex(key64, 'm'), createHmac('sha256', key64).update('m').digest('hex'))
  assert.equal(L.sameText('xbc', 'abc'), false)
})

test('the state seal covers the tool folder, and every malformed field is a shape problem', () => {
  const on = JSON.parse(L.sealState({ root: ROOT, enabled: true, toolsRoot: '/t', at: AT }, KEY))
  assert.equal(on.mac, L.hmacHex(KEY, ['ub-mode-state', 1, ROOT, 'on', '/t', AT].join('\n')))
  assert.match(L.readState(JSON.stringify({ ...on, toolsRoot: '/u' }), KEY, ROOT).reason, /seal does not match/)
  const shape = { status: 'invalid', enabled: true, toolsRoot: null, reason: 'the state file has an unexpected shape' }
  const bads = [null, 7, { ...on, v: 2 }, { ...on, enabled: 'yes' }, { ...on, root: 5 }, { ...on, at: 5 }, { ...on, mac: 5 }, { ...on, toolsRoot: 5 }]
  for (const bad of bads) assert.deepEqual(L.readState(JSON.stringify(bad), KEY, ROOT), shape, JSON.stringify(bad))
})

test('a receipt keeps its base and report, and a wrong version or a non-record is a shape problem', () => {
  const sealed = JSON.parse(L.sealReceipt({ root: ROOT, base: 'h1', tree: 't1', verdict: 'PASS', report: 'd', at: AT }, KEY))
  assert.deepEqual([sealed.base, sealed.report], ['h1', 'd'])
  const bare = JSON.parse(L.sealReceipt({ root: ROOT, tree: 't1', verdict: 'CLEAN', at: AT }, KEY))
  assert.deepEqual([bare.base, bare.report], ['', ''])
  // Version 2, sealed with the right key: only the version check can refuse it.
  const v2 = { ...sealed, v: 2, mac: L.hmacHex(KEY, ['ub-mode-receipt', 2, ROOT, 'h1', 't1', 'PASS', 'd', AT].join('\n')) }
  const shape = { status: 'invalid', reason: 'the receipt has an unexpected shape' }
  for (const bad of [v2, null]) assert.deepEqual(L.parseReceipt(JSON.stringify(bad), KEY), shape, JSON.stringify(bad))
})

test('errText: the message of an error object, else the value as text', () => {
  assert.equal(L.errText(new Error('boom')), 'boom')
  assert.equal(L.errText('plain'), 'plain')
  assert.equal(L.errText(null), 'null')
  assert.equal(L.errText({ message: 5 }), '[object Object]')
})

test('clean cuts above 400 characters and clip above MAX_MESSAGE_CHARS, keeping the start', () => {
  const at400 = 'b' + 'a'.repeat(399)
  assert.equal(L.clean(at400), at400)
  assert.equal(L.clean(at400 + 'a'), 'b' + 'a'.repeat(396) + '...')
  const atMax = 'b' + 'a'.repeat(L.MAX_MESSAGE_CHARS - 1)
  assert.equal(L.clip(atMax), atMax)
  assert.equal(L.clip(atMax + 'a'), 'b' + 'a'.repeat(L.MAX_MESSAGE_CHARS - 4) + '...')
})

test('summarizeReport lists only what did not pass, with exact counts', () => {
  const functions = [
    { name: 'ok', complexity: 1, covered: 1, total: 1, status: 'PASS' },
    { name: 'nostatus', complexity: 2, covered: 0, total: 1 },
    null,
    { name: 'bad', complexity: 9, covered: 0, total: 4, status: 'FAIL' },
  ]
  const g3files = { 'c.py': { survived: 1 }, 'd.py': { uncovered: 1 }, 'e.py': { survived: 0, uncovered: 0, killed: 5 } }
  const r = {
    preflight: { status: 'PASS', reasons: ['ignored'] },
    gates: {
      g1: { status: 'FAIL', reasons: [], details: { files: { 'a.py': { functions } } } },
      g2: { status: 'FAIL', reasons: ['one pair'], details: { files: { 'b.py': { pairs: [{}] } } } },
      g3: { status: 'FAIL', reasons: ['r'], details: { files: g3files } },
    },
  }
  assert.deepEqual(L.summarizeReport(r), [
    'Gate 1 crapper (CRAP under 10) FAIL',
    '  a.py: bad: complexity 9, covered 0/4',
    'Gate 2 dryer (similarity under 0.8) FAIL: one pair',
    '  b.py: 1 similar pair(s)',
    'Gate 3 mutator (no survivors, no uncovered lines) FAIL: r',
    '  c.py: survived 1, uncovered 0, killed 0',
    '  d.py: survived 0, uncovered 1, killed 0',
  ])
  const quiet = { preflight: { reasons: ['no status'] }, gates: { g1: { status: 'PASS', reasons: [] }, g2: { status: 'NOT_APPLICABLE', reasons: [] } } }
  assert.deepEqual(L.summarizeReport(quiet), [])
  assert.deepEqual(L.summarizeReport({ preflight: null, gates: null }), [])
  assert.deepEqual(L.summarizeReport(null), [])
})

test('an unknown verdict and a tool check with no reasons get their own reason', () => {
  assert.deepEqual(L.interpretAdapter({ exitCode: 0, stdout: '{"verdict":"MAYBE"}', stderr: '' }).lines, ['the gate report names no known verdict'])
  assert.deepEqual(L.interpretToolCheck({ exitCode: 1, stdout: '{"ok": false, "reasons": []}', stderr: '' }), { ok: false, reasons: ['the tool check exited 1'] })
})

test('lockInfo: a lock is live up to its deadline; one with no number deadline has expired', () => {
  assert.equal(L.lockInfo(L.lockText('s1', 1000), 1000 + L.LOCK_TTL_MS).expired, false)
  const expired = { expired: true, owner: '', startedAt: 0 }
  for (const text of ['{', '{"startedAt":1,"owner":"o"}', '{"deadline":"9","startedAt":1}']) assert.deepEqual(L.lockInfo(text, 5), expired, text)
})

test('shellSegments keeps quoted words whole, one word per segment, and a trailing backslash as it is', () => {
  assert.deepEqual(L.shellSegments('ls'), [['ls']])
  assert.deepEqual(L.shellSegments('ls; pwd;'), [['ls'], ['pwd']])
  assert.deepEqual(L.shellSegments(`echo 'a b' "c d" ""`), [['echo', 'a b', 'c d', '']])
  assert.deepEqual(L.shellSegments('echo "a\\'), [['echo', 'a\\']])
  assert.deepEqual(L.shellSegments('ls a\\'), [['ls', 'a\\']])
})

test('gitCalls: a lone wrapper, a leading option word, -C with no folder and git with no subcommand name no call', () => {
  for (const cmd of ['sudo', '-x git push', 'git -C a -C', 'git --no-pager']) assert.deepEqual(L.gitCalls(cmd), [], cmd)
})

test('protectedNeedles adds the home spellings only for a data folder under a real home', () => {
  const home = ['/users/me/data/x/ub-mode', '~/data/x/ub-mode', '$home/data/x/ub-mode', '${home}/data/x/ub-mode', 'x/ub-mode']
  assert.deepEqual(L.protectedNeedles('/Users/me/data/x', '/Users/me'), home)
  for (const h of ['/Users/other', '/', '']) assert.deepEqual(L.protectedNeedles('/srv/data', h), ['/srv/data/ub-mode', 'data/ub-mode'], h)
  assert.equal(L.mentionsProtected('/srv/data/ub-mode', ['/srv/data/ub-mode']), true)
})

test('message numbers: the busy age floors at 0 s, the run time is in seconds, the no-Python note lists at most 5 files', () => {
  assert.match(L.busyMessage(1000, 1000), /\(started 0 s ago\)/)
  const st = { root: ROOT, tools: '/t', check: { ok: true, reasons: [] }, receipt: { label: 'none', reason: '' }, lastRed: false, running: 5000, folder: '/d', state: { status: 'absent' } }
  assert.match(L.statusText(st), /\ngate run: in progress for 5 s\n/)
  const head = 'no Python source changed, so the gates did not run'
  assert.equal(L.noPythonNote([]), `${head}. Receipt written for this tree.`)
  assert.equal(L.noPythonNote(['a', 'b', 'c', 'd', 'e']), `${head}; not gated, no runner for their language: a, b, c, d, e. Receipt written for this tree.`)
  assert.match(L.noPythonNote(['a', 'b', 'c', 'd', 'e', 'f']), /a, b, c, d, e, \.\.\.\. Receipt/)
})
