"""What a separate simulation of the robot found, after the run and beside its record.

The report is another program's of this repository. It says of each program it tried, and of each
way the robot may be put together that the design leaves open, whether the simulated robot stood,
fell, or neither could be said. Those outcomes are all that is taken from it, of the program as
the finished design has it: they are counted here, and every sentence is written here.

A program that was changed after the design was finished is another robot, so its outcomes are said
to be that one's. What was changed is quoted, for it is the one thing a person who mends the
design needs: with the change the robot stood where it had not. The guide's own program is never
the changed one.

The report gives its form a name and a number, and lists the source files of each program by their
digests. One of another form is refused before a call is made, and so is one whose sources are not
the run's own, for it is about another robot. A cause is told only where the report has it as
proven: one change that made the robot stand in more ways. Where it only points at what to look at
first, nothing is said of it here.

No simulation can see which way a real motor turns once it is wired, so none clears that warning.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from itertools import product
from math import prod
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from physgate.build.guide.schema import Found, FoundAfter, FromSimulation, Guide
from physgate.build.guide.stops import ASK, FIRST
from physgate.build.guide.writer.work import Work

#: Such a report holds the traces of hundreds of runs, a few megabytes in all.
MAX_BYTES = 64 * 1024 * 1024
FOUND = FromSimulation(kind="found_after_the_run_by_a_simulation")
#: What the report calls the program of the run, and never a changed one.
DELIVERED = "the program as the finished design has it"
#: The longest description of a changed program that is quoted.
MOST_QUOTED = 300
#: How long the text of a finding is at most.
MOST_LETTERS = 1200
#: The most ways a robot may be put together that a report can be about.
MOST_WAYS = 4096
#: And the most causes a guide tells of.
MOST_CAUSES = 5
#: What of a firmware's folder the program is made of.
_SOURCE = re.compile(r"(?:src|include|lib)/.+")
Outcome = Literal["stood", "fell", "not decided"]


class SimulationError(ValueError):
    """The report is none this module reads, or none of this run: why, in words."""


class _Read(BaseModel):
    # The rest of the report is not read, and not refused either.
    model_config = ConfigDict(frozen=True, extra="ignore", strict=True, allow_inf_nan=False)


_Name = Annotated[str, Field(min_length=1, max_length=200)]
_Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class _File(_Read):
    path: Annotated[str, Field(min_length=1, max_length=1_000)]
    sha256: _Sha256


class _Program(_Read):
    #: None for a program that the report's case says nothing of.
    is_: Annotated[str | None, Field(alias="is", min_length=1, max_length=2_000)]
    sources: Annotated[list[_File], Field(max_length=1_000)]
    netlist_sha256: _Sha256


class _Cause(_Read):
    what: Annotated[str, Field(min_length=1, max_length=2_000)]
    stood_before: Annotated[int, Field(ge=0)]
    stood_after: Annotated[int, Field(ge=1)]
    of: Annotated[int, Field(ge=1)]


class _Outcome(_Read):
    value: Outcome


class _Measured(_Read):
    outcome: _Outcome


class _Run(_Read):
    firmware: _Name
    scenario: _Name
    setting: dict[str, str]
    faults: list[object]
    modelled_otherwise: object | None
    measured: _Measured


class _Choice(_Read):
    what: _Name
    options: Annotated[list[_Name], Field(min_length=1, max_length=50)]


class _Setting(_Read):
    setting: dict[str, str]


class SimulationReport(_Read):
    """What is read of one report."""

    kind: Literal["robot_simulation_report"]
    version: Literal[1]
    label: Literal["simulated"]
    firmwares: Annotated[dict[str, _Program], Field(min_length=1, max_length=20)]
    proven_causes: Annotated[list[_Cause], Field(max_length=100)]
    to_stand_through: Annotated[list[_Name], Field(min_length=1, max_length=100)]
    runs: Annotated[list[_Run], Field(min_length=1, max_length=20_000)]
    #: What the design leaves open of how the robot is put together, and the ways that gives.
    choices: Annotated[list[_Choice], Field(max_length=20)] = []
    settings: Annotated[list[_Setting], Field(max_length=MOST_WAYS)] = []

    def ways(self) -> frozenset[str]:
        """Every way the report itself speaks of, whether the robot was tried in it or not.

        A run with a fault put in, or of another program, shows no less that there is such a way.
        """
        of_all = [[(one.what, option) for option in one.options] for one in self.choices]
        made = [dict(one) for one in product(*of_all)] if of_all else []
        made += [one.setting for one in self.settings]
        made += [one.setting for one in self.runs]
        return frozenset(json.dumps(one, sort_keys=True) for one in made)

    def delivered(self) -> str:
        """The name the report gives the program of the run."""
        return next(name for name, one in self.firmwares.items() if one.is_ == DELIVERED)

    def outcomes(self, program: str) -> dict[str, Outcome]:
        """What the robot did with ``program``, by each way it may be put together.

        It stood where it stood through all it was to stand through, and fell where it fell in any
        of that. A test that is missing, or that was made with a fault put in, decides nothing. Nor
        does anything say of a way that nobody tried how the robot would do in it.
        """
        ways: dict[str, dict[str, list[Outcome]]] = defaultdict(lambda: defaultdict(list))
        for one in self.runs:
            if one.firmware != program or one.faults or one.modelled_otherwise is not None:
                continue
            if one.scenario in self.to_stand_through:
                way = json.dumps(one.setting, sort_keys=True)
                ways[way][one.scenario].append(one.measured.outcome.value)
        found: dict[str, Outcome] = {}
        for way, tried in ways.items():
            said = {value for values in tried.values() for value in values}
            whole = set(tried) == set(self.to_stand_through)
            found[way] = (
                "fell"
                if "fell" in said
                else "stood"
                if whole and said == {"stood"}
                else "not decided"
            )
        if not found:
            return found
        untried: dict[str, Outcome] = dict.fromkeys(self.ways() - set(found), "not decided")
        return dict(sorted((untried | found).items()))

    def tried(self, program: str) -> int:
        """In how many of its ways the robot was tried with ``program``."""
        given = {
            json.dumps(one.setting, sort_keys=True)
            for one in self.runs
            if one.firmware == program and one.scenario in self.to_stand_through
        }
        return len(given & set(self.outcomes(program)))


def read_simulation(path: Path) -> SimulationReport:
    """The report in the file ``path``.

    Raises:
        SimulationError: there is none, or it is of a shape this module does not know.
    """
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            msg = "the simulation report is no file of its own, or a very large one"
            raise SimulationError(msg)
        report = SimulationReport.model_validate_json(path.read_bytes())
    except OSError as exc:
        msg = f"the simulation report cannot be read: {exc.strerror}"
        raise SimulationError(msg) from None
    except ValidationError as exc:
        where = ".".join(str(one) for one in exc.errors()[0]["loc"])[:200]
        msg = f"the simulation report is not of the form that is known here, at {where or '.'}"
        raise SimulationError(msg) from None
    if sum(one.is_ == DELIVERED for one in report.firmwares.values()) != 1:
        msg = "the simulation report does not say which program is the run's own"
        raise SimulationError(msg)
    if prod(len(one.options) for one in report.choices) > MOST_WAYS:
        msg = "the simulation report leaves more ways open than anyone can try"
        raise SimulationError(msg)
    if not report.outcomes(report.delivered()):
        msg = "the simulation report has no outcome of the run's own program"
        raise SimulationError(msg)
    return report


def simulated_this_run(report: SimulationReport, work: Work) -> None:
    """Hold that the report is about the wiring and the program this run made, by their bytes.

    Raises:
        SimulationError: no netlist of the run is the one that was simulated, or the sources of
            the program are not the run's, each of them and no other.
    """
    program = report.firmwares[report.delivered()]
    want = program.netlist_sha256
    nets = [name for name in work.names if name.endswith(".net")]
    if not any(hashlib.sha256(work.read(name)).hexdigest() == want for name in nets):
        msg = "the simulation report is about another wiring than this run has"
        raise SimulationError(msg)
    if not program.sources:
        msg = "the simulation report does not list the sources of the run's own program"
        raise SimulationError(msg)
    if not _same_sources({one.path: one.sha256 for one in program.sources}, work):
        msg = "the simulation report is about another program than this run has"
        raise SimulationError(msg)


def _same_sources(given: Mapping[str, str], work: Work) -> bool:
    """Whether ``given`` are the sources of one firmware of the run, seen from one folder of it.

    A report lists them from the folder it was given: the whole design, the firmware, or its src.
    A file that is no part of the program, such as what a build left behind, says nothing.
    """
    for settings in work.names:
        folder = settings.removesuffix("platformio.ini")
        if folder == settings or not (folder == "" or folder.endswith("/")):
            continue
        own = {
            name: hashlib.sha256(work.read(name)).hexdigest()
            for name in work.names
            if name.startswith(folder) and _SOURCE.fullmatch(name.removeprefix(folder))
        }
        above = [folder[: at + 1] for at, letter in enumerate(folder) if letter == "/"]
        for base in ("", *above, f"{folder}src/"):
            told = {
                f"{base}{path}": sha
                for path, sha in given.items()
                if f"{base}{path}".startswith(folder)
                and _SOURCE.fullmatch(f"{base}{path}".removeprefix(folder))
            }
            if own and told == own:
                return True
    return False


def _ways(count: int) -> str:
    return f"{count} way{'' if count == 1 else 's'}"


def _in(count: int, of: int) -> str:
    return "none" if count == 0 else "all of them" if count == of else f"{count}"


def _quoted(text: str) -> str | None:
    """What the report says of a changed program, as a quotation; none where it is no plain text."""
    said = " ".join(text.split())
    if len(said) > MOST_QUOTED or re.search(r"[\u201c\u201d<>\x00-\x1f]|://|www\.", said):
        return None
    return f"\u201c{said}\u201d"


def _changed(report: SimulationReport, before: Mapping[str, Outcome]) -> list[str]:
    """That a changed program made the robot stand where the run's own did not."""
    said: list[str] = []
    for name, one in report.firmwares.items():
        after = report.outcomes(name)
        won = [way for way, value in after.items() if value == "stood" != before.get(way)]
        what = None if one.is_ is None else _quoted(one.is_)
        if name == report.delivered() or not won or what is None:
            continue
        said.append(
            f"The simulation also tried a changed program: {what}. With it the simulated robot "
            f"stood in {len([v for v in after.values() if v == 'stood'])} of {_ways(len(after))}. "
            "The program of this guide is not changed."
        )
    return said


def _causes(report: SimulationReport) -> list[str]:
    """What the simulation showed to be wrong: one change each, with both counts."""
    said: list[str] = []
    for one in report.proven_causes:
        what = _quoted(one.what)
        if what is None or not one.stood_before < one.stood_after <= one.of:
            continue
        said.append(
            f"The simulation showed one cause: {what}. With that one thing changed the simulated "
            f"robot stood in {one.stood_after} of {_ways(one.of)}, and before in "
            f"{one.stood_before or 'none'}."
        )
    return [*said[:MOST_CAUSES], *(["The program of this guide is not changed."] if said else [])]


def _whole(lines: Sequence[str]) -> str:
    """The sentences as one text; of a long one those before the last give way, whole ones."""
    held = [*lines]
    while len(" ".join(held)) > MOST_LETTERS and held[2:]:
        del held[-2]
    return " ".join(held)


def with_simulation(guide: Guide, report: SimulationReport) -> Guide:
    """``guide`` with what the simulation found, first among what was found after the run."""
    found = report.outcomes(report.delivered())
    count = {what: list(found.values()).count(what) for what in ("stood", "fell", "not decided")}
    stood, fell, open_ = count["stood"], count["fell"], count["not decided"]
    many, tried = len(found) > 1, report.tried(report.delivered())
    lines: Sequence[str] = [
        "This was found by a simulation, and not on a real robot.",
        f"The simulated robot was tried in {_ways(tried)} that it may be put together"
        + (", because the design leaves some of its connections open." if many else "."),
        *([f"{len(found) - tried} more of them were not tried."] if tried < len(found) else []),
        f"It stood in {_in(stood, len(found))}, and fell in {_in(fell, len(found))}.",
        *([f"In {_in(open_, len(found))} the simulation could not say."] if open_ else []),
        *(_causes(report) or _changed(report, found)),
    ]
    # A robot that falls in one of the ways it may be put together may be put together that way.
    what: Found
    if fell:
        some = "" if fell == len(found) else f" in {fell} of {_ways(len(found))}"
        what, title = "fell", f"In a simulation the robot fell{some}"
    elif open_:
        some = "" if open_ == len(found) else f" in {open_} of {_ways(len(found))}"
        what, title = "may_fall", f"A simulation could not say whether the robot stands{some}"
    else:
        what = "simulated"
        title = f"In a simulation the robot stood in {stood} of {_ways(len(found))}"
    if many and stood < len(found):
        lines = [*lines, "Nobody has checked which of these ways a real robot has."]
    if what != "simulated":
        lines = [
            *lines,
            f"Keep the battery out. {ASK} what has to change, {FIRST} to any power.",
        ]
    one = FoundAfter(
        what=what,
        title=title,
        text=_whole(lines),
        source=FOUND,
    )
    # The first, so that no long list of findings can push it out.
    return guide.model_copy(update={"found_after": (one, *guide.found_after)[:100]})
