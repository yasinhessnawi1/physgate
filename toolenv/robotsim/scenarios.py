r"""A robot's scenarios, run under every way it may be put together, and the report on them.

A case is a file of the robot's own: its scenarios with their figures, what the design wants of
each, and the limits its roles set, every figure with its unit and source. Each scenario runs
with each firmware under every combination of the settings nobody states (which way a motor
turns, which encoder channel leads, how the sensor sits). Under the setting where most of it
stands, everything is run again with what only the model decides chosen otherwise, and one
scenario with one part at a time broken on purpose, and over the ranges of the assumed numbers,
the drawn ones from a fixed seed.

Run on the tool environment's interpreter::

    python -B -I scenarios.py --case case.json --built built/programs.json \
        --firmware delivered --firmware corrected --out report

``--built`` is the record of the harness's contained build of the case's programs
(``python -m physgate.build.firmware.programs``); nothing is built here. ``NAME=ELF`` takes a
finished program instead, and nothing then binds it to any sources.

It writes ``report.json`` for machines and ``report.html`` for people. Everything in them is
simulated: they advise a person and prove nothing of the built robot. It imports nothing of the
harness.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import random
import sys
import tempfile
from collections.abc import Callable, Collection, Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from multiprocessing import get_context
from typing import Any

import mujoco

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import read_robot  # noqa: E402 - the line above finds it
from causes import (  # noqa: E402
    Cause,
    Program,
    proven_causes,
    read_built,
    read_causes,
    read_programs,
)
from faults import FAULTS, broken  # noqa: E402
from loop import (  # noqa: E402
    FELL,
    FILTER_SHAPES,
    MAX_SECONDS,
    NOT_SHOWN,
    STOOD,
    UPRIGHT_DEG,
    Lay,
    Lift,
    Pack,
    Push,
    digests,
    simulate,
)
from quantities import Reader, RobotError, beside, fields, is_number, read_json  # noqa: E402
from report import write_page  # noqa: E402
from traces import LIMITS, Traces, read_limits  # noqa: E402
from verdict import (  # noqa: E402
    agreed,
    counts,
    crossed,
    fell_before,
    in_part,
    judge,
    may_point,
    never_acted,
    notices,
    pointer,
    recovered,
    shared,
    turned_round,
)
from wiring import read_wiring  # noqa: E402

VERSION = 1
#: What report.json is, for a program that reads it; a change of its form gets a new version.
REPORT_KIND, REPORT_VERSION = "robot_simulation_report", 1
MAX_RUNS = 5000
#: A run ends this long after a fall: long enough to see the motors cut out.
AFTER_FALL_S = 2.0
#: What only the model decides and no source settles: how contacts give and what rubs, each
#: number taken at both ends of its range, the shape of the sensor's filter, and how firm a hand
#: is.
UNSETTLED = (
    "contacts.stiffness_time", "contacts.friction", "wheels.friction",
    "wheels.rolling_resistance", "motor.friction_torque",
)  # fmt: skip
HANDS = (0.5, 2.0)
#: How often the gap between a value that is fine and one that is not is halved.
HALVINGS = 6
_MOVES = {"the whole robot": False, "the tilt alone": True}


@dataclass(frozen=True)
class Scenario:
    """One thing that is done to the robot, in SI, and what the design wants of it."""

    name: str
    says: str
    seconds: float = 0.0
    tilt: float = 0.0
    pushes: tuple[Push, ...] = ()
    pack: tuple[Pack, ...] = ()
    lay: Lay | None = None
    expect: dict[str, str] | None = None
    not_simulated: str | None = None


@dataclass(frozen=True)
class Compare:
    """All programs side by side: one long run each, for several sets of assumed numbers."""

    scenario: Scenario
    after_s: tuple[float, ...]
    settings: tuple[tuple[str, dict[str, float]], ...]


@dataclass(frozen=True)
class LongRuns:
    """One long run for each pair of values of two assumed numbers, for some of the programs."""

    firmwares: tuple[str, ...]
    scenario: Scenario
    after_s: tuple[float, ...]
    #: Each number's name, with its values and a few words on each.
    down: tuple[str, tuple[tuple[float, str], ...]]
    across: tuple[str, tuple[tuple[float, str], ...]]


@dataclass(frozen=True)
class Otherwise:
    """One thing about the start, or some assumed numbers, chosen otherwise."""

    says: str
    numbers: dict[str, float]
    #: What of the hand is otherwise (:class:`loop.Lift`'s fields).
    hand: dict[str, float | bool]


@dataclass(frozen=True)
class InTheHand:
    """One program's long runs with the hand that starts it, or what is in it, otherwise."""

    firmware: str
    scenario: Scenario
    after_s: tuple[float, ...]
    under: tuple[Otherwise, ...]
    runs: tuple[Otherwise, ...]


@dataclass(frozen=True)
class WaysAgain:
    """Every way one program's robot may be put together, again under other settings."""

    firmware: str
    scenario: str
    under: tuple[Otherwise, ...]


@dataclass(frozen=True)
class Case:
    """Everything a case file asks for."""

    robot: str
    netlist: str
    scenarios: list[Scenario]
    limits: dict[str, dict[str, Any]]
    fault: str | None
    sweep: str | None
    grid: list[tuple[str, list[float]]] = field(default_factory=list)
    alone: int = 0
    drawn: int = 0
    seed: int = 0
    #: A second scenario in which a number must be fine too, beside the swept one.
    fine: str | None = None
    #: What each firmware is, and what it was built from.
    firmwares: dict[str, Program] = field(default_factory=dict)
    causes: list[Cause] = field(default_factory=list)
    #: Several assumed numbers changed together, each a run of the swept scenarios.
    together: list[dict[str, float]] = field(default_factory=list)
    compare: Compare | None = None
    #: The program that is broken and swept; None takes the one that stood through most.
    further: str | None = None
    long_runs: LongRuns | None = None
    in_the_hand: InTheHand | None = None
    ways_again: WaysAgain | None = None
    #: What the case says of what was simulated, and how to check a thing on this very robot.
    notes: list[str] = field(default_factory=list)
    checks: dict[str, str] = field(default_factory=dict)


def _text(raw: Any, where: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise RobotError(f"{where} is not a few words")
    return raw


def _list(raw: Any, where: str) -> list[Any]:
    if not isinstance(raw, list):
        raise RobotError(f"{where} is not a list")
    return raw


def _expect(raw: Any, where: str) -> dict[str, str]:
    given = fields(raw, where, ("because",), ("outcome", "motors"))
    wanted = {"outcome": (STOOD, FELL), "motors": ("on", "off")}
    _text(given["because"], f"{where}.because")
    if len(given) != 2:
        raise RobotError(f"{where} wants one thing: an outcome or the motors")
    for name, allowed in wanted.items():
        if name in given and given[name] not in allowed:
            raise RobotError(f"{where}.{name} is not one of {', '.join(allowed)}")
    return dict(given)


def _scenario(raw: Any, where: str, reader: Reader) -> Scenario:
    given = fields(
        raw,
        where,
        ("name", "says"),
        ("seconds", "tilt", "pushes", "pack", "lay", "expect", "not_simulated"),
    )
    name, says = (_text(given[key], f"{where}.{key}") for key in ("name", "says"))
    if "not_simulated" in given:
        if set(given) != {"name", "says", "not_simulated"}:
            raise RobotError(f"{where} is not simulated and still says how")
        why = _text(given["not_simulated"], f"{where}.not_simulated")
        return Scenario(name, says, not_simulated=why)
    if "seconds" not in given:
        raise RobotError(f"{where}.seconds is missing")

    def number(value: Any, place: str, dimension: str, *, signed: bool = False) -> float:
        low = -math.inf if signed else 0.0
        return reader.number(value, f"{where}.{place}", dimension, low=low)

    pushes = []
    for at, push in enumerate(_list(given.get("pushes", []), f"{where}.pushes")):
        place = f"pushes[{at}]"
        fields(push, f"{where}.{place}", ("after", "tilt_rate", "moves"))
        if push["moves"] not in _MOVES:
            raise RobotError(f"{where}.{place}.moves is not one of {', '.join(_MOVES)}")
        pushes.append(
            Push(
                number(push["after"], f"{place}.after", "time"),
                number(push["tilt_rate"], f"{place}.tilt_rate", "angular rate", signed=True),
                _MOVES[push["moves"]],
            )
        )
    pack = []
    for at, change in enumerate(_list(given.get("pack", []), f"{where}.pack")):
        place = f"pack[{at}]"
        fields(change, f"{where}.{place}", ("after", "voltage"))
        pack.append(
            Pack(
                number(change["after"], f"{place}.after", "time"),
                number(change["voltage"], f"{place}.voltage", "voltage"),
            )
        )
    lay = None
    if "lay" in given:
        hand = fields(given["lay"], f"{where}.lay", ("after", "tilt", "over", "held"))
        lay = Lay(
            number(hand["after"], "lay.after", "time"),
            number(hand["tilt"], "lay.tilt", "angle", signed=True),
            number(hand["over"], "lay.over", "time"),
            number(hand["held"], "lay.held", "time"),
        )
        if lay.over_s <= 0:
            raise RobotError(f"{where}.lay.over is no time at all")
    return Scenario(
        name,
        says,
        seconds=number(given["seconds"], "seconds", "time"),
        tilt=number(given["tilt"], "tilt", "angle", signed=True) if "tilt" in given else 0.0,
        pushes=tuple(pushes),
        pack=tuple(pack),
        lay=lay,
        expect=_expect(given["expect"], f"{where}.expect") if "expect" in given else None,
    )


def read_case(path: str) -> Case:
    """The case at ``path``; the robot's description and drawing lie beside it."""
    raw = fields(
        read_json(path, "case"),
        "case",
        ("robotsim_case", "robot", "netlist", "scenarios", "limits"),
        (
            "faults",
            "sweeps",
            "firmwares",
            "causes",
            "side_by_side",
            "tested_further",
            "long_runs",
            "in_the_hand",
            "ways_again",
            "notes",
            "checks",
        ),  # fmt: skip
    )
    if raw["robotsim_case"] != VERSION:
        raise RobotError(f"case.robotsim_case is not {VERSION}")
    reader = Reader()
    found = [
        _scenario(given, f"scenarios[{at}]", reader)
        for at, given in enumerate(_list(raw["scenarios"], "scenarios"))
    ]
    if reader.assumed:
        raise RobotError(f"{reader.assumed[0]['what']} is assumed: a scenario's figures are chosen")
    names = [scenario.name for scenario in found]
    simulated = [scenario.name for scenario in found if scenario.not_simulated is None]
    if len(set(names)) != len(names) or not simulated:
        raise RobotError("scenarios holds none to simulate, or two of one name")

    def among(value: Any, where: str) -> str:
        if value not in simulated:
            raise RobotError(f"{where} is not the name of a simulated scenario")
        return str(value)

    fault = sweep = fine = None
    grid: list[tuple[str, list[float]]] = []
    together: list[dict[str, float]] = []
    alone = drawn = seed = 0
    if "faults" in raw:
        given = fields(raw["faults"], "faults", ("scenario",))
        fault = among(given["scenario"], "faults.scenario")
    if "sweeps" in raw:
        given = fields(
            raw["sweeps"],
            "sweeps",
            ("scenario",),
            ("grid", "alone", "random", "fine_scenario", "together"),
        )
        sweep = among(given["scenario"], "sweeps.scenario")
        fine = among(given.get("fine_scenario", sweep), "sweeps.fine_scenario")
        for at, axis in enumerate(_list(given.get("grid", []), "sweeps.grid")):
            where = f"sweeps.grid[{at}]"
            fields(axis, where, ("what", "values"))
            values = _list(axis["values"], f"{where}.values")
            if not values or not all(map(is_number, values)):
                raise RobotError(f"{where}.values are not numbers")
            grid.append((_text(axis["what"], f"{where}.what"), values))
        if len(grid) not in (0, 2):
            raise RobotError("sweeps.grid has two assumed numbers, or is left out")
        for at, numbers in enumerate(_list(given.get("together", []), "sweeps.together")):
            together.append(_numbers(numbers, f"sweeps.together[{at}]"))
        if "alone" in given:
            alone = given["alone"]
            if type(alone) is not int or not 2 <= alone <= 9:
                raise RobotError("sweeps.alone is not a whole number of values from 2 to 9")
        if "random" in given:
            chance = fields(given["random"], "sweeps.random", ("runs", "seed"))
            drawn, seed = chance["runs"], chance["seed"]
            if type(drawn) is not int or type(seed) is not int or not 0 < drawn <= MAX_RUNS:
                raise RobotError("sweeps.random.runs and seed are not whole numbers")
    netlist = beside(path, raw["netlist"], "case.netlist")
    programs = read_programs(raw.get("firmwares", {}), path)

    def program(value: Any, where: str, *, lifted: bool = False) -> str:
        if value not in programs:
            raise RobotError(f"{where} is no program of the case")
        if lifted and programs[value].start is None:
            raise RobotError(f"{where} is not started by a hand")
        return str(value)

    long_runs = in_the_hand = ways_again = None
    if "long_runs" in raw:
        where = "long_runs"
        given = fields(raw[where], where, ("firmwares", "seconds", "after", "down", "across"))
        names = _list(given["firmwares"], f"{where}.firmwares")
        scenario, after = _left_alone(given, where)
        long_runs = LongRuns(
            tuple(program(n, f"{where}.firmwares[{at}]") for at, n in enumerate(names)),
            scenario, after, _axis(given["down"], f"{where}.down"),
            _axis(given["across"], f"{where}.across"),
        )  # fmt: skip
    if "in_the_hand" in raw:
        where = "in_the_hand"
        given = fields(raw[where], where, ("firmware", "seconds", "after", "under", "runs"))
        scenario, after = _left_alone(given, where)
        in_the_hand = InTheHand(
            program(given["firmware"], f"{where}.firmware", lifted=True), scenario, after,
            _otherwise(given["under"], f"{where}.under"),
            _otherwise(given["runs"], f"{where}.runs"),
        )  # fmt: skip
    if "ways_again" in raw:
        where = "ways_again"
        given = fields(raw[where], where, ("firmware", "scenario", "under"))
        ways_again = WaysAgain(
            program(given["firmware"], f"{where}.firmware", lifted=True),
            among(given["scenario"], f"{where}.scenario"),
            _otherwise(given["under"], f"{where}.under"),
        )
    return Case(
        beside(path, raw["robot"], "case.robot"),
        netlist,
        found,
        read_limits(raw["limits"], Reader()),
        fault,
        sweep,
        grid,
        alone,
        drawn,
        seed,
        fine,
        programs,
        read_causes(raw.get("causes", []), programs, netlist),
        together,
        _compare(raw["side_by_side"]) if "side_by_side" in raw else None,
        program(raw["tested_further"], "tested_further") if "tested_further" in raw else None,
        long_runs,
        in_the_hand,
        ways_again,
        [_text(one, f"notes[{at}]") for at, one in enumerate(_list(raw.get("notes", []), "notes"))],
        _checks(raw.get("checks", {})),
    )


def _checks(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise RobotError("checks is not words by the names of what they check")
    return {what: _text(words, f"checks.{what}") for what, words in raw.items()}


def _numbers(raw: Any, where: str) -> dict[str, float]:
    if not isinstance(raw, dict) or not all(map(is_number, raw.values())):
        raise RobotError(f"{where} is not assumed numbers by their names")
    return dict(raw)


def _left_alone(given: dict[str, Any], where: str) -> tuple[Scenario, tuple[float, ...]]:
    """A long run left alone, and when after its letting go it is looked at."""
    reader = Reader()
    seconds = reader.number(given["seconds"], f"{where}.seconds", "time")
    after = tuple(
        reader.number(one, f"{where}.after[{at}]", "time")
        for at, one in enumerate(_list(given["after"], f"{where}.after"))
    )
    if reader.assumed or not after or max(after) >= seconds:
        raise RobotError(f"{where}.after is no list of chosen times within its seconds")
    because = {"outcome": STOOD, "because": "it is to balance"}
    return Scenario(where, "Left alone", seconds, expect=because), after


def _compare(raw: Any) -> Compare:
    where = "side_by_side"
    given = fields(raw, where, ("seconds", "after", "settings"))
    scenario, after = _left_alone(given, where)
    settings = []
    for at, one in enumerate(_list(given["settings"], f"{where}.settings")):
        place = f"{where}.settings[{at}]"
        fields(one, place, ("says", "set"))
        settings.append((_text(one["says"], f"{place}.says"), _numbers(one["set"], f"{place}.set")))
    return Compare(scenario, after, tuple(settings))


def _axis(raw: Any, where: str) -> tuple[str, tuple[tuple[float, str], ...]]:
    given = fields(raw, where, ("what", "values"))
    values = []
    for at, one in enumerate(_list(given["values"], f"{where}.values")):
        place = f"{where}.values[{at}]"
        fields(one, place, ("value", "says"))
        if not is_number(one["value"]):
            raise RobotError(f"{place}.value is not a number")
        values.append((one["value"], _text(one["says"], f"{place}.says")))
    if not values or len({value for value, _ in values}) != len(values):
        raise RobotError(f"{where}.values is empty, or holds one twice")
    return _text(given["what"], f"{where}.what"), tuple(values)


def _otherwise(raw: Any, where: str) -> tuple[Otherwise, ...]:
    found = []
    for at, one in enumerate(_list(raw, where)):
        place = f"{where}[{at}]"
        fields(one, place, ("says",), ("set", "held", "held_at", "against_turning"))
        reader, hand = Reader(), {}
        if "held" in one:
            hand["held_s"] = reader.number(one["held"], f"{place}.held", "time")
        if "held_at" in one:
            hand["upright"] = reader.number(
                one["held_at"], f"{place}.held_at", "angle", low=-math.inf
            )
        if reader.assumed:
            raise RobotError(f"{reader.assumed[0]['what']} is assumed: how a hand holds is chosen")
        if "against_turning" in one:
            if one["against_turning"] is not True:
                raise RobotError(f"{place}.against_turning is not true")
            hand["against_turning"] = True
        found.append(
            Otherwise(
                _text(one["says"], f"{place}.says"), _numbers(one.get("set", {}), f"{place}.set"),
                hand,
            )
        )  # fmt: skip
    if not found:
        raise RobotError(f"{where} is empty")
    return tuple(found)


@dataclass(frozen=True)
class Job:
    """One run: which firmware, which scenario, and what is set otherwise."""

    robot: str
    netlist: str
    limits: dict[str, dict[str, Any]]
    firmware: str
    elf: str
    scenario: Scenario
    setting: dict[str, float | str]
    faults: tuple[str, ...] = ()
    filter_shape: str = FILTER_SHAPES[0]
    hand: float = 1.0
    start: Lift | None = None
    #: What is modelled otherwise than usual, in a few words.
    otherwise: str | None = None


def run(job: Job) -> dict[str, Any]:
    """Simulate one job: the outcome, what the design wanted, the measurements and the traces."""
    robot = read_robot(job.robot, job.setting)
    wiring = read_wiring(job.netlist, robot.motors)
    traces = Traces(broken(robot, wiring, job.faults).robot, wiring["channel"], job.limits)
    scenario = job.scenario
    first = min(
        (
            *(push.at_s for push in scenario.pushes),
            *(change.at_s for change in scenario.pack),
            *([scenario.lay.at_s] if scenario.lay else []),
        ),
        default=0.0,
    )
    # What the motors do after a fall is seen only in a run that goes on to its end.
    motors = scenario.expect is not None and "motors" in scenario.expect
    measured = simulate(
        robot,
        wiring,
        job.elf,
        scenario.seconds,
        tilt=scenario.tilt,
        pushes=scenario.pushes,
        pack=scenario.pack,
        lay=scenario.lay,
        lift=job.start,
        faults=job.faults,
        filter_shape=job.filter_shape,
        hand=job.hand,
        stop_after_fall=AFTER_FALL_S,
        stop_only_before=first if motors else math.inf,
        record=traces.add,
    )
    del measured["board"]
    seen = traces.found()
    left = crossed(scenario.expect, measured, seen["left"])
    seen_long = seen["stood"]["drift"] is not None
    verdict, why = judge(
        scenario.expect, measured, left, drift_seen=seen_long, no_limit=seen["no_limit"]
    )
    return {
        "firmware": job.firmware,
        "scenario": scenario.name,
        "setting": job.setting,
        "faults": list(job.faults),
        "whose": FAULTS[job.faults[0]][0] if job.faults else None,
        "modelled_otherwise": job.otherwise,
        "fell_before_anything_was_done": fell_before(measured),
        "recovered_instead_of_falling": recovered(scenario.expect, measured),
        "as_the_design_wants": verdict,
        # The verdict before the run was made again with the model's own choices made otherwise.
        "as_usually_modelled": verdict,
        "why": why,
        "flips_with": [],
        "measured": measured,
        # None where the simulated board gave no account of the run.
        "firmware_did_what_is_not_modelled": measured["firmware_used_unmodelled"],
        "how_it_stood": seen["stood"],
        "checks": seen["checks"],
        "left": left,
        "look_first_at": None,
        "series": traces.series,
    }


def _others(job: Job, ranges: list[dict[str, Any]]) -> list[Job]:
    """The same run with one thing at a time modelled otherwise."""
    found = [
        replace(job, filter_shape=shape, otherwise=f"the sensor's filter with {shape}")
        for shape in FILTER_SHAPES[1:]
    ]
    for entry in ranges:
        if entry["what"] in UNSETTLED:
            found += [
                replace(
                    job,
                    setting={**job.setting, entry["what"]: end},
                    otherwise=f"{entry['what']} at {end:g} {entry['unit']}",
                )
                for end in entry["range"]
                if end != entry["value"]
            ]
    if job.scenario.lay is not None or job.start is not None:
        found += [
            replace(job, hand=hand, otherwise=f"the hand {hand:g} times as firm") for hand in HANDS
        ]
    return found


def _fine(
    entry: dict[str, Any], bad: list[float], is_fine: Callable[[float], bool]
) -> dict[str, Any]:
    """Between which values of one assumed number alone the robot is fine, around the one used.

    ``bad`` are values known not to be. What is given is fine itself; the next value that is not
    lies within the last halving of it.
    """
    used, (low, high) = entry["value"], entry["range"]
    found = {}
    for name, end, near in (
        ("from", low, max((v for v in bad if v < used), default=None)),
        ("to", high, min((v for v in bad if v > used), default=None)),
    ):
        if near is None and (end == used or is_fine(end)):
            found[name] = {"value": end, "fine_to_the_end": True}
            continue
        good, wrong = used, end if near is None else near
        for _ in range(HALVINGS):
            middle = (good + wrong) / 2
            good, wrong = (middle, wrong) if is_fine(middle) else (good, middle)
        found[name] = {"value": good, "fine_to_the_end": False}
    return {"what": entry["what"], "unit": entry["unit"], **found}


def _moved(run: dict[str, Any], after_s: float) -> dict[str, Any]:
    """How far a robot was from where it was let go ``after_s`` later, and whether it stood.

    The motors count as off only once they went off and stayed off: a balanced robot's are given
    nothing each time the program's answer passes through zero.
    """
    series, fell = run["series"], run["measured"]["body_first_touched_the_floor"]
    at = min(range(len(series["t"])), key=lambda i: abs(series["t"][i] - after_s), default=None)
    seen = at is not None and abs(series["t"][at] - after_s) < 0.05
    off = run["measured"]["motors_last_went_off"]
    return {
        "after": {"value": after_s, "unit": "s"},
        "moved": {"value": series["moved"][at], "unit": "m"} if seen else None,
        "stands": seen
        and not run["measured"]["spoiled_by"]
        and all(went is None or went["value"] > after_s for went in (fell, off))
        and abs(series["tilt"][at]) <= UPRIGHT_DEG,
    }


def _long(run: dict[str, Any], after_s: tuple[float, ...]) -> dict[str, Any]:
    """What a page tells of a run that is not kept whole."""
    measured = run["measured"]
    return {
        "firmware": run["firmware"],
        "as_the_design_wants": run["as_the_design_wants"],
        "why": run["why"],
        "firmware_did_what_is_not_modelled": run["firmware_did_what_is_not_modelled"],
        "outcome": measured["outcome"],
        "let_go_after_power_on": measured["let_go_after_power_on"],
        **{
            name: measured[name]
            for name in ("in_the_hand", "motors_first_acted_after_power_on", "simulated_whole")
        },
        "fell_after": measured["body_first_touched_the_floor"],
        "travelled": measured["travelled"],
        "turned": measured["turned"],
        "largest_motor_current": measured["largest_motor_current"],
        "drift_at_the_end": run["how_it_stood"]["drift"],
        "left": [check["what"] for check in run["left"]],
        "after": [_moved(run, after) for after in after_s],
    }


def simulate_case(
    case: Case,
    firmwares: dict[str, str],
    workers: int,
    tell: Any = lambda text: None,
    built: Collection[str] = (),
) -> dict[str, Any]:
    """Run a whole case; the report's data. ``built`` are bound to their sources."""
    robot = read_robot(case.robot)
    read_wiring(case.netlist, robot.motors)
    choices = [entry for entry in robot.assumed if "options" in entry]
    ranges = [entry for entry in robot.assumed if "range" in entry]
    settings = [
        dict(zip((c["what"] for c in choices), values, strict=True))
        for values in itertools.product(*(c["options"] for c in choices))
    ]
    simulated = [s for s in case.scenarios if s.not_simulated is None]
    named = {s.name: s for s in simulated}
    for what, _ in case.grid:
        if what not in {entry["what"] for entry in ranges}:
            raise RobotError(f"sweeps.grid: no assumed number is called {what}")
    for scenario in simulated:
        if not 0 < scenario.seconds <= MAX_SECONDS:
            raise RobotError(f"{scenario.name} lasts more than 0 and at most {MAX_SECONDS} s")

    for cause in case.causes:
        if not {cause.before, cause.after} <= set(firmwares):
            raise RobotError(f"causes: {cause.id} is about a firmware that is not run")

    to_stand = [s.name for s in simulated if s.expect and s.expect.get("outcome") == STOOD]

    def job(name: str, scenario: Scenario, setting: dict[str, Any], *faults: str) -> Job:
        start = case.firmwares[name].start if name in case.firmwares else None
        return Job(case.robot, case.netlist, case.limits, name, firmwares[name], scenario,
                   setting, faults, start=start)  # fmt: skip

    known = {entry["what"] for entry in ranges}
    compare = case.compare.settings if case.compare else ()
    unknown = set(case.checks) - known - {entry["what"] for entry in choices}
    if unknown:
        raise RobotError(f"checks: nothing assumed is called {', '.join(sorted(unknown))}")
    hands = (
        (*case.in_the_hand.under, *case.in_the_hand.runs) if case.in_the_hand else (),
        case.ways_again.under if case.ways_again else (),
    )
    axes = (case.long_runs.down[0], case.long_runs.across[0]) if case.long_runs else ()
    for name in itertools.chain(
        *case.together,
        *(numbers for _, numbers in compare),
        *(one.numbers for ones in hands for one in ones),
        axes,
    ):
        if name not in known:
            raise RobotError(f"{name} is no assumed number of the robot")
    asked_of = [
        *([case.further] if case.further else []),
        *(case.long_runs.firmwares if case.long_runs else ()),
        *([case.in_the_hand.firmware] if case.in_the_hand else []),
        *([case.ways_again.firmware] if case.ways_again else []),
    ]
    for name in asked_of:
        if name not in firmwares:
            raise RobotError(f"the case asks more of {name}, which is not run")

    def lifted(first: Job, *ones: Otherwise) -> Job:
        """The same run with some numbers or the hand that starts it otherwise."""
        numbers = {name: value for one in ones for name, value in one.numbers.items()}
        hand = {name: value for one in ones for name, value in one.hand.items()}
        assert first.start is not None
        return replace(
            first,
            setting={**first.setting, **numbers},
            start=replace(first.start, **hand),  # type: ignore[arg-type]
        )

    plan = [job(f, s, setting) for f in firmwares for setting in settings for s in simulated]
    if len(plan) > MAX_RUNS:
        raise RobotError(f"the case asks for {len(plan)} runs, more than {MAX_RUNS}")
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:

        def every(jobs: list[Job], what: str) -> list[dict[str, Any]]:
            done: list[dict[str, Any]] = []
            for found in pool.map(run, jobs):
                done.append(found)
                tell(f"{what}: {len(done)} of {len(jobs)}")
            return done

        runs = every(plan, "scenarios")

        def through(name: str, setting: dict[str, Any], how: Callable[[Any], bool]) -> list[str]:
            """The scenarios a robot is to stand through and, by ``how``, did."""
            return [
                r["scenario"]
                for r in runs
                if (r["firmware"], r["setting"]) == (name, setting)
                and r["scenario"] in to_stand
                and how(r)
            ]

        def usual(run: dict[str, Any]) -> bool:
            """As it should, the model's choices made as usual."""
            return run["as_usually_modelled"] is True

        shown = max(settings, key=lambda s: max(len(through(f, s, usual)) for f in firmwares))
        # What only a choice of the model decides is not decided, so each choice is made otherwise
        # wherever the page would show a run or call a way of putting it together a good one.
        again = [
            (at, other)
            for at, first in enumerate(plan)
            if first.setting == shown or through(first.firmware, first.setting, usual)
            for other in _others(first, ranges)
        ]
        others: dict[int, list[dict[str, Any]]] = {}
        for (at, other), found in zip(
            again, every([other for _, other in again], "modelled otherwise"), strict=True
        ):
            others.setdefault(at, []).append(
                {
                    "what": other.otherwise,
                    "as_the_design_wants": found["as_the_design_wants"],
                    "why": found["why"],
                    "outcome": found["measured"]["outcome"]["value"],
                    "firmware_did_what_is_not_modelled": found["firmware_did_what_is_not_modelled"],
                    "left": {c["key"]: c["what"] for c in found["left"] if not c["made_to"]},
                    "let_go_after_power_on": found["measured"]["let_go_after_power_on"],
                    "in_the_hand": found["measured"]["in_the_hand"],
                }
            )
        for at, came_out in others.items():
            told = runs[at]
            told["modelled_otherwise_too"] = came_out
            told["left"], told["left_only_otherwise"] = shared(
                told["left"], [other for other in came_out if counts(other)]
            )
            told["as_the_design_wants"], told["flips_with"] = agreed(
                told["as_the_design_wants"], came_out
            )
            if told["flips_with"]:
                told["why"] = "it depends on something that nobody has measured or settled"

        best = case.further or max(firmwares, key=lambda n: len(through(n, shown, usual)))
        stands = bool(through(best, shown, usual))
        faults, grid, alone, drawn, fine, together = [], [], [], [], [], []
        if stands and case.fault is not None:
            faults = every([job(best, named[case.fault], shown, f) for f in FAULTS], "faults")
        if stands and case.sweep is not None:
            swept = named[case.sweep]
            whats = [what for what, _ in case.grid]
            points: Iterable[tuple[float, ...]] = (
                itertools.product(*(values for _, values in case.grid)) if case.grid else ()
            )
            grid = every(
                [job(best, swept, {**shown, **dict(zip(whats, p, strict=True))}) for p in points],
                "two numbers at once",
            )
            if case.alone:
                steps = case.alone - 1
                singles = [
                    (e["what"], low + (high - low) * i / steps)
                    for e in ranges
                    for low, high in [e["range"]]
                    for i in range(case.alone)
                ]
                alone = every(
                    [job(best, swept, {**shown, what: value}) for what, value in singles],
                    "one number alone",
                )
                longer = named[case.fine or swept.name]

                def seek(entry: dict[str, Any]) -> dict[str, Any] | None:
                    what = entry["what"]
                    tried = zip(singles, alone, strict=True)
                    bad = [
                        value
                        for (name, value), found in tried
                        if name == what and found["as_the_design_wants"] is not True
                    ]

                    def is_fine(value: float) -> bool:
                        # Fine is what neither the swept scenario nor the longer one objects to.
                        for scenario in (swept, longer) if longer is not swept else (swept,):
                            asked = job(best, scenario, {**shown, what: value})
                            if pool.submit(run, asked).result()["as_the_design_wants"] is not True:
                                tell(f"{what} at {value:g}: not fine")
                                return False
                        tell(f"{what} at {value:g}: fine")
                        return True

                    # A longer scenario may find what the swept one was too short to show.
                    if not bad and longer is swept:
                        return None
                    found = _fine(entry, bad, is_fine)
                    whole = all(found[end]["fine_to_the_end"] for end in ("from", "to"))
                    return None if whole else found

                # Each number's search waits on its own runs, so several go on at once.
                with ThreadPoolExecutor(workers) as threads:
                    fine = [one for one in threads.map(seek, ranges) if one is not None]
            chance = random.Random(case.seed)  # noqa: S311 - a repeatable draw, no secret
            draws = [
                {e["what"]: chance.uniform(*e["range"]) for e in ranges} for _ in range(case.drawn)
            ]
            # The same draws for every program that stood at all.
            up = [name for name in firmwares if through(name, shown, usual)]
            drawn = every(
                [job(name, swept, {**shown, **draw}) for name in up for draw in draws], "drawn"
            )
            both = [named[n] for n in dict.fromkeys((swept.name, case.fine or swept.name))]
            pairs = every(
                [job(best, s, {**shown, **numbers}) for numbers in case.together for s in both],
                "several numbers together",
            )
            together = [
                {"set": numbers, "runs": pairs[at * len(both) : (at + 1) * len(both)]}
                for at, numbers in enumerate(case.together)
            ]
        compared = []
        if case.compare is not None:
            sets = [(name, *one) for name in firmwares for one in case.compare.settings]
            for (_, says, numbers), found in zip(
                sets,
                every(
                    [job(n, case.compare.scenario, {**shown, **set_}) for n, _, set_ in sets],
                    "side by side",
                ),
                strict=True,
            ):
                compared.append(
                    {"says": says, "set": numbers, **_long(found, case.compare.after_s)}
                )
        long_runs = []
        if case.long_runs is not None:
            wide = case.long_runs
            pairs_of = [
                (name, {wide.down[0]: down, wide.across[0]: across})
                for name in wide.firmwares
                for down, _ in wide.down[1]
                for across, _ in wide.across[1]
            ]
            jobs = [job(n, wide.scenario, {**shown, **set_}) for n, set_ in pairs_of]
            for (_, numbers), found in zip(pairs_of, every(jobs, "long runs"), strict=True):
                long_runs.append({"set": numbers, **_long(found, wide.after_s)})
        in_the_hand = []
        if case.in_the_hand is not None:
            held = case.in_the_hand
            first = job(held.firmware, held.scenario, shown)
            twos = [(under, one) for under in held.under for one in held.runs]
            jobs = [lifted(first, under, one) for under, one in twos]
            for (under, one), found in zip(twos, every(jobs, "in the hand"), strict=True):
                in_the_hand.append(
                    {"under": under.says, "says": one.says, **_long(found, held.after_s)}
                )
        again_ways = []
        if case.ways_again is not None:
            wrong, scene = case.ways_again, named[case.ways_again.scenario]
            each = [(under, setting) for under in wrong.under for setting in settings]
            jobs = [lifted(job(wrong.firmware, scene, setting), under) for under, setting in each]
            for (under, setting), found in zip(each, every(jobs, "ways again"), strict=True):
                again_ways.append(
                    {"under": under.says, "way": setting, **_long(found, (scene.seconds,))}
                )

        def never_stood(name: str) -> bool:
            """Whether a program's robot fell in every way under every unsettled choice."""
            left = [
                (setting, other)
                for setting in settings
                for other in [None, *_others(job(name, named[to_stand[0]], setting), ranges)]
            ]
            for scenario in to_stand:
                asked = [
                    replace(other or job(name, named[scenario], setting), scenario=named[scenario])
                    for setting, other in left
                ]
                if not asked:
                    return True
                found = every(asked, f"{name}, stood in no way")
                left = [
                    one
                    for one, run in zip(left, found, strict=True)
                    # A fall in a run the board gave no account of proves nothing.
                    if run["measured"]["firmware_used_unmodelled"] is None
                    or run["measured"]["outcome"]["value"] != FELL
                    and (
                        run["measured"]["let_go_after_power_on"]
                        or run["measured"]["spoiled_by"]
                        # Its motors ran in the hand and stopped: nobody saw whether it stands.
                        or run["measured"]["in_the_hand"]["motors_first_acted_after_power_on"]
                    )
                ]
            return not left

        def of(name: str, setting: dict[str, Any]) -> list[dict[str, Any]]:
            return [r for r in runs if (r["firmware"], r["setting"]) == (name, setting)]

        ways = [
            {
                "setting": setting,
                # Surely, with the model's choices as usual, and at all.
                **{
                    called: {name: through(name, setting, how) for name in firmwares}
                    for called, how in (
                        ("stood_through", lambda r: r["as_the_design_wants"] is True),
                        ("usually_stood_through", usual),
                        ("upright_through", lambda r: r["measured"]["outcome"]["value"] == STOOD),
                    )
                },
                "forward_is_back_for": [
                    name
                    for name in firmwares
                    if turned_round([r for r in of(name, setting) if r["scenario"] in to_stand])
                ],
                "never_started_for": [
                    name
                    for name in firmwares
                    if all(never_acted(r["measured"]) for r in of(name, setting))
                ],
            }
            for setting in settings
        ]
        causes = proven_causes(
            [c for c in case.causes if {c.before, c.after} <= set(built)],
            ways,
            to_stand,
            never_stood,
        )
    may = may_point(faults)
    of_pairs = [found for pair in together for found in pair["runs"]]
    for found in (*runs, *faults, *grid, *alone, *drawn, *of_pairs):
        found |= in_part(found)
        found["look_first_at"] = pointer(found, may)
    for found in (
        *(r for r in runs if r["setting"] != shown),
        *faults,
        *grid,
        *alone,
        *drawn,
        *of_pairs,
    ):
        del found["series"]

    return {
        "kind": REPORT_KIND,
        "version": REPORT_VERSION,
        "label": "simulated",
        "robot": robot.name,
        "mujoco": mujoco.__version__,
        "firmwares": {
            name: {
                "is": case.firmwares[name].says if name in case.firmwares else None,
                "sources": [
                    {"path": path, "sha256": sha}
                    for path, sha in (
                        case.firmwares[name].sources.items() if name in case.firmwares else ()
                    )
                ],
                "sources_checked": name in built,
                "sources_note": (
                    "built from these sources in the harness's sandbox"
                    if name in built
                    else "the sources were given, not checked"
                    if name in case.firmwares and case.firmwares[name].sources
                    else "no sources were given"
                ),
                "project": case.firmwares[name].project if name in case.firmwares else None,
                "environment": case.firmwares[name].environment if name in case.firmwares else None,
                "started": _told(case.firmwares[name]) if name in case.firmwares else None,
                **digests(robot, case.robot, case.netlist, elf),
            }
            for name, elf in firmwares.items()
        },
        "body": {
            "mass": {"value": robot.mass, "unit": "kg"},
            "weight_ahead_of_the_axle": {"value": 1e3 * float(robot.body_centre[0]), "unit": "mm"},
            "weight_above_the_axle": {"value": 1e3 * float(robot.body_centre[2]), "unit": "mm"},
            # Forward positive: the lean at which its weight is right over the axle.
            "balances_at": {
                "value": -math.degrees(math.atan2(robot.body_centre[0], robot.body_centre[2])),
                "unit": "deg",
            },
        },
        "notes": case.notes,
        "how_to_check": case.checks,
        "choices": choices,
        "assumed_numbers": ranges,
        "limits": case.limits,
        "no_limit_for": [name for name in LIMITS if name not in case.limits],
        "scenarios": [
            {
                "name": s.name,
                "says": s.says,
                "expect": s.expect,
                "not_simulated": s.not_simulated,
            }
            for s in case.scenarios
        ],
        "settings": ways,
        "proven_causes": causes,
        "side_by_side": compared,
        "long_runs": {
            "firmwares": list(case.long_runs.firmwares),
            **{
                way: {
                    "what": what,
                    "values": [{"value": value, "says": says} for value, says in values],
                }
                for way, (what, values) in (
                    ("down", case.long_runs.down),
                    ("across", case.long_runs.across),
                )
            },
            "runs": long_runs,
        }
        if case.long_runs is not None
        else None,
        "in_the_hand": {"firmware": case.in_the_hand.firmware, "runs": in_the_hand}
        if case.in_the_hand is not None
        else None,
        "ways_again": {
            "firmware": case.ways_again.firmware,
            "scenario": case.ways_again.scenario,
            "runs": again_ways,
        }
        if case.ways_again is not None
        else None,
        "to_stand_through": to_stand,
        "shown_setting": shown,
        "tested_further": best if stands else None,
        "runs": runs,
        "faults": {
            "scenario": case.fault,
            "runs": faults,
            "may_point": may,
            **notices(faults),
        },
        "sweeps": {
            "scenario": case.sweep,
            "fine_scenario": case.fine,
            "grid_of": [{"what": what, "values": values} for what, values in case.grid],
            "grid": grid,
            "alone": alone,
            "fine": fine,
            "seed": case.seed,
            "drawn": drawn,
            "together": together,
        },
        "not_covered": dict(NOT_SHOWN),
    }


def _told(program: Program) -> dict[str, Any] | None:
    start = program.start
    if start is None:
        return None
    return {
        "rests_at": {"value": round(math.degrees(start.rests_at), 9), "unit": "deg"},
        "still": {"value": start.still_s, "unit": "s"},
        "lifted_over": {"value": start.over_s, "unit": "s"},
        "held": {"value": start.held_s, "unit": "s"},
        "ours": list(program.start_ours),
    }


def _firmware(text: str) -> tuple[str, str | None]:
    name, given, path = text.partition("=")
    if not name or given and not path:
        raise ValueError(text)
    return name, path or None


def _programs(
    case: Case, asked: dict[str, str | None], record: str | None, where: str
) -> tuple[dict[str, str], list[str]]:
    """Each program's file, and the names of those the record binds to the case's sources."""
    copies = {} if record is None else read_built(record, case.firmwares, where)
    firmwares = {}
    for name, path in asked.items():
        if path is None:
            if name not in copies:
                raise RobotError(f"no program file is given for {name}, and no record has one")
            path = copies[name]
        else:
            with open(path, "rb"):
                pass
        firmwares[name] = path
    return firmwares, [name for name, path in asked.items() if path is None]


def main(argv: list[str]) -> int:
    """Run from the command line; 0 the report is written, 2 refused."""
    parser = argparse.ArgumentParser(prog="scenarios.py", description="a robot's scenarios")
    parser.add_argument("--case", required=True, help="the scenarios, limits and sweeps (JSON)")
    parser.add_argument(
        "--firmware",
        required=True,
        type=_firmware,
        action="append",
        metavar="NAME[=ELF]",
        help="a program of the case as --built has it, or a finished one",
    )
    parser.add_argument("--built", help="the record of the programs the harness built (JSON)")
    parser.add_argument("--out", required=True, help="the folder the report is written to")
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 17), metavar="N")
    given = parser.parse_args(argv)

    def tell(text: str) -> None:
        print(f"robotsim: {text}", file=sys.stderr, flush=True)

    try:
        asked = dict(given.firmware)
        if len(asked) != len(given.firmware):
            raise RobotError("two firmwares have one name")
        case = read_case(given.case)
        with tempfile.TemporaryDirectory() as where:
            firmwares, built = _programs(case, asked, given.built, where)
            found = simulate_case(case, firmwares, given.workers, tell, built)
        os.makedirs(given.out, exist_ok=True)
        with open(os.path.join(given.out, "report.json"), "w", encoding="utf-8") as file:
            json.dump(found, file, indent=1)
        write_page(found, os.path.join(given.out, "report.html"))
    except (RobotError, OSError) as error:
        print(f"robotsim: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
