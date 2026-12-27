"""One drawing composed from the kernel's projection: the SVG and the record written beside it.

Composition is plain code over the projection's numbers; no kernel is needed and nothing is
measured here. The kernel drew the views; this file places them on one A3 sheet and writes the
text a drawing carries:

- **the views**, in first-angle arrangement: the front at the top left, the view from above
  below it, the view from the left to its right, and the isometric view below that. Each view is
  a group ``view-<name>`` of paths, visible edges solid and hidden ones dashed.
- **one scale** for every view, the largest of :data:`SCALES` at which the views and their
  dimensions fit above the title block. The isometric view is the kernel's orthographic
  projection, so its lengths are foreshortened: it is for seeing the part, not for measuring.
- **the overall dimensions**: the part's length along x and height along z on the front view,
  its width along y on the view from above, as plain text marked with the quantity it is. Each
  is the part's own extent as its record holds it, rounded once, half up, to
  :data:`SHOWN_TO_MM` (:func:`shown_dimension`): the rule the checker judges it by. The kernel's
  box in the projection, already rounded to three decimals, is not used for it, since rounding
  twice can round the other way.
- **the title block**, as plain text, one field per line marked with its name: the part, the
  units, the scale, the geometry hash, the file drawn from, the projection method and the
  generator, and a note that the drawing is shown, not measured, and not for manufacture. A
  sheet of layout 2 says NOT FOR MANUFACTURE there in larger letters, always: its files are the
  same bytes before and after a release, so it cannot say which it is (:data:`RELEASE_WORDS`).

Text is SVG ``<text>``, never shapes the kernel made from a font: a font's outlines differ
between machines, and the checker reads the text itself. Every number is written with three
decimals and a negative zero as zero, so the same projection composes to the same bytes.
"""

from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from xml.sax.saxutils import escape, quoteattr

from physgate.build.drawings import fits, position
from physgate.build.drawings.record import (
    GENERATOR,
    GENERATOR_VERSION,
    GENERATOR_VERSION_UNDECLARED,
    GENERATOR_VERSION_V2,
    OVERALL,
    SCHEMA,
    SCHEMA_V2,
    TITLE_FIELDS,
    VIEW_DIRECTIONS,
    VIEWS,
    Datum,
    Direction,
    DrawingFiles,
    DrawingFilesV2,
    DrawingRecord,
    DrawingRecordV2,
    FileEntry,
    FitTable,
    Generator,
    Hole,
    Millimetres,
    PartRecord,
    Pmi,
    Projection,
    Ratio,
    RecordError,
    Scale,
    Sheet,
    View,
    ViewLines,
    ViewName,
    compact,
    entry_of,
)

SHOWN = (
    "shown, not measured: one drawing composed from the CAD kernel's own projection of one part, "
    "checked by rules; not a drawing anyone has made a part from"
)
LEFT_OUT = (
    "not in this drawing: STEP AP242 with product manufacturing information, ISO 286 fits, "
    "geometric tolerances and datums, the assembly manual, a PDF, and a person's sign-off; "
    "nothing here claims the drawing is fit to manufacture from"
)
NOTE = "Shown, not measured. Not for manufacture: no tolerances, fits, datums or PMI."

#: The sheet: ISO A3 landscape, in millimetres.
SHEET_SIZE, SHEET_W, SHEET_H = "A3 landscape", 420.0, 297.0
BORDER = 10.0
#: From the border to the first view: room for the dimensions on the views' left.
MARGIN = 25.0
#: Between two views: room for a dimension and a view's label.
GAP = 30.0
TITLE_W, TITLE_H = 180.0, 44.0
#: The scales tried, largest first, as a drawing writes each.
SCALES: tuple[tuple[float, str], ...] = (
    (5.0, "5:1"),
    (2.0, "2:1"),
    (1.0, "1:1"),
    (0.5, "1:2"),
    (0.2, "1:5"),
    (0.1, "1:10"),
)
#: What an overall dimension is shown to, how it is rounded to it, and so the most a shown one
#: differs from the part's bounding box: half of the last digit shown.
SHOWN_TO_MM = 0.1
ROUNDING = "half up"
AGREEMENT_MM = 0.05
RULE = (
    f"each overall dimension is the part's bounding box rounded {ROUNDING} to "
    f"{SHOWN_TO_MM:g} mm, so within {AGREEMENT_MM:g} mm of it"
)
PROJECTION_METHOD = "first angle"
#: Where each view sits on the sheet: its column and its row.
PLACES = {"front": (0, 0), "side": (1, 0), "top": (0, 1), "isometric": (1, 1)}
LABELS = {
    "front": "FRONT",
    "top": "TOP",
    "side": "SIDE (FROM THE LEFT)",
    "isometric": "ISOMETRIC (NOT FOR MEASURING)",
}

STYLE = (
    ".border{fill:none;stroke:#000;stroke-width:0.7}"
    ".visible{fill:none;stroke:#000;stroke-width:0.5;stroke-linecap:round}"
    ".hidden{fill:none;stroke:#000;stroke-width:0.25;stroke-dasharray:2 1}"
    ".dimension-line{fill:none;stroke:#000;stroke-width:0.18}"
    ".arrow{fill:#000;stroke:none}"
    "text{font-family:monospace;fill:#000}"
    ".label{font-size:2.5px}.view-label{font-size:3px}"
    ".dimension{font-size:3.5px}.field{font-size:2.5px}.note{font-size:2.2px}"
)


def shown_dimension(extent_mm: float) -> str:
    """How a drawing writes a part's extent: rounded once, half up, to a tenth of a millimetre.

    The extent is taken as its shortest decimal (``repr``), so 112.35 is 112.35 and not the
    binary number just below it: it is written 112.4, and 112.3496 is written 112.3.
    """
    tenth = Decimal(repr(extent_mm)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{tenth:f}"


def number(value: float) -> str:
    """``value`` with three decimals, a negative zero written as zero."""
    text = f"{value:.3f}"
    return "0.000" if text == "-0.000" else text


@dataclass(frozen=True)
class _Extent:
    low_x: float
    high_x: float
    low_y: float
    high_y: float

    @property
    def width(self) -> float:
        return self.high_x - self.low_x

    @property
    def height(self) -> float:
        return self.high_y - self.low_y


def _extent(lines: ViewLines) -> _Extent:
    points = [point for line in (*lines.visible, *lines.hidden) for point in line]
    if not points:
        msg = "a view the kernel projected holds no line"
        raise RecordError(msg)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return _Extent(min(xs), max(xs), min(ys), max(ys))


@dataclass(frozen=True)
class _Layout:
    scale: float
    shown_as: str
    #: Each view's top left corner on the sheet.
    corners: dict[str, tuple[float, float]]


def _layout(extents: dict[str, _Extent], reserved: float = 0.0) -> _Layout:
    """The largest scale at which every view fits above the title block, and where each sits.

    ``reserved`` is the height kept free above the title block, for a table.
    """
    left, top = BORDER + MARGIN, BORDER + MARGIN
    right_limit = SHEET_W - BORDER - 5.0
    bottom_limit = SHEET_H - BORDER - TITLE_H - 5.0 - reserved
    for scale, shown_as in SCALES:
        column = max(extents["front"].width, extents["top"].width) * scale
        row = max(extents["front"].height, extents["side"].height) * scale
        second_x, second_y = left + column + GAP, top + row + GAP
        right = second_x + max(extents["side"].width, extents["isometric"].width) * scale
        bottom = second_y + max(extents["top"].height, extents["isometric"].height) * scale
        if right <= right_limit and bottom <= bottom_limit:
            xs, ys = (left, second_x), (top, second_y)
            corners = {name: (xs[c], ys[r]) for name, (c, r) in PLACES.items()}
            return _Layout(scale, shown_as, corners)
    msg = "the part does not fit one A3 sheet at 1:10, the smallest scale here"
    raise RecordError(msg)


def _layout_v2(extents: dict[str, _Extent], holes: int) -> _Layout:
    """The layout with room kept for the table of ``holes`` holes.

    Raises:
        RecordError: nothing fits; where the views alone would, the table is named as the cause.
    """
    reserved = _table_height(holes)
    try:
        return _layout(extents, reserved)
    except RecordError:
        _layout(extents)
    msg = (
        f"the table of the part's {holes} holes leaves no room for the views on one A3 sheet at "
        "1:10, the smallest scale here; the views alone would fit it"
    )
    raise RecordError(msg)


def _path(points: tuple[tuple[float, float], ...], at: tuple[float, float], extent: _Extent,
          scale: float, kind: str) -> str:  # fmt: skip
    x0, y0 = at
    moves = [
        f"{'M' if i == 0 else 'L'}{number(x0 + (x - extent.low_x) * scale)} "
        f"{number(y0 + (extent.high_y - y) * scale)}"
        for i, (x, y) in enumerate(points)
    ]
    return f'<path class="{kind}" d="{" ".join(moves)}"/>'


def _view(name: str, lines: ViewLines, at: tuple[float, float], extent: _Extent,
          scale: float) -> list[str]:  # fmt: skip
    out = [f'<g id="view-{name}" class="view">']
    out.append(
        f'<text class="view-label" x="{number(at[0])}" y="{number(at[1] - 5.0)}">'
        f"{escape(LABELS[name])}</text>"
    )
    out += [_path(line, at, extent, scale, "visible") for line in lines.visible]
    out += [_path(line, at, extent, scale, "hidden") for line in lines.hidden]
    out.append("</g>")
    return out


ARROW, ARROW_HALF = 2.5, 0.8


def _arrow(tip: tuple[float, float], along: tuple[float, float]) -> str:
    """A filled arrowhead with its tip at ``tip``, pointing along the unit vector ``along``."""
    (x, y), (dx, dy) = tip, along
    bx, by = x - dx * ARROW, y - dy * ARROW
    px, py = -dy * ARROW_HALF, dx * ARROW_HALF
    return (
        f'<path class="arrow" d="M{number(x)} {number(y)} L{number(bx + px)} {number(by + py)} '
        f'L{number(bx - px)} {number(by - py)} Z"/>'
    )


def _dimension(quantity: str, shown: str, start: tuple[float, float], end: tuple[float, float],
               *, vertical: bool) -> list[str]:  # fmt: skip
    """A dimension line from ``start`` to ``end`` with its arrows and its text."""
    (x1, y1), (x2, y2) = start, end
    span = abs(x2 - x1) if not vertical else abs(y2 - y1)
    ux, uy = (0.0, 1.0) if vertical else (1.0, 0.0)
    # A span too short for two arrows inside it gets them outside, pointing in.
    inside = span >= 3 * ARROW
    out = [
        f'<path class="dimension-line" d="M{number(x1)} {number(y1)} L{number(x2)} {number(y2)}"/>'
    ]
    if inside:
        out += [_arrow((x1, y1), (-ux, -uy)), _arrow((x2, y2), (ux, uy))]
    else:
        out += [_arrow((x1, y1), (ux, uy)), _arrow((x2, y2), (-ux, -uy))]
    text = shown
    marked = f'class="dimension" data-quantity="{quantity}"'
    if vertical:
        tx, ty = x1 - 1.5, (y1 + y2) / 2
        out.append(
            f'<text {marked} x="{number(tx)}" y="{number(ty)}" text-anchor="middle" '
            f'transform="rotate(-90 {number(tx)} {number(ty)})">{text}</text>'
        )
    else:
        tx, ty = (x1 + x2) / 2, y1 - 1.5
        out.append(
            f'<text {marked} x="{number(tx)}" y="{number(ty)}" text-anchor="middle">{text}</text>'
        )
    return out


def _dimensions(layout: _Layout, extents: dict[str, _Extent],
                shown: dict[str, str]) -> list[str]:  # fmt: skip
    s = layout.scale
    fx, fy = layout.corners["front"]
    front = extents["front"]
    tx, ty = layout.corners["top"]
    top = extents["top"]
    below = fy + front.height * s + 10.0
    out = ['<g id="dimensions">']
    out += _dimension("length_x", shown["length_x"], (fx, below), (fx + front.width * s, below),
                      vertical=False)  # fmt: skip
    out += _dimension("height_z", shown["height_z"], (fx - 10.0, fy),
                      (fx - 10.0, fy + front.height * s), vertical=True)  # fmt: skip
    out += _dimension("width_y", shown["width_y"], (tx - 10.0, ty),
                      (tx - 10.0, ty + top.height * s), vertical=True)  # fmt: skip
    out.append("</g>")
    return out


def _title_block(
    fields: dict[str, str],
    note: str = NOTE,
    *,
    stamp: tuple[str, tuple[str, ...]] | None = None,
    beside: str | None = None,
) -> list[str]:
    """The title block: one field a line, then the note.

    With ``stamp`` (layout 2) the fields are set closer, and below them stand the stamp's
    words in larger letters, with ``beside`` right of them where given, and its lines of
    explanation, in place of the one note.
    """
    x0, y0 = SHEET_W - BORDER - TITLE_W, SHEET_H - BORDER - TITLE_H
    step = 5.0 if stamp is None else FIELD_STEP_V2
    out = [
        '<g id="title-block">',
        f'<rect class="border" x="{number(x0)}" y="{number(y0)}" width="{number(TITLE_W)}" '
        f'height="{number(TITLE_H)}"/>',
    ]
    for i, name in enumerate(TITLE_FIELDS):
        y = y0 + step + i * step
        out.append(
            f'<text class="label" x="{number(x0 + 2.0)}" y="{number(y)}">'
            f"{escape(name.replace('_', ' '))}</text>"
        )
        out.append(
            f'<text class="field" data-field={quoteattr(name)} x="{number(x0 + 30.0)}" '
            f'y="{number(y)}">{escape(fields[name])}</text>'
        )
    if stamp is None:
        out.append(
            f'<text class="note" x="{number(x0 + 2.0)}" y="{number(y0 + TITLE_H - 2.5)}">'
            f"{escape(note)}</text>"
        )
    else:
        words, lines = stamp
        below = y0 + step * len(TITLE_FIELDS) + 4.6
        out.append(
            f'<text class="stamp" data-stamp="release" x="{number(x0 + 2.0)}" '
            f'y="{number(below)}">{escape(words)}</text>'
        )
        if beside is not None:
            out.append(
                f'<text class="note" data-stamp-beside="material" '
                f'x="{number(x0 + NO_MATERIAL_AT)}" y="{number(below)}">{escape(beside)}</text>'
            )
        out += [
            f'<text class="note" data-stamp-line="{i}" x="{number(x0 + 2.0)}" '
            f'y="{number(below + 3.2 + i * 2.8)}">{escape(line)}</text>'
            for i, line in enumerate(lines)
        ]
    out.append("</g>")
    return out


def require_the_part_s_shape(projection: Projection, part: PartRecord) -> None:
    """Refuse a projection of another shape than the part's record holds.

    Raises:
        RecordError: the STEP file the kernel read back is not of the part's geometry hash.
    """
    if projection.geometry_hash != part.geometry_hash:
        msg = (
            f"the STEP file read back hashes to {projection.geometry_hash}, not to the "
            f"{part.geometry_hash} the part's record holds: it is not the part's shape"
        )
        raise RecordError(msg)


@dataclass(frozen=True)
class Composed:
    """A drawing as it is written: its SVG, its projection's text and its record."""

    svg: str
    projection: str
    record: DrawingRecord


def compose(projection: Projection, part: PartRecord, drawn_from: FileEntry) -> Composed:
    """The drawing of ``part`` from the kernel's ``projection`` of the STEP file ``drawn_from``.

    Raises:
        RecordError: the projection is not of the part's recorded shape, a view holds no line,
            or the part does not fit one sheet.
    """
    require_the_part_s_shape(projection, part)
    views: dict[str, _Extent] = {name: _extent(projection.views[name]) for name in VIEWS}
    layout = _layout(views)
    extents = part.values.bounding_box.extents_mm()
    shown: dict[str, str] = {name: shown_dimension(extents[name]) for name in OVERALL}
    fields = {
        "part": part.part,
        "units": "mm",
        "scale": layout.shown_as,
        "geometry_hash": part.geometry_hash,
        "drawn_from": drawn_from.file,
        "projection": PROJECTION_METHOD,
        "generator": f"{GENERATOR} {GENERATOR_VERSION}",
    }
    body = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{SHEET_W:g}mm" height="{SHEET_H:g}mm" '
        f'viewBox="0 0 {SHEET_W:g} {SHEET_H:g}">',
        f"<title>{escape(part.part)}: drawing</title>",
        f"<style>{STYLE}</style>",
        f'<rect class="border" x="{number(BORDER)}" y="{number(BORDER)}" '
        f'width="{number(SHEET_W - 2 * BORDER)}" height="{number(SHEET_H - 2 * BORDER)}"/>',
    ]
    for name in VIEWS:
        body += _view(name, projection.views[name], layout.corners[name], views[name],
                      layout.scale)  # fmt: skip
    body += _dimensions(layout, views, shown)
    body += _title_block(fields)
    body.append("</svg>")
    svg = "\n".join(body) + "\n"
    projection_text = compact(projection)
    stem = part.part
    record = DrawingRecord.model_validate(
        {
            "schema": SCHEMA,
            "kind": "drawing",
            "shown": SHOWN,
            "left_out": LEFT_OUT,
            "part": stem,
            "geometry_hash": part.geometry_hash,
            "drawn_from": drawn_from,
            "files": DrawingFiles(
                svg=entry_of(svg.encode("utf-8"), f"{stem}.svg"),
                projection=entry_of(projection_text.encode("utf-8"), f"{stem}.projection.json"),
            ),
            "sheet": Sheet(
                size=SHEET_SIZE,
                width=Millimetres(value=SHEET_W, unit="mm"),
                height=Millimetres(value=SHEET_H, unit="mm"),
            ),
            "scale": Scale(value=layout.scale, unit="1", shown_as=layout.shown_as),
            "units": "mm",
            "projection_method": PROJECTION_METHOD,
            "views": tuple(_view_record(name, projection.views[name]) for name in VIEWS),
            "overall": {q: Millimetres(value=float(v), unit="mm") for q, v in shown.items()},
            "shown_to": Millimetres(value=SHOWN_TO_MM, unit="mm"),
            "rounding": ROUNDING,
            "agreement_within": Millimetres(value=AGREEMENT_MM, unit="mm"),
            "title_block": fields,
            "generator": Generator(name=GENERATOR, version=GENERATOR_VERSION),
            "libraries": dict(projection.libraries),
        }
    )
    return Composed(svg=svg, projection=projection_text, record=record)


def _view_record(name: ViewName, lines: ViewLines) -> View:
    toward, up = VIEW_DIRECTIONS[name]
    return View.model_validate(
        {
            "name": name,
            "viewed_from": Direction(value=tuple(float(c) for c in toward), unit="1"),  # type: ignore[arg-type]
            "up": Direction(value=tuple(float(c) for c in up), unit="1"),  # type: ignore[arg-type]
            "visible_paths": Ratio(value=len(lines.visible), unit="1"),
            "hidden_paths": Ratio(value=len(lines.hidden), unit="1"),
        }
    )


# --- layout 2: the datum, the holes, their fits and position tolerances -----------------------

SHOWN_V2 = (
    "shown, not measured: one drawing composed by rule from the CAD kernel's own projection of "
    "one part and from the part's datum, holes, fits and position tolerances as its record "
    "holds them, checked by rules; not a drawing anyone has made a part from"
)
LEFT_OUT_V2 = (
    "not in this drawing: any dimension but the part's overall box and its holes (a step, a "
    "pocket, a notch or a boss is drawn in the views and named in a note, with no dimension); a "
    "stepped hole (a counterbore, a countersink or a spotface: its part is refused whole); any "
    "tolerance but the holes' fits and position tolerances, so nothing that holds the holes' "
    "pattern to the part's edges; any datum but A, a general tolerance, surface texture, the "
    "manufacturing information drawn on the model, the part's material and the process it is "
    "made by, a PDF; a person's sign-off is in neither the drawing nor its record, and whether "
    "the drawing is released is the approval queue's to say: every sheet says NOT FOR "
    "MANUFACTURE, released or not; nothing here claims the drawing is fit to manufacture from"
)
#: What every sheet of layout 2 says in its title block, whatever the approval queue holds.
STAMP = "NOT FOR MANUFACTURE"
#: Why it says so, in the lines below it.
NOTE_V2: tuple[str, ...] = (
    "Every sheet says so: a sheet cannot know its own release. Released is an approve of this "
    "record's bytes in the run's approval",
    "queue; the operator's page and the assembly manual show that state beside the sheet. "
    "Shown, not measured: no part was made from it.",
)
#: Said beside the stamp: a part cannot be made without either, and the sheet gives neither.
NO_MATERIAL = "Neither the part's material nor the process it is made by is named on this sheet."
#: Where that stands: right of the stamp's words, from the title block's left edge.
NO_MATERIAL_AT = 46.0
#: The version whose sheets carry other words in the hole table and none on the material: a
#: record it wrote is drawn with them, byte for byte, so its drawing and its release still hold.
OLDER_WORDS = "1"
#: The versions whose words are known here. A record of any other has no sheet to be held to.
KNOWN_WORDS = (OLDER_WORDS, GENERATOR_VERSION_V2, GENERATOR_VERSION_UNDECLARED)
#: How much less than the part's box a through hole's depth is before the row gives the depth.
WHOLE_DEPTH_MM = 0.01
#: What the help says of the stamp.
RELEASE_WORDS = (
    f"Every sheet carries the words {STAMP} in its title block, released or not: the drawing's "
    "files are the same bytes before and after a release, so the sheet cannot say which it is. "
    "A drawing is released only by an approve of its record's bytes in the run's approval "
    "queue, and the operator's page and the assembly manual show that state beside the sheet"
)
#: How far apart the title block's fields are set in layout 2, to leave room for the stamp.
FIELD_STEP_V2 = 4.4
#: What the sheet writes for a hole the part's role declared no fit for.
NO_FIT = "no fit declared"
#: What no tolerance on the sheet holds, said beside the position tolerances.
NOT_HELD = (
    "They hold the holes to one another through datum A; the pattern's place from the part's "
    "edges is held by no tolerance."
)

STYLE_V2 = (
    STYLE + ".centre{fill:none;stroke:#000;stroke-width:0.18}"
    ".datum-frame{fill:none;stroke:#000;stroke-width:0.35}"
    ".datum-mark{fill:#000;stroke:none}"
    ".datum-letter{font-size:3.5px}.hole-label{font-size:3px}.axis-label{font-size:2.5px}"
    ".cell{font-size:2.5px}.basic{fill:none;stroke:#000;stroke-width:0.18}"
    ".stamp{font-size:3.5px;font-weight:bold}"
    ".origin{fill:none;stroke:#000;stroke-width:0.25}"
)

#: How near a hidden line lies to a visible one to be the same edge drawn twice.
COVER_MM = 0.002
#: The view that shows a datum's face from in front, by the axis its normal is along (x, y, z),
#: and the view that shows that face as one edge, where the datum's mark is put.
FACE_ON: tuple[ViewName, ViewName, ViewName] = ("side", "front", "top")
EDGE_ON: tuple[ViewName, ViewName, ViewName] = ("front", "top", "front")

TABLE_W, ROW = 395.0, 4.0
#: The hole table's columns: the name each cell is marked with, its heading, and where it starts.
COLUMNS: tuple[tuple[str, str, float], ...] = (
    ("hole", "hole", 2.0),
    ("diameter", "diameter as declared", 12.0),
    ("u", "u", 58.0),
    ("v", "v", 76.0),
    ("depth", "depth, entered from", 94.0),
    ("fit", "fit at the declared size (um)", 162.0),
    ("position", "position tolerance", 258.0),
)
POSITION_AT = next(at for name, _head, at in COLUMNS if name == "position")
#: The columns whose values are theoretically exact, and how wide one character of a cell is.
BASIC = ("u", "v")
CELL_ADVANCE = 1.5
NOTE_CHARACTERS, NOTE_STEP, NOTE_LINES = 162, 2.45, 17
#: How wide one character is, as a share of its font's size: the sheet's text is monospace.
ADVANCE_PER_SIZE = 0.6

Vector = tuple[float, float, float]


def length(value_mm: float) -> str:
    """A length as a hole's row writes it: to a thousandth of a millimetre, no trailing zero."""
    kept = Decimal(repr(value_mm)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    text = f"{kept:f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def deviation(value_um: float) -> str:
    """A limit deviation in micrometres with its sign, and zero as a plain 0."""
    return "0" if value_um == 0 else f"{value_um:+g}"


def _micrometres(value_um: float) -> str:
    return "0" if value_um == 0 else f"{value_um:g}"


def _point_on(point: tuple[float, float], line: tuple[tuple[float, float], ...]) -> bool:
    px, py = point
    for (ax, ay), (bx, by) in pairwise(line):
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        along = 0.0 if span == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / span))
        if math.hypot(px - (ax + along * dx), py - (ay + along * dy)) <= COVER_MM:
            return True
    return False


def _covered(
    line: tuple[tuple[float, float], ...], visible: tuple[tuple[tuple[float, float], ...], ...]
) -> bool:
    """Whether every point of ``line``, and each of its steps' middles, is on a visible line."""
    probes = [*line, *(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairwise(line))]
    return all(any(_point_on(probe, seen) for seen in visible) for probe in probes)


def without_covered_hidden(projection: Projection) -> Projection:
    """``projection`` less each hidden line that lies wholly on a visible line of its view.

    The kernel reports an edge behind a visible one as hidden even where the two are drawn on
    the same place; a drawing shows that edge once, as the visible one.
    """
    views = {
        name: ViewLines(
            visible=lines.visible,
            hidden=tuple(line for line in lines.hidden if not _covered(line, lines.visible)),
        )
        for name, lines in projection.views.items()
    }
    return projection.model_copy(update={"views": views})


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


@dataclass(frozen=True)
class _Frame:
    """How one view lays the part's own axes on the sheet."""

    right: Vector
    up: Vector
    low_right: float
    high_up: float
    at: tuple[float, float]
    scale: float

    def place(self, point: Vector) -> tuple[float, float]:
        """Where a point of the part, in its own axes in millimetres, is on the sheet."""
        return (
            self.at[0] + (_dot(point, self.right) - self.low_right) * self.scale,
            self.at[1] + (self.high_up - _dot(point, self.up)) * self.scale,
        )

    def turn(self, direction: Vector) -> tuple[float, float]:
        """A direction of the part as a direction on the sheet (not scaled)."""
        return (_dot(direction, self.right), -_dot(direction, self.up))


def _frame(name: ViewName, box_mm: tuple[float, ...], layout: _Layout) -> _Frame:
    """The view ``name``: to the right is its up direction crossed with where it is seen from."""
    toward, up = VIEW_DIRECTIONS[name]
    right: Vector = (
        float(up[1] * toward[2] - up[2] * toward[1]),
        float(up[2] * toward[0] - up[0] * toward[2]),
        float(up[0] * toward[1] - up[1] * toward[0]),
    )
    upward: Vector = (float(up[0]), float(up[1]), float(up[2]))
    corners = [(box_mm[i], box_mm[j], box_mm[k]) for i in (0, 3) for j in (1, 4) for k in (2, 5)]
    return _Frame(
        right=right,
        up=upward,
        low_right=min(_dot(corner, right) for corner in corners),
        high_up=max(_dot(corner, upward) for corner in corners),
        at=layout.corners[name],
        scale=layout.scale,
    )


def _axis_of(direction: Vector, what: str) -> int:
    """Which of the part's axes ``direction`` is along."""
    for index in range(3):
        if abs(abs(direction[index]) - 1.0) <= 1e-6:  # noqa: PLR2004
            return index
    msg = f"{what} is along none of the part's axes, and this sheet draws only such a datum"
    raise RecordError(msg)


def hole_point(datum: Datum, hole: Hole) -> Vector:
    """Where a hole's axis meets the datum's face, in the part's own axes."""
    corner, u, v = datum.corner.value, datum.u.value, datum.v.value
    pu, pv = hole.position.u.value, hole.position.v.value
    return (
        corner[0] + pu * u[0] + pv * v[0],
        corner[1] + pu * u[1] + pv * v[1],
        corner[2] + pu * u[2] + pv * v[2],
    )


def fit_text(hole: Hole, table: FitTable | None) -> str:
    """What a hole's row says of its fit: the class, its deviations, the mate and the play.

    The class and the deviations are the record's. The mating part's class and the computed
    play are read from the fit table the record names, at the hole's declared nominal diameter
    (the size the record's own fit was looked up at; the measured diameter stands beside it in
    the row) and for the hole's tag; where that table is not this version's, or gives the hole
    another class or other deviations than the record holds, nothing is drawn.
    """
    held = hole.fit
    if held is None:
        return NO_FIT
    if table is None or hole.tag is None:
        msg = f"hole {hole.id} has a fit and the record names no fit table or no tag for it"
        raise RecordError(msg)
    if hole.nominal is None:
        msg = (
            f"hole {hole.id} has a fit and the record holds no declared nominal diameter for "
            "it: a fit is looked up at the declared size, never at the measured one"
        )
        raise RecordError(msg)
    try:
        loaded = fits.shipped_table()
        found = fits.lookup(loaded.table, hole.tag, hole.nominal)
    except fits.FitError as exc:
        msg = f"hole {hole.id}'s fit cannot be read from the fit table: {exc}"
        raise RecordError(msg) from exc
    if loaded.sha256 != table.sha256 or fits.recorded_fit(found) != held:
        msg = (
            f"hole {hole.id}'s fit {held.designation} is not what this version's fit table "
            f"gives a {hole.tag} hole declared {length(hole.nominal.value)} mm"
        )
        raise RecordError(msg)
    said = f"{held.designation} {deviation(held.upper.value)}/{deviation(held.lower.value)} um"
    if found.mate is None or found.play is None:
        return f"{said}; no mating part"
    tight, loose = found.play.tightest.value, found.play.loosest.value
    if found.character == "clearance":
        play = f"clearance {_micrometres(tight)} to {_micrometres(loose)} um"
    elif found.character == "interference":
        play = f"interference {_micrometres(-loose)} to {_micrometres(-tight)} um"
    else:
        play = f"from interference {_micrometres(-tight)} to clearance {_micrometres(loose)} um"
    return f"{said}; mate {found.mate.tolerance_class}, {play}"


def _screw_text(hole: Hole) -> str:
    """The screw's diameter a computed value was taken with: F = H - T, from the record's own H, T.

    The record holds no thread, so the row gives the size: a reader with a larger screw in hand
    then sees that the tolerance is not for it.
    """
    held = hole.position_tolerance
    if held is None or hole.nominal is None or hole.fit is None:
        return ""
    smallest = hole.nominal.value + hole.fit.lower.value / 1000
    return f", F = {length(smallest - held.tolerance.value)} mm"


def position_text(hole: Hole, version: str = GENERATOR_VERSION_V2) -> str:
    """What a hole's row says of its position tolerance: the zone, the datum, and whose value it is.

    The value is computed for a screw's clearance hole and the designer's stated one for a
    fitted hole (:mod:`.position`); which it is follows from the hole's tag, as recorded. A
    fitted hole with no stated tolerance, and a screw's hole whose screw is neither declared nor
    found among the standard clearance holes, say so; a hole with no declared function has none.
    """
    held = hole.position_tolerance
    if held is None:
        if hole.tag is None:
            return position.NO_TOLERANCE
        return position.NO_FASTENER if hole.tag in position.COMPUTED_TAGS else position.NOT_DECLARED
    said = f"dia {length(held.tolerance.value)} {held.zone} zone to {' '.join(held.datums)}"
    if hole.tag in position.COMPUTED_TAGS:
        screw = "" if version == OLDER_WORDS else _screw_text(hole)
        return f"{said}; computed, {position.RELATION}{screw}"
    return f"{said}; {position.DECLARED}"


def entered_from(hole: Hole, datum: Datum) -> str:
    """Which side a blind hole is drilled from: the datum's, or the one opposite it.

    A hole's recorded axis points into the material from its open end, so a hole that runs
    against the datum's outward normal enters on the datum's side.
    """
    against = _dot(hole.axis.value, datum.face.normal.value) < 0
    return f"{datum.letter}'s side" if against else f"the side opposite {datum.letter}"


def diameter_text(hole: Hole, version: str = GENERATOR_VERSION_V2) -> str:
    """A hole's diameter: as the role declared it, with the measured one beside it."""
    measured = length(hole.diameter.value)
    if hole.nominal is None:
        if version == OLDER_WORDS:
            return f"dia {measured} measured, none declared"
        return f"dia {measured} (none declared)"
    return f"dia {length(hole.nominal.value)} (measured {measured})"


def depth_text(
    hole: Hole, datum: Datum, box_mm: tuple[float, ...], version: str = GENERATOR_VERSION_V2
) -> str:
    """How deep a hole goes: ``through`` alone only where it crosses the part's whole box.

    A hole through one wall of a channel or a hollow part goes less far than the box, and
    ``through`` alone would have the far wall drilled as well. The row then gives both lengths;
    which wall it is the record does not hold, so the row sends the reader to the views.
    """
    depth = hole.depth.value
    if hole.kind == "blind":
        return f"blind {length(depth)} deep from {entered_from(hole, datum)}"
    along = _axis_of(datum.face.normal.value, "the datum's face")
    whole = box_mm[along + 3] - box_mm[along]
    if version == OLDER_WORDS or whole - depth <= WHOLE_DEPTH_MM:
        return "through"
    return f"through {length(depth)} of {length(whole)} only; see views"


def hole_row(
    hole: Hole,
    table: FitTable | None,
    datum: Datum,
    box_mm: tuple[float, ...],
    version: str = GENERATOR_VERSION_V2,
) -> dict[str, str]:
    """One hole's row of the hole table, by column, in the words of the drawing's ``version``."""
    return {
        "hole": hole.id,
        "diameter": diameter_text(hole, version),
        "u": length(hole.position.u.value),
        "v": length(hole.position.v.value),
        "depth": depth_text(hole, datum, box_mm, version),
        "fit": fit_text(hole, table),
        "position": position_text(hole, version),
    }


def _table_height(holes: int) -> float:
    return 0.0 if holes == 0 else (holes + 1) * ROW + 4.0


def _hole_table(
    holes: tuple[Hole, ...],
    table: FitTable | None,
    datum: Datum,
    box_mm: tuple[float, ...],
    version: str,
) -> list[str]:
    if not holes:
        return []
    height = _table_height(len(holes)) - 2.0
    x0 = SHEET_W - BORDER - TABLE_W
    y0 = SHEET_H - BORDER - TITLE_H - 2.0 - height
    out = [
        '<g id="hole-table">',
        f'<rect class="border" x="{number(x0)}" y="{number(y0)}" width="{number(TABLE_W)}" '
        f'height="{number(height)}"/>',
    ]
    out += [
        f'<text class="label" x="{number(x0 + at)}" y="{number(y0 + ROW)}">{escape(head)}</text>'
        for _, head, at in COLUMNS
    ]
    for index, hole in enumerate(holes):
        row = hole_row(hole, table, datum, box_mm, version)
        y = y0 + ROW * (index + 2)
        out += [
            f'<text class="cell" data-hole={quoteattr(hole.id)} data-column={quoteattr(name)} '
            f'x="{number(x0 + at)}" y="{number(y)}">{escape(row[name])}</text>'
            for name, _, at in COLUMNS
        ]
        if hole.position_tolerance is None:
            continue
        # A hole held by a position tolerance has its position as theoretically exact
        # dimensions, each written in a frame, and its tolerance in a frame that names the
        # datum; a hole with no position tolerance keeps plain dimensions.
        out.append(
            f'<rect class="basic" data-control-frame={quoteattr(hole.id)} '
            f'x="{number(x0 + POSITION_AT - 1.0)}" y="{number(y - 2.8)}" '
            f'width="{number(TABLE_W - POSITION_AT)}" height="{number(3.6)}"/>'
        )
        out += [
            f'<rect class="basic" data-basic={quoteattr(f"{hole.id}-{name}")} '
            f'x="{number(x0 + at - 1.0)}" y="{number(y - 2.8)}" '
            f'width="{number(len(row[name]) * CELL_ADVANCE + 2.0)}" height="{number(3.6)}"/>'
            for name, _, at in COLUMNS
            if name in BASIC
        ]
    out.append("</g>")
    return out


def _line(start: tuple[float, float], end: tuple[float, float], kind: str) -> str:
    return (
        f'<path class="{kind}" d="M{number(start[0])} {number(start[1])} '
        f'L{number(end[0])} {number(end[1])}"/>'
    )


def _holes_drawn(datum: Datum, holes: tuple[Hole, ...], frame: _Frame) -> list[str]:
    """Each hole's centre mark and name, and the corner its position is from.

    Drawn on the view that shows the datum's face from in front, with the two directions the
    positions are measured along.
    """
    out = ['<g id="holes">']
    corner = frame.place(datum.corner.value)
    # The origin itself: a small cross on the corner, and the word beside it, away from the
    # two arrows. The corner is the box's, so on a part that is not its whole box the cross
    # can stand in the air; the notes say so.
    away = [-sum(frame.turn(d)[i] for d in (datum.u.value, datum.v.value)) for i in (0, 1)]
    out.append(
        _line((corner[0] - 1.2, corner[1] - 1.2), (corner[0] + 1.2, corner[1] + 1.2), "origin")
    )
    out.append(
        _line((corner[0] - 1.2, corner[1] + 1.2), (corner[0] + 1.2, corner[1] - 1.2), "origin")
    )
    out.append(
        f'<text class="axis-label" data-origin={quoteattr(datum.letter)} '
        f'x="{number(corner[0] + away[0] * 4.0)}" y="{number(corner[1] + away[1] * 3.0 + 0.9)}" '
        f'text-anchor="middle">origin</text>'
    )
    for name, direction in (("u", datum.u.value), ("v", datum.v.value)):
        dx, dy = frame.turn(direction)
        tip = (corner[0] + dx * 9.0, corner[1] + dy * 9.0)
        out.append(_line(corner, tip, "dimension-line"))
        out.append(_arrow(tip, (dx, dy)))
        out.append(
            f'<text class="axis-label" data-axis="{name}" '
            f'x="{number(tip[0] + dx * 2.0 + abs(dy) * 2.0)}" '
            f'y="{number(tip[1] + dy * 2.0 - abs(dx) * 1.5 + 0.9)}" text-anchor="middle">'
            f"{name}</text>"
        )
    for hole in holes:
        x, y = frame.place(hole_point(datum, hole))
        reach = hole.diameter.value / 2 * frame.scale + 1.5
        out.append(_line((x - reach, y), (x + reach, y), "centre"))
        out.append(_line((x, y - reach), (x, y + reach), "centre"))
        beside = (number(x + reach * 0.75), number(y - reach * 0.75))
        out.append(
            f'<text class="hole-label" data-hole-label={quoteattr(hole.id)} '
            f'x="{beside[0]}" y="{beside[1]}">{escape(hole.id)}</text>'
        )
    out.append("</g>")
    return out


def _datum_mark(datum: Datum, frame: _Frame, extent: _Extent) -> list[str]:
    """The datum's mark, on the view that shows the datum's face as one edge.

    A filled triangle standing on the edge and the letter in a frame, three quarters of the
    way along the edge.
    """
    normal = datum.face.normal.value
    dx, dy = frame.turn(normal)
    px, py = frame.place(datum.face.centre.value)
    # Along the edge on the sheet: the direction square to the mark's own.
    ex, ey = abs(dy), abs(dx)
    along = (extent.width if ex else extent.height) * frame.scale / 4
    px, py = px + ex * along, py + ey * along
    half, tall, stem, box = 1.5, 2.6, 4.0, 5.0
    apex = (px + dx * tall, py + dy * tall)
    middle = (px + dx * (stem + box / 2), py + dy * (stem + box / 2))
    return [
        f'<g id="datum" data-datum={quoteattr(datum.letter)}>',
        f'<path class="datum-mark" d="M{number(px - ex * half)} {number(py - ey * half)} '
        f"L{number(px + ex * half)} {number(py + ey * half)} "
        f'L{number(apex[0])} {number(apex[1])} Z"/>',
        _line(apex, (px + dx * stem, py + dy * stem), "dimension-line"),
        f'<rect class="datum-frame" x="{number(middle[0] - box / 2)}" '
        f'y="{number(middle[1] - box / 2)}" width="{number(box)}" height="{number(box)}"/>',
        f'<text class="datum-letter" data-datum-letter={quoteattr(datum.letter)} '
        f'x="{number(middle[0])}" y="{number(middle[1] + 1.2)}" text-anchor="middle">'
        f"{escape(datum.letter)}</text>",
        "</g>",
    ]


def _triple(vector: tuple[float, ...]) -> str:
    return "(" + ", ".join(length(c) for c in vector) + ")"


def notes(
    datum: Datum,
    holes: tuple[Hole, ...],
    table: FitTable | None,
    pmi: Pmi | None,
    not_dimensioned: tuple[str, ...] = (),
    version: str = GENERATOR_VERSION_V2,
) -> tuple[tuple[str, str], ...]:
    """The sheet's notes, each with the name it is marked by.

    What the part has that is given no dimension (first, where there is any), the datum's
    rule, where hole positions are from and whether that origin is a point of the part, how
    each position tolerance's value came about and what it does not hold (and, on a sheet of the
    version that leaves such a hole open, which threads are never taken from a hole's size), the
    fit table's source with its limit, and the STEP file with PMI.
    """
    never = (
        ", but never as M3.5, M4.5 or M7: such a hole with no screw declared has no tolerance"
        if version == GENERATOR_VERSION_UNDECLARED
        else ""
    )
    face = datum.face
    said: list[tuple[str, str]] = []
    if not_dimensioned:
        said.append(
            (
                "not-dimensioned",
                "THIS PART HAS FEATURES THIS VERSION DOES NOT DIMENSION: "
                f"{'; '.join(not_dimensioned)}. Only the part's box and its holes are "
                "dimensioned; the rest is in the views and the STEP file's geometry alone.",
            )
        )
    said.append(
        (
            "datum",
            f"Datum {datum.letter}: the {datum.chosen_by}, {length(face.area.value)} mm2, "
            f"outward normal {_triple(face.normal.value)}, centre {_triple(face.centre.value)} mm; "
            f"{datum.tie_break}.",
        )
    )
    seen = LABELS[FACE_ON[_axis_of(face.normal.value, "the datum's face")]]
    origin = (
        "the part is not its whole box, so the origin need not be a point of the part"
        if not_dimensioned
        else f"the origin is a corner of datum {datum.letter}'s face"
    )
    if holes:
        said.append(
            (
                "positions",
                f"Hole positions u, v: in mm from the origin, the corner "
                f"{_triple(datum.corner.value)} mm of "
                f"the part's box on datum {datum.letter}, marked on the {seen} view, along u "
                f"{_triple(datum.u.value)} and "
                f"v {_triple(datum.v.value)} in the part's own axes; {origin}. Each hole's axis "
                f"is square to datum {datum.letter}.",
            )
        )
        said.append(
            (
                "tolerances",
                f"Position tolerances: to datum {datum.letter} alone, a {position.ZONE} zone, no "
                f"material condition modifier. {NOT_HELD} Framed u and v are theoretically "
                "exact; unframed ones are plain dimensions. A screw's clearance hole's value is "
                f"computed, {position.RELATION} (ASME Y14.5-2009, Nonmandatory Appendix B, B.3, "
                "floating fastener), from the hole's smallest size and the screw's largest "
                "diameter, as declared or as the thread whose ISO 273 clearance hole the size "
                f"is{never}; a fitted hole's is {position.DECLARED}, or not declared; a hole with "
                "no declared function has none.",
            )
        )
    if table is None:
        said.append(("fits", "Fits: no fit was looked up; no hole of this part carries one."))
    else:
        screws = any(hole.tag in position.COMPUTED_TAGS for hole in holes)
        said.append(
            (
                "fits",
                f"Fits: {table.source} ({table.file}, sha256 {table.sha256}); each at the "
                "hole's declared size."
                + (
                    " A screw's clearance hole is H13 whatever its ISO 273 series."
                    if screws
                    else ""
                ),
            )
        )
    if pmi is None:
        said.append(("pmi", "No STEP file with manufacturing information is beside this drawing."))
    elif not pmi.entities:
        said.append(
            (
                "pmi",
                f"STEP file {pmi.file.file} (sha256 {pmi.file.sha256}): geometry only; the "
                "tolerances are on this sheet and in its record, and none is in that file.",
            )
        )
    else:
        said.append(
            (
                "pmi",
                f"STEP AP242 file with manufacturing information: {pmi.file.file} (sha256 "
                f"{pmi.file.sha256}), {len(pmi.entities)} entities a reader must find for the "
                "datum and each hole's size, fit and position tolerance.",
            )
        )
    return tuple(said)


def _notes(said: tuple[tuple[str, str], ...]) -> list[str]:
    lines = [
        (name, line)
        for name, text in said
        for line in textwrap.wrap(text, NOTE_CHARACTERS, break_long_words=False)
    ]
    if len(lines) > NOTE_LINES:
        msg = f"the sheet's notes take {len(lines)} lines and it has room for {NOTE_LINES}"
        raise RecordError(msg)
    x, y0 = BORDER + 2.0, SHEET_H - BORDER - TITLE_H + 3.0
    out = ['<g id="notes">']
    out += [
        f'<text class="note" data-note={quoteattr(name)} x="{number(x)}" '
        f'y="{number(y0 + i * NOTE_STEP)}">{escape(line)}</text>'
        for i, (name, line) in enumerate(lines)
    ]
    out.append("</g>")
    return out


def _svg_v2(  # noqa: PLR0913 - each is one thing the record holds
    projection: Projection,
    *,
    part: str,
    shown: dict[str, str],
    fields: dict[str, str],
    datum: Datum,
    holes: tuple[Hole, ...],
    table: FitTable | None,
    pmi: Pmi | None,
    not_dimensioned: tuple[str, ...],
    version: str,
) -> tuple[str, _Layout]:
    views: dict[str, _Extent] = {name: _extent(projection.views[name]) for name in VIEWS}
    layout = _layout_v2(views, len(holes))
    normal_axis = _axis_of(datum.face.normal.value, "the datum's face")
    face_on, edge_on = FACE_ON[normal_axis], EDGE_ON[normal_axis]
    body = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{SHEET_W:g}mm" height="{SHEET_H:g}mm" '
        f'viewBox="0 0 {SHEET_W:g} {SHEET_H:g}">',
        f"<title>{escape(part)}: drawing</title>",
        f"<style>{STYLE_V2}</style>",
        f'<rect class="border" x="{number(BORDER)}" y="{number(BORDER)}" '
        f'width="{number(SHEET_W - 2 * BORDER)}" height="{number(SHEET_H - 2 * BORDER)}"/>',
    ]
    for name in VIEWS:
        body += _view(name, projection.views[name], layout.corners[name], views[name],
                      layout.scale)  # fmt: skip
    body += _dimensions(layout, views, shown)
    body += _datum_mark(datum, _frame(edge_on, projection.box_mm, layout), views[edge_on])
    body += _holes_drawn(datum, holes, _frame(face_on, projection.box_mm, layout))
    body += _hole_table(holes, table, datum, projection.box_mm, version)
    body += _notes(notes(datum, holes, table, pmi, not_dimensioned, version))
    body += _title_block(
        {**fields, "scale": layout.shown_as},
        stamp=(STAMP, NOTE_V2),
        beside=None if version == OLDER_WORDS else NO_MATERIAL,
    )
    body.append("</svg>")
    return "\n".join(body) + "\n", layout


@dataclass(frozen=True)
class ComposedV2:
    """A drawing of layout 2 as it is written: its SVG, its projection's text and its record."""

    svg: str
    projection: str
    record: DrawingRecordV2


def compose_v2(  # noqa: PLR0913 - each is one thing the record holds
    projection: Projection,
    part: PartRecord,
    drawn_from: FileEntry,
    *,
    features: FileEntry,
    datum: Datum,
    holes: tuple[Hole, ...],
    fit_table: FitTable | None,
    pmi: Pmi | None,
    not_dimensioned: tuple[str, ...] = (),
    version: str = GENERATOR_VERSION_V2,
) -> ComposedV2:
    """The drawing of ``part`` in layout 2: the views, the datum, the holes and what each carries.

    ``features`` names the file the datum and the holes were read from; ``datum`` and ``holes``
    are as the record will hold them, each hole with its tag, fit and position tolerance already
    given or left null; ``fit_table`` and ``pmi`` are the record's entries, or None;
    ``not_dimensioned`` is what the part's faces have that the drawing gives no dimension
    (:func:`~physgate.build.drawings.check_features.not_dimensioned`); ``version`` is the
    generator's the part's declaration asks for (:func:`.fits.generator_version`). The sheet
    is drawn from those and the projection alone (:func:`drawn` draws the same bytes from the
    written record), and a hidden line lying on a visible one is left out of both the sheet and
    the projection written beside it (:func:`without_covered_hidden`).

    Raises:
        RecordError: as :func:`compose`; or the datum's face is along none of the part's axes,
            a hole's fit is not the fit table's, or the notes do not fit the sheet.
    """
    require_the_part_s_shape(projection, part)
    projection = without_covered_hidden(projection)
    extents = part.values.bounding_box.extents_mm()
    shown: dict[str, str] = {name: shown_dimension(extents[name]) for name in OVERALL}
    fields = {
        "part": part.part,
        "units": "mm",
        "scale": "",
        "geometry_hash": part.geometry_hash,
        "drawn_from": drawn_from.file,
        "projection": PROJECTION_METHOD,
        "generator": f"{GENERATOR} {version}",
    }
    svg, layout = _svg_v2(
        projection, part=part.part, shown=shown, fields=fields, datum=datum, holes=holes,
        table=fit_table, pmi=pmi, not_dimensioned=not_dimensioned, version=version,
    )  # fmt: skip
    fields["scale"] = layout.shown_as
    projection_text = compact(projection)
    stem = part.part
    record = DrawingRecordV2.model_validate(
        {
            "schema": SCHEMA_V2,
            "kind": "drawing",
            "shown": SHOWN_V2,
            "left_out": LEFT_OUT_V2,
            "part": stem,
            "geometry_hash": part.geometry_hash,
            "drawn_from": drawn_from,
            "files": DrawingFilesV2(
                svg=entry_of(svg.encode("utf-8"), f"{stem}.svg"),
                projection=entry_of(projection_text.encode("utf-8"), f"{stem}.projection.json"),
                features=features,
            ),
            "sheet": Sheet(
                size=SHEET_SIZE,
                width=Millimetres(value=SHEET_W, unit="mm"),
                height=Millimetres(value=SHEET_H, unit="mm"),
            ),
            "scale": Scale(value=layout.scale, unit="1", shown_as=layout.shown_as),
            "units": "mm",
            "projection_method": PROJECTION_METHOD,
            "views": tuple(_view_record(name, projection.views[name]) for name in VIEWS),
            "overall": {q: Millimetres(value=float(v), unit="mm") for q, v in shown.items()},
            "shown_to": Millimetres(value=SHOWN_TO_MM, unit="mm"),
            "rounding": ROUNDING,
            "agreement_within": Millimetres(value=AGREEMENT_MM, unit="mm"),
            "title_block": fields,
            "generator": Generator(name=GENERATOR, version=version),
            "libraries": dict(projection.libraries),
            "datum": datum,
            "holes": holes,
            "fit_table": fit_table,
            "pmi": pmi,
            "not_dimensioned": not_dimensioned,
        }
    )
    return ComposedV2(svg=svg, projection=projection_text, record=record)


def drawn(record: DrawingRecordV2, projection: Projection) -> str:
    """The sheet of a layout 2 drawing, from its record and the projection beside it alone.

    The same bytes :func:`compose_v2` wrote: nothing on the sheet comes from anywhere else. A
    record is drawn in the words of the version that wrote it (:data:`KNOWN_WORDS`).

    Raises:
        RecordError: the record has no datum, or it is not a record this version draws.
    """
    if record.generator.version not in KNOWN_WORDS:
        msg = (
            f"the record was written by version {record.generator.version} of the generator, and "
            f"the words of versions {', '.join(KNOWN_WORDS[:-1])} and {KNOWN_WORDS[-1]} alone are "
            "known here"
        )
        raise RecordError(msg)
    if record.datum is None:
        msg = "the record has no datum, and a sheet of layout 2 is drawn from one"
        raise RecordError(msg)
    shown: dict[str, str] = {name: shown_dimension(record.overall[name].value) for name in OVERALL}
    svg, layout = _svg_v2(
        projection, part=record.part, shown=shown, fields=dict(record.title_block),
        datum=record.datum, holes=record.holes, table=record.fit_table, pmi=record.pmi,
        not_dimensioned=record.not_dimensioned, version=record.generator.version,
    )  # fmt: skip
    if layout.shown_as != record.scale.shown_as:
        msg = (
            f"the record's scale is {record.scale.shown_as}, and this version places the "
            f"views at {layout.shown_as}"
        )
        raise RecordError(msg)
    return svg
