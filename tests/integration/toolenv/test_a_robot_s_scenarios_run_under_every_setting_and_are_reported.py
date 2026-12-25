"""A whole case on the tests' own robot and firmware: every setting, faults, sweeps, report."""

from __future__ import annotations

import copy
import hashlib
import html
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
from avrsim_rig import EMPTY, build, environment
from robot_fixture import ROBOT, SKETCH, said, stated, write_robot
from robotsim_rig import ask, python

pytestmark = pytest.mark.integration

HEAVY, CREEPS = "body half as heavy again", "gyroscope off by -5 degrees/s"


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
            "pack_voltage_least": stated(7.0, "V"),
            "motor_current_for_a_second": stated(50, "A"),
            "motor_current_peak": stated(50, "A"),
            "pack_current_for_a_second": stated(50, "A"),
            "floor_force": stated(5000, "N"),
        },
        "firmwares": {"own": {"is": "a sketch of <the tests>"}},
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
    case = _case()
    case["firmwares"]["own"]["sources"] = "program"
    (where / "program" / "src").mkdir(parents=True)
    (where / "program" / "src" / "sketch.cpp").write_text(SKETCH, encoding="utf-8")
    (where / "case.json").write_text(json.dumps(case), encoding="utf-8")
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
    assert wrong["look_first_at"]["key"] == "mounting"
    assert "balances in 1 of the 2 ways" in page and "X arrow points forward" in page
    assert "Own</b> firmware (a sketch of &lt;the tests&gt;)" in page


def test_firmware_using_what_is_not_modelled_or_a_missing_limit_is_named_and_never_ticked(
    tmp_path: Path,
) -> None:
    robot = copy.deepcopy(ROBOT)
    for name in ("red_positive_turns", "a_leads_b_turning"):
        robot["motor"][name] = said("counterclockwise")
    robot["imu"]["mounting"] = said("x forward, z up")
    write_robot(tmp_path, robot)
    case = _case()
    del case["faults"], case["sweeps"], case["scenarios"][1]
    # The sketch, and the same one that also sets an offset register of its sensor to nothing.
    offset = SKETCH.replace("put(0x6B, 0x01);", "put(0x6B, 0x01); put(0x06, 0x00);")
    assert offset != SKETCH
    elves = [
        f"--firmware={name}={build(environment(), tmp_path / name, sketch, 'micro')}"
        for name, sketch in (("own", SKETCH), ("offset", offset))
    ]
    found = []
    for limits in (case["limits"], {"tilt": stated(30, "deg")}):
        case["limits"] = limits
        (tmp_path / "case.json").write_text(json.dumps(case), encoding="utf-8")
        done = subprocess.run(
            [python(), "-B", "-I", str(environment() / "robotsim" / "scenarios.py"),
             "--case", str(tmp_path / "case.json"), *elves, "--out", str(tmp_path / "out")],
            cwd="/", env=EMPTY, capture_output=True, text=True, timeout=900, check=False,
        )  # fmt: skip
        assert done.returncode == 0, done.stderr[-3000:]
        told = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
        page = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
        found.append(({run["firmware"]: run for run in told["runs"]}, told, page))
    (runs, told, page), (lacking, unjudged, without) = found
    assert runs["own"]["as_the_design_wants"] is True
    assert runs["own"]["firmware_did_what_is_not_modelled"] == []
    assert runs["offset"]["as_the_design_wants"] is None
    assert runs["offset"]["measured"]["outcome"]["value"] == "not decided"
    assert runs["offset"]["firmware_did_what_is_not_modelled"] == ["mpu6050:0x06"]
    assert told["settings"][0]["stood_through"] == {"own": ["push"], "offset": []}
    first = page.split("<h2>The short answer")[1].split("Not covered")[0]
    assert "does not model: mpu6050:0x06" in first and "not decided whether" in first
    assert lacking["own"]["as_the_design_wants"] is None
    assert lacking["own"]["measured"]["outcome"]["value"] == "stood"
    assert unjudged["settings"][0]["usually_stood_through"] == {"own": [], "offset": []}
    first = without.split("<h2>The short answer")[1].split("Not covered")[0]
    assert "no run gets a tick: motor current for a second" in first and "floor force" in first
    details = without.split("<h2>Details</h2>")[1]
    assert "No limit was given for these" in details and "floor force" in details
    for words in (page, without):
        assert "does not balance" not in words


def test_a_part_broken_on_purpose_costs_the_tick_and_is_named_or_the_cause_is_not_clear(
    report: tuple[dict[str, Any], str],
) -> None:
    found, page = report
    faults = found["faults"]
    assert len(faults["runs"]) == len(ask("from faults import FAULTS; out([*FAULTS])")) == 32
    for run in faults["runs"]:
        name, first = run["faults"][0], run["look_first_at"]
        assert run["as_the_design_wants"] is not True or name == HEAVY, name
        if name in (HEAVY, CREEPS):
            assert first is None
            continue
        assert first["role"] == run["whose"], name
        side = name.split()[0]
        assert side not in ("left", "right") or side in first["what"], name
    assert faults["ticked"] == [HEAVY] and faults["cause_not_clear"] == [CREEPS]
    assert faults["pointed_wrong"] == [] and faults["all_found"] is False
    assert f"It did not notice: {HEAVY}." in page and "What does it weigh?" in page


def test_every_shown_run_is_made_again_with_the_model_s_own_choices_made_otherwise(
    report: tuple[dict[str, Any], str],
) -> None:
    for run in report[0]["runs"]:
        whats = [other["what"] for other in run.get("modelled_otherwise_too", [])]
        if run["setting"] != report[0]["shown_setting"]:
            assert whats == [], "it fell, and is not shown"
            continue
        assert whats == [
            "the sensor's filter with two poles", "wheels.friction at 0.4 1",
            "wheels.friction at 1.2 1", "wheels.rolling_resistance at 0.05 1",
            "contacts.friction at 0.3 1", "contacts.friction at 1 1",
            "contacts.stiffness_time at 2 ms", "contacts.stiffness_time at 20 ms",
            "motor.friction_torque at 0.08 N*m",
        ]  # fmt: skip
        assert run["flips_with"] == [] and run["as_the_design_wants"] is True


def test_the_report_says_what_it_is_and_what_each_program_was_built_from(
    report: tuple[dict[str, Any], str],
) -> None:
    found, _ = report
    assert (found["kind"], found["version"]) == ("robot_simulation_report", 1)
    sha = hashlib.sha256(SKETCH.encode()).hexdigest()
    assert found["firmwares"]["own"]["sources"] == [{"path": "src/sketch.cpp", "sha256": sha}]
    assert found["proven_causes"] == [], "no change was tried, whatever the traces hint at"
    # A finished program was given beside them, and nothing binds the two.
    assert found["firmwares"]["own"]["sources_checked"] is False
    assert found["firmwares"]["own"]["sources_note"] == "the sources were given, not checked"
    assert "the sources were given, not checked" in report[1]


CAUSE = {
    "id": "left-wheel-backwards",
    "what": "The program saw the left wheel turn the wrong way.",
    "about": ["M1", "U1"],
    "changed": "how the program reads the left wheel's two wires",
    "before": "old", "after": "new",
}  # fmt: skip


def test_two_programs_that_are_not_built_or_started_alike_prove_no_cause(tmp_path: Path) -> None:
    for at, (what, other, words) in enumerate((
        ("environment", {"project": ".", "environment": "stack"}, "not built alike"),
        ("start", {"rests_at": stated(-30, "deg"), "still": stated(1, "s"),
                   "lifted_over": stated(1, "s"), "held": stated(1, "s")}, "not started alike"),
    )):  # fmt: skip
        files = {"main.cpp": "int a;", "platformio.ini": ""}
        path = _with_a_cause(tmp_path / str(at), {**files, "wheel.cpp": "int c;"})
        (path.parent / "old" / "platformio.ini").write_text("", encoding="utf-8")
        case = json.loads(path.read_text(encoding="utf-8"))
        for one in case["firmwares"].values():
            one["build"] = {"project": ".", "environment": "micro"}
        path.write_text(json.dumps(case), encoding="utf-8")
        assert ask(REFUSE, path) is None
        case["firmwares"]["new"]["build" if what == "environment" else what] = other
        path.write_text(json.dumps(case), encoding="utf-8")
        told = ask(REFUSE, path)
        assert told is not None and words in told


def _with_a_cause(where: Path, new: dict[str, str] | None = None, **changed: Any) -> Path:
    """A case of two programs that differ in one source file, and what that change is to prove."""
    write_robot(where)
    for name, files in (
        ("old", {"main.cpp": "int a;", "wheel.cpp": "int b;"}),
        ("new", new or {"main.cpp": "int a;", "wheel.cpp": "int c;"}),
    ):
        (where / name).mkdir()
        for file, text in files.items():
            (where / name / file).write_text(text, encoding="utf-8")
    case = _case()
    case["firmwares"] = {n: {"is": f"the {n} one", "sources": n} for n in ("old", "new")}
    case["causes"] = [{**CAUSE, **changed}]
    del case["faults"], case["sweeps"]
    (where / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return where / "case.json"


@pytest.mark.parametrize(
    ("changed", "new", "words"),
    [
        ({}, {"main.cpp": "int d;", "wheel.cpp": "int c;"}, "2 source files differ, so it is not"),
        ({}, {"main.cpp": "int a;", "wheel.cpp": "int b;"}, "0 source files differ, so it is not"),
        ({}, {"main.cpp": "int a;", "wheel.cpp": "int c;", "more.h": ""}, "2 source files differ"),
        ({"what": "Pins 2 and 3 are exchanged."}, None, "what holds a figure"),
        ({"about": ["M9"]}, None, "about names something that is not in the wiring"),
        ({"about": []}, None, "about names something that is not in the wiring"),
        ({"before": "older"}, None, "before is no firmware whose sources are given"),
        ({"id": "Left Wheel"}, None, "id is not small letters"),
    ],
)
def test_a_cause_that_is_not_one_known_change_is_refused(
    tmp_path: Path, changed: dict[str, Any], new: dict[str, str] | None, words: str
) -> None:
    answer = ask(REFUSE, _with_a_cause(tmp_path / "a", new, **changed))
    assert answer is not None and words in answer


HASH = """
import signal
signal.alarm(20)
if sys.argv[2] == "sources":
    from causes import read_programs
    ask = lambda: read_programs({"own": {"is": "a", "sources": "program"}}, sys.argv[3])
else:
    import loop
    loop.AVRSIM = sys.argv[3]
    ask = loop.simulation_files
try:
    out(["read", len(ask())])
except RobotError as error:
    out(["refused", str(error)])
"""


@pytest.mark.parametrize("whose", ["sources", "simulation"])
@pytest.mark.parametrize(
    ("spoil", "words"),
    [
        ("nothing", None),
        ("linked folder", "is a link"),
        ("linked file", "is a link"),
        ("linked top", "is a link"),
        ("unreadable folder", "cannot be read"),
        ("pipe", "is no regular file"),
        ("empty", "holds no files"),
        ("many", "holds more than 5000 files"),
        ("large", "is larger than 67108864 bytes"),
    ],
)
def test_a_list_of_hashed_files_is_whole_or_refused(
    tmp_path: Path, whose: str, spoil: str, words: str | None
) -> None:
    """A folder or file that is passed over in silence would leave a list that looks complete."""
    top, other = tmp_path / "program", tmp_path / "other"
    (top / "bin").mkdir(parents=True)
    other.mkdir()
    (other / "main.cpp").write_text("int a;", encoding="utf-8")
    if spoil != "empty":
        (top / "bin" / "main.cpp").write_text("int a;", encoding="utf-8")
    if spoil == "linked folder":
        (top / "more").symlink_to(other)
    elif spoil == "linked file":
        (top / "more.cpp").symlink_to(other / "main.cpp")
    elif spoil == "linked top":
        top.rename(tmp_path / "moved")
        top.symlink_to(tmp_path / "moved")
    elif spoil == "unreadable folder":
        (top / "more").mkdir(mode=0)
    elif spoil == "many":
        for number in range(5001):
            (top / f"{number}.h").touch()
    elif spoil == "large":
        with (top / "more.cpp").open("wb") as file:
            file.truncate((64 << 20) + 1)
    elif spoil == "pipe":
        os.mkfifo(top / "more.cpp")
    at = tmp_path / "case.json" if whose == "sources" else top / "bin" / "avrsim"
    said, told = ask(HASH, whose, at)
    # The simulation may lie behind links in a tool environment: what they lead to is hashed.
    if words is None or (whose == "simulation" and words == "is a link"):
        assert said == "read"
        assert whose == "sources" or (told > 10) is True
    else:
        assert said == "refused" and words in told


def test_sources_that_lie_behind_a_linked_folder_are_refused(tmp_path: Path) -> None:
    (tmp_path / "other" / "program").mkdir(parents=True)
    (tmp_path / "other" / "program" / "main.cpp").write_text("int a;", encoding="utf-8")
    (tmp_path / "way").symlink_to(tmp_path / "other")
    script = HASH.replace('"sources": "program"', '"sources": "way/program"')
    said, told = ask(script, "sources", tmp_path / "case.json")
    assert said == "refused" and "lies behind one" in told
    straight = HASH.replace('"sources": "program"', '"sources": "other/program"')
    assert ask(straight, "sources", tmp_path / "case.json")[0] == "read"


TWO_PROGRAMS = """
from concurrent.futures import ThreadPoolExecutor
import scenarios
scenarios.ProcessPoolExecutor = lambda workers, mp_context: ThreadPoolExecutor(1)
true_run = json.load(open(sys.argv[3]))
stands = json.loads(sys.argv[4])
def run(job):
    says = stands[job.firmware]
    good = (job.setting["imu.mounting"] in says["ways"] and job.scenario.name in says["runs"]
            and not (job.otherwise and says["never otherwise"]))
    good = good or bool(says["only"] and says["only"] in (job.otherwise or ""))
    ran = json.loads(json.dumps(true_run))
    ran["measured"]["outcome"]["value"] = "stood" if good else says.get("else", "fell")
    if says.get("else") == "not decided":
        ran["measured"]["let_go_after_power_on"] = None
    if says.get("else"):
        ran["measured"] |= says["measured"]
    return {**ran, "firmware": job.firmware, "setting": job.setting,
            "scenario": job.scenario.name, "faults": [], "whose": None,
            "as_the_design_wants": good, "as_usually_modelled": good, "flips_with": [],
            "modelled_otherwise": job.otherwise}
scenarios.run = run
case = scenarios.read_case(sys.argv[2])
found = scenarios.simulate_case(case, {name: sys.argv[2] for name in stands}, 1,
                                built=json.loads(sys.argv[5]))
import report
out([found["proven_causes"], len(found["settings"]), report.page(found)])
"""


PROVEN = """
import causes
one = causes.Cause("a", "b", ("M1",), "c", "old", "new")
def way(before_usual, before_sure):
    return {"usually_stood_through": {"old": before_usual, "new": ["push"]},
            "stood_through": {"old": before_sure, "new": ["push"]}}
# What the runs under the other choices say is given as "in no way", so that only the ways decide.
out([len(causes.proven_causes([one], [way([], []), way(*given)], ["push"], lambda name: True))
     for given in (([], []), (["push"], []), ([], ["push"]), (["push"], ["push"]))])
"""


def test_a_program_that_stood_in_any_way_before_its_change_proves_no_cause() -> None:
    """Whether in the usual settings alone or surely, and whatever else the runs say of it."""
    assert ask(PROVEN) == [1, 0, 0, 0]


def test_a_cause_is_proven_only_where_nothing_stood_before_and_its_change_made_it_stand(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    case = _with_a_cause(tmp_path / "a")
    robot = json.loads((case.parent / "robot.json").read_text(encoding="utf-8"))
    ways = ["x forward, z up", "x back, z up", "x left, z up"]
    robot["imu"]["mounting"]["options"] = ways
    (case.parent / "robot.json").write_text(json.dumps(robot), encoding="utf-8")
    raw = json.loads(case.read_text(encoding="utf-8"))
    raw["scenarios"].insert(1, {**raw["scenarios"][0], "name": "again"})
    case.write_text(json.dumps(raw), encoding="utf-8")
    (tmp_path / "run.json").write_text(json.dumps(report[0]["runs"][0]), encoding="utf-8")
    never = {"ways": [], "runs": ["push", "again"], "only": None, "never otherwise": False}

    def proven(old: Any, new: Any, built: tuple[str, ...] = ("old", "new")) -> Any:
        stands = json.dumps({"old": {**never, **old}, "new": {**never, **new}})
        causes, of, page = ask(TWO_PROGRAMS, case, tmp_path / "run.json", stands, json.dumps(built))
        assert of % 3 == 0
        told = [
            [c[key] * 3 // of for key in ("stood_before", "stood_after", "stood_surely_before",
                                          "stood_surely_after")]
            for c in causes
        ]  # fmt: skip
        return told, causes, page

    counts, causes, page = proven({}, {"ways": ways[:2]})
    assert counts == [[0, 2, 0, 2]] and "sure to stand" not in page
    said = {key: CAUSE[key] for key in ("id", "what", "about", "changed")}
    assert {key: causes[0][key] for key in said} == said
    assert set(causes[0]) == {*said, "stood_before", "stood_after", "stood_surely_before",
                              "stood_surely_after", "of"}  # fmt: skip
    counts, _, page = proven({}, {"ways": ways[:1], "never otherwise": True})
    first = page.split("Check these before")[0]
    assert counts == [[0, 1, 0, 0]] and html.escape(str(CAUSE["what"])) in first
    assert "This repairs that one fault. It does not make the robot sure to stand." in first
    for old, new in (
        ({}, {}),
        ({"ways": ways[:1]}, {"ways": ways[:1]}),
        ({"ways": ways[:1]}, {"ways": ways[:2]}),
        # It stood in one of the two runs it is to stand through: that is no way it stood in.
        ({}, {"ways": ways[:1], "runs": ["push"]}),
        # The robot stood before the change with something unsettled taken otherwise.
        ({"only": "wheels.friction at 0.4"}, {"ways": ways[:1]}),
    ):
        assert proven(old, new)[1] == [], (old, new)
    # A run that was not seen to fall does not say that it did: cut short, or stopped in the hand.
    held = json.loads(json.dumps(report[0]["runs"][0]["measured"]["in_the_hand"]))
    never_ran = {**held, "motors_first_acted_after_power_on": None}
    for measured, proves in (
        ({"spoiled_by": ["cut short"], "in_the_hand": never_ran}, False),
        ({"spoiled_by": [], "in_the_hand": held}, False),
        ({"spoiled_by": [], "in_the_hand": never_ran}, True),
    ):
        unseen = {"else": "not decided", "measured": measured}
        assert bool(proven(unseen, {"ways": ways[:1]})[1]) is proves, measured
    # A fall in a run the board gave no account of may come of what the board does not model.
    for account, proves in (([], True), (None, False)):
        fell = {"else": "fell", "measured": {"firmware_used_unmodelled": account}}
        assert bool(proven(fell, {"ways": ways[:1]})[1]) is proves, account
    # Nothing binds a program that was not built here to the sources that differ.
    for built in ((), ("old",), ("new",)):
        assert proven({}, {"ways": ways[:2]}, built)[1] == []


def test_every_way_that_stood_and_not_only_the_shown_one_is_run_again_otherwise(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    """A way that falls once something unsettled is taken otherwise is never counted as sure."""
    case = _with_a_cause(tmp_path / "a")
    (tmp_path / "run.json").write_text(json.dumps(report[0]["runs"][0]), encoding="utf-8")
    never = {"ways": [], "runs": ["push"], "only": None, "never otherwise": False}
    ways = ["x forward, z up", "x back, z up"]
    stands = json.dumps({"old": never, "new": {**never, "ways": ways, "never otherwise": True}})
    causes, of, page = ask(TWO_PROGRAMS, case, tmp_path / "run.json", stands, '["old", "new"]')
    assert causes[0]["stood_after"] * 3 // of == 2 and causes[0]["stood_surely_after"] == 0
    assert "the robot balances" not in page


def test_the_case_names_the_program_that_is_swept_and_broken(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    """The one a person loads, though another stood in as many runs and comes first."""
    at = _with_a_cause(tmp_path / "a")
    case: dict[str, Any] = json.loads(at.read_text(encoding="utf-8"))
    case["faults"] = {"scenario": "push"}
    case["sweeps"] = {"scenario": "push", "together": [{"motor.gear_play": 1}]}
    (tmp_path / "run.json").write_text(json.dumps(report[0]["runs"][0]), encoding="utf-8")
    stands = {"ways": ["x forward, z up"], "runs": ["push"], "only": None, "never otherwise": False}
    script = TWO_PROGRAMS.replace(
        '[found["proven_causes"], len(found["settings"]), report.page(found)]',
        "[found['tested_further'], sorted({r['firmware'] for r in (*found['faults']['runs'],"
        " *found['sweeps']['together'][0]['runs'])})]")  # fmt: skip
    script = script.replace(
        '"faults": [], "whose": None', '"faults": [*job.faults], "whose": "a role"'
    )
    assert script != TWO_PROGRAMS
    for further, asked in ((None, "old"), ("new", "new")):
        told = {**case, "tested_further": further} if further else case
        at.write_text(json.dumps(told), encoding="utf-8")
        both = json.dumps({"old": stands, "new": stands})
        assert ask(script, at, tmp_path / "run.json", both, "[]") == [asked, [asked]]


PROGRAMS = """
import os, tempfile
import causes, scenarios
case = scenarios.Case("", "", [], {}, None, None)
try:
    given = causes.read_programs(json.load(open(sys.argv[2]))["firmwares"], sys.argv[2])
    case = scenarios.Case("", "", [], {}, None, None, firmwares=given)
    asked = dict(scenarios._firmware(text) for text in json.loads(sys.argv[4]))
    with tempfile.TemporaryDirectory() as where:
        paths, built = scenarios._programs(case, asked, sys.argv[3], where)
        out([{name: open(path, "rb").read().decode() for name, path in paths.items()}, built])
except RobotError as error:
    out(str(error))
"""


def _built(where: Path) -> tuple[Path, dict[str, Any]]:
    """A case of one program, and the harness's record of building it."""
    main = where / "program" / "src" / "main.cpp"
    main.parent.mkdir(parents=True)
    main.write_text("int a;", encoding="utf-8")
    (where / "program" / "platformio.ini").write_text("[env:micro]", encoding="utf-8")
    how = {"project": ".", "environment": "micro"}
    told = {"own": {"is": "a", "sources": "program", "build": how}}
    (where / "case.json").write_text(json.dumps({"firmwares": told}), encoding="utf-8")
    (where / "0.elf").write_text("built", encoding="utf-8")
    texts = {"elf": "built", "ini": "[env:micro]", "main": "int a;"}
    sha = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()}
    entry = {"elf": "0.elf", "elf_sha256": sha["elf"], **how,
             "sources": {"platformio.ini": sha["ini"], "src/main.cpp": sha["main"]}}  # fmt: skip
    record = {"kind": "robot_programs", "version": 1, "toolchain": {}, "programs": {"own": entry}}
    return where / "case.json", record


def test_only_a_program_the_record_binds_to_its_sources_counts_as_built_from_them(
    tmp_path: Path,
) -> None:
    case, record = _built(tmp_path)
    at = tmp_path / "programs.json"
    at.write_text(json.dumps(record), encoding="utf-8")
    assert ask(PROGRAMS, case, at, '["own"]') == [{"own": "built"}, ["own"]]
    given = tmp_path / "given.elf"
    given.write_text("any", encoding="utf-8")
    assert ask(PROGRAMS, case, at, json.dumps([f"own={given}"])) == [{"own": "any"}, []]
    assert "no program file is given for other" in ask(PROGRAMS, case, at, '["other"]')


@pytest.mark.parametrize(
    ("spoil", "words"),
    [
        ("sources", "from other sources than"),
        ("record", "from other sources than"),
        ("environment", "otherwise than the case says"),
        ("project", "otherwise than the case says"),
        ("elf", "is not the file that was built"),
        ("link", "cannot be read as a plain file"),
        ("two names", "no regular file of one name"),
        ("pipe", "no regular file of one name"),
        ("elsewhere", "beside the description"),
        ("kind", "no record of built programs"),
    ],
)
def test_a_record_that_does_not_fit_the_case_or_its_file_is_refused(
    tmp_path: Path, spoil: str, words: str
) -> None:
    case, record = _built(tmp_path)
    entry, elf = record["programs"]["own"], tmp_path / "0.elf"
    if spoil == "sources":
        (tmp_path / "program" / "src" / "main.cpp").write_text("int b;", encoding="utf-8")
    elif spoil == "record":
        del entry["sources"]["src/main.cpp"]
    elif spoil in ("environment", "project"):
        entry[spoil] = "other"
    elif spoil == "elf":
        elf.write_text("other", encoding="utf-8")
    elif spoil == "link":
        elf.rename(tmp_path / "moved.elf")
        elf.symlink_to(tmp_path / "moved.elf")
    elif spoil == "two names":
        os.link(elf, tmp_path / "second.elf")
    elif spoil == "pipe":
        elf.unlink()
        os.mkfifo(elf)
    elif spoil == "elsewhere":
        entry["elf"] = "../0.elf"
    else:
        record["kind"] = "other"
    (tmp_path / "programs.json").write_text(json.dumps(record), encoding="utf-8")
    assert words in ask(PROGRAMS, case, tmp_path / "programs.json", '["own"]')


SCRIPTED = """
import dataclasses
from concurrent.futures import ThreadPoolExecutor
import report, scenarios
fails, laid = json.loads(sys.argv[4]), json.loads(sys.argv[5])
scenarios.ProcessPoolExecutor = lambda workers, mp_context: ThreadPoolExecutor(1)
true_run = json.load(open(sys.argv[3]))
def run(job):
    good = not any(word in (job.otherwise or "") for word in fails) and not job.faults
    gyro = job.setting.get("motor.gear_play", 0)
    good = good and gyro <= (2 if job.scenario.name == "long" else 1.1)
    if job.scenario.name == "long":
        good = good and job.setting.get("motor.friction_torque", 0) <= 0.05
    return {**json.loads(json.dumps(true_run)), "firmware": job.firmware, "setting": job.setting,
            "scenario": job.scenario.name, "faults": list(job.faults), "whose": "a role",
            "as_the_design_wants": good, "as_usually_modelled": good, "flips_with": [],
            "modelled_otherwise": job.otherwise}
scenarios.run = run
case = scenarios.read_case(sys.argv[2])
if laid:
    lay = scenarios.Lay(1.0, 0.5, 0.5, 0.5)
    case.scenarios[0] = dataclasses.replace(case.scenarios[0], lay=lay)
if json.loads(sys.argv[7]):
    case.scenarios.append(dataclasses.replace(case.scenarios[0], name="long", says="Longer"))
    case = dataclasses.replace(case, fine="long")
found = scenarios.simulate_case(case, {"own": sys.argv[6]}, 1)
one = found["settings"][0]
out([[one[how]["own"] for how in ("stood_through", "usually_stood_through")],
     found["runs"][0]["as_the_design_wants"],
     found["runs"][0]["flips_with"], found["sweeps"]["fine"], report.page(found)])
"""


def _scripted(
    where: Path, report: Any, fails: list[str], laid: bool = False, longer: bool = False
) -> Any:
    write_robot(where)
    (where / "case.json").write_text(json.dumps(_case()), encoding="utf-8")
    (where / "run.json").write_text(json.dumps(report[0]["runs"][0]), encoding="utf-8")
    (where / "elf").write_bytes(b"any")
    return ask(SCRIPTED, where / "case.json", where / "run.json", json.dumps(fails),
               json.dumps(laid), where / "elf", json.dumps(longer))  # fmt: skip


def test_a_tick_that_a_choice_of_the_model_decides_is_taken_back(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    stood, verdict, flips, _, _ = _scripted(tmp_path / "a", report, [])
    assert (stood, verdict, flips) == ([["push"]] * 2, True, [])
    for fails, flipping in (
        (["two poles"], "the sensor's filter with two poles"),
        (["stiffness_time at 20"], "contacts.stiffness_time at 20 ms"),
        (["0.5 times"], "the hand 0.5 times as firm"),
    ):
        stood, verdict, flips, fine, page = _scripted(tmp_path / "b", report, fails, laid=True)
        assert (stood, verdict, flips) == ([[], ["push"]], None, [flipping])
        assert "so it is open" in page and "no clear answer" in page
        first = page.split("Check these before")[0]
        assert (
            "<b>nobody can promise it.</b> In the usual settings (with no friction in the motors"
            in first
        )
        assert "the robot balances" not in first
        assert "it stood in none" not in first, "it did stand, and that is told"
        assert "1 of them not surely" in page and fine, "what it hangs on is looked into"


def test_the_fine_values_of_a_number_are_sought_down_to_a_small_gap(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    fine = _scripted(tmp_path, report, [])[3]
    assert [one["what"] for one in fine] == ["motor.gear_play"]
    assert fine[0]["from"] == {"value": 0, "fine_to_the_end": True}
    # The scripted robot is fine up to 1.1 of a range up to 3.
    assert 1.1 - 3 / 2**6 <= fine[0]["to"]["value"] <= 1.1
    assert fine[0]["to"]["fine_to_the_end"] is False


def test_a_number_that_only_a_longer_run_shows_to_spoil_it_is_found(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    *_, found, page = _scripted(tmp_path, report, [], longer=True)
    fine = {one["what"]: one for one in found}
    assert set(fine) == {"motor.gear_play", "motor.friction_torque"}
    assert 0.05 - 0.08 / 2**6 <= fine["motor.friction_torque"]["to"]["value"] <= 0.05
    assert "from 2 scenarios only" in page and "&#8220;Longer&#8221;" in page
    # The longer run bears more play than the swept one: what the swept one bears is fine.
    assert 1.1 - 3 / 2**6 <= fine["motor.gear_play"]["to"]["value"] <= 1.1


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
    spoiled = {
        e["what"]
        for i, e in enumerate(found["assumed_numbers"])
        if any(r["as_the_design_wants"] is not True for r in runs[2 * i : 2 * i + 2])
    }
    named = page[page.index("Each number changed alone") :].split("<table")[0]
    called = ask("import report; out(report.NAMES)")
    assert (
        {
            e["what"]
            for e in found["assumed_numbers"]
            if f"<b>{html.escape(called.get(e['what'], e['what']))}</b>" in named
        }
        == spoiled
        == {one["what"] for one in found["sweeps"]["fine"]}
    )
    first = page.split("Check these before")[0]
    assert first.count("On your robot it could be anything from ") == len(spoiled) > 0


STARTED = {
    "rests_at": stated(-32, "deg"), "still": stated(5, "s"),
    "lifted_over": stated(1, "s"), "held": stated(1, "s"), "ours": ["held"],
}  # fmt: skip


def _long_runs() -> dict[str, Any]:
    """Long runs at three frictions on two floors: one fell, one rolled far."""
    friction, floor = "motor.friction_torque", "wheels.rolling_resistance"
    runs = []
    for much, low, high in ((0, 0.1, 0.1), (0.03, 0.2, 0.3), (0.08, None, 7)):
        for rolls, way in ((0.02, low), (0.05, high)):
            runs.append(
                {
                    "firmware": "own", "set": {friction: much, floor: rolls},
                    "outcome": {"value": "fell" if way is None else "stood", "reason": "seen"},
                    "let_go_after_power_on": stated(7, "s"), "drift_at_the_end": None,
                    "fell_after": stated(7, "s") if way is None else None,
                    "travelled": stated(way or 1.1, "m"),
                    "after": [{"after": stated(60, "s"), "moved": way and stated(way, "m"),
                               "stands": way is not None}],
                }
            )  # fmt: skip
    names = {0: "none", 0.03: "a maker's", 0.08: "ours"}
    return {
        "firmwares": ["own"], "runs": runs,
        "down": {"what": friction, "values": [{"value": v, "says": w} for v, w in names.items()]},
        "across": {"what": floor, "values": [{"value": v, "says": "one"} for v in (0.02, 0.05)]},
    }  # fmt: skip


PAGE = "import report; out([report.page(one) for one in json.load(open(sys.argv[2]))])"


def _pages(where: Path, *reports: dict[str, Any]) -> list[str]:
    (where / "reports.json").write_text(json.dumps(reports), encoding="utf-8")
    pages = ask(PAGE, where / "reports.json")
    assert isinstance(pages, list)
    return pages


def test_the_sensor_s_error_at_rest_is_told_right_after_the_verdict_with_what_to_do(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    at = [entry["what"] for entry in found["assumed_numbers"]].index("motor.friction_torque")
    gyro = {"what": "imu.gyro_zero.y", "unit": "deg/s"}
    found["assumed_numbers"][at] |= {**gyro, "range": [-20, 20]}
    for run in found["sweeps"]["alone"]:
        run["setting"]["imu.gyro_zero.y"] = 0
    found["sweeps"] |= {"grid": [], "drawn": []}
    found["sweeps"]["fine"].append({**gyro, "from": {"value": -2.5, "fine_to_the_end": False},
                                    "to": {"value": 1.5, "fine_to_the_end": False}})  # fmt: skip
    (told,) = _pages(tmp_path, found)
    first = told.split("The short answer")[1].split("Check these before")[0]
    gyro_at = first.index("error of the turning-rate sensor at rest, Y axis")
    assert first.index("Does it balance?") < gyro_at < first.index("play in the gears")
    assert "it stood at every value tried from -2.5 to 1.5 degrees/s, changed alone" in first
    assert "could be anything from -20 to 20 degrees/s" in first
    assert "must measure the error each time it is switched on" in first
    assert first.count("from 1 scenario only") == 1
    # The other numbers take a line each, and what to do about them stands with the checks.
    checks = told.split("Check these before")[1].split("Not covered</h2>")[0]
    assert "Measure it on the real part." not in first
    assert "Play in the gears" in checks and "Measure it on the real part." in checks
    # What the simulation cannot see at all is said before a reader leaves the short answer.
    assert "brown-out" in first and "missed encoder counts" in first
    assert first.index("value tried up to 1.") < first.index("brown-out")
    assert "What does the sensor read at rest?" in told
    assert "What does the sensor read at rest?" not in report[1]


def test_a_trace_out_of_its_limits_is_told_beside_a_tick_and_beside_an_unclear_cause(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    ticked, unclear, falls, sometimes, hidden, many = (copy.deepcopy(report[0]) for _ in range(6))
    force = {
        "key": "force", "role": "mechanical", "what": "the floor's force on the body",
        "points": False, "limit": stated(50, "N"), "worst": stated(140, "N"), "made_to": False,
        "unsound": False, "left_its_limit_after_let_go": stated(2, "s"),
    }  # fmt: skip
    ticked["runs"][0]["left"] = [force]
    unclear["runs"][0] |= {"left": [force], "as_the_design_wants": False}
    for one in falls["settings"]:
        for how in ("stood_through", "usually_stood_through", "upright_through"):
            one[how] = {"own": []}
    sometimes["runs"][0]["left"] = [{**force, "in_every_way": False}]
    hidden["runs"][0]["left_only_otherwise"] = ["the floor's force"]
    many["runs"][0] |= {"left": [force] * 4, "as_the_design_wants": False}
    many["runs"][0]["how_it_stood"]["drift"] = stated(0.0002, "m/s")
    pages = _pages(tmp_path, ticked, unclear, falls, sometimes, hidden, many)
    one, two, three, four, five, six = pages
    assert "; and 2 more, in the details." in six, "what is left out is told"
    assert six.split("<h2>Details</h2>")[1].count("(reached 140 N, limit 50 N)") == 4
    assert six.count("away and came to rest") == 2, "in the table and in the details"
    assert "after 2 s, but not in every way it was modelled." in four
    assert "But modelled otherwise, out of limits: the floor&#x27;s force" in five
    told = "the floor&#x27;s force on the body (reached 140 N, limit 50 N) after 2 s"
    table = [page.split("What happened in each scenario")[1] for page in (one, two)]
    assert f"But: {told}" in table[0] and "as the design wants" in table[0]
    assert f"Cause not clear. Out of limits first: {told}" in table[1]
    assert "the robot does not balance" in three and "it stood in none" in three


def test_a_run_that_does_not_count_shows_no_trace_and_no_place_to_look(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    trace = {
        "key": "mounting", "role": "firmware, a sensor or its wiring", "what": "the sensor's seat",
        "points": True, "limit": stated(1, "deg"), "worst": stated(90, "deg"), "made_to": False,
        "unsound": True, "left_its_limit_after_let_go": stated(1, "s"),
    }  # fmt: skip
    pages = []
    for used in ([], ["mpu6050:0x06"], None):
        found = copy.deepcopy(report[0])
        for one in (found["runs"][0], found["faults"]["runs"][0]):
            one |= {"left": [trace], "look_first_at": None, "as_the_design_wants": None,
                    "firmware_did_what_is_not_modelled": used,
                    "left_only_otherwise": ["the floor's force"]}  # fmt: skip
            one["measured"] |= {
                "firmware_used_unmodelled": used,
                "outcome": {"value": "fell", "reason": "seen"},
                "body_first_touched_the_floor": stated(1, "s"),
            }
        pages += _pages(tmp_path, found)
    counts, used_more, unknown = pages
    assert counts.count("the sensor&#x27;s seat") == 3, "the table, the details and the faults"
    for page in (used_more, unknown):
        assert "the sensor&#x27;s seat" not in page and "But modelled otherwise" not in page
    assert "it is not known whether the firmware used" in unknown
    assert "it is not known whether the firmware used" not in counts + used_more


def test_no_way_that_surely_stands_is_told_as_no_promise_and_never_as_balancing(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    rolls, falls = (copy.deepcopy(report[0]) for _ in range(2))
    for found, outcome, trace in ((rolls, "stood", {"drift": "how fast"}), (falls, "fell", {})):
        for one in found["settings"]:
            one["stood_through"] = {"own": []}
        what = "motor.friction_torque at 0.08 N*m"
        found["runs"][0] |= {"as_the_design_wants": None, "flips_with": [what]}
        for other in found["runs"][0]["modelled_otherwise_too"]:
            if other["what"] == what:
                other |= {"as_the_design_wants": False, "outcome": outcome, "left": trace}
    for page, does in zip(
        _pages(tmp_path, rolls, falls), ("rolls away in the short runs", "falls"), strict=True
    ):
        first = page.split("Check these before")[0]
        assert "<b>nobody can promise it.</b> In the usual settings (with no friction" in first
        assert "it stood in 1 of the 2 ways" in first
        assert (
            f"But it {does} when the friction in the motor and its gears is high (0.08 N\u00b7m)."
        ) in first
        assert "the robot balances" not in page


def test_usual_settings_without_friction_are_told_as_a_mild_case_wherever_they_are_named(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    without, some = (copy.deepcopy(report[0]) for _ in range(2))
    for found, value in ((without, 0), (some, 0.03)):
        for one in found["settings"]:
            one["stood_through"] = {"own": []}
        for entry in found["assumed_numbers"]:
            if entry["what"] == "motor.friction_torque":
                entry["value"] = value
    kind = "with no friction in the motors, which no real motor has"
    for found in (without, some):
        found["long_runs"] = _long_runs()
    page, other = _pages(tmp_path, without, some)
    assert page.lower().count("usual settings") - 1 == page.count(f"usual settings ({kind})") >= 5
    first = page.split("Check these before")[0]
    assert f"In the usual settings ({kind}) it stood in 1 of the 2 ways" in first
    assert "a mild case, not a middle one" in first
    assert (
        "0.03 N\u00b7m (a maker&#x27;s): it stayed up on 2 of 2 and was 0.2 to 0.3 m away" in first
    )
    assert (
        "0.08 N\u00b7m (ours): it fell on 1 of 2 (rolling resistance 0.02), 7 s after it was let "
        "go; it stayed up on 1 of 2 and was 7 m away after 60 s." in first
    )
    assert "no distance here is a forecast" in first
    # The whole table is on the page, each cell under its own friction and floor.
    table = page.split("How far it rolls: friction and floor")[1].split("<h2>")[0]
    line = table[table.index("0.08 N") :].split("</tr>")[0]
    assert line.index("Fell after 7 s, 1.1 m away.") < line.index("After 60 s: 7 m away")
    assert "usual value for all else" not in page, "no other word for the same thing"
    none = copy.deepcopy(without)
    for one in none["settings"]:
        one["usually_stood_through"] = {"own": []}
    del none["long_runs"]
    (never,) = _pages(tmp_path, none)
    assert "a mild case" in never and "no distance here" not in never, "the case ran none"
    assert kind not in other and "mild case" not in other and "usual settings it stood" in other


def test_what_spoils_it_together_the_draws_and_the_blind_spot_are_in_the_short_answer(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    pair = {"motor.friction_torque": 0.02, "motor.gear_play": 1}
    rolls = copy.deepcopy(found["runs"][0]) | {"as_the_design_wants": False}
    found["sweeps"]["together"] = [{"set": pair, "runs": [rolls, rolls]}]
    borne = copy.deepcopy(found)
    borne["sweeps"]["together"] = [{"set": pair, "runs": [found["runs"][0]]}]
    page, other = _pages(tmp_path, found, borne)
    first, rest = page.split("Check these before", 1)
    assert "do not hold together" in first and "do not hold together" not in other
    assert "Own firmware</b>, 2 draws. " in first and "this is no forecast" in first
    assert "Two numbers near their ends at once can already spoil it. Get each as near to" in first
    # A value that is not fine alone shows nothing of two that are.
    beyond = copy.deepcopy(found)
    beyond["sweeps"]["together"][0]["set"]["motor.gear_play"] = 3
    beyond["sweeps"]["fine"] = [{"what": "motor.gear_play", "unit": "deg",
                                 "from": {"value": 0, "fine_to_the_end": True},
                                 "to": {"value": 2, "fine_to_the_end": False}}]  # fmt: skip
    (page_beyond,) = _pages(tmp_path, beyond)
    assert "do not hold together" not in page_beyond
    assert "friction in the motor and its gears 0.02 N\u00b7m and play in the gears 1" in first
    assert "<b>spoiled</b>" in first and "not spoiled" not in first
    assert ".;" not in first
    for part in (first, rest.split("<h2>Details</h2>")[0]):
        assert f"{HEAVY} (it still gets a tick)" in part[0:].replace("Body", "body")


def test_a_program_that_is_named_one_is_not_called_a_firmware_too(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    text = json.dumps(report[0]).replace('"own"', '"the guide\'s program"')
    (page,) = _pages(tmp_path, json.loads(text))
    assert "The guide&#x27;s program</b> (a sketch of" in page
    assert "program firmware" not in page and "firmware</th>" in report[1]


def test_a_tick_the_pads_do_not_bear_has_a_mark_of_its_own(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    why = "motors went off as they should; the pads take more than they are made for"
    found["runs"][0] |= {"as_the_design_wants": None, "as_wanted_in_part": True, "why": why}
    (page,) = _pages(tmp_path, found)
    table = page.split("What happened in each scenario")[1].split("<h2>Details</h2>")[0]
    assert f'<span class="mark part"><b>!</b> {why}</span>' in table
    assert "&#10003;" not in table and "no clear answer" not in table


SIDE = """
import scenarios
case = scenarios.read_case(sys.argv[2])
one = case.compare
out([one.scenario.seconds, one.after_s, one.settings, case.firmwares["own"].start.lasts_s])
"""


def test_programs_are_set_side_by_side_with_how_far_each_rolled_and_how_it_was_started(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    case = _case()
    case["firmwares"]["own"]["start"] = {
        "rests_at": stated(-32, "deg"), "still": stated(5, "s"),
        "lifted_over": stated(1, "s"), "held": stated(1, "s"),
    }  # fmt: skip
    case["side_by_side"] = {
        "seconds": stated(12, "s"), "after": [stated(10, "s")],
        "settings": [{"says": "much friction", "set": {"motor.friction_torque": 0.08}}],
    }  # fmt: skip
    (tmp_path / "case.json").write_text(json.dumps(case), encoding="utf-8")
    write_robot(tmp_path)
    assert ask(SIDE, tmp_path / "case.json") == [
        12, [10], [["much friction", {"motor.friction_torque": 0.08}]], 7,
    ]  # fmt: skip
    found = copy.deepcopy(report[0])
    found["firmwares"]["own"]["started"] = STARTED
    row = {
        "firmware": "own", "says": "much friction", "set": {}, "travelled": stated(0.4, "m"),
        "let_go_after_power_on": stated(7, "s"), "fell_after": None,
        "drift_at_the_end": stated(0.13, "m/s"),
        "after": [{"after": stated(10, "s"), "moved": stated(0.8, "m"), "stands": True}],
    }  # fmt: skip
    fell = {**row, "says": "little", "fell_after": stated(0.7, "s")}
    found["side_by_side"] = [row, fell]
    (page,) = _pages(tmp_path, found)
    first = page.split("<h2>Details</h2>")[0]
    assert "After 10 s: 0.8 m away, still standing; still moving at 0.13 m/s at the end." in first
    assert "Fell after 0.7 s, 0.4 m away." in first
    assert "still for 5 s, lifted upright over 1 s, steadied for 1 s (our choice), let go" in first


FATES = """
import report, copy
base = json.load(open(sys.argv[2]))
def run(value, wants, *, left=(), let_go=7, acted=5, stops=(), whole=True, fell=None, away=0.1):
    one = copy.deepcopy(base)
    one["as_the_design_wants"] = wants
    force = {"value": 299, "unit": "N"}
    one["left"] = [{"key": key, "what": f"its {key}", "worst": force} for key in left]
    one["how_it_stood"]["drift"] = {"value": 0.05, "unit": "m/s"}
    s = lambda v: None if v is None else {"value": v, "unit": "s"}
    one["measured"] |= {
        "outcome": {"value": value, "reason": "because"}, "let_go_after_power_on": s(let_go),
        "travelled": {"value": away, "unit": "m"},
        "body_first_touched_the_floor": fell and {**s(fell), "shapes": []},
        "motors_first_acted_after_power_on": s(acted), "simulated_whole": whole,
        "in_the_hand": {**one["measured"]["in_the_hand"], "whole": whole,
                        "motors_first_acted_after_power_on": s(acted),
                        "motors_stopped": [
                            {"why": why, "after_power_on": s(6), "leant_by_its_sensor": s(1)}
                            for why in stops]},
    }
    return one
out(report._outcomes([
    run("stood", True), run("stood", True),
    run("stood", False, left=["drift"], away=0.2), run("stood", None, left=["drift"], away=0.8),
    run("stood", False, left=["turned"]),
    run("fell", False, fell=1, away=0.4), run("fell", False, left=["force"], fell=5, away=1.3),
    run("not decided", None, let_go=None, stops=["the sensor"]),
    run("not decided", None, let_go=None, stops=[None]),
    run("not decided", None, let_go=None, acted=None),
    run("not decided", None, let_go=None, acted=None, whole=False),
    run("not decided", None),
]))
"""


def test_every_draw_is_told_in_one_outcome_and_none_is_left_out(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    (tmp_path / "run.json").write_text(json.dumps(report[0]["runs"][0]), encoding="utf-8")
    told = ask(FATES, tmp_path / "run.json")
    assert told == (
        "2 stood as wanted; 2 stayed up but rolled away (they ended 0.2 to 0.8 m away, still "
        "moving at 0.05 m/s); 1 stayed up, but not as wanted (out of its limit: its turned); 2 "
        "fell (1 to 5 s after they were let go, 0.4 to 1.3 m away; in 1 of them the floor hit the "
        "body harder than its pads are made for, with up to 299 N); in 2 the motors came on in the "
        "hand and went off again before it opened, so the robot was never let go (the sensor; the "
        "run does not say why); in 1 the "
        "motors never came on; 2 ended without a clear answer (because)."
    )


def _started(found: dict[str, Any], **hands: dict[str, Any]) -> dict[str, Any]:
    """The report as of a program that a hand starts, its runs' time in the hand by mounting."""
    found["firmwares"]["own"]["started"] = STARTED
    acted = {"motors_first_acted_after_power_on": stated(5.6, "s"), "leant_then": stated(-9, "deg"),
             "motors_stopped": [], "fastest_wheel": stated(1.8, "turns/s"),
             "turned": stated(3, "deg"), "moved": stated(0.09, "m"), "whole": True}  # fmt: skip
    for run in (*found["runs"], *found["sweeps"]["drawn"]):
        run["measured"]["in_the_hand"] = {**acted, **hands.get("right", {})}
    wrong = [r for r in found["runs"] if r["setting"] != found["shown_setting"]]
    for run in wrong:
        run["measured"]["in_the_hand"] = {**acted, **hands.get("wrong", {})}
        if "let_go" in hands:
            run["measured"] |= hands["let_go"]
    return found


def test_a_robot_put_together_wrong_is_told_by_what_it_did_in_the_hand(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    held = {"let_go_after_power_on": None, "body_first_touched_the_floor": None,
            "outcome": {"value": "not decided", "reason": "motors ran in the hand"}}  # fmt: skip
    never = {"motors_first_acted_after_power_on": None, "leant_then": None,
             "fastest_wheel": None, "turned": None, "moved": None}  # fmt: skip
    stop = {"after_power_on": stated(6, "s"), "why": None, "leant": stated(1, "deg"),
            "leant_by_its_sensor": stated(179, "deg")}  # fmt: skip
    base = report[0]
    falls = _started(copy.deepcopy(base), wrong={"turned": stated(-410, "deg")})
    stops = _started(copy.deepcopy(base), wrong={"motors_stopped": [stop]}, let_go=held)
    silent = {"motors_first_acted_after_power_on": None}
    quiet = _started(copy.deepcopy(base), wrong=never, let_go={**held, **silent})
    cut = _started(copy.deepcopy(base), wrong={**never, "whole": False},
                   let_go={**held, **silent, "simulated_whole": False})  # fmt: skip
    way = next(s for s in quiet["settings"] if s["setting"] != quiet["shown_setting"])
    way["never_started_for"] = ["own"]
    pages = _pages(tmp_path, falls, stops, quiet, cut, base)
    parts = [page.split("If it is put together wrong</h2>")[1].split("<h2>")[0]
             for page in pages[:4]]  # fmt: skip
    assert "turned 410 degrees on the spot" in parts[0] and "after the hand opened." in parts[0]
    assert "X arrow points back" in parts[0]
    assert "calm in the hand" not in parts[0], "it twisted, and a hand feels that"
    slow = {"fastest_wheel": stated(0.1, "turns/s")}
    (quiet_hand,) = _pages(tmp_path, _started(copy.deepcopy(base), wrong=slow))
    assert "calm in the hand can still be wrong. </b>In 1 of these runs it did" in quiet_hand
    assert (
        "The motors were off when the hand was to open, so the simulated hand never let go."
        in parts[1]
    )
    assert "by its own sensor it leant 179 degrees then." in parts[1]
    assert "in 1 the motors came on in the hand and went off again by themselves" in pages[1]
    assert "its motors came on in the hand and went off again" in pages[1].split("Details</h2>")[1]
    assert "In the other 1 way the motors never came on" in parts[2]
    assert "The run broke off before the motors came on." in parts[3]
    for page, says_never in zip(pages[:4], (False, False, True, False), strict=True):
        assert ("never came on" in page) is says_never
    first = pages[0].split("In your hand, and the first start</h2>")[0]
    assert "<b>Put together wrong,</b> with the own firmware" in first
    assert "in 1 the motors came on in the hand and the robot fell" in first
    assert "If it is put together wrong" not in pages[4], "no hand starts that one"


def test_what_happens_in_the_hand_is_told_from_the_runs(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = _started(copy.deepcopy(report[0]))
    drawn = found["sweeps"]["drawn"][0]["measured"]
    drawn["in_the_hand"] |= {
        "fastest_wheel": stated(2.5, "turns/s"),
        "motors_stopped": [{"why": "the firmware gave up on its inertial sensor",
                            "after_power_on": stated(6, "s"), "leant": stated(0, "deg")}],
    }  # fmt: skip
    run = {**found["sweeps"]["drawn"][1]["measured"], "firmware": "own", "fell_after": None,
           "drift_at_the_end": None, "after": []}  # fmt: skip
    found["in_the_hand"] = {"firmware": "own", "runs": [
        {**run, "under": under, "says": says}
        for under in ("No friction", "Some friction") for says in ("Nothing", "Held for 3 s")
    ]}  # fmt: skip
    (page,) = _pages(tmp_path, found)
    part = page.split("In your hand, and the first start</h2>")[1].split("<h2>")[0]
    assert "They came on 5.6 s after switching on, during the lift, while the robot still" in part
    assert "steadied for 1 s (our choice)" in part and "button" in part
    assert "at up to 1.8 turns a second before the hand opened" in part
    assert "in 2. The wheels reached 2.5 turns a second" in part
    assert "In 1 of them the motors went off again in the hand: the firmware gave up on" in part
    assert part.count("<tr>") == 3 and "Held for 3 s" in part and "Some friction" in part


def test_a_case_that_asks_no_run_to_stand_says_of_no_program_that_it_balances(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    found["to_stand_through"] = []
    for way in found["settings"]:
        for how in ("stood_through", "usually_stood_through", "upright_through"):
            way[how] = {"own": []}
    (page,) = _pages(tmp_path, found)
    assert "robot balances" not in page and "nothing is said of it" in page
    # Nor does a check say where it stood, were there one way only.
    (alone,) = _pages(tmp_path, {**found, "settings": found["settings"][:1]})
    assert "What does it weigh?" in alone and "robot stood only where" not in alone
    ways = page.split("Every way it may be put together")[1].split("</details>")[0]
    assert "&#10003;" not in ways


MOVED = """
import scenarios
def stands(tilt=1.0, on=False, fell=None, off=None, spoiled=()):
    run = {
        "series": {"t": [9.99, 10.0], "moved": [0.1, 0.2], "tilt": [0, tilt],
                   "motors_on": [on] * 2},
        "measured": {
            "body_first_touched_the_floor": fell and {"value": fell},
            "motors_last_went_off": off and {"value": off}, "spoiled_by": list(spoiled),
        },
    }
    return scenarios._moved(run, 10)["stands"]
out([stands(), stands(on=True), stands(off=12), stands(fell=12),
     stands(off=9), stands(fell=9), stands(tilt=-11.0), stands(spoiled=["the chip reset"])])
"""


def test_a_robot_stands_at_a_time_though_its_motors_are_given_nothing_just_then() -> None:
    # A balanced robot's motors get no command each time the answer passes through zero.
    assert ask(MOVED) == [True] * 4 + [False] * 4


def test_the_page_stands_alone_and_says_what_it_is(report: tuple[dict[str, Any], str]) -> None:
    found, page = report
    assert found["label"] == "simulated"
    assert page.index("SIMULATED") < page.index("<h1>")
    # Nothing is fetched, and a case's words are words and not markup.
    assert not re.search(r"""(?:src|href)=|url\(|https?:""", page)
    assert "Pushed &lt;b&gt;gently&lt;/b&gt;" in page and "Pushed <b>" not in page
    assert "not simulated" in page and "no USB yet" in page
    first, details = page.split("<h2>Details</h2>")
    for name, words in found["not_covered"].items():
        told = html.escape(words[1:])
        assert told in details and (told in first) is (
            name
            in (
                "supply dips",
                "missed encoder counts",
                "the robot as built",
                "a real hand",
                "friction that sticks",
                "rolling at a crawl",
                "the supply wiring",
                "the driver's current limit",
            )
        )
    assert "brown-out" in first
    assert "No limit was given for these" not in details, "the case gives them all"
    for entry in (*found["assumed_numbers"], *found["choices"]):
        assert entry["what"] in page
    assert page.count("<svg") == 5, "a plot for each role, the electrical one's two"
    assert "Where does" not in page and "How does the sensor board sit?" in page


def _first(page: str) -> str:
    return page.split("In your hand, and the first start</h2>")[0].split("Check these before")[0]


def test_the_random_draws_are_told_with_the_time_they_were_watched_and_what_fell_later(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    for run, long in zip(found["sweeps"]["drawn"], (3.25, 9), strict=True):
        run["measured"] |= {"outcome": {"value": "stood", "reason": "seen"},
                            "let_go_after_power_on": stated(2, "s"),
                            "simulated_time": stated(2 + long, "s")}  # fmt: skip
    fell = copy.deepcopy(found)
    # A robot that fell was no longer watched soon after, and shortens nobody's time.
    fell["sweeps"]["drawn"][0]["measured"]["outcome"]["value"] = "fell"
    fell["sweeps"]["drawn"][0]["measured"]["body_first_touched_the_floor"] = stated(1, "s")
    late, early = copy.deepcopy(found), copy.deepcopy(found)
    late["long_runs"], early["long_runs"] = _long_runs(), _long_runs()
    for run in early["long_runs"]["runs"]:
        run["fell_after"] = run["fell_after"] and stated(3.25, "s")
    other = copy.deepcopy(late)
    other["long_runs"]["firmwares"] = ["another"]
    for run in other["long_runs"]["runs"]:
        run["firmware"] = "another"
    unknown = copy.deepcopy(found)
    for run in unknown["sweeps"]["drawn"]:
        run["measured"]["simulated_time"] = None
    later = "were still up then and fell 7 s after they were let go"
    pages = _pages(tmp_path, found, fell, late, early, other, unknown)
    times = ("3.25 s", "9 s", "3.25 s", "3.25 s", "3.25 s", None)
    for page, time, longer in zip(pages, times, (0, 0, 1, 0, 0, 0), strict=True):
        told = f"They were watched for {time} after the robot was let go, and what came later was"
        if time is None:
            told = "How long they were watched is not recorded."
        first, details = page.split("<h2>Details</h2>")
        assert told in first and told in details, "wherever the draws are counted"
        assert (first.count(later), details.count(later)) == (longer, longer)
        assert ("Longer runs of this program" in page) is bool(longer)


def test_the_first_start_is_told_before_the_answer_and_in_the_words_of_the_case_s_own_checks(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    guided = _started(copy.deepcopy(report[0]))
    guided["how_to_check"] = {"a": "Test 1 of the check program.", "b": "See tests 2 and 3.",
                              "c": "In test 2 or 10."}  # fmt: skip
    guided["long_runs"] = _long_runs()
    near = copy.deepcopy(guided)
    for run in near["long_runs"]["runs"]:
        run["after"][0]["moved"] = stated(1.9, "m")
    pages = _pages(tmp_path, report[0], guided, near)
    parts = [page.split("At the first start</h2>")[1].split("<h2>")[0] for page in pages]
    for page, part in zip(pages, parts, strict=True):
        assert page.index("At the first start</h2>") < page.index("The short answer</h2>")
        for word in ("wheels in the air", "unplug the battery each time before you load",
                     "never on a table", "more than two metres free", "one hand at the power",
                     "half a metre", "shake, turn or pull", "Hold the top and switch"):  # fmt: skip
            assert word in part
    own, by_guide, close = parts
    assert "First do the checks below" in own and "build guide" not in own
    assert "The motors start by themselves" not in own, "nothing showed that they do"
    assert "Tests 1, 2, 3 and 10 must be right" in by_guide and "build guide has every" in by_guide
    assert "The motors start by themselves while you lift the robot." in by_guide
    assert "one simulated robot was 7 m away after 60 s, still upright" in by_guide
    assert "away after" not in own and "away after" not in close, "the free floor held it"


def test_the_first_words_say_for_the_program_a_person_loads_whether_it_balances(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    sure, open_, never, unasked = (copy.deepcopy(report[0]) for _ in range(4))
    for one in (*open_["settings"], *never["settings"]):
        one["stood_through"] = {"own": []}
    for one in never["settings"]:
        one["usually_stood_through"] = {"own": []}
    unasked["to_stand_through"] = []
    never["tested_further"] = None  # as in a case that breaks and sweeps nothing
    never["sweeps"] |= dict.fromkeys(("alone", "drawn", "fine", "grid", "together"), [])
    never["faults"] |= {"runs": [], "ticked": []}
    pages = _pages(tmp_path, sure, open_, never, unasked)
    told = [page.split("At the first start</h2>")[0] for page in pages]
    assert "it balances in the simulation. A real robot may not." in told[0]
    assert "Nobody can promise that it balances." in told[1]
    assert "the simulated robot does not balance." in told[2]
    assert "In short" not in told[3]


def test_a_range_never_stands_without_what_it_took_for_granted_or_the_runs_that_went_wrong_in_it(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = _started(copy.deepcopy(report[0]))
    play, friction = "motor.gear_play", "motor.friction_torque"
    for entry in found["assumed_numbers"]:
        entry["value"] = 0 if entry["what"] == friction else entry["value"]
    ends = {play: 2, friction: 0.03}
    found["sweeps"]["fine"] = [
        {"what": what, "unit": "", "from": {"value": 0, "fine_to_the_end": True},
         "to": {"value": end, "fine_to_the_end": False}} for what, end in ends.items()
    ]  # fmt: skip
    rolls = copy.deepcopy(found["runs"][0]) | {"as_the_design_wants": False}
    rolls["measured"]["outcome"]["value"] = "stood"
    well = rolls | {"as_the_design_wants": True}
    held = {**found["runs"][0]["measured"], "firmware": "own", "drift_at_the_end": None,
            "after": [], "under": "Some friction", "travelled": stated(2.6, "m")}  # fmt: skip

    def case(pair: dict[str, float], run: dict[str, Any], fell: Any, long: float) -> dict[str, Any]:
        one = copy.deepcopy(found)
        one["sweeps"]["together"] = [{"set": pair, "runs": [run]}]
        one["in_the_hand"] = {
            "firmware": "own", "runs": [{**held, "says": "Tilted a little", "fell_after": fell}]
        }  # fmt: skip
        one["long_runs"] = _long_runs()
        for each in one["long_runs"]["runs"]:
            if each["fell_after"]:
                each["set"][friction] = long
        one["long_runs"]["down"]["values"][2]["value"] = 0.08
        return one

    inside = case({play: 1, friction: 0.02}, rolls, stated(16.3, "s"), 0.08)
    outside = case({play: 3, friction: 0.05}, rolls, None, 0.08)
    good = case({play: 1, friction: 0.02}, well, None, 0.08)
    lines = []
    for page in _pages(tmp_path, inside, outside, good):
        first = _first(page)
        lines.append(first)
        named = first.split("that nobody has measured:")[1].split("</ul>")[0]
        gears, motors = (part for part in named.split("<li>")[1:])
        if "play in the gears</b>" not in gears:
            gears, motors = motors, gears
        assert "up to 2 degrees, changed alone and with no friction in the motors." in gears
        assert "up to 0.03 N\u00b7m, changed alone." in motors, "friction is what was changed"
        assert "fine" not in first
    wrong = "Inside that range it still went wrong with this:"
    assert [line.count(wrong) for line in lines] == [2, 0, 0]
    assert "Then it did not stand as it should." in lines[0]
    unsafe = "Staying inside these ranges does not make it safe."
    assert [line.count(unsafe) for line in lines] == [1, 0, 0]
    assert "&#8220;Tilted a little&#8221;. Some friction. It fell 16.3 s after" in lines[0]
    # A long run that fell inside the friction's own range is told in its line as well.
    low = case({play: 3}, well, None, 0.02)
    low["long_runs"]["down"]["values"] = [{"value": v, "says": "one"} for v in (0, 0.03)]
    script = "import report; out(report._inside(*json.load(open(sys.argv[2]))))"
    (tmp_path / "one.json").write_text(json.dumps([low, low["sweeps"]["fine"][1]]), "utf-8")
    assert "Then it fell after 7 s." in ask(script, tmp_path / "one.json")


def test_what_longer_runs_did_at_the_value_that_changed_the_answer_is_told_with_it(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    for one in found["settings"]:
        one["stood_through"] = {"own": []}
    what = "motor.friction_torque at 0.08 N*m"
    found["runs"][0] |= {"as_the_design_wants": None, "flips_with": [what]}
    for entry in found["assumed_numbers"]:
        entry["value"] = 0 if entry["what"] == "motor.friction_torque" else entry["value"]
    found["long_runs"] = _long_runs()
    stood, nearer = copy.deepcopy(found), copy.deepcopy(found)
    for run in stood["long_runs"]["runs"]:
        if run["fell_after"]:
            run |= {"fell_after": None, "outcome": {"value": "stood", "reason": "seen"}}
            run["after"][0]["moved"] = stated(3, "m")
    nearer["long_runs"]["runs"][3]["after"][0]["moved"] = stated(0.05, "m")
    nearer["long_runs"]["runs"][2]["after"][0]["moved"] = stated(0.1, "m")  # as far as without
    falls, stands, near = map(_first, _pages(tmp_path, found, stood, nearer))
    longer = "Left alone for longer at that value, by floor: it fell on 1 of 2"
    assert longer in falls and "Left alone for longer" not in stands
    lowest = "With friction of 0.08 N\u00b7m the robot fell on some floors."
    assert lowest in falls and "fell on some floors" not in stands
    assert "not the best case in everything: in 1 run with friction it ended nearer" in near
    assert "best case" not in falls and "kindest" not in falls


def test_what_a_hand_can_feel_is_told_from_the_runs_and_as_no_proof_either_way(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    held = {"let_go_after_power_on": None, "body_first_touched_the_floor": None,
            "outcome": {"value": "not decided", "reason": "motors ran in the hand"}}  # fmt: skip
    stop = {"after_power_on": stated(5.66, "s"), "why": "its own rule", "leant": stated(1, "deg"),
            "leant_by_its_sensor": stated(60, "deg")}  # fmt: skip
    base = report[0]
    loud = _started(copy.deepcopy(base))
    calm = _started(copy.deepcopy(base), right={"fastest_wheel": stated(0.4, "turns/s")})
    quiet = _started(copy.deepcopy(base), wrong={"motors_stopped": [stop]}, let_go=held)
    dead = _started(copy.deepcopy(base), right={"motors_stopped": [stop]})
    pages = _pages(tmp_path, loud, calm, quiet, dead)
    parts = [page.split("If it is put together wrong</h2>")[1].split("<h2>")[0] for page in pages]
    races = "Racing wheels alone do not show that it is built wrong"
    assert [races in part for part in parts] == [True, False, True, True]
    assert ["do almost nothing" in part for part in parts] == [False, False, True, False]
    assert "In 1 wrong way the motors went off again after 0.06 s." in parts[2]
    assert "by themselves after 0.06 s, so the simulated hand never let go" in _first(pages[2])
    # A robot that is built rightly can go dead too, whether or not one of these draws did.
    hands = [page.split("In your hand, and the first start</h2>")[1].split("<h2>")[0]
             for page in pages]  # fmt: skip
    for hand, seen in zip(hands, (False, False, False, True), strict=True):
        assert ("In 2 of them the motors went off again in the hand: its own rule." in hand) is seen
        assert ("None of these draws did" in hand) is not seen
        assert "hold the top and switch off before you touch a wheel" in hand


def test_the_lean_a_finished_robot_balances_at_is_told_without_a_range_to_pass(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = _started(copy.deepcopy(report[0]))
    entry = next(e for e in found["assumed_numbers"] if e["what"] == "motor.gear_play")
    ahead = {**entry, "what": "weight_ahead", "unit": "mm"}
    zero = {**entry, "what": "imu.accel_zero.x", "unit": "m/s**2"}
    ends = {"unit": "", "from": {"value": -1, "fine_to_the_end": False},
            "to": {"value": 1, "fine_to_the_end": False}}  # fmt: skip
    found["sweeps"] |= {
        "grid": [],
        "alone": [],
        "drawn": [],
        "together": [],
        "fine": [{"what": what, **ends} for what in ("weight_ahead", zero["what"])],
    }
    found["assumed_numbers"] += [ahead, zero]
    fell = {
        **found["runs"][0]["measured"],
        "firmware": "own",
        "drift_at_the_end": None,
        "after": [],
        "under": "a",
        "says": "A crooked board",
        "fell_after": stated(16, "s"),
    }
    falls = found | {"in_the_hand": {"firmware": "own", "runs": [fell]}}
    for page, small in zip(_pages(tmp_path, found, falls), (False, True), strict=True):
        checks = page.split("Check these before")[1].split("Not covered</h2>")[0]
        assert checks.count("<b>No safe range is known for that reading.</b>") == 1
        assert checks.count("No safe range is known for that reading, as said above.") == 1
        assert ("the simulated robot fell with &#8220;A crooked board&#8221;" in checks) is small


def test_a_repaired_fault_is_told_of_the_two_programs_it_was_shown_with_and_of_no_other(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = copy.deepcopy(report[0])
    own = found["firmwares"].pop("own") | {"project": "p", "environment": "e"}
    digests = {"old": "a", "new": "b", "third": "b"}
    found["firmwares"] = {
        name: own | {"sources": [{"path": "one.cpp", "sha256": sha}, {"path": "x", "sha256": "x"}]}
        for name, sha in digests.items()
    }
    found["firmwares"]["third"]["project"] = "another"
    for one in found["settings"]:
        good = one["usually_stood_through"]["own"]
        for how in ("stood_through", "usually_stood_through", "upright_through"):
            one[how] = {"old": [], "new": good, "third": good}
        one["never_started_for"], one["forward_is_back_for"] = [], []
    found["runs"] = [run | {"firmware": name} for run in found["runs"] for name in digests]
    found["sweeps"] = found["sweeps"] | {"drawn": []}
    found["tested_further"] = "third"
    stood = sum(one["usually_stood_through"]["new"] == found["to_stand_through"]
                for one in found["settings"])  # fmt: skip
    found["proven_causes"] = [{
        "id": "c", "what": "It read two wires in the wrong order.", "about": [], "changed": "that",
        "stood_before": 0, "stood_after": stood, "of": 2, "stood_surely_before": 0,
        "stood_surely_after": 0,
    }]  # fmt: skip
    two = copy.deepcopy(found)
    two["firmwares"]["third"]["project"] = "p"
    unlike = copy.deepcopy(two)
    unlike["firmwares"]["third"]["sources"][1]["sha256"] = "y"
    one_pair, more, again = map(_first, _pages(tmp_path, found, two, unlike))
    assert "The old firmware had it, and the new firmware does not." in one_pair
    assert "The old firmware had it, and the new firmware does not." in again, "two files differ"
    assert "This says nothing of the third firmware." in one_pair
    assert "Which program had it is not recorded." in more and "had it, and" not in more
    assert "A fault was found:" not in one_pair


def test_words_written_after_the_calculation_say_so_and_name_the_code_it_ran_on(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    words, more, unknown = (copy.deepcopy(report[0]) for _ in range(3))
    for found in (words, more):
        found["firmwares"]["own"]["simulation_files"]["robotsim/report.py"] = "ab" * 32
    more["firmwares"]["own"]["simulation_files"]["robotsim/verdict.py"] = "cd" * 32
    del unknown["firmwares"]["own"]["simulation_files"]["robotsim/report.py"]
    pages = _pages(tmp_path, report[0], words, more, unknown)
    code = report[0]["firmwares"]["own"]["simulation_sha256"][:16]
    told = "The words of this page were corrected after the calculation."
    for page, says in zip((report[1], *pages), (0, 0, 1, 1, 1), strict=True):
        assert page.split("At the first start</h2>")[0].count(told) == says
    assert f"The calculation ran on the simulation code <code>{code}</code>." in pages[1]
    assert "<code>abababababababab</code>" in pages[1]
    assert "No other file of the code has changed." in pages[1]
    assert "1 other file changed too: robotsim/verdict.py." in pages[2]
    assert "was not recorded; now" in pages[3]


def test_no_word_that_a_beginner_misreads_is_left_and_the_page_s_own_are_told_first(
    report: tuple[dict[str, Any], str], tmp_path: Path
) -> None:
    found = _started(copy.deepcopy(report[0]))
    cut = copy.deepcopy(found["runs"][0])
    cut |= {"as_the_design_wants": None}
    cut["measured"]["outcome"]["value"] = "not decided"
    found["runs"][0] = cut
    found["sweeps"]["alone"][0]["measured"]["outcome"]["value"] = "not decided"
    page = _pages(tmp_path, found)[0]
    for word in ("not decided", "stayed shut", "kindest", "on red positive", "yellow leads",
                 "fine between", "quiet robot"):  # fmt: skip
        assert word not in page.split("Everything that is not covered")[0].lower(), word
    words = page.index("What the words here mean</h2>")
    assert words < page.index("The short answer</h2>")
    told = page[words:].split("<h2>")[0]
    for word in ("Stood", "Usual settings", "No clear answer", "The hand"):
        assert f"&#8220;{word}&#8221;" in told
    assert "no clear answer" in page.split("If the assumed numbers are wrong")[1]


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
        (("sweeps", "fine_scenario"), "drive", "fine_scenario is not the name of a simulated"),
        (("firmwares", "own"), "", "firmwares.own is not an object"),
        (("firmwares", "own", "is"), "", "firmwares.own.is is not a few words"),
        (("firmwares", "own", "sources"), "nowhere", "sources cannot be read"),
        (("firmwares", "own", "sources"), "../program", "beside the description"),
        (("robot",), "../robot.json", "beside the description"),
        (
            ("firmwares", "own", "build"),
            {"project": ".", "environment": "micro"},
            "holds no platformio.ini of the sources",
        ),
        (
            ("firmwares", "own", "start"),
            {
                "rests_at": stated(-30, "deg"),
                "still": stated(61, "s"),
                "lifted_over": stated(1, "s"),
                "held": stated(1, "s"),
            },
            "lasts 61.0 s, not 0 to 60 s",
        ),
        (("sweeps", "together"), [{"motor.gear_play": "much"}], "is not assumed numbers"),
        (("tested_further",), "another", "tested_further is no program of the case"),
        (("notes",), "one", "notes is not a list"),
        (("checks",), {"motor.gear_play": ""}, "checks.motor.gear_play is not a few words"),
        (
            ("in_the_hand",),
            {
                "firmware": "own",
                "seconds": stated(5, "s"),
                "after": [stated(1, "s")],
                "under": [{"says": "a"}],
                "runs": [{"says": "b"}],
            },
            "in_the_hand.firmware is not started by a hand",
        ),
        (
            ("long_runs",),
            {
                "firmwares": ["own"],
                "seconds": stated(5, "s"),
                "after": [stated(1, "s")],
                "down": {"what": "motor.gear_play", "values": []},
                "across": {"what": "motor.gear_play", "values": []},
            },
            "long_runs.down.values is empty",
        ),
        (
            ("side_by_side",),
            {"seconds": stated(5, "s"), "after": [stated(9, "s")], "settings": []},
            "no list of chosen times within",
        ),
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
    write_robot(tmp_path)
    (tmp_path / "case.json").write_text(json.dumps(case), encoding="utf-8")
    answer = ask(REFUSE, tmp_path / "case.json")
    assert answer is not None and words in answer
