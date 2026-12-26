"""A bought part the run gave no place stands where its placed neighbours meet it, or nowhere.

The part is a block with three screw holes and a shaft, and the pieces that go on it are plates
with a hole each, above and below. The run gives the plates their places and says nothing of the
block's.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest
from test_every_part_goes_where_the_run_recorded_it_or_is_listed_without_a_place import (
    BLOCK,
    _kinds,
    _resolved,
)

from physgate.build.guide.schema import FittedAfter
from physgate.build.guide.solids import Vec
from physgate.build.guide.writer import catalogue, mates, places
from physgate.build.guide.writer.catalogue import Entry, Mates, Page, Size
from physgate.build.guide.writer.meshes import Hole
from physgate.build.guide.writer.places import EITHER_WAY, SQUARE_TURNS, Resolved
from physgate.build.guide.writer.references import Bought, InRows, Quote

PAGE = Page(title="A made-up drawing", url="https://parts.example/drawing")
MODEL = "a" * 64
#: Three holes that are the same after no turn but none.
CORNERS: tuple[Vec, ...] = ((0.0, 0.0, 0.0), (25.0, 0.0, 0.0), (0.0, 40.0, 0.0))
ONE = Bought(id="motor", part="SCREW-3")
NOTES = "modules/mechanical/notes.md"
SAID = "The motor fits either way up."


def _mates(holes: tuple[Vec, ...] = CORNERS) -> Mates:
    return Mates(
        model=MODEL, page=PAGE, way=(0.0, 0.0, 1.0), holes=holes, least=3.0, most=3.6,
        shaft=(0.0, 0.0, 0.0), shaft_radius=1.6, faces=(0.0, 10.0),
    )  # fmt: skip


def _plates(spots: Sequence[Vec]) -> str:
    return str([(f"p{i}", "plate", spot, (0.0, 0.0, 0.0)) for i, spot in enumerate(spots)])


#: A plate is 4 mm thick: one under each hole, and one over the first.
ROUND_IT: tuple[Vec, ...] = ((0, 0, -7), (25, 0, -7), (0, 40, -7), (0, 0, 7))
#: The same two holes above and below: the block meets them whichever way it is turned.
BOTH_WAYS: tuple[Vec, ...] = ((0, 0, -7), (25, 0, -7), (0, 0, 7), (25, 0, 7))


@pytest.fixture(autouse=True)
def _known(monkeypatch: pytest.MonkeyPatch) -> None:
    _know(monkeypatch, _mates())


def _know(monkeypatch: pytest.MonkeyPatch, held: Mates | None) -> None:
    sizes = {name: Size(value=10.0, source=PAGE) for name in ("width", "length", "height")}
    entry = Entry(name="Motor", category="none", drawing="plain_block", sizes=sizes, mates=held)
    known = {("example", "SCREW-3"): entry}
    monkeypatch.setattr(catalogue, "CATALOGUE", known)
    monkeypatch.setattr(places, "CATALOGUE", known)


def _fitted(
    spots: Sequence[Vec] = ROUND_IT,
    bought: Sequence[Bought] = (ONE,),
    table: str = "",
    **given: Any,  # noqa: ANN401
) -> Resolved:
    named = {"modules/mechanical/models.csv": f"file,digest\nmotor.step,{MODEL}\n".encode()}
    files = {**named, **given.pop("files", {})}
    return _resolved(table, bought, placed=_plates(spots), files=files, **given)


def test_it_stands_where_every_neighbour_meets_it_and_says_how_nearly() -> None:
    found = _fitted()
    (one,) = [i for i in found.instances if i.part == "motor"]
    assert one.position.value == pytest.approx((0, 0, -5), abs=0.01)
    assert isinstance(one.source, FittedAfter)
    assert len(one.source.to) == 4
    assert one.source.residual.value <= 0.01
    assert one.unsure is None
    assert _kinds(found, "motor") == [("fitted", 1)]


def test_what_it_is_off_by_is_the_furthest_neighbour_s_distance() -> None:
    off = ((0, 0, -7), (25.2, 0, -7), (0, 40, -7), (0, 0, 7))
    (one,) = [i for i in _fitted(off).instances if i.part == "motor"]
    assert isinstance(one.source, FittedAfter)
    assert one.source.residual.value == pytest.approx(0.2, abs=0.01)


@pytest.mark.parametrize(
    "spots",
    [
        pytest.param(((0, 0, -7), (25.5, 0, -7), (0, 40, -7), (0, 0, 7)), id="a hole is beside"),
        pytest.param(((0, 0, -7), (25, 0, -7), (0, 40, -7), (0, 0, 8)), id="a face stands off"),
        pytest.param(((0, 0, -7), (25, 0, -7), (0, 40, -7)), id="nothing on its other face"),
        pytest.param(((0, 0, -7), (0, 0, 7)), id="too few holes"),
    ],
)
def test_a_fit_that_is_not_whole_gives_no_place(spots: Sequence[Vec]) -> None:
    found = _fitted(spots)
    assert _kinds(found, "motor") == [("not_recorded", 1)]
    assert "meet" in found.unplaced[0].why


def test_a_fit_that_is_not_the_only_one_gives_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    _know(monkeypatch, _mates(CORNERS[:2]))
    found = _fitted(BOTH_WAYS)
    assert _kinds(found, "motor") == [("not_recorded", 1)]
    assert "ways, and no record says which" in found.unplaced[0].why


def test_a_run_that_says_either_way_fits_settles_it_in_the_program_s_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _know(monkeypatch, _mates(CORNERS[:2]))
    notes = {"modules/mechanical/notes.md": f"# Notes\n\n{SAID}\n".encode()}
    quote = Quote(file="modules/mechanical/notes.md", line=3, text=SAID)
    said = ONE.model_copy(update={"either": quote})
    found = _fitted(BOTH_WAYS, [said], files=notes)
    (one,) = [i for i in found.instances if i.part == "motor"]
    assert one.unsure == EITHER_WAY
    for wrong in ({"line": 1}, {"text": "The motor fits any way at all."}, {"file": "nowhere.md"}):
        other = said.model_copy(update={"either": quote.model_copy(update=wrong)})
        refused = _fitted(BOTH_WAYS, [other], files=notes)
        assert _kinds(refused, "motor") == [("not_recorded", 1)]


@pytest.mark.parametrize(
    "said",
    [
        # What the pan-tilt's own notes say: the way must be found first.
        "The motor fits either way up; find which side lies down before assembly.",
        "The motor fits either way up, but only one way is right.",
        "Whether the motor fits either way up is not known.",
        "Check that the motor fits either way up.",
        "The plate fits either way up.",
        "It fits either way up.",
        "The motor is fitted here.",
        "Does the motor fit? It goes either way?",
    ],
)
@pytest.mark.parametrize("quoted", ["whole", "claim"])
def test_a_sentence_that_leaves_the_way_open_settles_nothing(
    monkeypatch: pytest.MonkeyPatch, said: str, quoted: str
) -> None:
    _know(monkeypatch, _mates(CORNERS[:2]))
    text = "fits either way" if quoted == "claim" and "fits either way" in said else said
    quote = Quote(file=NOTES, line=3, text=text)
    one = ONE.model_copy(update={"either": quote})
    found = _fitted(BOTH_WAYS, [one], files={NOTES: f"# Motor notes\n\n{said}\n".encode()})
    assert [i for i in found.instances if i.part == "motor"] == []
    assert "find out which way round it goes before" in found.unplaced[0].why
    assert any("find out which way round" in gap.text for gap in found.gaps)


def test_the_rest_of_a_sentence_on_the_next_line_is_read_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _know(monkeypatch, _mates(CORNERS[:2]))
    lines = ["# Motor", SAID, "It stays.", "", "The motor fits either way", "up, but"]
    files = {NOTES: "\n".join(lines).encode()}

    def placed(line: int, text: str) -> bool:
        quote = Quote(file=NOTES, line=line, text=text)
        found = _fitted(BOTH_WAYS, [ONE.model_copy(update={"either": quote})], files=files)
        return "motor" in [one.part for one in found.instances]

    assert placed(2, SAID)
    assert not placed(5, "The motor fits either way")


def test_it_is_not_put_into_another_part() -> None:
    inside = Bought(id="block", part=BLOCK, at=InRows(of="sized", named="block"))
    found = _fitted(bought=[inside, ONE], table='block,2,0,-4,"[6, 8, 2]"\n')
    assert _kinds(found, "motor") == [("not_recorded", 1)]
    assert "inside another part" in next(u for u in found.unplaced if u.part == "motor").why


def test_a_part_nobody_measured_the_holes_of_has_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    _know(monkeypatch, None)
    assert _kinds(_fitted(), "motor") == [("not_recorded", None)]


def test_it_is_placed_only_where_the_run_has_one_of_it() -> None:
    # Two rows name the maker's model of it, and one place cannot be both.
    twice = {"modules/mechanical/models.csv": f"file,digest\na,{MODEL}\nb,{MODEL}\n".encode()}
    assert _kinds(_fitted(files=twice), "motor") == [("not_recorded", 2)]
    none = {"modules/mechanical/models.csv": b"file,digest\n"}
    assert _kinds(_fitted(files=none), "motor") == [("not_recorded", None)]


def _holes(spots: Sequence[Vec], radius: float = 1.7) -> dict[str, list[Hole]]:
    return {
        str(i): [Hole((x, y, z - 2), (x, y, z + 2), radius)] for i, (x, y, z) in enumerate(spots)
    }


def test_a_shaft_needs_a_hole_that_takes_it() -> None:
    assert len(mates.stands(_mates(), _holes(ROUND_IT), SQUARE_TURNS)) == 1
    assert mates.stands(_mates(), _holes(ROUND_IT, 1.77), SQUARE_TURNS) == ()
    assert mates.stands(_mates(), _holes(ROUND_IT, 1.55), SQUARE_TURNS) == ()


def test_two_holes_do_not_say_where_a_part_stands() -> None:
    assert mates.stands(_mates(), _holes([(0, 0, -7), (0, 0, 7)]), SQUARE_TURNS) == ()


def test_a_neighbour_s_hole_half_over_one_of_the_part_s_rules_the_place_out() -> None:
    beside = [*ROUND_IT[:1], (25.5, 0, -7), *ROUND_IT[2:]]
    found = mates.stands(_mates(), _holes(beside), SQUARE_TURNS)
    assert all(one.turn != ((1, 0, 0), (0, 1, 0), (0, 0, 1)) for one in found)
    assert found
