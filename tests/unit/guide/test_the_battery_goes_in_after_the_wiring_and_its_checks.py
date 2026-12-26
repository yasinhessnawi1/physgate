"""The battery is in no step of the assembly: it goes in when the wiring is done and checked."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import test_the_design_says_which_screw_holds_what_and_an_ai_only_when as cart
from guide_writer_rig import only
from test_what_the_design_records_of_a_joint_reaches_the_reader import TRAY
from ui_guide_rig import new_guide_data, plant_new_guide

from physgate.build.guide.components import merged, reader
from physgate.build.guide.folder import Loaded, load
from physgate.build.guide.power import BY_CODE
from physgate.build.guide.schema import DoList, DoStep, Guide
from physgate.build.guide.solids import Placed, Shapes, rotation
from physgate.build.guide.stops import BATTERY_IN, MOTORS_UNCHECKED
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.fixed import Last
from physgate.build.guide.writer.sections import Building, read
from physgate.build.guide.writer.spaces import box, turn
from physgate.build.guide.writer.steps import Assembly

STRAP = "The pack is held by a 20 mm hook-and-loop strap through the slots.\n"


def _ready(*stops: bool) -> DoList:
    steps = tuple(
        DoStep(source=BY_CODE, id=f"s{n}", title="Do it", text="Do it.", stops=one)
        for n, one in enumerate(stops or (False,))
    )
    return DoList(id="test_1", title="First power-up", steps=steps)


def _guide(building: Building) -> Guide:
    return only(
        Guide,
        parts=tuple(cart.PARTS),
        instances=tuple(building.resolved.instances),
        assembly=(),
        joints="soldered",
        wiring=(),
        schema_=2,
        wiring_checks=None,
        rails=(),
        power_nets=(),
        unmeasured=(),
        unwired=(),
        program=(),
        battery_plug=None,
        shopping=(),
        open_points=(),
        wiring_note=None,
    )


def _put_in(said: str, *, stops: bool = False, bare: bool = False, **last: Any) -> list[DoStep]:  # noqa: ANN401
    building = cart._building(f"{cart.SAID}\n{said}\n")
    guide = _guide(building)
    how = building.last_of_all(guide)
    assert how is not None
    known = replace(building.held, strapped=False) if bare else building.held
    held = fixed.battery_in(guide, _ready(stops), known, replace(how, **last))
    return [] if held is None else list(held.steps)


def _text(steps: list[DoStep]) -> str:
    return " ".join(
        said for one in steps for said in (one.title, one.text, one.right_when, one.warning) if said
    )


# -- the writer ----------------------------------------------------------------------------------


def test_no_step_brings_the_battery_whatever_the_answer_says() -> None:
    steps, why, building = cart._judged(cart._good())
    assert why == []
    assert building.later == {"pack_1"}
    assert "pack_1" not in {name for one in steps for name in one.arrivals[0].instances}
    # The step that brought it and nothing else is gone.
    assert len(steps) == len(cart._good()) - 1
    assert "battery" not in " ".join(line for one in steps for line in one.text)


def test_an_answer_that_says_nothing_of_the_battery_is_whole() -> None:
    assert cart._judged(cart._good()[:-1])[1] == []


def test_what_an_answer_does_with_the_battery_is_dropped_and_the_rest_of_its_step_stays() -> None:
    building = cart._building()
    more = cart._step("board", "pack", do=(cart._act("set_on", "pack", "lid"),
                      cart._act("set_on", "board", "pack", "lid")))  # fmt: skip
    answer, _ = read(Assembly, {"steps": [more]})
    assert answer is not None
    (step,) = building._without_later(answer).steps
    assert step.brings == ("board",)
    assert [(one.part, one.to) for one in step.actions] == [("board", ("lid",))]


def test_the_battery_goes_in_over_its_strap_and_the_strap_is_closed_after_it() -> None:
    steps = _put_in(f"{TRAY}\n\n{STRAP}\n| 7 | pack | foam tape; the pack by its strap |")
    titles = [one.title for one in steps]
    assert titles == [
        "See that nothing is left to solder", "Lay the strap ready", "Put the pack in",
        "Close the strap",
    ]  # fmt: skip
    assert steps[0].warning == "Never solder while a battery is in the robot."
    assert "Pull the strap through the slots in the walls of the lid" in steps[1].text
    assert "slot in the end wall of the lid" in steps[2].text
    assert steps[2].warning == (
        "Leave it unplugged, and let no metal touch the plug or the contacts."
    )
    assert "Ask someone" not in _text(steps)


def test_a_strap_nobody_named_is_asked_for_before_the_first_step_that_needs_it() -> None:
    steps = _put_in(f"{TRAY}\n\n| 7 | pack | foam tape; the pack by its strap |")
    assert "Pull a strap through" in _text(steps)
    asks = "Ask someone who knows the design which strap fits, before you go on: the design lists"
    assert steps[1].text.startswith(asks)
    assert _text(steps).count(asks) == 1


def test_a_battery_that_nothing_is_recorded_to_hold_is_tried() -> None:
    steps = _put_in("", bare=True)
    assert steps[-1].title == "See that it stays there"
    assert "does not say what holds it" in (steps[-1].warning or "")
    assert "strap" not in _text(steps)


def test_what_covers_the_place_is_undone_and_put_back_by_its_own_step() -> None:
    steps = _put_in("", shut=True, over=(("lid", 4),))
    said = [one.text for one in steps]
    assert "Undo what step 4 of Assemble did there" in said[1]
    assert said[-1] == "Put the lid back, the way step 4 of Assemble shows."
    tilted = _text(_put_in("", shut=True, over=()))
    assert "tilt it" in tilted
    assert "The arrow points at the place, and is not the way in." in tilted
    assert "arrow" not in _text(steps)


def test_the_battery_stays_out_where_a_test_stops() -> None:
    assert _put_in("", stops=True) == []


def test_each_loose_cell_goes_in_by_its_plus_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    cell = cart._part("pack", "bought", "round_cell", category="battery")
    parts = [cell if one.id == "pack" else one for one in cart.PARTS]
    monkeypatch.setattr(sys.modules[cart.__name__], "PARTS", parts)
    assert "goes to the mark + of its holder" in _text(_put_in(""))


# -- the checker ---------------------------------------------------------------------------------

SHOWN = {"kind": "part", "part": "battery"}


def _placed(data: dict[str, Any], *, arrives: bool = False) -> dict[str, Any]:
    """The rig's guide with its battery in a place on the plate, and nothing left to ask."""
    data["found_after"] = []
    data["unplaced"] = [one for one in data["unplaced"] if one["part"] == "fuse"]
    gone = {"battery", "fuse", "capacitor", "tape", "motor"} & {one["id"] for one in data["parts"]}
    gone -= {"battery", "fuse", "motor"}
    data["parts"] = [one for one in data["parts"] if one["id"] not in gone]
    data["shopping"] = [
        one for one in data["shopping"]
        if not {given["part"] for given in one.get("gives", [])} & gone
    ]  # fmt: skip
    where = {"kind": "run", "file": "modules/stand/assembly.py"}
    turn = {"value": [0, 0, 0], "unit": "deg"}
    for part in data["parts"]:
        if part["id"] in ("battery", "motor"):
            x = 10 if part["id"] == "battery" else -10
            size = {"value": [6, 6, 6], "unit": "mm"}
            middle = {"value": [0, 0, 3], "unit": "mm"}
            part["shape"] = [{"kind": "box", "size": size, "centre": middle}]
            sizes = {name: {"value": 6, "unit": "mm"} for name in ("height", "length", "width")}
            part["drawn"] = {"name": "plain_block", "sizes": sizes}
            data["instances"].append({
                "id": f"{part['id']}_1", "part": part["id"], "source": where, "rotation": turn,
                "position": {"value": [x, 14, 4], "unit": "mm"},
            })  # fmt: skip
        if part["id"] == "fuse":
            # One with wires of its own hangs on them, and asks for no place.
            size = {"value": [5, 15, 5], "unit": "mm"}
            middle = {"value": [0, 0, 0], "unit": "mm"}
            part["shape"] = [{"kind": "box", "size": size, "centre": middle}]
            sizes = {"radius": {"value": 2.5, "unit": "mm"}, "length": {"value": 15, "unit": "mm"}}
            part["drawn"] = {"name": "pigtail_fuse", "sizes": sizes}
    step = data["assembly"][-1]
    step["stops"] = False
    step["remarks"] = []
    step["text"] = step["text"][1:]
    coming = ["motor_1"] + (["battery_1"] if arrives else [])
    start = {"value": [0, 0, 40], "unit": "mm"}
    step["arrivals"].append({"instances": coming, "start": start})
    for name in ("program", "tests"):
        data[name][0]["steps"].pop()
    data["tests"].insert(0, {
        "id": BATTERY_IN, "title": "Put the battery in",
        "steps": [{
            "id": "in_1", "title": "Put it in", "text": "Put the battery in its place.",
            "shows": [SHOWN], "source": data["assembly"][0]["source"],
        }],
    })  # fmt: skip
    return data


def _loaded(run: Path, data: dict[str, Any]) -> Loaded:
    folder = plant_new_guide(run, data)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    return loaded


def _why(run: Path, data: dict[str, Any]) -> str:
    return " | ".join(_loaded(run, data).checked.reasons)


def test_a_battery_that_goes_in_by_the_list_before_the_first_power_passes(tmp_path: Path) -> None:
    assert _why(tmp_path, _placed(new_guide_data())) == ""


def test_the_page_refuses_a_guide_that_lost_a_step_of_its_first_power(tmp_path: Path) -> None:
    def without(title: str) -> Callable[[dict[str, Any]], None]:
        def edit(made: dict[str, Any]) -> None:
            steps = made["tests"][-1]["steps"]
            kept = [one for one in steps if one["title"] != title]
            assert len(kept) == len(steps) - 1
            made["tests"][-1]["steps"] = kept

        return edit

    lost = ("Leave the voltage to that person", "See that plus meets plus", "Hold the robot up")
    for at, title in enumerate(lost):
        folder = plant_new_guide(tmp_path / str(at), _placed(new_guide_data()), without(title))
        loaded = load(reader(folder), merged(folder))
        assert loaded is not None
        assert f"the tests lack this one, word for word: {title}" in loaded.checked.reasons


def test_a_battery_in_a_step_of_the_assembly_is_refused(tmp_path: Path) -> None:
    assert "the battery battery_1 arrives in a step" in _why(
        tmp_path, _placed(new_guide_data(), arrives=True)
    )


def test_a_guide_that_never_says_when_the_battery_goes_in_is_refused(tmp_path: Path) -> None:
    data = _placed(new_guide_data())
    first = data["tests"].pop(0)
    assert "nothing says when it goes in" in _why(tmp_path / "a", data)
    data["tests"].append(first)
    assert "after something that needs it" in _why(tmp_path / "b", data)
    data["tests"] = [first]
    assert "nothing says how it is connected" in _why(tmp_path / "c", data)
    data = _placed(new_guide_data())
    data["tests"][0]["steps"][0]["shows"] = []
    assert "nothing puts battery in" in _why(tmp_path / "d", data)


def test_only_what_lies_at_the_battery_may_come_with_it(tmp_path: Path) -> None:
    data = _placed(new_guide_data())
    for step in data["assembly"]:
        for move in step["arrivals"]:
            move["instances"] = [one for one in move["instances"] if one != "screw_left"]
    assert "screw_left floats: nothing touches it where it goes in" in _why(tmp_path, data)


def test_a_battery_that_touches_nothing_is_refused(tmp_path: Path) -> None:
    data = _placed(new_guide_data())
    (battery,) = [one for one in data["instances"] if one["id"] == "battery_1"]
    battery["position"]["value"] = [10, 14, 60]
    assert "battery_1 floats" in _why(tmp_path, data)


def test_the_warnings_of_the_battery_go_where_it_goes_in(tmp_path: Path) -> None:
    loaded = _loaded(tmp_path, _placed(new_guide_data()))
    assert loaded.guide is not None, loaded.checked.reasons
    look, into, power = loaded.guide.tests
    assert look.rule_warnings == ()
    assert {one.rule for one in into.rule_warnings} == {"lithium_battery", "battery_unplugged"}
    assert [one.rule for one in power.rule_warnings] == ["first_power_up"]
    assert all("battery" not in one.rule for step in loaded.guide.assembly
               for one in step.rule_warnings)  # fmt: skip


def test_a_guide_with_motors_says_that_nobody_checked_their_way(tmp_path: Path) -> None:
    data = _placed(new_guide_data())
    assert data["tests"][1]["intro"] == MOTORS_UNCHECKED

    def quiet(made: dict[str, Any]) -> None:
        for one in made["tests"]:
            one["intro"] = "Have fun."

    folder = plant_new_guide(tmp_path, data, quiet)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert "does not say that nobody checked their way" in " | ".join(loaded.checked.reasons)


def test_the_way_the_battery_goes_in_is_worked_out_from_the_solids() -> None:
    building = cart._building()
    how = building.last_of_all(_guide(building))
    assert isinstance(how, Last)
    assert (how.batteries, how.straps, how.over) == (("pack_1",), (), ())
    assert how.seen_from is not None
    assert only(DoStep, id="x", title="t", text="t").stops is False


@pytest.mark.parametrize("roofed", [False, True])
def test_what_lies_over_the_battery_is_undone_only_where_that_lets_it_in(roofed: bool) -> None:
    building = cart._building()
    walls = [
        box((40, 4, 30), (0, -30, 15)), box((40, 4, 30), (0, 0, 15)),
        box((4, 34, 30), (-20, -15, 15)), box((4, 34, 30), (20, -15, 15)),
    ]  # fmt: skip
    # A roof that is one with the walls lies over nothing: no person can take it off.
    roof = [box((44, 34, 2), (0, -15, 25))] if roofed else []
    resolved: Any = building.resolved
    for name, shape in {
        "deck_2": (*walls, *roof),
        "board_2": (box((44, 38, 2), (0, -15, 33)),),
    }.items():
        resolved.solids[name] = Placed.put(Shapes(shape), rotation(turn((0, 0, 0))), (0, 0, 0))
        resolved.instances.append(SimpleNamespace(id=name, part=name[:-2]))
    step = SimpleNamespace(arrivals=[SimpleNamespace(instances=("board_2",))])
    guide = _guide(building).model_copy(update={"assembly": (step,)})
    how = building.last_of_all(guide)
    assert how is not None
    assert how.shut
    assert how.over == (() if roofed else (("board", 1),))
