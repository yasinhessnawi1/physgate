"""Run one what-if: the checked read, the changes, the base case, the run.

The order is fixed, and each step refuses before the next begins:

1. the source file is read once, through the series reader's own checked read, and held to the
   digest the caller gives: the digest a session's end sealed the record with. A file reached
   through a link, with a second name, or whose bytes are not the digest's is refused;
2. the series format's one parser admits those bytes;
3. exactly one model of the register computes a record of that shape;
4. each change names a parameter the record states and the model reads, once, with a number
   and a unit of the recorded unit's kind, and changes it;
5. **the base case:** the model, run on the record's unchanged inputs, reproduces every
   recorded sample within the tolerance. This is what makes the model the record's own, so it
   is checked on every run and never taken on trust. A recorded trace with no non-zero sample
   is refused here too: every model reproduces no response, so it identifies none;
6. the model is run on the changed inputs, and the what-if record is made.

Nothing is written here: the caller writes the record's bytes where a what-if may go.

**What the caller answers for.** That the digest is the one the run's log seals the record
with. This module holds the file to the digest it is given; it does not read a run's log.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from physgate.gate import units
from physgate.orchestrator.trajectory import Seal
from physgate.series.exceptions import RecordRefusedError, RecordTamperedError
from physgate.series.reader import read_sealed_bytes
from physgate.series.record import Column, Input, Record, parse_record
from physgate.whatif.exceptions import (
    BASE_CASE_NOT_REPRODUCED,
    CHANGES_NOTHING,
    NOT_A_CHANGE,
    NOT_A_PARAMETER,
    NOT_A_RECORD,
    NOT_THE_SEALED_BYTES,
    NOT_THE_UNIT,
    WhatIfRefusedError,
)
from physgate.whatif.models import TOLERANCE, Model, model_of, refusal_text
from physgate.whatif.record import (
    FORMAT,
    LABEL,
    BaseCase,
    Change,
    ModelIdentity,
    Size,
    Source,
    WhatIf,
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SETTING = re.compile(
    r"^(?P<name>[a-z][a-z0-9_]{0,63})=(?P<value>[^\[\]]+)(?:\[(?P<unit>[^\[\]]+)\])?$"
)
_INTEGER = re.compile(r"^[+-]?[0-9]{1,18}$")
_DECIMAL = re.compile(r"^[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?$")


#: The source files of this package that can change a what-if's numbers or its bytes: the
#: models and their solver, the record's shape and rendering, and this module's rules (the
#: base case, the changes). Not among them: the command and the place rule, which change
#: where a what-if goes and never what it holds, and the unit registry, which the project's
#: lock file pins.
CODE_FILES: Final = ("models.py", "record.py", "runner.py")


def code_digest() -> str:
    """One sha256 over :data:`CODE_FILES`: each file's name, then its bytes, in that order.

    A line ending of carriage return and line feed is hashed as a line feed, so a checkout
    that rewrites line endings gives the same digest and the same what-if bytes.
    """
    digest = hashlib.sha256()
    for name in CODE_FILES:
        data = (Path(__file__).parent / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


@dataclass(frozen=True)
class Requested:
    """One change as it was asked for: a name, a number, and a unit when one was given."""

    name: str
    value: float | int
    unit: str | None = None


def parse_setting(text: str) -> Requested:
    """The change ``NAME=VALUE`` or ``NAME=VALUE[UNIT]`` asks for.

    Raises:
        WhatIfRefusedError: it is not spelt so, or the value is not a finite decimal number.
    """
    matched = _SETTING.fullmatch(text.strip())
    if matched is None:
        msg = f"a change is NAME=VALUE or NAME=VALUE[UNIT], and {text[:80]!r} is not"
        raise WhatIfRefusedError(NOT_A_CHANGE, msg)
    spelt = matched.group("value").strip()
    value: float | int | None = None
    if _INTEGER.fullmatch(spelt):
        value = int(spelt)
    elif _DECIMAL.fullmatch(spelt) and math.isfinite(float(spelt)):
        value = float(spelt)
    if value is None:
        msg = (
            f"the value of {matched.group('name')} is a finite decimal number, "
            f"and {spelt[:40]!r} is not"
        )
        raise WhatIfRefusedError(NOT_A_CHANGE, msg, name=matched.group("name"))
    unit = matched.group("unit")
    return Requested(matched.group("name"), value, None if unit is None else unit.strip())


def read_source(path: Path, sha256: str) -> tuple[Source, Record]:
    """The record at ``path``, if its bytes are the ones ``sha256`` names, and what names it.

    Raises:
        WhatIfRefusedError: the digest is not one, the file is gone, a link or not a plain
            file, its bytes are not the digest's, or they are not a series record.
    """
    if not _SHA256.fullmatch(sha256):
        msg = "the digest a record is held to is 64 lower-case hexadecimal digits"
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg)
    # The directory may be spelt through a link (a temporary directory is on macOS); the
    # file's own name may not be, and the checked read refuses it when it is.
    try:
        spelt = Path(os.path.realpath(Path(path).parent)) / Path(path).name
        length = os.lstat(spelt).st_size
    except (OSError, ValueError) as exc:
        # A ValueError is a path no file can have: a NUL in it, or text that is not encodable.
        why = exc.strerror if isinstance(exc, OSError) else "its path is not one a file can have"
        msg = f"the record cannot be read: {why}"
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg) from None
    try:
        data = read_sealed_bytes(spelt, Seal(sha256=sha256, length=length))
    except RecordTamperedError as exc:
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, str(exc), name=spelt.name) from None
    except RecordRefusedError as exc:
        raise WhatIfRefusedError(NOT_A_RECORD, str(exc), name=spelt.name) from None
    try:
        record = parse_record(data)
    except RecordRefusedError as exc:
        raise WhatIfRefusedError(NOT_A_RECORD, str(exc), name=spelt.name) from None
    try:
        source = Source(
            name=spelt.name,
            record=record.id,
            title=record.title,
            size=Size(value=len(data), unit="byte"),
            sha256=sha256,
        )
    except ValidationError:
        msg = (
            "the record's file name is not one a what-if can name it by: it holds a backslash "
            "or a control character, or is longer than 255 characters"
        )
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg) from None
    return source, record


def _changed(record: Record, model: Model, requested: Sequence[Requested]) -> tuple[Change, ...]:
    """Each requested change held to the record and the model, in the order of the names."""
    if not requested:
        msg = "a what-if changes at least one parameter: name one with NAME=VALUE"
        raise WhatIfRefusedError(NOT_A_CHANGE, msg)
    readable = model.parameters(record)
    found: dict[str, Change] = {}
    for asked in requested:
        if asked.name in found:
            msg = f"{asked.name} is changed twice"
            raise WhatIfRefusedError(NOT_A_CHANGE, msg, name=asked.name)
        old = record.inputs.get(asked.name)
        if old is None:
            stated = ", ".join(sorted(record.inputs)) or "none"
            msg = f"the record states no input {asked.name!r} (it states: {stated})"
            raise WhatIfRefusedError(NOT_A_PARAMETER, msg, name=asked.name)
        if asked.name not in readable:
            msg = f"{model.name} does not read {asked.name!r}, so changing it changes nothing"
            raise WhatIfRefusedError(NOT_A_PARAMETER, msg, name=asked.name)
        try:
            new = Input(value=asked.value, unit=old.unit if asked.unit is None else asked.unit)
            in_old_unit = units.parse(new.value, new.unit).to(units.parse(1, old.unit).units)
        except ValidationError as exc:
            msg = (
                f"the new value of {asked.name} is not one a record holds: {exc.errors()[0]['msg']}"
            )
            raise WhatIfRefusedError(NOT_THE_UNIT, msg, name=asked.name) from None
        except Exception as exc:  # noqa: BLE001 - pint raises several unrelated types
            msg = (
                f"{asked.name} is recorded in {old.unit!r}, and {asked.unit!r} is not a unit of "
                f"that kind: {refusal_text(exc)}"
            )
            raise WhatIfRefusedError(NOT_THE_UNIT, msg, name=asked.name) from None
        if in_old_unit.magnitude == units.exact(old.value):
            msg = f"{asked.name} is already {old.value!r} {old.unit}: the change changes nothing"
            raise WhatIfRefusedError(CHANGES_NOTHING, msg, name=asked.name)
        found[asked.name] = Change(name=asked.name, old=old, new=new)
    return tuple(found[name] for name in sorted(found))


def _base_case(
    record: Record, model: Model, computed: tuple[tuple[float, ...], ...]
) -> tuple[BaseCase, ...]:
    """How far the model lies from each recorded trace; refused where it is past the tolerance."""
    cases = []
    for trace, values in zip(record.traces, computed, strict=True):
        if not any(trace.values):
            # A model of any coefficients gives no response to no excitation, so a trace of
            # zeros is reproduced by all of them and shows none of them to be the record's.
            msg = (
                f"the recorded trace {trace.name!r} shows no response (every sample is zero), "
                "so nothing shows that the model is this record's, and nothing is run"
            )
            raise WhatIfRefusedError(
                BASE_CASE_NOT_REPRODUCED, msg, record=record.id, trace=trace.name
            )
        scale = max(max(abs(v) for v in trace.values), max(abs(v) for v in values))
        largest = max(abs(a - b) for a, b in zip(trace.values, values, strict=True))
        if largest > TOLERANCE * scale:
            msg = (
                f"{model.name}, run on the record's own inputs, does not reproduce the recorded "
                f"trace {trace.name!r}: the largest difference is {largest:.6g} {trace.unit}, and "
                f"{TOLERANCE:g} of the trace's size ({scale:.6g} {trace.unit}) is allowed. The "
                "model is not shown to be this record's, so nothing is run"
            )
            raise WhatIfRefusedError(
                BASE_CASE_NOT_REPRODUCED, msg, record=record.id, trace=trace.name
            )
        cases.append(
            BaseCase(
                trace=trace.name,
                tolerance=Input(value=TOLERANCE, unit="dimensionless"),
                scale=Input(value=scale, unit=trace.unit),
                largest_difference=Input(value=largest, unit=trace.unit),
            )
        )
    return tuple(cases)


def run_what_if(path: Path, sha256: str, requested: Sequence[Requested]) -> WhatIf:
    """The what-if of the record at ``path``, held to ``sha256``, with ``requested`` changed.

    Raises:
        WhatIfRefusedError: any step of the module's order refuses; its ``kind`` says which.
    """
    source, record = read_source(path, sha256)
    model = model_of(record)
    changed = _changed(record, model, requested)
    base_case = _base_case(record, model, model.run(record, record.inputs))
    inputs = dict(record.inputs) | {change.name: change.new for change in changed}
    computed = model.run(record, inputs)
    return WhatIf(
        format=FORMAT,
        label=LABEL,
        source=source,
        model=ModelIdentity(
            name=model.name,
            solver=model.solver,
            code_files=CODE_FILES,
            code_sha256=code_digest(),
            settings=model.settings(),
        ),
        changed=changed,
        inputs={name: inputs[name] for name in sorted(inputs)},
        base_case=base_case,
        axis=record.axis,
        x=record.x,
        traces=tuple(
            Column(name=trace.name, unit=trace.unit, values=values)
            for trace, values in zip(record.traces, computed, strict=True)
        ),
    )
