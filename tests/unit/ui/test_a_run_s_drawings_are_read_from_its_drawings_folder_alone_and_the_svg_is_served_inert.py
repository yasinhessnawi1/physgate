"""A run's drawings are read from its drawings folder alone, and its SVG is served only inert.

The drawing here is a real one: the committed chassis plate's, as ``physgate drawing make``
composed it, copied into a run's ``drawings/plate`` folder. The routes are asked over a live
server on loopback, so every row reads the answer a page would get, headers included.

Three things are held. What is shown is the drawings package's own reading: its record, its
checker's lines, stale when the part's hash moved. Nothing is read outside the part's folder:
not through a link, not by a name with a separator, and no file that is not the bytes the record
names. And the SVG, a file a run produced, is served only when it is a plain drawing: each
hostile file below is sealed again by its record first, so the digest passes and it is the
vocabulary check alone that refuses it; with that check taken out, the same file is served.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ui_drawings_rig import (
    FIXTURE,
    PART,
    edit_json,
    plant_drawing,
    record_sha256,
    reseal_svg,
    write_release,
)
from ui_rig import RECORDER, Live, context_over, fake_ui, serving, write_run

from physgate.build.drawings.check import check_drawing
from physgate.build.drawings.record import TITLE_FIELDS, DrawingRecord, PartName, load_drawing
from physgate.orchestrator.exceptions import QueueError
from physgate.ui import drawings
from physgate.ui.exceptions import GuardRefusedError
from physgate.ui.routes import PARAMETERS
from physgate.ui.server import SECURITY_HEADERS
from physgate.ui.table import ROUTES

RUN = "run-drawn"
BASE = f"/api/runs/0/{RUN}/drawings"
SVG = (FIXTURE / "plate.svg").read_bytes()
#: A string a hostile file carries, which no answer may send back.
MARKER = b"HOSTILE-MARKER-7f3a"


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    """A run under ``tmp_path/root`` holding the plate's drawing."""
    run = tmp_path / "root" / RUN
    write_run(run, RUN)
    plant_drawing(run)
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
                "release": "none",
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
    findings = check_drawing(folder / "plate.drawing.json", folder / "plate.result.json")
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


def test_a_drawing_whose_part_s_hash_moved_reads_stale_everywhere(
    run_dir: Path, live: Live
) -> None:
    moved = "sha256:" + "ab" * 32

    def change(part: dict[str, Any]) -> None:
        part["geometry_hash"] = moved

    edit_json(_folder(run_dir) / "plate.result.json", change)
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["stale"]["state"] == "stale"
    assert shown["stale"]["part_now"] == moved
    assert shown["stale"]["made_from"] != moved
    assert [line["verdict"] for line in shown["checks"] if line["check"] == "part"] == ["stale"]
    assert "it is stale: the part changed after it was made" in shown["why_not_for_manufacture"]
    (row,) = _json(live, BASE)["drawings"]
    assert row["stale"] == "stale"
    assert row["checks"]["stale"] == 1


def test_with_no_part_s_record_beside_it_a_drawing_is_never_said_to_be_current(
    run_dir: Path, live: Live
) -> None:
    (_folder(run_dir) / "plate.result.json").unlink()
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["checks"] is None
    assert shown["stale"]["state"] == "unknown"
    assert shown["stale"]["part_now"] is None
    assert "plate.result.json" in shown["stale"]["reason"]
    assert "it has not been checked against the part" in shown["why_not_for_manufacture"]
    (row,) = _json(live, BASE)["drawings"]
    assert (row["stale"], row["checks"]) == ("unknown", None)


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


def test_a_field_a_later_record_layout_adds_reaches_the_answer(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole record is sent as its reader returned it, whatever layout that reader read."""
    added = {"schema": 2, "datum": {"letter": "A", "face": "bottom"}}

    class Later:
        """The record as read, with what a later layout adds in what it dumps."""

        def __init__(self, read: DrawingRecord) -> None:
            self._read = read

        def __getattr__(self, name: str) -> object:
            return getattr(self._read, name)

        def model_dump(self, **how: Any) -> dict[str, Any]:  # noqa: ANN401 - pydantic's own
            return {**self._read.model_dump(**how), **added}

    def later(path: Path) -> Later:
        return Later(load_drawing(path))

    monkeypatch.setattr(drawings, "load_drawing", later)
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["record"]["schema"] == 2
    assert shown["record"]["datum"] == {"letter": "A", "face": "bottom"}
    assert shown["checks"] is not None
    # A drawing of a later layout, current, passing and released, is the one case nothing
    # stands against.
    assert shown["why_not_for_manufacture"] == ["no person has released it"]
    # A release file alone changes nothing; the queue's word does.
    write_release(_folder(run_dir))
    forged = _json(live, f"{BASE}/{PART}")
    assert (forged["release"]["state"], forged["not_for_manufacture"]) == ("unconfirmed", True)
    monkeypatch.setattr(drawings, "_released_by_queue", lambda *asked: True)
    released = _json(live, f"{BASE}/{PART}")
    assert released["release"]["state"] == "released"
    assert (released["not_for_manufacture"], released["why_not_for_manufacture"]) == (False, [])


# -- the release ---------------------------------------------------------------------------------


def test_without_a_sign_off_a_drawing_is_not_released_and_not_for_manufacture(
    live: Live,
) -> None:
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["release"] == {"state": "none", "item": None, "decision": None, "reason": None}
    assert shown["not_for_manufacture"] is True
    assert "no person has released it" in shown["why_not_for_manufacture"]


def test_a_release_file_the_queue_holds_no_approval_for_releases_nothing_and_is_said_to_be_forged(
    run_dir: Path, live: Live
) -> None:
    """Whoever can write the run's folder can write this file: it is never taken at its word."""
    write_release(_folder(run_dir))
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["release"]["state"] == "unconfirmed"
    assert "the release file does not match the queue" in shown["release"]["reason"]
    assert (shown["release"]["item"], shown["release"]["decision"]) == ("Q-0007", "approve")
    assert "no person has released it" in shown["why_not_for_manufacture"]
    assert shown["not_for_manufacture"] is True
    (row,) = _json(live, BASE)["drawings"]
    assert (row["release"], row["not_for_manufacture"]) == ("unconfirmed", True)


def test_only_the_queue_s_answer_releases_and_it_is_asked_about_the_record_as_it_lies_now(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Released with no file at all when the queue says so; and a drawing made again is not."""
    folder = _folder(run_dir)
    approved = record_sha256(folder)
    asked: list[tuple[str, str]] = []

    def queue(context: object, run: Path, part: str, sha256: str) -> bool:
        asked.append((part, sha256))
        return (run, part, sha256) == (run_dir, PART, approved)

    monkeypatch.setattr(drawings, "_released_by_queue", queue)
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["release"]["state"] == "released"
    assert asked == [(PART, approved)]
    assert "no person has released it" not in shown["why_not_for_manufacture"]
    # A drawing of the first record layout carries no tolerance: released, it is still not for
    # manufacture, and the answer says why.
    assert shown["why_not_for_manufacture"] == ["it carries no tolerance, fit or datum"]

    def again(record: dict[str, Any]) -> None:
        record["shown"] += " "

    edit_json(folder / "plate.drawing.json", again)
    write_release(folder, record=approved)
    regenerated = _json(live, f"{BASE}/{PART}")
    assert asked[-1] == (PART, record_sha256(folder)) != (PART, approved)
    assert regenerated["release"]["state"] == "other_record"
    assert "no person has released it" in regenerated["why_not_for_manufacture"]


def test_a_run_whose_queue_holds_no_release_item_releases_nothing_whatever_a_file_says(
    run_dir: Path, live: Live
) -> None:
    """With the queue's function or without it: this run's queue holds no item at all."""
    folder = _folder(run_dir)
    context = context_over(run_dir.parent, ui_root=fake_ui(run_dir.parent.parent / "other"))
    assert drawings._released_by_queue(context, run_dir, PART, record_sha256(folder)) is False
    for decision in ("approve", "reject", "choose"):
        write_release(folder, decision=decision)
        assert _json(live, f"{BASE}/{PART}")["release"]["state"] != "released"


class _Standing:
    def __init__(self, released: object) -> None:
        self.released = released


@pytest.mark.parametrize(
    ("answer", "released"),
    [
        (_Standing(True), True),
        (_Standing(False), False),
        # Only exactly a release releases: not a truthy word, not an answer with no such field.
        (_Standing("released"), False),
        (_Standing(1), False),
        (object(), False),
        (None, False),
        (QueueError("the queue holds a line the writer could not have written"), False),
    ],
    ids=[
        "released",
        "not",
        "a-word",
        "a-number",
        "no-field",
        "nothing",
        "a-queue-that-does-not-read",
    ],
)
def test_the_queue_s_own_function_is_asked_about_this_part_and_these_bytes_and_only_it_releases(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch, answer: object, released: bool
) -> None:
    folder = _folder(run_dir)
    asked: list[tuple[Path, str, str]] = []

    def queue_released(run: Path, part: str, sha256: str) -> object:
        asked.append((run, part, sha256))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(drawings, "_QUEUE_RELEASED", queue_released)
    # A release file that claims an approval is there in every case: it decides nothing.
    write_release(folder)
    shown = _json(live, f"{BASE}/{PART}")
    assert asked == [(run_dir, PART, record_sha256(folder))]
    assert shown["release"]["state"] == ("released" if released else "unconfirmed")
    assert ("no person has released it" in shown["why_not_for_manufacture"]) is not released


def test_a_queue_with_no_such_function_releases_nothing(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(drawings, "_QUEUE_RELEASED", None)
    write_release(_folder(run_dir))
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "unconfirmed"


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
    assert (status, body) == (200, SVG)


def test_the_guard_s_refusal_of_a_read_is_never_turned_into_a_row(
    run_dir: Path, live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuses(*asked: object) -> object:
        raise GuardRefusedError("a request opened a file outside the roots it may read")

    monkeypatch.setattr(drawings, "check_drawing", refuses)
    for target in (BASE, f"{BASE}/{PART}"):
        status, _, body = _get(live, target)
        assert status == 500, (target, status, body[:200])


@pytest.mark.parametrize(
    ("made", "state"),
    [
        (lambda folder: write_release(folder, record="0" * 64), "other_record"),
        (lambda folder: write_release(folder, decision="reject"), "not_released"),
        (lambda folder: write_release(folder, decision="APPROVE"), "unreadable"),
        (lambda folder: (folder / "plate.release.json").write_text("[]\n"), "unreadable"),
        (lambda folder: (folder / "plate.release.json").write_text("{nope\n"), "unreadable"),
        (
            lambda folder: (folder / "plate.release.json").write_text(
                json.dumps({"record_sha256": record_sha256(folder), "decision": "approve"})
            ),
            "unreadable",
        ),
        (
            lambda folder: (folder / "plate.release.json").symlink_to(
                write_release(folder).rename(folder / "elsewhere.json")
            ),
            "unreadable",
        ),
    ],
    ids=["another-record", "rejected", "another-spelling", "a-list", "not-json", "no-item", "link"],
)
def test_a_sign_off_that_is_not_an_approval_of_these_bytes_is_no_release(
    run_dir: Path,
    live: Live,
    made: Any,
    state: str,  # noqa: ANN401 - a row's own edit
) -> None:
    made(_folder(run_dir))
    shown = _json(live, f"{BASE}/{PART}")
    assert shown["release"]["state"] == state
    assert shown["release"]["reason"]
    assert "no person has released it" in shown["why_not_for_manufacture"]
    assert shown["not_for_manufacture"] is True
    assert _json(live, BASE)["drawings"][0]["release"] == state


def test_a_release_file_left_from_before_a_drawing_was_made_again_names_another_record(
    run_dir: Path, live: Live
) -> None:
    folder = _folder(run_dir)
    write_release(folder)
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "unconfirmed"

    def touch(record: dict[str, Any]) -> None:
        record["shown"] += " "

    edit_json(folder / "plate.drawing.json", touch)
    assert _json(live, f"{BASE}/{PART}")["release"]["state"] == "other_record"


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
