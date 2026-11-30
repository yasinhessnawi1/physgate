"""The fits check: each hole's fit in a drawing's record is the one the table gives for its tag.

A check module of the drawing checker (``check.FEATURE_CHECKS``): it owns one line, ``fits``,
for a record of layout 2, reads three things and runs nothing: the drawing's record, the part's
role's declaration ``<part>.fits.json`` beside the part's record, and the ISO 286 table shipped
with :mod:`.fits`. The line fails, naming each problem, unless all of these hold:

- **the table**: when any hole carries a fit, the record names a fit table; the table it names
  is the shipped file by name, by the citation (with its stated limit) and by the sha256 of its
  bytes. A table edited after the drawing was made, by one cell or one character, fails here.
- **the declaration**: the role's file is there, held to its closed schema (an unknown tag is
  refused, never defaulted), and is of this part. A drawing with no holes needs none.
- **the holes**: every hole the role declared is in the record at the diameter declared, with
  the tag declared (the role's file is the authority on what a hole is for; the record only
  repeats it), and its fit is exactly what the table gives for that tag and diameter: class,
  letter, grade, upper and lower deviation. A size outside the table is named. A hole the role
  declared nothing for carries neither a tag nor a fit.

A bad drawing never raises here: it fails the line, with the reason in words.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from physgate.build.drawings.check import Finding
from physgate.build.drawings.fits import (
    EDITION_LIMIT,
    NO_FIT,
    TABLE_FILE,
    FitError,
    FitTableError,
    LoadedTable,
    PartFits,
    citation,
    load_part_fits,
    lookup,
    parse_table,
    recorded_fit,
    table_bytes,
)

if TYPE_CHECKING:
    from pathlib import Path

    from physgate.build.drawings.check import Context
    from physgate.build.drawings.record import DrawingRecordV2, Fit, Hole

CHECKS: tuple[str, ...] = ("fits",)


def fits_file(part_record: Path, part: str) -> Path:
    """Where the role's declaration of a part's holes is: ``<part>.fits.json`` beside its record."""
    return part_record.parent / f"{part}.fits.json"


def check(context: Context) -> tuple[Finding, ...]:
    """The ``fits`` line of the drawing whose context is given."""
    declared = fits_file(context.part_record, context.record.part)
    return (judge_fits(context.record, declared, TABLE_FILE),)


def _table_problems(record: DrawingRecordV2, data: bytes, loaded: LoadedTable | None) -> list[str]:
    named = record.fit_table
    if named is None:
        fitted = [hole.id for hole in record.holes if hole.fit is not None]
        if fitted:
            return [f"the holes {', '.join(fitted)} carry a fit, and the record names no fit table"]
        return []
    problems: list[str] = []
    if named.file != TABLE_FILE.name:
        problems.append(f"the record names the fit table {named.file}, not {TABLE_FILE.name}")
    if loaded is not None and named.source != citation(loaded.table):
        problems.append(
            f"the record cites the fit table as {named.source!r}, and the table cites itself as "
            f"{citation(loaded.table)!r}"
        )
    found = hashlib.sha256(data).hexdigest()
    if named.sha256 != found:
        problems.append(
            f"the fit table's file has sha256 {found}, and the record's fits were taken from "
            f"{named.sha256}: the table is not the one the drawing was made with"
        )
    return problems


def _differences(recorded: Fit, wanted: Fit) -> str:
    got, want = recorded.model_dump(mode="json"), wanted.model_dump(mode="json")
    return ", ".join(
        f"{name} {got[name]} where the table gives {want[name]}"
        for name in want
        if got[name] != want[name]
    )


def _hole_problems(hole: Hole, declared: PartFits, loaded: LoadedTable) -> list[str]:
    said = next((held for held in declared.holes if held.hole == hole.id), None)
    if said is None:
        if hole.tag is not None or hole.fit is not None:
            shown = None if hole.fit is None else hole.fit.designation
            return [
                f"hole {hole.id} carries the tag {hole.tag} and the fit {shown}, and the role "
                "declared nothing for it"
            ]
        return []
    problems: list[str] = []
    if hole.tag != said.tag:
        problems.append(
            f"hole {hole.id} is recorded as {hole.tag}, and the role declared {said.tag}"
        )
    if hole.diameter.value != said.diameter.value:
        problems.append(
            f"hole {hole.id} is recorded at {hole.diameter.value} mm, and the role declared "
            f"{said.diameter.value} mm"
        )
    try:
        wanted = recorded_fit(lookup(loaded.table, said.tag, hole.diameter))
    except FitError as exc:
        return [*problems, f"hole {hole.id}: {exc}"]
    if hole.fit is None:
        problems.append(f"hole {hole.id} carries no fit, and the table gives {wanted.designation}")
    elif hole.fit != wanted:
        problems.append(f"hole {hole.id}'s fit has {_differences(hole.fit, wanted)}")
    return problems


def judge_fits(record: DrawingRecordV2, fits: Path, table: Path = TABLE_FILE) -> Finding:
    """The ``fits`` line for ``record``, with the role's declaration at ``fits``.

    The table's bytes are read once: hashed for the record's sha256, and parsed for the lookup,
    so a table that no longer parses still fails by its sha256.
    """
    try:
        data = table_bytes(table)
    except FitTableError as exc:
        return Finding("fits", "fails", str(exc))
    problems: list[str] = []
    loaded: LoadedTable | None = None
    try:
        loaded = parse_table(data)
    except FitTableError as exc:
        problems.append(str(exc))
    problems += _table_problems(record, data, loaded)
    if not record.holes:
        if problems:
            return Finding("fits", "fails", "; ".join(problems))
        return Finding("fits", "passes", "the drawing has no holes, so no fits")
    try:
        declared = load_part_fits(fits)
    except FitError as exc:
        problems.append(f"the role's declaration of the holes cannot be read: {exc}")
        return Finding("fits", "fails", "; ".join(problems))
    if declared.part != record.part:
        problems.append(f"the drawing is of part {record.part}, and the fits of {declared.part}")
    listed = {hole.id for hole in record.holes}
    problems += [
        f"the role declared hole {held.hole}, and the record has no such hole"
        for held in declared.holes
        if held.hole not in listed
    ]
    if loaded is not None:
        for hole in record.holes:
            problems += _hole_problems(hole, declared, loaded)
    if problems:
        return Finding("fits", "fails", "; ".join(problems))
    fitted = [f"{h.id} {NO_FIT if h.fit is None else h.fit.designation}" for h in record.holes]
    return Finding(
        "fits",
        "passes",
        f"each declared hole's fit is the table's for its tag and size: {', '.join(fitted)}; "
        f"the table's values are {EDITION_LIMIT}",
    )
