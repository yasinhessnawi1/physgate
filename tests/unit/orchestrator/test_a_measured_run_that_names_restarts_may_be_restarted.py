"""A measured run that names a restart allowance may be restarted; one that names none may not.

The first line allows the restarts a run names, a measured run included
(``limits.module_restarts``); the restart's proposal is held to the same rule, so a measured run
that names none is still refused for being measured, and one that names some is judged by the
restart rules alone.
"""

from __future__ import annotations

import pytest
from orch_helpers import make_config

from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.replay import RunState
from physgate.orchestrator.restart import propose
from physgate.orchestrator.run_config import RunLimits
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def _refusal(**fields: object) -> str:
    config = make_config(queue_decisions="act", os_layer=PRESENT, held_out=("/held",), **fields)
    with pytest.raises(RunStateError) as refused:
        propose(RunState(), config, "s1", note="change", by="rule", head="a" * 40, seq=0)
    return str(refused.value)


def test_a_measured_run_that_names_none_is_refused_for_being_measured() -> None:
    assert "a measured run is never restarted" in _refusal()


def test_a_measured_run_that_names_an_allowance_is_judged_by_the_rules_alone() -> None:
    said = _refusal(limits=RunLimits(module_restarts=4))
    assert "a measured run is never restarted" not in said
