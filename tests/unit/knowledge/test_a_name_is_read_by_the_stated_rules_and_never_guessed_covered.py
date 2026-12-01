"""A name a plan gives is read by the stated rules and matched exactly, never by likeness.

The first table holds each rule of the reading: case and Unicode form, separators between a letter
and a digit (which carries a unit written after its number), between two digits, between two
letters, and beside other characters. The second holds how a read name splits into a body, parts
and a year. The third holds the verdicts against the fixture index beside these tests: what is
covered, by which entry and by which rule; what is not, above all the near misses (a sibling part,
a grade or ordering suffix, a maker's name, a part or year the entry does not cover, a component
read as if it were a standard); and what is ambiguous (nothing left, a list of names, two entries
equally specific). A near miss that came out covered would skip research a module needed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.knowledge.index import (
    Designation,
    KnowledgeIndex,
    designation,
    digest_of,
    load_index,
    normalise,
)

FIXTURE = Path(__file__).resolve().parent / "index_fixture"


@pytest.fixture(scope="module")
def index() -> KnowledgeIndex:
    return load_index(FIXTURE / "index.toml", FIXTURE / "knowledge")


@pytest.mark.parametrize(
    ("written", "read"),
    [
        # Case, and the Unicode compatibility form (full-width letters and digits, a superscript).
        ("DRV8838", "drv8838"),
        ("ＤＲＶ８８３８", "drv8838"),
        ("I²C", "i2c"),
        # Space at either end, and a run of separators, count for nothing or once.
        ("  DRV8838  ", "drv8838"),
        ("MISRA  C", "misra c"),
        ("MISRA -_ C", "misra c"),
        # Between a letter and a digit a separator means nothing ...
        ("MPU-6000", "mpu6000"),
        ("MPU 6000", "mpu6000"),
        ("MPU_6000", "mpu6000"),
        ("Balboa 32U4", "balboa32u4"),
        ("ICM-42688-P", "icm42688p"),
        # ... so a unit written after its number reads the same with or without the space.
        ("2300 mAh", "2300mah"),
        ("HPCB 6 V", "hpcb6v"),
        # Between two digits a separator is kept, as one hyphen, whatever dash it was.
        ("ISO 75-2", "iso75-2"),
        ("ISO 75 2", "iso75-2"),
        ("ISO 75–2", "iso75-2"),
        ("ISO 75−2", "iso75-2"),
        ("ISO 752", "iso752"),
        # Between two letters a separator is kept, as one space.
        ("MISRA-C:2012", "misra c:2012"),
        ("MISRAC:2012", "misrac:2012"),
        # Any other character is kept, and a separator beside one means nothing.
        ("ISO / IEC / IEEE 15288", "iso/iec/ieee15288"),
        ("MISRA C : 2012", "misra c:2012"),
        ("50:1", "50:1"),
        ("LM1117-3.3", "lm1117-3.3"),
        # Nothing left.
        ("—", ""),
        ("   ", ""),
    ],
)
def test_each_rule_of_the_reading_gives_its_read_form(written: str, read: str) -> None:
    assert normalise(written) == read


@pytest.mark.parametrize(
    ("read", "split"),
    [
        ("iso527-2:2012", Designation(base="iso527", parts=("2",), year="2012")),
        ("misra c:2012", Designation(base="misra c", parts=(), year="2012")),
        ("iec62368-1", Designation(base="iec62368", parts=("1",), year=None)),
        ("iec60068-2-6", Designation(base="iec60068", parts=("2", "6"), year=None)),
        ("nh15-2300", Designation(base="nh15", parts=("2300",), year=None)),
        ("drv8838", Designation(base="drv8838", parts=(), year=None)),
        # A colon is a year only with four digits of a year after it.
        ("abc:12", Designation(base="abc:12", parts=(), year=None)),
        ("abc:3012", Designation(base="abc:3012", parts=(), year=None)),
        # A part follows digits; after a letter a hyphen is no part.
        ("ecss q st30-11c", Designation(base="ecss q st30-11c", parts=(), year=None)),
    ],
)
def test_a_read_name_splits_into_its_body_parts_and_year(read: str, split: Designation) -> None:
    assert designation(read) == split


COVERED = [
    # (as written, the covering entry, the rule)
    ("DRV8838", "DRV8838", "spelling"),
    ("drv 8838", "DRV8838", "spelling"),
    ("TI DRV8838", "DRV8838", "spelling"),
    ("DRV8838DSGR", "DRV8838", "spelling"),
    ("Balboa32U4", "Balboa 32U4", "spelling"),
    ("50:1 Micro Metal Gearmotor HPCB 6 V", "50:1 Micro Metal Gearmotor HPCB 6V", "spelling"),
    ("NH15 2300", "NH15-2300", "spelling"),
    ("MISRA-C:2012", "MISRA C:2012", "spelling"),
    ("MISRA C 2012", "MISRA C:2012", "spelling"),
    # A standard's spelling without parts covers every part, and without a year every year.
    ("ISO 527", "ISO 527", "spelling"),
    ("ISO 527-2", "ISO 527", "series"),
    ("ISO 527-2:2012", "ISO 527", "series"),
    ("ISO 527:2019", "ISO 527", "series"),
    ("ISO 75-2:2013", "ISO 75-2", "series"),
    ("IEC 62368-1:2018", "IEC 62368-1", "series"),
    ("IEEE 15288:2023", "ISO/IEC/IEEE 15288:2015", "series"),
    ("ISO/IEC/IEEE 15288:2015", "ISO/IEC/IEEE 15288:2015", "spelling"),
    # The most specific spelling covers: a part over the whole, a year over every year.
    ("IEC 61508-5", "IEC 61508", "series"),
    ("IEC 61508-3:1998", "IEC 61508-3", "series"),
    ("IEC 61508-2:2010", "IEC 61508:2010", "series"),
]


@pytest.mark.parametrize(("written", "entry", "rule"), COVERED)
def test_a_name_the_index_covers_is_covered_by_its_entry(
    index: KnowledgeIndex, written: str, entry: str, rule: str
) -> None:
    found = index.match(written)
    assert (found.verdict, found.entry, found.rule) == ("covered", entry, rule)
    assert found.places, "a covered name names where it is covered"


NOT_COVERED = [
    # A sibling, a family, a prefix: nothing by likeness.
    "DRV8837",
    "DRV883x",
    "DRV883",
    "DRV88380",
    # A grade, package or ordering suffix the index does not list is never stripped.
    "DRV8838-Q1",
    "DRV8838DSGT",
    # Nor is a maker's name the index does not list.
    "Texas Instruments DRV8838",
    "Pololu Balboa 32U4",
    "Balboa 32U4 robot",
    # A gearmotor of no stated ratio is another part.
    "Micro Metal Gearmotor HPCB 6V",
    # Digits that a separator kept apart are never joined.
    "ISO 752",
    "ISO 5272",
    "ISO 5270",
    "ISO 52",
    "NH152300",
    # A standard's spelling with a part covers that part alone, with a year that year alone.
    "ISO 75",
    "ISO 75-3",
    "IEC 62368",
    "IEC 62368-3",
    "MISRA C",
    "MISRA C:2004",
    "MISRA C:2023",
    "ISO/IEC/IEEE 15288",
    # The series rule is a standard's: a component is never read as having parts.
    "LSM6DS33-2",
    "NH15-2300:2012",
]


@pytest.mark.parametrize("written", NOT_COVERED)
def test_a_near_miss_is_not_covered(index: KnowledgeIndex, written: str) -> None:
    found = index.match(written)
    assert (found.verdict, found.entry, found.places) == ("not_covered", None, ())
    assert found.rule == "none"


@pytest.mark.parametrize(
    ("written", "rule"),
    [
        ("", "empty"),
        ("— -", "empty"),
        ("DRV8838, MP4423H", "list"),
        ("DRV8838; MP4423H", "list"),
        ("DRV8838 & MP4423H", "list"),
        ("DRV8838 | MP4423H", "list"),
        ("DRV8838 and MP4423H", "list"),
        ("DRV8838 or NH15-2300", "list"),
        # Two entries equally specific: a part of one, the year of the other.
        ("IEC 61508-3:2010", "tie"),
    ],
)
def test_an_ambiguous_name_is_never_covered(index: KnowledgeIndex, written: str, rule: str) -> None:
    found = index.match(written)
    assert (found.verdict, found.rule, found.entry, found.places) == ("ambiguous", rule, None, ())


def test_a_name_is_matched_as_written_and_reports_what_it_was_read_as(
    index: KnowledgeIndex,
) -> None:
    found = index.match("TI  DRV-8838")
    assert (found.name, found.key, found.kind) == ("TI  DRV-8838", "ti drv8838", "component")


def test_the_loaded_index_carries_the_digest_of_the_bytes_it_was_read_from(
    index: KnowledgeIndex,
) -> None:
    assert index.digest == digest_of((FIXTURE / "index.toml").read_bytes())
    assert index.version == 1
    assert len(index.entries) == 14
