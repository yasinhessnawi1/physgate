"""What is done alike is said once, two titles are never one, and a shaft goes on part by part.

Two rehearsals of the prompts gave steps that a person with the parts in hand could not follow: one
of four foam pads was told of without which way round it goes, two steps had one title, and a shaft
was pushed through everything before the collars that sit between its bearings came.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from types import SimpleNamespace
from typing import Any

import guide_writer_rig as rig
import pytest
import whole_run_rig as whole
from test_an_ai_picks_what_a_step_says_and_never_writes_it import _box, _part

from physgate.build.guide.check import touching
from physgate.build.guide.schema import Box, Cylinder
from physgate.build.guide.solids import Placed, Shapes, rotation
from physgate.build.guide.stops import tells_of_power
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Told
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.sections import Building
from physgate.build.guide.writer.spaces import bar, box
from physgate.build.guide.writer.steps import Assembly, Ordered
from physgate.build.guide.writer.work import Sources


def _built(
    solids: dict[str, Placed], *steps: dict[str, Any], held: Held | None = None,
    names: dict[str, str] | None = None, front: dict[str, str] | None = None,
    rows: dict[str, str] | None = None,
) -> tuple[tuple[Any, ...], list[str]]:  # fmt: skip
    """The steps of an answer as the page has them, and all that code has against it.

    A placed part is of the kind its name says before the underscore.
    """
    kinds = {one: one.partition("_")[0] for one in solids}
    parts = tuple(
        _part(one, name=(names or {}).get(one, one.capitalize()), drawn=_drawing(one))
        for one in dict.fromkeys(kinds.values())
    )
    instances = tuple(SimpleNamespace(id=one, part=kinds[one], hangs=None) for one in solids)
    listed = {part: ("list.tsv", row) for part, row in (rows or {}).items()}
    resolved = SimpleNamespace(
        solids=solids, held_by={}, parts=parts, unplaced=(), rows=listed, instances=instances
    )
    guide = SimpleNamespace(
        parts=parts,
        unplaced=(),
        wiring=(),
        instances=instances,
        tests=(),
        schema_="2",
        shopping=(),
    )
    building = Building(SimpleNamespace(guide=guide, said={}), resolved, Sources(rig.work({})))  # type: ignore[arg-type]
    given = held or Held()
    building.__dict__["_held"] = Held(glue=given.glue, inside=given.inside, kinds=kinds)
    answer = Assembly.model_validate_json(json.dumps({"steps": steps, "front": front}))
    brings, named, why = building.brings(answer.steps)
    ordered = Ordered(answer, brings, named)
    _, done, refused, _ = building.steps(ordered)
    guide.assembly = done
    why += [one.why for one in refused] + building.out_of_order(ordered)
    return done, why + touching(guide, solids)  # type: ignore[arg-type]


def _drawing(kind: str) -> str | None:
    return "miter_gear_20" if kind == "gear" else None


do, step = whole.action, whole.step


def _one(said: Iterable[str]) -> str:
    """The one reason there is."""
    found = list(said)
    assert len(found) == 1, found
    return found[0]


# -- one kind, one text --------------------------------------------------------------------------

GLUE = "contact adhesive for polyethylene foam"
PADS = {
    "frame": _box((60, 60, 4), (0, 0, 0)),
    "pada_1": _box((8, 8, 6), (20, 20, 5)), "padb_1": _box((8, 8, 6), (20, -20, 5)),
    "padc_1": _box((8, 8, 6), (-20, 20, 5)), "padd_1": _box((8, 8, 6), (-20, -20, 5)),
}  # fmt: skip
PAD_KINDS = ("pada", "padb", "padc", "padd")
FOUR = {one: "Foam pad" for one in PAD_KINDS}
GLUED = Held(glue=dict.fromkeys(PAD_KINDS, GLUE), inside=frozenset(PAD_KINDS))
ON_TABLE = step("frame", actions=[do("lay_down", "frame")])


@pytest.mark.parametrize(
    "actions",
    [
        # The answer sticks on one, and says nothing of the others.
        [do("stick", "pada", "frame")],
        # It sticks on each by itself.
        [do("stick", one, "frame") for one in PAD_KINDS],
        # It puts each in its place first: the glue goes on before that.
        [do(how, one, "frame") for one in PAD_KINDS for how in ("set_on", "stick")],
        [],
    ],
)
def test_four_pads_of_one_glue_are_told_of_once_with_every_detail(
    actions: list[dict[str, Any]],
) -> None:
    (_, on), why = _built(PADS, ON_TABLE, step(*PAD_KINDS, actions=actions), held=GLUED, names=FOUR)
    assert why == []
    text = list(on.text)
    assert sum("fresh air" in one for one in text) == 1
    assert [one for one in text if GLUE in one] == [
        f"Put {GLUE} on the 4 foam pads, as its maker says."
    ]
    turn = "Turn each so that its taller edge points to the middle of the robot."
    assert [one for one in text if "taller edge" in one] == [turn]
    edge = text.index(turn)
    # Which way round it goes is read before it sticks.
    (put,) = (n for n, one in enumerate(text) if "as the picture shows" in one)
    assert edge < put
    assert not any(one.startswith(("Set the", "Slide the")) for one in text)
    assert "4 foam pads" in text[put]
    assert "the 4 foam pads" in on.title
    # Nobody pulls at them to see whether they hold while the glue is still wet.
    assert text[-1] == "Let nothing pull on them until the glue is dry."
    pull = next(one for one in on.right_when.split(". ") if "pull" in one)
    assert pull.startswith("Once any glue is dry, ")


def test_a_pad_with_no_taller_edge_is_not_told_of_with_those_that_have_one() -> None:
    held = Held(glue=dict.fromkeys(PAD_KINDS, GLUE), inside=frozenset(PAD_KINDS[:2]))
    pads = step(*PAD_KINDS, actions=[do("stick", one, "frame") for one in PAD_KINDS])
    (_, on), why = _built(PADS, ON_TABLE, pads, held=held, names=FOUR)
    assert why == []
    edge = next(n for n, one in enumerate(on.text) if "taller edge" in one)
    assert "the 2 foam pads" in on.text[edge - 1]


def test_what_is_seen_at_the_end_of_two_joints_is_said_once() -> None:
    parts = {one: _part(one) for one in ("lid", "deck", "motor")}
    metal, nuts = (
        Told(f"Fasten the lid to the {to}", (f"Turn it at the {to}.",), right,
             frozenset({"lid", to}), do="fasten", to=frozenset({to}))
        for to, right in (("motor", "The head lies flat."),
                          ("deck", "The head lies flat. The end comes out of the nut."))
    )  # fmt: skip
    words = fixed.step_words(parts, {"lid": "lid"}, (metal, nuts), [], Held())
    assert words.right_when.endswith("The head lies flat. The end comes out of the nut.")
    assert words.right_when.count("The head lies flat.") == 1


# -- titles --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("last", "title"),
    [
        ("bracket", "Fasten the tray, the bracket and the sensor to the frame"),
        ("mast", "Fasten the tray, the bracket and the sensor to what you have built"),
    ],
)
def test_a_title_names_all_that_the_step_fastens(last: str, title: str) -> None:
    """Also what is fastened to a part that this step brings, and nothing that only lies there."""
    parts = {one: _part(one) for one in ("tray", "bracket", "sensor", "frame", "mast", "plate")}
    did = [
        Told(f"Fasten the {one} to the {to}", (f"Fasten the {one}.",), "It is tight.",
             frozenset({one, to}), do="fasten", to=frozenset({to}))
        for one, to in (("tray", "frame"), ("bracket", "frame"), ("sensor", last))
    ]  # fmt: skip
    coming = {one: one for one in ("plate", "tray", "bracket", "sensor")}
    words = fixed.step_words(parts, coming, did, [], Held())
    assert (words.title, words.subject) == (title, "tray")


def test_a_title_names_what_sticks_on_with_the_rest_too() -> None:
    """A part that no action is about is glued in the same step, and the title says so."""
    both = step("board", "switch", actions=[do("stick", "board", "frame")])
    solids = {
        "frame": _box((80, 40, 4), (0, 0, 0)),
        "board": _box((10, 10, 2), (0, 12, 3)),
        "switch": _box((10, 10, 2), (0, -12, 3)),
    }
    held = Held(glue=dict.fromkeys(("board", "switch"), GLUE))
    names = {"switch": "power switch"}
    (_, on), why = _built(solids, ON_TABLE, both, held=held, names=names)
    assert why == []
    assert on.title == "Stick the board and the power switch in place"
    # "Stick the power switch on" would tell to give power, by the checker's own rule.
    assert not tells_of_power(on.title)


CART = {
    "frame": _box((80, 40, 4), (0, 0, 0)),
    "motor_1": _box((10, 10, 10), (0, 12, 7)),
    "motor_2": _box((10, 10, 10), (0, -12, 7)),
    "sensor": _box((6, 6, 6), (36, 0, 5)),
}
CART_STEPS = (
    ON_TABLE,
    step("motor_1", actions=[do("set_on", "motor_1", "frame")]),
    step("motor_2", actions=[do("set_on", "motor_2", "frame")]),
    step("sensor", actions=[do("set_on", "sensor", "frame")]),
)
FORWARD = {"at": "sensor", "forward": "+x"}


def test_two_steps_that_do_alike_are_called_left_and_right_as_seen_from_behind() -> None:
    done, why = _built(CART, *CART_STEPS, front=FORWARD)
    assert why == []
    assert [one.title for one in done[1:3]] == [
        "Set the left motor on the frame", "Set the right motor on the frame",
    ]  # fmt: skip
    for one in done[1:3]:
        assert "from behind" in one.remarks[0]
        assert "the side where the sensor goes" in one.remarks[0]
    # Looking the other way, left is the other one.
    turned = {**CART, "sensor": _box((6, 6, 6), (-36, 0, 5))}
    done, _ = _built(turned, *CART_STEPS, front={"at": "sensor", "forward": "-x"})
    assert "right motor" in done[1].title


def test_without_a_front_they_are_the_first_and_the_second() -> None:
    done, why = _built(CART, *CART_STEPS)
    assert why == []
    assert [one.title for one in done[1:3]] == [
        "Set the first motor on the frame", "Set the second motor on the frame",
    ]  # fmt: skip
    assert not any("behind" in line for one in done for line in one.remarks)


@pytest.mark.parametrize(("row", "told"), [("motor, right side", True), ("motor", False)])
def test_a_side_the_design_calls_by_the_other_word_is_told(row: str, told: bool) -> None:
    done, _ = _built(CART, *CART_STEPS, front=FORWARD, rows={"motor": row})
    assert ("own list calls this side the right one" in done[1].remarks[0]) is told
    assert "own list calls" not in done[2].remarks[0]


def test_a_title_says_what_the_step_builds_and_not_what_it_lays_down_first() -> None:
    begun = [
        do("lay_down", "motor_1"), do("put_against", "clamp", "motor_1"),
        do("set_on", "motor_1", "frame"),
    ]  # fmt: skip
    solids = {**CART, "clamp": _box((4, 10, 10), (7, 12, 7))}
    (_, on), why = _built(
        {k: v for k, v in solids.items() if k not in ("motor_2", "sensor")},
        ON_TABLE, step("motor_1", "clamp", actions=begun),
    )  # fmt: skip
    assert why == []
    assert on.text[0].startswith("Lay the motor on the table")
    assert on.title == "Set the motor on the frame"


# -- onto a shaft --------------------------------------------------------------------------------


def _ring(at: float, long: float, outer: float = 8.0) -> Placed:
    shape = bar(outer, long, (at, 0, 0), "x", bore=3.0)
    return Placed.put(Shapes([shape]), rotation(None), (0, 0, 0))


#: A fork with two ears, and between them from the left ear on: a cam, a collar and an arm.
FORK: tuple[Box | Cylinder, ...] = (
    bar(8, 4, (-20, 0, 0), "x", bore=3.0), bar(8, 4, (20, 0, 0), "x", bore=3.0),
    box((44, 8, 4), (0, 0, -10)),
)  # fmt: skip
SHAFT = {
    "fork": Placed.put(Shapes(FORK), rotation(None), (0, 0, 0)),
    "arm": _ring(4, 8),
    "axle": Placed.put(Shapes([bar(2.95, 60, (0, 0, 0), "x")]), rotation(None), (0, 0, 0)),
    "cam": _ring(-15, 6),
    "collar": _ring(-6, 12),
    "disc": _ring(25, 6),
}
IN_ORDER = ("fork", "cam", "collar", "arm")
BEFORE = step("fork", actions=[do("lay_down", "fork")])


def _on_the_shaft(*to: str, more: tuple[dict[str, Any], ...] = ()) -> Any:  # noqa: ANN401
    brings = ("axle", "cam", "collar", "arm", "disc")
    return _built(SHAFT, BEFORE, step(*brings, actions=[do("push_through", "axle", *to), *more]))


DISC = do("push_onto", "disc", "axle")


@pytest.mark.parametrize("to", [IN_ORDER, IN_ORDER[::-1]])
def test_a_shaft_takes_each_part_in_the_order_in_which_it_sits_on_it(to: tuple[str, ...]) -> None:
    (_, on), why = _on_the_shaft(*to, more=(DISC,))
    assert why == []
    assert on.title == "Push the axle through the fork"
    # The picture has it come in from the high end, whichever end the answer counts from.
    assert on.text[:4] == (
        "Push the axle through the side of the fork next to the arm in the picture. Push straight "
        "and evenly, and force nothing.",
        "Put the arm and then the collar and then the cam onto the end that has come out.",
        "Push it on through the other side of the fork.",
        "Push the disc onto the axle. Push straight and evenly, and force nothing.",
    )


@pytest.mark.parametrize(("wall", "first"), [(-34.0, "arm"), (34.0, "cam")])
def test_a_shaft_goes_in_from_the_end_that_is_free_as_in_the_picture(
    wall: float, first: str
) -> None:
    solids = {k: v for k, v in SHAFT.items() if k != "disc"}
    # A wall of the frame that stands before one end of it.
    shapes = [*FORK, box((4, 20, 24), (wall, 0, -2)), box((40, 8, 4), (wall / 2, 0, -14))]
    solids["fork"] = Placed.put(Shapes(shapes), rotation(None), (0, 0, 0))
    through = do("push_through", "axle", *IN_ORDER)
    on = step("axle", "cam", "collar", "arm", actions=[through])
    (_, put), why = _built(solids, BEFORE, on)
    assert why == []
    assert put.text[0].startswith(f"Push the axle through the side of the fork next to the {first}")


def test_an_order_the_shapes_contradict_is_refused_with_the_right_one() -> None:
    _, why = _on_the_shaft("fork", "collar", "cam", "arm", more=(DISC,))
    told = _one(one for one in why if "another order" in one)
    assert told.endswith("from one end of axle to the other come fork, cam, collar, arm, fork")


def test_what_sits_between_and_is_not_named_is_told_with_its_place() -> None:
    _, why = _on_the_shaft("fork", "arm", more=(DISC,))
    told = _one(one for one in why if "nothing can be put there once" in one)
    assert "cam, collar: on the shaft between these" in told
    assert told.endswith("come fork, cam, collar, arm, fork")


def test_a_part_the_shaft_put_on_already_is_a_repeat_when_it_comes_again() -> None:
    _, why = _on_the_shaft(*IN_ORDER, more=(do("push_onto", "collar", "axle"), DISC))
    told = _one(one for one in why if "repeat" in one)
    assert "collar is on axle already" in told
    assert "leave it out" in told


def test_each_part_that_comes_too_late_is_told_with_the_whole_order() -> None:
    """Four refusals had each only their own part in the row, and no answer could be made of it."""
    late = tuple(do("push_onto", one, "axle") for one in ("cam", "collar", "arm", "disc"))
    _, why = _on_the_shaft("fork", more=late)
    told = [one for one in why if "cannot be put there after them" in one]
    assert len(told) == 3
    for one in told:
        assert "come fork, cam, collar, arm, fork, disc. Name them all" in one


@pytest.mark.parametrize("beside", [False, True])
def test_the_order_names_what_an_earlier_step_brought_as_well(beside: bool) -> None:
    """The arm is in the build or beside it on the table, and the shaft has to go through it."""
    solids = {name: one for name, one in SHAFT.items() if name != "disc"}
    lays = [step("fork", actions=[do("lay_down", "fork")]),
            step("arm", actions=[do("lay_down", "arm")])]  # fmt: skip
    if not beside:
        lays = [step("fork", "arm", actions=[do("lay_down", "fork"), do("set_on", "arm", "fork")])]
    late = [do("push_onto", one, "axle") for one in ("cam", "collar")]
    on = step("axle", "cam", "collar", actions=[do("push_through", "axle", "fork"), *late])
    _, why = _built(solids, *lays, on)
    told = [one for one in why if "cannot be put there after them" in one]
    assert len(told) == 2
    for one in told:
        assert "come fork, cam, collar, arm, fork. Name them all" in one
        assert "leave out the push_onto of each" in one


def test_nothing_goes_between_two_parts_that_are_on_the_shaft() -> None:
    solids = {name: one for name, one in SHAFT.items() if name not in ("fork", "disc")}
    alone = step("axle", actions=[do("lay_down", "axle")])
    ends = step(
        "cam", "arm", actions=[do("push_onto", "cam", "axle"), do("push_onto", "arm", "axle")]
    )
    late = step("collar", actions=[do("push_onto", "collar", "axle")])
    _, why = _built(solids, alone, ends, late)
    told = _one(one for one in why if "cannot be put there after them" in one)
    assert told.partition(" between ")[2].startswith("cam and arm")
    # In their order each has its way on.
    middle = step("collar", actions=[do("push_onto", "collar", "axle")])
    cam, arm = (step(one, actions=[do("push_onto", one, "axle")]) for one in ("cam", "arm"))
    assert _built(solids, alone, cam, middle, arm)[1] == []


# -- gears ---------------------------------------------------------------------------------------


def test_a_gear_that_only_meets_the_other_is_put_in_its_place_first() -> None:
    solids = {
        "frame": _box((60, 60, 4), (0, 0, 0)), "gear_1": _box((6, 6, 6), (0, 0, 5)),
        "gear_2": _box((6, 6, 6), (6, 0, 5)),
    }  # fmt: skip
    meet = [do("set_on", "gear_1", "frame"), do("set_teeth", "gear_1", "gear_2")]
    (_, on), why = _built(solids, ON_TABLE, step("gear_1", "gear_2", actions=meet))
    assert why == []
    assert on.text[1:] == (
        "Set the gear on the frame.",
        "Put the other gear in its place, as the picture shows.",
        "Set the teeth of the 2 gears between each other.",
    )
    # Nothing of this design says what holds a gear on its shaft.
    assert "how the 2 gears are held on the shaft" in on.text[0]
