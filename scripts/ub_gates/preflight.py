"""Preflight of the UB gates adapter: a pure decision over collected facts, and its collectors."""

import hashlib
import json
import os
import subprocess
from itertools import chain
from pathlib import Path

# The tool commits the adapter was proven against; a clone at any other commit is not the tool.
PINS = {
    "crapper": "fdd0c01387e4211c74b23c2cdd11c06d90883838",
    "dryer": "ad371d460854b937039410d2c3889a4da94a753a",
    "mutator": "264dc965fa79b60942018143e7e323b517635a69",
}
TOOL_NAMES = tuple(PINS)
PROJECT_MODULES = ("coverage", "pytest")
TIMEOUT = 60
# No identity, hook or signing setting of the user or the machine may reach a git call.
GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
GRAMMAR_DIR = "grammar-home"
GRAMMAR_LOCK = "lock/grammar.lock.json"
TOOL_PYTHON = "envs/ub/bin/python"
# The tool environment as setup_tools writes it; read as plain files before its interpreter is ever launched.
TOOL_ENV = "envs/ub"
SITE_GLOB = "envs/ub/lib/python*/site-packages"
PTH_NAME = "ub-tools.pth"
CUSTOMIZE_MODULES = ("sitecustomize", "usercustomize")
# The exact pins setup_tools installs; the tool environment must hold these distributions and no other.
REQUIREMENTS = Path(__file__).resolve().parents[2] / "tools/lock/requirements.lock"
DIST_INFO = ".dist-info"
ENV_REASONS = {
    "pth": f"tool env: site-packages must hold one .pth, {PTH_NAME}, naming exactly the three tool src folders",
    "no_customize": "tool env: site-packages holds a sitecustomize or usercustomize module",
    "isolated": "tool env: pyvenv.cfg does not set include-system-site-packages = false, or bin/pyvenv.cfg exists",
    "locked": "tool env: installed packages differ from tools/lock/requirements.lock; run the ub-setup skill to repair, and if this reason stays delete envs/ub in the tool folder and run it again",
}
INTERPRETERS = (".venv/bin/python", "venv/bin/python")
MARKER_FILES = ("pytest.ini", "conftest.py")
SETTINGS_FILES = ("pyproject.toml", "setup.cfg", "tox.ini")
# Files that hold no code, so the Python parse check does not apply. A closed list on purpose: any other
# name (a shell or C source, a script without suffix) must still parse, or it would pass with no gate at all.
NON_CODE_SUFFIXES = (".md", ".rst", ".txt", ".toml", ".cfg", ".ini", ".json", ".yaml", ".yml", ".lock")
NON_CODE_NAMES = (".gitignore", "LICENSE")
PARSE_CODE = "import ast, sys; ast.parse(open(sys.argv[1], \"rb\").read())"
# Where a module would load from, found by the import system without running any of its code: the file of a
# module or package, else every folder of a namespace package; nothing when it is not found.
LOCATE_CODE = (
    "import importlib.util, sys; s = importlib.util.find_spec(sys.argv[1]); "
    "print(*([s.origin] if s and s.origin else list(s.submodule_search_locations or []) if s else []), sep=\"\\n\")"
)
# Union of the skip folders of crapper and dryer at their pins: a file under one of them is never scanned.
SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".idea",
        ".venv",
        "venv",
        "node_modules",
        "vendor",
        "target",
        "dist",
        "build",
        "out",
        "coverage",
        ".metrics",
        "testdata",
        "__pycache__",
        ".clj-kondo",
        ".build",
        ".swiftpm",
        "DerivedData",
    }
)

POLICY_REASON = "policy: tests are not allowed to run here"
GRAMMAR_EMPTY_REASON = "grammar: no expected hashes are recorded"
GRAMMAR_MISMATCH = "grammar: {} is missing or differs from its recorded sha256"
INTERPRETER_REASON = "project: no .venv/bin/python or venv/bin/python"
PYTEST_REASON = "project: not a pytest project"


def _when(failed, message):
    """One reason when the fact failed, none otherwise."""
    return [message] if failed else []


def _module_reasons(name, tool):
    """A module found outside its clone src is named with where it resolves; its import was never run.

    Why: a .pth file in the tool environment can point a tool name at any folder, and the import would then
    prove a module that is not the pinned clone. A missing placed fact counts as failed. A module that was
    never looked for (the environment failed its file checks) is reported as not checked, not as missing.
    """
    if tool.get("launched") is False:
        return [f"{name}: module not checked, the tool environment failed its file checks"]
    location = tool.get("location")
    if not tool.get("placed") and location is not None:
        return [f"{name}: module resolves to {location}, outside {name}/src of the tool folder"]
    proven = tool.get("placed") and tool.get("imports")
    return _when(not proven, f"{name}: module does not import with the tool interpreter")


def _tool_reasons(name, tool):
    """Reasons for one tool; a fact that is missing counts as failed."""
    return [
        *_module_reasons(name, tool),
        *_when(tool.get("head") != PINS[name], f"{name}: clone head is not the pinned commit {PINS[name]}"),
        *_when(tool.get("dirty", True), f"{name}: clone is dirty or its state cannot be read"),
    ]


def _tools_reasons(tools):
    return [reason for name in TOOL_NAMES for reason in _tool_reasons(name, tools.get(name, {}))]


def _env_reasons(env):
    """Every tool environment fact must hold; a missing one counts as failed."""
    return [reason for key, reason in ENV_REASONS.items() if not env.get(key)]


def _grammar_reasons(grammar):
    """Every expected file needs the recorded hash; an empty record proves nothing."""
    expected = grammar["expected"]
    if not expected:
        return [GRAMMAR_EMPTY_REASON]
    wrong = sorted(name for name, digest in expected.items() if grammar["actual"].get(name) != digest)
    return list(map(GRAMMAR_MISMATCH.format, wrong))


def _import_reasons(imports):
    missing = [name for name in PROJECT_MODULES if not imports.get(name)]
    return [f"project: interpreter cannot import {name}" for name in missing]


def _project_reasons(facts):
    return [
        *_when(facts["interpreter"] is None, INTERPRETER_REASON),
        *_when(not facts["pytest_project"], PYTEST_REASON),
        *_import_reasons(facts["imports"]),
    ]


def _content_reasons(source):
    path = source["path"]
    if not source["utf8"]:
        return [f"{path}: is not readable UTF-8 text"]
    return _when(not source["parses"], f"{path}: does not parse with the project interpreter")


def _source_reasons(source):
    """A file outside the root gets one reason: nothing else about it was collected."""
    path = source["path"]
    if not source["inside_root"]:
        return [f"{path}: lies outside the project root"]
    skip = source["skip_part"]
    return [*_when(skip is not None, f"{path}: is under skip directory {skip}"), *_content_reasons(source)]


def check(facts):
    """Reasons the run is incomplete, empty when every fact holds; the policy fact decides alone."""
    if not facts["tests_allowed"]:
        return [POLICY_REASON]
    return [
        *_env_reasons(facts.get("tool_env", {})),
        *_tools_reasons(facts["tools"]),
        *_grammar_reasons(facts["grammar"]),
        *_project_reasons(facts),
        *chain.from_iterable(map(_source_reasons, facts["sources"])),
    ]


def _run(command, env=None):
    """Run a command with a time limit; None when it cannot start or runs too long."""
    try:
        # Why: the three callers (_git, module_imports, _parses) check shape and existence of their launch input;
        # list argv, no shell, timeout set. Accepted risk, not removed: the interpreter is the project's own path,
        # so a planted interpreter file in a hostile project is still launched (card UN00T1V6, T6 and T9).
        # ubs:ignore[python.taint.command]
        return subprocess.run(
            command, capture_output=True, text=True, errors="replace", timeout=TIMEOUT, env=env, check=False
        )
    except (subprocess.TimeoutExpired, OSError):
        return None


def _succeeded(result):
    return result is not None and not result.returncode


def _git(folder, *args):
    """Git on exactly this folder: the git directory is named, so a parent repository is never found."""
    git_dir = folder / ".git"
    if not git_dir.is_dir():
        return None
    command = ["git", f"--git-dir={git_dir}", f"--work-tree={folder}", *args]
    return _run(command, {**os.environ, **GIT_ENV})


def clone_head(folder):
    """The commit a clone is at, or None when it is not a repository or git fails."""
    result = _git(folder, "rev-parse", "HEAD")
    return result.stdout.strip() if _succeeded(result) else None


def clone_dirty(folder):
    """True for any change or untracked file, and for a state that cannot be read."""
    result = _git(folder, "status", "--porcelain")
    return not _succeeded(result) or bool(result.stdout.strip())


def changed_files(folder):
    """Paths git reports as added, modified, renamed or untracked, sorted; None when git cannot say.

    Why: the changed set is derived from the working tree, not typed by the caller (card UN00T1V6, T2).
    A deleted file has nothing to check and is left out; a rename names its new path only.
    """
    result = _git(folder, "status", "--porcelain=v1", "-z", "-uall")
    if not _succeeded(result):
        return None
    entries = result.stdout.split("\0")
    paths = set()
    index = 0
    while index < len(entries) and entries[index]:
        status, path = entries[index][:2], entries[index][3:]
        # A rename or copy carries the old path as the next entry; skip it.
        index += 2 if "R" in status or "C" in status else 1
        if "D" not in status:
            paths.add(path)
    return sorted(paths)


def module_imports(interpreter, name):
    """Import in isolation (-I): the working folder and PYTHON variables cannot supply the module."""
    # Both launch inputs are checked first: the name must be one identifier, the interpreter an existing file.
    if not name.isidentifier() or not os.path.isfile(interpreter):
        return False
    # -I ignores Python settings, not inherited credentials: only PATH is passed.
    return _succeeded(_run([interpreter, "-B", "-I", "-c", f"import {name}"], {"PATH": os.defpath}))


def module_locations(interpreter, name):
    """Where the interpreter would load the module from, found with -B -I and no code of the module run.

    None when the module is not found or the launch input is refused; a .pth file of the environment counts.
    """
    if not name.isidentifier() or not os.path.isfile(interpreter):
        return None
    result = _run([interpreter, "-B", "-I", "-c", LOCATE_CODE, name], {"PATH": os.defpath})
    # A module that is not found prints one empty line: no location.
    locations = list(filter(None, result.stdout.splitlines())) if _succeeded(result) else []
    return locations or None


def inside_folder(location, folder):
    """True for an absolute location inside the folder, symlinks resolved on both sides; a relative one is not."""
    path = Path(location)
    return path.is_absolute() and path.resolve().is_relative_to(Path(folder).resolve())


def folder_hashes(folder):
    """sha256 of every file under the folder, keyed by its path relative to the folder."""
    return {
        file.relative_to(folder).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(folder.rglob("*"))
        if file.is_file()
    }


def read_lock(file):
    """The recorded hashes of the lock file; empty when it is missing or not a JSON object."""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def project_interpreter(root):
    """The project interpreter as written, not resolved: a resolved venv python loses its venv."""
    for relative in INTERPRETERS:
        candidate = root / relative
        if candidate.is_file():
            return str(candidate)
    return None


def _has_marker(root):
    return any((root / name).is_file() for name in MARKER_FILES)


def _mentions_pytest(file):
    return file.is_file() and "pytest" in file.read_text(encoding="utf-8", errors="replace")


def pytest_project(root):
    """The rule of crapper (uses_pytest): a marker file, or the word pytest in a settings file."""
    return _has_marker(root) or any(_mentions_pytest(root / name) for name in SETTINGS_FILES)


def skip_part(relative):
    """The first folder of the relative path that is a skip folder, else None; the file name does not count."""
    return next((part for part in relative.parent.parts if part in SKIP_DIRS), None)


def _is_utf8(file):
    try:
        file.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return True


def _parses(interpreter, file):
    # The interpreter must be an existing file and the source a regular file before anything is launched.
    if interpreter is None or not os.path.isfile(interpreter) or not file.is_file():
        return False
    return _succeeded(_run([interpreter, "-B", "-I", "-c", PARSE_CODE, str(file)], {"PATH": os.defpath}))


def _is_non_code(file):
    if file.name == "CMakeLists.txt":  # build code under a text suffix
        return False
    return file.suffix in NON_CODE_SUFFIXES or file.name in NON_CODE_NAMES


def _inside_facts(top, resolved, interpreter):
    utf8 = _is_utf8(resolved)
    return {
        "skip_part": skip_part(resolved.relative_to(top)),
        "utf8": utf8,
        "parses": utf8 and (_is_non_code(resolved) or _parses(interpreter, resolved)),
    }


def source_facts(root, path, interpreter):
    """Facts of one changed file; inside-root is decided first and nothing is read for a file outside."""
    top = root.resolve()
    resolved = (root / path).resolve()
    inside = resolved.is_relative_to(top)
    facts = {"path": path, "inside_root": inside, "skip_part": None, "utf8": False, "parses": False}
    if inside:
        facts.update(_inside_facts(top, resolved, interpreter))
    return facts


def tool_facts(tools_root, name, launch=True):
    """The module is located first; the import runs only for a module inside the clone src (no code runs elsewhere).

    With launch false the tool environment failed its file checks, so its interpreter is never started.
    """
    folder = tools_root / name
    python = str(tools_root / TOOL_PYTHON)
    locations = module_locations(python, name) if launch else None
    placed = locations is not None and all(inside_folder(location, folder / "src") for location in locations)
    return {
        "launched": launch,
        # The location is shown resolved: a symlink inside src that leaves it must show where it lands.
        "location": None if locations is None else ", ".join(str(Path(location).resolve()) for location in locations),
        "placed": placed,
        "imports": placed and module_imports(python, name),
        "head": clone_head(folder),
        "dirty": clone_dirty(folder),
    }


def grammar_facts(tools_root):
    return {
        "expected": read_lock(tools_root / GRAMMAR_LOCK),
        "actual": folder_hashes(tools_root / GRAMMAR_DIR),
    }


def _text(file):
    """The UTF-8 text of a file; empty when it cannot be read."""
    try:
        return file.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def _site_listing(tools_root):
    """The one site-packages folder of the tool environment and its entry names; (None, None) otherwise."""
    found = [folder for folder in tools_root.glob(SITE_GLOB) if folder.is_dir()]
    if len(found) != 1:
        return None, None
    try:
        return found[0], os.listdir(found[0])
    except OSError:
        return None, None


def _pth_path(line):
    """A .pth line as a resolved path; a relative line is never one of the tool folders."""
    path = Path(line)
    return path.resolve() if path.is_absolute() else None


def _pth_holds(site, names, tools_root):
    """Exactly one .pth, the setup_tools one, whose lines are the three tool src folders in order, resolved.

    Why: site runs an import line of any .pth at interpreter start, before find_spec or any import is asked.
    """
    if [name for name in names if name.lower().endswith(".pth")] != [PTH_NAME]:
        return False
    expected = [(tools_root / name / "src").resolve() for name in TOOL_NAMES]
    return [_pth_path(line) for line in _text(site / PTH_NAME).splitlines()] == expected


def _no_customize(names):
    """No sitecustomize or usercustomize module or package: site imports either at interpreter start."""
    return not any(name.split(".")[0].lower() in CUSTOMIZE_MODULES for name in names)


def _isolated(env):
    """pyvenv.cfg sets include-system-site-packages = false, read the way site reads it (the last value wins).

    A bin/pyvenv.cfg would be read by the interpreter first, so its presence fails the fact.
    """
    if (env / "bin" / "pyvenv.cfg").exists():
        return False
    pairs = (line.partition("=") for line in _text(env / "pyvenv.cfg").splitlines())
    values = [value.strip().lower() for key, _, value in pairs if key.strip().lower() == "include-system-site-packages"]
    return values[-1:] == ["false"]


def _normal(name):
    """A distribution name the way the lock and a dist-info folder may each spell it."""
    return name.lower().replace("-", "_").replace(".", "_")


def _lock_pins(lock):
    """(name, version) of every name==version line; hash, comment and option lines start with no letter."""
    pairs = (line.split()[0].partition("==") for line in _text(lock).splitlines() if line[:1].isalnum())
    return {(_normal(name), version) for name, sep, version in pairs if sep}


def packages_locked(site, lock=REQUIREMENTS):
    """The dist-info folders of the site folder name exactly the pins of the lock, name and version.

    Why: an interpreter whose packages are not the pinned ones is not the proven tool environment, and
    no other check reads the installed versions. A lock that cannot be read or holds no pin proves nothing,
    and neither does a site folder that cannot be listed.
    """
    pins = _lock_pins(lock)
    try:
        names = os.listdir(site)
    except OSError:
        return False
    stems = (name[: -len(DIST_INFO)].rpartition("-") for name in names if name.endswith(DIST_INFO))
    return bool(pins) and {(_normal(name), version) for name, _, version in stems} == pins


def tool_env_facts(tools_root):
    """Facts of the tool environment from plain file reads; the tool interpreter is not launched for them."""
    site, names = _site_listing(tools_root)
    return {
        "pth": site is not None and _pth_holds(site, names, tools_root),
        "no_customize": site is not None and _no_customize(names),
        "isolated": _isolated(tools_root / TOOL_ENV),
        "locked": site is not None and packages_locked(site),
    }


def _tools_facts(tools_root, env):
    """The tool interpreter is launched only when every tool environment fact holds."""
    launch = not _env_reasons(env)
    return {name: tool_facts(tools_root, name, launch) for name in TOOL_NAMES}


def tool_env_reasons(tools_root):
    """Why the tool folder is not the proven one: the environment, every tool, then the grammar cache.

    Why: the setup script and the mod report the same verdict the adapter would reach, from the same
    checks, so a folder they accept is never one the adapter later refuses.
    """
    tools_root = Path(tools_root).resolve()
    env = tool_env_facts(tools_root)
    return [
        *_env_reasons(env),
        *_tools_reasons(_tools_facts(tools_root, env)),
        *_grammar_reasons(grammar_facts(tools_root)),
    ]


def _import_facts(interpreter):
    return {name: interpreter is not None and module_imports(interpreter, name) for name in PROJECT_MODULES}


def _sources_facts(root, changed, interpreter):
    return [source_facts(root, path, interpreter) for path in changed]


def collect(root, changed, tools_root, tests_allowed):
    """Build the facts for check; with tests not allowed nothing of the project is touched."""
    if not tests_allowed:
        return {"tests_allowed": False}
    interpreter = project_interpreter(root)
    env = tool_env_facts(tools_root)
    return {
        "tests_allowed": True,
        "tool_env": env,
        "tools": _tools_facts(tools_root, env),
        "grammar": grammar_facts(tools_root),
        "interpreter": interpreter,
        "pytest_project": pytest_project(root),
        "imports": _import_facts(interpreter),
        "sources": _sources_facts(root, changed, interpreter),
    }
