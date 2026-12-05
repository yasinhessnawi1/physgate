"""R-ROLE-01's secondaries the per-role report does not print, from a cell's gathered records.

Read from the file ``physgate baseline gather`` wrote for one cell (its harness records and each
pair's one counted raw record), after the cell's report is written, and never a verdict:

- ``D`` and its interval over the tasks left when every (task, trial) pair in which either arm is
  unscored is dropped from both arms, with the count of pairs dropped. The interval is the
  report's rule (task-cluster bootstrap, seed 20261124, 10,000 draws) under its own label,
  ``paired:<suite>:harness-raw:without_unscored``, so it draws from a generator of its own;
- the unscored trials per arm;
- per arm, the trials that ended with a review blocked for a person (the raw arm has none);
- the exact one-sided sign-flip ``p`` over the per-task differences: the share of the 2^n sign
  assignments of the differences' sizes whose sum is at least the sum seen.

What the gathered records do not hold is said as not computed here: how each raw session ended
(the cap, the wall clock, or on its own), read from the raw records; and the harness arm's share
of subtasks that spent the repair budget, read from the runs' own logs.

The cell is held to the design's denominator: ``--tasks`` tasks, each with ``--trials`` trials of
each arm, or no figure is printed. A held-out cell's output is written beneath the withheld root
by whoever runs it; it never names a task.

The held-out cell's figures are Q1's: they print only once the time rule's second application
is committed (``--fills``, the counted fill file, with its ``rule_two`` set), so no figure of the
held-out cell is read before the last value the time rule sets.

Usage: ``python secondaries.py --gathered FILE --suite control_held_out --tasks 7 --trials 3
--fills FILE``.
"""

from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys
from collections.abc import Iterable, Sequence
from fractions import Fraction
from pathlib import Path

from physgate.evaluation.gaps.stats import cluster_bootstrap
from physgate.evaluation.per_role.report import ReportError, TrialRecord, parse_trials
from physgate.evaluation.tiers.task import id_digest

SEED = 20261124
DRAWS = 10_000
ARMS = ("harness", "raw")


class SecondariesError(Exception):
    """The cell is not whole, so no secondary is printed."""


def points(value: float) -> str:
    """A fraction as the per-role report prints a difference."""
    return f"{100.0 * value:+.1f}"


def by_task(
    records: Sequence[TrialRecord], *, suite: str, tasks: int, trials: int
) -> dict[str, dict[str, list[TrialRecord]]]:
    """The records by task and arm, each trial once, held to the design's denominator."""
    cell: dict[str, dict[str, dict[int, TrialRecord]]] = {}
    for record in records:
        if record.suite != suite or record.arm not in ARMS or record.ablation is not None:
            raise SecondariesError("a record is not of the cell's two arms")
        slots = cell.setdefault(record.task, {arm: {} for arm in ARMS})[record.arm]
        if record.trial >= trials or record.trial in slots:
            raise SecondariesError("a trial is repeated or not registered")
        slots[record.trial] = record
    if len(cell) != tasks or any(len(arms[a]) != trials for arms in cell.values() for a in ARMS):
        raise SecondariesError("the cell is not whole: its denominator is the design's")
    return {
        task: {arm: [arms[arm][i] for i in range(trials)] for arm in ARMS}
        for task, arms in cell.items()
    }


def _mean(sample: Sequence[Sequence[float]]) -> float:
    return statistics.fmean(sample[0])


def without_unscored(
    cell: dict[str, dict[str, list[TrialRecord]]], suite: str
) -> tuple[int, float, tuple[float, float]] | None:
    """Pairs dropped, and ``D`` with its interval over what is left; ``None`` if nothing is."""
    dropped = 0
    differences = []
    for task in sorted(cell, key=id_digest):
        pairs = list(zip(cell[task]["harness"], cell[task]["raw"], strict=True))
        kept = [(h, r) for h, r in pairs if "unscored" not in (h.outcome, r.outcome)]
        dropped += len(pairs) - len(kept)
        if kept:
            rate = [
                sum(x.outcome == "pass" for x in arm) / len(kept) for arm in zip(*kept, strict=True)
            ]
            differences.append(rate[0] - rate[1])
    if not differences:
        return None
    interval = cluster_bootstrap(
        [differences],
        _mean,
        seed=SEED,
        label=f"paired:{suite}:harness-raw:without_unscored",
        draws=DRAWS,
    )
    return dropped, statistics.fmean(differences), interval


def sign_flip_p(differences: Sequence[float]) -> Fraction:
    """The exact one-sided sign-flip ``p``: assignments whose sum is at least the sum seen."""
    sizes = [Fraction(d).limit_denominator(1000) for d in differences]
    seen = sum(sizes, Fraction(0))
    hits = sum(
        1
        for signs in itertools.product((1, -1), repeat=len(sizes))
        if sum((s * abs(d) for s, d in zip(signs, sizes, strict=True)), Fraction(0)) >= seen
    )
    return Fraction(hits, 2 ** len(sizes))


def secondaries(lines: Iterable[str], *, suite: str, tasks: int, trials: int) -> str:
    """The secondaries as Markdown, never naming a task."""
    try:
        records = parse_trials(lines)
    except ReportError as exc:
        raise SecondariesError(str(exc)) from None
    cell = by_task(records, suite=suite, tasks=tasks, trials=trials)
    order = sorted(cell, key=id_digest)

    def rate(task: str, arm: str) -> float:
        return sum(r.outcome == "pass" for r in cell[task][arm]) / trials

    differences = [rate(t, "harness") - rate(t, "raw") for t in order]
    p = sign_flip_p(differences)
    lines_out = [f"# R-ROLE-01 secondaries: {suite}", ""]
    left = without_unscored(cell, suite)
    if left is None:
        lines_out.append("- Without unscored pairs: every pair has an unscored trial, no figure.")
    else:
        dropped, d, (low, high) = left
        lines_out.append(
            f"- Without unscored pairs ({dropped} dropped): D {points(d)} points "
            f"[{points(low)}, {points(high)}]."
        )
    for arm in ARMS:
        flat = [r for t in order for r in cell[t][arm]]
        blocked = sum(1 for r in flat if r.review is not None and r.review.blocked)
        unscored = sum(r.outcome == "unscored" for r in flat)
        lines_out.append(f"- {arm}: {unscored} unscored; {blocked} ended with a review blocked.")
    lines_out += [
        f"- Exact one-sided sign-flip p over the {len(order)} per-task differences: "
        f"{p.numerator}/{p.denominator} ({float(p):.4f}).",
        "- Not computed from the gathered records: how each raw session ended (cap, wall clock, "
        "or its own end), from the raw records; the share of subtasks that spent the repair "
        "budget, from the runs' own logs.",
    ]
    return "\n".join(lines_out) + "\n"


#: The suite whose figures wait for the time rule's second application.
HELD_OUT_SUITE = "control_held_out"


def _rule_two_committed(fills: Path | None) -> bool:
    if fills is None:
        return False
    try:
        return json.loads(fills.read_bytes()).get("rule_two") is not None
    except (OSError, ValueError, AttributeError):
        return False


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: the secondaries, or one refusal line."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--gathered", type=Path, required=True)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--tasks", type=int, required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--fills", type=Path, help="the counted fill file, its rule_two set")
    args = parser.parse_args(argv)
    if args.suite == HELD_OUT_SUITE and not _rule_two_committed(args.fills):
        said = "the held-out cell's figures wait for the time rule's second application"
        print(json.dumps({"refused_because": "rule_two_not_committed", "error": said}))
        return 1
    try:
        text = secondaries(
            args.gathered.read_text().splitlines(),
            suite=args.suite,
            tasks=args.tasks,
            trials=args.trials,
        )
    except (SecondariesError, OSError) as exc:
        print(json.dumps({"refused_because": "cell", "error": str(exc)}, sort_keys=True))
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
