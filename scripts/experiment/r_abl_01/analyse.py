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

**What is read, never typed.** The cell's tasks and trials are the visible design's
(``--design``, the file ``physgate per-role design`` wrote for the visible suite,
``control_visible``): both arms must hold exactly its tasks, each with every trial once. Whether
the arm was dropped is the round's own record (``--round-record``, ``round.json`` beneath the
withheld root): an arm whose ``dropped`` is not empty, or a record that names no such arm or does
not read, has no verdict.

**Beside it, never a verdict:** ``D`` over the tasks left when every task whose reference trials
include one that ended blocked for a person is dropped, with the count dropped; per arm, the
trials passed with the Wilson interval, the tasks passed in any trial, the fail and unscored
counts, the reviews and blocked reviews, tokens, USD with its basis, and wall clock. What the
trial records do not hold is read from the runs' own logs, given the round's record
(``--round-record``, beneath the withheld root): the answer extraction's endings by name, the
attempts merged on the gate alone, attempts per subtask, and two shares of subtasks, those that
had their third attempt rejected and those that reached the queue with the budget the run recorded
spent (:func:`count_runs` says how each is read). The primary never depends on them: where a
run's log does not read, they are said as not read and the primary stands.

Usage: ``python analyse.py --arm ARM_TRIALS --reference VISIBLE_TRIALS --design VISIBLE_DESIGN
--round-record ROUND_RECORD``; it prints Markdown and exits 0, or one ``refused_because`` line and
exits 1.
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
from physgate.evaluation.per_role.report import ReportError, TrialRecord, parse_design
from physgate.evaluation.tiers.task import id_digest
from physgate.orchestrator.events import RunStarted

SEED = 20261124
DRAWS = 10_000
ARM = "reviewers_off"
MARK = "reviewers=off"
LABEL = f"paired:control_visible:harness-{ARM}"
SUITE = "control_visible"
#: A run's queue items file, in its run directory.
QUEUE = "queue.jsonl"
#: The queue's source of a subtask that reached it with its repair budget spent.
EXHAUSTED = "repair_budget_exhausted"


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
    tasks: Sequence[str],
) -> str:
    """The Markdown of the primary and the secondaries read from the trial records.

    ``tasks`` and ``trials`` are the visible design's; both arms hold exactly those tasks.

    Raises:
        AnalysisError: no verdict, with its reason.
    """
    try:
        arm_records = read_arm_records(arm_lines)
    except ReportError as exc:
        raise AnalysisError(str(exc.context.get("refused_because", "arm")), str(exc)) from None
    if any(r.ablation != MARK for r in arm_records):
        raise AnalysisError("not_the_arm", "an arm record is not the reviewers-off arm's")
    arm = _whole(arm_records, trials, "reviewers-off arm")
    reference = _whole(read_reference(reference_lines), trials, "reference arm")
    if set(arm) != set(tasks) or set(reference) != set(tasks) or len(set(tasks)) != len(tasks):
        # The denominator is the design's: a task absent from both files is a missing record,
        # never a smaller cell, and a task the design does not name is no task of the cell.
        raise AnalysisError(
            "tasks", f"the two arms do not hold the design's {len(tasks)} visible tasks"
        )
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
    return "\n".join(lines) + "\n"


def _lines(path: Path, reason: str) -> list[dict[str, Any]]:
    """A run's JSON-lines file, each line an object, or refused in fixed words."""
    try:
        lines = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    except (OSError, ValueError):
        raise AnalysisError(reason, "a run's log does not read") from None
    if not all(isinstance(x, dict) for x in lines):
        raise AnalysisError(reason, "a run's log holds a line that is no object")
    return lines


@dataclass
class RunCounts:
    """What one arm's runs' logs say, counted over its trials."""

    endings: Counter[str] = field(default_factory=Counter)
    #: The repair budgets the runs recorded on their opening lines.
    budgets: set[int] = field(default_factory=set)
    #: The denominator: subtasks that started an attempt numbered 1.
    subtasks: int = 0
    attempts: int = 0
    merged_on_the_gate: int = 0
    #: Share 1: a rejected attempt numbered 3 (a budget of three exhausted, or that would be).
    third_rejected: int = 0
    #: Share 2: reached the queue as ``repair_budget_exhausted``.
    exhausted: int = 0


def count_runs(entries: Iterable[Mapping[str, Any]]) -> RunCounts:
    """Each trial's extraction ending, and its run's attempts, read from its event log.

    The denominator is the subtasks that started at least one attempt (a line naming attempt 1).
    Per subtask: its attempts are the highest attempt number its lines name. It counts in the
    first share where its log holds a rejected attempt (``attempt_rejected``) numbered 3: it
    exhausted a budget of three, or would have. It counts in the second where it reached the
    queue with the run's budget spent: an ``escalated`` line whose item the run's queue
    (``queue.jsonl``) holds with the source ``repair_budget_exhausted``; an escalation of any other
    source is not counted. The budget is the ``repair_budget`` of the run's opening line, read by
    the loop's own reader (three where that line names none); at three the two shares are one.
    An attempt merged on the gate alone is a ``merged`` line whose attempt has a
    ``review_skipped`` line.

    Raises:
        AnalysisError: a run's log or queue does not read, or an escalation's item is not in it.
    """
    counts = RunCounts()
    for entry in entries:
        counts.endings[str(entry.get("answer"))] += 1
        run_dir = Path(str(entry["run_dir"]))
        events = _lines(run_dir / "events.jsonl", "events_unreadable")
        counts.budgets.add(_budget(events))
        last: dict[str, int] = {}
        skipped, merged, third, items = set(), set(), set(), {}
        for event in events:
            sub, attempt = event.get("subtask_id"), event.get("attempt")
            if isinstance(sub, str) and isinstance(attempt, int) and not isinstance(attempt, bool):
                last[sub] = max(last.get(sub, 0), attempt)
            kind = event.get("kind")
            if kind == "review_skipped":
                skipped.add((sub, attempt))
            elif kind == "merged":
                merged.add((sub, attempt))
            elif kind == "attempt_rejected" and attempt == 3:  # noqa: PLR2004 - the registered 3
                third.add(sub)
            elif kind == "escalated":
                items[str(event.get("item_id"))] = sub
        started = {sub for sub in last if _names_attempt_one(events, sub)}
        counts.subtasks += len(started)
        counts.attempts += sum(last[sub] for sub in started)
        counts.merged_on_the_gate += len(merged & skipped)
        counts.third_rejected += len(third & started)
        counts.exhausted += len(_exhausted(run_dir, items) & started)
    return counts


def _budget(events: Sequence[Mapping[str, Any]]) -> int:
    """The budget the run ran under, read from its first line by the loop's own reader.

    The line is held to the run's opening line as the loop writes it: a budget no code writes is
    refused, and a line that names none ran under three.
    """
    if not events:
        raise AnalysisError("events_unreadable", "a run's event log has no opening line")
    try:
        return RunStarted.model_validate_json(json.dumps(events[0])).budget
    except ValidationError:
        raise AnalysisError("events_unreadable", "a run's opening line does not read") from None


def _names_attempt_one(events: Sequence[Mapping[str, Any]], sub: str) -> bool:
    return any(e.get("subtask_id") == sub and e.get("attempt") == 1 for e in events)


def _exhausted(run_dir: Path, items: Mapping[str, object]) -> set[object]:
    """The subtasks whose escalation's item the run's queue holds as a spent budget."""
    if not items:
        return set()
    queue = _lines(run_dir / QUEUE, "queue_unreadable")
    sources = {str(x.get("item_id")): x.get("source") for x in queue if x.get("kind") == "item"}
    if any(item not in sources for item in items):
        raise AnalysisError("queue_unreadable", "an escalation's item is not in the run's queue")
    return {sub for item, sub in items.items() if sources[item] == EXHAUSTED}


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
        budgets = ", ".join(str(b) for b in sorted(c.budgets))
        lines.append(
            f"- {name}, from the runs' logs (B = {budgets}): extraction endings {endings}; "
            f"{c.merged_on_the_gate} attempts merged on the gate alone; "
            f"{per:.2f} attempts per subtask over {c.subtasks} subtasks; "
            f"{c.third_rejected}/{c.subtasks} had their third attempt rejected; "
            f"{c.exhausted}/{c.subtasks} reached the queue with the repair budget spent "
            f"({EXHAUSTED})."
        )
    return lines


#: Said in place of the secondaries read from the runs' logs where any of them does not read.
NOT_READ = (
    "- Not read: the runs' logs did not read, so the answer extraction's endings by name, the "
    "attempts merged on the gate alone, attempts per subtask and the two shares of the repair "
    "budget's use are not given. The primary above does not depend on them."
)


def log_secondaries(record: Mapping[str, Any]) -> list[str]:
    """:func:`log_lines`, or the one line that says they were not read; never raises.

    All or nothing: a figure of one arm is not printed where the other's logs did not read.
    """
    try:
        return log_lines(record)
    except (AnalysisError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return [NOT_READ]


def read_round_record(path: Path) -> dict[str, Any]:
    """The round's own record, or no verdict: without it, whether the arm was dropped is unknown.

    Raises:
        AnalysisError: it does not read, names no such arm, or says the arm was dropped.
    """
    try:
        record: object = json.loads(path.read_bytes())
    except (OSError, ValueError):
        raise AnalysisError("round_record", "the round's record does not read") from None
    if not isinstance(record, dict):
        raise AnalysisError("round_record", "the round's record is no object")
    arms = record.get("arms")
    mine = arms.get(ARM) if isinstance(arms, dict) else None
    if not isinstance(mine, dict) or "dropped" not in mine:
        raise AnalysisError("round_record", "the round's record names no reviewers-off arm")
    dropped = mine["dropped"]
    if isinstance(dropped, dict) and dropped.get("kind") == "arm_dropped":
        raise AnalysisError("arm_dropped", "the round's record says the arm was dropped")
    if dropped is not None:
        # The output directory's summary counts the drop as a number: it is not the record.
        raise AnalysisError("round_record", "the record's drop is not the round record's line")
    return record


def read_design(path: Path) -> tuple[tuple[str, ...], int]:
    """The visible suite's tasks and trials, from the design file.

    Raises:
        AnalysisError: the file does not read, is no design, or has no visible suite.
    """
    try:
        design = parse_design(path.read_bytes())
    except (OSError, ReportError):
        raise AnalysisError("design", "the design does not read as one") from None
    suite = next((s for s in design.suites if s.name == SUITE), None)
    if suite is None:
        raise AnalysisError("design", f"the design has no suite {SUITE}")
    return suite.tasks, suite.trials


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: the figures, or one refusal line naming why there is no verdict."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--arm", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument(
        "--design", type=Path, required=True, help="the visible design: its tasks and trials"
    )
    parser.add_argument(
        "--round-record",
        type=Path,
        required=True,
        help="the round's record beneath the withheld root: the drop, and the runs' logs",
    )
    args = parser.parse_args(argv)
    try:
        record = read_round_record(args.round_record)
        tasks, trials = read_design(args.design)
        try:
            arm_lines = args.arm.read_text().splitlines()
            reference_lines = args.reference.read_text().splitlines()
        except OSError:
            raise AnalysisError("trials_unreadable", "a trial file does not read") from None
        # The primary first, from the two trial files and the design alone.
        text = analyse(arm_lines, reference_lines, trials=trials, tasks=tasks)
    except AnalysisError as exc:
        print(json.dumps({"refused_because": exc.reason, "no_verdict": str(exc)}, sort_keys=True))
        return 1
    # The primary is written before any run's log is read.
    sys.stdout.write(text)
    sys.stdout.flush()
    sys.stdout.write("\n".join(log_secondaries(record)) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
