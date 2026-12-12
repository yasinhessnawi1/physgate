"""R-ROLE-01's conditions defect: the affected trials by rule, and D's bounds over their outcomes.

Read from a cell's launch ledger and gathered records on invented tasks: a call of either arm
beside the fixed window, the deferred raw round and the launch's own budget line each make
trials affected; each place is the registered order's (task, trial) and is held to its sheet;
D and Q1's readings are taken over every pass or fail of the affected trials, and the verdict
as computed is the per-role report's own figure.
"""

from __future__ import annotations

import ast
import json
import random
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_01"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import conditions  # noqa: E402

from physgate.evaluation import harness_round  # noqa: E402
from physgate.evaluation.per_role import report  # noqa: E402
from physgate.evaluation.tiers.task import id_digest  # noqa: E402

SUITE = "control_held_out"
TASKS = [f"control.held.{i}" for i in range(8)]
WINDOW = "test_job_beside_the_cell"
#: The window is 20:48:18Z to 21:22:17Z on 11.12.2026.
INSIDE = ("2026-12-11T21:00:00+00:00", "2026-12-11T21:10:00+00:00")
OUTSIDE = ("2026-12-11T19:00:00+00:00", "2026-12-11T19:30:00+00:00")

#: The windows as the script fixes them; every row but the one on them reads the first alone.
REAL_WINDOWS = conditions.WINDOWS
#: The time rule's second application, as the launch writes it.
RULE_TWO = {"m_h": 1.0, "m_r": 0.1, "l_1": 50.0, "plan": "both"}

Outcome = Callable[[int, str, int], str]


@pytest.fixture(autouse=True)
def _the_first_window_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conditions, "WINDOWS", REAL_WINDOWS[:1])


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
        sheet.write_text(json.dumps({"index": place, "trial": trial, "suite": SUITE}))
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
    with pytest.raises(conditions.ConditionsError) as caught:
        _run(ledger, gathered)
    return caught.value.slug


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
    assert text.endswith("Nothing is re-run and no trial is dropped.\n")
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
        ("machine_down_during_the_cell", "2026-12-11T23:14:54Z", "2026-12-12T01:25:02Z"),
    ]
    assert all(window.suite == SUITE for window in REAL_WINDOWS)
    # The first call ends with the first window and lies in the third from 20:59:15Z; the
    # second begins where the first ended, after the first window, and ends before the second.
    first = ("2026-12-11T20:50:00+00:00", "2026-12-11T21:22:17+00:00")
    second = ("2026-12-11T21:25:00+00:00", "2026-12-11T21:40:00+00:00")
    ledger = _cell(tmp_path) + [_call("harness", 2, first), _call("raw", 2, second)]
    text = _run(ledger, _gathered())
    assert (
        "- Affected trials (j = 2): "
        "place 2 (harness; test_job_beside_the_cell, other_test_jobs_beside_the_cell), "
        "place 2 (raw; other_test_jobs_beside_the_cell)." in text
    )
    assert text.count("- Deviation `") == 4
    # A call from 21:40Z to 21:46Z lies in the second window and the third.
    third = ("2026-12-11T21:40:00+00:00", "2026-12-11T21:46:00+00:00")
    text = _run([*ledger, _call("harness", 3, third)], _gathered())
    assert (
        "place 3 (harness; environment_sync_beside_the_cell, other_test_jobs_beside_the_cell)"
        in text
    )
    # A call cut off when the machine went down is written only once it is made again: it
    # begins where the call before it ended (21:46Z here) and so lies in the fourth window, and
    # in the two that were still open then.
    fourth = ("2026-12-12T01:25:10+00:00", "2026-12-12T02:00:00+00:00")
    text = _run([*ledger, _call("harness", 3, third), _call("harness", 4, fourth)], _gathered())
    assert (
        "place 4 (harness; environment_sync_beside_the_cell, other_test_jobs_beside_the_cell, "
        "machine_down_during_the_cell)." in text
    )


def test_a_window_is_its_own_cell_s_alone(tmp_path: Path) -> None:
    # The windows lie beside the held-out cell. A cell of another suite, run later, has no
    # trial beside them, its first call included.
    suite = "control_visible"
    order = conditions.registered_places(sorted(TASKS, key=id_digest), suite=suite, trials=2)
    ledger: list[dict[str, Any]] = []
    for place, (_task, trial) in enumerate(order):
        sheet = tmp_path / f"v{place:04d}.trial.json"
        sheet.write_text(json.dumps({"index": place, "trial": trial, "suite": suite}))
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
    text = conditions.conditions(
        (json.dumps(line) for line in ledger), gathered, suite=suite, tasks=8, trials=2
    )
    assert "- Deviation `" not in text
    assert "- Affected trials (j = 0): none." in text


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
    )
    found: Any = SimpleNamespace(
        tasks={"held_out": {f"brief-{task}": SimpleNamespace(id=task) for task in TASKS}}
    )
    planned = harness_round._registered_order(inputs, found, frozenset())
    assert [p.index for p in planned] == list(range(len(mine)))
    assert [(p.brief_sha256.removeprefix("brief-"), p.trial) for p in planned] == mine


@pytest.mark.parametrize("field", ["index", "trial", "suite", "gone"])
def test_an_affected_place_whose_sheet_differs_is_refused(tmp_path: Path, field: str) -> None:
    ledger = _cell(tmp_path) + [_call("harness", 5, INSIDE)]
    sheet = Path(ledger[5]["sheet"])
    held = json.loads(sheet.read_text())
    if field == "index":
        held["index"] = 6
    elif field == "trial":
        held["trial"] = (held["trial"] + 1) % 3
    elif field == "suite":
        held["suite"] = "control_visible"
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


def test_a_ledger_that_does_not_read_is_refused(tmp_path: Path) -> None:
    naive = ("2026-12-11T21:00:00", "2026-12-11T21:10:00")
    assert _refused(_cell(tmp_path) + [_call("harness", 5, naive)], _gathered()) == "ledger"
    assert _refused(_cell(tmp_path) + [_call("harness", 99, INSIDE)], _gathered()) == "ledger"
    with pytest.raises(conditions.ConditionsError) as caught:
        conditions.conditions(["{"], _gathered(), suite=SUITE, tasks=8, trials=3)
    assert caught.value.slug == "ledger"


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
