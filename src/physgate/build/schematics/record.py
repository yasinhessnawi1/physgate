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

Each is replaced only where KiCad's bytes are exactly the ones expected: an opening or a title
of any other shape refuses the picture, and nothing is guessed at.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Literal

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
)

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


def repeatable(raw: bytes, name: str) -> bytes:
    """KiCad's SVG ``raw`` of the file ``name``, with its opening and its title's time set.

    Raises:
        PictureError: the bytes do not open as KiCad opens an SVG, or hold no one title of the
            shape KiCad writes for ``name``.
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
    return body[:start] + FIXED_DATE.encode("ascii") + body[end:]
