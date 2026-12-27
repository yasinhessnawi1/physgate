"""The record written beside each GLB file: what it was made from, how, and what it holds.

``<name>.glb.json`` beside ``<name>.glb``: the STEP file's name, sha256 and size, the GLB file's
the same, the tessellation it was made with, the cap it was held to, its triangles and its parts
as :func:`.glb.read_glb` lists them, and the kernel's library versions. A file the record names is
named by a plain file name in the same folder, so a record never points out of its folder. The
operator UI serves a GLB file only as the bytes its record names, made from the STEP file that
lies beside it now.

Every quantity is a value with its unit, as everywhere in a run's records.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

#: The kind and layout of the record.
KIND = "model_3d"
SCHEMA = 1
#: The suffix of a GLB file, and of its record after it.
GLB_SUFFIX = ".glb"
RECORD_SUFFIX = ".glb.json"
#: The largest STEP file a model is made from, or held to.
MAX_STEP_BYTES = 256 * 1024 * 1024
#: The most bytes a record may have.
MAX_RECORD_BYTES = 256 * 1024
#: What the file is, said in every record.
SHOWN = (
    "a view of the part's shape for a screen: its STEP file tessellated into triangles by the CAD "
    "kernel, within the deflection named here; not a file to make the part from (the STEP file "
    "is), and no dimension is read from it"
)

#: A file in the same folder: a plain name that starts with a letter, a digit or ``_``.
PLAIN_NAME = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,255}"
PlainName = Annotated[str, StringConstraints(pattern=rf"^{PLAIN_NAME}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")]


class _Held(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Bytes(_Held):
    """A size in bytes."""

    value: int = Field(ge=0)
    unit: Literal["byte"]


class Millimetres(_Held):
    """A length in millimetres."""

    value: float = Field(gt=0)
    unit: Literal["mm"]


class Radians(_Held):
    """An angle in radians."""

    value: float = Field(gt=0)
    unit: Literal["rad"]


class Count(_Held):
    """A number of things, named by its unit."""

    value: int = Field(ge=0)
    unit: Literal["triangle"]


class FileEntry(_Held):
    """A file of the folder: its name, sha256 and size."""

    file: PlainName
    sha256: Sha256
    size: Bytes


class Tessellation(_Held):
    """The deflections the file was made with, and the finer ones tried first, over the cap."""

    linear_deflection: Millimetres
    angular_deflection: Radians
    tried: tuple[Millimetres, ...]


class PartLine(_Held):
    """One part the file holds: its name, its colours, how often it is placed."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    colours: tuple[Colour, ...]
    instances: int = Field(ge=1)


class Source(_Held):
    """Where a STEP file that is no run's came from: its title and its address, as published."""

    title: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    url: Annotated[str, StringConstraints(pattern=r"^https://[^\s]{1,500}$")]


class ModelRecord(_Held):
    """The record of one GLB file."""

    kind: Literal["model_3d"]
    schema_: Literal[1] = Field(alias="schema")
    shown: str
    step: FileEntry
    glb: FileEntry
    tessellation: Tessellation
    cap: Bytes
    triangles: Count
    parts: tuple[PartLine, ...]
    more_parts: int = Field(ge=0)
    libraries: dict[str, str]
    source: Source | None = None


class ModelRecordError(ValueError):
    """A record that is not one this version writes: why, in words."""


def read_record(data: bytes) -> ModelRecord:
    """The record ``data`` is.

    Raises:
        ModelRecordError: it is over :data:`MAX_RECORD_BYTES`, not JSON, not this layout, or its
            GLB file is not named ``<anything>.glb``.
    """
    if len(data) > MAX_RECORD_BYTES:
        msg = f"the record is over {MAX_RECORD_BYTES} bytes"
        raise ModelRecordError(msg)
    try:
        record = ModelRecord.model_validate_json(data)
    except ValidationError as exc:
        error = exc.errors()[0]
        at = ".".join(str(part) for part in error["loc"]) or "the top level"
        msg = f"the record is not one this version writes: {at}: {error['msg']}"
        raise ModelRecordError(msg) from None
    if not record.glb.file.endswith(GLB_SUFFIX):
        msg = "the record's model file is not named as a GLB file"
        raise ModelRecordError(msg)
    return record


def render(record: ModelRecord) -> bytes:
    """The record's bytes: keys sorted, so the same model gives the same bytes."""
    held = record.model_dump(mode="json", by_alias=True, exclude_none=True)
    return (json.dumps(held, indent=1, sort_keys=True) + "\n").encode()
