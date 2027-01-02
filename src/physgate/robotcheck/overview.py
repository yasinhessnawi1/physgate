"""What the runs of a report showed, counted in plain words. No answer to whether that is enough.

A run's own verdict in the report is not repeated: it already leans on limits the simulator's
makers chose, and it is taken back where another choice of the model disagrees. Only what was
seen is told here, and a run that shows nothing of a scenario says so in its word.

What the report takes back is taken back here too. A run whose firmware used something the
simulated board does not model, or of which the board gave no account, does not count: no limit,
fact, number or other choice is put forward from it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from physgate.robotcheck.report import Expect, Report, ReportError, Run, Scenario

type Word = Literal[
    "stood",
    "stood, not all checked",
    "stood, a part off its limit",
    "motors off",
    "motors on",
    "fell",
    "fell, no account from the board",
    "fell before the test",
    "cut short",
    "chip or self-check failed",
    "motors never came on",
    "held to the end",
    "not decided",
]
type Counts = dict[Word, int]

#: The order the words are told in.
WORDS: tuple[Word, ...] = (
    "stood",
    "stood, not all checked",
    "stood, a part off its limit",
    "motors off",
    "motors on",
    "fell",
    "fell, no account from the board",
    "fell before the test",
    "cut short",
    "chip or self-check failed",
    "motors never came on",
    "held to the end",
    "not decided",
)
#: Words for a robot that did not fall. Of these every limit it left is told.
_UPRIGHT: frozenset[Word] = frozenset(
    {
        "stood",
        "stood, not all checked",
        "stood, a part off its limit",
        "motors off",
        "motors on",
    }
)
#: How the robot stood, which is told of a robot that fell in the end too.
LIMITS_OF_STANDING = frozenset({"drift", "turned", "rocking"})
_FRICTION = "motor.friction_torque"
#: How the simulator begins its notes: on a run it did not simulate to its end, and on a chip that
#: restarted or a program whose check of itself failed. Any other note blames neither of the two.
CUT_SHORT = "cut short"
CHIP_OR_CHECK = ("the chip reset itself", "the firmware's own self-check")


class _Told(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OtherChoices(_Told):
    """What became of a scenario when one choice of the model was made otherwise."""

    #: The ways in which the run counts, the report decides it, and it was made again.
    ways_compared: int
    of: int
    changed_by: list[str]
    #: The choices with which the run made again does not count. Nothing is compared with these.
    do_not_count: list[str]


class ScenarioSeen(_Told):
    """What one program did in one scenario, over the ways that are counted."""

    name: str
    says: str
    wants: dict[str, str] | None
    counts: Counts
    #: The runs whose firmware used nothing the simulated board does not model, by its account.
    runs_that_count: int
    #: What the simulator noted against a run, and in how many of the runs. These runs are counted
    #: above by what the robot did, where that was seen.
    noted: dict[str, int]
    other_choices: OtherChoices
    #: The limits left in the runs that count, each with the report's words for it.
    limits_left: dict[str, str]


class FactSeen(_Told):
    """What each option of an open fact showed."""

    what: str
    splits: bool
    by_option: dict[str, Counts]


class At(_Told):
    """What was seen with a number at one value."""

    value: float
    word: Word


class NumberAlone(_Told):
    """A number nobody measured that changes what is seen when it alone is changed."""

    what: str
    unit: str
    values: list[At]


class ProgramSeen(_Told):
    """What one program did."""

    name: str
    says: str | None = Field(serialization_alias="is")
    #: By the record of every run counted here, in the hand and after it.
    motors_never_came_on: bool
    #: What its runs counted here used that the simulated board does not model.
    used_unmodelled: list[str]
    scenarios: list[ScenarioSeen]
    #: Empty where a run of the scenario they are told for does not count.
    facts: list[FactSeen]
    draws: Counts | None
    one_number_alone: list[NumberAlone]


class NotSimulated(_Told):
    """A scenario that was not simulated, and why."""

    name: str
    says: str
    reason: str


class Overview(_Told):
    """All the page tells."""

    format: Literal["physgate.robotcheck_overview/1"] = "physgate.robotcheck_overview/1"
    label: Literal["simulated"] = "simulated"
    report_sha256: str
    robot: str
    supposed: dict[str, str]
    because: str | None
    #: The ways that agree with what is supposed, and all of them.
    ways: int
    of_ways: int
    #: Whether the usual settings take the motors as free of friction, by the report's own number.
    usual_motors_free_of_friction: bool
    #: The limits nobody gave, by the report's names for them.
    no_limit_for: list[str]
    #: The one way the draws and the single numbers ran in, whether it is among those counted, and
    #: the scenario they ran.
    shown_way: dict[str, str]
    shown_way_is_counted: bool
    swept_scenario: str | None
    #: The scenario the open facts are told for.
    facts_scenario: str | None
    programs: list[ProgramSeen]
    not_simulated: list[NotSimulated]
    not_covered: dict[str, str]


def _noted(run: Run) -> list[str]:
    return [text for text in run.measured.spoiled_by if not text.startswith(CUT_SHORT)]


def _never_came_on(run: Run) -> bool:
    """Whether a run shows that the motors never ran, in the hand or after it.

    A robot that was held to the end may have had its motors running in the hand, and a run that
    was cut short does not show what they would have done.
    """
    measured = run.measured
    return measured.simulated_whole and measured.motors_first_acted_after_power_on is None


def word_of(run: Run, wants: Expect | None, limits_missing: bool) -> Word:
    """The one word for what a run showed. The first that fits is taken.

    A run whose firmware used what the board does not model shows neither a fall nor standing of
    the real one. Else a fall that was seen is a fall whatever came after it. Motors are another
    matter: what they are at the end is known only of a run that was simulated to its end.
    """
    if run.firmware_did_what_is_not_modelled:
        return "not decided"
    measured = run.measured
    asks_motors = wants is not None and wants.motors is not None
    let_go = measured.let_go_after_power_on is not None
    if let_go and run.fell_before_anything_was_done:
        return "fell before the test"
    if let_go and measured.outcome.value == "fell" and not asks_motors:
        return "fell" if run.counts else "fell, no account from the board"
    noted = _noted(run)
    if not measured.simulated_whole or len(noted) < len(measured.spoiled_by):
        return "cut short"
    if not run.counts:
        return "not decided"
    if not let_go:
        return "motors never came on" if _never_came_on(run) else "held to the end"
    if noted:
        known = all(text.startswith(CHIP_OR_CHECK) for text in noted)
        return "chip or self-check failed" if known else "not decided"
    if asks_motors:
        # None here means that the robot was not fine before the scenario did anything to it, that
        # its motors were off already, or that a limit is missing. The report gives no answer then.
        if run.as_usually_modelled is None:
            return "not decided"
        if measured.motors_at_the_end == "off":
            return "motors off"
        return "motors on" if measured.motors_at_the_end == "on" else "not decided"
    if measured.outcome.value != "stood":
        return measured.outcome.value
    if any(trace.points and trace.unsound for trace in run.left):
        return "stood, a part off its limit"
    # A robot that was to stand and did gets no answer where something was not looked at.
    if limits_missing or wants is not None and run.as_usually_modelled is None:
        return "stood, not all checked"
    return "stood"


def _counted(words: Iterable[Word]) -> Counts:
    found = Counter(words)
    return {word: found[word] for word in WORDS if found[word]}


def _changed_by(run: Run, wants: Expect | None) -> set[str]:
    """The other choices that count and came to something else than the run did."""
    others = [other for other in run.modelled_otherwise_too if other.counts]
    if wants is not None and wants.motors is not None:
        return {o.what for o in others if o.as_the_design_wants != run.as_usually_modelled}
    return {other.what for other in others if other.outcome != run.measured.outcome.value}


def _limits_left(runs: Iterable[tuple[Run, Word]]) -> dict[str, str]:
    """The limits left in the runs that count: all of a robot that did not fall.

    Of one that fell only how it stood is told, since a fall itself leaves the others. What the
    scenario made the robot do is left out, and so is a part's own trace, which has its word.
    """
    left: dict[str, str] = {}
    for run, word in runs:
        if not run.counts:
            continue
        upright = word in _UPRIGHT
        for trace in run.left:
            if not (trace.points or trace.made_to) and (upright or trace.key in LIMITS_OF_STANDING):
                left[trace.key] = trace.what
        for other in run.modelled_otherwise_too:
            if other.counts:
                all_told = upright and other.outcome != "fell"
                left |= {
                    key: what
                    for key, what in other.left.items()
                    if all_told or key in LIMITS_OF_STANDING
                }
    return dict(sorted(left.items()))


def _scenario(scenario: Scenario, runs: list[Run], limits_missing: bool) -> ScenarioSeen:
    words = [word_of(run, scenario.expect, limits_missing) for run in runs]
    # Where the report has no answer for the run itself, it names nothing that would change it.
    tried = [
        run
        for run in runs
        if run.counts and run.as_usually_modelled is not None and run.modelled_otherwise_too
    ]
    changed = set[str]().union(*(_changed_by(run, scenario.expect) for run in tried))
    silent = {o.what for run in tried for o in run.modelled_otherwise_too if not o.counts}
    return ScenarioSeen(
        name=scenario.name,
        says=scenario.says,
        wants=scenario.expect.model_dump(exclude_none=True) if scenario.expect else None,
        counts=_counted(words),
        runs_that_count=sum(run.counts for run in runs),
        noted=dict(sorted(Counter(text for run in runs for text in _noted(run)).items())),
        other_choices=OtherChoices(
            ways_compared=len(tried),
            of=len(runs),
            changed_by=sorted(changed),
            do_not_count=sorted(silent),
        ),
        limits_left=_limits_left(zip(runs, words, strict=True)),
    )


def _facts(
    report: Report, first: Scenario | None, supposed: Mapping[str, str], runs: list[Run]
) -> list[FactSeen]:
    """What each option of each open fact showed in the scenario ``first``.

    Nothing where a run of it does not count: a difference could then be the missing run's.
    """
    if first is None or not all(run.counts for run in runs if run.scenario == first.name):
        return []
    missing = bool(report.no_limit_for)
    found = []
    for choice in report.choices:
        if choice.what in supposed:
            continue
        by_option = {
            option: _counted(
                word_of(run, first.expect, missing)
                for run in runs
                if run.scenario == first.name and run.setting[choice.what] == option
            )
            for option in choice.options
        }
        counts = list(by_option.values())
        splits = any(one != counts[0] for one in counts)
        found.append(FactSeen(what=choice.what, splits=splits, by_option=by_option))
    return found


def _first_to_end(scenarios: Iterable[Scenario]) -> Scenario | None:
    """The first simulated scenario that is to end some way: the one the facts are told for."""
    return next(
        (
            scenario
            for scenario in scenarios
            if scenario.not_simulated is None
            and scenario.expect is not None
            and scenario.expect.outcome is not None
        ),
        None,
    )


def _alone(report: Report, wants: Expect | None) -> list[NumberAlone]:
    """The numbers that change the word when each alone is changed, with every value tried.

    The usual value is among them, from the plain run, where the sweep did not try it: else a
    number that shows another word at every value tried would look as if it changed nothing. A
    run that does not count is told at its value and changes nothing.
    """
    missing = bool(report.no_limit_for)
    usual = next(
        (
            run
            for run in report.runs
            if run.firmware == report.tested_further
            and run.scenario == report.sweeps.scenario
            and run.setting == report.shown_setting
        ),
        None,
    )
    found = []
    for number in report.assumed_numbers:
        tried = {
            float(run.setting[number.what]): run
            for run in report.sweeps.alone
            if number.what in run.setting
        }
        if tried and usual is not None:
            tried.setdefault(number.value, usual)
        if len({word_of(run, wants, missing) for run in tried.values() if run.counts}) > 1:
            values = [
                At(value=value, word=word_of(tried[value], wants, missing))
                for value in sorted(tried)
            ]
            found.append(NumberAlone(what=number.what, unit=number.unit, values=values))
    return found


def _check_supposed(report: Report, supposed: Mapping[str, str], because: str | None) -> None:
    options = {choice.what: choice.options for choice in report.choices}
    for fact, option in supposed.items():
        if fact not in options:
            known = ", ".join(options) or "none"
            raise ReportError(f"--suppose: {fact} is no open fact of this report: {known}")
        if option not in options[fact]:
            known = "; ".join(options[fact])
            raise ReportError(f"--suppose: {option} is no option of {fact}: {known}")
    if supposed and not (because and because.strip()):
        raise ReportError("--suppose needs --because with the reason")
    if because is not None and not supposed:
        raise ReportError("--because gives the reason for a --suppose, and there is none")


def overview(report: Report, suppose: Mapping[str, str], because: str | None) -> Overview:
    """What the report's runs showed in the ways that agree with ``suppose``."""
    _check_supposed(report, suppose, because)
    counted = [
        run
        for run in report.runs
        if all(run.setting[fact] == option for fact, option in suppose.items())
    ]
    all_ways = list(report.ways())
    ways = [
        way
        for way in all_ways
        if all(way[report.facts.index(fact)] == option for fact, option in suppose.items())
    ]
    shown_counts = report.way_of(report.shown_setting) in ways
    swept = next((s for s in report.scenarios if s.name == report.sweeps.scenario), None)
    swept_wants = swept.expect if swept is not None else None
    first = _first_to_end(report.scenarios)
    missing = bool(report.no_limit_for)
    programs = []
    for name, firmware in report.firmwares.items():
        runs = [run for run in counted if run.firmware == name]
        draws = [
            word_of(run, swept_wants, missing)
            for run in report.sweeps.drawn
            if run.firmware == name
        ]
        programs.append(
            ProgramSeen(
                name=name,
                says=firmware.says,
                motors_never_came_on=bool(runs)
                and all(run.counts and _never_came_on(run) for run in runs),
                used_unmodelled=sorted(
                    {used for run in runs for used in run.firmware_did_what_is_not_modelled or ()}
                ),
                scenarios=[
                    _scenario(
                        scenario, [run for run in runs if run.scenario == scenario.name], missing
                    )
                    for scenario in report.scenarios
                    if scenario.not_simulated is None
                ],
                facts=_facts(report, first, suppose, runs),
                draws=_counted(draws) if draws and shown_counts else None,
                one_number_alone=(
                    _alone(report, swept_wants)
                    if name == report.tested_further and shown_counts
                    else []
                ),
            )
        )
    return Overview(
        report_sha256=report.sha256,
        robot=report.robot,
        supposed=dict(suppose),
        because=because,
        ways=len(ways),
        of_ways=len(all_ways),
        usual_motors_free_of_friction=any(
            number.what == _FRICTION and number.value == 0 for number in report.assumed_numbers
        ),
        no_limit_for=report.no_limit_for,
        shown_way=report.shown_setting,
        shown_way_is_counted=shown_counts,
        swept_scenario=report.sweeps.scenario,
        facts_scenario=first.name if first is not None else None,
        programs=programs,
        not_simulated=[
            NotSimulated(name=s.name, says=s.says, reason=s.not_simulated)
            for s in report.scenarios
            if s.not_simulated is not None
        ],
        not_covered=report.not_covered,
    )
