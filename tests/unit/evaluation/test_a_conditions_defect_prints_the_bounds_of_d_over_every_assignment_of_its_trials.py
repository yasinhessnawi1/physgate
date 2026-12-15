"""R-ROLE-01's conditions defect: the affected trials by rule, and D's bounds over their outcomes.

Read from a cell's launch ledger and gathered records on invented tasks: a call of either arm
beside a fixed window, the deferred raw round, a person's act on one trial and the launch's own
budget line each make trials affected; each place is the registered order's (task, trial) and is
held to its sheet; D and Q1's readings are taken over every pass or fail of the affected trials,
the verdict as computed is the per-role report's own figure, and the last line says which trials
were excluded and run once more.
"""

from __future__ import annotations

import ast
import json
import random
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
FILLS = REPO / "experiments" / "R-ROLE-01" / "fills"
SCRIPTS = REPO / "scripts" / "experiment" / "r_role_01"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import conditions  # noqa: E402

from physgate.evaluation import harness_round, harness_round_reruns  # noqa: E402
from physgate.evaluation.per_role import report  # noqa: E402
from physgate.evaluation.tiers.task import id_digest  # noqa: E402

SUITE = "control_held_out"
TASKS = [f"control.held.{i}" for i in range(8)]
WINDOW = "test_job_beside_the_cell"
#: The window is 20:48:18Z to 21:22:17Z on 11.12.2026.
INSIDE = ("2026-12-11T21:00:00+00:00", "2026-12-11T21:10:00+00:00")
OUTSIDE = ("2026-12-11T19:00:00+00:00", "2026-12-11T19:30:00+00:00")

#: The windows and the act as the script fixes them; every row but the ones on them reads the
#: first window alone and no act.
REAL_WINDOWS = conditions.WINDOWS
REAL_ACTS = conditions.ACTS
ACT = "session_record_moved_by_the_owner"
#: The time rule's second application, as the launch writes it.
RULE_TWO = {"m_h": 1.0, "m_r": 0.1, "l_1": 50.0, "plan": "both"}

Outcome = Callable[[int, str, int], str]


@pytest.fixture(autouse=True)
def _the_first_window_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conditions, "WINDOWS", REAL_WINDOWS[:1])
    monkeypatch.setattr(conditions, "ACTS", ())


def _only(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """The one registered window of this name, alone."""
    monkeypatch.setattr(conditions, "WINDOWS", tuple(w for w in REAL_WINDOWS if w.name == name))


def _order(tasks: list[str], trials: int) -> list[tuple[str, int]]:
    """The registered rule written out: (digest, trial) pairs sorted, shuffled once by 1124."""
    task_of = {id_digest(task): task for task in tasks}
    pairs = sorted((digest, trial) for digest in task_of for trial in range(trials))
    random.Random("1124:order:control_held_out").shuffle(pairs)
    return [(task_of[digest], trial) for digest, trial in pairs]


def _cell(
    tmp_path: Path, *, tasks: int = 8, trials: int = 3, at_cell_end: tuple[int, ...] = ()
) -> list[dict[str, Any]]:
    """Every place assembled, each with its sheet written, as the launch leaves a cell."""
    ledger: list[dict[str, Any]] = []
    for place, (_task, trial) in enumerate(_order(TASKS[:tasks], trials)):
        sheet = tmp_path / f"{place:04d}.trial.json"
        held = {"index": place, "trial": trial, "suite": SUITE, "rerun_of": None}
        sheet.write_text(json.dumps(held))
        ledger.append(
            {
                "kind": "assembled",
                "place": place,
                "arm": "harness",
                "sheet": str(sheet),
                "raw_pair": "at_cell_end" if place in at_cell_end else "now",
            }
        )
    return ledger


def _call(what: str, place: int, span: tuple[str, str]) -> dict[str, Any]:
    start, end = span
    return {"kind": "call", "what": what, "place": place, "start": start, "end": end, "exit": 0}


def _record(task: str, arm: str, trial: int, outcome: str) -> dict[str, Any]:
    record: dict[str, Any] = {
        "suite": SUITE,
        "task": task,
        "arm": arm,
        "trial": trial,
        "outcome": outcome,
        "cost": {"tokens": 1, "usd": "0.01", "basis": "list_price_estimate", "lower_bound": False},
        "wall_clock_s": 1.0,
        "control": {"no_gain_crossover": False},
    }
    if arm == "harness":
        record["gate"] = {"checks_run": 7, "artefacts_caught": 0, "caught_after_reviewer_passed": 0}
        record["review"] = {"reviews": 1, "failed": 0, "blocked": 0}
    return record


def _all_pass(_i: int, _arm: str, _trial: int) -> str:
    return "pass"


def _gathered(tasks: int = 8, trials: int = 3, outcome: Outcome = _all_pass) -> list[str]:
    return [
        json.dumps(_record(task, arm, trial, outcome(i, arm, trial)))
        for i, task in enumerate(TASKS[:tasks])
        for arm in ("harness", "raw")
        for trial in range(trials)
    ]


def _run(
    ledger: list[dict[str, Any]], gathered: list[str], *, tasks: int = 8, trials: int = 3
) -> str:
    return conditions.conditions(
        (json.dumps(line) for line in ledger), gathered, suite=SUITE, tasks=tasks, trials=trials
    )


def _refused(ledger: list[dict[str, Any]], gathered: list[str]) -> str:
    """The refusal's slug, or what came instead of it, so a row on it fails by its assertion."""
    try:
        _run(ledger, gathered)
    except conditions.ConditionsError as exc:
        return exc.slug
    except Exception as exc:
        return f"an error, not a refusal: {exc!r}"
    return "nothing was refused"


def _answered(argv: Sequence[str], capsys: pytest.CaptureFixture[str]) -> str:
    """The slug of the command's one refusal line, or what came instead of it."""
    try:
        status = conditions.main(argv)
    except Exception as exc:
        return f"an error, not a refusal: {exc!r}"
    printed = capsys.readouterr().out
    if status != 1 or len(printed.splitlines()) != 1:
        return "nothing was refused"
    return str(json.loads(printed)["refused_because"])


def test_a_harness_call_beside_the_window_makes_its_place_s_harness_trial_affected(
    tmp_path: Path,
) -> None:
    ledger = _cell(tmp_path) + [_call("harness", 5, INSIDE), _call("harness", 6, OUTSIDE)]
    text = _run(ledger, _gathered())
    assert f"- Affected trials (j = 1): place 5 (harness; {WINDOW})." in text
    # Every trial passes in both arms: every d is 0, every draw's mean is 0.
    assert "- As computed: D +0.0 points [+0.0, +0.0]; Q1: not resolved." in text
    # One harness pass fewer in 24: D = -1/24 = -4.17 points. The flipped task's d is -1/3 and
    # the rest 0, so no draw's mean is above 0 (upper end +0.0) and the lower end is below 0.
    assert (
        "- Over the 2 pass or fail assignments of the affected trials: "
        "D from -4.2 to +0.0 points; Q1 readings: not resolved." in text
    )
    assert text.startswith("# R-ROLE-01 conditions defect: control_held_out\n")
    assert text.endswith(
        "\n- The verdict stands as computed (R3). No trial was excluded and run once more.\n"
    )
    assert f"- Deviation `{WINDOW}`: a test job ran on the laptop beside the held-out cell" in text


@pytest.mark.parametrize("what", ["raw", "raw_once_more"])
def test_a_raw_call_beside_the_window_makes_its_place_s_raw_trial_affected(
    tmp_path: Path, what: str
) -> None:
    ledger = _cell(tmp_path) + [_call(what, 5, INSIDE)]
    text = _run(ledger, _gathered())
    assert f"- Affected trials (j = 1): place 5 (raw; {WINDOW})." in text
    # One raw pass fewer in 24: D = +1/24.
    assert "D from +0.0 to +4.2 points; Q1 readings: not resolved." in text


def test_both_arms_of_one_place_give_four_assignments(tmp_path: Path) -> None:
    ledger = _cell(tmp_path) + [_call("raw", 5, INSIDE), _call("harness", 5, INSIDE)]
    text = _run(ledger, _gathered())
    assert f"(j = 2): place 5 (harness; {WINDOW}), place 5 (raw; {WINDOW})." in text
    # Both pass or both fail: d 0; one of the two fails: d -1/3 or +1/3 on one task.
    assert (
        "- Over the 4 pass or fail assignments of the affected trials: "
        "D from -4.2 to +4.2 points; Q1 readings: not resolved." in text
    )


def test_a_call_that_only_touches_the_window_is_not_beside_it(tmp_path: Path) -> None:
    ends_at_start = ("2026-12-11T20:00:00+00:00", "2026-12-11T20:48:18+00:00")
    text = _run(_cell(tmp_path) + [_call("harness", 3, ends_at_start)], _gathered())
    assert "- Affected trials (j = 0): none." in text
    assert "- As computed: D +0.0 points [+0.0, +0.0]; Q1: not resolved." in text
    assert (
        "- Over the 1 pass or fail assignments of the affected trials: "
        "D from +0.0 to +0.0 points; Q1 readings: not resolved." in text
    )
    # One second inside the window is beside it.
    one_second_in = ("2026-12-11T20:00:00+00:00", "2026-12-11T20:48:19+00:00")
    text = _run(_cell(tmp_path) + [_call("harness", 3, one_second_in)], _gathered())
    assert f"- Affected trials (j = 1): place 3 (harness; {WINDOW})." in text
    # A call that begins exactly when the window ends, the call before it ending then too.
    until_end = ("2026-12-11T21:00:00+00:00", "2026-12-11T21:22:17+00:00")
    from_end = ("2026-12-11T21:22:17+00:00", "2026-12-11T22:00:00+00:00")
    ledger = _cell(tmp_path) + [_call("harness", 3, until_end), _call("raw", 3, from_end)]
    assert f"- Affected trials (j = 1): place 3 (harness; {WINDOW})." in _run(ledger, _gathered())


def test_the_time_before_a_call_counts_with_it(tmp_path: Path) -> None:
    # A call cut off leaves no line: the place's call is written only once it is made again,
    # so the time since the call written before it is the later call's.
    before = ("2026-12-11T20:00:00+00:00", "2026-12-11T20:30:00+00:00")
    after = ("2026-12-11T21:30:00+00:00", "2026-12-11T22:00:00+00:00")
    ledger = _cell(tmp_path) + [_call("harness", 3, before), _call("harness", 4, after)]
    assert f"- Affected trials (j = 1): place 4 (harness; {WINDOW})." in _run(ledger, _gathered())
    # The first trial call of a ledger has no beginning.
    text = _run(_cell(tmp_path) + [_call("raw", 4, after)], _gathered())
    assert f"- Affected trials (j = 1): place 4 (raw; {WINDOW})." in text
    # A call written after a later one keeps its own start.
    ledger = _cell(tmp_path) + [_call("harness", 3, after), _call("harness", 4, before)]
    assert f"- Affected trials (j = 1): place 3 (harness; {WINDOW})." in _run(ledger, _gathered())


def test_the_windows_are_the_ones_fixed_before_the_cell_s_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conditions, "WINDOWS", REAL_WINDOWS)
    assert [(w.name, w.start, w.end) for w in REAL_WINDOWS] == [
        ("test_job_beside_the_cell", "2026-12-11T20:48:18Z", "2026-12-11T21:22:17Z"),
        ("environment_sync_beside_the_cell", "2026-12-11T21:44:49Z", "2026-12-11T21:47:00Z"),
        ("other_test_jobs_beside_the_cell", "2026-12-11T20:59:15Z", "2026-12-11T21:50:15Z"),
        ("machine_down_during_the_cell", "2026-12-11T23:14:54Z", "2026-12-12T19:23:51Z"),
        ("another_projects_jobs_beside_the_cell", "2026-12-11T21:18:53Z", "2026-12-11T23:29:09Z"),
        ("builds_after_the_restart", "2026-12-12T19:24:04Z", "2026-12-12T19:26:55Z"),
    ]
    assert all(window.suite == SUITE for window in REAL_WINDOWS)
    # The first call ends with the first window and lies in the third from 20:59:15Z and in the
    # fifth from 21:18:53Z; the second begins where the first ended, after the first window, and
    # ends before the second.
    first = ("2026-12-11T20:50:00+00:00", "2026-12-11T21:22:17+00:00")
    second = ("2026-12-11T21:25:00+00:00", "2026-12-11T21:40:00+00:00")
    ledger = _cell(tmp_path) + [_call("harness", 2, first), _call("raw", 2, second)]
    text = _run(ledger, _gathered())
    assert (
        "- Affected trials (j = 2): "
        "place 2 (harness; test_job_beside_the_cell, other_test_jobs_beside_the_cell, "
        "another_projects_jobs_beside_the_cell), "
        "place 2 (raw; other_test_jobs_beside_the_cell, another_projects_jobs_beside_the_cell)."
        in text
    )
    assert text.count("- Deviation `") == 6
    # A call from 21:40Z to 21:46Z lies in the second window, the third and the fifth.
    third = ("2026-12-11T21:40:00+00:00", "2026-12-11T21:46:00+00:00")
    text = _run([*ledger, _call("harness", 3, third)], _gathered())
    assert (
        "place 3 (harness; environment_sync_beside_the_cell, other_test_jobs_beside_the_cell, "
        "another_projects_jobs_beside_the_cell)." in text
    )
    # A call cut off when the machine went down leaves no line; the next start's call begins
    # where the call before it ended (21:46Z here) and so lies in the fourth window, and in the
    # three that were still open then.
    fourth = ("2026-12-12T01:25:10+00:00", "2026-12-12T01:25:50+00:00")
    text = _run([*ledger, _call("harness", 3, third), _call("harness", 4, fourth)], _gathered())
    assert (
        "place 4 (harness; environment_sync_beside_the_cell, other_test_jobs_beside_the_cell, "
        "machine_down_during_the_cell, another_projects_jobs_beside_the_cell)." in text
    )


def test_the_machine_down_window_ends_where_the_launch_really_started_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "machine_down_during_the_cell")
    # The second call begins exactly where the window ends: it is not beside it.
    until = ("2026-12-12T19:00:00+00:00", "2026-12-12T19:23:51+00:00")
    after = ("2026-12-12T19:23:51+00:00", "2026-12-12T21:00:00+00:00")
    text = _run(
        _cell(tmp_path) + [_call("harness", 4, until), _call("harness", 5, after)], _gathered()
    )
    named = "harness; machine_down_during_the_cell"
    assert f"- Affected trials (j = 1): place 4 ({named})." in text
    # One second earlier it is, long after the start that was refused at 01:25:02Z.
    until = ("2026-12-12T19:00:00+00:00", "2026-12-12T19:23:50+00:00")
    after = ("2026-12-12T19:23:50+00:00", "2026-12-12T21:00:00+00:00")
    text = _run(
        _cell(tmp_path) + [_call("harness", 4, until), _call("harness", 5, after)], _gathered()
    )
    assert f"- Affected trials (j = 2): place 4 ({named}), place 5 ({named})." in text
    assert "a start of the launch at 01:25:02Z was refused at the killed run;" in text
    assert "the launch started again at 19:23:51Z" in text
    assert "started again at 01:25:02Z" not in text


def test_a_call_is_beside_the_builds_after_the_restart_only_once_it_spans_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _only(monkeypatch, "builds_after_the_restart")
    # The first call ends exactly when the window begins; the second spans the window.
    until = ("2026-12-12T19:23:55+00:00", "2026-12-12T19:24:04+00:00")
    spans = ("2026-12-12T19:24:04+00:00", "2026-12-12T21:00:00+00:00")
    ledger = _cell(tmp_path) + [_call("harness", 4, until)]
    assert "- Affected trials (j = 0): none." in _run(ledger, _gathered())
    text = _run([*ledger, _call("harness", 5, spans)], _gathered())
    assert "- Affected trials (j = 1): place 5 (harness; builds_after_the_restart)." in text


def test_the_windows_are_the_public_record_s_and_no_others() -> None:
    record = json.loads((FILLS / "12.12.2026-conditions-windows.json").read_text())
    public = sorted((w["name"], w["start"], w["end"]) for w in record["windows"])
    mine = sorted((w.name, w.start, w.end) for w in REAL_WINDOWS)
    # Each list holds every window of the other, once.
    assert mine == public


def test_the_windows_leave_no_gap_until_the_launch_started_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every time is written in one form, so their order as text is their order in time.
    reached = "2026-12-11T20:48:18Z"
    spans = sorted((w.start, w.end) for w in REAL_WINDOWS if w.start.startswith("2026-12-11"))
    assert spans[0][0] == reached
    for start, end in spans:
        assert start <= reached
        reached = max(reached, end)
    assert reached == "2026-12-12T19:23:51Z"
    # From 21:50:15Z to 23:14:54Z one window alone holds a call.
    monkeypatch.setattr(conditions, "WINDOWS", REAL_WINDOWS)
    before = ("2026-12-11T20:00:00+00:00", "2026-12-11T20:48:18+00:00")
    earlier = ("2026-12-11T20:48:18+00:00", "2026-12-11T22:00:00+00:00")
    alone = ("2026-12-11T22:00:00+00:00", "2026-12-11T22:20:00+00:00")
    calls = [_call("harness", 1, before), _call("harness", 2, earlier), _call("harness", 5, alone)]
    text = _run(_cell(tmp_path) + calls, _gathered())
    assert "place 5 (harness; another_projects_jobs_beside_the_cell)." in text
    assert "place 1 (" not in text


def test_the_owner_s_act_makes_its_harness_trial_affected_with_no_window_near_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conditions, "ACTS", REAL_ACTS)
    assert [(act.name, act.suite, act.place) for act in REAL_ACTS] == [(ACT, SUITE, 3)]
    ledger = _cell(tmp_path) + [_call("harness", 3, OUTSIDE), _call("raw", 3, OUTSIDE)]
    text = _run(ledger, _gathered())
    assert f"- Affected trials (j = 1): place 3 (harness; {ACT})." in text
    assert "D from -4.2 to +0.0 points" in text
    said = [line for line in text.splitlines() if line.startswith(f"- Deviation `{ACT}`: ")]
    assert len(said) == 1 and said[0].endswith(" (place 3, harness).")
    assert "a fresh draw that R7's rule for a killed run would not have given" in said[0]
    # Beside a window too, the trial is listed once with both names.
    text = _run(_cell(tmp_path) + [_call("harness", 3, INSIDE)], _gathered())
    assert f"- Affected trials (j = 1): place 3 (harness; {WINDOW}, {ACT})." in text


def _visible_cell_s_text(tmp_path: Path) -> str:
    """What is printed for a cell of another suite, its first call inside the first window."""
    suite = "control_visible"
    order = conditions.registered_places(sorted(TASKS, key=id_digest), suite=suite, trials=2)
    ledger: list[dict[str, Any]] = []
    for place, (_task, trial) in enumerate(order):
        sheet = tmp_path / f"v{place:04d}.trial.json"
        held = {"index": place, "trial": trial, "suite": suite, "rerun_of": None}
        sheet.write_text(json.dumps(held))
        ledger.append(
            {
                "kind": "assembled",
                "place": place,
                "arm": "harness",
                "sheet": str(sheet),
                "raw_pair": "now",
            }
        )
    ledger.append(_call("harness", 0, INSIDE))
    gathered = [
        json.dumps({**_record(task, arm, trial, "pass"), "suite": suite})
        for task in TASKS
        for arm in ("harness", "raw")
        for trial in range(2)
    ]
    return conditions.conditions(
        (json.dumps(line) for line in ledger), gathered, suite=suite, tasks=8, trials=2
    )


def test_a_window_is_its_own_cell_s_alone(tmp_path: Path) -> None:
    # The windows lie beside the held-out cell. A cell of another suite, run later, has no
    # trial beside them, its first call included.
    text = _visible_cell_s_text(tmp_path)
    assert "- Deviation `" not in text
    assert "- Affected trials (j = 0): none." in text


def test_the_owner_s_act_is_its_own_cell_s_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conditions, "ACTS", REAL_ACTS)
    text = _visible_cell_s_text(tmp_path)
    assert ACT not in text
    assert "- Affected trials (j = 0): none." in text


def test_the_last_line_says_which_trials_were_run_once_more(tmp_path: Path) -> None:
    stands = "\n- The verdict stands as computed (R3). "
    calls = [_call("harness", 3, OUTSIDE), _call("raw", 3, OUTSIDE)]
    text = _run(_cell(tmp_path) + calls, _gathered())
    assert text.endswith(f"{stands}No trial was excluded and run once more.\n")
    # A harness trial's sheet names the draw it replaced: only the exclusion's field is printed.
    ledger = _cell(tmp_path) + calls
    sheet = Path(ledger[3]["sheet"])
    replaced = {
        "attempt": 0,
        "run_id": "an-id-never-printed",
        "run_dir": "/a-place-never-printed/0003-0",
        "field": "session",
        "reason": "session: a-reason-never-printed",
    }
    sheet.write_text(json.dumps({**json.loads(sheet.read_text()), "rerun_of": replaced}))
    text = _run(ledger, _gathered())
    one = "Excluded and run once more: place 3 (harness; field `session`)"
    assert text.endswith(f"{stands}{one}.\n")
    assert "never-printed" not in text
    # It changes no figure and makes no trial affected.
    assert "- Affected trials (j = 0): none." in text
    # A raw trial run once more is a call of the launch, which holds no field.
    raw = "place 5 (raw; its field is not on the launch's ledger)"
    text = _run([*ledger, _call("raw_once_more", 5, OUTSIDE)], _gathered())
    assert text.endswith(f"{stands}{one}, {raw}.\n")
    deferred = "the deferred raw round's excluded trials (not named on the launch's ledger)"
    text = _run([*ledger, _call("raw_once_more", -1, OUTSIDE)], _gathered())
    assert text.endswith(f"{stands}{one}, {deferred}.\n")


def test_the_fields_of_a_re_run_are_the_round_s_own() -> None:
    assert conditions.RERUN_FIELDS == harness_round_reruns.HARNESS_UNTRUSTED


def test_the_deferred_round_beside_the_window_makes_each_raw_trial_it_ran_affected(
    tmp_path: Path,
) -> None:
    ledger = _cell(tmp_path, at_cell_end=(2, 6)) + [_call("raw", -1, INSIDE)]
    text = _run(ledger, _gathered())
    assert f"- Affected trials (j = 2): place 2 (raw; {WINDOW}), place 6 (raw; {WINDOW})." in text
    # Both raw trials fail: two raw passes fewer in 24, on one task or two, D = +2/24 = +8.3.
    assert "D from +0.0 to +8.3 points" in text
    # The deferred round outside the window makes nothing affected.
    ledger = _cell(tmp_path, at_cell_end=(2, 6)) + [_call("raw", -1, OUTSIDE)]
    assert "- Affected trials (j = 0): none." in _run(ledger, _gathered())


def test_the_launch_s_own_budget_line_makes_its_harness_trial_affected(tmp_path: Path) -> None:
    ledger = _cell(tmp_path) + [{"kind": "conditions_defect", "place": 4, "budget": 2, "b": 3}]
    text = _run(ledger, _gathered())
    assert "- Deviation `budget`: the run's opening line names budget 2, not 3." in text
    assert "- Affected trials (j = 1): place 4 (harness; budget)." in text
    assert "D from -4.2 to +0.0 points" in text


def test_a_budget_the_launch_could_not_read_is_said_so(tmp_path: Path) -> None:
    line = {"kind": "conditions_defect", "place": 4, "budget": None, "b": 3}
    text = _run([*_cell(tmp_path), line], _gathered())
    said = "the run's opening line does not read, so its budget is not known"
    assert f"- Deviation `budget`: {said}.\n" in text
    assert "None" not in text
    assert "- Affected trials (j = 1): place 4 (harness; budget)." in text


@pytest.mark.parametrize(("arm", "d"), [("harness", "-4.2"), ("raw", "+4.2")])
def test_an_unscored_record_is_not_a_pass_and_is_named(tmp_path: Path, arm: str, d: str) -> None:
    def outcome(i: int, of: str, trial: int) -> str:
        return "unscored" if (i, of, trial) == (2, arm, 1) else "pass"

    text = _run(_cell(tmp_path), _gathered(outcome=outcome))
    # One pass fewer in 24 on that arm, every other trial passing: D = -1/24 or +1/24.
    assert f"- As computed: D {d} points [" in text
    place = _order(TASKS, 3).index((TASKS[2], 1))
    said = "- Counted records that are neither pass nor fail, read as not a pass: "
    assert f"\n{said}place {place} ({arm}; unscored).\n" in text
    assert "- Affected trials (j = 0): none." in text


def test_a_cell_of_passes_and_fails_has_no_line_on_other_records(tmp_path: Path) -> None:
    def outcome(_i: int, arm: str, _trial: int) -> str:
        return "pass" if arm == "harness" else "fail"

    assert "neither pass nor fail" not in _run(_cell(tmp_path), _gathered(outcome=outcome))


def test_two_records_that_are_neither_are_named_by_place_then_arm(tmp_path: Path) -> None:
    order = _order(TASKS, 3)
    named = {(*order[7], "harness"), (*order[7], "raw"), (*order[2], "raw")}

    def outcome(i: int, arm: str, trial: int) -> str:
        return "unscored" if (TASKS[i], trial, arm) in named else "fail"

    text = _run(_cell(tmp_path), _gathered(outcome=outcome))
    said = "place 2 (raw; unscored), place 7 (harness; unscored), place 7 (raw; unscored)."
    assert f"read as not a pass: {said}\n" in text


def test_a_budget_line_written_twice_is_said_once(tmp_path: Path) -> None:
    line = {"kind": "conditions_defect", "place": 4, "budget": 2, "b": 3}
    text = _run(_cell(tmp_path) + [line, dict(line)], _gathered())
    assert text.count("- Deviation `budget`") == 1
    assert "- Affected trials (j = 1): place 4 (harness; budget)." in text


def test_a_trial_in_two_deviations_is_listed_once_with_both_names(tmp_path: Path) -> None:
    ledger = _cell(tmp_path) + [
        _call("harness", 4, INSIDE),
        _call("harness", 4, INSIDE),
        {"kind": "conditions_defect", "place": 4, "budget": 2, "b": 3},
    ]
    text = _run(ledger, _gathered())
    assert f"- Affected trials (j = 1): place 4 (harness; {WINDOW}, budget)." in text
    assert "- Over the 2 pass or fail assignments" in text


def test_a_place_is_the_registered_order_s_task_and_trial() -> None:
    tasks = sorted(TASKS, key=id_digest)
    mine = conditions.registered_places(tasks, suite=SUITE, trials=3)
    assert mine == _order(TASKS, 3)
    assert sorted(mine) == sorted((task, trial) for task in TASKS for trial in range(3))
    # The round driver's own order, given the few fields it reads.
    inputs: Any = SimpleNamespace(
        tiers=("held_out",),
        tasks=None,
        trials=3,
        order_seed=1124,
        role="control",
        seed_base=1,
        ablation=None,
        part=None,
    )
    found: Any = SimpleNamespace(
        tasks={"held_out": {f"brief-{task}": SimpleNamespace(id=task) for task in TASKS}}
    )
    planned = harness_round._registered_order(inputs, found, frozenset())
    assert [p.index for p in planned] == list(range(len(mine)))
    assert [(p.brief_sha256.removeprefix("brief-"), p.trial) for p in planned] == mine


@pytest.mark.parametrize("span", [INSIDE, OUTSIDE], ids=["affected", "not_affected"])
@pytest.mark.parametrize("field", ["index", "trial", "suite", "no_rerun", "rerun_field", "gone"])
def test_a_place_whose_sheet_differs_is_refused(
    tmp_path: Path, field: str, span: tuple[str, str]
) -> None:
    ledger = _cell(tmp_path) + [_call("harness", 5, span)]
    sheet = Path(ledger[5]["sheet"])
    held = json.loads(sheet.read_text())
    if field == "index":
        held["index"] = 6
    elif field == "trial":
        held["trial"] = (held["trial"] + 1) % 3
    elif field == "suite":
        held["suite"] = "control_visible"
    elif field == "no_rerun":
        # A sheet that does not say whether its trial was run once more is not read as "no".
        del held["rerun_of"]
    elif field == "rerun_field":
        # The round runs no trial once more for this field.
        held["rerun_of"] = {"field": "canary"}
    sheet.write_text(json.dumps(held))
    if field == "gone":
        sheet.unlink()
    assert _refused(ledger, _gathered()) == "sheet"


def test_a_place_never_assembled_is_refused(tmp_path: Path) -> None:
    ledger = [x for x in _cell(tmp_path) if x["place"] != 5] + [_call("harness", 5, INSIDE)]
    assert _refused(ledger, _gathered()) == "ledger"
    # So is a ledger with no place at all: an empty cell is never read as nothing affected.
    assert _refused([], _gathered()) == "ledger"


def test_a_cell_with_an_ablation_arm_is_refused(tmp_path: Path) -> None:
    ledger = _cell(tmp_path)
    ledger.append({**ledger[0], "arm": "ablation"})
    assert _refused(ledger, _gathered()) == "ablation_place"
    dropped = [*_cell(tmp_path), {"kind": "dropped", "why": "time", "by": "launch_script"}]
    assert _refused(dropped, _gathered()) == "ablation_place"
    skipped = [*_cell(tmp_path), {"kind": "skipped", "place": 3}]
    assert _refused(skipped, _gathered()) == "ablation_place"


def test_a_ledger_that_does_not_read_is_refused(tmp_path: Path) -> None:
    naive = ("2026-12-11T21:00:00", "2026-12-11T21:10:00")
    assert _refused(_cell(tmp_path) + [_call("harness", 5, naive)], _gathered()) == "ledger"
    assert _refused(_cell(tmp_path) + [_call("harness", 99, INSIDE)], _gathered()) == "ledger"
    with pytest.raises(conditions.ConditionsError) as caught:
        conditions.conditions(["{"], _gathered(), suite=SUITE, tasks=8, trials=3)
    assert caught.value.slug == "ledger"


@pytest.mark.parametrize(
    "span",
    [
        # A first call's start is compared with nothing: only its own check refuses it.
        ("2026-12-11T21:00:00", "2026-12-11T21:10:00+00:00"),
        ("2026-12-11T21:00:00+00:00", "2026-12-11T21:10:00"),
    ],
    ids=["start", "end"],
)
def test_a_time_without_its_zone_is_refused(tmp_path: Path, span: tuple[str, str]) -> None:
    assert _refused(_cell(tmp_path) + [_call("harness", 5, span)], _gathered()) == "ledger"


@pytest.mark.parametrize("place", [24, -1, float("inf")])
def test_a_place_outside_the_order_is_refused(tmp_path: Path, place: float) -> None:
    # 8 tasks of 3 trials: the places are 0 to 23.
    line = {"kind": "conditions_defect", "place": place, "budget": 2, "b": 3}
    assert _refused([*_cell(tmp_path), line], _gathered()) == "ledger"


def test_a_harness_call_with_a_negative_place_is_refused(tmp_path: Path) -> None:
    # Outside every window, so only the call's own check sees it: the deferred round is the raw
    # arm's alone.
    assert _refused([*_cell(tmp_path), _call("harness", -1, OUTSIDE)], _gathered()) == "ledger"


def _no_verdict(because: str) -> dict[str, Any]:
    return {"kind": "no_verdict", "because": because, "stops": {"a_stop_never_printed": 1}}


#: A gathering as the launch logs it: exit 0 wrote the records, exit 1 refused them.
GATHERED = {"kind": "call", "what": "gather", "place": None, "exit": 0}
NOT_GATHERED = {**GATHERED, "exit": 1}
REPORTED = {"kind": "reported", "report": "report.md"}


@pytest.mark.parametrize(
    ("ending", "refused"),
    [
        ([NOT_GATHERED, _no_verdict("trial_excluded")], True),
        # A later start gathers again, and its own end decides.
        ([NOT_GATHERED, _no_verdict("trial_excluded"), GATHERED], False),
        ([_no_verdict("trial_excluded"), REPORTED], False),
        ([GATHERED, REPORTED, NOT_GATHERED, _no_verdict("trial_excluded")], True),
        ([_no_verdict("trial_excluded"), NOT_GATHERED, _no_verdict("raw_round_not_ended")], True),
        # A later gathering that was refused and cut off there, or an audit that gathers nothing,
        # leaves the cell as it was.
        ([_no_verdict("trial_excluded"), NOT_GATHERED], True),
        ([_no_verdict("trial_excluded"), {"kind": "no_report", "because": "audit"}], True),
        ([_no_verdict("trial_excluded"), {**GATHERED, "what": "audit"}], True),
        # A start after the report finds the records there already: that is no refusal of them.
        ([GATHERED, REPORTED, NOT_GATHERED, _no_verdict("out_exists")], False),
        ([_no_verdict("trial_excluded"), NOT_GATHERED, _no_verdict("out_exists")], False),
    ],
    ids=[
        "no_verdict",
        "gathered_later",
        "reported_later",
        "refused_later",
        "refused_twice",
        "cut_off_later",
        "no_report_later",
        "audited_later",
        "there_already",
        "refused_then_there_already",
    ],
)
def test_the_last_gathering_decides_whether_the_cell_has_a_verdict(
    tmp_path: Path, ending: list[dict[str, Any]], refused: bool
) -> None:
    wanted = "no_verdict" if refused else "nothing was refused"
    assert _refused([*_cell(tmp_path), *ending], _gathered()) == wanted


def test_a_cell_that_is_not_whole_is_refused(tmp_path: Path) -> None:
    assert _refused(_cell(tmp_path), _gathered()[:-1]) == "cell"
    assert _refused(_cell(tmp_path), [*_gathered(), _gathered()[0]]) == "cell"


def _files(tmp_path: Path) -> list[str]:
    ledger = tmp_path / "ledger.jsonl"
    lines = _cell(tmp_path) + [_call("harness", 5, INSIDE)]
    ledger.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    gathered = tmp_path / "gathered.jsonl"
    gathered.write_text("\n".join(_gathered()) + "\n")
    argv = ["--ledger", str(ledger), "--gathered", str(gathered), "--suite", SUITE]
    return [*argv, "--trials", "3"]


def test_the_held_out_bounds_print_only_once_the_second_application_is_committed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [*_files(tmp_path), "--tasks", "8"]
    assert conditions.main(argv) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["refused_because"] == "rule_two_not_committed"
    assert len(printed.splitlines()) == 1 and "Affected" not in printed
    fills = tmp_path / "fills.json"
    # Anything but the launch's own four fields is not the second application.
    not_it: list[object] = [None, 0, False, "", {}, {"plan": "both"}, {**RULE_TWO, "plan": 2}]
    # Nor are its four fields with a value the launch could not have written.
    not_it += [{**RULE_TWO, "plan": "later"}, {**RULE_TWO, "m_h": None}, {**RULE_TWO, "m_r": "0.1"}]
    not_it += [{**RULE_TWO, "l_1": True}, dict.fromkeys(RULE_TWO)]
    for held in not_it:
        fills.write_text(json.dumps({"rule_two": held}))
        assert conditions.main([*argv, "--fills", str(fills)]) == 1
        printed = capsys.readouterr().out
        assert json.loads(printed)["refused_because"] == "rule_two_not_committed"
        assert len(printed.splitlines()) == 1 and "Affected" not in printed
    fills.write_text(json.dumps({"rule_two": RULE_TWO}))
    assert conditions.main([*argv, "--fills", str(fills)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("# R-ROLE-01 conditions defect: control_held_out\n")
    assert f"place 5 (harness; {WINDOW})" in printed
    # A cell that is not whole: one refusal line, its keys sorted.
    wrong = [*_files(tmp_path), "--tasks", "7", "--fills", str(fills)]
    assert conditions.main(wrong) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["refused_because"] == "cell"
    assert printed.index('"error"') < printed.index('"refused_because"')
    assert len(printed.splitlines()) == 1


def _fill(**changed: object) -> str:
    return json.dumps({"rule_two": {**RULE_TWO, **changed}})


@pytest.mark.parametrize(
    "fill",
    [
        _fill(more=1),
        json.dumps({"rule_two": {k: v for k, v in RULE_TWO.items() if k != "l_1"}}),
        _fill(plan=["both"]),
        _fill(m_h=float("nan")),
        _fill(m_r=float("inf")),
        _fill(l_1=float("-inf")),
        # A number JSON allows and no float holds: one reads as infinity, one not at all.
        _fill(m_h="M").replace('"M"', "1e999"),
        _fill(m_h=10**400),
        # Beside a second application that is whole.
        json.dumps({"rule_two": RULE_TWO, "beside": float("nan")}),
        json.dumps({"rule_two": RULE_TWO, "beside": float("inf")}),
    ],
    ids=[
        "extra_key",
        "missing_key",
        "list",
        "nan",
        "inf",
        "minus_inf",
        "1e999",
        "huge",
        "nan_beside",
        "inf_beside",
    ],
)
def test_a_fill_that_is_not_the_launch_s_is_refused_and_never_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], fill: str
) -> None:
    fills = tmp_path / "fills.json"
    argv = [*_files(tmp_path), "--tasks", "8", "--fills", str(fills)]
    fills.write_text(fill)
    assert _answered(argv, capsys) == "rule_two_not_committed"


def test_a_cell_with_no_verdict_is_refused_with_its_cause_before_its_records_are_asked_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fills = tmp_path / "fills.json"
    fills.write_text(_fill())
    argv = [*_files(tmp_path), "--tasks", "8", "--fills", str(fills)]
    # The launch gathered nothing, so there is no file of records.
    (tmp_path / "gathered.jsonl").unlink()
    with (tmp_path / "ledger.jsonl").open("a") as handle:
        handle.write(json.dumps(_no_verdict("trial_excluded")) + "\n")
    assert _answered(argv, capsys) == "no_verdict"
    assert conditions.main(argv) == 1
    printed = capsys.readouterr().out
    assert "trial_excluded" in json.loads(printed)["error"]
    assert "never_printed" not in printed and "stops" not in printed


@pytest.mark.parametrize(("name", "slug"), [("ledger", "ledger"), ("gathered", "cell")])
def test_a_missing_file_is_refused_by_its_own_slug(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, slug: str
) -> None:
    fills = tmp_path / "fills.json"
    fills.write_text(_fill())
    argv = [*_files(tmp_path), "--tasks", "8", "--fills", str(fills)]
    (tmp_path / f"{name}.jsonl").unlink()
    assert _answered(argv, capsys) == slug


@pytest.mark.parametrize(
    ("low", "high", "read"),
    [
        # 0.04 of a point prints +0.0 or -0.0 and is 0; 0.1 of a point is not.
        (0.0004, 0.5, "not resolved"),
        (0.001, 0.5, "supported"),
        (-0.5, -0.0004, "not resolved"),
        (-0.5, -0.001, "contradicted"),
    ],
)
def test_an_end_that_prints_as_zero_is_zero(low: float, high: float, read: str) -> None:
    assert conditions.reading(low, high) == read


def test_the_interval_is_drawn_as_registered_with_the_tasks_by_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The bootstrap is stood in for: what it is given is the registered seed, draws and label,
    # and the differences of the tasks in the order of their digests. Task i passes i of seven
    # harness trials and no raw one, so its difference is i/7 and no two tasks share one.
    given: list[tuple[list[float], dict[str, object]]] = []

    def drawn(
        groups: Sequence[Sequence[float]], _mean: object, **how: object
    ) -> tuple[float, float]:
        given.append((list(groups[0]), how))
        return 0.0, 0.0

    def outcome(i: int, arm: str, trial: int) -> str:
        return "pass" if arm == "harness" and trial < i else "fail"

    monkeypatch.setattr(conditions, "cluster_bootstrap", drawn)
    _run(_cell(tmp_path, trials=7), _gathered(trials=7, outcome=outcome), trials=7)
    by_digest = sorted(TASKS, key=id_digest)
    assert by_digest != sorted(TASKS)
    how = {"seed": 20261124, "label": "paired:control_held_out:harness-raw", "draws": 10_000}
    assert given == [([TASKS.index(task) / 7 for task in by_digest], how)]


def test_a_reading_that_changes_over_the_assignments_is_printed_as_a_set(tmp_path: Path) -> None:
    # One task, three trials: the harness passes one trial, the raw arm none, so d = 1/3 and
    # every draw resamples that one task: [+33.3, +33.3], supported. The raw trial at place 0
    # is affected; passing, it makes d 0 and the interval [+0.0, +0.0], not resolved.
    def outcome(_i: int, arm: str, trial: int) -> str:
        return "pass" if arm == "harness" and trial == 0 else "fail"

    ledger = _cell(tmp_path, tasks=1) + [_call("raw", 0, INSIDE)]
    text = _run(ledger, _gathered(tasks=1, outcome=outcome), tasks=1)
    assert "- As computed: D +33.3 points [+33.3, +33.3]; Q1: supported." in text
    assert (
        "- Over the 2 pass or fail assignments of the affected trials: "
        "D from +0.0 to +33.3 points; Q1 readings: not resolved, supported." in text
    )


def test_a_reading_that_holds_over_every_assignment_is_printed_once(tmp_path: Path) -> None:
    # The harness passes every trial and the raw arm none: every d is 1. With one harness trial
    # failing, one task's d is 2/3, so every draw's mean is at least 2/3: the lower end is above
    # 0 in both assignments. D is then (7 + 2/3) / 8 = 0.958.
    def outcome(_i: int, arm: str, _trial: int) -> str:
        return "pass" if arm == "harness" else "fail"

    ledger = _cell(tmp_path) + [_call("harness", 5, INSIDE)]
    text = _run(ledger, _gathered(outcome=outcome))
    assert "- As computed: D +100.0 points [+100.0, +100.0]; Q1: supported." in text
    assert "D from +95.8 to +100.0 points; Q1 readings: supported." in text


def test_the_output_names_no_task_and_no_digest_of_one(tmp_path: Path) -> None:
    ledger = _cell(tmp_path, at_cell_end=(1,)) + [
        _call("harness", 5, INSIDE),
        _call("raw", -1, INSIDE),
        {"kind": "conditions_defect", "place": 7, "budget": 2, "b": 3},
    ]
    text = _run(ledger, _gathered())
    assert "(j = 3)" in text
    assert not any(task in text for task in TASKS)
    assert not any(id_digest(task) in text for task in TASKS)
    assert "brief" not in text and str(tmp_path) not in text


def test_the_script_imports_only_the_standard_library_and_physgate() -> None:
    tree = ast.parse((SCRIPTS / "conditions.py").read_text())
    tops: set[str] = set()
    physgate: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            tops |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module is not None
            tops.add(node.module.split(".")[0])
            if node.module.startswith("physgate"):
                physgate.add(node.module)
    assert all(name in sys.stdlib_module_names or name == "physgate" for name in tops)
    assert physgate <= {
        "physgate.evaluation.gaps.stats",
        "physgate.evaluation.per_role.report",
        "physgate.evaluation.tiers.task",
    }


def test_the_figure_as_computed_is_the_per_role_report_s_own(tmp_path: Path) -> None:
    # The harness one trial ahead on three tasks, tied elsewhere: D = 3/24 = +12.5 points.
    def outcome(i: int, arm: str, trial: int) -> str:
        ahead = arm == "harness" and trial == 1 and i < 3
        return "pass" if trial == 0 or ahead else "fail"

    gathered = _gathered(outcome=outcome)
    text = _run(_cell(tmp_path), gathered)
    suite = report.Suite(
        name="control_held_out",
        label="held-out",
        role="control",
        tier="held_out",
        tasks=tuple(sorted(TASKS, key=id_digest)),
        arms=("harness", "raw"),
        trials=3,
    )
    design = report.Design(experiment="R-ROLE-01", seed=20261124, suites=(suite,))
    rows = report._contrasts(design, suite, report.parse_trials(gathered))
    cells = [cell.strip() for cell in rows[2].strip("|").split("|")]
    assert cells[1] == "+12.5 points"
    assert f"- As computed: D {cells[1]} {cells[2].removesuffix(' points')};" in text
