// Keeps hooks/runner-sums.mjs true (TRDD-TV5SXWG6). Run with: node --test tests/mod/runner-sums.test.mjs
// A file of its own because it reads the real files and starts python3, which the other tests of the mod never do.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { interpretSums, sumsArgv } from '../../hooks/ub-mode-logic.mjs'
import { RUNNER_SUMS } from '../../hooks/runner-sums.mjs'

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
const RUNNER = 'scripts/ub_gates'
const LOCKS = 'tools/lock' // the tool check goes by the versions and hashes in here
const PACKAGE = 'scripts/__init__.py' // loaded at every start of the runner
const run = (root) => {
  const [program, ...args] = sumsArgv(root, RUNNER_SUMS)
  return { exitCode: 0, stdout: execFileSync(program, args, { encoding: 'utf8' }), stderr: '' }
}

test('the list holds the sum of every runner and lock file: after a change of one, bring hooks/runner-sums.mjs up to date', () => {
  const inside = (folder, wanted) => readdirSync(join(REPO, folder)).filter(wanted).sort().map((name) => `${folder}/${name}`)
  const files = [PACKAGE, ...inside(RUNNER, (name) => name.endsWith('.py')), ...inside(LOCKS, () => true)]
  const sums = Object.fromEntries(files.map((name) => [name, createHash('sha256').update(readFileSync(join(REPO, name))).digest('hex')]))
  assert.deepEqual({ ...RUNNER_SUMS }, sums)
})

test('the real hash call passes the released files and names an edited and a missing one', () => {
  assert.deepEqual(interpretSums(run(REPO), RUNNER_SUMS), { ok: true, reasons: [] })
  const copy = mkdtempSync(join(tmpdir(), 'ub-sums-'))
  try {
    for (const part of [RUNNER, LOCKS, PACKAGE]) cpSync(join(REPO, part), join(copy, part), { recursive: true })
    writeFileSync(join(copy, LOCKS, 'requirements.lock'), '\n', { flag: 'a' })
    rmSync(join(copy, RUNNER, 'edn.py'))
    assert.deepEqual(interpretSums(run(copy), RUNNER_SUMS).reasons, [
      'scripts/ub_gates/edn.py could not be read (FileNotFoundError)',
      'tools/lock/requirements.lock is not the released file',
    ])
  } finally {
    rmSync(copy, { recursive: true, force: true })
  }
})
