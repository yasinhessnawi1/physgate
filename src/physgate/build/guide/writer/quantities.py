"""A figure of the run, read by code at the place an AI points at: its value and its unit.

An AI never writes a figure. It says where one stands, and which of a closed list of plain names
it is: a run calls its figures ``com_height`` or ``model_wheel_track``, and no reader should have
to. Each name has the units it may have and the words the run's own name must hold, so a true
figure under a wrong name is not shown.

Two kinds of place are read, because in both the name, the value and the unit are bound together
by the way the file is written, and not by what a sentence seems to say:

- a constant, ``WHEEL_RADIUS_MM = 35.0``, whose own name ends in its unit;
- a cell of a table, by its row's name and its column's, where the head or the cell has the unit.

A figure in a sentence is not read: nothing but a reader's guess says what it is about.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Mapping
from dataclasses import dataclass

from physgate.build.guide.schema import Figure
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.literals import Literals
from physgate.build.guide.writer.work import Sources, WorkError

#: Each unit as a file may write it, in small letters, and as the guide does.
UNITS = {
    "mm": "mm", "cm": "cm", "m": "m", "um": "um", "deg": "deg", "°": "deg", "g": "g", "kg": "kg",
    "n": "N", "nm": "Nm", "n·m": "Nm", "n*m": "Nm", "mnm": "mNm", "mn·m": "mNm", "mn*m": "mNm",
    "m/s": "m/s", "mm/s": "mm/s", "%": "%", "v": "V", "a": "A", "s": "s", "min": "min", "h": "h",
    "deg/s": "deg/s", "°/s": "deg/s", "rad/s": "rad/s", "rpm": "rpm",
}  # fmt: skip
_NUMBER = r"[-+]?\d+(?:\.\d+)?"
_CELL = re.compile(rf"({_NUMBER})(?:\s?([A-Za-z°%·*/]+))?")
#: A constant of a program's source, alone on its line but for a remark.
_CONSTANT = re.compile(
    rf"\s*(?:#define\s+(?P<defined>\w+)\s+|(?:[A-Za-z_][\w:]*\s+)*(?P<given>\w+)\s*=\s*)"
    rf"(?P<value>{_NUMBER})f?\s*;?\s*(?://.*)?"
)
_RULE = re.compile(r"\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*(?::?-{2,}:?\s*)?")


@dataclass(frozen=True)
class Known:
    """What a figure of one plain name may be."""

    units: frozenset[str]
    #: What the run's own name for it must hold, its words parted by spaces.
    says: re.Pattern[str]


def _known(units: str, says: str) -> Known:
    return Known(frozenset(units.split()), re.compile(says))


_LONG, _TURN = "mm cm m", "deg/s rad/s rpm"
#: What the run's own name may hold besides, where a figure is of the whole robot.
_WHOLE = r"(?:model |plant |total |overall |robot |build |whole |all up |assembled )"
#: The figures a guide lists, by the names it lists them under.
FIGURES: Mapping[str, Known] = {
    "wheel radius": _known(_LONG, r"\b(?:wheel|tyre|tire)\b.*\bradius\b"),
    "wheel diameter": _known(_LONG, r"\b(?:wheel|tyre|tire)\b.*\b(?:diameter|dia)\b"),
    "distance between the wheels": _known(
        _LONG, r"\btrack\b|\bwheel ?base\b|\bwheels?\b.*\b(?:distance|spacing|separation)\b"
    ),
    "height of the centre of mass": _known(
        _LONG, r"\b(?:com|cog|cent(?:re|er) of (?:mass|gravity))\b.*\bheight\b"
               r"|\bheight\b.*\b(?:com|cog|cent(?:re|er) of (?:mass|gravity))\b"
    ),
    "mass": _known("g kg", rf"^{_WHOLE}+(?:mass|weight)\b"),
    "length": _known(_LONG, rf"^{_WHOLE}+length\b"),
    "width": _known(_LONG, rf"^{_WHOLE}+width\b"),
    "height": _known(_LONG, rf"^{_WHOLE}+height\b"),
    "clearance to the ground": _known(
        _LONG, r"\b(?:ground|floor)\b.*\bclearance\b|\bclearance\b.*\b(?:ground|floor)\b"
    ),
    "battery voltage": _known(
        "V", r"\b(?:battery|pack)\b.*\b(?:voltage|nominal)\b|\bvoltage\b.*\b(?:battery|pack)\b"
    ),
    "running time": _known("s min h", r"\b(?:run(?:ning)? ?time|endurance|battery life)\b"),
    "top speed": _known("m/s mm/s", r"\b(?:top|max|maximum)\b.*\b(?:speed|velocity)\b"
                                    r"|\b(?:speed|velocity)\b.*\b(?:max|maximum)\b"),
    "turning angle": _known("deg", r"\b(?:pan|yaw)\b.*\b(?:range|travel|angle|span)\b"),
    "tilting angle": _known("deg", r"\b(?:tilt|pitch)\b.*\b(?:range|travel|angle|span)\b"),
    "turning speed": _known(_TURN, r"\b(?:pan|yaw)\b.*\b(?:speed|rate|velocity)\b"),
    "tilting speed": _known(_TURN, r"\b(?:tilt|pitch)\b.*\b(?:speed|rate|velocity)\b"),
    "load it carries": _known("g kg", r"\b(?:payload|load|carried)\b"),
}  # fmt: skip
#: And the settings of a printer.
SETTINGS: Mapping[str, Known] = {
    "layer height": _known("mm um", r"\blayers?\b"),
    "nozzle diameter": _known("mm", r"\bnozzle\b"),
    "infill": _known("%", r"\binfill\b"),
    "printing speed": _known("mm/s", r"\bprint(?:ing)?\b.*\bspeed\b|\bspeed\b.*\bprint"),
}
#: What a figure is not, that only says something about it.
_ABOUT_IT = re.compile(
    r"\b(?:error|tol|tolerance|margin|limit|change|delta|reserve|uncertainty|band|sigma|step"
    r"|resolution|spread|trip|cut ?off|low|min|minimum|loss|drop|budget)\b"
)
_TIMES = re.compile(r"\s*(?:\([x×]\s?\d+\)|\(\d+\s?[x×]\)|[x×]\s?\d+)$")


class Reading(_Held):
    """Which figure an AI means, where it stands, and what the run calls it there."""

    #: One of the plain names. It is a free word to the form, so that a name that is not on the
    #: list costs this figure and not the whole answer.
    what: str
    file: str
    line: int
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


class ReadingError(ValueError):
    """The place does not hold the figure under that name: why. It may quote the answer."""


#: The units of one letter that end the name of a constant in capitals.
_LAST_LETTERS = frozenset("VGA")


def _unit_of(name: str, *, constant: bool = False) -> tuple[str, str | None]:
    """What of a name is not its unit, and its unit, where it ends in one."""
    found = re.fullmatch(r"(.+?)(?:[\s_,]+|(?=[\[(]))([\[(]?)([A-Za-z°%·*/]+)[\])]?\s*", name)
    unit = None if found is None else UNITS.get(found[3].lower())
    if found is None or unit is None:
        return name, None
    of_constant = constant and found[3] in _LAST_LETTERS and name.endswith(f"_{found[3]}")
    if len(found[3]) == 1 and found[3] not in ("g", "m", "°", "%") and not found[2]:
        # A name may end in N for a number of things, and in M or G for anything. The name of a
        # constant is written with its unit last: MASS_G, SUPPLY_V.
        return (found[1], unit) if of_constant else (name, None)
    return found[1], unit


def _words(name: str) -> str:
    """The words of a name as a program or a table writes it: "model_wheel_track" has three."""
    parted = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return " ".join(re.split(r"[^A-Za-z0-9%]+", parted)).strip().lower()


def _bare(name: str) -> str:
    """What the first cell of a row says, without its marks and without how many there are."""
    said = " ".join(name.replace("`", "").replace("*", "").split())
    return _TIMES.sub("", said)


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


def _title(lines: list[str], at: int) -> str:
    """What the heading over the table that line ``at`` is a row of calls it, up to a bracket.

    Each word is without the s of several: a table of clearances gives a clearance in each row.
    """
    above = next((one for one in reversed(lines[:at]) if re.match(r"\s*#{1,6}\s", one)), "")
    words = _words(above.partition("(")[0]).split()
    return " ".join(re.sub(r"(?<=\w{3})(?<!s)s$", "", one) for one in words)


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


def quantity(sources: Sources, one: Reading, known: Mapping[str, Known] = FIGURES) -> Quantity:
    """The figure ``one`` points at.

    Raises:
        ReadingError: the line does not hold one figure under that name, or ``what`` is none of
            the names in ``known``, or one the figure's unit or the run's own name does not fit.
    """
    what = known.get(one.what)
    if what is None:
        msg = f"{one.what[:80]} is not on the list of names"
        raise ReadingError(msg)
    lines = sources.lines(one.file)
    if not 1 <= one.line <= len(lines):
        msg = f"the run has no line {one.line} of {one.file}"
        raise ReadingError(msg)
    at = one.line - 1
    if one.column is None:
        value, own = _constant(sources, one), None
        bare, unit = _unit_of(one.name, constant=True)
        called = _words(bare)
    else:
        head, row, rows = _table(lines, at, one.file)
        name, heads = _bare(one.name), [_bare(cell) for cell in head]
        column = _bare(one.column)
        if (
            not name
            or not row
            or _bare(row[0]) != name
            or heads.count(column) != 1
            or len(row) != len(head)
        ):
            msg = f"line {one.line} of {one.file} is no row {one.name} with a column {one.column}"
            raise ReadingError(msg)
        if sum(bool(other) and _bare(other[0]) == name for other in rows) != 1:
            msg = f"the table in {one.file} has more than one row {one.name}"
            raise ReadingError(msg)
        found = _CELL.fullmatch(row[heads.index(column)].strip())
        if found is None:
            msg = f"the column {one.column} of that row is not one figure"
            raise ReadingError(msg)
        value, own = found[1], found[2]
        bare, unit = _unit_of(column)
        # A row of one part and a column "mass" is that part's mass, so the row's name comes first.
        called = f"{_words(name)} {_words(bare)}"
        if one.file.endswith(".md") and what.says.search(called) is None:
            # "ground, upright" in a table of clearances is the clearance to the ground. The title
            # comes last, and alone it names nothing: else each row of the table would be it.
            title = _title(lines, at)
            if what.says.search(title) is None:
                called = f"{called} {title}"
    if own is not None:
        read = UNITS.get(own.lower())
        if read is None or unit not in (None, read):
            msg = f"the unit there, {own}, is not one a guide reads, or not the one of its name"
            raise ReadingError(msg)
        unit = read
    if unit is None:
        msg = f"nothing there gives the unit of {one.name}: neither its name, its column nor itself"
        raise ReadingError(msg)
    if unit not in what.units:
        msg = f"{one.what} is given in {', '.join(sorted(what.units))}, and not in {unit}"
        raise ReadingError(msg)
    if what.says.search(called) is None or _ABOUT_IT.search(called) is not None:
        msg = f"what the run calls {called[:80]} there does not say that it is the {one.what}"
        raise ReadingError(msg)
    return Quantity(
        one.what[0].upper() + one.what[1:], Figure(value=float(value), unit=unit), one.file
    )
