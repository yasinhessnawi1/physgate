"""A small part on a shaft beside a larger one: on which side of it, and so which goes on first.

A guide told a person to put a shaft collar against a wheel, and the picture had it inside the
wheel. The collar sits on one side only, and on that side it goes on after the wheel. The shapes
show that, so the step says it, or asks where they do not. All shapes here are made up.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
import whole_run_rig as whole
from test_a_step_is_told_once_in_the_order_that_hands_can_do_it import _built
from test_an_ai_picks_what_a_step_says_and_never_writes_it import _part

from physgate.build.guide import shafts
from physgate.build.guide.check import _on_shafts
from physgate.build.guide.schema import AssemblyStep, Box, Cylinder, Move
from physgate.build.guide.solids import Placed, Shapes, rotation
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Bench, Told
from physgate.build.guide.writer.finish import with_views
from physgate.build.guide.writer.joints import Held
from physgate.build.guide.writer.rings import agreed, in_turn
from physgate.build.guide.writer.spaces import bar, box, position

do, step = whole.action, whole.step
OUTER = (
    "Put the collar onto the shaft after the wheel: it sits on the outer side of the wheel, where "
    "the shaft ends."
)
INNER = (
    "Put the collar onto the shaft before the wheel: it sits on the inner side of the wheel, away "
    "from the end of the shaft."
)
ASKS = (
    "Stop here. Ask someone who knows the design on which side of the wheel the collar goes, and "
    "which of the two goes onto the shaft first, before you go on: the design\u2019s shapes do not "
    "show it."
)


def _solid(*shapes: Box | Cylinder) -> Placed:
    return Placed.put(Shapes(shapes), rotation(None), (0, 0, 0))


def _on_x(way: int, radius: float, start: float, end: float, bore: float | None = None) -> Cylinder:
    """A round thing about the shaft, from ``start`` to ``end`` along it."""
    return bar(radius, end - start, (way * (start + end) / 2, 0, 0), "x", bore=bore)


def _shaft(way: int) -> Placed:
    """A motor: its body, and its shaft that comes out on one side."""
    return _solid(box((40, 24, 24), (way * -20, 0, 0)), _on_x(way, 2, 0, 24))


def _wheel(way: int, *pockets: tuple[float, float]) -> Placed:
    """A wheel from 2 to 14 along the shaft, with a wide hole in each of ``pockets``."""
    ends = [2.0, *(at for pocket in pockets for at in pocket), 14.0]
    solid = [
        _on_x(way, 30, a, b, bore=4.1) for a, b in zip(ends[::2], ends[1::2], strict=True) if b > a
    ]
    return _solid(*solid, *(_on_x(way, 30, a, b, bore=10.4) for a, b in pockets))


def _build(where: str, way: int = 1) -> dict[str, Placed]:
    """The motor, the wheel and the collar, which sits as ``where`` says."""
    pocket, at = {
        # In a pocket that is open to the end of the shaft, as deep as the collar is long.
        "outer": ([(8.0, 14.0)], (8.0, 13.5)),
        "inner": ([(2.0, 8.0)], (2.5, 8.0)),
        # Shut in on both sides: no hand gets it there.
        "shut in": ([(5.0, 11.0)], (5.0, 11.0)),
        # Beside the wheel, and not in it.
        "beside": ([], (14.0, 20.0)),
    }[where]
    return {
        "motor": _shaft(way),
        "wheel": _wheel(way, *pocket),
        "collar": _solid(_on_x(way, 5, *at, bore=4.1)),
    }


MOTOR = step("motor", actions=[do("lay_down", "motor")])
PUSH = do("push_onto", "wheel", "motor")
#: What an answer may say of the two: none of it tells a person where the collar goes.
SAYS = (
    [do("put_against", "collar", "wheel"), PUSH],
    [PUSH, do("put_against", "collar", "wheel")],
    [do("put_against", "wheel", "collar"), PUSH],
    [do("push_onto", "collar", "motor"), PUSH],
    [do("put_against", "collar", "wheel")],
    [PUSH],
)


def _told(solids: dict[str, Placed], actions: list[dict[str, Any]]) -> tuple[Any, list[str]]:
    (_, on), why = _built(solids, MOTOR, step("wheel", "collar", actions=actions))
    return on, why


# -- the words -----------------------------------------------------------------------------------


@pytest.mark.parametrize("actions", SAYS)
@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("where", ["outer", "beside"])
def test_what_sits_on_the_outer_side_goes_on_after_the_larger_part(
    where: str, way: int, actions: list[dict[str, Any]]
) -> None:
    on, why = _told(_build(where, way), actions)
    assert why == []
    assert on.text == (
        "Push the wheel onto the motor. Push straight and evenly, and force nothing.", OUTER,
    )  # fmt: skip
    assert not on.stops


@pytest.mark.parametrize("actions", SAYS)
@pytest.mark.parametrize("way", [1, -1])
def test_what_sits_on_the_inner_side_goes_on_before_it(
    way: int, actions: list[dict[str, Any]]
) -> None:
    on, why = _told(_build("inner", way), actions)
    assert why == []
    assert on.text == (
        INNER, "Push the wheel onto the motor. Push straight and evenly, and force nothing.",
    )  # fmt: skip


@pytest.mark.parametrize("actions", SAYS)
def test_where_the_shapes_do_not_show_the_side_the_step_asks(actions: list[dict[str, Any]]) -> None:
    on, _ = _told(_build("shut in"), actions)
    assert ASKS in on.text
    assert on.stops
    assert not any("side of the wheel, " in one for one in on.text if one != ASKS)


@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize(("where", "other"), [("outer", "inner"), ("inner", "outer")])
def test_a_side_that_sliding_the_solids_does_not_show_is_asked_about(
    where: str, other: Any, way: int
) -> None:
    solids = _build(where, way)
    kinds = {one: _part(one) for one in solids}
    (ring,) = shafts.rings(("wheel", "collar"), ("motor",), solids, kinds)
    assert ring.side == where
    assert agreed(ring, solids) == ring
    assert agreed(replace(ring, side=other), solids).side is None


def test_a_shaft_with_two_free_ends_has_no_outer_side() -> None:
    """Which way off is out, nobody can say of a bar on the table."""
    bar_ = {**_build("beside"), "motor": _solid(_on_x(1, 2, -10, 24))}
    on, _ = _told(bar_, SAYS[0])
    assert ASKS in on.text


def test_a_part_that_slides_right_through_the_larger_one_has_no_side_of_it() -> None:
    solids = {
        **_build("beside"),
        "wheel": _solid(_on_x(1, 30, 2, 14, bore=6.0)),
        "collar": _solid(_on_x(1, 2.9, 4, 12, bore=4.1)),
    }
    kinds = {one: _part(one) for one in solids}
    assert shafts.rings(("wheel", "collar"), ("motor",), solids, kinds) == ()


def test_the_inner_one_that_comes_too_late_is_sent_back() -> None:
    steps = (
        step("wheel", actions=[PUSH]),
        step("collar", actions=[do("put_against", "collar", "wheel")]),
    )
    done, why = _built(_build("inner"), MOTOR, *steps)
    assert any("collar sits on motor behind wheel, which is on it already" in one for one in why)
    assert ASKS in done[2].text
    # On the outer side it may come in a later step.
    done, why = _built(_build("outer"), MOTOR, *steps)
    assert why == []
    assert done[2].text == (OUTER,)


def test_two_alike_are_told_of_once_each_with_its_own_shaft() -> None:
    right = _build("outer")
    left = _build("outer", -1)
    solids = {
        f"{name}_{n}": one for n, held in ((1, right), (2, left)) for name, one in held.items()
    }
    far = {
        name: one.moved((0, 80, 0)) if name.endswith("2") else one for name, one in solids.items()
    }
    kinds = {name: _part(name.partition("_")[0]) for name in far}
    coming = ("wheel_1", "collar_1", "wheel_2", "collar_2")
    on = shafts.rings(coming, ("motor_1", "motor_2"), far, kinds)
    assert [(one.part, one.shaft, one.way, one.side) for one in on] == [
        ("collar_1", "motor_1", 1, "outer"), ("collar_2", "motor_2", -1, "outer"),
    ]  # fmt: skip
    assert {shafts.words(one, on, kinds, coming) for one in on} == {
        "Put one collar onto each shaft after its wheel: it sits on the outer side of the wheel, "
        "where the shaft ends."
    }


# -- the picture and the checker -----------------------------------------------------------------


def _shown(where: str, way: int = 1, actions: Any = SAYS[0]) -> Any:  # noqa: ANN401
    """The guide of the three parts with its pictures, as the writer makes it."""
    solids = _build(where, way)
    done, _ = _built(solids, MOTOR, step("wheel", "collar", actions=list(actions)))
    parts = tuple(_part(one) for one in solids)
    instances = tuple(
        SimpleNamespace(id=one, part=one, hangs=None, model_copy=lambda **_: None) for one in solids
    )
    resolved = SimpleNamespace(solids=solids, parts=parts, instances=instances)
    guide = SimpleNamespace(assembly=done, instances=instances)
    guide.model_copy = lambda update: SimpleNamespace(
        parts=parts, instances=instances, assembly=update["assembly"]
    )
    made, unseen = with_views(guide, resolved, (("motor",), ("wheel", "collar")))  # type: ignore[arg-type]
    assert unseen == ()
    return made, solids


def _faults(guide: Any, solids: dict[str, Placed], **changed: Any) -> list[str]:  # noqa: ANN401
    first, on = guide.assembly
    held = SimpleNamespace(
        parts=guide.parts, instances=guide.instances,
        assembly=(first, on.model_copy(update=changed)),
    )  # fmt: skip
    return _on_shafts(held, solids)[0]  # type: ignore[arg-type]


@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("where", ["outer", "beside", "inner"])
def test_the_picture_has_both_apart_and_in_the_order_of_the_words(where: str, way: int) -> None:
    guide, solids = _shown(where, way)
    assert _faults(guide, solids) == []
    moves: tuple[Move, ...] = guide.assembly[1].arrivals
    order = ["collar", "wheel"] if where == "inner" else ["wheel", "collar"]
    assert [one.instances for one in moves] == [(one,) for one in order]
    near, far = (
        solids[name].moved(move.start.value).bounds for name, move in zip(order, moves, strict=True)
    )
    gap = far[0][0] - near[1][0] if way > 0 else near[0][0] - far[1][0]
    assert gap == pytest.approx(shafts.CLEAR_MM)


WHEEL = "Push the wheel onto the motor. Push straight and evenly, and force nothing."
SIDE = "the step step_2 does not say on which side of wheel collar goes"


@pytest.mark.parametrize(
    ("where", "text", "stops", "says"),
    [
        # What the guide said before.
        ("outer", ("Put the collar against the wheel.", WHEEL), False, f"{SIDE}, or asks"),
        ("outer", (WHEEL,), False, f"{SIDE}, or asks"),
        # The other side, which the shapes do not show.
        ("outer", (INNER, WHEEL), False, f"{SIDE}, or asks"),
        ("inner", (WHEEL, OUTER), False, f"{SIDE}, or asks"),
        # The right words at the wrong place.
        ("outer", (OUTER, WHEEL), False, "does not put wheel on the shaft before collar"),
        ("inner", (WHEEL, INNER), False, "does not put wheel on the shaft after collar"),
        ("outer", (OUTER,), False, "does not put wheel on the shaft before collar"),
        ("outer", (WHEEL, "Take the set screw.", OUTER), False, "fastens before collar is on"),
        # A second line that takes it back.
        ("outer", (WHEEL, OUTER, "Put the collar against the wheel."), False, "says twice"),
        # A guess where the shapes do not show it, and a question that stops nobody.
        ("shut in", (WHEEL, OUTER), False, f"{SIDE}, or asks"),
        ("shut in", (WHEEL, ASKS), False, f"{SIDE}, and does not stop to ask"),
    ],
)
def test_the_checker_reads_the_side_by_itself(
    where: str, text: tuple[str, ...], stops: bool, says: str
) -> None:
    guide, solids = _shown(where)
    found = _faults(guide, solids, text=text, stops=stops)
    assert any(says in one for one in found), found


@pytest.mark.parametrize("where", ["outer", "inner", "shut in"])
def test_a_step_may_always_ask(where: str) -> None:
    guide, solids = _shown(where)
    assert _faults(guide, solids, text=(WHEEL, ASKS), stops=True) == []


def test_the_checker_refuses_a_picture_in_which_the_small_part_is_not_seen() -> None:
    guide, solids = _shown("outer")
    on: AssemblyStep = guide.assembly[1]
    wheel, collar = on.arrivals
    said = _faults(guide, solids, arrivals=(collar, wheel))
    assert "the picture of step_2 brings collar in another order than its words" in said
    together = (Move(instances=("wheel", "collar"), start=wheel.start),)
    assert any("does not show collar apart from wheel" in one
               for one in _faults(guide, solids, arrivals=together))  # fmt: skip
    # From behind the motor and the wheel, nobody sees it.
    camera = on.camera.model_copy(
        update={
            "azimuth": on.camera.azimuth.model_copy(update={"value": 180.0}),
            "elevation": on.camera.elevation.model_copy(update={"value": 0.0}),
        }
    )
    hidden = "collar is hidden in the picture of the step step_2 before it goes on"
    assert _faults(guide, solids, camera=camera) == [hidden]
    aside = camera.model_copy(
        update={"target": position((0, 900, 0)), "azimuth": on.camera.azimuth}
    )
    assert _faults(guide, solids, camera=aside) == [hidden]


THROUGH = (
    "Push the motor through the wheel. Push straight and evenly, and force nothing.",
    "Put the collar onto the end that has come out.",
)


def _one_step(guide: Any, text: tuple[str, ...]) -> Any:  # noqa: ANN401
    """The guide with all three in one step."""
    first, on = guide.assembly
    whole_ = on.model_copy(
        update={"text": text, "arrivals": (*first.arrivals, *on.arrivals), "stops": False}
    )
    return SimpleNamespace(parts=guide.parts, instances=guide.instances, assembly=(whole_,))


def test_what_a_shaft_is_pushed_through_keeps_its_own_words() -> None:
    """There the lines name each part in the order in which it sits on the shaft."""
    guide, solids = _shown("outer")
    assert _on_shafts(_one_step(guide, THROUGH), solids)[0] == []


@pytest.mark.parametrize("drop", [0, 1])
def test_words_alone_do_not_take_a_step_out_of_the_rule(drop: int) -> None:
    guide, solids = _shown("outer")
    # The motor is there since the step before: nobody pushes it through anything now.
    assert any(SIDE in one for one in _faults(guide, solids, text=THROUGH))
    # Both the push and what comes onto its end have to be told.
    less = THROUGH[:drop] + THROUGH[drop + 1 :]
    assert any(SIDE in one for one in _on_shafts(_one_step(guide, less), solids)[0])
    # A line on something else that goes through both is no push of the shaft.
    other = ("Look through the wheel and the collar.",)
    assert any(SIDE in one for one in _on_shafts(_one_step(guide, other), solids)[0])


def test_the_checker_refuses_an_inner_one_that_comes_after_the_larger_part() -> None:
    guide, solids = _shown("inner")
    first, on = guide.assembly
    collar, wheel = on.arrivals

    def why(text: tuple[str, ...], *, stops: bool) -> list[str]:
        steps = (
            first,
            on.model_copy(update={"text": (WHEEL,), "arrivals": (wheel,)}),
            on.model_copy(
                update={"id": "late", "text": text, "arrivals": (collar,), "stops": stops}
            ),
        )
        held = SimpleNamespace(parts=guide.parts, instances=guide.instances, assembly=steps)
        return _on_shafts(held, solids)[0]  # type: ignore[arg-type]

    late = "the step late brings collar when wheel is in its way"
    assert late in why((INNER,), stops=False)
    assert late in why((OUTER,), stops=False)
    assert late not in why((ASKS,), stops=True)


@pytest.mark.parametrize("where", ["outer", "inner"])
def test_a_shaft_is_looked_at_before_anything_goes_onto_it(where: str) -> None:
    """Also where the small part goes on first: it would hide the flat side as well."""
    solids = _build(where)
    kinds = {one: _part(one) for one in solids}
    coming = {"wheel": "wheel", "collar": "collar"}
    bench = Bench(kinds, solids, coming, {"motor": "motor"})
    look = "Look at the shaft of the motor before anything goes onto it."
    did = [
        Told("Push it on", (WHEEL,), "", frozenset({"wheel"}), do="push_onto"),
        Told(
            "Fasten it", ("Take the set screw.",), "", frozenset({"wheel", "motor"}),
            do="fasten", to=frozenset({"motor"}), before=look,
        ),
    ]  # fmt: skip
    turned, asks = in_turn(did, shafts.rings(tuple(coming), ("motor",), solids, kinds), bench)
    assert asks == []
    side = [WHEEL, OUTER] if where == "outer" else [INNER, WHEEL]
    words = fixed.step_words(kinds, coming, turned, (), Held())
    assert list(words.text)[:4] == [look, *side, "Take the set screw."]
