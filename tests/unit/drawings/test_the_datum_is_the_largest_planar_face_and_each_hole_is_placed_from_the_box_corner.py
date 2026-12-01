"""The datum is the largest planar face, and each hole is placed from the box's corner.

What the kernel's script printed for a part's STEP file read back is turned into the record's
datum and holes by rules that need no kernel. The rows here read the committed answers for four
real parts (``feature_parts``) and hold the rules one at a time: which face wins when two are
equal, which corner positions are measured from, that a part with nothing symmetric about it
comes out neither mirrored nor with its directions swapped, a blind hole against a through one,
the parts no drawing is made from, and that the same answer gives the same bytes.
"""

from __future__ import annotations

import copy
import json
import math
import random
import re
from typing import Any

import pytest
from drawing_helpers import PLATE_HASH, stand_in_tree
from feature_helpers import PARTS, features, told
from feature_part_scripts import OFFSET_PLATE_HOLES
from layout_2_helpers import ADDED

from physgate.build.drawings.check_features import (
    CORNER_RULE,
    ORDER_RULE,
    STEPPED,
    TIE_RULE,
    FeaturesError,
    derive,
    features_file,
    largest_plane,
    parse_features,
    refusal,
)
from physgate.build.drawings.features import (
    FEATURES,
    MARKER,
    datum_and_holes,
    found_holes,
    measure,
    not_dimensioned,
    text,
)
from physgate.build.drawings.kernel import KernelError
from physgate.build.drawings.record import DATUM_RULE

LOWER = {"area_mm2": 6567.83, "normal": [0.0, 0.0, -1.0], "centre_mm": [0.0, 0.0, -1.5]}
UPPER = {"area_mm2": 6567.83, "normal": [0.0, 0.0, 1.0], "centre_mm": [0.0, 0.0, 1.5]}


def _plane(area: float, normal: list[float], centre: list[float]) -> dict[str, Any]:
    return {"area_mm2": area, "normal": normal, "centre_mm": centre}


def _area(plane: Any) -> float:
    return float(plane.area_mm2)


def _only(planes: list[dict[str, Any]]) -> Any:
    def edit(data: dict[str, Any]) -> None:
        data["planes"] = planes
        data["cylinders"] = []

    return edit


# --- the datum and the tie rule ---------------------------------------------------------------


def test_the_plate_s_two_largest_faces_are_equal_and_the_lower_one_is_the_datum() -> None:
    plate = features("plate")
    assert plate.geometry_hash == PLATE_HASH
    largest = sorted(plate.planes, key=lambda p: -p.area_mm2)[:2]
    assert largest[0].area_mm2 == largest[1].area_mm2
    assert sorted(p.normal for p in largest) == [(0.0, 0.0, -1.0), (0.0, 0.0, 1.0)]

    datum, _holes = datum_and_holes(plate)
    assert datum.face.normal.value == (0.0, 0.0, -1.0)
    assert datum.face.centre.value[2] == -1.5
    assert datum.letter == "A" and datum.chosen_by == DATUM_RULE
    assert datum.tie_break == TIE_RULE
    assert "lowest along z" in TIE_RULE and "then along y, then along x" in TIE_RULE


def test_the_plate_s_datum_and_holes_are_the_ones_the_layout_s_sample_was_written_with() -> None:
    datum, holes = datum_and_holes(features("plate"))
    sample = ADDED["datum"]
    assert list(datum.face.normal.value) == sample["face"]["normal"]["value"]
    assert datum.face.centre.value == pytest.approx(sample["face"]["centre"]["value"], abs=1e-3)
    assert datum.face.area.value == pytest.approx(sample["face"]["area"]["value"], abs=1e-2)
    assert list(datum.corner.value) == sample["corner"]["value"]
    assert list(datum.u.value) == sample["u"]["value"]
    assert list(datum.v.value) == sample["v"]["value"]
    assert [h.model_dump(mode="json") for h in holes] == [
        {**held, "nominal": None, "tag": None, "fit": None, "position_tolerance": None}
        for held in ADDED["holes"]
    ]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_the_datum_and_the_holes_do_not_depend_on_the_order_the_faces_are_listed_in(
    seed: int,
) -> None:
    def shuffle(data: dict[str, Any]) -> None:
        random.Random(seed).shuffle(data["planes"])
        random.Random(seed).shuffle(data["cylinders"])

    for name in ("plate", "offset_plate"):
        assert derive(features(name, shuffle)) == derive(features(name))


def test_of_two_equal_faces_the_lower_wins_whichever_is_listed_first() -> None:
    for planes in ([LOWER, UPPER], [UPPER, LOWER]):
        assert largest_plane(features("plate", _only(planes))).normal == (0.0, 0.0, -1.0)


def test_a_face_larger_by_the_smallest_area_kept_wins_though_it_is_the_upper_one() -> None:
    larger = {**UPPER, "area_mm2": 6567.831}
    assert largest_plane(features("plate", _only([LOWER, larger]))).normal == (0.0, 0.0, 1.0)
    # Under the smallest area the script keeps, the two are equal and the lower wins.
    hair = {**UPPER, "area_mm2": 6567.8304}
    assert largest_plane(features("plate", _only([LOWER, hair]))).normal == (0.0, 0.0, -1.0)


def test_faces_equal_and_level_along_z_are_parted_along_y_and_then_along_x() -> None:
    def side(x: float, y: float) -> dict[str, Any]:
        return _plane(500.0, [0.0, 0.0, 1.0], [x, y, 2.0])

    by_y = [side(-9.0, 5.0), side(9.0, -5.0), side(0.0, 0.0)]
    assert largest_plane(features("plate", _only(by_y))).centre_mm == (9.0, -5.0, 2.0)
    by_x = [side(4.0, 1.0), side(-4.0, 1.0), side(0.0, 1.0)]
    assert largest_plane(features("plate", _only(by_x))).centre_mm == (-4.0, 1.0, 2.0)
    # A smaller face lower down is not the datum: the area is asked first.
    lower_and_smaller = [side(0.0, 0.0), _plane(499.0, [0.0, 0.0, -1.0], [0.0, 0.0, -2.0])]
    assert largest_plane(features("plate", _only(lower_and_smaller))).centre_mm[2] == 2.0


def test_the_offset_plate_s_upper_face_is_strictly_the_larger_and_is_the_datum() -> None:
    plate = features("offset_plate")
    # Each blind hole's floor faces the same way as the face it was cut from: the larger is it.
    upper = max((p for p in plate.planes if p.normal == (0.0, 0.0, 1.0)), key=_area)
    lower = max((p for p in plate.planes if p.normal == (0.0, 0.0, -1.0)), key=_area)
    assert upper.area_mm2 == pytest.approx(4500 - math.pi * (2**2 + 3.25**2 + 1.5**2), abs=2e-3)
    assert lower.area_mm2 == pytest.approx(4500 - math.pi * (2**2 + 3.25**2 + 2.5**2), abs=2e-3)
    datum, _holes = datum_and_holes(plate)
    assert datum.face.normal.value == (0.0, 0.0, 1.0)
    assert datum.face.area.value == upper.area_mm2


def test_a_part_with_no_planar_face_has_no_datum() -> None:
    with pytest.raises(FeaturesError, match="no planar face, so it has no datum"):
        derive(features("plate", _only([])))


# --- the corner rule --------------------------------------------------------------------------


def test_positions_are_from_the_box_s_low_corner_in_the_datum_s_plane_along_the_part_s_axes() -> (
    None
):
    datum, _holes = datum_and_holes(features("offset_plate"))
    # The box is 90 by 50 by 8 about the origin, and the datum is its upper face.
    assert datum.corner.model_dump() == {"value": (-45.0, -25.0, 4.0), "unit": "mm"}
    assert datum.u.model_dump() == {"value": (1.0, 0.0, 0.0), "unit": "1"}
    assert datum.v.model_dump() == {"value": (0.0, 1.0, 0.0), "unit": "1"}
    assert "lowest along both part axes" in CORNER_RULE and "x, y, z" in CORNER_RULE


@pytest.mark.parametrize(
    ("normal", "centre", "corner", "u", "v"),
    [
        ([1.0, 0.0, 0.0], [7.0, 0.0, 0.0], (7.0, -30.0, -1.5), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        (
            [0.0, -1.0, 0.0],
            [0.0, -30.0, 0.0],
            (-55.0, -30.0, -1.5),
            (1.0, 0.0, 0.0),
            (0.0, 0.0, 1.0),
        ),
        ([0.0, 0.0, 1.0], [0.0, 0.0, 0.5], (-55.0, -30.0, 0.5), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    ],
)
def test_the_corner_is_taken_in_the_datum_s_plane_whichever_axis_the_datum_faces(
    normal: list[float],
    centre: list[float],
    corner: tuple[float, ...],
    u: tuple[float, ...],
    v: tuple[float, ...],
) -> None:
    # The plate's box runs from (-55, -30, -1.5) to (55, 30, 1.5).
    datum = derive(features("plate", _only([_plane(9000.0, normal, centre)]))).datum
    assert (datum.corner.value, datum.u.value, datum.v.value) == (corner, u, v)


def test_a_largest_face_that_lies_along_no_axis_of_the_part_is_refused() -> None:
    slanted = _plane(9000.0, [0.6, 0.0, 0.8], [0.0, 0.0, 0.0])
    with pytest.raises(FeaturesError, match="lies along none of the part's axes"):
        derive(features("plate", _only([slanted, LOWER])))


# --- a part with nothing symmetric about it ---------------------------------------------------


def test_each_hole_of_the_offset_plate_is_where_it_was_cut_with_its_own_diameter() -> None:
    _datum, holes = datum_and_holes(features("offset_plate"))
    found = [(h.id, h.diameter.value, h.position.u.value, h.position.v.value) for h in holes]
    built = [(h.diameter, h.x, h.y) for h in OFFSET_PLATE_HOLES]
    assert found == [(f"h{i}", *hole) for i, hole in enumerate(built, start=1)]
    assert found == [
        ("h1", 4.0, 10.0, 8.0),
        ("h2", 5.0, 25.0, 38.0),
        ("h3", 3.0, 60.0, 40.0),
        ("h4", 6.5, 70.0, 12.0),
    ]
    assert "along u, then along v, then by diameter" in ORDER_RULE


def test_no_mirror_and_no_swap_of_the_two_directions_gives_the_offset_plate_s_holes() -> None:
    # What makes the row above a test of handedness: were the part's holes a set that a mirror
    # or a swap maps onto itself, a wrong reading would pass it.
    cut = {(h.diameter, h.x, h.y) for h in OFFSET_PLATE_HOLES}
    length, width = 90.0, 50.0
    assert {(d, length - x, y) for d, x, y in cut}.isdisjoint(cut)
    assert {(d, x, width - y) for d, x, y in cut}.isdisjoint(cut)
    assert {(d, length - x, width - y) for d, x, y in cut}.isdisjoint(cut)
    assert {(d, y, x) for d, x, y in cut}.isdisjoint(cut)
    assert len({d for d, _x, _y in cut}) == len(cut)


def test_every_quantity_of_the_datum_and_the_holes_is_a_value_with_its_unit() -> None:
    datum, holes = datum_and_holes(features("offset_plate"))

    def bare(held: object, where: str) -> list[str]:
        if isinstance(held, dict):
            if set(held) == {"value", "unit"}:
                return []
            return [p for key, inner in held.items() for p in bare(inner, f"{where}.{key}")]
        if isinstance(held, list):
            return [p for i, inner in enumerate(held) for p in bare(inner, f"{where}[{i}]")]
        return [where] if isinstance(held, (int, float)) and not isinstance(held, bool) else []

    assert bare(datum.model_dump(mode="json"), "datum") == []
    for hole in holes:
        assert bare(hole.model_dump(mode="json"), hole.id) == []


# --- blind against through, and the seam with the fit lookup ----------------------------------


def test_a_blind_hole_is_told_from_a_through_one_with_its_depth_and_the_side_it_opens_on() -> None:
    found = found_holes(features("offset_plate"))
    assert [(h.diameter_mm, h.kind, h.depth_mm, h.axis) for h in found] == [
        (4.0, "through", 8.0, (0.0, 0.0, -1.0)),
        # Cut from below: its open end is the lower one, so it runs upwards into the plate.
        (5.0, "blind", 5.0, (0.0, 0.0, 1.0)),
        (3.0, "blind", 3.0, (0.0, 0.0, -1.0)),
        (6.5, "through", 8.0, (0.0, 0.0, -1.0)),
    ]
    assert [(h.cut, h.depth) for h in OFFSET_PLATE_HOLES] == [
        ("through", 8.0),
        ("from below", 5.0),
        ("from above", 3.0),
        ("through", 8.0),
    ]


def test_closing_a_through_hole_s_far_end_makes_it_blind_and_closing_both_refuses_it() -> None:
    def close(*ends: str) -> Any:
        def edit(data: dict[str, Any]) -> None:
            hole = next(c for c in data["cylinders"] if c["radius_mm"] == 2.0)
            for end in ends:
                hole[end] = False

        return edit

    below = found_holes(features("offset_plate", close("start_open")))[0]
    assert (below.kind, below.axis) == ("blind", (0.0, 0.0, -1.0))
    above = found_holes(features("offset_plate", close("end_open")))[0]
    assert (above.kind, above.axis) == ("blind", (0.0, 0.0, 1.0))
    with pytest.raises(FeaturesError, match="diameter 4 mm is closed at both ends"):
        derive(features("offset_plate", close("start_open", "end_open")))


def test_a_hole_leaves_with_its_geometry_alone_and_its_tag_fit_and_tolerance_unfilled() -> None:
    _datum, holes = datum_and_holes(features("offset_plate"))
    assert [(h.tag, h.fit, h.position_tolerance) for h in holes] == [(None, None, None)] * 4


def test_a_pin_is_no_hole_and_a_hole_in_two_halves_or_two_lengths_is_one_hole() -> None:
    def boss(data: dict[str, Any]) -> None:
        next(c for c in data["cylinders"] if c["radius_mm"] == 3.25)["inward"] = False

    assert [h.diameter_mm for h in found_holes(features("offset_plate", boss))] == [4.0, 5.0, 3.0]

    def halves(data: dict[str, Any]) -> None:
        whole = next(c for c in data["cylinders"] if c["radius_mm"] == 3.25)
        whole["turn_rad"] = round(math.pi, 6)
        data["cylinders"].append(dict(whole))

    def lengths(data: dict[str, Any]) -> None:
        whole = next(c for c in data["cylinders"] if c["radius_mm"] == 3.25)
        upper = json.loads(json.dumps(whole))
        whole["end_mm"][2] = upper["start_mm"][2] = 1.0
        data["cylinders"].append(upper)

    for edit in (halves, lengths):
        assert found_holes(features("offset_plate", edit)) == found_holes(features("offset_plate"))


def test_two_holes_of_one_diameter_that_face_each_other_on_one_axis_are_refused() -> None:
    def part(data: dict[str, Any]) -> None:
        whole = next(c for c in data["cylinders"] if c["radius_mm"] == 3.25)
        upper = json.loads(json.dumps(whole))
        whole["end_mm"][2], whole["end_open"] = -1.0, False
        upper["start_mm"][2], upper["start_open"] = 1.0, False
        data["cylinders"].append(upper)

    # The two are told apart by nothing a drawing says of a hole: one diameter, one position.
    with pytest.raises(
        FeaturesError, match="two holes, of diameter 6.5 mm and 6.5 mm, lie on one axis at u 70"
    ):
        found_holes(features("offset_plate", part))


# --- the parts no drawing is made from --------------------------------------------------------


def test_a_part_with_a_cone_is_refused_by_the_kind_of_its_face() -> None:
    block = features("countersunk_block")
    assert [(o.kind, o.count) for o in block.other_faces] == [("CONE", 1)]
    said = refusal(block)
    assert said is not None
    assert "neither planar nor cylindrical (1 CONE)" in said
    assert "makes no drawing from a blend" in said
    with pytest.raises(FeaturesError, match="neither planar nor cylindrical"):
        datum_and_holes(block)


def test_a_rounded_edge_is_part_of_a_cylinder_and_is_refused_though_each_face_is_a_kind_drawn() -> (
    None
):
    block = features("rounded_block")
    assert block.other_faces == ()
    assert [(c.radius_mm, c.inward, c.turn_rad) for c in block.cylinders] == [
        (2.0, False, round(math.pi / 2, 6))
    ]
    with pytest.raises(FeaturesError, match=r"a part of a cylinder \(radius 2 mm, 90.0 degrees"):
        datum_and_holes(block)


def test_a_part_of_a_hole_s_wall_is_refused_as_a_rounded_edge_is() -> None:
    def slot_end(data: dict[str, Any]) -> None:
        next(c for c in data["cylinders"] if c["radius_mm"] == 2.0)["turn_rad"] = 3.141593

    with pytest.raises(FeaturesError, match=r"radius 2 mm, 180.0 degrees round"):
        derive(features("offset_plate", slot_end))


def test_a_hole_that_is_not_square_to_the_datum_is_refused_with_its_diameter() -> None:
    def sideways(data: dict[str, Any]) -> None:
        hole = next(c for c in data["cylinders"] if c["radius_mm"] == 2.0)
        hole["axis"] = [1.0, 0.0, 0.0]
        hole["start_mm"], hole["end_mm"] = [-45.0, 0.0, 0.0], [45.0, 0.0, 0.0]

    with pytest.raises(FeaturesError, match="diameter 4 mm has its axis along .* not square"):
        derive(features("offset_plate", sideways))


@pytest.mark.parametrize("solids", [0, 2])
def test_a_step_file_that_is_not_one_solid_is_refused(solids: int) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["solids"] = solids

    with pytest.raises(FeaturesError, match=f"holds {solids} solids, and a drawing is of one"):
        derive(features("plate", edit))


def test_a_shape_the_geometry_helper_gives_no_hash_is_refused_in_the_helper_s_words() -> None:
    assert features("countersunk_block").geometry_hash is None

    def edit(data: dict[str, Any]) -> None:
        data["geometry_hash"], data["unhashed"] = None, "the shape has an edge of kind ELLIPSE"

    with pytest.raises(FeaturesError, match="no hash, so no drawing is of it: .* ELLIPSE"):
        derive(features("plate", edit))


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d.update(kind="projection"),
        lambda d: d.update(extra=1),
        lambda d: d.pop("solids"),
        lambda d: d["planes"][0].update(area_mm2=0.0),
        lambda d: d["planes"][0].update(area_mm2=float("nan")),
        lambda d: d["cylinders"][0].update(inward="yes"),
        lambda d: d["cylinders"][0].update(radius_mm=-1.6),
        lambda d: d.update(box_mm=[0.0, 0.0, 0.0]),
    ],
)
def test_an_answer_that_is_not_the_script_s_is_refused(edit: Any) -> None:
    with pytest.raises(FeaturesError, match="not what this version reads"):
        features("plate", edit)


# --- the same bytes, and the script through the one way a script is run -----------------------


@pytest.mark.parametrize("name", ["plate", "offset_plate", "rounded_block", "countersunk_block"])
def test_the_features_file_is_the_same_bytes_each_time_it_is_written(name: str) -> None:
    committed = (PARTS / features_file(name)).read_text(encoding="utf-8")
    first, second = text(features(name)), text(parse_features(told(name)))
    assert first == second == committed
    assert committed.endswith("\n") and committed.count("\n") == 1
    assert re.search(r"-0\.0+[,\]]", committed) is None


def test_the_datum_and_holes_are_the_same_bytes_each_time_they_are_derived() -> None:
    def dumped() -> str:
        datum, holes = datum_and_holes(features("offset_plate"))
        held = {"datum": datum.model_dump(mode="json"), "holes": [h.model_dump() for h in holes]}
        return json.dumps(held, sort_keys=True)

    assert dumped() == dumped()


def test_measure_hands_the_script_to_the_tool_environment_and_reads_its_one_line(
    tmp_path: Any,
) -> None:
    said = "FEATURES " + (PARTS / features_file("offset_plate")).read_text(encoding="utf-8")
    tree = stand_in_tree(tmp_path, said.strip())
    assert measure(tree, tmp_path / "part.step") == features("offset_plate")
    assert MARKER == "FEATURES" and f'print("{MARKER} "' in FEATURES
    # The script decides nothing: no rule's word is in it.
    assert "datum" not in FEATURES and "hole" not in FEATURES


def test_measure_refuses_an_answer_that_is_not_features_and_a_script_that_says_nothing(
    tmp_path: Any,
) -> None:
    with pytest.raises(FeaturesError, match="not what this version reads"):
        measure(stand_in_tree(tmp_path / "a", 'FEATURES {"kind": "features"}'), tmp_path / "p")
    with pytest.raises(KernelError, match="printed no FEATURES line"):
        measure(stand_in_tree(tmp_path / "b", "nothing"), tmp_path / "p")


def test_two_holes_on_one_axis_are_refused_whatever_their_diameters() -> None:
    def cut_in_two(data: dict[str, Any]) -> None:
        # The 4 mm through hole with the middle of its length taken out, as a slot would.
        whole = next(c for c in data["cylinders"] if c["radius_mm"] == 2.0)
        low, high = copy.deepcopy(whole), copy.deepcopy(whole)
        low["end_mm"][2], high["start_mm"][2] = -1.0, 1.0
        low["end_open"] = high["start_open"] = True
        data["cylinders"] = [c for c in data["cylinders"] if c is not whole] + [low, high]

    with pytest.raises(
        FeaturesError, match="two holes, of diameter 4 mm and 4 mm, lie on one axis at u 10"
    ):
        derive(features("offset_plate", cut_in_two))

    def stepped(data: dict[str, Any]) -> None:
        # The same two lengths with the upper one wider: a counterbore. Each cylinder reads
        # as open at both ends, so listed apart they would be two through holes.
        cut_in_two(data)
        data["cylinders"][-1]["radius_mm"] = 3.0

    with pytest.raises(FeaturesError) as refused:
        derive(features("offset_plate", stepped))
    assert "two holes, of diameter 4 mm and 6 mm, lie on one axis at u 10 mm, v 8 mm" in str(
        refused.value
    )
    assert STEPPED in str(refused.value)


def test_a_counterbored_hole_as_the_kernel_reads_it_is_refused_as_a_stepped_hole() -> None:
    # A 3.4 mm through hole with a 6.5 mm counterbore 2 mm deep, built and read back on a tool
    # environment: two cylinders on one axis, each open at both of its ends by the probe on
    # the axis, which is why the two were once listed as two through holes.
    plate = features("counterbored_plate")
    assert sorted((c.radius_mm, c.start_open, c.end_open) for c in plate.cylinders) == [
        (1.7, True, True),
        (3.25, True, True),
    ]
    assert refusal(plate) is None
    with pytest.raises(FeaturesError) as refused:
        datum_and_holes(plate)
    said = str(refused.value)
    assert "two holes, of diameter 3.4 mm and 6.5 mm, lie on one axis at u 20 mm, v 15 mm" in said
    assert "a stepped hole (counterbore, countersink or spotface) is not drawn by this version" in (
        said
    )
    assert "no drawing is made of the part" in said


def test_a_countersunk_hole_is_refused_by_its_cone_in_the_stepped_hole_s_words() -> None:
    said = refusal(features("countersunk_block"))
    assert said is not None
    assert "neither planar nor cylindrical (1 CONE)" in said
    assert f"A countersink is a cone: {STEPPED}" in said
    # A face of another kind is refused without those words: it is no countersink.
    other = refusal(
        features("countersunk_block", lambda d: d["other_faces"][0].update(kind="TORUS"))
    )
    assert other is not None and "TORUS" in other and "countersink" not in other


def test_a_third_hole_sorted_between_two_on_one_axis_does_not_hide_them() -> None:
    def part(data: dict[str, Any]) -> None:
        # Two holes on one axis whose positions differ by less than the comparison allows,
        # and a third hole whose position lies between the two in the order. An axis is read
        # to the micrometre, so the two are 1 um apart along u (10 and 10.001 mm, v 8 mm), and
        # the third is at u 10 mm with a larger v (13 mm): the order is low, third, high, and
        # only a comparison of every pair finds the two that share an axis.
        whole = next(c for c in data["cylinders"] if c["radius_mm"] == 2.0)
        low, high, between = (copy.deepcopy(whole) for _ in range(3))
        low["end_mm"][2], low["end_open"] = -1.0, True
        high["start_mm"][2], high["start_open"] = 1.0, True
        for end in ("start_mm", "end_mm"):
            high[end][0] += 0.0008
            between[end][0] += 0.0004
            between[end][1] += 5.0
        between["radius_mm"] = 1.0
        data["cylinders"] = [c for c in data["cylinders"] if c is not whole] + [low, high, between]

    with pytest.raises(FeaturesError, match="lie on one axis"):
        derive(features("offset_plate", part))


# --- what is given no dimension -----------------------------------------------------------------


@pytest.mark.parametrize("name", ["plate", "offset_plate"])
def test_a_part_that_is_its_whole_box_with_holes_has_nothing_left_without_a_dimension(
    name: str,
) -> None:
    # The offset plate's two blind holes have flat floors inside the box: a floor is a hole's.
    assert derive(features(name)).not_dimensioned == ()
    assert not_dimensioned(features(name)) == ()


def test_a_notched_plate_is_drawn_and_names_its_notch_and_that_its_origin_is_the_box_s() -> None:
    # 40 by 30 by 3 mm with the low x, low y corner cut away 10 by 10 mm, as the kernel read it.
    derived = derive(features("notched_plate"))
    assert [(h.diameter_mm, h.kind) for h in derived.holes] == [(4.0, "through")]
    assert derived.not_dimensioned == (
        "2 planar faces not on the part's box (a step, a pocket, a notch or a boss)",
        "2 sides of the box are not whole faces of the part",
        "datum A's face is not the box's whole rectangle",
        "the face opposite datum A is not the box's whole rectangle",
    )
    # The corner positions are measured from is the box's, which the notch took away.
    assert derived.datum.corner.value == (-20.0, -15.0, -1.5)
    assert (derived.holes[0].u_mm, derived.holes[0].v_mm) == (28.0, 19.0)


def test_a_plate_with_a_boss_is_drawn_and_names_the_boss() -> None:
    # 40 by 30 by 3 mm with a boss 8 mm wide and 5 mm high on its upper face.
    derived = derive(features("bossed_plate"))
    assert [(h.diameter_mm, h.kind, h.depth_mm) for h in derived.holes] == [(4.0, "through", 3.0)]
    assert derived.not_dimensioned == (
        "1 planar face not on the part's box (a step, a pocket, a notch or a boss)",
        "4 sides of the box are not whole faces of the part",
        "the face opposite datum A is not the box's whole rectangle",
        "a boss or a pin of diameter 8 mm",
    )


def test_a_cut_smaller_than_an_area_is_kept_to_is_not_told_from_none() -> None:
    def hair(data: dict[str, Any]) -> None:
        low = min(data["planes"], key=lambda p: p["centre_mm"][0])
        low["area_mm2"] -= 0.005

    def cut(data: dict[str, Any]) -> None:
        low = min(data["planes"], key=lambda p: p["centre_mm"][0])
        low["area_mm2"] -= 1.0

    assert derive(features("offset_plate", hair)).not_dimensioned == ()
    assert derive(features("offset_plate", cut)).not_dimensioned == (
        "1 side of the box is not a whole face of the part",
    )
