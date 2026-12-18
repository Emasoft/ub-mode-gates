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

test('parseNameZ lists git diff --name-only -z paths once each', () => {
  assert.deepEqual(L.parseNameZ('b.py\0a.py\0b.py\0'), ['a.py', 'b.py'])
  assert.deepEqual(L.parseNameZ(''), [])
})

test('cachedMessage keeps a run that could not finish apart from a red verdict', () => {
  assert.match(L.cachedMessage({ kind: 'unavailable', verdict: 'UNAVAILABLE', lines: ['timed out'] }), /could not run/)
  assert.doesNotMatch(L.cachedMessage({ kind: 'unavailable', verdict: 'UNAVAILABLE', lines: ['timed out'] }), /Fix the code/)
  assert.match(L.cachedMessage({ kind: 'red', verdict: 'FAIL', lines: ['x'] }), /still FAIL/)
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

test('interpretToolCheck: only exit 0 with ok true is the proven folder', () => {
  assert.deepEqual(L.interpretToolCheck({ exitCode: 0, stdout: '{"ok": true, "reasons": []}', stderr: '' }), { ok: true, reasons: [] })
  assert.deepEqual(L.interpretToolCheck({ exitCode: 1, stdout: '{"ok": false, "reasons": ["crapper missing"]}', stderr: '' }), { ok: false, reasons: ['crapper missing'] })
  assert.equal(L.interpretToolCheck({ exitCode: 0, stdout: 'garbage', stderr: '' }).ok, false)
  assert.match(L.interpretToolCheck({ exitCode: 1, stdout: '', stderr: 'No module named scripts' }).reasons[0], /No module named scripts/)
  assert.equal(L.interpretToolCheck(null).ok, false)
})

test('lockInfo: a fresh lock holds, an old or unreadable one has expired', () => {
  const text = L.lockText('s1', 1000)
  assert.deepEqual(L.lockInfo(text, 2000), { expired: false, owner: 's1', startedAt: 1000 })
  assert.equal(L.lockInfo(text, 1000 + L.LOCK_TTL_MS + 1).expired, true)
  assert.equal(L.lockInfo('{', 0).expired, true)
})

test('nextBlockCount counts blocks on one tree and restarts on another', () => {
  assert.equal(L.nextBlockCount(undefined, 't1'), 1)
  assert.equal(L.nextBlockCount({ tree: 't1', count: 2 }, 't1'), 3)
  assert.equal(L.nextBlockCount({ tree: 't1', count: 2 }, 't2'), 1)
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
