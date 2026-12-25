"""The catalogue of bought parts: a picture, sizes and a safety category by maker and part number.

Held here: every size names where it was read, and one of the run's is read from the run at hand
or the part has no picture; the space a part takes ends where its picture does; a part is never
said to be more harmless than its own record says; and one nobody knows has no picture at all.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import guide_writer_rig as rig
import pytest

from physgate.build.guide.check import _pictures
from physgate.build.guide.schema import DRAWN_SIZES, Count, Guide, Part, SafetyCategory
from physgate.build.guide.solids import Shapes
from physgate.build.guide.writer.catalogue import (
    CATALOGUE,
    Entry,
    InRun,
    Page,
    Rating,
    Shown,
    Size,
    Words,
    entry_of,
    judged,
    printed,
    shown,
)
from physgate.build.guide.writer.collect import collect
from physgate.build.guide.writer.facts import Judged
from physgate.build.guide.writer.spaces import SPACES, drilled, space_of

HEAD = b"MITER_HUB_D = 12.0\nMITER_HUB_L = 4.0\nMITER_MOUNT = 14.7\nMITER_TEETH_FROM_APEX = 6.0\n"
PURCHASED = b"PURCHASED = [('battery pack', 0.1, (0.0, 0.0, 95.0), (35.0, 106.0, 18.0), True)]\n"
#: What the words and ratings of each find record say, where a size is read there.
TEXT = "70 mm ID x 3 mm section; 8 x 11.5 mm; 8.2 x 11 mm; 5x20 mm; 6.3 x 32 mm; 5 x 15 mm; "
TEXT += "ground 2.5 mm across; 8 x 8 mm pads to 1.0 mm total"
MM = {
    "length": 10,
    "bore": 3,
    "outer_diameter": 7,
    "width": 3.5,
    "shaft_diameter": 3,
    "thickness": 0.3,
    "diameter": 3,
    "across_flats": 4,
    "thread": 2,
}


def _shown(
    maker: str,
    number: str,
    part: str = TEXT,
    ratings: dict[str, tuple[float, str]] | None = None,
    **files: bytes,
) -> Shown:
    said = {**{name: (value, "mm") for name, value in MM.items()}, "resistance": (10_000.0, "ohm")}
    rated = rig.rated(**(said if ratings is None else ratings))
    offer = rig.offer(number, f"thing, {part}", maker=maker, ratings=rated)
    held: dict[str, bytes | None] = {
        "modules/mechanical/head_params.py": files.get("head", HEAD),
        "modules/mechanical/params.py": files.get("parts", PURCHASED),
        ".physgate/find/part.thing.json": rig.record("part.thing", offer),
    }
    work = rig.work(held)
    (fact,) = [one for one in collect(work, b"").shopping if one.part_number == number]
    return shown(fact, work)


def _faults(one: Shown) -> list[str]:
    part = Part(
        source=one.source,
        id="part",
        name=one.name,
        role=one.role,
        count=Count(value=1, unit="piece"),
        shape=one.shape,
        drawn=one.drawn,
    )
    return _pictures(cast("Guide", SimpleNamespace(parts=(part,))))


@pytest.mark.parametrize(("maker", "number"), sorted(CATALOGUE))
def test_every_known_part_has_a_picture_whose_ends_are_its_space_s(maker: str, number: str) -> None:
    one = _shown(maker, number)
    assert one.entry is CATALOGUE[maker, number]
    assert one.lacks is None
    assert (one.drawn is None) != (one.supply is None)
    if one.drawn is not None:
        assert one.shape
        assert _faults(one) == []
        assert set(one.sizes) == set(DRAWN_SIZES.get(one.drawn.name, ()))


def test_every_size_of_a_known_part_names_the_page_the_standard_or_the_run_it_is_from() -> None:
    for entry in CATALOGUE.values():
        for size in entry.sizes.values():
            said = size.source
            assert isinstance(said, Rating | InRun) == (size.value is None)
            assert not isinstance(said, Page) or said.url.startswith("https://")


def test_words_a_size_is_read_from_hold_its_number() -> None:
    for entry in CATALOGUE.values():
        for name, size in entry.sizes.items():
            if isinstance(size.source, Words) and name != "ring_radius":
                assert size.value is not None
                twice = size.value * (2 if name == "radius" or name == "section_radius" else 1)
                assert f"{twice:g}" in size.source.text


def test_a_size_without_a_source_is_refused() -> None:
    with pytest.raises(ValueError, match="source"):
        Size.model_validate({"value": 3.0, "unit": "mm"})
    with pytest.raises(ValueError, match="read from the run, or"):
        Size(value=3.0, source=Rating(name="length"))


@pytest.mark.parametrize(
    ("maker", "number", "changed", "why"),
    [
        ("accu", "SSC-M3-16-A2", {"ratings": {"mass": (1.0, "kg")}}, "gives no length"),
        ("accu", "SSC-M3-16-A2", {"ratings": {"length": (1.6, "cm")}}, "gives no length"),
        ("polymax", "70X3N70", {"part": "a ring"}, "does not say 70 mm ID"),
        ("vishay dale", "CMF5510K000BEEB", {"ratings": {"mass": (1.0, "kg")}}, "no resistance"),
        ("khk", "SM1-20", {"head": b"MITER_HUB_D = make()\n"}, "states no number MITER_HUB_D"),
        ("gens ace", "GEA222S60X6GT", {"parts": b"PURCHASED = []\n"}, "no number PURCHASED"),
        ("gens ace", "GEA222S60X6GT", {"parts": PURCHASED * 1 + b"PURCHASED = 1\n"}, "no number"),
    ],
)
def test_a_size_the_run_does_not_say_leaves_the_part_without_a_picture(
    maker: str, number: str, changed: dict[str, Any], why: str
) -> None:
    one = _shown(maker, number, **changed)
    assert one.drawn is None
    assert one.shape == ()
    assert one.lacks is not None
    assert why in one.lacks


def _twice(number: str, *offers: dict[str, Any]) -> Shown:
    files: dict[str, bytes | None] = {
        f".physgate/find/part.n{i}.json": rig.record(f"part.n{i}", one)
        for i, one in enumerate(offers)
    }
    work = rig.work(files)
    (fact,) = [one for one in collect(work, b"").shopping if one.part_number == number]
    return shown(fact, work)


@pytest.mark.parametrize("lengths", [(16, 12), (12, 16), (16, 16)])
def test_two_records_with_two_sizes_leave_the_part_without_a_picture(
    lengths: tuple[int, int],
) -> None:
    number = "SSC-M3-16-A2"
    one = _twice(
        number,
        *(
            rig.offer(number, "Screw", maker="Accu", ratings=rig.rated(length=(v, "mm")))
            for v in lengths
        ),
    )
    if lengths[0] == lengths[1]:
        assert one.lacks is None
        return
    assert one.drawn is None
    assert one.lacks is not None
    assert "12 mm and 16 mm" in one.lacks


def test_two_records_whose_words_give_two_sizes_leave_the_part_without_a_picture() -> None:
    texts = ("O-ring 70 mm ID x 3 mm section", "O-ring 72 mm ID x 3 mm section")
    offers = [rig.offer("70X3N70", text, maker="Polymax") for text in texts]
    assert _twice("70X3N70", offers[0], offers[0]).lacks is None
    one = _twice("70X3N70", *offers)
    assert one.drawn is None
    assert "70 mm id x 3 mm section and 72 mm id" in (one.lacks or "")


def test_a_number_two_makers_are_named_for_has_no_picture() -> None:
    offers = [
        rig.offer("SSC-M3-16-A2", "Screw", maker=by, ratings=rig.rated(length=(16, "mm")))
        for by in ("Accu", "Another Works")
    ]
    one = _twice("SSC-M3-16-A2", *offers)
    assert (one.entry, one.drawn) == (None, None)
    assert "two makers" in (one.lacks or "")


def test_the_sizes_are_the_ones_of_the_run_at_hand() -> None:
    parts = PURCHASED.replace(b"106.0", b"87.0")
    one = _shown("Gens Ace", "GEA222S60X6GT", parts=parts)
    assert one.drawn is not None
    assert one.drawn.sizes["length"].value == 87.0
    gear = _shown("KHK (a maker)", "SM1-20", head=HEAD.replace(b"14.7", b"16.0"))
    assert gear.drawn is not None
    assert gear.drawn.sizes["length"].value == 10.0


def test_a_number_is_known_only_of_its_own_maker() -> None:
    assert entry_of("Pololu", "117") is not None
    assert entry_of("Another shop", "117") is None
    one = _shown("Another shop", "117", "a lamp")
    assert one.lacks == "the part number is not in the catalogue"
    assert (one.drawn, one.shape, one.supply) == (None, (), None)
    assert one.name == "thing"


@pytest.mark.parametrize(
    ("known", "read", "said"),
    [
        ("none", "lithium_battery", "lithium_battery"),
        ("none", None, "none"),
        ("fuse", "none", "fuse"),
        ("battery", "lithium_battery", "lithium_battery"),
        ("motor", "motor", "motor"),
    ],
)
def test_a_known_part_is_never_softer_than_its_own_record(
    known: SafetyCategory, read: SafetyCategory | None, said: str
) -> None:
    entry = Entry(name="part", category=known, supply="fuses")
    assert judged(entry, Judged(category=read, why="its text")).category == said


def test_metal_a_made_piece_is_cut_from_is_shown_as_a_sheet_and_warned_of() -> None:
    offer = rig.offer("AL-1", "Aluminium sheet 1.5 mm, 500 x 300 mm", maker="a metal shop")
    work = rig.work({".physgate/find/part.thing.json": rig.record("part.thing", offer)})
    (fact,) = [one for one in collect(work, b"").shopping if one.part_number == "AL-1"]
    assert shown(fact, work).supply is None
    sheet = shown(fact.model_copy(update={"material_of": ("plate",)}), work)
    assert (sheet.supply, sheet.safety.category) == ("metal_sheet", "cut_metal")
    shaft = _shown("xometry", "tilt_shaft-17-4PH-H1025")
    assert shaft.safety.category == "cut_metal"


def test_a_pin_is_named_by_what_is_printed_at_it() -> None:
    board = entry_of("Arduino", "A000053")
    assert printed(board, "J5-14", "D9") == "9"
    assert printed(board, "J6-14", "A0") == "A0"
    assert printed(None, "3", None) == "3"


def test_every_drawing_has_a_space_and_a_screw_goes_through_the_holes_of_one() -> None:
    assert set(DRAWN_SIZES) <= set(SPACES)
    switch = Shapes(space_of("lever_switch", {}))
    along = (0.0, 0.0, 1.0)
    for x in (-4.75, 4.75):
        assert not switch.spans((x + 0.9, 2.5, 0.0), along)
        assert switch.spans((x + 1.4, 2.5, 0.0), along)
    camera = Shapes(space_of("camera_module_3", {}))
    assert not camera.spans((10.5, 2.57, 0.0), along)
    whole = Shapes(drilled((10, 10, 1), [], 1))
    assert whole.bounds == ((-5.0, -5.0, -0.5), (5.0, 5.0, 0.5))


@pytest.mark.parametrize(
    ("maker", "number"), [("pololu", "1402"), ("raspberry pi", "SC0872"), ("sharp", "GP2Y0A21YK0F")]
)
def test_a_part_s_own_screw_holes_are_open_in_its_space(maker: str, number: str) -> None:
    one = _shown(maker, number)
    assert one.entry is not None
    assert one.entry.mounts
    for mount in one.entry.mounts:
        assert not Shapes(one.shape).spans(mount.at, mount.way)


@pytest.mark.parametrize(
    ("ratings", "power"),
    [
        ({"power": (0.25, "W")}, 0.25),
        ({"power": (0.25, "W"), "power_rating": (0.25, "W")}, 0.25),
        ({"power": (0.25, "W"), "rated_power": (3, "W")}, None),
        ({"power": (250, "mW")}, None),
        ({}, None),
    ],
)
def test_a_resistor_carries_the_power_its_record_states(
    ratings: dict[str, tuple[float, str]], power: float | None
) -> None:
    one = _shown(
        "vishay dale", "CMF5510K000BEEB", ratings={"resistance": (10_000, "ohm"), **ratings}
    )
    assert one.drawn is not None
    assert (None if one.drawn.power is None else one.drawn.power.value) == power


@pytest.mark.parametrize("maker", ["AMASS", "Changzhou Amass Electronics"])
@pytest.mark.parametrize(
    ("number", "drawing", "said"),
    [
        ("XT60-F", "xt60_holes", "two holes"),
        ("XT60H-F", "xt60_holes", "two holes"),
        ("XT60-M", "xt60_socket", "two pins"),
        ("XT60H-M", "xt60_socket", "two pins"),
    ],
)
def test_the_picture_and_the_name_of_an_xt60_half_are_what_its_number_says(
    maker: str, number: str, drawing: str, said: str
) -> None:
    entry = entry_of(maker, number)
    assert entry is not None
    assert (entry.drawing, said in entry.name) == (drawing, True)


def test_a_pair_of_xt60_halves_says_which_of_the_two_is_shown() -> None:
    entry = entry_of("SparkFun Electronics", "PRT-10474")
    assert entry is not None
    assert entry.drawing == "xt60_socket"
    assert "the one with pins is shown" in entry.name
