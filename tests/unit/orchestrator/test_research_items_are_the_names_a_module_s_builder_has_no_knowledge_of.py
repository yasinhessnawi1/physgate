"""A plan's names give one research item for each name a module's builder has no knowledge of.

Checked against the fixture index of the knowledge tests: a name is covered for a module only
where its covering place lies in a file that module's builder reads (the cross standards and its
own role's standards and skill, the skill left out under the skills switch's off). Every name not
covered, and every ambiguous one, is an item; names that read as one are one item with each source
they came by; the same name in two modules is an item for each; the order is the plan's. A
component's part number goes to the modules of its role, and one whose role has no module is
refused rather than dropped.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.flags import Skills
from physgate.knowledge.index import KnowledgeIndex, load_index
from physgate.orchestrator.plan import Component, PlannedModule
from physgate.orchestrator.research_trigger import (
    ModuleNames,
    ResearchItem,
    ResearchTriggerError,
    builder_reads,
    check_plan_names,
    part_numbers_by_module,
)

FIXTURE = Path(__file__).resolve().parents[1] / "knowledge" / "index_fixture"


@pytest.fixture(scope="module")
def index() -> KnowledgeIndex:
    return load_index(FIXTURE / "index.toml", FIXTURE / "knowledge")


def _items(
    index: KnowledgeIndex, *modules: ModuleNames, skills: Skills = "on"
) -> list[tuple[str, ...]]:
    found = check_plan_names(index, modules, skills=skills)
    return [(i.module, i.name, i.verdict, *i.sources) for i in found.items]


def test_a_builder_reads_the_cross_standards_and_its_own_role_s_pair() -> None:
    assert builder_reads("electrical", skills="on") == {
        "cross/standards.md",
        "electrical/standards.md",
        "electrical/skill.md",
    }
    assert builder_reads("electrical", skills="off") == {
        "cross/standards.md",
        "electrical/standards.md",
    }


def test_only_the_names_the_index_does_not_cover_are_items(index: KnowledgeIndex) -> None:
    drive = ModuleNames(
        module="drive",
        role="electrical",
        named_parts=("DRV8838", "TI DRV8838", "DRV8837", "IEEE 15288", "DRV8838-Q1"),
    )
    assert _items(index, drive) == [
        ("drive", "DRV8837", "not_covered", "named_part"),
        ("drive", "DRV8838-Q1", "not_covered", "named_part"),
    ]


def test_a_name_covered_only_in_another_role_s_files_is_an_item(index: KnowledgeIndex) -> None:
    firmware = ModuleNames(module="loop", role="firmware", named_parts=("DRV8838", "IEEE 15288"))
    found = check_plan_names(index, (firmware,), skills="on")
    assert [(c.match.name, c.match.verdict, c.verdict, c.read) for c in found.checks] == [
        ("DRV8838", "covered", "not_covered", ()),
        ("IEEE 15288", "covered", "covered", found.checks[1].match.places),
    ]
    assert [i.name for i in found.items] == ["DRV8838"]


def test_a_name_covered_only_in_the_skill_file_is_an_item_when_skills_are_off(
    index: KnowledgeIndex,
) -> None:
    power = ModuleNames(module="power", role="electrical", named_parts=("MP4423H",))
    assert _items(index, power, skills="on") == []
    assert _items(index, power, skills="off") == [("power", "MP4423H", "not_covered", "named_part")]


def test_an_ambiguous_name_is_an_item_and_never_covered(index: KnowledgeIndex) -> None:
    safety = ModuleNames(
        module="safety",
        role="firmware",
        named_parts=("IEC 61508-3:2010", "DRV8838 or MP4423H", "—"),
    )
    assert _items(index, safety) == [
        ("safety", "IEC 61508-3:2010", "ambiguous", "named_part"),
        ("safety", "DRV8838 or MP4423H", "ambiguous", "named_part"),
        ("safety", "—", "ambiguous", "named_part"),
    ]


def test_names_that_read_as_one_are_one_item_with_each_source(index: KnowledgeIndex) -> None:
    drive = ModuleNames(
        module="drive",
        role="electrical",
        named_parts=("DRV8837", "drv-8837"),
        part_numbers=("DRV 8837", "DRV8838"),
    )
    assert _items(index, drive) == [
        ("drive", "DRV8837", "not_covered", "named_part", "part_number")
    ]


def test_a_part_number_alone_is_an_item_by_its_own_source(index: KnowledgeIndex) -> None:
    drive = ModuleNames(
        module="drive", role="electrical", named_parts=(), part_numbers=("TB6612FNG",)
    )
    assert _items(index, drive) == [("drive", "TB6612FNG", "not_covered", "part_number")]


def test_one_name_in_two_modules_is_an_item_for_each_in_the_plan_s_order(
    index: KnowledgeIndex,
) -> None:
    second = ModuleNames(module="second", role="mechanical", named_parts=("ISO 5272", "DRV8837"))
    first = ModuleNames(module="first", role="electrical", named_parts=("DRV8837", "ISO 527-2"))
    assert _items(index, second, first) == [
        ("second", "ISO 5272", "not_covered", "named_part"),
        ("second", "DRV8837", "not_covered", "named_part"),
        ("first", "DRV8837", "not_covered", "named_part"),
        ("first", "ISO 527-2", "not_covered", "named_part"),
    ]


def test_the_check_records_the_index_it_was_made_against(index: KnowledgeIndex) -> None:
    found = check_plan_names(index, (), skills="on")
    assert (found.index_digest, found.index_version, found.checks, found.items) == (
        index.digest,
        1,
        (),
        (),
    )


def test_an_item_keeps_the_name_as_first_written_and_its_read_form(index: KnowledgeIndex) -> None:
    drive = ModuleNames(module="drive", role="electrical", named_parts=("drv-8837",))
    (item,) = check_plan_names(index, (drive,), skills="on").items
    assert item == ResearchItem(
        module="drive",
        name="drv-8837",
        key="drv8837",
        verdict="not_covered",
        sources=("named_part",),
    )


def test_two_modules_of_one_name_are_refused(index: KnowledgeIndex) -> None:
    one = ModuleNames(module="drive", role="electrical", named_parts=())
    with pytest.raises(ResearchTriggerError, match="share a name"):
        check_plan_names(index, (one, one), skills="on")


@pytest.mark.parametrize("role", ["staging", "reviewers", "../electrical", "Electrical", ""])
def test_a_module_whose_role_is_no_role_name_is_refused(index: KnowledgeIndex, role: str) -> None:
    odd = ModuleNames(module="drive", role=role, named_parts=("DRV8838",))
    with pytest.raises(ResearchTriggerError, match="role"):
        check_plan_names(index, (odd,), skills="on")


def _module(name: str, role: str) -> PlannedModule:
    return PlannedModule(name=name, role=role, module_dir=f"modules/{name}", spec="A module.")


def _component(node: str, role: str, part_number: str | None) -> Component:
    return Component(
        node=node,
        domain="electrical",
        role=role,
        label="A part",
        own=(),
        shared=(),
        part_number=part_number,
    )


def test_a_part_number_goes_to_every_module_of_its_component_s_role() -> None:
    modules = (
        _module("drive", "electrical"),
        _module("loop", "control"),
        _module("aux", "electrical"),
    )
    components = (
        _component("electrical.driver", "electrical", "DRV8838"),
        _component("electrical.cell", "electrical", None),
        _component("control.imu", "control", "LSM6DS33"),
        _component("electrical.regulator", "electrical", "MP4423H"),
    )
    assert part_numbers_by_module(modules, components) == {
        "drive": ("DRV8838", "MP4423H"),
        "loop": ("LSM6DS33",),
        "aux": ("DRV8838", "MP4423H"),
    }


def test_a_part_number_whose_role_has_no_module_is_refused() -> None:
    with pytest.raises(ResearchTriggerError, match="has no module"):
        part_numbers_by_module(
            (_module("drive", "electrical"),),
            (_component("firmware.mcu", "firmware", "ATmega32U4"),),
        )


def test_a_component_without_a_part_number_needs_no_module() -> None:
    assert part_numbers_by_module(
        (_module("drive", "electrical"),), (_component("firmware.mcu", "firmware", None),)
    ) == {"drive": ()}
