"""ISO 286 fits for a part's holes, chosen by a closed vocabulary of functional tags.

A hole's fit is never chosen by a model or recalled: the role says what the hole is for, with
one of :data:`TAGS`, in a committed ``<part>.fits.json`` beside the part's record, and the fit is
looked up from a table of ISO 286 values that carries its sources (``iso286.json`` beside this
module). Three things are here:

- **the table**, :class:`FitTable`: five nominal size ranges from above 3 mm up to and including
  50 mm; the standard tolerance grades IT6, IT7 and IT13 and the fundamental deviations H, g, h,
  k and p, as ISO 286-1 tabulates them; and the limit deviations of the tolerance classes H7,
  H13, g6, h6, k6 and p6, as ISO 286-2 tabulates them. Every value is a whole number of
  micrometres with its unit. The table is refused unless each class's limit deviations are the
  ones its fundamental deviation and grade give (ISO 286-1, figures 17 and 18), so the two parts
  of the standard check each other cell by cell, and unless each tag's fit is, in every range,
  the kind of fit the tag says (clearance, transition or interference, ISO 286-1 clause 4.10).
  The values were transcribed from the standard's 1988 edition as a national standards body
  adopted it word for word, and checked by a second reader; a script has since compared all 100
  cells, the range rule and the k-grade restriction with the 2010 text of ISO 286-1 and
  ISO 286-2, read from an uploaded copy, and found them in agreement; corrigenda after 2010
  were not fully checked. The table states both limits.
- **the tags**, :data:`TAGS`: what a hole is for. Each selects one fit on the hole-basis system
  (ISO 286-1 clause 4.11.2: every located hole is H, and the mating part's class sets the kind
  of fit), or for a screw's clearance hole only the hole's class (ISO 273). The table holds each
  tag's fit, its reason and the source of the reason.
- **the lookup**, :func:`lookup`: a tag and a nominal diameter give the hole's tolerance class,
  grade, and upper and lower deviation, and the mating part's where there is one. A size outside
  the table, and a tag outside the vocabulary, are refused; nothing is defaulted.
  :func:`recorded_fit` and :func:`recorded_fit_table` give the drawing record's own entries for
  a fit and for the table, so the writer and the check (:mod:`.check_fits`) share one shape.

The table's file is read once and its sha256 taken over the bytes parsed, so a drawing's record
can name the very table its fits came from; :data:`TABLE_SHA256` pins the shipped file, so a
change to it is deliberate.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.build.drawings.position import Fastener, Given, given_for, left_open
from physgate.build.drawings.position import recorded as tolerance_recorded
from physgate.build.drawings.record import (
    GENERATOR_VERSION_UNDECLARED,
    GENERATOR_VERSION_V2,
    MAX_RECORD_BYTES,
    Datum,
    Hole,
    HoleId,
    Millimetres,
    Position,
    Positive,
)
from physgate.build.drawings.record import Fit as RecordedFit
from physgate.build.drawings.record import FitTable as RecordedFitTable
from physgate.build.drawings.record import Micrometres as RecordedMicrometres

#: The table shipped with this module.
TABLE_FILE = Path(__file__).with_name("iso286.json")
#: The sha256 of the shipped table's bytes. A change to the table changes this on purpose.
TABLE_SHA256 = "47ead03613a321acee67f93154d1030f2916284e35c0732cc4dcd26630ddb338"
#: What the table says of its own values until they are read against the standard's own pages.
LIMIT = "transcribed from a secondary source; to be checked against the standard's own pages"
#: What the values were checked against: the 2010 edition's text, cell by cell.
EDITION_LIMIT = "values agree with the 2010 text in all 100 cells, read from an uploaded copy"
#: What a hole whose role declared no tag for it is given, in words the sheet prints.
NO_FIT = "no fit declared"
#: How the computed play of a fit is signed.
PLAY_CONVENTION: Final = (
    "hole size minus shaft size, in micrometres: positive is a clearance, negative an "
    "interference (ISO 286-1 clauses 4.8 and 4.9)"
)

Tag = Literal[
    "screw_clearance",
    "sliding",
    "locating_clearance",
    "locating_transition",
    "press_fit",
]
#: The functional tags a hole may carry: nothing else is a tag.
TAGS: tuple[Tag, ...] = get_args(Tag)
RangeId = Literal["3-6", "6-10", "10-18", "18-30", "30-50"]
#: The nominal size ranges the table holds, smallest first.
RANGES: tuple[RangeId, ...] = get_args(RangeId)
ClassName = Literal["H7", "H13", "g6", "h6", "k6", "p6"]
#: The tolerance classes the table holds.
CLASSES: tuple[ClassName, ...] = get_args(ClassName)
GradeName = Literal["IT6", "IT7", "IT13"]
Letter = Literal["H", "g", "h", "k", "p"]
Character = Literal["clearance", "transition", "interference"]
ForGrades = Literal["all", "IT4 to IT7"]
#: The grades, by number, a fundamental deviation is given for.
_GRADE_SPANS: dict[ForGrades, tuple[int, int]] = {"all": (1, 18), "IT4 to IT7": (4, 7)}

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, StringConstraints(min_length=1)]
SourceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
Day = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class FitError(ValueError):
    """A fit cannot be given as asked."""


class FitTableError(FitError):
    """The fit table cannot be read, or is not one whose cells agree."""


class UnknownTagError(FitError):
    """A tag outside the closed vocabulary."""


class SizeOutsideTableError(FitError):
    """A nominal size in none of the table's ranges."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


# --- the table --------------------------------------------------------------------------------


class Micrometres(_Frozen):
    """A deviation or a tolerance: a whole number of micrometres."""

    value: int
    unit: Literal["um"]


class Edge(_Frozen):
    """A range's edge: a whole number of millimetres."""

    value: Annotated[int, Field(gt=0)]
    unit: Literal["mm"]


Cells = dict[RangeId, Micrometres]


class Source(_Frozen):
    """A source a value was transcribed from: what it is, where, when, and what of it was used."""

    title: Text
    publisher: Text
    url: Text
    accessed: Day
    sha256: Sha256
    used: Text


class SizeRange(_Frozen):
    """A nominal size range: above one edge, up to and including the other."""

    id: RangeId
    above: Edge
    up_to_and_including: Edge


class Grade(_Frozen):
    """A standard tolerance grade's values, one per range."""

    source: SourceId
    table: Text
    values: Cells


class FundamentalDeviation(_Frozen):
    """A letter's fundamental deviation: which limit it is, for which grades, one per range."""

    source: SourceId
    table: Text
    deviation: Literal["upper", "lower"]
    for_grades: ForGrades
    values: Cells


class ToleranceClass(_Frozen):
    """A tolerance class's limit deviations as tabulated, one pair per range."""

    feature: Literal["hole", "shaft"]
    letter: Letter
    grade: GradeName
    source: SourceId
    table: Text
    upper: Cells
    lower: Cells


class TagRule(_Frozen):
    """What a tag selects: the hole's class, the mating part's, the kind of fit, and why."""

    hole: ClassName
    mate: ClassName | None
    character: Character | None
    reason: Text
    source: SourceId


def character_of(hole: tuple[int, int], mate: tuple[int, int]) -> Character:
    """The kind of fit of a hole and a shaft, each given as (lower, upper) deviation in um.

    ISO 286-1 clause 4.10: a clearance fit when the hole's smallest size is at least the
    shaft's largest, an interference fit when the hole's largest size is at most the shaft's
    smallest (in either case the extreme of equality included), and a transition fit otherwise.
    """
    if hole[0] >= mate[1]:
        return "clearance"
    if mate[0] >= hole[1]:
        return "interference"
    return "transition"


def _grade_number(grade: GradeName) -> int:
    return int(grade.removeprefix("IT"))


class FitTable(_Frozen):
    """The ISO 286 table: sources, ranges, grades, deviations, classes and tags, all agreeing."""

    kind: Literal["iso286_fit_table"]
    schema_: Literal[1] = Field(alias="schema")
    standard: Text
    edition: Text
    limit: Literal[
        "transcribed from a secondary source; to be checked against the standard's own pages"
    ]
    edition_limit: Literal[
        "values agree with the 2010 text in all 100 cells, read from an uploaded copy"
    ]
    units: Text
    sources: dict[SourceId, Source]
    range_rule: Text
    ranges: tuple[SizeRange, ...]
    grades: dict[GradeName, Grade]
    fundamental_deviations: dict[Letter, FundamentalDeviation]
    classes: dict[ClassName, ToleranceClass]
    tags: dict[Tag, TagRule]

    @model_validator(mode="after")
    def _cells_agree(self) -> FitTable:
        problems = self._ranges_problems() + self._cells_problems() + self._sources_problems()
        if not problems:
            problems = self._classes_problems() + self._tags_problems()
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _ranges_problems(self) -> list[str]:
        listed = tuple(r.id for r in self.ranges)
        if listed != RANGES:
            return [f"the ranges are {', '.join(listed) or 'none'}, not {', '.join(RANGES)}"]
        return [
            f"range {r.id} runs from {r.above.value} to {r.up_to_and_including.value} mm"
            for r in self.ranges
            if r.id != f"{r.above.value}-{r.up_to_and_including.value}"
        ]

    def _all_cells(self) -> list[tuple[str, Cells]]:
        named: list[tuple[str, Cells]] = [(f"grade {n}", g.values) for n, g in self.grades.items()]
        named += [(f"deviation {n}", d.values) for n, d in self.fundamental_deviations.items()]
        for name, held in self.classes.items():
            named += [(f"class {name} upper", held.upper), (f"class {name} lower", held.lower)]
        return named

    def _cells_problems(self) -> list[str]:
        missing = [n for n in get_args(GradeName) if n not in self.grades]
        missing += [n for n in get_args(Letter) if n not in self.fundamental_deviations]
        missing += [n for n in CLASSES if n not in self.classes]
        missing += [n for n in TAGS if n not in self.tags]
        problems = [f"the table has no {name}" for name in missing]
        problems += [
            f"{what} has no value for {', '.join(r for r in RANGES if r not in cells)}"
            for what, cells in self._all_cells()
            if set(cells) != set(RANGES)
        ]
        return problems

    def _sources_problems(self) -> list[str]:
        named = [(f"grade {n}", g.source) for n, g in self.grades.items()]
        named += [(f"deviation {n}", d.source) for n, d in self.fundamental_deviations.items()]
        named += [(f"class {n}", c.source) for n, c in self.classes.items()]
        named += [(f"tag {n}", t.source) for n, t in self.tags.items()]
        return [
            f"{what} cites {src}, which is no source"
            for what, src in named
            if src not in self.sources
        ]

    def _classes_problems(self) -> list[str]:
        problems: list[str] = []
        for name, held in self.classes.items():
            if name != f"{held.letter}{_grade_number(held.grade)}":
                problems.append(f"class {name} is of letter {held.letter} and grade {held.grade}")
                continue
            if (held.feature == "hole") != held.letter.isupper():
                problems.append(
                    f"class {name} is a {held.feature}'s, and its letter says otherwise"
                )
            deviation = self.fundamental_deviations[held.letter]
            low, high = _GRADE_SPANS[deviation.for_grades]
            if not low <= _grade_number(held.grade) <= high:
                problems.append(f"deviation {held.letter} is not given for grade {held.grade}")
                continue
            problems += self._limits_problems(name, held, deviation)
        return problems

    def _limits_problems(
        self, name: str, held: ToleranceClass, deviation: FundamentalDeviation
    ) -> list[str]:
        problems: list[str] = []
        for r in RANGES:
            fundamental = deviation.values[r].value
            tolerance = self.grades[held.grade].values[r].value
            if deviation.deviation == "lower":
                derived = (fundamental, fundamental + tolerance)
            else:
                derived = (fundamental - tolerance, fundamental)
            tabulated = (held.lower[r].value, held.upper[r].value)
            if tabulated != derived:
                problems.append(
                    f"class {name} in {r} mm is tabulated {tabulated[0]} to {tabulated[1]} um, "
                    f"and deviation {held.letter} with {held.grade} gives {derived[0]} to "
                    f"{derived[1]} um"
                )
        return problems

    def _tags_problems(self) -> list[str]:
        problems: list[str] = []
        for tag, rule in self.tags.items():
            if self.classes[rule.hole].feature != "hole":
                problems.append(f"tag {tag} puts the class {rule.hole} on the hole")
            if rule.mate is None or rule.character is None:
                if (rule.mate, rule.character) != (None, None):
                    problems.append(f"tag {tag} gives a mate or a kind of fit without the other")
                continue
            if self.classes[rule.mate].feature != "shaft":
                problems.append(f"tag {tag} mates the hole with the class {rule.mate}")
                continue
            for r in RANGES:
                hole, mate = self.classes[rule.hole], self.classes[rule.mate]
                found = character_of(
                    (hole.lower[r].value, hole.upper[r].value),
                    (mate.lower[r].value, mate.upper[r].value),
                )
                if found != rule.character:
                    problems.append(
                        f"tag {tag} says {rule.character}, and {rule.hole}/{rule.mate} is a "
                        f"{found} fit in {r} mm"
                    )
        return problems

    def range_of(self, diameter: Millimetres | Positive) -> SizeRange:
        """The range a nominal diameter is in: above its lower edge, up to and including its upper.

        Raises:
            SizeOutsideTableError: the diameter is in none of the table's ranges.
        """
        size = diameter.value
        for held in self.ranges:
            if held.above.value < size <= held.up_to_and_including.value:
                return held
        first, last = self.ranges[0], self.ranges[-1]
        if size == first.above.value:
            msg = (
                f"a hole of {size:g} mm is outside the fit table: ISO 286 puts {size:g} mm in "
                f"the range up to and including {size:g} mm, and the table starts above it"
            )
        else:
            msg = (
                f"a hole of {size!r} mm is outside the fit table, which holds sizes above "
                f"{first.above.value} mm up to and including {last.up_to_and_including.value} mm"
            )
        raise SizeOutsideTableError(msg)


@dataclass(frozen=True)
class LoadedTable:
    """A fit table as read: the table, and the sha256 of the very bytes it was parsed from."""

    table: FitTable
    sha256: str


def _first_problem(exc: ValidationError) -> str:
    error = exc.errors()[0]
    where = ".".join(str(part) for part in error["loc"]) or "the top level"
    return f"{where}: {error['msg']}"


def _bytes_of(path: Path, what: str, error: type[FitError]) -> bytes:
    try:
        if path.is_symlink() or not path.is_file():
            msg = f"{what} is not a file: {path.name}"
            raise error(msg)
        if path.stat().st_size > MAX_RECORD_BYTES:
            msg = f"{what} is over {MAX_RECORD_BYTES} bytes: {path.name}"
            raise error(msg)
        return path.read_bytes()
    except OSError as exc:
        msg = f"{what} cannot be read: {exc.strerror}"
        raise error(msg) from exc


def parse_table(data: bytes) -> LoadedTable:
    """The fit table in ``data``, with the sha256 of those bytes.

    Raises:
        FitTableError: it is not JSON, or not a table whose cells, classes and tags agree.
    """
    try:
        table = FitTable.model_validate_json(data)
    except ValidationError as exc:
        msg = f"the fit table is not one this version reads: {_first_problem(exc)}"
        raise FitTableError(msg) from exc
    return LoadedTable(table=table, sha256=hashlib.sha256(data).hexdigest())


def table_bytes(path: Path = TABLE_FILE) -> bytes:
    """The bytes of the fit table's file at ``path``, unparsed.

    Raises:
        FitTableError: it is no file, a link, too large, or cannot be read.
    """
    return _bytes_of(path, "the fit table", FitTableError)


def read_table(path: Path = TABLE_FILE) -> LoadedTable:
    """The fit table at ``path``, read once: parsed and hashed from the same bytes.

    Raises:
        FitTableError: it is no file, or not a table whose cells agree.
    """
    return parse_table(table_bytes(path))


def shipped_table() -> LoadedTable:
    """The table shipped with this module, refused unless it is the pinned one.

    Raises:
        FitTableError: the shipped file is not the one :data:`TABLE_SHA256` names.
    """
    loaded = read_table(TABLE_FILE)
    if loaded.sha256 != TABLE_SHA256:
        msg = (
            f"the shipped fit table's sha256 is {loaded.sha256}, and this version pins "
            f"{TABLE_SHA256}: the table was changed without the pin"
        )
        raise FitTableError(msg)
    return loaded


# --- the lookup -------------------------------------------------------------------------------


class Limits(_Frozen):
    """One feature's tolerance class, its letter and grade, and its limit deviations."""

    tolerance_class: ClassName
    letter: Letter
    grade: GradeName
    upper: Micrometres
    lower: Micrometres


class Play(_Frozen):
    """A fit's computed play at the hole's size: from its tightest to its loosest assembly.

    Each value is the hole's size minus the shaft's (:data:`PLAY_CONVENTION`): positive a
    clearance, negative an interference. ``tightest`` is the hole at its smallest and the shaft
    at its largest, ``loosest`` the other way round. For an interference fit, the least
    interference is ``-loosest`` and the greatest ``-tightest``; for a clearance fit the least
    clearance is ``tightest`` and the greatest ``loosest``; a transition fit runs from an
    interference of ``-tightest`` to a clearance of ``loosest``.
    """

    convention: Literal[
        "hole size minus shaft size, in micrometres: positive is a clearance, negative an "
        "interference (ISO 286-1 clauses 4.8 and 4.9)"
    ]
    tightest: Micrometres
    loosest: Micrometres


def play_of(hole: Limits, mate: Limits) -> Play:
    """The play of ``hole`` with ``mate``: the hole's limits minus the shaft's, both ways."""
    return Play(
        convention=PLAY_CONVENTION,
        tightest=Micrometres(value=hole.lower.value - mate.upper.value, unit="um"),
        loosest=Micrometres(value=hole.upper.value - mate.lower.value, unit="um"),
    )


class Fit(_Frozen):
    """A hole's fit, from its tag and nominal diameter: the hole's class, the mate's, the kind."""

    tag: Tag
    nominal: Millimetres
    range: RangeId
    #: ``H7/p6`` for a fit, ``H13`` for a hole with no mating part.
    designation: Text
    hole: Limits
    mate: Limits | None
    character: Character | None
    #: The computed play with the mate; none for a hole with no mating part.
    play: Play | None


class NoFitDeclared(_Frozen):
    """What a hole the role declared no tag for is given: no fit, said in words."""

    hole: HoleId
    fit: Literal["no fit declared"]


def _limits(table: FitTable, name: ClassName, at: RangeId) -> Limits:
    held = table.classes[name]
    return Limits(
        tolerance_class=name,
        letter=held.letter,
        grade=held.grade,
        upper=held.upper[at],
        lower=held.lower[at],
    )


def require_tag(tag: str) -> Tag:
    """``tag`` as one of :data:`TAGS`.

    Raises:
        UnknownTagError: it is not one: an unknown tag is refused, never defaulted.
    """
    for known in TAGS:
        if tag == known:
            return known
    msg = f"{tag!r} is not a functional tag; a hole's tag is one of: {', '.join(TAGS)}"
    raise UnknownTagError(msg)


def lookup(table: FitTable, tag: str, diameter: Millimetres | Positive) -> Fit:
    """The fit ``tag`` selects for a hole of nominal ``diameter``, as the table gives it.

    The diameter is taken as recorded: a size on a range's upper edge is in that range, and one
    on its lower edge is in the range below (ISO 286's "above, up to and including").

    Raises:
        UnknownTagError: ``tag`` is not one of :data:`TAGS`.
        SizeOutsideTableError: the diameter is in none of the table's ranges.
    """
    known = require_tag(tag)
    at = table.range_of(diameter).id
    rule = table.tags[known]
    hole = _limits(table, rule.hole, at)
    mate = None if rule.mate is None else _limits(table, rule.mate, at)
    return Fit(
        tag=known,
        nominal=Millimetres(value=diameter.value, unit="mm"),
        range=at,
        designation=rule.hole if rule.mate is None else f"{rule.hole}/{rule.mate}",
        hole=hole,
        mate=mate,
        character=rule.character,
        play=None if mate is None else play_of(hole, mate),
    )


def fit_of_hole(table: FitTable, matches: Matches, hole: str) -> Fit | NoFitDeclared:
    """The fit of the drawing's hole ``hole``: the table's for its declared tag, or none in words.

    ``matches`` is :func:`match_holes`' answer. The fit is looked up at the diameter the role
    declared (the nominal size it modelled), never at the kernel's measured float, so a size on a
    range's edge goes where the role meant it. A hole no declaration matched gets
    :class:`NoFitDeclared`, whose ``fit`` reads :data:`NO_FIT`, so a sheet prints the absence.

    Raises:
        SizeOutsideTableError: the declared diameter is in none of the table's ranges.
    """
    said = matches.get(hole)
    if said is None:
        return NoFitDeclared(hole=hole, fit="no fit declared")
    return lookup(table, said.tag, said.diameter)


def tolerance_of_hole(table: FitTable, matches: Matches, hole: str) -> Given:
    """The position tolerance of the drawing's hole ``hole``, by the rule for its declared tag.

    A hole no declaration matched has none. A screw's clearance hole's is computed from the
    table's smallest size for it and the declared screw; a fitted hole's is the declared value.

    Raises:
        SizeOutsideTableError: the declared diameter is in none of the table's ranges.
        PositionToleranceError: the declaration cannot give the value (:func:`.position.given_for`).
    """
    said = matches.get(hole)
    if said is None:
        return given_for(None)
    return given_for(lookup(table, said.tag, said.diameter), said.fastener, said.position_tolerance)


def fill_holes(
    holes: tuple[Hole, ...], datum: Datum, declared: PartFits, loaded: LoadedTable
) -> tuple[tuple[Hole, ...], RecordedFitTable | None]:
    """The drawing's holes with what the role's declaration gives each, and the table to name.

    A hole a declaration matches gets its declared nominal diameter (the size its fit is looked
    up at, kept beside the measured one), its tag, the table's fit for it
    (:func:`recorded_fit`) and the position tolerance the rule gives
    (:func:`tolerance_of_hole`); a hole no declaration matches is left with none of the
    four. The table is named only when a hole has a fit.

    Raises:
        HoleMatchError: a declaration matches no hole or more than one, or two match one hole.
        SizeOutsideTableError: a declared diameter is in none of the table's ranges.
        PositionToleranceError: a declaration cannot give its hole's position tolerance.
    """
    matches = match_holes(declared, holes, datum)
    filled: list[Hole] = []
    for hole in holes:
        said = matches.get(hole.id)
        if said is None:
            filled.append(hole)
            continue
        found = lookup(loaded.table, said.tag, said.diameter)
        given = given_for(found, said.fastener, said.position_tolerance)
        filled.append(
            hole.model_copy(
                update={
                    "nominal": Positive(value=said.diameter.value, unit="mm"),
                    "tag": said.tag,
                    "fit": recorded_fit(found),
                    "position_tolerance": tolerance_recorded(given),
                }
            )
        )
    named = recorded_fit_table(loaded) if any(h.fit is not None for h in filled) else None
    return tuple(filled), named


def generator_version(declared: PartFits) -> str:
    """The version of the generator a drawing with this declaration is made by.

    :data:`GENERATOR_VERSION_UNDECLARED` where a hole is one that versions 1 and 2 guessed a
    seldom used screw for (:func:`.position.left_open`), else :data:`GENERATOR_VERSION_V2`: a
    drawing with no such hole is the one version 2 makes, so it keeps its bytes and its release.
    """
    if any(left_open(hole.tag, hole.diameter, hole.fastener) for hole in declared.holes):
        return GENERATOR_VERSION_UNDECLARED
    return GENERATOR_VERSION_V2


def recorded_fit(fit: Fit) -> RecordedFit:
    """The hole's part of ``fit`` as a drawing's record holds it: ``H7``, its letter, grade, limits.

    The record holds the hole's tolerance class alone: that is what the drawing's callout and the
    STEP file's limits and fits carry. The mating part's class and the kind of fit stay the
    lookup's, for the sheet to write beside it if it will.
    """
    hole = fit.hole
    return RecordedFit(
        designation=hole.tolerance_class,
        letter=hole.letter,
        grade=hole.grade,
        upper=RecordedMicrometres(value=float(hole.upper.value), unit="um"),
        lower=RecordedMicrometres(value=float(hole.lower.value), unit="um"),
    )


def citation(table: FitTable) -> str:
    """What a drawing's record names as its fits' source: the standard, its edition, its limit."""
    return f"{table.standard}; {table.edition_limit}; {table.limit}"


def recorded_fit_table(loaded: LoadedTable) -> RecordedFitTable:
    """The table as a drawing's record names it: its file, its citation and its sha256."""
    return RecordedFitTable(
        file=TABLE_FILE.name, source=citation(loaded.table), sha256=loaded.sha256
    )


# --- the role's declaration -------------------------------------------------------------------

#: How far a declared diameter may be from a hole's measured one and still name it.
DIAMETER_MATCH_MM = 0.01
#: How far a declared centre may be from a hole's axis and still name it.
CENTRE_MATCH_MM = 0.05


class HoleTag(_Frozen):
    """One hole as the role declares it: what it is for, its nominal diameter, where it is.

    The role names a hole by what it modelled, not by the drawing's numbering: its nominal
    diameter and a point on its axis (the centre of either end, or any point between) in the
    part's own coordinates. It names the drawing's hole whose measured diameter is within
    :data:`DIAMETER_MATCH_MM` of it and whose axis passes within :data:`CENTRE_MATCH_MM` of it.
    """

    tag: Tag
    diameter: Positive
    #: A point on the hole's axis, in the part's own coordinates, in millimetres.
    centre: Position
    #: The screw through a screw's clearance hole, from which its position tolerance is
    #: computed; left out for any other hole.
    fastener: Fastener | None = None
    #: The designer's stated position tolerance of a located or fitted hole, as the zone's
    #: diameter; left out for a screw's clearance hole, whose value is computed.
    position_tolerance: Positive | None = None


class PartFits(_Frozen):
    """A part's ``<part>.fits.json``: the functional tag of each hole that has one.

    The file is named for its part, so it names the part nowhere else. ``holes`` is empty when
    the role declares no hole to have a function a fit serves: the file says so rather than
    being left out.
    """

    schema_: Literal[1] = Field(alias="schema")
    holes: tuple[HoleTag, ...]


#: Each matched hole of the drawing, by its id, with the declaration that named it.
Matches = dict[str, HoleTag]


class HoleMatchError(FitError):
    """A declaration names no hole of the drawing, or more than one, or two name one hole."""


def _axis_point(hole: Hole, datum: Datum) -> tuple[float, float, float]:
    corner, u, v = datum.corner.value, datum.u.value, datum.v.value
    pu, pv = hole.position.u.value, hole.position.v.value
    return (
        corner[0] + pu * u[0] + pv * v[0],
        corner[1] + pu * u[1] + pv * v[1],
        corner[2] + pu * u[2] + pv * v[2],
    )


def distance_to_axis(point: tuple[float, float, float], hole: Hole, datum: Datum) -> float:
    """How far ``point`` (part coordinates, mm) is from the axis of the drawing's ``hole``."""
    base = _axis_point(hole, datum)
    axis = hole.axis.value
    length = math.sqrt(sum(c * c for c in axis))
    unit = tuple(c / length for c in axis) if length > 0 else (0.0, 0.0, 0.0)
    off = tuple(p - b for p, b in zip(point, base, strict=True))
    along = sum(o * a for o, a in zip(off, unit, strict=True))
    across = tuple(o - along * a for o, a in zip(off, unit, strict=True))
    return math.sqrt(sum(c * c for c in across))


def _said(held: HoleTag) -> str:
    x, y, z = held.centre.value
    return f"the {held.tag} hole of {held.diameter.value:g} mm at ({x:g}, {y:g}, {z:g}) mm"


def match_holes(declared: PartFits, holes: tuple[Hole, ...], datum: Datum | None) -> Matches:
    """Each declaration's hole of the drawing, by the hole's id.

    Raises:
        HoleMatchError: a declaration matches no hole or more than one, two declarations match
            one hole, or the drawing has no datum to place its holes by; every problem is named.
    """
    if not declared.holes:
        return {}
    if datum is None:
        msg = "the drawing has no datum, so its holes have no place to match the declaration to"
        raise HoleMatchError(msg)
    problems: list[str] = []
    matches: Matches = {}
    for held in declared.holes:
        found = [
            hole.id
            for hole in holes
            if abs(hole.diameter.value - held.diameter.value) <= DIAMETER_MATCH_MM
            and distance_to_axis(held.centre.value, hole, datum) <= CENTRE_MATCH_MM
        ]
        if not found:
            problems.append(
                f"{_said(held)} matches no hole of the drawing (within {DIAMETER_MATCH_MM} mm "
                f"of its diameter and {CENTRE_MATCH_MM} mm of its axis)"
            )
        elif len(found) > 1:
            problems.append(f"{_said(held)} matches more than one hole: {', '.join(found)}")
        elif found[0] in matches:
            problems.append(f"{_said(held)} and {_said(matches[found[0]])} both match {found[0]}")
        else:
            matches[found[0]] = held
    if problems:
        raise HoleMatchError("; ".join(problems))
    return matches


def load_part_fits(path: Path) -> PartFits:
    """The role's declaration at ``path``, held to its schema.

    Raises:
        FitError: it is no file, not JSON, or not a declaration: an unknown tag, an unknown
            field, a bare number.
    """
    data = _bytes_of(path, "the part's fits", FitError)
    try:
        json.loads(data)
        return PartFits.model_validate_json(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = f"the part's fits are not JSON: {path.name}"
        raise FitError(msg) from exc
    except ValidationError as exc:
        msg = f"the part's fits are not a declaration this version reads: {_first_problem(exc)}"
        raise FitError(msg) from exc
