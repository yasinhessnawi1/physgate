"""A quantity a role's work assumed carries the record of its assumption and its reserved source.

The record says why the value is defensible (a cited source, a conservative bound, or a
measurement deferred to integration), in one line, the test that will confirm it (required for a
deferred measurement) and what it feeds (at least one entry). The schema holds the record and the
source ``"assumed, not given"`` together, both ways, and refuses a source that only reads like
the reserved one. An assumed quantity is never a person's declaration (each record holds its
quantity to its own source) and never a value read off a simulation record. The record is
optional and left out of every dump when absent, and of the JSON schema, so no node, journal
line, digest or decomposition schema changes.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest
from pydantic import ValidationError

import physgate.state as state
from physgate.orchestrator.decompose import plan_schema
from physgate.state.schema import Node, Quantity, quantities_are_valid, validate_node

PLAIN = {"value": 5.0, "unit": "A", "source": "datasheet", "written_by": "electrical"}
RECORD: dict[str, Any] = {
    "basis": "conservative_bound",
    "reason": "the circuit draws 2 mA at 5 V, far below any snap-action switch's rating",
    "affects": ["ES-1", "1"],
}
ASSUMED = {**PLAIN, "source": "assumed, not given", "assumed": RECORD}
#: The decomposition's schema, before the record existed, for four roles without and with parts.
PLAN_SCHEMA_SHA256 = {
    False: "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
    True: "addf5849e4ad9b375b287ff765c912f9eb293be9f5ab04913bb7455dca5ad4be",
}


def _refusal(payload: object) -> str:
    try:
        Quantity.model_validate(payload)
    except ValidationError as exc:
        return " | ".join(error["msg"] for error in exc.errors())
    return ""


def test_the_reserved_source_is_exported() -> None:
    assert state.ASSUMED_SOURCE == "assumed, not given"
    assert state.Assumed is not None


def test_an_assumed_quantity_is_a_quantity() -> None:
    quantity = Quantity.model_validate(ASSUMED)
    assert quantity.assumed is not None
    assert quantity.assumed.basis == "conservative_bound"
    assert quantities_are_valid({"quantities": {"contact_current_rating": ASSUMED}})


def test_the_record_dumps_as_written_and_reads_back() -> None:
    quantity = Quantity.model_validate(ASSUMED)
    assert quantity.model_dump(mode="json") == ASSUMED
    deferred = {
        **ASSUMED,
        "assumed": {**RECORD, "basis": "deferred_measurement", "acceptance_test": "home 20 times"},
    }
    assert Quantity.model_validate(deferred).model_dump(mode="json") == deferred


def test_a_quantity_with_no_record_dumps_as_before() -> None:
    assert Quantity.model_validate(PLAIN).model_dump(mode="json") == PLAIN
    assert "assumed" not in Quantity.model_validate(PLAIN).model_dump_json()


@pytest.mark.parametrize(
    ("payload", "rule"),
    [
        ({**ASSUMED, "source": "datasheet"}, "goes only with the source"),
        ({**PLAIN, "source": "assumed, not given"}, "carries no assumption record"),
        ({**PLAIN, "source": "Assumed - not given"}, "imitates"),
        ({**ASSUMED, "source": "ASSUMED, NOT GIVEN"}, "imitates"),
        ({**PLAIN, "source": "assumed not given"}, "imitates"),
        (
            {**ASSUMED, "assumed": {**RECORD, "basis": "deferred_measurement"}},
            "names the test that will measure it",
        ),
        ({**ASSUMED, "assumed": {**RECORD, "affects": []}}, "at least 1"),
        ({**ASSUMED, "assumed": {**RECORD, "reason": "  "}}, "says something"),
        ({**ASSUMED, "assumed": {**RECORD, "reason": "one\ntwo"}}, "one line"),
        ({**ASSUMED, "assumed": {**RECORD, "reason": "x" * 501}}, "at most 500"),
        ({**ASSUMED, "assumed": {**RECORD, "basis": "a guess"}}, "Input should be"),
        ({**ASSUMED, "assumed": {**RECORD, "extra": 1}}, "Extra inputs"),
        (
            {
                **ASSUMED,
                "declared": {
                    "item_id": "run-7-parts-switch",
                    "decision_sha256": "ab" * 32,
                    "operator": "the operator",
                },
            },
            "declared it only under the source",
        ),
        (
            {**ASSUMED, "series": {"record": "loop", "extract": "phase_margin"}},
            "a result, never an assumption",
        ),
    ],
)
def test_each_rule_refuses_with_its_own_words(payload: dict[str, Any], rule: str) -> None:
    assert rule in _refusal(payload)


def test_ordinary_sources_that_mention_an_assumption_are_left_alone() -> None:
    for source in ("assumption", "assumed", "assumed from the brief", "not given, assumed"):
        assert _refusal({**PLAIN, "source": source}) == "", source


def test_a_node_holds_an_assumed_quantity() -> None:
    node: dict[str, Any] = {
        "id": "electrical.home_switch",
        "kind": "component",
        "domain": "electrical",
        "owner_role": "electrical",
        "quantities": {"contact_current_rating": ASSUMED},
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:" + "0" * 64,
        "updated": "2026-12-10T00:00:00Z",
    }
    assert isinstance(validate_node(node), Node)


def test_the_json_schema_and_the_decomposition_s_schema_keep_their_bytes() -> None:
    assert "assumed" not in json.dumps(Quantity.model_json_schema())
    assert "assumed" not in json.dumps(Node.model_json_schema())
    roles = ["mechanical", "electrical", "control", "firmware"]
    for parts, digest in PLAN_SCHEMA_SHA256.items():
        sent = plan_schema(roles, parts=parts)
        assert hashlib.sha256(sent.encode()).hexdigest() == digest, parts
