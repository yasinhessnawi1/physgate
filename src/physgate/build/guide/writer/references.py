"""References to the run's records: what a reader who understands the files says of them.

A reader says where a fact stands: which file, which list, which columns, which name. It never
says a number. The numbers are read here, at the reference.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from physgate.build.guide.schema import Drawing, SafetyCategory
from physgate.build.guide.solids import Vec
from physgate.build.guide.warnings import PICTURED
from physgate.build.guide.writer import safety
from physgate.build.guide.writer.catalogue import InRun, Size
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.literals import Literals
from physgate.build.guide.writer.work import Work, WorkError

Column = str | int
Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class Listed(_Held):
    """A list of the run: a table by its columns' names, or a list a Python file writes out."""

    file: str
    #: The list's name in a Python file; none for a table.
    name: str | None = None
    #: The column that says what each row is.
    label: Column


class Poses(Listed):
    """The list of the made pieces in their places."""

    #: The column that names the made piece, or gives the digest of its shape.
    piece: Column
    #: One column of three numbers, or three; none where every piece is made in its place.
    position: tuple[Column, ...] = ()
    #: The column of three turns in degrees; none where nothing is turned.
    turn: Column | None = None


class Centres(Listed):
    """A list of parts by their middles."""

    centre: Annotated[tuple[Column, ...], Field(min_length=1)]
    #: The column of the three sizes, where there is one.
    size: Column | None = None
    #: Whether the point is the centre of mass, and not the middle of the box round the part.
    mass: bool = False


class InRows(_Held):
    """Rows of one list, by the name they all carry."""

    kind: Literal["rows"] = "rows"
    of: str
    named: str


class InAssembly(_Held):
    """Solids of the assembly's own file, counted from 0 in its order."""

    kind: Literal["solids"] = "solids"
    numbers: Annotated[tuple[int, ...], Field(min_length=1)]


class Described(_Held):
    """A part without a part number: its drawing, to sizes the run's own files state."""

    #: What it is, in the words a guide may use. Without one, or with others, the program names it
    #: by its drawing.
    name: str | None = None
    role: Literal["bought", "fastener"]
    category: SafetyCategory
    drawing: Drawing
    sizes: dict[str, Size]

    @model_validator(mode="after")
    def _read(self) -> Described:
        if any(not isinstance(one.source, InRun) for one in self.sizes.values()):
            msg = "a size of a part without a number is read from the run's files"
            raise ValueError(msg)
        return self

    @property
    def judged(self) -> SafetyCategory:
        """What it is to the table of warnings: the reader may raise what is judged, never lower it.

        Its name is judged as a record's is, and its picture may say more than its name.
        """
        said = safety.judge(self.name or "", {}).category
        held = (self.category, said, PICTURED.get(self.drawing))
        return safety.worst(one for one in held if one is not None) or self.category


class Quote(_Held):
    """Words of the run, by the line they start on: shown as they stand, and only if they do."""

    file: str
    line: Annotated[int, Field(ge=1)]
    text: Annotated[str, Field(min_length=12, max_length=300)]


class Bought(_Held):
    """A bought part or a fastener: which one, and where the run says it stands.

    How many there are is no word of the reader's. It is counted from the run's own records, and
    a reference that does not go together with them is refused.
    """

    id: Name
    #: Its part number on the shopping list, or what it is.
    part: str | Described
    at: Annotated[InRows | InAssembly, Field(discriminator="kind")] | None = None
    #: Where the run itself says that the part goes on more than one way round. Without it, a part
    #: whose neighbours let it stand in two ways has no place.
    either: Quote | None = None


class References(_Held):
    """Everything a reader of the run's files says about places."""

    poses: tuple[Poses, ...] = ()
    centres: dict[str, Centres] = {}
    #: The list that gives the made pieces' centres of mass, for holding their poses to.
    weighed: str | None = None
    #: The one file that holds the whole assembly.
    assembly: str | None = None
    bought: tuple[Bought, ...] = ()
    #: Which part without a position holds which: made pieces and parts by id, to that part's id.
    held_by: dict[str, Name] = {}

    @model_validator(mode="after")
    def _one_of_each(self) -> References:
        if len({one.id for one in self.bought}) != len(self.bought):
            msg = "each bought part has an id of its own"
            raise ValueError(msg)
        return self


class PlaceError(ValueError):
    """A reference does not hold: why, in words a reader can act on."""


def quoted(work: Work, quote: Quote) -> str:
    """The words of ``quote``, once they are found where it says.

    Raises:
        PlaceError: the file does not say them on that line.
    """
    try:
        lines = work.read(quote.file).decode("utf-8").splitlines()
    except (WorkError, UnicodeDecodeError):
        msg = f"{quote.file} is no text of the run"
        raise PlaceError(msg) from None
    # A sentence may go over the end of a line.
    said = " ".join(" ".join(lines[quote.line - 1 : quote.line + 4]).split())
    wanted = " ".join(quote.text.split())
    first = " ".join(" ".join(lines[quote.line - 1 : quote.line]).split())
    at = said.find(wanted)
    if not 0 <= at < max(len(first), 1):
        msg = f"line {quote.line} of {quote.file} does not say: {quote.text}"
        raise PlaceError(msg)
    return wanted


#: A sentence that settles that a part may go on more than one way round.
_EITHER_WAY = re.compile(
    r"\b(?:either way (?:round |up )?is (?:fine|right)|does not matter which way (?:round|up)"
    r"|(?:fits?|goes|sits|stands|may go|can go|may sit|can sit|may stand|can stand|may be fitted"
    r"|can be fitted|may be mounted|can be mounted)(?: on| in| there)?"
    r" (?:either way|both ways|any way)(?: round| up)?)\b",
    re.IGNORECASE,
)
#: Words that leave open, or take back, what the rest of the sentence says.
_OPEN_STILL = re.compile(
    r"\b(?:but|must|should|not|no|never|unless|before|until|unknown|unclear|unsure|whether|if|"
    r"found|find|open|check\w*|maybe|perhaps|however|except|only|cannot|assum\w+|tbd|todo|though|"
    r"although|yet|which|decide\w*)\b|\?",
    re.IGNORECASE,
)


def _sentence(work: Work, quote: Quote) -> str:
    """The whole sentence of the run that ``quote`` is taken from, up to where the text breaks."""
    lines = work.read(quote.file).decode("utf-8").splitlines()

    def breaks(line: str) -> bool:
        return not line.strip() or line.lstrip()[:1] in "#|"

    first = last = quote.line - 1
    while first > 0 and not breaks(lines[first]) and not breaks(lines[first - 1]):
        first -= 1
    while last + 1 < len(lines) and not breaks(lines[last]) and not breaks(lines[last + 1]):
        last += 1
    before = len(" ".join(" ".join(lines[first : quote.line - 1]).split()))
    text = " ".join(" ".join(lines[first : last + 1]).split())
    wanted = " ".join(quote.text.split())
    at = text.find(wanted, max(before - 1, 0))
    ends = [0, *(one.end() for one in re.finditer(r"[.!?](?=\s|$)", text)), len(text)]
    low = max(one for one in ends if one <= max(at, 0))
    high = min(one for one in ends if one >= at + len(wanted.rstrip(".!? ")))
    return text[low:high].strip()


def either_way(work: Work, quote: Quote, names: Sequence[str]) -> bool:
    """Whether the run settles that a part goes on either way round.

    A quote alone settles nothing: the whole sentence it stands in is read. It must name the part,
    by its number or by two words of its name, say that either way is right, and leave nothing open.

    Raises:
        PlaceError: the file does not say the quoted words on that line.
    """
    quoted(work, quote)
    said = _sentence(work, quote)
    claim = _EITHER_WAY.search(said)
    if claim is None or _OPEN_STILL.search(said.replace(claim[0], " ")) is not None:
        return False
    name, number = names[0], names[1]
    if number and re.search(rf"(?<!\w){re.escape(number)}(?!\w)", said):
        return True
    words = set(re.findall(r"[a-z0-9]{3,}", name.partition(",")[0].lower()))
    there = words & set(re.findall(r"[a-z0-9]{3,}", said.lower()))
    return bool(there) and len(there) >= min(2, len(words))


# -- reading a list ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Row:
    """One row of a list: its cells, by column, and where it is."""

    cells: Mapping[Column, object]
    file: str
    line: int


def _cell(text: str) -> object:
    try:
        held: object = json.loads(text)
    except (ValueError, RecursionError):
        return text
    return tuple(held) if isinstance(held, list) else held


def _table(work: Work, name: str) -> list[Row]:
    try:
        text = work.read(name).decode("utf-8")
        split = "\t" if name.endswith(".tsv") else ","
        table = csv.reader(io.StringIO(text), delimiter=split, strict=True)
        header = next(table)
        rows: list[Row] = []
        for row in table:
            # A short row leaves its last columns out: it says nothing there.
            cells: dict[Column, object] = {}
            cells.update(zip(header, map(_cell, row), strict=False))
            rows.append(Row(cells, name, table.line_num))
    except (UnicodeDecodeError, csv.Error, StopIteration):
        msg = f"the file {name} is no table"
        raise PlaceError(msg) from None
    return rows


def rows_of(work: Work, listed: Listed) -> list[Row]:
    """The rows of a list of the run.

    Raises:
        PlaceError: there is no such list, or it is not one the file writes out.
    """
    try:
        if listed.name is None:
            return _table(work, listed.file)
        read = Literals(work.read(listed.file), listed.file, work)
    except WorkError as exc:
        raise PlaceError(str(exc)) from None
    if read.changed(listed.name):
        msg = f"{listed.file} changes {listed.name} after it writes it out, so it is not read"
        raise PlaceError(msg)
    rows: list[Row] = []
    for one in read.rows(listed.name):
        cells: Mapping[Column, object]
        if isinstance(one.value, tuple):
            cells = dict(enumerate(one.value))
        elif isinstance(one.value, dict):
            cells = one.value
        else:
            continue
        rows.append(Row(cells, listed.file, one.line))
    if not rows:
        msg = f"{listed.file} writes out no list {listed.name}"
        raise PlaceError(msg)
    return rows


#: The largest number each kind of three may hold, as the guide's own layout takes it.
_MOST: Mapping[str, float] = {"position": 5000, "centre": 5000, "size": 5000, "turn": 360}


@contextmanager
def held() -> Iterator[None]:
    """The one gate for what is read of a run: what no guide can hold does not hold.

    A run's file may state any number. One that is too large, or that breaks a rule of the
    guide's layout, is a reference that does not hold, with its reason, and never a crash.

    Raises:
        PlaceError: something in it does not hold.
    """
    try:
        yield
    except (PlaceError, WorkError):
        raise
    except ValidationError as exc:
        error = exc.errors()[0]
        at = ".".join(str(one) for one in error["loc"])
        msg = f"the run states a value no guide can hold: {at}: {error['msg']}"
        raise PlaceError(msg) from None
    except (ArithmeticError, RecursionError, LookupError, ValueError) as exc:
        msg = f"the run states a value no guide can hold ({type(exc).__name__}: {exc})"
        raise PlaceError(msg[:300]) from None


def _number(value: object, most: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    # Compared as it is: a whole number may be too long to be made a decimal one.
    return float(value) if -most <= value <= most else None


def three(row: Row, columns: Sequence[Column], what: str) -> Vec:
    """The three numbers a row gives in one column or three.

    Raises:
        PlaceError: it gives no such numbers.
    """
    found: object = tuple(row.cells.get(one) for one in columns)
    if len(columns) == 1:
        found = row.cells.get(columns[0])
    most = _MOST[what]
    numbers = [_number(one, most) for one in found] if isinstance(found, tuple) else []
    if what == "size" and any(one is not None and one <= 0 for one in numbers):
        msg = f"line {row.line} of {row.file} gives a size that is none"
        raise PlaceError(msg)
    if len(numbers) != 3 or None in numbers:
        msg = f"line {row.line} of {row.file} gives no {what} of three numbers up to {most:g}"
        raise PlaceError(msg)
    x, y, z = (0.0 if one is None else one for one in numbers)
    return x, y, z
