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

from physgate.build.bom.sheet import EXAMPLE_SHEET, MAX_FIGURE
from physgate.orchestrator import bom_return
from physgate.orchestrator import queue as queue_module
from physgate.orchestrator.plan import Component, PieceCount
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


def _entry(node: str, number: str | None, **facts: Any) -> dict[str, Any]:  # noqa: ANN401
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
        "maker_part_number": None if number is None else {"value": number, "source": EXAMPLE},
        "facts": held,
        "region": {"value": "eea", "source": EXAMPLE},
    }


LATE = {"value": 9, "unit": "week", "scope": "norway", "source": EXAMPLE}
GONE = {"status": "not_purchasable", "source": EXAMPLE}


def _sheet(
    path: Path,
    *,
    motor_late: bool = True,
    bracket_gone: bool = True,
    note: str = "",
    motor_number: str | None = "JGA25-370",
    motor: dict[str, Any] | None = None,
) -> Path:
    """A sheet for the run's three lines: the motor late and the bracket gone, unless told not.

    ``motor_number`` is the part number the sheet's motor entry states (``None``: it states
    none), and ``motor`` replaces facts of the motor's entry.
    """
    motor_facts: dict[str, Any] = {"lead_time_to_norway": LATE} if motor_late else {}
    motor_facts.update(motor or {})
    data = {
        "header": {
            "kind": "example fixture",
            "statement": "An example sheet for these rows, not live distributor data." + note,
            "written_for": "the rows' own node ids",
            "written_on": "2026-12-01",
        },
        "entries": [
            _entry("control.motor_left", motor_number, **motor_facts),
            _entry("control.imu", "BNO055"),
            _entry("control.bracket", "BR-1", **({"availability": GONE} if bracket_gone else {})),
        ],
    }
    path.write_text(json.dumps(data))
    return path


def _ended(run_dir: Path, components: tuple[Component, ...] = COMPONENTS) -> Path:
    """A run that asked, every part left to find, driven to its end by the loop."""
    the_rig = started(run_dir, components)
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
        "compared_with_sheet": "same",
    }
    # A line the plan chose no part number for is a line all the same, and fails by its fact.
    assert (bracket["node"], bracket["part_number"]) == ("control.bracket", None)
    assert bracket["compared_with_sheet"] == "not chosen"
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


def test_a_line_whose_sheet_entry_states_no_part_number_is_said_to_be_judged_for_its_node(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path
) -> None:
    # The sheet's motor entry states no part number: its figures are the node's, and the plan's
    # part number was never compared with anything. The item must not say the plan's part failed.
    sheet = _sheet(tmp_path / "sheet.json", motor_number=None)
    status, said, _ = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert status == 0
    motor = next(one for one in said["listed"] if one["binds"]["node"] == "control.motor_left")
    assert motor["binds"]["part_number"] == "JGA25-370"
    assert motor["binds"]["compared_with_sheet"] == "sheet names none"
    (item,) = [one for one in read_queue(run).items if one.item_id == motor["item_id"]]
    for text in (item.decision_required, item.artefact_diff):
        assert "JGA25-370 not compared" in text, text
        assert "the sheet's figures for the node control.motor_left" in text, text
        assert "part number JGA25-370, " not in text, text
    # Where the sheet states the plan's own number, the item says the two are the same part.
    same = _sheet(tmp_path / "same.json", note=" Same number.")
    _, said, _ = _command(capsys, "raise", str(run), "--sheet", str(same))
    motor = next(one for one in said["listed"] if one["binds"]["node"] == "control.motor_left")
    assert motor["binds"]["compared_with_sheet"] == "same"
    (item,) = [one for one in read_queue(run).items if one.item_id == motor["item_id"]]
    assert "part number JGA25-370, the one the sheet's entry states" in item.artefact_diff


#: A figure of 5001 digits, past what Python turns into text by default.
_HUGE = "1" + "0" * 5000


_MOQ = {"unit": "1", "source": EXAMPLE}


@pytest.mark.parametrize(
    "motor",
    [
        {"minimum_order_quantity": {**_MOQ, "value": MAX_FIGURE + 1}},
        {"lead_time_to_norway": {**LATE, "value": MAX_FIGURE + 1}},
        {"minimum_order_quantity": {**_MOQ, "value": 10**420}},
        {"lead_time_to_norway": {**LATE, "value": 10**420}},
        {"minimum_order_quantity": {**_MOQ, "value": 123456789123}},
    ],
    ids=[
        "minimum_order_past_the_bound",
        "lead_time_past_the_bound",
        "minimum_order_420_digits",
        "lead_time_420_digits",
        "minimum_order_5001_digits",
    ],
)
def test_a_sheet_with_a_figure_too_large_to_be_one_is_refused_with_words_and_nothing_is_written(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path, motor: dict[str, Any]
) -> None:
    sheet = _sheet(tmp_path / "sheet.json", motor=motor)
    if "123456789123" in sheet.read_text():
        sheet.write_text(sheet.read_text().replace("123456789123", _HUGE))
    before = _files(run)
    status, said, refused = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert status == 2 and said is None
    assert "the price sheet is not one this check reads" in refused["error"]
    assert _files(run) == before


@pytest.mark.parametrize(
    "motor",
    [
        {"minimum_order_quantity": {**_MOQ, "value": MAX_FIGURE}},
        {"lead_time_to_norway": {**LATE, "value": MAX_FIGURE}},
    ],
    ids=["minimum_order_at_the_bound", "lead_time_at_the_bound"],
)
def test_a_figure_at_the_bound_is_read_and_judged(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path, motor: dict[str, Any]
) -> None:
    sheet = _sheet(tmp_path / "sheet.json", motor=motor)
    status, said, refused = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert status == 0, refused
    motor_line = next(one for one in said["listed"] if one["binds"]["node"] == "control.motor_left")
    failed = motor_line["binds"]["failed"]
    assert any(str(MAX_FIGURE) in one["message"] for one in failed), failed


def test_the_example_sheet_is_labelled_example_prices_however_its_path_is_spelled(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, run: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    status, said, _ = _command(capsys, "raise", str(run))
    assert status == 0 and said.get("prices") == bom_return.EXAMPLE_PRICES
    monkeypatch.chdir(EXAMPLE_SHEET.parent)
    status, said, _ = _command(capsys, "raise", str(run), "--sheet", EXAMPLE_SHEET.name)
    assert status == 0 and said.get("prices") == bom_return.EXAMPLE_PRICES
    # Another sheet is not called the example, whatever it says of itself.
    status, said, _ = _command(capsys, "raise", str(run), "--sheet", str(_sheet(tmp_path / "s")))
    assert status == 0 and "prices" not in said


def test_the_lines_listed_are_those_of_the_log_read_under_the_run_s_lock(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    run: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The same run, ended with another part number for the motor: the sheet states the old one,
    # so in that log the motor's line is another part, read as not in the sheet, and passes no
    # verdict that fails. The log is put in place as the raise reads it under the lock.
    other = _ended(
        tmp_path / "other",
        (COMPONENTS[0].model_copy(update={"part_number": "JGA25-999"}), *COMPONENTS[1:]),
    )
    swapped = (other / "events.jsonl").read_bytes()
    read = queue_module.events_of_run

    def swap_then_read(run_dir: Path) -> Any:  # noqa: ANN401 - the reader's own answer
        (Path(run_dir) / "events.jsonl").write_bytes(swapped)
        return read(run_dir)

    monkeypatch.setattr(queue_module, "events_of_run", swap_then_read)
    sheet = _sheet(tmp_path / "sheet.json")
    status, said, refused = _command(capsys, "raise", str(run), "--sheet", str(sheet))
    assert status == 0, refused
    assert [one["binds"]["node"] for one in said["listed"]] == ["control.bracket"]
    assert said["failing"] == 1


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
