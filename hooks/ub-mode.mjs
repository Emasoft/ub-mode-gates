// ub-mode.mjs: hooks module of the ub-mode mod (TRDD-HAQ8AU6A; threat scope LAZY, TRDD-UN00T1V6).
// OFF by default in every project. When the owner types /ub-mode enable, every Stop, SubagentStop and
// TaskCompleted runs the UB gate adapter on the work tree unless a sealed receipt already covers that exact
// tree, and a tool.call guard keeps the model off the state folder and refuses git commit and git push with
// no current receipt. This is a hold for an agent that skips the gates, not a tamper-proof boundary: the
// owner, another terminal or a shell form the parser misses are outside it. Every decision lives in
// ub-mode-logic.mjs; this file only makes the calls.
import {
  CHECK_TIMEOUT_MS, GIT_TIMEOUT_MS, KEY_ARGV, KEY_TIMEOUT_MS, MAX_UNCHANGED_BLOCKS, PROTECTED_DENY, RUN_TIMEOUT_MS, TOGGLE_DENY,
  adapterArgv, blockMessage, busyMessage, cachedMessage, canReadStatus, canToggle, changeKind, disableText, enableText, errText,
  failedHookMessage, gitDenyMessage, guardFailedMessage, guardText, guardedGitCalls, interpretAdapter, interpretToolCheck, invalidState,
  isKey, isToggleToolCall, lockInfo, lockText, mentionsProtected, needsAncestorCheck, nextBlockCount, noPythonNote,
  parseArgs, parseNameZ, parsePorcelainZ, parseReceipt, pickToolsRoot, projectPaths, protectedNeedles, readState, receiptCurrent,
  refusedText, releaseNote, resolveDir, sealReceipt, sealState, statusText, toolCheckArgv, toolPython, treeChangedMessage,
  unavailableMessage, usageText,
} from './ub-mode-logic.mjs'

const SESSION_TAG = Math.random().toString(36).slice(2, 10)
let dataDirCache = ''
let homeCache = ''
let tmpReady = false
const rootByCwd = new Map() // cwd -> git root, successes only
const knownOn = new Map() // cwd -> true when the last read there found ub-mode ON; read by the .catch handlers
const lastRed = new Map() // project id -> { tree, verdict, lines }: the last red run of this session
const blocks = new Map() // project id -> { tree, count }: blocks in a row on one tree
const running = new Map() // project id -> { tree, startedAt, cancel }: a run this session is waiting on
const subagentTrees = new Map() // agent_id -> tree id at SubagentStart

// ---------------------------------------------------------------- calls

async function dataDir($) {
  if (dataDirCache) return dataDirCache
  try {
    const env = await $.process.hookEnv()
    dataDirCache = typeof env.CLAUDE_PLUGIN_DATA === 'string' ? env.CLAUDE_PLUGIN_DATA : ''
  } catch {
    dataDirCache = ''
  }
  return dataDirCache
}

async function homeDir($) {
  if (!homeCache) homeCache = (await $.env.get('HOME').catch(() => '')) || ''
  return homeCache
}

async function runGit($, root, args, env) {
  return $.process.run(['git', '-C', root, ...args], env ? { timeoutMs: GIT_TIMEOUT_MS, env } : { timeoutMs: GIT_TIMEOUT_MS })
}

/** True for a git run that returned and exited 0. */
const gitOk = (run) => Boolean(run) && run.exitCode === 0

/** The folder an event names, else the session folder. */
async function eventCwd($, e) {
  return typeof e.cwd === 'string' && e.cwd ? e.cwd : $.session.cwd()
}

async function gitRoot($, cwd) {
  if (!cwd) return ''
  const known = rootByCwd.get(cwd)
  if (known) return known
  const r = await $.process.run(['git', '-C', cwd, 'rev-parse', '--show-toplevel'], { timeoutMs: GIT_TIMEOUT_MS }).catch(() => null)
  const root = r && r.exitCode === 0 ? r.stdout.trim() : ''
  if (root) rootByCwd.set(cwd, root)
  return root
}

/** { text } (null when the file is missing) or { error } when it exists and cannot be read. */
async function readText($, path) {
  try {
    return { text: await $.fs.read(path) }
  } catch (err) {
    const exists = await $.fs.exists(path).catch(() => true)
    return exists ? { error: errText(err) } : { text: null }
  }
}

async function projectContext($, cwd) {
  const data = await dataDir($)
  if (!data) return null
  const root = await gitRoot($, cwd)
  if (!root) return null
  const paths = projectPaths(data, root)
  const keyRead = await readText($, paths.key)
  const key = typeof keyRead.text === 'string' ? keyRead.text.trim() : ''
  const stateRead = await readText($, paths.state)
  const state = stateRead.error ? invalidState(`the state file cannot be read: ${stateRead.error}`) : readState(stateRead.text, key, root)
  return { data, root, paths, key, state }
}

async function ensureKey($, ctx) {
  if (isKey(ctx.key)) return ctx.key
  const made = await $.process.run(KEY_ARGV, { timeoutMs: KEY_TIMEOUT_MS })
  const fresh = made.stdout.trim()
  if (made.exitCode !== 0 || !isKey(fresh)) throw new Error('python3 could not make the seal key')
  const claim = await $.fs.write(ctx.paths.key, fresh + '\n', { ifVersion: 0 })
  const key = claim.isSet ? fresh : String(await $.fs.read(ctx.paths.key)).trim()
  if (!isKey(key)) throw new Error(`the seal key file is not valid: ${ctx.paths.key}`)
  ctx.key = key
  return key
}

/**
 * HEAD and the tree id of the whole work tree (tracked plus untracked, ignored files left out), built in a
 * temporary index seeded from a copy of the real one, so the real index is never touched. null when git
 * cannot say, which every caller treats as "not verified".
 */
async function snapshot($, ctx) {
  const head = await runGit($, ctx.root, ['rev-parse', '--verify', '-q', 'HEAD']).catch(() => null)
  if (!head) return null
  if (!tmpReady) {
    await $.fs.write(`${ctx.paths.tmp}/.keep`, '')
    tmpReady = true
  }
  const index = `${ctx.paths.tmp}/${SESSION_TAG}-${Math.random().toString(36).slice(2, 10)}.index`
  try {
    const where = await runGit($, ctx.root, ['rev-parse', '--path-format=absolute', '--git-path', 'index'])
    if (where.exitCode === 0) await $.fs.copy(where.stdout.trim(), index).catch(() => undefined)
    const add = await runGit($, ctx.root, ['add', '-A'], { GIT_INDEX_FILE: index })
    if (add.exitCode !== 0) return null
    const tree = await runGit($, ctx.root, ['write-tree'], { GIT_INDEX_FILE: index })
    if (tree.exitCode !== 0) return null
    return { head: head.exitCode === 0 ? head.stdout.trim() : '', tree: tree.stdout.trim() }
  } catch {
    return null
  } finally {
    await $.fs.remove(index).catch(() => undefined)
  }
}

async function receiptState($, ctx, snap) {
  const read = await readText($, ctx.paths.receipt)
  if (read.error) return { current: false, label: 'unreadable', reason: read.error }
  const parsed = parseReceipt(read.text, ctx.key)
  if (parsed.status === 'absent') return { current: false, label: 'none', reason: 'no receipt yet' }
  if (parsed.status === 'invalid') return { current: false, label: 'refused', reason: parsed.reason }
  const r = parsed.receipt
  let ancestor = false
  if (needsAncestorCheck(r, snap.head)) {
    const res = await runGit($, ctx.root, ['merge-base', '--is-ancestor', r.base, snap.head]).catch(() => null)
    ancestor = Boolean(res && res.exitCode === 0)
  }
  const cur = receiptCurrent(r, { root: ctx.root, tree: snap.tree, head: snap.head, baseIsAncestor: ancestor })
  return { current: cur.current, label: cur.current ? 'current' : 'stale', reason: cur.reason, receipt: r }
}

async function writeReceipt($, ctx, snap, verdict, report) {
  const key = await ensureKey($, ctx)
  const text = sealReceipt({ root: ctx.root, base: snap.head, tree: snap.tree, verdict, report, at: new Date().toISOString() }, key)
  await $.fs.write(ctx.paths.receipt, text)
}

async function toolsRootOf($, ctx, stateRoot) {
  const envRoot = await $.env.get('UB_GATES_TOOLS').catch(() => undefined)
  return pickToolsRoot(stateRoot, envRoot, ctx.data)
}

async function checkTools($, tools) {
  try {
    const run = await $.process.run(toolCheckArgv(tools), { cwd: $.plugin.root, env: { PYTHONPATH: $.plugin.root }, timeoutMs: CHECK_TIMEOUT_MS })
    return interpretToolCheck(run)
  } catch (err) {
    return { ok: false, reasons: [`the tool check could not run: ${errText(err)}`] }
  }
}

async function runAdapter($, root, tools, extra) {
  return $.process.run(adapterArgv(toolPython(tools), root, tools, extra), { cwd: $.plugin.root, env: { PYTHONPATH: $.plugin.root }, timeoutMs: RUN_TIMEOUT_MS })
}

async function diffNames($, ctx, from, tree) {
  const diff = await runGit($, ctx.root, ['diff', '--name-only', '-z', '--no-renames', '--diff-filter=d', from, tree]).catch(() => null)
  return diff && diff.exitCode === 0 ? parseNameZ(diff.stdout) : null
}

/**
 * Where to diff from when no receipt can say: the pushed commits next to the ones no remote has (the empty
 * tree when none is shared). [] = nothing unpushed, or no remote-tracking branch at all; null = git could not
 * say. Why: commits made while the mode was OFF leave a clean status, so without this the first stop after
 * enable wrote a CLEAN receipt and the push guard let through code that no gate had seen.
 */
async function unpushedBases($, ctx) {
  const git = (args) => runGit($, ctx.root, args).catch(() => null)
  const remotes = await git(['for-each-ref', '--count=1', '--format=%(refname)', 'refs/remotes'])
  if (!gitOk(remotes)) return null
  if (!remotes.stdout.trim()) return []
  const list = await git(['rev-list', '--boundary', 'HEAD', '--not', '--remotes'])
  if (!gitOk(list)) return null
  const lines = list.stdout.split('\n').filter(Boolean)
  if (!lines.length) return []
  const bases = lines.filter((line) => line.startsWith('-')).map((line) => line.slice(1))
  if (bases.length) return bases
  const empty = await git(['hash-object', '-t', 'tree', '/dev/null'])
  return gitOk(empty) ? [empty.stdout.trim()] : null
}

/**
 * Paths changed since a sealed but stale receipt, from its tree (or, when git no longer has that tree, its
 * base commit) to the current tree. Why: an edit and a commit in one Bash call pass the commit check on the
 * green tree, and then git status is clean; without this the next stop would write a CLEAN receipt for code
 * the gates never saw. With no usable receipt the range comes from unpushedBases. null = git could not say.
 */
async function changedSinceReceipt($, ctx, snap, rec) {
  if (rec.receipt && rec.label === 'stale') return changedSinceStale($, ctx, snap, rec.receipt)
  // No usable receipt (none, refused or unreadable): gate what no remote has, see unpushedBases.
  if (!snap.head) return []
  const bases = await unpushedBases($, ctx)
  if (bases === null) return null
  return namesSince($, ctx, bases, snap.tree)
}

async function changedSinceStale($, ctx, snap, receipt) {
  for (const from of [receipt.tree, receipt.base]) {
    if (!from) continue
    const names = await diffNames($, ctx, from, snap.tree)
    if (names) return names
  }
  // Fail closed: an empty list here would let a clean status write a CLEAN receipt for committed code the
  // gates never saw.
  return null
}

/** Paths changed from each base to the tree, joined; null when git cannot say for one of them. */
async function namesSince($, ctx, bases, tree) {
  const all = []
  for (const base of bases) {
    const names = await diffNames($, ctx, base, tree)
    if (names === null) return null
    all.push(...names)
  }
  return all
}

async function claimLock($, ctx) {
  const now = Date.now()
  const text = lockText(SESSION_TAG, now)
  if (await writeLockIfFree($, ctx, text)) return { ok: true, info: null }
  const held = await readText($, ctx.paths.lock)
  const info = lockInfo(typeof held.text === 'string' ? held.text : '', now)
  if (!info.expired) return { ok: false, info }
  if (await takeExpiredLock($, ctx, text)) return { ok: true, info: null }
  return { ok: false, info }
}

async function writeLockIfFree($, ctx, text) {
  const written = await $.fs.write(ctx.paths.lock, text, { ifVersion: 0 }).catch(() => null)
  return Boolean(written && written.isSet)
}

/** Removes an expired lock at the version read and writes ours; false when another run got there first. */
async function takeExpiredLock($, ctx, text) {
  const stat = await $.fs.stat(ctx.paths.lock).catch(() => null)
  if (!stat || typeof stat.version !== 'number') return false
  const gone = await $.fs.remove(ctx.paths.lock, { ifVersion: stat.version }).catch(() => null)
  if (!gone || !gone.isDeleted) return false
  return writeLockIfFree($, ctx, text)
}

async function releaseLock($, ctx) {
  await $.fs.remove(ctx.paths.lock).catch(() => undefined)
}

// ---------------------------------------------------------------- the gate

/** { pass: true, note } or { block }. Never a pass without a receipt for this exact tree. */
async function gate($, ctx, snap) {
  const rec = await receiptState($, ctx, snap)
  if (rec.current) return { pass: true, note: '' }
  const found = await changesToGate($, ctx, snap, rec)
  if (found.block) return { block: found.block }
  const change = found.change
  if (change.kind !== 'gate') {
    await writeReceipt($, ctx, snap, change.kind === 'clean' ? 'CLEAN' : 'NO_PYTHON', '')
    return { pass: true, note: change.kind === 'clean' ? '' : noPythonNote(change.otherSource) }
  }
  return gateRun($, ctx, snap, found.sinceReceipt)
}

/** { change, sinceReceipt }: what the status and the range since the receipt or push name; { block } when git cannot say. */
async function changesToGate($, ctx, snap, rec) {
  const status = await runGit($, ctx.root, ['status', '--porcelain=v1', '-z', '-uall']).catch(() => null)
  if (!gitOk(status)) return { block: unavailableMessage(['git could not list the changed files']) }
  const sinceReceipt = await changedSinceReceipt($, ctx, snap, rec)
  if (sinceReceipt === null) return { block: unavailableMessage(['git could not list what changed since the last receipt or push']) }
  return { sinceReceipt, change: changeKind([...new Set([...parsePorcelainZ(status.stdout), ...sinceReceipt])].sort()) }
}

async function gateRun($, ctx, snap, sinceReceipt) {
  const id = ctx.paths.id
  const red = lastRed.get(id)
  if (red && red.tree === snap.tree) return { block: cachedMessage(red) }
  const tools = await toolsRootOf($, ctx, ctx.state.status === 'valid' ? ctx.state.toolsRoot : null)
  const check = await checkTools($, tools)
  if (!check.ok) return { block: unavailableMessage([`the tool folder ${tools} is not the proven one`, ...check.reasons]) }
  const inFlight = running.get(id)
  if (inFlight) return { block: busyMessage(inFlight.startedAt, Date.now()), busy: true }
  const claim = await claimLock($, ctx)
  if (!claim.ok) return { block: busyMessage(claim.info ? claim.info.startedAt : 0, Date.now()), busy: true }
  return runAndDecide($, ctx, snap, tools, sinceReceipt)
}

async function runAndDecide($, ctx, snap, tools, extra) {
  const outcome = await raceRun($, ctx, snap, tools, extra)
  // The toggle is read again: a disable typed during the run lets the stop go and drops the result.
  const after = await projectContext($, ctx.root)
  if (!after || !after.state.enabled) return { pass: true, note: 'ub-mode was turned off during the gate run; its result was dropped.' }
  if (outcome.kind === 'cancelled') return { block: unavailableMessage(['the gate run was stopped before it finished']) }
  if (outcome.kind === 'error') return runFailed(ctx.paths.id, snap, outcome.err)
  return decideRun($, ctx, snap, outcome.result)
}

/** Runs the adapter until it ends or a disable cancels it: { kind: done, result }, { kind: error, err } or { kind: cancelled }. */
async function raceRun($, ctx, snap, tools, extra) {
  const id = ctx.paths.id
  let cancel = () => undefined
  const cancelled = new Promise((resolve) => {
    cancel = resolve
  })
  running.set(id, { tree: snap.tree, startedAt: Date.now(), cancel })
  $.ui.log(`running the UB gates on ${ctx.root} (at most ${RUN_TIMEOUT_MS / 60000} min)`)
  const run = runAdapter($, ctx.root, tools, extra)
  let outcome
  try {
    outcome = await Promise.race([
      run.then((result) => ({ kind: 'done', result }), (err) => ({ kind: 'error', err })),
      cancelled.then((reason) => ({ kind: 'cancelled', reason })),
    ])
  } finally {
    running.delete(id)
  }
  // A cancelled run is still going: its lock stays until the child ends (or the lock expires), so no second
  // run starts on top of it.
  if (outcome.kind === 'cancelled') run.then(() => releaseLock($, ctx), () => releaseLock($, ctx))
  else await releaseLock($, ctx)
  return outcome
}

function runFailed(id, snap, err) {
  const lines = [`the gate run did not finish: ${errText(err)}`]
  lastRed.set(id, { tree: snap.tree, kind: 'unavailable', verdict: 'UNAVAILABLE', lines })
  return { block: unavailableMessage(lines) }
}

async function decideRun($, ctx, snap, runResult) {
  const id = ctx.paths.id
  await $.fs.write(ctx.paths.report, runResult.stdout || '').catch(() => undefined)
  const result = interpretAdapter(runResult)
  if (result.kind === 'unavailable') {
    lastRed.set(id, { tree: snap.tree, kind: 'unavailable', verdict: result.verdict, lines: result.lines })
    return { block: unavailableMessage(result.lines) }
  }
  const later = await snapshot($, ctx)
  if (!later || later.tree !== snap.tree) return { block: treeChangedMessage() }
  if (result.kind === 'pass') {
    await writeReceipt($, ctx, snap, result.verdict, result.digest)
    lastRed.delete(id)
    return { pass: true, note: `UB gates ${result.verdict}: receipt written for this work tree.` }
  }
  lastRed.set(id, { tree: snap.tree, kind: 'red', verdict: result.verdict, lines: result.lines })
  return { block: blockMessage({ verdict: result.verdict, lines: result.lines, cached: false }) }
}

/** The shared body of the Stop, SubagentStop and TaskCompleted hooks. mode: main, subagent or task. */
async function holdIfRed($, e, next, mode) {
  const cwd = await eventCwd($, e)
  const ctx = await projectContext($, cwd)
  const on = Boolean(ctx && ctx.state.enabled)
  knownOn.set(cwd, on)
  if (!on) return next(e)
  const hold = { id: ctx.paths.id, mode, agentId: String(e.agent_id || '') }
  const snap = await snapshot($, ctx)
  const verdict = await stopVerdict($, ctx, snap, hold)
  if (verdict.pass) return letGo($, e, next, hold, verdict.note)
  // A busy block waits on another run that may still turn this tree green, so it does not count toward the
  // release below.
  if (verdict.busy) return { block: verdict.block }
  const count = countBlock(hold.id, snap)
  // A task completion is never let through red; a stop is, after a few blocks on an unchanged tree, without a
  // receipt, so the host cap is not the only way out of a loop the model cannot fix.
  if (mode !== 'task' && count > MAX_UNCHANGED_BLOCKS) return letGo($, e, next, hold, releaseNote(count - 1))
  return { block: verdict.block }
}

async function stopVerdict($, ctx, snap, hold) {
  if (!snap) return { block: unavailableMessage(['git could not fingerprint the work tree']) }
  if (hold.mode === 'subagent' && subagentTrees.get(hold.agentId) === snap.tree) return { pass: true, note: '' }
  return gate($, ctx, snap)
}

/** Lets a stop through: its block count and subagent start tree are dropped, and the note (if any) logged. */
function letGo($, e, next, hold, note) {
  blocks.delete(hold.id)
  if (hold.mode === 'subagent') subagentTrees.delete(hold.agentId)
  if (note) $.ui.log(note)
  return next(e)
}

function countBlock(id, snap) {
  const tree = snap ? snap.tree : ''
  const count = nextBlockCount(blocks.get(id), tree)
  blocks.set(id, { tree, count })
  return count
}

async function holdCatch($, e, next) {
  if (next.called) return next(e)
  const cwd = e && typeof e.cwd === 'string' ? e.cwd : ''
  if (knownOn.get(cwd) === true) return { block: failedHookMessage(next.error) }
  return next(e)
}

// ---------------------------------------------------------------- the toggle command

async function enable($, ctx, toolsRoot) {
  const key = await ensureKey($, ctx)
  const id = ctx.paths.id
  const wanted = toolsRoot !== null ? toolsRoot : ctx.state.status === 'valid' ? ctx.state.toolsRoot : null
  lastRed.delete(id)
  blocks.delete(id)
  const already = ctx.state.status === 'valid' && ctx.state.enabled && ctx.state.toolsRoot === wanted
  if (!already) {
    await $.fs.write(ctx.paths.state, sealState({ root: ctx.root, enabled: true, toolsRoot: wanted, at: new Date().toISOString() }, key))
  }
  const tools = await toolsRootOf($, ctx, wanted)
  const check = await checkTools($, tools)
  return enableText({ root: ctx.root, already, tools, check })
}

async function disable($, ctx) {
  const id = ctx.paths.id
  const inFlight = running.get(id)
  lastRed.delete(id)
  blocks.delete(id)
  const already = ctx.state.status === 'absent' || (ctx.state.status === 'valid' && !ctx.state.enabled)
  if (!already) {
    const key = await ensureKey($, ctx)
    const keep = ctx.state.status === 'valid' ? ctx.state.toolsRoot : null
    await $.fs.write(ctx.paths.state, sealState({ root: ctx.root, enabled: false, toolsRoot: keep, at: new Date().toISOString() }, key))
  }
  // Written first, released second: the held gate reads the toggle again and finds it OFF.
  if (inFlight) inFlight.cancel('disabled')
  return disableText({ root: ctx.root, already: already && !inFlight, released: Boolean(inFlight) })
}

async function statusReport($, ctx) {
  const tools = await toolsRootOf($, ctx, ctx.state.status === 'valid' ? ctx.state.toolsRoot : null)
  const check = await checkTools($, tools)
  const snap = await snapshot($, ctx)
  const receipt = snap ? await receiptState($, ctx, snap) : { current: false, label: 'unknown', reason: 'git could not fingerprint the work tree' }
  const red = lastRed.get(ctx.paths.id)
  const inFlight = running.get(ctx.paths.id)
  return statusText({
    root: ctx.root,
    state: ctx.state,
    tools,
    check,
    receipt,
    lastRed: Boolean(red && snap && red.tree === snap.tree),
    running: inFlight ? Date.now() - inFlight.startedAt : null,
    folder: ctx.paths.dir,
  })
}

// ---------------------------------------------------------------- the tool.call guard

async function gitGuard($, calls) {
  const base = await $.session.cwd()
  for (const call of calls) {
    const denial = await guardCall($, resolveDir(base, call.dir), call)
    if (denial) return denial
  }
  return ''
}

/** The refusal for one git call, or '' when ub-mode is off there or a current receipt covers it. */
async function guardCall($, cwd, call) {
  const ctx = await projectContext($, cwd)
  if (!ctx || !ctx.state.enabled) return ''
  knownOn.set(cwd, true)
  const snap = await snapshot($, ctx)
  if (!snap) return gitDenyMessage(call.sub, 'the work tree could not be fingerprinted')
  const rec = await receiptState($, ctx, snap)
  if (!rec.current) return gitDenyMessage(call.sub, rec.reason)
  if (call.sub !== 'push') return ''
  return pushDenial($, ctx, snap, call.sub)
}

async function pushDenial($, ctx, snap, sub) {
  // The receipt covers the work tree but a push sends commits: gated files that differ from HEAD mean the
  // commits are not what was gated. Deletions count too, so no --diff-filter here.
  const diff = await runGit($, ctx.root, ['diff', '--name-only', '-z', '--no-renames', snap.head, snap.tree]).catch(() => null)
  if (!gitOk(diff)) return gitDenyMessage(sub, 'git could not compare HEAD with the gated work tree')
  if (changeKind(parseNameZ(diff.stdout)).kind === 'gate') {
    return 'ub-mode: git push refused: Python files differ from HEAD, so the commits to push are not the gated work tree. Commit them, then push.'
  }
  return ''
}

async function toolCatch($, e, next) {
  if (next.called) return next(e)
  if (dataDirCache && mentionsProtected(guardText(e), protectedNeedles(dataDirCache, homeCache))) return { deny: PROTECTED_DENY }
  const command = bashCommand(e)
  if (command && guardedGitCalls(command).length > 0 && [...knownOn.values()].some(Boolean)) return { deny: guardFailedMessage(next.error) }
  return next(e)
}

function bashCommand(e) {
  return e && e.tool === 'Bash' && typeof e.command === 'string' ? e.command : ''
}

// ---------------------------------------------------------------- register

async function onSessionStart($, e, next) {
  try {
    await $.command.register({
      name: 'ub-mode',
      description: 'Owner switch for the automatic UB gates in this project',
      argumentHint: 'enable [tool folder] | disable | status',
      immediate: true,
    })
  } catch (err) {
    $.ui.log(`could not register /ub-mode: ${errText(err)}`)
  }
  return next(e)
}

async function onCommand($, e) {
  const parsed = parseArgs(e.args)
  const kind = e.origin && typeof e.origin.kind === 'string' ? e.origin.kind : 'unknown'
  if (parsed.action === 'usage') return { text: usageText(parsed.error) }
  const allowed = parsed.action === 'status' ? canReadStatus(kind) : canToggle(kind)
  if (!allowed) return { text: refusedText(parsed.action, kind) }
  const ctx = await projectContext($, await $.session.cwd())
  if (!ctx) return { text: 'ub-mode: this session is not inside a git repository, or the plugin data folder is not available. Nothing changed.' }
  return { text: await runCommand($, ctx, parsed) }
}

async function runCommand($, ctx, parsed) {
  if (parsed.action === 'status') return statusReport($, ctx)
  if (parsed.action === 'enable') return enable($, ctx, parsed.toolsRoot)
  return disable($, ctx)
}

async function onCommandCatch($, e, next) {
  if (next.called) return next(e)
  const kind = next.error && typeof next.error.kind === 'string' ? next.error.kind : 'error'
  return { text: `ub-mode: the command failed (${kind}). Type /ub-mode status to see the state.` }
}

async function onSubagentStart($, e, next) {
  const ctx = await projectContext($, await eventCwd($, e))
  if (ctx && ctx.state.enabled) {
    const snap = await snapshot($, ctx)
    if (snap) subagentTrees.set(String(e.agent_id || ''), snap.tree)
  }
  return next(e)
}

async function onToolCall($, e, next) {
  const data = await dataDir($)
  if (data && mentionsProtected(guardText(e), protectedNeedles(data, await homeDir($)))) return { deny: PROTECTED_DENY }
  if (isToggleToolCall(e)) return { deny: TOGGLE_DENY }
  const denial = await bashGitDenial($, e)
  if (denial) return { deny: denial }
  return next(e)
}

async function bashGitDenial($, e) {
  if (e.tool !== 'Bash' || typeof e.command !== 'string') return ''
  const calls = guardedGitCalls(e.command)
  return calls.length > 0 ? gitGuard($, calls) : ''
}

export function register(on) {
  on('session.start', onSessionStart)

  on('command.run', { command: 'ub-mode' }, onCommand).catch(onCommandCatch)

  on('classic.SubagentStart', onSubagentStart).catch(async ($, e, next) => next(e)) // only records the start tree: a failure here means the stop gates as usual

  on('classic.Stop', async ($, e, next) => holdIfRed($, e, next, 'main')).catch(holdCatch)
  on('classic.SubagentStop', async ($, e, next) => holdIfRed($, e, next, 'subagent')).catch(holdCatch)
  on('classic.TaskCompleted', async ($, e, next) => holdIfRed($, e, next, 'task')).catch(holdCatch)

  on('tool.call', onToolCall).catch(toolCatch)
}
