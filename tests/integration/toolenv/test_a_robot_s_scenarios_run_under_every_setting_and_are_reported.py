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
        assert words in ask(REFUSE, path)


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
    ran["measured"]["outcome"]["value"] = "stood" if good else "fell"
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
    assert "This fixes this fault, it does not make the robot sure to stand." in first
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
    # Nothing binds a program that was not built here to the sources that differ.
    for built in ((), ("old",), ("new",)):
        assert proven({}, {"ways": ways[:2]}, built)[1] == []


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
        assert "so it is open" in page and "not decided" in page
        first = page.split("Check these before")[0]
        assert "<b>not decided.</b> In the usual settings (with no friction in the motors" in first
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
    assert first.count(", could be anything from ") == len(spoiled) > 0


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
    assert "Fine is between -2.5 and 1.5 degrees/s." in first
    assert "could be anything from -20 to 20 degrees/s" in first
    assert "must measure the error each time it is switched on" in first
    assert first.count("from 1 scenario only") == 1
    # The other numbers take a line each, and what to do about them stands with the checks.
    checks = told.split("Check these before")[1].split("Not covered</h2>")[0]
    assert "Measure it on the real part." not in first
    assert "Play in the gears" in checks and "Measure it on the real part." in checks
    # What the simulation cannot see at all is said before a reader leaves the short answer.
    assert "brown-out" in first and "missed encoder counts" in first
    assert first.index("fine up to 1.") < first.index("brown-out")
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


def test_no_way_that_surely_stands_is_told_as_not_decided_and_never_as_balancing(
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
    for page, does in zip(_pages(tmp_path, rolls, falls), ("rolls away", "falls"), strict=True):
        first = page.split("Check these before")[0]
        assert "<b>not decided.</b> In the usual settings (with no friction" in first
        assert "it stood in 1 of the 2 ways" in first
        assert (
            f"But it {does} when the friction in the motor and its gears is high (0.08 N\u00b7m)."
        ) in first
        assert "the robot balances" not in page


def test_usual_settings_without_friction_are_told_as_the_kindest_case_wherever_they_are_named(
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
    row: dict[str, Any] = {
        "firmware": "own", "let_go_after_power_on": stated(7, "s"), "drift_at_the_end": None,
        "after": [], "fell_after": stated(0.7, "s"), "says": "some",
    }  # fmt: skip
    for found in (without, some):
        found["side_by_side"] = [
            {**row, "set": {"motor.friction_torque": much}, "says": f"{much}"}
            for much in (0, 0.03, 0.08)
        ]
    page, other = _pages(tmp_path, without, some)
    assert page.lower().count("usual settings") == page.count(f"usual settings ({kind})") >= 5
    first = page.split("Check these before")[0]
    assert f"In the usual settings ({kind}) it stood in 1 of the 2 ways" in first
    assert "the kindest case, not a middle one" in first
    assert "(our choice of values)" in first and "0.03 N\u00b7m, own firmware: Fell after" in first
    assert "0.08 N\u00b7m, own firmware" not in first, "the most it can be is no middle value"
    assert "usual value for all else" not in page, "no other word for the same thing"
    none = copy.deepcopy(without)
    for one in none["settings"]:
        one["usually_stood_through"] = {"own": []}
    (never,) = _pages(tmp_path, none)
    assert "kindest" in never and "our choice of values" not in never, "it stood nowhere at all"
    assert kind not in other and "kindest" not in other and "usual settings it stood" in other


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
    good = sum(run["as_the_design_wants"] is True for run in found["sweeps"]["drawn"])
    assert f"stood as it should in {good} of 2 with the own firmware" in first
    assert "Two numbers near their ends at once can already spoil it. Get each as near to" in first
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
    assert "&#10003;" not in table and "not decided" not in table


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
    found["firmwares"]["own"]["started"] = {
        "rests_at": stated(-32, "deg"), "still": stated(5, "s"),
        "lifted_over": stated(1, "s"), "held": stated(1, "s"),
    }  # fmt: skip
    row = {
        "firmware": "own", "says": "much friction", "set": {},
        "let_go_after_power_on": stated(7, "s"), "fell_after": None,
        "drift_at_the_end": stated(0.13, "m/s"),
        "after": [{"after": stated(10, "s"), "moved": stated(0.8, "m"), "stands": True}],
    }  # fmt: skip
    fell = {**row, "says": "little", "fell_after": stated(0.7, "s")}
    found["side_by_side"] = [row, fell]
    (page,) = _pages(tmp_path, found)
    first = page.split("<h2>Details</h2>")[0]
    assert "After 10 s: 0.8 m away, still standing; still moving at 0.13 m/s at the end." in first
    assert "Fell after 0.7 s." in first and "still for 5 s, lifted upright over 1 s" in first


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
            name in ("supply dips", "missed encoder counts", "the robot as built")
        )
    assert "brown-out" in first
    assert "No limit was given for these" in details and "floor force" in details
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
