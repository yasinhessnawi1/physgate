"""What collides, what floats and what has too little room, measured by the exact CAD kernel.

The first cases are a real pan-tilt design's four faults as small shapes: two M2 screw heads
under the edge of a shim and reaching the next one, an M3 head standing in a switch, and an M3
head a tenth of a millimetre into a washer. Each is there again with the parts 0.2 mm clear, and
must then have no finding at all.

``PHYSGATE_TOOL_ENVIRONMENT`` names the provisioned environment whose kernel is used
(``toolenv/provision.py``); the helpers are this checkout's.
"""

from __future__ import annotations

import math
from typing import Any

import pytest
from assembly_cases import case, findings, lone, pair, run_cases, tool_environment
from assembly_records import box, count, deg, exact, mm, piece, record, screw

pytestmark = pytest.mark.integration

CLEAR = 0.2


def _segment(radius: float, depth: float) -> float:
    """The area a straight edge cuts off a circle, ``depth`` into it."""
    left = radius - depth
    return radius**2 * math.acos(left / radius) - left * math.sqrt(radius**2 - left**2)


def _lens(one: float, other: float, apart: float) -> float:
    """The area two circles share."""
    a = one**2 * math.acos((apart**2 + one**2 - other**2) / (2 * apart * one))
    b = other**2 * math.acos((apart**2 + other**2 - one**2) / (2 * apart * other))
    sides = (one + other - apart) * (apart + one - other) * (apart - one + other)
    return a + b - math.sqrt(sides * (apart + one + other)) / 2


def _held(name: str, size: str, length: float, x: float, y: float, **more: Any) -> dict[str, Any]:
    """A screw through ``plate`` (3 mm thick, its top at zero) with a nut under it."""
    nut = {"standard": "ISO 4032", "at": mm(3), "flat": None}
    return screw(name, size, length, None, seat=mm([x, y, 0]), through=["plate"], nut=nut, **more)


def _plate(*holes: tuple[float, float, float]) -> dict[str, Any]:
    """A plate 60 by 40 by 3 mm under z = 0, with a round hole at each x, y of a diameter."""
    cut = [{"diameter": d, "length": 10, "at": [x, y, -1.5]} for x, y, d in holes]
    return {"size": [60, 40, 3], "at": [0, 0, -1.5], "holes": cut}


SHIM_DEPTH = 0.84


def _shims(clear: float) -> dict[str, Any]:
    # Each shim is 1.5 mm thick, and the M2 head 2.0 mm high: it passes the first, enters the next.
    edge = 1.9 - SHIM_DEPTH + clear
    shim = {"size": [10, 30, 1.5], "at": [edge + 5, 0, 0.75]}
    pieces = [
        piece("plate", exact("plate")),
        piece("rail_shim_1", exact("shim"), item="rail_shim", quantity=count(2)),
        piece("rail_shim_2", exact("shim"), (0, 0, 1.5), item="rail_shim", quantity=count(2)),
    ]
    screws = [_held("sw_1", "M2", 8, 0, -5), _held("sw_2", "M2", 8, 0, 5)]
    solids = {"plate": _plate((0, -5, 2.4), (0, 5, 2.4)), "shim": shim}
    return case(record(pieces=pieces, fasteners=screws), solids)


SWITCH_EDGE = 0.6


def _switch(room: float, uncertainty: float) -> dict[str, Any]:
    # The M3 head is 3.0 mm high; the switch hangs ``room`` above the plate, beside a post.
    pieces = [
        piece("plate", exact("plate")),
        piece(
            "pan_switch",
            box(6, 20, 10, uncertainty),
            (2.75 - SWITCH_EDGE + 3, 0, room + 5),
        ),
    ]
    solids = {"plate": _plate((0, 0, 3.4))}
    solids["plate"]["plus"] = [
        {"size": [4, 20, 20], "at": [2.75 - SWITCH_EDGE + 6 + 2, 0, 10]},
    ]
    return case(record(pieces=pieces, fasteners=[_held("pp_1", "M3", 8, 0, 0)]), solids)


def _washer(deep: float) -> dict[str, Any]:
    pieces = [piece("plate", exact("plate")), piece("d_washer", exact("washer"))]
    washer = {"diameter": 20, "length": 1.5, "at": [-12.75 + deep, 0, 0.75]}
    solids = {"plate": _plate((0, 0, 3.4)), "washer": washer}
    return case(record(pieces=pieces, fasteners=[_held("ts_1", "M3", 8, 0, 0)]), solids)


def _blocks(*pieces: Any, sizes: dict[str, Any], **more: Any) -> dict[str, Any]:
    parts = {key: more.pop(key) for key in ("parts_list", "files", "blind") if key in more}
    return case(record(pieces=list(pieces), **more), sizes, **parts)


CUBE = {"size": [10, 10, 10]}
PAN = {"id": "pan", "parent": None, "kind": "turn", "point": mm([0, 0, 0]), "axis": [0, 0, 1]}
TILT = {"id": "tilt", "parent": "pan", "kind": "turn", "point": mm([5, 0, 0]), "axis": [0, 1, 0]}
LIFT = {"id": "lift", "parent": None, "kind": "slide", "point": mm([0, 0, 0]), "axis": [0, 0, 2]}


def _arm(wanted: float) -> dict[str, Any]:
    # An arm 20 mm long about the origin, and a post its corner meets when it is turned to 45 deg.
    return _blocks(
        piece("base", exact("base"), (0, 0, -5)),
        piece("arm", exact("arm"), moves_with="pan"),
        piece("post", exact("post"), (12, 12, 0)),
        sizes={
            "base": {"size": [40, 40, 4], "at": [0, 0, 2]},
            "post": {"size": [4, 4, 2]},
            "arm": {"size": [20, 2, 2], "at": [10, 0, 0]},
        },
        joints=[PAN],
        poses=[
            {"id": "home", "joints": {}},
            {"id": "part_way", "joints": {"pan": deg(20)}},
            {"id": "turned", "joints": {"pan": deg(45)}},
        ],
        relations=[
            {
                "kind": "clearance",
                "a": "arm",
                "b": "post",
                "at_least": mm(wanted),
                "poses": ["home", "part_way"],
            }
        ],
    )


def _lid_on_base(*lost: str) -> dict[str, Any]:
    """A lid screwed into its base, and a foot said to be crushed by it, less files ``lost``."""
    hole = {"diameter": 3.4, "length": 60, "at": [0, 0, 0]}
    solids = {
        "lid": {"size": [40, 20, 3], "at": [0, 0, 1.5], "holes": [hole]},
        "base": {"size": [40, 20, 10], "at": [0, 0, -5], "holes": [hole | {"diameter": 2.5}]},
        "foot": {"size": [40, 20, 2], "at": [0, 0, -11]},
    }
    given = record(
        pieces=[piece(name, exact(name)) for name in solids],
        fasteners=[screw("sw_1", "M3", 8, "base", through=["lid"], seat=mm([0, 0, 3]))],
        relations=[
            {"kind": "thread", "a": "sw_1", "b": "base", "engagement": mm(5)},
            {
                "kind": "crush",
                "a": "foot",
                "b": "lid",
                "depth": mm(0.1),
                "direction": [0, 0, 1],
                "reason": "a soft foot",
            },
        ],
    )
    return case(given, {name: solid for name, solid in solids.items() if name not in lost})


CASES: dict[str, Any] = {
    "lid_on_base": _lid_on_base(),
    "base_lost": _lid_on_base("base"),
    "foot_lost": _lid_on_base("foot"),
    "shims": _shims(0),
    "shims_clear": _shims(SHIM_DEPTH + CLEAR),
    "switch": _switch(2.0, 0.3),
    "switch_rough": _switch(2.0, 1.2),
    "switch_clear": _switch(3.0 + CLEAR, 0.1),
    "washer": _washer(0.1),
    "washer_clear": _washer(0.1 - CLEAR),
    "apart": _blocks(
        piece("one", exact("cube")),
        piece("two", exact("cube"), (0, 0, 10.04)),
        piece("three", exact("cube"), (0, 0, 20.1)),
        sizes={"cube": CUBE},
    ),
    "inside": _blocks(
        piece("one", exact("cube")), piece("two", box(2, 2, 2)), sizes={"cube": CUBE}
    ),
    "turned": _blocks(
        # Rx @ Ry @ Rz: turned about its own z first, the long side ends along z, not y.
        piece("one", exact("bar"), rotation=deg([90, 0, 90])),
        piece("two", exact("cube"), (0, 0, 20)),
        sizes={"bar": {"size": [30, 2, 2]}, "cube": CUBE},
    ),
    "arm": _arm(3.0),
    "arm_wanting_more": _arm(5.0),
    "two_joints": _blocks(
        piece("one", exact("cube")),
        piece("two", exact("tip"), moves_with="tilt"),
        sizes={"cube": CUBE, "tip": {"size": [2, 2, 2], "at": [6, 0, 0]}},
        joints=[PAN, TILT],
        poses=[
            {"id": "home", "joints": {}},
            # About y through (5, 0, 0), then about z: the tip goes under, then round, and
            # meets no more than in the first pose, where it stands on the cube's side.
            {"id": "both", "joints": {"pan": deg(90), "tilt": deg(-180)}},
        ],
    ),
    "lifted": _blocks(
        piece("one", exact("cube")),
        piece("two", exact("cube"), (0, 0, 10), moves_with="lift"),
        sizes={"cube": CUBE},
        joints=[LIFT],
        poses=[{"id": "home", "joints": {}}, {"id": "up", "joints": {"lift": mm(3)}}],
    ),
    "rough_room": _blocks(
        piece("one", exact("cube")),
        piece("two", box(10, 10, 10, 0.5), (0, 0, 11)),
        piece("side", exact("side"), (7, 0, 5.5)),
        sizes={"cube": CUBE, "side": {"size": [4, 10, 40]}},
        relations=[
            {"kind": "clearance", "a": "one", "b": "two", "at_least": mm(1.3), "poses": ["home"]}
        ],
    ),
    "rough_float": _blocks(
        piece("one", exact("cube")),
        piece("two", box(10, 10, 10, 0.5), (0, 0, 10.4)),
        piece("side", exact("cube"), (10, 0, 0)),
        sizes={"cube": CUBE},
    ),
    "screw_off_its_part": _blocks(
        piece("plate", exact("plate")),
        sizes={"plate": _plate((0, 0, 3.4))},
        fasteners=[
            # No longer than its nut needs, or its length is a finding of its own.
            _held("s_1", "M3", 10, 0, 0)
            | {
                "seat": mm([0, 0, 1]),
                "nut": {"standard": "ISO 4032", "at": mm(4), "flat": None},
            },
        ],
    ),
    "stale": _blocks(
        piece("one", exact("cube", "sha256:" + "1" * 64)),
        piece("two", exact("cube", "sha256:" + "1" * 64), (0, 0, 10)),
        piece("gone", exact("nothing"), (0, 0, 20)),
        piece("spoilt", exact("spoilt"), (0, 0, 30)),
        sizes={"cube": CUBE},
        files={"exports/spoilt.step": "ISO-10303-21; no more"},
    ),
    "by_digest": _blocks(
        piece("ball", exact("ball")),
        piece("kept", {"kind": "exact", "file": "exports/ball.step", "sha256": "0" * 64}),
        piece("lost", {"kind": "exact", "file": "exports/ball.step", "sha256": "1" * 64}),
        sizes={"ball": {"ball": 6}},
    ),
    "blind_kernel": _blocks(
        piece("one", exact("cube")),
        piece("two", exact("cube"), (0, 0, 9)),
        sizes={"cube": CUBE},
        blind=1,
    ),
    "counts": _blocks(
        piece("one", exact("cube"), item="cube", quantity=count(3)),
        piece("two", exact("cube"), (0, 0, 10), item="cube", quantity=count(3)),
        piece("plate", exact("plate"), (0, 0, -5)),
        sizes={"cube": CUBE, "plate": _plate((20, 0, 3.4))},
        fasteners=[_held("s_1", "M3", 8, 20, 0) | {"seat": mm([20, 0, -5])}],
        parts_list={
            "format": "physgate.parts_list/1",
            "items": [
                {"item": "cube", "quantity": count(2)},
                {"item": "ISO 4762 M3 x 8", "quantity": count(1)},
                {"item": "ISO 4032 M3", "quantity": count(4)},
                {"item": "spring", "quantity": count(1)},
            ],
        },
    ),
}


@pytest.fixture(scope="module")
def told(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    env = tool_environment()
    if env is None:
        pytest.skip("PHYSGATE_TOOL_ENVIRONMENT names no provisioned tool environment")
    return run_cases(env, tmp_path_factory.mktemp("fit") / "work", CASES)


# ---- the four faults, and each 0.2 mm clear ---------------------------------------------------


def test_a_screw_s_head_is_found_in_both_shims_though_no_one_drew_it(
    told: dict[str, dict[str, Any]],
) -> None:
    area = _segment(1.9, SHIM_DEPTH)
    clashes = findings(told["shims"])
    assert {tuple(one["about"]) for one in clashes} == {
        (f"rail_shim_{shim}", f"sw_{head} head") for shim in (1, 2) for head in (1, 2)
    }
    assert {one["check"] for one in clashes} == {"clash"}
    for one in clashes:
        height = 1.5 if one["about"][0] == "rail_shim_1" else 0.5
        shared = one["numbers"]["shared"]
        assert shared == {"value": pytest.approx(area * height, abs=1e-3), "unit": "mm**3"}
    volumes = sorted(one["numbers"]["shared"]["value"] for one in clashes)
    # The smaller two are under the 1 mm3 a coarser check would ask for.
    assert volumes[0] == pytest.approx(0.9, abs=0.05) and volumes[-1] == pytest.approx(2.8, abs=0.1)


def test_a_head_standing_in_a_switch_is_a_clash_where_the_switch_is_known_well_enough(
    told: dict[str, dict[str, Any]],
) -> None:
    clash = lone(findings(told["switch"]))
    assert clash["check"] == "clash" and set(clash["about"]) == {"pan_switch", "pp_1 head"}
    expected = _segment(2.75, SWITCH_EDGE) * 1.0
    assert clash["numbers"]["shared"]["value"] == pytest.approx(expected, abs=1e-3)
    assert expected == pytest.approx(1.4, abs=0.05)


def test_the_same_head_is_not_decided_where_the_switch_may_be_out_by_more(
    told: dict[str, dict[str, Any]],
) -> None:
    look = lone(findings(told["switch_rough"]))
    assert look["check"] == "not decided" and "1.2 mm" in look["text"]
    assert pair(told["switch_rough"], "pan_switch", "pp_1 head")["result"] == "not decided"


def test_a_head_a_tenth_of_a_millimetre_into_a_washer_is_a_clash(
    told: dict[str, dict[str, Any]],
) -> None:
    clash = lone(findings(told["washer"]))
    assert clash["check"] == "clash" and set(clash["about"]) == {"d_washer", "ts_1 head"}
    expected = _lens(10, 2.75, 12.65) * 1.5
    assert 0.02 < expected < 1.0
    assert clash["numbers"]["shared"]["value"] == pytest.approx(expected, abs=1e-3)


@pytest.mark.parametrize(
    ("name", "a", "b", "gap"),
    [
        ("shims_clear", "rail_shim_1", "sw_1 head", CLEAR),
        ("shims_clear", "rail_shim_2", "sw_2 head", CLEAR),
        ("switch_clear", "pan_switch", "pp_1 head", CLEAR),
        ("washer_clear", "d_washer", "ts_1 head", 0.1),
    ],
)
def test_the_same_parts_moved_0_2_mm_clear_have_no_finding_and_their_gap_is_a_number(
    told: dict[str, dict[str, Any]], name: str, a: str, b: str, gap: float
) -> None:
    assert findings(told[name]) == []
    found = pair(told[name], a, b)
    assert found["result"] == "gap"
    assert found["gap"] == {"value": pytest.approx(gap, abs=1e-3), "unit": "mm"}


# ---- the four results --------------------------------------------------------------------------


def test_a_hair_apart_is_touching_and_a_tenth_of_a_millimetre_is_a_gap_and_the_smallest(
    told: dict[str, dict[str, Any]],
) -> None:
    assert pair(told["apart"], "one", "two")["result"] == "touching"
    assert pair(told["apart"], "two", "three")["result"] == "gap"
    smallest = told["apart"]["report"]["smallest_gap"]
    assert smallest["between"] == ["two", "three"]
    assert smallest["gap"] == {"value": pytest.approx(0.06, abs=1e-6), "unit": "mm"}
    assert "0.06 mm" in told["apart"]["text"]


def test_a_piece_wholly_inside_another_is_a_clash_and_not_a_gap(
    told: dict[str, dict[str, Any]],
) -> None:
    clash = lone(findings(told["inside"]))
    assert clash["check"] == "clash" and clash["numbers"]["shared"]["value"] == pytest.approx(8)


def test_a_piece_is_turned_about_its_own_axes_in_the_guide_s_order(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["turned"]) == []
    assert pair(told["turned"], "one", "two")["result"] == "touching"


# ---- poses, floating, clearance ------------------------------------------------------------------


def test_a_clash_in_one_pose_is_found_and_names_that_pose_alone(
    told: dict[str, dict[str, Any]],
) -> None:
    clash = lone(findings(told["arm"], "clash"))
    assert clash["poses"] == ["turned"] and set(clash["about"]) == {"arm", "post"}


def test_a_chain_of_two_joints_carries_a_piece_through_both(
    told: dict[str, dict[str, Any]],
) -> None:
    found = told["two_joints"]["report"]["pairs"]
    by_pose = {one["poses"][0]: one for one in found}
    assert by_pose["home"]["result"] == "touching"
    # Turned half round about (5, 0, 0) the tip lies inside the cube's side, and stays inside.
    assert by_pose["both"]["result"] == "clash"
    assert by_pose["both"]["shared"]["value"] == pytest.approx(8, abs=1e-3)
    clash = lone(findings(told["two_joints"]))
    assert clash["numbers"]["around"]["value"] == pytest.approx([0, 4, 0], abs=1e-2)


def test_a_piece_that_touches_nothing_is_floating_in_the_pose_where_it_does(
    told: dict[str, dict[str, Any]],
) -> None:
    lifted = findings(told["lifted"])
    assert {tuple(one["about"]) for one in lifted} == {("one", "two"), ("two", "one")}
    for one in lifted:
        assert one["check"] == "floating" and one["poses"] == ["up"]
        assert one["numbers"]["gap"] == {"value": pytest.approx(3), "unit": "mm"}


def test_a_piece_apart_by_less_than_an_envelope_may_be_out_is_not_called_floating(
    told: dict[str, dict[str, Any]],
) -> None:
    look = lone(findings(told["rough_float"]))
    assert look["check"] == "not decided" and look["about"][0] == "two"


def test_a_screw_whose_head_rests_on_nothing_is_floating_though_its_shank_is_in_the_hole(
    told: dict[str, dict[str, Any]],
) -> None:
    found = lone(findings(told["screw_off_its_part"]))
    assert found["check"] == "floating" and found["about"] == ["s_1 head", "plate"]
    assert found["numbers"]["gap"]["value"] == pytest.approx(1)


def test_a_stated_distance_is_held_in_the_poses_it_is_stated_for(
    told: dict[str, dict[str, Any]],
) -> None:
    assert findings(told["arm"], "clearance") == []
    found = lone(findings(told["arm_wanting_more"], "clearance"))
    # The post's near corner (14, 10) from the arm's edge, 1 mm off its middle, at 20 degrees.
    room = 10 * math.cos(math.radians(20)) - 14 * math.sin(math.radians(20)) - 1
    assert found["poses"] == ["part_way"] and found["numbers"]["at_least"] == mm(5.0)
    assert found["numbers"]["gap"] == {"value": pytest.approx(room, abs=1e-3), "unit": "mm"}


def test_a_distance_an_envelope_may_or_may_not_keep_is_not_decided(
    told: dict[str, dict[str, Any]],
) -> None:
    look = lone(findings(told["rough_room"]))
    assert look["check"] == "not decided" and set(look["about"]) == {"one", "two"}
    assert look["numbers"]["gap"]["value"] == pytest.approx(1)


# ---- files and counts --------------------------------------------------------------------------


def test_a_file_that_changed_is_named_once_and_a_missing_or_spoilt_one_for_its_piece(
    told: dict[str, dict[str, Any]],
) -> None:
    found = findings(told["stale"], "freshness")
    assert [one["about"][0] for one in found].count("exports/cube.step") == 1
    assert {one["about"][0] for one in found} == {"exports/cube.step", "gone", "spoilt"}


def test_a_relation_with_a_piece_that_was_not_read_is_not_said_to_be_unneeded(
    told: dict[str, dict[str, Any]],
) -> None:
    def unneeded(name: str) -> list[set[str]]:
        return [set(one["about"]) for one in findings(told[name]) if "not needed" in one["text"]]

    # The foot touches the base and is far from the lid: that crush is needed in no pose.
    assert unneeded("lid_on_base") == [{"foot", "lid"}]
    # Without the base's file nothing was measured of its thread, and the file is the finding.
    assert unneeded("base_lost") == [{"foot", "lid"}]
    assert lone(findings(told["base_lost"], "freshness"))["about"][0] == "base"
    assert unneeded("foot_lost") == []
    assert lone(findings(told["foot_lost"], "freshness"))["about"][0] == "foot"


def test_the_report_names_each_file_it_read_by_its_digest(
    told: dict[str, dict[str, Any]],
) -> None:
    """So that whoever reads the report can tell which design it is about."""
    (ball,) = told["by_digest"]["report"]["files"]
    assert ball["file"] == "exports/ball.step"
    lost = lone(findings(told["by_digest"], "freshness"))
    assert f"the file is {ball['sha256']}." in lost["text"]
    # What could not be read is not named: nothing is said of its shape.
    assert [one["file"] for one in told["stale"]["report"]["files"]] == ["exports/cube.step"]


def test_a_shape_that_gets_no_geometry_hash_is_held_by_its_file_s_digest(
    told: dict[str, dict[str, Any]],
) -> None:
    look = lone(
        [one for one in findings(told["by_digest"], "not decided") if "SPHERE" in one["text"]]
    )
    assert "sha256" in look["text"]
    # One of the two pieces names the file's own digest, the other another.
    changed = lone(findings(told["by_digest"], "freshness"))
    assert "1" * 64 in changed["text"]


def test_an_overlap_the_kernel_misses_is_not_decided_and_never_room(
    told: dict[str, dict[str, Any]],
) -> None:
    looks = findings(told["blind_kernel"])
    assert {look["check"] for look in looks} == {"not decided"}
    assert "one and two could not be measured" in " ".join(look["text"] for look in looks)
    # Nor is either piece said to touch the other, or to float.
    assert {look["about"][0] for look in looks if "touches" in look["text"]} == {"one", "two"}
    assert pair(told["blind_kernel"], "one", "two")["gap"] is None


def test_each_count_that_does_not_agree_is_a_finding_and_one_that_does_is_none(
    told: dict[str, dict[str, Any]],
) -> None:
    found = findings(told["counts"], "completeness")
    assert sorted(one["about"][0] for one in found) == ["ISO 4032 M3", "cube", "plate", "spring"]
    assert told["counts"]["report"]["parts_list"] == "compared"
    assert "not compared" in told["shims"]["report"]["parts_list"]


# ---- the report --------------------------------------------------------------------------------


def test_every_report_says_what_it_does_not_cover_and_that_it_only_advises(
    told: dict[str, dict[str, Any]],
) -> None:
    for name, one in told.items():
        report, text = one["report"], one["text"]
        assert report["state"] == "checked", name
        assert len(report["not_covered"]) >= 7
        assert all(line in text for line in report["not_covered"]), name
        assert "advises only" in text
        assert all(finding["text"] in text for finding in report["findings"])
        assert {p["result"] for p in report["pairs"]} <= {"clash", "touching", "gap", "not decided"}
        for number, value, unit in (("shared_volume", 0.02, "mm**3"), ("touching", 0.05, "mm")):
            printed = report["tolerances"][number]
            assert (printed["value"], printed["unit"]) == (value, unit)
        for number, printed in report["tolerances"].items():
            assert f"- {number}, {printed['value']:g}" in text and printed["decides"] in text
