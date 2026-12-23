"""What stands deep is found beside a wide thin skin, and no statement or order of poses hides it.

Each case here once had no finding: a pin under a plate that only touches, a pin right through a
tape said to be crushed, a shaft far too thick for its bore, gears that are plain discs, a screw a
size too small, or thirty millimetres long where eight are needed. Beside them stand cases built
for each kind of statement and each number the report prints, where that one would hide a fault.

``PHYSGATE_TOOL_ENVIRONMENT`` names the provisioned environment whose kernel is used.
"""

from __future__ import annotations

import copy
import math
from typing import Any

import pytest
from assembly_cases import case, findings, lone, pair, run_cases, tool_environment
from assembly_records import box, count, deg, mm, piece, record, screw

pytestmark = pytest.mark.integration

Solids = dict[str, dict[str, Any]]


def _block(
    size: tuple[float, ...], at: tuple[float, ...] = (0, 0, 0), **more: Any
) -> dict[str, Any]:
    return {"size": list(size), "at": list(at)} | more


def _rod(
    diameter: float, length: float, at: tuple[float, ...] = (0, 0, 0), **more: Any
) -> dict[str, Any]:
    return {"diameter": diameter, "length": length, "at": list(at)} | more


def _hole(diameter: float, length: float = 90) -> Any:
    return {"diameter": diameter, "length": length, "at": [0, 0, 0]}


def _file(name: str) -> dict[str, Any]:
    return {"kind": "exact", "file": f"exports/{name}.step", "sha256": "0" * 64}


def _case(solids: Solids, *more_pieces: Any, **more: Any) -> dict[str, Any]:
    """Every solid as one exact piece where it is drawn, and whatever pieces come beside them."""
    knobs = {key: more.pop(key) for key in ("fails_far",) if key in more}
    pieces = [piece(name, _file(name)) for name in solids] + list(more_pieces)
    return case(record(pieces=pieces, **more), solids, **knobs)


def _sunk(sink: float, *deep: Any) -> dict[str, Any]:
    """A plate sunk a few thousandths into another, with whatever else stands under it."""
    top = _block((100, 100, 4), (0, 0, 2 - sink), plus=list(deep))
    return _case({"base": _block((100, 100, 10), (0, 0, -5)), "top": top})


# ---- gears ----


def _gear(length: float = 6, z: float = 0, **gear: Any) -> dict[str, Any]:
    return {"gear": {"module": 1, "teeth": 20} | gear, "length": length, "at": [0, 0, z]}


def _in_a_gap(radius: float, high: float) -> dict[str, Any]:
    """What fills the gap between two teeth, ``high`` along the radius, away from the other gear."""
    turn = math.radians(9 + 180)
    at = (radius * math.cos(turn), radius * math.sin(turn), 0)
    return _block((high, 2, 6), at, lies=[0, 0, 9])


def _gears(apart: float = 20.0, *, a: Any = None, b: Any = None, **stated: Any) -> dict[str, Any]:
    """Module 1 with 20 teeth, twice, unless ``a`` or ``b`` is drawn otherwise about its middle."""
    relation = {
        "kind": "gear_mesh",
        "a": "ga",
        "b": "gb",
        "axis": [0, 0, 1],
        "centre_a": mm([0, 0, 0]),
        "centre_b": mm([apart, 0, 0]),
        "module": mm(1),
        "teeth_a": count(20),
        "teeth_b": count(20),
        "reason": "the pan drive",
    }
    told = _case({"ga": a or _gear(), "gb": b or _gear()}, relations=[relation | stated])
    told["record"]["pieces"][1]["position"] = mm([apart, 0, 0])
    return told


def _leaning() -> dict[str, Any]:
    """Two good gears of which one is tilted out of the other's plane in the second pose."""
    told = _gears()
    joint = {"id": "tilt", "parent": None, "kind": "turn", "point": mm([20, 0, 0])}
    told["record"]["joints"] = [joint | {"axis": [1, 0, 0], "not_from_run": []}]
    told["record"]["poses"] = [
        {"id": name, "joints": {"tilt": deg(by)}, "not_from_run": []}
        for name, by in (("home", 0), ("over", 8))
    ]
    told["record"]["pieces"][1]["moves_with"] = "tilt"
    return told


# ---- crush and press fit ----


def _crush(solids: Solids, depth: float, way: tuple[float, ...] = (0, 0, -1)) -> dict[str, Any]:
    relation = {
        "kind": "crush",
        "a": "tape",
        "b": "pin",
        "depth": mm(depth),
        "direction": list(way),
        "reason": "soft tape",
    }
    return _case(solids, relations=[relation])


def _press(hub: Any, shaft: Any, stated: float) -> dict[str, Any]:
    relation = {
        "kind": "press_fit",
        "a": "shaft",
        "b": "hub",
        "interference": mm(stated),
        "reason": "held by its fit",
    }
    return _case({"hub": hub, "shaft": shaft}, relations=[relation])


TAPE, FOAM, PIN = _block((40, 40, 1)), _block((40, 40, 2)), _rod(3, 10)


# ---- screws ----


def _lid(thick: float = 3, hole: float = 3.4, z: float = 0, **more: Any) -> dict[str, Any]:
    """A lid whose under side lies at ``z``, with a clearance hole in its middle."""
    lid = _block((20, 20, thick), (0, 0, z + thick / 2), holes=[_hole(hole)], **more)
    assert isinstance(lid, dict)
    return lid


def _tapped(thick: float = 6, hole: float = 2.5) -> dict[str, Any]:
    return _lid(thick, hole, -thick)


def _screwed(
    length: float,
    engagement: float,
    solids: Solids | None = None,
    *,
    material: str = "steel",
    seat: float = 3,
    more: tuple[Any, ...] = (),
) -> dict[str, Any]:
    """An M3 screw through a lid into a tapped plate, its head on the lid unless said otherwise."""
    thread = {"kind": "thread", "a": "s1", "b": "low", "engagement": mm(engagement)}
    fastener = screw("s1", "M3", length, "low", seat=mm([0, 0, seat]), through=["up"])
    return _case(
        solids or {"up": _lid(), "low": _tapped()},
        fasteners=[fastener],
        relations=[thread | {"material": material}, *more],
    )


def _two_walls(open_at: float) -> dict[str, Any]:
    """A screw through the two walls of a rail, whose hole is open in the wall at ``open_at``."""
    cuts = [_block((18, 18, 3), (0, 0, 4.5)), _block((3, 10, 3), (0, 5, open_at))]
    # The kernel lists a face it has just cut last. This one makes the open wall's hole the first.
    cuts.append(_block((4, 4, 0.5), (0, 0, 9 - open_at)))
    return _screwed(16, 7, {"up": _lid(9, cuts=cuts), "low": _tapped(8)}, seat=9)


def _nutted(size: str, hole: float, length: float = 10, air: float = 0) -> dict[str, Any]:
    """A screw and its nut through two plates 3 mm thick, with ``air`` between the plates."""
    nut = {"standard": "ISO 4032", "at": mm(6 + air), "flat": None}
    fastener = screw("s1", size, length, None, seat=mm([0, 0, 3]), through=["up", "low"], nut=nut)
    return _case({"up": _lid(hole=hole), "low": _lid(hole=hole, z=-3 - air)}, fasteners=[fastener])


HELD = {"kind": "held", "a": "s1", "b": "up", "reason": "glue"}


def _head_on_a_neighbour() -> dict[str, Any]:
    """A head 1 mm above the lid it should hold down, on rails that stand beside its hole."""
    lid = _block((4.8, 14, 3), (0, 0, 1.5), holes=[_hole(3.4)])
    rails = _block(
        (2, 20, 4),
        (3.5, 0, 2),
        plus=[_block((2, 20, 4), (-3.5, 0, 2)), _block((9, 2, 4), (0, 9, 2))],
    )
    return _screwed(10, 6, {"up": lid, "low": _tapped(), "rails": rails}, seat=4)


# ---- poses ----

SLIDE = {"id": "j", "parent": None, "kind": "slide", "point": mm([0, 0, 0]), "axis": [1, 0, 0]}


def _slides(told: dict[str, Any], poses: dict[str, float], *moving: str) -> dict[str, Any]:
    """The pieces ``moving`` slide along x by each pose's millimetres."""
    told["record"]["joints"] = [SLIDE | {"not_from_run": []}]
    told["record"]["poses"] = [
        {"id": name, "joints": {"j": mm(by)}, "not_from_run": []} for name, by in poses.items()
    ]
    for one in told["record"]["pieces"]:
        if one["id"] in moving:
            one["moves_with"] = "j"
    return told


def _nears(poses: dict[str, float]) -> dict[str, Any]:
    """An envelope that may be 1 mm out, and a cube it comes near to by the pose's slide."""
    solids = {"b": _block((10, 10, 10), (10.1, 0, 0)), "floor": _block((60, 30, 2), (0, 0, -6))}
    return _slides(_case(solids, piece("e", box(10, 10, 10, 1.0))), poses, "e")


def _bites(poses: dict[str, float]) -> dict[str, Any]:
    solids = {"block": _block((10, 10, 10)), "post": _block((10, 10, 10), (10, 0, 0))}
    return _slides(_case(solids), poses, "block")


def _far_group(gap: float) -> dict[str, Any]:
    """Three pieces on each other, and two more on each other, ``gap`` mm away."""
    return _case(
        {
            "base": _block((20, 20, 5)),
            "boss": _block((5, 5, 5), (0, 0, 5)),
            "cap": _block((2, 2, 2), (0, 0, 8.5)),
            "c": _block((5, 5, 5), (12.5 + gap, 0, 0)),
            "d": _block((5, 5, 5), (12.5 + gap, 0, 5)),
        }
    )


NEAR, FAR = {"near": 0.0}, {"middle": -0.5, "far": -0.8}
#: A clash that grows with the pose.
DEEP = {"home": 0.0, "in": 1.0, "deeper": 2.0}
LEAVES = {"home": 0.0, "away": 3.0}


def _back(poses: dict[str, float]) -> dict[str, float]:
    return dict(reversed(poses.items()))


CASES: dict[str, Any] = {
    # A touch is judged by the greatest depth anywhere in it.
    "skin": _sunk(0.004),
    "skin_and_pin": _sunk(0.001, _rod(5, 2, (0, 0, -1))),
    "skin_and_long_pin": _sunk(0.004, _rod(3, 3, (20, 10, -1.5))),
    "skin_and_rib": _sunk(0.0045, _block((12, 1.5, 2), (0, 0, -1))),
    # A wedge: 0.0096 mm deep at one edge and nothing in the middle. Its mean is a skin's.
    "skin_that_leans": _case(
        {
            "base": _block((100, 100, 10), (0, 0, -5)),
            "top": _block((100, 100, 4), (0, 0, 2), lies=[0, 0.011, 0]),
        }
    ),
    # A flatter one, 0.0065 mm deep at its edge. Only places near that edge show more than a skin.
    "skin_that_leans_less": _case(
        {
            "base": _block((100, 100, 10), (0, 0, -5)),
            "top": _block(
                (100, 100, 4), (0, 0, 2), lies=[0, math.degrees(math.atan(0.0065 / 50)), 0]
            ),
        }
    ),
    "small_and_deep": _sunk(0.0, _rod(0.2, 0.5, (0, 0, -0.25))),
    # Poses.
    "near_first": _nears(NEAR | FAR),
    "near_last": _nears(FAR | NEAR),
    "bites": _bites(DEEP),
    "bites_back": _bites(_back(DEEP)),
    "screw_leaves": _slides(_screwed(8, 5), LEAVES, "up"),
    "screw_leaves_back": _slides(_screwed(8, 5), _back(LEAVES), "up"),
    # Crush.
    "tape_pierced": _crush({"tape": TAPE, "pin": PIN}, 1.0),
    "foam_replaced": _crush({"tape": FOAM, "pin": _block((30, 30, 6))}, 2.0),
    "tape_from_its_edge": _crush({"tape": TAPE, "pin": _rod(3, 10, (-15, 0, 0))}, 6.6, (1, 0, 0)),
    "foam_pressed": _crush({"tape": FOAM, "pin": _block((10, 10, 4), (0, 0, 2.2))}, 1.0),
    "foam_kept_buried": _crush(
        {"tape": _block((20, 20, 10)), "pin": _block((8, 8, 0.4), (0, 0, 1))}, 0.5
    ),
    # Press fits.
    "press_8mm": _press(_rod(20, 5, holes=[_hole(4)]), _rod(12, 20), 8),
    "press_too_tight": _press(_rod(20, 5, holes=[_hole(5)]), _rod(5.06, 20), 0.06),
    "press_as_tight_as_made": _press(_rod(20, 5, holes=[_hole(5)]), _rod(5.03, 20), 0.03),
    "press_past_what_it_states": _press(_rod(20, 5, holes=[_hole(5)]), _rod(5.02, 20), 0.01),
    "press_no_bore": _press(_rod(20, 5), _rod(3, 20), 0.02),
    "press_beside_its_bore": _press(
        _rod(20, 5, holes=[_hole(5)]), _rod(5.02, 20, (0.3, 0, 0)), 0.02
    ),
    # Gears.
    "discs": _gears(
        28, a=_rod(40, 8), b=_rod(40, 8), module=mm(2), teeth_a=count(18), teeth_b=count(18)
    ),
    "discs_well_placed": _gears(a=_rod(22, 6), b=_rod(22, 6)),
    "gears_flat": _gears(),
    "gears_round": _gears(a=_gear(round=1), b=_gear(round=1, phase=9)),
    "gears_of_other_teeth": _gears(teeth_a=count(22), teeth_b=count(18)),
    "gears_with_shallow_roots": _gears(a=_gear(root=0.6)),
    "gears_shifted": _gears(a=_gear(tip=1.4, root=0.85)),
    "gears_side_by_side": _gears(b=_gear(z=10)),
    "gears_half_beside": _gears(b=_gear(z=3)),
    # Beside its teeth one gear has a plain disc as wide as they are, which the other runs into.
    "gear_beside_a_disc": _gears(a=_gear(12), b=_gear(z=3) | {"plus": [_rod(22, 6, (0, 0, -3))]}),
    "gears_leaning": _leaning(),
    # A gear with a hub beside its teeth, both beside one long gear: the hub meets nothing.
    "gear_with_a_hub": _gears(
        a=_gear(8, -2) | {"plus": [_rod(14, 4, (0, 0, 4))]},
        b=_gear(12),
    ),
    # As large as the stated gear in every way, with a tooth less.
    "a_tooth_less": _gears(a=_gear(module=20 / 19, teeth=19, tip=0.95)),
    # The stated gear but for one place: a gap filled at its bottom or half way up, a tooth cut
    # short, teeth too long, and a ring about them.
    "gap_filled_low": _gears(a=_gear() | {"plus": [_in_a_gap(9.0, 0.8)]}),
    "gap_filled_half_way": _gears(a=_gear() | {"plus": [_in_a_gap(10.0, 0.5)]}),
    "tooth_cut_short": _gears(a=_gear() | {"cuts": [_block((0.6, 3, 8), (-11.1, 0, 0))]}),
    "teeth_too_long": _gears(a=_gear(tip=1.6)),
    "teeth_in_a_ring": _gears(a=_gear() | {"plus": [_rod(26, 6, holes=[_hole(21.99)])]}),
    "gears_apart": _gears(20.4),
    # The stated number of teeth on the stated circles, each drawn too wide or too thin.
    "teeth_a_little_wide": _gears(a=_gear(wide=0.55), b=_gear(wide=0.55, phase=9)),
    "teeth_too_wide": _gears(a=_gear(wide=0.65), b=_gear(wide=0.65, phase=9)),
    "teeth_far_too_wide": _gears(a=_gear(wide=0.8), b=_gear(wide=0.8, phase=9)),
    "one_gear_s_teeth_too_wide": _gears(b=_gear(wide=0.65, phase=9)),
    "teeth_too_thin": _gears(a=_gear(wide=0.42)),
    "teeth_wide_at_their_tips": _gears(a=_gear(wide_tip=0.75), b=_gear(phase=9)),
    "gears_with_play": _gears(a=_gear(wide=0.48), b=_gear(wide=0.48, phase=9)),
    "few_teeth": _gears(teeth_a=count(4), teeth_b=count(36)),
    "bevel": _case(
        {"ga": _rod(20, 8), "gb": _rod(20, 8, (12, 0, 0), lies=[0, 90, 0])},
        relations=[{"kind": "other_gears", "a": "ga", "b": "gb", "reason": "a miter pair"}],
    ),
    # Screws.
    "good_screw": _screwed(8, 5),
    "m2_in_m3": _nutted("M2", 3.4),
    "m3_in_m3": _nutted("M3", 3.4),
    # The screw alone joins the two: its head is on the one and its nut on the other.
    "plates_apart_on_one_screw": _nutted("M3", 3.4, air=1),
    "hole_at_the_coarse_size": _nutted("M3", 3.6),
    "hole_past_the_coarse_size": _nutted("M3", 3.8),
    "too_long": _screwed(30, 6),
    "a_little_long": _screwed(12, 6),
    "too_little_thread": _screwed(5, 0.3, {"up": _lid(4.7), "low": _tapped()}, seat=4.7),
    "enough_in_steel": _screwed(6, 3),
    "too_little_for_aluminium": _screwed(6, 3, material="aluminium"),
    "too_little_for_what": _screwed(6, 3, material="not known"),
    "head_held_4mm_up": _screwed(12, 5, seat=7, more=(HELD | {"gap": mm(4)},)),
    "head_held_half_a_turn_up": _screwed(8, 4.75, seat=3.25, more=(HELD | {"gap": mm(0.25)},)),
    "head_on_a_neighbour": _head_on_a_neighbour(),
    "sold_and_not_listed": _screwed(35, 32, {"up": _lid(), "low": _tapped(40)}),
    "open_hole": _screwed(
        8, 5, {"up": _lid(cuts=[_block((1.0, 10, 3), (0, 5, 1.5))]), "low": _tapped()}
    ),
    # A hole through the two walls of a rail, open on the same side in each. Neither goes three
    # quarters round the screw, and two that do not make no one hole that does.
    "open_in_both_walls": _screwed(
        16,
        7,
        {
            "up": _lid(9, cuts=[_block((18, 18, 3), (0, 0, 4.5)), _block((3, 10, 9), (0, 5, 4.5))]),
            "low": _tapped(8),
        },
        seat=9,
    ),
    # A hole through a thin round wall: its ends are bent, and it still goes all the way round.
    "hole_in_a_tube": _case(
        {
            "tube": _rod(
                12,
                30,
                lies=[90, 0, 0],
                holes=[{"diameter": 4.2, "length": 20, "at": [0, 0, 10]}],
                cuts=[_rod(10, 40, lies=[90, 0, 0])],
            )
        },
        fasteners=[screw("s1", "M5", 5, "tube", standard="ISO 4029", seat=mm([0, 0, 8]))],
        relations=[
            {"kind": "thread", "a": "s1", "b": "tube", "engagement": mm(1.0), "material": "steel"}
        ],
    ),
    "hole_with_another_across_it": _screwed(
        12,
        6,
        {
            "up": _lid(6, cuts=[_rod(2, 60, (0, 0, 3), lies=[0, 90, 0])]),
            "low": _tapped(),
        },
        seat=6,
    ),
    # One wall of two is open, the upper or the lower: the screw is in the whole hole of the other.
    "open_in_the_upper_wall": _two_walls(7.5),
    "open_in_the_lower_wall": _two_walls(1.5),
    # A thread in two walls: the screw ends in the second, and not far past the first.
    "thread_in_two_walls": _screwed(
        12, 6, {"up": _lid(), "low": _lid(9, 2.5, -9, cuts=[_block((18, 18, 3), (0, 0, -4.5))])}
    ),
    "set_screw_that_stands_out": _case(
        {"low": _tapped(8)},
        fasteners=[screw("s1", "M3", 10, "low", standard="ISO 4029", seat=mm([0, 0, 3.5]))],
        relations=[
            {"kind": "thread", "a": "s1", "b": "low", "engagement": mm(6.5), "material": "steel"}
        ],
    ),
    # Groups.
    "two_far_groups": _case(
        {
            "base": _block((20, 20, 5)),
            "boss": _block((5, 5, 5), (0, 0, 5)),
            "cap": _block((2, 2, 2), (0, 0, 8.5)),
            "c": _block((5, 5, 5), (100, 0, 0)),
            "d": _block((5, 5, 5), (100, 0, 5)),
            "e": _block((5, 5, 5), (200, 0, 0)),
            "f": _block((5, 5, 5), (200, 0, 5)),
        }
    ),
    # Its lower piece is an envelope 0.2 mm above the base, and may be out by half a millimetre.
    "group_near_what_may_be_out": _case(
        {
            "base": _block((20, 20, 5)),
            "boss": _block((5, 5, 5), (0, 0, 5)),
            "cap": _block((2, 2, 2), (0, 0, 8.5)),
            "d": _block((5, 5, 5), (7, 0, 10.2)),
        },
        piece("c", box(5, 5, 5, 0.5), (7, 0, 5.2)),
    ),
    "far_group": _far_group(480),
    # A part of the boss's own item, half a metre from it, with a lid of another item on it.
    "far_part_of_one_item": _case(
        {
            "base": _block((20, 20, 5)),
            "boss": _block((5, 5, 5), (0, 0, 5)),
            "cap": _block((2, 2, 2), (0, 0, 8.5)),
            "far": _block((5, 5, 5), (500, 0, 0)),
            "lid": _block((5, 5, 5), (500, 0, 5)),
        }
    ),
    "near_group": _far_group(0),
    "group_held": _far_group(1.5),
    # What five changes to the check once left unseen.
    "second_loose_solid": _case(
        {
            "plate": _block((20, 20, 2), (0, 0, -1)),
            "part": _block(
                (4, 4, 4),
                (0, 0, 2),
                plus=[_block((4, 4, 4), (0, 0, high)) for high in (30, 60, 90)],
            ),
        }
    ),
    # A post a little wider than the screw stands where the screw should have a hole.
    "a_pin_is_no_hole": _screwed(8, 5, {"up": _rod(3.4, 3, (0, 0, 1.5)), "low": _tapped()}),
    # No hole at all, but a pocket beside the screw whose one wall is round about the screw's axis.
    "a_pocket_beside_is_no_hole": _screwed(
        8,
        5,
        {
            "up": _block(
                (20, 20, 3), (0, 0, 1.5), cuts=[_block((2, 2, 4), (2, 0, 1.5), cuts=[_rod(3.4, 9)])]
            ),
            "low": _tapped(),
        },
    ),
    "one_distance_fails": _case(
        {
            "one": _block((4, 4, 4)),
            "two": _block((4, 4, 4), (0, 0, 6)),
            "three": _block((4, 4, 4), (30, 0, 0)),
        },
        fails_far=3,
    ),
    # Numbers of the table.
    "clear_in_one_pose_alone": _slides(
        _case(
            {
                "arm": _block((10, 10, 10), (0, 0, 6)),
                "post": _block((10, 10, 10), (13, 0, 6)),
                "floor": _block((60, 30, 2)),
            },
            relations=[
                {
                    "kind": "clearance",
                    "a": "arm",
                    "b": "post",
                    "at_least": mm(3),
                    "poses": ["home"],
                }
            ],
        ),
        {"home": 0.0, "near": 2.0},
        "arm",
    ),
    "short_in_two_poses": _slides(
        _case(
            {
                "arm": _block((10, 10, 10), (0, 0, 6)),
                "post": _block((10, 10, 10), (13, 0, 6)),
                "floor": _block((60, 30, 2)),
            },
            relations=[
                {
                    "kind": "clearance",
                    "a": "arm",
                    "b": "post",
                    "at_least": mm(5),
                    "poses": ["home", "near"],
                }
            ],
        ),
        {"home": 0.0, "near": 2.0},
        "arm",
    ),
    "two_large_blocks": _case(
        {
            "one": _block((400, 400, 40)),
            "two": _block((400, 400, 40), (0, 0, 40), plus=[_rod(2, 1.0, (0, 0, 20))]),
        }
    ),
    "many_poses": _case({"one": _block((5, 5, 5)), "two": _block((5, 5, 5), (0, 0, 5))}),
}
CASES["group_held"]["record"]["relations"] = [
    HELD | {"a": "c", "b": "base", "gap": mm(1.5), "not_from_run": []}
]
CASES["far_part_of_one_item"]["record"]["pieces"][3] |= {"item": "boss", "part_of": "boss"}
CASES["good_screw"]["record"]["pieces"][0]["not_from_run"] = ["its hole was drilled by hand"]
CASES["many_poses"]["record"]["poses"] = [
    {"id": f"p{index}", "joints": {}, "not_from_run": []} for index in range(2000)
]
CASES["near_shuffled"] = copy.deepcopy(CASES["near_first"])
CASES["near_shuffled"]["record"]["poses"].reverse()

Told = dict[str, dict[str, Any]]


@pytest.fixture(scope="module")
def told(tmp_path_factory: pytest.TempPathFactory) -> Told:
    env = tool_environment()
    if env is None:
        pytest.skip("PHYSGATE_TOOL_ENVIRONMENT names no provisioned tool environment")
    return run_cases(env, tmp_path_factory.mktemp("hides") / "work", CASES)


def _one(told: dict[str, Any], check: str) -> dict[str, Any]:
    found = findings(told, check)
    assert len(found) == 1, findings(told)
    return found[0]


def _notes(told: dict[str, Any]) -> list[str]:
    return [note["text"] for note in told["report"]["notes"]]


@pytest.mark.parametrize(
    "name",
    [
        "skin",
        "foam_pressed",
        "press_as_tight_as_made",
        "gears_flat",
        "gears_round",
        "gears_with_play",
        "gears_half_beside",
        "good_screw",
        "m3_in_m3",
        "plates_apart_on_one_screw",
        "hole_at_the_coarse_size",
        "a_little_long",
        "enough_in_steel",
        "head_held_half_a_turn_up",
        "sold_and_not_listed",
        "open_hole",
        "hole_with_another_across_it",
        "open_in_the_upper_wall",
        "open_in_the_lower_wall",
        "thread_in_two_walls",
        "set_screw_that_stands_out",
        "gear_with_a_hub",
        "near_group",
        "group_held",
        "many_poses",
    ],
)
def test_what_goes_together_has_no_finding(told: Told, name: str) -> None:
    assert findings(told[name]) == []


# ---- a thin skin ----


@pytest.mark.parametrize(
    ("name", "deep"),
    [
        ("skin_and_pin", math.pi * 2.5**2 * 2),
        ("skin_and_long_pin", math.pi * 1.5**2 * 3),
        ("skin_and_rib", 12 * 1.5 * 2),
    ],
)
def test_what_stands_deep_beside_a_wide_thin_skin_is_a_clash(
    told: Told, name: str, deep: float
) -> None:
    assert _one(told[name], "clash")["numbers"]["shared"]["value"] > deep


def test_a_skin_is_as_thick_as_its_thickest_place(told: Told) -> None:
    note = lone(told["skin"]["report"]["notes"])
    assert note["numbers"]["thickness"]["value"] == pytest.approx(0.004, abs=1e-4)
    assert _one(told["skin_that_leans"], "clash")
    assert _one(told["skin_that_leans_less"], "clash")


def test_a_deep_overlap_too_small_to_be_a_clash_is_noted(told: Told) -> None:
    assert findings(told["small_and_deep"]) == []
    note = lone(told["small_and_deep"]["report"]["notes"])
    assert note["numbers"]["shared"]["value"] == pytest.approx(math.pi * 0.01 * 0.5, abs=1e-3)
    assert "0.02 mm3" in note["text"]


# ---- poses ----


def test_the_least_and_the_most_room_are_each_given_with_their_pose(told: Told) -> None:
    for name in ("near_first", "near_last", "near_shuffled"):
        note = lone([n for n in told[name]["report"]["notes"] if set(n["about"]) == {"b", "e"}])
        assert "0.10 mm apart in pose near and 0.90 mm in pose far" in note["text"], name
        assert "the least and the most in every pose, and an envelope" in note["text"], name
        assert note["numbers"]["gap"]["value"] == pytest.approx(0.1)
        assert set(note["poses"]) == {"near", "middle", "far"}


def test_a_room_that_is_short_in_two_poses_is_one_plain_sentence(told: Told) -> None:
    short = _one(told["short_in_two_poses"], "clearance")
    assert short["text"] == (
        "arm and post are 1.00 mm apart in pose near and 3.00 mm in pose home; the record asks for "
        "at least 5 mm."
    )


def test_the_head_counts_each_clash_as_often_as_the_list_shows_it(told: Told) -> None:
    bites = told["bites"]
    assert len([one for one in bites["report"]["pairs"] if one["result"] == "clash"]) == 2
    assert len(findings(bites, "clash")) == bites["report"]["results"]["clash"]["value"] == 1
    assert ": 1 clash, 1 touching, 0 gap, 0 not decided." in bites["text"]


def test_the_order_of_the_poses_changes_no_result(told: Told) -> None:
    def said(name: str) -> list[str]:
        report = told[name]["report"]
        return sorted(
            repr((one["check"], one["about"], sorted(one["poses"]), one["numbers"]))
            for one in (*report["findings"], *report["notes"])
        )

    for name, back in (
        ("bites", "bites_back"),
        ("near_first", "near_last"),
        ("near_first", "near_shuffled"),
        ("screw_leaves", "screw_leaves_back"),
    ):
        assert said(name) == said(back) != [], name
    for name in ("bites", "bites_back"):
        clash = _one(told[name], "clash")
        assert "100.00 mm3 in pose in and 200.00 mm3 in pose deeper" in clash["text"]
        # The number a reader sorts by is the most they share, and not the least.
        assert clash["numbers"]["shared"]["value"] == pytest.approx(200)


def test_a_screw_is_held_to_its_hole_in_every_pose_and_not_the_first_alone(told: Told) -> None:
    for name in ("screw_leaves", "screw_leaves_back"):
        found = [one for one in findings(told[name], "hole") if one["about"] == ["s1", "up"]]
        assert found and all(one["poses"] == ["away"] for one in found), name


def test_two_thousand_poses_do_not_fill_the_report_s_head(told: Told) -> None:
    head = lone([line for line in told["many_poses"]["text"].splitlines() if "2000 poses" in line])
    assert "1994 more" in head and len(head) < 200
    assert len(told["many_poses"]["report"]["poses"]) == 2000


# ---- crush and press fit ----


@pytest.mark.parametrize("name", ["tape_pierced", "foam_replaced", "tape_from_its_edge"])
def test_a_crush_covers_no_more_than_a_share_of_the_soft_part(told: Told, name: str) -> None:
    assert _one(told[name], "clash")
    over = _one(told[name], "relation")
    assert "50%" in over["text"] and told[name]["report"]["covered"] == []


def test_what_a_crush_covered_says_how_much_of_the_thickness_that_is(told: Told) -> None:
    covered = lone(told["foam_pressed"]["report"]["covered"])
    assert covered["measured"]["pressed in by"]["value"] == pytest.approx(0.8)
    assert covered["measured"]["of a thickness of"]["value"] == pytest.approx(2)
    assert "pressed in by 0.8 mm" in told["foam_pressed"]["text"]


def test_a_plate_buried_in_foam_is_what_the_crush_leaves_as_a_clash(told: Told) -> None:
    # 4 mm under the face: less than half of the foam, and far more than the half millimetre.
    clash = _one(told["foam_kept_buried"], "clash")
    assert clash["numbers"]["shared"]["value"] == pytest.approx(8 * 8 * 0.4, abs=1e-2)
    assert "exceeded" in _one(told["foam_kept_buried"], "relation")["text"]


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("press_8mm", "0.031 mm"),
        ("press_too_tight", "0.031 mm"),
        # One that is made, and tighter than this record says.
        ("press_past_what_it_states", "states an interference of 0.01 mm"),
        ("press_no_bore", "solid material"),
        ("press_beside_its_bore", "beside the middle"),
    ],
)
def test_a_press_fit_no_one_makes_covers_nothing(told: Told, name: str, words: str) -> None:
    assert _one(told[name], "clash")
    assert words in _one(told[name], "relation")["text"]
    assert told[name]["report"]["covered"] == []


# ---- gears ----


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("discs", "no teeth drawn"),
        ("discs_well_placed", "no teeth drawn"),
        ("gears_of_other_teeth", "teeth at their"),
        ("a_tooth_less", "19 teeth at their"),
        ("gap_filled_low", "19 teeth at their roots"),
        ("gap_filled_half_way", "19 teeth at their middle"),
        ("tooth_cut_short", "19 teeth at their tips"),
        ("teeth_too_long", "reach further than 11.00 mm"),
        ("teeth_in_a_ring", "reach further than 11.00 mm"),
        ("gears_with_shallow_roots", "no gaps"),
        ("gears_shifted", "teeth"),
        ("gear_beside_a_disc", "no teeth drawn"),
        ("teeth_a_little_wide", "take 55% of their pitch circle"),
        ("teeth_too_wide", "take 65% of their pitch circle"),
        ("teeth_far_too_wide", "take 80% of their pitch circle"),
        ("one_gear_s_teeth_too_wide", "gb has teeth that take 65% of their pitch circle"),
        ("teeth_too_thin", "take 42% of their pitch circle"),
        ("teeth_wide_at_their_tips", "of the circle at their tips"),
        ("few_teeth", "too few"),
        ("bevel", "crossing axes"),
    ],
)
def test_gears_that_are_not_the_stated_ones_are_not_decided_and_their_overlap_is_given(
    told: Told, name: str, words: str
) -> None:
    look = _one(told[name], "not decided")
    assert words in look["text"] and look["numbers"]["shared"]["value"] > 0.02
    assert f"{look['numbers']['shared']['value']:.2f} mm3" in look["text"]
    assert told[name]["report"]["covered"] == []


def test_gears_whose_axes_cross_in_one_pose_are_not_decided_in_that_pose(told: Told) -> None:
    look = _one(told["gears_leaning"], "not decided")
    assert look["poses"] == ["over"] and "8.0 deg" in look["text"]


def test_gears_that_miss_each_other_along_their_axis_or_stand_apart_are_found(told: Told) -> None:
    beside = lone(findings(told["gears_side_by_side"], "relation"))
    assert "4.00 mm apart along their axis" in beside["text"]
    apart = lone(findings(told["gears_apart"], "relation"))
    assert "20.40 mm apart" in apart["text"]
    half = lone(told["gears_half_beside"]["report"]["notes"])
    assert half["numbers"]["together"]["value"] == pytest.approx(3)
    hub = lone(told["gear_with_a_hub"]["report"]["notes"])
    assert hub["numbers"]["together"]["value"] == pytest.approx(8)


@pytest.mark.parametrize(
    "words",
    ["Tooth phase", "The form of each tooth", "Which of two parts is the soft one", "in a slot"],
)
def test_the_report_says_what_is_taken_at_the_record_s_word(told: Told, words: str) -> None:
    assert words in told["gears_flat"]["text"].split("Not covered")[1]


# ---- screws ----


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("m2_in_m3", "2.6 mm"),
        ("hole_past_the_coarse_size", "3.6 mm"),
        ("too_long", "21.00 mm past low"),
        ("too_little_thread", "0.30 mm of thread"),
        ("too_little_for_aluminium", "6 mm or more in aluminium"),
    ],
)
def test_a_wrong_screw_is_said_with_its_number(told: Told, name: str, words: str) -> None:
    found = findings(told[name], "hole")
    assert found and all(words in one["text"] for one in found)


def test_a_thread_in_something_not_known_is_not_decided(told: Told) -> None:
    look = _one(told["too_little_for_what"], "not decided")
    assert "3.00 mm" in look["text"] and "7.5 mm" in look["text"]


def test_a_hold_excuses_a_screw_no_more_than_a_turn_of_its_thread(told: Told) -> None:
    loose = _one(told["head_held_4mm_up"], "floating")
    assert loose["about"][0] == "s1 head" and "4.00 mm" in loose["text"]
    assert "0.5 mm" in _one(told["head_held_4mm_up"], "relation")["text"]


def test_a_head_that_rests_on_a_neighbour_holds_nothing(told: Told) -> None:
    assert pair(told["head_on_a_neighbour"], "rails", "s1 head")["result"] == "touching"
    loose = [one["about"] for one in findings(told["head_on_a_neighbour"], "floating")]
    assert ["s1 head", "up"] in loose


def test_a_length_the_source_does_not_list_and_an_open_hole_are_notes(told: Told) -> None:
    sold = _notes(told["sold_and_not_listed"])
    assert any("M3 x 35" in note and "from 5 to 30 mm" in note for note in sold)
    assert any("open on one side" in note for note in _notes(told["open_hole"]))
    assert any("3.00 mm past low" in note for note in _notes(told["a_little_long"]))


def test_walls_that_each_go_part_of_the_way_round_a_screw_make_no_whole_hole(told: Told) -> None:
    assert findings(told["open_in_both_walls"]) == []
    assert any("in up around s1 is not one round" in n for n in _notes(told["open_in_both_walls"]))


def test_a_hole_that_goes_all_round_is_not_called_open_for_its_bent_ends(told: Told) -> None:
    # A wall 1 mm thick: too little thread for M5, and that is all there is to say of its hole.
    short = lone(findings(told["hole_in_a_tube"]))
    assert short["check"] == "hole" and "of thread in tube" in short["text"]
    for name in ("hole_in_a_tube", "hole_with_another_across_it"):
        assert not any("open on one side" in note for note in _notes(told[name])), name
    # Nor is it called no round hole for the one that crosses it, or for a wall where it is open.
    crossed = "hole_with_another_across_it"
    for name in (crossed, "open_in_the_upper_wall", "open_in_the_lower_wall"):
        assert not any("not one round hole" in note for note in _notes(told[name])), name


def test_how_far_a_screw_stands_out_is_measured_from_the_last_wall_and_on_both_sides(
    told: Told,
) -> None:
    assert not any("past low" in note for note in _notes(told["thread_in_two_walls"]))
    out = [note for note in _notes(told["set_screw_that_stands_out"]) if "begins" in note]
    assert "s1 begins 3.50 mm before low" in lone(out)


def test_a_screw_far_past_what_holds_it_is_not_said_to_hold_less(told: Told) -> None:
    long = lone(findings(told["too_long"], "hole"))
    assert "42.0 turns" in long["text"] and "has room" in long["text"]


# ---- groups and what a change to the check once left unseen ----


def test_a_group_that_touches_nothing_else_is_found_with_how_far_it_is(told: Told) -> None:
    loose = _one(told["far_group"], "floating")
    assert loose["about"] == ["c", "d"] and "480.00 mm" in loose["text"]
    assert "base" in loose["text"]


def test_a_far_part_of_an_item_is_not_held_by_the_rest_of_that_item(told: Told) -> None:
    loose = _one(told["far_part_of_one_item"], "floating")
    assert loose["about"] == ["far", "lid"] and "487.50 mm" in loose["text"]


def test_every_group_is_found_and_one_that_may_touch_is_not_decided(told: Told) -> None:
    loose = findings(told["two_far_groups"], "floating")
    assert [one["about"] for one in loose] == [["c", "d"], ["e", "f"]]
    groups = [one for one in findings(told["group_near_what_may_be_out"]) if len(one["about"]) > 1]
    assert "not decided" in {one["check"] for one in groups if "hold each other" in one["text"]}


def test_every_loose_solid_of_a_piece_is_found_and_not_the_first_alone(told: Told) -> None:
    loose = findings(told["second_loose_solid"], "floating")
    assert sorted(one["numbers"]["gap"]["value"] for one in loose) == pytest.approx([28, 58, 88])


def test_a_round_outside_is_no_hole(told: Told) -> None:
    for name in ("a_pin_is_no_hole", "a_pocket_beside_is_no_hole"):
        found = [one for one in findings(told[name], "hole") if "up" in one["about"]]
        assert found and "no hole" in found[0]["text"], name


def test_a_distance_that_fails_leaves_open_what_a_nearer_one_does_not_settle(told: Told) -> None:
    looks = findings(told["one_distance_fails"], "not decided")
    assert "three" in {one["about"][0] for one in looks if "touches" in one["text"]}


# ---- numbers of the table ----


def test_a_distance_not_kept_in_a_pose_the_record_leaves_out_is_a_note(told: Told) -> None:
    assert findings(told["clear_in_one_pose_alone"]) == []
    note = lone(told["clear_in_one_pose_alone"]["report"]["notes"])
    assert note["poses"] == ["near"] and "1.00 mm" in note["text"]


def test_a_small_overlap_of_two_large_parts_is_not_lost_in_their_size(told: Told) -> None:
    clash = _one(told["two_large_blocks"], "clash")
    assert clash["numbers"]["shared"]["value"] == pytest.approx(math.pi * 0.5, rel=0.1)


def test_the_report_lists_what_the_author_set_and_every_limit_with_its_source(told: Told) -> None:
    text = told["good_screw"]["text"]
    assert "- up: its hole was drilled by hand" in text
    assert "Nothing, says the record." in told["skin"]["text"]
    for one in told["good_screw"]["report"]["limits"]:
        assert one["limit"] in text and one["source"] in text
