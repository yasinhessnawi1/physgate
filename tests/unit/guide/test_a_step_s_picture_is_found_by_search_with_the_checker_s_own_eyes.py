"""The search for how a build is shown: ways in, cameras, the build pulled apart, and wires.

Each answer is held to the solids themselves: a way in runs through nothing, a camera passes the
checker's own rule, parts pulled apart share no room, and a wire goes round what is in its way.
"""

from __future__ import annotations

import math

import pytest

from physgate.build.guide.check import OVERLAP_MM3, view_faults
from physgate.build.guide.schema import Camera, Move
from physgate.build.guide.solids import IDENTITY, Placed, Shapes, Vec, minus, overlap, plus
from physgate.build.guide.writer.meshes import one_long
from physgate.build.guide.writer.spaces import bar, box, position
from physgate.build.guide.writer.views import (
    MOST_POINTS,
    End,
    Room,
    cable_between,
    camera_of,
    moves_in,
    pulled_apart,
    way_in,
)


def _box(size: Vec, at: Vec) -> Placed:
    return Placed.put(Shapes([box(size)]), IDENTITY, at)


def _screw(at: Vec) -> Placed:
    shank, head = bar(1.5, 10, (0, 0, -5)), bar(2.75, 3, (0, 0, 1.5))
    return Placed.put(Shapes([shank, head]), IDENTITY, at)


#: A tube open at its top only, and a block at its bottom.
WELL = {
    "floor": _box((30, 30, 2), (0, 0, -1)),
    "back": _box((30, 2, 40), (0, 14, 20)),
    "front": _box((30, 2, 40), (0, -14, 20)),
    "left": _box((2, 26, 40), (-14, 0, 20)),
    "right": _box((2, 26, 40), (14, 0, 20)),
}
BLOCK = _box((8, 8, 8), (0, 0, 4))


def test_a_part_comes_in_the_one_way_that_is_free() -> None:
    start, free = way_in("block", {**WELL, "block": BLOCK})
    assert free
    assert start[2] >= 18
    assert start[:2] == (0, 0)
    roof = _box((30, 30, 2), (0, 0, 29))
    start, free = way_in("block", {**WELL, "roof": roof, "block": BLOCK})
    # It may still come in from under the roof, and no further.
    assert free
    assert 18 <= start[2] <= 20
    low = _box((30, 30, 2), (0, 0, 12))
    _, free = way_in("block", {**WELL, "roof": low, "block": BLOCK})
    assert not free


def test_the_parts_of_a_step_come_in_by_kind_and_say_which_are_blocked() -> None:
    plate = _box((60, 40, 4), (0, 0, -2))
    solids = {
        "a": _screw((-20, 0, 6)),
        "b": _screw((20, 0, 6)),
        "foam": _box((10, 10, 4), (0, 0, 2)),
    }
    kinds = {"a": "screw", "b": "screw", "foam": "foam"}
    foam = _box((10, 10, 4), (0, 0, 2))
    solids = {"a": _screw((-20, 0, 10)), "b": _screw((20, 0, 10)), "foam": foam}
    moves, blocked = moves_in(["a", "foam", "b"], {"plate": plate}, solids, kinds)
    assert blocked == ()
    assert [one.instances for one in moves] == [("a", "b"), ("foam",)]
    assert all(one.start.value[2] > 0 for one in moves)


def test_a_part_another_of_its_step_would_shut_out_comes_first() -> None:
    """Whether a way in is free is asked of the best order, and not of the one that was given."""
    well = {**WELL, "roof": _box((26, 26, 2), (0, 0, 29))}
    solids = {**well, "block": BLOCK, "lid": _box((26, 26, 2), (0, 0, 12))}
    kinds = {"block": "block", "lid": "lid"}
    before = {one: well[one] for one in WELL}
    moves, blocked = moves_in(["lid", "block"], before, solids, kinds)
    assert blocked == ()
    assert [one.instances for one in moves] == [("block",), ("lid",)]
    # An order that serves is kept, and what no order frees is still said to be shut out.
    moves, _ = moves_in(["block", "lid"], before, solids, kinds)
    assert [one.instances for one in moves] == [("block",), ("lid",)]
    shut = {**before, "low": _box((30, 30, 2), (0, 0, 12))}
    _, blocked = moves_in(["block"], shut, {**solids, **shut}, kinds)
    assert blocked == ("block",)


def test_a_nut_that_comes_off_its_screw_and_out_beside_it_is_not_shut_out() -> None:
    """There is room under it for its screw's end, though not for a long straight way."""
    build = {
        "deck": _box((60, 60, 4), (0, 0, 2)),
        "screw": Placed.put(Shapes([bar(1.5, 14, (0, 0, -3))]), IDENTITY, (0, 0, 0)),
        "nut": Placed.put(Shapes([bar(3, 4, (0, 0, -2), bore=3.3)]), IDENTITY, (0, 0, 0)),
        "floor": _box((60, 60, 2), (0, 0, -19)),
    }

    start, free = way_in("nut", build)
    assert free
    assert start[:2] == (0, 0)
    assert -14 <= start[2] <= -8, "past the end of the screw, and not into the floor"
    walls = {
        name: Placed.put(Shapes([box(size, at)]), IDENTITY, (0, 0, 0))
        for name, size, at in (
            ("left", (4, 60, 18), (-8, 0, -9)), ("right", (4, 60, 18), (8, 0, -9)),
            ("back", (12, 4, 18), (0, 8, -9)), ("front", (12, 4, 18), (0, -8, -9)),
        )
    }  # fmt: skip
    assert not way_in("nut", {**build, **walls})[1], "nothing gets it out from there"


def _seen(camera: Camera, move: Move, shown: dict[str, Placed]) -> list[str]:
    coming = {**shown, "block": shown["block"].moved(move.start.value)}
    return view_faults("step", camera, {"block": ["block"]}, shown, coming)


def test_a_camera_is_found_that_the_checker_lets_through() -> None:
    # Behind a wall, and with the usual side of the build shut off.
    wall = _box((2, 200, 200), (30, 0, 60))
    other = _box((200, 2, 200), (0, 30, 60))
    shown = {"wall": wall, "other": other, "block": BLOCK}
    move = Move(instances=("block",), start=position((-20, 0, 0)))
    camera, good = camera_of("step", [move], shown, {"block": "block"})
    assert good
    assert _seen(camera, move, shown) == []
    usual = camera.model_copy(update={"azimuth": camera.azimuth.model_copy(update={"value": 40.0})})
    assert _seen(usual, move, shown) != []


def test_a_camera_nothing_can_be_seen_from_is_said_to_be_none() -> None:
    shut = {
        "x": _box((2, 100, 100), (40, 0, 0)),
        "y": _box((2, 100, 100), (-40, 0, 0)),
        "z": _box((100, 2, 100), (0, 40, 0)),
        "u": _box((100, 2, 100), (0, -40, 0)),
        "v": _box((100, 100, 2), (0, 0, 40)),
        "w": _box((100, 100, 2), (0, 0, -40)),
        "block": BLOCK,
    }
    move = Move(instances=("block",), start=position((20, 0, 0)))
    _, good = camera_of("step", [move], shut, {"block": "block"})
    assert not good


def test_a_part_that_arrives_and_is_not_there_afterwards_is_a_fault() -> None:
    move = Move(instances=("block",), start=position((0, 0, 30)))
    shown = {"block": BLOCK}
    camera, good = camera_of("step", [move], shown, {"block": "block"})
    assert good
    coming = {"block": BLOCK.moved(move.start.value)}
    faults = view_faults("step", camera, {"ghost": ["ghost"]}, shown, coming)
    assert faults == ["ghost arrives outside the picture of the step step"]


def test_the_shorter_free_way_is_taken_before_one_that_runs_through_a_part() -> None:
    # Up is shut close by, and only +x is open.
    roof, floor = _box((60, 60, 2), (0, 0, 12)), _box((60, 60, 2), (0, 0, -1))
    walls = {
        "left": _box((2, 60, 12), (-10, 0, 5.5)),
        "back": _box((60, 2, 12), (0, 10, 5.5)),
        "front": _box((60, 2, 12), (0, -10, 5.5)),
    }
    start, free = way_in("block", {"roof": roof, "floor": floor, **walls, "block": BLOCK})
    assert free
    assert start[0] > 0
    assert start[1:] == (0, 0)


def test_parts_pulled_apart_share_no_room_and_stay_by_what_they_sit_on() -> None:
    plate = _box((60, 40, 4), (0, 0, -2))
    solids = {
        "plate": plate,
        "shelf": _box((20, 20, 4), (0, 0, 2)),
        "knob": _box((4, 4, 4), (0, 0, 6)),
    }
    up = position((0, 0, 30))
    steps = [[Move(instances=(name,), start=up)] for name in solids]
    apart = {name: solids[name].moved(by.value) for name, by in pulled_apart(steps, solids).items()}
    assert apart["plate"].at == plate.at
    names = list(apart)
    for i, one in enumerate(names):
        for other in names[i + 1 :]:
            assert overlap(apart[one], apart[other]) == 0
            assert apart[other].bounds[0][2] >= apart[one].bounds[1][2] + 8


def test_a_part_under_a_tall_arm_stays_there_when_the_build_is_pulled_apart() -> None:
    arm = Placed.put(
        Shapes([box((60, 40, 4), (0, 0, -2)), box((4, 40, 200), (-28, 0, 100))]),
        IDENTITY,
        (0, 0, 0),
    )
    solids = {"arm": arm, "shelf": _box((20, 20, 4), (0, 0, 2))}
    up = position((0, 0, 30))
    steps = [[Move(instances=(name,), start=up)] for name in solids]
    apart = pulled_apart(steps, solids)
    # Past the top of the arm it would go 200 mm, and both would be small in the picture.
    assert 8 <= apart["shelf"].value[2] <= 15


def _through(points: list[Vec], solid: Placed) -> float:
    found = 0.0
    for a, b in zip(points, points[1:], strict=False):
        size, along = math.dist(a, b), one_long(minus(b, a))
        for start, end in solid.spans(a, along):
            found += max(0.0, min(end, size) - max(start, 0.0))
    return found


def test_a_wire_goes_round_what_stands_in_its_way() -> None:
    wall = _box((2, 60, 60), (0, 0, 0))
    start, end = End((-20, 0, 0), (-1, 0, 0)), End((20, 0, 0), (1, 0, 0))
    assert _through([start.at, end.at], wall) == pytest.approx(2)
    points = cable_between(Room([wall, BLOCK]), start, end)
    assert points is not None
    line = [p.value for p in points]
    assert _through(line, wall) == 0
    assert (line[0], line[-1]) == (start.at, end.at)
    # Straight out of each end first.
    assert line[1] == pytest.approx(plus(start.at, start.way, 6))
    assert line[-2] == pytest.approx(plus(end.at, end.way, 6))
    assert len(line) <= MOST_POINTS


def test_a_wire_out_of_a_closed_box_has_no_way() -> None:
    lid = _box((30, 30, 2), (0, 0, 41))
    room = Room([*WELL.values(), lid])
    assert cable_between(room, End((0, 0, 10), (0, 0, 1)), End((30, 0, 10), (1, 0, 0))) is None


def test_a_wire_does_not_pass_the_thin_wall_of_a_shaft_too_narrow_for_the_search() -> None:
    shaft = [
        _box((8, 8, 1), (0, 0, -10)), _box((8, 8, 1), (0, 0, 10)),
        _box((1, 8, 20), (3.5, 0, 0)), _box((1, 8, 20), (-3.5, 0, 0)),
        _box((8, 1, 20), (0, 3.5, 0)), _box((8, 1, 20), (0, -3.5, 0)),
    ]  # fmt: skip
    shut, far = End((0, 0, -3), (0, 0, 1)), End((16, 0, 0), (1, 0, 0))
    assert cable_between(Room(shaft), shut, far) is None
    # Open on that side, the same wire has a way.
    assert cable_between(Room([*shaft[:2], *shaft[3:]]), shut, far) is not None


def test_the_check_of_room_still_counts_all_there_is_when_it_may_stop_early() -> None:
    a, b = _box((10, 10, 10), (0, 0, 0)), _box((10, 10, 10), (5, 0, 0))
    assert overlap(a, b) == pytest.approx(500, rel=0.01)
    assert OVERLAP_MM3 < overlap(a, b, OVERLAP_MM3) < 500
