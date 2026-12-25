import os
from pathlib import Path

import pytest

from scripts.ub_gates.manifest import DriftError, Seal, checkpoint, expected, observe


def _write(root: Path, name: str, text: str, mode: int = 0o644) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def test_matching_materialized_files_and_links(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(src, "pkg/run.sh", "echo ok", 0o755)
    src.mkdir(exist_ok=True)
    (src / "pkg").mkdir(exist_ok=True)
    os.symlink("../nowhere", src / "pkg/venv-link")

    for name in ("pkg/data.txt", "pkg/run.sh", "pkg/venv-link"):
        target = dst / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith("venv-link"):
            os.symlink("virtualenv", target)
        else:
            _write(dst, name, (src / name).read_text(encoding="utf-8"))
            target.chmod((src / name).stat().st_mode)

    plan = expected(
        src,
        ["pkg/data.txt", "pkg/run.sh"],
        1_000,
        links={"pkg/venv-link": "virtualenv"},
    )
    assert plan["pkg"] == ("dir", None)
    assert plan["pkg/venv-link"] == ("symlink", "virtualenv")
    assert "pkg/run.sh" in plan and "pkg/data.txt" in plan
    assert observe(dst, 1_000) == plan


def test_unplanned_additions_and_changes_diverge(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "a.txt", "one")
    _write(dst, "a.txt", "one")
    assert expected(src, ["a.txt"], 100) == observe(dst, 100)

    _write(dst, "extra.txt", "added")
    assert expected(src, ["a.txt"], 100) != observe(dst, 100)

    _write(dst, "extra.txt", "added", 0o755)
    observed = observe(dst, 100)
    assert observed["extra.txt"][0] == "file"
    assert len(observed["extra.txt"]) == 2




    os.symlink("target-dir", dst / "linked")
    (dst / "newdir" / "deep").mkdir(parents=True)
    _write(dst, "newdir/deep/leaf.txt", "leaf")
    with_dirs = observe(dst, 100)
    assert with_dirs["linked"] == ("symlink", "target-dir")
    assert with_dirs["newdir"] == ("dir", None)
    assert with_dirs["newdir/deep"] == ("dir", None)
    assert with_dirs["newdir/deep/leaf.txt"][0] == "file"

    _write(dst, "a.txt", "two")
    changed = observe(dst, 100)
    assert changed["a.txt"][1][0] != expected(src, ["a.txt"], 100)["a.txt"][1][0]


def test_symlink_ancestor_rejected(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    _write(tmp_path, "elsewhere/pkg/x.txt", "x")
    os.symlink(tmp_path / "elsewhere", real / "pkg")

    with pytest.raises(ValueError, match="not a directory"):
        expected(real, ["pkg/x.txt"], 100)


def test_invalid_plans_rejected(tmp_path: Path) -> None:
    _write(tmp_path, "a.txt", "x")
    for names in (
        ["../escape.txt"],
        ["a.txt", "a.txt"],
        ["a.txt", "a.txt/below.txt"],
    ):
        with pytest.raises(ValueError):
            expected(tmp_path, names, 100)
    with pytest.raises(ValueError):
        expected(tmp_path, ["a.txt"], 100, links={"a.txt": "text"})


def test_byte_bound_fails_closed(tmp_path: Path) -> None:
    _write(tmp_path, "exact.txt", "abcd")
    assert observe(tmp_path, 4)["exact.txt"][0] == "file"
    with pytest.raises(ValueError, match="byte limit"):
        observe(tmp_path, 3)

    cumulative = tmp_path / "cumulative"
    _write(cumulative, "a.txt", "abc")
    _write(cumulative, "b.txt", "abc")
    assert observe(cumulative, 6)["b.txt"][0] == "file"
    # Per-file accounting would pass this; the snapshot cap is cumulative.
    with pytest.raises(ValueError, match="byte limit"):
        observe(cumulative, 5)


def test_special_files_rejected(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "fifo")
    with pytest.raises(ValueError, match="unsupported"):
        observe(tmp_path, 100)
    with pytest.raises(ValueError, match="unsupported"):
        expected(tmp_path, ["fifo"], 100)



def test_checkpoint_admits_declared_additions_and_keeps_seal(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    sealed = expected(src, ["pkg/data.txt"], 100)
    before = dict(sealed)

    _write(dst, "out/result.txt", "ok")
    (dst / "empty").mkdir()
    observed = checkpoint(
        dst,
        100,
        sealed,
        allowed_files=("out/result.txt",),
        allowed_dirs=("empty",),
    )
    assert observed["pkg/data.txt"] == sealed["pkg/data.txt"]
    assert observed["out/result.txt"][0] == "file"
    assert observed["out"] == ("dir", None)
    assert observed["empty"] == ("dir", None)
    assert sealed == before


def test_checkpoint_rejects_sealed_changes_and_names_first(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "a.txt", "one")
    _write(src, "b.txt", "two")
    sealed = expected(src, ["a.txt", "b.txt"], 100)
    _write(dst, "a.txt", "one")
    _write(dst, "b.txt", "two")
    assert checkpoint(dst, 100, sealed)["a.txt"][0] == "file"

    _write(dst, "b.txt", "changed")
    with pytest.raises(ValueError, match="b.txt"):
        checkpoint(dst, 100, sealed)

    _write(dst, "a.txt", "changed")
    with pytest.raises(ValueError) as excinfo:
        checkpoint(dst, 100, sealed)
    assert "a.txt" in str(excinfo.value) and "b.txt" not in str(excinfo.value)

    (dst / "a.txt").unlink()
    _write(dst, "b.txt", "two")
    with pytest.raises(ValueError, match="a.txt"):
        checkpoint(dst, 100, sealed)


def test_checkpoint_rejects_sibling_in_admitted_directory(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    sealed = expected(src, ["pkg/data.txt"], 100)
    _write(dst, "out/result.txt", "ok")
    _write(dst, "out/other.txt", "no")
    with pytest.raises(ValueError, match="out/other.txt"):
        checkpoint(dst, 100, sealed, allowed_files=("out/result.txt",))


def test_checkpoint_rejects_symlink_at_allowed_leaf(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    sealed = expected(src, ["pkg/data.txt"], 100)
    (dst / "out").mkdir()
    os.symlink("result.txt", dst / "out/link")
    with pytest.raises(ValueError, match="out/link"):
        checkpoint(dst, 100, sealed, allowed_files=("out/link",))


def test_checkpoint_allowed_directory_admits_no_children(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    sealed = expected(src, ["pkg/data.txt"], 100)
    (dst / "empty").mkdir()
    assert checkpoint(dst, 100, sealed, allowed_dirs=("empty",))["empty"] == ("dir", None)

    _write(dst, "empty/child.txt", "x")
    with pytest.raises(ValueError, match="empty/child.txt"):
        checkpoint(dst, 100, sealed, allowed_dirs=("empty",))

    (dst / "empty/child.txt").unlink()
    (dst / "empty").rmdir()
    _write(dst, "empty", "not a directory")
    with pytest.raises(ValueError, match="declared manifest directory is not a directory"):
        checkpoint(dst, 100, sealed, allowed_dirs=("empty",))


def test_checkpoint_absent_optional_file_admits_no_parent(tmp_path: Path) -> None:
    # An optional declared output that never materialized must not authorize its
    # orphan parent: only an OBSERVED declared file can admit its ancestors.
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    sealed = expected(src, ["pkg/data.txt"], 100)
    (dst / "out").mkdir()
    with pytest.raises(ValueError, match="undeclared manifest directory: out"):
        checkpoint(dst, 100, sealed, allowed_files=("out/result.txt",))

    _write(dst, "out/result.txt", "ok")
    assert checkpoint(dst, 100, sealed, allowed_files=("out/result.txt",))["out"] == ("dir", None)

def test_seal_check_and_read_admitted_output(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    seal = Seal(dst, 100, expected(src, ["pkg/data.txt"], 100))

    assert seal.before(allowed_files=("out/result.txt",)) is None
    _write(dst, "out/result.txt", "ok")
    assert seal.check(allowed_files=("out/result.txt",)) is None
    assert seal.read_bytes("out/result.txt") == b"ok"
    assert seal.read_bytes("pkg/data.txt") == b"same"

    _write(dst, "out/result.txt", "rewritten")
    with pytest.raises(DriftError, match="out/result.txt"):
        seal.read_bytes("out/result.txt")
    # Restoring the original bytes must not clear the latched drift.
    _write(dst, "out/result.txt", "ok")
    with pytest.raises(DriftError):
        seal.read_bytes("out/result.txt")
    with pytest.raises(DriftError):
        seal.check()


def test_read_bytes_rejects_symlinked_root(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    elsewhere = tmp_path / "elsewhere"
    _write(copy, "data.txt", "sealed")
    seal = Seal(copy, 100, expected(copy, ["data.txt"], 100))
    copy.rename(elsewhere)
    copy.symlink_to(elsewhere, target_is_directory=True)

    # The root itself is now a link, which the ancestor loop never visits.
    with pytest.raises(DriftError, match="manifest ancestor is not a directory"):
        seal.read_bytes("data.txt")

    # Restoring the real directory must not clear the latched first drift.
    copy.unlink()
    elsewhere.rename(copy)
    with pytest.raises(DriftError, match="manifest ancestor is not a directory"):
        seal.read_bytes("data.txt")


def test_seal_before_rejects_preexisting_and_unlisted(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    _write(src, "pkg/data.txt", "same")
    _write(dst, "pkg/data.txt", "same")
    sealed = expected(src, ["pkg/data.txt"], 100)

    # check() sees the whole tree, so a stray parent directory is the first
    # name it can report; the drift is still latched permanently.
    _write(dst, "out/result.txt", "pre")
    preexisting = Seal(dst, 100, sealed)
    with pytest.raises(DriftError, match="undeclared manifest directory: out"):
        preexisting.before(allowed_files=("out/result.txt",))
    with pytest.raises(DriftError):
        preexisting.check()
    (dst / "out/result.txt").unlink()
    (dst / "out").rmdir()

    # Declaring an already sealed path is refused even when nothing changed:
    # the trust boundary must precede the work that would touch it.
    sealed_output = Seal(dst, 100, sealed)
    with pytest.raises(DriftError, match="already sealed"):
        sealed_output.before(allowed_files=("pkg/data.txt",))
    with pytest.raises(DriftError):
        sealed_output.before()

    # An unlisted addition is rejected and stays latched after it is removed.
    unlisted = Seal(dst, 100, sealed)
    _write(dst, "out/stray.txt", "no")
    with pytest.raises(DriftError, match="undeclared manifest directory: out"):
        unlisted.before(allowed_files=("out/result.txt",))
    (dst / "out/stray.txt").unlink()
    (dst / "out").rmdir()
    with pytest.raises(DriftError):
        unlisted.before(allowed_files=("out/result.txt",))
    with pytest.raises(DriftError):
        unlisted.check()


def test_entry_limit_refuses_the_first_entry_past_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("scripts.ub_gates.manifest._ENTRY_LIMIT", 1)
    _write(tmp_path, "a.txt", "x")
    _write(tmp_path, "b.txt", "x")
    with pytest.raises(ValueError, match="entry limit"):
        observe(tmp_path, 100)


def test_zero_byte_budget_is_accepted(tmp_path: Path) -> None:
    assert expected(tmp_path, [], 0) == {}
    assert observe(tmp_path, 0) == {}


def test_empty_link_text_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="invalid manifest link text"):
        expected(tmp_path, [], 100, links={"link": ""})


def test_checkpoint_observed_directory_admits_its_parent(tmp_path: Path) -> None:
    (tmp_path / "out/sub").mkdir(parents=True)
    assert checkpoint(tmp_path, 100, {}, allowed_dirs=("out/sub",))["out"] == ("dir", None)


def test_read_bytes_rejects_symlinked_deep_ancestor(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    _write(copy, "a/b/data.txt", "sealed")
    seal = Seal(copy, 100, expected(copy, ["a/b/data.txt"], 100))
    (copy / "a/b").rename(tmp_path / "elsewhere")
    (copy / "a/b").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    with pytest.raises(DriftError, match="manifest ancestor is not a directory"):
        seal.read_bytes("a/b/data.txt")


def test_read_bytes_admits_a_file_of_exactly_the_limit(tmp_path: Path) -> None:
    _write(tmp_path, "data.txt", "abcd")
    seal = Seal(tmp_path, 4, expected(tmp_path, ["data.txt"], 4))
    assert seal.read_bytes("data.txt") == b"abcd"


def test_read_bytes_names_an_unsealed_path(tmp_path: Path) -> None:
    seal = Seal(tmp_path, 100, {})
    with pytest.raises(DriftError, match="sealed manifest has no regular file: absent.txt"):
        seal.read_bytes("absent.txt")


KEPT = (".metrics", "target")


def _sealed_copy(tmp_path: Path) -> tuple[Path, Seal]:
    """A copy with one file in a folder and a link to a folder outside, like the one to the virtualenv."""
    copy, outside = tmp_path / "copy", tmp_path / "outside"
    _write(copy, "pkg/data.txt", "same")
    _write(outside, "live.txt", "live")
    os.symlink(outside, copy / ".venv")
    sealed = expected(copy, ["pkg/data.txt"], 1000, links={".venv": str(outside)})
    return copy, Seal(copy, 1000, sealed)


def test_drop_new_removes_what_the_tests_left_and_nothing_else(tmp_path: Path) -> None:
    copy, seal = _sealed_copy(tmp_path)
    _write(copy, ".coverage", "new")
    _write(copy, "pkg/report.txt", "new")
    _write(copy, ".hypothesis/a/b.txt", "new")
    os.symlink(tmp_path / "outside", copy / "pkg/out-link")
    os.symlink("nowhere", copy / "dangling")
    os.mkfifo(copy / "pipe")
    seal.drop_new(KEPT)
    seal.check()
    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*")) == [".venv", "pkg", "pkg/data.txt"]
    assert (tmp_path / "outside/live.txt").read_text(encoding="utf-8") == "live"


@pytest.mark.parametrize("name", [".metrics/mutate/x.edn", "target/x.txt", "pkg/target/x.txt", "pkg/.metrics/x.edn"])
def test_drop_new_keeps_the_folders_of_tool_results_at_any_depth(tmp_path: Path, name: str) -> None:
    copy, seal = _sealed_copy(tmp_path)
    _write(copy, name, "stray")
    seal.drop_new(KEPT)
    assert (copy / name).read_text(encoding="utf-8") == "stray"
    with pytest.raises(DriftError, match="undeclared manifest"):
        seal.check()


def test_drop_new_leaves_a_changed_or_missing_file_to_the_check(tmp_path: Path) -> None:
    copy, seal = _sealed_copy(tmp_path)
    _write(copy, "pkg/data.txt", "changed")
    seal.drop_new(KEPT)
    assert (copy / "pkg/data.txt").read_text(encoding="utf-8") == "changed"
    with pytest.raises(DriftError, match="changed or missing: pkg/data.txt"):
        seal.check()


def test_drop_new_does_not_follow_a_sealed_folder_that_became_a_link(tmp_path: Path) -> None:
    copy, seal = _sealed_copy(tmp_path)
    (copy / "pkg").rename(tmp_path / "moved")
    os.symlink(tmp_path / "outside", copy / "pkg")
    seal.drop_new(KEPT)
    assert (tmp_path / "outside/live.txt").read_text(encoding="utf-8") == "live"
    with pytest.raises(DriftError, match="changed or missing: pkg"):
        seal.check()

def test_drop_new_does_not_follow_a_copy_that_became_a_link(tmp_path: Path) -> None:
    copy, seal = _sealed_copy(tmp_path)
    copy.rename(tmp_path / "moved")
    os.symlink(tmp_path / "outside", copy)
    seal.drop_new(KEPT)
    assert (tmp_path / "outside/live.txt").read_text(encoding="utf-8") == "live"
    with pytest.raises(DriftError):
        seal.check()

def test_drop_new_removes_a_read_only_folder(tmp_path: Path) -> None:
    copy, seal = _sealed_copy(tmp_path)
    _write(copy, "new/deep/stuck.txt", "x")
    (copy / "new/deep").chmod(0o000)
    (copy / "new").chmod(0o500)
    seal.drop_new(KEPT)
    seal.check()
    assert not (copy / "new").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
@pytest.mark.parametrize("name, mode, reason", [
    ("pkg", 0o300, "Permission denied"),
    ("pkg", 0o500, "undeclared manifest entry: pkg/stuck.txt"),
    ("pkg", 0o000, "Permission denied"),
])
def test_drop_new_leaves_what_it_cannot_remove_to_the_check(tmp_path: Path, name: str, mode: int, reason: str) -> None:
    copy, seal = _sealed_copy(tmp_path)
    _write(copy, f"{name}/stuck.txt", "x")
    (copy / name).chmod(mode)
    try:
        seal.drop_new(KEPT)
        with pytest.raises(DriftError, match=reason):
            seal.check()
    finally:
        (copy / name).chmod(0o700)
