"""What a separate check of how the parts fit found, after the run and beside its record.

The report is the assembly fit check's, another program of this repository. Of it are read its
format, whether the check was made, whole or in part, the digest of each file it
read, of each finding its kind, the parts it names, its figures and its point, and of each pair
whether the design states that the two are gears.
Anything of another shape is refused before a call is made.
The report's own sentences are never shown: the page's are written here, from the names and the
figures.

A finding stands in the guide apart from the run's open points, and at the step after which every
part it is about is there. Where that step cannot be told, it stands in the overview alone.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from physgate.build.guide.said import several
from physgate.build.guide.schema import MOST_LINES, Found, FoundAfter, FromFitCheck, Guide
from physgate.build.guide.solids import Placed, Vec
from physgate.build.guide.stops import ASK, FIRST, FOUND_STOPS, on_wires
from physgate.build.guide.words import is_known
from physgate.build.guide.writer.facts import MadePiece
from physgate.build.guide.writer.work import Work

FORMAT = "physgate.assembly_fit/1"
MAX_BYTES = 4 * 1024 * 1024
FOUND = FromFitCheck(kind="found_after_the_run_by_a_fit_check")
#: The longest line a page takes.
MOST_TEXT = 1200
#: How many findings a guide holds.
MOST = 100
#: How near a part's solid the point of a finding must lie for the part to be meant.
NEAR_MM = 0.6
#: What many parts of a build are called: no part is told from another by it.
_COMMON = frozenset({"bolt", "head", "nut", "screw", "washer"})
#: Words that say which one of a pair is meant, and not what it is.
_SIDES = frozenset({"back", "bottom", "front", "left", "rear", "right", "top"})
TRY_IT = (
    "Try these parts together before you fasten them. If they do not go together, stop and ask "
    "someone who knows the design: do not force them."
)


NOT_YET = (
    f"Stop here. {ASK} whether these parts go together as they are, {FIRST}. Do not force them."
)


class ReportError(ValueError):
    """The report is none this module reads, or none of this run: why, in words."""


class _Read(BaseModel):
    # The rest of the report is not read, and not refused either.
    model_config = ConfigDict(frozen=True, extra="ignore", strict=True, allow_inf_nan=False)


class _Shared(_Read):
    value: Annotated[float, Field(ge=0, lt=1e9)]
    unit: Literal["mm**3"]


class _Length(_Read):
    value: Annotated[float, Field(ge=0, lt=1e5)]
    unit: Literal["mm"]


class _Point(_Read):
    value: Annotated[list[float], Field(min_length=3, max_length=3)]
    unit: Literal["mm"]


#: What the check calls a part or the end of a screw that is meant.
_ENDS = ("washer under the head", "washer under the nut", "head", "nut", "shank")
_NAME = re.compile(rf"[a-z][a-z0-9_]{{0,63}}(?: (?:{'|'.join(_ENDS)}))?")
#: What a parts list calls a thing: "ISO 4762 M3 x 10". Shown in quotes, as the design's own word.
_LISTED = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._×-]{0,80}")
_FILE = re.compile(r"(?:.*/)?([^/]+)\.(?:step|stp)")
#: How the check says that a design states two pieces to be gears that it cannot judge.
_STATED_GEARS = "they are stated to be gears"
#: How it says that parts hold each other and nothing else does, and that a thing has no place.
_TOGETHER = "hold each other and touch nothing else"
_NO_PLACE = "no place recorded"
_NOTHING_CHECKED = "not recorded"
#: What a finding is about that names no part: that the check stopped at its bound.
_THE_CHECK = "the check"


class _Numbers(_Read):
    """The figures of a finding that a sentence here says; each check gives its own."""

    shared: _Shared | None = None
    around: _Point | None = None
    measured: _Length | None = None
    stated: _Length | None = None
    out: _Length | None = None
    gap: _Length | None = None
    at_least: _Length | None = None


class Finding(_Read):
    """One finding: the check that made it, what it is about, its figures and its own words."""

    check: Literal[
        "clash", "clearance", "completeness", "floating", "freshness", "hole", "not decided",
        "relation",
    ]  # fmt: skip
    about: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=300)]],
        Field(min_length=1, max_length=200),
    ]
    #: Read for what kind of finding it is, and never shown.
    text: Annotated[str, Field(max_length=20_000)] = ""
    numbers: _Numbers = _Numbers()

    @model_validator(mode="after")
    def _of_two_parts(self) -> Self:
        if self.check in ("clash", "clearance", "floating", "hole", "relation") and not all(
            map(_NAME.fullmatch, self.about)
        ):
            msg = f"a finding of the check {self.check} is about parts by their names"
            raise ValueError(msg)
        if self.check == "clash":
            shared = self.numbers.shared
            if len(self.about) != 2 or shared is None or shared.value <= 0:  # noqa: PLR2004 - a pair
                msg = "a clash is about two parts and says how much space they share"
                raise ValueError(msg)
        return self


class _Pair(_Read):
    a: str
    b: str
    result: str = ""
    why: str | None = None


class _ReadFile(_Read):
    file: Annotated[str, Field(min_length=1, max_length=1_000)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class FitReport(_Read):
    """What is read of one report."""

    format: Literal["physgate.assembly_fit/1"]
    state: Literal["checked", "checked in part"]
    #: The files of shapes it read, by the names they have in the run. None in a report that does
    #: not say: nobody can tell which design that one is about.
    files: Annotated[list[_ReadFile], Field(max_length=10_000)] | None = None
    findings: Annotated[list[Finding], Field(max_length=2_000)]
    pairs: Annotated[list[_Pair], Field(max_length=200_000)] = []

    def gears(self) -> frozenset[frozenset[str]]:
        """The pairs the design states to be gears that mesh, which the check could not judge.

        A mesh it could judge is no finding. A name is no statement: a "gear cover" is no gear.
        """
        return frozenset(
            frozenset((one.a, one.b))
            for one in self.pairs
            if one.result == "not decided" and (one.why or "").startswith(_STATED_GEARS)
        )


def _base(name: str) -> str:
    """A piece's name without its number: ``rail_shim_0`` is a ``rail_shim``."""
    file = _FILE.fullmatch(name)
    name = name if file is None else file[1]
    for end in _ENDS:
        name = name.removesuffix(f" {end}")
    return re.sub(r"_\d+$", "", name)


def _kind(name: str) -> str:
    """The same with the end of it that is meant: a screw's head and its nut are not the screw."""
    return _base(name) + (name[name.index(" ") :] if _NAME.fullmatch(name) and " " in name else "")


class _Any(_Read):
    state: object = None


def read_report(path: Path) -> FitReport:
    """The report in the file ``path``.

    Raises:
        ReportError: there is none, or it is of a shape this module does not know.
    """
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            msg = "the fit report is no file of its own, or a very large one"
            raise ReportError(msg)
        data = path.read_bytes()
        if _Any.model_validate_json(data).state == _NOTHING_CHECKED:
            msg = "the fit report says that nothing was checked: the run recorded no assembly"
            raise ReportError(msg)
        return FitReport.model_validate_json(data)
    except OSError as exc:
        msg = f"the fit report cannot be read: {exc.strerror}"
        raise ReportError(msg) from None
    except ValidationError as exc:
        where = ".".join(str(one) for one in exc.errors()[0]["loc"])[:200]
        msg = f"the fit report is not of the form {FORMAT} as it is known here, at {where or '.'}"
        raise ReportError(msg) from None


def of_this_run(report: FitReport, work: Work, made: Iterable[MadePiece]) -> None:
    """Hold that the report is about the parts this run made, by the bytes of their files.

    A shape that is no file of the run is one the record's author drew of a bought part: it says
    nothing of the design. A name is no proof either, for a part that was changed keeps its own.

    Raises:
        ReportError: the report names no files, or a file of the run as it is not now, or not each
            part that the run made.
    """
    if report.files is None:
        msg = "the fit report does not say which files of the design it read: make it again"
        raise ReportError(msg)
    own, read = set(work.names), {one.file for one in report.files}
    for name, sha256 in ((one.file, one.sha256) for one in report.files):
        if name in own and hashlib.sha256(work.read(name)).hexdigest() != sha256:
            msg = f"the fit report read another {name.rsplit('/', 1)[-1]} than this run has"
            raise ReportError(msg)
    parts = tuple(made)
    if not parts:
        msg = "the fit report is about a run that made no part"
        raise ReportError(msg)
    for one in parts:
        shapes = {export.file for export in one.exports if _FILE.fullmatch(export.file)}
        if not shapes & read & own:
            msg = f"the fit report did not read the file this run has of the part {one.name}"
            raise ReportError(msg)


def _said(name: str) -> str:
    if _FILE.fullmatch(name):
        name = _base(name)
    if _NAME.fullmatch(name) is None:
        return f"the part “{name}”" if _LISTED.fullmatch(name) else "a part"
    words = re.sub(r"^[a-z](?= )", lambda one: one[0].upper(), _base(name).replace("_", " "))
    # A run may call a screw j3_right: that is no name to a reader, so it is quoted as one.
    telling = any(is_known(one) for one in words.split() if one not in _SIDES)
    whole = f"a {words}" if telling else f"the part “{words}”"
    for end in _ENDS:
        if name.endswith(f" {end}"):
            return f"the {end} of {whole}"
    return whole


def _figures(values: Iterable[float], unit: str) -> str:
    return f"{several([f'{one:.2f}' for one in sorted(values, reverse=True)], 6)} {unit}"


class _Where:
    """The steps of a guide, by what is there at a point and by what the parts are called."""

    def __init__(self, guide: Guide, solids: dict[str, Placed]) -> None:
        self.guide, self.solids = guide, solids
        self.part_of = {one.id: one.part for one in guide.instances}
        self.at = {
            name: n
            for n, step in enumerate(guide.assembly)
            for move in step.arrivals
            for name in move.instances
        }

    def near(self, point: Vec) -> list[str]:
        """The placed parts whose solid lies at ``point``."""
        x, y, z = point
        found: list[str] = []
        for name in self.at:
            solid = self.solids.get(name)
            if solid is None:
                continue
            low, high = solid.bounds
            if not all(
                a - NEAR_MM <= v <= b + NEAR_MM for a, v, b in zip(low, point, high, strict=True)
            ):
                continue
            # Half a tenth beside the point, so that no line runs along an edge of the model.
            spans = solid.spans((x + 0.05, y + 0.05, 0.0), (0.0, 0.0, 1.0))
            if any(a - NEAR_MM <= z <= b + NEAR_MM for a, b in spans):
                found.append(name)
        return found

    def kinds(self, name: str) -> set[str]:
        """The parts of the guide that are called ``name``, or share a telling word with it."""
        own = {one.id for one in self.guide.parts if one.id in (name, _base(name))}
        if own:
            return own
        words = set(_base(name).split("_")) - _COMMON
        return {
            one.id
            for one in self.guide.parts
            if words & set(re.findall(r"[a-z][a-z0-9]{2,}", f"{one.id} {one.name}".lower()))
        }

    def called(self, name: str) -> list[str]:
        """The placed parts that share a telling word with ``name``."""
        parts = self.kinds(name)
        return [one for one in self.at if self.part_of[one] in parts]

    def hung(self, finding: Finding) -> bool:
        """Whether what touches nothing are parts that their own wires hold."""
        if finding.check != "floating":
            return False
        kinds = [self.kinds(one) for one in _loose(finding)]
        return all(one and one <= on_wires(self.guide) for one in kinds)

    def step(self, findings: list[Finding]) -> str | None:
        """The first step at whose end every part of ``findings`` that is drawn is there."""
        there: list[str] = []
        for one in findings:
            if one.numbers.around is not None:
                x, y, z = one.numbers.around.value
                there += self.near((x, y, z))
        if findings[0].check == "floating":
            # A part without a place has its step all the same: the one that tells of it.
            kinds = self.kinds(findings[0].about[0])
            told = [one.step for one in self.guide.unplaced if one.part in kinds and one.step]
            if told:
                return told[0]
        if not there:
            there = [held for one in findings for name in one.about for held in self.called(name)]
        if not there:
            return None
        return self.guide.assembly[max(self.at[one] for one in there)].id

    def meant(self, findings: list[Finding]) -> bool:
        """Whether the guide itself says that parts of these names go into each other."""
        pairs = [
            [set(re.findall(r"[a-z]{3,}", part)) for part in fit.parts] for fit in self.guide.fits
        ]
        for one in findings:
            if one.check == "clash":
                a, b = (set(_base(name).split("_")) for name in one.about)
                if any((a & c and b & d) or (a & d and b & c) for c, d in pairs):
                    return True
        return False


def _places(count: int) -> str:
    return f"at {count} place{'' if count == 1 else 's'}"


def _loose(one: Finding) -> list[str]:
    """What a finding says touches nothing: one part, or some that hold only each other."""
    return one.about if _TOGETHER in one.text else one.about[:1]


def _what(one: Finding, *, hung: bool, geared: bool) -> Found:
    """What kind of thing was found: the page and the checker go by it, and not by the words."""
    if one.check == "clash":
        return "clash"
    if one.check == "floating":
        return "hangs_on_wires" if hung else "held_by_nothing"
    if one.check == "completeness" and _NO_PLACE in one.text:
        return "not_placed"
    if one.check == "hole" and one.numbers.out is not None:
        return "long"
    if one.check in ("clearance", "hole", "relation"):
        return "misfit"
    return "gears" if geared and one.check == "not decided" else "not_decided"


def _two(values: list[tuple[_Length, _Length]]) -> tuple[str, str] | None:
    """What a design states and what was measured, of each finding that has both."""
    if not values:
        return None
    first, second = zip(*values, strict=True)
    return (
        _figures({one.value for one in first}, "mm"),
        _figures({one.value for one in second}, "mm"),
    )


def _misfit(held: list[Finding], first: str, second: str) -> tuple[str, str]:
    """The title and the text of two parts that do not go together as the design states."""
    one = held[0]
    if one.check == "clearance":
        near = _two([(n.numbers.at_least, n.numbers.gap) for n in held
                     if n.numbers.at_least is not None and n.numbers.gap is not None])  # fmt: skip
        said = (
            "" if near is None
            else f" The design states at least {near[0]} between them, and the check measured "
            f"{near[1]}."
        )  # fmt: skip
        return (
            f"{first} comes nearer to {second} than the design states",
            f"In the design’s own shapes there is less room than it asks for, "
            f"{_places(len(held))}.{said} Look that they do not touch, also when something moves. "
            f"{TRY_IT}",
        )
    figures = _two([(a, b) for a, b in ((n.numbers.stated, n.numbers.measured) for n in held)
                    if a is not None and b is not None])  # fmt: skip
    said = (
        "What the design states of how they go together is not so in its own shapes, "
        f"{_places(len(held))}."
        if figures is None
        else f"The design states {figures[0]}, and the check measured {figures[1]} on the design’s "
        f"own shapes, {_places(len(held))}."
    )
    return f"{first} does not fit {second} as the design states", f"{said} {TRY_IT}"


def _undecided(held: list[Finding], names: list[str]) -> tuple[str, str]:
    """The title and the text of what the check could not say."""
    one = held[0]
    if one.about == [_THE_CHECK]:
        return (
            "The check of how the parts fit was not finished",
            "It stopped before it had looked at everything. So a fit that this guide says nothing "
            f"about may still be wrong. {TRY_IT}",
        )
    if one.check == "freshness":
        return (
            f"The check looked at another shape of {names[0]}",
            "The design has changed since its places were recorded, or the file of that shape is "
            f"missing. So what the check says about this part may be wrong. {TRY_IT}",
        )
    if one.check == "completeness":
        return (
            f"Two counts of {names[0]}",
            "The design’s parts list and its recorded places do not say the same number. Count "
            "what you have before you start, and ask someone who knows the design if one is left "
            "over or missing.",
        )
    title = (
        f"The check could not say how {names[0]} fits {names[1]}"
        if names[1:]
        else f"The check could not say how {names[0]} fits"
    )
    return (
        title,
        f"What the design states is not enough to say it, {_places(len(held))}. {TRY_IT}",
    )


def _words(held: list[Finding], what: Found, *, meant: bool) -> tuple[str, str]:
    """The title and the text of findings that are alike."""
    one = held[0]
    # A part's head is what cuts into the other: it is named first.
    names = sorted((_said(name) for name in one.about), key=lambda name: "head" not in name)
    first = names[0][0].upper() + names[0][1:]
    second = names[1] if names[1:] else "what it goes into"
    if what == "gears":
        return (
            "The fit of the gears’ teeth was not checked",
            "The design states that these two are gears that turn each other. Their axes cross, or "
            "the design draws them without their teeth, so the check cannot say whether the teeth "
            "fit into each other. That is no sign of a fault. Before you fasten the gears, look at "
            "where they meet: the teeth of one go between the teeth of the other, with a little "
            "play.",
        )
    if what == "not_placed":
        listed = _base(one.about[0]).replace("_", " ")
        return (
            f"No place recorded: {listed if _LISTED.fullmatch(listed) else 'a part'}",
            "The design has this among its parts, with no place recorded for it, so the check did "
            "not look at it. For a cable, a strap or a ribbon that is no fault of the design. If "
            "you cannot tell where it goes, ask someone who knows the design.",
        )
    if what in ("hangs_on_wires", "held_by_nothing"):
        loose = [_said(name) for name in _loose(one)]
        them = several(loose, 6)
        if what == "hangs_on_wires":
            return (
                f"Only its wires hold {them}",
                "The design records no place for it. Hold it so that it cannot reach a wheel, a "
                "moving part or bare metal, and cover every joint of it.",
            )
        told = (
            "In the design’s own shapes they hold each other and touch nothing else, and there is "
            f"no place recorded that holds them. Stop here. {ASK} what holds them, {FIRST}."
            if loose[1:]
            else "In the design’s own shapes it touches nothing, and there is no place recorded "
            f"that holds it. Stop here. {ASK} what holds it, {FIRST}."
        )
        return f"Nothing recorded that holds {them}", told
    if what == "not_decided":
        return _undecided(held, names)
    if what == "long":
        out = {n.numbers.out.value for n in held if n.numbers.out is not None}
        return (
            f"{first} is longer than its nut needs",
            f"It ends {_figures(out, 'mm')} past the nut in the design’s own shapes, "
            f"{_places(len(held))}. Look that its end touches nothing, and nothing that moves "
            "passes it.",
        )
    if what == "misfit":
        return _misfit(held, first, second)
    shared = [n.numbers.shared.value for n in held if n.numbers.shared is not None]
    text = (
        "In the design’s own shapes both take up the same space: "
        f"{_figures(shared, 'mm³')}, {_places(len(shared))}."
    )
    if meant:
        text += (
            " This guide shows two parts of these names as going into each other, so it "
            "may be how they are drawn and no fault."
        )
    return f"{first} cuts into {second}", f"{text} {NOT_YET}"


#: The first line of a step at which the check found what nobody may build past.
FOUND_HERE = (
    f"Stop here. {ASK} what to do about what a check found at this step, {FIRST}. What it found "
    "stands beside this step."
)


def _asked_first(text: Sequence[str]) -> tuple[str, ...]:
    """``text`` of a step with that question before all its work, and in no more lines than fit."""
    if len(text) < MOST_LINES:
        # One line stops the reader, and each after it only asks.
        return (FOUND_HERE, *(line.removeprefix("Stop here. ") for line in text))
    return (f"{FOUND_HERE} {text[0]}"[:MOST_TEXT], *text[1:])


def with_findings(guide: Guide, report: FitReport, solids: dict[str, Placed]) -> Guide:
    """``guide`` with what the report found, alike findings together.

    A step that a fault stands at stops, and has no way on beside it.
    """
    where = _Where(guide, solids)
    meshes = report.gears()
    alike: dict[tuple[str, ...], list[Finding]] = defaultdict(list)
    for one in report.findings:
        geared = frozenset(one.about) in meshes
        what = _what(one, hung=where.hung(one), geared=geared)
        alike[one.check, what, *map(_kind, one.about)].append(one)
    if report.state == "checked in part" and not any(
        one.about == [_THE_CHECK] for one in report.findings
    ):
        alike[_THE_CHECK,] = [Finding(check="not decided", about=[_THE_CHECK])]
    found: list[FoundAfter] = []
    for held in alike.values():
        one = held[0]
        what = _what(one, hung=where.hung(one), geared=frozenset(one.about) in meshes)
        title, text = _words(held, what, meant=where.meant(held))
        found.append(
            FoundAfter(
                what=what, title=title[:200], text=text[:1200], source=FOUND, step=where.step(held)
            )
        )
    at = {one.step for one in found if one.what in FOUND_STOPS}
    if len(found) > MOST:
        found.sort(key=lambda one: one.what not in FOUND_STOPS)
        found[MOST - 1 :] = [
            FoundAfter(
                what="not_decided", title="The check found more than this guide shows",
                text=f"This guide shows {MOST - 1} of the {len(found)} things it found. Ask "
                "someone who knows the design to read its whole report.",
                source=FOUND,
            )
        ]  # fmt: skip
    return guide.model_copy(
        update={
            "found_after": tuple(found),
            "assembly": tuple(
                one.model_copy(update={"stops": True, "link": None, "text": _asked_first(one.text)})
                if one.id in at
                else one
                for one in guide.assembly
            ),
        }
    )
