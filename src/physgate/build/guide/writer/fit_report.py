"""What a separate check of how the parts fit found, after the run and beside its record.

The report is another program's and its layout still moves, so little of it is read: its format,
whether the check was made, and of each finding its kind, the parts it names, its figures and its
point. Anything of another shape is refused before a call is made. The report's own sentences are
never shown: the page's are written here, from the names and the figures.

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

from physgate.build.guide.schema import FoundAfter, FromFitCheck, Guide
from physgate.build.guide.solids import Placed, Vec
from physgate.build.guide.writer.fixed import several

FORMAT = "physgate.assembly_fit/1"
MAX_BYTES = 4 * 1024 * 1024
FOUND = FromFitCheck(kind="found_after_the_run_by_a_fit_check")
#: How near a part's solid the point of a finding must lie for the part to be meant.
NEAR_MM = 0.6
#: What many parts of a build are called: no part is told from another by it.
_COMMON = frozenset({"bolt", "head", "nut", "screw", "washer"})
TRY_IT = (
    "Try these parts together before you fasten them. If they do not go together, stop and ask "
    "someone who knows the design: do not force them."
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


_Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,60}(?: head)?$")]


class _ClashNumbers(_Read):
    shared: _Volume
    around: _Point


class _HoleNumbers(_Read):
    measured: _Length
    stated: _Length


class _Clash(_Read):
    check: Literal["clash"]
    about: Annotated[list[_Name], Field(min_length=2, max_length=2)]
    numbers: _ClashNumbers


class _Hole(_Read):
    check: Literal["hole"]
    about: Annotated[list[_Name], Field(min_length=2, max_length=2)]
    numbers: _HoleNumbers


class _Lacking(_Read):
    check: Literal["completeness"]
    about: Annotated[list[_Name], Field(min_length=1, max_length=1)]


Finding = _Clash | _Hole | _Lacking


class FitReport(_Read):
    """What is read of one report."""

    format: Literal["physgate.assembly_fit/1"]
    state: Literal["checked"]
    findings: Annotated[
        list[Annotated[Finding, Field(discriminator="check")]], Field(max_length=100)
    ]


def _base(name: str) -> str:
    """A piece's name without its number: ``rail_shim_0`` is a ``rail_shim``."""
    return re.sub(r"_\d+$", "", name.removesuffix(" head"))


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
    words = _base(name).replace("_", " ")
    return f"the head of a {words}" if name.endswith(" head") else f"a {words}"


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

    def called(self, name: str) -> list[str]:
        """The placed parts that share a telling word with ``name``."""
        words = set(_base(name).split("_")) - _COMMON
        parts = {
            one.id
            for one in self.guide.parts
            if words & set(re.findall(r"[a-z]{3,}", f"{one.id} {one.name}".lower()))
        }
        return [one for one in self.at if self.part_of[one] in parts]

    def step(self, findings: list[Finding]) -> str | None:
        """The first step at whose end every part of ``findings`` that is drawn is there."""
        there: list[str] = []
        for one in findings:
            if isinstance(one, _Clash):
                x, y, z = one.numbers.around.value
                there += self.near((x, y, z))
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


def with_findings(guide: Guide, report: FitReport, solids: dict[str, Placed]) -> Guide:
    """``guide`` with what the report found, alike findings together."""
    where = _Where(guide, solids)
    alike: dict[tuple[str, ...], list[Finding]] = defaultdict(list)
    for one in report.findings:
        alike[one.check, *(f"{_base(n)}{' head' * n.endswith(' head')}" for n in one.about)].append(
            one
        )
    found: list[FoundAfter] = []
    for held in alike.values():
        # A part's head is what cuts into the other: it is named first.
        names = sorted((_said(one) for one in held[0].about), key=lambda one: "head" not in one)
        first = names[0][0].upper() + names[0][1:]
        if isinstance(held[0], _Lacking):
            bare = names[0].removeprefix("a ")
            title = f"The {bare} has no place"
            text = (
                f"The design lists the {bare} among its parts, and the check found no place for "
                "it in the finished build. Ask someone who knows the design where it goes."
            )
        elif isinstance(held[0], _Hole):
            short = [one.numbers for one in held if isinstance(one, _Hole)]
            title = f"{first} does not fit {names[1]} as the design states"
            text = (
                f"The design states {_figures({one.stated.value for one in short}, 'mm')}, and the "
                f"check measured {_figures({one.measured.value for one in short}, 'mm')} on the "
                f"design's own shapes, at {len(short)} place{'' if len(short) == 1 else 's'}. "
                f"{TRY_IT}"
            )
        else:
            shared = [one.numbers.shared.value for one in held if isinstance(one, _Clash)]
            title = f"{first} cuts into {names[1]}"
            text = (
                f"In the design's own shapes both take up the same space: "
                f"{_figures(shared, 'mm³')}, at {len(shared)} "
                f"place{'' if len(shared) == 1 else 's'}."
            )
            if where.meant(held):
                text += (
                    " This guide shows two parts of these names as going into each other, so it "
                    "may be how they are drawn and no fault."
                )
            text += f" {TRY_IT}"
        found.append(
            FoundAfter(title=title[:200], text=text[:1200], source=FOUND, step=where.step(held))
        )
    return guide.model_copy(update={"found_after": tuple(found)})
