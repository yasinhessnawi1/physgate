"""``physgate briefs check``: a brief's form, its sheet, and a design's recorded numbers.

- ``briefs check BRIEF``: the form a brief must have before a run may be started on it.
- with ``--sheet FILE``: that, and what holds the sheet to the brief.
- with ``--values FILE`` too: that, and one answer per criterion from the recorded values.
- ``--confirmed FILE`` names the list of the sheets a person has confirmed. Without it, or where
  the sheet is not in it, the output says that no person has.

It reads the files named, prints, and writes nothing. No path is opened before
:func:`~physgate.concepts.brief.brief_refusal` has judged it by its folders.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from physgate.brief_library.judge import ORDER, ClauseAnswer, CriterionAnswer, judge
from physgate.brief_library.sheet import (
    MAX_FILE_BYTES,
    NOT_STATED,
    LibraryFileError,
    Sheet,
    ValueClause,
    ValueLine,
    load_confirmations,
    load_sheet,
    load_values,
    sheet_notices,
    sheet_problems,
    values_problems,
)
from physgate.briefs.check import MAX_BRIEF_BYTES, brief_problems
from physgate.concepts.brief import brief_refusal

EXIT_SOUND = 0
EXIT_NOT_SOUND = 1
EXIT_USAGE = 2

#: The first line of every table.
STATEMENT = "Compares recorded numbers with written limits. Nothing was built or tested."
WITHIN = (
    "'number within limit' does not mean the criterion is met: a recorded number may rest on an "
    "assumed value."
)
CONFIRMED = "The sheet is confirmed by a person."
NOT_CONFIRMED = "The sheet is not confirmed by a person: a limit in it may be wrong or missing."

DESCRIPTION = (
    "Check a brief, and with --sheet the sheet that holds its limits as data: every criterion is "
    "there, every quote stands in the brief, every number of a criterion is in a quote, and each "
    "limit has the number and the unit the brief prints. With --values, compare the numbers a "
    "finished design recorded with those limits and answer per criterion, worst first: "
    f"{', '.join(ORDER)}. {WITHIN} {STATEMENT} "
    "It cannot see a limit written in words, a wrong direction in the sheet, or a recorded value "
    "nobody typed. A path in a folder named as a tier store's, an evaluation corpus's or a run's "
    "is refused before it is opened; the folders a parameters file names as held out are not "
    "known here. Writes nothing. Exit status: 0 the files are sound, whatever the answers are; "
    "1 a file is refused or not sound; 2 the options do not fit together."
)


def add_parser(subparsers: Any) -> None:  # noqa: ANN401 - argparse's private subparsers type
    """Register ``briefs check``."""
    briefs = subparsers.add_parser(
        "briefs", help="a brief's form, its limits as data, and recorded numbers against them"
    )
    actions = briefs.add_subparsers(dest="briefs_action", required=True)
    check = actions.add_parser(
        "check",
        help="check a brief, its sheet and a design's recorded values (reads only)",
        description=DESCRIPTION,
    )
    check.add_argument("brief", type=Path, help="the brief, a Markdown file")
    check.add_argument("--sheet", type=Path, help="the brief's sheet")
    check.add_argument("--values", type=Path, help="a finished design's recorded values")
    check.add_argument("--confirmed", type=Path, help="the list of sheets a person has confirmed")
    check.add_argument("--json", action="store_true", help="print the same as data")
    check.set_defaults(func=_check)


def _read(path: Path, limit: int, what: str) -> bytes:
    try:
        refusal = brief_refusal(path, [])
        if refusal is not None:
            msg = f"{what} is not opened: {refusal.replace('the brief', 'the file')}"
            raise LibraryFileError(msg)
        if not path.is_file():
            msg = f"{what} is not a file: {path}"
            raise LibraryFileError(msg)
        with path.open("rb") as file:
            data = file.read(limit + 1)
    except OSError as exc:  # a path too long to look up is one too
        msg = f"{what} cannot be read: {exc.strerror}"
        raise LibraryFileError(msg) from None
    if len(data) > limit:
        msg = f"{what} holds more than {limit} bytes"
        raise LibraryFileError(msg)
    return data


def _check(args: argparse.Namespace) -> int:
    if args.sheet is None and (args.values is not None or args.confirmed is not None):
        print("--values and --confirmed need --sheet", file=sys.stderr)
        return EXIT_USAGE
    try:
        found, lines = _checked(args)
    except LibraryFileError as exc:
        found, lines = {"problems": [str(exc)]}, []
    problems = found["problems"]
    if args.json:
        print(json.dumps({"sound": not problems, **found}, ensure_ascii=False, indent=1))
    else:
        for line in lines or [f"refused: {problem}" for problem in problems]:
            print(line)
    return EXIT_NOT_SOUND if problems else EXIT_SOUND


def _checked(args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    """What was found, as data and as the lines printed; no lines where a file is not sound."""
    brief = _read(args.brief, MAX_BRIEF_BYTES, "the brief")
    if args.sheet is None:
        try:
            problems = brief_problems(brief.decode("utf-8"))
        except UnicodeDecodeError:
            problems = ("the brief is not UTF-8 text",)
        return {"problems": list(problems)}, (
            [] if problems else ["The brief has the form a run may be started on."]
        )

    data = _read(args.sheet, MAX_FILE_BYTES, "the sheet")
    sheet, digest = load_sheet(data), hashlib.sha256(data).hexdigest()
    confirmed = False
    if args.confirmed is not None:
        listed = load_confirmations(_read(args.confirmed, MAX_FILE_BYTES, "the confirmations"))
        confirmed = any(one.sheet_sha256 == digest for one in listed.confirmed)
    said = CONFIRMED if confirmed else NOT_CONFIRMED
    problems = sheet_problems(sheet, brief)
    if problems:
        return {"problems": list(problems)}, []
    notices = sheet_notices(sheet, brief)
    found: dict[str, Any] = {
        "problems": [],
        "sheet": sheet.id,
        "sheet_sha256": digest,
        "confirmed_by_a_person": confirmed,
        "notices": list(notices),
    }
    noticed = [f"notice: {notice}" for notice in notices]
    if args.values is None:
        held = f"The sheet {sheet.id} holds to the brief: {len(sheet.criteria)} criteria, "
        counted = f"{len(sheet.value_clauses())} limits a recorded number can answer."
        return found, [said, held + counted, *noticed]

    values = load_values(_read(args.values, MAX_FILE_BYTES, "the values file"))
    problems = values_problems(values, sheet, digest)
    if problems:
        return {"problems": list(problems)}, []
    answers = judge(sheet, values)
    found |= {
        "statement": f"{STATEMENT} {WITHIN}",
        "design": values.design,
        "criteria": [_as_data(one) for one in answers],
    }
    return found, [
        STATEMENT,
        said,
        WITHIN,
        f"Design: {values.design}",
        _summary(answers),
        *_table(sheet, answers),
        *noticed,
    ]


def _as_data(answer: CriterionAnswer) -> dict[str, Any]:
    data = dataclasses.asdict(answer)
    for clause in data["clauses"]:
        for instance in clause["instances"]:
            instance["lines"] = [
                line.model_dump(by_alias=True, exclude_none=True) for line in instance["lines"]
            ]
    return data


def _summary(answers: tuple[CriterionAnswer, ...]) -> str:
    counts = Counter(one.answer for one in answers)
    best = ORDER[-1]
    assumed = sum(one.assumed for one in answers if one.answer == best)
    said = ", ".join(f"{counts[one]} {one}" for one in ORDER)
    return f"{len(answers)} criteria: {said} ({assumed} of these on an assumed value)"


def _table(sheet: Sheet, answers: tuple[CriterionAnswer, ...]) -> list[str]:
    lines = []
    for one in sorted(answers, key=lambda answer: ORDER.index(answer.answer)):
        lines += ["", f"criterion {one.number}: {_answer(one.answer, one.assumed)}"]
        for clause, answered in zip(sheet.criteria[one.number].clauses, one.clauses, strict=True):
            if isinstance(clause, ValueClause):
                lines += _value_rows(clause, answered)
            else:
                lines.append(f"  {clause.id} needs a {clause.shown_by}: {clause.what}")
    return lines


def _answer(answer: str, assumed: bool) -> str:
    return f"{answer}, on an assumed value" if assumed else answer


def _quantity(value: float | int, unit: str) -> str:
    return f"{value} (no unit)" if unit == "1" else f"{value} {unit}"


def _value_rows(clause: ValueClause, answered: ClauseAnswer) -> list[str]:
    limit = clause.limit
    said = f"{limit.op} {_quantity(limit.value, limit.unit)}"
    if limit.tolerance is not None:
        said += f" ± {_quantity(limit.tolerance.value, limit.tolerance.unit)}"
    rows = [f"  {clause.id} {clause.quantity}, limit {said}"]
    for one in answered.instances:
        name = "" if one.name is None else f"{one.name}: "
        rows.append(f"    {name}{_answer(one.answer, one.assumed)}")
        rows += [f"      {_line(line)}" for line in one.lines] or ["      no recorded value"]
    return rows


def _line(line: ValueLine) -> str:
    parts = [_quantity(line.value, line.unit), line.basis]
    if line.assumed:
        parts.append("rests on an assumed value")
    if line.for_ == NOT_STATED:
        parts.append("the record does not say which one it is for")
    if line.same_for_each_because is not None:
        parts.append(f"same for each: {line.same_for_each_because}")
    if line.case is not None:
        parts.append(f"case: {line.case}")
    return "; ".join([*parts, line.record])
