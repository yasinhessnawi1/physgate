"""The operator UI's read routes over a run's drawings.

A run's drawings lie in its ``drawings`` folder, one folder per part, named by the part:
``<part>.drawing.json`` (the drawing's record), the SVG and the projection the record names, and,
when they are there, the part's record (``<part>.result.json``) and the record of a person's
sign-off (``<part>.release.json``). These routes show the operator those files and only those.

**Nothing is read outside the part's folder.** A part is named by the drawing record's own rule
for a part's name, so no request names a path. Every file is built from the run's directory, the
folder's name, the part and one file name without a separator, held to the allowlist, and then
required to be exactly the path as built: a folder or a file that is a link, even to another file
of the same run, is refused and never followed. A record that names its SVG or its projection by
anything but a plain file name is refused too.

**The drawing's record is read by the drawings package's own reader**, the checks are that
package's own checker, and the whole record is sent as it was read, so a field a later layout of
the record adds reaches the page without this module knowing its name.

**The SVG is a file a run produced, so it is served only when it can do nothing.** It is read
once; those bytes must be the size and the sha256 the record names; and they must be a drawing in
the writer's own vocabulary (:func:`svg_refusal`): no document type, no entity, no processing
instruction, only plain SVG shapes and text, only attributes that place and name them, and a
style sheet that loads nothing. A file with a script, an event handler, a link, an embedded image
or foreign content is refused whole. It is never mended: the bytes served are the bytes the
record names, or nothing. The page shows it only as an image, where a browser runs no script and
loads nothing, and every answer of this server carries a content security policy that allows no
inline script.

**Stale is read from the part's record beside the drawing.** With the part's record in the
folder, the checker judges the drawing against it and a part whose hash moved reads stale. With
none, nothing says what the part is now: the state is ``unknown``, never current, and the checks
are not run.

**A release is the approval queue's word, never a file's.** A drawing is released only when
the queue's own decisions record holds a person's approval of a drawing-release item bound to
this part and to the sha256 of the drawing's record as it lies in the folder now
(:func:`_released_by_queue`, the one place that is believed; it asks the queue's own function,
and answers no in a version whose queue has none). ``<part>.release.json`` lies in the run's
folder, where whoever writes the folder can write it: it is read only to say what it claims and
which item it
names. A file that claims an approval the queue does not hold is shown as exactly that. A drawing
is said to be not for manufacture unless it is released, current, passes every check, and is of
a record layout later than the first, whose drawings carry no tolerance at all.

**No path of the machine.** Every file is named relative to the run, in every answer and refusal.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import physgate.orchestrator.queue as queue_module
from physgate.build.drawings.check import MAX_SVG_BYTES, Finding, check_drawing
from physgate.build.drawings.record import (
    MAX_RECORD_BYTES,
    TITLE_FIELDS,
    RecordError,
    load_drawing,
    load_part,
)
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, PathRefusedError, UIError
from physgate.ui.readers import run_dir_of
from physgate.ui.routes import PARAMETERS, Context, Response, json_response

#: The folder of a run its drawings lie in, one folder per part.
DRAWINGS_DIR = "drawings"
#: The media type the SVG is served as, and no other.
SVG_TYPE = "image/svg+xml"
#: The most a release record may hold before it is read: it names a digest, an item, a decision.
MAX_RELEASE_BYTES = 1 << 16
#: The decision that releases a drawing: the approval queue's approving verb.
RELEASING_DECISION = "approve"
#: The first layout of the drawing's record, whose drawings carry no tolerance, fit or datum.
FIRST_SCHEMA = 1

_SVG_NS = "{http://www.w3.org/2000/svg}"
#: The only declaration an SVG may open with: the writer's own.
_XML_DECLARATION = b'<?xml version="1.0" encoding="UTF-8"?>'
#: The elements a drawing is made of: the sheet, groups, plain shapes and text. Each draws from
#: its own attributes alone; none refers to another resource, runs anything or holds markup of
#: another kind.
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
#: An attribute the writer marks a text with, read by the checker: ``data-field`` and the like.
_DATA_ATTRIBUTE = re.compile(r"^data-[a-z][a-z0-9-]{0,31}$")
#: What a style sheet that only styles never holds: an at-rule (``@import``), an escape (which
#: can spell any of these), or a function (``url()``).
_STYLE_REFUSED = ("@", "\\", "(")
#: The queue's own answer to whether a drawing's record is released, ``released(run_dir, part,
#: record_sha256)``, read from the run's queue alone; ``None`` in a version whose queue has no
#: such function yet, where nothing is released.
_QUEUE_RELEASED: Callable[[Path, str, str], object] | None = getattr(queue_module, "released", None)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
#: A queue item's id and a decision's word as a release file may claim them: short and plain.
_ITEM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,255}$")
_DECISION = re.compile(r"^[a-z_]{1,32}$")


class DrawingRefusedError(UIError):
    """A file of a run's drawings folder that is not served: why, and which, relative to the run."""


def _not_for_a_parser(data: bytes) -> str | None:
    """Why ``data`` is not handed to an XML parser at all, or ``None`` when it may be.

    Held before any parse, here and before the checker's: a declaration that names another
    encoding makes a parser load a codec, and a document type makes it expand entities.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "it is not UTF-8 text"
    body = data[len(_XML_DECLARATION) :] if data.startswith(_XML_DECLARATION) else data
    if b"<?" in body:
        return "it holds a processing instruction or an XML declaration that is not the writer's"
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return "it declares a document type or an entity"
    return None


def svg_refusal(data: bytes) -> str | None:
    """Why ``data`` is not a drawing a browser may be handed, or ``None`` when it is one.

    A drawing is XML in the writer's own vocabulary and nothing more. The whole file is judged
    and nothing is removed from it: one thing outside the vocabulary refuses the file.
    """
    unread = _not_for_a_parser(data)
    if unread is not None:
        return unread
    try:
        root = ElementTree.fromstring(data)  # noqa: S314 - bounded, no document type, no entity
    except ElementTree.ParseError as exc:
        return f"it is not well-formed XML: {exc}"
    if root.tag != f"{_SVG_NS}svg":
        return "its root is not an SVG element"
    for element in root.iter():
        tag = element.tag if isinstance(element.tag, str) else ""
        name = tag.removeprefix(_SVG_NS)
        if not tag.startswith(_SVG_NS) or name not in SVG_ELEMENTS:
            shown = tag.rpartition("}")[2] or "(not an element)"
            return f"it holds the element {shown}, which no drawing is made of"
        for attribute in element.attrib:
            if attribute not in SVG_ATTRIBUTES and _DATA_ATTRIBUTE.fullmatch(attribute) is None:
                shown = attribute.rpartition("}")[2]
                return f"its {name} element carries the attribute {shown}, which no drawing uses"
        if name == "style":
            sheet = "".join(element.itertext())
            if any(mark in sheet for mark in _STYLE_REFUSED) or len(element) > 0:
                return "its style sheet holds an at-rule, an escape or a function"
    return None


def _relative(part: str, name: str | None = None) -> str:
    """A file of a part's drawing folder as every answer names it: relative to the run."""
    return "/".join((DRAWINGS_DIR, part) if name is None else (DRAWINGS_DIR, part, name))


def _held(context: Context, run_dir: Path, part: str, name: str | None = None) -> Path:
    """The part's folder, or the file ``name`` in it, as built from the run: never through a link.

    Raises:
        DrawingRefusedError: ``name`` is not a plain file name, or the path as built is not its
            own real path (a link, anywhere from the run's drawings folder down).
        PathRefusedError: the allowlist refuses it; said relative to the run.
    """
    where = _relative(part, name)
    if name is not None and (
        "/" in name or "\\" in name or name in ("", ".", "..") or name.startswith(".")
    ):
        msg = "a drawing's file is named by a plain file name in the part's own folder"
        raise DrawingRefusedError(msg, file=_relative(part), named=name)
    built = run_dir / DRAWINGS_DIR / part
    if name is not None:
        built = built / name
    try:
        real = context.allowlist.resolve(built)
    except PathRefusedError as exc:
        # The allowlist's own refusal names the absolute path; the client gets the relative one.
        raise PathRefusedError(str(exc), file=where) from None
    if real != built or os.path.islink(built):
        msg = "a link in a run's drawings folder is not followed"
        raise DrawingRefusedError(msg, file=where)
    return built


def _read(path: Path, most: int, where: str) -> bytes:
    """The bytes of the file at ``path``, read once, refused when it is over ``most`` bytes."""
    try:
        with path.open("rb") as handle:
            data = handle.read(most + 1)
    except OSError as exc:
        msg = f"the file cannot be read: {exc.strerror}"
        raise DrawingRefusedError(msg, file=where) from None
    if len(data) > most:
        msg = f"the file is over {most} bytes"
        raise DrawingRefusedError(msg, file=where)
    return data


def _folder(context: Context, run_dir: Path, part: str) -> Path:
    """The folder of ``part``'s drawing.

    Raises:
        NotFoundError: the run has no drawing of that part.
    """
    _held(context, run_dir, part)
    folder = run_dir / DRAWINGS_DIR / part
    if not folder.is_dir() or not (folder / f"{part}.drawing.json").is_file():
        msg = "the run has no drawing of that part"
        raise NotFoundError(msg, part=part)
    return folder


def _sheet(
    context: Context,
    run_dir: Path,
    part: str,
    named: Any,  # noqa: ANN401 - the record's file entry, of whichever layout
) -> bytes:
    """The SVG the record names, as the bytes it names, once they are a drawing and nothing more.

    Raises:
        DrawingRefusedError: the file is named by more than a file name, is a link, is not there,
            is not the size and sha256 the record names, or is not a plain drawing.
        PathRefusedError: the allowlist refuses it.
    """
    name = str(named.file)
    where = _relative(part, name)
    path = _held(context, run_dir, part, name)
    if not path.is_file():
        msg = "the drawing file the record names is not there"
        raise DrawingRefusedError(msg, file=where)
    data = _read(path, MAX_SVG_BYTES, where)
    found = hashlib.sha256(data).hexdigest()
    if found != named.sha256 or len(data) != named.size.value:
        msg = "the drawing file is not the one its record names, so it is not served"
        raise DrawingRefusedError(
            msg,
            file=where,
            named_sha256=str(named.sha256),
            found_sha256=found,
            named_bytes=str(named.size.value),
            found_bytes=str(len(data)),
        )
    refusal = svg_refusal(data)
    if refusal is not None:
        msg = f"the drawing file is not a plain drawing, so it is not served: {refusal}"
        raise DrawingRefusedError(msg, file=where)
    return data


def _sheet_state(
    context: Context,
    run_dir: Path,
    part: str,
    named: Any,  # noqa: ANN401 - the record's file entry, of whichever layout
) -> dict[str, Any]:
    """What the page is told of the SVG: that its route serves it, or why it does not."""
    told: dict[str, Any] = {
        "file": str(named.file),
        "sha256": str(named.sha256),
        "size": {"value": int(named.size.value), "unit": "byte"},
    }
    try:
        _sheet(context, run_dir, part, named)
    except GuardRefusedError:
        raise
    except UIError as exc:
        return {**told, "state": "refused", "reason": str(exc)}
    return {**told, "state": "served", "reason": None}


def _checked(
    context: Context,
    run_dir: Path,
    part: str,
    record: Any,  # noqa: ANN401 - the record, of whichever layout
) -> tuple[list[dict[str, str]] | None, dict[str, Any]]:
    """The checker's verdict lines and the stale state, from the part's record beside the drawing.

    With no part's record in the folder, or one that cannot be read, the checks are not run and
    the state is ``unknown``: nothing here says what the part is now.
    """
    made_from = str(record.geometry_hash)
    unknown: dict[str, Any] = {"state": "unknown", "made_from": made_from, "part_now": None}
    name = f"{part}.result.json"
    try:
        path = _held(context, run_dir, part, name)
        if not path.is_file():
            why = f"the part's record ({name}) is not in the drawing's folder"
            return None, {**unknown, "reason": why}
        # Every file the checker opens is held first: it reads beside the record, by name.
        for named in (record.files.svg, record.files.projection):
            _held(context, run_dir, part, str(named.file))
        drawn = _held(context, run_dir, part, str(record.files.svg.file))
        if drawn.is_file():
            unread = _not_for_a_parser(_read(drawn, MAX_SVG_BYTES, str(record.files.svg.file)))
            if unread is not None:
                why = f"the drawing file is not handed to the checker: {unread}"
                return None, {**unknown, "reason": why}
        now = load_part(path)
        findings: tuple[Finding, ...] = check_drawing(
            run_dir / DRAWINGS_DIR / part / f"{part}.drawing.json", path
        )
    except GuardRefusedError:
        raise
    except (UIError, ValueError) as exc:
        # A record the reader refuses is a ValueError, and so is what the XML parser raises for
        # a drawing file in an encoding it does not read: either way nothing was checked.
        return None, {**unknown, "reason": f"the drawing could not be checked: {exc}"}
    lines = [{"check": f.check, "verdict": f.verdict, "message": f.message} for f in findings]
    stale = any(f.verdict == "stale" for f in findings)
    current = not stale and str(now.geometry_hash) == made_from and str(now.part) == part
    state = "stale" if stale else "current" if current else "unknown"
    reason = None if current or stale else "the part's record is not of this part and hash"
    return lines, {
        "state": state,
        "made_from": made_from,
        "part_now": str(now.geometry_hash),
        "reason": reason,
    }


def _released_by_queue(context: Context, run_dir: Path, part: str, record_sha256: str) -> bool:
    """Whether the run's approval queue holds a person's approval releasing exactly this record.

    The one place a release is believed, and the answer is the queue's own function's
    (:data:`_QUEUE_RELEASED`): an approve, in the decisions record only the queue's decision
    function writes, bound to the item that binds this part and the sha256 of the drawing's
    record as it lies now. A queue of a version without that function, a queue that does not
    read, and any answer that is not exactly a release, release nothing: a file in the run's
    folder is never taken at its word.
    """
    del context
    if _QUEUE_RELEASED is None:
        return False
    try:
        standing = _QUEUE_RELEASED(run_dir, part, record_sha256)
    except OrchestratorError:
        return False
    return getattr(standing, "released", False) is True


def _release(context: Context, run_dir: Path, part: str, record_sha256: str) -> dict[str, Any]:
    """Whether the drawing is released, by the queue's word, and what the file beside it claims.

    ``<part>.release.json`` is a file in the run's folder, which whoever can write the folder
    can write. It is read only to say what it claims and which queue item it names; it never
    makes a drawing released. A file that claims an approval of this record which the queue
    does not hold is said to be exactly that, as its own state.
    """
    released = _released_by_queue(context, run_dir, part, record_sha256)
    told: dict[str, Any] = {
        "state": "released" if released else "none",
        "item": None,
        "decision": None,
        "reason": None,
    }
    name = f"{part}.release.json"
    where = _relative(part, name)
    try:
        path = _held(context, run_dir, part, name)
        if not path.exists():
            return told
        data = json.loads(_read(path, MAX_RELEASE_BYTES, where))
    except GuardRefusedError:
        raise
    except (UIError, ValueError) as exc:
        if released:
            return told
        return {**told, "state": "unreadable", "reason": f"{where} could not be read: {exc}"}
    signed = data.get("record_sha256") if isinstance(data, dict) else None
    item = data.get("item") if isinstance(data, dict) else None
    decision = data.get("decision") if isinstance(data, dict) else None
    if (
        not isinstance(signed, str)
        or _SHA256.fullmatch(signed) is None
        or not isinstance(item, str)
        or _ITEM.fullmatch(item) is None
        or not isinstance(decision, str)
        or _DECISION.fullmatch(decision) is None
    ):
        if released:
            return told
        why = f"{where} does not name a record's sha256, an item and a decision"
        return {**told, "state": "unreadable", "reason": why}
    told = {**told, "item": item, "decision": decision, "record_sha256": signed}
    if released:
        return told
    if signed != record_sha256:
        why = "the release file names another record than the one in the folder now"
        return {**told, "state": "other_record", "reason": why}
    if decision != RELEASING_DECISION:
        return {**told, "state": "not_released", "reason": "the decision is not an approval"}
    why = (
        "the release file does not match the queue: it claims an approval of this record, and "
        "the approval queue holds no such decision"
    )
    return {**told, "state": "unconfirmed", "reason": why}


def _why_not_for_manufacture(
    schema: object,
    lines: list[dict[str, str]] | None,
    stale: Mapping[str, Any],
    sheet: Mapping[str, Any],
    release: Mapping[str, Any],
) -> list[str]:
    """Every reason the drawing is not for manufacture; none only when nothing stands against it."""
    why: list[str] = []
    if release["state"] != "released":
        why.append("no person has released it")
    if stale["state"] == "stale":
        why.append("it is stale: the part changed after it was made")
    elif stale["state"] != "current":
        why.append("it has not been checked against the part")
    if lines is not None and any(line["verdict"] == "fails" for line in lines):
        why.append("a check fails")
    if sheet["state"] != "served":
        why.append("its drawing file is not served")
    if not isinstance(schema, int) or isinstance(schema, bool) or schema <= FIRST_SCHEMA:
        why.append("it carries no tolerance, fit or datum")
    return why


def _shown(context: Context, run_dir: Path, part: str) -> dict[str, Any]:
    """Everything the routes say about one part's drawing.

    Raises:
        NotFoundError: the run has no drawing of that part.
        DrawingRefusedError: the folder or the record is a link, or the record cannot be read.
        PathRefusedError: the allowlist refuses the folder or the record.
    """
    _folder(context, run_dir, part)
    name = f"{part}.drawing.json"
    where = _relative(part, name)
    path = _held(context, run_dir, part, name)
    try:
        record = load_drawing(path)
    except RecordError as exc:
        raise DrawingRefusedError(str(exc), file=where) from None
    if str(record.part) != part:
        msg = f"the record in the folder of {part} is of part {record.part}"
        raise DrawingRefusedError(msg, file=where)
    record_sha256 = hashlib.sha256(_read(path, MAX_RECORD_BYTES, where)).hexdigest()
    dumped: dict[str, Any] = record.model_dump(mode="json", by_alias=True)
    fields = dict(record.title_block)
    ordered = [*(f for f in TITLE_FIELDS if f in fields), *sorted(set(fields) - set(TITLE_FIELDS))]
    lines, stale = _checked(context, run_dir, part, record)
    sheet = _sheet_state(context, run_dir, part, record.files.svg)
    release = _release(context, run_dir, part, record_sha256)
    why = _why_not_for_manufacture(dumped.get("schema"), lines, stale, sheet, release)
    return {
        "part": part,
        "folder": _relative(part),
        "record": dumped,
        "record_file": where,
        "record_sha256": record_sha256,
        "title_block": [{"field": f, "value": str(fields[f])} for f in ordered],
        "checks": lines,
        "stale": stale,
        "sheet": sheet,
        "release": release,
        "not_for_manufacture": bool(why),
        "why_not_for_manufacture": why,
    }


def _row(context: Context, run_dir: Path, part: str) -> dict[str, Any]:
    """One part's line of the listing, or the reason its drawing could not be read."""
    try:
        shown = _shown(context, run_dir, part)
    except GuardRefusedError:
        raise
    except UIError as exc:
        return {"part": part, "state": "refused", "reason": str(exc)}
    lines = shown["checks"]
    return {
        "part": part,
        "state": "read",
        "geometry_hash": shown["stale"]["made_from"],
        "stale": shown["stale"]["state"],
        "checks": None
        if lines is None
        else {
            verdict: sum(1 for line in lines if line["verdict"] == verdict)
            for verdict in ("passes", "fails", "stale")
        },
        "sheet": shown["sheet"]["state"],
        "release": shown["release"]["state"],
        "not_for_manufacture": shown["not_for_manufacture"],
    }


def listing(context: Context, params: Mapping[str, str]) -> Response:
    """The run's drawings, one line per part's folder, by name; a run with none lists none.

    Raises:
        NotFoundError: the run is not there.
        DrawingRefusedError: the run's drawings folder is a link.
        PathRefusedError: the allowlist refuses the run's drawings folder.
    """
    run_dir = run_dir_of(context, params)
    folder = run_dir / DRAWINGS_DIR
    try:
        real = context.allowlist.resolve(folder)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=DRAWINGS_DIR) from None
    if real != folder or os.path.islink(folder):
        msg = "a link in a run's drawings folder is not followed"
        raise DrawingRefusedError(msg, file=DRAWINGS_DIR)
    parts: list[str] = []
    if folder.is_dir():
        with os.scandir(folder) as entries:
            parts = sorted(
                entry.name
                for entry in entries
                if PARAMETERS["part"].fullmatch(entry.name) is not None
                and entry.is_dir(follow_symlinks=False)
            )
    kept = [p for p in parts if (folder / p / f"{p}.drawing.json").is_file()]
    return json_response(
        {"folder": DRAWINGS_DIR, "drawings": [_row(context, run_dir, part) for part in kept]}
    )


def drawing(context: Context, params: Mapping[str, str]) -> Response:
    """One part's drawing: its record, the checker's lines, stale or not, its sheet, its release.

    Raises:
        NotFoundError: the run is not there, or has no drawing of that part.
        DrawingRefusedError: the folder or the record is a link, or the record cannot be read.
        PathRefusedError: the allowlist refuses the folder or the record.
    """
    run_dir = run_dir_of(context, params)
    return json_response(_shown(context, run_dir, params["part"]))


def svg(context: Context, params: Mapping[str, str]) -> Response:
    """The part's drawing file: the bytes its record names, when they are a plain drawing.

    Raises:
        NotFoundError: the run is not there, or has no drawing of that part.
        DrawingRefusedError: the record cannot be read, or its drawing file is a link, is not
            the bytes the record names, or is more than a plain drawing.
        PathRefusedError: the allowlist refuses a file.
    """
    run_dir = run_dir_of(context, params)
    part = params["part"]
    _folder(context, run_dir, part)
    name = f"{part}.drawing.json"
    try:
        record = load_drawing(_held(context, run_dir, part, name))
    except RecordError as exc:
        raise DrawingRefusedError(str(exc), file=_relative(part, name)) from None
    if str(record.part) != part:
        msg = f"the record in the folder of {part} is of part {record.part}"
        raise DrawingRefusedError(msg, file=_relative(part, name))
    return Response(200, _sheet(context, run_dir, part, record.files.svg), SVG_TYPE)
