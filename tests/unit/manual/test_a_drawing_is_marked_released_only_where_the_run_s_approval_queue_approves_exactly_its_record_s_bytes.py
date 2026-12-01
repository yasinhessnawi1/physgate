"""A drawing is marked released only where the run's approval queue approves exactly its record.

The queue of the run the folder was laid out from is the one authority: an approve bound to the
item that binds this part and the sha256 of the record's bytes as they lie in the folder. The
run's directory is named when the manual is assembled; with none named the queue is not asked,
no drawing is released, and the document says why. A release file beside a drawing is a copy a
session could have written: alone it releases nothing, and where the queue does not bear it out
the drawing reads as a mismatch. The rows run against a real finished run of the loop's rig and
its real queue.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from manual_helpers import assemble, copy_fixture, manual_of, section

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
from loop_fakes import FakeDispatcher, Rig, plan  # noqa: E402

import physgate.orchestrator.drawing_release as queue_side  # noqa: E402
from physgate.build.drawings.release import write_release  # noqa: E402
from physgate.build.manual.inputs import read_inputs  # noqa: E402
from physgate.build.manual.record import load_record  # noqa: E402
from physgate.build.manual.release_state import (  # noqa: E402
    FILE_ALONE,
    NOT_ASKED,
    NOT_RELEASED,
    Queue,
)
from physgate.orchestrator.queue import (  # noqa: E402
    DECISIONS_NAME,
    QUEUE_NAME,
    PersonDecision,
    QueueItem,
    ReleaseState,
    ShownItem,
    read_queue,
    record_decision,
)

RECORD = "drawings/plate/plate.drawing.json"
RELEASE = "drawings/plate/plate.release.json"
SAYS = f"- release: **{NOT_RELEASED}** (the approval queue says "


def _finished(run_dir: Path, **config: str) -> Path:
    run_dir.mkdir()
    rig = Rig(
        run_dir,
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides=dict(config),
    )
    loop = rig.open()
    loop.start(plan("s1"))
    assert loop.run().kind == "done"
    loop.close()
    return run_dir


@pytest.fixture
def run(tmp_path: Path) -> Path:
    """A run that is over, with nothing in its queue; its id is the fixture log's."""
    return _finished(tmp_path / "run")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return copy_fixture(tmp_path / "in")


def _decide(run: Path, item: QueueItem, verb: str) -> None:
    note = "the hole spacing is not dimensioned" if verb == "reject" else None
    record_decision(
        run,
        item.item_id,
        person=PersonDecision(verb=verb, note=note),  # type: ignore[arg-type]
        resolved_by="a person",
        shown=ShownItem(item_sha256=read_queue(run).digests[item.item_id], trajectories=()),
    )


def _approved(run: Path, folder: Path) -> QueueItem:
    item = queue_side.list_item(run, folder / RECORD)
    _decide(run, item, "approve")
    return item


@dataclass(frozen=True)
class _Decision:
    verb: str | None = "approve"
    shown_sha256: str | None = "1d" * 32
    resolved_by: str = "nobody"
    ts: str = "2026-11-30T12:00:00.000000Z"
    note: str | None = None


@dataclass(frozen=True)
class _Signed:
    part: str
    record_sha256: str
    geometry_hash: str
    item_id: str = "run-1-DRAWING-plate-0000000000000000"
    item_sha256: str = "1d" * 32
    decision: _Decision | None = _Decision()


@dataclass(frozen=True)
class _Answer:
    """An answer no queue gave, in the shape of the queue's."""

    sign_off: _Signed | None
    standing: str = "released"
    released: bool = True
    why: str = "an approve is bound to the item that binds this record"


def _sha(folder: Path) -> str:
    return hashlib.sha256((folder / RECORD).read_bytes()).hexdigest()


def _signed(folder: Path, **other: str) -> _Signed:
    record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
    fields = {
        "part": "plate",
        "record_sha256": _sha(folder),
        "geometry_hash": record["geometry_hash"],
    }
    return _Signed(**(fields | other))


def _forge(folder: Path) -> None:
    """A release file in the release command's own layout, of an approve no queue holds."""
    write_release(folder / RECORD, _Answer(_signed(folder)))
    assert (folder / RELEASE).is_file()


def _old_shape(folder: Path) -> None:
    said = {"drawing_sha256": _sha(folder), "item": "run-1-drawing-plate", "decision": "approve"}
    (folder / RELEASE).write_text(json.dumps(said), encoding="utf-8")


def _drawings(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], run: Path | None = None
) -> str:
    return section(manual_of(folder, tmp_path / "out", capsys, run=run), "## Drawings")


def test_with_no_run_named_no_drawing_is_released_and_the_document_says_the_queue_was_not_asked(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drawings = _drawings(folder, tmp_path, capsys)
    assert f"- release: **{NOT_RELEASED}** ({NOT_ASKED})" in drawings
    assert "No run was named when this manual was assembled" in drawings
    assert load_record(tmp_path / "out/manual.inputs.json").queue is None


@pytest.mark.parametrize(
    "forge", [_old_shape, _forge], ids=["three fields", "the command's layout"]
)
def test_a_file_beside_the_drawing_that_says_approve_releases_nothing_with_no_run_named(
    forge: Callable[[Path], None],
    folder: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    forge(folder)
    drawings = _drawings(folder, tmp_path, capsys)
    assert f"- release: **{NOT_RELEASED}** ({NOT_ASKED}; {FILE_ALONE})" in drawings
    assert "- release: released" not in drawings
    # The file is in the folder, so it is named among the inputs: read, and not believed.
    roles = {one.file: one.role for one in load_record(tmp_path / "out/manual.inputs.json").inputs}
    assert roles[RELEASE] == "drawing release"


@pytest.mark.parametrize(
    "copied", [False, True], ids=["the queue alone", "with the command's file"]
)
def test_an_approve_in_the_run_s_queue_on_exactly_the_record_s_bytes_releases_the_drawing(
    copied: bool, run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    item = _approved(run, folder)
    if copied:
        assert queue_side.release(run, folder / RECORD) == folder / RELEASE
    drawings = _drawings(folder, tmp_path, capsys, run).replace("\\", "")
    line = (
        "- release: released (an approve in the approval queue of run run-1 is bound to item "
        f"{item.item_id}, which binds exactly this record's bytes)"
    )
    assert line in drawings
    assert NOT_RELEASED not in drawings.split("### Drawing plate", 1)[1]
    assert "was asked of the approval queue of run run-1" in drawings


def test_a_forged_release_file_with_no_item_in_the_queue_reads_as_a_mismatch(
    run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _forge(folder)
    drawings = _drawings(folder, tmp_path, capsys, run)
    assert SAYS + "mismatch: the release file names an item the queue does not hold" in drawings
    assert "- release: released" not in drawings


def test_with_no_item_in_the_queue_and_no_file_the_drawing_is_not_released(
    run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert SAYS + "no item: " in _drawings(folder, tmp_path, capsys, run)


@pytest.mark.parametrize(
    ("verb", "said"), [(None, "open: "), ("reject", "rejected: ")], ids=["open", "reject"]
)
def test_an_item_no_person_approved_releases_nothing(  # noqa: PLR0913 - a row's fixtures
    verb: str | None,
    said: str,
    run: Path,
    folder: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    item = queue_side.list_item(run, folder / RECORD)
    if verb is not None:
        _decide(run, item, verb)
    drawings = _drawings(folder, tmp_path, capsys, run)
    assert SAYS + said in drawings
    assert "- release: released" not in drawings


@pytest.mark.parametrize(
    ("carried", "said"),
    [(False, "stale item: "), (True, "mismatch: ")],
    ids=["no file", "the older record's release file carried over"],
)
def test_an_approve_of_the_record_as_it_was_does_not_release_the_drawing_changed_since(  # noqa: PLR0913
    carried: bool,
    said: str,
    run: Path,
    folder: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _approved(run, folder)
    if carried:
        queue_side.release(run, folder / RECORD)
    # The same drawing in other bytes: one more line end, as a record made again would differ.
    (folder / RECORD).write_bytes((folder / RECORD).read_bytes() + b"\n")
    drawings = _drawings(folder, tmp_path, capsys, run)
    assert SAYS + said in drawings
    assert "- release: released" not in drawings


def test_a_release_file_that_cannot_be_read_is_a_mismatch_even_where_the_queue_approves(
    run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _approved(run, folder)
    _old_shape(folder)
    drawings = _drawings(folder, tmp_path, capsys, run)
    assert SAYS + "mismatch: the release file beside the record is not read" in drawings
    assert "- release: released" not in drawings


@pytest.mark.parametrize(
    "case", ["other bytes", "another part", "no item", "a standing that is not released"]
)
def test_an_answer_that_is_not_of_this_part_and_exactly_these_bytes_releases_nothing(
    case: str, folder: Path
) -> None:
    answers = {
        "other bytes": _Answer(_signed(folder, record_sha256="0" * 64)),
        "another part": _Answer(_signed(folder, part="bracket")),
        "no item": _Answer(None),
        "a standing that is not released": _Answer(_signed(folder), standing="open"),
    }
    held = read_inputs(folder, queue=Queue(run_id="run-1", ask=lambda _: answers[case]))
    release = held.drawings[0].release
    assert (release.released, release.standing) == (False, "not_borne_out")
    # The same answer of this part and these bytes is taken: the rows above turn on the hold.
    taken = read_inputs(folder, queue=Queue(run_id="run-1", ask=lambda _: _Answer(_signed(folder))))
    assert taken.drawings[0].release.released


def test_the_queue_is_asked_once_per_drawing_about_the_record_in_the_folder(folder: Path) -> None:
    asked: list[Path] = []

    def ask(record: Path) -> ReleaseState:
        asked.append(record)
        return ReleaseState("no_item", "the queue holds no release item for this part")

    read_inputs(folder, queue=Queue(run_id="run-1", ask=ask))
    assert asked == [folder / RECORD]


def test_a_run_that_is_not_the_folder_s_run_is_refused(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = _finished(tmp_path / "other", run_id="run-2")
    _approved(other, folder)
    status, refusal = assemble(folder, tmp_path / "out", capsys, run=other)
    assert status == 2
    assert refusal is not None
    assert "the run named is run-2 and the folder's records are of run run-1" in refusal["error"]
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("what", ["nothing there", "a folder with no event log", "a link"])
def test_a_run_directory_that_is_no_run_is_refused(
    what: str, run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    named = tmp_path / "named"
    if what == "a folder with no event log":
        named.mkdir()
    elif what == "a link":
        named.symlink_to(run)
    status, refusal = assemble(folder, tmp_path / "out", capsys, run=named)
    assert status == 2
    assert refusal is not None
    assert "the run named" in refusal["error"]
    assert not (tmp_path / "out").exists()


def _first_line_cut(run: Path) -> None:
    log = run / "events.jsonl"
    log.write_bytes(log.read_bytes().split(b"\n")[0][:-5])


def _first_line_of_no_run(run: Path) -> None:
    (run / "events.jsonl").write_bytes(b'{"a line": "of no run"}\n')


def _queue_linked(run: Path) -> None:
    kept = run.parent / "queue-elsewhere.jsonl"
    (run / QUEUE_NAME).rename(kept)
    (run / QUEUE_NAME).symlink_to(kept)


def _log_linked(run: Path) -> None:
    kept = run.parent / "events-elsewhere.jsonl"
    (run / "events.jsonl").rename(kept)
    (run / "events.jsonl").symlink_to(kept)


NOT_READ_AS_A_RUN = {
    "an event log whose first line is cut": (_first_line_cut, "holds no whole first line"),
    "an event log that opens as no run's": (_first_line_of_no_run, "does not open as a run's"),
    "an event log that is a link": (_log_linked, "holds no events.jsonl"),
    "a queue file that is a link": (_queue_linked, "the queue.jsonl of the run named is a link"),
}


@pytest.mark.parametrize("case", sorted(NOT_READ_AS_A_RUN))
def test_a_run_whose_log_or_queue_is_not_a_run_s_own_file_is_refused(
    case: str, run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _approved(run, folder)
    change, named = NOT_READ_AS_A_RUN[case]
    change(run)
    status, refusal = assemble(folder, tmp_path / "out", capsys, run=run)
    assert status == 2
    assert refusal is not None
    assert named in refusal["error"]
    assert not (tmp_path / "out").exists()


def test_a_queue_that_cannot_be_read_is_refused_and_named(
    run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _approved(run, folder)
    with (run / QUEUE_NAME).open("ab") as handle:
        handle.write(b'{"a line": "no writer wrote"}\n')
    status, refusal = assemble(folder, tmp_path / "out", capsys, run=run)
    assert status == 2
    assert refusal is not None
    assert f"the approval queue of the run named cannot be asked about {RECORD}" in refusal["error"]
    assert not (tmp_path / "out").exists()


def test_a_queue_that_changes_while_it_is_asked_is_refused(
    run: Path,
    folder: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _approved(run, folder)
    real = queue_side.standing_of

    def then_changed(run_dir: Path, record: Path) -> ReleaseState:
        answer = real(run_dir, record)
        with (run_dir / DECISIONS_NAME).open("ab") as handle:
            handle.write(b"\n")
        return answer

    monkeypatch.setattr(queue_side, "standing_of", then_changed)
    status, refusal = assemble(folder, tmp_path / "out", capsys, run=run)
    assert status == 2
    assert refusal is not None
    assert "changed while it was asked" in refusal["error"]
    assert not (tmp_path / "out").exists()


def test_the_record_names_the_queue_asked_by_its_run_and_its_files_and_by_no_path(
    run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _approved(run, folder)
    manual_of(folder, tmp_path / "out", capsys, run=run)
    asked = load_record(tmp_path / "out/manual.inputs.json").queue
    assert asked is not None
    assert asked.run_id == "run-1"
    assert [one.file for one in asked.files] == [QUEUE_NAME, DECISIONS_NAME]
    for one in asked.files:
        data = (run / one.file).read_bytes()
        assert (one.size.value, one.sha256) == (len(data), hashlib.sha256(data).hexdigest())
    for name in ("manual.md", "manual.inputs.json"):
        written = (tmp_path / "out" / name).read_text(encoding="utf-8")
        assert str(tmp_path) not in written, name


def test_asking_writes_nothing_in_the_run_or_the_folder(
    run: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _approved(run, folder)

    def held(root: Path) -> dict[str, bytes]:
        return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    before = held(run), held(folder)
    manual_of(folder, tmp_path / "out", capsys, run=run)
    assert (held(run), held(folder)) == before
