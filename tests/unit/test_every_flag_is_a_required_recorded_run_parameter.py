"""The flag register: every ablation switch is declared, required, and never defaulted."""

from __future__ import annotations

import typing
from pathlib import Path

import pytest
from pydantic import ValidationError

from physgate.flags import GATE_MODE, QUEUE_DECISIONS, REGISTER, Flag, GateMode, QueueDecisions
from physgate.orchestrator.common import GateMode as OrchestratorGateMode
from physgate.orchestrator.run_config import RunConfig

ROOT = Path(__file__).resolve().parents[2]


def test_the_register_is_not_empty_and_names_the_gate_mode() -> None:
    assert [flag.name for flag in REGISTER] == [
        "gate_mode",
        "queue_decisions",
        "os_layer_absent",
        "design_review",
        "parts_on_hand",
        "review_compaction",
        "reviewers",
        "skills",
        "hooks",
        "research",
        "escalation_backend",
    ]
    assert GATE_MODE.architecture == "ARCH-140"
    assert QUEUE_DECISIONS.architecture == "ARCH-133"


def test_the_queue_decisions_type_is_exactly_the_registered_values() -> None:
    assert typing.get_args(QueueDecisions) == QUEUE_DECISIONS.values


def test_the_gate_mode_type_is_exactly_the_registered_values() -> None:
    assert typing.get_args(GateMode) == GATE_MODE.values
    assert OrchestratorGateMode is GateMode


@pytest.mark.parametrize("flag", REGISTER, ids=lambda f: f.name)
def test_every_flag_is_a_required_field_of_the_run_configuration_with_no_default(
    flag: Flag,
) -> None:
    field = RunConfig.model_fields[flag.name]
    if flag.name == "research":
        # The one flag a run's parameters may leave out: left out it is ``off``, which records
        # nothing, so parameters written before the flag give the run they gave.
        assert not field.is_required() and field.default == "off"
    else:
        assert field.is_required(), f"{flag.name} has a default"
    if flag.name == "escalation_backend":
        # Held to the backend register by name when a run is configured, not by its type:
        # the flag's values are that register's names, which their own test holds equal.
        return
    assert typing.get_args(field.annotation) == flag.values


@pytest.mark.parametrize("flag", REGISTER, ids=lambda f: f.name)
def test_a_run_configuration_without_the_flag_is_refused(flag: Flag) -> None:
    with pytest.raises(ValidationError) as caught:
        RunConfig.model_validate({})
    missing = {tuple(e["loc"]) for e in caught.value.errors() if e["type"] == "missing"}
    assert ((flag.name,) in missing) == (flag.name != "research")


def test_a_value_the_register_does_not_name_is_refused_by_the_run_configuration() -> None:
    with pytest.raises(ValidationError) as caught:
        RunConfig.model_validate({"gate_mode": "block"})
    assert any(e["loc"] == ("gate_mode",) for e in caught.value.errors())


@pytest.mark.parametrize("flag", REGISTER, ids=lambda f: f.name)
def test_no_flag_is_read_from_the_environment(flag: Flag) -> None:
    source = "\n".join(p.read_text() for p in (ROOT / "src").rglob("*.py"))
    example = (ROOT / ".env.example").read_text()
    for spelling in (flag.name.upper(), f"PHYSGATE_{flag.name.upper()}"):
        assert f'environ.get("{spelling}"' not in source
        assert f'environ["{spelling}"' not in source
        assert f"\n{spelling}=" not in example


def test_a_flag_needs_a_meaning_for_every_value_and_nothing_else() -> None:
    with pytest.raises(ValidationError):
        Flag(name="x", values=("a", "b"), meanings={"a": "one"}, architecture="ARCH-140")
    with pytest.raises(ValidationError):
        Flag(
            name="x",
            values=("a", "b"),
            meanings={"a": "one", "b": "two", "c": "three"},
            architecture="ARCH-140",
        )
    with pytest.raises(ValidationError):
        Flag(name="x", values=("a",), meanings={"a": "one"}, architecture="ARCH-140")
