"""What the overview says of a finished simulation report: what the runs showed, no verdict.

The fixture is a made-up report of two programs and five scenarios, in the form the simulator
writes. One test holds the fields that are read to the simulator's own source.
"""

from __future__ import annotations

import ast
import copy
import html
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from physgate.robotcheck import overview as overview_module
from physgate.robotcheck import page as page_module
from physgate.robotcheck import report as report_module
from physgate.robotcheck.__main__ import main
from physgate.robotcheck.overview import Overview, ProgramSeen, ScenarioSeen, Word, overview
from physgate.robotcheck.page import page
from physgate.robotcheck.report import MOST_BYTES, Report, ReportError, read_report

FIXTURE = Path(__file__).parents[2] / "fixtures" / "robotcheck" / "report_small.json"
MOUNTED = {"imu.mounting": "x forward, z up"}
Change = Callable[[dict[str, Any]], None]


@pytest.fixture(scope="module")
def raw() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return found


@pytest.fixture
def changed(raw: dict[str, Any], tmp_path: Path) -> Callable[[Change], Path]:
    def write(change: Change) -> Path:
        report = copy.deepcopy(raw)
        change(report)
        path = tmp_path / "changed.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        return path

    return write


def _seen(suppose: dict[str, str] | None = None, path: Path = FIXTURE) -> Overview:
    return overview(read_report(path), suppose or {}, "the drawing says so" if suppose else None)


def _program(found: Overview, name: str) -> ProgramSeen:
    return next(program for program in found.programs if program.name == name)


def _scenario(found: Overview, program: str, name: str) -> ScenarioSeen:
    return next(one for one in _program(found, program).scenarios if one.name == name)


def _run(report: dict[str, Any], program: str, scenario: str, at: int = 0) -> dict[str, Any]:
    runs = [r for r in report["runs"] if (r["firmware"], r["scenario"]) == (program, scenario)]
    found: dict[str, Any] = runs[at]
    return found


# --- the words --------------------------------------------------------------------------------


def test_a_robot_that_fell_before_the_push_is_not_told_as_failing_the_push() -> None:
    found = _seen()
    assert _scenario(found, "delivered", "stand").counts == {"fell": 8, "motors never came on": 8}
    assert _scenario(found, "delivered", "push forward").counts == {
        "fell before the test": 8,
        "motors never came on": 8,
    }


def test_motors_that_are_off_because_the_robot_fell_first_are_not_told_as_off() -> None:
    counts = _scenario(_seen(), "delivered", "laid forward").counts
    assert counts == {"fell before the test": 8, "motors never came on": 8}


def test_a_robot_that_stood_with_a_part_off_its_limit_is_told_apart_from_one_that_stood() -> None:
    assert _scenario(_seen(), "corrected", "stand").counts == {
        "stood": 1,
        "stood, a part off its limit": 1,
        "fell": 6,
        "motors never came on": 8,
    }


def test_motors_are_told_as_on_and_as_not_decided_where_the_report_could_not_say() -> None:
    assert _scenario(_seen(), "corrected", "laid forward").counts == {
        "motors on": 1,
        "not decided": 1,
        "fell before the test": 6,
        "motors never came on": 8,
    }


@pytest.mark.parametrize(
    ("ended", "word"), [("off", "motors off"), ("no command", "not decided"), (None, "not decided")]
)
def test_motors_at_the_end_are_told_by_what_was_seen_of_them(
    changed: Callable[[Change], Path], ended: str | None, word: Word
) -> None:
    def change(report: dict[str, Any]) -> None:
        run = _run(report, "corrected", "laid forward")
        assert run["as_usually_modelled"] is False
        run["measured"]["motors_at_the_end"] = ended

    counts = _scenario(_seen(path=changed(change)), "corrected", "laid forward").counts
    assert "motors on" not in counts
    assert counts[word] == (2 if word == "not decided" else 1)


def _cut_short(run: dict[str, Any]) -> None:
    run["measured"] |= {"spoiled_by": ["cut short at 1 s of 8 s"], "simulated_whole": False}


def test_a_run_that_was_cut_short_is_told_so_whatever_else_it_shows(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        _cut_short(_run(report, "corrected", "stand"))
        never = next(
            r
            for r in report["runs"]
            if r["scenario"] == "stand" and r["measured"]["let_go_after_power_on"] is None
        )
        _cut_short(never)

    found = _seen(path=changed(change))
    assert _scenario(found, "corrected", "stand").counts == {
        "stood, a part off its limit": 1,
        "fell": 6,
        "cut short": 1,
        "motors never came on": 8,
    }
    assert _scenario(found, "delivered", "stand").counts == {
        "fell": 8,
        "cut short": 1,
        "motors never came on": 7,
    }


RESET = "the chip reset itself during the run"
CHECK = "the firmware's own self-check never read as passed"


def _spoil(report: dict[str, Any], program: str, *texts: str) -> None:
    for run in report["runs"]:
        if run["firmware"] == program:
            run["measured"]["spoiled_by"] = list(texts)
            run["measured"]["simulated_whole"] = not any("cut short" in text for text in texts)
            if run["measured"]["outcome"]["value"] == "stood":
                run["measured"]["outcome"]["value"] = "not decided"
            if run["measured"]["let_go_after_power_on"] is not None:
                run["as_usually_modelled"] = None


def test_a_program_at_fault_is_not_told_as_a_simulation_cut_short(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(path=changed(lambda report: _spoil(report, "corrected", RESET, CHECK)))
    stand = _scenario(found, "corrected", "stand")
    assert stand.counts == {"fell": 6, "chip or self-check failed": 2, "motors never came on": 8}
    assert stand.noted == {RESET: 16, CHECK: 16}
    assert _scenario(found, "corrected", "laid forward").counts == {
        "fell before the test": 6,
        "chip or self-check failed": 2,
        "motors never came on": 8,
    }
    told = page(found)
    assert f"{html.escape(RESET)} (16)" in told
    assert "<b>chip or self-check failed</b>: the chip restarted" in told
    assert "cut short" not in told


def test_a_fall_that_was_seen_stays_a_fall_where_the_simulation_then_stopped(
    changed: Callable[[Change], Path],
) -> None:
    cut = "cut short at 1.000 s of 8.000 s: it broke"
    found = _seen(path=changed(lambda report: _spoil(report, "delivered", cut)))
    stand = _scenario(found, "delivered", "stand")
    assert stand.counts == {"fell": 8, "cut short": 8}
    assert stand.noted == {}
    # A simulation that stopped cannot say that the program would never have started.
    assert not _program(found, "delivered").motors_never_came_on


def test_a_fall_does_not_hide_what_the_motors_did_where_that_is_asked(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        run = _run(report, "corrected", "laid forward")
        assert run["as_usually_modelled"] is False
        run["measured"]["outcome"]["value"] = "fell"

    counts = _scenario(_seen(path=changed(change)), "corrected", "laid forward").counts
    assert counts["motors on"] == 1
    assert "fell" not in counts


def test_motors_that_never_came_on_are_told_so_beside_a_self_check_that_never_passed(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        _never_start(report)
        _spoil(report, "delivered", CHECK)

    found = _seen(path=changed(change))
    assert _scenario(found, "delivered", "stand").counts == {"motors never came on": 16}
    assert _program(found, "delivered").motors_never_came_on
    assert f"{html.escape(CHECK)} (16)" in page(found)


def test_a_battery_that_sagged_is_named_among_the_parts_that_may_be_off_their_limit(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        trace = {"key": "pack", "role": "electrical", "what": "the pack's voltage, over a second"}
        _run(report, "corrected", "stand")["left"] = [
            {**trace, "points": True, "made_to": False, "unsound": True}
        ]

    found = _seen(path=changed(change))
    assert _scenario(found, "corrected", "stand").counts["stood, a part off its limit"] == 2
    meaning = page(found).split("<b>stood, a part off its limit</b>: ")[1].split("</li>")[0]
    assert "battery" in meaning


def test_a_program_the_report_does_not_describe_is_told_as_such(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        report["firmwares"]["corrected"]["is"] = None

    found = _seen(path=changed(change))
    assert _program(found, "corrected").says is None
    assert page(found).count("The report does not say what this program is.") == 1


def test_a_trace_that_says_nothing_of_a_part_puts_no_part_off_its_limit(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        trace = {"key": "drift", "role": "control", "what": "how fast it moved away"}
        _run(report, "corrected", "stand")["left"] = [
            {**trace, "points": False, "made_to": False, "unsound": True},
            {**trace, "points": True, "made_to": True, "unsound": False},
        ]

    counts = _scenario(_seen(path=changed(change)), "corrected", "stand").counts
    assert counts.get("stood") == 1


# --- what the report withholds ----------------------------------------------------------------

USED = "mpu6050:0x06"
USED_TEXT = (
    f"the firmware used what the simulated board does not model ({USED}), so the run does not "
    "show what the real one does"
)
NO_ACCOUNT = (
    "the simulated board gave no account of the run, so it is not known whether the firmware "
    "used something it does not model"
)


def _uses_unmodelled(run: dict[str, Any]) -> None:
    """As the simulator writes a run whose firmware used what the board does not model."""
    run["firmware_did_what_is_not_modelled"] = [USED]
    run["measured"]["spoiled_by"] = [USED_TEXT]
    run["measured"]["outcome"] = {"value": "not decided", "reason": USED_TEXT}
    run["as_usually_modelled"] = None


def _gives_no_account(run: dict[str, Any]) -> None:
    """As the simulator writes a run its board broke off: a fall before that stays a fall."""
    run["firmware_did_what_is_not_modelled"] = None
    run["measured"]["simulated_whole"] = False
    run["measured"]["spoiled_by"] = ["cut short at 1 s of 8 s", NO_ACCOUNT]
    if run["measured"]["outcome"]["value"] != "fell":
        run["measured"]["outcome"]["value"] = "not decided"


def _all_runs(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [*report["runs"], *report["sweeps"]["alone"], *report["sweeps"]["drawn"]]


def _every(program: str, how: Callable[[dict[str, Any]], None]) -> Change:
    def change(report: dict[str, Any]) -> None:
        for run in _all_runs(report):
            if run["firmware"] == program:
                how(run)

    return change


def _section(found: Overview, program: str) -> str:
    at = [one.name for one in found.programs].index(program)
    return page(found).split('<section class="program">')[at + 1].split("</section>")[0]


def test_no_run_counts_whose_program_used_what_the_board_does_not_model(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(path=changed(_every("corrected", _uses_unmodelled)))
    program = _program(found, "corrected")
    assert [one.counts for one in program.scenarios] == [{"not decided": 16}] * 3
    assert [one.runs_that_count for one in program.scenarios] == [0, 0, 0]
    # No limit, no other choice, no fact and no number is put forward from runs that do not count.
    assert [one.limits_left for one in program.scenarios] == [{}] * 3
    assert [one.other_choices.ways_compared for one in program.scenarios] == [0, 0, 0]
    assert (program.facts, program.one_number_alone) == ([], [])
    assert program.draws == {"not decided": 40}
    assert program.used_unmodelled == [USED]
    assert not program.motors_never_came_on
    told = _section(found, "corrected")
    first = told[told.index("<p") :]
    loud = "The program used what the simulated board does not model"
    assert first.startswith(f'<p class="loud">{loud}: {USED}.')
    assert "change what is seen" not in told
    assert "<td>none</td>" not in told
    assert told.count("not told: no run here counts") == 3
    assert "self-check" not in told
    # The other program's runs count as before.
    assert _program(found, "delivered") == _program(_seen(), "delivered")


def test_a_fall_with_no_account_from_the_board_is_told_apart_and_names_no_cause(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(path=changed(_every("delivered", _gives_no_account)))
    stand = _scenario(found, "delivered", "stand")
    assert stand.counts == {"fell, no account from the board": 8, "cut short": 8}
    assert stand.noted == {NO_ACCOUNT: 16}
    assert (stand.limits_left, stand.runs_that_count) == ({}, 0)
    assert stand.other_choices.ways_compared == 0
    assert _program(found, "delivered").facts == []
    assert _program(found, "delivered").used_unmodelled == []
    told = page(found)
    assert "not known whether the program used something the board does not model" in told
    assert "The program used what" not in told


def test_a_run_with_no_account_that_did_not_fall_is_not_decided(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        for run in report["runs"]:
            if run["firmware"] == "corrected" and run["measured"]["outcome"]["value"] == "stood":
                run["firmware_did_what_is_not_modelled"] = None
                run["measured"]["spoiled_by"] = [NO_ACCOUNT]

    counts = _scenario(_seen(path=changed(change)), "corrected", "stand").counts
    assert counts == {"fell": 6, "motors never came on": 8, "not decided": 2}


@pytest.mark.parametrize("used", [[USED], None], ids=["used", "no account"])
def test_motors_are_not_told_as_never_coming_on_in_runs_that_do_not_count(
    changed: Callable[[Change], Path], used: list[str] | None
) -> None:
    def change(report: dict[str, Any]) -> None:
        _never_start(report)
        for run in report["runs"]:
            if run["firmware"] == "delivered":
                run["firmware_did_what_is_not_modelled"] = used
                run["measured"]["spoiled_by"] = [USED_TEXT if used else NO_ACCOUNT]

    program = _program(_seen(path=changed(change)), "delivered")
    assert not program.motors_never_came_on
    assert [one.counts for one in program.scenarios] == [{"not decided": 16}] * 3


def test_motors_are_not_told_as_never_coming_on_where_every_run_was_cut_short(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        _never_start(report)
        for run in report["runs"]:
            if run["firmware"] == "delivered":
                _cut_short(run)

    program = _program(_seen(path=changed(change)), "delivered")
    assert not program.motors_never_came_on
    assert [one.counts for one in program.scenarios] == [{"cut short": 16}] * 3


def test_one_run_that_does_not_count_withholds_the_open_facts_and_says_so(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(
        path=changed(lambda report: _uses_unmodelled(_run(report, "delivered", "stand", 8)))
    )
    assert _scenario(found, "delivered", "stand").runs_that_count == 15
    assert _program(found, "delivered").facts == []
    told = _section(found, "delivered")
    assert "The open facts are not compared: in &#8220;stand&#8221; 15 of 16 runs count." in told
    assert "No fact is left open" not in told
    assert "(15 of 16 runs count)" in told


def test_a_number_is_not_named_for_values_at_which_the_run_does_not_count(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        for run in report["sweeps"]["alone"]:
            if run["setting"].get("weight_ahead") == 5:
                _uses_unmodelled(run)

    alone = _program(_seen(path=changed(change)), "corrected").one_number_alone
    assert [one.what for one in alone] == ["imu.gyro_zero.y"]


def test_another_choice_that_does_not_count_is_named_apart_and_leaves_no_limit(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        other = _run(report, "corrected", "stand")["modelled_otherwise_too"][0]
        other["outcome"] = "not decided"
        other["firmware_did_what_is_not_modelled"] = [USED]
        other["left"] = {"rocking": "how far it rocked"}

    found = _seen(path=changed(change))
    stand = _scenario(found, "corrected", "stand")
    assert stand.other_choices.changed_by == []
    assert stand.other_choices.do_not_count == ["the sensor's filter with two poles"]
    assert "rocking" not in stand.limits_left
    told = _section(found, "corrected")
    assert "no run that counts with<ul><li>the sensor&#x27;s filter with two poles</li>" in told
    assert "the same ending in the others" in told


def test_other_choices_are_not_compared_with_a_run_the_report_does_not_decide(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        for scenario in ("stand", "laid forward"):
            _run(report, "corrected", scenario)["as_usually_modelled"] = None

    found = _seen(path=changed(change))
    for scenario in ("stand", "laid forward"):
        others = _scenario(found, "corrected", scenario).other_choices
        assert (others.ways_compared, others.changed_by) == (0, [])
    assert "not compared in these ways" in _section(found, "corrected")


def _no_limit(report: dict[str, Any]) -> None:
    """As the simulator writes a report whose case gives no limit for two of its traces."""
    report["no_limit_for"] = ["drift", "motor_current_peak"]
    for run in _all_runs(report):
        if run["as_usually_modelled"]:
            run["as_usually_modelled"] = None


def test_a_missing_limit_is_named_and_a_robot_that_stood_is_not_told_as_checked(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(path=changed(_no_limit))
    assert found.no_limit_for == ["drift", "motor_current_peak"]
    assert _scenario(found, "corrected", "stand").counts == {
        "stood, not all checked": 1,
        "stood, a part off its limit": 1,
        "fell": 6,
        "motors never came on": 8,
    }
    assert "stood" not in (_program(found, "corrected").draws or {})
    told = page(found)
    missing = "No limit was given for these, so nobody checked them: drift, motor current peak."
    assert f'<p class="loud">{missing}' in told
    assert told.index(missing) < told.index('<section class="program">')
    assert "<td>none</td>" not in told
    assert "No limit was given" not in page(_seen())


def test_a_robot_that_left_no_limit_is_told_so_only_of_the_limits_that_were_given(
    changed: Callable[[Change], Path],
) -> None:
    def nothing_left(report: dict[str, Any]) -> None:
        for run in report["runs"]:
            run["left"], run["modelled_otherwise_too"] = [], []

    def and_no_limit(report: dict[str, Any]) -> None:
        nothing_left(report)
        _no_limit(report)

    assert page(_seen(path=changed(nothing_left))).count("<td>none</td>") == 6
    told = page(_seen(path=changed(and_no_limit)))
    assert "<td>none</td>" not in told
    assert told.count("<td>none of those that were given</td>") == 6


def test_a_missing_limit_takes_the_plain_word_also_where_the_design_wants_nothing(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        _no_limit(report)
        report["scenarios"][0]["expect"] = None
        for run in _all_runs(report):
            run["as_usually_modelled"] = None

    counts = _scenario(_seen(path=changed(change)), "corrected", "stand").counts
    assert counts.get("stood, not all checked") == 1
    assert "stood" not in counts


def test_a_robot_that_stood_undecided_by_the_report_is_not_told_as_checked(
    changed: Callable[[Change], Path],
) -> None:
    # All limits are there, but how fast it rolled away was not seen.
    def change(report: dict[str, Any]) -> None:
        for run in report["runs"]:
            if run["measured"]["outcome"]["value"] == "stood":
                run["as_usually_modelled"] = None

    counts = _scenario(_seen(path=changed(change)), "corrected", "stand").counts
    assert counts.get("stood, not all checked") == 1
    assert "stood" not in counts


@pytest.mark.parametrize("scenario", ["stand", "laid forward"])
def test_every_limit_a_robot_left_that_did_not_fall_is_told(
    changed: Callable[[Change], Path], scenario: str
) -> None:
    trace = {"key": "force", "role": "mechanical", "what": "the floor's force on the body"}

    def change(report: dict[str, Any]) -> None:
        run = _run(report, "corrected", scenario)
        run["left"] = [{**trace, "points": False, "made_to": False, "unsound": False}]
        run["modelled_otherwise_too"] = []

    found = _seen(path=changed(change))
    assert _scenario(found, "corrected", scenario).limits_left.get("force") == trace["what"]
    # Of a fall it says nothing new.
    assert "force" not in _scenario(found, "delivered", scenario).limits_left


def test_a_limit_is_told_from_other_choices_and_never_where_the_scenario_made_the_robot_leave_it(
    changed: Callable[[Change], Path],
) -> None:
    trace = {"role": "mechanical", "points": False, "unsound": False}

    def change(report: dict[str, Any]) -> None:
        run = _run(report, "corrected", "laid forward")
        run["left"] = [{**trace, "key": "contact", "what": "it touched", "made_to": True}]
        stayed, fell = run["modelled_otherwise_too"][:2]
        run["modelled_otherwise_too"] = [stayed, fell]
        stayed |= {"outcome": "not decided", "left": {"force": "the floor's force"}}
        fell |= {"outcome": "fell", "left": {"tilt": "the tilt", "rocking": "how far it rocked"}}

    left = _scenario(_seen(path=changed(change)), "corrected", "laid forward").limits_left
    assert left.get("force") == "the floor's force"
    assert left.get("rocking") == "how far it rocked"
    assert not {"contact", "tilt"} & set(left)


def test_motors_that_ran_in_the_hand_are_not_told_as_never_coming_on(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        _never_start(report)
        for run in report["runs"]:
            if run["firmware"] == "delivered":
                acted = {"value": 1.2, "unit": "s"}
                run["measured"]["motors_first_acted_after_power_on"] = acted

    found = _seen(path=changed(change))
    program = _program(found, "delivered")
    assert not program.motors_never_came_on
    assert [one.counts for one in program.scenarios] == [{"held to the end": 16}] * 3
    told = page(found)
    assert "came on in any run" not in told
    meaning = told.split("<b>held to the end</b>: ")[1].split("</li>")[0]
    assert "ran in the simulated hand" in meaning
    assert "not known" in meaning
    assert not re.search(r"never (drove|started)", told)


def test_a_note_the_page_does_not_know_is_shown_and_blames_nothing(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(path=changed(lambda report: _spoil(report, "corrected", "something new")))
    stand = _scenario(found, "corrected", "stand")
    assert stand.counts == {"fell": 6, "not decided": 2, "motors never came on": 8}
    assert stand.noted == {"something new": 16}


@pytest.mark.parametrize("at", [0, 1, 2], ids=["run", "alone", "drawn"])
@pytest.mark.parametrize(
    "field",
    [
        "firmware_did_what_is_not_modelled",
        "as_usually_modelled",
        "fell_before_anything_was_done",
        "left",
        "measured.simulated_whole",
        "measured.motors_first_acted_after_power_on",
        "measured.let_go_after_power_on",
        "measured.motors_at_the_end",
        "measured.spoiled_by",
        "measured.outcome",
    ],
)
def test_a_report_that_lacks_a_field_the_page_leans_on_is_refused(
    changed: Callable[[Change], Path], field: str, at: int
) -> None:
    def change(report: dict[str, Any]) -> None:
        sweeps = report["sweeps"]
        held = [report["runs"][0], sweeps["alone"][0], sweeps["drawn"][0]][at]
        *above, last = field.split(".")
        for name in above:
            held = held[name]
        del held[last]

    with pytest.raises(ReportError, match=re.escape(field)):
        read_report(changed(change))


def _no_limits_told(report: dict[str, Any]) -> None:
    del report["no_limit_for"]


def _null_limits(report: dict[str, Any]) -> None:
    report["no_limit_for"] = None


def _another_label(report: dict[str, Any]) -> None:
    report["label"] = "measured"


def _no_label(report: dict[str, Any]) -> None:
    del report["label"]


def _new_outcome(report: dict[str, Any]) -> None:
    report["runs"][0]["measured"]["outcome"]["value"] = "stood well"


def _new_motors(report: dict[str, Any]) -> None:
    report["runs"][0]["measured"]["motors_at_the_end"] = "braked"


def _other_without_account(report: dict[str, Any]) -> None:
    other = _run(report, "corrected", "stand")["modelled_otherwise_too"][0]
    del other["firmware_did_what_is_not_modelled"]


def _used_and_not_noted(report: dict[str, Any]) -> None:
    report["runs"][0]["firmware_did_what_is_not_modelled"] = [USED]


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (_no_limits_told, "no_limit_for"),
        (_null_limits, "no_limit_for"),
        (_another_label, "label"),
        (_no_label, "label"),
        (_new_outcome, "outcome.value"),
        (_new_motors, "motors_at_the_end"),
        (_other_without_account, "firmware_did_what_is_not_modelled"),
        (_used_and_not_noted, "a run does not count and does not say why"),
    ],
)
def test_a_field_that_is_missing_null_or_new_is_refused_where_it_decides_what_is_told(
    changed: Callable[[Change], Path], change: Change, says: str
) -> None:
    with pytest.raises(ReportError, match=re.escape(says)):
        read_report(changed(change))


def test_what_the_reader_names_is_named_so_by_the_simulator_itself() -> None:
    simulator = Path(__file__).parents[3] / "toolenv" / "robotsim"
    texts = {
        node.value
        for path in simulator.glob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    models = [
        one
        for one in vars(report_module).values()
        if isinstance(one, type) and issubclass(one, report_module._Read)
    ]
    # The digest is computed by the reader and stands in no report.
    read = {
        field.alias or name
        for model in models
        for name, field in model.model_fields.items()
        if name != "sha256"
    }
    assert len(read) > 40
    assert read - texts == set()
    assert texts >= overview_module.LIMITS_OF_STANDING
    for start in (overview_module.CUT_SHORT, *overview_module.CHIP_OR_CHECK):
        assert any(text.startswith(start) for text in texts), start


# --- what is supposed -------------------------------------------------------------------------


def test_a_supposed_mounting_counts_only_the_ways_that_have_it() -> None:
    found = _seen(MOUNTED)
    stand = _scenario(found, "delivered", "stand")
    assert (found.ways, found.of_ways) == (4, 16)
    assert stand.counts == {"fell": 4}
    assert (stand.other_choices.ways_compared, stand.other_choices.of) == (1, 4)
    assert stand.other_choices.changed_by == []
    assert list(stand.limits_left) == ["turned"]
    assert [fact.what for fact in _program(found, "delivered").facts] == [
        "motor.red_positive_turns",
        "motor.a_leads_b_turning",
    ]


def test_a_fact_splits_where_its_options_do_not_show_the_same() -> None:
    facts = {fact.what: fact for fact in _program(_seen(), "delivered").facts}
    assert facts["imu.mounting"].splits
    assert facts["imu.mounting"].by_option["x forward, z down"] == {"motors never came on": 4}
    assert facts["imu.mounting"].by_option["x forward, z up"] == {"fell": 4}
    assert not facts["motor.red_positive_turns"].splits
    assert facts["motor.red_positive_turns"].by_option == {
        "counterclockwise": {"fell": 4, "motors never came on": 4},
        "clockwise": {"fell": 4, "motors never came on": 4},
    }


def test_the_facts_are_told_for_a_scenario_that_is_to_end_some_way(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        report["scenarios"].reverse()

    found = _seen(path=changed(change))
    assert [one.name for one in found.programs[0].scenarios][0] == "laid forward"
    assert found.facts_scenario == "push forward"


def test_draws_and_single_numbers_are_left_out_where_their_way_is_not_counted() -> None:
    other = _seen({"motor.red_positive_turns": "clockwise"})
    corrected = _program(other, "corrected")
    assert (corrected.draws, corrected.one_number_alone) == (None, [])
    assert "ran in another way than the ones counted here" in page(other)
    assert "ran in another way than the ones counted here" not in page(_seen(MOUNTED))


# --- other choices, draws and single numbers ----------------------------------------------------


def test_the_draws_are_counted_in_the_same_words() -> None:
    found = _seen()
    assert _program(found, "corrected").draws == {
        "stood": 11,
        "fell": 20,
        "fell before the test": 8,
        "not decided": 1,
    }
    assert _program(found, "delivered").draws is None


def test_only_the_numbers_that_change_what_is_seen_alone_are_listed() -> None:
    found = _seen()
    alone = _program(found, "corrected").one_number_alone
    assert [(one.what, one.unit) for one in alone] == [
        ("weight_ahead", "mm"),
        ("imu.gyro_zero.y", "deg/s"),
    ]
    assert [(at.value, at.word) for at in alone[0].values] == [
        (-5, "stood"),
        (-2.5, "stood"),
        (0, "stood"),
        (2.5, "stood"),
        (5, "fell"),
    ]
    assert _program(found, "delivered").one_number_alone == []


def test_a_number_that_shows_another_word_at_every_value_tried_than_usual_is_listed(
    changed: Callable[[Change], Path],
) -> None:
    # Its usual value lies between the ones tried, so the rows alone all say one word.
    def change(report: dict[str, Any]) -> None:
        for run in report["sweeps"]["alone"]:
            if "motor.rotor_inertia" in run["setting"]:
                run["measured"]["outcome"]["value"] = "fell"

    alone = _program(_seen(path=changed(change)), "corrected").one_number_alone
    rotor = [[at.word for at in one.values] for one in alone if one.what == "motor.rotor_inertia"]
    assert rotor == [["fell", "stood", "fell", "fell", "fell", "fell"]]


def test_other_choices_that_change_whether_motors_go_off_are_named() -> None:
    laid = _scenario(_seen(), "corrected", "laid forward").other_choices
    assert laid.changed_by == sorted(laid.changed_by)
    assert len(laid.changed_by) == 4
    assert any("motor.friction_torque" in what for what in laid.changed_by)
    told = page(_seen())
    assert "compared in 1 of 16 ways: another answer on the motors with<ul><li>contacts.st" in told
    assert "compared in 1 of 16 ways: the same ending each time" in told


def test_another_choice_that_ends_otherwise_is_named(changed: Callable[[Change], Path]) -> None:
    def change(report: dict[str, Any]) -> None:
        other = _run(report, "corrected", "stand")["modelled_otherwise_too"][0]
        other["outcome"] = "fell"
        other["left"] = {"drift": "how fast it moved away", "count left": "a count"}

    stand = _scenario(_seen(path=changed(change)), "corrected", "stand")
    assert stand.other_choices.changed_by == ["the sensor's filter with two poles"]
    assert list(stand.limits_left) == ["drift", "turned"]


# --- what is refused --------------------------------------------------------------------------


def _drop_a_run(report: dict[str, Any]) -> None:
    report["runs"].remove(_run(report, "corrected", "push forward", 3))


def _double_a_run(report: dict[str, Any]) -> None:
    report["runs"].append(_run(report, "corrected", "push forward", 3))


def _unknown_value(report: dict[str, Any]) -> None:
    _run(report, "corrected", "stand")["setting"]["imu.mounting"] = "sideways"


def _missing_fact(report: dict[str, Any]) -> None:
    del _run(report, "corrected", "stand")["setting"]["imu.mounting"]


def _run_of_no_scenario(report: dict[str, Any]) -> None:
    report["runs"].append({**report["runs"][0], "scenario": "drive and turn"})


def _both_wants(report: dict[str, Any]) -> None:
    report["scenarios"][0]["expect"]["motors"] = "off"


def _two_numbers_alone(report: dict[str, Any]) -> None:
    report["sweeps"]["alone"][0]["setting"]["motor.gear_play"] = 1


def _sweep_in_another_way(report: dict[str, Any]) -> None:
    report["sweeps"]["drawn"][0]["setting"]["imu.mounting"] = "x back, z up"


def _one_number_twice(report: dict[str, Any]) -> None:
    again = copy.deepcopy(report["sweeps"]["alone"][0])
    again["measured"]["outcome"]["value"] = "fell"
    report["sweeps"]["alone"].append(again)


def _one_value_less(report: dict[str, Any]) -> None:
    del report["sweeps"]["alone"][0]


def _one_number_not_tried(report: dict[str, Any]) -> None:
    sweeps = report["sweeps"]
    sweeps["alone"] = [run for run in sweeps["alone"] if "weight_ahead" not in run["setting"]]


def _one_draw_twice(report: dict[str, Any]) -> None:
    report["sweeps"]["drawn"].append(report["sweeps"]["drawn"][0])


def _draws_unlike_between_programs(report: dict[str, Any]) -> None:
    drawn = report["sweeps"]["drawn"]
    drawn.extend({**run, "firmware": "delivered"} for run in drawn[1:])


def _a_draw_without_one_number(report: dict[str, Any]) -> None:
    del report["sweeps"]["drawn"][0]["setting"]["weight_ahead"]


def _a_number_past_every_bound(report: dict[str, Any]) -> None:
    report["sweeps"]["alone"][0]["setting"]["weight_ahead"] = 10**400


def _another_kind(report: dict[str, Any]) -> None:
    report["kind"] = "something_else"


def _another_version(report: dict[str, Any]) -> None:
    report["version"] = 2


def _one_option_twice(report: dict[str, Any]) -> None:
    report["choices"][1]["options"] = ["clockwise", "clockwise"]


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (_drop_a_run, "a run is missing: corrected, push forward, imu.mounting=x forward, z up"),
        (_double_a_run, "a run is there twice: corrected, push forward, imu.mounting=x forward"),
        (_unknown_value, "imu.mounting=sideways"),
        (_missing_fact, "does not set each open fact"),
        (_run_of_no_scenario, "drive and turn"),
        (_both_wants, "exactly one of outcome and motors"),
        (_two_numbers_alone, "one number"),
        (_sweep_in_another_way, "shown way"),
        (_one_number_twice, "sweeps.alone: a run is there twice: weight_ahead=-5"),
        (_one_value_less, "sweeps.alone: weight_ahead was not tried as often as the others"),
        (_one_number_not_tried, "sweeps.alone: weight_ahead was not tried as often as the others"),
        (_one_draw_twice, "sweeps.drawn: a run of corrected is there twice"),
        (_draws_unlike_between_programs, "sweeps.drawn: the programs were not given the same"),
        (_a_draw_without_one_number, "sweeps.drawn: a run does not set weight_ahead"),
        (_a_number_past_every_bound, "sweeps.alone.0.setting.weight_ahead"),
        (_another_kind, "kind"),
        (_another_version, "version"),
        (_one_option_twice, "twice"),
    ],
)
def test_a_report_that_is_not_whole_is_refused_and_says_where(
    changed: Callable[[Change], Path], change: Change, says: str
) -> None:
    with pytest.raises(ReportError, match=re.escape(says)):
        read_report(changed(change))


def test_a_number_whose_span_is_one_value_may_be_tried_at_it_again(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        number = next(n for n in report["assumed_numbers"] if n["what"] == "weight_ahead")
        number["range"] = [0, 0]
        for run in report["sweeps"]["alone"]:
            if "weight_ahead" in run["setting"]:
                run["setting"]["weight_ahead"] = 0

    assert len(read_report(changed(change)).sweeps.alone) == 85


def test_a_report_with_many_facts_and_few_runs_is_refused_at_its_first_gap(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        more = [{"what": f"fact {n}", "options": ["a", "b"], "why": "open"} for n in range(60)]
        report["choices"] = more
        report["shown_setting"] = {fact["what"]: "a" for fact in more}
        report["runs"] = [{**report["runs"][0], "setting": report["shown_setting"]}]
        report["sweeps"] = {"scenario": None, "alone": [], "drawn": []}

    with pytest.raises(ReportError, match="a run is missing: delivered, push forward"):
        read_report(changed(change))


def test_a_report_whose_programs_all_failed_has_no_sweeps_and_is_told(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        report["tested_further"] = None
        report["sweeps"] = {"scenario": None, "alone": [], "drawn": []}

    found = _seen(path=changed(change))
    assert _program(found, "corrected").draws is None
    assert _program(found, "corrected").one_number_alone == []
    assert "No runs were made with all unmeasured numbers drawn by chance." in page(found)


def test_facts_that_change_the_counts_only_together_are_told_as_such(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        for run in report["runs"]:
            run["measured"]["let_go_after_power_on"] = {"value": 0.2, "unit": "s"}
            clockwise = list(run["setting"].values()).count("clockwise")
            run["measured"]["outcome"]["value"] = "stood" if clockwise % 2 else "fell"
            run["as_usually_modelled"] = bool(clockwise % 2)
            run["left"] = []

    found = _seen(path=changed(change))
    assert not any(fact.splits for fact in _program(found, "delivered").facts)
    assert "so the facts matter together" in page(found)
    assert "so the facts matter together" not in page(_seen(MOUNTED))


@pytest.mark.parametrize(
    "text",
    ["{", "[]", '{"a": NaN}', '{"a": -Infinity}', "[" * 200_000, "\ud800", "1" * 5000],
    ids=["broken", "a list", "NaN", "Infinity", "too deep", "not UTF-8", "a huge number"],
)
def test_a_file_that_is_no_report_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "report.json"
    path.write_bytes(text.encode("utf-8", "surrogatepass"))
    with pytest.raises(ReportError):
        read_report(path)


def test_a_number_that_is_none_is_refused_even_where_it_is_not_read(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        report["not_read"] = float("nan")

    with pytest.raises(ReportError, match="NaN is no number"):
        read_report(changed(change))


def test_a_number_past_every_bound_is_refused(raw: dict[str, Any], tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(raw).replace('"range": [-5, 5]', '"range": [-5, 1e999]'), "utf-8")
    with pytest.raises(ReportError, match="assumed_numbers"):
        read_report(path)


def test_a_file_past_the_bound_is_refused_by_its_size(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    with path.open("wb") as out:
        out.truncate(MOST_BYTES + 1)
    with pytest.raises(ReportError, match="64 MiB"):
        read_report(path)


# --- the page ---------------------------------------------------------------------------------


def _never_start(report: dict[str, Any]) -> None:
    for run in report["runs"]:
        if run["firmware"] == "delivered":
            run["measured"]["let_go_after_power_on"] = None
            run["measured"]["motors_first_acted_after_power_on"] = None
            run["measured"]["outcome"]["value"] = "not decided"


def test_a_program_whose_motors_never_came_on_is_told_so_first(
    changed: Callable[[Change], Path],
) -> None:
    found = _seen(path=changed(_never_start))
    assert _program(found, "delivered").motors_never_came_on
    assert not _program(found, "corrected").motors_never_came_on
    delivered = page(found).split('<section class="program">')[1]
    first = delivered.index("<p")
    assert delivered[first:].startswith('<p class="loud">The motors never came on in any run')


def test_a_program_whose_motors_ran_in_one_way_is_not_told_as_never_running_them(
    changed: Callable[[Change], Path],
) -> None:
    def change(report: dict[str, Any]) -> None:
        _never_start(report)
        last = _run(report, "delivered", "laid forward", -1)["measured"]
        last["motors_first_acted_after_power_on"] = {"value": 0.2, "unit": "s"}

    assert not _program(_seen(path=changed(change)), "delivered").motors_never_came_on


def test_the_page_starts_with_what_it_is_not_and_says_what_was_supposed() -> None:
    told = page(_seen(MOUNTED))
    label = "Simulated. This is what the runs showed, not whether the design meets its brief."
    supposed = "<p>If imu.mounting is x forward, z up: 4 of the 16 ways are counted."
    assert label in told
    assert supposed in told
    assert 0 < told.index(label) < told.index(supposed) < told.index('<section class="program">')
    assert "the drawing says so" in told
    assert told.index("Not simulated</h2>") < told.index("Not covered</h2>")
    assert "The command comes over the USB cable" in told
    assert "a brown-out" in told


def test_the_page_says_that_the_usual_motors_are_free_of_friction_only_where_they_are(
    changed: Callable[[Change], Path],
) -> None:
    says = "take the motors as free of friction, which no real motor is"
    assert says in page(_seen())

    def with_friction(report: dict[str, Any]) -> None:
        for number in report["assumed_numbers"]:
            if number["what"] == "motor.friction_torque":
                number["value"] = 0.02

    def without_the_number(report: dict[str, Any]) -> None:
        report["sweeps"].update(alone=[], drawn=[])
        report["assumed_numbers"] = [
            n for n in report["assumed_numbers"] if n["what"] != "motor.friction_torque"
        ]

    assert "free of friction" not in page(_seen(path=changed(with_friction)))
    assert "free of friction" not in page(_seen(path=changed(without_the_number)))


def test_text_from_the_report_or_the_command_is_shown_as_text(
    changed: Callable[[Change], Path],
) -> None:
    bad = "<script>x</script>"
    # What the reader takes as fixed words. Every other text is free, names and units too.
    fixed = {"robot_simulation_report", "simulated", "stood", "fell", "not decided", "on", "off"}

    def soil(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key + bad if re.search(r"[. ]|_ahead|^delivered$|^corrected$", key) else key: soil(
                    one
                )
                for key, one in value.items()
            }
        if isinstance(value, list):
            return [soil(one) for one in value]
        return value + bad if isinstance(value, str) and value not in fixed else value

    def change(report: dict[str, Any]) -> None:
        soiled = soil(report)
        report.clear()
        report.update(soiled)

    supposed = {f"{fact}{bad}": f"{option}{bad}" for fact, option in MOUNTED.items()}
    told = page(overview(read_report(changed(change)), supposed, bad))
    assert f"corrected{html.escape(bad)}" in told
    assert f"weight_ahead{html.escape(bad)}" in told
    assert "made-up balancing robot&lt;script&gt;" in told
    assert "<script" not in told


def test_the_page_loads_nothing_and_runs_nothing() -> None:
    assert not re.search(
        r"<script|<link|<img|<iframe|https?:|url\(|@import|\son\w+=", page(_seen())
    )


def _own_words(module: Any) -> list[str]:
    """Every fixed string of a module that is no docstring."""
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    notes = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in notes
    ]


def test_the_words_of_the_code_itself_give_no_verdict() -> None:
    own = [*_own_words(overview_module), *_own_words(page_module)]
    assert any("not whether the design meets its brief" in text for text in own)
    verdict = re.compile(r"\b(met|pass\w*|works?|verified|proven|safe|ok)\b", re.IGNORECASE)
    assert [text for text in own if verdict.search(text)] == []


# --- the command ------------------------------------------------------------------------------


def test_the_command_writes_both_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "new" / "out"
    given = ["--report", str(FIXTURE), "--out", str(out)]
    assert main([*given, "--suppose", "imu.mounting=x forward, z up", "--because", "a <b>"]) == 0
    assert capsys.readouterr().err == ""
    written = json.loads((out / "overview.json").read_text(encoding="utf-8"))
    assert written["format"] == "physgate.robotcheck_overview/1"
    assert written["label"] == "simulated"
    assert written["supposed"] == MOUNTED
    assert written["because"] == "a <b>"
    assert re.fullmatch("[0-9a-f]{64}", written["report_sha256"])
    delivered = written["programs"][0]
    assert delivered["scenarios"][0]["counts"] == {"fell": 4}
    assert delivered["scenarios"][0]["wants"] == {
        "outcome": "stood",
        "because": "made-up brief: it balances, also after a push",
    }
    assert [one["name"] for one in written["not_simulated"]] == [
        "drive and turn",
        "stop at an obstacle",
    ]
    assert str(tmp_path) not in (out / "overview.json").read_text(encoding="utf-8")
    assert "a &lt;b&gt;" in (out / "overview.html").read_text(encoding="utf-8")


BECAUSE = ["--because", "the drawing says so"]


@pytest.mark.parametrize(
    ("more", "says"),
    [
        (["--suppose", "colour=red", *BECAUSE], "imu.mounting"),
        (["--suppose", "imu.mounting=sideways", *BECAUSE], "x back, z down"),
        (["--suppose", "imu.mounting", *BECAUSE], "FACT=OPTION"),
        (["--suppose", "imu.mounting=x forward, z up"], "--because"),
        (["--suppose", "imu.mounting=x forward, z up", "--because", " "], "--because"),
        (["--suppose", "imu.mounting=x forward, z up", "--because", "\udcff"], "text"),
        (BECAUSE, "--suppose"),
        (
            [
                "--suppose=motor.red_positive_turns=clockwise",
                "--suppose=motor.red_positive_turns=counterclockwise",
                *BECAUSE,
            ],
            "twice",
        ),
        (["--given", "imu.mounting=x forward, z up", *BECAUSE], "--given"),
    ],
)
def test_the_command_refuses_in_one_line_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], more: list[str], says: str
) -> None:
    out = tmp_path / "out"
    assert main(["--report", str(FIXTURE), "--out", str(out), *more]) == 2
    told = capsys.readouterr()
    assert told.out == ""
    assert told.err.count("\n") == 1
    assert says in told.err
    assert not out.exists()


def test_the_command_does_not_blame_an_option_that_was_not_given_for_the_report_s_text(
    changed: Callable[[Change], Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def change(report: dict[str, Any]) -> None:
        report["robot"] = "\ud800"

    out = tmp_path / "out"
    assert main(["--report", str(changed(change)), "--out", str(out)]) == 2
    told = capsys.readouterr().err
    assert told == "refused: the report or the command holds what is no text\n"
    assert not out.exists()


@pytest.mark.parametrize("name", ["overview.json", "overview.html"])
def test_the_command_never_writes_over_what_is_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    (tmp_path / name).write_text("mine", encoding="utf-8")
    assert main(["--report", str(FIXTURE), "--out", str(tmp_path)]) == 2
    assert name in capsys.readouterr().err
    assert [path.name for path in tmp_path.iterdir()] == [name]
    assert (tmp_path / name).read_text(encoding="utf-8") == "mine"


def test_the_command_writes_through_no_link_and_leaves_no_half(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "overview.html").symlink_to(tmp_path / "elsewhere")
    assert main(["--report", str(FIXTURE), "--out", str(out)]) == 2
    assert not (tmp_path / "elsewhere").exists()
    assert [path.name for path in out.iterdir()] == ["overview.html"]


def test_the_command_refuses_a_report_that_is_not_there_and_a_folder_it_cannot_make(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--report", str(tmp_path / "none.json"), "--out", str(tmp_path / "out")]) == 2
    (tmp_path / "file").write_text("", encoding="utf-8")
    assert main(["--report", str(FIXTURE), "--out", str(tmp_path / "file")]) == 2
    assert capsys.readouterr().err.count("\n") == 2
    assert [path.name for path in tmp_path.iterdir()] == ["file"]


def test_the_report_type_reads_the_whole_fixture() -> None:
    found = read_report(FIXTURE)
    assert isinstance(found, Report)
    assert (len(found.runs), len(found.sweeps.alone), len(found.sweeps.drawn)) == (96, 85, 40)
