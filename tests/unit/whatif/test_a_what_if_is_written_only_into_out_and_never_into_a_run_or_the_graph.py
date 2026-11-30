"""A what-if is written only into ``--out``, and never into a run or the design-state graph.

The command writes one file. A directory that is a run directory, lies in one, lies in a
worktree a run's sessions work in or in a design-state store is refused, as is a directory
that is a link or not a directory, before the record is read. The source record is only read.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import what_if_rig as rig

from physgate.state.store import Store
from physgate.whatif import cli
from physgate.whatif.exceptions import NOT_A_PLACE_TO_WRITE, WhatIfRefusedError
from physgate.whatif.place import require_place


def _files(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def _run(path: Path, digest: str, out: Path) -> int:
    return cli.main(["run", str(path), "--sha256", digest, "--set", "step=2", "--out", str(out)])


def test_one_file_is_written_into_out_and_the_source_is_only_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    before = _files(tmp_path)
    out = tmp_path / "made" / "here"
    assert _run(path, digest, out) == cli.EXIT_WRITTEN
    after = _files(tmp_path)
    new = sorted(set(after) - set(before))
    assert len(new) == 1
    assert new[0].startswith("made/here/lag_step.")
    assert new[0].endswith(".whatif.json")
    assert {name: after[name] for name in before} == before
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    assert path.stat().st_nlink == 1
    capsys.readouterr()


def _run_directory(root: Path) -> Path:
    run = root / "run-7"
    (run / "series").mkdir(parents=True)
    (run / "events.jsonl").write_text("")
    return run


def _worktree(root: Path) -> Path:
    worktree = root / "worktree"
    (worktree / ".physgate" / "lib").mkdir(parents=True)
    return worktree


def _store(root: Path) -> Path:
    # Made by the store's own opening, so the rule is held to what a store really holds.
    store = Store(root / "store")
    assert sorted(p.name for p in store.root.iterdir()) == ["journal.jsonl", "nodes"]
    return store.root


@pytest.mark.parametrize(
    ("place", "below", "said"),
    [
        (_run_directory, "", "is a run directory"),
        (_run_directory, "series", "lies in a run directory"),
        (_run_directory, "what-ifs/new/deeper", "lies in a run directory"),
        (_worktree, "", "is a worktree of a run"),
        (_worktree, "modules/control", "lies in a worktree of a run"),
        (_worktree, ".physgate/series", "lies in a worktree of a run"),
        (_store, "", "is a design-state store"),
        (_store, "nodes", "lies in a design-state store"),
    ],
)
def test_a_run_a_run_s_worktree_and_the_graph_are_never_written_into(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], place: object, below: str, said: str
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    assert callable(place)
    root = place(tmp_path)
    out = root / below if below else root
    before = _files(tmp_path)
    assert _run(path, digest, out) == cli.EXIT_REFUSED
    told = json.loads(capsys.readouterr().err)
    assert told["kind"] == NOT_A_PLACE_TO_WRITE
    assert said in told["error"]
    assert "never written there" in told["error"]
    assert _files(tmp_path) == before
    assert out.exists() == (below in ("", "series", "nodes"))


def test_a_directory_with_only_one_of_a_store_s_two_marks_is_written_into(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    plain = tmp_path / "plain"
    (plain / "nodes").mkdir(parents=True)
    other = tmp_path / "other"
    other.mkdir()
    (other / "journal.jsonl").write_text("")
    assert _run(path, digest, plain / "nodes") == cli.EXIT_WRITTEN
    assert _run(path, digest, other / "out") == cli.EXIT_WRITTEN
    capsys.readouterr()


def test_out_that_is_a_link_or_not_a_directory_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    a_file = tmp_path / "a-file"
    a_file.write_text("kept")
    for out, said in ((link, "is a symbolic link"), (a_file, "is not a directory")):
        assert _run(path, digest, out) == cli.EXIT_REFUSED
        told = json.loads(capsys.readouterr().err)
        assert told["kind"] == NOT_A_PLACE_TO_WRITE
        assert said in told["error"]
    assert list(real.iterdir()) == []
    assert a_file.read_text() == "kept"


def test_a_link_into_a_run_at_the_file_s_own_name_is_not_written_through(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    assert _run(path, digest, tmp_path / "first") == cli.EXIT_WRITTEN
    (written,) = (tmp_path / "first").iterdir()
    run = _run_directory(tmp_path)
    target = run / "series" / "planted.json"
    target.write_text("the run's own")
    out = tmp_path / "second"
    out.mkdir()
    (out / written.name).symlink_to(target)
    capsys.readouterr()
    assert _run(path, digest, out) == cli.EXIT_REFUSED
    told = json.loads(capsys.readouterr().err)
    assert told["kind"] == NOT_A_PLACE_TO_WRITE
    assert "is a symbolic link" in told["error"]
    assert target.read_text() == "the run's own"
    (out / written.name).unlink()
    (out / written.name).mkdir()
    assert _run(path, digest, out) == cli.EXIT_REFUSED
    assert "is not a regular file" in json.loads(capsys.readouterr().err)["error"]


def test_the_place_is_judged_before_the_record_is_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = _run_directory(tmp_path)
    code = _run(tmp_path / "no-such-record.json", "0" * 64, run / "series")
    assert code == cli.EXIT_REFUSED
    assert json.loads(capsys.readouterr().err)["kind"] == NOT_A_PLACE_TO_WRITE


def test_no_temporary_file_is_left_beside_the_what_if(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, digest = rig.sealed_lag(tmp_path)
    out = tmp_path / "out"
    assert _run(path, digest, out) == cli.EXIT_WRITTEN
    assert _run(path, digest, out) == cli.EXIT_WRITTEN
    assert [p.name.endswith(".whatif.json") for p in out.iterdir()] == [True]
    capsys.readouterr()


def test_the_place_rule_names_the_real_directory(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert require_place(out) == Path(tmp_path.resolve()) / "out"
    assert not out.exists()
    with pytest.raises(WhatIfRefusedError):
        require_place(_run_directory(tmp_path) / "x", "a.whatif.json")
