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
trial records do not hold (the answer extraction's endings by name, the attempts merged on the
gate alone, attempts per subtask and the share that spent the repair budget) is read from the
runs' own logs and is said here as not computed from these records.

Usage: ``python analyse.py --arm ARM_TRIALS --reference VISIBLE_TRIALS --trials 2 --tasks 8
[--dropped]``; it prints Markdown and exits 0, or one ``refused_because`` line and exits 1.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections.abc import Iterable, Sequence
from decimal import Decimal
from pathlib import Path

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
    arm_lines: Iterable[str], reference_lines: Iterable[str], *, trials: int, tasks: int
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
    lines.append(
        "- Not computed from the trial records: the answer extraction's endings by name, the "
        "attempts merged on the gate alone, attempts per subtask and the share that spent the "
        "repair budget; each is read from the runs' own logs."
    )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: the figures, or one refusal line naming why there is no verdict."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--arm", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--tasks", type=int, required=True, help="the visible tier's task count")
    parser.add_argument("--dropped", action="store_true", help="the arm was dropped: no verdict")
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
            )
        )
    except (AnalysisError, OSError) as exc:
        reason = exc.reason if isinstance(exc, AnalysisError) else "unreadable"
        print(json.dumps({"refused_because": reason, "no_verdict": str(exc)}, sort_keys=True))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
