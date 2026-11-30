"""The record written beside the manual: every input it was assembled from, and the manual itself.

``manual.inputs.json`` names each input by its place in the folder the manual was assembled
from, what it was read as, its size and its sha256, in the order of their names; and the manual's
own file the same way. It holds no time, no absolute path and no machine's name: assembled twice
from the same inputs, anywhere, its bytes are the same. Its layout is closed: a field it does not
name, a bare number where a size goes, or a name that leaves the folder is refused by its reader.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.build.manual.errors import ManualError, first_problem

#: The record's layout version.
SCHEMA = 1
#: The generator's name and version, written into the record.
GENERATOR = "physgate manual"
GENERATOR_VERSION = "1"
#: The manual's file and its record's file, as written into the output folder.
MANUAL_FILE = "manual.md"
RECORD_FILE = "manual.inputs.json"
#: What the manual is, said on its first page and in its record.
STATEMENT = (
    "Assembled by rule from the run's records. It has not been validated by a build: no one "
    "has built the design from this manual, and nothing here says it can be built from it."
)
#: The most a record may hold before it is read.
MAX_RECORD_BYTES = 1 << 20

#: A place inside the input folder: relative, and every part starts with a letter or a digit,
#: so never a path out of it.
FileName = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$"),
]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
#: What an input was read as.
Role = Literal[
    "event log",
    "price sheet",
    "quantities",
    "close-out",
    "drawing record",
    "drawing svg",
    "drawing release",
    "netlist",
]


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Bytes(_Closed):
    """A file's size."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["byte"]


class Input(_Closed):
    """One input the manual was assembled from."""

    file: FileName
    role: Role
    size: Bytes
    sha256: Sha256


class Output(_Closed):
    """The manual's own file."""

    file: Literal["manual.md"]
    size: Bytes
    sha256: Sha256


class Generator(_Closed):
    """What assembled the manual."""

    name: Literal["physgate manual"]
    version: Annotated[str, StringConstraints(min_length=1)]


class ManualRecord(_Closed):
    """The record of one manual's inputs."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["assembly manual inputs"]
    statement: Literal[
        "Assembled by rule from the run's records. It has not been validated by a build: no one "
        "has built the design from this manual, and nothing here says it can be built from it."
    ]
    generator: Generator
    manual: Output
    inputs: Annotated[tuple[Input, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _inputs_once_in_name_order(self) -> ManualRecord:
        names = [one.file for one in self.inputs]
        if names != sorted(set(names)):
            msg = "the inputs are not each named once, in the order of their names"
            raise ValueError(msg)
        return self


def input_of(data: bytes, file: str, role: Role) -> Input:
    """An input as the record names it: its place, its role, its size and its sha256."""
    return Input(
        file=file,
        role=role,
        size=Bytes(value=len(data), unit="byte"),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def record_of(manual: bytes, inputs: list[Input]) -> ManualRecord:
    """The record of ``manual`` assembled from ``inputs``."""
    return ManualRecord.model_validate(
        {
            "schema": SCHEMA,
            "kind": "assembly manual inputs",
            "statement": STATEMENT,
            "generator": Generator(name="physgate manual", version=GENERATOR_VERSION),
            "manual": Output(
                file="manual.md",
                size=Bytes(value=len(manual), unit="byte"),
                sha256=hashlib.sha256(manual).hexdigest(),
            ),
            "inputs": tuple(sorted(inputs, key=lambda one: one.file)),
        }
    )


def render(record: ManualRecord) -> bytes:
    """The record's bytes: sorted keys, two-space indents, one line end."""
    dumped = record.model_dump(mode="json", by_alias=True)
    return (json.dumps(dumped, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def load_record(path: Path) -> ManualRecord:
    """The record at ``path``.

    Raises:
        ManualError: it is no file, over the bound, not JSON or not a record of this layout.
    """
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"the manual's record is not a file: {path.name}"
            raise ManualError(msg)
        if path.stat().st_size > MAX_RECORD_BYTES:
            msg = f"the manual's record is over {MAX_RECORD_BYTES} bytes"
            raise ManualError(msg)
        data = path.read_bytes()
    except OSError as exc:
        msg = f"the manual's record cannot be read: {exc.strerror}"
        raise ManualError(msg) from None
    try:
        return ManualRecord.model_validate_json(data)
    except ValidationError as exc:
        msg = f"the manual's record is not one this version writes ({first_problem(exc)})"
        raise ManualError(msg) from None
