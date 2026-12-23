"""The fastener table: each row from a source that was opened, and nothing drawn from memory.

The numbers are held three ways: rows read again here from the standards' pages, the relations
the standards state between them (a coarse thread's minor diameter follows from its pitch), and
the order they grow in. A slip of one digit in the table breaks at least one.
"""

from __future__ import annotations

import json
import re
from types import ModuleType

import pytest
from assembly_records import full, helper, mm

SIZES = ("M1.6", "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12")


@pytest.fixture(scope="module")
def table() -> ModuleType:
    helper("result_file")
    return helper("fastener_table")


@pytest.mark.parametrize(
    ("standard", "size", "expected"),
    [
        ("ISO 4762", "M2", {"head_diameter": 3.8, "head_height": 2.0}),
        ("ISO 4762", "M3", {"head_diameter": 5.5, "head_height": 3.0}),
        ("ISO 4762", "M12", {"head_diameter": 18.0, "head_height": 12.0}),
        ("ISO 7380-1", "M3", {"head_diameter": 5.7, "head_height": 1.65}),
        ("ISO 4032", "M3", {"across_flats": 5.5, "height": 2.4, "least_height": 2.15}),
        ("ISO 10511", "M3", {"across_flats": 5.5, "height": 3.9, "least_height": 1.55}),
        ("ISO 7089", "M3", {"inner_diameter": 3.2, "outer_diameter": 7.0, "thickness": 0.5}),
        ("ISO 4029", "M3", {}),
    ],
)
def test_a_row_holds_the_sizes_its_source_prints(
    table: ModuleType, standard: str, size: str, expected: dict[str, float]
) -> None:
    kind = table.STANDARDS[standard].kind
    row = table.row(standard, size, kind)
    assert row.sizes == expected
    assert row.standard == standard and row.size == size


def test_a_thread_s_row_holds_its_basic_sizes_and_clearance_holes(table: ModuleType) -> None:
    m3 = table.thread("M3")
    assert (m3.diameter, m3.pitch, m3.pitch_diameter, m3.minor_diameter) == (3, 0.5, 2.675, 2.459)
    assert m3.clearance == {"fine": 3.2, "medium": 3.4, "coarse": 3.6}
    assert table.thread("M2").clearance["fine"] == 2.2


def test_every_row_names_a_source_that_says_its_edition_its_place_and_when_it_was_read(
    table: ModuleType,
) -> None:
    rows = [
        table.row(name, size, standard.kind)
        for name, standard in table.STANDARDS.items()
        for size in standard.rows
    ]
    assert len(rows) >= 50
    for row in rows:
        source = row.source
        assert re.search(r"\d{4}", source["title"]), row
        assert source["where"] and source["url"].startswith("https://"), row
        assert source["accessed"] == "2026-12-23"
        # A page made anew for every reader has no digest that could be checked again.
        if source["publisher"].startswith("Fasten.it"):
            assert "sha256" not in source and "read" in source["note"]
        else:
            assert re.fullmatch(r"[0-9a-f]{64}", source["sha256"])
    used = {s.source for s in table.STANDARDS.values()} | set(table.THREAD_SOURCES)
    assert set(table.SOURCES) == used | {"iso286", "engagement"}


def test_every_screw_has_the_lengths_its_source_lists_and_a_nut_has_none(
    table: ModuleType,
) -> None:
    for name, standard in table.STANDARDS.items():
        for size in standard.rows:
            lengths = table.row(name, size, standard.kind).lengths
            if standard.kind != "screw":
                assert lengths is None
                continue
            shortest, longest = lengths
            assert 0 < shortest < longest, (name, size)
    assert table.row("ISO 4762", "M3", "screw").lengths == (5, 30)
    assert table.row("ISO 7380-1", "M3", "screw").lengths == (5, 30)
    assert table.row("ISO 4029", "M3", "screw").lengths == (3, 16)


def test_a_thin_nut_is_in_the_table_with_the_sizes_its_source_prints(table: ModuleType) -> None:
    thin = table.row("ISO 4035", "M2", "nut")
    assert thin.sizes == {"across_flats": 4.0, "height": 1.2, "least_height": 0.95}
    for size in SIZES:
        assert (
            table.row("ISO 4035", size, "nut").sizes["height"]
            < (table.row("ISO 4032", size, "nut").sizes["height"])
        )


def test_the_thread_sizes_agree_with_the_standard_s_own_formulas(table: ModuleType) -> None:
    assert tuple(table.THREADS) == SIZES
    for size in SIZES:
        thread = table.thread(size)
        assert f"M{thread.diameter:g}" == size
        # ISO 724: D2 = D - 0.6495 P and D1 = D - 1.0825 P, rounded to the third decimal.
        assert thread.pitch_diameter == pytest.approx(
            thread.diameter - 0.6495 * thread.pitch, abs=1.1e-3
        )
        assert thread.minor_diameter == pytest.approx(
            thread.diameter - 1.0825 * thread.pitch, abs=1.1e-3
        )
        holes = thread.clearance
        assert thread.diameter < holes["fine"] < holes["medium"] < holes["coarse"]


def test_the_sizes_of_each_standard_grow_with_the_thread_and_fit_around_it(
    table: ModuleType,
) -> None:
    for name, standard in table.STANDARDS.items():
        rows = [
            (table.thread(size), table.row(name, size, standard.kind)) for size in standard.rows
        ]
        assert rows, name
        for column in standard.columns:
            values = [row.sizes[column] for _, row in rows]
            assert values == sorted(values), (name, column)
        for thread, row in rows:
            for column in ("head_diameter", "across_flats", "inner_diameter"):
                assert row.sizes.get(column, 99) > thread.diameter, (name, row.size)
    for size in SIZES:
        # ISO 4762: a socket head is as high as its thread is wide.
        head = table.row("ISO 4762", size, "screw").sizes
        assert head["head_height"] == table.thread(size).diameter


@pytest.mark.parametrize(
    ("standard", "size", "kind"),
    [
        ("ISO 9999", "M3", "screw"),
        ("iso 4762", "M3", "screw"),
        ("ISO 4762", "M7", "screw"),
        ("ISO 4762", "3", "screw"),
        ("ISO 10511", "M2", "nut"),
        ("ISO 7380-1", "M2", "screw"),
        # A nut is no screw, and a washer no nut.
        ("ISO 4032", "M3", "screw"),
        ("ISO 7089", "M3", "nut"),
    ],
)
def test_a_standard_or_a_size_that_is_not_in_the_table_is_an_error_that_says_what_is(
    table: ModuleType, standard: str, size: str, kind: str
) -> None:
    with pytest.raises(table.HelperRefusedError, match="M12|ISO 4762|ISO 4032"):
        table.row(standard, size, kind)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("standard", "ISO 9999"),
        ("size", "M7"),
        ("nut", {"standard": "ISO 9999", "at": {"value": 6, "unit": "mm"}, "flat": None}),
        ("washers", [{"standard": "ISO 9999", "under": "head"}]),
    ],
)
def test_a_record_naming_a_fastener_the_table_does_not_hold_is_refused(
    table: ModuleType, field: str, value: object
) -> None:
    reader = helper("assembly_record")
    given = full()
    given["fasteners"][0][field] = value
    with pytest.raises(reader.HelperRefusedError, match="sw_1"):
        reader.parse(json.dumps(given))


def test_a_set_screw_has_no_head_so_a_washer_under_one_is_refused(table: ModuleType) -> None:
    reader = helper("assembly_record")
    given = full()
    given["fasteners"][0] |= {"standard": "ISO 4029", "nut": None, "length": mm(10)}
    with pytest.raises(reader.HelperRefusedError, match="no head"):
        reader.parse(json.dumps(given))
    given["fasteners"][0]["washers"] = []
    assert reader.parse(json.dumps(given)).fasteners[0].standard == "ISO 4029"


def test_a_length_no_source_lists_is_named_with_the_ones_it_does(table: ModuleType) -> None:
    for length in (5, 8, 30):
        assert table.unlisted("ISO 4762", "M3", length) == ""
    # Sold, and past the source's range; and inside it, and not made.
    assert "from 5 to 30 mm" in table.unlisted("ISO 4762", "M3", 35)
    assert "16 to 20 mm" in table.unlisted("ISO 4762", "M3", 17)


def test_the_tightest_press_fit_is_the_table_s_for_the_diameter_and_none_past_it(
    table: ModuleType,
) -> None:
    # ISO 286-2, Table 29, u6 upper: above 3 up to and including 6 is 31 um.
    assert [table.tightest(d) for d in (3, 3.001, 6, 10, 18, 120)] == [
        0.024,
        0.031,
        0.031,
        0.037,
        0.044,
        0.166,
    ]
    assert table.tightest(121) == 0


def test_every_limit_that_comes_from_a_source_is_listed_with_it(table: ModuleType) -> None:
    found = {one["limit"]: one for one in table.limits()}
    assert found["the widest clearance hole for M2"]["value"] == 2.6
    assert found["the tightest press fit up to 6 mm across"]["value"] == 0.031
    assert found["the least thread in steel, in diameters of the screw"]["value"] == 1.0
    assert "own choice" in found["the least thread in plastic, in diameters of the screw"]["source"]
    assert len(found) == len(table.THREADS) + len(table.ENGAGEMENT) + len(table.TIGHTEST)
    assert all(one["source"] and one["unit"] in ("mm", "1") for one in found.values())
