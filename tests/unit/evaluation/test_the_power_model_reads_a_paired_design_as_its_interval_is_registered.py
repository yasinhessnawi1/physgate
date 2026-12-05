"""The power model behind R-ROLE-01's and R-ABL-01's tables reads an interval as the report does.

The model replaces the registered Monte Carlo bootstrap by its ideal: the exact distribution of
a resample's mean, read at the cumulative probabilities the registered indices stand for. These
rows hold it to the report's own bootstrap (within one step of the grid on random multisets, and
exactly on the registration's worked figure), to its stated scenario families and cap, and to
being the same figure for the same seed whatever else runs.
"""

from __future__ import annotations

import random
import statistics
import sys
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

import pytest

MODEL = Path(__file__).resolve().parents[3] / "scripts" / "experiment" / "r_role_01" / "model"
if str(MODEL) not in sys.path:
    sys.path.insert(0, str(MODEL))

import sim  # noqa: E402

from physgate.evaluation.gaps.stats import cluster_bootstrap  # noqa: E402


def _monte_carlo(numerators: tuple[int, ...], trials: int, label: str) -> tuple[float, float]:
    values = [n / trials for n in numerators]

    def mean(sample: Sequence[Sequence[float]]) -> float:
        return statistics.fmean(sample[0])

    return cluster_bootstrap([values], mean, seed=20261124, label=label, draws=sim.DRAWS)


def test_the_worked_figure_s_interval_is_the_report_s() -> None:
    # One more passing trial of three on each of three of seven tasks, tied elsewhere.
    low, high = sim.ideal_interval((0, 0, 0, 0, 1, 1, 1), 3)
    assert low == Fraction(1, 21), "the lower end is not one task's one trial"
    mc_low, mc_high = _monte_carlo((0, 0, 0, 0, 1, 1, 1), 3, "paired:control_held_out:harness-raw")
    assert f"{100 * float(low):+.1f}" == f"{100 * mc_low:+.1f}" == "+4.8"
    assert f"{100 * float(high):+.1f}" == f"{100 * mc_high:+.1f}"


@pytest.mark.parametrize(("tasks", "trials"), [(7, 3), (7, 2), (8, 2)])
def test_the_ideal_interval_is_within_one_step_of_the_registered_monte_carlo(
    tasks: int, trials: int
) -> None:
    rng = random.Random(f"model-check:{tasks}:{trials}")
    step = 1 / (tasks * trials)
    for case in range(12):
        numerators = tuple(sorted(rng.randint(-trials, trials) for _ in range(tasks)))
        low, high = sim.ideal_interval(numerators, trials)
        mc_low, mc_high = _monte_carlo(numerators, trials, f"check:{case}")
        assert abs(float(low) - mc_low) <= step + 1e-12, (numerators, low, mc_low)
        assert abs(float(high) - mc_high) <= step + 1e-12, (numerators, high, mc_high)


def test_each_family_spreads_its_base_rates_as_stated_and_the_shift_is_capped_at_one() -> None:
    assert sim.base_rates("spread", 4) == [0.125, 0.375, 0.625, 0.875]
    assert sim.base_rates("half", 3) == [0.5, 0.5, 0.5]
    assert sim.base_rates("ends", 7) == [0.05] * 4 + [0.95] * 3
    assert sim.shifted([0.5, 0.95], 0.3) == [0.8, 1.0]
    cell = sim.run_cell("ends", 7, 3, 0.3, replications=10, seed=1)
    assert cell.realised == pytest.approx((4 * 0.3 + 3 * 0.05) / 7)
    with pytest.raises(ValueError, match="no family"):
        sim.base_rates("skewed", 3)


def test_a_cell_is_the_same_for_its_seed_whatever_else_runs() -> None:
    alone = sim.run_cell("spread", 7, 3, 0.3, replications=300, seed=5)
    among = sim.grid(tasks=(7,), trials=(3,), shifts=(0.0, 0.3), replications=300, seed=5)
    assert alone in among
    assert sim.run_cell("spread", 7, 3, 0.3, replications=300, seed=6) != alone


def test_no_shift_is_seldom_supported_and_a_large_one_mostly_is() -> None:
    none = sim.run_cell("spread", 7, 3, 0.0, replications=2000, seed=3)
    large = sim.run_cell("spread", 7, 3, 0.5, replications=2000, seed=3)
    assert none.supported < 0.10 and none.contradicted < 0.10
    assert large.supported > 0.8
    assert none.realised == 0.0


def test_the_command_prints_one_row_a_cell_and_writes_its_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "cells.json"
    code = sim.main(
        [
            "--tasks",
            "7",
            "--trials",
            "3",
            "--shift",
            "0.2",
            "--replications",
            "50",
            "--json",
            str(out),
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    rows = [line for line in printed.splitlines() if line.startswith("| 7 | 3 |")]
    assert len(rows) == len(sim.FAMILIES)
    assert out.read_text().count('"family"') == len(sim.FAMILIES)
