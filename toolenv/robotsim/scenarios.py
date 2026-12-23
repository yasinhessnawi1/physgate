r"""A robot's scenarios, run under every way it may be put together, and the report on them.

A case is a file of the robot's own: its scenarios with their figures, what the design wants of
each, and the limits its roles set, every figure with its unit and source. Each scenario runs
with each firmware under every combination of the settings nobody states (which way a motor
turns, which encoder channel leads, how the sensor sits). Under the setting where most of it
stands, one scenario is run again with one part at a time the wrong way round, and over the
ranges of the assumed numbers, the drawn ones from a fixed seed.

Run on the tool environment's interpreter::

    python -B -I scenarios.py --case case.json --firmware delivered=old.elf \
        --firmware corrected=new.elf --out report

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
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from multiprocessing import get_context
from typing import Any

import mujoco

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from body import read_robot  # noqa: E402 - the line above finds it
from loop import (  # noqa: E402
    FELL,
    FLIPS,
    MAX_SECONDS,
    NOT_SHOWN,
    STOOD,
    Lay,
    Pack,
    Push,
    digests,
    flipped,
    simulate,
)
from quantities import Reader, RobotError, beside, fields, is_number, read_json  # noqa: E402
from report import write_page  # noqa: E402
from traces import FIRMWARE, Traces, read_limits  # noqa: E402
from wiring import read_wiring  # noqa: E402

VERSION = 1
MAX_RUNS = 5000
#: A run ends this long after a fall: long enough to see the motors cut out.
AFTER_FALL_S = 2.0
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
        ("faults", "sweeps"),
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

    fault = sweep = None
    grid: list[tuple[str, list[float]]] = []
    alone = drawn = seed = 0
    if "faults" in raw:
        given = fields(raw["faults"], "faults", ("scenario",))
        fault = among(given["scenario"], "faults.scenario")
    if "sweeps" in raw:
        given = fields(raw["sweeps"], "sweeps", ("scenario",), ("grid", "alone", "random"))
        sweep = among(given["scenario"], "sweeps.scenario")
        for at, axis in enumerate(_list(given.get("grid", []), "sweeps.grid")):
            where = f"sweeps.grid[{at}]"
            fields(axis, where, ("what", "values"))
            values = _list(axis["values"], f"{where}.values")
            if not values or not all(map(is_number, values)):
                raise RobotError(f"{where}.values are not numbers")
            grid.append((_text(axis["what"], f"{where}.what"), values))
        if len(grid) not in (0, 2):
            raise RobotError("sweeps.grid has two assumed numbers, or is left out")
        if "alone" in given:
            alone = given["alone"]
            if type(alone) is not int or not 2 <= alone <= 9:
                raise RobotError("sweeps.alone is not a whole number of values from 2 to 9")
        if "random" in given:
            chance = fields(given["random"], "sweeps.random", ("runs", "seed"))
            drawn, seed = chance["runs"], chance["seed"]
            if type(drawn) is not int or type(seed) is not int or not 0 < drawn <= MAX_RUNS:
                raise RobotError("sweeps.random.runs and seed are not whole numbers")
    return Case(
        beside(path, raw["robot"], "case.robot"),
        beside(path, raw["netlist"], "case.netlist"),
        found,
        read_limits(raw["limits"], Reader()),
        fault,
        sweep,
        grid,
        alone,
        drawn,
        seed,
    )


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
    flips: tuple[str, ...] = ()


def run(job: Job) -> dict[str, Any]:
    """Simulate one job: the outcome, what the design wanted, the measurements and the traces."""
    robot = read_robot(job.robot, job.setting)
    wiring = read_wiring(job.netlist, robot.motors)
    # The traces hold the firmware against the robot as it is, its fault included.
    traces = Traces(flipped(robot, wiring, job.flips)[0], wiring["channel"], job.limits)
    scenario = job.scenario
    measured = simulate(
        robot,
        wiring,
        job.elf,
        scenario.seconds,
        tilt=scenario.tilt,
        pushes=scenario.pushes,
        pack=scenario.pack,
        lay=scenario.lay,
        flips=job.flips,
        stop_after_fall=AFTER_FALL_S,
        record=traces.add,
    )
    board = measured.pop("board")
    end = board["end"] or {}
    return {
        "firmware": job.firmware,
        "scenario": scenario.name,
        "setting": job.setting,
        "flips": list(job.flips),
        "fell_before_anything_was_done": fell_before(measured),
        "recovered_instead_of_falling": recovered(scenario.expect, measured),
        "as_the_design_wants": as_wanted(scenario.expect, measured),
        "measured": measured,
        "firmware_did_what_is_not_modelled": sorted(end.get("unmodelled", {})),
        "traces": traces.found(),
        "series": traces.series,
    }


def fell_before(measured: dict[str, Any]) -> bool:
    """Whether the robot fell before the scenario did the first thing to it."""
    asked, fell = measured["asked"], measured["body_first_touched_the_floor"]
    done = [*asked["pushes"], *asked["pack"], *filter(None, [asked["laid_down"]])]
    first = min((entry["after_let_go"]["value"] for entry in done), default=None)
    return fell is not None and first is not None and bool(fell["value"] < first)


def recovered(expect: dict[str, str] | None, measured: dict[str, Any]) -> bool:
    """Whether a robot pushed to see what follows a fall did not fall: nothing was seen of it."""
    asked = measured["asked"]
    return bool(
        expect is not None
        and "motors" in expect
        and asked["pushes"]
        and not asked["pack"]
        and asked["laid_down"] is None
        and measured["outcome"]["value"] == STOOD
    )


def as_wanted(expect: dict[str, str] | None, measured: dict[str, Any]) -> bool | None:
    """Whether a run did what the design wants; None where nothing is, or it cannot be said."""
    if expect is None:
        return None
    if "motors" in expect:
        seen = measured["motors_at_the_end"]
        laid = measured["asked"]["laid_down"]
        short = laid is not None and not laid["on_the_floor_in_the_hand"]
        if seen is None or short or fell_before(measured) or recovered(expect, measured):
            return None
        return bool(seen == expect["motors"])
    value = measured["outcome"]["value"]
    return None if value not in (STOOD, FELL) else bool(value == expect["outcome"])


def _stands(runs: list[dict[str, Any]], case: Case) -> list[str]:
    """The scenarios the robot is to stand through and did."""
    wanted = {s.name for s in case.scenarios if s.expect and s.expect.get("outcome") == STOOD}
    return [
        r["scenario"]
        for r in runs
        if r["scenario"] in wanted and r["measured"]["outcome"]["value"] == STOOD
    ]


def _turned_round(runs: list[dict[str, Any]], case: Case) -> bool:
    """Whether the robot stands with each wheel rolling back where its firmware means forward."""
    standing = _stands(runs, case)
    against = [
        {c["what"] for c in r["traces"]["checks"] if c["left_its_limit_after_let_go"]}
        for r in runs
        if r["scenario"] in standing
    ]
    return bool(against) and all(
        sum("turned the other way" in what for what in found) == 2 for found in against
    )


def simulate_case(
    case: Case, firmwares: dict[str, str], workers: int, tell: Any = lambda text: None
) -> dict[str, Any]:
    """Run a whole case; the report's data."""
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

    def job(name: str, scenario: Scenario, setting: dict[str, Any], *flips: str) -> Job:
        return Job(case.robot, case.netlist, case.limits, name, firmwares[name], scenario,
                   setting, flips)  # fmt: skip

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

        def standing(name: str, setting: dict[str, Any]) -> int:
            return len(
                _stands([r for r in runs if (r["firmware"], r["setting"]) == (name, setting)], case)
            )

        shown = max(settings, key=lambda setting: max(standing(f, setting) for f in firmwares))
        best = max(firmwares, key=lambda name: standing(name, shown))
        stands = standing(best, shown) > 0
        faults, grid, alone, drawn = [], [], [], []
        if stands and case.fault is not None:
            jobs = [job(best, named[case.fault], shown, flip) for flip in FLIPS]
            faults = every(jobs, "faults")
        if stands and case.sweep is not None:
            swept = named[case.sweep]
            whats = [what for what, _ in case.grid]
            points: Iterable[tuple[float, ...]] = (
                itertools.product(*(values for _, values in case.grid)) if case.grid else ()
            )
            grid = every(
                [job(best, swept, {**shown, **dict(zip(whats, p, strict=True))}) for p in points],
                "gear play and friction" if len(whats) else "grid",
            )
            if case.alone:
                singles = [
                    {e["what"]: low + (high - low) * i / (case.alone - 1)}
                    for e in ranges
                    for low, high in [e["range"]]
                    for i in range(case.alone)
                ]
                alone = every([job(best, swept, {**shown, **one}) for one in singles], "alone")
            chance = random.Random(case.seed)  # noqa: S311 - a repeatable draw, no secret
            draws = [
                {e["what"]: chance.uniform(*e["range"]) for e in ranges} for _ in range(case.drawn)
            ]
            drawn = every([job(best, swept, {**shown, **draw}) for draw in draws], "drawn")
    for found in (*runs, *grid, *alone, *drawn):
        if found["setting"] != shown:
            del found["series"]
    return {
        "label": "simulated",
        "robot": robot.name,
        "mujoco": mujoco.__version__,
        "firmwares": {
            name: digests(robot, case.robot, case.netlist, elf) for name, elf in firmwares.items()
        },
        "choices": choices,
        "assumed_numbers": ranges,
        "limits": case.limits,
        "scenarios": [
            {
                "name": s.name,
                "says": s.says,
                "expect": s.expect,
                "not_simulated": s.not_simulated,
            }
            for s in case.scenarios
        ],
        "settings": [
            {
                "setting": setting,
                "stood_through": {
                    name: _stands(
                        [r for r in runs if (r["firmware"], r["setting"]) == (name, setting)], case
                    )
                    for name in firmwares
                },
                "forward_is_back_for": [
                    name
                    for name in firmwares
                    if _turned_round(
                        [r for r in runs if (r["firmware"], r["setting"]) == (name, setting)], case
                    )
                ],
                "never_started_for": [
                    name
                    for name in firmwares
                    if all(
                        r["measured"]["let_go_after_power_on"] is None
                        for r in runs
                        if (r["firmware"], r["setting"]) == (name, setting)
                    )
                ],
            }
            for setting in settings
        ],
        "to_stand_through": [
            s.name for s in simulated if s.expect and s.expect.get("outcome") == STOOD
        ],
        "shown_setting": shown,
        "tested_further": best if stands else None,
        "runs": runs,
        "faults": {
            "scenario": case.fault,
            "runs": faults,
            "all_found": all(
                r["measured"]["outcome"]["value"] == FELL
                and (r["traces"]["look_first_at"] or {}).get("role") == FIRMWARE
                for r in faults
            )
            if faults
            else None,
        },
        "sweeps": {
            "scenario": case.sweep,
            "grid_of": [{"what": what, "values": values} for what, values in case.grid],
            "grid": grid,
            "alone": alone,
            "seed": case.seed,
            "drawn": drawn,
        },
        "not_covered": list(NOT_SHOWN),
    }


def _firmware(text: str) -> tuple[str, str]:
    name, path = text.split("=", 1)
    if not name or not path:
        raise ValueError(text)
    return name, path


def main(argv: list[str]) -> int:
    """Run from the command line; 0 the report is written, 2 refused."""
    parser = argparse.ArgumentParser(prog="scenarios.py", description="a robot's scenarios")
    parser.add_argument("--case", required=True, help="the scenarios, limits and sweeps (JSON)")
    parser.add_argument(
        "--firmware", required=True, type=_firmware, action="append", metavar="NAME=ELF"
    )
    parser.add_argument("--out", required=True, help="the folder the report is written to")
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 17), metavar="N")
    given = parser.parse_args(argv)

    def tell(text: str) -> None:
        print(f"robotsim: {text}", file=sys.stderr, flush=True)

    try:
        firmwares = dict(given.firmware)
        if len(firmwares) != len(given.firmware):
            raise RobotError("two firmwares have one name")
        for path in firmwares.values():
            with open(path, "rb"):
                pass
        found = simulate_case(read_case(given.case), firmwares, given.workers, tell)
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
