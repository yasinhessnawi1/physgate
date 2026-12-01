"""The record written beside the manual: every input it was assembled from, and the manual itself.

``manual.inputs.json`` names each input by its place in the folder the manual was assembled
from, what it was read as, its size and its sha256, in the order of their names; and the manual's
own file the same way. It holds no time, no absolute path and no machine's name: assembled twice
from the same inputs, anywhere, its bytes are the same. Its layout is closed: a field it does not
name, a bare number where a size goes, or a name that leaves the folder is refused by its reader.

It also says which approval queue was asked whether each drawing is released: the id of the run
named and the queue's files as they were read, by name, size and sha256, never the place the run
lies in; or that no run was named, so no queue was asked.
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

#: The record's layout version. 2: the record says which approval queue was asked.
SCHEMA = 2
#: The generator's name and version, written into the record.
GENERATOR = "physgate manual"
GENERATOR_VERSION = "1"
#: The manual's file and its record's file, as written into the output folder.
MANUAL_FILE = "manual.md"
RECORD_FILE = "manual.inputs.json"
#: The approval queue's files in a run's directory: its items and the decisions on them.
QUEUE_FILES = ("queue.jsonl", "queue_decisions.jsonl")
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


class QueueFile(_Closed):
    """One file of the approval queue asked, as it was read in the run's directory."""

    file: Literal["queue.jsonl", "queue_decisions.jsonl"]
    size: Bytes
    sha256: Sha256


class QueueAsked(_Closed):
    """The approval queue asked whether each drawing is released."""

    #: The id of the run named, which is the run of the folder's event log.
    run_id: Annotated[
        str,
        StringConstraints(
            min_length=1, max_length=256, pattern=r"^[^\x00-\x1f\x7f-\x9f\u2028\u2029]+$"
        ),
    ]
    #: The queue's files that were there; a run nobody listed an item in may hold none.
    files: tuple[QueueFile, ...]

    @model_validator(mode="after")
    def _files_once_in_name_order(self) -> QueueAsked:
        names = [one.file for one in self.files]
        if names != sorted(set(names)):
            msg = "the queue's files are not each named once, in the order of their names"
            raise ValueError(msg)
        return self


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

    schema_: Literal[2] = Field(alias="schema")
    kind: Literal["assembly manual inputs"]
    statement: Literal[
        "Assembled by rule from the run's records. It has not been validated by a build: no one "
        "has built the design from this manual, and nothing here says it can be built from it."
    ]
    generator: Generator
    manual: Output
    inputs: Annotated[tuple[Input, ...], Field(min_length=1)]
    #: The approval queue asked; ``None`` says no run was named and no queue was asked. The
    #: field is always written, so a record never leaves the question open.
    queue: QueueAsked | None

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


def queue_file_of(data: bytes, file: str) -> QueueFile:
    """One of the queue's files as the record names it: its name, its size and its sha256."""
    return QueueFile.model_validate(
        {
            "file": file,
            "size": Bytes(value=len(data), unit="byte"),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    )


def record_of(manual: bytes, inputs: list[Input], queue: QueueAsked | None) -> ManualRecord:
    """The record of ``manual`` assembled from ``inputs``, with ``queue`` asked or none named."""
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
            "queue": queue,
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
