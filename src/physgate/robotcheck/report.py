"""Reads a finished robot simulation report, and refuses one that is not whole.

A report holds one run for each program, each way the robot may be put together and each scenario
that was simulated. A way is one option for each fact that no record settles. A missing run would
read as one that never went wrong, so nothing is told of a report that lacks one. The same goes for
a field that can take something back, such as whether a run counts: null is one of its answers, and
a report without the field is refused.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    ValidationError,
    model_validator,
)

#: The largest report that is read, in bytes. The largest one so far has 14 MB.
MOST_BYTES = 64 * 1024 * 1024

type _Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]
type Setting = dict[str, _Finite | StrictStr]
type Way = tuple[str, ...]


class ReportError(ValueError):
    """The report, or what was asked of it, is refused. The message is one line."""


class _Read(BaseModel):
    """Only the fields named here are read. What else a report holds is left alone."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True, allow_inf_nan=False)


class Firmware(_Read):
    """One program that ran on the simulated board."""

    #: None where the simulator was given a program that its case does not describe.
    says: str | None = Field(alias="is")


class Choice(_Read):
    """A fact that no record settles, with all it may be."""

    what: str
    options: Annotated[list[str], Field(min_length=1)]
    why: str


class AssumedNumber(_Read):
    """A number nobody measured: the usual value, and the span it may lie in."""

    what: str
    value: float
    unit: str
    range: Annotated[list[float], Field(min_length=2, max_length=2)]


class Expect(_Read):
    """What the design wants of a scenario: how it ends, or what the motors do at the end."""

    outcome: Literal["stood", "fell"] | None = None
    motors: Literal["on", "off"] | None = None
    because: str

    @model_validator(mode="after")
    def _one_of_the_two(self) -> Self:
        if (self.outcome is None) == (self.motors is None):
            raise ValueError("it wants exactly one of outcome and motors")
        return self


class Scenario(_Read):
    """What was done to the robot, or why it was not simulated."""

    name: str
    says: str
    expect: Expect | None
    not_simulated: str | None


class Trace(_Read):
    """A trace that left its limit during a run."""

    key: str
    role: str
    what: str
    points: bool
    made_to: bool
    unsound: bool


class Quantity(_Read):
    """A number with its unit."""

    value: float
    unit: str


class Outcome(_Read):
    """How a run ended, in the simulator's word."""

    value: Literal["stood", "fell", "not decided"]
    reason: str


class Measured(_Read):
    """What was seen in a run. A simulated hand holds the robot until its motors run."""

    outcome: Outcome
    spoiled_by: list[str]
    simulated_whole: bool
    #: In the hand or after it. None where they had not come on when the run ended.
    motors_first_acted_after_power_on: Quantity | None
    let_go_after_power_on: Quantity | None
    motors_at_the_end: Literal["on", "off", "no command"] | None


class _Accounted(_Read):
    """A run, with the simulated board's account of what its firmware used."""

    #: What it used that the board does not model. None where the board gave no account.
    firmware_did_what_is_not_modelled: list[str] | None

    @property
    def counts(self) -> bool:
        """Whether the board gave an account and the firmware used nothing it does not model."""
        return self.firmware_did_what_is_not_modelled == []


class OtherChoice(_Accounted):
    """The same run again, with one choice of the model made otherwise."""

    what: str
    outcome: Literal["stood", "fell", "not decided"]
    as_the_design_wants: bool | None
    left: dict[str, str]


class Run(_Accounted):
    """One simulated run."""

    firmware: str
    scenario: str
    setting: Setting
    fell_before_anything_was_done: bool
    #: The report's own answer before other choices of the model were tried; None where it has none.
    as_usually_modelled: bool | None
    left: list[Trace]
    measured: Measured
    #: Left out of a run that was not made again.
    modelled_otherwise_too: list[OtherChoice] = []

    @model_validator(mode="after")
    def _says_why_it_does_not_count(self) -> Self:
        if not self.counts and not self.measured.spoiled_by:
            raise ValueError("a run does not count and does not say why")
        return self


class Sweeps(_Read):
    """Runs of one scenario with other values for the numbers nobody measured."""

    scenario: str | None
    alone: list[Run]
    drawn: list[Run]


class Report(_Read):
    """A finished report, whole."""

    #: The digest of the file's bytes. It is computed here and never read from the file.
    sha256: str
    kind: Literal["robot_simulation_report"]
    version: Literal[1]
    label: Literal["simulated"]
    robot: str
    firmwares: Annotated[dict[str, Firmware], Field(min_length=1)]
    choices: list[Choice]
    assumed_numbers: list[AssumedNumber]
    #: The limits nobody gave, so that no run was held to them.
    no_limit_for: list[str]
    scenarios: list[Scenario]
    shown_setting: dict[str, str]
    tested_further: str | None
    runs: list[Run]
    sweeps: Sweeps
    not_covered: dict[str, str]

    @property
    def facts(self) -> list[str]:
        """The open facts by name, in the report's order."""
        return [choice.what for choice in self.choices]

    def ways(self) -> Iterator[Way]:
        """Each way the robot may be put together: one option for each open fact."""
        return itertools.product(*(choice.options for choice in self.choices))

    def way_of(self, setting: Mapping[str, object]) -> Way:
        """The way a run was put together, from its setting."""
        return tuple(str(setting[fact]) for fact in self.facts)


def _twice(names: Iterable[str]) -> str | None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            return name
        seen.add(name)
    return None


def _named(report: Report, program: str, scenario: str, way: Way) -> str:
    setting = "; ".join(f"{f}={o}" for f, o in zip(report.facts, way, strict=True))
    return ", ".join(part for part in (program, scenario, setting) if part)


def _check_names(report: Report) -> None:
    for where, names in (
        ("choices", report.facts),
        ("assumed_numbers", [number.what for number in report.assumed_numbers]),
        ("scenarios", [scenario.name for scenario in report.scenarios]),
        *((f"the options of {choice.what}", choice.options) for choice in report.choices),
    ):
        name = _twice(names)
        if name is not None:
            raise ReportError(f"{where}: {name} is there twice")


def _is_a_way(report: Report, setting: Mapping[str, object]) -> bool:
    return set(setting) == set(report.facts) and all(
        setting[choice.what] in choice.options for choice in report.choices
    )


def _check_runs(report: Report) -> None:
    simulated = [s.name for s in report.scenarios if s.not_simulated is None]
    if not simulated:
        raise ReportError("the report has no scenario that was simulated")
    found: set[tuple[str, str, Way]] = set()
    for run in report.runs:
        if set(run.setting) != set(report.facts):
            raise ReportError(
                f"a run of {run.firmware}, {run.scenario} does not set each open fact once"
            )
        key = (run.firmware, run.scenario, report.way_of(run.setting))
        announced = run.firmware in report.firmwares and run.scenario in simulated
        if not (announced and _is_a_way(report, run.setting)):
            raise ReportError(f"a run is none the report announces: {_named(report, *key)}")
        if key in found:
            raise ReportError(f"a run is there twice: {_named(report, *key)}")
        found.add(key)
    # The ways are gone through one by one and the first gap ends it, so a report that names
    # facts by the dozen and holds few runs is refused as fast as any other.
    for program, way, scenario in (
        (program, way, scenario)
        for program in report.firmwares
        for way in report.ways()
        for scenario in simulated
    ):
        if (program, scenario, way) not in found:
            raise ReportError(f"a run is missing: {_named(report, program, scenario, way)}")


def _check_alone(report: Report) -> None:
    """Refuses a value tried twice for one number, and a number tried less often than another."""
    if not report.sweeps.alone:
        return
    # A span whose ends are the same gives one value each time.
    one_value = {n.what for n in report.assumed_numbers if n.range[0] == n.range[1]}
    tried: Counter[str] = Counter()
    found: set[tuple[str, object]] = set()
    for run in report.sweeps.alone:
        ((what, value),) = set(run.setting.items()) - set(report.shown_setting.items())
        if (what, value) in found and what not in one_value:
            raise ReportError(f"sweeps.alone: a run is there twice: {what}={value:g}")
        found.add((what, value))
        tried[what] += 1
    for number in report.assumed_numbers:
        if tried[number.what] < max(tried.values()):
            raise ReportError(f"sweeps.alone: {number.what} was not tried as often as the others")


def _check_drawn(report: Report) -> None:
    """Refuses a doubled draw, and programs that were not given the same draws.

    How many draws there were to be stands nowhere in a report, so a draw that every program
    lacks cannot be seen.
    """
    draws: dict[str, set[frozenset[tuple[str, object]]]] = {}
    for run in report.sweeps.drawn:
        for number in report.assumed_numbers:
            if number.what not in run.setting:
                raise ReportError(f"sweeps.drawn: a run does not set {number.what}")
        draw, seen = frozenset(run.setting.items()), draws.setdefault(run.firmware, set())
        if draw in seen:
            raise ReportError(f"sweeps.drawn: a run of {run.firmware} is there twice")
        seen.add(draw)
    first = next(iter(draws.values()), set())
    if any(one != first for one in draws.values()):
        raise ReportError("sweeps.drawn: the programs were not given the same draws")


def _check_sweeps(report: Report) -> None:
    shown, numbers = report.shown_setting, {number.what for number in report.assumed_numbers}
    if not _is_a_way(report, shown):
        raise ReportError("shown_setting is none of the ways the robot may be put together")
    if report.tested_further is not None and report.tested_further not in report.firmwares:
        raise ReportError(f"tested_further names no program: {report.tested_further}")
    simulated = {s.name for s in report.scenarios if s.not_simulated is None}
    for name, runs in (("alone", report.sweeps.alone), ("drawn", report.sweeps.drawn)):
        for run in runs:
            where = f"sweeps.{name}"
            if run.scenario != report.sweeps.scenario or run.scenario not in simulated:
                raise ReportError(f"{where}: a run is of another scenario: {run.scenario}")
            if run.firmware not in report.firmwares:
                raise ReportError(f"{where}: a run is of no program: {run.firmware}")
            if any(run.setting.get(fact) != option for fact, option in shown.items()):
                raise ReportError(f"{where}: a run is not in the shown way")
            others = set(run.setting) - set(shown)
            if not others <= numbers:
                raise ReportError(f"{where}: no assumed number: {', '.join(others - numbers)}")
            if any(isinstance(run.setting[other], str) for other in others):
                raise ReportError(f"{where}: an assumed number is set to a text")
            if name == "alone" and (len(others) != 1 or run.firmware != report.tested_further):
                raise ReportError(f"{where}: a run does not change one number of one program")
    _check_alone(report)
    _check_drawn(report)


def _no_number(text: str) -> NoReturn:
    raise ValueError(f"{text} is no number")


def _bytes(path: Path) -> bytes:
    try:
        if not path.is_file():
            raise ReportError("the report is no file")
        with path.open("rb") as source:
            data = source.read(MOST_BYTES + 1)
    except OSError as error:
        raise ReportError(f"the report cannot be read: {error.strerror}") from error
    if len(data) > MOST_BYTES:
        raise ReportError(f"the report is larger than {MOST_BYTES // 1024**2} MiB")
    return data


def _first_fault(error: ValidationError) -> str:
    fault = error.errors(include_url=False, include_input=False, include_context=False)[0]
    where = ".".join(map(str, fault["loc"])) or "the report"
    return f"{where}: {fault['msg']}"


def read_report(path: Path) -> Report:
    """The report at ``path``, or a :class:`ReportError` that says what is wrong with it."""
    data = _bytes(path)
    try:
        raw: Any = json.loads(data.decode("utf-8"), parse_constant=_no_number)
    except (ValueError, RecursionError) as error:
        raise ReportError(f"the report is no JSON: {error}") from error
    if not isinstance(raw, dict):
        raise ReportError("the report is no JSON object")
    try:
        report = Report.model_validate({**raw, "sha256": hashlib.sha256(data).hexdigest()})
    except ValidationError as error:
        raise ReportError(_first_fault(error)) from error
    _check_names(report)
    _check_runs(report)
    _check_sweeps(report)
    return report
