"""What a session took the permissions from in its outbox is set aside, and never stops the run.

A command of a session can make a directory in the outbox, and take the permissions from it or
from the outbox itself. The system moves no directory its owner cannot write into, so setting such
an entry aside failed, and the end of the session was never recorded: a resume stopped at the
same place. The owner's permissions are given back to what is moved, never through a link, and what
still cannot be moved is refused, so the attempt is refused in words. Nothing found this way is
sealed as a record, and what an earlier session left and could not be moved is never taken for a
later session's own.
"""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from writer_rig import run, worktree, write_script

from physgate.series.collect import DISCARDED_DIR, REFUSED_DIR, collect, empty_outbox
from physgate.series.seal import SessionSeries, SetAside

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="no mode keeps the superuser out")

LEFT = "left in the outbox before this session began"


@pytest.fixture
def base(tmp_path: Path) -> Iterator[Path]:
    """A worktree with an outbox; every permission taken in it is given back afterwards."""
    made = worktree(tmp_path)
    (made / ".physgate" / "series").mkdir()
    yield made
    for top in (made, tmp_path / "run"):
        if top.exists():
            os.chmod(top, 0o755)
            # Top down: each folder is opened before its own entries are listed.
            for folder, names, _ in os.walk(top):
                for name in names:
                    if not os.path.islink(os.path.join(folder, name)):
                        os.chmod(os.path.join(folder, name), 0o755)


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    return Path(os.path.realpath(tmp_path)) / "run"


def _outbox(base: Path) -> Path:
    return base / ".physgate" / "series"


def _record(base: Path, record_id: str = "step_nominal") -> Path:
    done = run(write_script(base, record_id=record_id))
    assert done.returncode == 0, done.stderr
    return Path(done.stdout.strip())


def _collect(
    base: Path, run_dir: Path, discarded_before: tuple[SetAside, ...] = ()
) -> SessionSeries:
    try:
        return collect(
            base,
            module_dir="modules/control",
            run_dir=run_dir,
            subtask_id="control-1",
            attempt=1,
            session_id="session-1",
            object_format="sha1",
            discarded_before=discarded_before,
        )
    except OSError as exc:
        raise AssertionError(f"the collector raised instead of refusing: {exc!r}") from None


def _empty(base: Path, run_dir: Path, session: str = "session-1") -> tuple[SetAside, ...]:
    try:
        return empty_outbox(base, run_dir, session)
    except OSError as exc:
        raise AssertionError(f"emptying the outbox raised: {exc!r}") from None


def _refused_place(run_dir: Path) -> Path:
    return run_dir / "series" / REFUSED_DIR / "control-1" / "1" / "session-1"


def _sealed_place(run_dir: Path) -> Path:
    return run_dir / "series" / "control-1" / "1" / "session-1"


def _directory(base: Path, name: str, mode: int) -> Path:
    made = _outbox(base) / name
    made.mkdir()
    (made / "inside.txt").write_text("kept\n")
    made.chmod(mode)
    return made


@pytest.mark.parametrize("mode", [0o555, 0o000, 0o400])
def test_a_directory_without_permissions_is_refused_and_moved_with_what_it_holds(
    base: Path, run_dir: Path, mode: int
) -> None:
    _record(base)
    _directory(base, "d", mode)
    series = _collect(base, run_dir)
    assert [(e.name, e.reason) for e in series.refused] == [
        ("d", "not a record's name (<id>.json, the id in lower case)")
    ]
    assert [r.record_id for r in series.records] == ["step_nominal"], "the others are read as ever"
    assert list(_outbox(base).iterdir()) == []
    assert (_refused_place(run_dir) / "d" / "inside.txt").read_text() == "kept\n"


def test_a_temporary_name_on_such_a_directory_is_discarded_as_ever(
    base: Path, run_dir: Path
) -> None:
    _directory(base, ".x.tmp", 0o555)
    series = _collect(base, run_dir)
    assert [e.name for e in series.discarded] == [".x.tmp"] and series.refused == ()
    assert list(_outbox(base).iterdir()) == []


@pytest.mark.parametrize("mode", [0o000, 0o300, 0o400, 0o500, 0o600])
def test_an_outbox_without_its_permissions_is_refused_whole_and_moved_aside(
    base: Path, run_dir: Path, mode: int
) -> None:
    data = _record(base).read_bytes()
    _outbox(base).chmod(mode)
    series = _collect(base, run_dir)
    assert series.records == () and series.discarded == ()
    (refused,) = series.refused
    assert refused.name == ".physgate/series"
    assert "it was moved aside, not followed" in refused.reason
    assert "link" not in refused.reason, "it is no link"
    assert not os.path.lexists(_outbox(base))
    assert (_refused_place(run_dir) / "series" / "step_nominal.json").read_bytes() == data
    assert not _sealed_place(run_dir).exists()


def test_an_empty_outbox_that_cannot_be_written_holds_nothing_to_refuse(
    base: Path, run_dir: Path
) -> None:
    _outbox(base).chmod(0o555)
    assert _collect(base, run_dir) == SessionSeries()
    assert _empty(base, run_dir) == ()


@pytest.mark.parametrize("mode", [0o000, 0o555])
def test_before_a_session_such_a_directory_and_such_an_outbox_are_moved_aside(
    base: Path, run_dir: Path, mode: int
) -> None:
    _directory(base, "d", mode)
    assert [(e.name, e.reason) for e in _empty(base, run_dir)] == [("d", LEFT)]
    assert (run_dir / "series" / DISCARDED_DIR / "session-1" / "d" / "inside.txt").exists()
    _record(base)
    _outbox(base).chmod(mode)
    (left,) = _empty(base, run_dir, "session-2")
    assert left.name == ".physgate/series" and "it was moved aside" in left.reason
    assert not os.path.lexists(_outbox(base))


def _no_move(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    """The system refuses to move ``names``, as it refuses an entry with an immutable flag."""
    real = os.rename

    def rename(src: Any, dst: Any, **where: Any) -> None:
        if src in names:
            raise PermissionError(errno.EPERM, "Operation not permitted")
        real(src, dst, **where)

    monkeypatch.setattr(os, "rename", rename)


@pytest.mark.parametrize("name", ["d", ".d.tmp"])
def test_an_entry_that_cannot_be_moved_at_all_is_refused_and_said_to_stay(
    base: Path, run_dir: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _directory(base, name, 0o755)
    _no_move(monkeypatch, name)
    series = _collect(base, run_dir)
    assert [e.name for e in series.refused] == [name]
    (refused,) = series.refused
    assert "it stays in the outbox" in refused.reason and "not permitted" in refused.reason
    assert series.discarded == ()


def test_an_entry_the_system_does_not_let_be_looked_at_is_refused(
    base: Path, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An access list can refuse what the outbox's mode allows."""
    _record(base)
    real = os.stat

    def look(path: Any, **where: Any) -> os.stat_result:
        if path == "step_nominal.json":
            raise PermissionError(errno.EACCES, "Permission denied")
        return real(path, **where)

    monkeypatch.setattr(os, "stat", look)
    series = _collect(base, run_dir)
    assert series.records == ()
    assert [e.name for e in series.refused] == ["step_nominal.json"]
    assert "cannot be looked at (Permission denied)" in series.refused[0].reason
    assert "it stays in the outbox" in series.refused[0].reason


def test_a_superseded_record_that_cannot_be_moved_is_refused_not_discarded(
    base: Path, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(base)
    script = base / "modules" / "control" / "sim.py"
    script.write_text(script.read_text() + "# changed\n")
    _no_move(monkeypatch, "step_nominal.json")
    series = _collect(base, run_dir)
    assert series.records == () and series.discarded == ()
    (refused,) = series.refused
    assert "changed after the record was written" in refused.reason
    assert "it stays in the outbox" in refused.reason


def test_a_record_that_cannot_be_taken_out_is_not_sealed_and_leaves_no_copy(
    base: Path, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(base)
    real = os.unlink

    # The outbox is told from the run's folder by its identity, as both removals name the record.
    here = os.stat(_outbox(base))

    def by_identity(path: Any, *, dir_fd: int | None = None) -> None:
        if dir_fd is not None:
            held = os.fstat(dir_fd)
            if (held.st_dev, held.st_ino) == (here.st_dev, here.st_ino):
                raise PermissionError(errno.EPERM, "Operation not permitted")
        real(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", by_identity)
    series = _collect(base, run_dir)
    assert series.records == ()
    (refused,) = series.refused
    assert refused.name == "step_nominal.json"
    assert "could not be taken out of the outbox" in refused.reason
    assert list(_sealed_place(run_dir).iterdir()) == [], "a copy no line names is no record"
    # Tried again, as a resume would, it is refused again and nothing is in the way.
    monkeypatch.undo()
    assert _collect(base, run_dir).refused == ()


def test_what_an_earlier_session_left_and_could_not_be_moved_is_never_the_next_one_s(
    base: Path, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _record(base)
    with monkeypatch.context() as patched:
        _no_move(patched, "step_nominal.json")
        left = _empty(base, run_dir)
    (stayed,) = left
    assert stayed.reason.startswith(LEFT) and "it stays in the outbox" in stayed.reason
    # The entry can be moved by now, and it is a well-formed record: still not this session's.
    _record(base, "second")
    series = _collect(base, run_dir, left)
    assert series.records == ()
    assert [e.name for e in series.refused] == ["second.json", "step_nominal.json"]
    assert all(
        "something an earlier session left could not be moved" in e.reason for e in series.refused
    )
    assert list(_outbox(base).iterdir()) == []


def test_what_stayed_heads_the_list_so_its_bound_never_hides_it(
    base: Path, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(300):
        (_outbox(base) / f"a{n:03}.txt").write_text("x")
    _record(base, "zz_last")
    _no_move(monkeypatch, "zz_last.json")
    left = _empty(base, run_dir)
    assert left[0].name == "zz_last.json"
    assert [e.name for e in _collect(base, run_dir, left).refused] == ["zz_last.json"]


def test_a_physgate_directory_that_cannot_be_opened_is_not_called_a_link(
    base: Path, run_dir: Path
) -> None:
    _record(base)
    (base / ".physgate").chmod(0o000)
    left = _empty(base, run_dir)
    (base / ".physgate").chmod(0o755)
    (stayed,) = left
    assert "nothing was collected or moved" in stayed.reason
    assert "cannot be opened" in stayed.reason and "link" not in stayed.reason
    assert not stayed.reason.startswith(LEFT), "nothing was seen, so nothing is said to be left"
    # The folder opens again in the session, and the earlier record in it is still not its own.
    series = _collect(base, run_dir, left)
    assert series.records == ()
    assert ["could not be looked into" in e.reason for e in series.refused] == [True]


def test_an_outbox_behind_a_link_before_a_session_is_said_not_to_have_been_looked_into(
    base: Path, run_dir: Path, tmp_path: Path
) -> None:
    """The session can put what the link led to in its place, with an earlier record in it."""
    _record(base)
    elsewhere = tmp_path / "elsewhere"
    (base / ".physgate").rename(elsewhere)
    (base / ".physgate").symlink_to(elsewhere, target_is_directory=True)
    left = _empty(base, run_dir)
    (unseen,) = left
    assert unseen.name == ".physgate/series"
    assert unseen.reason.startswith("could not be looked into before this session began")
    assert "is reached through a link" in unseen.reason
    assert (elsewhere / "series" / "step_nominal.json").exists(), "nothing is moved through it"
    (base / ".physgate").unlink()
    elsewhere.rename(base / ".physgate")
    series = _collect(base, run_dir, left)
    assert series.records == ()
    (refused,) = series.refused
    assert refused.name == "step_nominal.json"
    assert refused.reason == (
        "the outbox could not be looked into before this session began, so nothing in it is "
        "known to be this session's"
    )
    # Every entry was taken out, so the next session starts from an empty outbox.
    assert _empty(base, run_dir, "session-2") == ()


def test_an_outbox_whose_folder_cannot_be_written_stays_and_is_refused(
    base: Path, run_dir: Path
) -> None:
    _record(base)
    _outbox(base).chmod(0o000)
    (base / ".physgate").chmod(0o555)
    (refused,) = _collect(base, run_dir).refused
    assert "it stays where it is" in refused.reason
    assert _outbox(base).exists()


def test_an_outbox_that_stayed_whole_before_a_session_is_never_that_session_s(
    base: Path, run_dir: Path
) -> None:
    _record(base)
    _outbox(base).chmod(0o000)
    (base / ".physgate").chmod(0o555)
    left = _empty(base, run_dir)
    assert [e.reason.startswith(f"{LEFT}, and it could not be moved") for e in left] == [True]
    # The session gives the permissions back, and what the outbox holds is still not its own.
    (base / ".physgate").chmod(0o755)
    _outbox(base).chmod(0o755)
    series = _collect(base, run_dir, left)
    assert series.records == ()
    assert [e.name for e in series.refused] == ["step_nominal.json"]


@pytest.mark.parametrize("taken_by", [_collect, _empty])
def test_permissions_are_given_back_to_the_entry_itself_never_through_a_link(
    base: Path,
    run_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    taken_by: Callable[[Path, Path], Any],
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    elsewhere.chmod(0o555)
    (_outbox(base) / "d").symlink_to(elsewhere, target_is_directory=True)
    _no_move(monkeypatch, "d")
    taken_by(base, run_dir)
    assert stat.S_IMODE(elsewhere.stat().st_mode) == 0o555


@pytest.mark.parametrize("taken_by", [_collect, _empty])
def test_a_file_with_a_second_name_outside_keeps_its_permissions(
    base: Path, run_dir: Path, tmp_path: Path, taken_by: Callable[[Path, Path], Any]
) -> None:
    """Permissions are given back to a directory only: a file's mode is every name's of it."""
    outside = tmp_path / "read_only.json"
    outside.write_text("{}")
    outside.chmod(0o400)
    os.link(outside, _outbox(base) / "read_only.json")
    taken_by(base, run_dir)
    assert list(_outbox(base).iterdir()) == [], "it is moved aside all the same"
    assert stat.S_IMODE(outside.stat().st_mode) == 0o400


def test_a_run_folder_that_cannot_be_written_is_the_harness_s_fault_and_still_raises(
    base: Path, run_dir: Path
) -> None:
    _directory(base, "d", 0o755)
    _refused_place(run_dir).mkdir(parents=True)
    _refused_place(run_dir).chmod(0o555)
    with pytest.raises(AssertionError, match="PermissionError"):
        _collect(base, run_dir)
    assert (_outbox(base) / "d").exists()
