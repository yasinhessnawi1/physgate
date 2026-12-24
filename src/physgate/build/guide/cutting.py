"""Which steps take a tool to something that cuts, and that the cells are out before one does.

A drill, a saw or a file that goes through a cell sets it on fire. No list of words is known to
have every way to say that something is cut. So each step that shows a quote of the design, or sends
its reader to lines that are not shown, says first that every battery is out, whatever those say.
So does a step whose own lines, or a safety warning beside them, speak of such work. The writer
puts the sentence there, and the checker asks for it again.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from physgate.build.guide.schema import AssemblyStep, Guide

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
#: What is said to come before the assembly, and what is cut only once parts are in place.
_BEFORE = re.compile(
    r"\bbefore (?:step \d|(?:the |any )?(?:first step|assembly|build)\b|assembling|building"
    r"|you (?:start|begin|assemble|build))|\bbeforehand\b|\bafter printing\b",
    re.IGNORECASE,
)
_IN_PLACE = re.compile(
    r"\b(?:in place|together|assembled|mounted|fitted|fastened|with the \w+ on|once|after)\b",
    re.IGNORECASE,
)
#: Said before anything else of such a step.
CELLS_OUT = (
    "First see that every battery and every cell is out of the robot, and that nothing has power. "
    "They stay out for the whole of this step."
)


def cuts(text: str) -> bool:
    """Whether ``text`` speaks of a tool that takes chips off something, or cuts it."""
    return _CUTS.search(text) is not None


def comes_before(text: str) -> bool:
    """Whether ``text`` is about work that is done before parts are put together.

    A part is drilled or cut on the bench, unless the words say that something is there by then.
    """
    if _BEFORE.search(text) is not None:
        return True
    return cuts(text) and _IN_PLACE.search(text) is None


def _words(step: AssemblyStep) -> Iterator[str]:
    """All that a step tells its reader in the program's words, but for the sentence itself."""
    yield step.title
    yield from (one for one in (*step.before, *step.text, *step.remarks) if one != CELLS_OUT)
    yield step.right_when
    yield step.warning or ""
    yield from (one.text for one in step.rule_warnings)


def cutting(guide: Guide) -> tuple[str, ...]:
    """The steps of ``guide`` that have to say first that the cells are out."""
    return tuple(
        step.id
        for step in guide.assembly
        if step.quotes or step.unshown or any(map(cuts, _words(step)))
    )


def with_cells_out(guide: Guide) -> Guide:
    """``guide``, with the cells out before each step that cuts."""
    them = set(cutting(guide))
    return guide.model_copy(
        update={
            "assembly": tuple(
                step.model_copy(update={"before": first(step.before)}) if step.id in them else step
                for step in guide.assembly
            )
        }
    )


def first(before: Iterable[str]) -> tuple[str, ...]:
    """What a step says before it begins, with the cells out as the first of it."""
    return (CELLS_OUT, *(one for one in before if one != CELLS_OUT))


def without_cells_out(guide: Guide) -> list[str]:
    """The steps that have to say it first and do not."""
    them = set(cutting(guide))
    return [
        one.id for one in guide.assembly if one.id in them and one.before[:1] != (CELLS_OUT,)
    ]  # fmt: skip
