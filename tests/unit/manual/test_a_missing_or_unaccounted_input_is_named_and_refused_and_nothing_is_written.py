"""A missing or unaccounted input is named and refused, and nothing is written.

The manual never leaves a section out because an input is not there: a drawing, an SVG or a
netlist a close-out names and the folder lacks, a design with an electrical component and no
wiring, and, where every component has a close-out, anything the folder holds that none of them
accounts for, are each refused with the input named. So is an order with a hole or a loop in
it, and an output folder that would overwrite a manual or become an input. A refusal writes
nothing. Only a component's close-out may be absent: that row is with the close-outs' own.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from manual_helpers import BATTERY, DRIVER, ENCODER, PLATE, assemble, copy_fixture, edit_json
from parts_bom_fixture import LINES


def _gone(name: str) -> Callable[[Path], None]:
    def change(folder: Path) -> None:
        (folder / name).unlink()

    return change


def _json(name: str, change: Callable[[Any], Any]) -> Callable[[Path], None]:
    def apply(folder: Path) -> None:
        edit_json(folder / name, change)

    return apply


def _steps(name: str, steps: list[dict[str, Any]] | None) -> Callable[[Path], None]:
    return _json(name, lambda d: d.update(steps=steps))


def _write(name: str, data: bytes) -> Callable[[Path], None]:
    def change(folder: Path) -> None:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)

    return change


def _no_wiring(folder: Path) -> None:
    edit_json(folder / DRIVER, lambda d: d.update(netlists=[]))
    (folder / "wiring/board.net").unlink()


def _release_linked(folder: Path) -> None:
    target = folder.parent / "elsewhere.release.json"
    target.write_bytes(b"{}")
    (folder / "drawings/plate/plate.release.json").symlink_to(target)


def _linked(folder: Path) -> None:
    target = folder.parent / "elsewhere.json"
    (folder / BATTERY).rename(target)
    (folder / BATTERY).symlink_to(target)


def _cut(name: str, keep: int) -> Callable[[Path], None]:
    def change(folder: Path) -> None:
        data = (folder / name).read_bytes()
        (folder / name).write_bytes(data[:keep])

    return change


def _no_components(folder: Path) -> None:
    # The fixture run's opening, as a run that does not ask which parts a person has.
    kinds = [one["kind"] for one in LINES]
    lines = [copy.deepcopy(dict(one)) for one in LINES[: kinds.index("decision_taken")]]
    del lines[0]["parts_on_hand"]
    del lines[2]["components"]
    (folder / "events.jsonl").write_bytes(
        b"".join(json.dumps(one).encode() + b"\n" for one in lines)
    )


STEP = {"id": "fit-battery", "text": "Fit the pack.", "after": []}

CASES: dict[str, tuple[Callable[[Path], None], str]] = {
    "no event log": (_gone("events.jsonl"), "the input events.jsonl (event log) is missing"),
    "no price sheet": (_gone("price_sheet.json"), "price_sheet.json (price sheet) is missing"),
    "no drawing record a close-out names": (
        _gone("drawings/plate/plate.drawing.json"),
        "drawings/plate/plate.drawing.json (drawing record) is missing",
    ),
    "no svg the drawing names": (
        _gone("drawings/plate/plate.svg"),
        "drawings/plate/plate.svg (drawing svg) is missing",
    ),
    "an svg that is not the one the drawing names": (
        _write("drawings/plate/plate.svg", b"<svg/>"),
        "drawings/plate/plate.svg is not the SVG its drawing's record names",
    ),
    "no netlist a close-out names": (
        _gone("wiring/board.net"),
        "wiring/board.net (netlist) is missing",
    ),
    "an electrical design with no wiring": (
        _no_wiring,
        "no wiring definition: the plan has electrical components",
    ),
    "a netlist no close-out names": (
        _json(DRIVER, lambda d: d.update(netlists=[])),
        "wiring holds what no close-out names as a netlist: board.net",
    ),
    "a drawing no close-out names": (
        _json(PLATE, lambda d: d.update(drawings=[])),
        "drawings holds a drawing no close-out names: plate",
    ),
    "a close-out of no component of the plan": (
        _write("closeouts/electrical.spare.json", b"{}"),
        "no close-out of a component of the plan: electrical.spare.json",
    ),
    "a close-out of another component": (
        _json(BATTERY, lambda d: d.update(component="electrical.wheel_encoder")),
        "is the close-out of electrical.wheel_encoder, not of electrical.battery_pack",
    ),
    "a drawing named by two close-outs": (
        _json(DRIVER, lambda d: d.update(drawings=["plate"])),
        "plate is named in the drawings of electrical.motor_driver and mechanical.chassis_plate",
    ),
    "a step after a step no close-out states": (
        _steps(BATTERY, [{**STEP, "after": ["fit-motor"]}]),
        "follows fit-motor, which no close-out states",
    ),
    "a step after itself": (
        _steps(BATTERY, [{**STEP, "after": ["fit-battery"]}]),
        "the step fit-battery of electrical.battery_pack follows itself",
    ),
    "steps in a cycle": (
        _steps(
            BATTERY,
            [
                {**STEP, "after": ["seal-battery"]},
                {"id": "seal-battery", "text": "Seal it.", "after": ["fit-battery"]},
            ],
        ),
        "the steps fit-battery, seal-battery follow one another in a cycle",
    ),
    "one step id stated twice": (
        _steps(BATTERY, [{**STEP, "id": "mount-plate"}]),
        "the step id mount-plate is stated by electrical.battery_pack and by "
        "mechanical.chassis_plate",
    ),
    "an empty list of steps": (
        _steps(BATTERY, []),
        "is not a close-out of this layout (steps",
    ),
    "a note with a line break": (
        _json(ENCODER, lambda d: d.update(notes=["one\ntwo"])),
        "is not a close-out of this layout (notes.0",
    ),
    "a note with a line separator": (
        _json(ENCODER, lambda d: d.update(notes=["one\u2028two"])),
        "is not a close-out of this layout (notes.0",
    ),
    "a field the close-out does not have": (
        _json(ENCODER, lambda d: d.update(order=1)),
        "is not a close-out of this layout (order",
    ),
    "an event log cut mid-line": (
        _cut("events.jsonl", -5),
        "the event log's last line is cut mid-write",
    ),
    "a run that lists no components": (
        _no_components,
        "the run's log lists no components (the run did not ask which parts a person has, or has "
        "no decomposition yet)",
    ),
    "a close-out that is a link": (
        _linked,
        "the input closeouts/electrical.battery_pack.json (close-out) is a link",
    ),
    "a netlist that does not close": (
        _cut("wiring/board.net", -3),
        "the netlist wiring/board.net is not one this manual reads: a list does not close",
    ),
    "a release file that is a link": (
        _release_linked,
        "the input drawings/plate/plate.release.json (drawing release) is a link",
    ),
    "quantities of a part that is no line": (
        _json(
            "quantities.json",
            lambda d: d["quantities"].update(
                {"electrical.motor_driver": {"value": 1, "unit": "1"}}
            ),
        ),
        "quantities.json names a part that is no line of the run: electrical.motor_driver",
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_missing_or_unaccounted_input_is_named_and_nothing_is_written(
    case: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    change, named = CASES[case]
    folder = copy_fixture(tmp_path / "in")
    change(folder)
    out = tmp_path / "out"
    status, refusal = assemble(folder, out, capsys)
    assert status == 2
    assert refusal is not None
    assert named in refusal["error"]
    assert not out.exists()


def test_an_output_folder_that_holds_a_file_is_refused_and_left_as_it_was(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    out = tmp_path / "out"
    out.mkdir()
    (out / "manual.md").write_bytes(b"an earlier manual\n")
    status, refusal = assemble(folder, out, capsys)
    assert (status, refusal) == (
        2,
        {"error": "the output folder is not empty: a manual never overwrites another"},
    )
    assert [p.name for p in out.iterdir()] == ["manual.md"]
    assert (out / "manual.md").read_bytes() == b"an earlier manual\n"


def test_an_output_folder_inside_the_folder_read_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    status, refusal = assemble(folder, folder / "manual", capsys)
    assert status == 2
    assert refusal is not None
    assert "inside the folder read" in refusal["error"]
    assert not (folder / "manual").exists()


def test_an_empty_output_folder_takes_the_manual(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    out = tmp_path / "out"
    out.mkdir()
    assert assemble(folder, out, capsys) == (0, None)
    assert sorted(os.listdir(out)) == ["manual.inputs.json", "manual.md"]
