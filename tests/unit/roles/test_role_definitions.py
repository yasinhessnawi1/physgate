"""``physgate.roles``: the four domain rows of ARCH-050 that ship, made executable.

Reads the real ``knowledge/`` tree at the repository root (not a fixture copy),
because this is ARCH-050's own acceptance test: "each role's skill file exists
and is non-empty before that role is ever dispatched." ``scripts/check.sh``
always runs from the repository root, which is this test's working directory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.roles import (
    CONTROL,
    ELECTRICAL,
    FIRMWARE,
    INTEGRATION,
    MECHANICAL,
    ROLES,
    SHIPPED,
    SIZING,
    Role,
)

#: The four domain roles that ship, each dispatched.
DOMAIN_ROLES = [CONTROL, FIRMWARE, MECHANICAL, ELECTRICAL]


def test_control_is_the_control_domain_row() -> None:
    assert CONTROL.name == "control"
    assert CONTROL.domain == "control"
    assert CONTROL.architecture == "ARCH-050"


def test_firmware_is_the_firmware_domain_row() -> None:
    assert FIRMWARE.name == "firmware"
    assert FIRMWARE.domain == "firmware"
    assert FIRMWARE.architecture == "ARCH-050"


def test_mechanical_is_the_mechanical_domain_row() -> None:
    assert MECHANICAL.name == "mechanical"
    assert MECHANICAL.domain == "mechanical"
    assert MECHANICAL.architecture == "ARCH-050"


def test_electrical_is_the_electrical_domain_row() -> None:
    assert ELECTRICAL.name == "electrical"
    assert ELECTRICAL.domain == "electrical"
    assert ELECTRICAL.architecture == "ARCH-050"


def test_the_register_holds_exactly_these_six_roles_so_far() -> None:
    # What ships. Sizing and integration, the two cross-cutting roles, ship with their reading
    # and their reviewers' promoted rubrics; the four domain roles are each dispatched.
    assert SHIPPED == (CONTROL, FIRMWARE, SIZING, INTEGRATION, MECHANICAL, ELECTRICAL)
    assert {k: v for k, v in ROLES.items() if v in SHIPPED} == {
        "control": CONTROL,
        "firmware": FIRMWARE,
        "sizing": SIZING,
        "integration": INTEGRATION,
        "mechanical": MECHANICAL,
        "electrical": ELECTRICAL,
    }


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_no_domain_role_ships_registered_for_planning_only(role: Role) -> None:
    # The row a run's dispatch reads: a role registered for planning only halts the run that
    # names it, so a shipped row that said so again would stop every run of that role.
    assert role.planning_only is False, f"{role.name} is registered for planning only"


def test_the_suite_s_stand_ins_are_the_shipped_rows_by_value() -> None:
    # The suite registers a mechanical and an electrical row of its own; each must be the row
    # that ships, or the suite would dispatch a role the harness does not.
    from stand_in_roles import stand_in_roles

    assert stand_in_roles() == {"electrical": ELECTRICAL, "mechanical": MECHANICAL}


def test_a_role_is_frozen() -> None:
    with pytest.raises(Exception, match="frozen|immutable"):
        CONTROL.name = "other"  # type: ignore[misc]


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_always_loaded_matches_the_knowledge_loader_directly(role: Role) -> None:
    from physgate.knowledge import loader

    assert role.always_loaded() == loader.always_loaded(role.name)


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_required_reading_adds_the_module_spec(role: Role) -> None:
    spec = Path(".physgate/specs/s1.md")
    reading = role.required_reading(spec)
    assert spec in reading
    assert set(role.always_loaded()).issubset(reading)


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_arch_050_acceptance_every_always_loaded_file_exists_and_is_non_empty(
    role: Role,
) -> None:
    """ARCH-050's acceptance test: a role's standards and skill file are real before dispatch."""
    for relative in role.always_loaded():
        path = Path(relative)
        assert path.exists(), f"{path} does not exist; {role.name} cannot be dispatched"
        assert path.stat().st_size > 0, f"{path} is empty; {role.name} cannot be dispatched"
