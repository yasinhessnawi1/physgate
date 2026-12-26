"""The safety warnings a guide must carry: a table in code, chosen by what the guide's parts are.

A guide's own texts are written by an AI or a person and may forget a danger or soften it. The
warnings here may not: :func:`required` works out from the guide alone which it must have, where,
and in which words, and the checker refuses a guide that has any other. :func:`warned` puts them
in, so nobody writes one by hand.

What a part is comes from its safety category. A part with none was judged by nobody: the guide
then says that no rule covers it, which is not the same as saying that it is safe. A category that
the part's own role or picture gives the lie to is refused (:func:`faults`).

Mains, or a net over what a person may touch, is no case for a warning: such a guide has no build
steps at all.

The table finds the dangers of a kind of part. It cannot see a fault of the design.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from physgate.build.guide.plugs import lacks_fuse, weak_fuses
from physgate.build.guide.schema import (
    RATED,
    Drawing,
    Guide,
    Part,
    RuleName,
    RuleWarning,
    Safety,
    SafetyCategory,
)
from physgate.build.guide.source import PERSON_LIST, is_battery
from physgate.build.guide.stops import BATTERY_IN, bare_fuses

#: The highest voltages a guide may lead a person to build with: alternating current, and direct
#: current. Where a net does not say which it is, the lower one holds.
MOST_AC_V = 50.0
MOST_DC_V = 120.0

#: A place in the guide that holds warnings: what kind of place, and its id there.
Place = tuple[str, str]
GUIDE: Place = ("guide", "")
WIRING: Place = ("wiring", "")

#: What some pictures and roles are, whatever a guide says of them.
PICTURED: Mapping[Drawing, SafetyCategory] = {
    "capacitor": "polarised_capacitor",
    "cartridge_fuse": "fuse",
    "fuse_holder": "fuse",
    "gearmotor_25d": "motor",
    "lipo_2s_xt60": "lithium_battery",
    "micro_gearmotor": "motor",
    "pigtail_fuse": "fuse",
    "round_cell": "battery",
}
#: Every category, the gravest first.
GRAVEST: tuple[SafetyCategory, ...] = (
    "mains",
    "lithium_battery",
    "battery",
    "supply",
    "polarised_capacitor",
    "fuse",
    "motor",
    "cut_metal",
    "none",
)
_BATTERIES: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
_POWERED: frozenset[SafetyCategory] = _BATTERIES | {"supply"}


def _lithium(name: str) -> str:
    return (
        f"{name} is a lithium battery. Charge it only with a charger made for its type, on a "
        "surface that does not burn, and stay with it. Never join its two poles, puncture it, "
        "bend it or let it get wet. Store it partly charged, in a fire-safe bag, away from heat. "
        "Do not use one that is swollen, damaged or hot."
    )


def _like_lithium(name: str) -> str:
    return (
        f"The design does not show that {name} has no battery in it, so treat it as a lithium "
        "battery: do not short, open, puncture or bend it, keep it dry, and do not leave it alone "
        "while it charges. Do not use one that is swollen, damaged or hot."
    )


def _unplugged(name: str, *, told: bool) -> str:
    if not told:
        return (
            f"Keep {name} out of the robot and unplugged. This guide does not have the steps that "
            "must come before it is connected."
        )
    return (
        f"Keep {name} out of the robot until the wiring is done and checked and a person who knows "
        "electronics has said yes, and unplugged until the first power-up step. Do not build, wire "
        "or solder anything while it is in the robot."
    )


def _fuse(name: str, safety: Safety, *, holder: bool = False, waits: bool = False) -> str:
    if waits and safety.rating is not None:
        # Whether it goes in, and into what, is an open point: nobody is told to fit it.
        return (
            f"Do not fit {name} yet: an open point of this guide on the fuse comes first. The "
            f"design states {safety.rating.value:g} {safety.rating.unit} for it. Never fit one "
            "with a higher figure, and never bridge it."
        )
    if safety.rating is None:
        return f"Never bridge {name}, and never run the build without it."
    if holder:
        # The figure is the fuse's: a holder has a rating of its own, which is another one.
        return (
            f"The fuse that goes into {name} is one of {safety.rating.value:g} "
            f"{safety.rating.unit}, as the design states, and no higher. Never bridge it."
        )
    return (
        f"Fit {name} with the rating the design states, {safety.rating.value:g} "
        f"{safety.rating.unit}, and no higher. Never bridge it."
    )


def _net(name: str, at: str | None) -> str:
    """A net as a label, with a pin where it is found."""
    return f"\u201c{name}\u201d" + ("" if at is None else f" (at {at})")


def _polarity(name: str, safety: Safety) -> str:
    start = f"{name} has a plus leg and a minus leg, and can burst when it is turned round."
    if safety.polarity is None:
        return (
            f"{start} The design does not record which leg goes where. Do not connect it until "
            "that is known."
        )
    return (
        f"{start} The plus leg goes to {_net(safety.polarity.plus, None)} and the minus leg to "
        f"{_net(safety.polarity.minus, None)}."
    )


#: The checks themselves are the steps of one list, in their order: said here, a check would come
#: before the multimeter is set and the battery is out.
POWER_CHECK = (
    "Do the checks of this list one after another, from the first to the last, before anything "
    "gets power. Leave out a check that says it has to wait for a part or a joint, and go on with "
    "the next one. Once that part is in, do the whole list again. The multimeter is set first, "
    "then everything that gives power is taken away, and only then a tip touches the robot. If it "
    "sounds where it must be silent, find the fault first."
)


FIRST_POWER_UP = (
    "The first time it has power, hold it so that its wheels and moving parts touch nothing, and "
    "keep a hand near the switch. Keep fingers, hair and cables away from what turns."
)
#: The same where the guide leads to no power: it speaks of no time when it has some.
NO_POWER_YET = (
    "Its motors can turn as soon as anything gives them power, a cable from a computer too. "
    "Connect nothing until every question of this guide is answered."
)
SOLDER = (
    "A soldering iron is hot enough to burn skin and start a fire. Keep it in its stand, solder "
    "with fresh air or a fume extractor, wear eye protection, and wash your hands afterwards."
)
#: What stands before the first joint of the wiring, whatever else is said there.
SOLDER_FIRST = "Solder only while nothing has power, and never on a battery itself."
#: Said with it wherever wires may be soldered.
TUBE_FIRST = (
    "Put a piece of heat-shrink tube on each wire before you solder it: afterwards it cannot go on."
)
#: A step that sends its reader to pictures of the wiring has joints before that page is reached.
JOINS_NOW = re.compile(r"\bpictures? [0-9][0-9, and]* of the wiring\b")
MAINS = (
    "This design has mains voltage, or a voltage that can kill. This guide gives no steps to build "
    "it. A person qualified for electrical work must plan and check the build."
)


#: How many letters of names one warning lists; more of them are counted.
MOST_NAMED = 500


def _sharp(names: Sequence[str]) -> str:
    *most, last = names
    said, them = (f"{', '.join(most)} and {last} are", "them") if most else (f"{last} is", "it")
    if len(said) > MOST_NAMED:
        said, them = f"{len(names)} of the parts here are", "them"
    return (
        f"{said} cut metal with sharp edges and corners. Wear gloves to handle {them}, and remove "
        f"the burrs with a file. Clamp {them} before you drill, cut or bend {them}, and wear eye "
        "protection."
    )


def _rating_missing(name: str) -> str:
    return (
        f"The design does not record the rating of {name}. Stop here until someone who knows the "
        "design has decided it. Do not guess."
    )


def _no_rule(name: str) -> str:
    return f"No safety rule covers this part: {name}. Read what its maker says about safety first."


def _wiring_missing(name: str) -> str:
    return (
        f"The design's wiring list does not say how {name} is joined to power. Do not connect it "
        "until someone who knows the design has said how."
    )


def dangerous(guide: Guide) -> list[str]:
    """What in the guide has mains, or a voltage no guide leads a person to build with."""
    found = [
        f"the net {net.name}"
        for net in guide.power_nets
        if net.volts is not None
        and net.volts.value > (MOST_DC_V if net.current == "dc" else MOST_AC_V)
    ]
    judged = [(one.id, one.safety) for one in guide.parts]
    judged += [(one.id, one.safety) for one in guide.shopping]
    for name, safety in judged:
        if safety is None:
            continue
        most = MOST_DC_V if safety.category in _BATTERIES else MOST_AC_V
        volts = safety.rating is not None and safety.rating.unit == "V"
        if safety.category == "mains" or (
            volts and safety.rating is not None and safety.rating.value > most
        ):
            found.append(name)
    return found


@dataclass
class _Asked:
    """The warnings asked for so far, by their place; one is asked for once in a place."""

    held: dict[Place, list[RuleWarning]] = field(default_factory=dict)
    sharp: dict[Place, list[str]] = field(default_factory=dict)

    def cut(self, places: Iterable[Place], name: str) -> None:
        """Ask for the warning of sharp metal, said once in a place for all that is sharp there."""
        for place in tuple(places) or (GUIDE,):
            names = self.sharp.setdefault(place, [])
            if name not in names:
                names.append(name)
            said = RuleWarning(rule="sharp_metal", text=_sharp(names))
            held = self.held.setdefault(place, [])
            at = next((i for i, one in enumerate(held) if one.rule == "sharp_metal"), len(held))
            held[at : at + 1] = [said]

    def at(self, places: Iterable[Place], rule: RuleName, text: str) -> None:
        """Ask for the warning at each of ``places``, or for the whole guide where there is none."""
        one = RuleWarning(rule=rule, text=text)
        for place in tuple(places) or (GUIDE,):
            held = self.held.setdefault(place, [])
            if one not in held:
                held.append(one)


def _judge(
    asked: _Asked,
    name: str,
    safety: Safety,
    *,
    steps: tuple[Place, ...],
    lists: tuple[Place, ...],
    wiring: tuple[Place, ...],
    first: tuple[Place, ...],
    powered: bool,
    told: bool,
    holder: bool = False,
    stores: bool = False,
    waits: bool = False,
) -> None:
    """Ask for what the table says of one part or shopping line.

    ``stores`` where it is held to be a battery, and ``waits`` where its fuse is an open point.
    """
    category = safety.category
    if category == "lithium_battery":
        asked.at((*lists, *steps), "lithium_battery", _lithium(name))
    elif stores and category not in _BATTERIES:
        asked.at((*lists, *steps), "lithium_battery", _like_lithium(name))
    if stores:
        asked.at((*steps, *wiring), "battery_unplugged", _unplugged(name, told=told))
    if category == "fuse":
        asked.at((*lists, *steps, *wiring), "fuse", _fuse(name, safety, holder=holder, waits=waits))
    if category == "polarised_capacitor":
        # A step lays it aside and joins neither leg.
        asked.at(wiring, "polarity", _polarity(name, safety))
    if category == "motor" and powered:
        asked.at(first, "first_power_up", FIRST_POWER_UP if told else NO_POWER_YET)
    if category == "cut_metal":
        asked.cut((*lists, *steps), name)
    if category in RATED and safety.rating is None:
        asked.at((*lists, *steps, *wiring), "rating_missing", _rating_missing(name))


def _is_drawn(part: Part, name: str) -> bool:
    return part.drawn is not None and part.drawn.name == name


def gives_power(part: Part) -> bool:
    """Whether power comes from the part: a battery, or a supply."""
    return part.safety is not None and part.safety.category in _POWERED


def has_joints(guide: Guide) -> bool:
    """Whether the design has something to solder or to join, on a page that says how."""
    return bool(guide.wiring or guide.unwired) and not dangerous(guide)


def waiting_fuses(guide: Guide) -> frozenset[str]:
    """The fuses that nobody may fit yet: what they go into, or their strength, is open."""
    fuses = weak_fuses(guide.parts)
    if lacks_fuse(guide):
        # Nobody knows yet where on the battery's line it goes.
        fuses = tuple(one for one in guide.parts if one.safety and one.safety.category == "fuse")
    return bare_fuses(guide.parts) | {one.id for one in fuses}


def connects(guide: Guide) -> bool:
    """Whether a test of the guide says when the power is connected, and none says to stop.

    The stop for the person who looks first is none of these: what comes after it is still told.
    """
    lists = [one for one in guide.tests if one.id != PERSON_LIST]
    return bool(lists) and not any(step.stops for held in lists for step in held.steps)


def required(guide: Guide) -> dict[Place, tuple[RuleWarning, ...]]:
    """Every warning the table asks of ``guide``, by the place it must stand in."""
    asked = _Asked()
    # Nobody is told to power or to measure a build whose voltage can kill.
    powered = not dangerous(guide)
    kind = {one.id: one.part for one in guide.instances}
    steps: dict[str, list[Place]] = {one.id: [] for one in guide.parts}

    def comes(part: str, step: str) -> None:
        if ("step", step) not in steps[part]:
            steps[part].append(("step", step))

    for step in guide.assembly:
        for move in step.arrivals:
            for name in move.instances:
                comes(kind[name], step.id)
    for left in guide.unplaced:
        if left.step is not None:
            comes(left.part, left.step)
    into = next((one.id for one in guide.tests if one.id == BATTERY_IN), None)
    for part in guide.parts:
        # A battery goes in by a list of its own, once the wiring is done.
        if into is not None and is_battery(part):
            steps[part.id].append(("list", into))
    wiring = (WIRING,) if guide.wiring else ()
    # Power comes first from the computer's cable, and then from the battery: each has its list.
    power = [one for one in guide.tests if one.id not in (into, PERSON_LIST)]
    first = tuple(("list", one.id) for one in (*guide.program[-1:], *power[:1]))
    told = connects(guide)
    # A fuse and the holder it goes into are one thing to warn of in the step that brings both.
    fused = {
        place for one in guide.parts if _is_drawn(one, "cartridge_fuse") for place in steps[one.id]
    }
    category = {one.id: one.safety.category for one in guide.parts if one.safety is not None}
    open_fuses = waiting_fuses(guide)
    for part in guide.parts:
        lists: tuple[Place, ...] = tuple(
            ("shopping", item.id)
            for item in guide.shopping
            if any(given.part == part.id for given in item.gives)
        )
        lists += tuple(("making", one.part) for one in guide.making if one.part == part.id)
        if part.id in guide.unwired:
            asked.at((*lists, *wiring), "wiring_missing", _wiring_missing(part.name))
        if part.safety is None:
            asked.at(lists or steps[part.id], "no_rule", _no_rule(part.name))
            continue
        _judge(
            asked,
            part.name,
            part.safety,
            steps=tuple(
                one
                for one in steps[part.id]
                if one not in fused or not _is_drawn(part, "fuse_holder")
            ),
            lists=lists,
            wiring=() if fused and _is_drawn(part, "fuse_holder") else wiring,
            first=first,
            powered=powered,
            told=told,
            holder=_is_drawn(part, "fuse_holder"),
            stores=is_battery(part),
            waits=part.id in open_fuses,
        )
    for item in guide.shopping:
        here: Place = ("shopping", item.id)
        if item.safety is None:
            asked.at((here,), "no_rule", _no_rule(item.name))
        elif item.safety.category not in {category.get(given.part) for given in item.gives}:
            # A line whose parts are of its own category is already warned of by them.
            _judge(
                asked,
                item.name,
                item.safety,
                steps=(),
                lists=(here,),
                wiring=wiring,
                first=first,
                powered=powered,
                told=told,
                stores=is_battery(item),
                waits=bool(open_fuses),
            )
    # Beside the checks that go with it, where the guide has any.
    measured = wiring if guide.wiring_checks is None else (("list", guide.wiring_checks.id),)
    if powered and guide.power_nets:
        asked.at(measured, "power_check", POWER_CHECK)
    # Wires whose joints the design does not record may well be soldered.
    if guide.wiring and guide.joints != "plugged":
        early = tuple(
            ("step", one.id) for one in guide.assembly if JOINS_NOW.search("\n".join(one.text))
        )
        asked.at((*wiring, *early), "solder", SOLDER)
    if not powered:
        asked.at((GUIDE,), "mains", MAINS)
    return {place: tuple(held) for place, held in asked.held.items()}


def carried(guide: Guide) -> dict[Place, tuple[RuleWarning, ...]]:
    """The rule warnings ``guide`` has, by their place."""
    lists = [*guide.program, *guide.tests]
    lists += [one for one in (guide.wiring_first, guide.wiring_checks) if one is not None]
    held: dict[Place, tuple[RuleWarning, ...]] = {
        GUIDE: guide.rule_warnings,
        WIRING: guide.wiring_rule_warnings,
        **{("step", one.id): one.rule_warnings for one in guide.assembly},
        **{("list", one.id): one.rule_warnings for one in lists},
        **{("shopping", one.id): one.rule_warnings for one in guide.shopping},
        **{("making", one.part): one.rule_warnings for one in guide.making},
    }
    return {place: warnings for place, warnings in held.items() if warnings}


def warned(guide: Guide) -> Guide:
    """``guide`` with exactly the warnings the table asks of it, whatever it had."""
    asked = required(guide)

    def lists_of[T](kind: str, held: tuple[T, ...], id_of: str = "id") -> list[T]:
        return [
            one.model_copy(  # type: ignore[attr-defined]
                update={"rule_warnings": asked.get((kind, getattr(one, id_of)), ())}
            )
            for one in held
        ]

    checks = None if guide.wiring_checks is None else guide.wiring_checks
    return guide.model_copy(
        update={
            "rule_warnings": asked.get(GUIDE, ()),
            "wiring_rule_warnings": asked.get(WIRING, ()),
            "assembly": tuple(lists_of("step", guide.assembly)),
            "shopping": tuple(lists_of("shopping", guide.shopping)),
            "making": tuple(lists_of("making", guide.making, "part")),
            "program": tuple(lists_of("list", guide.program)),
            "tests": tuple(lists_of("list", guide.tests)),
            "wiring_checks": None if checks is None else lists_of("list", (checks,))[0],
        }
    )


def _said(place: Place) -> str:
    kind, name = place
    if place == GUIDE:
        return "the guide"
    if place == WIRING:
        return "the wiring"
    what = {"step": "step", "list": "list", "shopping": "shopping line", "making": "making line"}
    return f"the {what[kind]} {name}"


def faults(guide: Guide) -> list[str]:
    """Why the guide's warnings, or what it says its parts are, do not pass."""
    found: list[str] = []
    for part in guide.parts:
        drawn = None if part.drawn is None else PICTURED.get(part.drawn.name)
        true = "cut_metal" if part.role == "made" else drawn
        said = None if part.safety is None else part.safety.category
        if part.role != "made" and said is not None and drawn is not None:
            # Its records may say a graver thing of it than its picture does.
            true = min(said, drawn, key=GRAVEST.index)
        if true is not None and said != true:
            found.append(f"the part {part.id} is {true}, and its safety category says {said}")
    # What the wiring list leaves out has no net on it to check, and carries a warning instead.
    left_out = set(guide.unwired)
    judged = {
        one.safety.category
        for one in guide.parts
        if one.safety is not None and one.id not in left_out
    }
    judged |= {
        one.safety.category
        for one in guide.shopping
        if one.safety is not None and not {given.part for given in one.gives} & left_out
    }
    if guide.wiring and judged & _POWERED and not guide.power_nets:
        found.append("the guide has wiring and a battery or supply, and names no net to check")
    if dangerous(guide):
        lists = (guide.wiring_first, guide.wiring_checks, guide.program, guide.tests)
        steps = (guide.assembly, guide.wiring, *lists)
        if any(steps):
            found.append(
                f"{', '.join(dangerous(guide))}: mains or a dangerous voltage, "
                "and such a guide has no build steps"
            )
    asked, has = required(guide), carried(guide)
    for place in sorted(asked.keys() | has.keys()):
        want, there = asked.get(place, ()), has.get(place, ())
        found += [
            f"{_said(place)} lacks the warning {one.rule}, word for word: {one.text}"
            for one in want
            if one not in there
        ]
        found += [
            f"{_said(place)} has a warning {one.rule} that the table does not give it"
            for one in there
            if one not in want
        ]
        if len(set(there)) != len(there):
            found.append(f"{_said(place)} has the same warning twice")
    return found
