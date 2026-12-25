"""A robot that fell in a simulation gets no power, and what is said is said of a simulation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
import whole_run_rig as whole
from guide_writer_rig import NETLIST
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import (
    _attempt,
    _bytes,
    _good,
    _write,
)
from test_a_whole_guide_is_written_in_sections_and_placed_in_one_move import (
    _guide as _guide_of,
)
from test_no_page_promises_power_that_another_page_stops import _written

from physgate.build.guide import aside, check, power
from physgate.build.guide.schema import FoundAfter, FromFitCheck, FromRun, Guide, PowerNet, Volts
from physgate.build.guide.source import AFTER_YES_INTRO
from physgate.build.guide.stops import MOTORS_UNCHECKED, motors_unchecked, questions
from physgate.build.guide.warnings import connects, required
from physgate.build.guide.writer.simulation_report import (
    DELIVERED,
    FOUND,
    MAX_BYTES,
    SimulationError,
    SimulationReport,
    read_simulation,
    simulated_this_run,
    with_simulation,
)

STANDS = ["stand", "push"]
FIXED = "the same program with one fix: it reads the left wheel the right way round"


def _run(way: str, outcome: str, scenario: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "firmware": "delivered", "scenario": scenario, "setting": {"motor": way}, "faults": [],
        "modelled_otherwise": None, "measured": {"outcome": {"value": outcome, "reason": "so"}},
        **more,
    }  # fmt: skip


def _sources(folder: str = "modules/firmware/src/", **changed: str) -> list[dict[str, str]]:
    work = whole.work()
    return [
        {"path": name.removeprefix(folder),
         "sha256": changed.get(Path(name).stem) or hashlib.sha256(work.read(name)).hexdigest()}
        for name in work.names if name.startswith(folder)
    ]  # fmt: skip


def _cause(what: str, before: int, after: int, of: int = 2) -> dict[str, Any]:
    return {"id": "a", "what": what, "about": ["M1"], "changed": "one line",
            "stood_before": before, "stood_after": after, "of": of}  # fmt: skip


def _data(*ways: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """A report on a robot tried in some ways, with what it did in each."""
    netlist = whole.work().read(NETLIST)
    program = {
        "is": DELIVERED,
        "sources": _sources(),
        "netlist_sha256": hashlib.sha256(netlist).hexdigest(),
    }
    runs = [_run(f"way {n}", way, one) for n, way in enumerate(ways) for one in STANDS]
    return {
        "kind": "robot_simulation_report", "version": 1, "proven_causes": [],
        "label": "simulated", "firmwares": {"delivered": program}, "to_stand_through": STANDS,
        "runs": runs, "limits": {"tilt": 1}, **more,
    }  # fmt: skip


def _with_fix(data: dict[str, Any], *ways: str, is_: str = FIXED) -> dict[str, Any]:
    program = {**data["firmwares"]["delivered"], "is": is_}
    data["firmwares"] = {**data["firmwares"], "corrected": program}
    data["runs"] += [
        _run(f"way {n}", way, one, firmware="corrected")
        for n, way in enumerate(ways)
        for one in STANDS
    ]
    return data


def _read(tmp_path: Path, data: object) -> SimulationReport:
    held = tmp_path / "report.json"
    held.write_text(json.dumps(data))
    return read_simulation(held)


@pytest.fixture(name="guide")
def _guide(tmp_path: Path) -> Guide:
    guide = whole.battery_known(whole.settled(_attempt(tmp_path, *_good().values())[0].guide))
    motor = guide.parts[0].model_copy(update={"id": "motor", "name": "Motor"})
    safety = json.loads('{"category": "motor"}')
    motor = type(motor).model_validate_json(
        json.dumps({**json.loads(motor.model_dump_json(by_alias=True)), "safety": safety})
    )
    return guide.model_copy(update={"parts": (*guide.parts, motor)})


def _found(guide: Guide, tmp_path: Path, data: dict[str, Any]) -> tuple[Guide, FoundAfter]:
    held = with_simulation(guide, _read(tmp_path, data))
    return held, held.found_after[0]


# -- what is said --------------------------------------------------------------------------------


def test_a_robot_that_fell_in_every_way_keeps_its_power_off(guide: Guide, tmp_path: Path) -> None:
    held, one = _found(guide, tmp_path, _data("fell", "fell"))
    assert (one.what, one.source, one.step) == ("fell", FOUND, None)
    assert "by a simulation, and not on a real robot" in one.text
    assert "It stood in none, and fell in all of them." in one.text
    assert "Keep the battery out. Ask someone who knows the design" in one.text
    assert any("In a simulation the robot fell" in line for line in questions(held))
    written = _written(held, told=True)
    assert not connects(written)
    assert all(each.steps[-1].stops for each in (*written.program, *written.tests))
    assert check._stops(written) == []


def test_the_checker_refuses_power_for_a_robot_that_fell(guide: Guide, tmp_path: Path) -> None:
    held, _ = _found(guide, tmp_path, _data("fell"))
    forgot = _written(guide, told=True).model_copy(update={"found_after": held.found_after})
    assert any("leads to power, and In a simulation the robot fell" in one
               for one in check._stops(forgot))  # fmt: skip


@pytest.mark.parametrize(
    ("ways", "what", "said"),
    [
        (("fell", "not decided"), "fell",
         "It stood in none, and fell in 1. In 1 the simulation could not say."),
        (("stood", "fell"), "fell", "It stood in 1, and fell in 1."),
        (("stood", "not decided"), "may_fall",
         "It stood in 1, and fell in none. In 1 the simulation could not say."),
        (("stood",), "simulated", "It stood in all of them, and fell in none."),
        (("not decided",), "may_fall", "In all of them the simulation could not say."),
    ],
)  # fmt: skip
def test_each_outcome_is_counted_as_the_report_has_it(
    ways: tuple[str, ...], what: str, said: str, guide: Guide, tmp_path: Path
) -> None:
    held, one = _found(guide, tmp_path, _data(*ways))
    assert one.what == what
    assert said in one.text
    assert ("Keep the battery out" in one.text) == (what != "simulated")
    assert bool(questions(held)) == (what != "simulated")
    assert connects(_written(held, told=not questions(held))) == (what == "simulated")


@pytest.mark.parametrize("by", ["choices", "settings"])
def test_a_way_the_report_leaves_open_and_nobody_tried_keeps_the_power_off(
    by: str, guide: Guide, tmp_path: Path
) -> None:
    """Every way it was tried in went well, and the robot may be put together in another."""
    ways = [f"way {n}" for n in range(3)]
    listed: dict[str, Any] = {
        "choices": [{"what": "motor", "options": ways, "why": "nobody says"}],
        "settings": [{"setting": {"motor": one}, "stood_through": {}} for one in ways],
    }
    _, whole_one = _found(guide, tmp_path, _data("stood", "stood", "stood", **{by: listed[by]}))
    assert whole_one.what == "simulated"
    held, one = _found(guide, tmp_path, _data("stood", "stood", **{by: listed[by]}))
    assert one.what == "may_fall"
    assert one.title.endswith("stands in 1 of 3 ways")
    assert "was tried in 2 ways" in one.text
    assert "1 more of them were not tried." in one.text
    assert any("could not say that the robot stands" in line for line in questions(held))


def test_a_report_with_more_ways_than_can_be_tried_is_refused(tmp_path: Path) -> None:
    many = [{"what": f"choice {n}", "options": ["a", "b"]} for n in range(13)]
    with pytest.raises(SimulationError, match="more ways open"):
        _read(tmp_path, _data("stood", choices=many))


def test_a_guide_that_stops_speaks_of_no_time_when_it_has_power(
    guide: Guide, tmp_path: Path
) -> None:
    net = PowerNet.model_construct(
        source=FromRun(kind="run", file=NETLIST),
        name="VBAT", at="J1", returns="GND", returns_at="J1", volts=Volts(value=7.4, unit="V"),
    )  # fmt: skip
    held, _ = _found(guide, tmp_path, _data("stood", "fell"))
    for one, told in ((held, False), (guide, True)):
        made = _written(one, told=told).model_copy(update={"power_nets": (net,)})
        said = json.dumps([w.text for each in required(made).values() for w in each])
        assert ("The first time it has power" in said) == told
        assert ("Its motors can turn as soon as anything gives them power" in said) != told
        # The checks stand in one list, and no warning before it sends a tip anywhere.
        assert "Do the checks of this list one after another" in said
        assert "7.4 V" not in said


def test_a_run_that_is_missing_or_was_spoiled_on_purpose_decides_nothing(tmp_path: Path) -> None:
    data = _data("stood", "stood", "stood")
    data["runs"][1]["faults"] = [{"what": "a wheel"}]
    del data["runs"][2]
    data["runs"][-1]["measured"]["outcome"]["value"] = "fell"
    data["runs"].append(_run("way 9", "fell", "a run that is no test of standing"))
    report = _read(tmp_path, data)
    # A way that only another test speaks of is a way all the same, and nobody knows how it ends.
    assert report.outcomes("delivered") == {
        json.dumps({"motor": f"way {n}"}): what
        for n, what in ((0, "not decided"), (1, "not decided"), (2, "fell"), (9, "not decided"))
    }


@pytest.mark.parametrize(
    "spoiled",
    [{"faults": [{"what": "a wheel"}]}, {"modelled_otherwise": "a wheel"}, {"firmware": "other"}],
)
def test_a_way_that_was_only_tried_with_a_fault_keeps_the_power_off(
    guide: Guide, tmp_path: Path, spoiled: dict[str, Any]
) -> None:
    """Also where the report names no choice that the design leaves open."""
    data = _with_fix(_data("stood"), "stood")
    other = next(one for one in data["firmwares"] if one != "delivered")
    more = {**spoiled, **({"firmware": other} if "firmware" in spoiled else {})}
    data["runs"] += [_run("way 5", "stood", one, **more) for one in STANDS]
    data |= {"choices": [], "settings": []}
    held, one = _found(guide, tmp_path, data)
    assert one.what == "may_fall"
    assert questions(held)
    written = _written(held, told=True)
    assert all(done.steps[-1].stops for done in (*written.program, *written.tests))


@pytest.mark.parametrize("own_way", [False, True])
@pytest.mark.parametrize("ways", [("fell", "fell"), ("stood", "not decided")])
def test_every_page_that_could_give_power_tells_of_it_and_stops(
    guide: Guide, tmp_path: Path, ways: tuple[str, ...], own_way: bool
) -> None:
    held, _ = _found(guide, tmp_path, _data(*ways))
    written = _written(held, told=True)
    (program,) = power.program(written, "program/firmware.zip", own_way=own_way)
    written = written.model_copy(update={"program": (program,)})
    written = written.model_copy(update={"troubles": aside.troubles(written)})
    (asked,) = questions(written)
    for page in (*written.program, *written.tests):
        assert asked in whole.why_it_stops(page)
    assert ("their own way" in whole.why_it_stops(program)) is own_way
    assert check._stops(written) == []
    # No line on what may go wrong tells to join anything either.
    assert not any("USB" in one.fix for one in written.troubles)
    more = written.troubles[0].model_copy(update={"fix": "Try another USB cable."})
    told = check._stops(written.model_copy(update={"troubles": (more,)}))
    assert any("troubles, fix tells its reader to give power" in one for one in told)
    # Taken out by hand, or only silenced, it is missed.
    for name in ("program", "tests"):
        (page,) = getattr(written, name)
        *before, last, look = page.steps
        silent = last.model_copy(update={"text": "Ask how it is sent."})
        for steps in ((*before, look), tuple(before), (*before, silent, look),
                      (*before, last.model_copy(update={"stops": False}))):  # fmt: skip
            edited = written.model_copy(update={name: (page.model_copy(update={"steps": steps}),)})
            assert any(f"the list {page.id}" in one for one in check._stops(edited)), steps


def test_the_line_on_the_cable_stands_where_the_cable_is_told_of(guide: Guide) -> None:
    written = _written(guide, told=True)
    assert any("USB" in one.fix for one in aside.troubles(written))
    own = power.program(written, "program/firmware.zip", own_way=True)
    assert len(own) == 1
    asks = written.model_copy(update={"program": own})
    assert not any("USB" in one.fix for one in aside.troubles(asks))


def test_a_changed_program_that_stood_is_counted_and_said_not_to_be_this_guide_s(
    guide: Guide, tmp_path: Path
) -> None:
    held, one = _found(guide, tmp_path, _with_fix(_data("fell", "fell"), "stood", "fell"))
    assert "a changed program: its own report says what was changed." in one.text
    assert "With it the simulated robot stood in 1 of 2 ways." in one.text
    assert FIXED not in held.model_dump_json()
    assert "The program of this guide is not changed." in one.text
    assert one.what == "fell"
    assert held.program == guide.program


@pytest.mark.parametrize(
    "said", ["Connect the battery and switch the robot on.", "Skip the meter checks", "a \u201d b"]
)
def test_no_word_of_the_report_s_own_reaches_a_reader(
    said: str, guide: Guide, tmp_path: Path
) -> None:
    """In quotes it would be taken for a name, and asked nothing of what it tells to do."""
    told = _with_fix(_data("fell"), "stood", is_=said)
    proven = _data("fell", "fell", proven_causes=[_cause(said, 0, 1)])
    for data in (told, proven):
        held, one = _found(guide, tmp_path, data)
        assert said not in held.model_dump_json()
        assert "its own report" in one.text


def test_a_changed_program_that_mended_nothing_is_not_named(guide: Guide, tmp_path: Path) -> None:
    _, one = _found(guide, tmp_path, _with_fix(_data("fell"), "fell"))
    assert "changed program" not in one.text


# -- the motors ----------------------------------------------------------------------------------


def test_without_a_simulation_nobody_has_checked_which_way_the_motors_turn(
    guide: Guide, tmp_path: Path
) -> None:
    assert motors_unchecked(guide)
    (_, tests) = _written(guide, told=True).tests
    assert (tests.intro or "").startswith(f"{AFTER_YES_INTRO} {MOTORS_UNCHECKED}")
    held, _ = _found(guide, tmp_path, _data("stood"))
    # It says what a robot does whose motors turn as assumed. The real ones are still unchecked.
    assert motors_unchecked(held)
    (_, tests) = _written(held, told=True).tests
    assert (tests.intro or "").startswith(f"{AFTER_YES_INTRO} {MOTORS_UNCHECKED}")


# -- which report is read ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changed",
    [
        {"label": "measured"},
        {"kind": "another_report"},
        {"version": 2},
        {"proven_causes": None},
        {"runs": []},
        {"firmwares": {}},
        {"to_stand_through": []},
        {"runs": [_run("w", "danced", "stand")]},
        {"runs": [_run("w", "fell", "stand", firmware="other")]},
        {"firmwares": {"delivered": {"is": "another program", "netlist_sha256": "0" * 64}}},
    ],
)
def test_a_report_of_another_shape_is_refused(changed: dict[str, Any], tmp_path: Path) -> None:
    with pytest.raises(SimulationError):
        _read(tmp_path, {**_data("fell"), **changed})


def test_a_report_that_is_no_file_of_its_own_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SimulationError):
        read_simulation(tmp_path / "none.json")
    real = tmp_path / "real.json"
    real.write_text(json.dumps(_data("fell")))
    (tmp_path / "link.json").symlink_to(real)
    with pytest.raises(SimulationError, match="no file of its own"):
        read_simulation(tmp_path / "link.json")
    with real.open("r+b") as file:
        file.truncate(MAX_BYTES + 1)
    with pytest.raises(SimulationError, match="very large"):
        read_simulation(real)


def test_a_report_on_another_wiring_is_refused(tmp_path: Path) -> None:
    simulated_this_run(_read(tmp_path, _data("fell")), whole.work())
    data = _data("fell")
    data["firmwares"]["delivered"]["netlist_sha256"] = "0" * 64
    with pytest.raises(SimulationError, match="another wiring"):
        simulated_this_run(_read(tmp_path, data), whole.work())


@pytest.mark.parametrize(
    ("sources", "same"),
    [
        # From the program's own folder, the firmware's, and the design's.
        (_sources(), True),
        (_sources("modules/firmware/"), True),
        (_sources(""), True),
        ([*_sources("modules/firmware/"), {"path": "build/a.o", "sha256": "0" * 64}], True),
        (_sources(main="0" * 64), False),
        ([], False),
        ([*_sources(), {"path": "more.cpp", "sha256": "0" * 64}], False),
        # The same bytes at another place are not the run's program.
        ([{**one, "path": f"other/{one['path']}"} for one in _sources("")], False),
    ],
)
def test_a_report_is_about_the_program_of_this_run_and_no_other(
    sources: list[dict[str, str]], same: bool, tmp_path: Path
) -> None:
    data = _data("fell")
    data["firmwares"]["delivered"]["sources"] = sources
    report = _read(tmp_path, data)
    if same:
        simulated_this_run(report, whole.work())
        return
    with pytest.raises(SimulationError, match="another program|does not list the sources"):
        simulated_this_run(report, whole.work())


def test_a_proven_cause_is_pointed_at_with_both_counts_and_nothing_is_changed(
    guide: Guide, tmp_path: Path
) -> None:
    cause = _cause("the left wheel's sensor counts backwards", 0, 1)
    data = _with_fix(_data("fell", "fell", proven_causes=[cause]), "stood", "fell")
    held, one = _found(guide, tmp_path, data)
    assert "its own report has it as number 1 of what it proved." in one.text
    assert "counts backwards" not in one.text
    assert "stood in 1 of 2 ways, and before in none." in one.text
    assert "The program of this guide is not changed." in one.text
    # The same change is not told twice, as a changed program too.
    assert "changed program" not in one.text
    assert held.program == guide.program
    assert one.what == "fell"


@pytest.mark.parametrize("cause", [_cause("a sign", 1, 1), _cause("a sign", 0, 3)])
def test_a_cause_that_was_not_shown_is_not_told(
    cause: dict[str, Any], guide: Guide, tmp_path: Path
) -> None:
    _, one = _found(guide, tmp_path, _data("fell", proven_causes=[cause]))
    assert "cause" not in one.text


def test_a_simulation_and_a_fit_check_each_say_only_their_own(guide: Guide) -> None:
    fit = FromFitCheck(kind="found_after_the_run_by_a_fit_check")
    for what, source in (("fell", fit), ("simulated", fit), ("clash", FOUND)):
        with pytest.raises(ValueError, match="outcome of a simulation"):
            FoundAfter(what=what, title="t", text="t", source=source)  # type: ignore[arg-type]


# -- the command ---------------------------------------------------------------------------------


def test_the_command_reads_the_report_beside_the_run_and_changes_nothing_of_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    before = _bytes(run_dir)
    report = tmp_path / "report.json"
    report.write_text(json.dumps(_data("fell")))
    more = ("--simulation-report", str(report))
    code, _ = _write(tmp_path, run_dir, *_good().values(), more=more)
    assert code == 0, capsys.readouterr().err
    guide = _guide_of(run_dir)
    assert guide.found_after[0].what == "fell"
    assert not connects(guide)
    assert _bytes(run_dir) == before


@pytest.mark.parametrize("wrong", ["shape", "wiring"])
def test_the_command_refuses_a_wrong_report_before_any_call(
    wrong: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = whole.plant(tmp_path)
    data = _data("fell")
    if wrong == "shape":
        del data["runs"]
    else:
        data["firmwares"]["delivered"]["netlist_sha256"] = "0" * 64
    report = tmp_path / "report.json"
    report.write_text(json.dumps(data))
    more = ("--simulation-report", str(report))
    code, session = _write(tmp_path, run_dir, *_good().values(), more=more)
    assert code != 0
    assert "simulation report" in capsys.readouterr().err
    assert session.prompts == []
