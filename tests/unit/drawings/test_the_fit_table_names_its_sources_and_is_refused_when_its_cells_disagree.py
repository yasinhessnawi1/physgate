"""The fit table names its sources, is pinned by sha256, and is refused when its cells disagree.

The table holds each class's limit deviations as ISO 286-2 tabulates them and each letter's
fundamental deviation and each grade as ISO 286-1 tabulates them; it is read only when the two
agree in every cell, and only when each tag's fit is the kind of fit the tag says in every range
(ISO 286-1 clause 4.10). Its schema is closed: an unknown field, a bare number, a deviation in
another unit or as a fraction, a missing range or tag, and a tag outside the vocabulary are all
refused.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from physgate.build.drawings import fits
from physgate.build.drawings.fits import (
    CLASSES,
    EDITION_LIMIT,
    LIMIT,
    RANGES,
    TABLE_FILE,
    TABLE_SHA256,
    TAGS,
    FitTableError,
    character_of,
    citation,
    parse_table,
    read_table,
    shipped_table,
)


def shipped() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(TABLE_FILE.read_bytes())
    return data


def refused(data: dict[str, Any]) -> str:
    with pytest.raises(FitTableError) as raised:
        parse_table(json.dumps(data).encode())
    return str(raised.value)


def test_the_shipped_table_is_the_pinned_one_by_sha256() -> None:
    assert hashlib.sha256(TABLE_FILE.read_bytes()).hexdigest() == TABLE_SHA256
    loaded = shipped_table()
    assert loaded.sha256 == TABLE_SHA256


def test_the_sha256_is_taken_over_the_very_bytes_parsed() -> None:
    data = TABLE_FILE.read_bytes() + b"\n"
    assert parse_table(data).sha256 == hashlib.sha256(data).hexdigest() != TABLE_SHA256


def test_a_changed_table_file_is_refused_as_the_shipped_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = tmp_path / "iso286.json"
    data = shipped()
    data["tags"]["sliding"]["reason"] += " (edited)"
    changed.write_text(json.dumps(data), encoding="utf-8")
    assert read_table(changed).table.tags["sliding"].reason.endswith("(edited)")
    monkeypatch.setattr(fits, "TABLE_FILE", changed)
    with pytest.raises(FitTableError, match="without the pin"):
        shipped_table()


def test_the_table_states_its_source_edition_and_limit() -> None:
    table = shipped_table().table
    assert table.limit == LIMIT
    assert table.edition_limit == EDITION_LIMIT
    assert EDITION_LIMIT == (
        "values agree with the 2010 text in all 100 cells, read from an uploaded copy"
    )
    assert EDITION_LIMIT in citation(table)
    assert LIMIT in citation(table)
    assert "1988" in table.edition
    assert "2010 edition's own pages were not opened" in table.edition
    for name, source in table.sources.items():
        assert source.url.startswith("https://"), name
        assert source.accessed == "2026-11-30", name
    used = {g.source for g in table.grades.values()} | {c.source for c in table.classes.values()}
    assert used == {"is919-1", "is919-2"}
    assert {t.source for t in table.tags.values()} == {"is1821", "preferred-fits"}


def test_the_shipped_table_names_its_check_against_the_2010_text_and_its_100_cells() -> None:
    said = shipped_table().table.edition_limit
    assert "2010 text" in said
    assert "all 100 cells" in said
    assert "1988" not in said
    data = shipped()
    cells = sum(len(g["values"]) for g in data["grades"].values())
    cells += sum(len(d["values"]) for d in data["fundamental_deviations"].values())
    cells += sum(len(c["upper"]) + len(c["lower"]) for c in data["classes"].values())
    assert cells == 100  # noqa: PLR2004 - the 100 cells the edition limit names


def test_every_value_is_whole_micrometres_with_its_unit_and_every_edge_millimetres() -> None:
    data = shipped()
    cells = [g["values"] for g in data["grades"].values()]
    cells += [d["values"] for d in data["fundamental_deviations"].values()]
    cells += [c[k] for c in data["classes"].values() for k in ("upper", "lower")]
    assert len(cells) == 3 + 5 + 2 * len(CLASSES)
    for row in cells:
        assert sorted(row) == sorted(RANGES)
        for cell in row.values():
            assert set(cell) == {"value", "unit"}
            assert cell["unit"] == "um"
            assert isinstance(cell["value"], int)
    for held in data["ranges"]:
        assert held["above"]["unit"] == held["up_to_and_including"]["unit"] == "mm"


def test_the_ranges_run_edge_to_edge_from_three_to_fifty_millimetres() -> None:
    ranges = shipped_table().table.ranges
    assert [r.id for r in ranges] == list(RANGES)
    assert ranges[0].above.value == 3
    assert ranges[-1].up_to_and_including.value == 50
    for low, high in zip(ranges, ranges[1:], strict=False):
        assert low.up_to_and_including == high.above


@pytest.mark.parametrize(
    ("where", "cell"),
    [
        (("classes", "p6", "lower", "3-6"), 13),
        (("classes", "H7", "upper", "30-50"), 24),
        (("classes", "g6", "upper", "10-18"), -5),
        (("classes", "k6", "upper", "18-30"), 14),
        (("classes", "h6", "lower", "6-10"), -8),
        (("classes", "H13", "upper", "18-30"), 33),
        (("grades", "IT6", "values", "30-50"), 15),
        (("fundamental_deviations", "k", "values", "18-30"), 1),
        (("fundamental_deviations", "H", "values", "3-6"), 1),
    ],
)
def test_one_cell_that_disagrees_with_the_other_part_of_the_standard_is_refused(
    where: tuple[str, str, str, str], cell: int
) -> None:
    data = shipped()
    data[where[0]][where[1]][where[2]][where[3]]["value"] = cell
    message = refused(data)
    assert f"in {where[3]} mm" in message


def test_a_tag_whose_fit_is_not_the_kind_it_says_is_refused() -> None:
    data = shipped()
    data["tags"]["press_fit"]["mate"] = "k6"
    assert "tag press_fit says interference, and H7/k6 is a transition fit" in refused(data)
    data = shipped()
    data["tags"]["sliding"]["character"] = "transition"
    assert "tag sliding says transition" in refused(data)


def test_a_tag_that_puts_a_shaft_s_class_on_the_hole_is_refused() -> None:
    data = shipped()
    data["tags"]["screw_clearance"]["hole"] = "h6"
    assert "puts the class h6 on the hole" in refused(data)


def test_a_mate_without_a_kind_of_fit_is_refused() -> None:
    data = shipped()
    data["tags"]["screw_clearance"]["mate"] = "g6"
    assert "a mate or a kind of fit without the other" in refused(data)


def test_a_grade_a_deviation_is_not_given_for_is_refused() -> None:
    data = shipped()
    data["fundamental_deviations"]["H"]["for_grades"] = "IT4 to IT7"
    assert "deviation H is not given for grade IT13" in refused(data)
    data = shipped()
    data["classes"]["k6"]["grade"] = "IT7"
    assert "class k6 is of letter k and grade IT7" in refused(data)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda d: d.update(extra=1), "extra"),
        (lambda d: d["classes"]["H7"]["upper"].update({"3-6": 12}), "3-6"),
        (lambda d: d["classes"]["H7"]["upper"]["3-6"].update(unit="mm"), "unit"),
        (lambda d: d["classes"]["H7"]["upper"]["3-6"].update(value=12.0), "value"),
        (lambda d: d["classes"]["H7"]["upper"]["3-6"].update(value="12"), "value"),
        (lambda d: d["classes"]["H7"]["upper"].pop("30-50"), "no value for 30-50"),
        (
            lambda d: d["classes"]["H7"]["upper"].update({"50-80": {"value": 1, "unit": "um"}}),
            "50-80",
        ),
        (lambda d: d["tags"].pop("press_fit"), "no press_fit"),
        (lambda d: d["tags"].update(glued=d["tags"]["sliding"]), "glued"),
        (lambda d: d["classes"].update(H8=d["classes"]["H7"]), "H8"),
        (lambda d: d.update(limit="checked against the standard"), "limit"),
        (lambda d: d.update(edition_limit="the 2010 edition"), "edition_limit"),
        (lambda d: d.pop("edition_limit"), "edition_limit"),
        (lambda d: d["ranges"].pop(), "the ranges are"),
        (lambda d: d["ranges"][0]["above"].update(value=2), "range 3-6 runs from 2"),
        (lambda d: d["tags"]["sliding"].update(source="handbook"), "cites handbook"),
        (lambda d: d["sources"]["is919-1"].update(accessed="30.11.2026"), "accessed"),
    ],
)
def test_the_table_s_schema_is_closed(change: Any, said: str) -> None:  # noqa: ANN401
    data = shipped()
    change(data)
    assert said in refused(data)


def test_a_table_that_is_not_json_is_refused() -> None:
    with pytest.raises(FitTableError, match="not one this version reads"):
        parse_table(b"{not json")


def test_the_kind_of_fit_follows_the_standard_s_definitions_with_equality_included() -> None:
    # ISO 286-1 clause 4.10: equal limits are the extreme case of a clearance or interference fit.
    # Each class is given as (lower, upper): H7 against h6, the hole's smallest size the shaft's
    # largest, is a clearance fit.
    assert character_of((0, 12), (-8, 0)) == "clearance"
    assert character_of((0, 12), (12, 20)) == "interference"
    assert character_of((0, 12), (1, 9)) == "transition"
    assert character_of((0, 12), (-4, -12)) == "clearance"
    assert character_of((0, 12), (11, 20)) == "transition"


def test_every_class_and_tag_is_there_and_no_other() -> None:
    table = shipped_table().table
    assert set(table.classes) == set(CLASSES)
    assert set(table.tags) == set(TAGS)
