"""A drawing's release: refused without a person's signature on exactly its record's bytes.

ARCH-110 asks a person's signature before a drawing reaches a workshop. The signature is a
decision in the approval queue of the run the drawing was made from, on an item that binds the
sha256 of the drawing's record; the queue is the authority, and what it says of a drawing is
handed in here as it stands (``standing``), never read by this package, which reaches no part of
the harness that runs a session.

Releasing writes ``<part>.release.json`` beside the drawing: the record by its name, size and
sha256, the item and the decision. It is a copy for whoever holds the folder, and it lies where
other things can write, so it is never taken as the signature: every reader holds what it says
to the queue again (:func:`claim_of` is what it says). The drawing's own record is never
written: a signature in it would change the bytes the signature binds.

A drawing made again has another record, and no signature on the old one releases it.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from physgate.build.drawings.record import (
    MAX_RECORD_BYTES,
    FileEntry,
    Hash,
    PartName,
    RecordError,
    Sha256,
    Text,
    entry_of,
    render,
)

#: The version of the release file's layout.
SCHEMA = 1
#: What the release file says of itself, so nobody reads it as the signature.
COPY_OF = (
    "a copy of what the run's approval queue holds; the queue is the authority, and this file "
    "is held to it wherever it is read"
)


class ReleaseRefusedError(ValueError):
    """A drawing is not released: the queue holds no signature on exactly its record's bytes."""


# --- what the queue says, as it is handed in ---------------------------------------------------


class Decided(Protocol):
    """A person's decision on a release item, as the queue's own reader gives it."""

    @property
    def verb(self) -> str | None:
        """The verb the decision names, or none for free text."""

    @property
    def shown_sha256(self) -> str | None:
        """The digest of the item line the decision was taken on, if it names one."""

    @property
    def resolved_by(self) -> str:
        """Who decided."""

    @property
    def ts(self) -> str:
        """When the decision was written."""

    @property
    def note(self) -> str | None:
        """The person's note, if any."""


class SignedOff(Protocol):
    """A release item, as the queue's own reader gives it: what it binds, and its decision."""

    @property
    def item_id(self) -> str:
        """The item's id."""

    @property
    def item_sha256(self) -> str:
        """The digest of the item's line as recorded."""

    @property
    def part(self) -> str:
        """The part the item binds."""

    @property
    def record_sha256(self) -> str:
        """The sha256 of the record's bytes the item binds."""

    @property
    def geometry_hash(self) -> str:
        """The geometry hash the item binds."""

    @property
    def decision(self) -> Decided | None:
        """The decision on the item, or none while it is open."""


class Standing(Protocol):
    """Whether the queue says a drawing is released, why not if not, and the item it read."""

    @property
    def released(self) -> bool:
        """Whether the queue says the drawing is released."""

    @property
    def why(self) -> str:
        """Why, in a sentence."""

    @property
    def sign_off(self) -> SignedOff | None:
        """The item the queue read for this drawing, if it holds one."""


# --- the drawing's bytes ------------------------------------------------------------------------


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class _Named(BaseModel):
    """What a release reads of a drawing's record, of any layout: its part and its geometry."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)

    kind: Literal["drawing"]
    part: PartName
    geometry_hash: Hash


class Drawing(_Frozen):
    """A drawing as a release binds it: the part, the geometry, and the record's bytes by digest."""

    part: PartName
    geometry_hash: Hash
    record: FileEntry


def drawing_of(record_path: Path) -> Drawing:
    """The drawing whose record is at ``record_path``, its bytes read once and digested as read.

    Raises:
        RecordError: it is a link or no file, too large, or not a drawing's record.
    """
    try:
        if record_path.is_symlink() or not record_path.is_file():
            msg = f"the drawing's record is not a file: {record_path.name}"
            raise RecordError(msg)
        if record_path.stat().st_size > MAX_RECORD_BYTES:
            msg = f"the drawing's record is over {MAX_RECORD_BYTES} bytes: {record_path.name}"
            raise RecordError(msg)
        data = record_path.read_bytes()
    except OSError as exc:
        msg = f"the drawing's record cannot be read: {exc.strerror}"
        raise RecordError(msg) from exc
    try:
        named = _Named.model_validate_json(data)
        return Drawing(
            part=named.part,
            geometry_hash=named.geometry_hash,
            record=entry_of(data, record_path.name),
        )
    except ValidationError as exc:
        msg = f"{record_path.name} is not a drawing's record a release can bind"
        raise RecordError(msg) from exc


# --- the release file ----------------------------------------------------------------------------


class Item(_Frozen):
    """The queue item a release names: its id, and the digest of its line as recorded."""

    item_id: Text
    item_sha256: Sha256


class Decision(_Frozen):
    """The approve a release names: who, when, and the item line it was taken on."""

    verb: Literal["approve"]
    resolved_by: Text
    decided: Text
    shown_sha256: Sha256
    note: Text | None


class Release(_Frozen):
    """The file written beside a released drawing: a copy of what the queue holds."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["drawing_release"]
    copy_of: Text
    part: PartName
    geometry_hash: Hash
    record: FileEntry
    item: Item
    decision: Decision


def release_name(part: str) -> str:
    """The release file's name beside the drawing of ``part``."""
    return f"{part}.release.json"


def why_refused(drawing: Drawing, standing: Standing) -> str | None:
    """Why ``drawing`` is not released by what the queue says, or ``None`` when it is.

    The queue's own answer first. Then, whatever it answered, the item it read is held to the
    bytes in hand: it binds this part, this geometry and exactly this record's sha256, and its
    decision is an approve taken on the item's own line. An answer about another drawing, or
    one that says released over anything less, releases nothing.
    """
    if not standing.released:
        return standing.why
    signed = standing.sign_off
    if signed is None or signed.decision is None:
        return "the queue's answer names no decided item"
    if signed.record_sha256 != drawing.record.sha256:
        return (
            "the signed item binds other bytes than this record's: a drawing made again needs "
            "a new item"
        )
    if (signed.part, signed.geometry_hash) != (drawing.part, drawing.geometry_hash):
        return "the signed item binds another part or another geometry than this record names"
    decision = signed.decision
    if decision.verb != "approve" or decision.shown_sha256 != signed.item_sha256:
        return "the decision on the item is not an approve taken on the item's own line"
    return None


def release_of(drawing: Drawing, standing: Standing) -> Release:
    """The release of ``drawing`` as the queue's answer ``standing`` allows it.

    Raises:
        ReleaseRefusedError: the queue holds no approve bound to exactly this record's bytes.
    """
    refused = why_refused(drawing, standing)
    signed = standing.sign_off
    decision = None if signed is None else signed.decision
    if refused is not None or signed is None or decision is None:
        msg = f"the drawing of {drawing.part} is not released: {refused}"
        raise ReleaseRefusedError(msg)
    try:
        return Release.model_validate(
            {
                "schema": SCHEMA,
                "kind": "drawing_release",
                "copy_of": COPY_OF,
                "part": drawing.part,
                "geometry_hash": drawing.geometry_hash,
                "record": drawing.record,
                "item": Item(item_id=signed.item_id, item_sha256=signed.item_sha256),
                "decision": {
                    "verb": decision.verb,
                    "resolved_by": decision.resolved_by,
                    "decided": decision.ts,
                    "shown_sha256": decision.shown_sha256,
                    "note": decision.note,
                },
            }
        )
    except ValidationError as exc:
        msg = f"the drawing of {drawing.part} is not released: the queue's answer is not a record"
        raise ReleaseRefusedError(msg) from exc


def write_release(record_path: Path, standing: Standing) -> Path:
    """Release the drawing whose record is at ``record_path``: write its release file beside it.

    ``standing`` is the queue's answer for this part and the sha256 of this record's bytes
    (:func:`drawing_of` gives both). The file is written under a temporary name of its own and
    renamed over ``<part>.release.json``; the drawing's record is read and never written.

    Raises:
        RecordError: the record cannot be read as a drawing's.
        ReleaseRefusedError: the queue holds no approve bound to exactly this record's bytes,
            or the release file's name is taken by a link or by something that is no file.
    """
    drawing = drawing_of(record_path)
    release = release_of(drawing, standing)
    target = record_path.parent / release_name(drawing.part)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        msg = f"{target.name} is there and is a link or no regular file: it is not replaced"
        raise ReleaseRefusedError(msg)
    temporary = target.with_name(f".{target.name}.{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(temporary, flags, 0o666)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(render(release).encode("utf-8"))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def read_release(path: Path) -> Release:
    """The release file at ``path``, held to its layout. It is a copy: see :func:`claim_of`.

    Raises:
        RecordError: it is a link or no file, too large, or not a release file of this layout.
    """
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"the release file is not a file: {path.name}"
            raise RecordError(msg)
        if path.stat().st_size > MAX_RECORD_BYTES:
            msg = f"the release file is over {MAX_RECORD_BYTES} bytes: {path.name}"
            raise RecordError(msg)
        return Release.model_validate_json(path.read_bytes())
    except OSError as exc:
        msg = f"the release file cannot be read: {exc.strerror}"
        raise RecordError(msg) from exc
    except ValidationError as exc:
        msg = f"{path.name} is not a release file of this layout"
        raise RecordError(msg) from exc


def claim_of(release: Release) -> tuple[str, str]:
    """What a release file says, for the queue to be asked about: its item's id and the sha256.

    A file releases nothing by itself. Whoever reads one asks the queue about the drawing's
    record as it is now, handing over this claim, and takes the queue's answer.
    """
    return release.item.item_id, release.record.sha256


#: Where the command that releases a drawing is: beside the queue it asks.
COMMAND = "python -m physgate.orchestrator.drawing_release"


def main(argv: list[str]) -> int:  # noqa: ARG001 - the arguments are the other command's
    """``physgate drawing release``: say where the release command is, and release nothing.

    A release asks the approval queue of the run the drawing was made from, and this package
    reaches nothing that runs a session, the queue's reader included. So the command lives
    beside the queue, and this one refuses in a sentence that names it.
    """
    message = (
        "a drawing is released by asking its run's approval queue, which the drawing package "
        f"does not read: use `{COMMAND} release RUN RECORD` (and `raise` to list the item a "
        "person decides, `status` to see what the queue holds)"
    )
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2
