"""The operator UI's read routes over the design files a run's modules made.

A module that merged leaves its files in the run's own folder of merged work, under the module
directory its plan line names: a part's result record with its STEP and STL beside it in
``exports``, or a schematic with its rules-check report, netlist and parts list in ``exports``.
These routes show the operator those files and only those.

**Everything shown is as the module recorded it.** Nothing here is checked by the harness: no
value is compared with a limit, no rule is run again, and no file is made again. The one thing
this module adds is whether a file's bytes are still the ones a record of the module names.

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

**The schematic is never drawn from its source.** A KiCad file is shown by name, size and
sha256. An image of it is served only when the module holds one as ``exports/<name>.svg`` and
that file is a plain drawing (:func:`svg_refusal`): no document type, no entity, no processing
instruction, only plain shapes and text, only attributes that place and name them, and a style
sheet that loads nothing. The helper exports no image today, so the answer normally says that
none was exported.

**Reports are read, never judged.** The rules check's findings are counted by severity as the
report words them, an excluded finding is listed with the reason the report holds for it, and
the report's date is said to be the fixed time the helper stamps, where it is. The netlist is
read as one s-expression by a bounded reader that runs nothing, and the parts list as the table
it is.

**The parts list carries no bill-of-materials verdict.** That check looks a part up by its plan
node id, and a parts list's line holds a reference and a value, so no record joins the two
(:data:`BOM_NOT_JOINED`).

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
from typing import Any
from xml.etree import ElementTree

from physgate.orchestrator.events import Merged, SubtaskPlanned, read_events
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, PathRefusedError, UIError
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
#: Why no line of a parts list carries the bill-of-materials check's verdict.
BOM_NOT_JOINED = (
    "the bill-of-materials check looks a part up by its plan node id, and a parts list's line "
    "holds a reference and a value: no record joins the two, so no verdict is shown here"
)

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
        "style",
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
#: What a style sheet that only styles never holds: an at-rule, an escape, or a function.
_STYLE_REFUSED = ("@", "\\", "(")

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
        for attribute in element.attrib:
            if attribute not in SVG_ATTRIBUTES and _DATA_ATTRIBUTE.fullmatch(attribute) is None:
                shown = attribute.rpartition("}")[2]
                return f"its {name} element carries the attribute {shown}, which is not plain"
        if name == "style":
            sheet = "".join(element.itertext())
            if any(mark in sheet for mark in _STYLE_REFUSED) or len(element) > 0:
                return "its style sheet holds an at-rule, an escape or a function"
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
    return [_file_row(module, name, named.get(name, ())) for name in names]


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

    Raises:
        _NotReadError: the file is not a netlist as the helper exports one.
    """
    whole = read_lists(data)
    if whole[:1] != ["export"]:
        msg = "the file is not a netlist: its outermost list is not an export"
        raise _NotReadError(msg)
    design = next(iter(_lists(whole, "design")), [])
    nets: list[dict[str, Any]] = []
    connections = total = 0
    for nets_list in _lists(whole, "nets"):
        for net in _lists(nets_list, "net"):
            total += 1
            if len(nets) >= MAX_NETS:
                continue
            joined = [
                {
                    "reference": _word(node, "ref"),
                    "pin": _word(node, "pin"),
                    "function": _word(node, "pinfunction"),
                    "type": _word(node, "pintype"),
                }
                for node in _lists(net, "node")[: max(0, MAX_CONNECTIONS - connections)]
            ]
            connections += len(joined)
            nets.append(
                {"name": _word(net, "name"), "code": _word(net, "code"), "connections": joined}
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


def _image(
    module: _Module, stem: str, rows: Mapping[str, Mapping[str, Any]]
) -> tuple[dict[str, Any], bytes | None]:
    """The image of the schematic ``stem``, if the module holds one that may be served."""
    told, data = _export(module, stem, IMAGE_SUFFIX, MAX_SVG_BYTES, rows)
    if data is None:
        return told, None
    row = rows[told["file"]]
    if row["state"] in ("changed", "conflict"):
        why = "the image is not the file its record names, so it is not served"
        return {**told, "state": "refused", "reason": why}, None
    refusal = svg_refusal(data)
    if refusal is not None:
        why = f"the image is not a plain drawing, so it is not served: {refusal}"
        return {**told, "state": "refused", "reason": why}, None
    return {**told, "state": "served"}, data


def _circuit(module: _Module, stem: str, rows: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """One schematic: its file, its image if one may be served, and its three exports as read."""
    told: dict[str, Any] = {"name": stem, "schematic": f"{stem}{SCHEMATIC_SUFFIX}"}
    told["image"] = _image(module, stem, rows)[0]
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
        told[key] = shown
    return told


# -- the routes -------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Planned:
    """A module as the run's log plans it, and the merge that put its files in the run."""

    subtask: str
    role: str
    module_dir: str
    merge: dict[str, Any] | None


def _planned(context: Context, run_dir: Path) -> list[_Planned]:
    """The run's modules in the plan's order, from its log; a run with no log has none."""
    try:
        path = context.allowlist.resolve(run_dir / EVENTS)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=EVENTS) from None
    if not path.is_file():
        return []
    planned: dict[str, tuple[str, str]] = {}
    merges: dict[str, dict[str, Any]] = {}
    for event in read_events(path):
        if isinstance(event, SubtaskPlanned):
            planned.setdefault(event.subtask_id, (event.assigned_role, event.module_dir))
        elif isinstance(event, Merged):
            merges[event.subtask_id] = {"attempt": event.attempt, "commit": event.merge_commit}
    return [
        _Planned(subtask, role, module_dir, merges.get(subtask))
        for subtask, (role, module_dir) in planned.items()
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


def _shown(context: Context, run_dir: Path, planned: _Planned) -> dict[str, Any] | None:
    """Everything the routes say about one module, or ``None`` when it holds no design file."""
    module = _Module(context, run_dir, planned.module_dir)
    named, parts = _recorded(module)
    files = _files(module, named)
    rows = {row["file"]: row for row in files}
    stems = [
        matched.group(1)
        for name in module.listing()
        if (matched := _SCHEMATIC_FILE.fullmatch(name)) is not None
    ]
    if not parts and not stems:
        return None
    return {
        **_head(planned, module),
        "files": files,
        "parts": parts,
        "circuits": [_circuit(module, stem, rows) for stem in stems],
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
            shown = _shown(context, run_dir, planned)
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
    """The image of the module's one schematic: the bytes in its exports, when they are plain.

    Raises:
        NotFoundError: the run is not there, plans no such module, or the module holds no
            image of its schematic.
        PathRefusedError: the allowlist refuses a file of the module.
        DesignFileRefusedError: the module holds more than one schematic, or the image is a
            link, is not the file its record names, or is more than a plain drawing.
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
    told, data = _image(held, stems[0], rows) if stems else ({"state": "none"}, None)
    if data is None:
        if told["state"] == "refused":
            raise DesignFileRefusedError(str(told["reason"]), file=held.shown(told["file"]))
        msg = "the module holds no image of its schematic"
        raise NotFoundError(msg, subtask=planned.subtask)
    return Response(200, data, SVG_TYPE)
