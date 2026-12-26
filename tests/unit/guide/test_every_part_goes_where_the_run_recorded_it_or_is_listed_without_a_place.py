"""Positions: read at references to the run's records, held to what else it says, never guessed.

The made-up run here is a plate with a hole through it, and a few plain parts round it. Its files
are written by the tests, so each record can be made to lie and the reader must notice.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
from collections.abc import Sequence
from typing import Any

import guide_writer_rig as rig
import pytest

from physgate.build.guide.schema import AdjustedAfter, Count, Drawing, FromRun, SafetyCategory
from physgate.build.guide.solids import (
    MeshError,
    Triangle,
    Vec,
    bounds_of,
    glb_mesh,
    plus,
    rotation,
    turned,
)
from physgate.build.guide.writer import catalogue, places
from physgate.build.guide.writer.catalogue import Entry, InRun, Size, Standard
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.meshes import glb_of, holes_of, mass_of, solids_in, triangles_of
from physgate.build.guide.writer.places import (
    A_PART,
    LEFT_OUT,
    SQUARE_TURNS,
    Resolved,
    angles_of,
    resolve,
    side_of,
)
from physgate.build.guide.writer.references import (
    Bought,
    Centres,
    Described,
    InAssembly,
    InRows,
    PlaceError,
    Poses,
    References,
)
from physgate.build.guide.writer.spaces import space_of, turn
from physgate.build.models3d.glb import read_glb

SIZES = "modules/mechanical/sizes.py"
SPOTS = "modules/mechanical/spots.csv"
WHERE = "modules/mechanical/where.py"
ALL = "modules/mechanical/exports/all.stl"


def ring(
    half: float, bore: float, tall: float, at: Vec = (0, 0, 0), *, square: bool = True
) -> list[Triangle]:
    """A plate about ``at`` with a round hole through its middle, along z."""
    n = 96
    inner: list[Vec] = []
    outer: list[Vec] = []
    for i in range(n):
        cos, sin = math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)
        far = half / max(abs(cos), abs(sin)) if square else half
        inner.append((bore * cos, bore * sin, 0.0))
        outer.append((far * cos, far * sin, 0.0))
    found: list[Triangle] = []

    def face(a: Vec, b: Vec, c: Vec, d: Vec) -> None:
        found.extend([(a, b, c), (a, c, d)])

    def up(p: Vec, z: float) -> Vec:
        return (p[0], p[1], z * tall / 2)

    for i in range(n):
        j = (i + 1) % n
        a, b, c, d = inner[i], outer[i], outer[j], inner[j]
        face(up(a, 1), up(b, 1), up(c, 1), up(d, 1))
        face(up(d, -1), up(c, -1), up(b, -1), up(a, -1))
        face(up(b, -1), up(c, -1), up(c, 1), up(b, 1))
        face(up(d, -1), up(a, -1), up(a, 1), up(d, 1))
    return [moved(t, at) for t in found]


def moved(t: Triangle, at: Vec, by: Vec = (0, 0, 0)) -> Triangle:
    m = rotation(turn(by))
    a, b, c = (plus(turned(m, p), at) for p in t)
    return a, b, c


def stl(triangles: Sequence[Triangle]) -> bytes:
    rows = [struct.pack("<12fH", 0, 0, 0, *t[0], *t[1], *t[2], 0) for t in triangles]
    return b"\0" * 80 + struct.pack("<I", len(rows)) + b"".join(rows)


PLATE = ring(10, 1.7, 4)


def _constant(name: str) -> Size:
    return Size(value=None, source=InRun(file=SIZES, name=name))


BLOCK = Described(
    name="Foam block",
    role="bought",
    category="none",
    drawing="plain_block",
    sizes={"width": _constant("W"), "length": _constant("L"), "height": _constant("H")},
)
WASHER = Described(
    name="Washer M3",
    role="fastener",
    category="none",
    drawing="washer",
    sizes={"outer": _constant("OD"), "inner": _constant("ID"), "height": _constant("THICK")},
)


def _resolved(
    spots: str = "",
    bought: Sequence[Bought] = (),
    *,
    placed: str = "[('left plate', 'plate', (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))]",
    plate: Sequence[Triangle] = tuple(PLATE),
    files: dict[str, bytes] | None = None,
    **given: Any,  # noqa: ANN401
) -> Resolved:
    data = stl(plate)
    record = json.loads(rig.geometry("plate"))
    record["exports"] = [
        {
            "file": "exports/plate.stl",
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        }
    ]
    lock_nut = rig.offer("NUT-3", "Lock nut M3")
    screw = rig.offer("SCREW-3", "Socket screw M3", ratings=rig.rated(length=(12, "mm")))
    held: dict[str, bytes | None] = {
        "modules/mechanical/plate.result.json": json.dumps(record).encode(),
        "modules/mechanical/exports/plate.stl": data,
        WHERE: f"PLACED = {placed}\n".encode(),
        SIZES: b"W = 6.0\nL = 8.0\nH = 2.0\nOD = 7.0\nID = 3.2\nTHICK = 0.5\n",
        SPOTS: f"what,x,y,z,size\n{spots}".encode(),
        ".physgate/find/mechanical.nut.json": rig.record("mechanical.nut", lock_nut),
        ".physgate/find/mechanical.screw.json": rig.record("mechanical.screw", screw),
        **(files or {}),
    }
    poses = Poses(file=WHERE, name="PLACED", label=0, piece=1, position=(2,), turn=3)
    lists = {
        "spots": Centres(file=SPOTS, label="what", centre=("x", "y", "z")),
        "sized": Centres(file=SPOTS, label="what", centre=("x", "y", "z"), size="size"),
        "mass": Centres(file=SPOTS, label="what", centre=("x", "y", "z"), mass=True),
    }
    work = rig.work(held, without=("modules/mechanical/foot.result.json",
                                   "modules/mechanical/stand.result.json"))  # fmt: skip
    found = References(**{"poses": (poses,), "centres": lists, "bought": tuple(bought), **given})
    return resolve(work, collect(work, b""), found)


def pieces(count: int) -> Count:
    return Count(value=count, unit="piece")


def _at(named: str, of: str = "sized") -> Bought:
    return Bought(id="block", part=BLOCK, at=InRows(of=of, named=named))


def _kinds(found: Resolved, part: str) -> list[tuple[str, int | None]]:
    return [(one.kind, one.count) for one in found.outcomes if one.part == part]


# -- made pieces ---------------------------------------------------------------------------------


def test_a_recorded_pose_is_used_exactly_and_turns_as_the_run_turns() -> None:
    said = "('left plate', 'plate', (1.25, -2.5, 3.0), (90.0, 0.0, 90.0))"
    whole = stl([moved(t, (1.25, -2.5, 3.0), (90, 0, 90)) for t in PLATE])
    found = _resolved(placed=f"[{said}]", assembly=ALL, files={ALL: whole})
    (one,) = found.instances
    assert one.position.value == (1.25, -2.5, 3.0)
    for row, wanted in zip(rotation(one.rotation), rotation(turn((90, 0, 90))), strict=True):
        assert row == pytest.approx(wanted, abs=1e-9)
    assert one.source == FromRun(kind="run", file=WHERE)
    assert "its surface in the assembly's file" in found.outcomes[0].why


@pytest.mark.parametrize("at", [(1.0, 0.0, 0.0), (0.0, 0.0, 0.2)])
def test_a_pose_the_assembly_s_own_file_contradicts_is_not_drawn(at: Vec) -> None:
    whole = stl([moved(t, at) for t in PLATE])
    found = _resolved(assembly=ALL, files={ALL: whole})
    assert found.instances == []
    assert _kinds(found, "plate") == [("refused", 1)]
    assert found.unplaced[0].part == "plate"


@pytest.mark.parametrize("data", [None, b"", b"solid nothing\nendsolid nothing\n", b"\x00" * 90])
def test_a_pose_whose_assembly_file_cannot_be_read_is_not_recorded(data: bytes | None) -> None:
    found = _resolved(assembly=ALL, files={} if data is None else {ALL: data})
    assert found.instances == []
    assert _kinds(found, "plate") == [("refused", 1)]
    assert "cannot be read" in found.unplaced[0].why
    assert any(one.about in (ALL, A_PART) and one.kind == "unreadable" for one in found.gaps)


def test_a_pose_nothing_else_confirms_says_so_at_the_part_and_as_an_open_point() -> None:
    found = _resolved()
    assert found.instances[0].unsure is not None
    assert "nothing else confirms it" in found.instances[0].unsure
    assert any("nothing else the run has confirms" in one.text for one in found.gaps)
    held = _resolved("left plate,0,0,0,", weighed="mass")
    assert held.instances[0].unsure is None


def test_a_pose_is_held_to_the_piece_s_recorded_centre_of_mass() -> None:
    assert _resolved("left plate,0,0,0.05,", weighed="mass").instances
    found = _resolved("left plate,0,0,0.5,", weighed="mass")
    assert found.instances == []
    assert "centre of mass elsewhere" in found.outcomes[0].why


def test_a_list_the_file_changes_later_is_not_read() -> None:
    found = _resolved(placed="[('a', 'plate', (0, 0, 0), (0, 0, 0))]\nPLACED.append(())")
    assert found.instances == []
    assert any("changes PLACED" in one.text for one in found.gaps)
    assert _kinds(found, "plate") == [("not_recorded", 1)]


def test_a_made_piece_is_drawn_from_its_own_file_and_carries_its_safety() -> None:
    found = _resolved()
    (part,) = [one for one in found.parts if one.id == "plate"]
    assert part.file is not None
    read_glb(found.models[part.file])
    assert glb_mesh(found.models[part.file]).bounds == bounds_of(p for t in PLATE for p in t)
    # No record says whether it is printed or cut, so the stronger warning holds.
    assert part.role == "made"
    assert part.safety is not None
    assert part.safety.category == "cut_metal"


# -- bought parts --------------------------------------------------------------------------------


def test_a_recorded_middle_and_size_are_used_as_recorded() -> None:
    found = _resolved('foam,1,2,3,"[8, 6, 2]"\n', [_at("foam")])
    one = found.instances[1]
    assert found.solids[one.id].bounds == ((-3.0, -1.0, 2.0), (5.0, 5.0, 4.0))
    assert one.source == FromRun(kind="run", file=SPOTS)
    assert _kinds(found, "block") == [("recorded", 1)]


@pytest.mark.parametrize(("z", "by"), [(5.5, -2.5), (1.5, 1.5)])
def test_a_part_that_floats_or_runs_into_another_slides_until_they_touch(
    z: float, by: float
) -> None:
    found = _resolved(f'foam,0,0,{z},"[6, 8, 2]"\n', [_at("foam")])
    source = found.instances[1].source
    assert isinstance(source, AdjustedAfter)
    assert (source.axis, source.file) == ("z", SPOTS)
    assert source.by.value == pytest.approx(by, abs=0.06)
    low = found.solids["block_1"].bounds[0][2]
    assert 2.0 - 0.02 <= low <= 2.06
    assert _kinds(found, "block") == [("adjusted", 1)]


@pytest.mark.parametrize(("z", "why"), [(9.0, "Nothing that has a place touches it"),
                                        (0.0, "mm³ into plate_1")])  # fmt: skip
def test_a_part_that_needs_more_than_3_mm_is_listed_and_never_said_to_hang(
    z: float, why: str
) -> None:
    wide = f'foam,0,0,{z},"[6, 8, 2]"\n'
    found = _resolved(wide, [_at("foam")], plate=ring(10, 1.7, 9 if not z else 4))
    assert [one.part for one in found.instances] == ["plate"]
    assert _kinds(found, "block") == [("refused", 1)]
    (left,) = [one for one in found.unplaced if one.part == "block"]
    assert left.count is not None
    assert (left.part, left.count.value) == ("block", 1)
    assert why in left.why


def test_a_part_that_its_wires_hold_loses_its_place_and_that_is_no_fault() -> None:
    can = BLOCK.model_copy(
        update={
            "drawing": "capacitor",
            "sizes": {"radius": _constant("H"), "length": _constant("W")},
        }
    )
    one = Bought(id="block", part=can, at=InRows(of="spots", named="can"))
    found = _resolved("can,0,0,20\n", [one])
    assert [part.part for part in found.instances] == ["plate"]
    assert _kinds(found, "block") == [("not_recorded", 1)]


@pytest.mark.parametrize("row", ["foam and divider", "foam and tape and strap"])
def test_a_row_that_lumps_things_together_places_none_of_them(row: str) -> None:
    found = _resolved(f"{row},0,0,3\n", [_at(row, "spots")])
    assert [part.part for part in found.instances] == ["plate"]
    assert "One recorded point stands for several" in found.unplaced[0].why


def test_a_size_that_is_not_the_part_s_places_nothing() -> None:
    found = _resolved('foam,0,0,3,"[30, 8, 2]"\n', [_at("foam")])
    assert _kinds(found, "block") == [("not_recorded", 1)]
    assert "is not this part's" in found.unplaced[0].why


def test_another_size_than_the_run_gives_is_a_note_on_the_picture_and_nothing_open() -> None:
    found = _resolved('foam,0,0,3,"[8.5, 8, 2]"\n', [_at("foam")])
    (one,) = [one for one in found.instances if one.part == "block"]
    assert one.unsure is None or "size" not in one.unsure
    assert one.sized == "The design gives its size as 8.5 × 8 × 2 mm; this part is 6 × 8 × 2 mm."


def test_a_part_nobody_counted_is_listed_without_a_count_and_said() -> None:
    found = _resolved(bought=[Bought(id="block", part=BLOCK)])
    assert _kinds(found, "block") == [("not_recorded", None)]
    (part,) = [one for one in found.parts if one.id == "block"]
    assert part.count is None
    (left,) = [one for one in found.unplaced if one.part == "block"]
    assert left.count is None
    assert any("does not record how many" in g.text for g in found.gaps if g.about == "block")
    assert len(found.instances) == 1


def test_the_reader_has_no_word_for_how_many() -> None:
    assert "count" not in Bought.model_fields
    assert set(InRows.model_fields) == {"kind", "of", "named"}


@pytest.mark.parametrize(("named", "count"), [("shims (2)", 2), ("2 x shim", 2), ("6 × shim", 6)])
def test_a_row_that_stands_for_several_gives_none_of_them_a_place(named: str, count: int) -> None:
    found = _resolved(f"{named},0,0,3,\n", [_at(named, "spots")])
    assert _kinds(found, "block") == [("not_recorded", count)]


def test_a_row_that_is_not_there_places_nothing() -> None:
    found = _resolved(bought=[_at("foam")])
    assert _kinds(found, "block") == [("refused", None)]
    assert any(f"no row named {LEFT_OUT}" in one.text for one in found.gaps)


def _counted(number: str, count: int) -> dict[str, bytes]:
    offer = rig.offer(number, "Thing to buy", ratings=rig.rated(quantity_needed=(count, "1")))
    return {".physgate/find/mechanical.thing.json": rig.record("mechanical.thing", offer)}


def test_a_reference_to_a_part_nobody_lists_is_refused_and_counted() -> None:
    found = _resolved(bought=[Bought(id="wrong", part="NOT-LISTED")])
    assert _kinds(found, "wrong") == [("refused", None)]
    assert not any("NOT-LISTED" in one.text for one in found.gaps)


def _left(found: Resolved) -> dict[str, int | None]:
    return {one.part: None if one.count is None else one.count.value for one in found.unplaced}


def test_a_listed_part_no_reference_names_is_never_left_out() -> None:
    found = _resolved(files=_counted("THING-9", 3))
    (lost,) = [one for one in found.outcomes if one.part == "part_thing_9"]
    assert (lost.kind, lost.count) == ("not_recorded", 3)
    assert _left(found)["part_thing_9"] == 3
    found = _resolved(bought=[Bought(id="thing", part="THING-9")], files=_counted("THING-9", 3))
    # Its count is the record's, and named once, it is listed once.
    assert _left(found)["thing"] == 3
    assert "part_thing_9" not in [one.id for one in found.parts]


def test_a_part_whose_reference_is_refused_is_still_listed() -> None:
    one = Bought(id="plate", part="THING-9")
    found = _resolved(bought=[one], files=_counted("THING-9", 3))
    assert any("a piece the run made" in gap.text for gap in found.gaps)
    assert _left(found)["part_thing_9"] == 3


def _spots(rows: int, *others: str) -> Resolved:
    """Four of a thing the record counts, with ``rows`` rows for one use and more for others."""
    said = "".join(f"thing a,{40 * i},0,3,\n" for i in range(rows))
    said += "".join(f"{name},0,40,3,\n" for name in others)
    bought = [Bought(id="thing_a", part="THING-9", at=InRows(of="spots", named="thing a"))]
    bought += [
        Bought(id=f"thing_{i}", part="THING-9", at=InRows(of="spots", named=name))
        for i, name in enumerate(others)
    ]
    return _resolved(said, bought, files=_counted("THING-9", 4))


def test_references_that_go_together_with_the_record_are_counted_as_it_says() -> None:
    found = _spots(3, "thing b")
    assert not [one for one in found.outcomes if one.kind == "refused"]
    assert not [one for one in found.gaps if "references name" in one.text]
    counts = {one.id: one.count for one in found.parts}
    assert (counts["thing_a"], counts["thing_0"]) == (pieces(3), pieces(1))


def test_more_rows_than_the_record_counts_are_refused_and_the_record_s_count_is_listed() -> None:
    found = _spots(4, "thing b")
    assert [one.instance for one in found.outcomes if one.part.startswith("thing")] == [None]
    assert _kinds(found, "thing_a") == [("refused", 4)]
    assert _left(found)["thing_a"] == 4
    assert "thing_0" not in [one.id for one in found.parts]
    assert any("records 4 of THING-9, and its references name 5" in g.text for g in found.gaps)


def test_fewer_rows_than_the_record_counts_leave_the_rest_without_a_place_and_said() -> None:
    found = _spots(2, "thing b")
    counts = {one.id: one.count for one in found.parts}
    assert (counts["thing_a"], counts["thing_0"]) == (pieces(3), pieces(1))
    assert any("records 4 of THING-9, and its references name 3" in g.text for g in found.gaps)


def test_a_reference_without_a_place_gets_what_the_record_leaves() -> None:
    rows = "thing a,0,0,3,\nthing a,40,0,3,\n"
    placed = Bought(id="thing_a", part="THING-9", at=InRows(of="spots", named="thing a"))
    rest = Bought(id="rest", part="THING-9")
    found = _resolved(rows, [placed, rest], files=_counted("THING-9", 4))
    assert _left(found)["rest"] == 2
    found = _resolved(rows, [placed, rest, rest.model_copy(update={"id": "more"})],
                      files=_counted("THING-9", 4))  # fmt: skip
    assert _left(found)["thing_a"] == 4
    assert any("2 of them no place" in one.text for one in found.gaps)


def test_a_listed_part_without_a_count_says_so_and_no_count_is_made_up() -> None:
    found = _resolved()
    (part,) = [one for one in found.parts if one.id == "part_screw_3"]
    assert part.count is None
    assert _left(found)["part_screw_3"] is None
    assert any(one.about == "SCREW-3" and "how many" in one.text for one in found.gaps)


def test_another_offer_of_a_part_that_is_used_is_an_open_point_and_not_counted_twice() -> None:
    needed = rig.rated(quantity_needed=(3, "1"))
    offers = [rig.offer(number, "Thing to buy", ratings=needed) for number in ("ONE-1", "TWO-2")]
    files = {".physgate/find/mechanical.thing.json": rig.record("mechanical.thing", *offers)}
    found = _resolved(bought=[Bought(id="thing", part="ONE-1")], files=files)
    assert sum(one.count or 0 for one in found.outcomes if "thing" in one.part) == 3
    assert "part_two_2" not in [one.id for one in found.parts]
    assert any(one.about == "TWO-2" and "ONE-1" in one.text for one in found.gaps)


def test_a_solid_of_the_assembly_nobody_names_is_an_open_point() -> None:
    extra = ring(4, 1, 3, (40, 0, 0))
    found = _resolved(files={ALL: stl([*PLATE, *extra])}, assembly=ALL)
    (gap,) = [one for one in found.gaps if one.about == ALL]
    assert "8 × 8 × 3 mm" in gap.text


# -- screws and nuts -----------------------------------------------------------------------------

SCREW = Bought(id="screw", part="SCREW-3", at=InRows(of="spots", named="screw"))
NUT = Bought(id="nut", part="NUT-3", at=InRows(of="spots", named="nut"))


@pytest.fixture
def _known(monkeypatch: pytest.MonkeyPatch) -> None:
    nut = catalogue.CATALOGUE["accu", "HNN-M3-A2"]
    screw = catalogue.CATALOGUE["accu", "SSC-M3-16-A2"]
    known = {("example", "NUT-3"): nut, ("example", "SCREW-3"): screw}
    monkeypatch.setattr(catalogue, "CATALOGUE", known)
    monkeypatch.setattr(places, "CATALOGUE", known)


@pytest.mark.usefixtures("_known")
@pytest.mark.parametrize("side", [1, -1])
def test_a_screw_lies_in_its_hole_with_its_head_away_from_the_nut(side: int) -> None:
    # The screw's box is 15 long: its middle lies 4.5 under its seat.
    spots = f"screw,0,0,{side * (2 - 4.5)},\nnut,0,0,{side * -4},\n"
    found = _resolved(spots, [SCREW, NUT])
    up = {one.part: rotation(one.rotation)[2][2] for one in found.instances}
    assert up["screw"] == pytest.approx(side)
    assert up["nut"] == pytest.approx(-side)
    where = {one.part: one.position.value for one in found.instances}
    assert where["screw"] == pytest.approx((0, 0, side * 2))
    assert found.instances[1].unsure is None
    assert found.fits == []


@pytest.mark.usefixtures("_known")
def test_a_screw_whose_head_side_nothing_tells_is_marked() -> None:
    found = _resolved("screw,0,0,0,\n", [SCREW], plate=ring(10, 1.7, 9))
    (one,) = [one for one in found.instances if one.part == "screw"]
    assert one.unsure is not None


@pytest.mark.usefixtures("_known")
@pytest.mark.parametrize("spot", ["screw,1,0,-2.5,\n", "screw,0,0,-14,\n"])
def test_a_screw_in_no_hole_has_no_direction_and_no_place(spot: str) -> None:
    found = _resolved(spot, [SCREW])
    assert _kinds(found, "screw") == [("not_recorded", 1)]
    assert "no hole's axis" in found.unplaced[0].why.casefold()


@pytest.mark.usefixtures("_known")
def test_two_holes_that_cross_at_a_screw_decide_nothing() -> None:
    both = "[('a', 'plate', (0, 0, 0), (0, 0, 0)), ('b', 'plate', (6, 0, 0), (0, 90, 0))]"
    found = _resolved("screw,0,0,0,\n", [SCREW], placed=both)
    assert _kinds(found, "screw") == [("not_recorded", 1)]
    assert "two directions" in found.unplaced[0].why


def _known_as(monkeypatch: pytest.MonkeyPatch, entry: Entry) -> Bought:
    monkeypatch.setattr(catalogue, "CATALOGUE", {("example", "SCREW-3"): entry})
    return Bought(id="part", part="SCREW-3", at=InRows(of="sized", named="part"))


def test_a_part_slides_until_its_screw_holes_lie_on_the_piece_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    known = catalogue.CATALOGUE["pololu", "1402"]
    part = _known_as(monkeypatch, known.model_copy(update={"mounts": known.mounts[:1]}))
    found = _resolved('part,4.75,0.6,5.2,"[20, 10.2, 6.4]"\n', [part])
    source = found.instances[1].source
    assert isinstance(source, AdjustedAfter)
    assert (source.axis, source.by.value) == ("y", 2.0)
    assert found.instances[1].position.value == pytest.approx((4.75, -2.5, 5.2))
    # The holes say which way round it goes.
    assert found.instances[1].unsure is None


@pytest.mark.parametrize(("z", "sure"), [(12.2, True), (15.2, False)])
def test_a_spacer_may_stand_between_a_part_and_the_holes_that_say_which_way_round_it_goes(
    monkeypatch: pytest.MonkeyPatch, z: float, *, sure: bool
) -> None:
    known = catalogue.CATALOGUE["pololu", "1402"]
    part = _known_as(monkeypatch, known.model_copy(update={"mounts": known.mounts[:1]}))
    post = Bought(id="block", part=BLOCK, at=InRows(of="sized", named="post"))
    # The post stands on the plate, beside the hole, and holds the part up.
    tall = z - 3.2 - 2
    spots = f'part,4.75,-2.5,{z},"[20, 10.2, 6.4]"\npost,8,-4,{2 + tall / 2},"[6, 8, {tall}]"\n'
    sizes = f"W = 6.0\nL = 8.0\nH = {tall}\n".encode()
    found = _resolved(spots, [part, post], files={SIZES: sizes})
    (one,) = [one for one in found.instances if one.part == "part"]
    assert (one.unsure is None) is sure


def test_a_shaft_s_middle_is_that_of_its_round_and_not_of_its_flat() -> None:
    entry = next(e for e in catalogue.CATALOGUE.values() if e.drawing == "shaft_with_flat")
    sizes = {"radius": 1.5, "length": 45.0, "across_flat": 2.5}
    middle, size = catalogue.body_of(entry, space_of("shaft_with_flat", sizes))
    assert (middle[0], middle[1]) == pytest.approx((0, 0))
    assert size == pytest.approx((3, 3, 45), abs=0.01)


def test_a_rubber_ring_is_drawn_stretched_into_its_groove_with_as_much_rubber(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ring_radius, section = 36.5, 1.5
    known = catalogue.CATALOGUE["polymax", "70X3N70"]
    fixed = {
        "ring_radius": Size(value=ring_radius, source=Standard(name="as bought")),
        "section_radius": Size(value=section, source=Standard(name="as bought")),
    }
    part = _known_as(monkeypatch, known.model_copy(update={"sizes": fixed}))
    wheel = ring(37, 2, 3, square=False)
    found = _resolved("part,0,0,0,\n", [part], plate=wheel)
    drawn = found.parts[1].drawn
    assert drawn is not None
    wide, thin = (drawn.sizes[name].value for name in ("ring_radius", "section_radius"))
    assert wide - thin == pytest.approx(37, abs=0.03)
    assert wide * thin**2 == pytest.approx(ring_radius * section**2, rel=1e-3)
    assert abs(rotation(found.instances[1].rotation)[2][2]) == pytest.approx(1)
    # Round a wheel with corners there is no groove, and no place.
    none = _resolved("part,0,0,0,\n", [part], plate=ring(37, 2, 3))
    assert _kinds(none, "part") == [("not_recorded", 1)]


# -- the assembly's own file ---------------------------------------------------------------------


def test_the_solids_of_the_assembly_s_file_are_taken_apart_where_each_closes() -> None:
    washer = ring(3.5, 1.6, 0.5, (0, 0, 2.25))
    both = solids_in(triangles_of(stl([*PLATE, *washer])))
    assert [len(one) for one in both] == [len(PLATE), len(washer)]
    volume, middle = mass_of(both[0])
    round_part = 96 / 2 * math.sin(2 * math.pi / 96) * 1.7**2
    assert volume == pytest.approx(4 * (400 - round_part), rel=1e-4)
    assert middle == pytest.approx((0, 0, 0), abs=1e-4)
    with pytest.raises(MeshError, match="does not close"):
        solids_in([*PLATE, *washer[:-1]])


def test_a_part_is_found_in_the_assembly_s_file_by_its_number_and_no_solid_is_used_twice() -> None:
    foam = ring(3, 0.5, 2, (0, 0, 3))
    whole = stl([*PLATE, *foam])
    cube = BLOCK.model_copy(update={"sizes": {**BLOCK.sizes, "length": _constant("W")}})

    def named(*numbers: int) -> Resolved:
        one = Bought(id="block", part=cube, at=InAssembly(numbers=numbers))
        return _resolved(bought=[one], assembly=ALL, files={ALL: whole})

    found = named(1)
    assert found.solids["block_1"].bounds == ((-3.0, -3.0, 2.0), (3.0, 3.0, 4.0))
    for wrong, count in (((0,), 1), ((2,), None), ((-1,), None), ((1, 1), 1)):
        assert _kinds(named(*wrong), "block") == [("refused", count)]


def test_a_hole_is_found_with_its_axis_and_a_pin_is_none() -> None:
    (hole,) = holes_of([moved(t, (5, 6, 7), (0, 90, 0)) for t in PLATE])
    assert hole.radius == pytest.approx(1.7, abs=0.01)
    assert abs(hole.way[0]) == pytest.approx(1)
    assert hole.middle == pytest.approx((5, 6, 7), abs=1e-6)
    # The same wall seen from inside the metal is a pin's.
    assert holes_of([(a, c, b) for a, b, c in PLATE]) == []


def test_a_file_that_is_no_stl_file_is_refused() -> None:
    for data in (b"solid plate", stl(PLATE)[:-1], b"\0" * 80 + b"\xff" * 4):
        with pytest.raises(MeshError):
            triangles_of(data)


def test_the_model_file_holds_the_same_triangles() -> None:
    mesh = glb_mesh(glb_of(PLATE))
    assert mesh.triangles == len(PLATE)
    assert mesh.spans((5, 0.1, -9), (0, 0, 1)) == [pytest.approx((7, 11))]


# -- apart from the rest, and which side ---------------------------------------------------------


def test_what_stands_apart_is_placed_only_where_a_part_without_a_place_holds_it() -> None:
    both = "[('a', 'plate', (0, 0, 0), (0, 0, 0)), ('b', 'plate', (0, 0, 50), (0, 0, 0))]"
    kit = Bought(id="kit", part=BLOCK)
    foam = 'foam,0,0,3,"[6, 8, 2]"\n'
    at = _at("foam")
    alone = _resolved(foam, [at], placed=both)
    assert ("refused", 1) in _kinds(alone, "plate")
    held = _resolved(foam, [at, kit], placed=both, held_by={"plate": "kit"})
    assert [one.hangs is None for one in held.instances] == [True, False, True]
    # A gear on a motor's shaft touches the build too, through the gear it turns.
    touching = _resolved(foam, [at, kit], held_by={"block": "kit"})
    assert touching.held_by == {"block": "kit"}
    assert [one.hangs is None for one in touching.instances] == [True, False]
    # A holder that has its own place holds nothing up by word alone.
    placed = _resolved(foam, [at], placed=both, held_by={"plate": "block"})
    assert ("refused", 1) in _kinds(placed, "plate")


@pytest.mark.parametrize(("forward", "side"), [("+x", "right"), ("-x", "left"), ("+y", "middle")])
def test_left_and_right_follow_from_the_front_and_never_from_a_name(
    forward: str, side: str
) -> None:
    both = (
        "[('left plate', 'plate', (0, -15, 0), (0, 0, 0)), "
        "('right plate', 'plate', (0, 15, 0), (0, 0, 0))]"
    )
    found = _resolved('foam,0,0,3,"[8, 6, 2]"\n', placed=both)
    assert not any("left" in one.id or "right" in one.id for one in found.instances)
    build = ((-10.0, -25.0, -2.0), (10.0, 25.0, 2.0))
    called_left = ((-10.0, -25.0, -2.0), (10.0, -5.0, 2.0))
    assert side_of(called_left, build, forward) == side


def test_angles_give_back_the_turn_they_were_made_from() -> None:
    assert len(SQUARE_TURNS) == 24
    for m in (*SQUARE_TURNS, rotation(turn((10, 20, 30))), rotation(turn((170, -80, -100)))):
        for row, wanted in zip(rotation(turn(angles_of(m))), m, strict=True):
            assert row == pytest.approx(wanted, abs=1e-6)


# -- values no guide can hold --------------------------------------------------------------------

LONG = "9" * 400
TERMS = "+".join(["1"] * 3000)


@pytest.mark.parametrize(
    "placed",
    [
        "[('p', 'plate', (0, 0, 0), (0, 0, 361.0))]",
        "[('p', 'plate', (0, 0, 5000.5), (0, 0, 0))]",
        "[('p', 'plate', (0, 0, 4999.0), (0, 0, 0))]",
        "[('p', 'plate', (0, 0, 1e999), (0, 0, 0))]",
        f"[('p', 'plate', (0, 0, {LONG}), (0, 0, 0))]",
        f"[('p', 'plate', (0, 0, {TERMS}), (0, 0, 0))]",
        f"[('p', 'plate', (0, 0, -{LONG}), (0, 0, {LONG}))]",
        "[('p', 'plate', (0, 0), (0, 0, 0))]",
    ],
)
def test_a_pose_no_guide_can_hold_is_a_gap_with_its_reason(placed: str) -> None:
    found = _resolved(placed=placed)
    assert found.instances == []
    assert [one.part for one in found.unplaced if one.part == "plate"] == ["plate"]
    assert [one for one in found.gaps if one.about in ("p", WHERE)]


@pytest.mark.parametrize(
    "row",
    [
        "foam,0,0,6000,",
        "foam,1e999,0,3,",
        f"foam,{LONG},0,3,",
        'foam,0,0,3,"[1e300, 8, 2]"',
        f'foam,0,0,3,"[{LONG}, 8, 2]"',
        'foam,0,0,3,"[-6, 8, 2]"',
        'foam,0,0,3,"[NaN, 8, 2]"',
    ],
)
def test_a_place_no_guide_can_hold_is_a_gap_with_its_reason(row: str) -> None:
    found = _resolved(f"{row}\n", [_at("foam")])
    assert "block_1" not in [one.id for one in found.instances]
    (left,) = [one for one in found.unplaced if one.part == "block"]
    assert left.why


@pytest.mark.parametrize("size", ["0", "-3", "1e300", "1e999", LONG, TERMS, "'wide'"])
def test_a_size_no_guide_can_hold_leaves_the_part_without_a_picture(size: str) -> None:
    text = f"W = {size}\nL = 8.0\nH = 2.0\n".encode()
    found = _resolved("foam,0,0,3,\n", [_at("foam", "spots")], files={SIZES: text})
    (part,) = [one for one in found.parts if one.id == "block"]
    assert part.drawn is None
    assert [one for one in found.gaps if one.about == "block"]


def test_a_part_described_without_its_sizes_is_a_gap_and_has_no_picture() -> None:
    bare = Bought(id="block", part=BLOCK.model_copy(update={"sizes": {}}))
    found = _resolved(bought=[bare])
    (part,) = [one for one in found.parts if one.id == "block"]
    assert part.drawn is None
    assert any(one.about == "block" and "size" in one.text for one in found.gaps)


def test_a_list_to_hold_poses_to_that_is_not_there_is_a_gap() -> None:
    found = _resolved(weighed="elsewhere")
    assert found.instances == []
    assert any(f"no list {LEFT_OUT}" in one.text for one in found.gaps)


@pytest.mark.parametrize("count", [0, -1, 2.5, 10_001, 1e300, int(LONG)])
def test_a_quantity_no_build_takes_is_a_gap_and_no_count(count: float) -> None:
    offer = rig.offer("THING-9", "Thing", ratings=rig.rated(quantity_needed=(count, "1")))
    files = {".physgate/find/mechanical.thing.json": rig.record("mechanical.thing", offer)}
    found = _resolved(bought=[Bought(id="thing", part="THING-9")], files=files)
    assert _left(found).get("thing", "none") is None


@pytest.mark.parametrize("value", [1e300, 1e999, int(LONG), -5, 0])
@pytest.mark.parametrize("name", ["input_voltage", "length", "rated_current", "resistance"])
def test_a_rating_no_guide_can_hold_never_stops_the_rest(name: str, value: float) -> None:
    unit = {"length": "mm", "rated_current": "A", "resistance": "ohm"}.get(name, "V")
    offer = rig.offer("THING-9", "Fuse", ratings=rig.rated(**{name: (value, unit)}))
    files = {".physgate/find/mechanical.thing.json": rig.record("mechanical.thing", offer)}
    found = _resolved(files=files)
    (part,) = [one for one in found.parts if one.id == "part_thing_9"]
    assert part.safety is not None
    assert part.safety.rating is None


# -- the reader's word ---------------------------------------------------------------------------


def test_a_described_part_has_sizes_of_the_run_only() -> None:
    loose = {**BLOCK.sizes, "width": Size(value=6.0, source=Standard(name="my own"))}
    with pytest.raises(ValueError, match="read from the run"):
        Described(**{**BLOCK.model_dump(), "sizes": loose})


@pytest.mark.parametrize(
    ("name", "given", "drawing", "judged"),
    [
        ("Foam block", "none", "plain_block", "none"),
        ("Foam block", "motor", "plain_block", "motor"),
        ("LiPo battery pack", "none", "plain_block", "lithium_battery"),
        ("Battery pack", "battery", "plain_block", "lithium_battery"),
        ("NiMH battery pack", "battery", "plain_block", "battery"),
        ("3S 2200 mAh pack", "none", "plain_block", "lithium_battery"),
        ("Block, 230 V", "battery", "plain_block", "mains"),
        ("Foam roll", "none", "round_cell", "battery"),
    ],
)
def test_a_reader_may_raise_the_kind_of_a_part_and_never_lower_it(
    name: str, given: SafetyCategory, drawing: Drawing, judged: str
) -> None:
    block = Described(name=name, role="bought", category=given, drawing=drawing, sizes=BLOCK.sizes)
    assert block.judged == judged


def test_the_kind_a_part_is_judged_to_be_is_the_one_the_guide_carries() -> None:
    pack = BLOCK.model_copy(update={"name": "3S 2200 mAh pack"})
    (part,) = [
        one for one in _resolved(bought=[Bought(id="pack", part=pack)]).parts if one.id == "pack"
    ]
    assert part.safety is not None
    assert part.safety.category == "lithium_battery"


def test_a_way_forward_that_is_none_is_refused() -> None:
    with pytest.raises((PlaceError, KeyError)):
        side_of(((0, 0, 0), (1, 1, 1)), ((0, 0, 0), (1, 1, 1)), "up")


@pytest.mark.parametrize(("number", "right"), [("SCREW-5", True), ("SCREW-6", False)])
def test_a_wrong_number_for_a_look_alike_part_is_refused(number: str, *, right: bool) -> None:
    offers = {
        "SCREW-5": rig.offer("SCREW-5", "Socket screw ISO 4762 M3 x 16"),
        "SCREW-6": rig.offer("SCREW-6", "Socket screw ISO 7380 M3 x 6"),
    }
    files = {
        f".physgate/find/mechanical.screw_{name[-1]}.json": rig.record(
            f"mechanical.screw_{name[-1]}", one
        )
        for name, one in offers.items()
    }
    named = "ISO 4762 M3x16, frame to plate"
    screw = Bought(id="screw", part=number, at=InRows(of="sized", named=named))
    found = _resolved(f'"{named}",0,0,5,\n', [screw], files=files)
    said = " ".join(one.text for one in found.gaps if one.about == "screw")
    assert ("SCREW-5 on the shopping list has more of its name (16, 4762)" in said) is not right
    assert (_kinds(found, "screw")[0][0] == "refused") is not right
    assert found.numbers["screw"] == number


@pytest.mark.parametrize(("named", "right"), [("M3x6, lid", True), ("M3x16, lid", False)])
def test_a_screw_of_another_length_than_its_row_names_is_given_no_place(
    monkeypatch: pytest.MonkeyPatch, named: str, *, right: bool
) -> None:
    short = catalogue.CATALOGUE["accu", "SSB-M3-6-A2"]
    screw = _known_as(monkeypatch, short).model_copy(update={"at": InRows(of="sized", named=named)})
    found = _resolved(f'"{named}",0,0,5,\n', [screw])
    said = " ".join(one.text for one in found.gaps if one.about == "part")
    assert ("its row says M3 x 16, and it is M3 x 6" in said) is not right
    assert ("its row says" in said) is not right
    assert (("refused", 1) in _kinds(found, "part")) is not right
