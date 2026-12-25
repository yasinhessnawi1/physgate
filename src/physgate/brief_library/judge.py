"""Recorded numbers compared with written limits: one answer per criterion, on data alone.

The answers, worst first (:data:`ORDER`):

- **not met**: a recorded value fails its limit and none passes;
- **records disagree**: one passes and one fails. Neither is dropped, whatever condition it is
  recorded for: which one counts is for a person to say;
- **not shown**: nothing fails, and no value names this one of the clause's set, or the clause is
  one a tool, a simulation or a reader shows;
- **given**: every value that names it passes, and each only repeats the brief's own number;
- **number within limit**: every value passes, and one that names it is the design's own.

A value whose record does not say which of the set it is for counts for every one of them, so it
can show a fault, and it never earns more than "not shown". A clause takes the worst answer of
its instances, a criterion the worst of its clauses.

The best answer is not "met". A recorded number may rest on an assumed value, and nothing here
was built or tested. Comparison is exact, in fractions.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, get_args

from physgate.brief_library.sheet import (
    NOT_STATED,
    LibraryFileError,
    OtherClause,
    Sheet,
    ValueClause,
    ValueLine,
    Values,
    in_root_units,
    line_problems,
)

Answer = Literal["not met", "records disagree", "not shown", "given", "number within limit"]
#: Every answer, worst first.
ORDER: tuple[Answer, ...] = get_args(Answer)


@dataclass(frozen=True)
class InstanceAnswer:
    """The answer for one of a clause's set, or for a clause judged once (``name`` is ``None``).

    ``assumed`` is whether any value it was judged by rests on an assumed one.
    """

    name: str | None
    answer: Answer
    assumed: bool
    lines: tuple[ValueLine, ...]


@dataclass(frozen=True)
class ClauseAnswer:
    """The answer for one part of a criterion; no instance where code does not judge it."""

    id: str
    answer: Answer
    assumed: bool
    instances: tuple[InstanceAnswer, ...]


@dataclass(frozen=True)
class CriterionAnswer:
    """The answer for one criterion of the brief."""

    number: str
    answer: Answer
    assumed: bool
    clauses: tuple[ClauseAnswer, ...]


def worst(answers: Iterable[Answer]) -> Answer:
    """The answer of ``answers`` that stands first in :data:`ORDER`."""
    return min(answers, key=ORDER.index)


def passes(clause: ValueClause, line: ValueLine) -> bool:
    """Whether the value of ``line`` is inside the limit of ``clause``.

    Raises:
        LibraryFileError: the two are not of one kind of unit.
    """
    limit = clause.limit
    value, unit = in_root_units(line.value, line.unit)
    bound, wanted = in_root_units(limit.value, limit.unit)
    if unit != wanted:
        msg = f"the unit {line.unit!r} is of another kind than {limit.unit!r}"
        raise LibraryFileError(msg)
    if clause.reads == "magnitude":
        value = abs(value)
    if limit.tolerance is not None:
        share, tolerance_unit = in_root_units(limit.tolerance.value, limit.tolerance.unit)
        if limit.tolerance.unit == "percent":
            share *= bound
        elif tolerance_unit != wanted:
            msg = f"the tolerance's unit {limit.tolerance.unit!r} is not {limit.unit!r}'s kind"
            raise LibraryFileError(msg)
        return abs(value - bound) <= share
    if limit.op == "<":
        return value < bound
    if limit.op == "<=":
        return value <= bound
    if limit.op == ">":
        return value > bound
    return value >= bound


def _instance(clause: ValueClause, name: str | None, lines: list[ValueLine]) -> InstanceAnswer:
    named = [one for one in lines if one.for_ != NOT_STATED and (name is None or name in one.for_)]
    judged = tuple(one for one in lines if one in named or one.for_ == NOT_STATED)
    passed = [passes(clause, one) for one in judged]
    answer: Answer
    if not all(passed):
        answer = "records disagree" if any(passed) else "not met"
    elif not named:
        answer = "not shown"
    elif all(one.basis == "given" for one in named):
        answer = "given"
    else:
        answer = "number within limit"
    return InstanceAnswer(name, answer, any(one.assumed for one in judged), judged)


def _clause(sheet: Sheet, clause: ValueClause | OtherClause, values: Values) -> ClauseAnswer:
    if isinstance(clause, OtherClause):
        return ClauseAnswer(clause.id, "not shown", False, ())
    lines = [one for one in values.values if one.clause == clause.id]
    names = (None,) if clause.each is None else sheet.sets[clause.each]
    instances = tuple(_instance(clause, name, lines) for name in names)
    return ClauseAnswer(
        clause.id,
        worst(one.answer for one in instances),
        any(one.assumed for one in instances),
        instances,
    )


def judge(sheet: Sheet, values: Values) -> tuple[CriterionAnswer, ...]:
    """The answer for each criterion of ``sheet``, in its order, from the recorded ``values``.

    Raises:
        LibraryFileError: a line of ``values`` cannot be judged. A line is never passed over: a
            failing value for a misspelt name would otherwise vanish.
    """
    problems = line_problems(values, sheet)
    if problems:
        raise LibraryFileError(problems[0])
    answers = []
    for number, criterion in sheet.criteria.items():
        clauses = tuple(_clause(sheet, clause, values) for clause in criterion.clauses)
        answers.append(
            CriterionAnswer(
                number,
                worst(one.answer for one in clauses),
                any(one.assumed for one in clauses),
                clauses,
            )
        )
    return tuple(answers)
