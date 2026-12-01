"""A set of concept alternatives never researches, and sends and records what it did before.

A run that may research what its knowledge layer does not cover asks its plan to name each
module's parts (ARCH-021). A set of concept alternatives is no such run: it is made from a run's
parameters and spends one plan call per alternative, and nothing of a research step follows it.
So every call of a set is sent the prompt and the schema a run that does not research is sent,
whatever the builder's own default, and the set's record is the bytes it was before the plan
could name parts.

The digests below were taken from the code before the plan could name parts (the master tree
this branch started from), not from the code under test.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
from pathlib import Path
from typing import Any

import pytest
from concepts_rig import FIRST, FIRST_INTEGRATED, INTEGRATED_ROLES, SECOND, config_of, made, stream

from physgate.concepts import propose as propose_module
from physgate.concepts.record import ConceptSet, set_bytes
from physgate.orchestrator import decompose

#: The bytes pinned here are the prompt with no law in the table, as every pin of it is.
pytestmark = pytest.mark.usefixtures("no_law_table")

#: A set of two alternatives of a run without the integration role, as master's code made it:
#: the record's bytes (less the harness it names, which is the code's own record and moves with
#: any change to the code), then each call's standard input and the schema in its arguments.
DOMAIN_SET = "af81a7cbff8926cf2a30f5906466250621814b3351885d78428616d1622e2d42"
DOMAIN_CALLS = (
    (
        "f7aa74120ff2329136fb336a181c0199e14761bcf5d3dd4e9328ece58af96dd2",
        "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
    ),
    (
        "2a28c9fd385bacbc69989a158a87342ec5b987c517a452005e4ee62fb4e4ee61",
        "fae5d012d4633b0f2650310ffbe62ad712a16bf7764dc7757e54aa72b21f3357",
    ),
)
#: A set of one alternative of a run with the integration role, as master's code made it.
INTEGRATED_SET = "d76d13dbcd68c87b2df3501f5da73119f74841ff839e13c394c7b439a57384df"
INTEGRATED_CALLS = (
    (
        "26267c8e8d36e653cea5dafda5a907771b905b74d6e6d95462679f62d2009c4f",
        "cd63b2a02660629353eec5432040935b6ed9282ac26693c4e89ef47386fa6e46",
    ),
)


def _sha(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _record(record: ConceptSet) -> str:
    """The digest of the set's record as written, with the harness it names left out."""
    written = json.loads(set_bytes(record))
    assert written.pop("harness") == record.harness.model_dump(mode="json")
    return _sha(json.dumps(written, sort_keys=True, separators=(",", ":")))


def _calls(spawns: list[dict[str, Any]]) -> tuple[tuple[str, str], ...]:
    found = []
    for spawn in spawns:
        argv = spawn["argv"]
        found.append((_sha(spawn["input"]), _sha(argv[argv.index("--json-schema") + 1])))
    return tuple(found)


def test_a_set_of_a_run_without_integration_is_the_bytes_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, _ = made(tmp_path, monkeypatch, stream(FIRST), stream(SECOND))
    assert _calls(binary.spawns) == DOMAIN_CALLS
    assert record.run_prompt_sha256 == DOMAIN_CALLS[0][0]
    assert _record(record) == DOMAIN_SET
    for alternative in record.alternatives:
        assert alternative.proposed is not None
        assert type(alternative.proposed.plan) is decompose.Plan


def test_a_set_of_a_run_with_integration_is_the_bytes_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, _ = made(
        tmp_path, monkeypatch, stream(FIRST_INTEGRATED), config=config_of(INTEGRATED_ROLES)
    )
    assert _calls(binary.spawns) == INTEGRATED_CALLS
    assert _record(record) == INTEGRATED_SET


def test_the_set_says_research_is_off_whatever_the_builder_s_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Were the builder's default ever to ask for the names, the set's prompt would not follow it:
    # the set says it does not research, in so many words.
    real = decompose.prompt_a_run_sends

    def asking(*args: Any, research: bool = True, **kwargs: Any) -> str:  # noqa: ANN401
        return real(*args, research=research, **kwargs)

    monkeypatch.setattr(propose_module, "prompt_a_run_sends", asking)
    record, binary, _ = made(tmp_path, monkeypatch, stream(FIRST), stream(SECOND))
    assert _calls(binary.spawns) == DOMAIN_CALLS
    assert _record(record) == DOMAIN_SET
    assert decompose.NAMED_PARTS_SENTENCE not in binary.prompts[0]


def test_the_set_s_prompt_is_built_with_research_off_by_name() -> None:
    tree = ast.parse(inspect.getsource(propose_module))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "prompt_a_run_sends"
    ]
    assert len(calls) == 1
    said = [k.value for k in calls[0].keywords if k.arg == "research"]
    assert len(said) == 1, "the set's prompt does not say whether it researches"
    assert isinstance(said[0], ast.Constant) and said[0].value is False
