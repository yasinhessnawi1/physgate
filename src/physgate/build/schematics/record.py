"""The record beside a schematic's picture, and KiCad's SVG made to repeat its bytes.

**The record** (``<name>.picture.json``) says what the picture is a picture of and what made it:
the module, the schematic by name, size and sha256, the commit those bytes were held to, the
picture by name, size and sha256, the version KiCad's program answered with, and the places of
KiCad's output that were set (:data:`CHANGES`). It holds no time and no path of the machine, so
the same schematic and the same program give the same record. It is closed: a field it does not
name refuses it.

**What is set in KiCad's output**, and nothing else (:func:`repeatable`):

- KiCad opens the file with ``<?xml version="1.0" standalone="no"?>`` and a document type that
  names a DTD at an ``http`` address. Both are replaced by the plain declaration
  :data:`DECLARATION`. The picture then names no address at all, and a reader that refuses any
  document type before it parses (as the operator UI's does) reads it.
- KiCad writes the time of the export into the ``<title>``. It is set to :data:`FIXED_DATE`, the
  time the circuit helper stamps on a module's text exports.

- KiCad writes every paint as an inline ``style`` attribute on a group or a path. A page that
  forbids inline styles by its content security policy may leave those unread, and the sheet
  is then drawn black. Each declaration is written instead as the SVG presentation attribute
  of the same name and value (``style="fill:none; stroke:#840000"`` becomes ``fill="none"
  stroke="#840000"``), which no style policy governs. Only the properties of :data:`PAINT`,
  the ones KiCad 10.0.8 writes, each with a value of the shape it writes: a declaration of any
  other property, or with any other value, refuses the picture and is never passed through.
  Where a property is declared twice the later one is kept, as a style reads it. The picture
  is then read as a tree beside KiCad's own and must hold the same elements, texts and other
  attributes, and no ``style`` at all.
- KiCad draws every text in its stroke font and writes each stroke of each glyph as a path of
  its own, two points on three lines: a sheet with a few notes on it is over half a megabyte,
  more than the screen reads (:data:`physgate.ui.design_files.MAX_SVG_BYTES`). A run of such
  paths, one after another in a group painted with no fill, round caps, round joins, no dashes
  and full stroke opacity, is written as one path, a segment that starts where the one before
  it ended continuing that line (:func:`joined`). Under that paint the joined line covers
  exactly what its segments covered: a round join is the disc a round cap already drew, and
  with nothing filled and nothing see-through no part is painted twice to a different colour.
  Only a renderer's smoothing of the edges differs, by a shade where strokes meet: separate
  strokes are each smoothed and their soft edges laid over one another, one line once. A run
  in a group of any other paint is left as KiCad wrote it. The joined path is written in
  a shape KiCad never writes, and the picture is held to KiCad's drawing by expanding each one
  back: that must give, byte for byte, the picture before the joining.

Each is replaced only where KiCad's bytes are exactly the ones expected: an opening or a title
of any other shape refuses the picture, and nothing is guessed at.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Literal
from xml.etree import ElementTree

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

#: The folder of a run its schematic pictures are written into, one folder per module directory.
PICTURES = "schematics"
#: The suffixes of a schematic, its picture and the picture's record.
SCHEMATIC_SUFFIX = ".kicad_sch"
PICTURE_SUFFIX = ".svg"
RECORD_SUFFIX = ".picture.json"
#: The time a picture's title is set to: the circuit helper's own fixed time.
FIXED_DATE = "2000-01-01T00:00:00"
#: The most a record may hold.
MAX_RECORD_BYTES = 1 << 16

#: How KiCad opens an SVG, byte for byte, up to the root element.
KICAD_OPENING = (
    b'<?xml version="1.0" standalone="no"?>\n'
    b' <!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" \n'
    b' "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd"> \n'
    b"<svg"
)
#: What a picture opens with instead.
DECLARATION = b'<?xml version="1.0" encoding="UTF-8"?>\n'
_TITLE = re.compile(
    rb"<title>SVG Image created as ([A-Za-z0-9._-]+) date "
    rb"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}) </title>"
)
#: What was set in KiCad's output, as every record says it.
CHANGES = (
    "the XML declaration and the document type replaced by a plain XML declaration",
    f"the time of export in the title set to {FIXED_DATE}",
    "each style declaration written as the presentation attribute of the same name and value",
    "each run of two-point line paths under no fill, round caps and joins, no dashes and full "
    "stroke opacity written as one path, a segment starting where the last ended continuing it",
)

_NUMBER = r"-?[0-9]{1,9}(?:\.[0-9]{1,9})?"
_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}|none")
#: The paint properties KiCad 10.0.8's schematic plotter declares, in the order they are written
#: as attributes, each with the only values it may hold. Established from its own output.
PAINT: dict[str, re.Pattern[str]] = {
    "fill": _COLOUR,
    "fill-opacity": re.compile(_NUMBER),
    "fill-rule": re.compile(r"evenodd|nonzero"),
    "stroke": _COLOUR,
    "stroke-width": re.compile(_NUMBER),
    "stroke-opacity": re.compile(_NUMBER),
    "stroke-linecap": re.compile(r"round|butt|square"),
    "stroke-linejoin": re.compile(r"round|miter|bevel"),
    "stroke-dasharray": re.compile(rf"{_NUMBER}(?:,{_NUMBER}){{0,15}}"),
}
#: A ``style`` attribute in the opening tag of a group or a path, the only places KiCad writes
#: one. KiCad escapes ``<`` in every text, so no text holds such a tag.
_STYLED = re.compile(rb'(<(?:g|path)\s[^<>]*?)\bstyle="([^"<>]*)"')

_COORDINATE = rb"-?[0-9]{1,9}(?:\.[0-9]{1,9})?"
#: One stroke as KiCad's plotter writes it: a path of two points and no paint of its own.
_SEGMENT = re.compile(
    rb'<path d="M(%s) (%s)\nL(%s) (%s)\n" />\n' % ((_COORDINATE,) * 4)  # noqa: UP031 - bytes
)
_SEGMENTS = re.compile(rb"(?:%s)+" % _SEGMENT.pattern)  # noqa: UP031 - bytes
#: A run of strokes as one path, in a shape KiCad never writes: no space and no line in it.
_JOINED = re.compile(
    rb'<path d="(M%s %s(?:[ML]%s %s)*)"/>\n' % ((_COORDINATE,) * 4)  # noqa: UP031 - bytes
)
_STEP = re.compile(rb"([ML])(%s) (%s)" % (_COORDINATE, _COORDINATE))  # noqa: UP031 - bytes
#: An opening, closing or empty tag; KiCad escapes ``<`` in every text and every value.
_TAG = re.compile(rb"<(/?)([A-Za-z][A-Za-z0-9:._-]*)([^<>]*?)(/?)>")
_ATTRIBUTE = re.compile(rb'([A-Za-z][A-Za-z0-9:._-]*)="([^"]*)"')
#: The paint under which a joined line covers exactly what its segments covered, and the value
#: SVG gives each property no ancestor declares.
JOINABLE = {"fill": "none", "stroke-linecap": "round", "stroke-linejoin": "round"}
_INITIAL = {"fill": "#000000", "stroke-linecap": "butt", "stroke-linejoin": "miter"}

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Commit = Annotated[str, StringConstraints(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})$")]
Stem = r"[a-z0-9][a-z0-9_-]{0,63}"
#: A plain name of a module directory: no separator, no leading dot.
PLAIN = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}"
ModuleDir = Annotated[str, StringConstraints(max_length=512, pattern=rf"^{PLAIN}(/{PLAIN})*$")]
Version = Annotated[str, StringConstraints(pattern=r"^[0-9][0-9A-Za-z.+~-]{0,63}$")]


class PictureError(ValueError):
    """A picture or its record is not one this package writes."""


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class Bytes(_Closed):
    """A size: a count with its unit."""

    value: int = Field(ge=0)
    unit: Literal["byte"]


class SchematicFile(_Closed):
    """The schematic by its name in the module, its size and its sha256."""

    file: Annotated[str, StringConstraints(pattern=rf"^{Stem}\.kicad_sch$")]
    size: Bytes
    sha256: Sha256


class PictureFile(_Closed):
    """The picture by its name beside the record, its size and its sha256."""

    file: Annotated[str, StringConstraints(pattern=rf"^{Stem}\.svg$")]
    size: Bytes
    sha256: Sha256


class PictureRecord(_Closed):
    """What a schematic's picture is a picture of, and what made it."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["schematic_picture"]
    #: The module directory, as the run's plan names it.
    module: ModuleDir
    schematic: SchematicFile
    #: The merge commit of the module whose bytes of the schematic the picture was made from.
    commit: Commit
    picture: PictureFile
    #: The version KiCad's command-line program answered with.
    kicad_version: Version
    #: The places of KiCad's output that were set, so the same schematic repeats its bytes.
    changes: tuple[str, ...]

    @field_validator("changes")
    @classmethod
    def _the_two_this_version_makes(cls, changes: tuple[str, ...]) -> tuple[str, ...]:
        if changes != CHANGES:
            msg = "the changes are not the ones this version makes to KiCad's output"
            raise ValueError(msg)
        return changes


def sha256_of(data: bytes) -> str:
    """The sha256 of ``data``, as a record names a file's."""
    return hashlib.sha256(data).hexdigest()


def record_of(  # noqa: PLR0913 - each is one fact of the record
    *, module: str, stem: str, schematic: bytes, commit: str, picture: bytes, kicad_version: str
) -> PictureRecord:
    """The record of ``picture``, made from ``schematic`` as ``commit`` holds it.

    Raises:
        PictureError: a fact is not one a record can hold.
    """
    try:
        return PictureRecord.model_validate(
            {
                "schema": 1,
                "kind": "schematic_picture",
                "module": module,
                "schematic": {
                    "file": f"{stem}{SCHEMATIC_SUFFIX}",
                    "size": {"value": len(schematic), "unit": "byte"},
                    "sha256": sha256_of(schematic),
                },
                "commit": commit,
                "picture": {
                    "file": f"{stem}{PICTURE_SUFFIX}",
                    "size": {"value": len(picture), "unit": "byte"},
                    "sha256": sha256_of(picture),
                },
                "kicad_version": kicad_version,
                "changes": CHANGES,
            }
        )
    except ValidationError as exc:
        raise PictureError(_first(exc)) from exc


def render(record: PictureRecord) -> bytes:
    """The record's bytes: sorted keys, one indent, a final newline."""
    told = record.model_dump(mode="json", by_alias=True)
    return (json.dumps(told, indent=1, sort_keys=True) + "\n").encode("utf-8")


def parse(data: bytes) -> PictureRecord:
    """The record ``data`` holds.

    Raises:
        PictureError: it is too large, not JSON, or not a record this version writes.
    """
    if len(data) > MAX_RECORD_BYTES:
        msg = f"the record is over {MAX_RECORD_BYTES} bytes"
        raise PictureError(msg)
    try:
        return PictureRecord.model_validate_json(data)
    except ValidationError as exc:
        raise PictureError(_first(exc)) from exc


def _first(exc: ValidationError) -> str:
    error = exc.errors()[0]
    where = ".".join(str(part) for part in error["loc"]) or "the top level"
    return f"not a picture's record: {where}: {error['msg']}"


def paint_of(style: str) -> dict[str, str]:
    """The declarations of a ``style`` attribute as KiCad writes one: each property's last value.

    Raises:
        PictureError: a declaration is of a property outside :data:`PAINT`, or its value is
            not of the shape that property takes.
    """
    held: dict[str, str] = {}
    for declaration in style.split(";"):
        if not declaration.strip():
            continue
        name, colon, value = (part.strip() for part in declaration.partition(":"))
        allowed = PAINT.get(name)
        if not colon or allowed is None:
            msg = f"the export styles with {name[:40]!r}, which is no paint KiCad's plotter writes"
            raise PictureError(msg)
        if allowed.fullmatch(value) is None:
            msg = f"the export's {name} is not a value of the shape KiCad's plotter writes"
            raise PictureError(msg)
        held[name] = value
    return held


def _attributes(match: re.Match[bytes]) -> bytes:
    try:
        style = match.group(2).decode("ascii")
    except UnicodeDecodeError:
        msg = "the export holds a style that is not plain text"
        raise PictureError(msg) from None
    held = paint_of(style)
    written = " ".join(f'{name}="{held[name]}"' for name in PAINT if name in held)
    return match.group(1) + written.encode("ascii")


def _same_drawing(before: bytes, after: bytes) -> None:
    """Hold ``after`` to ``before``: the same tree, each style written as its attributes.

    Raises:
        PictureError: the two are not the same elements, texts and other attributes, or a
            ``style`` is left.
    """
    not_same = "the picture with its styles written as attributes is not KiCad's drawing"
    for data in (before, after):
        if b"<!" in data or data.count(b"<?") != 1:
            msg = "the export holds a declaration, a comment or an instruction KiCad does not write"
            raise PictureError(msg)
    try:
        old = list(ElementTree.fromstring(before).iter())  # noqa: S314 - no document type
        new = list(ElementTree.fromstring(after).iter())  # noqa: S314 - no document type
    except ElementTree.ParseError as exc:
        msg = f"the export is not well-formed XML: {exc}"
        raise PictureError(msg) from exc
    if len(old) != len(new):
        raise PictureError(not_same)
    for was, now in zip(old, new, strict=True):
        expected = {key: value for key, value in was.attrib.items() if key != "style"}
        # An element that was styled and already carried one of the same attributes would now
        # carry it twice, which is no XML: the read above has refused it.
        painted = paint_of(was.attrib.get("style", ""))
        same = (was.tag, was.text, was.tail) == (now.tag, now.text, now.tail)
        if not same or now.attrib != {**expected, **painted}:
            raise PictureError(not_same)


def joinable(paints: list[dict[str, str]]) -> bool:
    """Whether strokes drawn under ``paints`` (outermost first) may be joined into lines.

    Each property is the nearest declaration's, else SVG's initial value: no fill, round caps,
    round joins, no dash pattern and a stroke opacity of exactly one.
    """

    def declared(name: str, initial: str) -> str:
        return next((paint[name] for paint in reversed(paints) if name in paint), initial)

    opacity = declared("stroke-opacity", "1")
    return (
        all(declared(name, _INITIAL[name]) == value for name, value in JOINABLE.items())
        and declared("stroke-dasharray", "none") == "none"
        and re.fullmatch(r"1(?:\.0*)?", opacity) is not None
    )


def _line(run: bytes) -> bytes:
    """A run of KiCad's strokes as one path: a stroke that starts where the last ended goes on."""
    steps: list[bytes] = []
    end: tuple[bytes, ...] | None = None
    for stroke in _SEGMENT.finditer(run):
        x1, y1, x2, y2 = stroke.groups()
        if (x1, y1) != end:
            steps.append(b"M" + x1 + b" " + y1)
        steps.append(b"L" + x2 + b" " + y2)
        end = (x2, y2)
    return b'<path d="' + b"".join(steps) + b'"/>\n'


def _strokes(line: re.Match[bytes]) -> bytes:
    """A joined path written back as the strokes it was made of, as KiCad wrote each."""
    written: list[bytes] = []
    here = b""
    for kind, x, y in _STEP.findall(line.group(1)):
        if kind == b"L":
            written.append(b'<path d="M' + here + b"\nL" + x + b" " + y + b'\n" />\n')
        here = x + b" " + y
    return b"".join(written)


def joined(painted: bytes) -> bytes:
    """``painted`` with each run of KiCad's strokes under :func:`joinable` paint as one path.

    The tags are read in order and the paint each group declares kept while it is open, so a
    run is joined by the paint it is drawn in. A run under any other paint is left as it is.

    Raises:
        PictureError: a tag closes that was never opened.
    """
    pieces: list[bytes] = []
    paints: list[dict[str, str]] = []
    at = done = 0
    while (tag := _TAG.search(painted, at)) is not None:
        run = _SEGMENTS.match(painted, tag.start())
        if run is not None:
            if joinable(paints):
                pieces += [painted[done : tag.start()], _line(run.group(0))]
                done = run.end()
            at = run.end()
            continue
        closing, _, attributes, empty = tag.groups()
        if closing:
            if not paints:
                msg = "the export closes a tag it never opened"
                raise PictureError(msg)
            paints.pop()
        elif not empty:
            declared = _ATTRIBUTE.findall(attributes)
            paints.append(
                {
                    key.decode("ascii", "replace"): value.decode("ascii", "replace")
                    for key, value in declared
                }
            )
        at = tag.end()
    pieces.append(painted[done:])
    return b"".join(pieces)


def expanded(lines: bytes) -> bytes:
    """``lines`` with each joined path written back as the strokes it was made of."""
    return _JOINED.sub(_strokes, lines)


def _same_strokes(painted: bytes, lines: bytes) -> None:
    """Hold ``lines`` to ``painted``: each joined path expanded back gives it byte for byte.

    Raises:
        PictureError: they differ.
    """
    if expanded(lines) != painted:
        msg = "the picture with its strokes joined into lines is not KiCad's drawing"
        raise PictureError(msg)


def repeatable(raw: bytes, name: str) -> bytes:
    """KiCad's SVG ``raw`` of the file ``name``, as a picture: see the module's four changes.

    Raises:
        PictureError: the bytes do not open as KiCad opens an SVG, hold no one title of the
            shape KiCad writes for ``name``, style with anything but the paint KiCad's plotter
            writes, or already hold a path of the shape strokes are joined into.
    """
    if not raw.startswith(KICAD_OPENING):
        msg = "the export does not open as KiCad opens an SVG, so its opening is not replaced"
        raise PictureError(msg)
    body = DECLARATION + raw[len(KICAD_OPENING) - len(b"<svg") :]
    titles = list(_TITLE.finditer(body))
    if len(titles) != 1 or titles[0].group(1) != name.encode("utf-8"):
        msg = "the export holds no one title of the shape KiCad writes, so its time is not set"
        raise PictureError(msg)
    start, end = titles[0].span(2)
    dated = body[:start] + FIXED_DATE.encode("ascii") + body[end:]
    painted = _STYLED.sub(_attributes, dated)
    _same_drawing(dated, painted)
    if _JOINED.search(painted) is not None:
        msg = "the export already holds a path of the shape strokes are joined into"
        raise PictureError(msg)
    lines = joined(painted)
    _same_strokes(painted, lines)
    return lines
