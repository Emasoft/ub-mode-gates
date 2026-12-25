// ub-mode.mjs: hooks module of the ub-mode mod (TRDD-HAQ8AU6A; threat scope LAZY, TRDD-UN00T1V6).
// OFF by default in every project. When the owner types /ub-mode enable, every Stop, SubagentStop and
// TaskCompleted runs the UB gate adapter on the work tree unless a sealed receipt already covers that exact
// tree, and a tool.call guard keeps the model off the state folder and refuses git commit and git push with
// no current receipt. The report of a subagent that no passed stop covers gets a line that says so. This is a
// hold for an agent that skips the gates, not a tamper-proof boundary: the owner, another terminal or a shell
// form the parser misses are outside it. Every decision lives in ub-mode-logic.mjs; this file only makes the calls.
import {
  ACCEPT_VERB, CHECK_TIMEOUT_MS, GIT_TIMEOUT_MS, KEY_ARGV, KEY_TIMEOUT_MS, LATE_KEEP_MS, LOCK_TTL_MS, MAX_UNCHANGED_BLOCKS, PROTECTED_DENY, RUN_REMEDY, RUN_TIMEOUT_MS, SUMS_TIMEOUT_MS, TOGGLE_DENY, WARNED_PROMPTS,
  acceptItems, acceptedPaths, acceptedText, adapterArgv, blockMessage, busyMessage, cachedMessage, canReadStatus, canToggle, changeKind,
  disableText, enableText, errText, failedHookMessage, gitDenyMessage, guardFailedMessage, guardText, guardedGitCalls, interpretAdapter,
  interpretSums, interpretToolCheck, invalidState, isKey, isTestPath, isTimeout, isToggleToolCall, lateMessage, lockInfo, lockMessage, lockText, markedReport, mayBeFromPerson, mentionsProtected, needsAncestorCheck, nextBlocks,
  noPythonNote, notATestText, notRemovedText, parseArgs, parseNameZ, parsePorcelainZ, parseReceipt, parseRemovedZ, pickToolsRoot, projectPaths,
  heldWarning, protectedNeedles, readAccepted, readState, receiptCurrent, refusedText, releaseNote, removedMessage, resolveDir, sealAccepted, sealReceipt,
  sealState, statusText, sumsArgv, sumsFailed, toolCheckArgv, toolPython, treeChangedMessage, unavailableMessage, uniquePaths, usageText,
} from './ub-mode-logic.mjs'
import { RUNNER_SUMS } from './runner-sums.mjs'

const SESSION_TAG = Math.random().toString(36).slice(2, 10)
const RELEASE_TRIES = 3
let dataDirCache = ''
let homeCache = ''
let tmpReady = false
const rootByCwd = new Map() // cwd -> git root, successes only
const knownOn = new Map() // git root -> true when the last read or toggle left ub-mode ON there; read by the .catch handlers
const lastRed = new Map() // project id -> { tree, accepted, kind, verdict, lines, late?, at?, remedy? }: the last red run of this session
const blocks = new Map() // project id -> Map(agent id, '' for the main agent -> { tree, counts per kind of block })
const running = new Map() // project id -> { tree, startedAt, cancel }: a run this session is waiting on
// agent id -> { root, tree, passed, refused, warn }: its project and tree at its start (onSubagentStart says which one when it is
// resumed), whether its last stop met the gates, and the texts of its blocked stops
const subagents = new Map()
// warn: how many more prompts carry the warning that its work is not verified
const newSubagent = (root, tree) => ({ root, tree, passed: false, refused: new Set(), warn: 0 })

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

/** The project of a folder with its toggle state, null outside one. What it finds is kept for the .catch handlers, which cannot read it. */
async function projectContext($, cwd) {
  const ctx = await readContext($, cwd)
  if (ctx) knownOn.set(ctx.root, ctx.state.enabled)
  return ctx
}

/** For a .catch handler: what is known of a folder without a call. */
const isKnownOn = (cwd) => knownOn.get(rootByCwd.get(cwd)) === true

async function readContext($, cwd) {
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
  const res = needsAncestorCheck(r, snap.head)
    ? await runGit($, ctx.root, ['merge-base', '--is-ancestor', r.base, snap.head]).catch(() => null)
    : null
  const ancestor = gitOk(res)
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

/** Why before the tool check: that one starts a runner file too, so an edited one would judge itself. */
async function checkRunner($) {
  try {
    return interpretSums(await $.process.run(sumsArgv($.plugin.root, RUNNER_SUMS), { timeoutMs: SUMS_TIMEOUT_MS }), RUNNER_SUMS)
  } catch (err) {
    return sumsFailed(errText(err), isTimeout(err))
  }
}

async function checkTools($, tools) {
  const runner = await checkRunner($)
  if (!runner.ok) return runner
  try {
    const run = await $.process.run(toolCheckArgv(tools), { cwd: $.plugin.root, env: { PYTHONPATH: $.plugin.root }, timeoutMs: CHECK_TIMEOUT_MS })
    return interpretToolCheck(run)
  } catch (err) {
    return { ok: false, reasons: [`the tool check could not run: ${errText(err)}`] }
  }
}

async function runAdapter($, root, tools, found) {
  const argv = adapterArgv(toolPython(tools), root, tools, found.sinceReceipt, found.removals)
  return $.process.run(argv, { cwd: $.plugin.root, env: { PYTHONPATH: $.plugin.root }, timeoutMs: RUN_TIMEOUT_MS })
}

async function diffNames($, ctx, from, tree) {
  const diff = await runGit($, ctx.root, ['diff', '--name-only', '-z', '--no-renames', '--diff-filter=d', from, tree]).catch(() => null)
  return diff && diff.exitCode === 0 ? parseNameZ(diff.stdout) : null
}

/**
 * { path, blob } of every Python file one of the bases has and the tree lacks; null when git cannot say. A
 * rename counts as a removal. Why: the gates judge only files that are there, so without this list a removed
 * failing test, or a change that only takes code away, would earn a receipt with nothing checked.
 */
async function removedSince($, ctx, bases, tree) {
  const all = []
  for (const base of new Set(bases)) {
    const diff = await runGit($, ctx.root, ['diff', '--raw', '-z', '--no-abbrev', '--no-renames', '--diff-filter=D', base, tree]).catch(() => null)
    if (!gitOk(diff)) return null
    all.push(...parseRemovedZ(diff.stdout))
  }
  return all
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
  if (rec.label === 'stale') return changedSinceStale($, ctx, snap, rec.receipt)
  // No usable receipt (none, refused or unreadable): gate what no remote has, see unpushedBases.
  if (!snap.head) return { names: [], bases: [] }
  const bases = await unpushedBases($, ctx)
  if (bases === null) return null
  const names = await namesSince($, ctx, bases, snap.tree)
  return names && { names, bases }
}

async function changedSinceStale($, ctx, snap, receipt) {
  for (const from of [receipt.tree, receipt.base]) {
    if (!from) continue
    const names = await diffNames($, ctx, from, snap.tree)
    if (names) return { names, bases: [from] }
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

/** { text } when the lock is ours, { info } when a live run holds it, { error } when it can be neither read nor taken. */
async function claimLock($, ctx) {
  const now = Date.now()
  const text = lockText(SESSION_TAG, now)
  if (await writeLockIfFree($, ctx, text)) return { text }
  const held = await liveLock($, ctx, now)
  if (held.info || held.error) return held
  const isFree = held.text === null || (await removeLock($, ctx, held.text)) === 'gone'
  if (isFree && (await writeLockIfFree($, ctx, text))) return { text }
  // Another run may have been quicker. If none was, the lock cannot be replaced (no space, no permission).
  const after = await liveLock($, ctx, now)
  return after.info ? { info: after.info } : { error: 'it is not that of a live run, and it could not be replaced' }
}

/**
 * The lock file: { info } of a live run, { error } when it cannot be read, else its { text } (null when there is no
 * file). Why a read error is not an expired lock: it may be that of a live run. Garbage was left by a crash.
 */
async function liveLock($, ctx, now) {
  const held = await readText($, ctx.paths.lock)
  if (held.error) return { error: `it cannot be read: ${held.error}` }
  const info = lockInfo(held.text || '', now)
  return info.expired ? { text: held.text } : { info }
}

async function writeLockIfFree($, ctx, text) {
  const written = await $.fs.write(ctx.paths.lock, text, { ifVersion: 0 }).catch(() => null)
  return Boolean(written && written.isSet)
}

/**
 * Removes the lock while it still holds this text: 'gone', 'other' (it holds another text, or is not there) or
 * 'failed'. Why the version comes first: a session that takes the lock after that makes the removal miss, so its
 * lock is never the one removed.
 */
async function removeLock($, ctx, text) {
  const stat = await $.fs.stat(ctx.paths.lock).catch(() => null)
  const held = await readText($, ctx.paths.lock)
  if (held.error) return 'failed'
  if (held.text !== text) return 'other'
  if (!stat || typeof stat.version !== 'number') return 'failed'
  const gone = await $.fs.remove(ctx.paths.lock, { ifVersion: stat.version }).catch(() => null)
  return gone && gone.isDeleted ? 'gone' : 'failed'
}

/** Gives our lock back. Tried again on a failure, since a lock left behind makes every stop wait until it expires. */
async function releaseLock($, ctx, text) {
  for (let left = RELEASE_TRIES; left > 0; left--) {
    if ((await removeLock($, ctx, text)) !== 'failed') return
  }
  $.ui.log(`could not remove the gate lock ${ctx.paths.lock}: stops that need a gate run wait until it expires (at most ${LOCK_TTL_MS / 60000} min after the run started)`)
}

// ---------------------------------------------------------------- the gate

/** { pass: true, note } or { block }. Never a pass without a receipt for this exact tree. */
async function gate($, ctx, snap) {
  const rec = await receiptState($, ctx, snap)
  if (rec.current) return { pass: true, note: '' }
  const found = await changesToGate($, ctx, snap, rec)
  if (found.block) return { block: found.block }
  const change = found.change
  if (change.kind !== 'gate' && found.removals.paths.length === 0) {
    await writeReceipt($, ctx, snap, change.kind === 'clean' ? 'CLEAN' : 'NO_PYTHON', '')
    return { pass: true, note: change.kind === 'clean' ? '' : noPythonNote(change.otherSource) }
  }
  return gateRun($, ctx, snap, found)
}

/** { change, sinceReceipt, removals }: what the status and the range since the receipt or push name; { block } when git cannot say. */
async function changesToGate($, ctx, snap, rec) {
  const status = await runGit($, ctx.root, ['status', '--porcelain=v1', '-z', '-uall']).catch(() => null)
  if (!gitOk(status)) return { block: unavailableMessage(['git could not list the changed files']) }
  const range = await rangeToGate($, ctx, snap, rec)
  if (range === null) return { block: unavailableMessage(['git could not list what changed since the last receipt or push']) }
  const { names, removed } = range
  const accepted = acceptedPaths(removed, await acceptedItems($, ctx))
  return {
    sinceReceipt: names,
    removals: { paths: uniquePaths(removed), accepted },
    change: changeKind([...new Set([...parsePorcelainZ(status.stdout), ...names])].sort()),
  }
}

/** { names, removed }: the files changed since the receipt or push, and the Python files gone since then or HEAD; null when git cannot say. */
async function rangeToGate($, ctx, snap, rec) {
  const since = await changedSinceReceipt($, ctx, snap, rec)
  if (since === null) return null
  const removed = await removedSince($, ctx, snap.head ? [...since.bases, snap.head] : since.bases, snap.tree)
  return removed && { names: since.names, removed }
}

async function acceptedItems($, ctx) {
  const read = await readText($, ctx.paths.accepted)
  return readAccepted(read.text, ctx.key, ctx.root)
}

async function gateRun($, ctx, snap, found) {
  // An acceptance changes what the gates judge while the tree stays the same, so a red result is reused only
  // for the same tree and the same accepted removals.
  const work = { ...snap, accepted: found.removals.accepted.join('\n') }
  const red = knownRed(ctx, work)
  if (red) return red
  const tools = await toolsRootOf($, ctx, ctx.state.status === 'valid' ? ctx.state.toolsRoot : null)
  const check = await checkTools($, tools)
  if (check.late) return { block: lateMessage(check.reasons) }
  if (check.fix) return { block: unavailableMessage(check.reasons, `they ${check.fix}`) }
  if (!check.ok) return { block: unavailableMessage([`the tool folder ${tools} is not the proven one`, ...check.reasons]) }
  const inFlight = running.get(ctx.paths.id)
  if (inFlight) return { block: busyMessage(inFlight.startedAt, Date.now()), busy: true }
  const claim = await claimLock($, ctx)
  // Not a busy block: those are never counted, so a lock that stays unusable would hold every stop for good.
  if (claim.error) return { block: lockMessage(ctx.paths.lock, claim.error) }
  if (claim.info) return { block: busyMessage(claim.info.startedAt, Date.now()), busy: true }
  return lockedRun($, ctx, work, tools, found, claim)
}

/** The last red result of a project; one that only says a check ran out of time is dropped after LATE_KEEP_MS. */
function keptRed(id) {
  const red = lastRed.get(id)
  return red && !(red.late && Date.now() - red.at >= LATE_KEEP_MS) ? red : undefined
}

/** The block for a red result this session already has for the same work, or null. */
function knownRed(ctx, work) {
  const red = keptRed(ctx.paths.id)
  return red && red.tree === work.tree && red.accepted === work.accepted ? { block: cachedMessage(red), kind: red.kind } : null
}

/**
 * Runs the gates under the lock and gives it back only once the result is stored. Why: a stop that waited here
 * must find that receipt or red result, or it repeats the whole run on the same tree. So both are read again first.
 */
async function lockedRun($, ctx, work, tools, found, claim) {
  const free = () => releaseLock($, ctx, claim.text)
  try {
    if ((await receiptState($, ctx, work)).current) return { pass: true, note: '' }
    const red = knownRed(ctx, work)
    if (red) return red
    // The tool check and the lock took time. A tree that changed meanwhile makes a run of minutes worthless before it starts.
    const moved = await movedText($, ctx, work)
    if (moved) return { block: moved }
    return await runAndDecide($, ctx, work, tools, found, claim)
  } finally {
    // A cancelled run is still going: its lock stays until the child ends (or the lock expires), so no second
    // run starts on top of it.
    if (claim.child) claim.child.then(free, free)
    else await free()
  }
}

/** Why the snapshot is no longer the work tree, as a block text; '' when it still is. */
async function movedText($, ctx, snap) {
  const now = await snapshot($, ctx)
  if (!now) return unavailableMessage(['git could not fingerprint the work tree'])
  return now.tree === snap.tree ? '' : treeChangedMessage()
}

async function runAndDecide($, ctx, snap, tools, found, claim) {
  const outcome = await raceRun($, ctx, snap, tools, found)
  if (outcome.kind === 'cancelled') claim.child = outcome.run
  // The toggle is read again: a disable typed during the run lets the stop go and drops the result.
  const after = await projectContext($, ctx.root)
  if (!after || !after.state.enabled) return { pass: true, note: 'ub-mode was turned off during the gate run; its result was dropped.' }
  if (outcome.kind === 'cancelled') return { block: unavailableMessage(['the gate run was stopped before it finished']) }
  if (outcome.kind === 'error') return runFailed(ctx.paths.id, snap, outcome.err)
  return decideRun($, ctx, snap, outcome.result)
}

/**
 * Runs the adapter until it ends or a disable cancels it: { kind: done, result }, { kind: error, err } or { kind: cancelled, run }.
 * @returns {Promise<{ kind: string, result?: any, err?: any, run?: Promise<any> }>}
 */
async function raceRun($, ctx, snap, tools, found) {
  const id = ctx.paths.id
  /** @type {(reason?: unknown) => void} */
  let cancel = () => undefined
  const cancelled = new Promise((resolve) => {
    cancel = resolve
  })
  running.set(id, { tree: snap.tree, startedAt: Date.now(), cancel })
  $.ui.log(`running the UB gates on ${ctx.root} (at most ${RUN_TIMEOUT_MS / 60000} min)`)
  const run = runAdapter($, ctx.root, tools, found)
  try {
    return await Promise.race([
      run.then((result) => ({ kind: 'done', result }), (err) => ({ kind: 'error', err })),
      cancelled.then(() => ({ kind: 'cancelled', run })),
    ])
  } finally {
    running.delete(id)
  }
}

function runFailed(id, snap, err) {
  const lines = [`the gate run did not finish: ${errText(err)}`]
  lastRed.set(id, { tree: snap.tree, accepted: snap.accepted, kind: 'unavailable', verdict: 'UNAVAILABLE', lines, remedy: RUN_REMEDY })
  return { block: unavailableMessage(lines, RUN_REMEDY) }
}

async function decideRun($, ctx, snap, runResult) {
  const id = ctx.paths.id
  await $.fs.write(ctx.paths.report, runResult.stdout || '').catch(() => undefined)
  const { kind, verdict, lines, digest, late } = interpretAdapter(runResult)
  const red = { tree: snap.tree, accepted: snap.accepted, verdict, lines }
  if (kind === 'unavailable') {
    lastRed.set(id, { ...red, kind, late, at: Date.now() })
    return { block: late ? lateMessage(lines) : unavailableMessage(lines) }
  }
  const moved = await movedText($, ctx, snap)
  if (moved) return { block: moved }
  if (kind === 'pass') {
    await writeReceipt($, ctx, snap, verdict, digest)
    lastRed.delete(id)
    return { pass: true, note: `UB gates ${verdict}: receipt written for this work tree.` }
  }
  const held = kind === 'removed' ? kind : 'red'
  lastRed.set(id, { ...red, kind: held })
  return { block: held === 'removed' ? removedMessage(lines) : blockMessage({ verdict, lines, cached: false }), kind: held }
}

/** The shared body of the Stop, SubagentStop and TaskCompleted hooks. mode: main, subagent or task. */
async function holdIfRed($, e, next, mode) {
  const cwd = await eventCwd($, e)
  const ctx = await projectContext($, cwd)
  const agentId = String(e.agent_id || '')
  if (!ctx || !ctx.state.enabled) {
    forgetSubagent(agentId, ctx)
    return next(e)
  }
  const hold = { id: ctx.paths.id, mode, agentId }
  const snap = await snapshot($, ctx)
  const verdict = await stopVerdict($, ctx, snap, hold)
  if (verdict.pass) return letGo($, e, next, hold, verdict.note)
  // A busy block waits on another run that may still turn this tree green, so it does not count toward the
  // release below; a task completion is never let through red, so it does not either.
  if (verdict.busy || mode === 'task') return { block: verdict.block }
  // A block with no kind is a run that could not give a result. A red stop is let go after a few blocks on an
  // unchanged tree, without a receipt, so the host cap is not the only way out of a loop the model cannot fix.
  const count = countBlock(hold, snap, verdict.kind || 'unavailable')
  return count > MAX_UNCHANGED_BLOCKS ? release($, e, next) : { block: verdict.block }
}

/**
 * A helper loop of the host or of another plugin (a $.model.fork, a prompt suggestion) fires this too, with an empty type.
 * A hold only makes it answer again, and it hands no work to anyone. Were one to change a file, the next stop of the
 * main agent gates that change.
 */
async function onSubagentStop($, e, next) {
  return e.agent_type === '' ? next(e) : noteText(e, await holdIfRed($, e, next, 'subagent'))
}

/** A new record with no start tree, for a hook that broke: where the mode is known ON a report would go unmarked without one. */
function recordBroken(e) {
  if (isKnownOn(e.cwd)) subagents.set(String(e.agent_id || ''), newSubagent(rootByCwd.get(e.cwd), ''))
}

/** A stop hook that broke may block too, so its text counts as refused like any other. */
async function subagentStopCatch($, e, next) {
  if (!subagents.has(String(e.agent_id || ''))) recordBroken(e)
  return noteText(e, await holdCatch($, e, next))
}

/**
 * Keeps which texts of a subagent were refused, by this mod or by a hook further down the chain. The host delivers such a
 * text when the subagent never hands in again (seen live on 2.1.354). A text that goes through later is current again.
 */
function noteText(e, result) {
  const agent = subagents.get(String(e.agent_id || ''))
  const text = String(e.last_assistant_message || '').trim()
  if (agent && text) {
    if (result.block) agent.refused.add(text)
    else agent.refused.delete(text)
  }
  return result
}

/** The answer for a stop or a task. For a subagent it is also kept, because its report is marked by it later. */
async function stopVerdict($, ctx, snap, hold) {
  if (hold.mode !== 'subagent') return treeVerdict($, ctx, snap)
  const agent = subagents.get(hold.agentId) || newSubagent(ctx.root, '')
  agent.passed = false // stands when the gate below throws
  subagents.set(hold.agentId, agent)
  const verdict = snap && snap.tree === agent.tree ? { pass: true, note: '' } : await treeVerdict($, ctx, snap)
  agent.passed = Boolean(verdict.pass) && agent.root === ctx.root // a pass in another project says nothing about its own
  agent.warn = agent.passed ? 0 : WARNED_PROMPTS
  return verdict
}

/** Turned off in its own project since it started: its report gets no mark. A stop in another folder that is OFF changes nothing. */
function forgetSubagent(agentId, ctx) {
  const agent = subagents.get(agentId)
  if (agent && ctx && agent.root === ctx.root) subagents.delete(agentId)
}

async function treeVerdict($, ctx, snap) {
  return snap ? gate($, ctx, snap) : { block: unavailableMessage(['git could not fingerprint the work tree']) }
}

/** Lets a stop through that met the gates: its block count is dropped, and the note (if any) logged. */
function letGo($, e, next, hold, note) {
  const agents = blocks.get(hold.id)
  if (agents) agents.delete(hold.agentId)
  if (note) $.ui.log(note)
  return next(e)
}

/**
 * Lets a stop through that is still red. Its count stays until the tree changes, because the same agent can stop again
 * with nothing new to tell it: the host asks a subagent for its hand-in, or a background task wakes the main agent (both
 * seen live on 2.1.354). For the main agent a prompt of a person starts the count again (onPrompt).
 */
function release($, e, next) {
  $.ui.log(releaseNote(MAX_UNCHANGED_BLOCKS))
  return next(e)
}

/** Counts a block for the agent it holds. Why not per project: other agents' blocks would let this one go unread. */
function countBlock(hold, snap, kind) {
  const agents = blocks.get(hold.id) || new Map()
  const entry = nextBlocks(agents.get(hold.agentId), snap ? snap.tree : '', kind)
  blocks.set(hold.id, agents.set(hold.agentId, entry))
  return entry.counts[kind]
}

async function holdCatch($, e, next) {
  if (next.called) return next(e)
  const cwd = e && typeof e.cwd === 'string' ? e.cwd : ''
  if (isKnownOn(cwd)) return { block: failedHookMessage(next.error) }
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
  knownOn.set(ctx.root, true)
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
  knownOn.set(ctx.root, false)
  // Written first, released second: the held gate reads the toggle again and finds it OFF.
  if (inFlight) inFlight.cancel('disabled')
  return disableText({ root: ctx.root, already: already && !inFlight, released: Boolean(inFlight) })
}

/** The owner's word that one removed test file may go. It clears the cached red result, which is why the tree can stay as it is. */
async function acceptRemoved($, ctx, path) {
  const snap = await snapshot($, ctx)
  const range = snap ? await rangeToGate($, ctx, snap, await receiptState($, ctx, snap)) : null
  if (!range) return 'ub-mode: git could not list the removed files. Nothing changed.'
  const paths = uniquePaths(range.removed)
  if (!paths.includes(path)) return notRemovedText(path, paths)
  if (!isTestPath(path)) return notATestText(path)
  const key = await ensureKey($, ctx)
  const items = acceptItems(range.removed, await acceptedItems($, ctx), path)
  await $.fs.write(ctx.paths.accepted, sealAccepted({ root: ctx.root, items, at: new Date().toISOString() }, key))
  lastRed.delete(ctx.paths.id)
  blocks.delete(ctx.paths.id)
  const done = acceptedPaths(range.removed, items)
  return acceptedText(path, paths.filter((p) => isTestPath(p) && !done.includes(p)), ctx.state.enabled)
}

async function statusReport($, ctx) {
  const tools = await toolsRootOf($, ctx, ctx.state.status === 'valid' ? ctx.state.toolsRoot : null)
  const check = await checkTools($, tools)
  const snap = await snapshot($, ctx)
  const receipt = snap ? await receiptState($, ctx, snap) : { label: 'unknown', reason: 'git could not fingerprint the work tree' }
  const red = keptRed(ctx.paths.id)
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
      argumentHint: 'enable [tool folder] | disable | status | accept-removed <test file>',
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
  if (parsed.action === ACCEPT_VERB) return acceptRemoved($, ctx, parsed.path)
  return disable($, ctx)
}

async function onCommandCatch($, e, next) {
  if (next.called) return next(e)
  const kind = next.error && typeof next.error.kind === 'string' ? next.error.kind : 'error'
  return { text: `ub-mode: the command failed (${kind}). Type /ub-mode status to see the state.` }
}

/**
 * A prompt of a person: the main agent is told again why its tree is red. A task, a schedule or another session is no person.
 * Every prompt: a line beside it that names the subagents whose work no passed stop covers.
 */
async function onPrompt($, e, next) {
  if (mayBeFromPerson(e)) for (const agents of blocks.values()) agents.delete('')
  const held = [...subagents].filter(([, agent]) => agent.warn > 0 && knownOn.get(agent.root))
  if (held.length === 0) return next(e)
  for (const [, agent] of held) agent.warn -= 1
  return next({ ...e, context: [...(e.context || []), heldWarning(held.map(([id]) => id))] })
}

/**
 * Claude Code raises this again when it resumes a subagent (seen live on 2.1.354). With work that no passed stop covers it
 * keeps its first start, or that work would count as unchanged and its next report would come without a mark.
 */
async function onSubagentStart($, e, next) {
  const ctx = await projectContext($, await eventCwd($, e))
  const id = String(e.agent_id || '')
  const before = subagents.get(id)
  if (ctx && ctx.state.enabled && (!before || before.passed)) {
    const snap = await snapshot($, ctx)
    subagents.set(id, newSubagent(ctx.root, snap ? snap.tree : ''))
  }
  return next(e)
}

/** The start tree is unknown, so the stop gates as usual. A record of an earlier run of the same subagent is replaced: its pass is not this run's. */
async function onSubagentStartCatch($, e, next) {
  if (!next.called) recordBroken(e)
  return next(e)
}

async function onToolCall($, e, next) {
  const agent = subagents.get(e.agentId)
  if (agent) agent.passed = false // work after a passed stop: only its next stop can clear it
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

/**
 * Tells the parent when no passed stop covers the work of a subagent (it was let through red, failed or was stopped), and
 * when the report is a text that was refused and never replaced.
 * The line is added after next(), so a hook further down the chain cannot drop it. No .catch: next() gives a result or
 * fails, and then there is none to mark; nothing after it makes a call.
 */
async function onAgentReport($, e, next) {
  const result = await next(e)
  const agent = subagents.get(e.agentId)
  if (!agent) return result
  if (!agent.passed) agent.warn = WARNED_PROMPTS // before the text is looked at: a report without one is no better known
  if (typeof result.text !== 'string') return result
  return { ...result, text: markedReport(result.text, { passed: agent.passed, refused: agent.refused.has(String(e.text).trim()) }) }
}

export function register(on) {
  on('session.start', onSessionStart)

  on('command.run', { command: 'ub-mode' }, onCommand).catch(onCommandCatch)

  on('prompt.submit', onPrompt)

  on('classic.SubagentStart', onSubagentStart).catch(onSubagentStartCatch)

  on('classic.Stop', async ($, e, next) => holdIfRed($, e, next, 'main')).catch(holdCatch)
  on('classic.SubagentStop', onSubagentStop).catch(subagentStopCatch)
  on('classic.TaskCompleted', async ($, e, next) => holdIfRed($, e, next, 'task')).catch(holdCatch)

  on('tool.call', onToolCall).catch(toolCatch)

  // A Claude Code build that does not know this event refuses the whole module, so plugin.json asks for the version it was tried on.
  on('agent.report', onAgentReport)
}
