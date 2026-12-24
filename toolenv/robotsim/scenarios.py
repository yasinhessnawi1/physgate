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
    crossed,
    fell_before,
    in_part,
    judge,
    may_point,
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
        ("faults", "sweeps", "firmwares", "causes", "side_by_side"),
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
    )


def _numbers(raw: Any, where: str) -> dict[str, float]:
    if not isinstance(raw, dict) or not all(map(is_number, raw.values())):
        raise RobotError(f"{where} is not assumed numbers by their names")
    return dict(raw)


def _compare(raw: Any) -> Compare:
    where = "side_by_side"
    given = fields(raw, where, ("seconds", "after", "settings"))
    reader = Reader()
    seconds = reader.number(given["seconds"], f"{where}.seconds", "time")
    after = tuple(
        reader.number(one, f"{where}.after[{at}]", "time")
        for at, one in enumerate(_list(given["after"], f"{where}.after"))
    )
    if reader.assumed or not after or max(after) >= seconds:
        raise RobotError(f"{where}.after is no list of chosen times within its seconds")
    settings = []
    for at, one in enumerate(_list(given["settings"], f"{where}.settings")):
        place = f"{where}.settings[{at}]"
        fields(one, place, ("says", "set"))
        settings.append((_text(one["says"], f"{place}.says"), _numbers(one["set"], f"{place}.set")))
    left_alone = Scenario("side by side", "Left alone", seconds,
                          expect={"outcome": STOOD, "because": "it is to balance"})  # fmt: skip
    return Compare(left_alone, after, tuple(settings))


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
    board = measured.pop("board")
    end = board["end"] or {}
    seen = traces.found()
    left = crossed(scenario.expect, measured, seen["left"])
    seen_long = seen["stood"]["drift"] is not None
    verdict, why = judge(scenario.expect, measured, left, drift_seen=seen_long)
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
        "firmware_did_what_is_not_modelled": sorted(end.get("unmodelled", {})),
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
    for name in (
        name for numbers in (*case.together, *(n for _, n in compare)) for name in numbers
    ):
        if name not in known:
            raise RobotError(f"{name} is no assumed number of the robot")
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
                    "left": {c["key"]: c["what"] for c in found["left"] if not c["made_to"]},
                }
            )
        for at, came_out in others.items():
            told = runs[at]
            told["modelled_otherwise_too"] = came_out
            told["left"], told["left_only_otherwise"] = shared(told["left"], came_out)
            told["as_the_design_wants"], told["flips_with"] = agreed(
                told["as_the_design_wants"], came_out
            )
            if told["flips_with"]:
                told["why"] = "it depends on something that nobody has measured or settled"

        best = max(firmwares, key=lambda name: len(through(name, shown, usual)))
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
            for (name, says, numbers), found in zip(
                sets,
                every(
                    [job(n, case.compare.scenario, {**shown, **set_}) for n, _, set_ in sets],
                    "side by side",
                ),
                strict=True,
            ):
                compared.append(
                    {
                        "firmware": name,
                        "says": says,
                        "set": numbers,
                        "as_the_design_wants": found["as_the_design_wants"],
                        "why": found["why"],
                        "outcome": found["measured"]["outcome"],
                        "let_go_after_power_on": found["measured"]["let_go_after_power_on"],
                        "fell_after": found["measured"]["body_first_touched_the_floor"],
                        "drift_at_the_end": found["how_it_stood"]["drift"],
                        "left": [check["what"] for check in found["left"]],
                        "after": [_moved(found, after) for after in case.compare.after_s],
                    }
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
                    if run["measured"]["outcome"]["value"] != FELL
                    and (run["measured"]["let_go_after_power_on"] or run["measured"]["spoiled_by"])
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
                    if all(
                        r["measured"]["let_go_after_power_on"] is None for r in of(name, setting)
                    )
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
                "started": _told(case.firmwares[name].start) if name in case.firmwares else None,
                **digests(robot, case.robot, case.netlist, elf),
            }
            for name, elf in firmwares.items()
        },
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


def _told(start: Lift | None) -> dict[str, Any] | None:
    if start is None:
        return None
    return {
        "rests_at": {"value": round(math.degrees(start.rests_at), 9), "unit": "deg"},
        "still": {"value": start.still_s, "unit": "s"},
        "lifted_over": {"value": start.over_s, "unit": "s"},
        "held": {"value": start.held_s, "unit": "s"},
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
