"""The record reads back as written, in the plan's own form, and refuses what it does not know.

``concepts.json`` is a closed, versioned model. Read back, it equals what was written, a plan
made with the integration role keeping its two lists and its digest. Coverage is shown for such a
plan, each requirement with the module criteria that serve it, and is an explicit "not shown"
for a run without the role, never an empty list or a zero. Every quantity is a value with its
unit, and a bare number where one goes is refused. So are an unknown field at any depth, another
schema version, a digest that is not the plan's, and a record that contradicts itself.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from concepts_rig import (
    FIRST,
    FIRST_INTEGRATED,
    INTEGRATED_ROLES,
    SECOND,
    config_of,
    made,
    stream,
)
from pydantic import ValidationError

from physgate.concepts.record import (
    RECORD_NAME,
    ConceptSet,
    CoverageNotShown,
    CoverageShown,
    read_set,
    set_bytes,
)
from physgate.orchestrator.plan import IntegratedPlan, Plan, plan_sha256


@pytest.fixture
def integrated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ConceptSet, Path]:
    record, _, request = made(
        tmp_path,
        monkeypatch,
        stream(FIRST_INTEGRATED, cost=0.4321),
        stream(None, cost=None),
        config=config_of(INTEGRATED_ROLES),
    )
    return record, request.folder


def _written(folder: Path) -> dict[str, Any]:
    loaded = json.loads((folder / RECORD_NAME).read_bytes())
    assert isinstance(loaded, dict)
    return loaded


def _refused(folder: Path, changed: dict[str, Any]) -> str:
    (folder / RECORD_NAME).write_text(json.dumps(changed))
    with pytest.raises(ValidationError) as caught:
        read_set(folder)
    return str(caught.value)


def test_the_record_on_disk_is_the_record_returned_byte_for_byte(
    integrated: tuple[ConceptSet, Path],
) -> None:
    record, folder = integrated
    assert (folder / RECORD_NAME).read_bytes() == set_bytes(record)
    assert read_set(folder) == record
    assert set_bytes(read_set(folder)) == set_bytes(record)
    assert not (folder / f".{RECORD_NAME}.part").exists()


def test_the_top_of_the_record_names_what_the_set_was_made_from(
    integrated: tuple[ConceptSet, Path],
) -> None:
    record, folder = integrated
    assert list(_written(folder)) == [
        "schema_version",
        "kind",
        "set_id",
        "brief_sha256",
        "params_sha256",
        "model",
        "roles",
        "parts",
        "seed",
        "seed_meaning",
        "claude_version",
        "harness",
        "run_prompt_sha256",
        "run_prompt_bytes",
        "asked",
        "stopped_on",
        "alternatives",
    ]
    assert record.schema_version == 1 and record.kind == "concept_alternatives"
    assert record.set_id == folder.name and record.seed == 11
    assert record.model == "claude-opus-5-5" and record.roles == INTEGRATED_ROLES
    assert record.asked.model_dump() == {"value": 2, "unit": "1"}


def test_an_integrated_plan_reads_back_in_its_own_form_with_its_digest_and_coverage(
    integrated: tuple[ConceptSet, Path],
) -> None:
    _, folder = integrated
    one = read_set(folder).alternatives[0]
    assert one.proposed is not None
    held = one.proposed
    assert type(held.plan) is IntegratedPlan
    assert held.plan == IntegratedPlan.model_validate_json(json.dumps(FIRST_INTEGRATED))
    assert held.plan_sha256 == plan_sha256(held.plan)
    assert held.modules_by_role == {"control": ("drive",), "firmware": ("fw",)}
    (node,) = held.interfaces
    assert (node.id, node.owner_role, node.consumers) == ("iface.drive", "control", ("fw",))
    assert node.quantities.model_dump() == {"value": 1, "unit": "1"}
    assert isinstance(held.coverage, CoverageShown)
    assert [
        (row.requirement, [(c.module, c.criterion) for c in row.contributing], row.modules)
        for row in held.coverage.requirements
    ] == [("2", [("drive", "1"), ("fw", "2")], ("drive", "fw")), ("3", [("fw", "3")], ("fw",))]
    assert held.facts.model_dump() == {
        "modules": {"value": 2, "unit": "1"},
        "roles_with_a_module": {"value": 2, "unit": "1"},
        "interfaces": {"value": 1, "unit": "1"},
        "interface_quantities": {"value": 1, "unit": "1"},
        "system_requirements": {"value": 2, "unit": "1"},
        "contributing_criteria": {"value": 3, "unit": "1"},
    }


def test_without_the_integration_role_coverage_is_an_explicit_not_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, _, request = made(tmp_path, monkeypatch, stream(SECOND))
    held = read_set(request.folder).alternatives[0].proposed
    assert held is not None and type(held.plan) is Plan
    assert held.coverage == CoverageNotShown(state="not_shown", reason="no_integration_role")
    assert held.facts.system_requirements is None and held.facts.contributing_criteria is None
    assert [node.consumers for node in held.interfaces] == [None, None]
    assert held.facts.interface_quantities.value == 3 and held.facts.modules.value == 3
    assert record.roles == ("control", "firmware")


def test_tokens_and_cost_are_the_call_s_own_figures_each_with_its_unit(
    integrated: tuple[ConceptSet, Path],
) -> None:
    record, folder = integrated
    first, second = _written(folder)["alternatives"]
    assert first["tokens"] == {
        "input": {"value": 120, "unit": "token"},
        "output": {"value": 340, "unit": "token"},
        "cache_read": {"value": 50, "unit": "token"},
        "cache_creation": {"value": 7, "unit": "token"},
        "total": {"value": 517, "unit": "token"},
    }
    assert first["cost"] == {"state": "reported", "value": 0.4321, "unit": "USD"}
    assert first["turns"] == {"value": 2, "unit": "1"}
    # A stream whose result states no cost: not reported, never zero.
    assert second["cost"] == {"state": "not_reported"}
    assert record.alternatives[1].status == "failed"


def _set(changed: dict[str, Any], *path: str | int, to: object) -> dict[str, Any]:
    at: Any = changed
    for step in path[:-1]:
        at = at[step]
    at[path[-1]] = to
    return changed


@pytest.mark.parametrize(
    ("path", "to"),
    [
        (("note",), "a field the schema does not know"),
        (("alternatives", 0, "summary"), "prose a model wrote"),
        (("alternatives", 0, "proposed", "trade_offs"), "prose"),
        (("alternatives", 0, "proposed", "facts", "score"), 3),
        (("alternatives", 0, "proposed", "plan", "rationale"), "prose"),
        (("alternatives", 0, "tokens", "total"), 517),
        (("alternatives", 0, "cost"), 0.4321),
        (("alternatives", 0, "cost", "unit"), "EUR"),
        (("alternatives", 0, "turns"), 2),
        (("asked"), 2),
        (("asked", "unit"), "alternatives"),
        (("schema_version",), 2),
        (("kind",), "run"),
        (("alternatives", 0, "proposed", "plan_sha256"), "0" * 64),
        (
            ("alternatives", 0, "proposed", "coverage"),
            {"state": "not_shown", "reason": "no_integration_role"},
        ),
        (("alternatives", 0, "status"), "failed"),
        (("alternatives", 0, "canary"), "held_out"),
        (("alternatives", 0, "stream", "path"), "/etc/passwd"),
        (("alternatives", 0, "stream", "path"), "alternatives/02/stdout.jsonl"),
        (("alternatives", 0, "stream", "path"), "alternatives/../stdout.jsonl"),
        (("alternatives", 0, "index"), 2),
        (("alternatives", 0, "differs_from"), [2]),
        (("alternatives", 1, "differs_from"), [2]),
        (("alternatives", 1, "failed", "cause"), "looked_wrong"),
        (("alternatives", 1, "tokens", "total", "value"), 1),
        (("asked", "value"), 1),
        (("stopped_on",), "tired"),
        (("seed",), "11"),
        (("seed_meaning",), "a reproducibility seed"),
        (("seed_meaning",), None),
    ],
)
def test_a_record_the_schema_did_not_write_is_refused(
    integrated: tuple[ConceptSet, Path], path: tuple[str | int, ...] | str, to: object
) -> None:
    _, folder = integrated
    steps = (path,) if isinstance(path, str) else path
    assert _refused(folder, _set(_written(folder), *steps, to=to))


def test_the_record_says_beside_the_seed_that_it_names_sessions_and_reproduces_nothing(
    integrated: tuple[ConceptSet, Path],
) -> None:
    record, folder = integrated
    written = _written(folder)
    assert written["seed_meaning"] == "names sessions; not a reproducibility seed"
    assert record.seed_meaning == written["seed_meaning"]
    # A record written before the field existed reads back, and says the same.
    del written["seed_meaning"]
    (folder / RECORD_NAME).write_text(json.dumps(written))
    assert read_set(folder) == record


@pytest.mark.parametrize(
    "path",
    [
        ("schema_version",),
        ("seed",),
        ("model",),
        ("brief_sha256",),
        ("params_sha256",),
        ("alternatives", 0, "tokens", "total", "unit"),
        ("alternatives", 0, "cost", "state"),
        ("alternatives", 0, "proposed", "coverage", "state"),
        ("alternatives", 0, "stream", "seal"),
        ("alternatives", 0, "canary"),
    ],
)
def test_a_record_with_a_field_left_out_is_refused(
    integrated: tuple[ConceptSet, Path], path: tuple[str | int, ...]
) -> None:
    _, folder = integrated
    changed = _written(folder)
    at: Any = changed
    for step in path[:-1]:
        at = at[step]
    del at[path[-1]]
    assert _refused(folder, changed)


def test_a_sentence_and_what_it_differs_from_go_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, request = made(tmp_path, monkeypatch, stream(FIRST), stream(SECOND))
    folder = request.folder
    written = (folder / RECORD_NAME).read_text()
    for field, emptied in (("added_sentence", ""), ("differs_from", [])):
        changed = _set(json.loads(written), "alternatives", 1, field, to=emptied)
        assert _refused(folder, changed), field
