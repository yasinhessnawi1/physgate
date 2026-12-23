"""A relation covers the overlap it states and no more, and one that covers nothing is said so.

Threads, press fits, gears and foam share space on purpose. The record says where and how much,
and the kernel checks each statement: a thread never covers a head, a fit deeper than stated
covers nothing, and a relation that is not needed is itself a finding. A screw's holes are read off
the solids: their size, their middle, and how much thread there is.

``PHYSGATE_TOOL_ENVIRONMENT`` names the provisioned environment whose kernel is used.
"""

from __future__ import annotations

import math
from typing import Any

import pytest
from assembly_cases import case, findings, lone, pair, run_cases, tool_environment
from assembly_records import box, count, deg, exact, mm, piece, record, screw

pytestmark = pytest.mark.integration


def _hole(diameter: float, x: float, y: float, z: float, length: float) -> dict[str, Any]:
    return {"diameter": diameter, "length": length, "at": [x, y, z]}


def _tapped(
    *,
    tapped: float | None = 2.5,
    clearance: float = 3.4,
    length: float = 10,
    engagement: float | None = 7.0,
    off: float = 0.0,
    lid_off: float = 0.0,
    lid: Any = None,
    depth: float = 12,
    **more: Any,
) -> dict[str, Any]:
    """A lid 3 mm thick, its top at zero, on a block: an M3 screw through one into the other."""
    block: dict[str, Any] = {"size": [20, 20, 20], "at": [0, 0, -13]}
    if tapped is not None:
        block["holes"] = [_hole(tapped, off, 0, -3 - depth / 2 + 1, depth + 2)]
    cut = {"size": [20, 20, 3], "at": [0, 0, -1.5], "holes": [_hole(clearance, lid_off, 0, 0, 20)]}
    relations = list(more.pop("relations", []))
    if engagement is not None:
        relations.append({"kind": "thread", "a": "s_1", "b": "block", "engagement": mm(engagement)})
    shape = exact("lid") if lid is None else lid
    return case(
        record(
            pieces=[
                piece("block", exact("block")),
                piece("lid", shape, (0, 0, 0) if lid is None else (0, 0, -1.5)),
                *more.pop("pieces", []),
            ],
            fasteners=[screw("s_1", "M3", length, "block", through=["lid"], **more)],
            relations=relations,
        ),
        {"block": block, "lid": cut, "cap": {"size": [20, 20, 2]}},
    )


def _press(interference: float, shaft: float = 5.02, relation: bool = True) -> dict[str, Any]:
    stated = {
        "kind": "press_fit",
        "a": "pin",
        "b": "hub",
        "interference": mm(interference),
        "reason": "the pin is held by its fit",
    }
    return case(
        record(
            pieces=[piece("hub", exact("hub")), piece("pin", exact("pin"))],
            relations=[stated] if relation else [],
        ),
        {
            "hub": {"size": [12, 12, 10], "holes": [_hole(5, 0, 0, 0, 20)]},
            "pin": {"diameter": shaft, "length": 10},
        },
    )


def _foam(depth: float, relation: bool = True, lift: float = 0.0) -> dict[str, Any]:
    stated = {
        "kind": "crush",
        "a": "foam",
        "b": "plate",
        "depth": mm(depth),
        "direction": [0, 0, -1],
        "reason": "soft foam under the plate",
    }
    return case(
        record(
            pieces=[
                piece("plate", exact("plate")),
                # 3 mm of foam under a plate 2 mm thick, pressed 1 mm into it.
                piece("foam", box(8, 8, 3), (0, 0, -1.5 + lift)),
            ],
            relations=[stated] if relation else [],
        ),
        {"plate": {"size": [20, 20, 2]}},
    )


def _gears(apart: float, hub: bool = False) -> dict[str, Any]:
    # Module 1 and 20 teeth each: tips of 22 mm, roots of 17.5 mm, and centres 20 mm apart.
    gear: dict[str, Any] = {"gear": {"module": 1, "teeth": 20}, "length": 5}
    wide = dict(gear)
    if hub:
        # A flange on one gear, wider than its teeth, runs into the other gear's side.
        wide["plus"] = [{"size": [4, 4, 5], "at": [11, 9, 0]}]
    return case(
        record(
            pieces=[
                piece("wheel", exact("wide")),
                piece("pinion", exact("gear"), (apart, 0, 0)),
            ],
            relations=[
                {
                    "kind": "gear_mesh",
                    "a": "wheel",
                    "b": "pinion",
                    "axis": [0, 0, 1],
                    "centre_a": mm([0, 0, 0]),
                    "centre_b": mm([apart, 0, 0]),
                    "module": mm(1),
                    "teeth_a": count(20),
                    "teeth_b": count(20),
                    "reason": "the pan drive",
                }
            ],
        ),
        {"wide": wide, "gear": gear},
    )


def _orbit() -> dict[str, Any]:
    """The pinion carried around the wheel by an arm: where the teeth mesh moves with it."""
    told = _gears(20.0)
    own: dict[str, Any] = {"not_from_run": []}
    arm = {"id": "arm", "parent": None, "kind": "turn", "point": mm([0, 0, 0]), "axis": [0, 0, 1]}
    turned = {"id": "turned", "joints": {"arm": deg(70)}}
    told["record"] |= {
        "joints": [arm | own],
        "poses": [{"id": "home", "joints": {}} | own, turned | own],
    }
    told["record"]["pieces"][1]["moves_with"] = "arm"
    return told


def _gears_off_centre() -> dict[str, Any]:
    """The same good mesh, but both stated centres lie 1 mm beside the gears' own axes."""
    told = _gears(20.0)
    told["record"]["relations"][0] |= {"centre_a": mm([0, 1, 0]), "centre_b": mm([20, 1, 0])}
    return told


def _strap(gap: float, off: float = 0.5) -> dict[str, Any]:
    stated = {
        "kind": "held",
        "a": "battery",
        "b": "tray",
        "gap": mm(gap),
        "reason": "a strap, which is not in the record",
    }
    return case(
        record(
            pieces=[
                piece("tray", exact("tray")),
                piece("foot", exact("tray"), (0, 0, -2)),
                piece("battery", exact("battery"), (0, 0, 1 + 5 + off)),
            ],
            relations=[stated],
        ),
        {"tray": {"size": [20, 20, 2]}, "battery": {"size": [10, 10, 10]}},
    )


def _nut(at: float, length: float, flat: Any, pocket: bool = False) -> dict[str, Any]:
    plate: dict[str, Any] = {
        "size": [20, 20, 6],
        "at": [0, 0, -3],
        "holes": [_hole(3.4, 0, 0, -3, 10)],
    }
    pieces = [piece("plate", exact("plate"))]
    if pocket:
        # A wall 2.8 mm from the axis: a flat facing it clears it, a corner (3.18 mm) does not.
        pieces.append(piece("wall", exact("wall")))
    nut = {"standard": "ISO 4032", "at": mm(at), "flat": flat}
    return case(
        record(
            pieces=pieces,
            fasteners=[screw("s_1", "M3", length, None, through=["plate"], nut=nut)],
        ),
        {"plate": plate, "wall": {"size": [4, 10, 10], "at": [4.8, 0, -11]}},
    )


CAP = piece("cap", exact("cap"), (0, 0, 2))

CASES: dict[str, Any] = {
    "thread": _tapped(),
    "thread_unstated": _tapped(engagement=None),
    # A cap lying where the head is, and the block raised around the head: no thread covers it.
    "head_in_the_cap": _tapped(pieces=[CAP]),
    "head_in_its_own_block": case(
        record(
            pieces=[piece("block", exact("block"))],
            fasteners=[screw("s_1", "M3", 10, "block", seat=mm([0, 0, -4]))],
            relations=[{"kind": "thread", "a": "s_1", "b": "block", "engagement": mm(10)}],
        ),
        {"block": {"size": [20, 20, 20], "at": [0, 0, -10], "holes": [_hole(2.5, 0, 0, -10, 40)]}},
    ),
    "thread_longer_than_stated": _tapped(engagement=5.0),
    "thread_shorter_than_stated": _tapped(engagement=9.0),
    "screw_past_its_hole": _tapped(depth=5, engagement=7.0),
    "thread_not_there": _tapped(tapped=3.4),
    "hole_under_the_tap": _tapped(tapped=2.3),
    "hole_over_the_tap": _tapped(tapped=2.8),
    "hole_off_the_middle": _tapped(off=0.08),
    "hole_off_a_little": _tapped(off=0.04),
    "no_hole": _tapped(tapped=None),
    "clearance_too_small": _tapped(clearance=3.1),
    "clearance_off_a_little": _tapped(lid_off=0.19),
    "clearance_off_too_much": _tapped(lid_off=0.25),
    "slot": _tapped(clearance=3.4),
    # Its two ends lie 1 mm to each side, so the screw is inside the round of both.
    "short_slot": _tapped(),
    "lid_is_an_envelope": _tapped(lid=box(20, 20, 3, 0.2)),
    "set_screw": case(
        record(
            pieces=[piece("collar", exact("collar"))],
            fasteners=[screw("g_1", "M3", 5, "collar", standard="ISO 4029")],
            relations=[{"kind": "thread", "a": "g_1", "b": "collar", "engagement": mm(5)}],
        ),
        {"collar": {"size": [12, 12, 8], "at": [0, 0, -4], "holes": [_hole(2.5, 0, 0, -4, 20)]}},
    ),
    "washers": _tapped(
        engagement=6.5, washers=[{"standard": "ISO 7089", "under": "head"}], pieces=[]
    ),
    "press": _press(0.02),
    "press_too_deep": _press(0.02, shaft=5.06),
    "press_unstated": _press(0.02, relation=False),
    "press_not_needed": _press(0.02, shaft=4.98),
    "foam": _foam(1.0),
    "foam_too_deep": _foam(0.6),
    "foam_unstated": _foam(1.0, relation=False),
    "foam_not_needed": _foam(1.0, lift=-1.0),
    "gears": _gears(20.0),
    "gears_too_near": _gears(19.8),
    "gears_out_of_reach": _gears(22.5),
    "gear_flange": _gears(20.0, hub=True),
    "gears_orbit": _orbit(),
    "gears_off_centre": _gears_off_centre(),
    "strap": _strap(0.6),
    "strap_too_long": _strap(0.3),
    "strap_not_needed": _strap(0.6, off=0.0),
    "nut": _nut(6, 10, None),
    "nut_past_the_tip": _nut(6, 8, None),
    "nut_flat_to_a_wall": _nut(6, 10, [1, 0, 0], pocket=True),
    "nut_corner_to_a_wall": _nut(6, 10, [0, 1, 0], pocket=True),
    "nut_any_way_round": _nut(6, 10, None, pocket=True),
    "thread_on_the_move": case(
        record(
            joints=[
                {
                    "id": "pan",
                    "parent": None,
                    "kind": "turn",
                    "point": mm([30, 0, 0]),
                    "axis": [0, 0, 1],
                }
            ],
            poses=[{"id": "home", "joints": {}}, {"id": "turned", "joints": {"pan": deg(70)}}],
            pieces=[piece("block", exact("block"), moves_with="pan")],
            fasteners=[screw("s_1", "M3", 10, "block", seat=mm([30, 5, 0]), moves_with="pan")],
            relations=[{"kind": "thread", "a": "s_1", "b": "block", "engagement": mm(10)}],
        ),
        {
            "block": {
                "size": [20, 20, 20],
                "at": [30, 5, -10],
                "holes": [_hole(2.5, 30, 5, -10, 40)],
            }
        },
    ),
}


# A groove along the tapped hole takes a sliver of its thread away, all the way down.
CASES["thread_beside_a_groove"] = _tapped(engagement=5.0)
CASES["thread_beside_a_groove"]["solids"]["block"]["cuts"] = [
    {"size": [2, 0.7, 40], "at": [2.2, 0, -13]}
]


def _slot(length: float) -> dict[str, Any]:
    """The lid with a slot 3.4 mm wide and round at its ends, the screw in the middle of it."""
    ends = [_hole(3.4, x, 0, 0, 20) for x in (-length / 2, length / 2)]
    middle = {"size": [length, 3.4, 20], "at": [0, 0, 0]}
    return {"size": [20, 20, 3], "at": [0, 0, -1.5], "holes": ends, "cuts": [middle]}


CASES["slot"]["solids"]["lid"] = _slot(8)
CASES["short_slot"]["solids"]["lid"] = _slot(2)


@pytest.fixture(scope="module")
def told(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    env = tool_environment()
    if env is None:
        pytest.skip("PHYSGATE_TOOL_ENVIRONMENT names no provisioned tool environment")
    return run_cases(env, tmp_path_factory.mktemp("relations") / "work", CASES)


def _checks(told: dict[str, Any]) -> list[str]:
    return sorted(one["check"] for one in findings(told))


# ---- what is meant to be there has no finding ---------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "thread",
        "set_screw",
        "washers",
        "press",
        "foam",
        "gears",
        "gears_orbit",
        "strap",
        "nut",
        "nut_flat_to_a_wall",
        "clearance_off_a_little",
        "hole_off_a_little",
        "thread_on_the_move",
    ],
)
def test_what_is_stated_and_true_has_no_finding(told: dict[str, dict[str, Any]], name: str) -> None:
    assert findings(told[name]) == []


def test_a_covered_overlap_is_listed_as_touching_with_its_volume_and_the_relation(
    told: dict[str, dict[str, Any]],
) -> None:
    found = pair(told["thread"], "block", "s_1 shank")
    ring = math.pi * (1.5**2 - 1.25**2) * 7
    assert found["result"] == "touching" and found["covered_by"] == "thread of s_1 and block"
    assert found["shared"] == {"value": pytest.approx(ring, abs=1e-3), "unit": "mm**3"}
    fit = pair(told["press"], "hub", "pin")
    assert fit["shared"]["value"] == pytest.approx(math.pi * (2.51**2 - 2.5**2) * 10, abs=1e-3)
    assert pair(told["thread"], "lid", "s_1 head")["covered_by"] is None


# ---- a relation covers what it states and no more ---------------------------------------------


def test_an_overlap_no_relation_states_is_a_clash(told: dict[str, dict[str, Any]]) -> None:
    for name, about in (
        ("thread_unstated", {"block", "s_1 shank"}),
        ("press_unstated", {"hub", "pin"}),
        ("foam_unstated", {"foam", "plate"}),
    ):
        clash = lone(findings(told[name], "clash"))
        assert set(clash["about"]) == about, name


def test_a_thread_never_covers_a_head(told: dict[str, dict[str, Any]]) -> None:
    clash = lone(findings(told["head_in_the_cap"]))
    assert clash["check"] == "clash" and set(clash["about"]) == {"cap", "s_1 head"}
    own = lone(findings(told["head_in_its_own_block"], "clash"))
    assert set(own["about"]) == {"block", "s_1 head"}
    ring = math.pi * (2.75**2 - 1.25**2) * 3
    assert own["numbers"]["shared"]["value"] == pytest.approx(ring, abs=1e-2)


def test_a_thread_longer_than_stated_is_exceeded_and_the_rest_of_it_a_clash(
    told: dict[str, dict[str, Any]],
) -> None:
    assert _checks(told["thread_longer_than_stated"]) == ["clash", "relation"]
    over = lone(findings(told["thread_longer_than_stated"], "relation"))
    assert over["numbers"]["measured"] == {"value": pytest.approx(7, abs=1e-3), "unit": "mm"}
    clash = lone(findings(told["thread_longer_than_stated"], "clash"))
    left = math.pi * (1.5**2 - 1.25**2) * 2
    assert clash["numbers"]["shared"]["value"] == pytest.approx(left, abs=0.05)


def test_a_thread_longer_than_stated_is_exceeded_though_part_of_its_turn_is_cut_away(
    told: dict[str, dict[str, Any]],
) -> None:
    over = lone(findings(told["thread_beside_a_groove"], "relation"))
    assert over["numbers"]["measured"] == {"value": pytest.approx(7, abs=1e-3), "unit": "mm"}
    assert len(findings(told["thread_beside_a_groove"], "clash")) == 1


def test_a_screw_past_the_end_of_its_hole_clashes_with_what_is_left_under_it(
    told: dict[str, dict[str, Any]],
) -> None:
    clash = lone(findings(told["screw_past_its_hole"], "clash"))
    # The last 2 mm of the shank stand in solid material, all of it inside the thread's core.
    core = math.pi * (2.459 / 2) ** 2 * 2
    assert clash["numbers"]["shared"]["value"] == pytest.approx(core, abs=0.05)


def test_a_press_fit_deeper_than_stated_covers_nothing(told: dict[str, dict[str, Any]]) -> None:
    assert _checks(told["press_too_deep"]) == ["clash", "relation"]
    over = lone(findings(told["press_too_deep"], "relation"))
    assert over["numbers"]["measured"] == {"value": pytest.approx(0.06, abs=1e-4), "unit": "mm"}
    assert over["numbers"]["stated"] == mm(0.02)


def test_foam_pressed_deeper_than_stated_is_not_covered(told: dict[str, dict[str, Any]]) -> None:
    assert _checks(told["foam_too_deep"]) == ["clash", "relation"]
    over = lone(findings(told["foam_too_deep"], "relation"))
    assert over["numbers"]["measured"] == {"value": pytest.approx(1.0, abs=1e-3), "unit": "mm"}


@pytest.mark.parametrize("name", ["press_not_needed", "foam_not_needed", "strap_not_needed"])
def test_a_relation_that_nothing_needs_is_itself_a_finding(
    told: dict[str, dict[str, Any]], name: str
) -> None:
    unused = lone(findings(told[name], "relation"))
    assert "not needed" in unused["text"]
    assert findings(told[name], "clash") == []


def test_gears_share_space_only_where_their_teeth_mesh(told: dict[str, dict[str, Any]]) -> None:
    assert pair(told["gears"], "wheel", "pinion")["covered_by"] == "gear mesh of wheel and pinion"
    clash = lone(findings(told["gear_flange"]))
    assert clash["check"] == "clash"


def test_gears_at_another_distance_than_stated_or_out_of_reach_are_findings(
    told: dict[str, dict[str, Any]],
) -> None:
    near = lone(findings(told["gears_too_near"], "relation"))
    assert "20 mm apart" in near["text"] and "19.80 mm apart" in near["text"]
    far = lone(findings(told["gears_out_of_reach"], "relation"))
    assert "20 mm apart" in far["text"] and "22.50 mm apart" in far["text"]


def test_a_gear_s_stated_centre_that_is_not_its_axis_leaves_the_distance_not_decided(
    told: dict[str, dict[str, Any]],
) -> None:
    look = lone(findings(told["gears_off_centre"], "not decided"))
    assert look["about"] == ["wheel", "pinion"] and "no round face" in look["text"]
    # And with its circles about a line that is no gear's, it covers nothing.
    assert told["gears_off_centre"]["report"]["covered"] == []
    assert look["numbers"]["shared"]["value"] > 1


def test_a_screw_s_play_in_its_own_hole_is_not_the_smallest_gap(
    told: dict[str, dict[str, Any]],
) -> None:
    assert pair(told["thread"], "lid", "s_1 shank")["gap"]["value"] == pytest.approx(0.2, abs=1e-4)
    assert told["thread"]["report"]["smallest_gap"] is None


def test_a_strap_holds_a_piece_only_as_far_off_as_it_states(
    told: dict[str, dict[str, Any]],
) -> None:
    assert _checks(told["strap_too_long"]) == ["floating", "relation"]


# ---- the hole a screw is in -------------------------------------------------------------------


def _hole_finding(told: dict[str, Any], words: str) -> dict[str, Any]:
    found = [one for one in findings(told, "hole") if words in one["text"]]
    assert len(found) == 1, findings(told)
    return found[0]


def test_a_tapped_hole_of_the_wrong_size_is_found(told: dict[str, dict[str, Any]]) -> None:
    small = _hole_finding(told["hole_under_the_tap"], "too narrow")
    assert small["numbers"]["hole"] == {"value": pytest.approx(2.3, abs=1e-6), "unit": "mm"}
    assert "2.459" in small["text"] and "ISO 724" in small["text"]
    _hole_finding(told["hole_over_the_tap"], "too wide")
    _hole_finding(told["thread_not_there"], "too wide")
    _hole_finding(told["no_hole"], "no hole")


def test_a_thread_that_is_shorter_than_stated_or_not_there_is_found(
    told: dict[str, dict[str, Any]],
) -> None:
    short = _hole_finding(told["thread_shorter_than_stated"], "less thread")
    assert short["numbers"]["measured"]["value"] == pytest.approx(7, abs=1e-3)
    assert _checks(told["thread_shorter_than_stated"]) == ["hole"]
    unused = lone(findings(told["thread_not_there"], "relation"))
    assert "not needed" in unused["text"]


def test_a_tapped_hole_off_the_screw_s_axis_is_found(told: dict[str, dict[str, Any]]) -> None:
    off = _hole_finding(told["hole_off_the_middle"], "off")
    assert off["numbers"]["off"] == {"value": pytest.approx(0.08, abs=1e-6), "unit": "mm"}
    # Its wall lies in the screw by more than the thread covers, so that is said too.
    assert _checks(told["hole_off_the_middle"]) == ["clash", "hole"]


def test_a_clearance_hole_smaller_than_the_table_s_finest_is_a_note(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["clearance_too_small"]) == []
    small = lone(told["clearance_too_small"]["report"]["notes"])
    assert "ISO 273" in small["text"] and "3.2" in small["text"]


def test_a_clearance_hole_off_by_more_than_half_its_play_is_found(
    told: dict[str, dict[str, Any]],
) -> None:
    off = _hole_finding(told["clearance_off_too_much"], "off")
    assert off["numbers"]["off"]["value"] == pytest.approx(0.25, abs=1e-6)
    assert off["numbers"]["play_each_side"]["value"] == pytest.approx(0.2, abs=1e-6)


def test_an_opening_that_is_not_a_round_hole_is_a_note_with_the_room_in_it(
    told: dict[str, dict[str, Any]],
) -> None:
    # The ends of a long slot are nowhere near the screw, those of a short one are around it.
    for name in ("slot", "short_slot"):
        assert findings(told[name]) == [], name
        note = lone(told[name]["report"]["notes"])
        assert set(note["about"]) == {"s_1", "lid"}, name
        assert note["numbers"]["room"]["value"] == pytest.approx(0.2, abs=1e-6)


def test_a_screw_through_an_envelope_is_not_decided_since_an_envelope_has_no_holes(
    told: dict[str, dict[str, Any]],
) -> None:
    look = lone(findings(told["lid_is_an_envelope"]))
    assert look["check"] == "not decided" and "holes" in look["text"]


def test_a_screw_that_ends_inside_its_nut_is_found(told: dict[str, dict[str, Any]]) -> None:
    short = _hole_finding(told["nut_past_the_tip"], "nut")
    assert short["numbers"]["short_by"]["value"] == pytest.approx(0.4, abs=1e-6)


def test_a_nut_s_corner_in_a_wall_is_a_clash_and_not_decided_where_no_flat_is_stated(
    told: dict[str, dict[str, Any]],
) -> None:
    assert _checks(told["nut_corner_to_a_wall"]) == ["clash"]
    assert _checks(told["nut_any_way_round"]) == ["not decided"]
