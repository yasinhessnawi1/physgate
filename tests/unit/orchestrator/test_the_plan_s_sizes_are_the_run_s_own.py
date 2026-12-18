"""The plan's sizes are the run's own (``limits.plan_scale``), and its schema says them.

A run that names none sends the decomposition the schema it sent before, byte for byte: a module's
specification of at most 32,768 characters, 50 system requirements, 20 components. A run that
names a scale of four sends four times each, and holds its plan to them; every record that holds a
plan holds the largest a run may name. A plan past the run's own sizes is refused at its start
check whatever its schema said.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from physgate.orchestrator.decompose import plan_schema
from physgate.orchestrator.plan import (
    MAX_COMPONENTS,
    MAX_SYSTEM_REQUIREMENTS,
    SPEC_MAX_CHARS,
    PlannedModule,
    plan_sizes,
)

#: Today's schema for each kind of run, by its digest: a run that names no scale sends these.
TODAY = {
    (("electrical",), False): "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
    (("electrical",), True): "addf5849e4ad9b375b287ff765c912f9eb293be9f5ab04913bb7455dca5ad4be",
    (("electrical", "integration"), False): (
        "6f531bcd22eb1d69b563acd763ca4f73d80ecccd3ccf973c32962ba410882e08"
    ),
    (("electrical", "integration"), True): (
        "9cc22ca0a48cac07329a2c011c480f29660817d197c4ff4c929912ee8c2e8b1a"
    ),
}


@pytest.mark.parametrize(("roles", "parts"), sorted(TODAY))
def test_a_run_that_names_no_scale_sends_today_s_schema(
    roles: tuple[str, ...], parts: bool
) -> None:
    sent = plan_schema(list(roles), None, parts=parts)
    assert hashlib.sha256(sent.encode()).hexdigest() == TODAY[(roles, parts)]
    assert plan_schema(list(roles), None, parts=parts, scale=1) == sent


def _bounds(schema: str) -> tuple[int, int, int]:
    whole = json.loads(schema)
    spec = whole["$defs"]["PlannedModule"]["properties"]["spec"]["maxLength"]
    plan = whole  # the plan's own form is the schema's root
    requirements = plan["properties"]["system_requirements"]["maxItems"]
    components = plan["properties"]["components"]["maxItems"]
    return spec, requirements, components


def test_a_run_that_names_four_sends_four_times_each() -> None:
    roles = ["electrical", "integration"]
    raised = _bounds(plan_schema(roles, None, parts=True, scale=4))
    assert raised == (4 * SPEC_MAX_CHARS, 4 * MAX_SYSTEM_REQUIREMENTS, 4 * MAX_COMPONENTS)


def test_the_records_hold_the_run_s_own_sizes_and_the_code_s_where_it_names_none() -> None:
    import pytest
    from pydantic import ValidationError

    from physgate.orchestrator.plan import plan_scale

    with pytest.raises(ValidationError, match="32768"):
        PlannedModule(name="a", role="electrical", module_dir="modules/a", spec="x" * 40_000)
    with plan_scale(4):
        long = PlannedModule(name="a", role="electrical", module_dir="modules/a", spec="x" * 40_000)
    assert len(long.spec) == 40_000
    assert plan_sizes(1) == (SPEC_MAX_CHARS, MAX_SYSTEM_REQUIREMENTS, MAX_COMPONENTS)
    assert plan_sizes(4) == (4 * SPEC_MAX_CHARS, 4 * MAX_SYSTEM_REQUIREMENTS, 4 * MAX_COMPONENTS)


def test_a_run_that_names_four_reads_its_own_line_back_and_its_first_line_says_so(
    tmp_path: Path,
) -> None:
    from pydantic import ValidationError
    from test_the_components_are_on_the_decomposition_s_line_and_in_the_plan_s_packet import (
        _entry,
        _line,
        _with,
    )

    from physgate.orchestrator.events import Decomposed, RunStarted
    from physgate.orchestrator.plan import plan_scale

    line = _with(_line(tmp_path), *(_entry(node=f"control.part_{k}") for k in range(21)))
    with pytest.raises(ValidationError):
        Decomposed.model_validate_json(json.dumps(line))
    with plan_scale(4):
        assert len(Decomposed.model_validate_json(json.dumps(line)).components or ()) == 21
    assert "plan_scale" in RunStarted.model_fields
