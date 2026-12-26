"""A guide says how its run ended, and carries every safety warning that follows from its parts.

The guide is the made-up one of ``ui_guide_rig`` in the second version of the layout. Each row of
the tables makes one mistake after the warnings were put in, so the checker has to find it alone.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from guide_writer_rig import only
from ui_guide_rig import (
    ADJUSTED,
    AFTER,
    FILES,
    at,
    guide_data,
    known_first,
    mm,
    new_guide_data,
    pieces,
    plant_first_guide,
    plant_new_guide,
    unfinished_guide_data,
    warned_data,
)

from physgate.build.guide import check
from physgate.build.guide.components import merged, reader
from physgate.build.guide.folder import guide_of, load
from physgate.build.guide.schema import Drawn, Figure, Guide, Part, Safety, SafetyCategory
from physgate.build.guide.warnings import (
    POWER_CHECK,
    WIRING,
    _Asked,
    _fuse,
    faults,
    required,
    warned,
)

Data = dict[str, Any]
Edit = Callable[[Data], None]


def _one(held: list[Data], name: str) -> Data:
    (found,) = [one for one in held if one["id"] == name]
    return found


def _reasons(run: Path, data: Data | None = None, edit: Edit | None = None) -> tuple[str, ...]:
    folder = plant_new_guide(run, data, edit)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    return loaded.checked.reasons


def _holders(guide: Data) -> Iterator[tuple[str, list[Data]]]:
    """Every place of a guide that holds rule warnings, by a name of its own."""
    yield "guide", guide["rule_warnings"]
    yield "wiring", guide["wiring_rule_warnings"]
    if guide["wiring_checks"] is not None:
        yield "wiring_checks", guide["wiring_checks"]["rule_warnings"]
    for kind in ("assembly", "shopping", "program", "tests"):
        for one in guide[kind]:
            yield f"{kind}.{one['id']}", one["rule_warnings"]
    for one in guide["making"]:
        yield f"making.{one['part']}", one["rule_warnings"]


def _said(guide: Data) -> dict[str, set[str]]:
    return {where: {one["rule"] for one in held} for where, held in _holders(guide) if held}


def test_a_new_guide_and_one_of_an_unfinished_run_pass(tmp_path: Path) -> None:
    assert _reasons(tmp_path / "new") == ()
    assert _reasons(tmp_path / "unfinished", unfinished_guide_data()) == ()


def test_the_one_old_guide_passes_by_its_bytes_and_is_not_said_to_be_held_to_the_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = plant_first_guide(tmp_path)
    monkeypatch.setattr(check, "FIRST_GUIDES", known_first(folder))
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert loaded.checked.reasons == ()
    assert any("not held to the table of warnings" in line for line in loaded.checked.ran)


def test_a_new_guide_does_not_escape_the_table_by_calling_itself_old(tmp_path: Path) -> None:
    folder = plant_first_guide(tmp_path)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert loaded.guide is None
    assert loaded.checked.reasons == (
        "a guide of the first version has no safety rules, and no new one is read",
    )
    guide, _ = guide_of((folder / "guide.json").read_bytes())
    assert guide is not None
    files = {name: data for name, (data, _) in FILES.items()}
    assert check.check(guide, files, "").reasons == loaded.checked.reasons


def test_each_danger_is_warned_of_where_it_is_met() -> None:
    assert _said(warned_data(new_guide_data())) == {
        "wiring": {"battery_unplugged", "fuse", "polarity", "solder"},
        "wiring_checks": {"power_check"},
        "assembly.bracket_on": {
            "lithium_battery",
            "battery_unplugged",
            "fuse",
            "sharp_metal",
        },
        "making.bracket": {"sharp_metal"},
        "shopping.battery": {"lithium_battery"},
        "shopping.fuse": {"fuse"},
        "shopping.tape": {"no_rule"},
        # The computer's cable gives power first, and then the battery does.
        "program.load": {"first_power_up"},
        "tests.try": {"first_power_up"},
    }


def test_which_leg_goes_where_is_said_where_the_legs_are_joined() -> None:
    """A step lays the capacitor aside, and joins none of its legs."""
    guide, reasons = guide_of(json.dumps(new_guide_data()).encode())
    assert guide is not None, reasons
    where = [
        place for place, held in required(guide).items() if "polarity" in {o.rule for o in held}
    ]
    assert where == [WIRING]


def test_what_to_measure_first_is_said_beside_the_checks_and_not_before_the_pictures() -> None:
    guide, reasons = guide_of(json.dumps(new_guide_data()).encode())
    assert guide is not None, reasons
    assert guide.wiring_checks is not None

    def where(held: Guide) -> list[tuple[str, str]]:
        return [
            at for at, them in required(held).items() if "power_check" in {o.rule for o in them}
        ]

    assert where(guide) == [("list", guide.wiring_checks.id)]
    assert where(guide.model_copy(update={"wiring_checks": None})) == [WIRING]


def test_a_fuse_and_its_holder_are_warned_of_once_in_a_step() -> None:
    guide, reasons = guide_of(json.dumps(new_guide_data()).encode())
    assert guide is not None, reasons
    fuse = next(one for one in guide.parts if one.safety and one.safety.category == "fuse")
    drawn = [
        fuse.model_copy(update={"id": name, "drawn": only(Drawn, name=name)})
        for name in ("cartridge_fuse", "fuse_holder")
    ]
    left = next(one for one in guide.unplaced if one.part == fuse.id)

    def said(*parts: Part) -> list[str]:
        held = guide.model_copy(
            update={
                "parts": (*(one for one in guide.parts if one is not fuse), *parts),
                "unplaced": tuple(left.model_copy(update={"part": one.id}) for one in parts),
                "shopping": (),
                "wiring": tuple(
                    one.model_copy(update={"left_part": parts[0].id})
                    if one.left_part == fuse.id
                    else one
                    for one in guide.wiring
                ),
            }
        )
        at = ("step", left.step or "")
        return [one.text for one in required(held)[at] if one.rule == "fuse"]

    assert [one.startswith("Fit ") for one in said(*drawn)] == [True]
    # A holder alone has no fuse in it that is known, so nobody is told to fit one.
    assert [one.startswith("Do not fit ") for one in said(drawn[1])] == [True]


def test_the_rating_of_a_fuse_is_not_said_to_be_its_holder_s() -> None:
    rated = Safety(category="fuse", rating=Figure(value=1.5, unit="A"))
    assert _fuse("Fuse", rated).startswith("Fit Fuse with the rating the design states, 1.5 A")
    held = _fuse("Fuse holder", rated, holder=True)
    assert held.startswith("The fuse that goes into Fuse holder is one of 1.5 A")
    data = new_guide_data()
    guide, reasons = guide_of(json.dumps(data).encode())
    assert guide is not None, reasons
    fuse = next(one for one in guide.parts if one.safety and one.safety.category == "fuse")
    holder = fuse.model_copy(update={"drawn": only(Drawn, name="fuse_holder")})
    parts = tuple(holder if one is fuse else one for one in guide.parts)
    asked = required(guide.model_copy(update={"parts": parts}))
    said = [one.text for one in asked[WIRING] if one.rule == "fuse"]
    assert [one.startswith("Do not fit ") for one in said] == [True], "no fuse is known to be in it"


def test_sharp_parts_of_one_place_are_warned_of_together() -> None:
    asked = _Asked()
    for name in ("Plate", "Shim", "Plate", "Cam"):
        asked.cut([("step", "one")], name)
    asked.cut([("step", "two")], "Shaft")
    (one,), (two,) = asked.held.values()
    assert one.text.startswith("Plate, Shim and Cam are cut metal")
    assert "Clamp them before" in one.text
    assert two.text.startswith("Shaft is cut metal")
    assert "Clamp it before" in two.text
    for number in range(100):
        asked.cut([("step", "two")], f"Bracket number {number}")
    assert asked.held["step", "two"][0].text.startswith("101 of the parts here are cut metal")


def test_a_warning_says_the_design_s_own_figures() -> None:
    held = dict(_holders(warned_data(new_guide_data())))
    said = {one["rule"]: one["text"] for one in (*held["wiring"], *held["wiring_checks"])}
    assert "2 A" in said["fuse"]
    assert "Never bridge it" in said["fuse"]
    assert "plus leg goes to “+5V” and the minus leg to “GND”" in said["polarity"]
    # What to hold the tips on is said in the checks alone: there the meter is set first, and the
    # battery is out.
    assert said["power_check"] == POWER_CHECK
    assert "GND" not in POWER_CHECK
    assert POWER_CHECK.index("multimeter is set first") < POWER_CHECK.index("is taken away")
    assert POWER_CHECK.index("is taken away") < POWER_CHECK.index("a tip touches the robot")
    assert held["shopping.tape"][0]["text"].startswith("No safety rule covers this part")


def test_a_guide_with_no_steps_and_no_wiring_warns_at_its_head() -> None:
    held = unfinished_guide_data()
    held["wiring"], held["power_nets"], held["program"], held["tests"] = [], [], [], []
    held["files"] = [one for one in held["files"] if one["file"] != "programs/check.ino"]
    assert _said(warned_data(held))["guide"] == {"battery_unplugged", "polarity", "first_power_up"}


def _every_warning() -> list[tuple[str, int]]:
    held = warned_data(new_guide_data())
    return [(where, i) for where, there in _holders(held) for i in range(len(there))]


@pytest.mark.parametrize(("where", "i"), _every_warning())
def test_a_guide_that_lacks_one_warning_is_refused(where: str, i: int, tmp_path: Path) -> None:
    gone: list[str] = []

    def drop(guide: Data) -> None:
        gone.append(dict(_holders(guide))[where].pop(i)["text"])

    reasons = _reasons(tmp_path, edit=drop)
    assert len(reasons) == 1
    assert "lacks the warning" in reasons[0]
    assert gone[0] in reasons[0]


def _softer(guide: Data) -> None:
    warning = _one(guide["shopping"], "battery")["rule_warnings"][0]
    warning["text"] = warning["text"].replace("Never", "Try not to")


def _more(guide: Data) -> None:
    guide["rule_warnings"].append({"rule": "solder", "text": "Be careful."})


def _twice(guide: Data) -> None:
    held = _one(guide["shopping"], "battery")["rule_warnings"]
    held.append(copy.deepcopy(held[0]))


def _harmless(name: str) -> Edit:
    def edit(guide: Data) -> None:
        _one(guide["parts"], name)["safety"] = {"category": "none"}

    return edit


def _drawn_battery(guide: Data) -> None:
    plug = _one(guide["parts"], "plug")
    sizes = {"width": mm(6), "length": mm(6), "height": mm(6)}
    plug["drawn"] = {"name": "lipo_2s_xt60", "sizes": sizes}


def _no_net(guide: Data) -> None:
    guide["power_nets"] = []


def _bracket(**more: Any) -> Edit:  # noqa: ANN401
    def edit(guide: Data) -> None:
        guide["making"][0].update(more)

    return edit


def _unplaced(**more: Any) -> Edit:  # noqa: ANN401
    def edit(guide: Data) -> None:
        guide["unplaced"][4].update(more)

    return edit


def _place_the_unsized(guide: Data) -> None:
    guide["instances"].append(guide["instances"][-1] | {"id": "tape", "part": "tape"})
    guide["assembly"][-1]["arrivals"][0]["instances"].append("tape")
    guide["unplaced"].pop()


def _uncounted(where: str, *, but: bool = False) -> Edit:
    """The tape without a count, everywhere but in ``where``; or in ``where`` alone."""

    def edit(guide: Data) -> None:
        gives = [one for item in guide["shopping"] for one in item["gives"]]
        held = {
            "parts": [_one(guide["parts"], "tape")],
            "unplaced": [one for one in guide["unplaced"] if one["part"] == "tape"],
            "gives": [one for one in gives if one["part"] == "tape"],
        }
        assert all(held.values())
        for name, those in held.items():
            for one in those if (name == where) != but else ():
                one["count"] = None

    return edit


def _uncounted_and_unsaid(guide: Data) -> None:
    _uncounted("nowhere", but=True)(guide)
    guide["unplaced"] = [one for one in guide["unplaced"] if one["part"] != "tape"]


def _nothing_made(guide: Data) -> None:
    guide["making"] = []


def _sold_bracket(guide: Data) -> None:
    guide["making"][0]["part"] = "tape"


def _program_to_cut(guide: Data) -> None:
    guide["making"][0]["file"] = "programs/check.ino"


REFUSED: dict[str, tuple[Edit, str]] = {
    "a softer warning": (_softer, "lacks the warning lithium_battery"),
    "a warning of nobody's table": (_more, "has a warning solder that the table does not give"),
    "a warning twice": (_twice, "has the same warning twice"),
    "metal called harmless": (_harmless("bracket"), "bracket is cut_metal, and its safety cat"),
    "a drawn battery called harmless": (_drawn_battery, "plug is lithium_battery, and its safety"),
    "a battery and no net to check": (_no_net, "names no net to check"),
    "more made than used": (_bracket(count=pieces(2)), "1 of bracket are used, and 2 are made"),
    "nothing made": (_nothing_made, "1 of bracket are used, and 0 are made"),
    "a bought part made": (_sold_bracket, "tape is bought, and the making list has it"),
    "a file no workshop opens": (_program_to_cut, "check.ino, which is no drawing"),
    "a missing file to make": (_bracket(file="making/else.step"), "making/else.step"),
    "too many without a place": (_unplaced(count=pieces(2)), "0 are placed and 2 have no pos"),
    "a count nobody recorded, and one in the list": (_uncounted("gives", but=True), "gives one"),
    "a count nobody recorded, and some unplaced": (_uncounted("unplaced", but=True), "gives one"),
    "a count called unknown in the list": (_uncounted("gives"), "tape is known, and the guide"),
    "a count called unknown of the unplaced": (_uncounted("unplaced"), "tape is known, and the"),
    "a count nobody recorded, unsaid": (_uncounted_and_unsaid, "nothing says so"),
    "a made part without a count": (_bracket(count=None), "count"),
    "no place, for a part unknown": (_unplaced(part="glue"), "names the part glue"),
    "no place, in no step": (_unplaced(step="later"), "names the step later"),
    "a place without a size": (_place_the_unsized, "tape is placed, and the guide records no size"),
}


def test_a_count_the_run_does_not_record_is_said_and_passes(tmp_path: Path) -> None:
    assert _reasons(tmp_path, edit=_uncounted("nowhere", but=True)) == ()


@pytest.mark.parametrize("name", REFUSED)
def test_one_mistake_refuses_a_new_guide_and_says_which(name: str, tmp_path: Path) -> None:
    edit, words = REFUSED[name]
    reasons = _reasons(tmp_path, edit=edit)
    assert any(words in reason for reason in reasons), reasons


def test_a_part_may_be_graver_than_its_picture_and_not_milder() -> None:
    def said(category: SafetyCategory) -> list[str]:
        data = new_guide_data()
        _drawn_battery(data)
        guide, _ = guide_of(json.dumps(data).encode())
        assert guide is not None
        parts = tuple(
            one.model_copy(update={"safety": Safety(category=category)})
            if one.id == "plug"
            else one
            for one in guide.parts
        )
        changed = warned(guide.model_copy(update={"parts": parts}))
        return [one for one in faults(changed) if "its safety category says" in one]

    assert said("lithium_battery") == []
    assert said("mains") == []
    assert said("battery") != []


def test_a_drawing_that_is_none_is_refused(tmp_path: Path) -> None:
    folder = plant_new_guide(tmp_path)
    data = b"no drawing"
    made = json.loads((folder / "guide.json").read_text(encoding="utf-8"))
    (folder / "making" / "bracket.step").write_bytes(data)
    (listed,) = [one for one in made["files"] if one["file"] == "making/bracket.step"]
    listed["sha256"], listed["size"]["value"] = hashlib.sha256(data).hexdigest(), len(data)
    (folder / "guide.json").write_text(json.dumps(made), encoding="utf-8")
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert loaded.checked.reasons == (
        "the file making/bracket.step is not a drawing a workshop opens",
    )


def _parts_without_a_safety(guide: Data) -> None:
    for one in (*guide["parts"], *guide["shopping"]):
        one.pop("safety", None)


def test_a_guide_does_not_escape_the_table_by_leaving_the_categories_out(tmp_path: Path) -> None:
    data = new_guide_data()
    _parts_without_a_safety(data)
    said = _said(warned_data(data))
    assert "no_rule" in said["shopping.battery"]
    assert "lithium_battery" not in said["shopping.battery"]
    # Left out of the parts once the warnings are in, each is missed.
    assert any("lacks the warning no_rule" in one for one in _reasons(tmp_path, data, _forget_all))


def _forget_all(guide: Data) -> None:
    for _, held in _holders(guide):
        held.clear()


@pytest.mark.parametrize(
    ("name", "rating"), [("battery", "battery"), ("fuse", "fuse"), ("motor", "supply")]
)
def test_a_rating_the_design_lacks_is_said_and_never_guessed(name: str, rating: str) -> None:
    data = new_guide_data()
    for one in (_one(data["parts"], name), _one(data["shopping"], name)):
        one["safety"] = {"category": rating}
    held = dict(_holders(warned_data(data)))
    for where in (f"shopping.{name}", "assembly.bracket_on", "wiring"):
        (said,) = [one["text"] for one in held[where] if one["rule"] == "rating_missing"]
        assert "does not record the rating" in said
        assert "Stop here" in said


@pytest.mark.parametrize(
    ("volts", "current", "dangerous"),
    [
        (50, None, False),
        (50.5, None, True),
        (51, "ac", True),
        (120, "dc", False),
        (121, "dc", True),
    ],
)
def test_a_voltage_that_can_kill_gets_no_build_steps(
    volts: float, current: str | None, dangerous: bool, tmp_path: Path
) -> None:
    data = new_guide_data()
    data["power_nets"][0] |= {"volts": {"value": volts, "unit": "V"}, "current": current}
    reasons = _reasons(tmp_path, data)
    assert any("its build has a danger to life" in one for one in reasons) == dangerous
    assert bool(reasons) == dangerous


def test_a_guide_with_mains_shows_its_parts_and_no_steps(tmp_path: Path) -> None:
    data = unfinished_guide_data()
    data["run"] = new_guide_data()["run"]
    data["shopping"][-1]["safety"] = {"category": "mains"}
    refused = _reasons(tmp_path / "steps", data)
    assert refused[0].startswith("tape: mains or a dangerous voltage")
    data["wiring"], data["wiring_checks"], data["program"], data["tests"] = [], None, [], []
    data["files"] = [one for one in data["files"] if one["file"] != "programs/check.ino"]
    assert _reasons(tmp_path / "none", data) == ()
    assert "mains" in _said(warned_data(data))["guide"]


def test_a_guide_with_mains_never_tells_a_person_to_measure_or_to_power_it() -> None:
    data = new_guide_data()
    data["shopping"][-1]["safety"] = {"category": "mains"}
    said = set().union(*_said(warned_data(data)).values())
    assert "mains" in said
    assert not said & {"power_check", "first_power_up"}


@pytest.mark.parametrize(
    ("joints", "warned_of"), [("plugged", False), ("soldered", True), (None, True)]
)
def test_joints_nobody_recorded_are_warned_of_as_soldered(
    joints: str | None, warned_of: bool
) -> None:
    data = new_guide_data() | {"joints": joints}
    assert ("solder" in _said(warned_data(data))["wiring"]) == warned_of


@pytest.mark.parametrize(
    ("joints", "warned_of"), [("plugged", False), ("soldered", True), (None, True)]
)
def test_a_step_with_the_first_joints_warns_of_the_hot_iron_itself(
    joints: str | None, warned_of: bool
) -> None:
    """The page of the wiring, which has the same warning, comes after every step."""
    data = new_guide_data() | {"joints": joints}
    step, other = data["assembly"][:2]
    step["text"] = ["Join these wires as pictures 1 and 2 of the wiring show."]
    said = _said(warned_data(data))
    assert ("solder" in said.get(f"assembly.{step['id']}", set())) == warned_of
    assert "solder" not in said.get(f"assembly.{other['id']}", set())


def _assembled(guide: Data) -> None:
    held = new_guide_data()
    guide["instances"], guide["assembly"] = held["instances"], held["assembly"]


def test_a_run_that_did_not_finish_has_no_assembly_in_its_guide(tmp_path: Path) -> None:
    data = unfinished_guide_data()
    _assembled(data)
    reasons = _reasons(tmp_path, data)
    assert "the guide has an assembly step, and its run did not finish" in reasons


def test_a_finished_run_s_guide_has_an_assembly(tmp_path: Path) -> None:
    data = new_guide_data()
    for name in ("instances", "assembly", "cables", "unplaced", "fits"):
        data[name] = []
    del data["front"]
    data["tests"][0]["steps"][0]["shows"].pop()
    reasons = _reasons(tmp_path, data)
    assert "the guide has not an assembly step" in reasons


def _all_unplaced(guide: Data) -> None:
    guide["unplaced"] = [
        {
            "part": one["id"],
            "count": one["count"],
            "why": "No place is recorded.",
            "step": guide["assembly"][-1]["id"],
            "source": AFTER,
        }
        for one in guide["parts"]
    ]
    guide["instances"], guide["cables"], guide["fits"] = [], [], []
    del guide["front"]
    guide["tests"][0]["steps"][0]["shows"].pop()
    for step in guide["assembly"]:
        step["arrivals"] = []


def test_a_design_that_records_no_position_has_steps_and_no_picture(tmp_path: Path) -> None:
    data = new_guide_data()
    _all_unplaced(data)
    assert _reasons(tmp_path, data) == ()


def _first(**more: Any) -> Edit:  # noqa: ANN401
    def edit(guide: Data) -> None:
        guide.update(more)

    return edit


def _old_and_arranged(guide: Data) -> None:
    guide["instances"][0]["source"] = {"kind": "arranged_after_the_run"}


def _old_and_moved(guide: Data) -> None:
    guide["instances"][0]["source"] = ADJUSTED


def _old_and_unsure(guide: Data) -> None:
    guide["instances"][0]["unsure"] = "Which way round is not recorded."


def _old_and_judged(guide: Data) -> None:
    guide["parts"][0]["safety"] = {"category": "none"}


def _old_and_empty(guide: Data) -> None:
    guide["instances"], guide["assembly"], guide["cables"] = [], [], []


@pytest.mark.parametrize(
    ("edit", "words"),
    [
        (_first(run=new_guide_data()["run"]), "has no run"),
        (_first(joints="plugged"), "has no joints"),
        (_old_and_arranged, "has no part arranged after the run"),
        (_old_and_moved, "has no part moved after the run"),
        (_old_and_unsure, "has no unsure"),
        (_old_and_judged, "has no safety"),
        (_old_and_empty, "the guide has not an assembly step"),
    ],
)
def test_a_guide_of_the_first_version_has_nothing_of_the_second(
    edit: Edit, words: str, tmp_path: Path
) -> None:
    folder = plant_first_guide(tmp_path, edit)
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    assert any(words in one for one in loaded.checked.reasons), loaded.checked.reasons


def _run(**more: Any) -> Edit:  # noqa: ANN401
    def edit(guide: Data) -> None:
        guide["run"].update(more)

    return edit


def _run_gone(guide: Data) -> None:
    del guide["run"]


def _no_points(guide: Data) -> None:
    guide["open_points"] = []


def _an_arranged_text(guide: Data) -> None:
    guide["notes"][0]["source"] = {"kind": "arranged_after_the_run"}


def _rated(name: str, **safety: Any) -> Edit:  # noqa: ANN401
    def edit(guide: Data) -> None:
        _one(guide["parts"], name)["safety"] = safety

    return edit


def _moved(**more: Any) -> Edit:  # noqa: ANN401
    def edit(guide: Data) -> None:
        guide["instances"][0]["source"] = ADJUSTED | more

    return edit


def _moved_text(guide: Data) -> None:
    guide["notes"][0]["source"] = ADJUSTED


def test_a_place_moved_after_the_run_names_a_file_the_run_has(tmp_path: Path) -> None:
    reasons = _reasons(tmp_path, edit=_moved(file="modules/stand/else.py"))
    assert reasons == (
        "an entry says it comes from the run's file modules/stand/else.py, "
        "which the run does not have",
    )


AMPS = {"value": 2, "unit": "A"}


@pytest.mark.parametrize(
    "edit",
    [
        _run_gone,
        _no_points,
        _run(state="finished"),
        _run(state="unfinished"),
        _run(why=["It stopped."]),
        _run(modules=[{"module": "stand", "merged": False}]),
        _run(commit="abc"),
        _an_arranged_text,
        _moved_text,
        _moved(by=mm(3.1)),
        _moved(by=mm(-3.1)),
        _moved(by=mm(0)),
        _moved(axis="xy"),
        _rated("battery", category="battery", rating=AMPS),
        _rated("motor", category="motor", rating=AMPS),
        _rated("motor", category="motor", polarity={"plus": "A", "minus": "B"}),
        _rated("motor", category="harmless"),
        _first(schema=3),
        _first(joints="glued"),
    ],
)
def test_a_new_guide_outside_its_closed_layout_is_not_read(edit: Edit) -> None:
    held = new_guide_data()
    assert guide_of(json.dumps(held).encode())[1] == ()
    edit(held)
    guide, reasons = guide_of(json.dumps(held).encode())
    assert guide is None
    assert reasons[0] == "the guide is not one this version reads"


def test_a_plain_cylinder_is_as_large_as_the_space_its_part_takes(tmp_path: Path) -> None:
    def drawn(radius: float) -> Edit:
        def edit(guide: Data) -> None:
            plug = _one(guide["parts"], "plug")
            cylinder = {"kind": "cylinder", "radius": mm(3), "length": mm(6), "centre": at(0, 0, 3)}
            plug["shape"] = [cylinder]
            sizes = {"radius": mm(radius), "height": mm(6)}
            plug["drawn"] = {"name": "plain_cylinder", "sizes": sizes}

        return edit

    # Drawn as a plain cylinder it may be anything, and its joints wait: that is another rule.
    right = _reasons(tmp_path / "right", edit=drawn(3))
    assert not any("the picture of plug" in one for one in right)
    reasons = _reasons(tmp_path / "wide", edit=drawn(6))
    assert any("the picture of plug ends at x = -6 mm" in one for one in reasons)


def test_a_price_may_be_in_pounds() -> None:
    held = guide_data()
    held["shopping"][1]["price"] = {"value": 12.5, "unit": "GBP"}
    assert guide_of(json.dumps(held).encode())[1] == ()
