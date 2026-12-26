"""Five small things in a finished guide that a beginner stumbled over, each told right."""

from __future__ import annotations

from pathlib import Path

import guide_writer_rig as rig
import pytest
from test_no_design_reaches_power_before_a_person_has_looked import PROGRAM
from test_the_robot_s_battery_plug_is_asked_about_and_measured_first import _guide as _strong
from test_what_code_alone_can_say_of_a_run_makes_most_of_its_guide import _drafted

from physgate.build.guide import power
from physgate.build.guide.source import EARLY_IN_STEP
from physgate.build.guide.warnings import POWER_CHECK
from physgate.build.guide.words import unlisted


def test_a_check_that_has_to_wait_is_left_out_and_not_done_in_its_turn() -> None:
    assert "from the first to the last" in POWER_CHECK
    assert "Leave out a check that says it has to wait" in POWER_CHECK


def test_a_wire_that_a_part_has_of_its_own_is_joined_with_no_other_wire() -> None:
    """A sensor has a red wire, and its line is drawn orange: the picture shows the red one."""
    said = rig.LAMP.replace(
        "  )\n  (nets\n", rig.comp("U7", "Sharp", "lib:Eye", "GP2Y0A21YK0F") + "  )\n  (nets\n"
    )
    for line, pin, label in (("+5V", "3", "Vcc_3"), ("GND", "2", "GND_2")):
        at = f'(name "{line}")'
        said = said.replace(
            at,
            f'{at}\n      (node (ref "U7") (pin "{pin}") (pinfunction "{label}") '
            '(pintype "power_in"))',
        )
    offer = rig.offer("GP2Y0A21YK0F", "Distance sensor", maker="Sharp")
    eye = {".physgate/find/electrical.eye.json": rig.record("electrical.eye", offer)}
    guide = power.with_wiring(_drafted({rig.NETLIST: said.encode(), **eye}).guide)
    (step,) = [one for one in guide.wiring if "(U7)" in one.left]
    own = {one.start: one.colour for one in step.wires}
    assert own == {"red wire": "red_wire", "black wire": "black_wire"}
    assert "the red wire to the shared joint \u201c+5V\u201d;" in (step.text or "")
    assert " with a" not in (step.text or "").partition("Join ")[2]


def test_the_page_of_the_program_says_itself_what_the_design_leaves_out(tmp_path: Path) -> None:
    guide = _strong(tmp_path, "XT60-F")
    guide = guide.model_copy(update={"unwired": (guide.parts[0].id,)})
    (lacks, *_) = power.unknown(guide)
    (page,) = power.program(guide, PROGRAM, own_way=False)
    (stop,) = [one for one in page.steps if one.title == "Stop here: do not connect the board"]
    assert f"The design does not say {lacks}" in stop.text
    assert "the section Test" not in stop.text


def test_a_step_that_joins_wires_says_that_a_part_not_chosen_yet_stops_nobody() -> None:
    assert "A part that is not chosen yet does not stop you" in EARLY_IN_STEP


@pytest.mark.parametrize(
    "title",
    [
        "Arm the motors",
        "Arm motors",
        "Back the robot up",
        "Belt the wheels",
        "Lens the camera",
        "Head the robot",
        "Frame it",
        "Gear the robot",
        "Level the table",
        "Stand on it",
        "Base it on the table",
    ],
)
def test_a_title_that_is_an_order_is_refused(title: str) -> None:
    assert unlisted(title, sentences=False), title


@pytest.mark.parametrize(
    "title",
    [
        "Robot arm on a base",
        "Arm with a gripper",
        "Arm that turns to the left",
        "Robot that balances on its two wheels",
        "Camera that turns and tilts",
        "With a camera on top",
        "On its two wheels",
        "Lamp with an arm",
        "Gripper arm on a stand",
        "Table lamp",
    ],
)
def test_a_title_that_names_the_robot_is_kept(title: str) -> None:
    assert unlisted(title, sentences=False) == ()
