"""A whole case on the tests' own robot and firmware: every setting, faults, sweeps, report."""

from __future__ import annotations

import copy
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
from avrsim_rig import EMPTY, build, environment
from robot_fixture import ROBOT, SKETCH, said, stated, write_robot
from robotsim_rig import ask, python

pytestmark = pytest.mark.integration

LAID = {"after_let_go": {"value": 1}, "given": True}
FALLS = ("left motor", "right motor", "left encoder", "right encoder", "sensor")


def _case() -> dict[str, Any]:
    push = {"after": stated(0.6, "s"), "tilt_rate": stated(0.3, "rad/s"),
            "moves": "the whole robot"}  # fmt: skip
    stands = {"outcome": "stood", "because": "it is to balance"}
    return {
        "robotsim_case": 1,
        "robot": "robot.json",
        "netlist": "wiring.net",
        "scenarios": [
            {"name": "push", "says": "Pushed <b>gently</b>", "seconds": stated(4, "s"),
             "pushes": [push], "expect": stands},
            {"name": "drive", "says": "Told to drive", "not_simulated": "no USB yet"},
        ],
        "limits": {
            "tilt": stated(30, "deg"),
            "count_difference": stated(8, "1"),
            "sensor_difference": stated(1, "deg"),
        },
        "faults": {"scenario": "push"},
        "sweeps": {
            "scenario": "push",
            "grid": [
                {"what": "motor.gear_play", "values": [0, 1]},
                {"what": "motor.friction_torque", "values": [0]},
            ],
            "alone": 2,
            "random": {"runs": 2, "seed": 7},
        },
    }  # fmt: skip


@pytest.fixture(scope="module")
def report(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], str]:
    where = tmp_path_factory.mktemp("case")
    robot = copy.deepcopy(ROBOT)
    for name in ("red_positive_turns", "a_leads_b_turning"):
        robot["motor"][name] = said("counterclockwise")
    robot["imu"]["mounting"]["options"] = ["x forward, z up", "x back, z up"]
    write_robot(where, robot)
    (where / "case.json").write_text(json.dumps(_case()), encoding="utf-8")
    elf = build(environment(), where / "sketch", SKETCH, "micro")
    done = subprocess.run(
        [python(), "-B", "-I", str(environment() / "robotsim" / "scenarios.py"),
         "--case", str(where / "case.json"), "--firmware", f"own={elf}",
         "--out", str(where / "out"), "--workers", "2"],
        cwd="/", env=EMPTY, capture_output=True, text=True, timeout=900, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-3000:]
    found = json.loads((where / "out" / "report.json").read_text(encoding="utf-8"))
    return found, (where / "out" / "report.html").read_text(encoding="utf-8")


def test_it_runs_under_every_setting_and_says_under_which_it_stands(
    report: tuple[dict[str, Any], str],
) -> None:
    found, page = report
    stood = {s["setting"]["imu.mounting"]: s["stood_through"]["own"] for s in found["settings"]}
    assert stood == {"x forward, z up": ["push"], "x back, z up": []}
    assert found["shown_setting"] == {"imu.mounting": "x forward, z up"}
    wrong = next(r for r in found["runs"] if r["setting"]["imu.mounting"] == "x back, z up")
    assert wrong["as_the_design_wants"] is False
    assert wrong["traces"]["look_first_at"]["role"] == "firmware or wiring"
    assert "stood in 1 of the 2 ways" in page and "X arrow points forward" in page


def test_each_part_put_the_wrong_way_round_makes_it_fall_and_is_put_down_to_firmware_or_wiring(
    report: tuple[dict[str, Any], str],
) -> None:
    faults = report[0]["faults"]
    assert tuple(r["flips"][0] for r in faults["runs"]) == FALLS
    for run in faults["runs"]:
        assert run["measured"]["outcome"]["value"] == "fell", run["flips"]
        first = run["traces"]["look_first_at"]
        assert first["role"] == "firmware or wiring", run["flips"]
        *side, part = run["flips"][0].split()
        assert {"motor": "motor turned", "encoder": "count", "sensor": "sensor"}[part] in (
            first["what"]
        )
        assert not side or side[0] in first["what"]
    assert faults["all_found"] is True


def test_the_sweep_draws_the_same_numbers_from_the_same_seed(
    report: tuple[dict[str, Any], str],
) -> None:
    sweeps = report[0]["sweeps"]
    assert [r["setting"]["motor.gear_play"] for r in sweeps["grid"]] == [0, 1]
    ranges = {e["what"]: e["range"] for e in report[0]["assumed_numbers"]}
    first, second = (r["setting"] for r in sweeps["drawn"])
    for what, (low, high) in ranges.items():
        assert low <= first[what] <= high
        assert first[what] != second[what]
    again = ask(
        """
import random
chance = random.Random(7)
out([chance.uniform(*r) for r in json.loads(sys.argv[2])])
""",
        json.dumps(list(ranges.values())),
    )
    assert [first[what] for what in ranges] == again


def test_each_assumed_number_is_run_alone_at_both_ends_of_its_range(
    report: tuple[dict[str, Any], str],
) -> None:
    found, page = report
    shown, runs = found["shown_setting"], found["sweeps"]["alone"]
    wanted = [{**shown, e["what"]: end} for e in found["assumed_numbers"] for end in e["range"]]
    assert [r["setting"] for r in runs] == wanted
    felled = {
        e["what"]
        for i, e in enumerate(found["assumed_numbers"])
        if any(r["measured"]["outcome"]["value"] != "stood" for r in runs[2 * i : 2 * i + 2])
    }
    named = page[page.index("Each number changed alone") :].split("<table")[0]
    called = ask("import report; out(report.NAMES)")
    assert {
        e["what"]
        for e in found["assumed_numbers"]
        if f"<b>{html.escape(called.get(e['what'], e['what']))}</b>" in named
    } == felled
    assert ("is far enough off" in page) is bool(felled)


def test_a_number_that_alone_makes_it_fall_is_told_first_and_asked_for_on_the_bench(
    report: tuple[dict[str, Any], str],
) -> None:
    found = copy.deepcopy(report[0])
    whats = [entry["what"] for entry in found["assumed_numbers"]]
    at = whats.index("motor.friction_torque")
    # The number becomes the sensor's error at rest, and the robot falls at the most of it.
    found["assumed_numbers"][at] |= {"what": "imu.gyro_zero.y", "unit": "deg/s"}
    for run, value in zip(found["sweeps"]["alone"][2 * at :][:2], (3, 17), strict=True):
        run["setting"]["imu.gyro_zero.y"] = value
    for part in ("grid", "drawn"):
        found["sweeps"][part] = []
    script = """
import report
found = json.load(open(sys.argv[2]))
calm = report.page(found)
found["sweeps"]["alone"][int(sys.argv[3])]["measured"]["outcome"]["value"] = "fell"
out([calm, report.page(found)])
"""
    with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
        json.dump(found, file)
        file.flush()
        pages = ask(script, file.name, str(2 * at + 1))
    firsts = [page.split("What happened in each scenario")[0] for page in pages]
    assert "is far enough off" not in firsts[0] and "read at rest?" not in firsts[0]
    told = "error of the turning-rate sensor at rest, Y axis</b> (stood at 3; not at 17 degrees/s)"
    assert told in firsts[1] and "What does the sensor read at rest?" in firsts[1]


@pytest.mark.parametrize(
    ("outcome", "change", "verdict"),
    [
        ("stood", {}, None),  # pushed and not fallen: nothing was seen of what follows a fall
        ("fell", {}, False),
        ("stood", {"pushes": [], "pack": [{"after_let_go": {"value": 1}}]}, False),
        ("stood", {"pushes": []}, False),
        # Laid down in a hand that never got it onto the floor: the scenario did not happen.
        (
            "not decided",
            {"pushes": [], "laid_down": {**LAID, "on_the_floor_in_the_hand": False}},
            None,
        ),
        (
            "not decided",
            {"pushes": [], "laid_down": {**LAID, "on_the_floor_in_the_hand": True}},
            False,
        ),
    ],
)
def test_motors_left_on_count_only_where_the_robot_was_seen_down(
    outcome: str, change: dict[str, Any], verdict: bool | None
) -> None:
    push = {"after_let_go": {"value": 1}}
    measured = {
        "asked": {"pushes": [push], "pack": [], "laid_down": None, **change},
        "outcome": {"value": outcome},
        "motors_at_the_end": "on",
        "body_first_touched_the_floor": {"value": 2} if outcome == "fell" else None,
    }
    script = """
from scenarios import as_wanted
out(as_wanted({"motors": "off", "because": "a"}, json.loads(sys.argv[2])))
"""
    assert ask(script, json.dumps(measured)) is verdict


def test_the_page_stands_alone_and_says_what_it_is(report: tuple[dict[str, Any], str]) -> None:
    found, page = report
    assert found["label"] == "simulated"
    assert page.index("SIMULATED") < page.index("<h1>")
    # Nothing is fetched, and a case's words are words and not markup.
    assert not re.search(r"""(?:src|href)=|url\(|https?:""", page)
    assert "Pushed &lt;b&gt;gently&lt;/b&gt;" in page and "Pushed <b>" not in page
    assert "not simulated" in page and "no USB yet" in page
    for line in found["not_covered"]:
        assert line.split(",")[0][:40].replace("'", "&#x27;") in page
    for entry in (*found["assumed_numbers"], *found["choices"]):
        assert entry["what"] in page
    assert page.count("<svg") == 5, "a plot for each role, the electrical one's two"
    assert "Where does" not in page and "How does the sensor board sit?" in page


REFUSE = """
from scenarios import read_case
try:
    read_case(sys.argv[2])
except RobotError as error:
    out(str(error))
else:
    out(None)
"""


@pytest.mark.parametrize(
    ("path", "value", "words"),
    [
        (("scenarios", 0, "seconds"), {"value": 2, "unit": "s"}, "its source or say"),
        (("scenarios", 0, "expect"), {"outcome": "flew", "because": "a"}, "outcome is not one of"),
        (("scenarios", 0, "expect"), {"because": "a"}, "wants one thing"),
        (("scenarios", 0, "pushes", 0, "moves"), "the floor", "moves is not one of"),
        (("scenarios", 1, "name"), "push", "two of one name"),
        (("scenarios", 1, "seconds"), stated(1, "s"), "is not simulated and still says how"),
        (("limits", "patience"), stated(1, "s"), "limits.patience is not a field"),
        (("faults", "scenario"), "drive", "not the name of a simulated scenario"),
        (("sweeps", "grid", 0, "values"), ["much"], "are not numbers"),
        (("sweeps", "alone"), 1, "from 2 to 9"),
        (("sweeps", "random", "seed"), 1.5, "are not whole numbers"),
        (("robot",), "../robot.json", "beside the description"),
    ],
)
def test_a_case_that_is_not_whole_is_refused(
    tmp_path: Path, path: tuple[Any, ...], value: Any, words: str
) -> None:
    case = _case()
    at: Any = case
    for step in path[:-1]:
        at = at[step]
    at[path[-1]] = value
    (tmp_path / "case.json").write_text(json.dumps(case), encoding="utf-8")
    answer = ask(REFUSE, tmp_path / "case.json")
    assert answer is not None and words in answer
