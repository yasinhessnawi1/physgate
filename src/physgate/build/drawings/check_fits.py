"""The fits check: each hole's fit in a drawing's record is the one the table gives for its tag.

It reads three files and runs nothing: the drawing's record, the role's ``<part>.fits.json``
beside the part's record, and the ISO 286 table (:mod:`.fits`). Two checks, each judged on its
own:

1. **fit table**: the table file's sha256 is the one the drawing's record names as its
   ``fit_table``. A table edited after the drawing was made, by one cell, fails here.
2. **fits**: the record's holes are the holes the role declared, by name, each with the
   diameter and the tag the role declared for it (the role's file is the authority on what a
   hole is for; the record only repeats it); and each hole's recorded fit (class, grade, upper
   and lower deviation, the mating part's and the kind of fit) is exactly what the table gives
   for that tag and that diameter. A tag outside the vocabulary and a size outside the table are
   named, never defaulted.

Of the drawing's record only what these checks need is read (its part, its ``fit_table`` and
its ``holes``); the rest is the other checks' to read.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.build.drawings.check import Finding
from physgate.build.drawings.fits import (
    TABLE_FILE,
    Fit,
    FitError,
    FitTableError,
    HoleId,
    LoadedTable,
    PartFits,
    Tag,
    load_part_fits,
    lookup,
    parse_table,
    table_bytes,
)
from physgate.build.drawings.record import MAX_RECORD_BYTES, Millimetres, PartName, RecordError

if TYPE_CHECKING:
    from pathlib import Path

CHECKS: tuple[str, ...] = ("fit table", "fits")

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, StringConstraints(min_length=1)]


class _Read(BaseModel):
    """What of the drawing's record this check reads; the rest is left as it is."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True, allow_inf_nan=False)


class RecordedFitTable(_Read):
    """The table a drawing's fits were taken from: its file and its sha256."""

    source: Text
    sha256: Sha256


class RecordedHole(_Read):
    """A hole as the drawing's record holds it: its name, diameter, tag and fit."""

    id: HoleId
    diameter: Millimetres
    tag: Text
    fit: Fit


class RecordedFits(_Read):
    """The drawing's record as this check reads it."""

    part: PartName
    fit_table: RecordedFitTable
    holes: Annotated[tuple[RecordedHole, ...], Field(min_length=1)]


def load_recorded_fits(path: Path) -> RecordedFits:
    """The fit table and the holes of the drawing's record at ``path``.

    Raises:
        RecordError: it is no file, not JSON, or holds no fit table or holes as recorded here.
    """
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"the drawing's record is not a file: {path.name}"
            raise RecordError(msg)
        if path.stat().st_size > MAX_RECORD_BYTES:
            msg = f"the drawing's record is over {MAX_RECORD_BYTES} bytes: {path.name}"
            raise RecordError(msg)
        data = path.read_bytes()
        json.loads(data)
        return RecordedFits.model_validate_json(data)
    except OSError as exc:
        msg = f"the drawing's record cannot be read: {exc.strerror}"
        raise RecordError(msg) from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = f"the drawing's record is not JSON: {path.name}"
        raise RecordError(msg) from exc
    except ValidationError as exc:
        error = exc.errors()[0]
        where = ".".join(str(part) for part in error["loc"]) or "the top level"
        msg = f"the drawing's record holds no fits this version reads: {where}: {error['msg']}"
        raise RecordError(msg) from exc


def check_fit_table(record: RecordedFits, table_bytes: bytes) -> Finding:
    """Whether the table file is, by sha256, the one the record's fits were taken from."""
    found = hashlib.sha256(table_bytes).hexdigest()
    named = record.fit_table.sha256
    if found != named:
        return Finding(
            "fit table",
            "fails",
            f"the fit table's file has sha256 {found}, and the record's fits were taken from "
            f"{named}: the table is not the one the drawing was made with",
        )
    return Finding("fit table", "passes", f"the record's fits were taken from this table: {found}")


def _differences(recorded: Fit, wanted: Fit) -> str:
    got, want = recorded.model_dump(mode="json"), wanted.model_dump(mode="json")
    return ", ".join(
        f"{name} {json.dumps(got[name], sort_keys=True)} where the table gives "
        f"{json.dumps(want[name], sort_keys=True)}"
        for name in want
        if got[name] != want[name]
    )


def _hole_problems(
    hole: RecordedHole, declared: dict[str, tuple[Millimetres, Tag]], table: LoadedTable
) -> list[str]:
    problems: list[str] = []
    diameter, tag = declared[hole.id]
    if hole.tag != tag:
        problems.append(f"hole {hole.id} is recorded as {hole.tag}, and the role declared {tag}")
    if hole.diameter != diameter:
        problems.append(
            f"hole {hole.id} is recorded at {hole.diameter.value} mm, and the role declared "
            f"{diameter.value} mm"
        )
    try:
        wanted = lookup(table.table, tag, hole.diameter)
    except FitError as exc:
        problems.append(f"hole {hole.id}: {exc}")
        return problems
    if hole.fit != wanted:
        problems.append(f"hole {hole.id}'s fit has {_differences(hole.fit, wanted)}")
    return problems


def check_hole_fits(record: RecordedFits, declared: PartFits, table: LoadedTable) -> Finding:
    """Whether each hole's recorded fit is the table's for the tag and size the role declared."""
    problems: list[str] = []
    if record.part != declared.part:
        problems.append(f"the record is of part {record.part}, and the fits of {declared.part}")
    by_name = {held.hole: (held.diameter, held.tag) for held in declared.holes}
    recorded = [hole.id for hole in record.holes]
    twice = sorted({name for name in recorded if recorded.count(name) > 1})
    problems += [f"the record holds hole {name} more than once" for name in twice]
    problems += [
        f"the role declared hole {name}, and the record has no such hole"
        for name in by_name
        if name not in recorded
    ]
    for hole in record.holes:
        if hole.id not in by_name:
            problems.append(f"the record has hole {hole.id}, which the role declared no tag for")
            continue
        problems += _hole_problems(hole, by_name, table)
    if problems:
        return Finding("fits", "fails", "; ".join(problems))
    said = ", ".join(f"{hole.id} {hole.fit.designation}" for hole in record.holes)
    return Finding("fits", "passes", f"each hole's fit is the table's for its tag and size: {said}")


def check_fits(drawing: Path, fits: Path, table: Path = TABLE_FILE) -> tuple[Finding, Finding]:
    """Both fit checks of the drawing whose record is at ``drawing``, each judged on its own.

    The table's bytes are read once: the first check hashes them, the second parses them, so a
    table that no longer parses still fails the first check by its sha256.

    Raises:
        RecordError: the drawing's record holds no fits as recorded here.
        FitError: the role's declaration or the table's file cannot be read.
    """
    record = load_recorded_fits(drawing)
    declared = load_part_fits(fits)
    data = table_bytes(table)
    by_sha = check_fit_table(record, data)
    try:
        loaded = parse_table(data)
    except FitTableError as exc:
        return (by_sha, Finding("fits", "fails", str(exc)))
    return (by_sha, check_hole_fits(record, declared, loaded))
