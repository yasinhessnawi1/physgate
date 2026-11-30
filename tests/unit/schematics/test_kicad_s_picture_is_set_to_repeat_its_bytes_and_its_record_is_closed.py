"""KiCad's picture is set to repeat its bytes, and the record beside it is closed.

The bytes here are KiCad 10.0.8's own: the export of the scripted slice's schematic exactly as
the program wrote it on a provisioned root, and the picture the command made from it. Two places
of KiCad's output are set and nothing else: the opening (an XML declaration and a document type
that names a DTD at an ``http`` address) becomes a plain declaration, and the time of export in
the title becomes the fixed time. Where KiCad's bytes are not exactly the ones expected, nothing
is guessed at and there is no picture.

The record names the module, the schematic and the picture by size and sha256, the commit and
the program's version; it holds no time and no path, and a field it does not name refuses it.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Any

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
    # Nothing else differs: every other line of KiCad's is in the picture as it was.
    before, after = KICAD_S_OWN.splitlines(), made.splitlines()
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    differing = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    removed = sum(i2 - i1 for _, i1, i2, _, _ in differing)
    added = sum(j2 - j1 for _, _, _, j1, j2 in differing)
    # Three lines of opening and the title out; one declaration and the title in.
    assert (removed, added) == (4, 2), differing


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
    assert len(record.CHANGES) == 2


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
