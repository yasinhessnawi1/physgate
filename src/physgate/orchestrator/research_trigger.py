"""Which names of a plan the knowledge layer does not cover, module by module (ARCH-021).

Where research is on, the plan lists, for each module, the parts and standards it names, and a
run that asks which parts a person has also gives a maker's part number for some components.
This module checks each name against the knowledge index (:mod:`physgate.knowledge.index`) and
says, for every module, which names are covered, which are not, and which are ambiguous. Every
name that is not covered, and every ambiguous one, is one research item for that module: an
ambiguous name is never taken as covered, so a doubt costs a research session and never skips
one. Code decides; no model is asked whether something is covered.

A name counts as covered for a module only where the index's covering place lies in a file the
module's builder reads: the cross standards and its own role's standards and skill files, less
the skill file where the run's skills switch is off. A part covered only in another role's file
is not covered for this module, since nothing of that file reaches its builder.

A component's part number is checked for the modules of the component's role: the plan names a
component's role, not its module, so a part number goes to every module of that role, and a
component whose role has no module is refused rather than dropped.

Names within one module that read as one are one item, with each source it was named by; the
same name in two modules is an item for each, since each module's builder reads its own
findings. The order of the items is the order of the modules and of the names as given, so the
same plan always gives the same items. Nothing here reads a file other than through the index
it is handed, writes, or calls a model.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from physgate.flags import Skills
from physgate.knowledge import loader
from physgate.knowledge.exceptions import RoleNameError
from physgate.knowledge.index import KnowledgeIndex, Match, Place, Verdict
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.plan import Component, PlannedModule

#: Where a name of a module came from: the plan's list of named parts, or a component's part
#: number in a run that asks which parts a person has.
NameSource = Literal["named_part", "part_number"]


class ResearchTriggerError(OrchestratorError):
    """A plan's names cannot be checked: two modules of one name, or a role with no module."""


@dataclass(frozen=True)
class ModuleNames:
    """The names one module of a plan gives, with the module's role."""

    module: str
    role: str
    named_parts: tuple[str, ...]
    part_numbers: tuple[str, ...] = ()


@dataclass(frozen=True)
class NameCheck:
    """One name of one module, what the index says of it, and what that means for the module."""

    module: str
    source: NameSource
    match: Match
    #: ``covered`` only where a covering place lies in a file the module's builder reads.
    verdict: Verdict
    #: The covering places the module's builder reads.
    read: tuple[Place, ...]


@dataclass(frozen=True)
class ResearchItem:
    """One name a module needs researched: not covered for it, or ambiguous."""

    module: str
    #: The name as first written in the module's names.
    name: str
    #: The name as the index reads it.
    key: str
    verdict: Literal["not_covered", "ambiguous"]
    sources: tuple[NameSource, ...]


@dataclass(frozen=True)
class ResearchCheck:
    """A plan's names checked against one index: every check, and the items they give."""

    index_digest: str
    index_version: int
    checks: tuple[NameCheck, ...]
    items: tuple[ResearchItem, ...] = field(default=())


def builder_reads(role: str, *, skills: Skills) -> frozenset[str]:
    """The knowledge files a builder of ``role`` reads, relative to the knowledge root.

    Raises:
        ResearchTriggerError: ``role`` is not a role name a knowledge path can be built from.
    """
    try:
        loaded = loader.always_loaded(role, root=Path())
    except RoleNameError as exc:
        msg = "a module's role is not one a knowledge path can be built from"
        raise ResearchTriggerError(msg, role=role) from exc
    return frozenset(
        path.as_posix()
        for path in loaded
        if skills == "on" or not loader.is_skill_file(path, root=Path())
    )


def check_module(
    index: KnowledgeIndex, names: ModuleNames, *, skills: Skills
) -> tuple[tuple[NameCheck, ...], tuple[ResearchItem, ...]]:
    """Every name of one module checked, and the module's research items, in the given order."""
    readable = builder_reads(names.role, skills=skills)
    given: list[tuple[NameSource, str]] = [("named_part", n) for n in names.named_parts]
    given += [("part_number", n) for n in names.part_numbers]
    checks: list[NameCheck] = []
    items: dict[str, tuple[ResearchItem, list[NameSource]]] = {}
    for source, name in given:
        found = index.match(name)
        read = found.places_read_by(readable)
        verdict: Verdict = found.verdict
        if verdict == "covered" and not read:
            verdict = "not_covered"
        checks.append(
            NameCheck(module=names.module, source=source, match=found, verdict=verdict, read=read)
        )
        if verdict == "covered":
            continue
        if found.key in items:
            sources = items[found.key][1]
            if source not in sources:
                sources.append(source)
            continue
        item = ResearchItem(
            module=names.module, name=name, key=found.key, verdict=verdict, sources=()
        )
        items[found.key] = (item, [source])
    return tuple(checks), tuple(
        ResearchItem(
            module=item.module,
            name=item.name,
            key=item.key,
            verdict=item.verdict,
            sources=tuple(sources),
        )
        for item, sources in items.values()
    )


def check_plan_names(
    index: KnowledgeIndex, modules: Sequence[ModuleNames], *, skills: Skills
) -> ResearchCheck:
    """Every module's names checked against ``index``, and the research items they give.

    Raises:
        ResearchTriggerError: two modules share a name, or a module's role is not a role name.
    """
    seen: set[str] = set()
    checks: list[NameCheck] = []
    items: list[ResearchItem] = []
    for names in modules:
        if names.module in seen:
            msg = "two modules of the plan share a name"
            raise ResearchTriggerError(msg, module=names.module)
        seen.add(names.module)
        module_checks, module_items = check_module(index, names, skills=skills)
        checks += module_checks
        items += module_items
    return ResearchCheck(
        index_digest=index.digest,
        index_version=index.version,
        checks=tuple(checks),
        items=tuple(items),
    )


def part_numbers_by_module(
    modules: Sequence[PlannedModule], components: Iterable[Component]
) -> Mapping[str, tuple[str, ...]]:
    """Each module's part numbers: those of the components of its role, in the plan's order.

    A component without a part number gives none.

    Raises:
        ResearchTriggerError: a component with a part number has a role no module has.
    """
    by_role: dict[str, list[str]] = {}
    for module in modules:
        by_role.setdefault(module.role, []).append(module.name)
    out: dict[str, list[str]] = {module.name: [] for module in modules}
    for component in components:
        if component.part_number is None:
            continue
        owners = by_role.get(component.role)
        if not owners:
            msg = "a component's role has no module, so its part number cannot be checked"
            raise ResearchTriggerError(msg, node=component.node, role=component.role)
        for owner in owners:
            out[owner].append(component.part_number)
    return {name: tuple(numbers) for name, numbers in out.items()}
