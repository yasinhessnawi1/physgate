"""A run's drawings are read from its drawings folder alone, and its SVG is served only inert.

The drawing here is a real one: the committed chassis plate's, as ``physgate drawing make``
composed it, copied into a run's ``drawings/plate`` folder. The run is one the real loop drove
to its end over stand-in sessions, with the plate's record in its merged module. The routes are
asked over a live server on loopback, so every row reads the answer a page would get, headers
included.

Five things are held. What is shown is the drawings package's own reading: its record and its
checker's lines. Stale is read on every request from the part as it lies now in the run's merged
module, never from a copy beside the drawing. A release is the run's approval queue's word, over
real release items decided through the queue's own function: a file beside the drawing is a
claim held to the queue. Of a drawing nothing is read outside the part's folder: not through a
link, not by a name with a separator, and no file that is not the bytes the record names. And
the SVG, a file a run produced, is served only when it is a plain drawing: each hostile file
below is sealed again by its record first, so the digest passes and it is the vocabulary check
alone that refuses it; with that check taken out, the same file is served.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from ui_drawings_rig import (
    FIXTURE,
    MODULE,
    PART,
    decide,
    edit_json,
    finished_run,
    merged_modules,
    move_hash,
    plant_drawing,
    plant_part,
    raise_release,
    record_sha256,
    reseal_svg,
    write_release,
)
from ui_rig import RECORDER, Live, context_over, fake_ui, serving, write_run

from physgate.build.drawings.check import check_drawing
from physgate.build.drawings.record import (
    TITLE_FIELDS,
    DrawingRecord,
    DrawingRecordV2,
    PartName,
    load_drawing,
)
from physgate.build.drawings.release import read_release
from physgate.orchestrator import drawing_release
from physgate.orchestrator.queue import DECISIONS_NAME, QUEUE_NAME, ReleaseClaim, read_queue
from physgate.orchestrator.queue import released as queue_s_own
from physgate.ui import drawings
from physgate.ui.exceptions import GuardRefusedError
from physgate.ui.routes import PARAMETERS
from physgate.ui.server import ACT_TOKEN_HEADER, SECURITY_HEADERS
from physgate.ui.table import ROUTES

RUN = "run-drawn"
BASE = f"/api/runs/0/{RUN}/drawings"
SVG = (FIXTURE / "plate.svg").read_bytes()
#: A string a hostile file carries, which no answer may send back.
MARKER = b"HOSTILE-MARKER-7f3a"


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    """A finished run under ``tmp_path/root``: the plate in its merged module, and its drawing."""
    run = finished_run(tmp_path / "root" / RUN)
    plant_drawing(run)
    plant_part(run)
    return run


@pytest.fixture
def live(tmp_path: Path, run_dir: Path) -> Iterator[Live]:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        yield server


def _get(live: Live, target: str) -> tuple[int, dict[str, str], bytes]:
    return live.request("GET", target)


def _json(live: Live, target: str) -> Any:  # noqa: ANN401 - a route's JSON answer
    status, _, body = _get(live, target)
    assert status == 200, (target, status, body[:300])
    return json.loads(body)


def _folder(run_dir: Path) -> Path:
    return run_dir / "drawings" / PART


def _part_now(run_dir: Path) -> Path:
    """The plate's record where the run keeps what it merged: the part as it lies now."""
    return run_dir / "worktrees" / "_integration" / MODULE / "plate.result.json"


def _opened(path: Path) -> list[str]:
    return [p for p in RECORDER.opened if os.path.realpath(p) == os.path.realpath(path)]


# -- what is shown is the drawings package's own reading -------------------------------------


def test_the_listing_names_each_part_with_its_state_and_a_run_with_none_lists_none(
    tmp_path: Path, run_dir: Path, live: Live
) -> None:
    write_run(run_dir.parent / "run-bare", "run-bare")
    listed = _json(live, BASE)
    assert listed == {
        "folder": "drawings",
        "drawings": [
            {
                "part": "plate",
                "state": "read",
                "geometry_hash": load_drawing(
                    _folder(run_dir) / "plate.drawing.json"
                ).geometry_hash,
                "stale": "current",
                "checks": {"passes": 5, "fails": 0, "stale": 0},
                "sheet": "served",
                "release": "no_item",
                "not_for_manufacture": True,
            }
        ],
    }
    assert _json(live, "/api/runs/0/run-bare/drawings") == {"folder": "drawings", "drawings": []}


def test_a_folder_that_is_no_part_s_or_holds_no_record_is_not_listed(
    run_dir: Path, live: Live
) -> None:
    (run_dir / "drawings" / "Not-A-Part").mkdir()
    (run_dir / "drawings" / "empty").mkdir()
    (run_dir / "drawings" / "notes.txt").write_text("x\n")
    assert [row["part"] for row in _json(live, BASE)["drawings"]] == ["plate"]
    assert _get(live, f"{BASE}/empty")[0] == 404
    assert _get(live, f"{BASE}/absent")[0] == 404


def test_one_drawing_is_its_record_as_read_and_the_checker_s_own_lines(
    run_dir: Path, live: Live
) -> None:
    folder = _folder(run_dir)
    shown = _json(live, f"{BASE}/{PART}")
    on_disk = json.loads((folder / "plate.drawing.json").read_text())
    assert shown["record"] == on_disk
    assert shown["record_sha256"] == record_sha256(folder)
    assert shown["record_file"] == "drawings/plate/plate.drawing.json"
    findings = check_drawing(folder / "plate.drawing.json", _part_now(run_dir))
    assert shown["checks"] == [
        {"check": f.check, "verdict": f.verdict, "message": f.message} for f in findings
    ]
    assert [line["verdict"] for line in shown["checks"]] == ["passes"] * 5
    # The title block's fields in the order a drawing shows them, each as the record gives it.
    assert [row["field"] for row in shown["title_block"]] == list(TITLE_FIELDS)
    assert {row["field"]: row["value"] for row in shown["title_block"]} == on_disk["title_block"]
    assert shown["stale"] == {
        "state": "current",
        "made_from": on_disk["geometry_hash"],
        "part_now": on_disk["geometry_hash"],
        "reason": None,
    }
    assert shown["sheet"] == {
        "state": "served",
        "reason": None,
        "file": "plate.svg",
        "sha256": hashlib.sha256(SVG).hexdigest(),
        "size": {"value": len(SVG), "unit": "byte"},
    }


BRACKET = FIXTURE.parent / "bracket_drawing"


def _plant_bracket(run: Path) -> Path:
    """The bracket's drawing as ``drawing make`` wrote it on a tool environment, in a run.

    Its datum, holes, fits and STEP file beside the record; the part's record and the role's
    declaration of its holes in the run's merged module. Returns the declaration's path.
    """
    folder, module = run / "drawings" / "bracket", run / "worktrees" / "_integration" / MODULE
    folder.mkdir(parents=True)
    module.mkdir(parents=True, exist_ok=True)
    for path in sorted(BRACKET.iterdir()):
        named = path.name in ("bracket.result.json", "bracket.fits.json")
        shutil.copyfile(path, (module if named else folder) / path.name)
    return module / "bracket.fits.json"


def test_a_drawing_with_its_datum_holes_fits_and_step_file_is_shown_with_all_nine_lines_passing(
    tmp_path: Path,
) -> None:
    run = finished_run(tmp_path / "root" / RUN)
    _plant_bracket(run)
    context = context_over(run.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        shown = _json(server, f"{BASE}/bracket")
        status, _headers, drawn = _get(server, f"{BASE}/bracket/svg")
    assert [(line["check"], line["verdict"]) for line in shown["checks"]] == [
        (name, "passes")
        for name in (
            "part",
            "file",
            "views",
            "title block",
            "dimensions",
            "datum",
            "holes",
            "fits",
            "pmi",
        )
    ]
    assert shown["stale"]["state"] == "current"
    assert shown["sheet"]["state"] == "served"
    assert shown["record"]["schema"] == 2 and len(shown["record"]["holes"]) == 4
    assert status == 200 and drawn == (BRACKET / "bracket.svg").read_bytes()


def test_a_declaration_of_the_holes_that_is_a_link_is_not_read_and_nothing_is_checked(
    tmp_path: Path,
) -> None:
    run = finished_run(tmp_path / "root" / RUN)
    declared = _plant_bracket(run)
    outside = tmp_path / "outside.json"
    outside.write_bytes(declared.read_bytes())
    declared.unlink()
    declared.symlink_to(outside)
    context = context_over(run.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        status, _headers, body = _get(server, f"{BASE}/bracket")
    assert status == 200
    shown = json.loads(body)
    assert shown["checks"] is None, shown["checks"]
    assert shown["stale"]["state"] == "unknown"
    assert "could not be checked" in shown["stale"]["reason"]
    assert _opened(outside) == []


# -- stale is read from the part as it lies now ------------------------------------------------


def test_a_part_changed_in_its_module_after_the_drawing_was_made_reads_stale_on_the_next_request(
    run_dir: Path, live: Live
) -> None:
    """Nobody runs a command between the two requests: only the part's record changes."""
    before = _json(live, f"{BASE}/{PART}")
    assert before["stale"]["state"] == "current"
    made_from = before["stale"]["made_from"]
    beside = (_folder(run_dir) / "plate.result.json").read_bytes()
    moved = move_hash(_part_now(run_dir))
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["stale"] == {
        "state": "stale",
        "made_from": made_from,
        "part_now": moved,
        "reason": None,
    }
    assert made_from != moved
    (line,) = [line for line in shown["checks"] if line["check"] == "part"]
    assert line["verdict"] == "stale"
    assert made_from in line["message"] and moved in line["message"]
    assert "it is stale: the part changed after it was made" in shown["why_not_for_manufacture"]
    (row,) = _json(live, BASE)["drawings"]
    assert row["stale"] == "stale"
    assert row["checks"]["stale"] == 1
    # The copy of the part's record kept beside the drawing still says what the part was.
    assert (_folder(run_dir) / "plate.result.json").read_bytes() == beside


def test_a_copy_of_the_part_s_record_beside_the_drawing_is_never_what_stale_is_read_from(
    run_dir: Path, live: Live
) -> None:
    """A copy made at drawing time cannot show a later change, and a changed copy shows none."""
    copy = _folder(run_dir) / "plate.result.json"
    move_hash(copy)
    with RECORDER.recording():
        shown = _json(live, f"{BASE}/{PART}")
        (row,) = _json(live, BASE)["drawings"]
    assert shown["stale"]["state"] == "current"
    assert shown["stale"]["part_now"] == shown["stale"]["made_from"]
    assert [line["verdict"] for line in shown["checks"]] == ["passes"] * 5
    assert row["stale"] == "current"
    assert _opened(copy) == []
    assert _opened(_part_now(run_dir)) != []
    # And with no copy there at all, the drawing is as current as the part in the module says.
    copy.unlink()
    assert _json(live, f"{BASE}/{PART}")["stale"]["state"] == "current"


def test_the_checks_are_run_against_the_part_s_current_record(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[Path, Path]] = []

    def checked(record: Path, part: Path) -> object:
        asked.append((record, part))
        return check_drawing(record, part)

    monkeypatch.setattr(drawings, "check_drawing", checked)
    _json(live, f"{BASE}/{PART}")
    assert asked == [(_folder(run_dir) / "plate.drawing.json", _part_now(run_dir))]


def _gone(run_dir: Path) -> None:
    _part_now(run_dir).unlink()


def _not_json(run_dir: Path) -> None:
    _part_now(run_dir).write_text("{not json\n")


def _not_a_part_s(run_dir: Path) -> None:
    def cut(part: dict[str, Any]) -> None:
        del part["geometry_hash"]

    edit_json(_part_now(run_dir), cut)


def _another_part_s(run_dir: Path) -> None:
    def rename(part: dict[str, Any]) -> None:
        part["part"] = "bracket"

    edit_json(_part_now(run_dir), rename)


def _linked(run_dir: Path) -> None:
    kept = _part_now(run_dir).rename(run_dir / "kept.result.json")
    _part_now(run_dir).symlink_to(kept)


def _no_merged_tree(run_dir: Path) -> None:
    (run_dir / "worktrees").rename(run_dir / "moved-away")


def _linked_tree(run_dir: Path) -> None:
    tree = run_dir / "worktrees" / "_integration"
    tree.symlink_to(tree.rename(run_dir / "kept-tree"), target_is_directory=True)


def _linked_module(run_dir: Path) -> None:
    module = _part_now(run_dir).parent
    module.symlink_to(module.rename(run_dir / "kept-module"), target_is_directory=True)


def _no_log(run_dir: Path) -> None:
    (run_dir / "events.jsonl").unlink()


def _log_linked_in_the_run(run_dir: Path) -> None:
    log = run_dir / "events.jsonl"
    log.symlink_to(log.rename(run_dir / "kept-events.jsonl"))


def _never_merged(run_dir: Path) -> None:
    log = run_dir / "events.jsonl"
    kept = [line for line in log.read_text().splitlines() if json.loads(line)["kind"] != "merged"]
    log.write_text("\n".join(kept) + "\n")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_gone, "no merged module of the run holds a part of this name now"),
        (_not_json, "the result file is not JSON"),
        (_not_a_part_s, "the part's record is not one the geometry helper writes"),
        (_another_part_s, "the file is the record of part bracket"),
        (_linked, "the result file is a link or no file"),
        (_no_merged_tree, "the run holds no integration worktree"),
        (_linked_tree, "a link among a run's records and merged modules is not followed"),
        (_linked_module, "the module's directory is not a plain directory"),
        (_no_log, "the run's event log is a link or no file"),
        (_log_linked_in_the_run, "a link among a run's records and merged modules is not followed"),
        (_never_merged, "no merged module of the run holds a part of this name now"),
    ],
    ids=lambda value: value.__name__.strip("_") if callable(value) else None,
)
def test_a_part_that_is_gone_or_cannot_be_read_is_never_said_to_be_current_and_the_reason_is_said(
    run_dir: Path,
    live: Live,
    change: Any,  # noqa: ANN401 - a row's own edit
    reason: str,
) -> None:
    """The copy of the part's record beside the drawing is there each time: it decides nothing."""
    assert _json(live, f"{BASE}/{PART}")["stale"]["state"] == "current"
    change(run_dir)
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["checks"] is None
    assert (shown["stale"]["state"], shown["stale"]["part_now"]) == ("unknown", None)
    assert reason in shown["stale"]["reason"]
    assert "it has not been checked against the part" in shown["why_not_for_manufacture"]
    assert shown["not_for_manufacture"] is True
    (row,) = _json(live, BASE)["drawings"]
    assert (row["stale"], row["checks"]) == ("unknown", None)
    # The reason names files by their names, never by where the run lies on this machine.
    assert str(run_dir.parent.parent) not in shown["stale"]["reason"]
    assert os.path.realpath(run_dir.parent.parent) not in shown["stale"]["reason"]


def test_a_module_s_folder_that_cannot_be_listed_is_a_reason_and_never_an_error(
    run_dir: Path, live: Live
) -> None:
    module = _part_now(run_dir).parent
    module.chmod(0o000)
    try:
        status, _, body = _get(live, f"{BASE}/{PART}")
        listed = _get(live, BASE)[0]
    finally:
        module.chmod(0o755)
    assert (status, listed) == (200, 200), body[:300]
    shown = json.loads(body)
    assert (shown["stale"]["state"], shown["checks"]) == ("unknown", None)
    assert shown["stale"]["reason"] == "the run's parts could not be read: Permission denied"


def test_a_part_two_merged_modules_hold_is_not_known_and_the_reason_is_said(
    tmp_path: Path,
) -> None:
    run = finished_run(tmp_path / "root" / RUN, "s1", "s2")
    assert merged_modules(run) == ["modules/s1", "modules/s2"]
    plant_drawing(run)
    plant_part(run, "modules/s2")
    context = context_over(run.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        # Found in the second module the run merged, whichever module that is.
        assert _json(server, f"{BASE}/{PART}")["stale"]["state"] == "current"
        plant_part(run, "modules/s1")
        shown = _json(server, f"{BASE}/{PART}")
    assert shown["stale"]["state"] == "unknown"
    assert "two modules of the run hold a part of this name" in shown["stale"]["reason"]


def test_a_part_s_record_linked_out_of_the_roots_is_not_followed_and_its_target_never_opened(
    tmp_path: Path, run_dir: Path, live: Live
) -> None:
    outside = tmp_path / "outside.result.json"
    outside.write_bytes(_part_now(run_dir).read_bytes())
    _part_now(run_dir).unlink()
    _part_now(run_dir).symlink_to(outside)
    with RECORDER.recording():
        shown = _json(live, f"{BASE}/{PART}")
        _json(live, BASE)
    assert shown["stale"]["state"] == "unknown"
    assert _opened(outside) == []


def test_a_run_s_event_log_linked_out_of_the_roots_refuses_the_request_and_is_never_opened(
    tmp_path: Path, run_dir: Path, live: Live
) -> None:
    outside = tmp_path / "outside-events.jsonl"
    (run_dir / "events.jsonl").rename(outside)
    (run_dir / "events.jsonl").symlink_to(outside)
    with RECORDER.recording():
        answers = [_get(live, target) for target in (BASE, f"{BASE}/{PART}")]
    assert [status for status, _, _ in answers] == [403, 403]
    assert _opened(outside) == []


def test_reading_a_run_s_drawings_writes_nothing_in_the_run(run_dir: Path, live: Live) -> None:
    decide(run_dir, raise_release(run_dir), "approve")
    drawing_release.release(run_dir, _folder(run_dir) / "plate.drawing.json")

    def files() -> dict[str, bytes]:
        return {
            str(path.relative_to(run_dir)): path.read_bytes()
            for path in sorted(run_dir.rglob("*"))
            if path.is_file()
        }

    before = files()
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "released"
    move_hash(_part_now(run_dir))
    changed = files()
    assert _json(live, f"{BASE}/{PART}")["stale"]["state"] == "stale"
    _json(live, BASE)
    assert files() == changed
    assert set(changed) == set(before)


def test_a_record_that_cannot_be_read_is_refused_and_is_its_own_row_of_the_listing(
    run_dir: Path, live: Live
) -> None:
    (_folder(run_dir) / "plate.drawing.json").write_text("{not json\n")
    status, _, body = _get(live, f"{BASE}/{PART}")
    assert status == 422, body[:300]
    assert json.loads(body)["file"] == "drawings/plate/plate.drawing.json"
    assert _get(live, f"{BASE}/{PART}/svg")[0] == 422
    (row,) = _json(live, BASE)["drawings"]
    assert row["state"] == "refused"
    assert "not JSON" in row["reason"]


def test_a_record_of_another_part_in_a_part_s_folder_is_refused(run_dir: Path, live: Live) -> None:
    def rename(record: dict[str, Any]) -> None:
        record["part"] = "bracket"

    edit_json(_folder(run_dir) / "plate.drawing.json", rename)
    for target in (f"{BASE}/{PART}", f"{BASE}/{PART}/svg"):
        status, _, body = _get(live, target)
        assert status == 422, (target, body[:300])
        assert "is of part bracket" in json.loads(body)["error"]


def test_the_record_shown_and_the_sha256_the_release_is_asked_about_are_of_one_read(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A record replaced in the folder after it was first read changes neither, never one alone."""
    path = _folder(run_dir) / "plate.drawing.json"
    first = path.read_bytes()
    other = "sha256:" + "ab" * 32
    assert json.loads(first)["geometry_hash"] != other
    # Written beforehand and moved into place by a thread started before the request, as
    # another writer's file is: the route itself changes nothing, and is refused if it does.
    second = tmp_path / "second.drawing.json"
    second.write_text(json.dumps(json.loads(first) | {"geometry_hash": other}, indent=1) + "\n")
    swapped: list[bool] = []
    go, done = threading.Event(), threading.Event()

    def write_when_told() -> None:
        if go.wait(30):
            os.replace(second, path)
            done.set()

    other_writer = threading.Thread(target=write_when_told, daemon=True)
    other_writer.start()

    def swap() -> None:
        if not swapped:
            swapped.append(True)
            go.set()
            assert done.wait(30)

    read = drawings._read

    def read_then_swap(file: Path, most: int, where: str) -> bytes:
        data = read(file, most, where)
        if file.name == path.name:
            swap()
        return data

    def load_then_swap(file: Path) -> Any:  # noqa: ANN401 - the record, of whichever layout
        record = load_drawing(file)
        swap()
        return record

    monkeypatch.setattr(drawings, "_read", read_then_swap)
    monkeypatch.setattr(drawings, "load_drawing", load_then_swap)
    asked: list[str] = []

    def released(run: Path, part: str, sha256: str, **more: Any) -> Any:  # noqa: ANN401
        asked.append(sha256)
        return queue_s_own(run, part, sha256, **more)

    monkeypatch.setattr(drawings, "released", released)
    shown = _json(live, f"{BASE}/{PART}")
    assert swapped and path.read_bytes() != first
    assert shown["record"]["geometry_hash"] == json.loads(first)["geometry_hash"]
    assert shown["record_sha256"] == hashlib.sha256(first).hexdigest()
    assert asked == [hashlib.sha256(first).hexdigest()]


def test_a_field_a_later_record_layout_adds_reaches_the_answer(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole record is sent as its reader returned it, whatever layout that reader read."""
    added = {"schema": 2, "datum": {"letter": "A", "face": "bottom"}}

    class Later:
        """The record as read, with what a later layout adds in what it dumps."""

        def __init__(self, read: DrawingRecord | DrawingRecordV2) -> None:
            self._read = read

        def __getattr__(self, name: str) -> object:
            return getattr(self._read, name)

        def model_dump(self, **how: Any) -> dict[str, Any]:  # noqa: ANN401 - pydantic's own
            return {**self._read.model_dump(**how), **added}

    read = drawings._record_of

    def later(data: bytes, name: str) -> Later:
        return Later(read(data, name))

    monkeypatch.setattr(drawings, "_record_of", later)
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["record"]["schema"] == 2
    assert shown["record"]["datum"] == {"letter": "A", "face": "bottom"}
    assert shown["checks"] is not None
    # A drawing of a later layout, current, passing and released, is the one case nothing
    # stands against.
    assert shown["why_not_for_manufacture"] == ["no person has released it"]
    # A release file alone changes nothing; a person's approve in the queue does.
    write_release(_folder(run_dir))
    forged = _json(live, f"{BASE}/{PART}")
    assert (forged["release"]["state"], forged["not_for_manufacture"]) == ("mismatch", True)
    (_folder(run_dir) / "plate.release.json").unlink()
    decide(run_dir, raise_release(run_dir), "approve")
    released = _json(live, f"{BASE}/{PART}")
    assert released["release"]["state"] == "released"
    assert (released["not_for_manufacture"], released["why_not_for_manufacture"]) == (False, [])


# -- the release ---------------------------------------------------------------------------------


def _release(live: Live) -> dict[str, Any]:
    shown = _json(live, f"{BASE}/{PART}")
    released = shown["release"]["state"] == "released"
    assert ("no person has released it" in shown["why_not_for_manufacture"]) is not released
    (row,) = _json(live, BASE)["drawings"]
    assert row["release"] == shown["release"]["state"]
    assert shown["not_for_manufacture"] is True and row["not_for_manufacture"] is True
    told: dict[str, Any] = shown["release"]
    return told


def test_with_no_release_item_a_drawing_is_not_released_and_the_queue_s_sentence_is_shown(
    live: Live,
) -> None:
    assert _release(live) == {
        "state": "no_item",
        "item": None,
        "decision": None,
        "claimed_item": None,
        "reason": "the queue holds no release item for this part",
    }


def test_an_open_release_item_releases_nothing_and_is_named(run_dir: Path, live: Live) -> None:
    item = raise_release(run_dir)
    assert _release(live) == {
        "state": "open",
        "item": item.item_id,
        "decision": None,
        "claimed_item": None,
        "reason": "the release item is open: no person has decided it",
    }


def test_a_person_s_approve_in_the_queue_shows_the_drawing_released(
    run_dir: Path, live: Live
) -> None:
    """With no file beside the drawing at all, and then with the one the release command writes."""
    item = raise_release(run_dir)
    decide(run_dir, item, "approve")
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["release"] == {
        "state": "released",
        "item": item.item_id,
        "decision": "approve",
        "claimed_item": None,
        "reason": "an approve is bound to the item that binds this record",
    }
    # A drawing of the first record layout carries no tolerance: released, it is still not for
    # manufacture, and the answer says why.
    assert shown["why_not_for_manufacture"] == ["it carries no tolerance, fit or datum"]
    assert _json(live, BASE)["drawings"][0]["release"] == "released"
    drawing_release.release(run_dir, _folder(run_dir) / "plate.drawing.json")
    copied = _json(live, f"{BASE}/{PART}")["release"]
    assert (copied["state"], copied["item"], copied["claimed_item"]) == (
        "released",
        item.item_id,
        item.item_id,
    )


def test_a_person_s_approve_through_the_server_s_own_decision_route_shows_the_drawing_released(
    run_dir: Path, tmp_path: Path
) -> None:
    """The page's approve, under the acting route's guard, is the signature a release reads."""
    item = raise_release(run_dir)
    decision = {
        "item_id": item.item_id,
        "verb": "approve",
        "note": "",
        "shown": {"item_sha256": read_queue(run_dir).digests[item.item_id], "trajectories": []},
    }
    body = json.dumps(decision).encode()
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(replace(context, operator="operator"), ROUTES) as live:
        assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "open"
        connection = http.client.HTTPConnection("127.0.0.1", live.port, timeout=30)
        connection.putrequest(
            "POST", f"/api/runs/0/{RUN}/queue/decisions", skip_host=True, skip_accept_encoding=True
        )
        for name, value in {
            "Host": f"127.0.0.1:{live.port}",
            "Origin": f"http://127.0.0.1:{live.port}",
            ACT_TOKEN_HEADER: live.token,
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        }.items():
            connection.putheader(name, value)
        connection.endheaders(body)
        response = connection.getresponse()
        answer = response.read()
        connection.close()
        assert response.status == 201, answer[:400]
        shown = _json(live, f"{BASE}/{PART}")
    assert shown["release"]["state"] == "released", shown["release"]
    assert queue_s_own(run_dir, PART, shown["record_sha256"]).released


def test_a_person_s_reject_in_the_queue_shows_the_drawing_not_released(
    run_dir: Path, live: Live
) -> None:
    item = raise_release(run_dir)
    decide(run_dir, item, "reject", "the hole spacing is not dimensioned")
    assert _release(live) == {
        "state": "rejected",
        "item": item.item_id,
        "decision": "reject",
        "claimed_item": None,
        "reason": "the release item was rejected",
    }


def test_a_forged_release_file_with_no_item_in_the_queue_never_shows_released(
    run_dir: Path, live: Live
) -> None:
    """Whoever can write the run's folder can write this file: it is never taken at its word."""
    forged = write_release(_folder(run_dir))
    # It is a release file of the layout the release command writes, claiming these very bytes.
    claim = read_release(forged)
    assert (claim.record.sha256, claim.decision.verb) == (
        record_sha256(_folder(run_dir)),
        "approve",
    )
    told = _release(live)
    assert told["state"] == "mismatch"
    assert (told["item"], told["decision"]) == (None, None)
    assert told["claimed_item"] == claim.item.item_id
    assert "the release file names an item the queue does not hold" in told["reason"]


def test_a_release_file_naming_another_item_is_a_mismatch_even_where_the_queue_approves(
    run_dir: Path, live: Live
) -> None:
    """What the file says is handed to the queue as a claim, and the queue does not bear it out."""
    item = raise_release(run_dir)
    decide(run_dir, item, "approve")
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "released"
    write_release(
        _folder(run_dir), item=item.item_id[:-1] + ("0" if item.item_id[-1] != "0" else "1")
    )
    told = _release(live)
    assert told["state"] == "mismatch"
    assert told["item"] == item.item_id != told["claimed_item"]


def test_a_drawing_made_again_after_an_approve_is_not_released(run_dir: Path, live: Live) -> None:
    """The approve is of the older record's bytes: the record as it lies now has others."""
    folder = _folder(run_dir)
    old = raise_release(run_dir)
    decide(run_dir, old, "approve")
    drawing_release.release(run_dir, folder / "plate.drawing.json")
    approved = record_sha256(folder)
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "released"
    carried = (folder / "plate.release.json").read_bytes()
    (folder / "plate.release.json").unlink()

    def again(record: dict[str, Any]) -> None:
        record["shown"] += " "

    edit_json(folder / "plate.drawing.json", again)
    assert record_sha256(folder) != approved
    told = _release(live)
    assert (told["state"], told["item"], told["decision"]) == ("stale_item", None, None)
    assert "the drawing was made again" in told["reason"]
    # The release file of the older drawing, carried over, names the older item and bytes.
    (folder / "plate.release.json").write_bytes(carried)
    assert _release(live)["state"] == "mismatch"
    # Its own item, once listed, is open; and only an approve of it releases the new record.
    (folder / "plate.release.json").unlink()
    new = raise_release(run_dir)
    assert new.item_id != old.item_id
    assert _release(live)["state"] == "open"
    decide(run_dir, new, "approve")
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "released"


def test_the_queue_is_asked_about_this_part_these_bytes_and_what_the_file_claims(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _folder(run_dir)
    asked: list[tuple[Path, str, str, ReleaseClaim | None]] = []

    def released(
        run: Path, part: str, sha256: str, *, claimed: ReleaseClaim | None = None
    ) -> object:
        asked.append((run, part, sha256, claimed))
        return queue_s_own(run, part, sha256, claimed=claimed)

    monkeypatch.setattr(drawings, "released", released)
    _json(live, f"{BASE}/{PART}")
    forged = read_release(write_release(folder))
    _json(live, f"{BASE}/{PART}")
    assert asked == [
        (run_dir, PART, record_sha256(folder), None),
        (
            run_dir,
            PART,
            record_sha256(folder),
            ReleaseClaim(item_id=forged.item.item_id, record_sha256=forged.record.sha256),
        ),
    ]


@pytest.mark.parametrize(
    "made",
    [
        lambda folder: (folder / "plate.release.json").write_text(
            json.dumps(
                {"record_sha256": record_sha256(folder), "item": "Q-0007", "decision": "approve"}
            )
        ),
        lambda folder: (folder / "plate.release.json").write_text("[]\n"),
        lambda folder: (folder / "plate.release.json").write_text("{nope\n"),
        lambda folder: (folder / "plate.release.json").mkdir(),
        lambda folder: (folder / "plate.release.json").symlink_to(
            write_release(folder).rename(folder / "elsewhere.json")
        ),
    ],
    ids=["another-layout", "a-list", "not-json", "a-folder", "link"],
)
def test_a_release_file_that_cannot_be_read_is_a_mismatch_even_where_the_queue_approves(
    run_dir: Path,
    live: Live,
    made: Any,  # noqa: ANN401 - a row's own edit
) -> None:
    decide(run_dir, raise_release(run_dir), "approve")
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "released"
    made(_folder(run_dir))
    told = _release(live)
    assert told["state"] == "mismatch"
    assert "the release file beside the record is not read" in told["reason"]
    assert told["claimed_item"] is None


def test_a_queue_that_does_not_read_releases_nothing(run_dir: Path, live: Live) -> None:
    decide(run_dir, raise_release(run_dir), "approve")
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "released"
    with (run_dir / QUEUE_NAME).open("ab") as queue:
        queue.write(b'{"not": "a line the queue writes"}\n')
    told = _release(live)
    assert told == {
        "state": "queue_unread",
        "item": None,
        "decision": None,
        "claimed_item": None,
        "reason": "the run's approval queue could not be read, so nothing is released",
    }


@pytest.mark.parametrize("name", [QUEUE_NAME, DECISIONS_NAME])
def test_a_queue_file_linked_out_of_the_roots_refuses_the_drawing_and_is_never_opened(
    tmp_path: Path, run_dir: Path, live: Live, name: str
) -> None:
    decide(run_dir, raise_release(run_dir), "approve")
    outside = tmp_path / f"outside-{name}"
    (run_dir / name).rename(outside)
    (run_dir / name).symlink_to(outside)
    with RECORDER.recording():
        status, _, body = _get(live, f"{BASE}/{PART}")
        (row,) = _json(live, BASE)["drawings"]
    assert status == 403, body[:300]
    assert (row["state"], "release" in row) == ("refused", False)
    assert _opened(outside) == []


def test_a_run_given_as_the_root_itself_through_a_linked_parent_is_read_as_any_other(
    tmp_path: Path, run_dir: Path
) -> None:
    """The server's roots are real paths, so a link above the root is no link in the folder."""
    (tmp_path / "linked").symlink_to(run_dir.parent, target_is_directory=True)
    context = context_over(tmp_path / "linked" / RUN, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        shown = _json(server, f"{BASE}/{PART}")
        status, _, body = _get(server, f"{BASE}/{PART}/svg")
    assert shown["sheet"]["state"] == "served"
    assert shown["stale"]["state"] == "current"
    assert (status, body) == (200, SVG)


def test_the_guard_s_refusal_of_a_read_is_never_turned_into_a_row(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuses(*asked: object, **named: object) -> object:
        raise GuardRefusedError("a request opened a file outside the roots it may read")

    for name in ("check_drawing", "read_run", "released", "read_release"):
        with monkeypatch.context() as patch:
            patch.setattr(drawings, name, refuses)
            write_release(_folder(run_dir))
            for target in (BASE, f"{BASE}/{PART}"):
                status, _, body = _get(live, target)
                assert status == 500, (name, target, status, body[:200])


# -- nothing is read outside the part's folder ---------------------------------------------------


def test_the_part_in_a_route_is_held_to_the_drawing_record_s_own_rule_for_a_part_s_name() -> None:
    from typing import get_args

    assert PARAMETERS["part"].pattern == get_args(PartName)[1].pattern
    for bad in ("Plate", "a.b", "..", ".plate", "a/b", "", "-a", "a" * 65, "plate\n", "pla te"):
        assert PARAMETERS["part"].fullmatch(bad) is None, bad
    for good in ("plate", "motor-mount_2", "0a"):
        assert PARAMETERS["part"].fullmatch(good) is not None, good


def test_the_page_s_rule_for_a_part_s_name_is_the_server_s() -> None:
    page = Path(__file__).resolve().parents[3] / "ui" / "src" / "api" / "drawings.ts"
    (written,) = re.findall(r"^export const PART_PATTERN = /(.+)/;$", page.read_text(), re.M)
    assert written == PARAMETERS["part"].pattern


@pytest.mark.parametrize("bad", ["Plate", "..", "%2e%2e", "plate%2f..%2f..", "a.b", "plate%00"])
def test_a_part_named_outside_that_rule_matches_no_route(live: Live, bad: str) -> None:
    for target in (f"{BASE}/{bad}", f"{BASE}/{bad}/svg"):
        status, _, body = _get(live, target)
        assert status == 404, (target, status)
        assert json.loads(body)["error"] == "no route serves this path"


def test_a_drawing_file_that_is_not_the_bytes_its_record_names_is_refused(
    run_dir: Path, live: Live
) -> None:
    changed = SVG.replace(b"110.0", b"111.0")
    assert changed != SVG and len(changed) == len(SVG)
    (_folder(run_dir) / "plate.svg").write_bytes(changed)
    status, _, body = _get(live, f"{BASE}/{PART}/svg")
    assert status == 422, body[:300]
    told = json.loads(body)
    assert told["file"] == "drawings/plate/plate.svg"
    assert told["named_sha256"] == hashlib.sha256(SVG).hexdigest()
    assert told["found_sha256"] == hashlib.sha256(changed).hexdigest()
    assert b"<svg" not in body
    assert _json(live, f"{BASE}/{PART}")["sheet"]["state"] == "refused"
    # One byte more, with the digest left alone: the size is held too.
    (_folder(run_dir) / "plate.svg").write_bytes(SVG + b"\n")
    assert _get(live, f"{BASE}/{PART}/svg")[0] == 422


def test_a_drawing_file_named_by_more_than_a_file_name_is_refused_though_its_digest_agrees(
    run_dir: Path, live: Live
) -> None:
    folder = _folder(run_dir)
    reseal_svg(folder, SVG, name="deeper/plate.svg")
    status, _, body = _get(live, f"{BASE}/{PART}/svg")
    assert status == 422, body[:300]
    assert "plain file name" in json.loads(body)["error"]
    assert _json(live, f"{BASE}/{PART}")["sheet"]["state"] == "refused"


def test_a_drawing_file_that_is_a_link_is_not_followed_though_its_target_is_the_named_bytes(
    tmp_path: Path, run_dir: Path, live: Live
) -> None:
    """The target is in the same run and holds exactly the bytes the record names."""
    folder = _folder(run_dir)
    target = run_dir / "elsewhere.svg"
    target.write_bytes(SVG)
    (folder / "plate.svg").unlink()
    (folder / "plate.svg").symlink_to(target)
    with RECORDER.recording():
        status, _, body = _get(live, f"{BASE}/{PART}/svg")
        shown = _json(live, f"{BASE}/{PART}")
    assert status == 422, body[:300]
    assert "a link in a run's drawings folder is not followed" in json.loads(body)["error"]
    assert shown["sheet"]["state"] == "refused"
    assert [p for p in RECORDER.opened if os.path.realpath(p) == os.path.realpath(target)] == []


def test_a_part_s_folder_that_is_a_link_is_neither_listed_nor_served(
    run_dir: Path, live: Live
) -> None:
    away = run_dir / "kept-elsewhere"
    _folder(run_dir).rename(away)
    _folder(run_dir).symlink_to(away)
    assert _json(live, BASE)["drawings"] == []
    for target in (f"{BASE}/{PART}", f"{BASE}/{PART}/svg"):
        status, _, body = _get(live, target)
        assert status == 422, (target, body[:300])
        assert b"<svg" not in body


def test_a_drawings_folder_that_is_a_link_is_refused_whole(run_dir: Path, live: Live) -> None:
    away = run_dir / "kept-elsewhere"
    (run_dir / "drawings").rename(away)
    (run_dir / "drawings").symlink_to(away)
    for target in (BASE, f"{BASE}/{PART}", f"{BASE}/{PART}/svg"):
        status, _, body = _get(live, target)
        assert status == 422, (target, body[:300])
        assert b"<svg" not in body


def test_a_drawing_file_linked_out_of_the_roots_is_refused_and_its_target_never_opened(
    tmp_path: Path, run_dir: Path, live: Live
) -> None:
    outside = tmp_path / "outside.svg"
    outside.write_bytes(SVG)
    folder = _folder(run_dir)
    (folder / "plate.svg").unlink()
    (folder / "plate.svg").symlink_to(outside)
    with RECORDER.recording():
        status, _, body = _get(live, f"{BASE}/{PART}/svg")
    assert status == 403, body[:300]
    assert b"<svg" not in body
    assert [p for p in RECORDER.opened if os.path.realpath(p) == os.path.realpath(outside)] == []


def test_no_answer_and_no_refusal_names_where_the_run_lies_on_this_machine(
    tmp_path: Path, run_dir: Path, live: Live
) -> None:
    folder = _folder(run_dir)
    write_release(folder)
    bodies = [_get(live, target)[2] for target in (BASE, f"{BASE}/{PART}", f"{BASE}/{PART}/svg")]
    outside = tmp_path / "outside.svg"
    outside.write_bytes(SVG)
    (folder / "plate.svg").unlink()
    (folder / "plate.svg").symlink_to(outside)
    (folder / "plate.release.json").unlink()
    (folder / "plate.release.json").symlink_to(outside)
    refused = [_get(live, target) for target in (BASE, f"{BASE}/{PART}", f"{BASE}/{PART}/svg")]
    assert [status for status, _, _ in refused] == [200, 200, 403]
    bodies += [body for _, _, body in refused]
    here = (str(tmp_path).encode(), os.path.realpath(tmp_path).encode())
    assert [body[:200] for body in bodies if any(place in body for place in here)] == []


# -- the SVG is served only when it can do nothing ----------------------------------------------


def test_the_svg_is_served_as_the_bytes_its_record_names_under_the_server_s_policy(
    live: Live,
) -> None:
    status, headers, body = _get(live, f"{BASE}/{PART}/svg")
    assert status == 200
    assert body == SVG
    assert headers["content-type"] == "image/svg+xml"
    assert headers["x-content-type-options"] == "nosniff"
    policy = headers["content-security-policy"]
    assert policy == SECURITY_HEADERS["Content-Security-Policy"]
    # Opened on its own in a tab, the file is a document of this origin: the policy it comes
    # with allows no inline script and no handler, no object, and no script from elsewhere.
    directives = dict(part.strip().split(" ", 1) for part in policy.split(";"))
    assert directives["script-src"] == "'self'"
    assert directives["default-src"] == "'self'"
    assert directives["object-src"] == "'none'"
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    assert headers["cache-control"] == "no-store"


def _with(insert: bytes) -> bytes:
    """The plate's SVG with ``insert`` as the sheet's last child."""
    assert SVG.rstrip().endswith(b"</svg>")
    return SVG.rstrip()[: -len(b"</svg>")] + insert + b"\n</svg>\n"


M = MARKER.decode()
HOSTILE: dict[str, bytes] = {
    "a script": _with(f"<script>window.pwned = '{M}'</script>".encode()),
    "a script by reference": _with(f'<script href="/assets/app.js" data-m="{M}"/>'.encode()),
    "an event handler": SVG.replace(b"<svg ", f"<svg onload=\"alert('{M}')\" ".encode(), 1),
    "an event handler on a shape": _with(f'<rect width="1" height="1" onclick="{M}()"/>'.encode()),
    "a link out": _with(f'<a href="https://example.invalid/{M}"><text>x</text></a>'.encode()),
    "an external href on a shape": _with(
        f'<path d="M0 0 L1 1" href="https://example.invalid/{M}"/>'.encode()
    ),
    "an xlink href": SVG.replace(
        b"<svg ", b'<svg xmlns:xlink="http://www.w3.org/1999/xlink" ', 1
    ).replace(b"</svg>", f'<g xlink:href="https://example.invalid/{M}"/></svg>'.encode(), 1),
    "an embedded image": _with(f'<image href="https://example.invalid/{M}.png"/>'.encode()),
    "a use of another file": _with(f'<use href="https://example.invalid/{M}.svg#a"/>'.encode()),
    "foreign content": _with(
        f'<foreignObject width="9" height="9"><body xmlns="http://www.w3.org/1999/xhtml">'
        f'<iframe src="https://example.invalid/{M}"/></body></foreignObject>'.encode()
    ),
    "an element of another namespace": _with(
        f'<div xmlns="http://www.w3.org/1999/xhtml">{M}</div>'.encode()
    ),
    "a drawing's element name in another namespace": _with(
        f'<g xmlns="http://www.w3.org/1999/xhtml">{M}</g>'.encode()
    ),
    # Taken out of every namespace: the name alone is a drawing's, the element is no SVG one.
    "a drawing's element name in no namespace": _with(f'<g xmlns="">{M}</g>'.encode()),
    "an animation": _with(f'<set attributeName="href" to="javascript:{M}"/>'.encode()),
    "a style attribute": _with(
        f'<rect width="1" height="1" style="fill:url(https://example.invalid/{M})"/>'.encode()
    ),
    "a paint by reference": _with(
        f'<rect width="1" height="1" fill="url(https://example.invalid/{M}#p)"/>'.encode()
    ),
    "a style sheet that imports": SVG.replace(
        b"<style>", f'<style>@import "https://example.invalid/{M}.css";'.encode(), 1
    ),
    "a style sheet that loads": SVG.replace(
        b"<style>", f"<style>text{{background:url(https://example.invalid/{M})}}".encode(), 1
    ),
    "a style sheet with an escape": SVG.replace(
        b"<style>", f"<style>text{{background:\\75rl(//example.invalid/{M})}}".encode(), 1
    ),
    "a document type with an entity": SVG.replace(
        b"<svg ", f'<!DOCTYPE svg [<!ENTITY e "{M}">]>\n<svg '.encode(), 1
    ).replace(b"<title>", b"<title>&e;", 1),
    "a style sheet by processing instruction": SVG.replace(
        b"<svg ", f'<?xml-stylesheet href="https://example.invalid/{M}.css"?>\n<svg '.encode(), 1
    ),
    "another encoding": SVG.replace(b'encoding="UTF-8"', b'encoding="UTF-7"', 1)
    + f"<!-- {M} -->".encode(),
    "not XML": SVG.replace(b"</svg>", f"<g>{M}".encode(), 1),
    "another root": SVG.replace(b"<svg ", f'<html data-m="{M}" '.encode(), 1).replace(
        b"</svg>", b"</html>", 1
    ),
}


def test_every_hostile_file_differs_from_the_real_one_and_carries_the_marker() -> None:
    for name, data in HOSTILE.items():
        assert data != SVG, name
        assert MARKER in data, name
    assert drawings.svg_refusal(SVG) is None


@pytest.mark.parametrize("name", sorted(HOSTILE))
def test_an_svg_that_is_more_than_a_plain_drawing_is_refused_whole_though_its_record_names_it(
    run_dir: Path, live: Live, name: str
) -> None:
    reseal_svg(_folder(run_dir), HOSTILE[name])
    status, headers, body = _get(live, f"{BASE}/{PART}/svg")
    assert status == 422, (name, status, body[:200])
    assert headers["content-type"].startswith("application/json")
    assert MARKER not in body and b"<svg" not in body
    assert "is not a plain drawing, so it is not served" in json.loads(body)["error"]
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["sheet"]["state"] == "refused"
    assert "its drawing file is not served" in shown["why_not_for_manufacture"]
    assert _json(live, BASE)["drawings"][0]["sheet"] == "refused"


@pytest.mark.parametrize(
    "name",
    [
        "another encoding",
        "a document type with an entity",
        "a style sheet by processing instruction",
    ],
)
def test_a_file_no_parser_is_given_is_not_handed_to_the_checker_either(
    run_dir: Path, live: Live, name: str
) -> None:
    # Held before the checker parses it, as before the route serves it: no codec is loaded and
    # no entity expanded for a check, so nothing is checked and the reason says so.
    reseal_svg(_folder(run_dir), HOSTILE[name])
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["checks"] is None, shown["checks"]
    assert shown["stale"]["state"] == "unknown"
    assert "the drawing file is not handed to the checker" in shown["stale"]["reason"]


@pytest.mark.parametrize(
    "name", ["a script", "an event handler", "a link out", "foreign content", "an embedded image"]
)
def test_it_is_the_vocabulary_check_alone_that_refuses_a_sealed_hostile_file(
    run_dir: Path, live: Live, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the check taken out the route serves the file: the digest and the path let it by."""
    reseal_svg(_folder(run_dir), HOSTILE[name])
    monkeypatch.setattr(drawings, "svg_refusal", lambda data: None)
    status, _, body = _get(live, f"{BASE}/{PART}/svg")
    assert (status, body) == (200, HOSTILE[name])


@pytest.mark.parametrize(
    "plain",
    [
        _with(b'<circle cx="5" cy="5" r="2"/><line x1="0" y1="0" x2="4" y2="4"/>'),
        _with(b'<text x="1" y="1" data-hole="h1"><tspan x="1" y="2">M3 H7</tspan></text>'),
        _with(b'<g id="datum-a" class="datum"><polygon points="0,0 2,0 1,2"/></g>'),
        SVG.removeprefix(b'<?xml version="1.0" encoding="UTF-8"?>\n'),
    ],
    ids=["a circle and a line", "a text of spans", "a polygon in a group", "no declaration"],
)
def test_a_drawing_of_plain_shapes_and_text_a_later_sheet_may_draw_is_served(
    run_dir: Path, live: Live, plain: bytes
) -> None:
    reseal_svg(_folder(run_dir), plain)
    status, headers, body = _get(live, f"{BASE}/{PART}/svg")
    assert (status, body) == (200, plain)
    assert headers["content-type"] == "image/svg+xml"
