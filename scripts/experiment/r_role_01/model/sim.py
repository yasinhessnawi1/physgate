"""What a paired design of a few tasks and trials can show: a small model, not data.

R-ROLE-01 reads its primary from the held-out paired difference, harness minus raw, in mean
per-task pass rate, with a task-cluster percentile bootstrap; R-ABL-01 reads its own the same
way on the visible tasks. This model asks, before any trial runs, how often such a reading is
supported when the arms truly differ by a given amount, and how often it is when they do not.

**The model, every choice of it explicit.**

- A scenario gives each task a base rate ``r`` for the reference arm (raw for R-ROLE-01, reviewers
  off for R-ABL-01) and a shift ``s``; the other arm's rate on the task is ``min(1, r + s)``. The
  **realised mean difference** is the mean over tasks of that rate minus ``r``, after the cap at 1:
  it is printed, since a shift on a task already near 1 is partly lost.
- Three families of base rates, each spread over the tasks in a fixed pattern:
  ``spread`` (``r_t = (t + 0.5) / n``, evenly over the interval), ``half`` (every ``r_t = 0.5``) and
  ``ends`` (the first ``ceil(n / 2)`` tasks at 0.05, the rest at 0.95: most tasks near 0 or 1).
- Trials are independent: each arm's passes on a task are a binomial draw of its rate over the
  trials. That is the model's main simplification; trials on one task are not independent in a
  real run, which is why the registered interval resamples tasks whole.
- The interval is the **ideal** task-cluster bootstrap: the exact distribution of the mean of ``n``
  per-task differences drawn with replacement, computed rather than sampled, and read at the two
  quantiles the registered Monte Carlo rule's indices stand for (floor(0.025 B) and
  ceil(0.975 B) - 1 of B sorted means: the smallest mean whose cumulative probability reaches
  0.0251, and the smallest that reaches 0.975, at B = 10,000). The registered interval is a
  Monte Carlo draw of this distribution under one fixed seed, so at a borderline result the two
  can differ by one step.
- A reading is **supported** where the lower end is above 0, and **contradicted** where the upper
  end is below 0. A real end is a multiple of 1 / (tasks x trials), so no end other than 0 prints
  as 0.0 and the printed reading is the exact one.
- Each cell is ``replications`` simulated experiments, from ``random.Random`` seeded by the
  model's seed and the cell's own label, so a cell's figure does not depend on which others run.

The model's output is committed beside it and the criteria's tables are checked against that
output before they are frozen; the model is never tuned to a table.

Usage: ``python sim.py [--tasks N ...] [--trials K ...] [--replications R] [--seed S]
[--json FILE]``; with no option it runs the registered grid and prints a Markdown table.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from fractions import Fraction
from functools import cache
from pathlib import Path

#: The registered Monte Carlo bootstrap's draws, whose index rule the ideal interval reads.
DRAWS = 10_000
#: The cumulative probabilities the indices floor(0.025 B) and ceil(0.975 B) - 1 stand for.
LOWER_REACH = Fraction(math.floor(0.025 * DRAWS) + 1, DRAWS)
UPPER_REACH = Fraction(math.ceil(0.975 * DRAWS), DRAWS)
FAMILIES = ("spread", "half", "ends")
SHIFTS = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)
#: The registered designs: R-ROLE-01's held-out cell (7 counted tasks at 3 trials, or 2 by its
#: time rule) and R-ABL-01's visible cell (8 tasks at 2 trials, or 1 at a one-trial rung).
TASKS = (7, 8)
TRIALS = (1, 2, 3)
REPLICATIONS = 10_000
SEED = 20261204


@dataclass(frozen=True)
class Cell:
    """One design and one scenario, and how its simulated readings came out."""

    family: str
    tasks: int
    trials: int
    shift: float
    realised: float
    replications: int
    supported: float
    contradicted: float


def base_rates(family: str, tasks: int) -> list[float]:
    """The reference arm's rate on each task, for one family of base rates."""
    if family == "spread":
        return [(t + 0.5) / tasks for t in range(tasks)]
    if family == "half":
        return [0.5] * tasks
    if family == "ends":
        low = math.ceil(tasks / 2)
        return [0.05] * low + [0.95] * (tasks - low)
    msg = f"no family of base rates is named {family!r}"
    raise ValueError(msg)


def shifted(rates: Sequence[float], shift: float) -> list[float]:
    """The other arm's rate on each task: the base rate plus the shift, capped at 1."""
    return [min(1.0, r + shift) for r in rates]


@cache
def ideal_interval(numerators: tuple[int, ...], trials: int) -> tuple[Fraction, Fraction]:
    """The ideal bootstrap interval of the mean of per-task differences, read as registered.

    ``numerators`` are the per-task differences times ``trials`` (each an integer from
    ``-trials`` to ``trials``), sorted so equal multisets share one computation. The mean of a
    resample is its numerators' sum over ``tasks x trials``; its exact distribution is the
    ``tasks``-fold convolution of the empirical distribution of the numerators.
    """
    n = len(numerators)
    weights: dict[int, int] = {}
    for value in numerators:
        weights[value] = weights.get(value, 0) + 1
    sums: dict[int, int] = {0: 1}
    for _ in range(n):
        following: dict[int, int] = {}
        for total, ways in sums.items():
            for value, count in weights.items():
                following[total + value] = following.get(total + value, 0) + ways * count
        sums = following
    whole = n**n
    lower = upper = None
    reached = 0
    for total in sorted(sums):
        reached += sums[total]
        if lower is None and Fraction(reached, whole) >= LOWER_REACH:
            lower = total
        if upper is None and Fraction(reached, whole) >= UPPER_REACH:
            upper = total
            break
    assert lower is not None and upper is not None  # the cumulative sum reaches 1
    return Fraction(lower, n * trials), Fraction(upper, n * trials)


def _passes(rng: random.Random, rate: float, trials: int) -> int:
    return sum(rng.random() < rate for _ in range(trials))


def run_cell(
    family: str, tasks: int, trials: int, shift: float, *, replications: int, seed: int
) -> Cell:
    """Simulate one design under one scenario and count its readings."""
    reference = base_rates(family, tasks)
    other = shifted(reference, shift)
    label = f"{seed}:{family}:{tasks}:{trials}:{shift:.3f}"
    rng = random.Random(label)  # noqa: S311 - a seeded model, not a secret
    supported = contradicted = 0
    for _ in range(replications):
        numerators = tuple(
            sorted(
                _passes(rng, o, trials) - _passes(rng, r, trials)
                for r, o in zip(reference, other, strict=True)
            )
        )
        low, high = ideal_interval(numerators, trials)
        supported += low > 0
        contradicted += high < 0
    realised = sum(o - r for r, o in zip(reference, other, strict=True)) / tasks
    return Cell(
        family=family,
        tasks=tasks,
        trials=trials,
        shift=shift,
        realised=realised,
        replications=replications,
        supported=supported / replications,
        contradicted=contradicted / replications,
    )


def grid(
    *,
    tasks: Sequence[int] = TASKS,
    trials: Sequence[int] = TRIALS,
    shifts: Sequence[float] = SHIFTS,
    families: Sequence[str] = FAMILIES,
    replications: int = REPLICATIONS,
    seed: int = SEED,
) -> list[Cell]:
    """Every cell of the grid, in a fixed order."""
    return [
        run_cell(f, n, k, s, replications=replications, seed=seed)
        for n in tasks
        for k in trials
        for f in families
        for s in shifts
    ]


def table(cells: Sequence[Cell], *, seed: int) -> str:
    """The cells as one Markdown table, with the model's settings above it."""
    lines = [
        "# What the paired design can show: the model's output",
        "",
        f"Seed {seed}; {cells[0].replications if cells else 0} replications per cell; "
        "ideal task-cluster bootstrap read at the registered indices of "
        f"{DRAWS} draws. Not data.",
        "",
        "| Tasks | Trials | Base rates | Shift | Realised mean difference | "
        "Supported (lower end > 0) | Contradicted (upper end < 0) |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in cells:
        lines.append(
            f"| {c.tasks} | {c.trials} | {c.family} | {100 * c.shift:+.0f} points | "
            f"{100 * c.realised:+.1f} points | {c.supported:.3f} | {c.contradicted:.3f} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the grid named on the command line and print its table."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--tasks", type=int, action="append")
    parser.add_argument("--trials", type=int, action="append")
    parser.add_argument("--shift", type=float, action="append")
    parser.add_argument("--replications", type=int, default=REPLICATIONS)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    cells = grid(
        tasks=args.tasks or TASKS,
        trials=args.trials or TRIALS,
        shifts=args.shift or SHIFTS,
        replications=args.replications,
        seed=args.seed,
    )
    sys.stdout.write(table(cells, seed=args.seed))
    if args.json is not None:
        args.json.write_text(json.dumps([asdict(c) for c in cells], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
