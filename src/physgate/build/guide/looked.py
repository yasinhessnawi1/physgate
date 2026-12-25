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
)
from physgate.build.guide.source import (
    AFTER_YES,
    AFTER_YES_INTRO,
    PERSON,
    PERSON_AT_JOINT,
    PERSON_TITLE,
)
from physgate.build.guide.stops import tells_of_power
from physgate.build.guide.warnings import dangerous

_BY_USB = re.compile(r"USB (?:port of a computer|wall charger)(?: \([A-Z]{1,3}\d{1,3}\))?")
_MOST_V = 5.0
#: What a part beside such a source may have been judged to be.
_NO_SOURCE = frozenset({"cut_metal", "fuse", "motor", "none", "polarised_capacitor"})
_JOINTS = "the shared joints"


def _kind(part: Part | None) -> str | None:
    return None if part is None or part.safety is None else part.safety.category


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
    if any(one.id not in by_usb and _kind(one) not in _NO_SOURCE for one in guide.parts):
        return False
    for item in guide.shopping:
        of_usb = bool(item.gives) and all(one.part in by_usb for one in item.gives)
        if not of_usb and (item.safety is None or item.safety.category not in _NO_SOURCE):
            return False
    for name, part, _, at in _things(guide):
        poles = {one[-1] for one in at if one and not one.startswith("contact marked ")} & {
            "+",
            "-",
            "\u2212",
        }
        turns = _kind(part) in ("motor", "polarised_capacitor")
        if len(poles) > 1 and not turns and not _BY_USB.fullmatch(name):
            return False
    if any(one.volts is not None and one.volts.value > _MOST_V for one in guide.power_nets):
        return False
    points = [one for one in guide.open_points if one.title != PERSON_TITLE]
    return not (
        points or guide.unwired or guide.unmeasured or guide.wiring_note or guide.battery_plug
    )


def needs_look(guide: Guide) -> bool:
    """Whether the guide has to stop for a person who knows electronics, by its own content."""
    return guide.schema_ != FIRST_SCHEMA and _electric(guide) and not _on_usb_alone(guide)


def is_after_yes(guide: Guide, held: DoList) -> bool:
    """Whether a list stands behind the stop, and says so at its head."""
    return (
        needs_look(guide)
        and held.title.startswith(AFTER_YES)
        and (held.intro or "").startswith(AFTER_YES_INTRO)
    )


def _source_steps(guide: Guide) -> list[WiringStep]:
    """The pictures that join what gives power, or what may: a source nobody judged is one too."""
    things = list(_things(guide))
    sure = {
        name for name, part, _, _ in things
        if _kind(part) in ("battery", "lithium_battery") or (
            _kind(part) == "supply" and part is not None and not re.match("Converter", part.name)
        )
    }  # fmt: skip
    contacts: dict[str, set[str]] = {}
    for name, _, _, at in things:
        # The marks on the robot's own plug are where the battery goes in, and give nothing.
        ends = {one[-1] for one in at if one and not one.startswith("contact marked ")}
        contacts.setdefault(name, set()).update(ends)
    found: list[WiringStep] = []
    for name, part, step, _ in things:
        nobody_knows = part is None or _kind(part) is None or (
            _kind(part) == "none" and part.drawn is None
        )  # fmt: skip
        poles = "+" in contacts[name] and bool(contacts[name] & {"-", "\u2212"})
        gives = _kind(part) in ("battery", "lithium_battery", "supply")
        if (gives or (nobody_knows and (not sure or poles))) and step not in found:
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
    return step.stops and step.title == PERSON_TITLE and PERSON in step.text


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
