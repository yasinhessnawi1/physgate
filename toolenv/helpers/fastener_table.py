"""The sizes of the screws, nuts and washers a design may name, each row from a source.

A design's record gives a fastener by its standard and size and never draws it; the head, the
shank, the nut and the washers are drawn from this table, so that a head cannot be forgotten. A
standard or a size that is not here is an error, never a guess.

Every length is in millimetres (:data:`UNIT`). The sizes are the largest a part made to the
standard may have, so what is drawn is at least as big as the part: a screw's plain head (a
knurled one may be 0.14 to 0.27 mm wider), the nut's height and width across flats. ``least_height``
is the smallest thread height of a nut, which is certainly there. The washers' source prints
nominal sizes alone, so those are nominal. A screw's ``lengths`` are the shortest and the longest
its source lists; a longer one can be bought from some makers, so :func:`unlisted` says that a
length is not listed and refuses none.

Two limits stand beside the sizes. :data:`ENGAGEMENT` is the thread a screw usually needs in a
material, in diameters: a supplier's rule of thumb, which names no standard, and for plastics, where
it gives no number, this file's own choice. :data:`TIGHTEST` is the most a press fit of a diameter
may overlap: the shaft u6 in the hole H7, the heaviest shaft class drawn on here for a force fit.

What was opened, and what was not: ISO 4762, ISO 4032, ISO 4035, ISO 724 and ISO 273 were read in
the Indian Standards that adopt them unchanged, and ISO 10511 in its publisher's sample. ISO
7380-1, ISO 7089 and ISO 4029 were read on a distributor's page that reproduces the DIN EN ISO
tables, so their rows name that page and claim no table number. That page is made anew for every
reader, so it is named as read on a date, with no digest: none could be checked again. Later
editions exist of some and were not read. Each number was read from the page's picture and compared
with a second reading: the page's own text, the distributor's page, or the standard's formula.

This file runs on the tool environment's interpreter, needs the standard library only, and
imports nothing of the harness.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from result_file import HelperRefusedError  # noqa: E402

#: The unit of every length in this file.
UNIT = "mm"

_READ = "2026-12-23"
_BIS = "Bureau of Indian Standards, as posted by Public.Resource.Org"
_MADE_ANEW = "read as a web page on that date; the page is made anew for each reader"
_PAGE = "Fasten.it, reproducing the table by permission of DIN"

#: Every source, by the name the tables below use.
SOURCES: Mapping[str, Mapping[str, str]] = {
    "iso4762": {
        "title": "ISO 4762:2004, Hexagon socket head cap screws, as IS 2269:2006 (identical)",
        "where": "Table 1, rows dk max. (plain heads) and k max.; Table A.1, the lengths",
        "publisher": _BIS,
        "url": "https://law.resource.org/pub/in/bis/S01/is.2269.2006.pdf",
        "accessed": _READ,
        "sha256": "8a18f73990b4f3584889d66d5a6b5c13f32c4c85ff3a5e801f19d41199fd37d0",
    },
    "iso4032": {
        "title": "ISO 4032:1999, Hexagon nuts, style 1, as IS 1364 (Part 3):2002 (identical)",
        "where": "Table 1, rows s nom. = max., m max. and m min.",
        "publisher": _BIS,
        "url": "https://law.resource.org/pub/in/bis/S01/is.1364.3.2002.pdf",
        "accessed": _READ,
        "sha256": "cd235ea2ae3078a4094e1b38f3f59a3360a023b0a9fa24df92c5b2e9c02614db",
    },
    "iso4035": {
        "title": "ISO 4035:1999, Hexagon thin nuts, as IS 1364 (Part 4):2003 (identical)",
        "where": "Table 1, rows s nom. = max., m max. and m min.",
        "publisher": _BIS,
        "url": "https://archive.org/download/gov.in.is.1364.4.2003/is.1364.4.2003.pdf",
        "accessed": _READ,
        "sha256": "f7df617c480dd001a0f35785961ee8c96ed5a2b3af9faca6cd6157b5679339b5",
    },
    "iso10511": {
        "title": "ISO 10511:1997, Prevailing torque type hexagon thin nuts (non-metallic insert)",
        "where": "Table 1, rows s max., h max. and m min.",
        "publisher": "ISO, as a sample at iTeh Standards",
        "url": (
            "https://cdn.standards.iteh.ai/samples/18580/3c6637cfdcd44b2d82aaa7e9dd0beecc/"
            "ISO-10511-1997.pdf"
        ),
        "accessed": _READ,
        "sha256": "c46c9c39cb45219604ef421adb7e88a50e49d4dcb6271eef9a94fc12f1ff2bf3",
    },
    "iso7380": {
        "title": "DIN EN ISO 7380-1, publication date 11/2011, Hexagon socket button head screws",
        "where": "the page's table of dimensions, columns dk max and k max, and commercial sizes",
        "publisher": _PAGE,
        "url": "https://fasten.it/en/norms/norm/din_en_iso_7380-1",
        "accessed": _READ,
        "note": _MADE_ANEW,
    },
    "iso7089": {
        "title": "DIN EN ISO 7089, publication date 11/2000, Plain washers, normal series, grade A",
        "where": "the page's table of dimensions, columns d nom=min, d1 nom=max and s nom",
        "publisher": _PAGE,
        "url": "https://www.fasten.it/en/norms/norm/din_en_iso_7089",
        "accessed": _READ,
        "note": _MADE_ANEW,
    },
    "iso4029": {
        "title": "DIN EN ISO 4029, publication date 05-2004, Socket set screws with cup point",
        "where": "the page's tables: thread sizes (the screw has no head), commercial lengths",
        "publisher": _PAGE,
        "url": "https://www.fasten.it/en/norms/norm/din_en_iso_4029",
        "accessed": _READ,
        "note": _MADE_ANEW,
    },
    "iso724": {
        "title": "ISO 724:1993, Metric screw threads, as IS 4218 (Part 3):1999 (identical)",
        "where": "Table 1, the coarse pitch of each diameter: P, D2 and D1",
        "publisher": _BIS,
        "url": "https://law.resource.org/pub/in/bis/S01/is.4218.3.1999.pdf",
        "accessed": _READ,
        "sha256": "712275baf9d2e73401e92941ee8ab9f32954fa1c647398ec7a437c45d7d63aa0",
    },
    "iso273": {
        "title": "ISO 273:1979, Clearance holes for bolts and screws, as IS 1821:1987 (identical)",
        "where": "clause 2, the table of clearance holes, series fine, medium and coarse",
        "publisher": _BIS,
        "url": "https://law.resource.org/pub/in/bis/S01/is.1821.1987.pdf",
        "accessed": _READ,
        "sha256": "eebaab70b3c59273b886c6449fc331736b5cf63370907c514d459db548c33369",
    },
    "iso286": {
        "title": "ISO 286-2:1988, Limits and fits, tables, as IS 919 (Part 2):1993 (identical)",
        "where": "Table 29, shafts u, grade 6, the upper deviations; H7 holes begin at zero",
        "publisher": _BIS,
        "url": "https://law.resource.org/pub/in/bis/S01/is.919.2.1993.pdf",
        "accessed": _READ,
        "sha256": "32d9eb3dc62fcfcee75b6bd83cb84f16e356e0ed8463a47f5452495cae68de56",
    },
    "engagement": {
        "title": "Thread Engagement Chart, Table 1, a supplier's rule of thumb",
        "where": "the least of each range: steel 1.0, cast iron and brass 1.5, aluminium 2.0",
        "publisher": "Tameson",
        "url": "https://tameson.com/pages/thread-engagement-chart",
        "accessed": _READ,
        "note": "it names no source of its own, and gives plastics no number but says more",
    },
}


@dataclass(frozen=True)
class Standard:
    """One standard's table: what it is of, its source, its columns and its rows by size.

    ``head`` is the form of a screw's head: a plain ``cylinder``, a ``dome``, or ``none``.
    ``lengths`` are the shortest and the longest screw of each size, and empty for the rest.
    """

    kind: str
    source: str
    columns: tuple[str, ...]
    rows: Mapping[str, tuple[float, ...]]
    head: str = "none"
    lengths: Mapping[str, tuple[float, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class Row:
    """One size of one standard: its lengths by name, in mm, and the source they were read in."""

    standard: str
    size: str
    head: str
    sizes: Mapping[str, float]
    source: Mapping[str, str]
    lengths: tuple[float, float] | None = None


STANDARDS: Mapping[str, Standard] = {
    "ISO 4762": Standard(
        "screw",
        "iso4762",
        ("head_diameter", "head_height"),
        {
            "M1.6": (3.0, 1.6),
            "M2": (3.8, 2.0),
            "M2.5": (4.5, 2.5),
            "M3": (5.5, 3.0),
            "M4": (7.0, 4.0),
            "M5": (8.5, 5.0),
            "M6": (10.0, 6.0),
            "M8": (13.0, 8.0),
            "M10": (16.0, 10.0),
            "M12": (18.0, 12.0),
        },
        head="cylinder",
        lengths={
            "M1.6": (2.5, 16),
            "M2": (3, 20),
            "M2.5": (4, 25),
            "M3": (5, 30),
            "M4": (6, 40),
            "M5": (8, 50),
            "M6": (10, 60),
            "M8": (12, 80),
            "M10": (16, 100),
            "M12": (20, 120),
        },
    ),
    "ISO 7380-1": Standard(
        "screw",
        "iso7380",
        ("head_diameter", "head_height"),
        {
            "M3": (5.7, 1.65),
            "M4": (7.6, 2.2),
            "M5": (9.5, 2.75),
            "M6": (10.5, 3.3),
            "M8": (14.0, 4.4),
            "M10": (17.5, 5.5),
            "M12": (21.0, 6.6),
        },
        head="dome",
        lengths={
            "M3": (5, 30),
            "M4": (6, 50),
            "M5": (6, 60),
            "M6": (6, 100),
            "M8": (10, 100),
            "M10": (12, 120),
            "M12": (16, 120),
        },
    ),
    "ISO 4029": Standard(
        "screw",
        "iso4029",
        (),
        {size: () for size in ("M1.6", "M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12")},
        lengths={
            "M1.6": (2, 8),
            "M2": (2, 10),
            "M2.5": (2.5, 12),
            "M3": (3, 16),
            "M4": (4, 20),
            "M5": (5, 25),
            "M6": (6, 30),
            "M8": (8, 40),
            "M10": (10, 50),
            "M12": (12, 60),
        },
    ),
    "ISO 4032": Standard(
        "nut",
        "iso4032",
        ("across_flats", "height", "least_height"),
        {
            "M1.6": (3.2, 1.3, 1.05),
            "M2": (4.0, 1.6, 1.35),
            "M2.5": (5.0, 2.0, 1.75),
            "M3": (5.5, 2.4, 2.15),
            "M4": (7.0, 3.2, 2.9),
            "M5": (8.0, 4.7, 4.4),
            "M6": (10.0, 5.2, 4.9),
            "M8": (13.0, 6.8, 6.44),
            "M10": (16.0, 8.4, 8.04),
            "M12": (18.0, 10.8, 10.37),
        },
    ),
    "ISO 4035": Standard(
        "nut",
        "iso4035",
        ("across_flats", "height", "least_height"),
        {
            "M1.6": (3.2, 1.0, 0.75),
            "M2": (4.0, 1.2, 0.95),
            "M2.5": (5.0, 1.6, 1.35),
            "M3": (5.5, 1.8, 1.55),
            "M4": (7.0, 2.2, 1.95),
            "M5": (8.0, 2.7, 2.45),
            "M6": (10.0, 3.2, 2.9),
            "M8": (13.0, 4.0, 3.7),
            "M10": (16.0, 5.0, 4.7),
            "M12": (18.0, 6.0, 5.7),
        },
    ),
    "ISO 10511": Standard(
        "nut",
        "iso10511",
        ("across_flats", "height", "least_height"),
        {
            "M3": (5.5, 3.9, 1.55),
            "M4": (7.0, 5.0, 1.95),
            "M5": (8.0, 5.0, 2.45),
            "M6": (10.0, 6.0, 2.9),
            "M8": (13.0, 6.76, 3.7),
            "M10": (16.0, 8.56, 4.7),
            "M12": (18.0, 10.23, 5.7),
        },
    ),
    "ISO 7089": Standard(
        "washer",
        "iso7089",
        ("inner_diameter", "outer_diameter", "thickness"),
        {
            "M1.6": (1.7, 4.0, 0.3),
            "M2": (2.2, 5.0, 0.3),
            "M2.5": (2.7, 6.0, 0.5),
            "M3": (3.2, 7.0, 0.5),
            "M4": (4.3, 9.0, 0.8),
            "M5": (5.3, 10.0, 1.0),
            "M6": (6.4, 12.0, 1.6),
            "M8": (8.4, 16.0, 1.6),
            "M10": (10.5, 20.0, 2.0),
            "M12": (13.0, 24.0, 2.5),
        },
    ),
}


@dataclass(frozen=True)
class Thread:
    """A coarse metric thread: its basic sizes (ISO 724) and its clearance holes (ISO 273)."""

    diameter: float
    pitch: float
    pitch_diameter: float
    minor_diameter: float
    clearance: Mapping[str, float]


#: The sources of :data:`THREADS`: the four sizes, then the clearance holes.
THREAD_SOURCES = ("iso724", "iso273")


def _thread(d: float, p: float, d2: float, d1: float, *holes: float) -> Thread:
    return Thread(d, p, d2, d1, dict(zip(("fine", "medium", "coarse"), holes, strict=True)))


THREADS: Mapping[str, Thread] = {
    "M1.6": _thread(1.6, 0.35, 1.373, 1.221, 1.7, 1.8, 2.0),
    "M2": _thread(2.0, 0.4, 1.740, 1.567, 2.2, 2.4, 2.6),
    "M2.5": _thread(2.5, 0.45, 2.208, 2.013, 2.7, 2.9, 3.1),
    "M3": _thread(3.0, 0.5, 2.675, 2.459, 3.2, 3.4, 3.6),
    "M4": _thread(4.0, 0.7, 3.545, 3.242, 4.3, 4.5, 4.8),
    "M5": _thread(5.0, 0.8, 4.480, 4.134, 5.3, 5.5, 5.8),
    "M6": _thread(6.0, 1.0, 5.350, 4.917, 6.4, 6.6, 7.0),
    "M8": _thread(8.0, 1.25, 7.188, 6.647, 8.4, 9.0, 10.0),
    "M10": _thread(10.0, 1.5, 9.026, 8.376, 10.5, 11.0, 12.0),
    "M12": _thread(12.0, 1.75, 10.863, 10.106, 13.0, 13.5, 14.5),
}


def row(standard: str, size: str, kind: str) -> Row:
    """The row of ``size`` in ``standard``, which is a table of ``kind`` (screw, nut or washer).

    Raises:
        HelperRefusedError: the table holds no such standard of that kind, or no such size of it;
            what it does hold is named.
    """
    known = [name for name, table in STANDARDS.items() if table.kind == kind]
    if standard not in known:
        raise HelperRefusedError(
            f"{standard!r} is no {kind} standard this table holds; it holds {', '.join(known)}"
        )
    table = STANDARDS[standard]
    if size not in table.rows:
        raise HelperRefusedError(
            f"{standard} {size!r} is not in the table; it holds {', '.join(table.rows)}"
        )
    sizes = dict(zip(table.columns, table.rows[size], strict=True))
    return Row(standard, size, table.head, sizes, SOURCES[table.source], table.lengths.get(size))


def thread(size: str) -> Thread:
    """The coarse thread ``size``.

    Raises:
        HelperRefusedError: the table holds no such thread.
    """
    if size not in THREADS:
        raise HelperRefusedError(f"{size!r} is not in the table; it holds {', '.join(THREADS)}")
    return THREADS[size]


#: The lengths screws are made in, from the first column of ISO 4762's Table A.1, with the 2 mm of
#: the shortest set screws (ISO 4029).
LENGTHS = (2, 2.5, 3, 4, 5, 6, 8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50)
LENGTHS += (55, 60, 65, 70, 80, 90, 100, 110, 120)

#: What a thread may be cut in. A record that cannot say names the last.
UNKNOWN = "not known"
#: The least thread a screw usually needs in each, in diameters. Plastic's is this file's choice:
#: the most the source asks for in a metal.
ENGAGEMENT: Mapping[str, float] = {
    "steel": 1.0,
    "brass": 1.5,
    "cast iron": 1.5,
    "aluminium": 2.0,
    "plastic": 2.5,
}

#: The most a press fit may overlap on the diameter, by the largest diameter each row holds for.
TIGHTEST: Mapping[float, float] = {
    3: 0.024,
    6: 0.031,
    10: 0.037,
    18: 0.044,
    24: 0.054,
    30: 0.061,
    40: 0.076,
    50: 0.086,
    65: 0.106,
    80: 0.121,
    100: 0.146,
    120: 0.166,
}


def unlisted(standard: str, size: str, length: float) -> str:
    """Why ``length`` is none its source lists for the screw, or no text."""
    listed = row(standard, size, "screw").lengths
    if listed is None:
        return f"the table lists no length of {standard} {size}"
    if not listed[0] <= length <= listed[1]:
        return f"the table lists {standard} {size} from {listed[0]:g} to {listed[1]:g} mm"
    if length not in LENGTHS:
        near = sorted(LENGTHS, key=lambda one: abs(one - length))[:2]
        return f"the lengths screws are made in go from {min(near):g} to {max(near):g} mm there"
    return ""


def tightest(diameter: float) -> float:
    """The most a press fit of ``diameter`` may overlap, on the diameter; 0 past the table."""
    return next((most for upto, most in TIGHTEST.items() if diameter <= upto), 0.0)


def limits() -> list[dict[str, Any]]:
    """The limits a finding may turn on that come from a source, as every report prints them."""
    found = [
        {
            "limit": f"the widest clearance hole for {size}",
            "value": one.clearance["coarse"],
            "unit": UNIT,
            "source": SOURCES["iso273"]["title"],
        }
        for size, one in THREADS.items()
    ]
    for material, least in ENGAGEMENT.items():
        source = SOURCES["engagement"]["title"]
        found.append(
            {
                "limit": f"the least thread in {material}, in diameters of the screw",
                "value": least,
                "unit": "1",
                "source": "this check's own choice" if material == "plastic" else source,
            }
        )
    for upto, most in TIGHTEST.items():
        found.append(
            {
                "limit": f"the tightest press fit up to {upto:g} mm across",
                "value": most,
                "unit": UNIT,
                "source": SOURCES["iso286"]["title"],
            }
        )
    return found
