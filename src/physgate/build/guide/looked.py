"""The checker's own reading of the one stop that no guide with electrics may lack.

The writer decides by :mod:`.source` whether a guide needs a person to look first. This module does
not ask it. It reads the wiring, the parts and the lists of the finished guide again, and holds
every guide to the stop but one: a guide whose only sources are USB ports of a computer or USB
wall chargers, each by its whole name, with every other part judged to be none and nothing left
open. A writer that believes there is no battery is refused here all the same.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from physgate.build.guide.said import NO_RECORD
from physgate.build.guide.schema import (
    FIRST_SCHEMA,
    DoList,
    DoStep,
    Guide,
    Part,
    ShownBuild,
    ShownPart,
    WiringStep,
    WrittenByCode,
)
from physgate.build.guide.source import (
    AFTER_YES,
    AFTER_YES_INTRO,
    EARLY_HEAD,
    EARLY_IN_STEP,
    PAGES,
    PERSON,
    PERSON_AT_JOINT,
    PERSON_TITLE,
    early_steps,
    told_as,
)
from physgate.build.guide.stops import (
    MOTORS_UNCHECKED,
    NO_DRIVING,
    NO_MOVING,
    bare_fuses,
    tells_of_power,
)
from physgate.build.guide.warnings import dangerous
from physgate.build.guide.words import said_as

_BY_USB = re.compile(r"USB (?:port of a computer|wall charger)(?: \([A-Z]{1,3}\d{1,3}\))?")
_MOST_V = 5.0
_JOINTS = "the shared joints"
#: How a step of the assembly names the pictures whose joints it makes.
_JOINS = re.compile(r"\bpictures? \d[\d, and]* of the wiring\b")
#: What a part may have been judged to be that takes power or lets it pass.
_TAKES = frozenset({"cut_metal", "fuse", "motor", "polarised_capacitor"})
_SOURCES = frozenset({"battery", "lithium_battery", "mains", "supply"})
#: The pictures of things that may hold cells or be anything, or that anything is plugged into.
_MAY_BE_ANYTHING = frozenset(
    {
        "balboa_board", "balboa_kit", "half_breadboard", "header_socket", "lipo_2s_xt60",
        "ph_header_3", "pin_strip", "plain_block", "plain_cylinder", "round_cell",
    }
)  # fmt: skip


def _kind(part: Part | None) -> str | None:
    return None if part is None or part.safety is None else part.safety.category


def _is_none(part: Part | None) -> bool:
    """Whether the guide itself shows that a part gives no power, whatever its name is.

    To be called a motor or a fuse is not enough: there has to be the file it was made to, or the
    picture of a thing that is known.
    """
    if part is None or part.safety is None or part.safety.category in _SOURCES:
        return False
    if part.file is not None:
        return True
    return part.drawn is not None and part.drawn.name not in _MAY_BE_ANYTHING


def _unseen(guide: Guide) -> frozenset[str]:
    """The sides of the wiring that a person has to look at before anything is joined to them."""
    tied = frozenset(guide.tied_by_number)
    return frozenset(
        name for name, part, _, _ in _things(guide) if name not in tied or not _is_none(part)
    )


def _tips(guide: Guide) -> list[str]:
    """The checks that put a tip of the multimeter on a thing that nobody has looked at yet."""
    unseen = tuple(f" {name.casefold()}" for name in _unseen(guide))
    return [
        f"the check of the line {net.name} puts a tip where a person has to look first"
        for net in guide.power_nets
        if any((at or "").casefold().endswith(unseen) for at in (net.at, net.returns_at))
    ]


def _things(guide: Guide) -> Iterator[tuple[str, Part | None, WiringStep, frozenset[str]]]:
    """Each side of each picture of the wiring that is a thing: its name, its part, its contacts."""
    parts = {one.id: one for one in guide.parts}
    for step in guide.wiring:
        starts = frozenset(one.start for one in step.wires)
        ends = frozenset(one.end for one in step.wires)
        yield step.left, parts.get(step.left_part or ""), step, starts
        if step.right.casefold() != _JOINTS:
            yield step.right, parts.get(step.right_part or ""), step, ends


def _electric(guide: Guide) -> bool:
    lists = (guide.wiring, guide.rails, guide.power_nets, guide.unmeasured, guide.unwired)
    if any(lists) or guide.program or guide.wiring_checks or guide.battery_plug:
        return True
    judged = [one.safety for one in guide.parts] + [one.safety for one in guide.shopping]
    return any(one is None or one.category not in ("cut_metal", "none") for one in judged)


def _on_usb_alone(guide: Guide) -> bool:
    """Whether the guide shows that a computer or a USB wall charger is all that feeds the robot."""
    by_usb = {
        part.id
        for name, part, _, _ in _things(guide)
        if part is not None
        and part.safety is not None
        and part.safety.category == "supply"
        and part.safety.rating is not None
        and part.safety.rating.value == _MOST_V
        and _BY_USB.fullmatch(part.name)
        and _BY_USB.fullmatch(name)
    }
    if not by_usb or not guide.power_nets:
        return False
    if not all(one.id in by_usb or _is_none(one) for one in guide.parts):
        return False
    if not all((part is not None and part.id in by_usb) or name not in _unseen(guide)
               for name, part, _, _ in _things(guide)):  # fmt: skip
        return False
    for item in guide.shopping:
        if item.gives and all(one.part in by_usb for one in item.gives):
            continue
        kind = None if item.safety is None else item.safety.category
        # A thing to get that is no part of the guide is known where the program asks for it.
        ours = bool(item.gives) or item.lab or isinstance(item.source, WrittenByCode)
        if not ours or (kind != "none" and kind not in _TAKES):
            return False
    if any(one.volts is not None and one.volts.value > _MOST_V for one in guide.power_nets):
        return False
    points = [one for one in guide.open_points if one.title != PERSON_TITLE]
    return not (
        points or guide.unwired or guide.unmeasured or guide.wiring_note or guide.battery_plug
    )


#: What may stand at the head of a page behind the stop: the words of the stop, and after them
#: nothing but what the program says of the motors.
_INTROS = frozenset(
    " ".join((AFTER_YES_INTRO, *more))
    for more in (
        (), (NO_MOVING,), (NO_DRIVING,), (MOTORS_UNCHECKED,), (MOTORS_UNCHECKED, NO_MOVING),
        (MOTORS_UNCHECKED, NO_DRIVING),
    )
)  # fmt: skip


def needs_look(guide: Guide) -> bool:
    """Whether the guide has to stop for a person who knows electronics, by its own content."""
    return guide.schema_ != FIRST_SCHEMA and _electric(guide) and not _on_usb_alone(guide)


def is_after_yes(guide: Guide, held: DoList) -> bool:
    """Whether a list stands behind the stop, and says so at its head."""
    return (
        needs_look(guide)
        and held.title.removeprefix(AFTER_YES) in PAGES
        and held.title.startswith(AFTER_YES)
        and held.intro in _INTROS
        and held.warning is None
    )


def _source_steps(guide: Guide) -> list[WiringStep]:
    """The pictures that join what gives power, or what the guide does not show to give none."""
    found: list[WiringStep] = []
    unseen = _unseen(guide)
    for name, _, step, _ in _things(guide):
        if name in unseen and step not in found:
            found.append(step)
    return found


def _powers(guide: Guide, step: DoStep) -> bool:
    """Whether a thing to do gives power, by its words or by what it shows."""
    live = {one.id for one in guide.parts if _kind(one) in ("battery", "lithium_battery", "supply")}
    shown = any(
        one.part in live if isinstance(one, ShownPart) else one.supply == "micro_usb_cable"
        for one in step.shows
        if not isinstance(one, ShownBuild)
    )
    said = (step.title, step.text, step.right_when or "", step.warning or "")
    return shown or any(map(tells_of_power, said))


def _is_stop(step: DoStep) -> bool:
    beside = (step.right_when, step.warning)
    return step.stops and (step.title, step.text, *beside) == (PERSON_TITLE, PERSON, None, None)


def _of_pages(guide: Guide, name: str, held: tuple[DoList, ...]) -> list[str]:
    """That one section of the guide stops before anything of it gives power."""
    found: list[str] = []
    stopped = False
    for one in held:
        if is_after_yes(guide, one):
            if not stopped:
                found.append(f"the list {one.id} comes before the stop that it says it follows")
            continue
        if stopped:
            found.append(f"the list {one.id} follows the stop, and does not say so at its head")
        for at, step in enumerate(one.steps):
            if _is_stop(step):
                stopped = True
                if at != len(one.steps) - 1:
                    found.append(f"the list {one.id} goes on behind its stop")
                break
            if not step.stops and _powers(guide, step):
                found.append(f"the step {step.id} gives power before a person has looked")
    if held and not stopped:
        found.append(f"the {name} do not stop for a person who knows electronics")
    return found


#: A name that says no more than a kind of thing, with a mark or a number behind it.
_BARE = re.compile(
    r"(?:Part|Piece|Motor|Fuse|Battery|Capacitor|Converter|Mains part|Power source)"
    r"(?:(?: [^\s()\u201c]+)?(?: \([^()\u201c]*\))*| no\. [0-9]+(?: \([^()]*\))*)"
)
_CELLS_IN, _FUSE_IN = (
    f"Holder of the {what}, which the design does not name" for what in ("cells", "fuse")
)
_NOT_CHOSEN = "Robot-side plug, still an open question"
#: What is used up in the build and holds no power, as the shopping list pictures it.
_NO_PARTS = frozenset(
    {"contact_glue", "filament", "metal_sheet", "sensor_cable", "solder", "strap", "tape"}
)


def _is_no_name(said: str) -> bool:
    """Whether what stands as a part's name in the design reads as a sentence or an order."""
    return said_as(said) != said or tells_of_power(said)


def _to_show(guide: Guide) -> list[str]:
    """Each thing that a person has to have seen before the first joint, read from the guide.

    The sides of the pictures come first. Then comes each thing to get that is no side of one, but
    for what the guide itself shows to give no power by a part number that its design recorded.
    """
    found = [name for name, _, _, _ in _things(guide)]
    joined = {part.id for _, part, _, _ in _things(guide) if part is not None}
    lines = {one.part: item for item in guide.shopping for one in item.gives}
    for part in guide.parts:
        if part.file is not None or part.id in joined:
            continue
        item = lines.get(part.id)
        told = item is None or item.why != NO_RECORD
        if part.id not in guide.unwired and told and _is_none(part):
            continue
        found.append(part.name if item is None else item.name)
    for item in guide.shopping:
        if item.gives or item.lab or isinstance(item.source, WrittenByCode):
            continue
        harmless = item.safety is not None and item.safety.category == "none"
        if not harmless or set(item.supplies) - _NO_PARTS or _BARE.fullmatch(item.name):
            found.append(item.name)
    checks = () if guide.wiring_checks is None else guide.wiring_checks.steps
    found += [_CELLS_IN] if any("where the cells go" in one.title for one in checks) else []
    found += [_FUSE_IN] if bare_fuses(guide.parts) else []
    return list(dict.fromkeys(found))


def _not_chosen(guide: Guide, names: list[str]) -> list[str]:
    """Which of ``names`` the design does not settle: they stand for no part to get."""
    without = {name for name, part, _, _ in _things(guide) if part is None}
    without |= {_CELLS_IN, _FUSE_IN}
    return [one for one in names if one in without or one.startswith(_NOT_CHOSEN)]


def _open_joints(guide: Guide) -> list[str]:
    """The pictures that join a part which is not chosen yet, and do not wait."""
    return [
        f"the wiring step {step.id} joins a part that is not chosen yet, and does not wait"
        for name, _, step, _ in _things(guide)
        if name.startswith(_NOT_CHOSEN) and not step.stops
    ]


def _begins_with_look(guide: Guide) -> bool:
    """Whether the wiring begins with the look at all of its parts, whole and word for word."""
    all_ = _to_show(guide)
    called = {one.name: one for one in guide.called}
    unnamed = any(_BARE.fullmatch(one) and one not in called for one in all_)
    if unnamed or any(_is_no_name(one.said) for one in guide.called if one.said is not None):
        return False
    held = guide.wiring_first
    if held is None or (held.title, held.intro, held.warning) != (EARLY_HEAD, None, None):
        return False
    there = tuple((one.title, one.text, one.items, one.right_when, one.stops) for one in held.steps)
    more = any(one.warning or one.shows or one.file or one.key for one in held.steps)
    names = [told_as(one, called.get(one)) for one in all_]
    return not more and there == early_steps(names, _not_chosen(guide, all_), guide.wording)


def _joins_early(guide: Guide) -> list[str]:
    """The steps of the assembly that join wires, and do not send their reader to that look."""
    return [
        f"the step {one.id} joins wires before a person has looked at the parts"
        for one in guide.assembly
        if _JOINS.search("\n".join(one.text)) and EARLY_IN_STEP not in one.before
    ]


def lacks_look(guide: Guide) -> list[str]:
    """Where the guide lacks the stop: in its open points, its wiring, its program or its tests."""
    if not needs_look(guide):
        return []
    found: list[str] = []
    if not any(one.title == PERSON_TITLE and one.text == PERSON for one in guide.open_points[:1]):
        found.append("the first open point does not say that a person who knows electronics looks")
    if dangerous(guide):
        # Such a guide has no wiring and no page of the power at all.
        return found
    if (guide.wiring or guide.unwired) and not _begins_with_look(guide):
        found.append("the wiring does not begin with a person who looks at all of its parts")
    found += _open_joints(guide)
    found += _joins_early(guide)
    if guide.wiring:
        checks = () if guide.wiring_checks is None else guide.wiring_checks.steps
        if not checks or not _is_stop(checks[-1]):
            found.append("the checks of the wiring do not end with the stop for that person")
    found += [
        f"the wiring step {one.id} joins a source, and does not wait for that person"
        for one in _source_steps(guide)
        if not one.stops or PERSON_AT_JOINT not in (one.text or "")
    ]
    found += _tips(guide)
    found += _of_pages(guide, "pages of the program", guide.program)
    return found + _of_pages(guide, "tests", guide.tests)
