"""The harness's own limits and the autonomy level, recorded, and absent from every run at today's.

- ``limits``: every limit the harness set itself as a constant (the repair budget, restarts per
  module, decomposition retries, the plan's sizes, assumptions per change, long lines, the export
  and regeneration caps, a tool server's answer), each at today's value where a file names none;
- ``autonomy``: ``level4``, where a person, or an AI in a person's place, decides, or
  ``level5``, where every such point is a fixed rule of the harness and nothing waits.

A parameters file that names neither reads as today's limits and ``level4``, and a run at those
values records exactly the bytes it recorded before the fields existed, so every earlier digest
still names its run. A recorded configuration written before them loads at those values.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from orch_helpers import CLEAN_HARNESS, make_config
from pydantic import ValidationError

from physgate.orchestrator.run_config import (
    RunLimits,
    allows_restarts,
    autonomy_named,
    load_run_config,
    restarts_per_module,
    write_run_config,
)
from physgate.oslayer.probe import Present

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def test_today_s_limits_are_the_constants_the_code_held() -> None:
    today = RunLimits()
    assert today.repair_budget == 5
    assert today.module_restarts is None
    assert (today.decomposition_retries, today.decomposition_retry_on) == (1, "schema")
    assert today.plan_scale == 1
    assert today.assumptions_per_change == 16
    assert today.long_lines == "refuse"
    assert today.export_scale == 1
    assert (today.regeneration_timeout_s, today.regeneration_total_s) == (600, 900)
    assert today.regeneration_sets == 8
    assert today.tool_answer_tokens == 25_000


def test_a_run_at_today_s_values_records_neither() -> None:
    recorded = json.loads(make_config().canonical_bytes())
    assert "limits" not in recorded
    assert "autonomy" not in recorded


def test_a_run_that_names_them_records_every_limit_and_loads_them_back(tmp_path: Path) -> None:
    limits = RunLimits(repair_budget=10, module_restarts=4, assumptions_per_change=64)
    config = make_config(limits=limits, autonomy="level5", queue_decisions="act", os_layer=PRESENT)
    recorded = json.loads(config.canonical_bytes())
    assert recorded["autonomy"] == "level5"
    # Every limit is written, the ones left at today's value too, so the record reads whole.
    assert recorded["limits"] == limits.model_dump(mode="json")
    assert recorded["limits"]["plan_scale"] == 1
    assert config.sha256() != make_config().sha256()
    write_run_config(tmp_path / "run.json", config)
    assert load_run_config(tmp_path / "run.json") == config


def test_a_configuration_recorded_before_them_loads_at_today_s_values(tmp_path: Path) -> None:
    before = make_config()
    (tmp_path / "run.json").write_bytes(before.canonical_bytes())
    loaded = load_run_config(tmp_path / "run.json")
    assert loaded.limits == RunLimits()
    assert loaded.autonomy == "level4"
    assert loaded.sha256() == before.sha256()


def test_a_parameters_file_that_names_neither_reads_as_today_s() -> None:
    assert autonomy_named({}) == {"limits": {}, "autonomy": "level4"}
    named = {"limits": {"repair_budget": 10}, "autonomy": "level5"}
    assert autonomy_named(named) == named


@pytest.mark.parametrize(
    "bad",
    [
        {"repair_budget": 0},
        {"repair_budget": 11},
        {"module_restarts": 0},
        {"module_restarts": 5},
        {"decomposition_retries": 0},
        {"decomposition_retries": 3},
        {"decomposition_retry_on": "never"},
        {"plan_scale": 5},
        {"assumptions_per_change": 65},
        {"long_lines": "cut"},
        {"export_scale": 0},
        {"regeneration_timeout_s": 1801},
        {"regeneration_total_s": 3601},
        {"regeneration_sets": 17},
        {"tool_answer_tokens": 100_001},
        {"unknown_limit": 1},
    ],
)
def test_a_limit_no_rule_reads_is_refused(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RunLimits.model_validate(bad)


def test_an_autonomy_level_no_rule_reads_is_refused() -> None:
    with pytest.raises(ValidationError):
        make_config(autonomy="level3")


def test_level5_acts_on_its_own_decisions() -> None:
    # Every point a person decides at level 4 is a rule at level 5, and a rule's decision acts.
    with pytest.raises(ValidationError, match="level5"):
        make_config(autonomy="level5", queue_decisions="record")


def test_restarts_named_by_the_run_are_allowed_in_a_measured_run() -> None:
    measured = make_config(
        limits=RunLimits(module_restarts=4),
        queue_decisions="act",
        os_layer=PRESENT,
        held_out=("/held",),
    )
    assert allows_restarts(measured)
    assert restarts_per_module(measured) == 4
    # A run that names none keeps today's rule: no restart in a measured run, two in another.
    assert not allows_restarts(
        make_config(queue_decisions="act", os_layer=PRESENT, held_out=("/held",))
    )
    assert restarts_per_module(make_config(queue_decisions="act", os_layer=PRESENT)) == 2
    assert restarts_per_module(make_config()) is None


def test_restarts_need_a_reviewer_to_judge_the_restarted_work() -> None:
    with pytest.raises(ValidationError, match="module_restarts"):
        make_config(
            limits=RunLimits(module_restarts=2),
            reviewers="off",
            ablation=True,
            harness=CLEAN_HARNESS,
            queue_decisions="act",
            os_layer=PRESENT,
        )
