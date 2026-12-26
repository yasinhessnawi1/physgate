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
GENTLY = "Push straight and evenly, and force nothing."


def _outer(one: str, other: str) -> str:
    return (
        f"Put the {one} onto the shaft after the {other}: it sits on the outer side of the "
        f"{other}, towards the end of the shaft. {GENTLY}"
    )


def _inner(one: str, other: str) -> str:
    return (
        f"Put the {one} onto the shaft before the {other}: it sits on the inner side of the "
        f"{other}, away from the end of the shaft. {GENTLY}"
    )


OUTER, INNER = _outer("collar", "wheel"), _inner("collar", "wheel")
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
    coming = [one for one in solids if one != "motor"]
    (_, on), why = _built(solids, MOTOR, step(*coming, actions=actions))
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


# -- the small part first ------------------------------------------------------------------------

EARLY = (
    step("collar", actions=[do("put_against", "collar", "motor")]),
    step("wheel", actions=[PUSH]),
)
IS_ON = (
    "The collar is on the shaft already: it sits on the inner side of the wheel, away from the end "
    "of the shaft."
)


@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("where", ["outer", "beside"])
def test_the_outer_one_that_is_on_too_early_is_sent_back(where: str, way: int) -> None:
    """The larger part can not go on past it."""
    done, why = _built(_build(where, way), MOTOR, *EARLY)
    late = "wheel sits on motor behind collar, which is on it already"
    assert [late in one for one in why] == [True]
    assert ASKS in done[2].text
    assert done[2].stops


@pytest.mark.parametrize("way", [1, -1])
def test_of_the_inner_one_that_is_on_already_the_side_is_told(way: int) -> None:
    done, why = _built(_build("inner", way), MOTOR, *EARLY)
    assert why == []
    assert done[2].text == (IS_ON, f"Push the wheel onto the motor. {GENTLY}")
    assert not done[2].stops


def test_of_one_that_is_on_already_an_unknown_side_is_asked_about() -> None:
    done, _ = _built(_build("shut in"), MOTOR, *EARLY)
    assert ASKS in done[2].text
    assert done[2].stops


# -- a row of parts on one shaft -----------------------------------------------------------------


def _ring(way: int, start: float, end: float, radius: float = 5) -> Placed:
    return _solid(_on_x(way, radius, start, end, bore=4.1))


def _row(where: str, way: int = 1) -> dict[str, Placed]:
    """The motor, the wheel, and a shim and more beside it, named from the wheel outwards."""
    held = {"motor": _shaft(way), "wheel": _wheel(way)}
    if where == "outer":
        return {**held, "shim": _ring(way, 14, 15, 4), "collar": _ring(way, 15, 20)}
    if where == "pocket":
        # The shim lies at the bottom of the pocket, and the collar in it on the shim.
        return {
            **held, "wheel": _wheel(way, (8.0, 14.0)),
            "shim": _ring(way, 8, 9), "collar": _ring(way, 9, 13.5),
        }  # fmt: skip
    if where == "far apart":
        # The shim lies at the bottom of a deep pocket, and the collar over its mouth.
        return {
            **held, "wheel": _wheel(way, (3.0, 14.0)),
            "shim": _ring(way, 3, 4), "collar": _ring(way, 14, 20, 8),
        }  # fmt: skip
    if where == "inner":
        return {
            **held, "wheel": _solid(_on_x(way, 30, 8, 14, bore=4.1)),
            "shim": _ring(way, 7, 8, 4), "collar": _ring(way, 2, 7),
        }  # fmt: skip
    if where == "both sides":
        return {
            **held, "wheel": _solid(_on_x(way, 30, 8, 14, bore=4.1)),
            "shim": _ring(way, 7, 8, 4), "collar": _ring(way, 14, 19),
        }  # fmt: skip
    assert where == "three"
    return {
        **held, "shim": _ring(way, 14, 15, 4), "washer": _ring(way, 15, 16, 4.5),
        "collar": _ring(way, 16, 21),
    }  # fmt: skip


WHEEL_ON = f"Push the wheel onto the motor. {GENTLY}"
ROWS = {
    "outer": (WHEEL_ON, _outer("shim", "wheel"), _outer("collar", "shim")),
    "pocket": (WHEEL_ON, _outer("shim", "wheel"), _outer("collar", "shim")),
    "far apart": (WHEEL_ON, _outer("shim", "wheel"), _outer("collar", "shim")),
    "inner": (_inner("collar", "shim"), _inner("shim", "wheel"), WHEEL_ON),
    "both sides": (_inner("shim", "wheel"), WHEEL_ON, _outer("collar", "wheel")),
    "three": (
        WHEEL_ON, _outer("shim", "wheel"), _outer("washer", "shim"), _outer("collar", "washer"),
    ),
}  # fmt: skip
ON_MOTOR = do("push_onto", "collar", "motor")
#: What an answer may say of a row: the shapes give the order, whatever it says.
ROW_SAYS = (
    [PUSH],
    [PUSH, ON_MOTOR, do("put_against", "shim", "wheel")],
    [PUSH, do("put_against", "shim", "wheel"), do("put_against", "collar", "shim")],
    [do("put_against", "wheel", "shim"), do("put_against", "shim", "collar")],
)


@pytest.mark.parametrize("actions", ROW_SAYS)
@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("where", list(ROWS))
def test_a_row_on_one_shaft_is_told_once_each_from_the_inside_out(
    where: str, way: int, actions: list[dict[str, Any]]
) -> None:
    on, why = _told(_row(where, way), actions)
    # Two that are not beside each other are never put against each other: that is sent back.
    assert not [one for one in why if "does not touch" not in one]
    assert on.text == ROWS[where]
    assert not on.stops


@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("where", list(ROWS))
def test_the_checker_takes_a_row_as_the_writer_makes_it(where: str, way: int) -> None:
    solids = _row(where, way)
    guide, _ = _shown(solids)
    assert guide.assembly[1].text == ROWS[where]
    assert _faults(guide, solids) == []


def _of_row(text: tuple[str, ...]) -> list[str]:
    guide, solids = _shown(_row("outer"))
    return _faults(guide, solids, text=text)


def test_the_checker_holds_the_order_of_a_row() -> None:
    wheel, shim, collar = ROWS["outer"]
    said = _of_row((wheel, collar, shim))
    assert "the step step_2 does not put shim on the shaft before collar" in said
    said = _of_row((shim, wheel, collar))
    assert "the step step_2 does not put wheel on the shaft before shim" in said
    # Each is told of, and by its own neighbour.
    assert any("which side of shim collar goes" in one for one in _of_row((wheel, shim)))
    assert any("which side of wheel shim goes" in one for one in _of_row((wheel, collar)))
    said = _of_row((wheel, shim, _outer("collar", "wheel")))
    assert any("which side of shim collar goes" in one for one in said)
    # The far one is not pushed on together with the wheel.
    both = f"Push the wheel and the collar onto the motor. {GENTLY}"
    assert "the step step_2 says twice where collar goes" in _of_row((both, shim, collar))


ROW_ASKS = (
    "Stop here. Ask someone who knows the design in which order the wheel, the shim and the collar "
    "go onto the shaft, and on which side of each other they sit, before you go on: the "
    "design\u2019s shapes do not show it."
)


def test_a_row_whose_order_the_shapes_do_not_show_is_asked_about_once() -> None:
    solids = _row("outer")
    # The shim is shut in between two walls of the wheel: no hand gets it there.
    solids |= {
        "wheel": _wheel(1, (5.0, 11.0)), "shim": _ring(1, 5, 11), "collar": _ring(1, 14, 20),
    }  # fmt: skip
    solids["wheel"] = _wheel(1, (5.0, 11.0))
    guide, _ = _shown(solids)
    on = guide.assembly[1]
    asks = [one for one in on.text if one.startswith("Stop here.")]
    assert len(asks) == 1
    assert on.stops
    assert not any(" side of the wheel, " in one for one in on.text if one not in asks)
    assert _faults(guide, solids) == []


def test_where_sliding_one_of_a_row_does_not_show_its_side_the_whole_row_is_asked_about(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def but_the_shim(ring: shafts.Ring, _: object) -> shafts.Ring:
        return replace(ring, side=None) if ring.part == "shim" else ring

    monkeypatch.setattr("physgate.build.guide.writer.rings.agreed", but_the_shim)
    on, _ = _told(_row("outer"), [PUSH])
    assert [one for one in on.text if "collar" in one] == [ROW_ASKS]
    assert on.stops


def test_two_that_do_not_hold_each_other_back_are_each_told_of_by_the_larger_part() -> None:
    """A sleeve inside a wide collar: which of the two goes on first is all the same."""
    solids = {
        "motor": _shaft(1), "wheel": _wheel(1), "sleeve": _solid(_on_x(1, 2.9, 14, 20, bore=4.1)),
        "collar": _solid(_on_x(1, 5, 14, 20, bore=6.4)),
    }  # fmt: skip
    guide, _ = _shown(solids)
    text = guide.assembly[1].text
    assert text[0] == WHEEL_ON
    assert set(text[1:]) == {_outer("sleeve", "wheel"), _outer("collar", "wheel")}
    assert _faults(guide, solids) == []


@pytest.mark.parametrize("first", [True, False])
def test_what_goes_against_a_part_of_a_row_and_sits_on_no_shaft_is_told_after_it(
    first: bool,
) -> None:
    solids = {**_build("beside"), "plate": _solid(box((4, 20, 20), (26, 0, 0)))}
    solids["collar"] = _ring(1, 14, 24)
    plate = do("put_against", "plate", "collar")
    on, why = _told(solids, [plate, PUSH] if first else [PUSH, plate])
    assert why == []
    assert on.text == (WHEEL_ON, OUTER, "Put the plate against the collar.")


@pytest.mark.parametrize("way", [1, -1])
def test_a_row_that_comes_in_several_steps_keeps_its_order(way: int) -> None:
    solids = _row("outer", way)
    wheel, shim, collar = (step(one, actions=[]) for one in ("wheel", "shim", "collar"))
    wheel = step("wheel", actions=[PUSH])
    done, why = _built(solids, MOTOR, wheel, shim, collar)
    assert why == []
    assert [one.text for one in done[2:]] == [(ROWS["outer"][1],), (ROWS["outer"][2],)]
    # The shim comes when the collar is on: that is sent back, and asked if it stays so.
    done, why = _built(solids, MOTOR, wheel, collar, shim)
    assert any("shim sits on motor behind collar, which is on it already" in one for one in why)
    assert ROW_ASKS in done[3].text
    assert done[3].stops
    # And the wheel when both are on.
    done, why = _built(solids, MOTOR, step("shim", "collar", actions=[]), wheel)
    assert any("wheel sits on motor behind" in one for one in why)
    assert ROW_ASKS in done[2].text


@pytest.mark.parametrize("way", [1, -1])
def test_several_alike_in_a_row_are_told_of_together(way: int) -> None:
    solids = {
        "motor": _shaft(way), "wheel": _wheel(way), "shim_1": _ring(way, 14, 15, 4),
        "shim_2": _ring(way, 15, 16, 4), "collar": _ring(way, 16, 21),
    }  # fmt: skip
    guide, _ = _shown(solids)
    assert guide.assembly[1].text == (
        WHEEL_ON,
        "Put the 2 shims onto the shaft after the wheel, one after the other: they sit on the "
        f"outer side of the wheel, towards the end of the shaft. {GENTLY}",
        "Put the collar onto the shaft after the 2 shims: it sits on the outer side of the 2 "
        f"shims, towards the end of the shaft. {GENTLY}",
    )
    assert _faults(guide, solids) == []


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
        f"towards the end of the shaft. {GENTLY}"
    }


# -- the picture and the checker -----------------------------------------------------------------


def _shown(where: str | dict[str, Placed], way: int = 1, *steps: Any) -> Any:  # noqa: ANN401
    """The guide of these parts with its pictures, as the writer makes it."""
    solids = _build(where, way) if isinstance(where, str) else where
    rest = [one for one in solids if one != "motor"]
    names = tuple(dict.fromkeys(one.partition("_")[0] for one in rest))
    steps = steps or (step(*names, actions=[PUSH]),)
    done, _ = _built(solids, MOTOR, *steps)
    parts = tuple(_part(one) for one in ("motor", *names))
    instances = tuple(
        SimpleNamespace(id=one, part=one.partition("_")[0], hangs=None, model_copy=lambda **_: None)
        for one in solids
    )
    resolved = SimpleNamespace(solids=solids, parts=parts, instances=instances)
    guide = SimpleNamespace(assembly=done, instances=instances)
    guide.model_copy = lambda update: SimpleNamespace(
        parts=parts, instances=instances, assembly=update["assembly"]
    )
    brings = [tuple(n for move in one.arrivals for n in move.instances) for one in done]
    made, unseen = with_views(guide, resolved, brings)  # type: ignore[arg-type]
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


WHEEL = WHEEL_ON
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


def _early(where: str, way: int) -> tuple[Any, dict[str, Placed]]:
    """The guide in which the collar comes a step before the wheel."""
    guide, solids = _shown(where, way, *EARLY)
    return guide, solids


def _last(guide: Any, solids: dict[str, Placed], **changed: Any) -> list[str]:  # noqa: ANN401
    *first, last = guide.assembly
    held = SimpleNamespace(
        parts=guide.parts, instances=guide.instances,
        assembly=(*first, last.model_copy(update=changed)),
    )  # fmt: skip
    return _on_shafts(held, solids)[0]  # type: ignore[arg-type]


@pytest.mark.parametrize("way", [1, -1])
@pytest.mark.parametrize("where", ["outer", "beside"])
def test_the_checker_refuses_a_larger_part_that_comes_after_the_outer_one(
    where: str, way: int
) -> None:
    guide, solids = _early(where, way)
    # As the writer leaves it, the step asks.
    assert _last(guide, solids) == []
    late = "the step step_3 brings wheel when collar is in its way"
    assert late in _last(guide, solids, text=(WHEEL,), stops=False)
    assert late in _last(guide, solids, text=(WHEEL, OUTER), stops=False)
    assert any("does not stop to ask" in one
               for one in _last(guide, solids, text=(ASKS, WHEEL), stops=False))  # fmt: skip


@pytest.mark.parametrize("way", [1, -1])
def test_the_checker_asks_for_the_side_of_one_that_is_on_already(way: int) -> None:
    guide, solids = _early("inner", way)
    assert _last(guide, solids) == []
    side = "the step step_3 does not say on which side of wheel collar goes, or asks"
    assert _last(guide, solids, text=(WHEEL,)) == [side]
    # It is on: nobody puts it on once more.
    assert _last(guide, solids, text=(INNER, WHEEL)) == [side]
    turn = "the step step_3 does not put wheel on the shaft after collar"
    assert _last(guide, solids, text=(WHEEL, IS_ON)) == [turn]
    # The wheel waits clear of it.
    (wheel,) = guide.assembly[2].arrivals
    here = wheel.model_copy(update={"start": position((0, 0, 0))})
    assert any("does not show collar apart from wheel" in one
               for one in _last(guide, solids, arrivals=(here,)))  # fmt: skip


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
