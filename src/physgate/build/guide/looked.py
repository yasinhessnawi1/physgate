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
)
from physgate.build.guide.stops import MOTORS_UNCHECKED, NO_DRIVING, NO_MOVING, tells_of_power
from physgate.build.guide.warnings import dangerous

_BY_USB = re.compile(r"USB (?:port of a computer|wall charger)(?: \([A-Z]{1,3}\d{1,3}\))?")
_MOST_V = 5.0
_JOINTS = "the shared joints"
#: How a step of the assembly names the pictures whose joints it makes.
_JOINS = re.compile(r"\bpictures? \d[\d, and]* of the wiring\b")
#: What a part may have been judged to be that takes power or lets it pass.
_TAKES = frozenset({"cut_metal", "fuse", "motor", "polarised_capacitor"})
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
    """Whether the guide itself shows that a part gives no power, whatever its name is."""
    if part is None or part.safety is None:
        return False
    if part.drawn is not None and part.drawn.name in _MAY_BE_ANYTHING:
        return False
    own = part.file is not None
    kind = part.safety.category
    return kind in _TAKES or (kind == "none" and (own or part.drawn is not None))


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
    if not all((part is not None and part.id in by_usb) or _is_none(part)
               for _, part, _, _ in _things(guide)):  # fmt: skip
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
    for _, part, step, _ in _things(guide):
        if not _is_none(part) and step not in found:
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


def _begins_with_look(guide: Guide) -> bool:
    """Whether the wiring begins with the look at all of its parts, whole and word for word."""
    names = {one.id: one.name for one in guide.parts}
    all_ = [name for name, _, _, _ in _things(guide)]
    all_ += [names[one] for one in guide.unwired if one in names]
    held = guide.wiring_first
    if held is None or (held.title, held.intro, held.warning) != (EARLY_HEAD, None, None):
        return False
    there = tuple((one.title, one.text, one.right_when, one.stops) for one in held.steps)
    more = any(one.warning or one.shows or one.file or one.key for one in held.steps)
    return not more and there == early_steps(dict.fromkeys(all_))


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
    found += _of_pages(guide, "pages of the program", guide.program)
    return found + _of_pages(guide, "tests", guide.tests)
