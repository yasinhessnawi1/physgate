"""The operator UI's read routes over a run's drawings.

A run's drawings lie in its ``drawings`` folder, one folder per part, named by the part:
``<part>.drawing.json`` (the drawing's record), the SVG and the projection the record names, and,
when it is there, the copy of a person's sign-off (``<part>.release.json``). These routes show
the operator those files, and hold them to two things of the same run: the part as it lies now
in the run's merged modules, and the run's approval queue.

**Of a drawing, nothing is read outside the part's folder.** A part is named by the drawing
record's own rule for a part's name, so no request names a path. Every file is built from the
run's directory, the folder's name, the part and one file name without a separator, held to the
allowlist, and then required to be exactly the path as built: a folder or a file that is a link,
even to another file of the same run, is refused and never followed. A record that names its SVG
or its projection by anything but a plain file name is refused too.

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

**Stale is read from the part as it lies now, on every request.** The part's current record is
the one in the run's merged module (``worktrees/_integration/<module directory>/
<part>.result.json``), found from the run's event log by the drawings package's own reader of a
run's parts (:func:`_parts_now`). The checker judges the drawing against that record, so a part
that changed after the drawing was made reads stale with both hashes, and nobody has to run a
command for it. A copy of the part's record kept beside the drawing is never read for this: a
copy made when the drawing was made says what the part was, never what it is. The event log and
the merged tree are held to the allowlist as the folder's files are, and the record found is
required to be its own real path before the checker opens it. Where the run's parts cannot be
read, or no merged module holds the part, the state is ``unknown`` with the reason, never
current, and the checks are not run.

**A release is the approval queue's word, never a file's.** A drawing is released only when
the queue's own decisions record holds a person's approval of a drawing-release item bound to
this part and to the sha256 of the drawing's record as it lies in the folder now
(:func:`_release`, the one place that is believed; it asks the queue's own function). The
answer carries the queue's standing and its sentence as they are: no item, open, rejected, not
bound, an item of an older record, or released. ``<part>.release.json`` lies in the run's
folder, where whoever writes the folder can write it: what it says is handed to the queue as a
claim, and one the queue does not bear out, or one that cannot be read, is a mismatch and never
a release. A drawing is said to be not for manufacture unless it is released, current, passes
every check, and is of a record layout later than the first, whose drawings carry no tolerance
at all.

**No path of the machine.** Every file is named relative to the run, in every answer and refusal.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from pydantic import ValidationError

from physgate.build.drawings.check import MAX_SVG_BYTES, Finding, check_drawing
from physgate.build.drawings.record import (
    MAX_RECORD_BYTES,
    SCHEMA_V2,
    TITLE_FIELDS,
    DrawingRecord,
    DrawingRecordV2,
    RecordError,
    load_drawing,
    load_part,
)
from physgate.build.drawings.release import claim_of, read_release, release_name
from physgate.build.drawings.stale import EVENTS, INTEGRATION, RunError, RunParts, read_run
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.queue import (
    ReleaseClaim,
    ReleaseState,
    queue_files,
    released,
)
from physgate.ui.exceptions import GuardRefusedError, NotFoundError, PathRefusedError, UIError
from physgate.ui.readers import run_dir_of
from physgate.ui.routes import PARAMETERS, Context, Response, json_response

#: The folder of a run its drawings lie in, one folder per part.
DRAWINGS_DIR = "drawings"
#: The media type the SVG is served as, and no other.
SVG_TYPE = "image/svg+xml"
#: The one standing of the queue's that is a release.
RELEASED = "released"
#: The release's state where the run's queue itself could not be read: nothing is released.
QUEUE_UNREAD = "queue_unread"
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


def _held_in_run(context: Context, run_dir: Path, relative: str) -> Path:
    """The path ``relative`` of the run, as built from the run: never through a link.

    For what a drawing is held to outside its own folder: the run's event log, its merged
    modules, and its queue's two files.

    Raises:
        DrawingRefusedError: the path as built is not its own real path (a link, or a step that
            leaves the folder it names).
        PathRefusedError: the allowlist refuses it; said relative to the run.
    """
    built = run_dir.joinpath(*relative.split("/"))
    try:
        real = context.allowlist.resolve(built)
    except PathRefusedError as exc:
        raise PathRefusedError(str(exc), file=relative) from None
    if real != built or os.path.islink(built):
        msg = "a link among a run's records and merged modules is not followed"
        raise DrawingRefusedError(msg, file=relative)
    return built


def _parts_now(context: Context, run_dir: Path) -> RunParts | str:
    """The parts the run's merged modules hold now, or why they cannot be read.

    The drawings package's own reader of a run's parts: the module directories the event log
    plans and then merges, in the run's integration tree. The log and that tree are held to the
    allowlist first; the reader follows no link below them, and every file it opens is opened
    under the request's guard. A log or a tree that is a link inside the run, or that is not
    there or does not read, is a reason and no part is known.

    Raises:
        PathRefusedError: the allowlist refuses the log or the tree (a link out of the roots, or
            to what nothing may read): the request is refused, as on every route that reads it.
    """
    try:
        _held_in_run(context, run_dir, EVENTS)
        _held_in_run(context, run_dir, "/".join(INTEGRATION))
        return read_run(run_dir)
    except (DrawingRefusedError, RunError) as exc:
        return f"the run's parts could not be read: {exc}"
    except OSError as exc:
        # A module's folder that cannot be listed: said by the system's own word for it, which
        # names no path.
        return f"the run's parts could not be read: {exc.strerror}"


def _part_now(parts: RunParts | str, part: str) -> tuple[str | None, str]:
    """Where ``part``'s current record lies, relative to the run; or none, and why there is none."""
    if isinstance(parts, str):
        return None, parts
    name = f"{part}.result.json"
    found = next((p for p in parts.parts if p.name == part), None)
    if found is not None:
        return "/".join((*INTEGRATION, found.module, name)), ""
    for left in parts.not_drawn:
        if left.file is not None and left.file.rpartition("/")[2] == name:
            return None, f"the part's record in the run's merged modules is not read: {left.reason}"
    why = "no merged module of the run holds a part of this name now"
    # A module the reader could not look into may be the one that holds it: said with its reason.
    unread = [f"{left.module}: {left.reason}" for left in parts.not_drawn if left.file is None]
    return None, "; ".join((why, *unread))


def _checked(
    context: Context,
    run_dir: Path,
    part: str,
    record: Any,  # noqa: ANN401 - the record, of whichever layout
    parts: RunParts | str,
) -> tuple[list[dict[str, str]] | None, dict[str, Any]]:
    """The checker's verdict lines and the stale state, against the part as it lies now.

    The part's current record is the one in the run's merged module (``parts``), never a copy
    beside the drawing. Where the run's parts cannot be read, no merged module holds the part,
    or its record cannot be read, the checks are not run and the state is ``unknown`` with the
    reason: nothing here says what the part is now.
    """
    made_from = str(record.geometry_hash)
    unknown: dict[str, Any] = {"state": "unknown", "made_from": made_from, "part_now": None}
    where, why_none = _part_now(parts, part)
    if where is None:
        return None, {**unknown, "reason": why_none}
    try:
        path = _held_in_run(context, run_dir, where)
        # Every file the checker opens is held first: it reads beside the record, by name.
        for named in (record.files.svg, record.files.projection):
            _held(context, run_dir, part, str(named.file))
        # A drawing with a datum and holes is also read against its features file and its STEP
        # file beside the record, and against the role's declaration of the holes beside the
        # part's record in the module.
        model = getattr(record, "pmi", None)
        for more in (getattr(record.files, "features", None), getattr(model, "file", None)):
            if more is not None:
                _held(context, run_dir, part, str(more.file))
        declared = f"{where.rpartition('/')[0]}/{part}.fits.json"
        if os.path.lexists(run_dir.joinpath(*declared.split("/"))):
            _held_in_run(context, run_dir, declared)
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


def _standing(
    context: Context, run_dir: Path, part: str, record_sha256: str
) -> tuple[ReleaseState, ReleaseClaim | None]:
    """What the run's queue says of this record, and what a release file beside it claims.

    The file is read only as a claim, handed to the queue's own function with the sha256 of the
    drawing's record as it lies now: one the queue does not bear out is a mismatch there. A
    release file that is a link, or is not one of the layout the release command writes, is a
    mismatch too, and the queue is not asked what it would otherwise say: a folder that holds
    such a file is not one to read a release from.

    Raises:
        OrchestratorError: the run's queue cannot be read.
        DrawingRefusedError: a file of the run's queue is a link.
        PathRefusedError: the allowlist refuses a file of the run's queue.
    """
    # The files the queue's readers read, as the queue itself lists them for a caller to vet:
    # this module names none of the queue's own files, and opens none of them. The run's log
    # is among them and is held where the drawing's standing is read, with words of its own.
    for held in queue_files(run_dir):
        if held.name != EVENTS:
            _held_in_run(context, run_dir, held.name)
    name = release_name(part)
    claimed: ReleaseClaim | None = None
    try:
        path = _held(context, run_dir, part, name)
        if os.path.lexists(path):
            item_id, sha256 = claim_of(read_release(path))
            claimed = ReleaseClaim(item_id=item_id, record_sha256=sha256)
    except GuardRefusedError:
        raise
    except (UIError, RecordError) as exc:
        why = f"the release file beside the record is not read: {exc}"
        return ReleaseState("mismatch", why), None
    return released(run_dir, part, record_sha256, claimed=claimed), claimed


def _release(context: Context, run_dir: Path, part: str, record_sha256: str) -> dict[str, Any]:
    """Whether the drawing is released, in the queue's own standing and sentence.

    The one place a release is believed: ``released`` only where the queue's function answers
    exactly that for this part and these bytes, which it does only for an approve, in the
    decisions record only the queue's decision function writes, bound to the item that binds
    them. ``item`` and ``decision`` are the queue's item for these bytes and the verb decided on
    it, where the queue holds one; ``claimed_item`` is what a release file beside the drawing
    names, shown apart, since whoever can write the folder can write it. A queue that does not
    read releases nothing.

    Raises:
        DrawingRefusedError: a file of the run's queue is a link.
        PathRefusedError: the allowlist refuses a file of the run's queue.
    """
    try:
        state, claimed = _standing(context, run_dir, part, record_sha256)
    except GuardRefusedError:
        raise
    except OrchestratorError:
        return {
            "state": QUEUE_UNREAD,
            "item": None,
            "decision": None,
            "claimed_item": None,
            "reason": "the run's approval queue could not be read, so nothing is released",
        }
    signed = state.sign_off
    decided = None if signed is None else signed.decision
    return {
        # The queue's own word; of its standings only "released" is a release.
        "state": state.standing,
        "item": None if signed is None else signed.item_id,
        "decision": None if decided is None else decided.verb,
        "claimed_item": None if claimed is None else claimed.item_id,
        "reason": state.why,
    }


def _why_not_for_manufacture(
    schema: object,
    lines: list[dict[str, str]] | None,
    stale: Mapping[str, Any],
    sheet: Mapping[str, Any],
    release: Mapping[str, Any],
) -> list[str]:
    """Every reason the drawing is not for manufacture; none only when nothing stands against it."""
    why: list[str] = []
    if release["state"] != RELEASED:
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


def _record_of(data: bytes, name: str) -> DrawingRecord | DrawingRecordV2:
    """The drawing's record that ``data`` is, read as the layout its ``schema`` names.

    The rule the record's own reader holds a file to, held here to bytes already read: a record
    whose ``schema`` is 2 is read as layout 2, any other as layout 1, and a ``schema`` that is
    not an integer is refused, since a true or a 1.0 is not the number 1.

    Raises:
        RecordError: the bytes are not JSON, or not a drawing's record of either layout.
    """
    try:
        text = data.decode("utf-8")
        held = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError):
        msg = f"the drawing's record is not JSON: {name}"
        raise RecordError(msg) from None
    stated = held.get("schema") if isinstance(held, dict) else None
    if isinstance(held, dict) and "schema" in held and type(stated) is not int:
        msg = "the drawing's record is not one this version writes: schema: Input should be 1"
        raise RecordError(msg)
    layout: type[DrawingRecord | DrawingRecordV2] = (
        DrawingRecordV2 if stated == SCHEMA_V2 else DrawingRecord
    )
    try:
        return layout.model_validate_json(text)
    except ValidationError as exc:
        error = exc.errors()[0]
        at = ".".join(str(part) for part in error["loc"]) or "the top level"
        msg = f"the drawing's record is not one this version writes: {at}: {error['msg']}"
        raise RecordError(msg) from None


def _shown(context: Context, run_dir: Path, part: str, parts: RunParts | str) -> dict[str, Any]:
    """Everything the routes say about one part's drawing; ``parts`` is the run's parts now.

    Raises:
        NotFoundError: the run has no drawing of that part.
        DrawingRefusedError: the folder or the record is a link, or the record cannot be read.
        PathRefusedError: the allowlist refuses the folder or the record.
    """
    _folder(context, run_dir, part)
    name = f"{part}.drawing.json"
    where = _relative(part, name)
    path = _held(context, run_dir, part, name)
    # Read once: the record shown and the sha256 the release is asked about are of the same
    # bytes, whatever is written to the folder meanwhile.
    data = _read(path, MAX_RECORD_BYTES, where)
    try:
        record = _record_of(data, name)
    except RecordError as exc:
        raise DrawingRefusedError(str(exc), file=where) from None
    if str(record.part) != part:
        msg = f"the record in the folder of {part} is of part {record.part}"
        raise DrawingRefusedError(msg, file=where)
    record_sha256 = hashlib.sha256(data).hexdigest()
    dumped: dict[str, Any] = record.model_dump(mode="json", by_alias=True)
    fields = dict(record.title_block)
    ordered = [*(f for f in TITLE_FIELDS if f in fields), *sorted(set(fields) - set(TITLE_FIELDS))]
    lines, stale = _checked(context, run_dir, part, record, parts)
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


def _row(context: Context, run_dir: Path, part: str, parts: RunParts | str) -> dict[str, Any]:
    """One part's line of the listing, or the reason its drawing could not be read."""
    try:
        shown = _shown(context, run_dir, part, parts)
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
    # The run's parts are read once for the whole listing, and only where there is a drawing.
    now = _parts_now(context, run_dir) if kept else ""
    return json_response(
        {"folder": DRAWINGS_DIR, "drawings": [_row(context, run_dir, p, now) for p in kept]}
    )


def drawing(context: Context, params: Mapping[str, str]) -> Response:
    """One part's drawing: its record, the checker's lines, stale or not, its sheet, its release.

    Raises:
        NotFoundError: the run is not there, or has no drawing of that part.
        DrawingRefusedError: the folder or the record is a link, or the record cannot be read.
        PathRefusedError: the allowlist refuses the folder or the record.
    """
    run_dir = run_dir_of(context, params)
    part = params["part"]
    _folder(context, run_dir, part)
    return json_response(_shown(context, run_dir, part, _parts_now(context, run_dir)))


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
