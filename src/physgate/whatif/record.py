"""The what-if record, ``whatif.v1``: what was changed, on which record, by which code.

A what-if is not a series record and cannot be read as one: its format marker is its own, the
series parser refuses it, and it carries a fixed :data:`LABEL` that this parser requires word
for word. It names:

- the source record, by the file's name, the record's id and title, its size and its sha256;
- the model and the solver, by name, with the solver's settings, and the source files of this
  package that can change a result, by name, with one digest over them;
- every changed parameter, with the value it had in the record and the value it was run with;
- every input as the what-if ran it;
- the base case: how far the model, run on the record's unchanged inputs, lay from the
  recorded samples, and the tolerance that was held to;
- the x axis of the source record and the recomputed traces, in the series record's column
  shape, so a plot of the one draws the other.

Every numeric quantity is a value with its unit. There is no time and no path of the machine
in it, so the same record and the same changes give the same bytes: :func:`render` writes one
canonical form (keys sorted, no spaces, one newline at the end), and :func:`parse_what_if`
admits only that form, so a file that says two things in two spellings is refused.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.series.record import MAX_INPUTS, MAX_TITLE, MAX_TRACES, Column, Input, Name, Sha256

#: The marker every what-if carries. A later shape is a new marker and a new model.
FORMAT: Final = "whatif.v1"
#: What every what-if says of itself, word for word.
LABEL: Final = (
    "WHAT-IF: a harness model run again with changed parameters. "
    "Not a result of the design, and not a record of the run."
)
#: How every what-if file's name ends.
SUFFIX: Final = ".whatif.json"
#: The most bytes one what-if file may hold: a source record at its own bound, recomputed.
MAX_WHAT_IF_BYTES: Final = 8 * 1024 * 1024

Versioned = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}\.v[1-9][0-9]{0,2}$")]
FileName = Annotated[str, StringConstraints(pattern=r"^[^/\\\x00-\x1f]{1,255}$")]


class WhatIfFormatError(Exception):
    """Bytes that are not a what-if record in its canonical form."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class Size(_Frozen):
    """A file's size."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["byte"]


class Source(_Frozen):
    """The series record a what-if was run from, as its bytes were when it was read."""

    name: FileName
    record: Name
    title: Annotated[str, StringConstraints(min_length=1, max_length=MAX_TITLE)]
    size: Size
    sha256: Sha256


class ModelIdentity(_Frozen):
    """The code that computed a what-if: the model, its solver, their source, the settings."""

    name: Versioned
    solver: Versioned
    #: The package's source files that can change a result, by name, in the order hashed,
    #: and the one digest over them (:func:`physgate.whatif.runner.code_digest`).
    code_files: Annotated[tuple[FileName, ...], Field(min_length=1, max_length=16)]
    code_sha256: Sha256
    settings: Annotated[dict[Name, Input], Field(max_length=MAX_INPUTS)]


class Change(_Frozen):
    """One changed parameter: what the record held, and what the what-if ran with."""

    name: Name
    old: Input
    new: Input


class BaseCase(_Frozen):
    """How far the model lay from one recorded trace on the record's unchanged inputs."""

    trace: Name
    tolerance: Input
    scale: Input
    largest_difference: Input


class WhatIf(_Frozen):
    """One what-if: a source record, the changes, the code, the base case, the new traces."""

    format: Literal["whatif.v1"]
    label: Literal[
        "WHAT-IF: a harness model run again with changed parameters. "
        "Not a result of the design, and not a record of the run."
    ]
    source: Source
    model: ModelIdentity
    changed: Annotated[tuple[Change, ...], Field(min_length=1, max_length=MAX_INPUTS)]
    inputs: Annotated[dict[Name, Input], Field(max_length=MAX_INPUTS)]
    base_case: Annotated[tuple[BaseCase, ...], Field(min_length=1, max_length=MAX_TRACES)]
    axis: Literal["time", "frequency"]
    x: Column
    traces: Annotated[tuple[Column, ...], Field(min_length=1, max_length=MAX_TRACES)]

    @model_validator(mode="after")
    def _the_record_holds_together(self) -> WhatIf:
        names = [change.name for change in self.changed]
        if names != sorted(set(names)):
            msg = "the changed parameters are listed once each, in the order of their names"
            raise ValueError(msg)
        for change in self.changed:
            if change.old == change.new:
                msg = f"the changed parameter {change.name!r} is as it was"
                raise ValueError(msg)
            ran = self.inputs.get(change.name)
            # As written, not as compared: 2 and 2.0 are equal numbers and two spellings.
            if ran is None or ran.model_dump_json() != change.new.model_dump_json():
                msg = f"the inputs do not hold the changed parameter {change.name!r} as changed"
                raise ValueError(msg)
        values = self.x.values
        if any(later <= earlier for earlier, later in zip(values, values[1:], strict=False)):
            msg = "the x axis is not strictly increasing"
            raise ValueError(msg)
        traces = [trace.name for trace in self.traces]
        if len(set(traces)) != len(traces):
            msg = "two traces share a name"
            raise ValueError(msg)
        if any(len(trace.values) != len(values) for trace in self.traces):
            msg = "a trace does not have one value per x"
            raise ValueError(msg)
        if [case.trace for case in self.base_case] != traces:
            msg = "the base case is stated once for each trace, in the traces' order"
            raise ValueError(msg)
        return self


def render(what_if: WhatIf) -> bytes:
    """The canonical bytes of ``what_if``: keys sorted, no spaces, one newline at the end."""
    dumped = what_if.model_dump(mode="json")
    text = json.dumps(dumped, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8") + b"\n"


def file_name(what_if: WhatIf, rendered: bytes) -> str:
    """The name a what-if is written under: the source record's id and its own content."""
    return f"{what_if.source.record}.{hashlib.sha256(rendered).hexdigest()[:16]}{SUFFIX}"


def parse_what_if(data: bytes) -> WhatIf:
    """The what-if ``data`` holds, if it is one in its canonical form.

    Raises:
        WhatIfFormatError: it is too large, does not validate (a series record, a changed
            label, a bare number), or is not the canonical bytes of what it says.
    """
    if len(data) > MAX_WHAT_IF_BYTES:
        msg = f"a what-if holds at most {MAX_WHAT_IF_BYTES} bytes"
        raise WhatIfFormatError(msg)
    try:
        found = WhatIf.model_validate_json(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "the record"
        msg = f"not a what-if record: {where}: {first['msg']}"
        raise WhatIfFormatError(msg) from None
    if render(found) != data:
        msg = "not a what-if record in its canonical form: its bytes are not the ones it renders to"
        raise WhatIfFormatError(msg)
    return found
