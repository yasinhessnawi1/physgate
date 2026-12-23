"""What the fit check cannot measure, or is told to overlook, is said, and never reads as good.

Each case is a small assembly that once had no finding at all, or one that said the wrong thing:
a relation whose numbers do not belong to the parts, a hold that reaches across the room, a kernel
that fails, a bound on the work that is reached. Beside each stands the plain good case it must
not be mistaken for.

``PHYSGATE_TOOL_ENVIRONMENT`` names the provisioned environment whose kernel is used.
"""

from __future__ import annotations

import math
from typing import Any

import pytest
from assembly_cases import case, findings, pair, run_cases, tool_environment
from assembly_records import box, count, deg, exact, mm, piece, record, screw

pytestmark = pytest.mark.integration

Solids = dict[str, dict[str, Any]]


def _block(size: tuple[float, ...], at: tuple[float, ...] = (0, 0, 0), **more: Any) -> Any:
    return {"size": list(size), "at": list(at)} | more


def _hole(diameter: float, x: float, y: float, z: float = 0, length: float = 60) -> Any:
    return {"diameter": diameter, "length": length, "at": [x, y, z]}


def _file(name: str) -> dict[str, Any]:
    """The solid's file, held to its digest, which the driver fills in."""
    return {"kind": "exact", "file": f"exports/{name}.step", "sha256": "0" * 64}


def _case(solids: Solids, *more_pieces: Any, **more: Any) -> dict[str, Any]:
    """Every solid as one exact piece where it is drawn, and whatever pieces come beside them."""
    knobs = {
        key: more.pop(key)
        for key in ("fails", "bound", "grows", "links", "parts_list")
        if key in more
    }
    pieces = [piece(name, _file(name)) for name in solids] + list(more_pieces)
    return case(record(pieces=pieces, **more), solids, **knobs)


# ---- relations whose numbers do not belong to the parts -----------------------------------------


def _mesh(
    drawn: float, apart: float, tips: float, roots: float, stated: float | None = None
) -> dict[str, Any]:
    disc = {"diameter": drawn, "length": 5}
    relation = {
        "kind": "gear_mesh",
        "a": "wheel",
        "b": "pinion",
        "axis": [0, 0, 1],
        "centre_a": mm([0, 0, 0]),
        "centre_b": mm([apart, 0, 0]),
        "tip_diameter_a": mm(tips),
        "tip_diameter_b": mm(tips),
        "root_diameter_a": mm(roots),
        "root_diameter_b": mm(roots),
        "centre_distance": mm(apart if stated is None else stated),
        "reason": "module 1, 20 teeth each",
    }
    solids: Solids = {"wheel": disc, "pinion": disc | {"at": [apart, 0, 0]}}
    return _case(solids, relations=[relation])


def _crush(solids: Solids, depth: float, hard: str = "hard") -> dict[str, Any]:
    relation = {
        "kind": "crush",
        "a": "foam",
        "b": hard,
        "depth": mm(depth),
        "direction": [0, 0, 1],
        "reason": "soft foam on it",
    }
    return _case(solids, relations=[relation])


def _pins(second: float = 3.02) -> dict[str, Any]:
    """Two pins on one part, each pressed into its own bore of one plate."""
    bar = _block((14, 4, 2), (5, 0, 4))
    pins: dict[str, Any] = {"diameter": 3.02, "length": 6}
    pins["plus"] = [{"diameter": second, "length": 6, "at": [10, 0, 0]}, bar]
    plate = _block((30, 10, 6), (5, 0, 0), holes=[_hole(3, 0, 0), _hole(3, 10, 0)])
    relation = {
        "kind": "press_fit",
        "a": "pins",
        "b": "plate",
        "interference": mm(0.02),
        "reason": "the pins are held by their fit",
    }
    return _case({"plate": plate, "pins": pins}, relations=[relation])


def _held(gap: float, stated: float) -> dict[str, Any]:
    solids = {"plate": _block((20, 20, 2), (0, 0, -1)), "lid": _block((4, 4, 4), (0, 0, 2 + gap))}
    solids["foot"] = _block((20, 20, 2), (0, 0, -3))
    held = {"kind": "held", "a": "lid", "b": "plate", "gap": mm(stated), "reason": "a strap"}
    return _case(solids, relations=[held])


# ---- screws and their holes ---------------------------------------------------------------------


def _into(target: Any, length: float, solids: Solids | None = None) -> dict[str, Any]:
    """An M3 screw through a bracket 5 mm thick, meant to go into a motor under it."""
    bracket = _block((20, 20, 5), (0, 0, -2.5), holes=[_hole(3.4, 0, 0)])
    more = [] if solids else [piece("motor", target, (0, 0, -10))]
    return _case(
        {"bracket": bracket} | (solids or {}),
        *more,
        fasteners=[screw("sw_1", "M3", length, "motor", through=["bracket"])],
    )


def _through(hole: float, off: float = 0.0, **shape: Any) -> dict[str, Any]:
    """An M3 screw through a plate 4 mm thick, with a nut under it."""
    top = _block((20, 20, 4), (0, 0, -2), holes=[_hole(hole, off, 0)]) | shape
    nut = {"standard": "ISO 4032", "at": mm(4), "flat": [1, 0, 0]}
    return _case({"top": top}, fasteners=[screw("sw_1", "M3", 8, None, through=["top"], nut=nut)])


def _slot(x: float = 0.0, width: float = 3.4) -> dict[str, Any]:
    cut = _block((8, width, 60), (x, 0, 0))
    ends = [_hole(width, x - 4, 0), _hole(width, x + 4, 0)]
    return _through(3.4) | {
        "solids": {"top": _block((20, 20, 4), (0, 0, -2), holes=ends, cuts=[cut])}
    }


def _collar() -> dict[str, Any]:
    """A set screw through the wall of a round collar, 3 mm thick on the axis and more beside it."""
    collar: dict[str, Any] = {"diameter": 10, "length": 10, "holes": [_hole(4, 0, 0)]}
    collar["holes"].append({"diameter": 2.5, "length": 5.5, "at": [3.75, 0, 0], "turn": [0, 90, 0]})
    fastener = screw(
        "hub_1", "M3", 4, "collar", standard="ISO 4029", seat=mm([5, 0, 0]), direction=[-1, 0, 0]
    )
    thread = {"kind": "thread", "a": "hub_1", "b": "collar", "engagement": mm(3)}
    return _case({"collar": collar}, fasteners=[fastener], relations=[thread])


# ---- clearance, nuts, floating ------------------------------------------------------------------


def _room(asked: float) -> dict[str, Any]:
    """A cube 1 mm from an envelope that may be 0.5 mm larger: the room is 0.5 mm or more."""
    clearance = {"kind": "clearance", "a": "one", "b": "two", "at_least": mm(asked)}
    return _case(
        {"one": _block((10, 10, 10)), "side": _block((4, 10, 40), (7, 0, 5.5))},
        piece("two", box(10, 10, 10, 0.5), (0, 0, 11)),
        relations=[clearance | {"poses": ["home"]}],
    )


def _nut_top(at: float) -> dict[str, Any]:
    """A bar that meets the nut only above its least height, or lower, where it surely is."""
    solids = {
        "plate": _block((20, 20, 4), (0, 0, -2), holes=[_hole(3.4, 0, 0)]),
        "bar": _block((4, 20, 4), (4, 0, at - 2)),
    }
    nut = {"standard": "ISO 4032", "at": mm(4), "flat": [1, 0, 0]}
    fastener = screw("sw_1", "M3", 8, None, through=["plate"], nut=nut)
    return _case(solids, fasteners=[fastener])


def _backed_off(held: bool) -> dict[str, Any]:
    told = _through(3.4)
    told["record"]["fasteners"][0]["nut"]["at"] = mm(4.125)
    if held:
        told["record"]["relations"] = [
            {
                "kind": "held",
                "a": "sw_1",
                "b": "top",
                "gap": mm(0.13),
                "reason": "the drawing asks for the nut backed off an eighth",
            }
        ]
    return told


PAN = {"id": "pan", "parent": None, "kind": "turn", "point": mm([0, 0, 0]), "axis": [0, 0, 1]}


def _three_poses() -> dict[str, Any]:
    """A plate that turns under a block standing in its middle: one clash, the same three times."""
    solids = {"disc": {"diameter": 20, "length": 2}, "block": {"diameter": 4, "length": 4}}
    told = _case(solids, joints=[PAN])
    told["record"]["poses"] = [
        {"id": name, "joints": {"pan": deg(turn)}}
        for name, turn in (("home", 0), ("left", 90), ("right", -90))
    ]
    told["record"]["pieces"][0]["moves_with"] = "pan"
    return told


def _two_bodies(part_of: str | None) -> dict[str, Any]:
    """One bought camera drawn as a board and a lens, and one camera on the parts list."""
    solids = {"plate": _block((20, 20, 2), (0, 0, -1))}
    lens = piece("lens", box(4, 4, 4, 0.1), (0, 0, 4), item="camera", part_of=part_of)
    items = [{"item": name, "quantity": count(1)} for name in ("plate", "camera")]
    return _case(
        solids,
        piece("camera", box(10, 10, 2, 0.1), (0, 0, 1)),
        lens,
        parts_list={"format": "physgate.parts_list/1", "items": items},
    )


CUBES: Solids = {name: _block((10, 10, 10), (0, 0, 10 * i)) for i, name in enumerate("abcde")}

TWO_BLOCKS: Solids = {"one": _block((20, 20, 10)), "two": _block((20, 20, 10), (0, 0, 10))}

CASES: dict[str, Any] = {
    "mesh": _mesh(22, 20, 22, 17.5),
    "mesh_with_another_s_tips": _mesh(20, 8, 60, 0.01),
    "mesh_with_no_root": _mesh(22, 12, 22, 0.01),
    "mesh_deeper_than_its_teeth": _mesh(22, 18, 22, 17.5),
    "crush": _crush({"foam": _block((10, 10, 10)), "hard": _block((8, 8, 4), (0, 0, -6.6))}, 0.5),
    "crush_buried": _crush({"foam": _block((10, 10, 10)), "hard": _block((8, 8, 0.4))}, 0.5),
    "crush_steps": _crush(
        {
            "hard": _block((10, 10, 2), (0, 0, -1), plus=[_block((10, 10, 5), (10, 0, 0.5))]),
            "foam": _block((10, 10, 3), (0, 0, 1), plus=[_block((10, 10, 3), (10, 0, 4))]),
        },
        0.5,
    ),
    "pins": _pins(),
    "pins_one_too_wide": _pins(3.06),
    "held": _held(0.4, 0.5),
    "held_across_the_room": _held(500, 600),
    "hole_in_an_envelope": _into(box(20, 20, 10, 0.1), 10),
    "short_of_an_envelope": _into(box(20, 20, 10, 0.1), 5),
    "short_of_its_part": _into(
        None, 5, {"motor": _block((20, 20, 10), (0, 0, -10), holes=[_hole(2.5, 0, 0, -10)])}
    ),
    "close_hole": _through(3.07),
    "close_hole_off_its_play": _through(3.07, off=0.1),
    "hole_the_screw_cannot_pass": _through(2.9),
    "slot": _slot(),
    "slot_too_narrow": _slot(width=2.9),
    "beside_the_plate": _slot() | {"solids": {"top": _block((10, 20, 4), (8, 0, -2))}},
    "at_the_plate_s_edge": _slot() | {"solids": {"top": _block((10, 20, 4), (7.2, 0, -2))}},
    "round_wall": _collar(),
    "island": _case(
        {
            "plate": _block((20, 20, 2), (0, 0, -1)),
            "part": _block((4, 4, 4), (0, 0, 2), plus=[_block((4, 4, 4), (0, 0, 30))]),
        }
    ),
    "two_feet": _case(
        {
            "plate": _block((20, 20, 2), (0, 0, -1)),
            "part": _block((4, 4, 4), (-7, 0, 2), plus=[_block((4, 4, 4), (7, 0, 2))]),
        }
    ),
    "distance_fails": _case(
        {"one": _block((4, 4, 4)), "two": _block((4, 4, 4), (0, 0, 30))}, fails=1
    ),
    "cut_that_adds_its_rounding": _case(TWO_BLOCKS, grows=6e-6),
    "cut_that_adds_more": _case(TWO_BLOCKS, grows=6e-5),
    "deep_in_a_thin_envelope": _case(
        {"rod": {"diameter": 2, "length": 20}}, piece("switch", box(20, 6, 10, 3.0))
    ),
    "shallow_in_a_thin_envelope": _case(
        {"block": _block((20, 6, 10), (0, 4, 0))}, piece("switch", box(20, 6, 10, 3.0))
    ),
    "deep_in_a_round_envelope": _case(
        {"block": _block((20, 6, 10), (0, 7, 0))},
        piece(
            "motor",
            {
                "kind": "envelope",
                "cylinder": {"diameter": mm(12), "length": mm(10)},
                "uncertainty": mm(1),
            },
        ),
    ),
    "nearer_than_it_is_known": _case(
        {"shelf": _block((20, 20, 2), (0, 0, -1)), "wall": _block((2, 20, 20), (-11, 0, 8))},
        piece("sensor", box(20, 10, 10, 0.3), (0, 0, 5.1)),
    ),
    "bound_reached": _case(CUBES, bound=8),
    "bound_not_reached": _case(CUBES, bound=1000),
    "out_by_a_link": _case({"cube": _block((10, 10, 10))}, links={"other": "cube"}),
    "room_kept": _room(0.4),
    "room_may_be_kept": _room(0.8),
    "nut_met_at_its_top": _nut_top(-6.25),
    "nut_met_lower": _nut_top(-5.8),
    "nut_backed_off": _backed_off(held=False),
    "nut_held_backed_off": _backed_off(held=True),
    "three_poses": _three_poses(),
    "two_bodies": _two_bodies("camera"),
    "hair_deep": _case(
        {
            "plate": _block((20, 20, 10), holes=[_hole(5, 0, 0)]),
            "sleeve": {"diameter": 5.0036, "length": 10},
        }
    ),
    "tiny": _case({"one": _block((10, 10, 10))}, piece("dust", box(1e-300, 1e-300, 1e-300))),
}
CASES["out_by_a_link"]["record"]["pieces"].append(piece("other", exact("other"), (0, 0, 10)))


@pytest.fixture(scope="module")
def told(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    env = tool_environment()
    if env is None:
        pytest.skip("PHYSGATE_TOOL_ENVIRONMENT names no provisioned tool environment")
    return run_cases(env, tmp_path_factory.mktemp("said") / "work", CASES)


def _checks(told: dict[str, Any]) -> list[str]:
    return sorted(one["check"] for one in findings(told))


# ---- gears --------------------------------------------------------------------------------------


def test_a_mesh_covers_nothing_where_its_circles_are_not_the_gears_own(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["mesh"]) == []
    wrong = told["mesh_with_another_s_tips"]
    (clash,) = findings(wrong, "clash")
    area = 2 * 100 * math.acos(8 / 20) - 4 * math.sqrt(400 - 64)
    assert clash["numbers"]["shared"]["value"] == pytest.approx(5 * area, rel=1e-3)
    assert any("tip diameter of 60 mm" in one["text"] for one in findings(wrong, "relation"))


@pytest.mark.parametrize("name", ["mesh_with_no_root", "mesh_deeper_than_its_teeth"])
def test_a_mesh_covers_nothing_where_a_tip_would_reach_past_the_other_s_root(
    told: dict[str, dict[str, Any]], name: str
) -> None:
    assert _checks(told[name]).count("clash") == 1
    assert any("root" in one["text"] for one in findings(told[name], "relation"))


# ---- foam and pins ------------------------------------------------------------------------------


def test_foam_covers_only_its_crushed_face_and_nothing_buried_in_it(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["crush"]) == []
    buried = told["crush_buried"]
    (clash,) = findings(buried, "clash")
    assert clash["numbers"]["shared"]["value"] == pytest.approx(8 * 8 * 0.4, abs=0.1)
    (over,) = findings(buried, "relation")
    assert over["numbers"]["measured"] == {"value": pytest.approx(5.2, abs=1e-2), "unit": "mm"}


def test_foam_on_two_heights_is_measured_from_each_height(told: dict[str, dict[str, Any]]) -> None:
    assert findings(told["crush_steps"]) == []


def test_every_pin_of_one_part_is_held_to_the_stated_fit(told: dict[str, dict[str, Any]]) -> None:
    assert findings(told["pins"]) == []
    wide = told["pins_one_too_wide"]
    (over,) = findings(wide, "relation")
    assert over["numbers"]["measured"] == {"value": pytest.approx(0.06, abs=1e-4), "unit": "mm"}
    (clash,) = findings(wide, "clash")
    ring = math.pi * (1.53**2 - 1.5**2) * 6
    assert clash["numbers"]["shared"]["value"] == pytest.approx(ring, abs=1e-2)


# ---- what is held -------------------------------------------------------------------------------


def test_a_hold_reaches_no_further_than_the_check_lets_it(told: dict[str, dict[str, Any]]) -> None:
    assert findings(told["held"]) == []
    far = told["held_across_the_room"]
    assert [one["about"][0] for one in findings(far, "floating")] == ["lid"]
    (over,) = findings(far, "relation")
    assert "600 mm" in over["text"] and "5 mm" in over["text"]


def test_what_a_relation_covers_is_listed_with_its_amount_and_its_reason(
    told: dict[str, dict[str, Any]],
) -> None:
    (held,) = told["held"]["report"]["covered"]
    assert held["relation"] == "hold of lid and plate" and held["reason"] == "a strap"
    assert held["amount"] == {"value": pytest.approx(0.4), "unit": "mm"}
    (mesh,) = told["mesh"]["report"]["covered"]
    assert mesh["amount"]["unit"] == "mm**3" and mesh["amount"]["value"] > 1
    text = told["held"]["text"]
    assert "hold of lid and plate" in text and "a strap" in text and "0.4 mm" in text
    assert told["held_across_the_room"]["report"]["covered"] == []
    # One entry for one fit, whatever the pins.
    assert len(told["pins"]["report"]["covered"]) == 1


def test_a_nut_backed_off_on_purpose_can_be_stated(told: dict[str, dict[str, Any]]) -> None:
    (loose,) = findings(told["nut_backed_off"])
    assert loose["check"] == "floating" and loose["about"][0] == "sw_1 nut"
    assert findings(told["nut_held_backed_off"]) == []
    assert len(told["nut_held_backed_off"]["report"]["covered"]) == 1


# ---- screws -------------------------------------------------------------------------------------


def test_a_screw_s_hole_in_an_envelope_is_said_to_be_not_decided(
    told: dict[str, dict[str, Any]],
) -> None:
    (look,) = findings(told["hole_in_an_envelope"])
    assert look["check"] == "not decided" and look["about"] == ["sw_1", "motor"]
    assert "holes" in look["text"]


@pytest.mark.parametrize("name", ["short_of_an_envelope", "short_of_its_part"])
def test_a_screw_that_ends_before_the_part_it_goes_into_is_found(
    told: dict[str, dict[str, Any]], name: str
) -> None:
    (short,) = findings(told[name], "hole")
    assert "does not reach" in short["text"] and short["about"] == ["sw_1", "motor"]


def test_a_hole_below_the_finest_clearance_that_the_screw_passes_is_a_note_with_its_play(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["close_hole"]) == []
    (note,) = told["close_hole"]["report"]["notes"]
    assert note["numbers"]["play"] == {"value": pytest.approx(0.07), "unit": "mm"}
    assert "3.07 mm" in note["text"] and "0.07 mm" in note["text"] and "ISO 273" in note["text"]
    assert note["text"] in told["close_hole"]["text"]


def test_a_hole_the_screw_cannot_pass_or_whose_play_is_used_up_is_a_fault(
    told: dict[str, dict[str, Any]],
) -> None:
    (narrow,) = findings(told["hole_the_screw_cannot_pass"], "hole")
    assert "cannot pass" in narrow["text"] and "2.90 mm" in narrow["text"]
    (off,) = findings(told["close_hole_off_its_play"], "hole")
    assert off["numbers"]["off"]["value"] == pytest.approx(0.1, abs=1e-6)


def test_a_slot_the_screw_clears_is_a_note_and_one_it_does_not_is_a_fault(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["slot"]) == []
    (note,) = told["slot"]["report"]["notes"]
    assert "not one round hole" in note["text"]
    assert note["numbers"]["room"] == {"value": pytest.approx(0.2, abs=1e-6), "unit": "mm"}
    assert "hole" in _checks(told["slot_too_narrow"])
    # A plate that ends beside the screw is no opening at all, however near its edge comes.
    for name in ("beside_the_plate", "at_the_plate_s_edge"):
        (none,) = findings(told[name], "hole")
        assert "no hole" in none["text"], name


def test_a_thread_in_a_round_wall_is_measured_where_the_wall_is_thinnest(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["round_wall"]) == []


# ---- pieces, envelopes and the kernel -----------------------------------------------------------


def test_a_solid_of_a_piece_that_is_far_from_everything_is_floating(
    told: dict[str, dict[str, Any]],
) -> None:
    (alone,) = findings(told["island"])
    assert alone["check"] == "floating" and alone["about"][0] == "part"
    assert "2 solids" in alone["text"]
    assert findings(told["two_feet"]) == []


def test_a_distance_that_fails_is_not_decided_and_the_piece_does_not_vanish(
    told: dict[str, dict[str, Any]],
) -> None:
    looks = findings(told["distance_fails"], "not decided")
    assert {"one", "two"} <= {one["about"][0] for one in looks if "touches" in one["text"]}


def test_an_overlap_deeper_than_the_envelope_s_uncertainty_is_a_clash(
    told: dict[str, dict[str, Any]],
) -> None:
    (clash,) = findings(told["deep_in_a_thin_envelope"], "clash")
    # The rod's far side is 4 mm from the nearest face of the box.
    assert clash["numbers"]["depth"] == {"value": pytest.approx(4, abs=1e-3), "unit": "mm"}
    (look,) = findings(told["shallow_in_a_thin_envelope"])
    assert look["check"] == "not decided"
    assert look["numbers"]["depth"]["value"] == pytest.approx(2, abs=1e-3)
    (round_,) = findings(told["deep_in_a_round_envelope"])
    assert round_["check"] == "clash"
    assert round_["numbers"]["depth"]["value"] == pytest.approx(2, abs=1e-3)


def test_an_envelope_nearer_to_something_than_it_is_known_is_a_note(
    told: dict[str, dict[str, Any]],
) -> None:
    (note,) = told["nearer_than_it_is_known"]["report"]["notes"]
    assert set(note["about"]) == {"shelf", "sensor"} and "0.3 mm" in note["text"]


def test_a_check_that_reaches_its_bound_says_what_it_did_not_reach(
    told: dict[str, dict[str, Any]],
) -> None:
    cut = told["bound_reached"]
    assert cut["report"]["state"] == "checked in part"
    assert cut["report"]["not_reached"] and "Not finished" in cut["text"]
    assert any("8 measurements" in one["text"] for one in findings(cut, "not decided"))
    assert cut["report"]["measured"] == {"value": 8, "unit": "1"}
    whole = told["bound_not_reached"]
    assert whole["report"]["state"] == "checked" and whole["report"]["not_reached"] == []
    assert findings(whole) == [] and "Not finished" not in whole["text"]


def test_a_shape_s_file_that_is_a_link_out_of_the_run_is_not_read(
    told: dict[str, dict[str, Any]],
) -> None:
    (gone,) = findings(told["out_by_a_link"], "freshness")
    assert gone["about"][0] == "other" and "nothing about other was checked" in gone["text"]


def test_a_side_too_small_to_draw_is_refused_when_it_is_read(
    told: dict[str, dict[str, Any]],
) -> None:
    assert "piece dust" in told["tiny"]["report"]["refused"]


def test_room_is_counted_from_where_an_envelope_may_reach(told: dict[str, dict[str, Any]]) -> None:
    assert findings(told["room_kept"]) == []
    (look,) = findings(told["room_may_be_kept"])
    assert look["check"] == "not decided"


def test_what_meets_a_nut_only_above_its_least_height_is_not_decided(
    told: dict[str, dict[str, Any]],
) -> None:
    assert pair(told["nut_met_at_its_top"], "bar", "sw_1 nut")["result"] == "not decided"
    assert pair(told["nut_met_lower"], "bar", "sw_1 nut")["result"] == "clash"


def test_one_clash_in_many_poses_is_one_finding(told: dict[str, dict[str, Any]]) -> None:
    (clash,) = findings(told["three_poses"])
    assert clash["check"] == "clash" and clash["poses"] == ["home", "left", "right"]


def test_two_bodies_of_one_part_count_once(told: dict[str, dict[str, Any]]) -> None:
    assert findings(told["two_bodies"]) == []


def test_an_overlap_thinner_than_anything_is_made_is_touching(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["hair_deep"]) == []
    found = pair(told["hair_deep"], "plate", "sleeve")
    assert found["result"] == "touching" and found["shared"]["value"] > 0.02
    # It is a rule of the check's own, so what it lets go is said each time, with its measure.
    (note,) = told["hair_deep"]["report"]["notes"]
    assert note["about"] == ["plate", "sleeve"] and "thick on average" in note["text"]
    assert note["numbers"]["shared"] == found["shared"]
    assert 0 < note["numbers"]["thickness"]["value"] <= 0.005


def test_a_cut_that_takes_nothing_and_adds_its_rounding_has_missed_nothing(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["cut_that_adds_its_rounding"]) == []
    looks = findings(told["cut_that_adds_more"])
    assert {look["check"] for look in looks} == {"not decided"}
    assert any("one way and" in look["text"] for look in looks)
