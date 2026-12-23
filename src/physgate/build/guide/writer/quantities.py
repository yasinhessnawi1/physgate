"""A figure of the run, read by code at the place an AI points at: its name, its value, its unit.

An AI never writes a figure. It says where one stands, and what the run itself calls it there. Two
kinds of place are read, because in both the name, the value and the unit are bound together by the
way the file is written, and not by what a sentence seems to say:

- a constant, ``WHEEL_RADIUS_MM = 35.0``, whose own name ends in its unit;
- a cell of a table, by its row's name and its column's, where the head or the cell has the unit.

A figure in a sentence is not read: nothing but a reader's guess says what it is about. Only
lengths, angles, weights, forces and speeds are read. What a guide says of volts, amperes and heat
comes from the wiring list and the table of warnings.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field

from physgate.build.guide.schema import Figure
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.literals import Literals
from physgate.build.guide.writer.words import WORDS
from physgate.build.guide.writer.work import Sources, WorkError

#: Each unit as a file may write it, in small letters, and as the guide does.
UNITS = {
    "mm": "mm", "cm": "cm", "m": "m", "um": "um", "deg": "deg", "°": "deg", "g": "g", "kg": "kg",
    "n": "N", "nm": "Nm", "n·m": "Nm", "n*m": "Nm", "mnm": "mNm", "mn·m": "mNm", "mn*m": "mNm",
    "m/s": "m/s", "mm/s": "mm/s", "%": "%",
}  # fmt: skip
_NUMBER = r"[-+]?\d+(?:\.\d+)?"
_CELL = re.compile(rf"({_NUMBER})(?:\s?([A-Za-z°%·*/]+))?")
#: A constant of a program's source, alone on its line but for a remark.
_CONSTANT = re.compile(
    rf"\s*(?:#define\s+(?P<defined>\w+)\s+|(?:[A-Za-z_][\w:]*\s+)*(?P<given>\w+)\s*=\s*)"
    rf"(?P<value>{_NUMBER})f?\s*;?\s*(?://.*)?"
)
_RULE = re.compile(r"\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*(?::?-{2,}:?\s*)?")


class Reading(_Held):
    """Where a figure of the run stands, and what the run calls it there."""

    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    file: str
    line: Annotated[int, Field(ge=1)]
    #: The constant's name, or what the first cell of the table's row says.
    name: str
    #: The column's head as the table has it; none for a constant.
    column: str | None = None


@dataclass(frozen=True)
class Quantity:
    """A figure as the run has it."""

    label: str
    value: Figure
    file: str

    @property
    def said(self) -> str:
        """The figure in a sentence, with the run's own name for it, so a wrong one is seen."""
        return f"{self.value.value:g} {self.value.unit} ({self.label[0].lower()}{self.label[1:]})"


class ReadingError(ValueError):
    """The place does not hold the figure under that name: why. It may quote the answer."""


def _unit_of(name: str) -> tuple[str, str | None]:
    """What of a name is not its unit, and its unit, where it ends in one."""
    found = re.fullmatch(r"(.+?)(?:[\s_,]+|(?=[\[(]))([\[(]?)([A-Za-z°%·*/]+)[\])]?\s*", name)
    unit = None if found is None else UNITS.get(found[3].lower())
    if found is None or unit is None:
        return name, None
    if len(found[3]) == 1 and found[3] not in ("g", "m", "°", "%") and not found[2]:
        # A name may end in N for a number of things, and in M or G for anything.
        return name, None
    return found[1], unit


def _label(*names: str) -> str:
    """The run's own name for the figure in plain words, held to the words a guide may use."""
    said = " ".join(one for one in re.split(r"[\s_]+", " ".join(names).strip(" `*")) if one)
    words = re.findall(r"[A-Za-z]+", said.lower())
    if not words or re.fullmatch(r"[A-Za-z -]+", said) is None or not set(words) <= WORDS:
        msg = f"the run's name for it, {said[:80]}, is not in plain words the guide may show"
        raise ReadingError(msg)
    return said[0].upper() + said[1:].lower()


def _cells(line: str) -> list[str]:
    return [one.strip().strip("`*") for one in line.strip().strip("|").split("|")]


def _table(lines: list[str], at: int, name: str) -> tuple[list[str], list[str], list[list[str]]]:
    """The head of the table line ``at`` is a row of, that row, and all its rows."""
    if name.endswith((".tsv", ".csv")):
        split = "\t" if name.endswith(".tsv") else ","
        rows = [next(csv.reader([one], delimiter=split), []) for one in lines]
        if at == 0:
            msg = "that line is the head of the table"
            raise ReadingError(msg)
        return rows[0], rows[at], rows[1:]
    top = at
    while top > 0 and "|" in lines[top - 1]:
        top -= 1
    end = at
    while end + 1 < len(lines) and "|" in lines[end + 1]:
        end += 1
    if "|" not in lines[at] or at < top + 2 or _RULE.fullmatch(lines[top + 1]) is None:
        msg = "that line is no constant and no row of a table"
        raise ReadingError(msg)
    rows = [_cells(one) for one in lines[top + 2 : end + 1]]
    return _cells(lines[top]), _cells(lines[at]), rows


def _constant(sources: Sources, one: Reading) -> str:
    """The number the constant ``one`` names has on that line, and nowhere else another."""
    if one.file.endswith(".py"):
        try:
            stated = Literals(sources.work.read(one.file), one.file, sources.work).value(one.name)
        except WorkError as exc:
            raise ReadingError(str(exc)) from None
        number = None if stated is None or stated.line != one.line else stated.value
        if isinstance(number, int | float) and not isinstance(number, bool):
            return repr(number)
    else:
        given = [
            (at + 1, found["value"])
            for at, line in enumerate(sources.lines(one.file))
            if (found := _CONSTANT.fullmatch(line)) is not None
            and one.name == (found["defined"] or found["given"])
        ]
        if len(given) == 1 and given[0][0] == one.line:
            return given[0][1]
    msg = f"line {one.line} of {one.file} does not state the one number of {one.name}"
    raise ReadingError(msg)


def quantity(sources: Sources, one: Reading) -> Quantity:
    """The figure ``one`` points at.

    Raises:
        ReadingError: the line does not hold one figure, in a unit that is read, under that name.
    """
    lines = sources.lines(one.file)
    if one.line > len(lines):
        msg = f"the run has no line {one.line} of {one.file}"
        raise ReadingError(msg)
    at = one.line - 1
    if one.column is None:
        value, own = _constant(sources, one), None
        bare, unit = _unit_of(one.name)
        label = _label(bare)
    else:
        head, row, rows = _table(lines, at, one.file)
        if not row or row[0] != one.name or head.count(one.column) != 1 or len(row) != len(head):
            msg = f"line {one.line} of {one.file} is no row {one.name} with a column {one.column}"
            raise ReadingError(msg)
        if sum(bool(other) and other[0] == one.name for other in rows) != 1:
            msg = f"the table in {one.file} has more than one row {one.name}"
            raise ReadingError(msg)
        found = _CELL.fullmatch(row[head.index(one.column)].strip())
        if found is None:
            msg = f"the column {one.column} of that row is not one figure"
            raise ReadingError(msg)
        value, own = found[1], found[2]
        bare, unit = _unit_of(one.column)
        label = _label(one.name, bare)
    if own is not None:
        read = UNITS.get(own.lower())
        if read is None or unit not in (None, read):
            msg = f"the unit there, {own}, is not one a guide reads, or not the one of its name"
            raise ReadingError(msg)
        unit = read
    if unit is None:
        msg = f"nothing there gives the unit of {one.name}: neither its name, its column nor itself"
        raise ReadingError(msg)
    return Quantity(label, Figure(value=float(value), unit=unit), one.file)
