"""A line carries the plan's count and part number, and one with no part number is still a line.

A plan that says how many of each component the design needs gives each line to find that count
and, where it chose one, the maker's part number. The count is then the quantity needed, so the
minimum-order rule is judged with no file from a person. A component the plan gave no part
number is a line all the same, marked "part number not chosen" and never passed; a line whose
part number is not exactly the sheet's reads as not found in the sheet, since the sheet's
figures are of another part. A run recorded before a plan said either is read as it always was:
nothing is marked and no verdict moves.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from bom_helpers import ENCODER, count, entry, planned, sheet, sheet_data, write_json, write_run
from parts_bom_fixture import EVENT_LOG

from physgate.build.bom.check import (
    NOT_CHOSEN,
    NOT_COMPARED,
    Line,
    LineResult,
    check_line,
    check_lines,
    check_log,
    is_another_part,
    lines_of,
    lines_of_log,
)
from physgate.build.bom.cli import PLAN_GIVES, PLAN_GIVES_NEITHER
from physgate.build.bom.sheet import EXAMPLE_SHEET, load_sheet
from physgate.cli import main
from physgate.orchestrator.events import Event, parse_events
from physgate.orchestrator.replay import replay


def _log(lines: list[dict[str, Any]]) -> list[Event]:
    data = b"".join(json.dumps(one).encode() + b"\n" for one in lines)
    return parse_events(data, log="rows")


def _line(*, quantity: int | None = 2, part_number: str | None = "PN-1") -> Line:
    return Line(
        node=ENCODER,
        domain="electrical",
        label="Wheel encoder",
        quantity=None if quantity is None else count(quantity),
        part_number=part_number,
        planned=True,
    )


def _old_line() -> Line:
    return Line(node=ENCODER, domain="electrical", label="Wheel encoder")


# --- the lines -------------------------------------------------------------------------------


def test_a_line_of_a_plan_that_counts_carries_the_count_and_the_part_number() -> None:
    assert lines_of(replay(_log(planned(quantity=4, part_number="AS5600-ASOM")))) == (
        Line(
            node=ENCODER,
            domain="electrical",
            label="Wheel encoder",
            quantity=count(4),
            part_number="AS5600-ASOM",
            planned=True,
        ),
    )


def test_a_component_the_plan_gave_no_part_number_is_a_line_and_is_never_dropped() -> None:
    (only,) = lines_of(replay(_log(planned(part_number=None))))
    assert (only.node, only.part_number, only.planned) == (ENCODER, None, True)
    assert only.quantity == count(2)


def test_a_run_recorded_before_plans_counted_gives_its_lines_with_neither_and_unmarked() -> None:
    assert lines_of(replay(parse_events(EVENT_LOG, log="fixture"))) == (_old_line(),)
    assert _old_line().planned is False


def test_the_lines_and_the_verdicts_are_read_from_a_parsed_log_alone() -> None:
    log = _log(planned())
    held = sheet(entry([ENCODER]))
    assert lines_of_log(log) == lines_of(replay(log))
    assert check_log(log, held) == check_lines(lines_of(replay(log)), held, {})


# --- the plan's count is the quantity needed ----------------------------------------------------


@pytest.mark.parametrize(("needed", "verdict"), [(2, "passes"), (1, "fails")])
def test_the_minimum_order_rule_is_judged_with_the_plan_s_count(needed: int, verdict: str) -> None:
    # A minimum order of ten is exactly five times two, and above five times one.
    ten = {"value": 10, "unit": "1", "source": {"kind": "example"}}
    result = check_line(
        _line(quantity=needed), sheet(entry([ENCODER], minimum_order_quantity=ten)), None
    )
    assert result.verdict == verdict
    assert (result.quantity, result.quantity_by) == (count(needed), "plan")


def test_the_plan_s_count_stands_where_a_person_states_another() -> None:
    result = check_line(_line(quantity=2), sheet(entry([ENCODER])), count(7))
    assert (result.quantity, result.quantity_by) == (count(2), "plan")


def test_a_person_s_quantity_is_still_the_one_used_where_the_plan_gives_none() -> None:
    result = check_line(_old_line(), sheet(entry([ENCODER])), count(3))
    assert (result.quantity, result.quantity_by) == (count(3), "operator")
    assert check_line(_old_line(), sheet(entry([ENCODER])), None).quantity_by is None


# --- the part number ---------------------------------------------------------------------------


def test_a_line_with_no_part_number_is_marked_not_chosen_and_is_not_passed() -> None:
    result = check_line(_line(part_number=None), sheet(entry([ENCODER])), None)
    (mark,) = [one for one in result.findings if one.rule == "part_number"]
    assert mark.outcome == "not judged" and mark.message.startswith(NOT_CHOSEN)
    # Every other rule is met, so the mark alone keeps the line from passing.
    assert {one.outcome for one in result.findings if one.rule != "part_number"} == {"met"}
    assert result.verdict == "incomplete"
    # The sheet's part for the line is still shown, as a candidate.
    assert result.entry is not None


def test_a_rule_that_fails_still_fails_a_line_with_no_part_number() -> None:
    gone = {"status": "not_purchasable", "source": {"kind": "example"}}
    result = check_line(_line(part_number=None), sheet(entry([ENCODER], availability=gone)), None)
    assert result.verdict == "fails"


def test_a_line_of_a_run_recorded_before_is_not_marked_and_passes_as_it_did() -> None:
    result = check_line(_old_line(), sheet(entry([ENCODER])), count(1))
    assert [one.rule for one in result.findings] == [
        "availability",
        "lead_time",
        "minimum_order",
        "region",
    ]
    assert result.verdict == "passes"


def test_a_part_number_that_is_the_sheet_s_is_met_and_the_line_passes() -> None:
    result = check_line(_line(part_number="PN-1"), sheet(entry([ENCODER])), None)
    assert result.findings[0].rule == "part_number" and result.findings[0].outcome == "met"
    assert result.verdict == "passes"
    assert not is_another_part(result)


@pytest.mark.parametrize("number", ["pn-1", "PN-1A", "PN-10", "PN 1"])
def test_a_part_number_that_is_not_exactly_the_sheet_s_reads_as_not_found(number: str) -> None:
    # The sheet's part is not purchasable: were its figures judged, the line would fail.
    gone = {"status": "not_purchasable", "source": {"kind": "example"}}
    result = check_line(_line(part_number=number), sheet(entry([ENCODER], availability=gone)), None)
    assert result.entry is None and result.verdict == "incomplete"
    assert [(one.rule, one.outcome) for one in result.findings] == [("part_number", "not judged")]
    assert repr(number) in result.findings[0].message and "'PN-1'" in result.findings[0].message
    # No region is taken from another part's entry either.
    assert result.border.region == "unknown"
    assert is_another_part(result)


def test_a_sheet_entry_that_states_no_part_number_is_not_compared_and_is_judged_for_its_node() -> (
    None
):
    held = entry([ENCODER])
    held["maker_part_number"] = None
    result = check_line(_line(part_number="PN-1"), sheet(held), None)
    # Nothing to compare: the entry is the sheet's answer for the node, and its rules are judged.
    assert result.part_number == "sheet names none" and not is_another_part(result)
    assert result.entry is not None and result.verdict == "passes"
    assert [one.rule for one in result.findings] == [
        "availability",
        "lead_time",
        "minimum_order",
        "region",
    ]
    gone = {"status": "not_purchasable", "source": {"kind": "example"}}
    failing = entry([ENCODER], availability=gone)
    failing["maker_part_number"] = None
    assert check_line(_line(part_number="PN-1"), sheet(failing), None).verdict == "fails"


def test_how_the_plan_s_part_number_stands_is_said_for_every_line_of_a_plan_that_counts() -> None:
    held = sheet(entry([ENCODER]))
    assert check_line(_line(part_number="PN-1"), held, None).part_number == "same"
    assert check_line(_line(part_number="PN-2"), held, None).part_number == "another part"
    assert check_line(_line(part_number=None), held, None).part_number == "not chosen"
    other = sheet(entry(["another.node"]))
    assert check_line(_line(part_number="PN-1"), other, None).part_number == "not in sheet"
    assert check_line(_old_line(), held, None).part_number is None


# --- the committed example sheet, against lines of a plan that counts ---------------------------


def _shipped(node: str, part_number: str | None, quantity: int = 2) -> LineResult:
    line = Line(
        node=node,
        domain="electrical",
        label="a part",
        quantity=count(quantity),
        part_number=part_number,
        planned=True,
    )
    return check_line(line, load_sheet(EXAMPLE_SHEET), None)


def test_the_shipped_sheet_passes_the_one_part_it_numbers_under_that_number_and_no_other() -> None:
    same = _shipped("part.gearmotor", "3073")
    assert (same.part_number, same.verdict) == ("same", "passes")
    other = _shipped("part.gearmotor", "3074")
    assert (other.part_number, other.verdict, other.entry) == ("another part", "incomplete", None)


def test_the_shipped_sheet_still_fails_a_numbered_line_whose_entry_states_no_number() -> None:
    # Four of the sheet's five entries state no part number. A plan that numbers such a part
    # is judged on the sheet's entry for the node, so a line can still fail and be returned.
    wheel = _shipped("part.wheel", "POLOLU-1420")
    assert (wheel.part_number, wheel.verdict) == ("sheet names none", "fails")
    assert [one.message for one in wheel.findings if one.outcome == "fails"] == [
        "6 week to Norway is above the four-week limit"
    ]
    # The number changes no verdict there: each such line reads as the same node does for a run
    # recorded before plans counted, with the same quantity stated by a person.
    for node in ("part.wheel", "part.gear_stage", "part.control_board", "part.encoders"):
        numbered = _shipped(node, "A-NUMBER")
        older = check_line(
            Line(node=node, domain="electrical", label="a part"),
            load_sheet(EXAMPLE_SHEET),
            count(2),
        )
        assert numbered.part_number == "sheet names none"
        assert (numbered.verdict, numbered.missing) == (older.verdict, older.missing), node
        assert [(one.rule, one.outcome) for one in numbered.findings] == [
            (one.rule, one.outcome) for one in older.findings
        ]
    # And one the plan gave no number is marked, not passed, and still fails by its fact.
    bare = _shipped("part.wheel", None)
    assert (bare.part_number, bare.verdict) == ("not chosen", "fails")
    assert _shipped("part.gearmotor", None).verdict == "incomplete"


def test_a_line_the_sheet_does_not_name_is_not_found_and_still_marked_where_none_is_chosen() -> (
    None
):
    result = check_line(_line(part_number=None), sheet(entry(["another.node"])), None)
    assert result.entry is None and result.verdict == "incomplete"
    assert [one.rule for one in result.findings] == ["part_number"]
    assert not is_another_part(result)
    found = check_line(_line(part_number="PN-1"), sheet(entry(["another.node"])), None)
    assert found.findings == () and not is_another_part(found)


# --- the command -------------------------------------------------------------------------------


def _run(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, lines: list[dict[str, Any]], *extra: str
) -> tuple[int, str, str]:
    run_dir = write_run(tmp_path / "run", lines)
    held = write_json(tmp_path / "sheet.json", sheet_data(entry([ENCODER])))
    status = main(["bom", "check", str(run_dir), "--sheet", str(held), *extra])
    out, err = capsys.readouterr()
    return status, out, err


def test_the_table_shows_the_plan_s_part_number_and_count_and_passes_with_no_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out, _ = _run(capsys, tmp_path, planned(quantity=2, part_number="PN-1"))
    assert status == 0
    heading, _, row = out.splitlines()[out.splitlines().index("") + 1 :][:3]
    assert heading.split()[:6] == ["line", "domain", "part", "number", "needed", "available"]
    assert row.split()[:5] == [ENCODER, "electrical", "PN-1", "2", "(plan)"]
    assert "  plan's part number: PN-1" in out
    assert "  quantity needed: 2 (unit 1, the plan's count)" in out
    assert f"plan: {PLAN_GIVES}." in out
    assert "quantities: none given by a person" in out


def test_the_table_marks_a_line_with_no_part_number_and_the_command_does_not_pass(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out, _ = _run(capsys, tmp_path, planned(part_number=None))
    assert status == 3
    row = next(one for one in out.splitlines() if one.startswith(ENCODER + " "))
    assert "PART NUMBER NOT CHOSEN" in row and row.endswith("INCOMPLETE")
    assert f"  plan's part number: {NOT_CHOSEN}" in out
    assert f"  part number: not judged: {NOT_CHOSEN}: " in out


def test_the_data_names_the_plan_s_count_with_its_unit_and_who_gave_it(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out, _ = _run(capsys, tmp_path, planned(quantity=2, part_number=None), "--json")
    assert status == 3
    data = json.loads(out)
    (only,) = data["lines"]
    assert only["plan"] == {
        "quantity": {"value": 2, "unit": "1"},
        "part_number": None,
        "part_number_state": NOT_CHOSEN,
        "compared_with_sheet": "not chosen",
    }
    assert only["quantity_needed"] == {"value": 2, "unit": "1", "stated_by": "plan"}
    assert only["sheet_holds_another_part"] is False
    assert data["plan_gives"] == PLAN_GIVES


def test_the_data_says_when_the_sheet_holds_another_part_for_the_line(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out, _ = _run(capsys, tmp_path, planned(part_number="OTHER-9"), "--json")
    assert status == 3
    (only,) = json.loads(out)["lines"]
    assert (
        only["plan"]["part_number"] == "OTHER-9" and only["plan"]["part_number_state"] == "chosen"
    )
    assert (only["found_in_sheet"], only["sheet_holds_another_part"]) == (False, True)
    assert only["plan"]["compared_with_sheet"] == "another part"
    assert only["facts"] is None and only["verdict"] == "incomplete"


def test_the_table_says_when_the_sheet_states_no_part_number_and_the_plan_s_is_not_compared(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    run_dir = write_run(tmp_path / "run", planned(part_number="PN-1"))
    held = entry([ENCODER])
    held["maker_part_number"] = None
    path = write_json(tmp_path / "sheet.json", sheet_data(held))
    assert main(["bom", "check", str(run_dir), "--sheet", str(path)]) == 0
    out = capsys.readouterr().out
    assert f"  part number: not compared: {NOT_COMPARED}" in out
    assert main(["bom", "check", str(run_dir), "--sheet", str(path), "--json"]) == 0
    (only,) = json.loads(capsys.readouterr().out)["lines"]
    assert only["plan"]["compared_with_sheet"] == "sheet names none"


def test_a_person_s_quantity_for_a_line_the_plan_counts_is_refused_and_nothing_is_printed(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    given = write_json(
        tmp_path / "quantities.json",
        {"stated_by": "the operator", "quantities": {ENCODER: {"value": 9, "unit": "1"}}},
    )
    status, out, err = _run(capsys, tmp_path, planned(), "--quantities", str(given))
    assert status == 2 and out == ""
    assert json.loads(err) == {
        "error": "the quantities name a line the run's plan already counts",
        "nodes": ENCODER,
    }


def test_a_run_recorded_before_is_printed_with_no_plan_s_figures_and_unmarked(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out, _ = _run(capsys, tmp_path, [dict(one) for one in json_lines()], "--json")
    assert status == 3  # as before: no quantity needed is recorded
    data = json.loads(out)
    (only,) = data["lines"]
    assert only["plan"] is None and only["quantity_needed"] is None
    assert [one["rule"] for one in only["findings"]] == [
        "availability",
        "lead_time",
        "minimum_order",
        "region",
    ]
    assert data["plan_gives"] == PLAN_GIVES_NEITHER
    status, out, _ = _run(capsys, tmp_path, [dict(one) for one in json_lines()])
    row = next(one for one in out.splitlines() if one.startswith(ENCODER + " "))
    assert row.split()[2:4] == ["-", "-"] and NOT_CHOSEN.upper() not in out


def json_lines() -> list[dict[str, Any]]:
    """The fixture run's lines as its log holds them."""
    return [json.loads(line) for line in EVENT_LOG.splitlines()]
