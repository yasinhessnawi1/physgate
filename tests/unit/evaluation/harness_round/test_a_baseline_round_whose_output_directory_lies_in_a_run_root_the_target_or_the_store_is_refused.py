"""A baseline round whose output directory lies in a run root, the target or the store is refused.

A round's directory holds its finished visible trials, each a session's whole place. Beneath a
registered run root the exposure scan walks it as it walks a run, and a real client's own files
lie deeper than that walk reads: the register then reads as unreadable for every later place.
Beneath the target or the store, any held-out root of it included, it leaves them unclean. The
harness round refuses its own output directory there before its first trial; the baseline round
does the same, by the same name, before it makes anything.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from round_rig import PRICES, Rig, StandInArm, make_rig, setup_for
from test_a_held_out_raw_trial_leaves_the_register_readable_for_the_next_place import (
    _first_place,
    _score,
)

from physgate.evaluation.baseline.runner import BaselineError, run_baseline
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.tiers.store import withheld_root


@pytest.fixture
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    # A directory of its own, not named after the row: a run root's path names nothing it holds.
    return make_rig(tmp_path_factory.mktemp("rig"))


def _where(rig: Rig, inside: str) -> Path:
    return {
        "run root": rig.run_root,
        "a directory in the run root": rig.run_root / "rounds",
        "target": rig.target,
        "store": rig.made.store,
        "held-out root": withheld_root(rig.made.store, "control"),
    }[inside]


@pytest.mark.parametrize(
    "inside", ["run root", "a directory in the run root", "target", "store", "held-out root"]
)
def test_a_baseline_round_s_output_directory_there_is_refused_before_anything_is_made(
    rig: Rig, inside: str
) -> None:
    runs = _first_place(rig)
    out = _where(rig, inside) / "raw-out"
    arm = StandInArm()
    refused: Exception | None = None
    try:
        run_baseline(
            store=rig.made.store,
            role="control",
            version=rig.made.version,
            runs=runs,
            out=out,
            setup_for=setup_for,
            score=_score,
            prices=load_price_sheet(PRICES),
            arm=arm,
            sleep=lambda _s: None,
        )
    except Exception as exc:  # noqa: BLE001 - whatever it is, it is held to the refusal below
        refused = exc
    assert isinstance(refused, BaselineError), f"a round was run in its {inside}: {refused!r}"
    assert refused.context["refused_because"] == "out_misplaced", refused.context
    # Said by the kind of place, never by its path; a held-out root of the store lies in it.
    kind = {"a directory in the run root": "run root", "held-out root": "store"}.get(inside, inside)
    assert f"lies in a {kind};" in str(refused) and str(rig.root) not in str(refused)
    assert arm.calls == [] and not out.exists() and not out.parent.joinpath("rounds").exists()


def test_a_round_beside_them_runs(rig: Rig) -> None:
    runs = _first_place(rig)
    run_baseline(
        store=rig.made.store,
        role="control",
        version=rig.made.version,
        runs=runs,
        out=rig.root / "raw",
        setup_for=setup_for,
        score=_score,
        prices=load_price_sheet(PRICES),
        arm=StandInArm(),
        sleep=lambda _s: None,
    )
    assert (rig.root / "raw" / "ledger.jsonl").is_file()
