"""KiCad's picture is set to repeat its bytes, and the record beside it is closed.

The bytes here are KiCad 10.0.8's own: the export of the scripted slice's schematic exactly as
the program wrote it on a provisioned root, and the picture the command made from it. Two places
of KiCad's output are set and nothing else: the opening (an XML declaration and a document type
that names a DTD at an ``http`` address) becomes a plain declaration, and the time of export in
the title becomes the fixed time. Where KiCad's bytes are not exactly the ones expected, nothing
is guessed at and there is no picture.

KiCad writes each stroke of its text as a path of its own; a run of them under a paint that draws
a joined line the same is written as one path, and expanding each such path back gives, byte for
byte, the picture before the joining. A run under any other paint is left as KiCad wrote it.

The record names the module, the schematic and the picture by size and sha256, the commit and
the program's version; it holds no time and no path, and a field it does not name refuses it.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest
from schematic_helpers import FIXTURES, KICAD_S_OWN, MODULE, PICTURE, SCHEMATIC, STEM, VERSION

from physgate.build.schematics import record
from physgate.build.schematics.record import PictureError, repeatable

REPO = Path(__file__).resolve().parents[3]
NAME = f"{STEM}.svg"


def test_kicad_s_own_bytes_open_with_a_document_type_and_carry_the_time_of_export() -> None:
    """What is set is really there in what KiCad wrote: the fixture is not already clean."""
    assert KICAD_S_OWN.startswith(b'<?xml version="1.0" standalone="no"?>\n <!DOCTYPE svg PUBLIC')
    assert b"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" in KICAD_S_OWN
    (stamped,) = re.findall(rb"date (\S+) </title>", KICAD_S_OWN)
    assert stamped != record.FIXED_DATE.encode() and stamped.startswith(b"20")


def test_the_picture_is_kicad_s_bytes_with_the_opening_and_the_title_s_time_set() -> None:
    made = repeatable(KICAD_S_OWN, NAME)
    assert made == PICTURE
    assert made.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n<svg\n')
    assert b"<!DOCTYPE" not in made and b"svg11.dtd" not in made
    assert b"date 2000-01-01T00:00:00 </title>" in made
    # With the styles left as they were, nothing else differs: every other line is KiCad's.
    before, after = KICAD_S_OWN.splitlines(), _unpainted(KICAD_S_OWN).splitlines()
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    differing = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    removed = sum(i2 - i1 for _, i1, i2, _, _ in differing)
    added = sum(j2 - j1 for _, _, _, j1, j2 in differing)
    # Three lines of opening and the title out; one declaration and the title in.
    assert (removed, added) == (4, 2), differing


def _unpainted(raw: bytes) -> bytes:
    """The picture of ``raw`` with the third change left out: its styles as KiCad wrote them."""
    opened = record.DECLARATION + raw[len(record.KICAD_OPENING) - len(b"<svg") :]
    return re.sub(rb"date \S+ </title>", b"date 2000-01-01T00:00:00 </title>", opened)


def _trees(raw: bytes) -> tuple[list[ElementTree.Element], list[ElementTree.Element]]:
    return (
        list(ElementTree.fromstring(_unpainted(raw)).iter()),
        list(ElementTree.fromstring(record.expanded(repeatable(raw, NAME))).iter()),
    )


def test_every_style_kicad_wrote_is_in_the_picture_as_attributes_and_no_style_is_left() -> None:
    styled, painted = _trees(KICAD_S_OWN)
    assert len(styled) == len(painted) > 1000
    converted = 0
    for was, now in zip(styled, painted, strict=True):
        assert "style" not in now.attrib
        assert (was.tag, was.text, was.tail) == (now.tag, now.text, now.tail)
        if "style" not in was.attrib:
            assert was.attrib == now.attrib
            continue
        converted += 1
        declared = record.paint_of(was.attrib["style"])
        assert declared and set(declared) <= set(record.PAINT)
        others = {key: value for key, value in was.attrib.items() if key != "style"}
        assert now.attrib == {**others, **declared}
    assert converted > 30
    assert b"style" not in PICTURE


def test_a_property_declared_twice_keeps_its_later_value_as_a_style_reads_it() -> None:
    """KiCad ends some path styles with a second fill: the browser reads the last one."""
    assert record.paint_of("fill:#00C800; stroke:none;fill-rule:evenodd; fill:none") == {
        "fill": "none",
        "stroke": "none",
        "fill-rule": "evenodd",
    }
    assert record.paint_of("") == {} and record.paint_of(" ;\n; ") == {}


NOT_PAINT: dict[str, tuple[bytes, str]] = {
    "a property kicad never writes": (b"fill:none; background-image:none", "'background-image'"),
    "a filter": (b"filter:none", "'filter'"),
    "a paint that names a resource": (b"fill:url(https://example.invalid/x)", "export's fill"),
    "a paint by a name": (b"stroke:red", "export's stroke"),
    "a width with a unit": (b"stroke-width:1px", "export's stroke-width"),
    "an escape": (b"fill:\\6e one", "export's fill"),
    "an important paint": (b"fill:none !important", "export's fill"),
    "a declaration with no value": (b"fill", "'fill'"),
    "a custom property": (b"--x:none", "'--x'"),
    "text that is not plain": ("fill:nöne".encode(), "not plain text"),
}


@pytest.mark.parametrize("holds", list(NOT_PAINT))
@pytest.mark.parametrize("element", [b'<g style="%s"></g>', b'<path style="%s" d="M0 0"/>'])
def test_a_style_that_is_not_paint_as_kicad_writes_it_refuses_the_picture(
    holds: str, element: bytes
) -> None:
    """Refused, never passed through and never dropped: there is no picture at all."""
    style, said = NOT_PAINT[holds]
    raw = KICAD_S_OWN.replace(b"</svg>", element % style + b"</svg>")
    with pytest.raises(PictureError, match=re.escape(said)):
        repeatable(raw, NAME)


@pytest.mark.parametrize(
    ("inserted", "said"),
    [
        (b'<rect style="fill:none"/>', "is not KiCad's drawing"),
        # A paint both as an attribute and in the style would be written twice: no XML.
        (b'<g fill="none" style="fill:none"></g>', "not well-formed XML: duplicate attribute"),
        (b"<!-- a comment -->", "KiCad does not write"),
        (b'<?xml-stylesheet href="x.css"?>', "KiCad does not write"),
        (b"<g>", "not well-formed"),
    ],
)
def test_a_picture_that_is_not_kicad_s_drawing_with_its_paint_as_attributes_is_refused(
    inserted: bytes, said: str
) -> None:
    raw = KICAD_S_OWN.replace(b"</svg>", inserted + b"</svg>")
    with pytest.raises(PictureError, match=said):
        repeatable(raw, NAME)


def test_two_exports_made_at_different_times_give_the_same_picture() -> None:
    later = KICAD_S_OWN.replace(b"date 20", b"date 21", 1)
    assert later != KICAD_S_OWN
    assert repeatable(later, NAME) == repeatable(KICAD_S_OWN, NAME) == PICTURE


def test_the_time_set_is_the_circuit_helper_s_own_fixed_time() -> None:
    helper = (REPO / "toolenv" / "helpers" / "circuit.py").read_text()
    (stamped,) = re.findall(r'^FIXED_DATE = "([^"]+)"$', helper, flags=re.MULTILINE)
    assert stamped == record.FIXED_DATE


NOT_KICAD_S: dict[str, tuple[bytes, str]] = {
    "another opening": (
        KICAD_S_OWN.replace(b'standalone="no"', b'standalone="yes"'),
        "does not open as KiCad opens an SVG",
    ),
    "an entity declared in the document type": (
        KICAD_S_OWN.replace(b'svg11.dtd"> ', b'svg11.dtd" [<!ENTITY x "y">]> '),
        "does not open as KiCad opens an SVG",
    ),
    "something before the opening": (b"\n" + KICAD_S_OWN, "does not open as KiCad opens"),
    "already a picture": (PICTURE, "does not open as KiCad opens an SVG"),
    "no title": (
        re.sub(rb"<title>.*</title>", b"", KICAD_S_OWN),
        "holds no one title of the shape KiCad writes",
    ),
    "a second title": (
        KICAD_S_OWN.replace(
            b"</svg>", b"<title>SVG Image created as x.svg date 2001-01-01T00:00:00 </title></svg>"
        ),
        "holds no one title",
    ),
    "a title of another file": (
        KICAD_S_OWN.replace(b"created as sensor_wiring.svg", b"created as other.svg"),
        "holds no one title",
    ),
    "a time of another shape": (
        re.sub(rb"date \S+ </title>", b"date yesterday </title>", KICAD_S_OWN),
        "holds no one title",
    ),
}


@pytest.mark.parametrize("holds", list(NOT_KICAD_S))
def test_bytes_that_are_not_exactly_as_kicad_writes_them_are_no_picture(holds: str) -> None:
    data, said = NOT_KICAD_S[holds]
    assert data != KICAD_S_OWN
    with pytest.raises(PictureError, match=said):
        repeatable(data, NAME)


def test_kicad_s_strokes_are_joined_into_lines_and_expanding_them_gives_the_picture_back() -> None:
    painted = record.expanded(PICTURE)
    strokes = len(re.findall(rb'<path d="M[^"]*\nL[^"]*\n" />\n', painted))
    assert strokes > 1000
    assert PICTURE.count(b"<path ") < strokes / 10
    assert len(PICTURE) < 0.6 * len(painted)
    # The joined paths are of a shape KiCad never writes, so expanding them is unambiguous.
    assert b'"/>' not in KICAD_S_OWN and b'"/>' in PICTURE
    assert record.joined(painted) == PICTURE


#: Three strokes in a group of KiCad's own paint for text; a declaration added to its style.
_STROKES = (
    b'<g style="fill:none; \nstroke:#840000; stroke-width:0.1524; stroke-opacity:1; \n'
    b'stroke-linecap:round; stroke-linejoin:round;%s">\n'
    b'<path d="M1.0000 2.0000\nL3.0000 4.0000\n" />\n'
    b'<path d="M3.0000 4.0000\nL5.0000 6.0000\n" />\n'
    b'<path d="M7.0000 8.0000\nL9.0000 1.0000\n" />\n'
    b"</g> \n"
)


def test_a_stroke_that_starts_where_the_last_ended_goes_on_and_any_other_starts_a_line() -> None:
    made = repeatable(KICAD_S_OWN.replace(b"</svg>", _STROKES % b"" + b"</svg>"), NAME)
    line = b'<path d="M1.0000 2.0000L3.0000 4.0000L5.0000 6.0000M7.0000 8.0000L9.0000 1.0000"/>\n'
    assert line in made


@pytest.mark.parametrize(
    "paint",
    [
        b"stroke-dasharray:1.6764,0.6096",
        b"stroke-linecap:butt",
        b"stroke-linecap:square",
        b"stroke-linejoin:miter",
        b"stroke-linejoin:bevel",
        b"fill:#840000",
        b"stroke-opacity:0.5",
    ],
)
def test_strokes_whose_paint_would_draw_a_joined_line_otherwise_are_left_as_kicad_wrote_them(
    paint: bytes,
) -> None:
    """Under any other paint a joined line would be drawn otherwise, so none is joined.

    Dashes restart at each path, other caps and joins differ at a corner, a fill fills the
    joined line's outline, and a see-through stroke darkens where two strokes overlap.
    """
    made = repeatable(KICAD_S_OWN.replace(b"</svg>", _STROKES % paint + b"</svg>"), NAME)
    assert b'<path d="M1.0000 2.0000\nL3.0000 4.0000\n" />\n' in made
    assert b'<path d="M3.0000 4.0000\nL5.0000 6.0000\n" />\n' in made
    assert b"M1.0000 2.0000L" not in made


def test_strokes_take_their_paint_from_the_nearest_group_that_declares_it() -> None:
    inner = b'<g class="stroked-text"><desc>x</desc>\n'
    nested = _STROKES.replace(b'">\n', b'">\n' + inner, 1).replace(b"</g> \n", b"</g></g>\n")
    dashed = KICAD_S_OWN.replace(b"</svg>", nested % b"stroke-dasharray:1,1" + b"</svg>")
    assert b"M1.0000 2.0000L" not in repeatable(dashed, NAME)
    plain = KICAD_S_OWN.replace(b"</svg>", nested % b"" + b"</svg>")
    assert b"M1.0000 2.0000L3.0000 4.0000L5.0000 6.0000M7" in repeatable(plain, NAME)


@pytest.mark.parametrize(
    "lose",
    [
        pytest.param(lambda strokes: strokes[:-1], id="a stroke dropped"),
        pytest.param(lambda strokes: strokes[::-1], id="the strokes reordered"),
    ],
)
def test_a_joining_that_loses_or_moves_a_stroke_is_no_picture(
    lose: Any,  # noqa: ANN401 - a function over the strokes
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    joined_as_written = record._line

    def losing(run: bytes) -> bytes:
        strokes = re.findall(rb'<path d="[^"]*" />\n', run)
        return joined_as_written(b"".join(lose(strokes)))

    monkeypatch.setattr(record, "_line", losing)
    with pytest.raises(PictureError, match="strokes joined into lines is not KiCad's drawing"):
        repeatable(KICAD_S_OWN, NAME)


def test_an_export_that_already_holds_a_joined_path_is_no_picture() -> None:
    raw = KICAD_S_OWN.replace(b"</svg>", b'<path d="M1 2L3 4"/>\n</svg>')
    with pytest.raises(PictureError, match="already holds a path of the shape strokes are joined"):
        repeatable(raw, NAME)


def _made() -> record.PictureRecord:
    return record.record_of(
        module=MODULE,
        stem=STEM,
        schematic=SCHEMATIC,
        commit="a" * 40,
        picture=PICTURE,
        kicad_version=VERSION,
    )


def test_the_record_names_the_schematic_the_picture_the_commit_and_the_version() -> None:
    told = json.loads(record.render(_made()))
    assert told == {
        "schema": 1,
        "kind": "schematic_picture",
        "module": MODULE,
        "schematic": {
            "file": f"{STEM}.kicad_sch",
            "size": {"value": len(SCHEMATIC), "unit": "byte"},
            "sha256": record.sha256_of(SCHEMATIC),
        },
        "commit": "a" * 40,
        "picture": {
            "file": NAME,
            "size": {"value": len(PICTURE), "unit": "byte"},
            "sha256": record.sha256_of(PICTURE),
        },
        "kicad_version": VERSION,
        "changes": list(record.CHANGES),
    }
    assert len(record.CHANGES) == 4
    # The screen reads each change as a text of at most 200 characters.
    assert all(len(change) <= 200 for change in record.CHANGES)


def test_the_record_holds_no_time_and_no_path_and_repeats_its_bytes() -> None:
    first, again = record.render(_made()), record.render(_made())
    assert first == again and first.endswith(b"}\n")
    text = first.decode()
    # The one time in it is the fixed one the title was set to, said in words.
    assert re.findall(r"\d{4}-\d{2}-\d{2}", text) == ["2000-01-01"]
    assert "/Users/" not in text and "/tmp" not in text and "/private" not in text
    assert not any(value.startswith("/") for value in re.findall(r'"([^"]*)"', text))
    assert record.parse(first) == _made()


def _doctored(edit: Any) -> bytes:  # noqa: ANN401 - a function over the record's JSON
    held = json.loads(record.render(_made()))
    edit(held)
    return json.dumps(held).encode()


REFUSED: dict[str, Any] = {
    "a field it does not name": lambda r: r.update(made_at="2026-11-30T21:00:00"),
    "a path it does not name": lambda r: r.update(out="/somewhere/else"),
    "no version": lambda r: r.pop("kicad_version"),
    "no commit": lambda r: r.pop("commit"),
    "a commit that is no object name": lambda r: r.update(commit="HEAD"),
    "another kind": lambda r: r.update(kind="drawing"),
    "another layout": lambda r: r.update(schema=2),
    "a bare size": lambda r: r["schematic"].update(size=9655),
    "a size without its unit": lambda r: r["picture"]["size"].pop("unit"),
    "a negative size": lambda r: r["picture"]["size"].update(value=-1),
    "a sha256 that is not one": lambda r: r["picture"].update(sha256="0" * 63),
    "a picture named by a path": lambda r: r["picture"].update(file="../x.svg"),
    "a schematic named by an absolute path": lambda r: r["schematic"].update(
        file="/run/modules/x.kicad_sch"
    ),
    "a module directory that climbs": lambda r: r.update(module="modules/../../etc"),
    "an absolute module directory": lambda r: r.update(module="/modules/board"),
    "other changes than this version makes": lambda r: r.update(changes=["none"]),
    "a field more inside a file": lambda r: r["picture"].update(mtime=1),
}


@pytest.mark.parametrize("holds", list(REFUSED))
def test_a_record_that_is_not_exactly_one_this_version_writes_is_refused(holds: str) -> None:
    with pytest.raises(PictureError, match="not a picture's record"):
        record.parse(_doctored(REFUSED[holds]))


def test_a_record_that_is_not_json_or_too_large_is_refused() -> None:
    for data in (b"", b"{", b"[]", b"\xff\xfe", b'"a text"'):
        with pytest.raises(PictureError):
            record.parse(data)
    with pytest.raises(PictureError, match="over"):
        record.parse(b" " * (record.MAX_RECORD_BYTES + 1))


def test_the_committed_pictures_are_ones_made_from_the_committed_schematics() -> None:
    """A fixture a tool rewrote would prove nothing: each is held to what it must be."""
    assert repeatable(KICAD_S_OWN, NAME) == PICTURE
    drawn = (FIXTURES / "drawn_items.svg").read_bytes()
    assert drawn.startswith(record.DECLARATION + b"<svg\n")
    assert b"created as drawn_items.svg date 2000-01-01T00:00:00 </title>" in drawn
    for name in ("drawn_items.kicad_sch", "with_bitmap.kicad_sch"):
        assert (FIXTURES / name).read_bytes().startswith(b"(kicad_sch\n")
    assert b"(image " in (FIXTURES / "with_bitmap.kicad_sch").read_bytes()
    assert b"(image " not in (FIXTURES / "drawn_items.kicad_sch").read_bytes()
