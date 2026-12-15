"""A cell's slices are its registered order once, each unit as the whole order has it.

``--part K/N`` runs one slice of a cell's registered order: of its units (a harness trial, with
the ablation arm's trial of the same task and seed where an arm is given), every ``N``-th from
the ``K``-th. The ``N`` slices together are the whole order, each unit in exactly one, each in
the order and with the two places in the order the whole cell gives them, so ``N`` rounds on as
many machines run the cell once between them. A slice is held to the registered order alone,
and it is part of the inputs a resume is held to.
"""

from __future__ import annotations

from typing import Any

import pytest
from round_rig import Rig, make_rig

from physgate.evaluation.harness_round import (
    Ablation,
    RoundError,
    _inputs_record,
    _order,
    version_tasks,
)


def _places(rig: Rig, **changes: Any) -> list[tuple[str, int, int, str | None]]:  # noqa: ANN401
    inputs = rig.inputs(tasks=None, trials=2, order_seed=1124, **changes)
    found = version_tasks(inputs.store, "control", inputs.version)
    return [(p.brief_sha256, p.trial, p.seed, p.arm) for p in _order(inputs, found, frozenset())]


@pytest.mark.parametrize("with_arm", [False, True], ids=["harness alone", "with an arm"])
def test_the_slices_of_a_cell_are_its_order_once_each_unit_as_the_whole_order_has_it(
    tmp_path: Any, with_arm: bool
) -> None:
    rig = make_rig(tmp_path)
    arm = {"ablation": Ablation("reviewers_off", rig.arm_params())} if with_arm else {}
    whole = _places(rig, **arm)
    size = 2 if with_arm else 1
    units = [whole[i : i + size] for i in range(0, len(whole), size)]
    assert len(units) >= 3
    for n in (1, 2, 3):
        slices = [_places(rig, part=(k, n), **arm) for k in range(n)]
        for k, got in enumerate(slices):
            assert got == [place for unit in units[k::n] for place in unit]
        assert sorted(map(repr, (p for got in slices for p in got))) == sorted(map(repr, whole))


def test_a_slice_outside_the_registered_order_is_refused(tmp_path: Any) -> None:
    rig = make_rig(tmp_path)
    inputs = rig.inputs(part=(0, 2))
    found = version_tasks(inputs.store, "control", inputs.version)
    with pytest.raises(RoundError) as refused:
        _order(inputs, found, frozenset())
    assert refused.value.context.get("refused_because") == "part_needs_order"


def test_a_slice_is_held_in_the_inputs_and_a_whole_cell_is_held_as_it_always_was(
    tmp_path: Any,
) -> None:
    rig = make_rig(tmp_path)
    whole = _inputs_record(rig.inputs(order_seed=1124), "0" * 40, "0" * 64)
    part = _inputs_record(rig.inputs(order_seed=1124, part=(1, 3)), "0" * 40, "0" * 64)
    assert "part" not in whole
    assert part.pop("part") == [1, 3]
    assert part == whole


def test_a_slice_with_its_arm_runs_place_by_place_to_done_and_writes_what_the_analysis_reads(
    tmp_path: Any,
) -> None:
    from round_rig import SCORED

    from physgate.evaluation.harness_round import run_round

    def score(_task: Any, _answer: Any) -> dict[str, Any]:  # noqa: ANN401
        return dict(SCORED)

    rig = make_rig(tmp_path)
    inputs = rig.inputs(
        trials=1,
        tasks=None,
        seed_base=1,
        order_seed=1124,
        part=(1, 2),
        ablation=Ablation("reviewers_off", rig.arm_params()),
    )
    found = version_tasks(inputs.store, "control", inputs.version)
    places = len(_order(inputs, found, frozenset()))
    assert places >= 2 and places % 2 == 0
    status, arms = "", []
    for place in range(places):
        status, summary = run_round(
            inputs,
            driver=rig.driver(),
            scorer=score,
            sleep=lambda _: None,
            only=place,
            resume=place > 0,
        )
        arms.append(summary["trial"]["arm"])
    assert status == "done"
    assert sorted(arms) == ["ablation"] * (places // 2) + ["harness"] * (places // 2)
    out = rig.root / "out"
    harness = (out / "visible.trials.jsonl").read_text().splitlines()
    arm = (out / "ablation.reviewers_off.trials.jsonl").read_text().splitlines()
    assert len(harness) == len(arm) == places // 2
