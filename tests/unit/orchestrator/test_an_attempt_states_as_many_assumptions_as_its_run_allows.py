"""An attempt states as many assumptions as its run allows (``limits.assumptions_per_change``).

Sixteen where the run names none, as before, with the refusal in the words it had; up to the
number a run names, sixty-four at most. Every record that shows an attempt's assumptions, a
reviewer's packet and a person's item, holds the largest number a run may name.
"""

from __future__ import annotations

from physgate.orchestrator import assumptions as assumed
from physgate.orchestrator.protocols import MAX_STATED, Artefact, StatedAssumption
from physgate.orchestrator.queue import MAX_ITEM_ASSUMPTIONS
from physgate.orchestrator.run_config import MAX_ASSUMPTIONS_PER_CHANGE, RunLimits
from physgate.state.schema import Assumed


def _stated(n: int) -> tuple[StatedAssumption, ...]:
    return tuple(
        StatedAssumption(
            node_id="control.loop",
            quantity=f"q{i:03d}",
            value=1,
            unit="ms",
            assumed=Assumed(basis="source", reason="a datasheet value", affects=["1"]),
        )
        for i in range(n)
    )


def test_a_run_that_names_none_allows_sixteen_in_the_words_it_had() -> None:
    assert RunLimits().assumptions_per_change == 16
    assert assumed.too_many(_stated(16)) == []
    (refused,) = assumed.too_many(_stated(17))
    assert refused[1] == (
        "control.loop: states 17 assumptions, and an attempt states at most 16: decide the "
        "values the work rests on, or state fewer"
    )


def test_a_run_that_names_sixty_four_allows_them() -> None:
    assert assumed.too_many(_stated(64), limit=64) == []
    assert assumed.too_many(_stated(40), limit=64) == []
    (refused,) = assumed.too_many(_stated(65), limit=64)
    assert "at most 64" in refused[1]


def test_every_record_of_an_attempt_s_assumptions_holds_the_largest_a_run_may_name() -> None:
    assert MAX_STATED == MAX_ITEM_ASSUMPTIONS == MAX_ASSUMPTIONS_PER_CHANGE == 64
    field = Artefact.model_fields["assumptions"]
    assert any(getattr(m, "max_length", None) == 64 for m in field.metadata)
