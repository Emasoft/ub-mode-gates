"""Conservative orchestration of the pinned UB evidence gates."""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from scripts.ub_gates import (
    classify,
    collector,
    fresh,
    gate1,
    gate2,
    gate3,
    lcov,
    manifest,
    preflight,
    verdict,
    workcopy,
)

MAX_BYTES = 200 * 1024 * 1024
SECONDS = 600
WORKERS = 1
# Files in which a project keeps its pytest options.
PYTEST_FILES = ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", *preflight.SETTINGS_FILES)
# (package, its use in those files, the option that switches it off). Why: pytest-cov takes the measuring away from
# crapper, and the workers of xdist run outside of it, so a tested function would count as uncovered.
PYTEST_PLUGINS = (
    ("pytest_cov", re.compile(r"--cov\b"), "--no-cov"),
    ("xdist", re.compile(r"(?<![\w-])(?:-n|--numprocesses)[\"',\s=]*(?:\d|auto|logical)"), "-n0"),
)
# The exit code of a pytest run that collected no tests.
NO_TESTS_EXIT = 5
GRANTS = ("project_python", "collection", "baseline", "crapper_coverage", "mutation_sweep")
# Second value of _g1 when crapper ran clean but the tests collected no
# coverage: gate 3 then judges from the scan alone, since every site is uncovered.
NO_COVERAGE_DATA = "no coverage data"
# Directory names crapper (discover.TEST_DIRS) treats as test-only and never measures.
_CRAPPER_TEST_DIRS = frozenset({"test", "tests", "spec", "specs", "__tests__"})


def _gate(status, reason):
    return verdict.gate(status, [reason], {})


def _incomplete(reason):
    return {name: _gate(verdict.INCOMPLETE, reason) for name in ("g1", "g2", "g3")}


def _normalize(root, paths):
    base = root.resolve(strict=True)
    return sorted({_canonical(base, raw) for raw in paths})


def _check_raw(raw):
    """The text as given must be a plain string that is not an option and does not climb."""
    if not isinstance(raw, str) or not raw or raw.startswith("-"):
        raise ValueError(f"invalid changed path: {raw!r}")
    if not Path(raw).is_absolute() and ".." in PurePosixPath(raw).parts:
        raise ValueError(f"unsafe changed path: {raw}")


def _resolved_file(base, raw):
    """The resolved target: inside the root, and a regular file when it exists."""
    candidate = Path(raw)
    target = candidate if candidate.is_absolute() else base / candidate
    target = target.resolve(strict=False)
    if not target.is_relative_to(base):
        raise ValueError(f"changed path lies outside the root: {raw}")
    if target.exists() and not target.is_file():
        raise ValueError(f"changed path is not a regular file: {raw}")
    return target


def _canonical(base, raw):
    _check_raw(raw)
    relative = _resolved_file(base, raw).relative_to(base).as_posix()
    if not relative or relative.startswith("-"):
        raise ValueError(f"invalid canonical changed path: {relative!r}")
    return relative

def _inventory(root, changed):
    try:
        found = {item[0] for item in workcopy.entries(root)}
    except (OSError, ValueError, workcopy.WorkcopyError) as error:
        return [f"project inventory failed: {error}"], []
    missing = sorted(set(changed) - found)
    return ([f"{name}: requested path missing from inventory; deletions are not authenticated" for name in missing], found)


def _limits(raw):
    limits = dict(raw or {})
    allowed = set(GRANTS) | {f"allow_{name}" for name in GRANTS} | {"max_bytes", "seconds", "max_workers"}
    if set(limits) - allowed:
        raise ValueError("unsupported adapter limits or grant keys")
    _merge_grants(limits)
    limits.setdefault("max_bytes", MAX_BYTES)
    limits.setdefault("seconds", SECONDS)
    limits.setdefault("max_workers", WORKERS)
    _check_numbers(limits)
    return limits


def _merge_grants(limits):
    """Fold each allow_<name> key into <name>; two different values for one grant are refused."""
    for name in GRANTS:
        short = f"allow_{name}"
        if name in limits and short in limits and limits[name] is not limits[short]:
            raise ValueError(f"conflicting grants for {name}")
        if short in limits and name not in limits:
            limits[name] = limits[short]
        limits.pop(short, None)


def _whole_in(value, low, high):
    return type(value) is int and low <= value <= high


def _check_numbers(limits):
    if not _whole_in(limits["max_bytes"], 1, 4 * 1024**3):
        raise ValueError("max_bytes must be from 1 through 4 GiB")
    if not _whole_in(limits["seconds"], 1, SECONDS):
        raise ValueError("seconds must be from 1 through 600")
    if not _whole_in(limits["max_workers"], WORKERS, WORKERS):
        raise ValueError("max_workers must be exactly 1")


def _copy_plan(root, limits):
    found = workcopy.entries(root)
    plan = workcopy.plan(found, limits)
    return found, plan


def _present(folder, files):
    base = Path(folder).resolve()
    for name in files:
        if not name or name.startswith("-") or PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
            return False
        item = base / name
        try:
            if not item.is_file() or not item.resolve().is_relative_to(base):
                return False
        except OSError:
            return False
    return True


def _digest(folder, files):
    result = {}
    for name in files:
        item = Path(folder) / name
        result[name] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def _changed_inputs(folder, files, before):
    try:
        return _digest(folder, files) != before
    except OSError:
        return True


def _installed(folder, package):
    """True when the virtualenv of the copy holds the package; nothing is started for that."""
    pattern = f"lib/python3*/site-packages/{package}/__init__.py"
    return any(any((folder / name).glob(pattern)) for name in preflight.VENV_NAMES)


def _pytest_options(folder):
    """The options that switch off a plugin which the project uses; without the plugin pytest would refuse them."""
    text = "\n".join(preflight._text(folder / name) for name in PYTEST_FILES)
    return [option for package, use, option in PYTEST_PLUGINS if use.search(text) and _installed(folder, package)]


def _scratch(folder):
    """The scratch folder of a gate run, beside its work copy: what the project tests leave ends up there.

    Its path must not contain the path of the copy. A process whose command line names the copy ends a step as
    INCOMPLETE, and a helper that a test left running may name its temporary folder there.
    """
    folder = Path(folder)
    return folder.with_name(f"{workcopy.PREFIX}scratch-{folder.name}")


def _test_environment(tools_root, folder):
    """The settings for the project tests, with a home and a temporary folder that are new and empty."""
    bindir = Path(tools_root).resolve() / preflight.TOOL_PYTHON
    own = preflight.editable_folders(Path(folder))
    # Relative first, for the mutant folders of mutator; then absolute, for a program a test starts from elsewhere.
    imports = [*own, *(str(Path(folder) / name) for name in own)]
    return {
        **fresh.places(_scratch(folder)),
        "PATH": os.pathsep.join([str(bindir.parent), *os.defpath.split(os.pathsep)]),
        # These two stop a nested pytest or Python run from writing persistent cache artifacts.
        "PYTEST_ADDOPTS": " ".join(["-p no:cacheprovider", *_pytest_options(Path(folder))]),
        "PYTHONDONTWRITEBYTECODE": "1",
        # Ahead of the venv, whose editable install names the original folder; without one nothing is set.
        **({"PYTHONPATH": os.pathsep.join(imports)} if own else {}),
    }


def _environment(tools_root, folder):
    """The settings for a tool, with a copy of the grammar folder as its home.

    Why a copy: the tools look for the grammar in their home folder, and two of them run the project tests with the
    same settings. What a test writes there must not reach the tool folder, which serves every project.
    """
    environment = _test_environment(tools_root, folder)
    grammar = Path(tools_root).resolve() / preflight.GRAMMAR_DIR
    shutil.copytree(grammar, environment["HOME"], dirs_exist_ok=True)
    return environment


def _fresh_command(tools_root, folder):
    """The test command of mutator, one shell string: the project tests from tidy folders, see fresh.py."""
    tool = Path(tools_root).resolve() / preflight.TOOL_PYTHON
    interpreter = preflight.project_interpreter(Path(folder))
    parts = (tool, "-B", "-I", fresh.__file__, folder, _scratch(folder), interpreter)
    return shlex.join(map(str, parts))


def _tool_command(tools_root, module, *args):
    python = Path(tools_root).resolve() / preflight.TOOL_PYTHON
    return [str(python), "-B", "-I", "-m", module, *args]

def _require_regular(mode):
    if not stat.S_ISREG(mode):
        raise ValueError("coverage entries must be regular files")

def _optional_directory(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(mode):
        raise ValueError("coverage roots must be real directories")
    return True


def _coverage_entry(item, pending, matches):
    mode = item.lstat().st_mode
    if item.name == "lcov.info":
        _require_regular(mode)
        matches.append(item)
    elif stat.S_ISDIR(mode):
        pending.append(item)
    else:
        _require_regular(mode)


def _coverage_reports(base):
    if not _optional_directory(base):
        return []
    pending = [base]
    matches = []
    # lstat surfaces metadata errors while enumerating entries.
    for folder in pending:
        for item in folder.iterdir():
            _coverage_entry(item, pending, matches)
    return matches


def _coverage_bytes(folder):
    root = Path(folder).resolve()
    target = root / "target"
    _optional_directory(target)
    # The second tree may override the canonical target coverage report.
    matches = [*_coverage_reports(target / "coverage"), *_coverage_reports(root / "coverage")]
    if not matches:
        return None
    expected = root / "target/coverage/python/lcov.info"
    if matches != [expected]:
        raise ValueError("expected exactly one canonical LCOV report")
    return expected.read_bytes()
def _coverage_digest(folder):
    report = _coverage_bytes(folder)
    if report is None:
        raise ValueError("verified coverage report is absent")
    return hashlib.sha256(report).hexdigest()


def _observe(folder):
    try:
        table = workcopy.snapshot()
        remaining = workcopy.leftovers(table, folder)
    except (OSError, workcopy.WorkcopyError) as error:
        return "", f"process snapshot failed: {error}"
    return table, f"work-copy processes remain after subprocess: {remaining}" if remaining else None


def _run(command, folder, env, seconds, sources=()):
    if not _present(folder, sources):
        return None, "candidate input missing before subprocess", False
    try:
        before = _digest(folder, sources)
        result = workcopy.run(command, folder, env, seconds)
    except (OSError, ValueError, workcopy.WorkcopyError) as error:
        return None, f"subprocess could not be verified: {error}", False
    _table, problem = _observe(folder)
    changed = not _present(folder, sources) or _changed_inputs(folder, sources, before)
    if changed:
        return result, "candidate input changed during subprocess", True
    return result, problem, False


def _recheck(seal, declarations, result, seconds, step):
    """The drift check after a launch; result is (code, output, timed out), None when nothing came back.

    A tool stopped at its limit leaves half of its files, and the drift alone hides that only time ran out. A changed
    or missing input keeps its own reason: it is no leftover.
    """
    try:
        seal.check(**declarations)
    except manifest.DriftError as error:
        if result is None or not result[2] or not str(error).startswith("undeclared manifest "):
            raise
        raise manifest.DriftError(f"{step}: timed out after {seconds} s; left behind: {error}") from error


def _sealed_run(seal, command, folder, env, seconds, sources=(), output_files=(), output_dirs=(), runs_tests=False, *, step):
    """Launch one runner inside a Seal, declaring exactly what it may add.

    The declarations are mandatory at both boundaries: proof of absence before
    the launch, and the same list after it. The re-check runs in a finally so a
    runner that raises or reports a timeout still leaves the tree verified, and
    a latched drift replaces that runner exception because unusable evidence
    must never reach the caller looking like an ordinary runner failure.

    runs_tests marks a launch that runs the project tests: the new files they
    leave are removed before the re-check, except among the tool results.
    step names the launch in the reason of a time limit: that reason stands
    under all three gates, so without a name nobody can tell which one it was.
    """
    declarations = {"allowed_files": output_files, "allowed_dirs": output_dirs}
    seal.before(**declarations)
    result = None
    try:
        result, problem, modified = _run(command, folder, env, seconds, sources)
        return result, problem, modified
    finally:
        if runs_tests:
            seal.drop_new(fresh.KEEP)
        _recheck(seal, declarations, result, seconds, step)


def _mutation_path(namespace):
    """The exact `.metrics/mutate` EDN path of one mutator namespace.

    The mutator names its snapshot file from the namespace it read out of the
    source, so the adapter must derive the same path from that verified record
    rather than from a filename guess. `::` and backslash separators are folded
    to `/` and every segment is refused if empty or a traversal, so a namespace
    can never widen or escape the declared evidence root.
    """
    segments = namespace.replace("\\", "/").replace("::", "/").split("/")
    if any(part in ("", ".", "..") for part in segments):
        raise ValueError(f"unsafe mutation namespace: {namespace!r}")
    return ".metrics/mutate/" + "/".join(segments) + ".edn"


def _mutation_files(functions, sources):
    """The exact `.metrics/mutate` EDN paths of every swept source, from the helper namespaces.

    Records come from the verified functions helper output, keyed by changed
    file, because that is the only namespace evidence the mutator itself read.
    A file with an empty function list declares nothing and is valid; a missing
    or malformed record, or two namespaces collapsing onto one path, is
    refused. A repeated namespace yields exactly one declaration.
    """
    declarations = {}
    for file in sources:
        records = functions.get(file)
        if records is None:
            raise ValueError(f"functions helper has no records for {file}")
        for record in records:
            if not isinstance(record, dict):
                raise ValueError(f"functions helper record is not an object: {file}")
            namespace = record.get("namespace")
            if not isinstance(namespace, str) or not namespace:
                raise ValueError(f"functions helper record has no namespace: {file}")
            path = _mutation_path(namespace)
            previous = declarations.get(path)
            if previous is not None and previous != namespace:
                raise ValueError(f"namespaces {previous!r} and {namespace!r} map to one mutation path: {path}")
            declarations[path] = namespace
    return tuple(sorted(declarations))


def _copy_seal(root, folder, plan, limits):
    """Reference the exact tree the fill will produce, before it is produced.

    The reference is taken from the source root over the planned copy list plus
    the one synthetic virtualenv link workcopy.fill creates, so the check after
    the fill compares the copy against a real snapshot. The Seal is minted here
    but observes only after the fill: an empty folder cannot match a populated
    reference. workcopy._venv is used, not re-derived, so the link text cannot
    drift from the fill itself.
    """
    links = {}
    name = workcopy._venv(root)
    if name is not None:
        links[name] = str(Path(root) / name)
    sealed = manifest.expected(root, plan["copy"], limits["max_bytes"], links)
    return manifest.Seal(folder, limits["max_bytes"], sealed)


def _fill(root, folder, plan, limits):
    """Fill the copy, then prove it equals the reference taken before the fill."""
    seal = _copy_seal(root, folder, plan, limits)
    workcopy.fill(root, folder, plan["copy"])
    seal.check()
    return seal


def _sealed_read(seal, name):
    """Re-verify the whole seal, then return one sealed evidence file bytes."""
    seal.check()
    return seal.read_bytes(name)


def _sealed_bytes(seal, folder, name):
    """Sealed bytes of one declared output, or None when the tool never wrote it.

    Absence is decided by the filesystem before the seal is consulted: a
    declared output the tool legitimately omits (crapper --no-coverage writes
    no lcov report) must stay None instead of latching a drift. A present file
    is always read through the seal, so its bytes are verified, and a symlink
    or other non-regular leaf is refused rather than followed.
    """
    item = Path(folder) / name
    try:
        mode = item.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError(f"declared output is not a regular file: {name}")
    return _sealed_read(seal, name)


def _sealed_digest(seal, folder, name):
    """Pairing check plus SHA-256 of one sealed coverage report.

    `_coverage_bytes` still owns the pairing rule (exactly one canonical LCOV
    report, no alternate override), so that guarantee is not lost when the
    bytes move behind the seal; the digest itself is then taken from sealed
    bytes, never from a second unverified read of the same path.
    """
    canonical = _coverage_bytes(folder)
    data = _sealed_bytes(seal, folder, name)
    if canonical is None or data is None:
        raise ValueError(f"sealed coverage report is absent: {name}")
    if canonical != data:
        raise ValueError("sealed coverage report differs from the canonical pairing")
    return hashlib.sha256(data).hexdigest()


def _fresh(folder, name, started):
    """True when one evidence file was modified after the launch began."""
    try:
        return (Path(folder) / name).stat().st_mtime > started
    except OSError:
        return False


def _discarded(folder):
    """None when the folder is removed, else the problem."""
    try:
        fresh.discard(folder)
    except OSError as error:
        return str(error)
    return None


def _released(report, folder):
    """Remove the work copy and its scratch folder; a failed removal never hides the report it follows.

    A scratch folder that stays is named and changes no verdict: what the gates need from it has been read before, and a
    process that a test left running may still write there.
    """
    problem, scratch = _discarded(Path(folder)), _scratch(folder)
    left = _discarded(scratch) if os.path.lexists(scratch) else None
    if problem:
        reason = f"work copy cleanup failed: {problem}"
        pre = {"status": verdict.INCOMPLETE, "reasons": [*report["preflight"]["reasons"], reason]}
        gates = {
            name: verdict.gate(verdict.INCOMPLETE, [*item["reasons"], reason], item["details"])
            for name, item in report["gates"].items()
        }
        report = verdict.report(pre, gates, report["changed"], report["removed"], report["limits"])
    return {**report, "scratch_left": left} if left else report


def _listing(output):
    """What collector.py listed; the output must hold exactly one such line."""
    found = [line.removeprefix(collector.MARKER) for line in output.splitlines() if line.startswith(collector.MARKER)]
    if len(found) != 1:
        raise ValueError(f"pytest gave {len(found)} lists of collected files: {output}")
    return _json_output(found[0])


def _collect_shape(output, folder):
    """The test files of the copy: with a test function, or with another item and a name that marks a test.

    A module of the project with nothing but doctests is not one of them, so all three gates judge it.
    """
    listing = _listing(output)
    if listing["idle"]:
        raise ValueError(f"the pytest settings of the project run no test: {listing['idle']}")
    base = Path(folder).resolve()
    tests = {_node_file(base, path) for path in listing["functions"]}
    others = {_node_file(base, path) for path in listing["others"]}
    return tests | set(filter(classify.refused, others))


def _node_file(base, node):
    """The work-copy relative path of a collected file (or of the file a node ID names); it must exist inside the copy."""
    path = Path(node.partition("::")[0].strip())
    path = path if path.is_absolute() else base / path
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(base) or not resolved.is_file():
        raise ValueError(f"collected node is outside the work copy: {node}")
    return resolved.relative_to(base).as_posix()


def _json_output(output):
    try:
        value = json.loads(output)
    except json.JSONDecodeError as error:
        raise ValueError(f"helper output is invalid JSON: {error}") from error
    if not isinstance(value, dict):
        raise TypeError("helper output is not one JSON object")
    return value


def _helper(tools_root, folder, command, files):
    helper = Path(__file__).with_name("toolside.py")
    interpreter = str(Path(tools_root) / preflight.TOOL_PYTHON)
    return [interpreter, "-B", "-I", str(helper), command, str(folder), *files]


def _denied(grants):
    return [f"policy: {name} grant is not exactly true" for name in GRANTS if grants.get(name) is not True]


def _preflight(root, changed, tools_root, grants):
    if grants.get("project_python") is not True:
        return {"status": verdict.INCOMPLETE, "reasons": ["policy: project_python grant is not exactly true"]}
    try:
        facts = preflight.collect(root, changed, tools_root, True)
        reasons = preflight.check(facts)
    except (OSError, ValueError, KeyError) as error:
        reasons = [f"preflight evidence failed: {error}"]
    return {"status": verdict.INCOMPLETE if reasons else verdict.PASS, "reasons": reasons}


def _failed_report(pre, changed, reason, limits, removed=()):
    return verdict.report(pre, _incomplete(reason), changed, removed, limits)


def _collect(folder, changed, interpreter, env, limits, seal):
    # Run by its path, so collector.py can report the items: what pytest prints depends on the project.
    command = [interpreter, "-B", collector.__file__, "--collect-only", "-q"]
    result, issue, _modified = _sealed_run(seal, command, folder, env, limits["seconds"], changed, runs_tests=True,
                                           step="test collection")
    if issue:
        return None, issue
    code, output, timed_out = result
    if timed_out or code != 0:
        return None, f"pytest collection failed (exit {code}, timeout={timed_out}): {output}"
    try:
        return _collect_shape(output, folder), None
    except (OSError, ValueError) as error:
        return None, str(error)


def _baseline_run(folder, interpreter, env, limits, changed, seal):
    """(status, reason, exit code) of the project tests; the code is None when they did not finish."""
    command = [interpreter, "-B", "-m", "pytest"]
    result, issue, _modified = _sealed_run(seal, command, folder, env, limits["seconds"], changed, runs_tests=True,
                                           step="project tests")
    if issue:
        return verdict.INCOMPLETE, issue, None
    code, output, timed_out = result
    if timed_out:
        return verdict.INCOMPLETE, f"baseline timed out: {output}", None
    if code:
        return verdict.FAIL, f"baseline failed with exit {code}: {output}", code
    return verdict.PASS, "", code


def _baseline(folder, interpreter, env, limits, changed, seal):
    return _baseline_run(folder, interpreter, env, limits, changed, seal)[:2]


def _classify(changed, collected):
    buckets = classify.split(changed, collected)
    return buckets, buckets["sources"]


def _tool_result(folder, command, files, tools_root, limits, seal, guard=()):
    _require_inputs(folder, files, guard)
    guarded = sorted(set(guard) | set(files))
    result, issue, _modified = _sealed_run(seal, _helper(tools_root, folder, command, files), folder,
                                           _environment(tools_root, folder), limits["seconds"], guarded,
                                           step=f"{command} helper")
    if issue:
        raise ValueError(issue)
    code, output, timed_out = result
    if code or timed_out:
        raise ValueError(f"{command} helper failed (exit {code}, timeout={timed_out}): {output}")
    parsed = _json_output(output)
    _check_parsed(command, files, parsed)
    return parsed


def _require_inputs(folder, files, guard):
    """Both named sets must still exist in the copy before a helper is launched."""
    for names in (files, guard):
        if names and not _present(folder, names):
            raise ValueError("candidate input missing before helper launch")


def _unsafe_walk_item(item):
    return not isinstance(item, str) or item.startswith("-") or PurePosixPath(item).is_absolute() or ".." in PurePosixPath(item).parts


def _check_walk(parsed):
    if set(parsed) != {"files"} or not isinstance(parsed["files"], list):
        raise TypeError("walk helper output has no file list")
    if any(map(_unsafe_walk_item, parsed["files"])):
        raise ValueError("walk helper output contains an unsafe path")


def _check_parsed(command, files, parsed):
    # _json_output already refused anything but one JSON object, so only the keys need checking.
    if command == "functions" and set(parsed) != set(files):
        raise ValueError("functions helper output does not match requested files")
    if command == "walk":
        _check_walk(parsed)


def _g1(folder, sources, tools_root, limits, grant, seal):
    """Crapper evidence, read back from sealed bytes only.

    Outputs declared exactly: the crapper EDN, the lcov report and its
    .coverage data file. The seal re-check after the launch is what makes the
    bytes trusted; freshness still comes from the mtimes the gate compares.
    The second return value is the reusable (digest, functions) pair the
    mutation gate needs, NO_COVERAGE_DATA when the tests collected no coverage,
    or None when the verdict is not reusable.
    """
    blocked = _g1_blocked(folder, sources, grant)
    if blocked:
        return blocked, None
    started, result, problem = _crapper_launch(folder, sources, tools_root, limits, seal)
    if problem:
        return _gate(verdict.INCOMPLETE, problem), None
    try:
        return _g1_assess(folder, sources, (tools_root, limits, seal), started, result[1])
    except (OSError, ValueError, RecursionError, TypeError, KeyError) as error:
        return _gate(verdict.INCOMPLETE, f"crapper evidence invalid: {error}"), None


def _g1_blocked(folder, sources, grant):
    """A gate when there is nothing to check, the grant is missing or a candidate file is gone."""
    if not sources:
        return _gate(verdict.NOT_APPLICABLE, "no changed Python source files")
    if grant is not True:
        return _gate(verdict.INCOMPLETE, "policy: crapper coverage grant is not exactly true")
    if not _present(folder, sources):
        return _gate(verdict.INCOMPLETE, "candidate input missing before crapper")
    return None


def _crapper_launch(folder, sources, tools_root, limits, seal):
    """One sealed crapper launch: (start time, result, problem), problem is None when it ran."""
    declarations = (".metrics/crap.edn", "target/coverage/python/lcov.info",
                    "target/coverage/python/.coverage")
    started = datetime.now(UTC).timestamp()
    command, env = _tool_command(tools_root, "crapper", "--threshold", "10", *sources), _environment(tools_root, folder)
    # runs_tests on the first line of the call: a mutation site on a later line counts as uncovered.
    result, issue, _modified = _sealed_run(seal, command, folder, env, limits["seconds"], sources, runs_tests=True,
                                           output_files=declarations, step="crapper")
    if issue:
        return started, result, issue
    code, output, timed_out = result
    if timed_out or code not in (0, 2):
        return started, result, f"crapper failed (exit {code}, timeout={timed_out}): {output}"
    return started, result, None


def _coverage_facts(folder, sources, seal, started):
    """(lcov bytes, their digest, parsed records, fresh) from the sealed report, or four empty facts."""
    report_bytes = _sealed_bytes(seal, folder, "target/coverage/python/lcov.info")
    if report_bytes is None:
        return None, None, None, False
    records = lcov.parse(report_bytes.decode("utf-8"))
    fresh = _fresh(folder, "target/coverage/python/lcov.info", started)
    fresh = fresh and all(name in records or str((Path(folder) / name).resolve()) in records for name in sources)
    return report_bytes, hashlib.sha256(report_bytes).hexdigest(), records, fresh


def _crap_fresh(folder, started, coverage_fresh, report_bytes, output):
    """The crapper entries are fresh, and so is the coverage, unless the run had no data to report."""
    if not _fresh(folder, ".metrics/crap.edn", started):
        return False
    return coverage_fresh or (report_bytes is None and gate1._zero_data(output))


def _g1_assess(folder, sources, launch, started, output):
    """Read the sealed evidence and let gate1 decide; launch is (tools_root, limits, seal)."""
    tools_root, limits, seal = launch
    report_bytes, report_digest, records, coverage_fresh = _coverage_facts(folder, sources, seal, started)
    functions = _tool_result(folder, "functions", sources, tools_root, limits, seal)
    entry_bytes = _sealed_bytes(seal, folder, ".metrics/crap.edn")
    if entry_bytes is None:
        raise ValueError("missing crapper .metrics/crap.edn evidence")
    entries = gate1.parse_entries(entry_bytes.decode("utf-8"))
    fresh = _crap_fresh(folder, started, coverage_fresh, report_bytes, output)
    result_gate, reusable = gate1.assess(sources, functions, entries, records, output, fresh)
    if _no_coverage(sources, report_bytes, fresh, output, result_gate):
        return result_gate, NO_COVERAGE_DATA
    reusable_pair = (report_digest, functions) if reusable and report_digest is not None else None
    return result_gate, reusable_pair


def _no_coverage(sources, report_bytes, fresh, output, result_gate):
    """True when a fresh, judged crapper run wrote no report because the tests collected no data.

    Crapper leaves a test-named file out of --source, so its "no data" proves
    nothing about such a file; one test-named source keeps the old behaviour.
    """
    if report_bytes is not None or not fresh or any(map(_crapper_skips, sources)):
        return False
    return gate1._zero_data(output) and result_gate["status"] != verdict.INCOMPLETE


def _crapper_skips(name):
    """Crapper discover.is_test_file for a relative Python path: such a file is never measured."""
    path = PurePosixPath(name)
    if path.name == "conftest.py" or path.name.endswith("_test.py") or path.name.startswith("test_"):
        return True
    return any(part in _CRAPPER_TEST_DIRS for part in path.parts)


def _g2(folder, sources, tools_root, limits, grant, seal):
    """Dryer evidence; the helpers only read, so nothing is declared."""
    if not sources:
        return _gate(verdict.NOT_APPLICABLE, "no changed Python source files")
    if grant is not True:
        return _gate(verdict.INCOMPLETE, "policy: dryer scan grant is not exactly true")
    try:
        walked = _tool_result(folder, "walk", [], tools_root, limits, seal, sources)["files"]
        if not _present(folder, [*sources, *walked]):
            raise ValueError("walked candidate input missing before helper launch")
        plan = gate2.selection(sources, walked)
        result = _tool_result(folder, "duplicates", plan["scan"], tools_root, limits, seal, sources)
        return gate2.decide(sources, plan, result)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return _gate(verdict.INCOMPLETE, f"dryer evidence invalid: {error}")


def _snapshots(folder, seal):
    """Mutation EDN snapshots read through the seal, or none when absent.

    Only declared EDN files are present after a sealed sweep; any other entry
    under the evidence root would already have latched drift, so the walk here
    cannot be used to smuggle unverified bytes, and every file it returns was
    re-verified by _sealed_read. A pre-existing root with no declared output is
    an error: the sweep was required to start from clean storage.
    """
    directory = Path(folder) / ".metrics/mutate"
    if directory.is_symlink():
        raise OSError("mutation evidence root is a symlink")
    if not directory.exists():
        return {}, True
    if not directory.is_dir():
        raise OSError("mutation evidence path is not a directory")
    snapshots = {}
    for item in directory.rglob("*.edn"):
        if not item.is_file() or item.is_symlink():
            raise OSError(f"unsafe mutation evidence path: {item.name}")
        relative = item.relative_to(folder).as_posix()
        snapshots[relative] = _sealed_read(seal, relative).decode("utf-8")
    return snapshots, True


def _require_fresh_runs(result, folder):
    """INCOMPLETE instead of PASS when a mutant was judged by a run that did not start from tidy folders.

    mutator takes every failure of its test command for a killed mutant, also one of fresh.py itself. So the runs that
    fresh.py counted have to be all of them: one baseline, one trial run for each file with mutants, and the mutants.
    In a PASS every mutant is a killed one.
    """
    counts = [detail["killed"] for detail in result["details"].get("files", {}).values() if detail["killed"]]
    wanted = 1 + len(counts) + sum(counts) if counts else 0
    found = fresh.runs(_scratch(folder))
    if result["status"] != verdict.PASS or found == wanted:
        return result
    reason = f"{found} of {wanted} test runs for the mutants started from tidy folders, so the kills prove nothing"
    return verdict.gate(verdict.INCOMPLETE, [*result["reasons"], reason], result["details"])


def _qualify_mutation_kills(result):
    """Keep a PASS, but never present reported kills as proven test failures.

    Pinned mutator _execute (workers.py) returns "killed" for
    `result.timed_out or result.code != 0`, so an infrastructure timeout or a
    failed launch is recorded exactly like a genuinely failing test. The count
    therefore moves to unverified_kills and a note is added. The status is left
    alone: AGENTS.md defines "killed" as tests fail or time out, and passes
    Gate 3 on mutator exit 0, so a PASS resting on kills stays a PASS. Owner
    rule, agent decision of 2026-12-13 (TRDD-18E5NBUL); a stricter check would
    need the site-level kill qualification parked under "Later". FAIL and
    INCOMPLETE rest on independent evidence and keep their red counts.
    """
    reason = "Mutator does not distinguish test failures from timeouts or failed launches"
    moved = False
    for detail in result.get("details", {}).get("files", {}).values():
        # gate3._file_details always writes "killed", so a default count would be dead code.
        if detail["killed"] > 0:
            detail["unverified_kills"] = detail["killed"]
            detail["killed"] = 0
            detail["reasons"].append(reason)
            moved = True
    if moved:
        result["reasons"].append(reason)
    return result


def _g3_input_gate(sources):
    """A gate when there is nothing to mutate or the mutation tool would refuse a source path."""
    if not sources:
        return _gate(verdict.NOT_APPLICABLE, "no changed Python source files")
    refused = [name for name in sources if classify.refused(name)]
    if refused:
        return _gate(verdict.INCOMPLETE, "mutation tool refuses test-like source paths; rename: " + ", ".join(refused))
    return None


def _g3_policy_gate(grants, baseline, reuse):
    """A gate when the sweep grant, the baseline or the reusable coverage is missing."""
    if grants.get("mutation_sweep") is not True:
        return _gate(verdict.INCOMPLETE, "policy: mutation sweep grant is not exactly true")
    if baseline != verdict.PASS:
        return _gate(verdict.INCOMPLETE, "independent full baseline is not green")
    if reuse is None:
        return _gate(verdict.INCOMPLETE, "verified fresh coverage is required for --use-existing-coverage")
    return None


def _g3_missing_gate(folder, sources):
    if not _present(folder, sources):
        return _gate(verdict.INCOMPLETE, "candidate input missing before mutator")
    return None


def _coverage_changed(seal, folder, digest):
    return _sealed_digest(seal, folder, "target/coverage/python/lcov.info") != digest


def _require_coverage(seal, folder, digest, when):
    if _coverage_changed(seal, folder, digest):
        raise ValueError(f"verified coverage input changed {when}")


def _scan_problem(scan, issue):
    """Why the mutation scan cannot be trusted, or None."""
    if issue:
        return issue
    if scan[0] != 0 or scan[2]:
        return f"mutator scan failed (exit {scan[0]}, timeout={scan[2]}): {scan[1]}"
    return None


def _require_clean_storage(folder, sources):
    """The sweep must start from empty mutation storage and untouched candidate files."""
    metrics = Path(folder) / ".metrics/mutate"
    if metrics.is_symlink():
        raise ValueError("mutation storage root is a symlink")
    if metrics.exists() and any(metrics.iterdir()):
        raise ValueError("mutation storage is not clean before sweep")
    if not _present(folder, sources):
        raise ValueError("candidate input missing before sweep")


def _g3_sweep(folder, sources, tools_root, limits, seal, scanned):
    """The sweep and its read-back; scanned is (coverage digest, declared EDN files, scan result)."""
    coverage_digest, declarations, scan = scanned
    before = datetime.now(UTC)
    _require_clean_storage(folder, sources)
    _require_coverage(seal, folder, coverage_digest, "after mutation scan")
    sweep_cmd = _tool_command(tools_root, "mutator", "--mutate-all", "--use-existing-coverage", "--max-workers", str(limits["max_workers"]),
                              "--test-command", _fresh_command(tools_root, folder), *sources)
    env = _environment(tools_root, folder)
    sweep, issue, _modified = _sealed_run(seal, sweep_cmd, folder, env, limits["seconds"], sources, runs_tests=True,
                                          output_files=declarations, output_dirs=("target/mutation-workers",),
                                          step="mutation sweep")
    after = datetime.now(UTC)
    if issue:
        return _gate(verdict.INCOMPLETE, issue)
    if _coverage_changed(seal, folder, coverage_digest):
        return _gate(verdict.INCOMPLETE, "verified coverage input changed during mutation sweep")
    snapshots, clean = _snapshots(folder, seal)
    result = gate3.decide(sources, scan, sweep, snapshots, (before, after), clean)
    return _qualify_mutation_kills(_require_fresh_runs(result, folder))


def _g3_scan(folder, sources, tools_root, limits, seal):
    """One sealed mutator --scan: (scan result, problem), problem is None when the scan can be trusted."""
    scan_cmd = _tool_command(tools_root, "mutator", "--scan", *sources)
    scan, issue, _modified = _sealed_run(seal, scan_cmd, folder, _environment(tools_root, folder),
                                         limits["seconds"], sources, step="mutation scan")
    return scan, _scan_problem(scan, issue)


def _g3_unrun(folder, sources, tools_root, limits, seal):
    """No coverage data: every scanned site is uncovered, so the scan decides and no sweep runs."""
    scan, problem = _g3_scan(folder, sources, tools_root, limits, seal)
    if problem:
        return _gate(verdict.INCOMPLETE, problem)
    return gate3.decide_unrun(sources, scan)


def _g3(folder, sources, tools_root, limits, grants, baseline, reuse, seal):
    """Mutation evidence behind the seal, with exact per-source EDN declarations.

    Scan writes nothing; the sweep writes one EDN per swept namespace plus, for
    --max-workers 1, nothing under target/mutation-workers. The sweep may also
    leave an empty target/mutation-workers behind, so that directory and every
    parent are declared; an empty directory admits no children, and every child
    would be an undeclared entry the seal rejects one by one. The declared EDN
    files come from the functions helper namespaces carried with the reusable
    G1 digest, never from a filename guess. When reuse is NO_COVERAGE_DATA the
    tests collected no coverage, so the scan alone decides and no sweep runs.
    """
    blocked = _g3_input_gate(sources) or _g3_policy_gate(grants, baseline, reuse)
    blocked = blocked or _g3_missing_gate(folder, sources)
    if blocked:
        return blocked
    try:
        if reuse == NO_COVERAGE_DATA:
            return _g3_unrun(folder, sources, tools_root, limits, seal)
        coverage_digest, functions = reuse
        _require_coverage(seal, folder, coverage_digest, "before mutation scan")
        declarations = _mutation_files(functions, sources)
        scan, problem = _g3_scan(folder, sources, tools_root, limits, seal)
        if problem:
            return _gate(verdict.INCOMPLETE, problem)
        return _g3_sweep(folder, sources, tools_root, limits, seal, (coverage_digest, declarations, scan))
    except (OSError, ValueError, UnicodeError) as error:
        return _gate(verdict.INCOMPLETE, f"mutation evidence invalid: {error}")


def _run_gates(folder, changed, collected, tools_root, limits, grants, baseline, seal):
    """Run every applicable gate; a sealed drift is raised to the run boundary."""
    buckets, sources = _classify(changed, collected)
    python_sources = [name for name in sources if name.endswith(".py")]
    coverage_grant = grants.get("crapper_coverage")
    if coverage_grant is True:
        g1, reuse = _g1(folder, python_sources, tools_root, limits, coverage_grant, seal)
    else:
        g1, reuse = _gate(verdict.INCOMPLETE, "policy: crapper coverage grant is not exactly true"), None
    if buckets["none"] and not python_sources:
        gates = {name: _gate(verdict.NOT_APPLICABLE, "no applicable changed source") for name in ("g1", "g2", "g3")}
    else:
        g2 = _g2(folder, python_sources, tools_root, limits, True, seal)
        g3 = _g3(folder, python_sources, tools_root, limits, grants, baseline, reuse, seal)
        gates = {"g1": g1, "g2": g2, "g3": g3}
    return _with_unsupported(gates, buckets["others"]) if buckets["others"] else gates
def _with_unsupported(gates, files):
    reason = "unsupported changed source language: " + ", ".join(files)
    for name in ("g1", "g2", "g3"):
        item = gates[name]
        details = dict(item["details"])
        details["unsupported_sources"] = list(files)
        gates[name] = verdict.gate(
            verdict.combine((item["status"], verdict.INCOMPLETE)),
            [*item["reasons"], reason],
            details,
        )
    return gates


def _evidence(root, changed, tools_root, limits, holder):
    """Produce the report inside one copy; the holder carries what cleanup needs."""
    grants = {name: limits.get(name) for name in GRANTS}
    root, tools_root = Path(root), Path(tools_root)
    normalized = _normalize(root, changed)
    holder["normalized"] = normalized
    report, pre, plan = _plan_stage(root, normalized, tools_root, limits, grants, holder)
    if report is not None:
        return report
    folder, seal = _fill_copy(root, plan, limits, holder)
    report, interpreter = _late_failure(folder, normalized, pre, plan, limits)
    if report is not None:
        return report
    launch = (tools_root, limits, seal)
    if _only_removals(normalized, holder["gone"]):
        gates = _removal_gates(folder, interpreter, grants, launch, holder["gone"])
        return verdict.report(pre, gates, normalized, plan["removed"], limits)
    collected, issue, status, reason = _collect_and_baseline(folder, normalized, interpreter, grants, launch)
    if issue:
        gates = _incomplete(issue)
        _override_g3(gates, status, reason, (verdict.FAIL,))
    else:
        gates = _run_gates(folder, normalized, collected, tools_root, limits, grants, status, seal)
        _override_g3(gates, status, reason, (verdict.FAIL, verdict.INCOMPLETE))
    return verdict.report(pre, gates, normalized, plan["removed"], limits)


def _gone(root, removed, accepted):
    """(removed Python paths, test files among them nobody accepted), relative to the root and sorted.

    Why: the baseline runs only the tests that are left, so a removed failing test would read as a pass.
    shortcut: a test file is known by classify.refused (its name, or a top or src test folder), so one that
    a custom python_files pattern names, or a helper in a nested test folder, is not flagged; collect the
    base commit's tests when that matters.
    """
    root = Path(root)
    gone = _normalize(root, [raw for raw in removed if str(raw).endswith(".py")])
    allowed = set(_normalize(root, accepted))
    return gone, [name for name in gone if classify.refused(name) and name not in allowed]


def _removal_reasons(holder, found):
    """Why the removals cannot be judged: a path that is still there, or a test file nobody accepted."""
    there = [f"{name}: given as removed but still in the project" for name in holder.get("gone", ()) if name in found]
    return there + [f"{name}: test file removed, and the owner has not accepted that" for name in holder.get("unaccepted", ())]


def _only_removals(normalized, gone):
    """True when Python files went away and no changed file is source or test code."""
    return bool(gone) and all(classify.kind(name, set()) == "none" for name in normalized)


def _no_tests_left(gone):
    """(status, reason) when pytest finds no test; every removed test in gone was accepted before this."""
    if any(map(classify.refused, gone)):
        return verdict.PASS, "no tests are left; the owner accepted the test removal"
    return verdict.INCOMPLETE, "the project has no tests to check the removal"


def _unproven(folder, interpreter, grants, launch):
    """Why a green baseline proves nothing here, or None: the collection refuses settings under which no test runs."""
    if grants.get("collection") is not True:
        return "policy: collection grant is not exactly true"
    tools_root, limits, seal = launch
    return _collect(folder, [], interpreter, _test_environment(tools_root, folder), limits, seal)[1]


def _removal_gates(folder, interpreter, grants, launch, gone):
    """No file is left to judge, so the project tests that remain decide."""
    if grants.get("baseline") is not True:
        return _incomplete("policy: baseline grant is not exactly true")
    tools_root, limits, seal = launch
    status, reason, code = _baseline_run(folder, interpreter, _test_environment(tools_root, folder), limits, [], seal)
    if code == NO_TESTS_EXIT:
        status, reason = _no_tests_left(gone)
    elif status == verdict.PASS:
        issue = _unproven(folder, interpreter, grants, launch)
        if issue:
            status, reason = verdict.INCOMPLETE, issue
    if status == verdict.PASS:
        status, reason = verdict.NOT_APPLICABLE, reason or "the project tests pass without the removed files"
    unjudged = _gate(verdict.NOT_APPLICABLE, "only Python files were removed, no file is left to judge")
    return {"g1": unjudged, "g2": unjudged, "g3": _gate(status, reason)}


def _plan_stage(root, normalized, tools_root, limits, grants, holder):
    """Everything before the copy exists: (early report or None, preflight result, copy plan or None)."""
    if not normalized and not holder.get("gone"):
        pre = {"status": verdict.INCOMPLETE, "reasons": ["changed path list is empty"]}
        return _failed_report(pre, [], pre["reasons"][0], limits), pre, None
    missing, found = _inventory(root, normalized)
    missing = [*missing, *_removal_reasons(holder, found)]
    if missing:
        pre = {"status": verdict.INCOMPLETE, "reasons": missing}
        return _failed_report(pre, normalized, missing[0], limits), pre, None
    pre = _preflight(root, normalized, tools_root, grants)
    if pre["status"] != verdict.PASS:
        return verdict.report(pre, _incomplete("preflight did not pass"), normalized, [], limits), pre, None
    _entries, plan = _copy_plan(root, limits)
    holder["removed"] = plan["removed"]
    if plan["reasons"]:
        failed = {"status": verdict.INCOMPLETE, "reasons": plan["reasons"]}
        return _failed_report(failed, normalized, plan["reasons"][0], limits, plan["removed"]), pre, plan
    return None, pre, plan


def _fill_copy(root, plan, limits, holder):
    """Make and fill the work copy and seal it; the verified seal goes to the holder."""
    folder = workcopy.make(workcopy.WORK_PARENT)
    holder["folder"] = folder
    _scratch(folder).mkdir(mode=0o700)
    seal = _copy_seal(root, folder, plan, limits)
    workcopy.fill(root, folder, plan["copy"])
    seal.check()
    # Hand the verified seal to run(): a report built from this filled copy is
    # only readable while the same seal still holds, so the caller re-checks it
    # after _evidence returns instead of trusting an unsealed report.
    holder["seal"] = seal
    return folder, seal


def _late_failure(folder, normalized, pre, plan, limits):
    """(report, interpreter): a report when the filled copy lacks a candidate file or an interpreter."""
    if not _present(folder, normalized):
        return _failed_report(pre, normalized, "candidate input missing from work copy", limits, plan["removed"]), None
    interpreter = preflight.project_interpreter(Path(folder))
    if interpreter is None:
        return _failed_report(pre, normalized, preflight.INTERPRETER_REASON, limits, plan["removed"]), None
    return None, interpreter


def _collect_and_baseline(folder, normalized, interpreter, grants, launch):
    """Collection first, then the baseline, each only with its grant; launch is (tools_root, limits, seal)."""
    tools_root, limits, seal = launch
    if grants.get("collection") is True:
        collected, issue = _collect(folder, normalized, interpreter, _test_environment(tools_root, folder), limits, seal)
    else:
        collected, issue = set(), "policy: collection grant is not exactly true"
    if grants.get("baseline") is True:
        status, reason = _baseline(folder, interpreter, _test_environment(tools_root, folder), limits, normalized, seal)
    else:
        status, reason = verdict.INCOMPLETE, "policy: baseline grant is not exactly true"
    return collected, issue, status, reason


def _override_g3(gates, status, reason, statuses):
    """A failed or incomplete baseline decides Gate 3 over whatever the gates produced."""
    if status in statuses:
        gates["g3"] = _gate(status, reason)


def run(root, changed, tools_root, limits, removals=((), ())):
    """Run only explicitly granted evidence steps in a bounded disposable copy.

    One Seal covers the whole copy: it is referenced from the source root over
    the planned fill (virtualenv link included), verified right after the fill,
    and then re-verified around every one of the six launches and before every
    copy-derived report is read. A latched drift therefore cannot be laundered:
    it aborts as all gates INCOMPLETE with the FIRST reason and the same removed
    list, and it never reuses evidence from a producer that failed or drifted.
    A failed cleanup is reported separately and still keeps that first reason.

    removals is (paths that are gone, test paths among them the owner accepted);
    the report lists them as removed_sources and removed_unaccepted, apart from
    removed, which names what was left out of the work copy.
    """
    try:
        limits = _limits(limits)
    except (ValueError, TypeError, KeyError) as error:
        limits = {"max_bytes": MAX_BYTES, "seconds": SECONDS, "max_workers": WORKERS}
        return _failed_report({"status": verdict.INCOMPLETE, "reasons": [str(error)]}, [], str(error), limits)
    holder = {"folder": None, "removed": [], "normalized": [], "seal": None, "gone": [], "unaccepted": []}
    try:
        holder["gone"], holder["unaccepted"] = _gone(root, *removals)
        report = _evidence(root, changed, tools_root, limits, holder)
        # Every success and early report return above derives from the filled
        # copy; re-verify the same seal before the report may escape, so a drift
        # that latched during the final gate read discards the report here.
        if holder["seal"] is not None:
            holder["seal"].check()
    except manifest.DriftError as error:
        report = verdict.report({"status": verdict.INCOMPLETE, "reasons": [str(error)]},
                                _incomplete(str(error)), holder["normalized"], holder["removed"], limits)
    except (OSError, ValueError, TypeError, KeyError, workcopy.WorkcopyError) as error:
        report = verdict.report({"status": verdict.INCOMPLETE, "reasons": [f"adapter evidence unavailable: {error}"]},
                                _incomplete(str(error)), holder["normalized"], holder["removed"], limits)
    if holder["folder"] is not None:
        report = _released(report, holder["folder"])
    return {**report, "removed_sources": holder["gone"], "removed_unaccepted": holder["unaccepted"]}


def _arguments(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--tools-root", default=os.environ.get("UB_GATES_TOOLS", os.environ.get("CLAUDE_PLUGIN_DATA", "")))
    parser.add_argument("--changed", action="append", default=[])
    parser.add_argument("--changed-from-git", action="store_true",
                        help="add every file git reports as changed or untracked in --root")
    parser.add_argument("--removed", action="append", default=[],
                        help="a Python file that is gone, for removals git status no longer shows")
    parser.add_argument("--accept-removed", action="append", default=[],
                        help="a removed test file whose removal the owner accepted")
    parser.add_argument("--max-bytes", type=int, default=MAX_BYTES)
    parser.add_argument("--seconds", type=int, default=SECONDS)
    parser.add_argument("--max-workers", type=int, default=WORKERS)
    for name in GRANTS:
        parser.add_argument(f"--allow-{name.replace(chr(95), chr(45))}", action="store_true")
    return parser.parse_args(argv)


def _unlisted(root):
    """Why git could not list the changed files, as far as the folder itself shows it."""
    reason = "git could not list the changed files"
    if (Path(root) / ".git").is_dir():
        return reason
    return f"{reason}: the root has no .git folder (a linked worktree, a submodule or a subfolder is not supported)"


def main(argv):
    """Emit the machine-readable report and its policy exit code."""
    args = _arguments(argv)
    limits = {"max_bytes": args.max_bytes, "seconds": args.seconds, "max_workers": args.max_workers}
    limits.update({name: getattr(args, f"allow_{name}") for name in GRANTS})
    changed, removed = list(args.changed), list(args.removed)
    if args.changed_from_git:
        reason = _unlisted(args.root)
        try:
            found = preflight.git_changes(Path(args.root))
        except preflight.TimeLimit as error:
            found, reason = None, str(error)
        if found is None:
            report = _failed_report({"status": verdict.INCOMPLETE, "reasons": [reason]}, changed, reason, limits)
            print(verdict.to_json(report))
            return verdict.exit_code(report["verdict"])
        changed, removed = [*changed, *found[0]], [*removed, *found[1]]
    report = run(args.root, changed, args.tools_root, limits, (removed, args.accept_removed))
    print(verdict.to_json(report))
    return verdict.exit_code(report["verdict"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
