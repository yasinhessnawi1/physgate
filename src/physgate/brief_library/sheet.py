"""The sheet of a brief, the recorded values of a design, and what holds each to its source.

Every file is data: read once, as strict JSON, up to :data:`MAX_FILE_BYTES`. An unknown field, a
repeated key, a number that is not finite, a boolean where a number goes and a character that is
not shown are each refused.

**What holds a sheet to its brief** (:func:`sheet_problems`), after the brief's own digest and
form:

1. the sheet's criteria are exactly the brief's;
2. every quote stands exactly once in its criterion's statement, never in the source bracket,
   and cuts no number of it in two;
3. every number of the statement lies inside some quote, so a limit is not left out silently, and
   a value clause's quote holds no number but its own limit's and one restatement right after
   it, alone in round brackets (``at least 2 (6 dB)``), so a second limit is not hidden inside
   the quote of the first;
4. a value clause's number and unit are the ones the brief prints. A number that goes on past a
   point or a comma (``.5``, ``1,000``) and a unit that goes on after its first word (``N m``,
   ``rad / s``, ``degrees per second``) are refused, never read in part;
5. a unit is one the gate's bounded reader takes, a tolerance is in its value's kind of unit;
6. clause ids are the criterion's number and a letter, each once, and ``each`` names a set.

**What no code here sees**, and the person who confirms a sheet reads for: a limit written in
words ("five updates"); whether the direction (``op``) and the way a sign is taken (``reads``)
are the ones the sentence means; whether a clause given to a reader, or words named as no limit,
hold a limit a number could show; whether a restatement in brackets equals its limit; what a
count is taken over ("counts per output revolution" is read as counts); a torque limit written in
joules, since both have the same base units; and a recorded value that nobody typed.

Two quantities are of one kind here when their base units are the same, the radian and the count
included: the registry alone would take 1 rad/s for 1 Hz. A temperature on a scale with its own
zero (degrees Celsius) is refused: a share or an absolute value of one has no meaning.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from collections.abc import Mapping
from fractions import Fraction
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.briefs.check import brief_problems, criteria, refused_character, unit_word
from physgate.gate import units
from physgate.unit_spelling import canonical_unit

#: The most one file of the library may hold, in bytes.
MAX_FILE_BYTES = 262_144
#: The largest whole number a file may state; a float is bounded by being finite.
MAX_INTEGER = 2**63 - 1
#: What a values line says when the record does not say which of a set's names it is for.
NOT_STATED = "not stated"

#: A number as a brief prints it.
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
#: The word written right after a number, as the brief's own form check splits it.
_WORD = r"[^\s\d,;:()\[\]±]+"
_AFTER = re.compile(rf"\s?(?P<word>{_WORD})")
#: What makes the words after a unit a part of it: a digit or a sign of a product or a power.
_GOES_ON = re.compile(r"\d|\s*[/*^×·⋅]")
#: A restatement of a limit, alone in round brackets right after the limit and its unit.
_RESTATED = re.compile(
    rf"(?:\s*{_WORD})?\s*\(\s*[±+−-]?(?P<number>{_NUMBER.pattern})\s?(?:{_WORD})?\s*\)"
)
#: How a printed sign is spelt for the unit reader; ``counts`` is the one plural a brief uses.
_PRINTED = {"°": "deg", "%": "percent", "Ω": "ohm", "counts": "count"}
#: How a printed power is spelt for the unit reader.
_POWERS = (("²", "**2"), ("³", "**3"))
_MORE_THAN_ONE = re.compile(r"\b(?:each|every|both)\b", re.IGNORECASE)


class LibraryFileError(ValueError):
    """A file of the library cannot be read as its format needs; one sentence says why."""


def _shown(text: str) -> str:
    refused = refused_character(text)
    if refused is not None or "\n" in text:
        msg = refused or "a text is one line"
        raise ValueError(msg)
    return text


def _bounded(value: float | int) -> float | int:
    if isinstance(value, int) and abs(value) > MAX_INTEGER:
        msg = f"a whole number is at most {MAX_INTEGER} in size"
        raise ValueError(msg)
    return value


def _day(text: str) -> str:
    datetime.date.fromisoformat(text)
    return text


Text = Annotated[str, StringConstraints(min_length=1, max_length=2_000), AfterValidator(_shown)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Name = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
Number = Annotated[float | int, AfterValidator(_bounded)]
Ref = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,2}$")]
Op = Literal["<", "<=", ">", ">=", "within"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class BriefRef(_Frozen):
    """The brief a sheet is for: where it stands, for the reader, and the digest of its bytes."""

    path: Text
    sha256: Sha256


class Tolerance(_Frozen):
    """How far either side of its value a ``within`` limit reaches; percent is a share of it."""

    value: Annotated[Number, Field(ge=0)]
    unit: Text


class Limit(_Frozen):
    """One limit: how a value is compared, the number and its unit (``1`` for a plain ratio)."""

    op: Op
    value: Annotated[Number, Field(ge=0)]
    unit: Text
    tolerance: Tolerance | None = None

    @model_validator(mode="after")
    def _a_tolerance_belongs_to_within(self) -> Limit:
        if (self.op == "within") != (self.tolerance is not None):
            msg = "a limit has a tolerance exactly when its op is `within`"
            raise ValueError(msg)
        return self


class ValueClause(_Frozen):
    """A part of a criterion that a recorded number answers."""

    id: Text
    shown_by: Literal["value"]
    quantity: Text
    quote: Text
    limit: Limit
    reads: Literal["magnitude", "not_negative", "signed"]
    signed_because: Text | None = None
    each: Text | None = None
    once: Text | None = None

    @model_validator(mode="after")
    def _says_how_often_and_how_a_sign_is_read(self) -> ValueClause:
        if (self.each is None) == (self.once is None):
            msg = "a value clause has exactly one of `each` (a set's name) and `once` (a reason)"
            raise ValueError(msg)
        if self.reads == "signed" and self.limit.op in ("<", "<=") and self.signed_because is None:
            msg = (
                "a signed value under an upper limit needs `signed_because`: any large negative "
                "value would pass"
            )
            raise ValueError(msg)
        return self


class OtherClause(_Frozen):
    """A part of a criterion that code here never judges: a tool, a simulation or a reader does."""

    id: Text
    shown_by: Literal["tool", "simulation", "reader"]
    what: Text
    quote: Text


class OtherNumber(_Frozen):
    """Words of a statement whose numbers are no limit, and why they are none."""

    quote: Text
    why: Text


Clause = Annotated[ValueClause | OtherClause, Field(discriminator="shown_by")]


class Criterion(_Frozen):
    """One criterion of the brief: its parts, and the numbers of it that are no limit."""

    clauses: Annotated[tuple[Clause, ...], Field(min_length=1)]
    other_numbers: tuple[OtherNumber, ...]


class Sheet(_Frozen):
    """A brief's criteria as data."""

    format: Literal["physgate.brief_sheet/1"]
    id: Name
    brief: BriefRef
    sets: dict[Text, Annotated[tuple[Text, ...], Field(min_length=1)]]
    criteria: Annotated[dict[Ref, Criterion], Field(min_length=1)]

    @model_validator(mode="after")
    def _a_set_names_each_member_once(self) -> Sheet:
        for name, members in self.sets.items():
            if len(set(members)) != len(members):
                msg = f"the set {name!r} names a member twice"
                raise ValueError(msg)
        return self

    def value_clauses(self) -> dict[str, ValueClause]:
        """Every clause a recorded number answers, by its id."""
        return {
            clause.id: clause
            for criterion in self.criteria.values()
            for clause in criterion.clauses
            if isinstance(clause, ValueClause)
        }


class ValueLine(_Frozen):
    """One recorded value: the clause it is for, which of the set's names, and where it stands."""

    clause: Text
    for_: Annotated[tuple[Text, ...] | Literal["not stated"], Field(alias="for")]
    value: Number
    unit: Text
    basis: Literal["given", "calculated", "model", "simulated", "measured"]
    assumed: bool
    record: Text
    same_for_each_because: Text | None = None
    case: Text | None = None

    @model_validator(mode="after")
    def _one_value_for_several_names_says_why(self) -> ValueLine:
        if self.for_ != NOT_STATED:
            if len(set(self.for_)) != len(self.for_):
                msg = "`for` names one thing twice"
                raise ValueError(msg)
            if len(self.for_) > 1 and self.same_for_each_because is None:
                msg = "a value for more than one name needs `same_for_each_because`"
                raise ValueError(msg)
        return self


class Values(_Frozen):
    """The recorded values of one finished design, typed against one sheet."""

    format: Literal["physgate.brief_values/1"]
    design: Text
    sheet_sha256: Sha256
    values: tuple[ValueLine, ...]


class Confirmation(_Frozen):
    """A person's word that they read a sheet against its brief: which sheet, who, and when."""

    sheet_sha256: Sha256
    by: Text
    on: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(_day)]


class Confirmations(_Frozen):
    """The sheets a person has confirmed. A person writes it by hand; no command does."""

    format: Literal["physgate.brief_confirmations/1"]
    confirmed: tuple[Confirmation, ...]


def _refuse_repeated_keys(pairs: list[tuple[str, Any]]) -> Mapping[str, Any]:
    found: dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            msg = f"the key {key!r} appears twice in one object"
            raise ValueError(msg)
        found[key] = value
    return found


def _tuples(node: Any) -> Any:  # noqa: ANN401 - parsed JSON
    if isinstance(node, Mapping):
        return {name: _tuples(value) for name, value in node.items()}
    if isinstance(node, list):
        return tuple(_tuples(value) for value in node)
    return node


def _load[M: BaseModel](model: type[M], data: bytes, what: str) -> M:
    if len(data) > MAX_FILE_BYTES:
        msg = f"{what} holds at most {MAX_FILE_BYTES} bytes"
        raise LibraryFileError(msg)
    try:
        parsed = _tuples(json.loads(data.decode("utf-8"), object_pairs_hook=_refuse_repeated_keys))
    except RecursionError:
        msg = f"{what} nests too deep"
        raise LibraryFileError(msg) from None
    except ValueError as exc:  # a JSON or a UTF-8 fault is one too
        msg = f"{what} is not one strict JSON object: {exc}"
        raise LibraryFileError(msg) from None
    try:
        return model.model_validate(parsed)
    except ValidationError as exc:
        first = exc.errors()[0]
        # A key is the file's own text, so it is shown escaped and never printed raw.
        where = ".".join(ascii(part).strip("'\"") for part in first["loc"]) or "the file"
        msg = f"{what} does not have its form: {where}: {first['msg']}"
        raise LibraryFileError(msg) from None


def load_sheet(data: bytes) -> Sheet:
    """The sheet ``data`` holds.

    Raises:
        LibraryFileError: it is too large, not strict JSON, or not in the sheet's form.
    """
    return _load(Sheet, data, "the sheet")


def load_values(data: bytes) -> Values:
    """The recorded values ``data`` holds.

    Raises:
        LibraryFileError: it is too large, not strict JSON, or not in the values' form.
    """
    return _load(Values, data, "the values file")


def load_confirmations(data: bytes) -> Confirmations:
    """The confirmations ``data`` holds.

    Raises:
        LibraryFileError: it is too large, not strict JSON, or not in the confirmations' form.
    """
    return _load(Confirmations, data, "the confirmations file")


def in_root_units(value: float | int, unit: str) -> tuple[Fraction, Any]:
    """``value`` exactly, in the registry's base units, and those units, the radian kept.

    Raises:
        LibraryFileError: the unit is not one the gate's bounded reader takes, or is one of a
            temperature scale with its own zero.
    """
    try:
        root = units.parse(value, unit).to_root_units()
        zero = units.parse(0, unit).to_root_units()
    except units.UnitRefusedError as exc:
        raise LibraryFileError(str(exc)) from None
    if zero.magnitude != 0:
        msg = f"the unit {unit!r} has a zero of its own, and is not compared here"
        raise LibraryFileError(msg)
    return Fraction(root.magnitude), root.units


def _unit_problem(unit: str, wanted: str) -> str | None:
    """Why a quantity in ``unit`` is not compared with one in ``wanted``, or ``None``."""
    try:
        same = in_root_units(1, unit)[1] == in_root_units(1, wanted)[1]
    except LibraryFileError as exc:
        return str(exc)
    return None if same else f"the unit {unit!r} is of another kind than {wanted!r}"


def _printed_unit(statement: str, end: int) -> str | None:
    """The unit printed after the number that ends at ``end``; ``1`` for none, ``None`` unread."""
    after = _AFTER.match(statement, end)
    if after is None:
        return "1"
    word = after["word"].rstrip(".")
    is_unit = word in _PRINTED or unit_word(word)
    following = _AFTER.match(statement, after.end())
    then = following["word"].rstrip(".") if following else ""
    if word == "per" or _GOES_ON.match(statement, after.end()) or unit_word(then):
        return None
    if then == "per":
        over = _AFTER.match(statement, following.end()) if following else None
        if over is not None and unit_word(over["word"].rstrip(".")):
            return None
    if is_unit:
        unit = _PRINTED.get(word, word)
        for sign, spelt in _POWERS:
            unit = unit.replace(sign, spelt)
        return unit
    # A word of plain letters is prose ("2 motors"). Anything else may be a unit that this check
    # cannot read, and taking it for none would let the sheet leave the unit out.
    return "1" if word.isascii() and word.isalpha() else None


def _spans(statement: str, quote: str) -> list[tuple[int, int]]:
    starts = [at for at in range(len(statement)) if statement.startswith(quote, at)]
    return [(at, at + len(quote)) for at in starts]


def _printed_problems(
    clause: ValueClause, statement: str, numbers: list[re.Match[str]]
) -> list[str]:
    """Rule 4: the limit is the one the quote prints; ``numbers`` are the quote's own."""
    limit, tolerance = clause.limit, clause.limit.tolerance
    wanted = 1 if tolerance is None else 2
    compared = numbers[:wanted]
    if len(compared) < wanted:
        return [f"clause {clause.id}: its quote does not hold the {wanted} numbers of its limit"]
    problems = []
    if re.search(r"[-−–]\s?$", statement[: compared[0].start()]):
        problems.append(f"clause {clause.id}: the printed number has a minus sign before it")
    for number in compared:
        if re.search(r"[.,]$", statement[: number.start()]) or re.match(
            r"[.,]\d", statement[number.end() :]
        ):
            problems.append(
                f"clause {clause.id}: {number.group()} is only a part of a longer number the brief "
                "prints; write it with a point and a digit before it, and no thousands comma"
            )
    printed = [_printed_unit(statement, number.end()) for number in compared]
    if None in printed:
        return [*problems, f"clause {clause.id}: the unit printed after its number cannot be read"]
    if tolerance is not None:
        if "±" not in statement[compared[0].end() : compared[1].start()]:
            problems.append(f"clause {clause.id}: no ± stands between the value and its tolerance")
        if printed[0] == "1" and printed[1] != "percent":
            printed[0] = printed[1]
    stated = [("limit", limit.value, limit.unit)]
    if tolerance is not None:
        stated.append(("tolerance", tolerance.value, tolerance.unit))
    for (what, value, unit), number, said in zip(stated, compared, printed, strict=True):
        same_unit = canonical_unit(unit) == canonical_unit(said or "")
        if units.exact(value) != Fraction(number.group()) or not same_unit:
            problems.append(
                f"clause {clause.id}: its {what} is {value} {unit}, and the brief prints "
                f"{number.group()} {said}"
            )
    return problems


def _limit_problems(clause: ValueClause) -> list[str]:
    """Rule 5: the units of the limit are read, and its tolerance is in the same kind."""
    limit, tolerance = clause.limit, clause.limit.tolerance
    problem = _unit_problem(limit.unit, limit.unit)
    if problem is None and tolerance is not None:
        if tolerance.unit != "percent":
            problem = _unit_problem(tolerance.unit, limit.unit)
        elif limit.unit == "percent":
            problem = "a percentage with a tolerance in percent can be read in two ways"
    return [] if problem is None else [f"clause {clause.id}: {problem}"]


def _criterion_problems(sheet: Sheet, ref: str, statement: str) -> list[str]:
    criterion = sheet.criteria[ref]
    problems: list[str] = []
    ids = [clause.id for clause in criterion.clauses]
    for one in dict.fromkeys(ids):
        if re.fullmatch(f"{ref}[a-z]", one) is None:
            problems.append(f"clause {one}: an id of criterion {ref} is {ref} and one letter")
        if ids.count(one) > 1:
            problems.append(f"clause {one}: the id is used twice")

    printed = list(_NUMBER.finditer(statement))
    covered: set[int] = set()
    quoted: list[tuple[str, Clause | None]] = [
        *((clause.quote, clause) for clause in criterion.clauses),
        *((other.quote, None) for other in criterion.other_numbers),
    ]
    for quote, clause in quoted:
        name = f"clause {clause.id}" if clause is not None else f"criterion {ref}, other_numbers"
        spans = _spans(statement, quote)
        if len(spans) != 1:
            problems.append(
                f"{name}: its quote stands {len(spans)} times in the criterion's statement, not "
                f"once: {quote!r}"
            )
            continue
        start, end = spans[0]
        touched = [n for n in printed if n.start() < end and n.end() > start]
        inside = [n for n in touched if n.start() >= start and n.end() <= end]
        if len(inside) != len(touched):
            problems.append(f"{name}: its quote cuts a number of the statement in two: {quote!r}")
            continue
        covered.update(n.start() for n in inside)
        if not isinstance(clause, ValueClause):
            continue
        problems += _printed_problems(clause, statement, inside)
        problems += _limit_problems(clause)
        if clause.each is not None and clause.each not in sheet.sets:
            problems.append(f"clause {clause.id}: `each` names no set of the sheet")
        own = 1 if clause.limit.tolerance is None else 2
        restated = _RESTATED.match(statement, inside[own - 1].end()) if inside[own:] else None
        for extra in inside[own:]:
            if restated is None or extra.start() != restated.start("number"):
                problems.append(
                    f"clause {clause.id}: its quote also holds {extra.group()}, which is not its "
                    "limit"
                )
    missed = [n.group() for n in printed if n.start() not in covered]
    if missed:
        problems.append(
            f"criterion {ref} states {', '.join(missed)}, which no quote of the sheet holds"
        )
    return problems


def _statements(brief: bytes) -> dict[str, str]:
    return {one.number: one.statement for one in criteria(brief.decode("utf-8"))}


def sheet_problems(sheet: Sheet, brief: bytes) -> tuple[str, ...]:
    """Why ``sheet`` does not hold to the brief whose bytes are ``brief``; empty if it does.

    The digest is judged first and alone, then the brief's own form: a sheet for other bytes, or
    for a text that is no brief, is held to nothing further.
    """
    if hashlib.sha256(brief).hexdigest() != sheet.brief.sha256:
        return ("the sheet was written for other bytes than this brief's: its digest differs",)
    try:
        text = brief.decode("utf-8")
    except UnicodeDecodeError:
        return ("the brief is not UTF-8 text",)
    form = brief_problems(text)
    if form:
        return form
    statements = _statements(brief)
    problems = [
        f"criterion {ref} of the brief is not in the sheet"
        for ref in statements
        if ref not in sheet.criteria
    ]
    for ref in sheet.criteria:
        if ref in statements:
            problems += _criterion_problems(sheet, ref, statements[ref])
        else:
            problems.append(f"criterion {ref} of the sheet is not in the brief")
    return tuple(problems)


def sheet_notices(sheet: Sheet, brief: bytes) -> tuple[str, ...]:
    """What a person should look at in a sheet that holds: a limit read once where many are named.

    A statement that says "each", "every" or "both" beside a clause that is judged ``once``.
    """
    statements = _statements(brief)
    return tuple(
        f"clause {clause.id} is judged once, and its criterion says each, every or both. "
        f"The sheet's reason: {clause.once}"
        for ref, criterion in sheet.criteria.items()
        for clause in criterion.clauses
        if isinstance(clause, ValueClause)
        and clause.once is not None
        and _MORE_THAN_ONE.search(statements.get(ref, ""))
    )


def line_problems(values: Values, sheet: Sheet) -> tuple[str, ...]:
    """Why a line of ``values`` cannot be judged against ``sheet``; empty if every line can."""
    clauses = sheet.value_clauses()
    problems = []
    for at, line in enumerate(values.values, start=1):
        name = f"value {at} (clause {line.clause})"
        clause = clauses.get(line.clause)
        if clause is None:
            problems.append(f"{name}: the sheet has no value clause of that id")
            continue
        members = () if clause.each is None else sheet.sets.get(clause.each, ())
        if clause.each is None:
            if line.for_ != ():
                problems.append(f"{name}: the clause is judged once, so `for` is []")
        elif line.for_ == ():
            problems.append(f"{name}: `for` names none of {', '.join(members)}")
        elif line.for_ != NOT_STATED:
            problems += [
                f"{name}: {one!r} is none of {', '.join(members)}"
                for one in line.for_
                if one not in members
            ]
        unit = _unit_problem(line.unit, clause.limit.unit)
        if unit is not None:
            problems.append(f"{name}: {unit}")
        if clause.reads == "not_negative" and line.value < 0:
            problems.append(f"{name}: {line.value} is negative, and this quantity never is")
    return tuple(problems)


def values_problems(values: Values, sheet: Sheet, sheet_sha256: str) -> tuple[str, ...]:
    """Why ``values`` cannot be judged against ``sheet``, whose bytes have ``sheet_sha256``."""
    if values.sheet_sha256 != sheet_sha256:
        return ("the values were typed against another sheet than this one: its digest differs",)
    return line_problems(values, sheet)
