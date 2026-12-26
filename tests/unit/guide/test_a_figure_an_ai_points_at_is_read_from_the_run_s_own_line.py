"""A figure is never an AI's: it points at a constant or a table's cell, and code reads it there."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from scripted_session import Say
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import _attempt, _good

from physgate.build.guide.writer.prompts import TEXTS
from physgate.build.guide.writer.quantities import (
    FIGURES,
    SETTINGS,
    Known,
    Reading,
    ReadingError,
    quantity,
)
from physgate.build.guide.writer.work import Sources

MD, TSV, PY, H = (
    "modules/mechanical/notes.md", "modules/mechanical/list.tsv", "modules/mechanical/sizes.py",
    "modules/firmware/src/config.h",
)  # fmt: skip
TWICE = "modules/mechanical/twice.tsv"
#: A table as a real run writes one, with names that no reader is shown.
NOTES = """# Joints
The wheel radius is 4 mm.
| Quantity | Budget | `Model` | Size mm | Change |
|---|---|---|---|---|
| `model_wheel_track` | 0.15 m | 0.16 m | 160 | +1 % |
| wheel_radius (x2) | 0.04 m | 0.0399 m | 39.9 | -0.2 % |
| plant_mass | 0.61 kg | 0.63 kg | 6 | +3 % |
| Frame mass | 1 kg | 0.2 kg | 6 | 0 % |
| com_height | 40 mm | 47 to 48 mm | 6 | 0 % |
| pack voltage | 7 V | 7.4 V | 7 | 0 % |
| pack trip voltage | 7 V | 7 V | 7 | 0 % |
| running time | 1 h | 40 min | 7 | 0 % |
| Overall height | 1 mm | 2 V | 1 | 0 % |
| Overall height | 1 mm | 2 mm | 1 | 0 % |
"""
FILES: dict[str, bytes | None] = {
    MD: NOTES.encode(),
    TSV: b"part\tradius_mm\tmass_g\tn\nWheel\t12.5\t40\t6\n",
    TWICE: b"part\tradius_mm\tradius_mm\nWheel\t12.5\t9\n",
    PY: b"WHEEL_RADIUS_MM = 35.0\nWHEELS = 2\nWHEEL_RADIUS_N = 20\nWHEEL_RADIUS_TOL_MM = 3\n"
    b"TOTAL_LENGTH_MM = 3\nTOTAL_LENGTH_MM = 4\nPACK_VOLTAGE_V = 7.4\nLAYER_MM = 0.2\n",
    H: b"#define WHEEL_DIAMETER_MM 80\nconstexpr float kTILT_ANGLE_DEG = 25.0f; // stop\n"
    b"#define ROBOT_WIDTH_MM 1\n#define ROBOT_WIDTH_MM 2\n",
}


def _read(
    what: str, file: str, line: int, name: str, column: str | None = None,
    known: Any = FIGURES,  # noqa: ANN401
) -> tuple[str, float, str]:  # fmt: skip
    one = Reading(what=what, file=file, line=line, name=name, column=column)
    found = quantity(Sources(rig.work(FILES)), one, known)
    return found.label, found.value.value, found.value.unit


@pytest.mark.parametrize(
    ("place", "wanted"),
    [
        (("distance between the wheels", MD, 5, "model_wheel_track", "Model"),
         ("Distance between the wheels", 0.16, "m")),
        # Its marks and how many there are belong to no name, on either side.
        (("wheel radius", MD, 6, "wheel_radius", "Model"), ("Wheel radius", 0.0399, "m")),
        (("wheel radius", MD, 6, "`wheel_radius`", "`Model`"), ("Wheel radius", 0.0399, "m")),
        (("wheel radius", MD, 6, "wheel_radius (x2)", "Size mm"), ("Wheel radius", 39.9, "mm")),
        (("mass", MD, 7, "plant_mass", "Model"), ("Mass", 0.63, "kg")),
        (("battery voltage", MD, 10, "pack voltage", "Model"), ("Battery voltage", 7.4, "V")),
        (("running time", MD, 12, "running time", "Model"), ("Running time", 40.0, "min")),
        (("wheel radius", TSV, 2, "Wheel", "radius_mm"), ("Wheel radius", 12.5, "mm")),
        (("wheel radius", PY, 1, "WHEEL_RADIUS_MM"), ("Wheel radius", 35.0, "mm")),
        (("wheel diameter", H, 1, "WHEEL_DIAMETER_MM"), ("Wheel diameter", 80.0, "mm")),
    ],
)  # fmt: skip
def test_a_figure_is_the_one_the_run_has_there_under_a_plain_name(
    place: tuple[Any, ...], wanted: tuple[str, float, str]
) -> None:
    found: object
    try:
        found = _read(*place)
    except ReadingError as exc:
        found = exc
    assert found == wanted


@pytest.mark.parametrize(
    ("place", "why"),
    [
        # Which figure it is.
        (("wheel hub bore", MD, 6, "wheel_radius", "Model"), "not on the list"),
        (("Wheel radius", MD, 6, "wheel_radius", "Model"), "not on the list"),
        (("wheel diameter", MD, 6, "wheel_radius", "Model"), "does not say that it is the wheel d"),
        (("mass", MD, 8, "Frame mass", "Model"), "does not say that it is the mass"),
        (("mass", TSV, 2, "Wheel", "mass_g"), "does not say that it is the mass"),
        (("wheel radius", PY, 4, "WHEEL_RADIUS_TOL_MM"), "does not say that it is"),
        (("battery voltage", MD, 11, "pack trip voltage", "Model"), "does not say that it is"),
        # Its unit.
        (("wheel radius", MD, 6, "wheel_radius", "Change"), "given in cm, m, mm, and not in %"),
        (("mass", MD, 7, "plant_mass", "Size mm"), "given in g, kg, and not in mm"),
        (("height", PY, 3, "WHEEL_RADIUS_N"), "gives the unit"),
        (("wheel radius", PY, 2, "WHEELS"), "gives the unit"),
        # Its place.
        (("height of the centre of mass", MD, 9, "com_height", "Model"), "is not one figure"),
        (("height", MD, 14, "Overall height", "Model"), "more than one row"),
        (("mass", MD, 6, "plant_mass", "Model"), "is no row plant_mass"),
        (("wheel radius", MD, 2, "The wheel radius", "mm"), "no row of a table"),
        (("wheel radius", MD, 2, "radius"), "does not state"),
        (("wheel radius", MD, 99, "wheel_radius", "Model"), "no line 99"),
        (("wheel radius", MD, 0, "wheel_radius", "Model"), "no line 0"),
        (("wheel radius", MD, -8, "wheel_radius", "Model"), "no line -8"),
        (("wheel radius", "modules/none.md", 1, "wheel_radius", "Model"), "no line 1"),
        (("wheel radius", TWICE, 2, "Wheel", "radius_mm"), "with a column radius_mm"),
        (("wheel radius", TSV, 1, "part", "radius_mm"), "head of the table"),
        (("wheel radius", PY, 2, "WHEEL_RADIUS_MM"), "does not state"),
        (("length", PY, 5, "TOTAL_LENGTH_MM"), "does not state"),
        (("width", H, 3, "ROBOT_WIDTH_MM"), "does not state"),
    ],
)
def test_a_place_that_does_not_hold_that_figure_is_refused(
    place: tuple[Any, ...], why: str
) -> None:
    with pytest.raises(ReadingError, match=why):
        _read(*place)


def test_a_setting_of_the_printer_has_names_of_its_own() -> None:
    assert _read("layer height", PY, 8, "LAYER_MM", None, SETTINGS) == ("Layer height", 0.2, "mm")
    with pytest.raises(ReadingError, match="not on the list"):
        _read("layer height", PY, 8, "LAYER_MM")


@pytest.mark.parametrize("known", [FIGURES, SETTINGS])
def test_each_name_on_a_list_is_plain_and_can_be_met(known: dict[str, Known]) -> None:
    for name, one in known.items():
        assert name == name.lower()
        assert one.units
    assert {"wheel radius", "mass"} <= set(FIGURES)


# -- what a wrong one costs ----------------------------------------------------------------------


def _facts(tmp_path: Path, *figures: dict[str, Any]) -> tuple[Any, Any, Any]:
    good = list(_good().values())[:2]
    told = Say(answer=whole.texts(figures=list(figures)))
    made, session, writer, _ = _attempt(tmp_path, *good, told, _good()["texts"])
    return made, session, writer


def test_a_wrong_figure_is_dropped_and_recorded_and_the_answer_stands(tmp_path: Path) -> None:
    wrong = whole.fact(what="hub bore")
    made, session, writer = _facts(tmp_path, wrong, whole.fact(), whole.fact(line=1))
    assert len(session.prompts) == 3, "nothing is asked for again"
    assert made.failed == ()
    assert [(one.label, one.value.value) for one in made.guide.facts] == [("Height", 6.0)]
    last = writer.made[-1]
    assert (last.state, last.refusals) == ("accepted", ())
    assert [one.partition(":")[0] for one in last.left_out] == [
        "figures, number 1", "figures, number 3",
    ]  # fmt: skip


def test_an_answer_none_of_whose_figures_holds_is_asked_for_again(tmp_path: Path) -> None:
    made, session, writer = _facts(tmp_path, whole.fact(line=1), whole.fact(what="hub bore"))
    assert len(session.prompts) == 4
    again = session.prompts[3].partition("refused your last answer")[2]
    assert "hub bore is not on the list of names" in again
    assert [one.state for one in writer.made[2:]] == ["refused", "accepted"]
    assert len(made.guide.facts) == 1


def test_an_answer_with_no_figure_at_all_stands(tmp_path: Path) -> None:
    made, session, _ = _facts(tmp_path)
    assert len(session.prompts) == 3
    assert made.guide.facts == ()
    assert made.failed == ()


def test_two_places_for_one_figure_give_one_line(tmp_path: Path) -> None:
    changed: dict[str, bytes | None] = {
        whole.SIZES: b"W = 6.0\nL = 8.0\nH = 2.0\nTOTAL_HEIGHT_MM = 7.0\nOVERALL_HEIGHT_MM = 6.0\n"
    }
    told = Say(answer=whole.texts(figures=[
        whole.fact(), whole.fact("TOTAL_HEIGHT_MM", line=4), whole.fact(),
    ]))  # fmt: skip
    made, _, writer, _ = _attempt(tmp_path, *list(_good().values())[:2], told, changed=changed)
    assert [(one.label, one.value.value) for one in made.guide.facts] == [("Height", 6.0)]
    assert writer.made[-1].left_out == ("figures, number 2: an earlier one is the height already",)


def test_a_guide_lists_twelve_figures_and_the_rest_is_recorded_as_left_out(tmp_path: Path) -> None:
    named = {
        "wheel radius": "WHEEL_RADIUS_MM", "wheel diameter": "WHEEL_DIAMETER_MM",
        "distance between the wheels": "WHEEL_TRACK_MM", "mass": "TOTAL_MASS_KG",
        "height of the centre of mass": "COM_HEIGHT_MM", "length": "TOTAL_LENGTH_MM",
        "width": "TOTAL_WIDTH_MM", "height": "TOTAL_HEIGHT_MM",
        "clearance to the ground": "GROUND_CLEARANCE_MM", "running time": "RUN_TIME_MIN",
        "turning angle": "PAN_RANGE_DEG", "tilting angle": "TILT_RANGE_DEG",
        "load it carries": "PAYLOAD_KG",
    }  # fmt: skip
    sizes = "W = 6.0\nL = 8.0\nH = 2.0\n" + "".join(f"{one} = 6.0\n" for one in named.values())
    figures = [
        whole.fact(name, what=what, line=n + 4) for n, (what, name) in enumerate(named.items())
    ]
    told = Say(answer=whole.texts(figures=figures))
    changed: dict[str, bytes | None] = {whole.SIZES: sizes.encode()}
    made, _, writer, _ = _attempt(tmp_path, *list(_good().values())[:2], told, changed=changed)
    assert [one.label.lower() for one in made.guide.facts] == list(named)[:12]
    assert writer.made[-1].left_out == ("figures: a guide lists 12 of them, so 1 is left out",)


GAPS = """# Checks
## Clearances in the balancing pose (nominal; section 15)

| Pair | Shortest distance | Note |
|---|---|---|
| ground, upright | 21.9 mm | the lowest edge |
| hub to mount | 0.5 mm | over the ground |

## Clearances to the ground

| Pair | Shortest distance |
|---|---|
| hub to mount | 0.5 mm |

## Tolerances of the clearance

| Pair | Shortest distance |
|---|---|
| ground, upright | 0.2 mm |
"""


@pytest.mark.parametrize(
    ("line", "name", "why"),
    [
        (6, "ground, upright", None),
        (7, "hub to mount", "does not say that it is"),
        # A title that says it all by itself would make each row of its table the same figure.
        (13, "hub to mount", "does not say that it is"),
        (19, "ground, upright", "does not say that it is"),
    ],
)
def test_the_title_of_a_table_is_part_of_what_its_rows_are_called(
    line: int, name: str, why: str | None
) -> None:
    sources = Sources(rig.work({MD: GAPS.encode()}))
    one = Reading(what="clearance to the ground", file=MD, line=line, name=name,
                  column="Shortest distance")  # fmt: skip
    if why is None:
        assert quantity(sources, one).value.value == 21.9
    else:
        with pytest.raises(ReadingError, match=why):
            quantity(sources, one)


@pytest.mark.parametrize(
    ("line", "wanted"),
    [
        ("PACK_VOLTAGE_V = 7.4", ("battery voltage", 7.4, "V")),
        ("TOTAL_MASS_G = 610", ("mass", 610.0, "g")),
        ("total_mass_g = 610", ("mass", 610.0, "g")),
        ("PACK_VOLTAGEV = 7.4", None),
        ("pack_voltage_v = 7.4", None),
        ("TOTAL_MASS_A = 3", "not in A"),
        ("TOTAL_MASS_N = 3", "gives the unit"),
    ],
)
def test_a_constant_in_capitals_may_end_in_a_unit_of_one_letter(line: str, wanted: Any) -> None:  # noqa: ANN401
    sources = Sources(rig.work({PY: f"{line}\n".encode()}))
    name = line.partition(" ")[0]
    what = "battery voltage" if "volt" in name.lower() else "mass"
    one = Reading(what=what, file=PY, line=1, name=name)
    if isinstance(wanted, tuple):
        found = quantity(sources, one).value
        assert (what, found.value, found.unit) == wanted
        return
    with pytest.raises(ReadingError, match=wanted or "gives the unit"):
        quantity(sources, one)


def test_the_last_letter_of_a_column_is_no_unit() -> None:
    table = b"part\tradius_A\nWheel\t35 mm\n"
    one = Reading(what="wheel radius", file=TSV, line=2, name="Wheel", column="radius_A")
    assert quantity(Sources(rig.work({TSV: table})), one).value.value == 35.0


def test_print_settings_of_a_design_that_prints_nothing_are_dropped(tmp_path: Path) -> None:
    setting = whole.fact("LAYER_MM", what="layer height", line=1)
    told = Say(answer=whole.texts(print_settings=[setting]))
    made, _, writer, _ = _attempt(tmp_path, *list(_good().values())[:2], told)
    assert made.guide.print_settings == ()
    assert writer.made[-1].left_out == (
        "nothing of this design is printed, so it has no print settings",
    )


def test_the_prompt_has_each_name_with_its_units_and_a_right_and_a_wrong_example(
    tmp_path: Path,
) -> None:
    _, session, _ = _facts(tmp_path, whole.fact())
    asked = session.prompts[2]
    for name, one in {**FIGURES, **SETTINGS}.items():
        assert f"- {name}: {', '.join(sorted(one.units))}\n" in asked
    assert "Right: {" in TEXTS
    assert "Wrong: {" in TEXTS
    assert "{figures}" not in asked
    assert "{settings}" not in asked
