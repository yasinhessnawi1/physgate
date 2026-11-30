"""An answer the plan validator refuses is recorded as failed, and the call is never made again.

A set spends exactly one call per alternative asked for. A run makes its call once more after a
schema refusal; a set does not, since a second try is a repair of the first answer. The failed
alternative is on the record with the cause and the validator's own words and no plan, and
nothing of it reaches a later prompt: the next call differs only from the validated ones.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from concepts_rig import FIRST, SECOND, made, stream

from physgate.concepts.record import read_set


def _two_modules_in_one_directory() -> dict[str, Any]:
    wrong = copy.deepcopy(FIRST)
    wrong["modules"][1]["module_dir"] = wrong["modules"][0]["module_dir"]
    return wrong


def _a_unit_the_grammar_refuses() -> dict[str, Any]:
    wrong = copy.deepcopy(FIRST)
    wrong["interface_nodes"][0]["quantities"]["v"]["unit"] = "volts per furlong??"
    return wrong


def test_a_plan_the_validator_refuses_is_failed_with_its_words_and_no_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, binary, request = made(
        tmp_path,
        monkeypatch,
        stream(FIRST),
        stream(_two_modules_in_one_directory()),
        stream(SECOND),
    )
    assert [one.status for one in record.alternatives] == ["proposed", "failed", "proposed"]
    failed = record.alternatives[1]
    assert failed.proposed is None and failed.failed is not None
    assert failed.failed.cause == "invalid_plan" and failed.failed.detail
    # It was called once, and it is no alternative to differ from.
    assert len(binary.spawns) == 3
    assert record.alternatives[2].differs_from == (1,)
    assert "alternative 2" not in binary.prompts[2]
    # Its tokens, cost and stream are on the record as any call's are.
    assert failed.tokens.total.value == 517 and failed.cost.state == "reported"
    assert (request.folder / failed.stream.path).is_file()
    assert read_set(request.folder) == record


@pytest.mark.parametrize(
    ("answer", "cause"),
    [
        (_a_unit_the_grammar_refuses(), "schema_refused"),
        (None, "no_structured_output"),
        ({"modules": "none"}, "invalid_plan"),
    ],
    ids=["schema refused", "no answer", "not a plan"],
)
def test_no_failed_call_is_made_once_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any] | None, cause: str
) -> None:
    record, binary, _ = made(tmp_path, monkeypatch, stream(answer), stream(FIRST))
    assert len(binary.spawns) == 2, "a failed call was made again, or the set stopped"
    first, second = record.alternatives
    assert first.status == "failed" and first.failed is not None
    assert first.failed.cause == cause
    # With no validated alternative before it, the next call is sent the run's prompt alone.
    assert second.status == "proposed" and second.added_sentence == ""
    assert binary.prompts[0] == binary.prompts[1]


def test_an_answer_from_another_model_is_failed_and_its_plan_is_not_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, _, _ = made(tmp_path, monkeypatch, stream(FIRST, model="claude-sonnet-5"))
    (one,) = record.alternatives
    assert one.status == "failed" and one.failed is not None
    assert one.failed.cause == "model_mismatch" and one.proposed is None
    assert one.answered_by == "claude-sonnet-5" and record.model == "claude-opus-5-5"


def test_a_set_whose_every_call_failed_is_a_whole_set_of_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, _, _ = made(tmp_path, monkeypatch, stream(None), stream(None))
    assert [one.status for one in record.alternatives] == ["failed", "failed"]
    assert record.stopped_on is None and record.asked.value == 2
