"""The words for work that cuts, and the sentence that every step of the assembly begins with.

A drill, a saw or a file that goes through a cell sets it on fire, and a metal key across the ends
of one does too. No list of words is known to have every way to say that something is cut, and a
step may send its reader to lines of the design that say it. So no words are asked: every step says
first that every battery is out. The writer puts the sentence there, and the checker asks for it.
"""

from __future__ import annotations

import re
from collections import Counter

from physgate.build.guide.said import is_power, the
from physgate.build.guide.schema import AssemblyStep, Guide
from physgate.build.guide.source import EARLY_IN_STEP, needs_person
from physgate.build.guide.warnings import JOINS_NOW

_VERBS = (
    r"(?:bor(?:e|es|ed|ing) out|chamfer(?:s|ed|ing)?|counter-?bor(?:e|es|ed|ing)"
    r"|counter-?s(?:ink|inks|unk|inking)|cut(?:s|ting)?|deburr(?:s|ed|ing)?|drill(?:s|ed|ing)?"
    r"|enlarg(?:e|es|ed|ing)|filed|filing|grind(?:s|ing|er)?|ground (?:off|down|flat|away)"
    r"|hack-?saw(?:s|n|ed|ing)?|kni(?:fe|ves)|mill(?:s|ed|ing)?|ream(?:s|ed|ing|er)?"
    r"|sand(?:s|ed|ing|paper)?|saw(?:s|n|ed|ing)?|shorten(?:s|ed|ing)?|snip(?:s|ped|ping)?"
    r"|tapp(?:ed|ing)|trim(?:s|med|ming)?|widen(?:s|ed|ing)?|rotary tool)"
)
_CUTS = re.compile(
    rf"\b{_VERBS}\b|\bfiles?\b(?! of)|\btap (?:the|each|a)\b"
    r"|\bopen (?:\w+ ){1,4}(?:with|to) (?:a |the )?\d"
    # The same words name a thing too, so they are asked for as something to do.
    r"|(?:^|[.;:,(] ?|\b(?:and|then|to|must) )(?:bore|slot|notch|bevel|taper|tap|thread|spot)"
    r" (?:the|each|a|an|both|all|two|three|four|\d+|M\d\S*)\b"
    r"|\b(?:make|put) (?:an?|the|both|two|three|four|\d+)(?: [\d.]+ ?mm)?(?: \w+)?"
    r" (?:holes?|slots?|notch(?:es)?|grooves?|threads?)\b"
    r"|\bround(?:s|ed|ing)? (?:\w+ ){0,4}off\b|\bsmooth(?:s|ed|ing)? (?:the|each|down)\b"
    r"|\btak(?:e|es|ing) (?:about )?[\d.]+ mm (?:off|from)\b"
    r"|\bbreak (?:the|each|all) (?:sharp )?edges?\b",
    re.IGNORECASE,
)
#: Said before anything else of each step.
CELLS_OUT = (
    "First see that every battery and every cell is out of the robot, and that nothing has power. "
    "They stay out for the whole of this step."
)


def cuts(text: str) -> bool:
    """Whether ``text`` speaks of a tool that takes chips off something, or cuts it."""
    return _CUTS.search(text) is not None


#: The start of the line on what a step brings of the power.
_NOTHING = "Connect nothing yet to "


def nothing_joined(guide: Guide, step: AssemblyStep) -> str | None:
    """That no wire goes to what a step brings of the power; none where it brings nothing of it."""
    kinds = {one.id: one.part for one in guide.instances}
    here: Counter[str] = Counter(
        kinds[name] for move in step.arrivals for name in move.instances if name in kinds
    )
    for one in guide.unplaced:
        if one.step == step.id:
            here[one.part] += 1 if one.count is None else one.count.value
    parts = [one for one in guide.parts if here[one.id] and is_power(one)]
    if not parts:
        return None
    return f"{_NOTHING}{the((one, here[one.id]) for one in parts)}."


def first(guide: Guide, step: AssemblyStep) -> tuple[str, ...]:
    """What a step says before it begins: the cells out, nothing joined, and then the rest."""
    ours = (CELLS_OUT, EARLY_IN_STEP)
    rest = [one for one in step.before if one not in ours and not one.startswith(_NOTHING)]
    nothing = nothing_joined(guide, step)
    joins = JOINS_NOW.search("\n".join(step.text)) is not None and needs_person(guide)
    return (
        CELLS_OUT,
        *(() if nothing is None else (nothing,)),
        *((EARLY_IN_STEP,) if joins else ()),
        *rest,
    )


def with_cells_out(guide: Guide) -> Guide:
    """``guide``, with the cells out and nothing joined before each step of its assembly."""
    steps = tuple(step.model_copy(update={"before": first(guide, step)}) for step in guide.assembly)
    return guide.model_copy(update={"assembly": steps})


def without_cells_out(guide: Guide) -> list[str]:
    """The steps that do not say it first."""
    return [one.id for one in guide.assembly if one.before[:1] != (CELLS_OUT,)]


def without_nothing_joined(guide: Guide) -> list[str]:
    """The steps that bring something of the power and do not say to connect nothing to it."""
    return [
        one.id
        for one in guide.assembly
        if (said := nothing_joined(guide, one)) is not None and said not in one.before[1:2]
    ]
