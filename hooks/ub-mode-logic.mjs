// ub-mode-logic.mjs: every decision of the ub-mode mod as plain functions (TRDD-HAQ8AU6A; threat scope
// LAZY, TRDD-UN00T1V6). No imports and no I/O: the hooks module (ub-mode.mjs) makes the calls and hands
// the results in, so each rule here runs under `node --test` without Claude Code.
// Why SHA-256 and HMAC are written out here: a hooks module may import only its own files and
// `claude-code`, so node:crypto is out of reach; tests/mod/logic.test.mjs checks both against node:crypto.

export const DIR_NAME = 'ub-mode'
export const STATE_VERSION = 1
export const RECEIPT_VERSION = 1
export const ACCEPTED_VERSION = 1
// $.process.run stops a child after 10 minutes at most, and that is the bound on one whole gate run: a
// longer run ends as "did not finish", never as a pass. --seconds bounds each adapter launch on its own;
// the mutation sweep is a single launch and usually the longest, so it gets most of the budget (a value
// of 90 s, tried first, would have left any real sweep INCOMPLETE).
export const RUN_TIMEOUT_MS = 600000
export const LAUNCH_SECONDS = 540
// The pinned interpreter inside the tool folder (scripts/ub_gates/preflight.py TOOL_PYTHON). The adapter
// runs under it, not under whatever python3 the session PATH finds first (the adapter needs 3.11 or later).
export const TOOL_PYTHON = 'envs/ub/bin/python'
export const LOCK_TTL_MS = RUN_TIMEOUT_MS + 60000
export const GIT_TIMEOUT_MS = 60000
export const CHECK_TIMEOUT_MS = 120000
export const KEY_TIMEOUT_MS = 20000
export const MAX_MESSAGE_CHARS = 3500
// Blocks on one unchanged tree before a Stop is let through unverified (no receipt, so commit and push
// stay refused). Without it a red tree the model cannot change would burn turns up to the host cap.
export const MAX_UNCHANGED_BLOCKS = 3
// A preflight check that ran out of time (TimeLimit in scripts/ub_gates/preflight.py) judged nothing, so the gates are tried
// again. This is the pause before that: a stop within it gets the kept result, because a try at once would meet the same
// busy machine; a later stop runs them again, whichever agent got that result. The block asks for a sleep of this
// length, and the Bash tool ends a command after 120 s by default.
export const LATE_KEEP_MS = 100000
const TIME_LIMIT = 'time limit: '
export const GUARDED_GIT = ['commit', 'push']
export const ACCEPT_VERB = 'accept-removed'
export const GRANT_FLAGS = [
  '--allow-project-python',
  '--allow-collection',
  '--allow-baseline',
  '--allow-crapper-coverage',
  '--allow-mutation-sweep',
]
export const KEY_ARGV = ['python3', '-I', '-c', 'import secrets; print(secrets.token_hex(32))']
export const USAGE = 'usage: /ub-mode enable [<absolute tool folder>] | /ub-mode disable | /ub-mode status | /ub-mode accept-removed <test file>'

const STATUSES = ['PASS', 'FAIL', 'INCOMPLETE', 'NOT_APPLICABLE']
// The adapter's own map (verdict.exit_code): a report whose exit code disagrees is not trusted.
const EXIT_OF = { PASS: 0, NOT_APPLICABLE: 0, FAIL: 1, INCOMPLETE: 2 }
const RECEIPT_VERDICTS = ['PASS', 'NOT_APPLICABLE', 'NO_PYTHON', 'CLEAN']
// Same list as scripts/ub_gates/classify.py OTHER_SUFFIXES: source the adapter has no runner for.
const OTHER_SUFFIXES = ['.clj', '.cljc', '.cljs', '.bb', '.java', '.go', '.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs', '.rs', '.swift']
const GATE_NAMES = {
  g1: 'Gate 1 crapper (CRAP under 10)',
  g2: 'Gate 2 dryer (similarity under 0.8)',
  g3: 'Gate 3 mutator (no survivors, no uncovered lines)',
}

// ---------------------------------------------------------------- SHA-256 (FIPS 180-4) and HMAC (RFC 2104)

const K256 = [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]

const rotr = (x, n) => (x >>> n) | (x << (32 - n))

const blockWord = (bytes, j) => ((bytes[j] << 24) | (bytes[j + 1] << 16) | (bytes[j + 2] << 8) | bytes[j + 3]) >>> 0

/** The message schedule word t (16 to 63) of SHA-256, from the words before it. */
function scheduleWord(w, t) {
  const s0 = rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ (w[t - 15] >>> 3)
  const s1 = rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ (w[t - 2] >>> 10)
  return (w[t - 16] + s0 + w[t - 7] + s1) >>> 0
}

/** UTF-8 bytes of a string; a lone surrogate becomes U+FFFD, as TextEncoder writes it. */
export function utf8(text) {
  const out = []
  for (const ch of String(text)) {
    let c = ch.codePointAt(0)
    if (c >= 0xd800 && c <= 0xdfff) c = 0xfffd
    if (c < 0x80) out.push(c)
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63))
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63))
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63))
  }
  return out
}

/** SHA-256 of a byte array, as an array of 32 bytes. */
export function sha256Bytes(input) {
  const bytes = Array.from(input)
  const bitLength = bytes.length * 8
  bytes.push(0x80)
  while (bytes.length % 64 !== 56) bytes.push(0)
  const low = bitLength >>> 0
  // The high word of the 64-bit length stays zero: nothing hashed here comes near 512 MiB.
  bytes.push(0, 0, 0, 0)
  bytes.push((low >>> 24) & 255, (low >>> 16) & 255, (low >>> 8) & 255, low & 255)
  const h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]
  const w = new Array(64)
  for (let i = 0; i < bytes.length; i += 64) {
    let [a, b, c, d, e, f, g, hh] = h
    for (let t = 0; t < 64; t++) {
      w[t] = t < 16 ? blockWord(bytes, i + t * 4) : scheduleWord(w, t)
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)
      const ch = (e & f) ^ (~e & g)
      const t1 = (hh + S1 + ch + K256[t] + w[t]) >>> 0
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)
      const maj = (a & b) ^ (a & c) ^ (b & c)
      const t2 = (S0 + maj) >>> 0
      hh = g
      g = f
      f = e
      e = (d + t1) >>> 0
      d = c
      c = b
      b = a
      a = (t1 + t2) >>> 0
    }
    h[0] = (h[0] + a) >>> 0
    h[1] = (h[1] + b) >>> 0
    h[2] = (h[2] + c) >>> 0
    h[3] = (h[3] + d) >>> 0
    h[4] = (h[4] + e) >>> 0
    h[5] = (h[5] + f) >>> 0
    h[6] = (h[6] + g) >>> 0
    h[7] = (h[7] + hh) >>> 0
  }
  const out = []
  for (const word of h) out.push((word >>> 24) & 255, (word >>> 16) & 255, (word >>> 8) & 255, word & 255)
  return out
}

export function toHex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

export function sha256Hex(text) {
  return toHex(sha256Bytes(utf8(text)))
}

/** Bytes of an even-length hex string, or null when it is not one. */
export function hexBytes(text) {
  const s = String(text)
  if (!/^(?:[0-9a-fA-F]{2})+$/.test(s)) return null
  const out = []
  for (let i = 0; i < s.length; i += 2) out.push(parseInt(s.slice(i, i + 2), 16))
  return out
}

/** HMAC-SHA256 hex of a message; a hex key is used as its bytes, any other key as its UTF-8. */
export function hmacHex(key, message) {
  let k = hexBytes(key) || utf8(key)
  if (k.length > 64) k = sha256Bytes(k)
  const block = k.concat(new Array(64 - k.length).fill(0))
  const inner = sha256Bytes(block.map((x) => x ^ 0x36).concat(utf8(message)))
  return toHex(sha256Bytes(block.map((x) => x ^ 0x5c).concat(inner)))
}

/** Equality that reads every character of equal-length strings. */
export function sameText(a, b) {
  const x = String(a)
  const y = String(b)
  if (x.length !== y.length) return false
  return x.split('').reduce((diff, ch, i) => diff | (ch.charCodeAt(0) ^ y.charCodeAt(i)), 0) === 0
}

export function isKey(text) {
  return typeof text === 'string' && /^[0-9a-f]{64}$/.test(text)
}

// ---------------------------------------------------------------- paths

export function trimSlash(path) {
  const s = String(path).replace(/\/+$/, '')
  return s === '' && String(path).startsWith('/') ? '/' : s
}

/** A short stable id for a project, from the absolute path of its git root. */
export function projectId(root) {
  return sha256Hex(String(root)).slice(0, 16)
}

/** Where the mod keeps its files for one project, under the plugin data folder. */
export function projectPaths(dataDir, root) {
  const base = `${trimSlash(dataDir)}/${DIR_NAME}`
  const id = projectId(root)
  const dir = `${base}/projects/${id}`
  return {
    base,
    id,
    dir,
    key: `${base}/key`,
    tmp: `${base}/tmp`,
    state: `${dir}/state.json`,
    receipt: `${dir}/receipt.json`,
    accepted: `${dir}/accepted.json`,
    lock: `${dir}/run.lock`,
    report: `${dir}/last-report.json`,
  }
}

/** The tool folder: the one the owner gave to enable, else UB_GATES_TOOLS (as the adapter reads it), else <data>/tools. */
export function pickToolsRoot(stateRoot, envRoot, dataDir) {
  if (typeof stateRoot === 'string' && stateRoot.startsWith('/')) return stateRoot
  if (typeof envRoot === 'string' && envRoot.trim() !== '') return envRoot.trim()
  return `${trimSlash(dataDir)}/tools`
}

/** An absolute directory for a `git -C <dir>` value, read against the session directory. */
export function resolveDir(base, dir) {
  if (!dir) return base
  if (dir.startsWith('/')) return dir
  return `${trimSlash(base)}/${dir}`
}

/** { value } of a JSON text, or null when it does not parse. */
function parseJson(text) {
  try {
    return { value: JSON.parse(text) }
  } catch {
    return null
  }
}

const isRecord = (value) => Boolean(value) && typeof value === 'object'

// ---------------------------------------------------------------- toggle state (sealed)

function stateMessage(s) {
  return ['ub-mode-state', s.v, s.root, s.enabled ? 'on' : 'off', s.toolsRoot || '', s.at].join('\n')
}

export function sealState({ root, enabled, toolsRoot, at }, key) {
  const s = { v: STATE_VERSION, root, enabled: Boolean(enabled), toolsRoot: toolsRoot || null, at }
  return JSON.stringify({ ...s, mac: hmacHex(key, stateMessage(s)) }, null, 2) + '\n'
}

/** A state that cannot be trusted counts as ON (fail closed); the owner rewrites it with /ub-mode. */
export function invalidState(reason) {
  return { status: 'invalid', enabled: true, toolsRoot: null, reason }
}

/** Reads the toggle. No file means OFF (the default); a file that is not ours means ON with a reason. */
export function readState(text, key, root) {
  if (text === null || text === undefined) return { status: 'absent', enabled: false, toolsRoot: null }
  const parsed = parseJson(text)
  if (!parsed) return invalidState('the state file is not JSON')
  const s = parsed.value
  const reason = stateProblem(s, key, root)
  if (reason) return invalidState(reason)
  return { status: 'valid', enabled: s.enabled, toolsRoot: s.toolsRoot, at: s.at }
}

/** Why a parsed state file cannot be trusted, or '' when its shape, folder and seal are good. */
function stateProblem(s, key, root) {
  if (!stateShapeOk(s)) return 'the state file has an unexpected shape'
  if (s.root !== root) return 'the state file was written for another folder' // ubs:ignore[javascript.ctcompare.unsafe_secret_compare] folder path, not a secret
  if (!isKey(key)) return 'the seal key is missing'
  if (!sameText(s.mac, hmacHex(key, stateMessage(s)))) return 'the state seal does not match (not written by ub-mode)'
  return ''
}

function stateShapeOk(s) {
  return isRecord(s) && s.v === STATE_VERSION && typeof s.enabled === 'boolean' && // ubs:ignore[javascript.ctcompare.unsafe_secret_compare] format version, not a secret
    typeof s.root === 'string' && typeof s.at === 'string' && typeof s.mac === 'string' &&
    (s.toolsRoot === null || typeof s.toolsRoot === 'string')
}

// ---------------------------------------------------------------- receipts (sealed, bound to the tree)

function receiptMessage(r) {
  return ['ub-mode-receipt', r.v, r.root, r.base, r.tree, r.verdict, r.report, r.at].join('\n')
}

export function sealReceipt({ root, base, tree, verdict, report, at }, key) {
  const r = { v: RECEIPT_VERSION, root, base: base || '', tree, verdict, report: report || '', at }
  return JSON.stringify({ ...r, mac: hmacHex(key, receiptMessage(r)) }, null, 2) + '\n'
}

/** absent, invalid (with a reason; a forged or damaged file), or sealed (with the receipt). */
export function parseReceipt(text, key) {
  if (text === null || text === undefined) return { status: 'absent' }
  const parsed = parseJson(text)
  if (!parsed) return { status: 'invalid', reason: 'the receipt is not JSON' }
  const reason = receiptProblem(parsed.value, key)
  if (reason) return { status: 'invalid', reason }
  return { status: 'sealed', receipt: parsed.value }
}

/** Why a parsed receipt cannot be trusted, or '' when its shape and seal are good. */
function receiptProblem(r, key) {
  const fields = ['root', 'base', 'tree', 'verdict', 'report', 'at', 'mac']
  const shapeOk = isRecord(r) && r.v === RECEIPT_VERSION && fields.every((f) => typeof r[f] === 'string') // ubs:ignore[javascript.ctcompare.unsafe_secret_compare] format version, not a secret
  if (!shapeOk || !RECEIPT_VERDICTS.includes(r.verdict)) return 'the receipt has an unexpected shape'
  if (!isKey(key)) return 'the seal key is missing'
  if (!sameText(r.mac, hmacHex(key, receiptMessage(r)))) return 'the receipt seal does not match (not written by ub-mode)'
  return ''
}

/** True when the receipt base must be checked with git merge-base --is-ancestor. */
export function needsAncestorCheck(receipt, head) {
  return receipt.base !== '' && receipt.base !== head && head !== ''
}

/**
 * A sealed receipt covers the work tree when it names the same root and tree id, and its base is HEAD or an
 * ancestor of HEAD. Why the tree id and not HEAD plus diff: a commit of the gated tree moves HEAD but keeps
 * the tree, so the push after a green commit is still covered.
 */
export function receiptCurrent(receipt, { root, tree, head, baseIsAncestor }) {
  if (receipt.root !== root) return { current: false, reason: 'the receipt was written for another folder' }
  if (receipt.tree !== tree) return { current: false, reason: 'the work tree changed since the receipt' }
  const baseOk = receipt.base === '' || receipt.base === head || (head !== '' && baseIsAncestor === true)
  if (!baseOk) return { current: false, reason: 'HEAD is no longer a descendant of the receipt base' }
  return { current: true, reason: '' }
}

// ---------------------------------------------------------------- test removals the owner accepted (sealed)

function acceptedMessage(a) {
  return ['ub-mode-accepted', a.v, a.root, JSON.stringify(a.items), a.at].join('\n')
}

export function sealAccepted({ root, items, at }, key) {
  const a = { v: ACCEPTED_VERSION, root, items: items.map(({ path, blob }) => ({ path, blob })), at }
  return JSON.stringify({ ...a, mac: hmacHex(key, acceptedMessage(a)) }, null, 2) + '\n'
}

/** The accepted removals, [] for a file that is missing or not ours: a doubt means the owner is asked again. */
export function readAccepted(text, key, root) {
  const parsed = parseJson(text)
  const a = parsed ? parsed.value : null
  if (!isRecord(a) || !Array.isArray(a.items) || a.root !== root || !isKey(key)) return [] // ubs:ignore[javascript.ctcompare.unsafe_secret_compare] folder path; the seal goes through sameText
  return sameText(a.mac, hmacHex(key, acceptedMessage(a))) ? a.items : []
}

const sameRemoval = (a, b) => a.path === b.path && a.blob === b.blob // ubs:ignore[javascript.ctcompare.unsafe_secret_compare] path and git content id, not secrets

/**
 * The removed paths whose every removed content the owner accepted. Why the content id and not the path alone:
 * a test that came back with other content and is removed again is a new removal.
 */
export function acceptedPaths(removed, items) {
  const open = removed.filter((r) => !items.some((i) => sameRemoval(i, r))).map((r) => r.path)
  return uniquePaths(removed).filter((path) => !open.includes(path))
}

/** The items to keep after accepting one path: that path's removals plus the earlier ones still removed. */
export function acceptItems(removed, items, path) {
  return removed.filter((r) => r.path === path || items.some((i) => sameRemoval(i, r))) // ubs:ignore[javascript.ctcompare.unsafe_secret_compare] file path, not a secret
}

export function uniquePaths(removed) {
  return [...new Set(removed.map((r) => r.path))].sort()
}

/** True for a removed path that waits for the owner. The same rule as scripts/ub_gates/classify.py refused(). */
export function isTestPath(path) {
  const parts = path.split('/')
  const name = parts[parts.length - 1]
  if (name === 'conftest.py' || name.endsWith('_test.py') || (name.startsWith('test_') && name.endsWith('.py'))) return true
  return ['test', 'tests', 'spec', 'specs', '__tests__'].includes(parts[0]) || (parts[0] === 'src' && ['test', 'tests'].includes(parts[1]))
}

// ---------------------------------------------------------------- git output

/** Paths `git status --porcelain=v1 -z -uall` reports as added, modified, renamed or untracked (as preflight.git_changes). */
export function parsePorcelainZ(stdout) {
  const entries = String(stdout).split('\0')
  const paths = new Set()
  let i = 0
  while (entries[i]) {
    const status = entries[i].slice(0, 2)
    const path = entries[i].slice(3)
    i += status.includes('R') || status.includes('C') ? 2 : 1
    if (!status.includes('D')) paths.add(path)
  }
  return [...paths].sort()
}

/** clean (nothing changed), no-python (nothing for the gates), or gate (at least one .py file). */
export function changeKind(paths) {
  const python = paths.filter((p) => p.endsWith('.py'))
  const otherSource = paths.filter((p) => !p.endsWith('.d.ts') && OTHER_SUFFIXES.some((s) => p.endsWith(s)))
  const kind = paths.length === 0 ? 'clean' : python.length === 0 ? 'no-python' : 'gate'
  return { kind, python, otherSource }
}

// ---------------------------------------------------------------- adapter and tool check

export function adapterArgv(python, root, toolsRoot, extraChanged = [], removals = { paths: [], accepted: [] }) {
  const extra = []
  for (const path of extraChanged) extra.push('--changed', path)
  for (const path of removals.paths) extra.push('--removed', path)
  for (const path of removals.accepted) extra.push('--accept-removed', path)
  return [
    python, '-B', '-m', 'scripts.ub_gates.adapter',
    '--root', root, '--tools-root', toolsRoot, '--changed-from-git', ...extra,
    '--seconds', String(LAUNCH_SECONDS), ...GRANT_FLAGS,
  ]
}

export function toolPython(toolsRoot) {
  return `${trimSlash(toolsRoot)}/${TOOL_PYTHON}`
}

/** Paths of `git diff --name-only -z` output. */
export function parseNameZ(stdout) {
  return [...new Set(String(stdout).split('\0').filter(Boolean))].sort()
}

/** { path, blob } of each Python file `git diff --raw -z --no-abbrev --diff-filter=D` names; blob is the removed content. */
export function parseRemovedZ(stdout) {
  const fields = String(stdout).split('\0')
  const out = []
  for (let i = 0; i + 1 < fields.length; i += 2) {
    if (fields[i + 1].endsWith('.py')) out.push({ path: fields[i + 1], blob: fields[i].split(' ')[2] })
  }
  return out
}

export const SUMS_TIMEOUT_MS = 20000
// Why python3 and not $.fs.read: that gives text, and the sums are of the bytes. -I keeps it off the files it judges.
const SUMS_SCRIPT = `import hashlib, json, sys
def one(name):
    try:
        with open(sys.argv[1] + "/" + name, "rb") as file:
            return hashlib.sha256(file.read()).hexdigest()
    except OSError as err:
        return type(err).__name__
print(json.dumps({name: one(name) for name in sys.argv[2:]}))`

export function sumsArgv(pluginRoot, sums) {
  return ['python3', '-I', '-c', SUMS_SCRIPT, pluginRoot, ...Object.keys(sums)]
}

/** The answer of the hash call, or null when it is not a list with an answer for every name. */
function readSums(run, names) {
  if (!run || run.exitCode !== 0) return null
  try {
    const found = Object(JSON.parse(run.stdout))
    return names.every((name) => typeof found[name] === 'string') ? found : null
  } catch {
    return null
  }
}

/** The check of the runner files that could not run at all. fix: what the owner does about it, after "they" or at the start. */
export function sumsFailed(reason, late = false) {
  return { ok: false, late, reasons: [`the runner files could not be compared with the release: ${reason}`], fix: 'check that python3 runs in a terminal' }
}

/** { ok: true }, or why a runner file is not the released one: it differs, or it could not be read. */
export function interpretSums(run, sums) {
  const names = Object.keys(sums)
  const found = readSums(run, names)
  if (!found) return sumsFailed(`python3 gave no full list${lastLine(run && run.stderr)}`)
  const reasons = names
    .filter((name) => found[name] !== sums[name])
    .map((name) => `${name} ${isKey(found[name]) ? 'is not the released file' : `could not be read (${clean(found[name])})`}`)
  return reasons.length === 0 ? { ok: true, reasons } : { ok: false, reasons, fix: 'update or reinstall the plugin' }
}
export function toolCheckArgv(toolsRoot) {
  return ['python3', '-B', '-m', 'scripts.ub_gates.setup_tools', '--root', toolsRoot, '--check']
}

export function errText(err) {
  return err && typeof err === 'object' && typeof err.message === 'string' ? err.message : String(err)
}

/** A call of the host that ran out of time: it says so by its kind or in its message. */
export function isTimeout(err) {
  return Boolean(err) && (err.kind === 'timeout' || /timed out/.test(errText(err)))
}
/** One line, control characters out, at most 400 characters. */
export function clean(text) {
  // eslint-disable-next-line no-control-regex
  const s = String(text).replace(/[\u0000-\u001f\u007f​-‏‪-‮⁦-⁩]+/g, ' ').trim()
  return s.length > 400 ? s.slice(0, 397) + '...' : s
}

function lastLine(text) {
  const lines = String(text || '').split('\n').map((l) => l.trim()).filter(Boolean)
  return lines.length ? `: ${clean(lines[lines.length - 1])}` : ''
}

const list = (value) => (Array.isArray(value) ? value.map(String) : [])
const num = (value) => (typeof value === 'number' ? value : 0)

function g1Lines(file, info) {
  if (!Array.isArray(info.functions)) return []
  return info.functions
    .filter((f) => f && f.status && f.status !== 'PASS')
    .map((f) => `${file}: ${f.name}: complexity ${f.complexity}, covered ${f.covered}/${f.total}`)
}

function g2Lines(file, info) {
  return Array.isArray(info.pairs) && info.pairs.length > 0 ? [`${file}: ${info.pairs.length} similar pair(s)`] : []
}

function g3Lines(file, info) {
  return num(info.survived) > 0 || num(info.uncovered) > 0
    ? [`${file}: survived ${num(info.survived)}, uncovered ${num(info.uncovered)}, killed ${num(info.killed)}`]
    : []
}

const DETAIL_LINES = { g1: g1Lines, g2: g2Lines, g3: g3Lines }

function detailLines(name, details) {
  const files = isRecord(details) && isRecord(details.files) ? details.files : {}
  let out = []
  for (const [file, info] of Object.entries(files)) {
    if (isRecord(info)) out = out.concat(DETAIL_LINES[name](file, info))
  }
  return out.slice(0, 8)
}

/** The lines a model needs to fix a red report: failing preflight reasons, then each gate that did not pass. */
export function summarizeReport(report) {
  let lines = preflightLines(report)
  const gates = report && typeof report.gates === 'object' && report.gates ? report.gates : {}
  for (const name of ['g1', 'g2', 'g3']) lines = lines.concat(gateLines(name, gates[name]))
  return lines.map((l) => (l.startsWith('  ') ? '  ' + clean(l) : clean(l)))
}

/** A ps or git that hung: Python names the whole command twice before it says so, and a line is cut at 400 characters. Its name stays. */
function shortHang(reason) {
  return reason.replace(/((?:process snapshot|project inventory) failed: )[([]'(?:[^']*\/)?([\w.-]+)'.*: Command '.*' (timed out after \d+ seconds)$/, '$1$2 $3')
}

function preflightLines(report) {
  const pre = report && typeof report.preflight === 'object' && report.preflight ? report.preflight : {}
  if (!pre.status || pre.status === 'PASS') return []
  return list(pre.reasons).slice(0, 5).map((r) => `preflight ${pre.status}: ${shortHang(r)}`)
}

function gateLines(name, g) {
  if (!isRecord(g) || g.status === 'PASS' || g.status === 'NOT_APPLICABLE') return []
  const reasons = list(g.reasons).map(shortHang)
  const head = reasons.length === 0 ? [`${GATE_NAMES[name]} ${g.status}`] : []
  const why = reasons.slice(0, 6).map((r) => `${GATE_NAMES[name]} ${g.status}: ${r}`)
  return head.concat(why, detailLines(name, g.details).map((d) => `  ${d}`))
}

/**
 * The verdict of one adapter run: pass, fail, incomplete, or unavailable. Only a parsed JSON report whose
 * verdict matches the exit code counts; a crash (for example a python3 older than 3.11, which cannot import
 * datetime.UTC), a cut report or a mismatch is unavailable and never a pass.
 */
export function interpretAdapter(run) {
  const got = adapterReport(run)
  if (got.error !== undefined) return { kind: 'unavailable', verdict: 'UNAVAILABLE', lines: [got.error], digest: '' }
  const report = got.report
  const digest = sha256Hex(run.stdout)
  const unaccepted = list(report.removed_unaccepted)
  if (unaccepted.length > 0) return { kind: 'removed', verdict: report.verdict, lines: unaccepted, digest }
  const late = lateReason(report)
  if (late) return { kind: 'unavailable', verdict: report.verdict, lines: [late], digest, late: true }
  const kind = run.exitCode === 0 ? 'pass' : report.verdict === 'FAIL' ? 'fail' : 'incomplete'
  return { kind, verdict: report.verdict, lines: summarizeReport(report), digest }
}

/** The time limit that ended the preflight, or ''. The adapter puts its own words in front of an error of the preflight. */
function lateReason(report) {
  const reasons = isRecord(report.preflight) && report.verdict === 'INCOMPLETE' ? list(report.preflight.reasons) : []
  const reason = reasons.length === 1 ? reasons[0].replace(/^preflight evidence failed: /, '') : ''
  return reason.startsWith(TIME_LIMIT) ? clean(reason) : ''
}

/** { report } when the run left a parsed report whose verdict matches its exit code, else { error } with the reason. */
function adapterReport(run) {
  if (!run || typeof run.exitCode !== 'number') return { error: 'the gate runner returned no result' }
  if (run.isStdoutTruncated) return { error: 'the gate report was cut at 4 MiB' }
  const parsed = parseJson(run.stdout)
  if (!parsed) return { error: `the gate runner exited ${run.exitCode} without a JSON report${lastLine(run.stderr)}` }
  const report = parsed.value
  if (!isRecord(report) || !STATUSES.includes(report.verdict)) return { error: 'the gate report names no known verdict' }
  if (EXIT_OF[report.verdict] !== run.exitCode) return { error: `the gate runner exit code ${run.exitCode} does not match its verdict ${report.verdict}` }
  return { report }
}

/** setup_tools --check: exit 0 with "ok": true is the proven tool folder; anything else is not. */
export function interpretToolCheck(run) {
  if (!run || typeof run.exitCode !== 'number') return { ok: false, reasons: ['the tool check returned no result'] }
  const parsed = parseJson(run.stdout)
  const data = parsed ? parsed.value : null
  if (run.exitCode === 0 && data && data.ok === true) return { ok: true, reasons: [] }
  const reasons = toolCheckReasons(run, data).slice(0, 5).map(clean)
  const late = reasons.length === 1 && reasons[0].startsWith(TIME_LIMIT)
  return late ? { ok: false, reasons, late } : { ok: false, reasons }
}

function toolCheckReasons(run, data) {
  return data && Array.isArray(data.reasons) && data.reasons.length > 0
    ? data.reasons.map(String)
    : [`the tool check exited ${run.exitCode}${lastLine(run.stderr)}`]
}

// ---------------------------------------------------------------- run lock

export function lockText(owner, now) {
  return JSON.stringify({ owner, startedAt: now, deadline: now + LOCK_TTL_MS })
}

/** An unreadable lock counts as expired, so a crash never leaves a project locked for good. */
export function lockInfo(text, now) {
  try {
    const l = JSON.parse(text)
    if (l && typeof l.deadline === 'number' && typeof l.startedAt === 'number') {
      return { expired: now > l.deadline, owner: String(l.owner), startedAt: l.startedAt }
    }
  } catch {
    // fall through
  }
  return { expired: true, owner: '', startedAt: 0 }
}

/**
 * The blocks of one agent on one tree, counted per kind and started again when the tree changes. Why per kind: a run
 * that could not start, three times, must not let the stop go before the agent has read a red result.
 */
export function nextBlocks(entry, tree, kind) {
  const counts = entry && entry.tree === tree ? entry.counts : {}
  return { tree, counts: { ...counts, [kind]: (counts[kind] || 0) + 1 } }
}

// ---------------------------------------------------------------- the /ub-mode command

export function parseArgs(args) {
  const text = String(args || '').trim()
  const words = text.split(/\s+/).filter(Boolean)
  const [verb, ...rest] = words
  if (!verb) return { action: 'status' }
  const bare = rest.length === 0 ? bareAction(verb) : null
  if (bare) return bare
  if (verb === 'enable') return enableWithFolder(rest)
  // The rest of the line is one path, spaces included.
  if (verb === ACCEPT_VERB && rest.length > 0) return { action: ACCEPT_VERB, path: text.slice(verb.length).trim().replace(/^(?:\.\/)+/, '') }
  return { action: 'usage', error: `unknown argument: ${clean(words.join(' '))}` }
}

/** The action of a verb typed with no argument, or null when the verb takes none that way. */
function bareAction(verb) {
  if (verb === 'status') return { action: 'status' }
  if (verb === 'disable') return { action: 'disable' }
  if (verb === 'enable') return { action: 'enable', toolsRoot: null }
  return null
}

function enableWithFolder(rest) {
  if (rest.length === 1 && rest[0].startsWith('/')) return { action: 'enable', toolsRoot: trimSlash(rest[0]) }
  return { action: 'usage', error: 'the tool folder must be one absolute path with no spaces' }
}

/** Only the person's own Enter at the terminal turns the mode on or off; a -p host, another plugin or a relay cannot. */
export function canToggle(originKind) {
  return originKind === 'composer'
}

export function canReadStatus(originKind) {
  return originKind === 'composer' || originKind === 'bridge' || originKind === 'sdk'
}

const PERSON_KINDS = ['composer', 'bridge', 'sdk', 'channel', 'slack-ping', 'auto-continuation', 'unclassified']

/**
 * True for a prompt that a person may have started. A prompt with no origin the host can name counts, unless the host marks
 * it as its own notice (isMeta): to tell an agent once too often is the safer mistake.
 */
export function mayBeFromPerson(e) {
  return !e.isMeta && PERSON_KINDS.includes(e.origin?.kind || 'unclassified')
}

// ---------------------------------------------------------------- Bash commands that commit or push

const SEPARATORS = new Set([';', '&', '|', '(', ')', '\n', '`'])
const WRAPPERS = new Set(['sudo', 'command', 'exec', 'nohup', 'time', 'env', 'xargs', 'nice', 'builtin', 'then', 'do', 'else', '!', '{'])
const GIT_ARG_OPTIONS = new Set(['-C', '-c', '--git-dir', '--work-tree', '--namespace', '--config-env', '--super-prefix'])

/** Words of each simple command, quotes honoured. Best effort: shell parsing is not a security boundary. */
export function shellSegments(command) {
  const st = { text: String(command), i: 0, segments: [[]], token: null, quote: null }
  for (; st.i < st.text.length; st.i++) {
    if (st.quote) quotedChar(st, st.text[st.i])
    else plainChar(st, st.text[st.i])
  }
  pushWord(st)
  return st.segments.filter((s) => s.length > 0)
}

function pushWord(st) {
  if (st.token !== null) st.segments[st.segments.length - 1].push(st.token)
  st.token = null
}

function appendChar(st, ch) {
  st.token = (st.token === null ? '' : st.token) + ch
}

function quotedChar(st, ch) {
  if (ch === st.quote) st.quote = null
  else if (ch === '\\' && st.quote === '"' && st.i + 1 < st.text.length) st.token += st.text[++st.i]
  else st.token += ch
}

function plainChar(st, ch) {
  if (ch === "'" || ch === '"') openQuote(st, ch)
  else if (ch === '\\' && st.i + 1 < st.text.length) escapedChar(st)
  else if (SEPARATORS.has(ch)) endSegment(st)
  else if (/\s/.test(ch)) pushWord(st)
  else appendChar(st, ch)
}

function openQuote(st, ch) {
  st.quote = ch
  if (st.token === null) st.token = ''
}

/** A backslash outside quotes: a backslash-newline is dropped, any other character is taken as it is. */
function escapedChar(st) {
  st.i++
  if (st.text[st.i] !== '\n') appendChar(st, st.text[st.i])
}

function endSegment(st) {
  pushWord(st)
  st.segments.push([]) // shellSegments drops the empty ones
}

const isGitName = (word) => word === 'git' || word.endsWith('/git')

function joinDir(prev, next) {
  if (!prev || next.startsWith('/')) return next
  return `${trimSlash(prev)}/${next}`
}

/** Each git invocation in a command: its subcommand and the -C folder it names, if any. */
export function gitCalls(command) {
  const calls = []
  for (const seg of shellSegments(command)) {
    const i = commandStart(seg)
    if (i >= seg.length || !isGitName(seg[i])) continue
    const call = gitCallOf(seg, i)
    if (call) calls.push(call)
  }
  return calls
}

/** Index of the command word of a simple command: assignments, wrappers and wrapper options are skipped. */
function commandStart(seg) {
  let i = 0
  let wrapped = false
  while (i < seg.length) {
    const word = seg[i]
    if (/^[A-Za-z_][A-Za-z0-9_]*=/.test(word)) i++
    else if (WRAPPERS.has(word)) {
      wrapped = true
      i++
    } else if (wrapped && word.startsWith('-')) i++
    else break
  }
  return i
}

/** The subcommand and -C folder of the git call named at seg[i], or null when no subcommand follows. */
function gitCallOf(seg, i) {
  let dir = null
  let j = i + 1
  while (j < seg.length && seg[j].startsWith('-')) {
    if (GIT_ARG_OPTIONS.has(seg[j])) {
      if (seg[j] === '-C') dir = joinDir(dir, seg[j + 1] === undefined ? '' : seg[j + 1])
      j += 2
    } else j++
  }
  return j < seg.length ? { sub: seg[j], dir } : null
}

export function guardedGitCalls(command) {
  return gitCalls(command).filter((c) => GUARDED_GIT.includes(c.sub))
}

// ---------------------------------------------------------------- tool calls that touch the state folder

/** Spellings of the state folder a tool call could use, lower-cased. */
export function protectedNeedles(dataDir, home) {
  const dir = `${trimSlash(dataDir)}/${DIR_NAME}`
  const needles = [dir]
  const h = home ? trimSlash(home) : ''
  if (h && h !== '/' && dir.startsWith(h + '/')) {
    const rest = dir.slice(h.length)
    needles.push('~' + rest, '$HOME' + rest, '${HOME}' + rest)
  }
  const parts = trimSlash(dataDir).split('/')
  const leaf = parts[parts.length - 1]
  if (leaf) needles.push(`${leaf}/${DIR_NAME}`)
  return needles.map((n) => n.toLowerCase())
}

const NAME_CHAR = /[a-z0-9._-]/

/** True when the text names the state folder (the folder name must end there: ub-mode.mjs or ub-mode-gates do not count). */
export function mentionsProtected(text, needles) {
  const hay = String(text).toLowerCase().replace(/\\\\/g, '/').replace(/\/(?:\.\/)+/g, '/').replace(/\/{2,}/g, '/')
  for (const needle of needles) {
    let from = 0
    for (;;) {
      const at = hay.indexOf(needle, from)
      if (at < 0) break
      const next = hay[at + needle.length]
      if (next === undefined || !NAME_CHAR.test(next)) return true
      from = at + 1
    }
  }
  if (/\$\{?claude_plugin_data\}?\/ub-mode(?![a-z0-9._-])/.test(hay)) return true
  return /plugins\/data\/[^"'\s]*\/ub-mode(?![a-z0-9._-])/.test(hay)
}

/** A Skill or SlashCommand tool call that names ub-mode: the model must not toggle. */
export function isToggleToolCall(e) {
  if (!e || (e.tool !== 'Skill' && e.tool !== 'SlashCommand')) return false
  return Object.values(e).some((v) => typeof v === 'string' && /^\/?(?:[\w.-]+:)?ub-mode(?:\s|$)/i.test(v.trim()))
}

export function safeJson(value) {
  try {
    return JSON.stringify(value) || ''
  } catch {
    return ''
  }
}

// The input fields that name a file, a folder or a shell command. The guard reads these and nothing else:
// text a model writes (a Write's content, an Edit's strings) may quote the state folder path, as this
// plugin's own docs do, without touching it.
const PATH_FIELDS = ['file_path', 'path', 'notebook_path', 'pattern', 'glob', 'command', 'cwd', 'directory', 'dir', 'paths']

/** The path-like and command fields of a tool call, joined, for mentionsProtected. */
export function guardText(e) {
  if (!e || typeof e !== 'object') return ''
  const parts = []
  for (const key of PATH_FIELDS) {
    const value = e[key]
    if (typeof value === 'string') parts.push(value)
    else if (Array.isArray(value)) for (const item of value) if (typeof item === 'string') parts.push(item)
  }
  return parts.join('\n')
}

// ---------------------------------------------------------------- texts

export function clip(text, max = MAX_MESSAGE_CHARS) {
  const s = String(text)
  return s.length > max ? s.slice(0, max - 3) + '...' : s
}

const FIX_HINT = 'Fix the code or its tests so that all three gates pass, then end your turn again: the gates rerun by themselves. '
/** For a gate that was stopped at its limit: it found no fault, and 'fix the tests' would invite an agent to weaken them. */
const TIME_HINT =
  'A time limit stopped a gate, so that gate gave no verdict on the code: the machine may be too busy or the tests too slow. ' +
  'Do not shorten, skip or remove a test to get through. Tell the owner, who can type /ub-mode enable to have this work tree tried again, then end your turn. '
/** For a repository inside the project: 'fix the code' would invite an agent to delete a subagent's work. */
const NESTED_HINT =
  'A folder with its own git repository lies in the project, for example the worktree of a subagent, and the gates cannot check it. ' +
  'Do not delete it: its work may not be merged. If it is under .claude/worktrees/, add the line .claude/worktrees/ to .gitignore; for any other folder ask the owner. Then end your turn again. '
const KEEP_HINT = 'Do not edit the ub-mode state or receipt files and do not try to turn ub-mode off; only the owner can.'
// The runner's own words for such a stop (adapter.py, gate3.py, and those of shortHang) right behind the status. What a
// test of the project printed stands further back in a line, so 'timed out' there does not count.
const STOPPED = / INCOMPLETE: (?:[\w ]+: )?(?:timed out after \d+ s;|baseline timed out:|(?:scan|sweep): timed out$|[\w ]+ failed \(exit -?\d+, timeout=True\)|(?:process snapshot|project inventory) failed: [\w.-]+ timed out after \d+ seconds$)/
// git lists a repository inside the project as one path with a slash at its end, and the runner takes files only.
const NESTED = / INCOMPLETE: (?:[\w ]+: )?changed path is not a regular file: .*\/$/

// Gate 3 says this whenever gate 1 left no coverage, so it adds nothing to the reason of gate 1.
const NO_COVERAGE = 'verified fresh coverage is required for --use-existing-coverage'

/** What to do about a red report: a time limit and a repository inside the project have a hint of their own, every other reason is a fault to fix. */
function advice(lines) {
  const reasons = lines.filter((l) => !l.startsWith('  ') && !l.endsWith(NO_COVERAGE))
  const stopped = reasons.filter((l) => STOPPED.test(l)).length
  const nested = reasons.filter((l) => NESTED.test(l)).length
  const faults = reasons.length - stopped - nested
  return (stopped > 0 ? TIME_HINT : '') + (nested > 0 ? NESTED_HINT : '') + (faults > 0 || reasons.length === 0 ? FIX_HINT : '') + KEEP_HINT
}

export function blockMessage({ verdict, lines, cached }) {
  const head = cached
    ? `ub-mode: the UB gates are still ${verdict} for this unchanged work tree (result of the last run; nothing was rerun).`
    : `ub-mode: the UB gates did not pass for the current work tree (verdict ${verdict}).`
  const what = [head, ...lines.map((l) => (l.startsWith('  ') ? `  ${l.trim()}` : `- ${l}`))].join('\n')
  const todo = advice(lines)
  // Only the reasons are cut: a block that does not say what clears it leaves the agent guessing.
  return `${clip(what, MAX_MESSAGE_CHARS - todo.length - 1)}\n${todo}`
}

/** The message for a red result kept from the last run on this tree: a gate verdict, or a run that could not finish. */
export function cachedMessage(red) {
  if (red.kind === 'removed') return removedMessage(red.lines)
  if (red.late) return lateMessage([...red.lines, `result of the last run, less than ${LATE_KEEP_MS / 1000} s ago; nothing was rerun`])
  return red.kind === 'unavailable'
    ? unavailableMessage([...red.lines, 'result of the last run on this unchanged work tree; nothing was rerun'], red.remedy)
    : blockMessage({ verdict: red.verdict, lines: red.lines, cached: true })
}

/** Why its own text: no code change clears this block, only the file coming back or the owner's word. */
export function removedMessage(paths) {
  return clip([
    'ub-mode: test files were removed and the owner has not accepted that, so the gates did not run and no receipt was written.',
    ...paths.map((p) => `- ${clean(p)}`),
    'Put each file back, or tell the owner why it had to go: only they can accept a removal, by typing one line per file:',
    ...paths.map((p) => `  /ub-mode ${ACCEPT_VERB} ${clean(p)}`),
    'Then end your turn again. A renamed test file counts as removed under its old name.',
  ].join('\n'))
}

/** left: the removed test files that still wait for the owner. */
export function acceptedText(path, left, enabled) {
  const more = left.length > 0 ? ` Still waiting for you: ${left.map(clean).join(', ')}.` : ''
  const next = enabled ? 'Every other change is still gated; the next stop reruns the gates.' : 'ub-mode is OFF here, so nothing is gated until you type /ub-mode enable.'
  return `ub-mode: removal of ${clean(path)} accepted. ${next}${more}`
}

export function notATestText(path) {
  return `ub-mode: ${clean(path)} is not a test file, so its removal needs no acceptance: the tests that are left check it. Nothing changed.`
}

export function notRemovedText(path, paths) {
  return [
    `ub-mode: ${clean(path)} is not a removed Python file of this project (give the path from the project root). Nothing changed.`,
    paths.length > 0 ? `Removed Python files: ${paths.map(clean).join(', ')}.` : 'No Python file is removed.',
  ].join(' ')
}

const TOOLS_REMEDY = 'they build and check the tool folder with /ub-setup'
/** For a run that did not finish: the tool folder was proven right before it, so building it again is not the first thing to try. */
export const RUN_REMEDY = `after a time limit the machine was too busy or the project tests are too slow for ${RUN_TIMEOUT_MS / 60000} minutes, and typing /ub-mode enable lets the next stop try this work tree again; otherwise they check the tool folder with /ub-setup`

/** A block for a tree nothing could judge: what happened, the reasons, what to do. */
function unjudgedText(head, lines, advice) {
  return clip([head, ...lines.map((l) => `- ${clean(l)}`), advice].join('\n'))
}

/** remedy: what the owner can do about it, in words that fit after "tell the owner". */
export function unavailableMessage(lines, remedy = TOOLS_REMEDY) {
  return unjudgedText(
    'ub-mode: the UB gates could not run, so this work tree is not verified and no receipt was written.',
    lines,
    `This is not something a code change fixes: tell the owner (${remedy}), then end your turn.`,
  )
}

/** Why its own text: neither the code nor the tool folder was found at fault, so no fix and no /ub-setup is asked for. */
export function lateMessage(lines) {
  return unjudgedText(
    'ub-mode: a check before the gates ran out of time, so nothing was judged, this work tree is not verified and no receipt was written.',
    lines,
    `The machine may be busy. Run the Bash command \`sleep ${LATE_KEEP_MS / 1000}\`, then end your turn again: the gates are then tried again. If this block stays, tell the owner.`,
  )
}

/** The block for a lock file that is not that of a live run and cannot be used. /ub-setup never touches that file. */
export function lockMessage(path, error) {
  // The folder comes first: the toggle state lives there too, so on a full disk /ub-mode disable fails as well. Disable
  // comes before the removal: without it another session could take a fresh lock during the wait, and lose it.
  const remedy = `they make room on the disk or repair the permissions of that folder; if the block stays, they type /ub-mode disable, wait ${LOCK_TTL_MS / 60000} minutes, remove that file from a terminal if it is there and type /ub-mode enable; if disable fails, they turn the plugin off in /plugin until the folder is repaired; nothing is checked while it is off, so no commit or push in between`
  return unavailableMessage([`the gate lock ${path} is unusable: ${error}`], remedy)
}

export function busyMessage(startedAt, now) {
  const ago = startedAt ? ` (started ${Math.max(0, Math.round((now - startedAt) / 1000))} s ago)` : ''
  return `ub-mode: a gate run for this project is already in progress${ago}, so this stop is not verified. Run the Bash command \`sleep 30\`, then end your turn again.`
}

export function treeChangedMessage() {
  return 'ub-mode: the work tree changed before the gates were done, so no result covers it and no receipt was written. End your turn again to run the gates on the current tree.'
}

export function failedHookMessage(error) {
  return `ub-mode: the gate check itself failed (${errorKind(error)}), so this stop is not verified. End your turn again to retry; if it keeps failing, tell the owner.`
}

export function gitDenyMessage(sub, reason) {
  return `ub-mode: git ${sub} refused: no current gate receipt covers this work tree (${reason}). End your turn so the gates run on it; once they pass, git ${sub} is allowed.`
}

export function guardFailedMessage(error) {
  return `ub-mode: the receipt check for this git command failed (${errorKind(error)}), so it is refused. Try again; if it keeps failing, tell the owner.`
}

/** The kind a failed hook names, or 'error' when it names none. */
function errorKind(error) {
  return error && typeof error === 'object' && typeof error.kind === 'string' ? error.kind : 'error'
}

export const PROTECTED_DENY =
  'ub-mode: this call names the ub-mode state folder (toggle state, seal key, receipts, run lock). Only the ub-mode mod writes there, and only the owner toggles it, with /ub-mode.'

export const TOGGLE_DENY = 'ub-mode: only the owner can run /ub-mode, by typing it at the prompt.'

export function noPythonNote(otherSource) {
  const others = otherSource.length > 0 ? `; not gated, no runner for their language: ${otherSource.slice(0, 5).join(', ')}${otherSource.length > 5 ? ', ...' : ''}` : ''
  return `no Python source changed, so the gates did not run${others}. Receipt written for this tree.`
}

export function releaseNote(count) {
  return `stop let through after ${count} blocks on an unchanged work tree: NOT verified, no receipt, so git commit and git push stay refused.`
}

const UNVERIFIED = 'ub-mode: NOT VERIFIED. No passed gate result covers the work of this subagent, so treat its report as unchecked.'
const OLD_TEXT = 'ub-mode: OLD TEXT. This subagent was blocked after it wrote this report and did not hand in a new one, so the report can miss what changed since.'

/** How many prompts after a held stop or an unverified report carry the warning. Not one: the notice of another plugin can come later. */
export const WARNED_PROMPTS = 3

/** Why: another plugin can quote a held subagent to its parent with no mark, even under a heading that says it passed (seen live). */
export function heldWarning(ids) {
  return `ub-mode: NOT VERIFIED: no passed gate result covers the work of subagent ${ids.map(clean).join(', ')}. Treat every text of or about it as unchecked, also where another tool says that it passed: that is not the verdict of the gates.`
}
/** The text of a subagent's report as its parent gets it. passed: its last stop met the gates. refused: a stop with this text was blocked. */
export function markedReport(text, { passed, refused }) {
  const lines = [...(passed ? [] : [UNVERIFIED]), ...(refused ? [OLD_TEXT] : [])]
  return lines.length > 0 ? `${lines.join('\n')}\n\n${text}` : text
}

export function refusedText(action, originKind) {
  return action === 'status'
    ? `ub-mode: status refused for a request from ${clean(originKind)}.`
    : `ub-mode: ${action} refused: only the person at this terminal can do that, by typing /ub-mode ${action} (this request came from ${clean(originKind)}). Nothing changed.`
}

export function usageText(error) {
  return `ub-mode: ${clean(error)}. Nothing changed.\n${USAGE}`
}

export function toolLine(tools, check) {
  if (check.late) return `tool folder: ${tools} (not checked: ${check.reasons.join('; ')}; ask again when the machine is less busy)`
  if (check.fix) return `tool folder: ${tools} (not checked, and no gate runs: ${check.reasons.join('; ')}; ${check.fix})`
  return check.ok ? `tool folder: ${tools} (proven)` : `tool folder: ${tools} (NOT proven: ${check.reasons.join('; ')}; build it with /ub-setup)`
}

export function enableText({ root, already, tools, check }) {
  return [
    already ? `ub-mode: already ON for ${root}; nothing changed (a cached red result was cleared, so the next stop reruns the gates).` : `ub-mode: ON for ${root}. Every stop, subagent stop and task completion now runs the UB gates unless a receipt covers the work tree.`,
    toolLine(tools, check),
  ].join('\n')
}

export function disableText({ root, already, released }) {
  if (already) return `ub-mode: already OFF for ${root}; nothing changed.`
  return `ub-mode: OFF for ${root}.${released ? ' A gate run that held a stop was let go; its result is dropped.' : ''}`
}

export function statusText({ root, state, tools, check, receipt, lastRed, running, folder }) {
  const mode = state.status === 'absent'
    ? 'OFF (default)'
    : state.status === 'invalid'
      ? `ON, because the state file cannot be trusted (${state.reason}); type /ub-mode enable or /ub-mode disable to rewrite it`
      : state.enabled ? 'ON' : 'OFF'
  return [
    `ub-mode status for ${root}`,
    `mode: ${mode}`,
    toolLine(tools, check),
    `gate runner interpreter: ${toolPython(tools)}`,
    `receipt: ${receipt.label}${receipt.reason ? ` (${receipt.reason})` : ''}${receipt.receipt ? `, ${receipt.receipt.verdict} at ${receipt.receipt.at}` : ''}`,
    `last run in this session: ${lastRed ? 'red for this work tree (the next stop blocks without rerunning)' : 'no red result for this work tree'}`,
    `gate run: ${running === null ? 'none running now' : `in progress for ${Math.round(running / 1000)} s`}`,
    `state folder: ${folder}`,
  ].join('\n')
}
