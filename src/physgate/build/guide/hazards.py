"""What a guide says in its own words of a danger that a note of the design tells of.

A note may speak of a battery, of eyes or of fingers. No note is shown, and its reader is sent to
it. But whoever builds does not look up every note, so of the common dangers
the program has a sentence of its own. It is asked of the note's words, whatever they tell to do:
one that says to pierce a cell brings the sentence that says never to.
"""

from __future__ import annotations

import re

_CELL = r"(?:batter\w*|cells?|packs?|pouch\w*|li-?pos?|accumulators?)"
_NEAR = r"\b[^.!?]{0,120}\b"


def _both(one: str, other: str) -> str:
    return rf"\b{one}{_NEAR}{other}\b|\b{other}{_NEAR}{one}\b"


_HARMS = (
    r"(?:pierc\w*|punctur\w*|crush\w*|bend\w*|drill\w*|cuts?|cutting|nail\w*|squeez\w*|grind\w*)"
)
_JOINS = r"(?:short\w*|bridg\w*|poles?|terminals?|touch\w*)"
_HAND = r"(?:fingers?|hands?|thumbs?|hair)"
_TURNS = r"(?:gears?|teeth|wheels?|motors?|shafts?|pulleys?|belts?|turn\w*|spin\w*|pinch\w*)"
#: Each danger, by the words that tell of it, and what this guide says of it.
SAID: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), said)
    for pattern, said in (
        (_both(_CELL, _HARMS), "Never pierce, crush, bend or cut a battery or a cell."),
        (_both(_CELL, _JOINS), "Never let metal or a wire join the two ends of a battery."),
        (
            r"\bsolder\w*",
            "Never solder while a battery or a cell is in the robot.",
        ),
        (
            r"\beyes?\b|\bgoggles\b|\bsafety glasses\b|\bfl(?:y|ies) (?:off|out|into)\b",
            "Wear eye protection for this step.",
        ),
        (
            _both(_HAND, _TURNS),
            "Keep fingers, hair and cables away from gears, wheels and all else that turns.",
        ),
        (
            r"\bsharp\w*|\bburrs?\b|\bgloves?\b|\bcuts? (?:a |your |the )?(?:finger|hand|skin)s?\b",
            "Edges and burrs here are sharp: take hold of them with care, or wear gloves.",
        ),
    )
)

#: What is said of a battery itself, and only in a step that has one.
OF_A_BATTERY: frozenset[str] = frozenset(said for _, said in SAID[:2])


#: Said before a glue goes on, whatever it is: its maker knows it, and no record does.
READ_THE_GLUE = "Read what the maker of the glue says: where it goes, and how long it needs to dry."
FRESH_AIR = (
    "Work where there is fresh air, as its maker says: open a window, and do not breathe in what "
    "rises from the glue."
)


def dangers(text: str) -> tuple[str, ...]:
    """The guide's own sentences on the dangers that ``text`` speaks of."""
    return tuple(said for pattern, said in SAID if pattern.search(text))
