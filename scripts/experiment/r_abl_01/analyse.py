"""R-ABL-01's figures: the reviewers-off arm against R-ROLE-01's visible harness arm, per task.

The per-role report knows the harness, observe and raw arms only, so this experiment's primary
is computed here, from two files the round driver wrote:

- the arm's records, ``ablation.reviewers_off.trials.jsonl``, read through the one reader of an
  arm's records (:func:`physgate.evaluation.per_role.assemble.read_arm_records`), which refuses
  any record without the arm's mark;
- the reference arm's records: the visible cell's harness records of the same round
  (``visible.trials.jsonl``), each without an ablation mark, the raw arm's left aside.

**The primary.** For each visible task ``t``, in the order of the digests of the tasks' ids:
``p_ref(t)`` and ``p_X(t)``, the trials passed over the trials, and ``d(t) = p_ref(t) - p_X(t)``.
``D`` is the mean of ``d``. Its interval is the task-cluster percentile bootstrap of
:func:`physgate.evaluation.gaps.stats.cluster_bootstrap`: one group, the per-task ``d`` in that
order, the group's mean as the statistic, seed 20261124, label
``paired:control_visible:harness-reviewers_off``, 10,000 draws, the sorted means' values at
indices 250 and 9749. Each end is printed as the per-role report prints one, in points to one
decimal, and read as printed: ``+0.0`` and ``-0.0`` are 0.

**The reading.** Supported where the lower end is above 0 ("removing the reviewers lowers the
pass rate"); not resolved where the interval holds 0; where the upper end is below 0, "removing
the reviewers raises the pass rate under the rule that no person answers a blocked review", with
the reference arm's count of trials that ended blocked beside it; no verdict where a record of
either arm is missing, repeated or excluded, or the arm was dropped. A missing raw record of the
visible cell does not touch this experiment.

**Beside it, never a verdict:** ``D`` over the tasks left when every task whose reference trials
include one that ended blocked for a person is dropped, with the count dropped; per arm, the
trials passed with the Wilson interval, the tasks passed in any trial, the fail and unscored
counts, the reviews and blocked reviews, tokens, USD with its basis, and wall clock. What the
trial records do not hold is read from the runs' own logs, given the round's record
(``--round-record``, beneath the withheld root): the answer extraction's endings by name, the
attempts merged on the gate alone, attempts per subtask, and two shares of subtasks, those that
spent the repair budget the run recorded and those that started a fourth attempt
(:func:`count_runs` says how each is read). Without the record they are said as not computed.

Usage: ``python analyse.py --arm ARM_TRIALS --reference VISIBLE_TRIALS --trials 2 --tasks 8
[--dropped]``; it prints Markdown and exits 0, or one ``refused_because`` line and exits 1.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from physgate.evaluation.gaps.stats import cluster_bootstrap, wilson
from physgate.evaluation.per_role.assemble import ExcludedTrial, read_arm_records
from physgate.evaluation.per_role.report import ReportError, TrialRecord
from physgate.evaluation.tiers.task import id_digest

SEED = 20261124
DRAWS = 10_000
ARM = "reviewers_off"
MARK = "reviewers=off"
LABEL = f"paired:control_visible:harness-{ARM}"
SUITE = "control_visible"


class AnalysisError(Exception):
    """No figure can be computed, for the reason named; the primary then has no verdict."""

    def __init__(self, reason: str, words: str) -> None:
        """Name the reason and the words."""
        super().__init__(words)
        self.reason = reason


def points(value: float) -> str:
    """A fraction as the per-role report prints a difference: points to one decimal, signed."""
    return f"{100.0 * value:+.1f}"


def read_reference(lines: Iterable[str]) -> list[TrialRecord | ExcludedTrial]:
    """The visible cell's harness records: no ablation mark, the raw arm's left aside."""
    records: list[TrialRecord | ExcludedTrial] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            model = ExcludedTrial if "reason" in raw and "outcome" not in raw else TrialRecord
            record = model.model_validate_json(line)
        except (ValueError, TypeError, ValidationError):
            raise AnalysisError(
                "trials_unreadable", f"reference line {number} is no record"
            ) from None
        if record.ablation is not None:
            raise AnalysisError("ablation_record", f"reference line {number} is an arm's record")
        if record.arm == "harness":
            records.append(record)
    return records


def _whole(
    records: Sequence[TrialRecord | ExcludedTrial], trials: int, what: str
) -> dict[str, list[TrialRecord]]:
    """The records by task, refused unless each task has every trial once and none is excluded."""
    by_task: dict[str, dict[int, TrialRecord]] = {}
    for record in records:
        if isinstance(record, ExcludedTrial):
            raise AnalysisError("trial_excluded", f"a trial of the {what} is excluded")
        if record.suite != SUITE:
            raise AnalysisError("suite", f"a record of the {what} is not of {SUITE}")
        if record.trial >= trials or record.trial in by_task.setdefault(record.task, {}):
            raise AnalysisError("trials", f"a trial of the {what} is repeated or not registered")
        by_task[record.task][record.trial] = record
    if any(len(t) != trials for t in by_task.values()):
        raise AnalysisError("missing", f"a task of the {what} lacks a trial")
    return {task: [t[i] for i in range(trials)] for task, t in by_task.items()}


def _rate(records: Sequence[TrialRecord]) -> float:
    return sum(r.outcome == "pass" for r in records) / len(records)


def _mean(sample: Sequence[Sequence[float]]) -> float:
    return statistics.fmean(sample[0])


def paired(
    reference: dict[str, list[TrialRecord]], arm: dict[str, list[TrialRecord]], tasks: list[str]
) -> tuple[float, tuple[float, float]]:
    """``D`` and its interval, over ``tasks`` in their order."""
    d = [_rate(reference[t]) - _rate(arm[t]) for t in tasks]
    return statistics.fmean(d), cluster_bootstrap([d], _mean, seed=SEED, label=LABEL, draws=DRAWS)


def reading(low: float, high: float, blocked: int) -> str:
    """The primary's reading, each end read as printed."""
    low_p, high_p = points(low), points(high)
    if low_p not in ("+0.0", "-0.0") and low > 0:
        return "supported: removing the reviewers lowers the pass rate"
    if high_p not in ("+0.0", "-0.0") and high < 0:
        return (
            "removing the reviewers raises the pass rate under the rule that no person answers "
            f"a blocked review ({blocked} reference trials ended blocked for a person)"
        )
    return "not resolved"


def analyse(
    arm_lines: Iterable[str],
    reference_lines: Iterable[str],
    *,
    trials: int,
    tasks: int,
    logs: list[str] | None = None,
) -> str:
    """The Markdown of the primary and its secondaries, or no verdict raised with its reason."""
    try:
        arm_records = read_arm_records(arm_lines)
    except ReportError as exc:
        raise AnalysisError(str(exc.context.get("refused_because", "arm")), str(exc)) from None
    if any(r.ablation != MARK for r in arm_records):
        raise AnalysisError("not_the_arm", "an arm record is not the reviewers-off arm's")
    arm = _whole(arm_records, trials, "reviewers-off arm")
    reference = _whole(read_reference(reference_lines), trials, "reference arm")
    if set(arm) != set(reference) or len(reference) != tasks:
        # The denominator is the design's: a task absent from both files is a missing record,
        # never a smaller cell.
        raise AnalysisError("tasks", f"the two arms do not hold the same {tasks} visible tasks")
    order = sorted(reference, key=id_digest)
    blocked = sum(1 for t in order for r in reference[t] if r.review and r.review.blocked)
    d, (low, high) = paired(reference, arm, order)
    lines = [
        f"# R-ABL-01: the reviewers switched off, {len(order)} visible tasks x {trials} trials",
        "",
        f"Task-cluster bootstrap, {DRAWS} draws, seed {SEED}, label `{LABEL}`.",
        "",
        "| Paired, per task | Difference | Task-cluster bootstrap 95 % |",
        "|---|---|---|",
        f"| harness (gate on) - reviewers off | {points(d)} points | "
        f"[{points(low)}, {points(high)}] points |",
        "",
        f"Reading: {reading(low, high, blocked)}.",
        "",
        "## Beside the primary, never a verdict",
        "",
    ]
    kept = [t for t in order if not any(r.review and r.review.blocked for r in reference[t])]
    if kept:
        d_kept, (lo_k, hi_k) = paired(reference, arm, kept)
        lines.append(
            f"- Without the {len(order) - len(kept)} tasks with a reference trial blocked for a "
            f"person: {points(d_kept)} points [{points(lo_k)}, {points(hi_k)}]."
        )
    else:
        lines.append("- Every task has a reference trial blocked for a person: no figure.")
    for name, records in (("harness (gate on)", reference), ("reviewers off", arm)):
        flat = [r for t in order for r in records[t]]
        passed = sum(r.outcome == "pass" for r in flat)
        low_w, high_w = wilson(passed, len(flat))
        any_task = sum(any(r.outcome == "pass" for r in records[t]) for t in order)
        usd = sum((Decimal(str(r.cost.usd)) for r in flat), Decimal(0))
        bases = sorted({str(r.cost.basis) for r in flat})
        reviews = sum(r.review.reviews for r in flat if r.review)
        lines.append(
            f"- {name}: {passed}/{len(flat)} trials passed [{100 * low_w:.1f}, "
            f"{100 * high_w:.1f}] %; {any_task}/{len(order)} tasks passed in a trial; "
            f"{sum(r.outcome == 'fail' for r in flat)} fail, "
            f"{sum(r.outcome == 'unscored' for r in flat)} unscored; {reviews} reviews, "
            f"{sum(r.review.blocked for r in flat if r.review)} blocked; "
            f"{sum(r.cost.tokens for r in flat)} tokens, USD {usd:.2f} ({', '.join(bases)}); "
            f"{sum(r.wall_clock_s for r in flat) / 3600:.2f} h."
        )
    if logs is None:
        lines.append(
            "- Not computed (no round record given): the answer extraction's endings by name, "
            "the attempts merged on the gate alone, attempts per subtask and the shares that "
            "spent the repair budget, each read from the runs' own logs."
        )
    else:
        lines += logs
    return "\n".join(lines) + "\n"


def _events(run_dir: Path) -> list[dict[str, Any]]:
    try:
        text = (run_dir / "events.jsonl").read_text()
        return [json.loads(x) for x in text.splitlines() if x.strip()]
    except (OSError, ValueError) as exc:
        raise AnalysisError("events_unreadable", "a run's event log does not read") from exc


@dataclass
class RunCounts:
    """What one arm's runs' logs say, counted over its trials."""

    endings: Counter[str] = field(default_factory=Counter)
    subtasks: int = 0
    attempts: int = 0
    merged_on_the_gate: int = 0
    exhausted: int = 0
    fourth: int = 0


def count_runs(entries: Iterable[Mapping[str, Any]]) -> RunCounts:
    """Each trial's extraction ending, and its run's attempts, read from its event log.

    Per subtask: its attempts are the highest attempt number its lines name. It spent the
    repair budget where its last attempt is the run's budget (the ``repair_budget`` of the run's
    opening line, three where that line names none), it reached the queue (an ``escalated``
    line) and it never merged. It started a fourth attempt where an attempt 4 or later is named.
    An attempt merged on the gate alone is a ``merged`` line whose attempt has a
    ``review_skipped`` line.
    """
    counts = RunCounts()
    for entry in entries:
        counts.endings[str(entry.get("answer"))] += 1
        events = _events(Path(str(entry["run_dir"])))
        budget = events[0].get("repair_budget", 3) if events else 3
        last: dict[str, int] = {}
        skipped, merged, queued = set(), set(), set()
        for event in events:
            sub, attempt = event.get("subtask_id"), event.get("attempt")
            if isinstance(sub, str) and isinstance(attempt, int):
                last[sub] = max(last.get(sub, 0), attempt)
            kind = event.get("kind")
            if kind == "review_skipped":
                skipped.add((sub, attempt))
            elif kind == "merged":
                merged.add((sub, attempt))
            elif kind == "escalated":
                queued.add(sub)
        merged_subtasks = {sub for sub, _ in merged}
        counts.subtasks += len(last)
        counts.attempts += sum(last.values())
        counts.merged_on_the_gate += len(merged & skipped)
        counts.exhausted += sum(
            1
            for sub, n in last.items()
            if n >= budget and sub in queued and sub not in merged_subtasks
        )
        counts.fourth += sum(1 for n in last.values() if n >= 4)
    return counts


def log_lines(record: Mapping[str, Any], arm: str = ARM) -> list[str]:
    """The secondaries read from the runs' logs, per arm, from the round's record.

    ``record`` is the round's record beneath the withheld root: its visible harness trials and
    the arm's trials, each with its run's directory and its extraction's ending.
    """
    reference = [t for t in record.get("trials") or [] if t.get("tier") == "visible"]
    arm_trials = ((record.get("arms") or {}).get(arm) or {}).get("trials") or []
    if not reference or not arm_trials:
        raise AnalysisError("round_record", "the round's record holds no trial of an arm")
    lines = []
    for name, entries in (("harness (gate on)", reference), ("reviewers off", arm_trials)):
        c = count_runs(entries)
        per = c.attempts / c.subtasks if c.subtasks else 0.0
        endings = ", ".join(f"{k}: {v}" for k, v in sorted(c.endings.items()))
        lines.append(
            f"- {name}, from the runs' logs: extraction endings {endings}; "
            f"{c.merged_on_the_gate} attempts merged on the gate alone; "
            f"{per:.2f} attempts per subtask over {c.subtasks} subtasks; "
            f"{c.exhausted}/{c.subtasks} spent the repair budget; "
            f"{c.fourth}/{c.subtasks} started a fourth attempt."
        )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: the figures, or one refusal line naming why there is no verdict."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--arm", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--tasks", type=int, required=True, help="the visible tier's task count")
    parser.add_argument("--dropped", action="store_true", help="the arm was dropped: no verdict")
    parser.add_argument(
        "--round-record", type=Path, help="the round's record, for the secondaries in its logs"
    )
    args = parser.parse_args(argv)
    try:
        if args.dropped:
            raise AnalysisError("arm_dropped", "the arm was dropped by the time rule")
        sys.stdout.write(
            analyse(
                args.arm.read_text().splitlines(),
                args.reference.read_text().splitlines(),
                trials=args.trials,
                tasks=args.tasks,
                logs=(
                    None
                    if args.round_record is None
                    else log_lines(json.loads(args.round_record.read_bytes()))
                ),
            )
        )
    except (AnalysisError, OSError) as exc:
        reason = exc.reason if isinstance(exc, AnalysisError) else "unreadable"
        print(json.dumps({"refused_because": reason, "no_verdict": str(exc)}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
