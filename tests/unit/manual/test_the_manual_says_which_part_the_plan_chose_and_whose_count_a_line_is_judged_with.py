"""The manual says which part the plan chose, whose count a line is judged with, and what it omits.

A plan can count each component and choose a maker's part number. The manual then prints that
number under the line's check, and says so where the price sheet states none to compare it with.
A person's quantities may not name a line the plan already counts: the manual refuses them, as
the bill of materials' own command does, rather than judge with one count and name the other's
author. The wiring says that a part's value and footprint are not in its tables.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from manual_helpers import FIXTURE, assemble, copy_fixture, edit_json, manual_of, section

from physgate.build.bom.check import NOT_COMPARED
from physgate.cli import main

FOUND = "electrical.wheel_encoder"
NAME = "electrical.wheel\\_encoder"
PACK = "electrical.battery_pack"


def _planned(
    where: Path, *, number: str | None = "ENC-12", count: int | None = 7, others: int | None = 1
) -> Path:
    """The fixture folder, its plan counting every component and choosing the encoder's part."""
    folder = copy_fixture(where)
    lines = [json.loads(one) for one in (folder / "events.jsonl").read_text().splitlines()]
    [plan] = [one for one in lines if one["kind"] == "decomposed"]
    for component in plan["components"]:
        held = count if component["node"] == FOUND else others
        if held is not None:
            component["quantity"] = {"value": held, "unit": "1"}
        if component["node"] == FOUND and number is not None:
            component["part_number"] = number
    (folder / "events.jsonl").write_text("".join(json.dumps(one) + "\n" for one in lines))
    (folder / "quantities.json").unlink()
    return folder


def _states(folder: Path, value: int, *nodes: str) -> None:
    """A person's quantities for ``nodes``, in the fixture's own form."""
    told = json.loads((FIXTURE / "quantities.json").read_text(encoding="utf-8"))
    told["quantities"] = {node: {"value": value, "unit": "1"} for node in nodes}
    (folder / "quantities.json").write_text(json.dumps(told), encoding="utf-8")


def _also_finds_the_pack(folder: Path) -> None:
    """The folder's run with the battery pack left to find too, so that two lines are checked.

    Its decision states nothing then, its write and the revision that took are gone, and the
    release's digest is made again from what is left, so replay takes the log as a run's.
    """
    log = folder / "events.jsonl"
    lines = [json.loads(one) for one in log.read_text().splitlines()]
    [plan] = [one for one in lines if one["kind"] == "decomposed"]
    place = [one["node"] for one in plan["components"]].index(PACK) + 1
    kept = [one for one in lines if one.get("node_id") != PACK]
    for seq, one in enumerate(kept):
        one["seq"] = seq
        if one["kind"] == "decision_taken" and one["item_id"].endswith(f"-{place}"):
            one.update(position="find", effect="find")
            del one["parts_sha256"]
        if one.get("node_id") == "mechanical.chassis_plate":
            at = "expected_revision" if "expected_revision" in one else "revision"
            one[at] -= 1
    [release] = [one for one in kept if one["kind"] == "parts_released"]
    release["components"][place - 1].update(choice="find", parts=None)
    labels = {one["node"]: one["label"] for one in plan["components"]}
    stated = [
        {
            "node": one["node"],
            "label": labels[one["node"]],
            "choice": one["choice"],
            "declared": (one["parts"] or {}).get("declared", {}),
            "texts": (one["parts"] or {}).get("texts", []),
        }
        for one in release["components"]
    ]
    record = json.dumps({"components": stated}, sort_keys=True, separators=(",", ":")).encode()
    release.update(record_sha256=hashlib.sha256(record).hexdigest(), record_length=len(record))
    log.write_text("".join(json.dumps(one) + "\n" for one in kept))


def _parts(folder: Path, out: Path, capsys: pytest.CaptureFixture[str]) -> str:
    return section(manual_of(folder, out, capsys), "## Parts list")


# --- whose count ----------------------------------------------------------------------------------


def test_a_quantity_for_a_line_the_plan_counts_is_refused_and_nothing_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in")
    _states(folder, 2, FOUND)
    status, refusal = assemble(folder, tmp_path / "out", capsys)
    assert status == 2 and refusal is not None
    assert (
        f"quantities.json names a line the run's plan already counts: {FOUND}" in refusal["error"]
    )
    assert not (tmp_path / "out" / "manual.md").exists()


def test_the_bill_of_materials_command_refuses_the_same_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in")
    _states(folder, 2, FOUND)
    given = ("--sheet", str(folder / "price_sheet.json"))
    more = ("--quantities", str(folder / "quantities.json"))
    assert main(["bom", "check", str(folder), *given, *more]) == 2
    told = json.loads(capsys.readouterr().err)
    assert told == {
        "error": "the quantities name a line the run's plan already counts",
        "nodes": FOUND,
    }


def test_the_plan_s_own_count_is_said_to_be_the_plan_s_and_the_line_can_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = _parts(_planned(tmp_path / "in"), tmp_path / "out", capsys)
    assert "Quantities needed: as the run's plan counts them.\n" in parts
    assert "no line can pass" not in parts
    assert f"Check of {NAME}: passes." in parts
    assert "against 7 needed" in parts


def test_an_empty_file_of_quantities_does_not_make_its_author_the_source_of_the_plan_s_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in")
    _states(folder, 2)
    parts = _parts(folder, tmp_path / "out", capsys)
    assert "Quantities needed: as the run's plan counts them.\n" in parts
    assert "as stated by" not in parts


def test_where_the_plan_counts_some_lines_alone_the_others_are_said_to_have_no_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in", others=None)
    _also_finds_the_pack(folder)
    parts = _parts(folder, tmp_path / "out", capsys)
    assert (
        "Quantities needed: as the run's plan counts them; a line the plan does not count has "
        "none, so its minimum order is not judged and it cannot pass.\n" in parts
    )
    assert f"Check of {NAME}: passes." in parts


def test_where_the_plan_counts_some_lines_and_a_person_another_both_are_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in", others=None)
    _also_finds_the_pack(folder)
    _states(folder, 2, PACK)
    parts = _parts(folder, tmp_path / "out", capsys)
    assert (
        "Quantities needed: as the run's plan counts them; for a line the plan does not count, "
        "as stated by the fixture's operator.\n" in parts
    )


# --- which part -----------------------------------------------------------------------------------


def test_a_part_number_the_sheet_does_not_state_is_printed_and_said_not_to_be_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in", number="AMT102-V")

    def without(sheet: dict[str, Any]) -> None:
        for entry in sheet["entries"]:
            entry["maker_part_number"] = None

    edit_json(folder / "price_sheet.json", without)
    parts = _parts(folder, tmp_path / "out", capsys)
    assert (
        f"Check of {NAME}: passes.\n- the plan's part number: AMT102-V\n"
        f"- part number: not compared: {NOT_COMPARED}\n" in parts
    )


def test_a_part_number_of_a_line_the_sheet_does_not_hold_is_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _planned(tmp_path / "in", number="AMT102-V")
    edit_json(
        folder / "price_sheet.json", lambda d: d["entries"][0].update(answers=["another.node"])
    )
    parts = _parts(folder, tmp_path / "out", capsys)
    assert "- the plan's part number: AMT102-V\n- not found in the price sheet" in parts


def test_a_part_the_plan_chose_no_number_for_says_so_and_one_the_sheet_states_is_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unchosen = _parts(_planned(tmp_path / "a", number=None), tmp_path / "out-a", capsys)
    assert "- the plan's part number: not chosen\n" in unchosen
    same = _parts(_planned(tmp_path / "b"), tmp_path / "out-b", capsys)
    assert "- the plan's part number: ENC-12\n" in same
    assert NOT_COMPARED not in unchosen + same


def test_a_run_recorded_before_plans_counted_prints_its_parts_as_it_did(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = _parts(FIXTURE, tmp_path / "out", capsys)
    assert "part number" not in parts
    assert "Quantities needed: as stated by the fixture's operator.\n" in parts


# --- what the wiring leaves out -------------------------------------------------------------------


def test_the_wiring_says_that_values_and_footprints_are_not_shown_and_where_they_are(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wiring = section(manual_of(FIXTURE, tmp_path / "out", capsys), "## Wiring")
    assert "its value and its footprint are not shown here" in wiring
    assert "are in the netlist file named with each table" in wiring
    assert "From wiring/board.net" in wiring
