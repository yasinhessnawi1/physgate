"""The report reads R-ROLE-01's primary as its design registers it: the held-out paired difference.

R-ROLE-01 runs the control role's harness and raw arms on a version's held-out tier, the task the
blind check flagged left out before any figure and run in neither arm, and on its visible tier.
Its primary is the held-out paired difference, harness minus raw, in mean per-task pass rate, with
the task-cluster bootstrap's interval: 10,000 draws from the generator seeded by the bootstrap
seed and the label ``paired:control_held_out:harness-raw``, the sorted means' values at indices
250 and 9749, each end read as the report prints it, in points to one decimal.

These rows hold the report to that shape on invented tasks: the worked figure the registration
states (one more passing harness trial on each of three tasks, the arms tied elsewhere), the
interval computed again by the stated rule, a counted task's missing record refusing the report,
an unscored trial weighing as a fail, the flagged task's absent records accepted, and the held-out
rows of a design that holds both tiers equal, byte for byte, to the held-out design's own. The
counts are the registration's today; a new version's blind check may change them, and the rows
take them as parameters.
"""

from __future__ import annotations

import json
import math
import random
import statistics
from typing import Any

import pytest

from physgate.evaluation.per_role.report import ReportError, parse_design, parse_trials, render
from physgate.evaluation.tiers.checks import CheckRecord, make_check
from physgate.evaluation.tiers.task import id_digest

#: The registration's analysis inputs, fixed before any data.
SEED = 20261124
DRAWS = 10_000
PRIMARY = "paired:control_held_out:harness-raw"
#: The registration's counts today: eight held-out tasks, one flagged, three trials; eight
#: visible tasks at two.
HELD_OUT_TASKS, FLAGGED, HELD_OUT_TRIALS = 8, 1, 3
VISIBLE_TASKS, VISIBLE_TRIALS = 8, 2
VERSION = "f" * 64
CHECK_PINS = {
    "model": "claude-sonnet-5",
    "implementer_model": "claude-opus-5-5",
    "claude_version": "2.1.301",
    "effort": "high",
    "max_output_tokens": 64000,
    "endpoint": "default",
    "commit": None,
    "clean": None,
}
HEAD = "| harness (gate on) − raw agent |"

HELD_OUT = [f"control.held.{i}" for i in range(HELD_OUT_TASKS)]
VISIBLE = [f"control.seen.{i}" for i in range(VISIBLE_TASKS)]


def _ordered(tasks: list[str]) -> list[str]:
    """A suite's tasks in the registered order: by the digest of their ids, ascending."""
    return sorted(tasks, key=id_digest)


#: The flagged task: the last by digest, so the counted tasks keep the order the suite gives.
FLAGGED_TASKS = _ordered(HELD_OUT)[-FLAGGED:]
COUNTED = [t for t in _ordered(HELD_OUT) if t not in FLAGGED_TASKS]


def _check() -> CheckRecord:
    return make_check(
        role="control",
        version=VERSION,
        tier="held_out",
        tier_sha256="b" * 64,
        source="check",
        checked="2026-11-19T20:49:00Z",
        pins=CHECK_PINS,
        kept={"session_id": "s-1", "stream_sha256": None, "bound_by": "ran"},
        session={"end": "ended", "tokens": 1, "cap": 1, "wall_clock_s": 1.0},
        tasks=HELD_OUT_TASKS,
        all_yes=HELD_OUT_TASKS - FLAGGED,
        flagged=[id_digest(t) for t in FLAGGED_TASKS],
        answer_sha256="a" * 64,
    )


def _suite(tier: str) -> dict[str, Any]:
    held = tier == "held_out"
    suite: dict[str, Any] = {
        "name": f"control_{tier}",
        "label": f"Control, own tasks, {'held out' if held else 'visible'}",
        "role": "control",
        "tier": tier,
        "tasks": _ordered(HELD_OUT if held else VISIBLE),
        "arms": ["harness", "raw"],
        "trials": HELD_OUT_TRIALS if held else VISIBLE_TRIALS,
    }
    if held:
        suite["version"] = VERSION
    return suite


def _design(*tiers: str) -> dict[str, Any]:
    return {
        "experiment": "R-ROLE-01",
        "seed": SEED,
        "draws": DRAWS,
        "suites": [_suite(tier) for tier in tiers],
    }


def _record(suite: str, task: str, arm: str, trial: int, outcome: str) -> dict[str, Any]:
    record: dict[str, Any] = {
        "suite": suite,
        "task": task,
        "arm": arm,
        "trial": trial,
        "outcome": outcome,
        "cost": {
            "tokens": 1000,
            "usd": "1.00",
            "basis": "list_price_estimate",
            "lower_bound": False,
        },
        "wall_clock_s": 60.0,
        "control": {"no_gain_crossover": False},
    }
    if arm == "harness":
        record["gate"] = {"checks_run": 7, "artefacts_caught": 0, "caught_after_reviewer_passed": 0}
        record["review"] = {"reviews": 1, "failed": 0, "blocked": 0}
    return record


def _worked(tier: str = "held_out", ahead: int = 3) -> list[dict[str, Any]]:
    """The registration's worked figure: the harness one passing trial ahead on ``ahead`` tasks.

    Elsewhere the arms tie: on each counted task the raw arm passes its first trial only, and the
    harness arm the same, but for one more passing trial on each of the first ``ahead`` tasks.
    The flagged task has no record in either arm, as no trial runs on it.
    """
    suite = _suite(tier)
    tasks = COUNTED if tier == "held_out" else suite["tasks"]
    records = []
    for i, task in enumerate(tasks):
        for trial in range(suite["trials"]):
            raw = "pass" if trial == 0 else "fail"
            harness = "pass" if trial == 0 or (trial == 1 and i < ahead) else "fail"
            records.append(_record(suite["name"], task, "raw", trial, raw))
            records.append(_record(suite["name"], task, "harness", trial, harness))
    return records


def _render(spec: dict[str, Any], records: list[dict[str, Any]]) -> str:
    return render(
        parse_design(json.dumps(spec).encode()),
        parse_trials(json.dumps(r) for r in records),
        checks={VERSION: _check()},
    )


def _primary_row(text: str) -> list[str]:
    rows = [line for line in text.splitlines() if line.startswith(HEAD)]
    assert rows, "the report printed no paired difference of the harness and the raw agent"
    return [cell.strip() for cell in rows[0].strip("|").split("|")]


def _registered_interval(differences: list[float]) -> tuple[float, float]:
    """The interval as the registration states it, computed again without the report's code."""
    rng = random.Random(f"{SEED}:{PRIMARY}")  # noqa: S311 - a seeded bootstrap, not a secret
    means = sorted(
        statistics.fmean(differences[rng.randrange(len(differences))] for _ in differences)
        for _ in range(DRAWS)
    )
    return means[250], means[9749]


def test_the_worked_figure_meets_the_primary_reading_as_the_registration_states_it() -> None:
    row = _primary_row(_render(_design("held_out"), _worked()))
    # D = 3 × (1/3) / 7 = +14.3 points; the lower end is one task's one trial, 1/21 = +4.8.
    assert row[1] == "+14.3 points", row
    low, high = row[2].removesuffix(" points").strip("[]").split(", ")
    assert low == "+4.8", row
    assert float(low) > 0.0, "the lower end of the worked figure is not above 0"
    assert float(high) >= float(low)


def test_the_report_s_interval_is_the_registered_rule_computed_again() -> None:
    records = _worked()
    rates = {}
    for arm in ("harness", "raw"):
        for task in COUNTED:
            mine = [r for r in records if r["arm"] == arm and r["task"] == task]
            rates[arm, task] = sum(r["outcome"] == "pass" for r in mine) / len(mine)
    differences = [rates["harness", t] - rates["raw", t] for t in COUNTED]
    low, high = _registered_interval(differences)
    # The index rule is the code's: floor(0.025 × draws) and ceil(0.975 × draws) − 1.
    assert (math.floor(0.025 * DRAWS), math.ceil(0.975 * DRAWS) - 1) == (250, 9749)
    row = _primary_row(_render(_design("held_out"), records))
    assert row[2] == f"[{100 * low:+.1f}, {100 * high:+.1f}] points", row


def test_the_flagged_task_runs_in_neither_arm_and_the_report_is_written_without_it() -> None:
    text = _render(_design("held_out"), _worked())
    assert f"flagged: {FLAGGED} (check record `{_check().sha256}`" in text
    for task in FLAGGED_TASKS:
        assert task not in text and id_digest(task) not in text


def test_a_counted_task_s_missing_record_refuses_the_report() -> None:
    records = _worked()
    gone = next(r for r in records if r["task"] == COUNTED[0] and r["arm"] == "raw")
    records.remove(gone)
    with pytest.raises(ReportError, match="missing 1 of its"):
        _render(_design("held_out"), records)


def test_an_unscored_trial_weighs_exactly_as_a_failed_one_on_the_primary() -> None:
    records = _worked()
    failed = [r for r in records if r["outcome"] == "fail"]
    assert failed, "the worked figure has no failed trial to make unscored"
    expected = _primary_row(_render(_design("held_out"), records))
    for record in failed[::2]:
        record["outcome"] = "unscored"
    assert _primary_row(_render(_design("held_out"), records)) == expected


def test_the_full_design_s_held_out_rows_equal_the_held_out_design_s_byte_for_byte() -> None:
    held = _worked("held_out")
    seen = _worked("visible", ahead=1)
    primary = _render(_design("held_out"), held)
    visible = _render(_design("visible"), seen)
    full = _render(_design("held_out", "visible"), held + seen)

    def section(text: str, label: str) -> str:
        start = text.index(f"### {label}")
        end = text.find("\n### ", start + 1)
        return text[start:] if end < 0 else text[start:end]

    assert section(full, "Control, own tasks, held out") == section(
        primary, "Control, own tasks, held out"
    )
    assert section(full, "Control, own tasks, visible") == section(
        visible, "Control, own tasks, visible"
    )
