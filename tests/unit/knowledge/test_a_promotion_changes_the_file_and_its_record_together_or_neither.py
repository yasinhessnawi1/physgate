"""A promotion changes the library file and writes its line in the record, or does neither.

The record is what every later reader holds the library to: a law whose row has no line stops the
gate, a rubric with no line is refused, and a skill changed with no line has nobody's name on it.
So a promotion that cannot write its line leaves the file as it was, a promotion that cannot
write the file leaves no line, and a person told ``refused`` is told the truth.

Each case works in a library of its own under a temporary directory, through the write that
follows the terminal check: a skill added to one that is there, a standards file made new, a law
card, and a law's move to ``block``.
"""

from __future__ import annotations

import datetime
import errno
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from law_cards import FIRST, SECOND, Library, card_row, card_text, clearance_text, library

from physgate.gate.laws import load_laws
from physgate.knowledge import law_promotion, staging
from physgate.knowledge import promote as promotion
from physgate.knowledge.promote import PromotionError

ON = datetime.date(2026, 11, 6)
EARLIER = '{"candidate_id": "earlier", "kind": "skill"}\n'
SKILL = b"# Skill\n\nA promoted pattern.\n"


@dataclass(frozen=True)
class Case:
    """One promotion about to be made: what it writes to, what it takes from, and the call."""

    found: Library
    destination: Path
    staged: Path
    promote: Callable[[], Path]

    def held(self) -> tuple[bytes | None, bytes | None]:
        """What the library file and the record hold now."""
        record = self.found.promotions
        return (
            self.destination.read_bytes() if self.destination.exists() else None,
            record.read_bytes() if record.exists() else None,
        )

    def left_over(self) -> list[str]:
        """Files beside the destination that a promotion made and did not clear."""
        return [p.name for p in self.destination.parent.iterdir() if "promoting" in p.name]


def _where(found: Library) -> dict[str, Any]:
    """Where a promotion reads and writes, for ``found``."""
    return dict(found.kwargs())


def _text(found: Library, kind: staging.Kind, domain: str) -> Case:
    staged = staging.append(kind, "A lesson.\n", "e-1", domain=domain, staging_root=found.staging)
    name = "standards.md" if kind == "standards" else "skill.md"

    def call() -> Path:
        return promotion._apply(
            staged.stem,
            by="a person",
            rubric_staging_root=found.knowledge / "reviewers" / "staging",
            **_where(found),
        )

    return Case(found, found.knowledge / domain / name, staged, call)


def _law(found: Library, candidate_id: str = FIRST, law_id: str = "electrical_power") -> Case:
    staged = found.stage(candidate_id, card_text(card_row(law_id)))

    def call() -> Path:
        return law_promotion._apply_law(candidate_id, by="a person", on=ON, **_where(found))

    return Case(found, found.table, staged, call)


def _block(found: Library) -> Case:
    _law(found).promote()
    staged = found.stage_clearance("electrical_power", clearance_text())

    def call() -> Path:
        return law_promotion._apply_block("electrical_power", by="a person", on=ON, **_where(found))

    return Case(found, found.table, staged, call)


KINDS = ("skill", "standards", "law", "block")


def _case(tmp_path: Path, kind: str) -> Case:
    found = library(tmp_path)
    found.promotions.write_text(EARLIER)
    (found.knowledge / "control").mkdir()
    (found.knowledge / "control" / "skill.md").write_bytes(SKILL)
    if kind == "skill":
        return _text(found, "skill", "control")
    if kind == "standards":
        return _text(found, "standards", "control")
    return _law(found) if kind == "law" else _block(found)


def _attempt(case: Case) -> BaseException | None:
    """What the promotion raised, whatever it was: what is on disk afterwards is what counts."""
    try:
        case.promote()
    except Exception as exc:  # noqa: BLE001
        return exc
    return None


def _is(fd: int, path: Path) -> bool:
    try:
        there, held = path.stat(), os.fstat(fd)
    except OSError:
        return False
    return (there.st_dev, there.st_ino) == (held.st_dev, held.st_ino)


def _full_disk_at_the_record(monkeypatch: pytest.MonkeyPatch, record: Path) -> None:
    real = os.fsync

    def fsync(fd: int) -> None:
        # Once: the record is synced again when the line is taken back.
        if _is(fd, record):
            monkeypatch.setattr(os, "fsync", real)
            raise OSError(errno.ENOSPC, "No space left on device")
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)


@pytest.mark.parametrize("kind", KINDS)
def test_a_promotion_writes_its_file_one_line_and_leaves_nothing_else(
    tmp_path: Path, kind: str
) -> None:
    case = _case(tmp_path, kind)
    file, record = case.held()
    assert record is not None
    assert case.promote() == case.destination
    now, after = case.held()
    assert now != file and now is not None
    assert after is not None and after.startswith(record)
    (line,) = after[len(record) :].decode().splitlines()
    assert json.loads(line)["destination"] == str(case.destination)
    assert not case.staged.exists() and case.left_over() == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("record", ["read only", "a link", "a directory", "a pipe"])
def test_a_record_that_cannot_be_written_refuses_with_nothing_changed(
    tmp_path: Path, request: pytest.FixtureRequest, kind: str, record: str
) -> None:
    case = _case(tmp_path, kind)
    path = case.found.promotions
    held = path.read_bytes()
    elsewhere = tmp_path / "elsewhere.jsonl"
    if record == "read only":
        path.chmod(0o444)
    elif record == "a link":
        elsewhere.write_bytes(held)
        path.unlink()
        path.symlink_to(elsewhere)
    elif kind == "block":
        pytest.skip("a law at warn needs its line, so the table does not load without a record")
    else:
        path.unlink()
        if record == "a directory":
            path.mkdir()
        else:
            os.mkfifo(path)
            # With a reader, so that opening it to write would go through.
            reader = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            request.addfinalizer(lambda: os.close(reader))
    before = case.destination.read_bytes() if case.destination.exists() else None
    raised = _attempt(case)
    after = case.destination.read_bytes() if case.destination.exists() else None
    assert after == before, "the library file was changed though its line could not be written"
    assert isinstance(raised, PromotionError), raised
    assert case.staged.exists() and case.left_over() == []
    if record == "a link":
        assert elsewhere.read_bytes() == held, "the line was written through the link"


@pytest.mark.parametrize("kind", KINDS)
def test_a_disk_that_fills_at_the_record_changes_neither_and_the_same_promotion_then_goes_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    case = _case(tmp_path, kind)
    before = case.held()
    with monkeypatch.context() as patch:
        _full_disk_at_the_record(patch, case.found.promotions)
        raised = _attempt(case)
    assert raised is not None
    assert case.held() == before, "the file or the record was changed by a promotion that failed"
    assert isinstance(raised, PromotionError) and "nothing was changed" in str(raised)
    assert case.staged.exists() and case.left_over() == []
    case.promote()
    file, record = case.held()
    assert file is not None and record is not None and before[1] is not None
    assert len(record.splitlines()) == len(before[1].splitlines()) + 1
    if kind == "skill":
        assert file.count(b"A lesson.") == 1, "the text was added twice"


@pytest.mark.parametrize("kind", KINDS)
def test_half_a_line_is_taken_out_of_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    case = _case(tmp_path, kind)
    before = case.held()
    real = os.write

    def write(fd: int, data: Any) -> int:  # noqa: ANN401
        if not _is(fd, case.found.promotions):
            return real(fd, data)
        if len(data) < 60:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(fd, data[:40])

    monkeypatch.setattr(os, "write", write)
    raised = _attempt(case)
    assert isinstance(raised, PromotionError)
    assert case.held() == before, "a part of a line was left, which no reader can read"
    assert case.left_over() == []


@pytest.mark.parametrize("kind", KINDS)
def test_a_file_that_cannot_be_put_in_place_leaves_no_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    case = _case(tmp_path, kind)
    before = case.held()

    def replace(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "replace", replace)
    raised = _attempt(case)
    assert case.held() == before, "the record names a promotion that was not made"
    assert isinstance(raised, PromotionError) and "nothing was changed" in str(raised)
    assert case.staged.exists() and case.left_over() == []


def test_a_stop_signal_before_the_file_is_in_place_takes_the_line_back_and_one_after_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.replace
    case = _case(tmp_path, "skill")
    before = case.held()

    def stopped_before(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", stopped_before)
    with pytest.raises(KeyboardInterrupt):
        case.promote()
    assert case.held() == before and case.left_over() == []

    def stopped_after(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        real(*args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "replace", stopped_after)
    with pytest.raises(KeyboardInterrupt):
        case.promote()
    file, record = case.held()
    assert file is not None and b"A lesson." in file
    assert record is not None and case.staged.stem in record.decode(), "a change with no line"


def test_a_record_that_was_not_there_is_not_left_empty_by_a_promotion_that_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = _case(tmp_path, "skill")
    case.found.promotions.unlink()
    before = case.held()
    with monkeypatch.context() as patch:
        _full_disk_at_the_record(patch, case.found.promotions)
        assert _attempt(case) is not None
    assert case.held() == before
    case.promote()
    assert len(case.found.lines()) == 1


@pytest.mark.parametrize("why", ["it cannot be cut", "another line follows"])
def test_a_line_that_cannot_be_taken_back_is_said_and_never_called_nothing_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    case = _case(tmp_path, "skill")
    before = case.held()
    another = '{"candidate_id": "another", "kind": "skill"}\n'

    def replace(*_args: object, **_kwargs: object) -> None:
        if why == "another line follows":
            with case.found.promotions.open("a") as log:
                log.write(another)
        raise OSError(errno.EIO, "Input/output error")

    def ftruncate(*_args: object) -> None:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "replace", replace)
    if why == "it cannot be cut":
        monkeypatch.setattr(os, "ftruncate", ftruncate)
    raised = _attempt(case)
    assert isinstance(raised, PromotionError)
    assert "nothing was changed" not in str(raised) and "a person looks" in str(raised)
    assert case.destination.read_bytes() == before[0]
    assert case.left_over() == []
    if why == "another line follows":
        assert case.found.promotions.read_text().endswith(another), "another's line was cut off"


@pytest.mark.parametrize("kind", KINDS)
def test_a_promotion_killed_between_the_line_and_the_file_is_finished_by_making_it_again(
    tmp_path: Path, kind: str
) -> None:
    case = _case(tmp_path, kind)
    before, record = case.held()
    assert record is not None
    child = os.fork()
    if child == 0:  # pragma: no cover - the killed process
        os.replace = lambda *_a, **_k: os._exit(9)
        try:
            case.promote()
        finally:
            os._exit(1)
    _, status = os.waitpid(child, 0)
    assert os.waitstatus_to_exitcode(status) == 9, "the promotion never reached the last step"
    file, after = case.held()
    assert file == before and case.staged.exists()
    assert after is not None and len(after.splitlines()) == len(record.splitlines()) + 1
    case.promote()
    file, after = case.held()
    assert file is not None and after is not None
    assert len(after.splitlines()) == len(record.splitlines()) + 2
    if kind == "skill":
        assert file.count(b"A lesson.") == 1
    if kind in ("law", "block"):
        law = load_laws(case.found.table, case.found.promotions).laws["electrical_power"]
        assert law.status == ("warn" if kind == "law" else "block")


def test_a_law_whose_line_could_not_be_written_leaves_a_table_the_gate_still_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = library(tmp_path)
    _law(found).promote()
    second = _law(found, SECOND, "second_law")
    _full_disk_at_the_record(monkeypatch, found.promotions)
    assert _attempt(second) is not None
    assert list(load_laws(found.table, found.promotions).laws) == ["electrical_power"]
