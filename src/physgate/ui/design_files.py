"""The operator UI's read routes over the design files a run's modules made.

A module that merged leaves its files in the run's own folder of merged work, under the module
directory its plan line names: a part's result record with its STEP and STL beside it in
``exports``, or a schematic with its rules-check report, netlist and parts list in ``exports``.
These routes show the operator those files and only those.

**Every file shown is as the module recorded it.** No file here is checked by the harness: no
value of a file is compared with a limit, no rule is run again, and no file is made again. Two
things are added, each said to be an addition: whether a file's bytes are still the ones a
record of the module names, and, beside a parts list, the verdict the bill-of-materials check
gives the plan's line of the same part number (below).

**Nothing is read outside a module's own folder.** A module is named by its subtask id, and its
directory is taken from the run's own plan line, never from a request. Every file is reached one
name at a time from the run's directory: each name must be listed in its folder by exactly that
spelling (so a folder called ``Exports`` is never read as ``exports``, on a volume that folds
case too), no name may be a link, and the path as built is held to the allowlist. A record that
names a file by anything but a plain name in the module or in its ``exports`` is not followed.

**A file whose bytes are not the ones its record names is said to be changed**, never shown as
if it were the recorded file. A file no record names is said to have no record of its bytes. A
part's result record names its exports by size and sha256. A schematic's exports are named by a
record only when the module kept the helper's answer as a result record; where it did not, there
is nothing to hold them to, and the answer says so.

**The schematic is never drawn from its source here.** A KiCad file is shown by name, size and
sha256. A picture of it is served only through a picture's record: a command a person runs
after the run makes the picture with KiCad from the schematic's committed bytes and writes it,
with a small closed record, into the run's folder of schematic pictures (:data:`PICTURES`),
outside every module. The record is read closed; it must be of this module and this schematic;
the picture's bytes must be the ones the record names, and the schematic in the module the one
the record names, else the answer says which changed and nothing is served; the commit it
names must be this module's merge commit in the run's own log; and the bytes must pass
:func:`svg_refusal`. The bytes judged are the bytes sent, read
once. A file named like a picture in a module's own ``exports`` is listed with the module's
files and never served: no record says what made it. With no record the answer says that
no picture was made.

**What a picture may hold** (:func:`svg_refusal`): no document type, no entity, no processing
instruction; only plain shapes and text; only attributes that place and name them; and, beyond
that plain vocabulary, exactly the attributes the command writes from KiCad's schematic plotter
(:data:`KICAD_ATTRIBUTES`), each held to its value: a paint is a hex colour or ``none``, a
width or an opacity a number, a dash pattern a list of numbers, a cap, a join or a fill rule one
of a few keywords. No value among them can name a resource: there is no function, so no
``url()``. **No ``style`` attribute and no ``<style>`` element is served at all**: the page's
content security policy forbids inline styles, a browser that holds an image to that policy
would draw a styled picture black, and a style is where a resource can be named. An embedded
bitmap, a link, a script, an event handler, a reference of any kind and an element or attribute
of another namespace are outside it too, and one of them refuses the whole file. Nothing is
ever removed from a file to make it pass.

**Reports are read, never judged.** The rules check's findings are counted by severity as the
report words them, an excluded finding is listed with the reason the report holds for it, and
the report's date is said to be the fixed time the helper stamps, where it is. The netlist is
read as one s-expression by a bounded reader that runs nothing, and the parts list as the table
it is.

**A parts list's line is given the bill-of-materials check's verdict where one key joins them.**
That check keys on a plan node id, which a parts list's line does not hold; what both can hold
is the maker's part number: the plan gives one to a component, and a parts list may record one
in a column (:data:`PART_NUMBER_HEADERS`). A line is joined when its cell under that column is,
character for character, the part number of exactly one line of the check (:data:`BOM_KEY`).
The verdict, the region the part ships from and the import VAT and customs flags are then the
check's own, read through its package from the run's log and the example price sheet committed
with the code, and nothing else: no file is written, no network is asked, and every answer
that carries a verdict says they are example prices (:data:`EXAMPLE_PRICES`). A list with no
part-number column is joined to nothing (:data:`BOM_NOT_JOINED`), a line with no part number,
with one no line of the check carries, or with one two lines carry, says which; and every line
of the check that no row of the list is joined to is listed beside the list, so a failing line
is never out of sight because no row names it.

**A firmware module's files are listed, and none is checked.** A module whose plan line names a
role of the firmware domain has its committed files listed by name, size and sha256 under the
same rules as every other file here: ``platformio.ini`` and ``README.md`` and the JSON files at
its top, and the sources, headers, scenarios and tools in its folders of those names
(:data:`FIRMWARE_FOLDERS`), each by an ending of its folder's, and the files ``platformio.ini``
names; the answer says which these are (:data:`FIRMWARE_SCOPE`). A file under a folder the
downloads never serve from is not listed either. No harness check is made on
them: no source is compiled, no simulation run again, no criterion judged
(:data:`FIRMWARE_NOT_CHECKED`). A top-level JSON file that names the program it simulated
(:func:`physgate.build.firmware.record.simulated_elf`) is read as a simulation record, and its
criteria are shown as it words them, met or not, never judged.

**The firmware image is served only through its record**, as a schematic's picture is: a command
a person runs after the run (``python -m physgate.build.firmware``) builds the module's committed
bytes at its merge commit with the run's toolchain and writes the ELF, the HEX and a small closed
record into the run's folder of firmware images, outside every module. The record must be of this
module and this run's merge commit, and both images' bytes the ones it names, else nothing is
served and the answer says why. The ELF's sha256 is held to the module's simulation record as
read now, never to what the image's record says of it: where they are equal the image is said
to be the simulated one's bytes, where they are not it is said to be rebuilt and to differ from
the simulated image, and where no simulation record names one image there is nothing to compare.
With no record the answer says that no image was built. The record names every file of the
module the merge commit holds: where it is of this module and its merge commit, each file listed
is said to match it, to have changed, or to be not in the merge commit. A file it names as left
out of the build (a ``.gitignore``, a ``.gitkeep``) is named beside what is listed.

**No path of the machine.** Every file is named relative to the run or to its module.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal
from xml.etree import ElementTree

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

import physgate.build.firmware.record as firmware_record
from physgate.build.bom.check import LineResult, check_log
from physgate.build.bom.sheet import EXAMPLE_SHEET, Sheet, SheetError, load_sheet
from physgate.orchestrator.events import (
    Merged,
    SubtaskPlanned,
    SubtaskRestarted,
    planned_subtasks,
    read_events,
)
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, PathRefusedError, UIError
from physgate.ui.names import never_served, never_shown
from physgate.ui.readers import EVENTS, run_dir_of
from physgate.ui.routes import Context, Response, json_response

#: Where a run keeps its merged work: the orchestrator's own worktree on the run branch. A test
#: holds these two names to the orchestrator's.
MERGED_WORK = ("worktrees", "_integration")
#: The folder of a module its helpers write exports into.
EXPORTS = "exports"
#: The folder of a run its drawings lie in, one folder per part, and a drawing record's suffix.
DRAWINGS_DIR = "drawings"
DRAWING_SUFFIX = ".drawing.json"
#: The suffixes of the files a module's design is read from.
RESULT_SUFFIX = ".result.json"
SCHEMATIC_SUFFIX = ".kicad_sch"
REPORT_SUFFIX = ".erc.json"
NETLIST_SUFFIX = ".net"
PARTS_SUFFIX = ".csv"
IMAGE_SUFFIX = ".svg"
#: The folder of a run its schematic pictures lie in, one folder per module directory, and the
#: suffix of a picture's record. A test holds these to the command's own.
PICTURES = "schematics"
PICTURE_RECORD_SUFFIX = ".picture.json"
#: The time the circuit helper stamps on a report and a netlist, so a text export repeats. A test
#: holds it to the helper's own constant.
FIXED_DATE = "2000-01-01T00:00:00"
#: The media type an image of a schematic is served as, and no other: its text is UTF-8, said so
#: that a browser cannot choose another reading of the bytes.
SVG_TYPE = "image/svg+xml; charset=utf-8"

#: The most of each file that is read; a longer one is not read at all.
MAX_RECORD_BYTES = 1 << 20
MAX_REPORT_BYTES = 2_000_000
MAX_NETLIST_BYTES = 4 << 20
MAX_PARTS_BYTES = 1 << 20
#: An image is parsed whole to be judged, on every request that shows it, and a parsed tree costs
#: many times its file in memory (8 MiB of nested or empty groups took about half a gigabyte).
#: Half a mebibyte of either costs 21 to 28 MB and under a tenth of a second (measured), and is
#: several times a schematic's real image (100 to 150 kB).
MAX_SVG_BYTES = 512 << 10
MAX_PICTURE_RECORD_BYTES = 1 << 16
#: The most of a file that is hashed to say whether it is the one its record names.
MAX_FILE_BYTES = 256 << 20
#: The most entries of one folder that are looked at, and of each list that is sent.
MAX_ENTRIES = 512
MAX_FINDINGS = 1000
MAX_NETS = 2000
MAX_CONNECTIONS = 4000
MAX_ROWS = 2000
MAX_COLUMNS = 32
#: The most claims of one file by the module's records that are sent.
MAX_CLAIMS = 8
#: The most of one text of a report, a netlist or a parts list that is sent.
MAX_TEXT = 200
#: How deep a result record's values and a netlist's lists may nest.
MAX_DEPTH = 8
MAX_LIST_DEPTH = 64

#: A plain file name in a module: no separator, no leading dot.
_PLAIN = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}"
_PLAIN_NAME = re.compile(rf"^{_PLAIN}$")
#: A file as a record names it: in the module itself or in its exports folder, nowhere else.
_RECORDED_FILE = re.compile(rf"^(?:{EXPORTS}/)?{_PLAIN}$")
#: A part's and a schematic's name, as the helpers accept one.
_STEM = r"[a-z0-9][a-z0-9_-]{0,63}"
_RESULT_FILE = re.compile(rf"^({_STEM}){re.escape(RESULT_SUFFIX)}$")
_SCHEMATIC_FILE = re.compile(rf"^({_STEM}){re.escape(SCHEMATIC_SUFFIX)}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
#: The headers a parts list may give a part number under, folded to lower case.
PART_NUMBER_HEADERS = frozenset(
    {
        "mpn",
        "part number",
        "part_number",
        "manufacturer part number",
        "manufacturer_part_number",
        "maker part number",
        "mfr part number",
    }
)
#: Why no line of a parts list carries the bill-of-materials check's verdict, where the list
#: records no part number.
BOM_NOT_JOINED = (
    "the bill-of-materials check looks a part up by its plan node id, and a parts list's line "
    "holds a reference and a value: no record joins the two, so no line of this list carries a "
    "verdict, and the check's own lines, where it has any, are listed below"
)
#: Why no line is joined where the check has no line for the run.
BOM_NO_LINES = (
    "the bill-of-materials check has no line for this run: its plan lists no part a person "
    "left to find, so there is no verdict to show"
)
#: How a line of a parts list is joined to a line of the bill-of-materials check.
BOM_KEY = (
    "a line of this list is joined to a line of the bill-of-materials check by the maker's part "
    "number: the cell under the list's part-number column, exactly as written, equal to the "
    "part number the run's plan gives the component. Nothing is folded, trimmed or matched in "
    "part, and a part number two lines of the check carry joins neither"
)
#: What every answer that carries a verdict is labelled, and what the label means.
EXAMPLE_PRICES = "example prices"
EXAMPLE_PRICES_MEAN = (
    "the verdicts are the bill-of-materials check's against the example price sheet committed "
    "with the code: not live distributor data, not measured, and nothing is ordered"
)
#: The reason held where the check was not asked: the listing shows no parts list.
NOT_ASKED = "the bill-of-materials check is not asked where no parts list is shown"
#: The most lines of the check listed beside one parts list, as joined to no row of it. Every
#: line of the check is joined against; only the list of those left over is cut.
MAX_BOM_LINES = 64

_SVG_NS = "{http://www.w3.org/2000/svg}"
#: The only declaration an image may open with.
_XML_DECLARATION = b'<?xml version="1.0" encoding="UTF-8"?>'
#: The elements a plain drawing is made of. Each draws from its own attributes alone; none
#: refers to another resource, runs anything or holds markup of another kind.
SVG_ELEMENTS = frozenset(
    {
        "svg",
        "title",
        "desc",
        "g",
        "path",
        "rect",
        "circle",
        "ellipse",
        "line",
        "polyline",
        "polygon",
        "text",
        "tspan",
    }
)
#: The attributes that place, size and name those elements. None takes a reference: no ``href``,
#: no ``style``, no paint (a paint may name a resource by ``url()``), and no event handler.
SVG_ATTRIBUTES = frozenset(
    {
        "width",
        "height",
        "viewBox",
        "id",
        "class",
        "x",
        "y",
        "x1",
        "y1",
        "x2",
        "y2",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "d",
        "points",
        "transform",
        "text-anchor",
    }
)
#: A markup declaration that is no comment: a document type, an entity, an attribute list, a
#: marked section. A plain drawing holds none.
_DECLARATION = re.compile(rb"<!(?!--)")
_DATA_ATTRIBUTE = re.compile(r"^data-[a-z][a-z0-9-]{0,31}$")
_NUMBER = r"-?[0-9]{1,9}(?:\.[0-9]{1,9})?"
_A_NUMBER = re.compile(_NUMBER)
_PAINT = re.compile(r"#[0-9A-Fa-f]{6}|none")
#: A paint as an attribute of a group or a path, each with the only values it may hold. None of
#: these values is a function, so none can name a resource.
PAINT_ATTRIBUTES: Mapping[str, re.Pattern[str]] = {
    "fill": _PAINT,
    "stroke": _PAINT,
    "fill-opacity": _A_NUMBER,
    "stroke-opacity": _A_NUMBER,
    "stroke-width": _A_NUMBER,
    "stroke-linecap": re.compile(r"round|butt|square"),
    "stroke-linejoin": re.compile(r"round|miter|bevel"),
    "stroke-dasharray": re.compile(rf"{_NUMBER}(?:,{_NUMBER}){{0,15}}"),
    "fill-rule": re.compile(r"evenodd|nonzero"),
}
#: What a picture made from KiCad's schematic plotter holds beyond the plain vocabulary: by
#: element, each attribute with the only values it may hold. Established from KiCad 10.0.8's
#: own output, its style declarations written as attributes by the command that makes pictures.
KICAD_ATTRIBUTES: Mapping[str, Mapping[str, re.Pattern[str]]] = {
    "svg": {"version": re.compile(r"1\.1")},
    "g": PAINT_ATTRIBUTES,
    "path": PAINT_ATTRIBUTES,
    "text": {
        "textLength": _A_NUMBER,
        "font-size": _A_NUMBER,
        "lengthAdjust": re.compile(r"spacing|spacingAndGlyphs"),
        "opacity": _A_NUMBER,
        "stroke-opacity": _A_NUMBER,
    },
}

#: One token of an s-expression: space, a parenthesis, a string in double quotes (a backslash
#: escapes the byte after it), or a word of printable ASCII. Any other byte matches the last
#: alternative alone, and the file is not read.
_TOKEN = re.compile(rb'(\s+)|(\()|(\))|("(?:[^"\\]|\\.)*")|([!#-\'*-~]+)|(.)', re.DOTALL)
_SPACE, _OPEN, _CLOSE, _STRING, _WORD, _OTHER = range(1, 7)


class DesignFileRefusedError(UIError):
    """A file of a module that is not read or not served: why, and which, relative to the run."""


class _NotReadError(Exception):
    """One file could not be read as what it should be; the reason is shown in its place."""


# -- a plain drawing ----------------------------------------------------------------------------


def _not_for_a_parser(data: bytes) -> str | None:
    """Why ``data`` is not handed to an XML parser at all, or ``None`` when it may be.

    Held before any parse. A parser finds a file's encoding by itself, from a byte-order mark or
    from the pattern of its first bytes, so a file in a two- or four-byte encoding would be read
    as something other than the text judged here: any NUL byte and any byte-order mark but
    UTF-8's refuses the file. A declaration that names another encoding makes a parser load a
    codec, and a document type makes it expand entities: no declaration (``<!``) but a comment
    passes.
    """
    if b"\x00" in data:
        return "it holds a NUL byte, so it is not plain UTF-8 text"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "it opens with a byte-order mark that is not UTF-8's"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "it is not UTF-8 text"
    body = data.removeprefix(b"\xef\xbb\xbf")
    body = body[len(_XML_DECLARATION) :] if body.startswith(_XML_DECLARATION) else body
    if b"<?" in body:
        return "it holds a processing instruction or an XML declaration that is not plain"
    if _DECLARATION.search(body) is not None:
        return "it declares a document type or an entity"
    return None


def _attribute_refusal(name: str, attribute: str, value: str) -> str | None:
    """Why ``attribute`` with ``value`` is not one the element ``name`` may carry, or ``None``."""
    if attribute in SVG_ATTRIBUTES or _DATA_ATTRIBUTE.fullmatch(attribute) is not None:
        return None
    shown = attribute.rpartition("}")[2]
    allowed = KICAD_ATTRIBUTES.get(name, {}).get(attribute)
    if allowed is None:
        return f"its {name} element carries the attribute {shown}, which is not plain"
    if allowed.fullmatch(value) is None:
        return f"the {shown} of its {name} element is not a plain value"
    return None


def svg_refusal(data: bytes) -> str | None:
    """Why ``data`` is not an image a browser may be handed, or ``None`` when it is one.

    The whole file is judged and nothing is removed from it: one thing outside the plain
    vocabulary refuses the file.
    """
    unread = _not_for_a_parser(data)
    if unread is not None:
        return unread
    try:
        root = ElementTree.fromstring(data)  # noqa: S314 - bounded, no document type, no entity
    except (ElementTree.ParseError, ValueError) as exc:
        return f"it is not well-formed XML: {exc}"
    if root.tag != f"{_SVG_NS}svg":
        return "its root is not an SVG element"
    for element in root.iter():
        tag = element.tag if isinstance(element.tag, str) else ""
        name = tag.removeprefix(_SVG_NS)
        if not tag.startswith(_SVG_NS) or name not in SVG_ELEMENTS:
            shown = tag.rpartition("}")[2] or "(not an element)"
            return f"it holds the element {shown}, which no plain drawing is made of"
        for attribute, value in element.attrib.items():
            refusal = _attribute_refusal(name, attribute, value)
            if refusal is not None:
                return refusal
    return None


# -- the files of one module, reached one exact name at a time ----------------------------------


@dataclass
class _Module:
    """One module's folder in a run's merged work, and the names each of its folders lists."""

    context: Context
    run_dir: Path
    module_dir: str
    _listed: dict[Path, dict[str, bool]] = field(default_factory=dict)

    @property
    def parts(self) -> tuple[str, ...]:
        """The module's folder as names beneath the run's directory."""
        return (*MERGED_WORK, *self.module_dir.split("/"))

    def shown(self, *names: str) -> str:
        """A file of the module as every answer names it: relative to the run."""
        return "/".join((*self.parts, *names))

    def names(self, folder: Path) -> dict[str, bool]:
        """The names ``folder`` lists, each with whether it is a link; none when it is no folder."""
        held = self._listed.get(folder)
        if held is not None:
            return held
        found: dict[str, bool] = {}
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    found[entry.name] = entry.is_symlink()
        except OSError:
            found = {}
        self._listed[folder] = found
        return found

    def held(self, parts: Sequence[str], where: str) -> Path | None:
        """The path ``parts`` beneath the run, or ``None`` where a name on the way is not listed.

        Each name must be listed in its folder by exactly that spelling and must not be a link;
        the whole path is then held to the allowlist and must be its own real path.

        Raises:
            PathRefusedError: the allowlist refuses the path, said relative to the run.
            DesignFileRefusedError: a name on the way is a link.
        """
        built = self.run_dir
        for name in parts:
            listed = self.names(built)
            if name not in listed:
                return None
            built = built / name
            if listed[name]:
                # Judged by where it lands first, so a link out of the roots is that refusal.
                self._resolved(built, where)
                msg = "a link in a module's folder is not followed"
                raise DesignFileRefusedError(msg, file=where)
        if self._resolved(built, where) != built:
            msg = "a link in a module's folder is not followed"
            raise DesignFileRefusedError(msg, file=where)
        return built

    def _resolved(self, built: Path, where: str) -> Path:
        try:
            return self.context.allowlist.resolve(built)
        except PathRefusedError as exc:
            # The allowlist's own refusal names the absolute path; the client gets the relative.
            raise PathRefusedError(str(exc), file=where) from None

    def file(self, *names: str) -> Path | None:
        """A file of the module by its names beneath the module's folder, held; or ``None``."""
        path = self.held((*self.parts, *names), self.shown(*names))
        return path if path is not None and path.is_file() else None

    def listing(self, *names: str) -> list[str]:
        """The plain names a folder of the module lists, sorted; none when it is not there."""
        folder = self.held((*self.parts, *names), self.shown(*names))
        if folder is None or not folder.is_dir():
            return []
        found = sorted(n for n in self.names(folder) if _PLAIN_NAME.fullmatch(n) is not None)
        return found[:MAX_ENTRIES]


def _read(path: Path, most: int) -> bytes:
    """The bytes of the file at ``path``, read once.

    Raises:
        _NotReadError: it cannot be read, or holds more than ``most`` bytes.
    """
    try:
        with path.open("rb") as handle:
            data = handle.read(most + 1)
    except OSError as exc:
        msg = f"the file cannot be read: {exc.strerror}"
        raise _NotReadError(msg) from None
    if len(data) > most:
        msg = f"the file is over {most} bytes"
        raise _NotReadError(msg)
    return data


def _measured(path: Path) -> tuple[int, str]:
    """The size and sha256 of the file at ``path``, read once in pieces.

    Raises:
        _NotReadError: it cannot be read, or holds more than :data:`MAX_FILE_BYTES`.
    """
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as handle:
            while piece := handle.read(1 << 20):
                size += len(piece)
                if size > MAX_FILE_BYTES:
                    msg = f"the file is over {MAX_FILE_BYTES} bytes"
                    raise _NotReadError(msg)
                digest.update(piece)
    except OSError as exc:
        msg = f"the file cannot be read: {exc.strerror}"
        raise _NotReadError(msg) from None
    return size, digest.hexdigest()


def _cut(text: object) -> str:
    """A text of a file a run produced, as it is sent: printable, and cut to a bound."""
    return "".join(ch if ch.isprintable() else " " for ch in str(text))[:MAX_TEXT]


def _bytes(count: int) -> dict[str, Any]:
    return {"value": count, "unit": "byte"}


# -- what the module's records name -------------------------------------------------------------


def _entry(raw: object) -> tuple[str, dict[str, Any]] | None:
    """A file as a record names it: its name in the module, and the size and sha256 it names."""
    if not isinstance(raw, Mapping):
        return None
    name, digest, size = raw.get("file"), raw.get("sha256"), raw.get("size")
    if not isinstance(name, str) or not isinstance(digest, str) or not isinstance(size, Mapping):
        return None
    count = size.get("value")
    if (
        _SHA256.fullmatch(digest) is None
        or isinstance(count, bool)
        or not isinstance(count, int)
        or count < 0
        or size.get("unit") != "byte"
    ):
        return None
    return name, {"sha256": digest, "size": _bytes(count)}


def _record(module: _Module, name: str) -> tuple[dict[str, Any], bytes]:
    """The result record ``name`` at the top of the module: its fields, and the bytes read.

    Raises:
        _NotReadError: it is not there, cannot be read, or is not one JSON object.
    """
    path = module.file(name)
    if path is None:
        msg = "the record is not there"
        raise _NotReadError(msg)
    data = _read(path, MAX_RECORD_BYTES)
    try:
        parsed = json.loads(data)
    except (ValueError, RecursionError):
        msg = "the record is not JSON"
        raise _NotReadError(msg) from None
    if not isinstance(parsed, dict):
        msg = "the record is not a JSON object"
        raise _NotReadError(msg)
    return parsed, data


def _quantities(found: object, where: str, depth: int = 0) -> list[dict[str, Any]]:
    """Every quantity under ``found``, each with its unit as recorded, named by its place.

    A quantity is an object with a ``value`` and a ``unit``; whatever else it holds is kept as
    its notes. An object without them is a group, read the same way one level down.

    Raises:
        _NotReadError: a value is not a finite number or lists of them, a unit is not a text, a
            number stands bare, or the record nests too deep.
    """
    if depth > MAX_DEPTH:
        msg = f"{where} nests too deep"
        raise _NotReadError(msg)
    if not isinstance(found, Mapping):
        msg = f"{where} is a bare value: every quantity is a value with its unit"
        raise _NotReadError(msg)
    if "value" in found or "unit" in found:
        value, unit = found.get("value"), found.get("unit")
        if not isinstance(unit, str) or not unit.strip():
            msg = f"{where} has no unit"
            raise _NotReadError(msg)
        if not _finite(value, 0):
            msg = f"{where} is not a finite number, or lists of them"
            raise _NotReadError(msg)
        notes = {
            _cut(key): _cut(note)
            for key, note in found.items()
            if key not in ("value", "unit") and isinstance(note, str)
        }
        return [{"name": where, "value": value, "unit": _cut(unit), "notes": notes}]
    listed: list[dict[str, Any]] = []
    for name in sorted(found):
        inner = _cut(f"{where}.{name}" if where else name)
        listed += _quantities(found[name], inner, depth + 1)
    return listed


def _finite(value: object, depth: int) -> bool:
    if isinstance(value, list):
        return 0 < len(value) <= 9 and depth < 2 and all(_finite(v, depth + 1) for v in value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    # Not a number is the one value that is not itself; the two infinities are named.
    return value == value and value not in (float("inf"), float("-inf"))  # noqa: PLR0124


def _recorded(
    module: _Module,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """What the module's result records name, by file; and each part's record as read.

    Every result record at the top of the module is read. A record's ``exports`` and a rules
    check's ``report`` name files by size and sha256; a record of kind ``geometry`` is a part.
    A file is given every claim made of it, in the records' order: two records may name one
    file, and whether they agree is the file's own line to say. A name is sent cut to
    :data:`MAX_TEXT` and printable, as every text of a file a run produced is.
    """
    named: dict[str, list[dict[str, Any]]] = {}
    parts: list[dict[str, Any]] = []
    for name in module.listing():
        matched = _RESULT_FILE.fullmatch(name)
        if matched is None:
            continue
        try:
            record, data = _record(module, name)
        except _NotReadError as exc:
            parts.append(
                {
                    "part": matched.group(1),
                    "state": "refused",
                    "reason": str(exc),
                    "record_file": name,
                }
            )
            continue
        entries = record.get("exports")
        offered = list(entries) if isinstance(entries, list) else []
        offered.append(record.get("report"))
        mine: list[str] = []
        for raw in offered[:MAX_ENTRIES]:
            entry = _entry(raw)
            if entry is None:
                continue
            mine.append(_cut(entry[0]))
            named.setdefault(_cut(entry[0]), []).append({**entry[1], "by": name})
        if record.get("kind") == "geometry":
            stem = matched.group(1)
            try:
                parts.append(_part(module, stem, name, record, data, mine))
            except _SHAPE_ERRORS as exc:
                why = f"the record is not of the shape this view reads ({type(exc).__name__})"
                parts.append({"part": stem, "state": "refused", "reason": why, "record_file": name})
    return named, parts


def _part(
    module: _Module,
    stem: str,
    name: str,
    record: Mapping[str, Any],
    data: bytes,
    exports: list[str],
) -> dict[str, Any]:
    """One part as its result record gives it, or why the record is not shown."""
    told: dict[str, Any] = {"part": stem, "record_file": name}
    part, shape = record.get("part"), record.get("geometry_hash")
    try:
        if record.get("schema") != 1:
            msg = "the record is of a layout this view does not read"
            raise _NotReadError(msg)
        if part != stem:
            msg = f"the record names the part {_cut(part)!r}, not the one its file is named for"
            raise _NotReadError(msg)
        if not isinstance(shape, str) or not shape.strip():
            msg = "the record holds no geometry hash"
            raise _NotReadError(msg)
        values = _quantities(record.get("values"), "")
        inputs = _quantities(record.get("inputs", {}), "")
    except _NotReadError as exc:
        return {**told, "state": "refused", "reason": str(exc)}
    libraries = record.get("libraries")
    return {
        **told,
        "state": "read",
        "reason": None,
        "record_sha256": hashlib.sha256(data).hexdigest(),
        "record_size": _bytes(len(data)),
        "geometry_hash": _cut(shape),
        "values": values,
        "inputs": inputs,
        "libraries": [
            {"name": _cut(key), "version": _cut(version)}
            for key, version in sorted(libraries.items())
            if isinstance(version, str)
        ]
        if isinstance(libraries, Mapping)
        else [],
        "exports": exports,
        "drawing": {"exists": _drawn(module, stem)},
    }


def _drawn(module: _Module, part: str) -> bool:
    """Whether the run's drawings folder holds a drawing record of ``part``; nothing is read."""
    name = f"{part}{DRAWING_SUFFIX}"
    where = "/".join((DRAWINGS_DIR, part, name))
    try:
        path = module.held((DRAWINGS_DIR, part, name), where)
    except GuardRefusedError:
        raise
    except UIError:
        return False
    return path is not None and path.is_file()


# -- every file, and whether it is the one a record names ----------------------------------------


def _file_row(module: _Module, name: str, claims: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One file of the module: what was found, what a record names, and how the two stand.

    Where two records name other bytes for the one file, neither is believed: the file's state
    is ``conflict``, with every claim, and it is never said to match.
    """
    recorded = claims[0] if claims else None
    told: dict[str, Any] = {
        "file": name,
        "size": None,
        "sha256": None,
        "recorded": None if recorded is None else dict(recorded),
        "claims": [dict(claim) for claim in claims[:MAX_CLAIMS]],
        "reason": None,
    }
    if _RECORDED_FILE.fullmatch(name) is None:
        why = "a record names it by more than a plain name in the module or its exports"
        return {**told, "state": "refused", "reason": why}
    try:
        path = module.file(*name.split("/"))
    except DesignFileRefusedError as exc:
        return {**told, "state": "refused", "reason": str(exc)}
    if path is None:
        return {**told, "state": "missing", "reason": "the file a record names is not there"}
    try:
        size, digest = _measured(path)
    except _NotReadError as exc:
        return {**told, "state": "refused", "reason": str(exc)}
    told |= {"size": _bytes(size), "sha256": digest}
    if recorded is None:
        return {**told, "state": "not_recorded"}
    if len({(claim["sha256"], claim["size"]["value"]) for claim in claims}) > 1:
        by = ", ".join(dict.fromkeys(str(claim["by"]) for claim in claims[:MAX_CLAIMS]))
        why = f"records of the module name different bytes for it ({by}), so none is believed"
        return {**told, "state": "conflict", "reason": why}
    same = recorded["sha256"] == digest and recorded["size"]["value"] == size
    return {**told, "state": "matches" if same else "changed"}


def _files(
    module: _Module, named: Mapping[str, Sequence[Mapping[str, Any]]]
) -> list[dict[str, Any]]:
    """Every design file of the module: its schematics, its exports, and what a record names."""
    found = [n for n in module.listing() if _SCHEMATIC_FILE.fullmatch(n) is not None]
    found += [f"{EXPORTS}/{n}" for n in module.listing(EXPORTS)]
    names = list(dict.fromkeys([*found, *sorted(named)]))
    # A credential, the environment file, the server's output or a log of lines is never listed.
    shown = [name for name in names if not never_shown(name.rpartition("/")[2])]
    return [_file_row(module, name, named.get(name, ())) for name in shown]


# -- a schematic's exports ----------------------------------------------------------------------


def _export(
    module: _Module, stem: str, suffix: str, most: int, rows: Mapping[str, Mapping[str, Any]]
) -> tuple[dict[str, Any], bytes | None]:
    """An export of the schematic ``stem``: what is told of the file, and its bytes if read."""
    name = f"{EXPORTS}/{stem}{suffix}"
    row = rows.get(name)
    told: dict[str, Any] = {"file": name, "reason": None}
    if row is None or row["state"] == "missing":
        return {**told, "state": "none"}, None
    if row["state"] == "refused":
        return {**told, "state": "refused", "reason": row["reason"]}, None
    path = module.file(EXPORTS, f"{stem}{suffix}")
    if path is None:
        return {**told, "state": "none"}, None
    try:
        data = _read(path, most)
    except _NotReadError as exc:
        return {**told, "state": "refused", "reason": str(exc)}, None
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        why = "the file changed while it was being read"
        return {**told, "state": "refused", "reason": why}, None
    return {**told, "state": "read"}, data


#: What a reader raises when a file a run produced is not of the shape it reads.
_SHAPE_ERRORS = (TypeError, ValueError, AttributeError, KeyError, IndexError, RecursionError)


def _as_read[T](reader: Callable[[bytes], T], data: bytes) -> T:
    """What ``reader`` makes of ``data``; any shape it does not read is that one file's refusal.

    A file a session wrote may hold anything. Whatever a reader meets that it does not expect is
    said of that file alone, and never fails the module's answer or the run's listing.

    Raises:
        _NotReadError: the reader refused the file, or met a shape it does not read.
    """
    try:
        return reader(data)
    except _SHAPE_ERRORS as exc:
        msg = f"it is not of the shape this view reads ({type(exc).__name__})"
        raise _NotReadError(msg) from None


def _findings(sheet: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    """A sheet's findings, read by their shape: each object with a severity and a type."""
    for value in sheet.values():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, Mapping) and "severity" in item and "type" in item:
                    yield item


def _rules_check(data: bytes) -> dict[str, Any]:
    """The rules check's report as it words itself: counted, listed, and never judged.

    Raises:
        _NotReadError: the report is not a JSON object.
    """
    try:
        report = json.loads(data)
    except (ValueError, RecursionError):
        msg = "the report is not JSON"
        raise _NotReadError(msg) from None
    if not isinstance(report, Mapping):
        msg = "the report is not a JSON object"
        raise _NotReadError(msg)
    by_severity: dict[str, int] = {}
    listed: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    total = sheets = 0
    found_sheets = report.get("sheets")
    for sheet in found_sheets if isinstance(found_sheets, list) else []:
        if not isinstance(sheet, Mapping):
            continue
        sheets += 1
        for found in _findings(sheet):
            total += 1
            excluded = found.get("excluded") is True or found.get("severity") == "exclusion"
            severity = "exclusion" if excluded else _cut(found.get("severity"))
            by_severity[severity] = by_severity.get(severity, 0) + 1
            if len(listed) + len(exclusions) >= MAX_FINDINGS:
                continue
            items = found.get("items")
            line: dict[str, Any] = {
                "sheet": _cut(sheet.get("path", "")),
                "type": _cut(found.get("type")),
                "severity": severity,
                "description": _cut(found.get("description", "")),
                "items": [
                    _cut(item.get("description", ""))
                    for item in (items if isinstance(items, list) else [])[:16]
                    if isinstance(item, Mapping)
                ],
            }
            if excluded:
                comment = found.get("comment")
                given = isinstance(comment, str) and comment.strip() != ""
                exclusions.append({**line, "reason": _cut(comment) if given else None})
            else:
                listed.append(line)
    ignored = report.get("ignored_checks")
    date = report.get("date")
    return {
        "tool_version": _cut(report.get("kicad_version", "")),
        "source": _cut(report.get("source", "")),
        "date": _cut(date) if isinstance(date, str) else None,
        "date_is_fixed": date == FIXED_DATE,
        "sheets": sheets,
        "total": total,
        "errors": by_severity.get("error", 0),
        "warnings": by_severity.get("warning", 0),
        "by_severity": [{"severity": k, "count": n} for k, n in sorted(by_severity.items())],
        "findings": listed,
        "exclusions": exclusions,
        "ignored_checks": [
            {"key": _cut(one.get("key", "")), "description": _cut(one.get("description", ""))}
            for one in (ignored if isinstance(ignored, list) else [])[:MAX_ENTRIES]
            if isinstance(one, Mapping)
        ],
    }


def read_lists(data: bytes) -> list[Any]:
    """``data`` as the one s-expression it is: nested lists of texts. Nothing is evaluated.

    Read with a stack, never by recursion, to a bound of depth. A string's escapes are undone.

    Raises:
        _NotReadError: it is not one s-expression (lists that all close, strings in double
            quotes, words of printable ASCII, nothing after the outermost list), or nests too
            deep.
    """
    not_one = "the file is not one s-expression"
    stack: list[list[Any]] = []
    whole: list[Any] | None = None
    for token in _TOKEN.finditer(data):
        kind = token.lastindex
        if kind == _SPACE:
            continue
        if kind == _OTHER or (not stack and (kind != _OPEN or whole is not None)):
            raise _NotReadError(not_one)
        if kind == _OPEN:
            if len(stack) >= MAX_LIST_DEPTH:
                msg = "the file nests too deep"
                raise _NotReadError(msg)
            opened: list[Any] = []
            if stack:
                stack[-1].append(opened)
            stack.append(opened)
        elif kind == _CLOSE:
            closed = stack.pop()
            if not stack:
                whole = closed
        else:
            raw = token.group()
            text = raw[1:-1] if kind == _STRING else raw
            stack[-1].append(
                re.sub(rb"\\(.)", rb"\1", text, flags=re.DOTALL).decode("utf-8", "replace")
            )
    if stack or whole is None:
        raise _NotReadError(not_one)
    return whole


def _lists(found: object, head: str) -> list[list[Any]]:
    """The lists directly inside ``found`` that are headed by the word ``head``."""
    if not isinstance(found, list):
        return []
    return [one for one in found[1:] if isinstance(one, list) and one[:1] == [head]]


def _word(found: object, head: str) -> str:
    """The text after ``head`` in the first list of ``found`` so headed; empty when none."""
    for one in _lists(found, head):
        if len(one) > 1 and isinstance(one[1], str):
            return _cut(one[1])
    return ""


def _netlist(data: bytes) -> dict[str, Any]:
    """The netlist as a connection table: each net with the pins it joins.

    A long one is cut at the caps, so how many pins each net and the whole file join is counted
    beside what is sent.

    Raises:
        _NotReadError: the file is not a netlist as the helper exports one.
    """
    whole = read_lists(data)
    if whole[:1] != ["export"]:
        msg = "the file is not a netlist: its outermost list is not an export"
        raise _NotReadError(msg)
    design = next(iter(_lists(whole, "design")), [])
    nets: list[dict[str, Any]] = []
    connections = pins = total = 0
    for nets_list in _lists(whole, "nets"):
        for net in _lists(nets_list, "net"):
            total += 1
            nodes = _lists(net, "node")
            pins += len(nodes)
            if len(nets) >= MAX_NETS:
                continue
            joined = [
                {
                    "reference": _word(node, "ref"),
                    "pin": _word(node, "pin"),
                    "function": _word(node, "pinfunction"),
                    "type": _word(node, "pintype"),
                }
                for node in nodes[: max(0, MAX_CONNECTIONS - connections)]
            ]
            connections += len(joined)
            nets.append(
                {
                    "name": _word(net, "name"),
                    "code": _word(net, "code"),
                    "connections": joined,
                    "connections_total": len(nodes),
                }
            )
    components = sum(len(_lists(one, "comp")) for one in _lists(whole, "components"))
    date = _word(design, "date")
    return {
        "source": _word(design, "source"),
        "tool": _word(design, "tool"),
        "date": date or None,
        "date_is_fixed": date == FIXED_DATE,
        "components": components,
        "nets_total": total,
        "connections_total": pins,
        "nets": nets,
    }


def _parts_list(data: bytes) -> dict[str, Any]:
    """The parts list as the table it is: its header as recorded, and each line under it.

    Raises:
        _NotReadError: the file is not UTF-8 text, or not a table with a header.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        msg = "the parts list is not UTF-8 text"
        raise _NotReadError(msg) from None
    try:
        table = [row for row in csv.reader(text.splitlines(keepends=True), strict=True) if row]
    except csv.Error as exc:
        msg = f"the parts list is not a table: {exc}"
        raise _NotReadError(msg) from None
    if not table or not any(cell.strip() for cell in table[0]):
        msg = "the parts list has no header"
        raise _NotReadError(msg)
    columns = [_cut(cell) for cell in table[0][:MAX_COLUMNS]]
    rows = [
        [_cut(cell) for cell in (*row, *[""] * len(columns))[: len(columns)]]
        for row in table[1 : MAX_ROWS + 1]
    ]
    numbered = [c for c in columns if c.strip().casefold() in PART_NUMBER_HEADERS]
    return {
        "columns": columns,
        "rows": rows,
        "rows_total": len(table) - 1,
        "part_number_column": numbered[0] if numbered else None,
        "bill_of_materials": {"state": "not_joined", "reason": BOM_NOT_JOINED},
    }


@dataclass(frozen=True)
class _Checked:
    """The bill-of-materials check's lines for a run, or why there are none to show."""

    lines: tuple[LineResult, ...]
    #: Why no verdict can be shown at all; ``None`` where the check gave its lines.
    why_not: str | None


def _example_sheet() -> Sheet:
    """The example price sheet committed with the check: the one sheet a verdict here is of."""
    return load_sheet(EXAMPLE_SHEET)


def _checked(context: Context, run_dir: Path) -> _Checked:
    """The check's verdict on each line of the run, against the example sheet: a pure read.

    The run's log is reached through the allowlist, as every file here is, and the lines and
    verdicts are the check's own package's. A run that is not released, a log that does not
    replay and a sheet that does not read are each a stated reason, never a refusal of the
    whole answer.

    Raises:
        PathRefusedError: the allowlist refuses the run's log.
    """
    try:
        path = context.allowlist.resolve(run_dir / EVENTS)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=EVENTS) from None
    if not path.is_file():
        return _Checked((), "the run has no log, so the check has no line to read")
    try:
        return _Checked(check_log(read_events(path), _example_sheet()), None)
    except SheetError as exc:
        return _Checked((), f"the example price sheet is not read: {_cut(str(exc))}")
    except OrchestratorError as exc:
        return _Checked((), f"the check's lines are not read from the run's log: {_cut(str(exc))}")


def _line_said(result: LineResult) -> dict[str, Any]:
    """One line of the check as it is shown: what the plan says of it, its verdict and its flags."""
    line = result.line
    return {
        "node": _cut(line.node),
        "label": _cut(line.label),
        "part_number": None if line.part_number is None else _cut(line.part_number),
        "verdict": result.verdict,
        "ships_from": result.border.region,
        "import_vat": result.border.import_vat,
        "customs": result.border.customs,
        "failed": [_cut(one.message) for one in result.findings if one.outcome == "fails"],
        # How the plan's part number stood against the sheet's entry, in the check's words: a
        # verdict where the sheet states no number is of the node, not of the plan's part.
        "compared_with_sheet": result.part_number,
    }


def _numbers_as_written(data: bytes, column: int, rows: int) -> list[str]:
    """The cells of the list's part-number column as the file holds them, one for each row shown.

    The table shown replaces what does not print and cuts each cell to a bound; a join made on
    that would take two different part numbers for one. So the file, which its reader has
    already read as a table, is read once more for the cells themselves.
    """
    text = data.decode("utf-8")
    table = [row for row in csv.reader(text.splitlines(keepends=True), strict=True) if row]
    return [row[column] if column < len(row) else "" for row in table[1 : rows + 1]]


def _joined(shown: dict[str, Any], data: bytes, checked: _Checked) -> dict[str, Any]:
    """The bill-of-materials note of a parts list as read: each row's verdict, where one joins.

    ``rows`` answers the list's rows one for one, joined against every line of the check.
    ``unmatched`` is the lines of the check no row is joined to, so no line is hidden by a list
    that does not name it; past :data:`MAX_BOM_LINES` of them only the first are sent, and
    ``unmatched_total`` says how many there are.
    """
    lines = [_line_said(one) for one in checked.lines]
    told: dict[str, Any] = {
        "label": EXAMPLE_PRICES,
        "label_means": EXAMPLE_PRICES_MEAN,
        "key": BOM_KEY,
        "lines_total": len(checked.lines),
    }
    column = shown["part_number_column"]

    def not_joined(reason: str, unmatched: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "state": "not_joined",
            "reason": reason,
            **told,
            "rows": [],
            "unmatched": unmatched[:MAX_BOM_LINES],
            "unmatched_total": len(unmatched),
        }

    if checked.why_not is not None:
        return not_joined(checked.why_not, [])
    if column is None:
        return not_joined(BOM_NOT_JOINED, lines)
    if not lines:
        return not_joined(BOM_NO_LINES, [])
    by_number: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        if line["part_number"] is not None:
            by_number.setdefault(line["part_number"], []).append(line)
    at = shown["columns"].index(column)
    rows: list[dict[str, Any]] = []
    matched: set[str] = set()
    for number in _numbers_as_written(data, at, len(shown["rows"])):
        found = by_number.get(number, [])
        if not number.strip():
            rows.append({"state": "no_part_number", "line": None})
        elif not found:
            rows.append({"state": "no_line", "line": None})
        elif len(found) > 1:
            rows.append({"state": "ambiguous", "line": None})
        else:
            rows.append({"state": "matched", "line": found[0]})
            matched.add(found[0]["node"])
    unmatched = [line for line in lines if line["node"] not in matched]
    return {
        "state": "joined",
        "reason": BOM_KEY,
        **told,
        "rows": rows,
        "unmatched": unmatched[:MAX_BOM_LINES],
        "unmatched_total": len(unmatched),
    }


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class _Size(_Closed):
    value: int = Field(ge=0)
    unit: Literal["byte"]


class _Named(_Closed):
    file: Annotated[str, StringConstraints(pattern=rf"^{_STEM}\.(?:kicad_sch|svg)$")]
    size: _Size
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class PictureRecord(_Closed):
    """A picture's record, as the command that makes pictures writes it: closed, every field."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["schematic_picture"]
    module: Annotated[str, StringConstraints(max_length=512, pattern=rf"^{_PLAIN}(/{_PLAIN})*$")]
    schematic: _Named
    commit: Annotated[str, StringConstraints(pattern=r"^([0-9a-f]{40}|[0-9a-f]{64})$")]
    picture: _Named
    kicad_version: Annotated[str, StringConstraints(pattern=r"^[0-9][0-9A-Za-z.+~-]{0,63}$")]
    changes: tuple[Annotated[str, StringConstraints(max_length=MAX_TEXT)], ...] = Field(
        max_length=8
    )


def _picture_record(data: bytes) -> PictureRecord:
    """The record ``data`` holds.

    Raises:
        _NotReadError: it is not a picture's record: not JSON, or any field missing, of another
            shape or not named by the record's layout.
    """
    try:
        return PictureRecord.model_validate_json(data)
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"]) or "the top level"
        msg = f"the picture's record is not one this view reads, at {_cut(where)}"
        raise _NotReadError(msg) from None


def _image(
    module: _Module, stem: str, rows: Mapping[str, Mapping[str, Any]], merge: str | None
) -> tuple[dict[str, Any], bytes | None]:
    """The picture of the schematic ``stem``, read through its record; its bytes when served.

    ``merge`` is the module's merge commit as the run's own log names it: a record that names
    another commit is not of this run's module. ``None`` where the log merges no attempt of the
    module, which a run's own merged work then holds no file of; there is no commit to hold a
    record to, and it is judged by everything else. The commit is in the run's log for anyone
    to read, so this holds a record to its run and proves nothing about who wrote it.

    The bytes returned are the ones measured against the record and judged: read once.
    """
    folder = (PICTURES, *module.module_dir.split("/"))
    schematic, picture = f"{stem}{SCHEMATIC_SUFFIX}", f"{stem}{IMAGE_SUFFIX}"
    told: dict[str, Any] = {
        "file": "/".join((*folder, picture)),
        "record": "/".join((*folder, f"{stem}{PICTURE_RECORD_SUFFIX}")),
        "state": "none",
        "reason": None,
        "kicad_version": None,
        "commit": None,
        "sha256": None,
    }

    def refused(why: str, state: str = "refused") -> tuple[dict[str, Any], None]:
        return {**told, "state": state, "reason": why}, None

    try:
        path = module.held((*folder, f"{stem}{PICTURE_RECORD_SUFFIX}"), told["record"])
        if path is None or not path.is_file():
            return told, None
        record = _picture_record(_read(path, MAX_PICTURE_RECORD_BYTES))
        if (
            record.module != module.module_dir
            or record.schematic.file != schematic
            or record.picture.file != picture
        ):
            return refused("the picture's record is of another module or another schematic")
        if merge is not None and record.commit != merge:
            return refused(
                "the picture's record names a commit that is not this module's merge commit in "
                "the run's log"
            )
        told |= {"kicad_version": record.kicad_version, "commit": record.commit}
        at = module.held((*folder, picture), told["file"])
        if at is None or not at.is_file():
            return refused("the picture its record names is not there")
        data = _read(at, MAX_SVG_BYTES)
    except (DesignFileRefusedError, _NotReadError) as exc:
        return refused(str(exc))
    digest = hashlib.sha256(data).hexdigest()
    told["sha256"] = digest
    if digest != record.picture.sha256 or len(data) != record.picture.size.value:
        return refused(
            "the picture's bytes are not the ones its record names, so it is not shown", "changed"
        )
    row = rows.get(schematic)
    if (
        row is None
        or row.get("sha256") != record.schematic.sha256
        or (row.get("size") or {}).get("value") != record.schematic.size.value
    ):
        return refused(
            "the schematic in the module is not the one this picture was made from, so the "
            "picture is not shown",
            "changed",
        )
    refusal = svg_refusal(data)
    if refusal is not None:
        return refused(f"the picture is more than a plain drawing, so it is not served: {refusal}")
    return {**told, "state": "served"}, data


def _circuit(
    module: _Module,
    stem: str,
    rows: Mapping[str, Mapping[str, Any]],
    merge: str | None,
    checked: _Checked,
) -> dict[str, Any]:
    """One schematic: its file, its image if one may be served, and its three exports as read.

    The parts list, where it is read, also carries the bill-of-materials check's verdicts.
    """
    told: dict[str, Any] = {"name": stem, "schematic": f"{stem}{SCHEMATIC_SUFFIX}"}
    told["image"] = _image(module, stem, rows, merge)[0]
    for key, suffix, most, reader in (
        ("rules_check", REPORT_SUFFIX, MAX_REPORT_BYTES, _rules_check),
        ("netlist", NETLIST_SUFFIX, MAX_NETLIST_BYTES, _netlist),
        ("parts_list", PARTS_SUFFIX, MAX_PARTS_BYTES, _parts_list),
    ):
        shown, data = _export(module, stem, suffix, most, rows)
        if data is not None:
            try:
                shown |= _as_read(reader, data)
            except _NotReadError as exc:
                why = f"the file cannot be read: {exc}"
                shown = {"file": shown["file"], "state": "refused", "reason": why}
        if key == "parts_list" and data is not None and "bill_of_materials" in shown:
            shown["bill_of_materials"] = _joined(shown, data, checked)
        told[key] = shown
    return told


# -- a firmware module --------------------------------------------------------------------------

#: The files at the top of a firmware module listed by name, beside its JSON and Python files.
FIRMWARE_TOP = frozenset({"platformio.ini", "README.md"})
#: The endings of a top-level file that is listed: a record, or a script ``platformio.ini`` runs.
TOP_ENDINGS = (".py",)
#: The endings of a C or C++ source or header, as PlatformIO builds them.
SOURCE_ENDINGS = (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".ino", ".S", ".s")
#: The folders of a firmware module that are listed, each with the endings of the files listed in
#: it. A folder inside one of them is listed the same way, to :data:`MAX_FIRMWARE_DEPTH` names.
FIRMWARE_FOLDERS: Mapping[str, tuple[str, ...]] = {
    "src": SOURCE_ENDINGS,
    "include": SOURCE_ENDINGS,
    "lib": (*SOURCE_ENDINGS, "library.json", "library.properties"),
    "boards": (".json",),
    "scenarios": (".json",),
    "tools": (".py",),
}
#: The keys of ``platformio.ini`` whose values name files of the project, each listed where it
#: names one in the module by plain names; ``board_dir`` names a folder of board definitions.
INI_FILE_KEYS = frozenset({"extra_scripts", "board_build.ldscript", "board_dir"})
#: The most of ``platformio.ini`` that is read to find the files it names.
MAX_INI_BYTES = 1 << 16
_INI_PREFIXES = ("pre:", "post:", "$PROJECT_DIR/", "${PROJECT_DIR}/", "./")
MAX_FIRMWARE_DEPTH = 4
#: The most names of a firmware module's folders that are looked at, in all.
MAX_FIRMWARE_WALK = 4096
#: The most criteria of one simulation record that are sent, and of one criterion's result text.
MAX_CRITERIA = 256
MAX_RESULT_TEXT = 2000
#: The most of a firmware image's ELF or HEX that is read.
MAX_IMAGE_BYTES = 16 << 20
#: What every firmware module's answer says of its files.
FIRMWARE_NOT_CHECKED = (
    "these are the files the module merged, by name, size and sha256, as it committed them: no "
    "harness check is made on them here; no source is compiled, no simulation is run again and "
    "no criterion is judged"
)
#: What a simulation record's criteria are, as shown.
CRITERIA_AS_RECORDED = (
    "each criterion as the module's simulation record words it, met or not: read, never judged; "
    "simulated on the target's instruction set, not measured on a board"
)
#: What every firmware module's answer says of which files are listed, and which are not; then one
#: of three endings: what the image's command built, by an image's record that names every file as
#: built (the whole is :data:`FIRMWARE_SCOPE`) or names some as left out (:func:`_scope`), and
#: what it builds, where there is no such record.
FIRMWARE_LISTED = (
    "listed: platformio.ini, README.md, the JSON and Python files at the module's top, the files "
    "platformio.ini names (its extra scripts, linker script and board folder), and the sources, "
    "headers, board definitions, library manifests, scenarios and tools in their folders. A "
    "file of the module outside these is not listed here; "
)
FIRMWARE_SCOPE = (
    f"{FIRMWARE_LISTED}the image's command builds every "
    "file the merge committed, and the image's record names each"
)
BUILDS = (
    "the image's command builds every file the merge committed but one named "
    f"{' or '.join(firmware_record.FOR_GIT)}, and the image's record names each"
)
#: Why a file the merge commit holds is shown without its bytes.
MISSING_FROM_WORK = (
    "missing: the module's merge commit holds this file, and the run's merged work does not"
)
#: A criterion whose name is empty or prints as nothing, as it is sent.
NO_NAME = "(no name)"
#: Why a file of the module is not among those the image was built from.
NOT_IN_COMMIT = (
    "not in the merge commit: the module's merge committed no file of this name, so the image "
    "was built without it"
)
#: What is said of the firmware image, by how it stands.
IMAGE_NONE = "no image was built"
IMAGE_SAME = "rebuilt, the same bytes as the simulated image"
IMAGE_DIFFERS = "rebuilt, differs from the simulated image"
IMAGE_NO_SIMULATION = (
    "rebuilt; no simulation record of the module names one image to compare it with"
)


def _long(text: object) -> str:
    """A longer text of a file a run produced: printable, and cut to :data:`MAX_RESULT_TEXT`."""
    return "".join(ch if ch.isprintable() else " " for ch in str(text))[:MAX_RESULT_TEXT]


def _firmware_names(module: _Module) -> list[str]:
    """Every file of a firmware module that is listed, by its place in the module.

    The top's named files and JSON files (a part's result record is read as a part, not here),
    then each folder of :data:`FIRMWARE_FOLDERS` with the files of its endings, one name at a
    time, to a depth and a number of names looked at; nothing past :data:`MAX_ENTRIES`.
    """
    found = [
        name
        for name in module.listing()
        if name in FIRMWARE_TOP
        or name.endswith(TOP_ENDINGS)
        or firmware_record.simulation_candidate(name)
    ]
    named = _ini_named(module)
    walked = 0
    for top, endings in FIRMWARE_FOLDERS.items():
        waiting: list[tuple[str, ...]] = [(top,)]
        while waiting and walked < MAX_FIRMWARE_WALK:
            folder = waiting.pop(0)
            for name in module.listing(*folder):
                walked += 1
                if walked > MAX_FIRMWARE_WALK:
                    break
                # A credential's name is never opened, not even to ask whether it is a folder.
                if never_shown(name):
                    continue
                if name.endswith(endings):
                    found.append("/".join((*folder, name)))
                elif len(folder) < MAX_FIRMWARE_DEPTH:
                    waiting.append((*folder, name))
    for place, is_folder in named:
        if is_folder:
            parts = tuple(place.split("/"))
            found += ["/".join((*parts, n)) for n in module.listing(*parts) if n.endswith(".json")]
        else:
            found.append(place)
    return list(dict.fromkeys(found))[:MAX_ENTRIES]


def _ini_named(module: _Module) -> list[tuple[str, bool]]:
    """The files and the board folder ``platformio.ini`` names in the module, each once.

    Read bounded and as text, never run: each value of a key of :data:`INI_FILE_KEYS`, split on
    commas and spaces, its ``pre:``/``post:`` and project-folder prefixes taken off, kept where
    it is plain names inside the module. A ``board_dir`` is a folder, the others files.
    """
    try:
        path = module.file("platformio.ini")
        if path is None:
            return []
        text = _read(path, MAX_INI_BYTES).decode("utf-8", "replace")
    except (DesignFileRefusedError, _NotReadError):
        return []
    named: list[tuple[str, bool]] = []
    key = ""
    for line in text.splitlines():
        stripped = line.split(";", 1)[0].strip()
        if not stripped or stripped.startswith(("[", "#")):
            key = "" if stripped.startswith("[") else key
            continue
        if not line[:1].isspace() and "=" in stripped:
            key, _, stripped = (part.strip() for part in stripped.partition("="))
        if key not in INI_FILE_KEYS:
            continue
        for token in re.split(r"[\s,]+", stripped):
            for prefix in _INI_PREFIXES:
                token = token.removeprefix(prefix)
            if token and _plain_directory(token):
                named.append((token, key == "board_dir"))
    return list(dict.fromkeys(named))


def _firmware_row(module: _Module, name: str) -> dict[str, Any]:
    """One file of a firmware module: its size and sha256 as found. No record names its bytes."""
    told: dict[str, Any] = {
        "file": name,
        "size": None,
        "sha256": None,
        "recorded": None,
        "claims": [],
        "reason": None,
    }
    try:
        path = module.file(*name.split("/"))
    except DesignFileRefusedError as exc:
        return {**told, "state": "refused", "reason": str(exc)}
    if path is None:
        return {**told, "state": "refused", "reason": "it is not a plain file"}
    try:
        size, digest = _measured(path)
    except _NotReadError as exc:
        return {**told, "state": "refused", "reason": str(exc)}
    return {**told, "size": _bytes(size), "sha256": digest, "state": "not_recorded"}


def _criteria(found: object) -> tuple[list[dict[str, Any]], int]:
    """A simulation record's criteria as it words them, and how many it holds.

    A mapping of criteria by name, or a list of objects each naming itself. Each criterion's
    ``met`` is sent as recorded: a yes or no as it is, ``None`` where the record holds neither,
    and ``worded`` its value as written; its ``result`` text where it gives one.
    """
    if isinstance(found, Mapping):
        items = list(found.items())
    elif isinstance(found, list):
        items = [
            (one.get("name", one.get("id", str(at))), one)
            for at, one in enumerate(found)
            if isinstance(one, Mapping)
        ]
    else:
        return [], 0
    shown: list[dict[str, Any]] = []
    for name, entry in items[:MAX_CRITERIA]:
        said = _cut(name)
        met = entry.get("met") if isinstance(entry, Mapping) else entry
        result = entry.get("result") if isinstance(entry, Mapping) else None
        shown.append(
            {
                "name": said if said.strip() else NO_NAME,
                "met": met if isinstance(met, bool) else None,
                "worded": _cut(json.dumps(met)),
                "result": _long(result) if isinstance(result, str) else None,
                "result_cut": isinstance(result, str) and len(result) > MAX_RESULT_TEXT,
            }
        )
    return shown, len(items)


def _simulations(module: _Module, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The module's simulation records, each as read: what simulated, the program, the criteria.

    A top-level JSON file of the module that is not one is left out: nothing is said of it here.
    The bytes read must be the ones its row measured.
    """
    told: list[dict[str, Any]] = []
    for row in rows:
        name = str(row["file"])
        if not firmware_record.simulation_candidate(name) or row["sha256"] is None:
            continue
        path = module.file(name)
        if path is None:
            continue
        try:
            data = _read(path, firmware_record.MAX_SIMULATION_BYTES)
        except _NotReadError:
            continue
        named = firmware_record.simulated_elf(data)
        if named is None:
            continue
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            why = "the file changed while it was being read"
            told.append({"file": name, "state": "refused", "reason": why})
            continue
        record = json.loads(data)
        simulator = record.get("avrsim", record.get("simulator"))
        criteria, total = _criteria(record.get("criteria"))
        told.append(
            {
                "file": name,
                "state": "read",
                "reason": None,
                "simulator": _cut(simulator) if isinstance(simulator, str) else None,
                "elf_sha256": named,
                "criteria": criteria,
                "criteria_total": total,
                "criteria_mean": CRITERIA_AS_RECORDED,
            }
        )
    return told


def _firmware_image(
    module: _Module, merge: str | None, simulations: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, Any], firmware_record.ImageRecord | None]:
    """The module's rebuilt image, read through its record, and that record.

    Its ELF and HEX are given by their place in the run, sha256 and size where both are the
    bytes the record names, and the state is then ``served``. Whether the ELF is the simulated
    image is judged here from the module's simulation records as read now, and a record that
    says otherwise of it is refused. The record is given wherever it is of this module and its
    merge commit, served or not, for the files it names as the merge commit's; else ``None``.
    """
    of_this_merge: firmware_record.ImageRecord | None = None
    folder = (firmware_record.IMAGES, *module.module_dir.split("/"))
    told: dict[str, Any] = {
        "record": "/".join((*folder, firmware_record.RECORD_FILE)),
        "state": "none",
        "said": IMAGE_NONE,
        "reason": None,
        "commit": None,
        "environment": None,
        "toolchain": None,
        "elf": None,
        "hex": None,
        "simulated": None,
        "simulated_elf_sha256": None,
    }

    def refused(
        why: str, state: str = "refused"
    ) -> tuple[dict[str, Any], firmware_record.ImageRecord | None]:
        said = f"the image is not served: {why}"
        told_now = {**told, "state": state, "said": said, "reason": why, "elf": None, "hex": None}
        return told_now, of_this_merge

    try:
        path = module.held((*folder, firmware_record.RECORD_FILE), told["record"])
        if path is None or not path.is_file():
            return told, None
        record = firmware_record.parse(_read(path, firmware_record.MAX_RECORD_BYTES))
        if record.module != module.module_dir:
            return refused("the image's record is of another module")
        if merge is None:
            return refused("the run's log records no merge of this module to hold the image to")
        if record.commit != merge:
            return refused(
                "the image's record names a commit that is not this module's merge commit in "
                "the run's log"
            )
        of_this_merge = record
        told |= {
            "commit": record.commit,
            "environment": record.environment,
            "toolchain": record.toolchain.model_dump(mode="json"),
        }
        for key, image in (("elf", record.elf), ("hex", record.hex)):
            where = "/".join((*folder, image.file))
            at = module.held((*folder, image.file), where)
            if at is None or not at.is_file():
                return refused(f"the {key.upper()} its record names is not there")
            data = _read(at, MAX_IMAGE_BYTES)
            digest = hashlib.sha256(data).hexdigest()
            if digest != image.sha256 or len(data) != image.size.value:
                why = f"the {key.upper()}'s bytes are not the ones its record names"
                return refused(why, "changed")
            told[key] = {"file": where, "sha256": digest, "size": _bytes(len(data))}
    except (DesignFileRefusedError, _NotReadError) as exc:
        return refused(str(exc))
    except firmware_record.ImageError as exc:
        return refused(f"the image's record is not one this view reads: {_cut(str(exc))}")
    named = {str(one["elf_sha256"]) for one in simulations if one["state"] == "read"}
    simulated = next(iter(named)) if len(named) == 1 else None
    same = None if simulated is None else simulated == record.elf.sha256
    if record.matches_simulated != same or record.simulated.elf_sha256 != simulated:
        return refused(
            "the image's record says otherwise of the simulated image than the module's "
            "simulation records as they lie now"
        )
    return {
        **told,
        "state": "served",
        "said": IMAGE_NO_SIMULATION if same is None else IMAGE_SAME if same else IMAGE_DIFFERS,
        "simulated": "none" if same is None else "same" if same else "differs",
        "simulated_elf_sha256": simulated,
    }, of_this_merge


def _scope(record: firmware_record.ImageRecord | None) -> str:
    """Which files are listed, and which the image was built from, as far as its record says."""
    if record is None:
        return FIRMWARE_LISTED + BUILDS
    if not record.left_out:
        return FIRMWARE_SCOPE
    return (
        f"{FIRMWARE_LISTED}the image's command built every file the merge committed but "
        f"{', '.join(one.file for one in record.left_out)}, which a build is not given, and the "
        "image's record names each"
    )


def _held_to_commit(
    module: _Module,
    rows: list[dict[str, Any]],
    sources: Mapping[str, firmware_record.Source],
    record: str,
) -> None:
    """Say of each file read whether it is the bytes the merge commit holds, by the image's record.

    A file the record does not name is said to be not in the merge commit; one it names other
    bytes for is changed; one it names these bytes for matches. A file not read is left as it is.
    A file the record names that the merged work does not hold is added as missing, unless the
    downloads would never serve its name; past :data:`MAX_ENTRIES` rows none is added.
    """
    listed = {str(row["file"]) for row in rows}
    for place, source in sources.items():
        if len(rows) >= MAX_ENTRIES:
            break
        if place in listed or never_served(module.shown(place)) is not None:
            continue
        try:
            found = module.held((*module.parts, *place.split("/")), module.shown(place))
        except DesignFileRefusedError:
            continue
        if found is None:
            claim = {"sha256": source.sha256, "size": _bytes(source.size.value), "by": record}
            rows.append(
                {
                    "file": place,
                    "size": None,
                    "sha256": None,
                    "recorded": claim,
                    "claims": [claim],
                    "state": "missing",
                    "reason": MISSING_FROM_WORK,
                }
            )
    for row in rows:
        if row["sha256"] is None:
            continue
        held = sources.get(str(row["file"]))
        if held is None:
            row |= {"state": "not_in_merge_commit", "reason": NOT_IN_COMMIT}
            continue
        claim = {"sha256": held.sha256, "size": _bytes(held.size.value), "by": record}
        same = held.sha256 == row["sha256"] and held.size.value == row["size"]["value"]
        row |= {"recorded": claim, "claims": [claim], "state": "matches" if same else "changed"}


def _firmware(
    module: _Module, merge: str | None
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """A firmware module's file rows and what is told of it; ``None`` where it lists no file."""
    # No file is listed that the downloads would refuse: a credential's name, a log of lines,
    # or a file under a session's or the hook layer's folder.
    names = [name for name in _firmware_names(module) if never_served(module.shown(name)) is None]
    if not names:
        return None
    rows = [_firmware_row(module, name) for name in names]
    simulations = _simulations(module, rows)
    image, record = _firmware_image(module, merge, simulations)
    if record is not None:
        sources = {one.file: one for one in record.sources}
        _held_to_commit(module, rows, sources, str(image["record"]))
    return rows, {
        "note": FIRMWARE_NOT_CHECKED,
        "scope": _scope(record),
        "files": names,
        "simulations": simulations,
        "image": image,
    }


# -- the routes -------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Planned:
    """A module as the run's log plans it, and the merge that put its files in the run."""

    subtask: str
    role: str
    module_dir: str
    merge: dict[str, Any] | None
    #: A firmware module's merge commit by the rule the image's command takes it by: the last
    #: merge of any firmware subtask that plans its directory. ``None`` for any other module.
    firmware_commit: str | None = None


def _planned(context: Context, run_dir: Path) -> list[_Planned]:
    """The run's modules in the plan's order, from its log; a run with no log has none.

    A subtask a restart replaced before it merged is not one: the subtask that took its place has
    its folder and stands at its place in the plan. One that merged is kept, with its merge.
    """
    try:
        path = context.allowlist.resolve(run_dir / EVENTS)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=EVENTS) from None
    if not path.is_file():
        return []
    planned: dict[str, tuple[str, str]] = {}
    merges: dict[str, dict[str, Any]] = {}
    lines: list[tuple[str, str, str | None, str | None, str | None]] = []
    events = read_events(path)
    successors: dict[str, str] = {}
    # Each plan line where it stands, a restart's successors at the restart's line.
    plans_at: dict[int, list[SubtaskPlanned]] = {}
    for one in planned_subtasks(events):
        plans_at.setdefault(one.seq, []).append(one)
    for event in events:
        if isinstance(event, (SubtaskPlanned, SubtaskRestarted)):
            for line in plans_at.get(event.seq, ()):
                planned.setdefault(line.subtask_id, (line.assigned_role, line.module_dir))
                lines.append(
                    (line.kind, line.subtask_id, line.assigned_role, line.module_dir, None)
                )
            if isinstance(event, SubtaskRestarted):
                successors[event.subtask_id] = event.successor
                successors.update({one.subtask_id: one.successor for one in event.superseded})
        elif isinstance(event, Merged):
            merges[event.subtask_id] = {"attempt": event.attempt, "commit": event.merge_commit}
            lines.append((event.kind, event.subtask_id, None, None, event.merge_commit))
    firmware = firmware_record.firmware_merges(lines)
    # Each at the place of the subtask it replaced, however often a module was started again.
    order: list[str] = []
    placed: set[str] = set()
    for first in planned:
        here: str | None = first
        while here is not None and here in planned and here not in placed:
            placed.add(here)
            following = successors.get(here)
            if here in merges or following is None or following not in planned:
                order.append(here)
            here = following
    return [
        _Planned(
            subtask,
            role,
            module_dir,
            merges.get(subtask),
            firmware.get(module_dir) if firmware_record.is_firmware(role) else None,
        )
        for subtask, (role, module_dir) in ((name, planned[name]) for name in order)
        if _plain_directory(module_dir)
    ]


def _plain_directory(module_dir: str) -> bool:
    """Whether a plan's module directory is plain names alone: no parent, no hidden name."""
    return all(_PLAIN_NAME.fullmatch(name) is not None for name in module_dir.split("/"))


def _head(planned: _Planned, module: _Module) -> dict[str, Any]:
    return {
        "subtask": planned.subtask,
        "role": planned.role,
        "name": planned.module_dir.rpartition("/")[2],
        "module_dir": planned.module_dir,
        "folder": module.shown(),
        "merge": planned.merge,
    }


def _merge_commit(planned: _Planned) -> str | None:
    """The module's merge commit as the run's log names it; ``None`` where it never merged."""
    return None if planned.merge is None else str(planned.merge["commit"])


def _shown(
    context: Context, run_dir: Path, planned: _Planned, *, verdicts: bool = True
) -> dict[str, Any] | None:
    """Everything the routes say about one module, or ``None`` when it holds no design file.

    Without ``verdicts`` the bill-of-materials check is not asked, for a caller that shows no
    parts list: the run's log is then not replayed and no sheet is read.
    """
    module = _Module(context, run_dir, planned.module_dir)
    named, parts = _recorded(module)
    files = _files(module, named)
    rows = {row["file"]: row for row in files}
    stems = [
        matched.group(1)
        for name in module.listing()
        if (matched := _SCHEMATIC_FILE.fullmatch(name)) is not None
    ]
    firmware = (
        _firmware(module, planned.firmware_commit)
        if firmware_record.is_firmware(planned.role)
        else None
    )
    if not parts and not stems and firmware is None:
        return None
    # Asked only where a parts list may be shown: a module with no schematic reads no line.
    asked = verdicts and bool(stems)
    checked = _checked(context, run_dir) if asked else _Checked((), NOT_ASKED)
    if firmware is not None:
        files += [row for row in firmware[0] if row["file"] not in rows]
    return {
        **_head(planned, module),
        "files": files,
        "parts": parts,
        "circuits": [
            _circuit(module, stem, rows, _merge_commit(planned), checked) for stem in stems
        ],
        "firmware": None if firmware is None else firmware[1],
    }


def listing(context: Context, params: Mapping[str, str]) -> Response:
    """The run's modules that hold design files, in the plan's order; a run with none lists none.

    Raises:
        NotFoundError: the run is not there.
        PathRefusedError: the allowlist refuses the run's log.
    """
    run_dir = run_dir_of(context, params)
    rows: list[dict[str, Any]] = []
    for planned in _planned(context, run_dir):
        module = _Module(context, run_dir, planned.module_dir)
        try:
            shown = _shown(context, run_dir, planned, verdicts=False)
        except GuardRefusedError:
            raise
        except UIError as exc:
            rows.append({**_head(planned, module), "state": "refused", "reason": str(exc)})
            continue
        if shown is None:
            continue
        rows.append(
            {
                **_head(planned, module),
                "state": "read",
                "reason": None,
                "parts": [part["part"] for part in shown["parts"]],
                "circuits": [circuit["name"] for circuit in shown["circuits"]],
                "changed": sum(1 for row in shown["files"] if row["state"] == "changed"),
                "firmware": None
                if shown["firmware"] is None
                else {
                    "files": len(shown["firmware"]["files"]),
                    "image": shown["firmware"]["image"]["state"],
                },
            }
        )
    return json_response({"folder": "/".join(MERGED_WORK), "modules": rows})


def _one(context: Context, params: Mapping[str, str]) -> tuple[Path, _Planned]:
    """The run and the module a request names by its subtask id.

    Raises:
        NotFoundError: the run is not there, or plans no module of that id.
    """
    run_dir = run_dir_of(context, params)
    for planned in _planned(context, run_dir):
        if planned.subtask == params["subtask"]:
            return run_dir, planned
    msg = "the run plans no module of that id"
    raise NotFoundError(msg, subtask=params["subtask"])


def module_files(context: Context, params: Mapping[str, str]) -> Response:
    """One module's design files: each part's record, each schematic's exports, every file.

    Raises:
        NotFoundError: the run is not there, plans no such module, or the module holds no
            design file.
        PathRefusedError: the allowlist refuses a file of the module.
        DesignFileRefusedError: a folder or a record of the module is a link.
    """
    run_dir, planned = _one(context, params)
    shown = _shown(context, run_dir, planned)
    if shown is None:
        msg = "the module holds no design file"
        raise NotFoundError(msg, subtask=planned.subtask)
    return json_response(shown)


def schematic_image(context: Context, params: Mapping[str, str]) -> Response:
    """The picture of the module's one schematic: the bytes its record names, when plain.

    Raises:
        NotFoundError: the run is not there, plans no such module, or no picture of the
            module's schematic was made.
        PathRefusedError: the allowlist refuses a file of the module or of its picture.
        DesignFileRefusedError: the module holds more than one schematic, or the picture or
            its record is a link, is not what the record names, or is more than a plain
            drawing.
    """
    run_dir, planned = _one(context, params)
    held = _Module(context, run_dir, planned.module_dir)
    stems = [
        matched.group(1)
        for name in held.listing()
        if (matched := _SCHEMATIC_FILE.fullmatch(name)) is not None
    ]
    if len(stems) > 1:
        msg = "the module holds more than one schematic, so no one image is its schematic's"
        raise DesignFileRefusedError(msg, file=held.shown())
    named, _ = _recorded(held)
    rows = {row["file"]: row for row in _files(held, named)}
    told, data = (
        _image(held, stems[0], rows, _merge_commit(planned)) if stems else ({"state": "none"}, None)
    )
    if data is None:
        if told["state"] != "none":
            raise DesignFileRefusedError(str(told["reason"]), file=told["file"])
        msg = "no picture of the module's schematic was made"
        raise NotFoundError(msg, subtask=planned.subtask)
    return Response(200, data, SVG_TYPE)
