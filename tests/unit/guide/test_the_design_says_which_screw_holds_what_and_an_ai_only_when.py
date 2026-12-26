"""Joints come from the design's places, shapes and tables; an answer only says when each is made.

A small cart stands for a build: a printed deck, a gear motor under it held by two short screws, a
lid held by two long screws and their nuts, a hub on the motor's shaft with a set screw, a board
stuck to the deck, and a battery.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import guide_writer_rig as rig
import pytest
from guide_writer_rig import only

from physgate.build.guide.said import several
from physgate.build.guide.schema import Count, Drawn, FromRun, Part, Safety
from physgate.build.guide.solids import Placed, Shapes, rotation
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Bench, Making, made
from physgate.build.guide.writer.joints import Held, held_together
from physgate.build.guide.writer.sections import Building, read
from physgate.build.guide.writer.spaces import bar, box, drilled, turn
from physgate.build.guide.writer.steps import Assembly, Ordered
from physgate.build.guide.writer.tables import (
    forward_of,
    glued_with,
    listed_joints,
    piece_of,
    rows_in,
    size_said,
    turned_back,
)
from physgate.build.guide.writer.work import Sources

TABLE = "modules/mechanical/notes.md"
LIST = "modules/mechanical/list.tsv"
#: What the run's tables say of the cart.
SAID = """\
Axes: x forward, y left, z up. The lid cannot be glued.

| Step | Fastener | How |
|---|---|---|
| 1 | lid to deck | turn the nut until it touches, then back it off 90 deg |
| 2 | electronics | foam tape; the pack by its strap |
| 3 | shim | one under the head and the nut of each screw |
"""
ROWS = "what\tx\nlong screw M3x16, lid to deck\t0\nsleeve and shims (2), motor plate\t0\n"


def _part(own: str, role: str, drawn: str | None = None, **more: Any) -> Part:  # noqa: ANN401
    return only(Part, 
        source=FromRun(kind="run", file=TABLE), id=own, name=more.get("name", own.capitalize()),
        role=role, count=None, shape=more.get("shape", ()),
        safety=Safety(category=more.get("category", "none")),
        drawn=None if drawn is None else only(Drawn, name=drawn, sizes={}),
    )  # fmt: skip


def _screw(long: float) -> tuple[Any, ...]:
    return (bar(1.5, long, (0, 0, -long / 2)), bar(2.75, 3, (0, 0, 1.5)))


HEX = (bar(2.75, 4, bore=1.5),)
SHAPES: dict[str, tuple[Any, ...]] = {
    # Two rows of holes: at x -40 and 40 for the lid, at -10 and 10 for the motor.
    "deck": drilled((100, 60, 4), [(-40, 0), (40, 0), (-10, 0), (10, 0)], 1.7),
    "lid": drilled((100, 60, 4), [(-40, 0), (40, 0)], 1.7),
    "motor": (*drilled((30, 30, 20), [(-10, 0), (10, 0)], 1.4), bar(3, 40, (0, 25, 0), "y")),
    "hub": (bar(12, 10, (0, 0, 0), "y", 3.0),),
    "board": (box((20, 20, 2)),),
    "pack": (box((30, 20, 10)),),
    "short": _screw(6),
    "long": _screw(16),
    "nut": HEX,
    "grub": (bar(1.5, 9, (0, 0, -4.5)),),
}
PARTS = [
    _part("deck", "printed"),
    _part("lid", "printed"),
    _part("motor", "bought", "gearmotor_25d", category="motor"),
    _part("hub", "printed"),
    _part("board", "bought", "arduino_micro"),
    _part("pack", "bought", category="lithium_battery"),
    _part("short", "fastener", "screw_button", name="Screw M3 × 6", shape=SHAPES["short"]),
    _part("long", "fastener", "screw_socket", name="Screw M3 × 16", shape=SHAPES["long"]),
    _part("nut", "fastener", "lock_nut", name="Lock nut M3", shape=HEX),
    _part("grub", "fastener", "screw_set", name="Set screw M3 × 9", shape=SHAPES["grub"]),
]
#: The deck's top is at z 2, the lid lies on it, and the motor hangs under it.
AT: dict[str, tuple[float, float, float]] = {
    "deck_1": (0, 0, 0), "lid_1": (0, 0, 4), "motor_1": (0, 0, -12), "hub_1": (0, 35, -12),
    "board_1": (0, 20, 7), "pack_1": (0, -15, 11), "short_1": (-10, 0, 2), "short_2": (10, 0, 2),
    "long_1": (-40, 0, 6), "long_2": (40, 0, 6), "nut_1": (-40, 0, -4), "nut_2": (40, 0, -4),
    "grub_1": (0, 35, 0),
}  # fmt: skip


def _building(
    said: str = SAID, *, without: tuple[str, ...] = (), wired: tuple[str, ...] = ("board",),
    more: dict[str, tuple[float, float, float]] | None = None,
    rows: dict[str, str] | None = None,
) -> Building:  # fmt: skip
    at = {k: v for k, v in {**AT, **(more or {})}.items() if k not in without}
    # The short screws' heads are sunk into the lid's shadow: a lid with room for them.
    solids = {
        name: Placed.put(Shapes(SHAPES[name[:-2]]), rotation(turn((0, 0, 0))), where)
        for name, where in at.items()
    }
    named = rows if rows is not None else {"long": "long screw M3x16, lid to deck"}
    resolved = SimpleNamespace(
        parts=PARTS, solids=solids, unplaced=(), held_by={},
        rows={part: (LIST, row) for part, row in named.items()},
        instances=[SimpleNamespace(id=one, part=one[:-2]) for one in solids],
    )  # fmt: skip
    wiring = tuple(
        SimpleNamespace(left_part=one, left=one, right_part=None, wires=()) for one in wired
    )
    guide = SimpleNamespace(parts=PARTS, unplaced=(), wiring=wiring, unwired=(), shopping=())
    sources = Sources(rig.work({TABLE: said.encode(), LIST: ROWS.encode()}))
    return Building(SimpleNamespace(guide=guide, said={}), resolved, sources)  # type: ignore[arg-type]


def _held(**given: Any) -> Held:  # noqa: ANN401
    building = _building(**given)
    return held_together(building.resolved, building.sources, building.boards)


# -- the joints ----------------------------------------------------------------------------------


def test_what_a_screw_holds_is_what_lies_round_it() -> None:
    joints = {one.screw: one for one in _held().joints}
    assert set(joints) == {"short_1", "short_2", "long_1", "long_2", "grub_1"}
    long, short, grub = joints["long_1"], joints["short_1"], joints["grub_1"]
    assert (long.holds, long.form, long.beside) == (("lid_1", "deck_1"), "nut", ("nut_1",))
    assert (short.holds, short.form, short.beside) == (("deck_1", "motor_1"), "metal", ())
    assert (grub.holds, grub.form) == (("hub_1", "motor_1"), "set")
    assert long.past


def test_a_nut_in_a_pocket_is_told_from_one_that_can_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    pocket = (*SHAPES["deck"], bar(8, 4, (-40, 0, -4), bore=3.2))
    monkeypatch.setitem(SHAPES, "deck", pocket)
    joints = {one.screw: one.form for one in _held().joints}
    assert (joints["long_1"], joints["long_2"]) == ("nut_in_pocket", "nut")


def test_a_screw_into_a_printed_part_is_said_to_turn_into_plastic() -> None:
    joints = {one.screw: one for one in _held(without=("nut_1", "motor_1", "grub_1")).joints}
    assert joints["long_1"].form == "plastic"


def test_a_screw_and_a_nut_that_hold_nothing_are_left_open() -> None:
    held = _held(more={"long_3": (0, 200, 0), "nut_3": (90, 200, 0)})
    assert held.loose == ("long_3", "nut_3")
    assert [title for title, *_ in held.open][:2] == [
        "Screw M3 × 16: what it holds", "Lock nut M3: what it holds",
    ]  # fmt: skip


def test_a_sleeve_no_list_gives_is_said_and_left_open() -> None:
    held = _held(rows={"short": "short screw M3x6, motor plate"})
    assert {one.lacks for one in held.joints if one.screw.startswith("short")} == {"sleeve"}
    assert held.open[0][0] == "No sleeve to buy or to make"
    # The list has two of them, for two screws. The "(2)" of its row is how many shims there are.
    assert held.open[0][1].endswith("one: Deck and Motor (2).")


# -- what the tables say -------------------------------------------------------------------------


def _rows(said: str) -> Any:  # noqa: ANN401
    return rows_in(Sources(rig.work({TABLE: said.encode()})))


@pytest.mark.parametrize(
    ("cell", "by"),
    [
        ("foam tape", "double-sided foam tape"),
        ("glued with epoxy", "epoxy glue"),
        ("bonded with a contact adhesive for polyethylene foam on its ceiling",
         "contact adhesive for polyethylene foam"),
        ("glue, then a screw; no tool", "glue"),
        ("cannot be glued", None),
        ("can't take glue", None),
        ("glue is not needed", None),
        ("glue or a screw", None),
        ("holes for the glue gun", None),
        ("a screw instead of glue", None),
        ("press fit", None),
    ],
)  # fmt: skip
def test_glue_is_said_only_where_a_cell_about_the_part_begins_with_it(
    cell: str, by: str | None
) -> None:
    found = glued_with(_rows(f"| 1 | plate | {cell} |\n"), ["plate"])
    assert (None if found is None else found[0]) == by


def test_prose_and_two_tables_that_disagree_say_nothing_of_glue() -> None:
    assert glued_with(_rows("The plate is glued with epoxy.\n"), ["plate"]) is None
    assert glued_with(_rows("| plate | epoxy |\n| plate | foam tape |\n"), ["plate"]) is None
    # One row that says no outweighs another that says yes.
    assert glued_with(_rows("| plate | epoxy |\n| plate | never glue |\n"), ["plate"]) is None
    assert glued_with(_rows("| base plate | epoxy |\n"), ["plate"]) is None
    assert glued_with(_rows("| foam pads | epoxy |\n"), ["Foam pad front right"]) is not None


def test_a_nut_is_turned_back_only_as_a_table_says_of_its_own_joint() -> None:
    rows = _rows("| 5 | lid to deck | touch, then back off 90 deg |\n")
    found = turned_back(rows, "lid to deck")
    assert found is not None
    assert found[0] == 90
    assert turned_back(rows, "deck to frame") is None
    assert turned_back(rows, "") is None
    assert turned_back(_rows("| lid to deck | do not back off 90 deg |\n"), "lid to deck") is None


def test_a_joint_in_a_table_is_read_with_its_screws() -> None:
    row = "J1_pan_plate\tfasteners\t3\t1\tM3 ISO 4762 A2-70 x 10, ISO 4032 nut; stack 1.5 x 2\n"
    two = "J2_arm\tfasteners\t2\t1\tM3 x 10 and M2 x 5\nJ3_arm\tmargin\t2\t1\tM3 x 10\n"
    (one,) = listed_joints(rows_in(Sources(rig.work({LIST: (row + two).encode()}))))
    assert (one.count, one.thread, one.lengths, one.nut) == (3, "3", ("10",), True)
    names = {"pan_plate": "Pan plate", "plate": "Plate", "arm": "Arm"}
    assert piece_of(one.label, names) == "pan_plate"
    assert piece_of("J4_pan_switch", names) is None


def test_a_name_gives_a_size_only_where_it_gives_one() -> None:
    assert size_said("ISO 4762 M3x16") == ("3", "16")
    assert size_said("Screw M2.5 × 8, hex socket") == ("2.5", "8")
    assert size_said("M3x16 or M3x6") is None
    assert size_said("ISO 10511 M3 locknut") is None


@pytest.mark.parametrize(
    ("said", "way"),
    [("Axes: x forward, y left", "+x"), ("-y is forward", "-y"), ("The front is nice", None),
     ("x forward\nIn the old frame y forward", None)],
)  # fmt: skip
def test_the_front_is_known_where_the_design_s_frame_says_it(said: str, way: str | None) -> None:
    assert forward_of(Sources(rig.work({TABLE: said.encode()}))) == way


# -- the steps -----------------------------------------------------------------------------------


def _act(do: str, part: str, *to: str) -> dict[str, Any]:
    return {"do": do, "part": part, "to": list(to)}


def _step(*brings: str, do: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    return {"brings": list(brings), "actions": list(do)}


def _good() -> list[dict[str, Any]]:
    return [
        _step("motor", do=(_act("lay_down", "motor"),)),
        _step("deck", do=(_act("set_on", "deck", "motor"), _act("fasten", "deck", "motor"))),
        _step("hub", do=(_act("push_onto", "hub", "motor"), _act("fasten", "hub", "motor"))),
        _step("lid", do=(_act("set_on", "lid", "deck"), _act("fasten", "lid", "deck"))),
        _step("board", do=(_act("set_on", "board", "lid"),)),
        _step("pack"),
    ]


def _judged(steps: list[dict[str, Any]], **given: Any) -> tuple[Any, list[str], Building]:  # noqa: ANN401
    """The steps of an answer, and every reason that code has against them."""
    building = _building(**given)
    answer, why = read(Assembly, {"steps": steps})
    assert answer is not None, why
    answer = building._without_later(answer)
    brings, told, reasons = building.brings(answer.steps)
    ordered = Ordered(answer, brings, told)
    reasons += building.out_of_order(ordered)
    _, done, refused, _ = building.steps(ordered)
    return done, [*reasons, *(one.why for one in refused)], building


def test_the_program_brings_each_screw_with_its_own_joint() -> None:
    steps, why, _ = _judged(_good())
    assert why == []
    text = [" ".join(one.text) for one in steps]
    assert "Take the 2 screws M3 × 6. They fasten the deck to the motor." in text[1]
    assert "Take the set screw M3 × 9. It fastens the hub to the motor." in text[2]
    assert "Take the 2 screws M3 × 16 and the 2 lock nuts M3." in text[3]
    assert "nut back" not in text[1]
    assert "back a quarter turn" in text[3]
    assert "Stick double-sided foam tape on the board" in text[4]
    brought = [set(one.arrivals[0].instances) for one in steps]
    assert brought[1] == {"deck_1", "short_1", "short_2"}
    assert brought[3] == {"lid_1", "long_1", "long_2", "nut_1", "nut_2"}
    # A hub is pulled at, not turned: its motor's gears do not bear that.
    assert "does not slide on its shaft" in steps[2].right_when


@pytest.mark.parametrize("named", ["long", "long_1", "nut", "short"])
def test_a_screw_an_answer_puts_in_another_step_goes_with_its_joint_all_the_same(
    named: str,
) -> None:
    steps = _good()
    steps[0]["brings"].append(named)
    done, why, _ = _judged(steps)
    assert why == []
    assert set(done[0].arrivals[0].instances) == {"motor_1"}


def _without(step: int, action: int) -> list[dict[str, Any]]:
    steps = _good()
    del steps[step]["actions"][action]
    return steps


def _swapped(step: int) -> list[dict[str, Any]]:
    steps = _good()
    steps[step]["actions"].reverse()
    return steps


@pytest.mark.parametrize(
    ("steps", "why"),
    [
        (_without(3, 1), "no step fastens lid_1 and deck_1, which long_1 holds together"),
        (_without(1, 1), "no step fastens deck_1 and motor_1, which short_1 holds together"),
        (_swapped(1), "deck is fastened there before it is put in its place"),
        (_swapped(2), "hub is fastened there before it is put in its place"),
        (
            [*_good()[:2], _step("hub", do=(_act("slide_into", "hub", "motor"),)), *_good()[3:]],
            "hub_1 goes round motor_1, not the other way",
        ),
    ],
)
def test_a_joint_never_made_or_an_order_that_cannot_be_is_sent_back(
    steps: list[dict[str, Any]], why: str
) -> None:
    assert any(why in one for one in _judged(steps)[1]), _judged(steps)[1]


@pytest.mark.parametrize(
    ("steps", "why"),
    [
        ([*_good()[:4], _good()[5], _good()[4]], "step 5 brings pack_1, a source of power"),
        ([*_good()[:4], _step("board", "pack")], "bring it last, in a step of its own"),
        ([_good()[0], _good()[5], *_good()[1:5]], "step 2 brings pack_1, a source of power"),
    ],
)
def test_a_supply_comes_last_of_the_assembly(
    steps: list[dict[str, Any]], why: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # What changes the power of another source is none itself, and still comes last. Any other
    # supply is held to be a battery, and is in no step at all.
    supply = _part("pack", "bought", category="supply", name="Converter")
    monkeypatch.setattr(
        sys.modules[__name__], "PARTS", [supply if one.id == "pack" else one for one in PARTS]
    )
    assert _judged(_good())[1] == []
    assert any(why in one for one in _judged(steps)[1]), _judged(steps)[1]


def test_what_something_goes_onto_comes_before_it_in_the_picture() -> None:
    steps = _good()
    steps[1:3] = [
        _step("hub", "deck", do=(_act("set_on", "deck", "motor"), _act("fasten", "deck", "motor"),
              _act("push_onto", "hub", "motor"), _act("fasten", "hub", "motor"))),
    ]  # fmt: skip
    steps[0] = _step("hub", "motor", do=(_act("push_onto", "hub", "motor"),))
    steps[1] = _step("deck", do=(_act("set_on", "deck", "motor"), _act("fasten", "deck", "motor")))
    done = _judged(steps)[0]
    first = done[0].arrivals[0].instances
    assert first.index("motor_1") < first.index("hub_1")


def test_joints_no_answer_makes_are_made_by_the_program_as_soon_as_they_can_be() -> None:
    bare = [_step(*one["brings"]) for one in _good()]
    _, why, building = _judged(bare)
    assert len(why) == 5
    answer = Ordered(*_read(building, bare))
    never = building.steps(answer)[3]
    _, done, refused, left = building.steps(answer, itself=never)
    assert (refused, left) == ([], [])
    assert "They fasten the lid to the deck." in " ".join(done[3].text)
    assert set(done[1].arrivals[0].instances) == {"deck_1", "short_1", "short_2"}


def _read(building: Building, steps: list[dict[str, Any]]) -> tuple[Any, Any, Any]:

    answer = Assembly.model_validate({"steps": steps}, strict=False)
    brings, told, _ = building.brings(answer.steps)
    return answer, brings, told


def test_what_lies_over_a_battery_may_follow_it() -> None:
    """A strap or a lid holds it; nothing else is turned or set down beside it."""
    building = _building(more={"hub_9": (0, -15, 30)})
    assert building._keeps("hub_9", "pack_1")
    assert building._keeps("lid_1", "pack_1")
    assert not building._keeps("motor_1", "pack_1")


# -- what is said once, and what is said first ---------------------------------------------------


def test_washers_go_where_the_tables_say_and_the_ones_between_go_in_first() -> None:
    building = _building()
    held = replace(_held(), small={"shim": ("a", 2)}, both_ends=True)
    parts = {one.id: one for one in (*PARTS, _part("shim", "fastener", name="Washer, 1 mm"))}
    coming = {name: name[:-2] for name in building.resolved.solids}
    bench = Bench(parts, building.resolved.solids, coming, {}, held, set())
    joints = {one.screw: replace(one, label="a") for one in held.joints}
    metal = made(Making((replace(joints["short_1"], lacks="sleeve"),)), bench)
    assert metal.before == "Lay one washer round each screw hole of the motor."
    assert "Put another washer on each screw, up against its head." in metal.lines
    nut = made(Making((replace(joints["long_1"], lacks=None),)), bench)
    assert nut.before is None
    under, over = (
        nut.lines.index(one)
        for one in (
            "Put one washer on each screw, up against its head.",
            "Put another washer over the end of each screw that comes out.",
        )
    )
    # One washer goes on before the screw is in its hole, and one after it.
    assert under < nut.lines.index("Put each screw through its hole, as the picture shows.") < over
    # Where no table says it, the guide says that.
    silent = replace(bench, held=replace(held, both_ends=False))
    unsaid = made(Making((joints["short_1"],)), silent)
    assert unsaid.before is None
    assert "do not say where in the joint they lie" in unsaid.remarks[0]
    words = fixed.step_words(parts, {"deck_1": "deck"}, [metal], [], held)
    assert words.text[0] == metal.before
    # A picture without the washers is not said to show the whole step.
    assert "Each part sits as it does in the picture" not in words.right_when


def test_what_every_joint_lacks_is_said_in_full_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(globals(), "ROWS", f"{ROWS}sleeve, lid to deck\t0\n")
    rows = {"short": "short screw M3x6, motor plate", "long": "long screw M3x16, lid to deck"}
    steps, _, _ = _judged(_good(), rows=rows)
    said = [" ".join(one.text) for one in steps if "sleeve" in " ".join(one.text)]
    assert len(said) == 2  # noqa: PLR2004
    assert "what to use in place of the 2 sleeves round the screws of this step" in said[0]
    assert "lists none to buy or to make" in said[0]
    assert "in place of the 2 sleeves" in said[1]
    assert "lists none here too, as in step 2" in said[1]
    assert "to buy or to make" not in said[1]
    # What to look at later is no question, and is said once.
    beside = [one for one in steps if "before each use" in " ".join(one.remarks)]
    assert len(beside) == 1


def _wired_guide(*pairs: tuple[str, str], stops: bool = False) -> Any:  # noqa: ANN401
    parts = [
        _part(one, "bought", drawn, category=kind).model_copy(
            update={"count": Count(value=n, unit="piece")}
        )
        for one, kind, n, drawn in (
            ("board", "none", 1, "arduino_micro"), ("sensor", "none", 1, "mpu6050_board"),
            ("eye", "none", 2, "sharp_ir_sensor"), ("motor", "motor", 1, None),
            ("pack", "battery", 1, None), ("thing", "none", 1, "plain_block"),
        )
    ]  # fmt: skip
    wiring = [
        SimpleNamespace(left=a, right=b, left_part=a, right_part=b, stops=stops) for a, b in pairs
    ]
    return SimpleNamespace(
        parts=parts, wiring=wiring, joints=None, tied_by_number=tuple(sum(pairs, ()))
    )


ALL_HERE = {f"{one}_1": one for one in ("board", "sensor", "eye", "motor", "pack", "thing")}


def test_wires_between_parts_that_come_together_are_joined_on_the_table_first() -> None:
    guide = _wired_guide(("motor", "board"), ("board", "sensor"), ("sensor", "board"))
    said = fixed.on_the_table(guide, ALL_HERE)
    cut, join = said
    assert "the wires between the board and the sensor" in cut
    # These are the first joints of all: the page of the wiring comes later.
    assert join == (
        "Solder only while nothing has power, and never on a battery itself. "
        "Put a piece of heat-shrink tube on each wire before you solder it: afterwards it cannot "
        "go on. Join these wires as pictures 2 and 3 of the wiring show."
    )
    assert "motor" not in cut
    # A thing that may be anything is joined to nothing before a person has looked at it.
    assert fixed.on_the_table(_wired_guide(("board", "thing"), ("thing", "sensor")), ALL_HERE) == ()
    # The step lists what these joints are made with, unless the design has plugs.
    guide.joints = None
    assert fixed.for_the_joints(guide, said) == ("Soldering iron and solder",)
    assert fixed.for_the_joints(guide, ()) == ()
    guide.joints = "plugged"
    assert fixed.for_the_joints(guide, said) == ()


@pytest.mark.parametrize(
    ("pair", "coming", "stops"),
    [
        (("board", "sensor"), {"board_1": "board"}, False),
        (("board", "eye"), ALL_HERE, False),
        (("board", "motor"), ALL_HERE, False),
        (("board", "pack"), ALL_HERE, False),
        (("board", "sensor"), ALL_HERE, True),
    ],
)
def test_no_wire_is_joined_early_that_leads_out_of_the_step_or_to_power(
    pair: tuple[str, str],
    coming: dict[str, str],
    stops: bool,  # noqa: FBT001
) -> None:
    assert fixed.on_the_table(_wired_guide(pair, stops=stops), coming) == ()


def test_an_empty_list_is_said_as_none_and_the_rest_of_the_feet_are_counted() -> None:
    assert several([]) == "none"
    foot = _part("foot", "bought", name="Foam foot, 40 mm")
    words = fixed.step_words({"foot": foot, "other": foot.model_copy(update={"id": "other"})},
        {f"f_{n}": "foot" if n else "other" for n in range(4)}, [], [], _held())  # fmt: skip
    assert "4 foam feet" in words.title
    assert "4 foam feet" in " ".join(words.text)


def test_a_power_switch_is_stuck_on_where_a_table_says_so_and_else_the_step_stops() -> None:
    """A switch that is pushed has to be held: its wires alone would give way."""
    switch = _part("board", "bought", "slide_switch_board", name="Power switch")
    switch = switch.model_copy(update={"safety": only(Safety, category="none")})
    parts = {"board": switch}
    bare = fixed.step_words(parts, {"board_1": "board"}, (), [], Held())
    assert bare.stops
    assert any("what holds the power switch" in one for one in bare.text)
    glued = Held(glue={"board": "double-sided foam tape"})
    told = fixed.step_words(parts, {"board_1": "board"}, (), [], glued)
    assert not told.stops
    assert told.text[0].startswith("Stick double-sided foam tape on the power switch")


def test_a_table_that_sticks_the_electronics_down_sticks_the_power_switch_too() -> None:
    kind = only(Drawn, name="slide_switch_board")
    building = _building(said="| 5 | electronics | foam tape | no tool |\n", wired=("board",))
    parts = tuple(
        one.model_copy(update={"drawn": kind}) if one.id == "board" else one for one in PARTS
    )
    resolved = SimpleNamespace(**{**vars(building.resolved), "parts": parts})
    held = held_together(resolved, building.sources, building.boards)  # type: ignore[arg-type]
    assert held.glue == {"board": "double-sided foam tape"}
