"""What a separate simulation of the robot found, after the run and beside its record.

The report is another program's of this repository. It says of each program it tried, and of each
way the robot may be put together that the design leaves open, whether the simulated robot stood,
fell, or neither could be said. Those outcomes are all that is taken from it, of the program as
the finished design has it: they are counted here, and every sentence is written here.

A program that was changed after the design was finished is another robot, so its outcomes are said
to be that one's. What was changed is quoted, for it is the one thing a person who mends the
design needs: with the change the robot stood where it had not. The guide's own program is never
the changed one.

The report has no name or number for its form yet, and states no cause as proven. So what is read
is held to the shape it has now, a report of another shape is refused before a call is made, and
where the report only points at what to look at first, nothing is said of it here.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from physgate.build.guide.schema import FoundAfter, FromSimulation, Guide
from physgate.build.guide.stops import ASK, FIRST
from physgate.build.guide.writer.work import Work

#: Such a report holds the traces of hundreds of runs, a few megabytes in all.
MAX_BYTES = 64 * 1024 * 1024
FOUND = FromSimulation(kind="found_after_the_run_by_a_simulation")
#: What the report calls the program of the run, and never a changed one.
DELIVERED = "the program as the finished design has it"
#: The longest description of a changed program that is quoted.
MOST_QUOTED = 300
Outcome = Literal["stood", "fell", "not decided"]


class SimulationError(ValueError):
    """The report is none this module reads, or none of this run: why, in words."""


class _Read(BaseModel):
    # The rest of the report is not read, and not refused either.
    model_config = ConfigDict(frozen=True, extra="ignore", strict=True, allow_inf_nan=False)


_Name = Annotated[str, Field(min_length=1, max_length=200)]
_Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class _Program(_Read):
    is_: Annotated[str, Field(alias="is", min_length=1, max_length=2_000)]
    netlist_sha256: _Sha256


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


class SimulationReport(_Read):
    """What is read of one report."""

    label: Literal["simulated"]
    firmwares: Annotated[dict[str, _Program], Field(min_length=1, max_length=20)]
    to_stand_through: Annotated[list[_Name], Field(min_length=1, max_length=100)]
    runs: Annotated[list[_Run], Field(min_length=1, max_length=20_000)]

    def delivered(self) -> str:
        """The name the report gives the program of the run."""
        return next(name for name, one in self.firmwares.items() if one.is_ == DELIVERED)

    def outcomes(self, program: str) -> dict[str, Outcome]:
        """What the robot did with ``program``, by each way it may be put together.

        It stood where it stood through all it was to stand through, and fell where it fell in any
        of that. A test that is missing, or that was made with a fault put in, decides nothing.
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
        return found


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
    if not report.outcomes(report.delivered()):
        msg = "the simulation report has no outcome of the run's own program"
        raise SimulationError(msg)
    return report


def simulated_this_run(report: SimulationReport, work: Work) -> None:
    """Hold that the report is about the wiring this run made, by the bytes of its netlist.

    Raises:
        SimulationError: no netlist of the run is the one that was simulated.
    """
    want = report.firmwares[report.delivered()].netlist_sha256
    nets = [name for name in work.names if name.endswith(".net")]
    if not any(hashlib.sha256(work.read(name)).hexdigest() == want for name in nets):
        msg = "the simulation report is about another wiring than this run has"
        raise SimulationError(msg)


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
        what = _quoted(one.is_)
        if name == report.delivered() or not won or what is None:
            continue
        said.append(
            f"The simulation also tried a changed program: {what}. With it the simulated robot "
            f"stood in {len([v for v in after.values() if v == 'stood'])} of {_ways(len(after))}. "
            "The program of this guide is not changed."
        )
    return said


def with_simulation(guide: Guide, report: SimulationReport) -> Guide:
    """``guide`` with what the simulation found, first among what was found after the run."""
    found = report.outcomes(report.delivered())
    count = {what: list(found.values()).count(what) for what in ("stood", "fell", "not decided")}
    stood, fell, open_ = count["stood"], count["fell"], count["not decided"]
    many = len(found) > 1
    lines: Sequence[str] = [
        "This was found by a simulation, and not on a real robot.",
        f"The simulated robot was tried in {_ways(len(found))} that it may be put together"
        + (", because the design leaves some of its connections open." if many else "."),
        f"It stood in {_in(stood, len(found))}, and fell in {_in(fell, len(found))}.",
        *([f"In {_in(open_, len(found))} the simulation could not say."] if open_ else []),
        *_changed(report, found),
    ]
    stops = stood == 0 and fell > 0
    if stops:
        title = "In a simulation the robot fell"
        lines = [
            *lines,
            f"Keep the battery out. {ASK} what has to change, {FIRST} to any power.",
        ]
    elif stood:
        title = f"In a simulation the robot stood in {stood} of {_ways(len(found))}"
        lines = [*lines, "Nobody has checked which of these ways a real robot has."]
    else:
        title = "A simulation could not say whether the robot stands"
    one = FoundAfter(
        what="fell" if stops else "simulated",
        title=title,
        text=" ".join(lines)[:1200],
        source=FOUND,
    )
    # The first, so that no long list of findings can push it out.
    return guide.model_copy(update={"found_after": (one, *guide.found_after)[:100]})
