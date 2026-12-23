"""What an AI may say in a guide, and what it becomes on the page.

A text of an AI is words of :mod:`.words` and pointers: ``{part:id}`` for a part of the guide,
``{fact:id}`` for a figure it has shown the place of (:mod:`.quantities`). It is refused for
anything else, and code puts the part's own name and the run's own figure where the pointers are.

A part of the power or of its wiring cannot be pointed at. What is said of one is the program's
own (:mod:`.fixed`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from physgate.build.guide.schema import Drawing, Guide, Part, SafetyCategory
from physgate.build.guide.writer.quantities import Quantity, Reading, ReadingError, quantity
from physgate.build.guide.writer.words import filled, pointers, unlisted
from physgate.build.guide.writer.work import Sources

#: What an AI's words are never about, by its category.
_POWER: frozenset[SafetyCategory] = frozenset(
    {"battery", "fuse", "lithium_battery", "mains", "polarised_capacitor", "supply"}
)
#: And by its picture: what has bare ends of its own, or joins or breaks a line to the power.
_WIRED: frozenset[Drawing] = frozenset(
    {
        "capacitor",
        "cartridge_fuse",
        "fuse_clip",
        "fuse_holder",
        "ph_header_3",
        "pigtail_fuse",
        "resistor",
        "slide_switch_board",
        "xt60_plug",
        "xt60_socket",
    }
)
MOST_TEXT, MOST_LINE = 1200, 200


def is_power(part: Part) -> bool:
    """Whether only code writes about ``part``: it is of the power, or nobody judged it."""
    if part.safety is None or part.safety.category in _POWER:
        return True
    return part.drawn is not None and part.drawn.name in _WIRED


def short_name(part: Part) -> str:
    """A part's name in a sentence: up to its first comma or bracket."""
    return part.name.partition(",")[0].partition(" (")[0].strip() or part.name


@dataclass
class Gate:
    """The one way of an AI's words into a guide."""

    guide: Guide
    sources: Sources
    #: Why something was refused, for the AI: it quotes the answer, and no page shows it.
    reasons: list[str] = field(default_factory=list)
    facts: dict[str, Quantity] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Know the guide's parts, by what a sentence may call them."""
        self.names = {one.id: short_name(one) for one in self.guide.parts}
        self.closed = {one.id for one in self.guide.parts if is_power(one)}

    def read(self, given: Sequence[Reading]) -> None:
        """Read the figures an answer points at, and refuse those that are not there."""
        for one in given:
            if one.id in self.facts:
                self.reasons.append(f"two facts are called {one.id}")
                continue
            try:
                self.facts[one.id] = quantity(self.sources, one)
            except ReadingError as exc:
                self.reasons.append(f"the fact {one.id}: {exc}")

    def text(
        self, where: str, text: str, *, there: Mapping[str, int] | None = None, at: int = 0,
        most: int = MOST_TEXT,
    ) -> str | None:  # fmt: skip
        """``text`` as the page has it, or none with the reasons kept.

        ``there`` is the step each part comes in, for a text of the step ``at``: a part that comes
        later, or in none, is not yet in the reader's hands.
        """
        why = [f"{where}: not allowed: {', '.join(found)}"] if (found := unlisted(text)) else []
        for kind, name in pointers(text):
            if kind == "fact":
                if name not in self.facts:
                    why.append(f"{where} points at the fact {name}, which the answer does not have")
            elif name not in self.names:
                why.append(f"{where} points at the part {name}, which the guide does not have")
            elif name in self.closed:
                why.append(f"{where} points at {name}: only the program writes about that part")
            elif there is not None and there.get(name, at + 1) > at:
                why.append(f"{where} uses {name}, which no step has brought by then")
        if not why:
            said = filled(text, self.names, {k: one.said for k, one in self.facts.items()})
            if len(said) <= most:
                return said
            why = [f"{where} is too long"]
        self.reasons += why
        return None

    def line(self, where: str, text: str) -> str | None:
        """A title, held as :meth:`text` is."""
        return self.text(where, text, most=MOST_LINE)
