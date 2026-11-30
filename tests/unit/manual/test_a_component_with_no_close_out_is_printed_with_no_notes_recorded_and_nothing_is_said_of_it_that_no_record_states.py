"""A component with no close-out is printed with no notes recorded, and nothing is implied of it.

No step of a run writes a close-out, so a run's folder holds none, and the manual is still
assembled from it. What a close-out would have stated is said to be not recorded, in the
document's own words: the component's notes, its place in the assembly order, and which
component a drawing or a netlist in the folder is of. A drawing or a netlist that no close-out
names is shown as the folder holds it, with no component given. A close-out that is there keeps
its meaning: what it names must be there, and where every component has one, anything in the
folder that none of them names is still refused.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from manual_helpers import (
    BATTERY,
    DRIVER,
    ENCODER,
    FIXTURE_FILES,
    PLATE,
    assemble,
    copy_fixture,
    edit_json,
    manual_of,
    section,
    without_closeouts,
)

from physgate.build.manual.record import load_record

NO_NOTES = "no notes recorded for this component"
COMPONENTS = (
    "electrical.motor\\_driver",
    "electrical.battery\\_pack",
    "electrical.wheel\\_encoder",
    "mechanical.chassis\\_plate",
)


@pytest.fixture
def bare(tmp_path: Path) -> Path:
    """The fixture folder as a run's own records fill it: with no close-out at all."""
    return without_closeouts(copy_fixture(tmp_path / "in"))


def test_a_folder_with_no_close_out_is_assembled_and_every_component_has_no_notes_recorded(
    bare: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manual = manual_of(bare, tmp_path / "out", capsys)
    notes = section(manual, "## Notes per component")
    assert notes.count(NO_NOTES) == len(COMPONENTS)
    for component in COMPONENTS:
        assert f"### {component}, " in notes
    assert "No note stated." not in notes
    record = load_record(tmp_path / "out/manual.inputs.json")
    assert {one.file: one.role for one in record.inputs} == {
        name: role for name, role in FIXTURE_FILES.items() if role != "close-out"
    }


def test_with_no_close_out_the_order_is_said_to_be_not_recorded_and_no_step_is_listed(
    bare: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    order = section(manual_of(bare, tmp_path / "out", capsys), "## Assembly order")
    assert order.strip() == (
        "## Assembly order\n\nOrder not recorded: the folder holds no close-out, and no other "
        "record of the run states an assembly order."
    )


def test_with_no_close_out_a_drawing_and_a_netlist_are_shown_with_no_component_given(
    bare: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manual = manual_of(bare, tmp_path / "out", capsys)
    drawings = section(manual, "## Drawings")
    assert "### Drawing plate\n" in drawings
    assert "- component: not recorded: no close-out names this drawing" in drawings
    assert "plate, of" not in drawings
    wiring = section(manual, "## Wiring")
    assert "### Netlist board\n" in wiring
    assert "Component not recorded: no close-out names this netlist" in wiring
    assert "board, of" not in wiring
    assert "| GND |" in wiring
    parts = section(manual, "## Parts list")
    assert parts.count("| not recorded |") == len(COMPONENTS)
    assert "| none stated |" not in parts
    assert "| plate |" not in parts


def test_the_first_page_names_only_the_close_outs_the_folder_holds(
    bare: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = manual_of(bare, tmp_path / "out", capsys).split("## Parts list")[0]
    assert "each component's close-out" not in first
    assert "the close-outs the folder holds (none)" in first


def test_one_component_with_no_close_out_is_said_so_and_the_others_are_as_their_close_outs_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = without_closeouts(copy_fixture(tmp_path / "in"), BATTERY)
    manual = manual_of(folder, tmp_path / "out", capsys)
    notes = section(manual, "## Notes per component")
    assert notes.count(NO_NOTES) == 1
    assert f"### electrical.battery\\_pack, Battery pack\n\n{NO_NOTES}" in notes
    assert "- Supply up to 12 V on J1; the driver's stall current is 30 A." in notes
    assert "### electrical.wheel\\_encoder, Wheel encoder\n\nNo note stated." in notes
    order = section(manual, "## Assembly order")
    assert "### Stage 1" in order
    assert "For electrical.battery\\_pack: order not recorded" in order
    assert "order not stated by the design" not in order
    parts = section(manual, "## Parts list")
    assert parts.count("| not recorded |") == 1
    assert "### Drawing plate, of mechanical.chassis\\_plate" in section(manual, "## Drawings")


def test_where_a_component_has_no_close_out_a_netlist_none_names_is_shown_and_not_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = without_closeouts(copy_fixture(tmp_path / "in"), BATTERY)
    edit_json(folder / DRIVER, lambda d: d.update(netlists=[]))
    wiring = section(manual_of(folder, tmp_path / "out", capsys), "## Wiring")
    assert "### Netlist board\n" in wiring
    assert "Component not recorded: no close-out names this netlist" in wiring


def test_a_netlist_no_close_out_names_is_read_under_the_name_its_module_exported_it_by(
    bare: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (bare / "wiring/board.net").rename(bare / "wiring/Motor.Board-v2.net")
    wiring = section(manual_of(bare, tmp_path / "out", capsys), "## Wiring")
    assert "### Netlist Motor.Board-v2\n" in wiring


def test_where_every_component_has_a_close_out_what_none_names_is_still_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    edit_json(folder / DRIVER, lambda d: d.update(netlists=[]))
    status, refusal = assemble(folder, tmp_path / "out", capsys)
    assert status == 2
    assert refusal is not None
    assert "wiring holds what no close-out names as a netlist: board.net" in refusal["error"]


def test_a_step_that_follows_a_step_of_a_component_with_no_close_out_is_still_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = without_closeouts(copy_fixture(tmp_path / "in"), ENCODER)
    status, refusal = assemble(folder, tmp_path / "out", capsys)
    assert status == 2
    assert refusal is not None
    assert "follows fit-encoder, which no close-out states" in refusal["error"]


def _no_record(folder: Path) -> None:
    (folder / "drawings/plate/plate.drawing.json").unlink()


def _no_svg(folder: Path) -> None:
    (folder / "drawings/plate/plate.svg").unlink()


def _no_netlist(folder: Path) -> None:
    shutil.rmtree(folder / "wiring")


def _a_file_among_the_drawings(folder: Path) -> None:
    (folder / "drawings/Read Me.txt").write_text("a person's file\n", encoding="utf-8")


def _not_a_netlist(folder: Path) -> None:
    (folder / "wiring/board.kicad_sch").write_text("(kicad_sch)\n", encoding="utf-8")


def _a_hidden_netlist(folder: Path) -> None:
    (folder / "wiring/.hidden.net").write_bytes((folder / "wiring/board.net").read_bytes())


def _a_netlist_folder(folder: Path) -> None:
    (folder / "wiring/spare.net").mkdir()


def _a_stray_close_out(folder: Path) -> None:
    (folder / "closeouts").mkdir()
    (folder / "closeouts/electrical.spare.json").write_bytes(b"{}")


def _a_close_out_naming_a_drawing_not_there(folder: Path) -> None:
    (folder / "closeouts").mkdir()
    shutil.copy(folder.parent / "kept" / PLATE, folder / PLATE)
    shutil.rmtree(folder / "drawings")


STILL_REFUSED = {
    "a drawing's folder with no record": (
        _no_record,
        "drawings/plate/plate.drawing.json (drawing record) is missing",
    ),
    "a drawing with no svg": (_no_svg, "drawings/plate/plate.svg (drawing svg) is missing"),
    "an electrical design with no netlist": (
        _no_netlist,
        "no wiring definition: the plan has electrical components",
    ),
    "a name among the drawings that is no part's": (
        _a_file_among_the_drawings,
        "drawings holds what is no drawing's folder by its name: Read Me.txt",
    ),
    "a file among the wiring that is no netlist": (
        _not_a_netlist,
        "wiring holds what is no netlist by its name: board.kicad_sch",
    ),
    "a netlist under a name the record of inputs cannot hold": (
        _a_hidden_netlist,
        "wiring holds what is no netlist by its name: .hidden.net",
    ),
    "a folder where a netlist goes": (_a_netlist_folder, "wiring/spare.net (netlist) is missing"),
    "a close-out of no component of the plan": (
        _a_stray_close_out,
        "no close-out of a component of the plan: electrical.spare.json",
    ),
    "a drawing the one close-out there names and the folder lacks": (
        _a_close_out_naming_a_drawing_not_there,
        "drawings/plate/plate.drawing.json (drawing record) is missing",
    ),
}


@pytest.mark.parametrize("case", sorted(STILL_REFUSED))
def test_with_no_close_out_what_the_manual_needs_and_does_not_find_is_still_named_and_refused(
    case: str, bare: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy_fixture(tmp_path / "kept")
    change, named = STILL_REFUSED[case]
    change(bare)
    out = tmp_path / "out"
    status, refusal = assemble(bare, out, capsys)
    assert status == 2
    assert refusal is not None
    assert named in refusal["error"]
    assert not out.exists()
