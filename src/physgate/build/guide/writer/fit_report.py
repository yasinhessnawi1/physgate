"""What a separate check of how the parts fit found, after the run and beside its record.

The report is another program's and its layout still moves, so little of it is read: its format,
whether the check was made, and of each finding its kind, the parts it names, its figures and its
point. The five kinds below are all that are known, and anything of another shape is refused before
a call is made. The report's own sentences are never shown: the page's are written here, from the
names and the figures.

A finding stands in the guide apart from the run's open points, and at the step after which every
part it is about is there. Where that step cannot be told, it stands in the overview alone.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from physgate.build.guide.schema import Found, FoundAfter, FromFitCheck, Guide
from physgate.build.guide.solids import Placed, Vec
from physgate.build.guide.stops import ASK, FIRST, FOUND_STOPS, on_wires
from physgate.build.guide.writer.said import several
from physgate.build.guide.writer.words import is_known

FORMAT = "physgate.assembly_fit/1"
MAX_BYTES = 4 * 1024 * 1024
FOUND = FromFitCheck(kind="found_after_the_run_by_a_fit_check")
#: How near a part's solid the point of a finding must lie for the part to be meant.
NEAR_MM = 0.6
#: What many parts of a build are called: no part is told from another by it.
_COMMON = frozenset({"bolt", "head", "nut", "screw", "washer"})
_GEARS = frozenset({"bevel", "gear", "gears", "miter", "mitre", "pinion"})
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


class _Volume(_Read):
    value: Annotated[float, Field(gt=0, lt=1e9)]
    unit: Literal["mm**3"]


class _Length(_Read):
    value: Annotated[float, Field(ge=0, lt=1e5)]
    unit: Literal["mm"]


class _Point(_Read):
    value: Annotated[list[float], Field(min_length=3, max_length=3)]
    unit: Literal["mm"]


_Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,60}(?: head| nut)?$")]


class _ClashNumbers(_Read):
    shared: _Volume
    around: _Point


class _HoleNumbers(_Read):
    measured: _Length
    stated: _Length


class _LongNumbers(_Read):
    out: _Length


class _Clash(_Read):
    check: Literal["clash"]
    about: Annotated[list[_Name], Field(min_length=2, max_length=2)]
    numbers: _ClashNumbers


class _Hole(_Read):
    check: Literal["hole"]
    about: Annotated[list[_Name], Field(min_length=2, max_length=2)]
    numbers: _HoleNumbers | _LongNumbers


class _Lacking(_Read):
    check: Literal["completeness"]
    about: Annotated[list[_Name], Field(min_length=1, max_length=1)]


class _Floating(_Read):
    check: Literal["floating"]
    about: Annotated[list[_Name], Field(min_length=2, max_length=2)]


class _PointNumbers(_Read):
    around: _Point | None = None


class _NotDecided(_Read):
    check: Literal["not decided"]
    about: Annotated[list[_Name], Field(min_length=2, max_length=2)]
    numbers: _PointNumbers


Finding = _Clash | _Hole | _Lacking | _Floating | _NotDecided


class FitReport(_Read):
    """What is read of one report."""

    format: Literal["physgate.assembly_fit/1"]
    state: Literal["checked"]
    findings: Annotated[
        list[Annotated[Finding, Field(discriminator="check")]], Field(max_length=100)
    ]


def _base(name: str) -> str:
    """A piece's name without its number: ``rail_shim_0`` is a ``rail_shim``."""
    return re.sub(r"_\d+$", "", name.removesuffix(" head").removesuffix(" nut"))


def _kind(name: str) -> str:
    """The same with the end of it that is meant: a screw's head and its nut are not the screw."""
    return _base(name) + (name[name.index(" ") :] if " " in name else "")


def _geared(finding: Finding) -> bool:
    """Whether both parts are gears: a design draws them without teeth, and they then overlap."""
    return len(finding.about) == 2 and all(
        _GEARS & set(_base(name).split("_")) for name in finding.about
    )


def read_report(path: Path) -> FitReport:
    """The report in the file ``path``.

    Raises:
        ReportError: there is none, or it is of a shape this module does not know.
    """
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            msg = "the fit report is no file of its own, or a very large one"
            raise ReportError(msg)
        return FitReport.model_validate_json(path.read_bytes())
    except OSError as exc:
        msg = f"the fit report cannot be read: {exc.strerror}"
        raise ReportError(msg) from None
    except ValidationError as exc:
        where = ".".join(str(one) for one in exc.errors()[0]["loc"])[:200]
        msg = f"the fit report is not of the form {FORMAT} as it is known here, at {where or '.'}"
        raise ReportError(msg) from None


def of_this_run(report: FitReport, pieces: Iterable[str]) -> None:
    """Hold that the report names a piece this run made.

    Raises:
        ReportError: it names none, so it is of another design.
    """
    names = {_base(one) for one in pieces} | set(pieces)
    if report.findings and not any(
        _base(one) in names for finding in report.findings for one in finding.about
    ):
        msg = "the fit report names no piece of this run"
        raise ReportError(msg)


def _said(name: str) -> str:
    words = re.sub(r"^[a-z](?= )", lambda one: one[0].upper(), _base(name).replace("_", " "))
    # A run may call a screw j3_right: that is no name to a reader, so it is quoted as one.
    telling = any(is_known(one) for one in words.split() if one not in ("left", "right"))
    whole = f"a {words}" if telling else f"the part “{words}”"
    for end in ("head", "nut"):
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
        """The parts of the guide that share a telling word with ``name``."""
        words = set(_base(name).split("_")) - _COMMON
        return {
            one.id
            for one in self.guide.parts
            if words & set(re.findall(r"[a-z]{3,}", f"{one.id} {one.name}".lower()))
        }

    def called(self, name: str) -> list[str]:
        """The placed parts that share a telling word with ``name``."""
        parts = self.kinds(name)
        return [one for one in self.at if self.part_of[one] in parts]

    def hung(self, finding: Finding) -> bool:
        """Whether the part that touches nothing is one that its own wires hold."""
        kinds = self.kinds(finding.about[0])
        return bool(kinds) and kinds <= on_wires(self.guide)

    def step(self, findings: list[Finding]) -> str | None:
        """The first step at whose end every part of ``findings`` that is drawn is there."""
        there: list[str] = []
        for one in findings:
            if isinstance(one, _Clash | _NotDecided) and one.numbers.around is not None:
                x, y, z = one.numbers.around.value
                there += self.near((x, y, z))
        if isinstance(findings[0], _Floating):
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
            if isinstance(one, _Clash):
                a, b = (set(_base(name).split("_")) for name in one.about)
                if any((a & c and b & d) or (a & d and b & c) for c, d in pairs):
                    return True
        return False


def _places(count: int) -> str:
    return f"at {count} place{'' if count == 1 else 's'}"


def _what(one: Finding, *, hung: bool) -> Found:
    """What kind of thing was found: the page and the checker go by it, and not by the words."""
    if _geared(one) and isinstance(one, _Clash | _NotDecided):
        return "gears"
    if isinstance(one, _Lacking):
        return "not_placed"
    if isinstance(one, _Floating):
        return "hangs_on_wires" if hung else "held_by_nothing"
    if isinstance(one, _NotDecided):
        return "not_decided"
    if isinstance(one, _Hole):
        return "long" if isinstance(one.numbers, _LongNumbers) else "misfit"
    return "clash"


def _words(held: list[Finding], what: Found, *, meant: bool) -> tuple[str, str]:
    """The title and the text of findings that are alike."""
    one = held[0]
    # A part's head is what cuts into the other: it is named first.
    names = sorted((_said(name) for name in one.about), key=lambda name: "head" not in name)
    first = names[0][0].upper() + names[0][1:]
    if what == "gears":
        return (
            "The fit of the gears’ teeth was not checked",
            "The design’s own shapes show these gears without their teeth, so the check cannot "
            "say whether the teeth fit into each other. That is no sign of a fault. Before you "
            "fasten the gears, look at where they meet: the teeth of one go between the teeth of "
            "the other, with a little play.",
        )
    if isinstance(one, _Lacking):
        return (
            f"No place recorded: {_base(one.about[0]).replace('_', ' ')}",
            "The design has this among its parts, with no place recorded for it, so the check did "
            "not look at it. For a cable, a strap or a ribbon that is no fault of the design. If "
            "you cannot tell where it goes, ask someone who knows the design.",
        )
    if what == "hangs_on_wires":
        return (
            f"Only its wires hold {names[0]}",
            "The design records no place for it. Hold it so that it cannot reach a wheel, a moving "
            "part or bare metal, and cover every joint of it.",
        )
    if what == "held_by_nothing":
        return (
            f"Nothing recorded that holds {names[0]}",
            "In the design’s own shapes it touches nothing, and there is no place recorded that "
            f"holds it. Stop here. {ASK} what holds it, {FIRST}.",
        )
    if isinstance(one, _NotDecided):
        return (
            f"The check could not say how {names[0]} fits {names[1]}",
            f"What the design states is not enough to say it, {_places(len(held))}. {TRY_IT}",
        )
    if isinstance(one, _Hole):
        long = [n.numbers.out.value for n in held
                if isinstance(n, _Hole) and isinstance(n.numbers, _LongNumbers)]  # fmt: skip
        if long:
            return (
                f"{first} is longer than its nut needs",
                f"It ends {_figures(set(long), 'mm')} past the nut in the design’s own shapes, "
                f"{_places(len(long))}. Look that its end touches nothing, and nothing that moves "
                "passes it.",
            )
        short = [n.numbers for n in held
                 if isinstance(n, _Hole) and isinstance(n.numbers, _HoleNumbers)]  # fmt: skip
        return (
            f"{first} does not fit {names[1]} as the design states",
            f"The design states {_figures({n.stated.value for n in short}, 'mm')}, and the "
            f"check measured {_figures({n.measured.value for n in short}, 'mm')} on the "
            f"design’s own shapes, {_places(len(short))}. {TRY_IT}",
        )
    shared = [n.numbers.shared.value for n in held if isinstance(n, _Clash)]
    text = (
        "In the design’s own shapes both take up the same space: "
        f"{_figures(shared, 'mm³')}, {_places(len(shared))}."
    )
    if meant:
        text += (
            " This guide shows two parts of these names as going into each other, so it "
            "may be how they are drawn and no fault."
        )
    return f"{first} cuts into {names[1]}", f"{text} {NOT_YET}"


def with_findings(guide: Guide, report: FitReport, solids: dict[str, Placed]) -> Guide:
    """``guide`` with what the report found, alike findings together.

    A step that a fault stands at stops, and has no way on beside it.
    """
    where = _Where(guide, solids)
    alike: dict[tuple[str, ...], list[Finding]] = defaultdict(list)
    for one in report.findings:
        # A report names both holes of one kind of screw by the figure it has for each.
        numbers = type(one.numbers).__name__ if isinstance(one, _Hole) else ""
        alike[one.check, numbers, *map(_kind, one.about)].append(one)
    found: list[FoundAfter] = []
    for held in alike.values():
        what = _what(held[0], hung=where.hung(held[0]))
        title, text = _words(held, what, meant=where.meant(held))
        found.append(
            FoundAfter(
                what=what, title=title[:200], text=text[:1200], source=FOUND, step=where.step(held)
            )
        )
    at = {one.step for one in found if one.what in FOUND_STOPS}
    return guide.model_copy(
        update={
            "found_after": tuple(found),
            "assembly": tuple(
                one.model_copy(update={"stops": True, "link": None}) if one.id in at else one
                for one in guide.assembly
            ),
        }
    )
