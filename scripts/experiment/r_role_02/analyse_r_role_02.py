"""R-ROLE-02's figures: the harness against bare Claude Code and against skills off, per task.

Adapted from R-ABL-01's ``scripts/experiment/r_abl_01/analyse.py`` (the arm's name and mark
``skills_off`` / ``skills=off`` in place of ``reviewers_off`` / ``reviewers=off``), for a cell
run in slices: each slot's round wrote its own files, so the records are read from every slot's
base (``--slot DIR``, once per slot), and a task counts where all three arms hold its one trial.

What is read from each slot's base, through the code's own readers:

- the harness records, ``round/visible.trials.jsonl``: a record with no ablation mark and the
  arm ``harness`` (any other line of the file is set aside);
- the skills-off records, ``round/ablation.skills_off.trials.jsonl``, through the one reader of
  an arm's records (:func:`physgate.evaluation.per_role.assemble.read_arm_records`); each must
  carry the mark ``skills=off``;
- the raw records, ``raw/*/trials.jsonl``: records of the arm ``raw``, a once-more round's
  (``raw/<place>-once-more/``) among them.

**N.** The tasks of the visible design (``--design``, the file ``physgate per-role design``
wrote for ``control_visible`` at one trial) that hold exactly one record, not excluded, of each
of the three arms, over every slot. An excluded line beside one counted record of the same task
(an entry run once more) leaves the counted record as the task's. A task with no counted record,
or more than one, in any arm is left out of N and counted by its cause. Nothing else is left
out.

**The two primaries.** For each task ``t`` of N, in the order of the digests of the tasks' ids,
``p_arm(t)`` is 1 where the arm's trial passed and 0 otherwise. ``D_raw`` is the mean of
``p_harness(t) - p_raw(t)``; ``D_skills`` the mean of ``p_harness(t) - p_skills_off(t)``. Each
interval is the task-cluster percentile bootstrap of
:func:`physgate.evaluation.gaps.stats.cluster_bootstrap`: one group, the per-task differences in
that order, the group's mean, seed 20261124, labels ``paired:control_visible:harness-raw`` and
``paired:control_visible:harness-skills_off``, 10,000 draws. Each end is printed in points to one
decimal and read as printed (``+0.0`` and ``-0.0`` are 0).

**The readings,** fixed before any outcome is read: for each contrast, *supported* where the
lower end is above 0 (the harness raises the pass rate over the other arm); *not resolved* where
the interval holds 0; *reversed* where the upper end is below 0 (the other arm passes more),
said with the count of harness trials over N that ended blocked for a person. No verdict where N
is 0, or the arm's record says it was dropped before any of its trials ran.

**Ended blocked for a person** is a trial with at least one review blocked (``review.blocked``
above 0), as R-ROLE-01's and R-ABL-01's readers count it: no person answers a blocked review in
a measured run, so the trial ends there.

**Beside them, never a verdict:** per arm, the trials passed with the Wilson interval, the fail
and unscored counts, reviews and blocked reviews, tokens, USD with its basis, and wall clock; the
count of harness trials over N that ended blocked for a person; the tasks left out of N by cause;
the two differences over the tasks no harness trial of which ended blocked for a person.

Usage: ``python analyse_r_role_02.py --design DESIGN --slot DIR [--slot DIR ...]``; it prints
Markdown and exits 0, or one ``refused_because`` line and exits 1. Run it at the run branch's
commit: the runs' logs name the branch's repair budget, which master's reader refuses.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from physgate.evaluation.gaps.stats import cluster_bootstrap, wilson
from physgate.evaluation.per_role.assemble import ExcludedTrial, read_arm_records
from physgate.evaluation.per_role.report import ReportError, TrialRecord, parse_design
from physgate.evaluation.tiers.task import id_digest

SEED = 20261124
DRAWS = 10_000
ARM = "skills_off"
MARK = "skills=off"
SUITE = "control_visible"
ARMS = ("harness", "raw", ARM)
LABELS = {
    "raw": "paired:control_visible:harness-raw",
    ARM: f"paired:control_visible:harness-{ARM}",
}
WORDS = {"raw": "bare Claude Code (raw)", ARM: "skills off"}


class AnalysisError(Exception):
    """No figure can be computed, for the reason named."""

    def __init__(self, reason: str, words: str) -> None:
        """Name the reason and the words."""
        super().__init__(words)
        self.reason = reason


def points(value: float) -> str:
    """A fraction as the per-role report prints a difference: points to one decimal, signed."""
    return f"{100.0 * value:+.1f}"


def _parse(line: str, number: int, what: str) -> TrialRecord | ExcludedTrial:
    try:
        raw = json.loads(line)
        model = ExcludedTrial if "reason" in raw and "outcome" not in raw else TrialRecord
        return model.model_validate_json(line)
    except (ValueError, TypeError, ValidationError):
        raise AnalysisError("trials_unreadable", f"{what} line {number} is no record") from None


def read_harness(lines: Iterable[str]) -> list[TrialRecord | ExcludedTrial]:
    """The harness records of a slot's visible cell: no ablation mark, the raw arm's set aside."""
    out: list[TrialRecord | ExcludedTrial] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        record = _parse(line, number, "harness")
        if isinstance(record, TrialRecord) and record.ablation is not None:
            raise AnalysisError("ablation_record", f"harness line {number} is an arm's record")
        if isinstance(record, ExcludedTrial) or record.arm == "harness":
            out.append(record)
    return out


def read_raw(lines: Iterable[str]) -> list[TrialRecord | ExcludedTrial]:
    """A raw round's records: the arm ``raw`` only."""
    out: list[TrialRecord | ExcludedTrial] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        record = _parse(line, number, "raw")
        if isinstance(record, ExcludedTrial) or record.arm == "raw":
            out.append(record)
    return out


def read_arm(lines: Iterable[str]) -> list[TrialRecord | ExcludedTrial]:
    """The skills-off records, each with the arm's mark."""
    try:
        records: list[TrialRecord | ExcludedTrial] = list(read_arm_records(lines))
    except ReportError as exc:
        raise AnalysisError(str(exc.context.get("refused_because", "arm")), str(exc)) from None
    if any(isinstance(r, TrialRecord) and r.ablation != MARK for r in records):
        raise AnalysisError("not_the_arm", "an arm record is not the skills-off arm's")
    return records


def _task_of(record: TrialRecord | ExcludedTrial) -> str | None:
    return getattr(record, "task", None)


def by_task(
    records: Sequence[TrialRecord | ExcludedTrial], tasks: set[str]
) -> tuple[dict[str, TrialRecord], Counter[str]]:
    """Each task's one counted record, and the causes of the tasks left out, by cause."""
    seen: dict[str, list[TrialRecord | ExcludedTrial]] = {}
    for record in records:
        task = _task_of(record)
        if task is None:
            raise AnalysisError("excluded_unnamed", "an excluded record names no task")
        if task not in tasks:
            raise AnalysisError("tasks", "a record names a task the design does not")
        if isinstance(record, TrialRecord) and record.suite != SUITE:
            raise AnalysisError("suite", f"a record is not of {SUITE}")
        seen.setdefault(task, []).append(record)
    kept: dict[str, TrialRecord] = {}
    left: Counter[str] = Counter()
    for task, found in seen.items():
        # An entry excluded and then run once more (a raw round's ``--rerun-of``) leaves its
        # excluded line and the once-more's record: the one counted record is the task's.
        counted = [r for r in found if isinstance(r, TrialRecord)]
        if len(counted) > 1:
            left["repeated"] += 1
        elif not counted:
            left["excluded"] += 1
        else:
            kept[task] = counted[0]
    left["missing"] += len(tasks - set(seen))
    return kept, left


def _passed(record: TrialRecord) -> float:
    return 1.0 if record.outcome == "pass" else 0.0


def _mean(sample: Sequence[Sequence[float]]) -> float:
    return statistics.fmean(sample[0])


def paired(
    harness: Mapping[str, TrialRecord],
    other: Mapping[str, TrialRecord],
    order: Sequence[str],
    arm: str,
) -> tuple[float, tuple[float, float]]:
    """``D`` and its interval, over ``order``."""
    d = [_passed(harness[t]) - _passed(other[t]) for t in order]
    return statistics.fmean(d), cluster_bootstrap(
        [d], _mean, seed=SEED, label=LABELS[arm], draws=DRAWS
    )


def reading(low: float, high: float, blocked: int) -> str:
    """A primary's reading, each end read as printed; a reversed one with the blocked count."""
    if points(low) not in ("+0.0", "-0.0") and low > 0:
        return "supported: the harness raises the pass rate"
    if points(high) not in ("+0.0", "-0.0") and high < 0:
        return (
            "reversed: the other arm passes more "
            f"({blocked} harness trials ended blocked for a person)"
        )
    return "not resolved"


def ended_blocked(records: Mapping[str, TrialRecord], order: Sequence[str]) -> set[str]:
    """The tasks whose trial ended blocked for a person: at least one review blocked in it.

    As R-ROLE-01's and R-ABL-01's readers count it: a review blocked for a person is never
    answered in a measured run, so the trial ends there.
    """
    return {t for t in order if (r := records[t].review) is not None and r.blocked > 0}


def _arm_line(name: str, flat: Sequence[TrialRecord]) -> str:
    passed = sum(r.outcome == "pass" for r in flat)
    low_w, high_w = wilson(passed, len(flat)) if flat else (0.0, 0.0)
    usd = sum((Decimal(str(r.cost.usd)) for r in flat), Decimal(0))
    bases = sorted({str(r.cost.basis) for r in flat})
    reviews = sum(r.review.reviews for r in flat if r.review)
    blocked = sum(r.review.blocked for r in flat if r.review)
    return (
        f"- {name}: {passed}/{len(flat)} trials passed [{100 * low_w:.1f}, {100 * high_w:.1f}] %; "
        f"{sum(r.outcome == 'fail' for r in flat)} fail, "
        f"{sum(r.outcome == 'unscored' for r in flat)} unscored; {reviews} reviews, {blocked} "
        f"blocked; {sum(r.cost.tokens for r in flat)} tokens, USD {usd:.2f} "
        f"({', '.join(bases) or 'none'}); {sum(r.wall_clock_s for r in flat) / 3600:.2f} h."
    )


def analyse(
    harness: Sequence[TrialRecord | ExcludedTrial],
    raw: Sequence[TrialRecord | ExcludedTrial],
    arm: Sequence[TrialRecord | ExcludedTrial],
    tasks: Sequence[str],
) -> str:
    """The Markdown of both primaries and the secondaries."""
    design = set(tasks)
    if len(design) != len(tasks):
        raise AnalysisError("design", "the design names a task twice")
    kept: dict[str, dict[str, TrialRecord]] = {}
    left: dict[str, Counter[str]] = {}
    for name, records in (("harness", harness), ("raw", raw), (ARM, arm)):
        kept[name], left[name] = by_task(records, design)
    complete = set(kept["harness"]) & set(kept["raw"]) & set(kept[ARM])
    order = sorted(complete, key=id_digest)
    if not order:
        raise AnalysisError("no_task_complete", "no task holds a counted trial of all three arms")
    lines = [
        f"# R-ROLE-02: N = {len(order)} of {len(tasks)} visible tasks complete in all three arms",
        "",
        f"Task-cluster bootstrap, {DRAWS} draws, seed {SEED}; one trial a task and arm.",
        "",
        "| Paired, per task | Difference | Task-cluster bootstrap 95 % | Reading |",
        "|---|---|---|---|",
    ]
    blocked = ended_blocked(kept["harness"], order)
    for other in ("raw", ARM):
        d, (low, high) = paired(kept["harness"], kept[other], order, other)
        lines.append(
            f"| harness - {WORDS[other]} (`{LABELS[other]}`) | {points(d)} points | "
            f"[{points(low)}, {points(high)}] points | {reading(low, high, len(blocked))} |"
        )
    lines += ["", "## Beside the primaries, never a verdict", ""]
    lines.append(
        f"- Harness trials over N that ended blocked for a person (a review blocked): "
        f"{len(blocked)} of {len(order)}."
    )
    for name in ARMS:
        causes = ", ".join(f"{k} {v}" for k, v in sorted(left[name].items()) if v) or "none"
        lines.append(f"- Tasks of the design without a counted {name} trial: {causes}.")
    rest = [t for t in order if t not in blocked]
    for other in ("raw", ARM):
        if rest:
            d, (low, high) = paired(kept["harness"], kept[other], rest, other)
            lines.append(
                f"- harness - {WORDS[other]} without the {len(blocked)} tasks whose harness "
                f"trial ended blocked for a person: {points(d)} points [{points(low)}, "
                f"{points(high)}] over {len(rest)} tasks."
            )
    for name in ARMS:
        lines.append(_arm_line(name, [kept[name][t] for t in order]))
    return "\n".join(lines) + "\n"


def read_design(path: Path) -> tuple[str, ...]:
    """The visible suite's tasks, from the design file, at one trial."""
    try:
        design = parse_design(path.read_bytes())
    except (OSError, ReportError):
        raise AnalysisError("design", "the design does not read as one") from None
    suite = next((s for s in design.suites if s.name == SUITE), None)
    if suite is None or suite.trials != 1:
        raise AnalysisError("design", f"the design has no one-trial suite {SUITE}")
    return tuple(suite.tasks)


def _read(path: Path) -> list[str]:
    try:
        return path.read_text().splitlines()
    except FileNotFoundError:
        return []
    except OSError:
        raise AnalysisError("trials_unreadable", "a trial file does not read") from None


def main(argv: Sequence[str] | None = None) -> int:
    """The command line: the figures, or one refusal line naming why there is no verdict."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--slot", type=Path, action="append", required=True)
    args = parser.parse_args(argv)
    try:
        tasks = read_design(args.design)
        harness: list[TrialRecord | ExcludedTrial] = []
        raw: list[TrialRecord | ExcludedTrial] = []
        arm: list[TrialRecord | ExcludedTrial] = []
        for slot in args.slot:
            harness += read_harness(_read(slot / "round" / "visible.trials.jsonl"))
            arm += read_arm(_read(slot / "round" / f"ablation.{ARM}.trials.jsonl"))
            for trials in sorted((slot / "raw").glob("*/trials.jsonl")):
                raw += read_raw(_read(trials))
        text = analyse(harness, raw, arm, tasks)
    except AnalysisError as exc:
        print(json.dumps({"refused_because": exc.reason, "no_verdict": str(exc)}, sort_keys=True))
        return 1
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
