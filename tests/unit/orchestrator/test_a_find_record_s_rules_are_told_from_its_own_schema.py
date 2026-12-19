"""A role session is told every rule its find records are held to, generated from their schema.

Measured in a shakedown run: a role session lost three attempts in a row to its own find records,
each refused for one rule it had not been told (the basis not copied exactly, a part number with a
character its pattern refuses, a source over 200 characters). The instruction now carries every
constraint of :class:`~physgate.orchestrator.find.FindRecord`, read from the model's own JSON
Schema, so what the session is told and what the change check refuses cannot drift apart.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest

from physgate.orchestrator.find import (
    FIND_INSTRUCTION,
    MAX_FIND_BYTES,
    NOT_A_QUOTE,
    FindRecord,
    FindRecordError,
    find_rules,
    parse,
)

NODE = "parts.distance_sensor"
GOOD: dict[str, Any] = {
    "node": NODE,
    "basis": NOT_A_QUOTE,
    "candidates": [
        {
            "part": "infrared distance sensor",
            "part_number": "GP2Y0A21YK0F",
            "maker": "a maker",
            "ratings": {"supply_voltage": {"value": 5, "unit": "V"}},
            "price": {"value": 11.5, "currency": "USD"},
            "availability": "in_stock",
            "lead_time": None,
            "source": "the maker's datasheet",
            "read_on": "2026-12-19",
        }
    ],
}


#: The JSON Schema keywords that bound a value.
CONSTRAINTS = frozenset(
    {
        "pattern",
        "const",
        "enum",
        "maxLength",
        "minLength",
        "maxItems",
        "minItems",
        "maxProperties",
        "minProperties",
        "minimum",
    }
)


def _leaves(schema: object, where: str = "") -> Iterator[tuple[str, str, object]]:
    """Every constraint of a JSON Schema, by where it is: (place, keyword, value)."""
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key in CONSTRAINTS:
                yield where, key, value
            elif key == "patternProperties":
                for pattern, inner in value.items():
                    yield where, "key pattern", pattern
                    yield from _leaves(inner, where)
            else:
                yield from _leaves(value, f"{where}/{key}")
    elif isinstance(schema, list):
        for one in schema:
            yield from _leaves(one, where)


def test_every_constraint_of_the_schema_is_in_what_the_session_is_told() -> None:
    told = find_rules()
    assert told in FIND_INSTRUCTION
    leaves = list(_leaves(FindRecord.model_json_schema()))
    assert leaves
    for where, keyword, value in leaves:
        values = value if isinstance(value, list) else [value]
        for one in values:
            shown = (
                json.dumps(one)
                if isinstance(one, str) and keyword in ("const", "enum")
                else str(one)
            )
            assert shown in told, (where, keyword, one)


def test_every_field_is_named_with_whether_it_is_required() -> None:
    schema = FindRecord.model_json_schema()
    shapes = [schema, *schema["$defs"].values()]
    told = find_rules()
    for shape in shapes:
        for field in shape["properties"]:
            needed = "required" if field in shape["required"] else "optional"
            assert f'- "{field}" ({needed}):' in told
    assert told.count("(no other key)") == len(shapes)


def test_the_basis_the_size_bound_and_the_node_s_name_are_said_too() -> None:
    assert f'exactly "{NOT_A_QUOTE}"' in FIND_INSTRUCTION
    assert str(MAX_FIND_BYTES) in FIND_INSTRUCTION
    assert '"node" the id its file is named by' in FIND_INSTRUCTION
    # The two phrases a had part's rule is held to stay.
    assert "the parts record says the person has" in FIND_INSTRUCTION
    assert "it gets no find record" in FIND_INSTRUCTION


@pytest.mark.parametrize(
    ("flaw", "rule"),
    [
        ({"basis": "my own research, sources named"}, f'exactly "{NOT_A_QUOTE}"'),
        (
            {"candidates": [{**GOOD["candidates"][0], "part_number": "GP2Y0A21 YK0F"}]},
            "matching ^[A-Za-z0-9][A-Za-z0-9._/+-]{0,63}$",
        ),
        (
            {"candidates": [{**GOOD["candidates"][0], "source": "s" * 201}]},
            '"source" (required): a string, 1 to 200 characters',
        ),
    ],
    ids=["basis", "part-number", "source-length"],
)
def test_each_refusal_measured_is_one_the_session_was_told_of(
    flaw: dict[str, Any], rule: str
) -> None:
    assert parse(json.dumps(GOOD).encode(), node=NODE).node == NODE
    with pytest.raises(FindRecordError):
        parse(json.dumps({**GOOD, **flaw}).encode(), node=NODE)
    assert rule in FIND_INSTRUCTION
