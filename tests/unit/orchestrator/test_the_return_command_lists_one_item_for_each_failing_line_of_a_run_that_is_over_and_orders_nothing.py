"""The return command lists one item per failing line of a run that is over; nothing is ordered.

``python -m physgate.orchestrator.bom_return raise RUN`` checks the lines of a run that has ended
against a price sheet and lists one item in the run's approval queue for each line that fails,
addressed to the electrical role, bound to the line and to the sha256 of the sheet's bytes
(ARCH-120). ``status RUN`` says what the queue holds for each: open, accepted with the person's
reason, or returned to the electrical role. The run here is one that asked which parts a person
has, whose plan counts each component, driven to its end by the real loop over stand-in
sessions. A run with no failing line is left byte for byte as it was.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from parts_rig import BRACKET, IMU, MOTOR, decide, find_all, rig, started
from plan_hold_rig import again

from physgate.orchestrator import bom_return
from physgate.orchestrator.plan import PieceCount
from physgate.orchestrator.queue import (
    DECISIONS_NAME,
    QUEUE_NAME,
    QueueResolution,
    bom_line_returns,
    read_queue,
)
from physgate.state.write_account import ACCOUNT_NAME

EXAMPLE = {"kind": "example"}
COMPONENTS = (
    MOTOR.model_copy(
        update={"quantity": PieceCount(value=2, unit="1"), "part_number": "JGA25-370"}
    ),
    IMU.model_copy(update={"quantity": PieceCount(value=1, unit="1"), "part_number": "BNO055"}),
    BRACKET.model_copy(update={"quantity": PieceCount(value=4, unit="1")}),
)
RECORDS = ("events.jsonl", "ledger.jsonl", QUEUE_NAME, DECISIONS_NAME, ACCOUNT_NAME)
CHANGE = "pick a motor that ships to Norway within four weeks"
WHY = "the brackets are cut in the workshop instead"


def _entry(node: str, number: str, **facts: Any) -> dict[str, Any]:  # noqa: ANN401
    held: dict[str, Any] = {
        "availability": {"status": "in_stock", "source": EXAMPLE},
        "unit_price": {"value": 12.5, "unit": "NOK", "source": EXAMPLE},
        "minimum_order_quantity": {"value": 1, "unit": "1", "source": EXAMPLE},
        "order_multiple": {"value": 1, "unit": "1", "source": EXAMPLE},
        "lead_time_to_norway": {"value": 7, "unit": "d", "scope": "norway", "source": EXAMPLE},
    }
    held.update(facts)
    return {
        "answers": [node],
        "description": f"a part for {node}",
        "maker": {"value": "A maker", "source": EXAMPLE},
        "maker_part_number": {"value": number, "source": EXAMPLE},
        "facts": held,
        "region": {"value": "eea", "source": EXAMPLE},
    }


LATE = {"value": 9, "unit": "week", "scope": "norway", "source": EXAMPLE}
GONE = {"status": "not_purchasable", "source": EXAMPLE}


def _sheet(
    path: Path, *, motor_late: bool = True, bracket_gone: bool = True, note: str = ""
) -> Path:
    """A sheet for the run's three lines: the motor late and the bracket gone, unless told not."""
    data = {
        "header": {
            "kind": "example fixture",
            "statement": "An example sheet for these rows, not live distributor data." + note,
            "written_for": "the rows' own node ids",
            "written_on": "2026-12-01",
        },
        "entries": [
            _entry(
                "control.motor_left",
                "JGA25-370",
                **({"lead_time_to_norway": LATE} if motor_late else {}),
            ),
            _entry("control.imu", "BNO055"),
            _entry("control.bracket", "BR-1", **({"availability": GONE} if bracket_gone else {})),
        ],
    }
    path.write_text(json.dumps(data))
    return path


def _ended(run_dir: Path) -> Path:
    """A run that asked, every part left to find, driven to its end by the loop."""
    the_rig = started(run_dir, COMPONENTS)
    assert again(the_rig) == "wait"
    find_all(run_dir)
    driven = rig(run_dir)
    assert again(driven) == "wait"
    owed = [one for one in read_queue(run_dir).open_items() if str(one.source) == "sign_off"]
    assert owed
    for one in owed:
        signed = decide(run_dir, one.item_id, None, verb="approve")
        assert isinstance(signed, QueueResolution), signed
    assert again(driven) == "done"
    return run_dir


def _bytes(run: Path) -> dict[str, bytes]:
    return {name: (run / name).read_bytes() for name in RECORDS if (run / name).exists()}


def _files(run: Path) -> dict[str, str]:
    """Every file under the run by its path, with the sha256 of its bytes."""
    return {
        str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(run.rglob("*"))
        if p.is_file()
    }


def _command(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, Any, Any]:
    status = bom_return.main(list(argv))
    out, err = capsys.readouterr()
    return status, (json.loads(out) if out else None), (json.loads(err) if err else None)


@pytest.fixture
def run(tmp_path: Path) -> Path:
    return _ended(tmp_path / "run")


def test_one_item_is_listed_for_each_failing_line_addressed_to_electrical_and_bound_to_the_sheet(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path
) -> None:
    sheet = _sheet(tmp_path / "sheet.json")
    before = len(read_queue(run).items)
    status, said, _ = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert status == 0
    sha = hashlib.sha256(sheet.read_bytes()).hexdigest()
    assert (said["lines"], said["failing"], said["sheet_sha256"]) == (3, 2, sha)
    assert said["addressed_to"] == "electrical" and said["ordered"] == bom_return.NOTHING_ORDERED
    motor, bracket = (one["binds"] for one in said["listed"])
    assert motor == {
        "node": "control.motor_left",
        "part_number": "JGA25-370",
        "quantity": {"value": 2, "unit": "1"},
        "failed": [
            {"rule": "lead_time", "message": "9 week to Norway is above the four-week limit"}
        ],
        "sheet_sha256": sha,
        "role": "electrical",
    }
    # A line the plan chose no part number for is a line all the same, and fails by its fact.
    assert (bracket["node"], bracket["part_number"]) == ("control.bracket", None)
    assert bracket["quantity"] == {"value": 4, "unit": "1"}
    assert bracket["failed"] == [{"rule": "availability", "message": "the part is not purchasable"}]
    items = read_queue(run).items[before:]
    assert [(i.source, i.item_id) for i in items] == [
        ("bom_line", one["item_id"]) for one in said["listed"]
    ]
    assert all(i.decision_required.startswith("For the electrical role: ") for i in items)
    assert [one.standing for one in bom_line_returns(run)] == ["open", "open"]


def test_a_run_with_no_failing_line_is_left_byte_for_byte_as_it_was(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path
) -> None:
    sheet = _sheet(tmp_path / "sheet.json", motor_late=False, bracket_gone=False)
    before = _files(run)
    status, said, _ = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert status == 0
    assert (said["lines"], said["failing"], said["listed"]) == (3, 0, [])
    assert _files(run) == before
    status, said, _ = _command(capsys, "status", str(run))
    assert status == 0 and said["items"] == [] and said["returned_to_electrical"] == []
    assert _files(run) == before


def test_the_same_failure_on_the_same_sheet_is_listed_once_and_another_sheet_lists_it_anew(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path
) -> None:
    sheet = _sheet(tmp_path / "sheet.json")
    _, first, _ = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    held = _bytes(run)
    _, again_said, _ = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert again_said["listed"] == first["listed"]
    assert _bytes(run) == held
    other = _sheet(tmp_path / "other.json", note=" Second edition.")
    _, anew, _ = _command(capsys, "raise", str(run), "--sheet", str(other))
    assert {one["item_id"] for one in anew["listed"]}.isdisjoint(
        one["item_id"] for one in first["listed"]
    )
    assert len(bom_line_returns(run)) == 4


def test_the_status_says_which_lines_went_back_to_electrical_and_which_were_accepted_and_why(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path
) -> None:
    sheet = _sheet(tmp_path / "sheet.json")
    _, said, _ = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    motor, bracket = (one["item_id"] for one in said["listed"])
    events = (run / "events.jsonl").read_bytes()
    assert isinstance(decide(run, motor, None, verb="reject", note=CHANGE), QueueResolution)
    assert isinstance(decide(run, bracket, None, verb="approve", note=WHY), QueueResolution)
    status, said, _ = _command(capsys, "status", str(run))
    assert status == 0
    assert said["returned_to_electrical"] == ["control.motor_left"]
    assert [(one["standing"], one["note"]) for one in said["items"]] == [
        ("returned", CHANGE),
        ("accepted", WHY),
    ]
    assert said["ordered"] == bom_return.NOTHING_ORDERED
    # Deciding wrote the decisions file and nothing of the run's log.
    assert (run / "events.jsonl").read_bytes() == events
    # The run opened again takes both as decisions that record only, and ends where it ended.
    assert again(rig(run)) == "done"
    taken = [
        json.loads(line)
        for line in (run / "events.jsonl").read_bytes()[len(events) :].splitlines()
        if json.loads(line)["kind"] == "decision_taken"
    ]
    assert [(one["item_id"], one["effect"], one["acts"]) for one in taken] == [
        (motor, "none", False),
        (bracket, "none", False),
    ]
    assert [one.standing for one in bom_line_returns(run)] == ["returned", "accepted"]


def test_a_run_that_is_not_over_is_refused_and_nothing_is_written(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    waiting = tmp_path / "waiting"
    the_rig = started(waiting, COMPONENTS)
    assert again(the_rig) == "wait"
    find_all(waiting)
    assert again(rig(waiting)) == "wait"  # its modules owe a sign-off: the run is not over
    before = _files(waiting)
    sheet = _sheet(tmp_path / "sheet.json")
    status, said, refused = _command(capsys, "raise", str(waiting), "--sheet", str(sheet))
    assert status == 2 and said is None
    assert "once its run is over" in refused["error"]
    assert _files(waiting) == before
    # And where no line fails: the question is asked of a run that is over, or not answered.
    passing = _sheet(tmp_path / "passing.json", motor_late=False, bracket_gone=False)
    status, said, refused = _command(capsys, "raise", str(waiting), "--sheet", str(passing))
    assert status == 2 and said is None
    assert "once its run is over" in refused["error"]
    assert _files(waiting) == before


def test_a_run_whose_parts_are_not_released_no_run_and_a_bad_sheet_are_each_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path
) -> None:
    sheet = _sheet(tmp_path / "sheet.json")
    held = tmp_path / "held"
    the_rig = started(held, COMPONENTS)
    assert again(the_rig) == "wait"
    status, _, refused = _command(capsys, "raise", str(held), "--sheet", str(sheet))
    assert status == 2 and "not released yet" in refused["error"]
    status, _, refused = _command(capsys, "raise", str(tmp_path / "nowhere"), "--sheet", str(sheet))
    assert status == 2 and refused["error"] == "no run-event log in the run directory"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"header": {}, "entries": []}))
    before = _files(run)
    status, _, refused = _command(capsys, "raise", str(run), "--sheet", str(bad))
    assert status == 2 and "not one this check reads" in refused["error"]
    assert _files(run) == before


def test_the_command_has_two_actions_and_its_help_says_nothing_is_ordered(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        bom_return.main(["--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "{raise,status}" in out
    assert "Nothing is ordered" in out and "no decision reaches a seller" in out
    with pytest.raises(SystemExit):
        bom_return.main(["order", "somewhere"])
