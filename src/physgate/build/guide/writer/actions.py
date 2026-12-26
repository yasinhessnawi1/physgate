"""What a step may tell a reader to do with solid parts: a closed list, each held to the design.

An AI picks an action and names the parts by their ids. The sentence is written here, and it is
written only where the design's own shapes bear it out: what is set on something lies on it, what
is pushed through something goes through it, a screw reaches what it is said to hold. So a step can
be in an odd order or leave something unsaid, and it can say nothing that is not so.

Parts of the power are never in an action. What a step says of them is in :mod:`.fixed`.
"""

from __future__ import annotations

import contextlib
import math
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Annotated, Literal

from pydantic import Field

from physgate.build.guide.check import OVERLAP_MM3, TOUCH_MM
from physgate.build.guide.hazards import FRESH_AIR, READ_THE_GLUE
from physgate.build.guide.said import begun, in_sentence, is_power, short_name, the
from physgate.build.guide.schema import Id, Part
from physgate.build.guide.solids import Placed, touches
from physgate.build.guide.stops import AS_FAR_AS_SAID, drawing_of, is_washer
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.joints import Form, Held, Joint
from physgate.build.guide.writer.meets import (
    along,
    as_seen,
    closed_round,
    goes_round,
    goes_through,
    lies_on,
    reaches_into,
)
from physgate.build.guide.writer.meshes import sides_of
from physgate.build.guide.writer.places import NUTS
from physgate.build.guide.writer.views import way_in

Verb = Literal[
    "lay_down", "set_on", "hold_under", "put_against", "slide_into", "push_onto", "push_through",
    "stretch_round", "set_teeth", "fasten", "stick",
]  # fmt: skip


class Action(_Held):
    """One thing to do: with which part, and to which others."""

    do: Verb
    part: Id
    to: Annotated[tuple[Id, ...], Field(max_length=16)] = ()


@dataclass(frozen=True)
class Told:
    """An action as the page has it."""

    title: str
    #: What to do, one thing in each line, in order.
    lines: tuple[str, ...]
    right_when: str
    parts: frozenset[str]
    tools: tuple[str, ...] = ()
    #: The parts between those a joint is said to hold together: they go in before the rest.
    between: frozenset[str] = frozenset()
    #: What those go into, where the design's shapes show it.
    into: frozenset[str] = frozenset()
    #: What has to be done before anything else of the step.
    before: str | None = None
    #: Whether some of it, as the washers of a joint, is in no picture.
    unseen: bool = False
    #: What to know beside it, and nothing to do.
    remarks: tuple[str, ...] = ()
    #: What the design counts on round each screw, and lists nowhere to buy or to make.
    lacks: str | None = None
    #: How many of it these joints take; 0 where the design's list does not say.
    lacks_count: int = 0
    #: What the design turns the screws with that lack it, in newton metre, where a table says so.
    lacks_torque: float | None = None
    #: Whether it does no more than put parts in their place: a part that is stuck on is told of
    #: with its glue instead.
    puts: bool = False
    #: Whether neither of its parts is known to go round the other.
    mutual: bool = False
    #: What the design's shapes leave open of it, for the record of the call.
    open: str | None = None
    #: What is done, and of its parts those it is done to; none for what the program says itself.
    do: Verb | None = None
    to: frozenset[str] = frozenset()
    #: The glue or the tape it is stuck on with, and where each part goes; whether several do.
    by: str | None = None
    there: tuple[tuple[str, bool], ...] = ()
    #: Whether what is stuck on stands with its taller edge to the middle.
    edged: bool = False


class ActionError(ValueError):
    """The design does not bear the action out: why, for the AI that gave it."""


STUCK = "Once any glue is dry, what you have stuck on does not come off when you pull it lightly."
_GENTLY = (" Push straight and evenly, and force nothing.",)
_PLAIN = ("",)
#: How each action is said, of ``{part}`` and ``{to}``, how it is done, and what is then to be seen.
#: The first of the middle ones follows on the same line, and each other has a line of its own.
_SAID: Mapping[Verb, tuple[str, tuple[str, ...], str]] = {
    "lay_down": ("Lay {part} on the table", _PLAIN, ""),
    "set_on": ("Set {part} on {to}", _PLAIN, ""),
    "hold_under": ("Hold {part} under {to}", _PLAIN, ""),
    "put_against": ("Put {part} against {to}", _PLAIN, ""),
    "slide_into": ("Slide {part} into {to}", _GENTLY, "It is in as far as the picture shows."),
    "push_onto": ("Push {part} onto {to}", _GENTLY, "It is on as far as the picture shows."),
    "push_through": (
        "Push {part} through {to}", _GENTLY, "It comes out on the far side, as the picture shows.",
    ),
    "stretch_round": (
        "Stretch {part} round {to}",
        (
            " Begin on one side.",
            "Work the rubber round with your fingers, a little at a time. Use nothing sharp.",
        ),
        "The rubber sits evenly all the way round.",
    ),
    "set_teeth": (
        "Set the teeth of {part} between each other",
        _PLAIN,
        "The teeth reach into each other, and do not press hard.",
    ),
    "fasten": ("Fasten {part} to {to}", _PLAIN, ""),
    "stick": ("Stick {part} to {to}", _PLAIN, STUCK),
}  # fmt: skip
#: Where the design's shapes show that the screws are that long.
PAST = "The end of each screw that has a nut comes out of it."
AS_SHOWN = "Each part sits as it does in the picture."
#: The same where the picture lacks a part of the step.
AS_FAR_AS_SHOWN = "What the picture shows sits the same way in front of you."
#: How far from the screw a finger presses on the key, in metre, and what one kilogram weighs. The
#: long arm of a small key is not much longer than this.
_ARM_M, _NEWTON = 0.04, 9.81
_NUTS_ON = "Turn a nut onto each screw with your fingers."
#: What to look at before a part goes onto a shaft, and what is left to see once it is on.
FLAT_FIRST = (
    "Look at the shaft of {shaft} before anything goes onto it. If it has a flat side, the hole "
    "for the set screw in {part} has to face that side as it goes on."
)
FLAT_MET = "See that the hole for the set screw faces the flat side of the shaft, if it has one."
#: How each kind of joint is made, a line for each thing done, and what is then to be seen. Each
#: holds for every one of its kind: what depends on the design is said only where the design was
#: found to be so. ``{head}`` and ``{nut}`` are where a washer goes on, where there is one, and
#: ``{hold}`` is where the parts have to be in their place, where no action put them there.
_MADE: Mapping[Form, tuple[tuple[str, ...], str]] = {
    "nut": (
        (
            "{head}",
            "{hold}",
            "Put each screw through its hole, as the picture shows.",
            "{nut}",
            _NUTS_ON,
            "Hold the nut with {spanner}, and turn the screw with {key} until its head and the nut "
            "touch what is between them.{stop}",
        ),
        "{right}",
    ),
    "nut_in_pocket": (
        (
            "{head}",
            "{nut}",
            "Lay each nut in its pocket. The pocket keeps it from turning.",
            "{hold}",
            "Hold the nut there with a finger, and put its screw through.",
            "Turn each screw with {key} until its head touches what is under it.{stop}",
        ),
        "{right}",
    ),
    "metal": (
        (
            "{head}",
            "{hold}",
            "Start each screw with your fingers, so that it goes in straight. There is no nut: the "
            "thread is in the metal behind.",
            "Turn each screw with {key} until its head touches what is under it.{stop}",
        ),
        "{right}",
    ),
    "plastic": (
        (
            "{head}",
            "{hold}",
            "Start each screw straight. There is no nut: the screw turns into the plastic.",
            "Turn it slowly with {key}, and stop as soon as its head lies flat. Turned further, it "
            "breaks its own thread.",
        ),
        "The head of each screw lies flat, and nothing you have fastened wobbles",
    ),
    "set": (
        (
            "Look at the shaft. If it has a flat side, the hole for the set screw must face it.",
            "Put each set screw into its hole in the side of {first}. It has no head: the end with "
            "the hole for the key stays outside.",
            "Turn the set screw with {key} until its end touches the shaft.{stop}",
        ),
        "What you have fastened does not slide on its shaft when you pull it lightly",
    ),
    "unknown": (
        (
            "{head}",
            "{hold}",
            "Turn each screw with {key} until its head touches what is under it.{stop}",
        ),
        "{right}",
    ),
}


def _felt_first(how: Sequence[str], form: Form) -> tuple[str, ...]:
    """``how``, with what to feel for told before the line in which there is something to feel."""
    each = "each set screw" if form == "set" else "each screw"
    feel = f"As you do the next line, feel how hard {each} turns while it still turns freely."
    return tuple(line for one in how for line in ((feel, one) if "{stop}" in one else (one,)))


def tight(joint: Joint, *, plastic: bool) -> tuple[str, str, tuple[str, ...]]:
    """How a screw that touches is made tight: the end of that line, what is seen, what to know.

    A torque a table states is said as it is, and as a weight a person can feel. It is not used
    where the design counts on a sleeve that nobody can get: the sleeve would have taken it, and
    without one the screw crushes the plastic. Where no table has one the screw stops as it
    touches: a loose screw is seen and can be turned again, and a crushed part cannot.
    """
    known = joint.torque if joint.lacks is None else None
    if known is None:
        if joint.lacks is not None:
            # How tight they may be is part of the question that the step begins with.
            stop = f" {AS_FAR_AS_SAID}"
        elif plastic and joint.form != "set":
            stop = " Then stop: turned further, it squeezes the plastic."
        else:
            stop = " Then stop."
        return stop, "The head of each screw touches all the way round, and squeezes nothing", ()
    grams = known.value / _ARM_M / _NEWTON * 1000
    # Two figures are all that a finger can feel.
    grams = round(grams, 1 - math.floor(math.log10(grams)))
    weight = f"{grams / 1000:g} kg" if grams >= 1000 else f"{grams:g} g"  # noqa: PLR2004
    figure = f"{known.value:g} N\u00b7m"
    tool = f"{figure} is a small torque tool\u2019s figure."
    press = f"Without such a tool, press on the key {_ARM_M * 100:g} cm from the screw"
    if known.above:
        # Such a screw is stiff before it touches: a patch of plastic on it keeps it from working
        # loose. What that takes is in the whole of it, and no table can state it.
        return (
            f" Then tighten it by {figure} more than that, as the design states.",
            "Nothing you have fastened wobbles",
            (
                f"{tool} With one, read what the screw takes while it still turns freely, and add "
                f"{figure} to that. {press}, and feel how hard you press while it still turns "
                f"freely. Once it touches, press harder by as much as {weight} weighs, and then "
                "stop. To learn how much that is, press on a kitchen scale as hard as you pressed "
                f"on the key, and then harder until it shows {weight} more.",
            ),
        )
    return (
        f" Then tighten it with {figure}, as the design states.",
        "Nothing you have fastened wobbles",
        (
            f"{tool} {press}, as hard as {weight} weighs, and then stop. To feel how hard that is, "
            f"press on a kitchen scale until it shows {weight}.",
        ),
    )


def sticking(
    by: str, them: str, placed: Sequence[tuple[str, bool]], *, turned: Sequence[str] = ()
) -> tuple[str, ...]:
    """How parts are stuck on with ``by``, glue or tape: ``placed`` says where each goes.

    With each place comes whether several parts go there. ``turned`` says which way round they go,
    and is told before they go on.
    """
    it = "them" if len(placed) > 1 or any(many for _, many in placed) else "it"
    if by.endswith("tape"):
        return (
            f"Stick {by} on {them}, on the side that goes against the robot.",
            "Peel off the backing of the tape.",
            *turned,
            *(
                f"{one}, as the picture shows, and press {'them' if many else 'it'} down for a "
                "moment."
                for one, many in placed
            ),
        )
    return (
        READ_THE_GLUE,
        FRESH_AIR,
        f"Put {by} on {them}, as its maker says.",
        *turned,
        *(f"{one}, as the picture shows." for one, _ in placed),
        f"Let nothing pull on {it} until the glue is dry.",
    )


def turning(many: int) -> tuple[str, ...]:
    """Which way round the parts go that stand with their taller edge to the middle."""
    each = "each" if many > 1 else "it"
    return (f"Turn {each} so that its taller edge points to the middle of the robot.",)


#: The key or the spanner each fastener takes. Socket head screws: ISO 4762. Button head screws:
#: ISO 7380-1. Set screws with a socket: ISO 4026 to 4029. Nuts: ISO 4032 and DIN 985.
_TOOL: Mapping[tuple[str, str], str] = {
    ("screw_socket", "2"): "Hex key 1.5 mm",
    ("screw_socket", "2.5"): "Hex key 2 mm",
    ("screw_socket", "3"): "Hex key 2.5 mm",
    ("screw_socket", "4"): "Hex key 3 mm",
    ("screw_button", "3"): "Hex key 2 mm",
    ("screw_button", "4"): "Hex key 2.5 mm",
    ("screw_set", "3"): "Hex key 1.5 mm",
    ("screw_set", "4"): "Hex key 2 mm",
    ("nut", "2"): "Spanner 4 mm",
    ("nut", "2.5"): "Spanner 5 mm",
    ("nut", "3"): "Spanner 5.5 mm",
    ("nut", "4"): "Spanner 7 mm",
}


def tool_for(part: Part) -> str | None:
    """What turns or holds the fastener ``part``, by its standard; none where that is not known."""
    size = re.search(r"\bM(\d+(?:\.\d+)?)\b", part.name)
    kind = drawing_of(part).removesuffix("_m2")
    kind = "nut" if kind.endswith("nut") else kind
    return None if size is None else _TOOL.get((kind, size[1]))


def _with(tool: str | None, else_: str) -> str:
    """A tool in the middle of a sentence: "the 2 mm hex key"."""
    found = re.fullmatch(r"(Hex key|Spanner) (\S+) mm", tool or "")
    return else_ if found is None else f"the {found[2]} mm {found[1].lower()}"


@dataclass(frozen=True)
class Bench:
    """What lies before the reader at one step: every part there is by then, and where it goes."""

    parts: Mapping[str, Part]
    solids: Mapping[str, Placed]
    #: The placed parts this step brings, and those of the steps before it: each with its kind.
    coming: Mapping[str, str]
    there: dict[str, str]
    #: How the build is held together, and the screws of the joints that are made by now.
    held: Held = field(default_factory=Held)
    made: set[str] = field(default_factory=set)
    #: What was asked of two placed parts before, for the shapes of a build never change.
    asked: dict[tuple[str, str, str], bool | None] = field(default_factory=dict)
    #: What was put together by itself and lies beside what this step works on, and the actions of
    #: the step that put the two together.
    beside: list[dict[str, str]] = field(default_factory=list)
    joins: dict[Action, tuple[str, ...]] = field(default_factory=dict)
    #: The parts that begin something of their own on the table, beside what is there.
    apart: frozenset[str] = frozenset()
    #: What is on each shaft by now, for what goes on between two of them can not get there.
    strung: dict[str, set[str]] = field(default_factory=dict)
    #: The stretches of each shaft that a part closes round, once they were asked for.
    rounds: dict[tuple[str, str], tuple[tuple[float, float], ...]] = field(default_factory=dict)
    #: How much a part may share with another while it comes in, as the pictures have it.
    allowed: Callable[[str, str], float] = lambda *_: OVERLAP_MM3
    #: The words of each action that holds: what comes after it does not change them.
    words: dict[Action, Told] = field(default_factory=dict)

    @property
    def edged(self) -> frozenset[str]:
        """The kinds that a table of the design turns with their taller edge to the middle."""
        return frozenset(self.held.inside)

    def order(self, ours: Sequence[str], theirs: Iterable[str]) -> list[str]:
        """What sits round the one shaft ``ours``, from one end of it to the other.

        A part with two sides, as a fork, is there twice.
        """
        if len(ours) != 1:
            return []
        shaft = ours[0]
        held: dict[str, tuple[tuple[float, float], ...]] = {}
        for one in theirs:
            if one != shaft and (shaft, one) not in self.rounds:
                found = closed_round(self.solids[shaft], self.solids[one])
                self.rounds[shaft, one] = found
            if one != shaft:
                held[one] = self.rounds[shaft, one]
        return list(along(held))

    def comes_from(self, shaft: str, on_it: Iterable[str]) -> float:
        """The side ``shaft`` comes in from, along itself: more than 0 for its high end."""
        there = {one: self.solids[one] for one in (*self.there, *on_it, shaft)}
        start, _ = way_in(shaft, there, self.allowed)
        sides = sides_of(self.solids[shaft].bounds)
        return start[max(range(3), key=lambda at: sides[at])]

    def join(self, action: Action) -> None:
        """Put what lies beside the build onto it, where ``action`` says so.

        Raises:
            ActionError: the action is about both, and does not put one onto the other.
        """
        here = {**self.coming, **self.there}
        away = [
            (name, body)
            for name in (action.part, *action.to)
            if not any(name in one for one in here.items())
            for body in self.beside
            if any(name in one for one in body.items())
        ]
        if not away:
            return
        names, body = {name for name, _ in away}, away[0][1]
        coming = any(action.part in one for one in self.coming.items())
        if (
            action.do == "push_through"
            and coming
            and all(one is body for _, one in away)
            and any(name in one for name in action.to for one in self.there.items())
        ):
            # A shaft that goes through both puts the one onto the other.
            self.there.update(body)
            self.beside.remove(body)
            self.joins[action] = tuple(body)
            return
        if (
            action.do not in _JOINS
            or coming
            or any(one is not body for _, one in away)
            or (action.part in names) == (set(action.to) <= names)
        ):
            msg = (
                f"{', '.join(sorted(names))} lies on the table by itself, beside what this step "
                "works on: first put the one onto the other, with an action whose `part` is in "
                "the one and whose `to` is in the other"
            )
            raise ActionError(msg)
        self.there.update(body)
        self.beside.remove(body)
        self.joins[action] = tuple(body)

    def undo(self, action: Action) -> None:
        """Take back what ``action`` put together, where it does not hold."""
        names = self.joins.pop(action, None)
        if names is not None:
            self.beside.append({name: self.there.pop(name) for name in names})

    def ones(self, name: str) -> list[str]:
        """The placed parts ``name`` stands for: itself, or those of its kind, this step's first."""
        for held in (self.coming, self.there):
            found = [one for one, kind in held.items() if name in (one, kind)]
            if found:
                return found
        msg = f"{name} is no placed part that this step or an earlier one brings"
        raise ActionError(msg)

    def kind(self, one: str) -> str:
        """The kind of a placed part."""
        return self.coming.get(one) or self.there.get(one) or self.held.kinds[one]

    def counted(self, names: Sequence[str]) -> str:
        """The parts ``names`` stand for, in a sentence."""
        held: dict[str, dict[str, None]] = {}
        for name in names:
            for one in self.ones(name):
                held.setdefault(self.kind(one), {})[one] = None
        return the((self.parts[kind], len(ones)) for kind, ones in held.items())

    def touch(self, one: str, other: str) -> bool:
        """Whether two placed parts touch in the finished build."""
        return touches(self.solids[one], self.solids[other], TOUCH_MM)

    def _ask(
        self, what: Callable[[Placed, Placed], bool | None], one: str, other: str
    ) -> bool | None:
        key = what.__name__, one, other
        if key not in self.asked:
            self.asked[key] = what(self.solids[one], self.solids[other])
        return self.asked[key]

    def reaches_into(self, one: str, other: str) -> bool | None:
        """Whether two placed parts take up the same stretch in every direction, and touch."""
        return self._ask(reaches_into, one, other)

    def goes_through(self, one: str, other: str) -> bool | None:
        """Whether ``one`` goes through ``other``; none where the shapes do not show it."""
        return self._ask(goes_through, one, other)

    def goes_round(self, one: str, other: str) -> bool | None:
        """Whether ``one`` goes round ``other`` where they meet; none where neither does."""
        return self._ask(goes_round, one, other)

    def rests_on(self, one: str, other: str) -> bool | None:
        """Whether ``one`` lies on a face of ``other``; none where the shapes do not show it."""
        return self._ask(lies_on, one, other)

    def lies_under(self, one: str, other: str) -> bool | None:
        """Whether ``other`` lies on a face of ``one``; none where the shapes do not show it."""
        return self._ask(lies_on, other, one)

    def fits(self, action: Action, asks: str) -> tuple[list[tuple[str, str]], bool]:
        """Which pairs of the action the shapes speak against, and whether they leave one open.

        Each of the part must have one it fits to, and so must each thing it goes to: four feet
        go on one plate, and one plate on four feet.
        """
        test = getattr(self, asks)
        ours = self.ones(action.part)
        against: list[tuple[str, str]] = []
        open_ = False
        met: dict[str, list[bool | None]] = {one: [] for one in ours}
        for name in action.to:
            pairs = [(one, other) for other in self.ones(name) for one in ours if one != other]
            found = {pair: test(*pair) for pair in pairs}
            for (one, _), answer in found.items():
                met[one].append(answer)
            if True in found.values():
                continue
            if None in found.values():
                open_ = True
                continue
            seen = "" if not pairs else f" ({self._seen(pairs)})"
            against.append((action.part, f"{name}{seen}"))
        if not against:
            against = [
                (one, f"any of {', '.join(action.to)}")
                for one, had in met.items()
                if all(answer is False for answer in had)
            ]
        return against, open_

    def _seen(self, pairs: Sequence[tuple[str, str]]) -> str:
        """How the first of ``pairs`` that touch do lie, for the one who gave the action."""
        one, other = next((pair for pair in pairs if self.touch(*pair)), pairs[0])
        return as_seen(one, other, (self.solids[one], self.solids[other]))

    def is_there(self, one: str) -> bool:
        """Whether a placed part has been brought."""
        return one in self.coming or one in self.there

    def ready(self) -> list[Joint]:
        """The joints not made yet, all of whose parts are there."""
        return [
            one
            for one in self.held.joints
            if one.screw not in self.made and all(self.is_there(held) for held in one.holds)
        ]

    def joints_of(self, action: Action) -> list[Joint]:
        """The joints that ``action`` makes: those the design has between its parts.

        Raises:
            ActionError: the design has none there, they are made, or a part of one is not there.
        """
        ours = set(self.ones(action.part))
        found: dict[str, Joint] = {}
        for name in action.to:
            theirs = set(self.ones(name))
            between = [
                one
                for one in self.held.joints
                if ours & set(one.holds) and (theirs - ours) & set(one.holds)
            ]
            if not between:
                msg = (
                    f"the design's places and shapes show no screw that holds {action.part} to "
                    f"{name}"
                )
                raise ActionError(msg)
            open_ = [one for one in between if one.screw not in self.made]
            if not open_:
                msg = f"{action.part} is fastened to {name} already"
                raise ActionError(msg)
            ready = [one for one in open_ if all(self.is_there(held) for held in one.holds)]
            if not ready:
                late = sorted({h for one in open_ for h in one.holds if not self.is_there(h)})
                msg = f"the same screws also hold {', '.join(late)}: bring that first"
                raise ActionError(msg)
            found.update({one.screw: one for one in ready})
        return list(found.values())

    def fastened(self, ours: Collection[str], theirs: Collection[str]) -> bool:
        """Whether a joint that is made holds one of ``ours`` to one of ``theirs``."""
        return any(
            one.screw in self.made and set(ours) & set(one.holds) and set(theirs) & set(one.holds)
            for one in self.held.joints
        )

    def stuck_by(self, action: Action) -> str:
        """What the design's tables say the part is stuck on with.

        Raises:
            ActionError: no table says it of this part.
        """
        said = {self.held.glue.get(self.kind(one)) for one in self.ones(action.part)}
        by = said.pop() if len(said) == 1 else None
        if by is None:
            msg = f"no table of the design says with what {action.part} is stuck on"
            raise ActionError(msg)
        return by


#: What of the design's shapes each action asks for.
_ASKS: Mapping[Verb, tuple[str, str]] = {
    "set_on": ("rests_on", "lie on"),
    "hold_under": ("lies_under", "lie under"),
    "put_against": ("touch", "touch"),
    "slide_into": ("reaches_into", "reach into"),
    "push_onto": ("reaches_into", "reach over"),
    "push_through": ("goes_through", "go through"),
    "stretch_round": ("reaches_into", "go round"),
    "stick": ("touch", "touch"),
}


#: What puts something built beside the robot onto it.
_JOINS: frozenset[Verb] = frozenset(
    {"set_on", "hold_under", "put_against", "slide_into", "push_onto", "push_through"}
)
#: What is said of several parts in one sentence, where the same is done with each.
_TOGETHER: frozenset[Verb] = frozenset(
    {"set_on", "hold_under", "put_against", "slide_into", "push_onto", "push_through",
     "stretch_round", "lay_down"}
)  # fmt: skip


def together(action: Action, held: Told, bench: Bench, named: Collection[str]) -> list[Action]:
    """``action``, and the same with each part of the step that has the same name for a reader.

    A design may tell its four feet apart; a person holds four feet. ``named`` are the parts the
    step's other actions are about.
    """
    found = [action]
    if action.do not in _TOGETHER:
        return found
    ours = {bench.kind(one) for one in bench.ones(action.part)}
    names = {short_name(bench.parts[kind]) for kind in ours}
    for kind in dict.fromkeys(bench.coming.values()):
        if short_name(bench.parts[kind]) not in names or kind in ours or kind in named:
            continue
        if held.parts & {one for one, of in bench.coming.items() if of == kind}:
            continue
        twin = action.model_copy(update={"part": kind})
        with contextlib.suppress(ActionError):
            told(twin, bench)
            found.append(twin)
    return found


@dataclass(frozen=True)
class Making:
    """Joints of one kind between parts of the same names, made in one go."""

    joints: tuple[Joint, ...]
    #: What they are alike in.
    key: tuple[object, ...] = ()


def alike(joints: Sequence[Joint], bench: Bench) -> list[Making]:
    """``joints`` in groups that one sentence is true of."""
    groups: dict[tuple[object, ...], list[Joint]] = {}
    for one in joints:
        names = tuple(short_name(bench.parts[bench.kind(held)]) for held in one.holds)
        screws = tuple(short_name(bench.parts[bench.kind(held)]) for held in one.fasteners)
        gap = None if one.gap is None else (bench.kind(one.gap[0]), one.gap[1])
        key = (
            names,
            screws,
            one.form,
            one.back,
            one.lacks,
            one.past,
            one.label,
            one.deep,
            one.torque,
            gap,
        )
        groups.setdefault(key, []).append(one)
    return [Making(tuple(held), key) for key, held in groups.items()]


def _turn_back(degrees: int) -> str:
    return {90: "a quarter turn", 180: "half a turn", 360: "one full turn"}.get(
        degrees, f"by {degrees} degrees"
    )


def _washers(making: Making, bench: Bench) -> tuple[dict[str, str], tuple[str, ...], str | None]:
    """Where the washers of a joint lie, as far as the design's tables say it.

    First the lines that put them on, by where they go; then what is only to be known; last what
    goes in before the parts do.
    """
    first, held = making.joints[0], bench.held
    lines: dict[str, str] = {}
    said: list[str] = []
    before: str | None = None
    for kind, (label, each) in held.small.items():
        if label != first.label:
            continue
        name = _sized(bench.parts[kind], bench.parts.values())
        if held.both_ends and first.form in ("nut", "nut_in_pocket") and each == 2:  # noqa: PLR2004
            lines["head"] = f"Put one {name} on each screw, up against its head."
            lines["nut"] = (
                f"Put another {name} over the end of each screw that comes out."
                if first.form == "nut"
                else f"Lay another {name} in each pocket."
            )
        elif held.both_ends and first.form == "metal" and first.lacks and each == 2:  # noqa: PLR2004
            # What goes round the screw ends where the thread begins: at the part behind.
            behind = Counter(
                bench.kind(one) for one in dict.fromkeys(joint.holds[-1] for joint in making.joints)
            )
            them = the((bench.parts[kind], n) for kind, n in behind.items())
            before = f"Lay one {name} round each screw hole of {them}."
            lines["head"] = f"Put another {name} on each screw, up against its head."
        else:
            said.append(
                f"The design has {each} of these for each screw: {name}. Its tables do not say "
                "where in the joint they lie."
            )
    return lines, tuple(said), before


def _sized(part: Part, parts: Iterable[Part]) -> str:
    """A washer with what tells it from the others: "washer (6 mm across)"."""
    name, wide = in_sentence(part), re.search(r"\bouter (\S+) mm", part.name)
    rest = part.name.partition(",")[2].strip()
    others = {one.name for one in parts if one.name != part.name and in_sentence(one) == name}
    if not others or not rest:
        return name
    if wide is not None and not any(wide[0] in one for one in others):
        return f"{name} ({wide[1]} mm across)"
    return f"{name} ({rest})"


def _with_gap(
    how: tuple[str, ...], gap: tuple[str, float], slid: Sequence[str], bench: Bench
) -> tuple[str, ...]:
    """How a part is set on its shaft, with the gap to what is beside it set before it is tight."""
    beside, wide = gap
    one, other = (f"{in_sentence(bench.parts[bench.kind(name)])}" for name in (slid[0], beside))
    other = f"the {other}{' beside it' if len(slid) > 1 else ''}"
    one = f"{'each' if len(slid) > 1 else 'the'} {one}"
    lines = [f"Leave a gap of {wide:g} mm between {one} and {other}."]
    after = []
    if any(is_washer(part) and _height(part) == wide for part in bench.parts.values()):
        # The washers of the build are all in its joints by now, so none may be left over.
        lines.append(
            f"To measure it, hold something flat that is {wide:g} mm thick between them, such as a "
            f"spare washer, and push {one} against it."
        )
        after = ["Take out what you measured with: nothing may be left in the gap."]
    return (*how[:-1], *lines, how[-1], *after)


def _height(part: Part) -> float | None:
    """How thick a washer is, by its name; none where that does not say it."""
    said = re.search(r"\bheight (\d+(?:\.\d+)?) mm\b", part.name)
    return None if said is None else float(said[1])


def made(making: Making, bench: Bench, put: Collection[str] = ()) -> Told:
    """How the joints of ``making`` are made, in the guide's own words.

    ``put`` are the parts that an earlier action of the step has put in their place.
    """
    joints, first = making.joints, making.joints[0]

    def counted(ones: Iterable[str]) -> str:
        kinds = Counter(bench.kind(one) for one in dict.fromkeys(ones))
        return the((bench.parts[kind], n) for kind, n in kinds.items())

    heads = list(dict.fromkeys(one.holds[0] for one in joints))
    # Of what a set screw goes through, the shaft is what it holds the rest to.
    others = [one.holds[-1:] if first.form == "set" else one.holds[1:] for one in joints]
    title = f"Fasten {counted(heads)} to {counted(one for held in others for one in held)}"
    take = f"Take {counted(one for held in joints for one in held.fasteners)}"
    each, left = divmod(len(joints), len(heads))
    if len(heads) > 1 and not left:
        name = in_sentence(bench.parts[bench.kind(heads[0])])
        many = len({bench.kind(one) for one in first.fasteners}) > 1
        take += f", {'one' if each == 1 else each}{' of each' if many else ''} for each {name}"
    ends = counted(one for held in others for one in held)
    it = "It fastens" if sum(len(one.fasteners) for one in joints) == 1 else "They fasten"
    ours = {one for held in joints for one in held.holds}
    hold = "" if ours & set(put) or not ours & set(bench.coming) else (
        f"Hold {counted(heads)} against {ends}, as the picture shows, so that their holes meet."
    )  # fmt: skip
    how, right = _MADE[first.form]
    if first.back is not None and first.form == "nut":
        how = (
            *how[: how.index(_NUTS_ON)],
            _NUTS_ON,
            # A lock nut grips the screw: fingers do not turn it all the way.
            "Hold the nut with {spanner}, and turn the screw with {key} until the nut just "
            "touches.",
            f"Turn each nut back {_turn_back(first.back)}. The design leaves this joint a little "
            "loose on purpose, so that nothing is squeezed.",
        )
        right = "Each nut that you turned back is on, and squeezes nothing"
    washers, remarks, before = _washers(making, bench)
    if first.form == "set" and set(heads) & set(put):
        # Once the part is on, nobody sees the shaft any more: which way round is looked at first.
        before = FLAT_FIRST.format(shaft=ends, part=counted(heads))
        how = (FLAT_MET, *how[1:])
    if first.deep is not None:
        remarks = (
            *remarks,
            "Use no longer screws here, even if they fit: the design records that the hole behind "
            f"them is {first.deep:g} mm deep.",
        )
    plastic = any(bench.parts[bench.kind(one)].role == "printed" for one in first.holds)
    stop, seen, about = tight(first, plastic=plastic)
    if any("{stop}" in one for one in how):
        remarks = (*remarks, *about)
    if first.gap is not None:
        how = _with_gap(how, first.gap, heads, bench)
    if first.torque is not None and first.torque.above and first.lacks is None:
        # Last, for the line it speaks of has to be the next one.
        how = _felt_first(how, first.form)
    turned = {
        "nut" if drawing_of(part) in NUTS else "key": tool_for(part)
        for part in (bench.parts[bench.kind(one)] for one in first.fasteners)
    }
    names = {
        "head": washers.get("head", ""),
        "hold": hold,
        "nut": washers.get("nut", ""),
        "key": _with(turned.get("key"), "its key"),
        "spanner": _with(turned.get("nut"), "a spanner"),
        "stop": stop,
        "first": f"the {in_sentence(bench.parts[bench.kind(heads[0])])}",
    }
    if first.form == "set" and len(joints) == len(first.fasteners) == 1:
        how = tuple(one.replace("each set screw", "the set screw") for one in how)
    said = [f"{take}. {it} {counted(heads)} to {ends}.", *(one.format(**names) for one in how)]
    if first.form == "set" and first.torque is None:
        # It holds by its grip alone, so how far is far enough is felt on what it holds, and
        # before what measured the gap is taken out.
        said.insert(
            len(said) - said[-1].startswith("Take out"),
            f"Pull {names['first']} lightly. If it slides on the shaft, turn the set screw a "
            "little further, and pull again.",
        )
    right = f"{right.format(right=seen)}."
    if first.past:
        right += f" {PAST}"
    fasteners = [bench.parts[bench.kind(one)] for held in joints for one in held.fasteners]
    tools = [one for one in map(tool_for, fasteners) if one is not None]
    return Told(
        title, tuple(filter(None, said)), right,
        frozenset(one for held in joints for one in (*held.holds, *held.fasteners)),
        tuple(dict.fromkeys(tools)),
        between=frozenset(one for held in joints for one in held.holds[1:-1])
        if first.form == "set"
        else frozenset(),
        into=frozenset(heads)
        if first.form == "set"
        and all(
            bench.goes_round(one.holds[0], name) for one in joints for name in one.holds[1:-1]
        )
        else frozenset(),
        before=before, unseen=bool(washers or remarks), remarks=remarks, lacks=first.lacks,
        lacks_count=sum(one.lacks_each or 0 for one in joints),
        lacks_torque=None if first.lacks is None or first.torque is None else first.torque.value,
        do="fasten", to=frozenset(one for held in others for one in held),
    )  # fmt: skip


def in_words(actions: Sequence[Action | Making], bench: Bench) -> list[Told]:
    """The actions of one step that hold, each told once: what is done alike in one sentence.

    What is done alike is told where it is done first, unless something of the later one is used
    in between.
    """
    held: list[list[Action | Making]] = []
    keys: list[tuple[object, ...]] = []
    used: dict[str, int] = {}
    for one in actions:
        key = _alike(one, bench)
        about = _about(one, bench)
        soonest = max((used.get(name, 0) for name in about), default=0)
        at = next((n for n, had in enumerate(keys) if had == key and n >= soonest), len(keys))
        if at == len(keys) and held and _goes_with(one, held[-1][-1], bench):
            at -= 1
        elif at == len(keys):
            held.append([])
            keys.append(key)
        if one not in held[at]:
            held[at].append(one)
        used.update(dict.fromkeys(about, at))
    said: list[Told] = []
    for same in held:
        put = {part for had in said for part in had.parts}
        makings = [one for one in same if isinstance(one, Making)]
        acts = [one for one in same if isinstance(one, Action)]
        if makings:
            joints = tuple(joint for one in makings for joint in one.joints)
            said.append(made(replace(makings[0], joints=joints), bench, put))
        else:
            said.append(_as_one(acts, bench))
    return said


def _goes_with(one: Action | Making, last: Action | Making, bench: Bench) -> bool:
    """Whether ``one`` does with another part what was done just before, to the same thing."""
    return (
        isinstance(one, Action)
        and isinstance(last, Action)
        and (one.do, one.to) == (last.do, last.to)
        and one.do in _TOGETHER
        and one.do != "push_through"
        and not {one, last} & set(bench.joins)
    )


def _about(one: Action | Making, bench: Bench) -> set[str]:
    """The placed parts of this step that an action or a joint is about."""
    if isinstance(one, Making):
        names = {name for joint in one.joints for name in joint.holds}
    else:
        names = {name for given in (one.part, *one.to) for name in bench.ones(given)}
    return names & set(bench.coming)


def _alike(one: Action | Making, bench: Bench) -> tuple[object, ...]:
    """What two actions have in common that one sentence is true of."""
    if isinstance(one, Making):
        return ("fasten", *one.key)
    ours = bench.ones(one.part)
    if one in bench.joins:
        return ("join", one.do, one.part, one.to)
    if one.do == "stick":
        return (one.do, bench.stuck_by(one), {bench.kind(name) for name in ours} <= bench.edged)
    if one.do not in _TOGETHER:
        return (one.do, one.part, one.to)

    def called(names: Iterable[str]) -> tuple[str, ...]:
        return tuple(sorted({short_name(bench.parts[bench.kind(name)]) for name in names}))

    theirs = [name for given in one.to for name in bench.ones(given)]
    if one.do == "push_through" and len(bench.order(ours, theirs)) > 1:
        # Its own words name each thing it goes through.
        return (one.do, one.part, one.to)
    # Of two pieces with one name, the one goes on the other: that is said by itself.
    return (one.do, called(ours), called(theirs), set(ours) <= bench.apart)


def _as_one(same: Sequence[Action], bench: Bench) -> Told:
    """What is done alike with each of the parts, in one sentence, with all there is to know."""
    each = [told(one, bench) for one in same]
    first = same[0]
    if first.do == "stick":
        return _stuck(same, each, bench)
    if len(same) == 1:
        return each[0]
    about = frozenset(part for one in each for part in one.parts)
    left = next((one.open for one in each if one.open is not None), None)
    if any(one.mutual for one in each):
        names = [*(one.part for one in same), *(name for one in same for name in one.to)]
        both = _mutual(bench.counted(names))
        return replace(both, parts=about, tools=each[0].tools, open=left)
    form, how, _ = _SAID[each[0].do or first.do]
    ours = [bench.ones(one.part) for one in same]
    theirs = [tuple(name for given in one.to for name in bench.ones(given)) for one in same]
    to = bench.counted([name for held in theirs for name in held]) if first.to else ""
    part = bench.counted([name for held in ours for name in held])
    apiece = {len(held) for held in ours}
    if len(set(theirs)) == len(same) and {len(held) for held in theirs} == {1} == {len(apiece)}:
        # One for each: which goes on which is as the picture shows, for they are alike.
        many = the([(bench.parts[bench.kind(ours[0][0])], len(ours[0]))]).removeprefix("the ")
        part = many if len(ours[0]) > 1 else f"one {many}"
        to = f"each {in_sentence(bench.parts[bench.kind(theirs[0][0])])}"
    beside = ", beside what you have built" if each[0].title.endswith(_BESIDE) else ""
    title = form.format(part=part, to=to) + beside
    return replace(
        each[0], title=title, lines=_lines(title, how), parts=about, open=left,
        to=frozenset(name for one in each for name in one.to),
    )  # fmt: skip


def _stuck(same: Sequence[Action], each: Sequence[Told], bench: Bench) -> Told:
    """How the parts that one glue holds are stuck on: the glue is told of once for all."""
    ours = [name for one in same for name in bench.ones(one.part)]
    where: dict[str, list[str]] = {}
    for one in same:
        to = bench.counted(one.to)
        where.setdefault(to, []).extend(bench.ones(one.part))
    there = tuple((f"Put {bench.counted(names)} against {to}", len(names) > 1)
                  for to, names in where.items())  # fmt: skip
    title = f"Stick {bench.counted(ours)} to {bench.counted([t for one in same for t in one.to])}"
    by = each[0].by or ""
    edged = {bench.kind(name) for name in ours} <= bench.edged
    turned = turning(len(ours)) if edged else ()
    return replace(
        each[0], title=title, there=there,
        lines=sticking(by, bench.counted(ours), there, turned=turned),
        parts=frozenset(part for one in each for part in one.parts),
        to=frozenset(name for one in each for name in one.to), edged=edged,
    )  # fmt: skip


def _mutual(them: str) -> Told:
    """That parts go into each other, in words that are true whichever is the outer one."""
    title = f"Put {them} together"
    return Told(
        title, _lines(title, _GENTLY), "They sit together as the picture shows.", frozenset(),
        mutual=True,
    )  # fmt: skip


def _lines(title: str, how: Sequence[str]) -> tuple[str, ...]:
    return (f"{title}.{how[0]}", *how[1:])


#: The actions that do no more than put a part in its place.
_PUTS: frozenset[Verb] = frozenset({"set_on", "hold_under", "put_against"})


def told(action: Action, bench: Bench) -> Told:
    """The action in the guide's own words; of one that fastens, only its title.

    Raises:
        ActionError: a part of it is not there, is the program's to write about, or does not
            stand as the action says.
    """
    if action not in bench.words:
        bench.words[action] = _told(action, bench)
        for shaft, them in _on_shafts(action, bench):
            bench.strung.setdefault(shaft, set()).update(them)
    return bench.words[action]


def _on_shafts(action: Action, bench: Bench) -> list[tuple[str, list[str]]]:
    """What ``action`` puts onto what, where it puts one round the other."""
    ours = bench.ones(action.part)
    theirs = [one for name in action.to for one in bench.ones(name)]
    if action.do == "push_onto":
        return [(shaft, ours) for shaft in theirs]
    if action.do in ("push_through", "slide_into"):
        return [(shaft, theirs) for shaft in ours]
    return []


def _can_get_there(action: Action, bench: Bench) -> None:
    """Hold that what goes onto a shaft is not on it, and does not sit between two that are.

    Raises:
        ActionError: it is, or it does.
    """
    if action.do != "push_onto":
        return
    for shaft, them in _on_shafts(action, bench):
        on = bench.strung.get(shaft, set())
        for one in them:
            if one in on:
                msg = (
                    f"{one} is on {shaft} already: the action that names it with the shaft puts "
                    "it there, so this one is a repeat, leave it out"
                )
                raise ActionError(msg)
            row = bench.order([shaft], [*on, one])
            at = row.index(one) if one in row else 0
            if 0 < at < len(row) - 1:
                # All that goes there, so that one answer can set it right: what is there, what this
                # step brings, and what lies beside it on the table.
                near = {name: kind for body in (bench.there, bench.coming, *bench.beside)
                        for name, kind in body.items()}  # fmt: skip
                ours = [n for n, kind in near.items() if bench.parts[kind].role != "fastener"]
                whole = bench.order([shaft], [*on, *ours, one])
                msg = (
                    f"{one} sits on {shaft} between {row[at - 1]} and {row[at + 1]}, which are "
                    "on it already, and cannot be put there after them: "
                    f"{_in_order(shaft, whole)}. Name them all in the `to` of the push_through, "
                    "in this order, and leave out the push_onto of each"
                )
                raise ActionError(msg)


def _told(action: Action, bench: Bench) -> Told:
    bench.join(action)
    names = (action.part, *action.to)
    ones = {name: bench.ones(name) for name in names}
    kinds = {bench.kind(one) for held in ones.values() for one in held}
    for kind in kinds:
        if is_power(bench.parts[kind]):
            msg = f"only the program writes about {kind}"
            raise ActionError(msg)
        if bench.parts[kind].role == "fastener" and drawing_of(bench.parts[kind]) != "hex_standoff":
            msg = f"the program itself brings {kind}, with the joint it is for"
            raise ActionError(msg)
    ours = ones[action.part]
    joined = bench.joins.get(action)
    if action.do != "fasten" and joined is None and not all(one in bench.coming for one in ours):
        msg = f"this step does not bring {action.part}, so nothing is done with it here"
        raise ActionError(msg)
    if action.do != "set_teeth" and (action.do == "lay_down") == bool(action.to):
        msg = f"{action.do} takes {'no' if action.do == 'lay_down' else 'a'} `to`"
        raise ActionError(msg)
    if (
        action.do == "lay_down"
        and not set(ours) <= bench.apart
        and any(bench.touch(one, other) for one in ours for other in bench.there)
    ):
        msg = (
            f"{action.part} goes onto what is there, not on the table: to build something beside "
            "it, lay its first part down in a step of its own"
        )
        raise ActionError(msg)
    # Two gears are the pieces of one part, or a part of their own each.
    gears = list(dict.fromkeys(one for held in ones.values() for one in held))
    if action.do == "set_teeth" and not (
        all("gear" in drawing_of(bench.parts[bench.kind(one)]) for one in gears)
        and len(gears) == 2  # noqa: PLR2004
        and bench.touch(*gears)
    ):
        msg = (
            f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} not two gears that meet: "
            "name both, one as `part` and one in `to`, or the one part that has two pieces"
        )
        raise ActionError(msg)
    if action.do == "stretch_round" and any(
        drawing_of(bench.parts[bench.kind(one)]) != "o_ring" for one in ours
    ):
        msg = f"{action.part} is no rubber ring"
        raise ActionError(msg)
    about = frozenset(one for held in ones.values() for one in held)
    _can_get_there(action, bench)
    row = [] if action.do != "push_through" else bench.order(
        ours, [one for name in action.to for one in ones[name]]
    )  # fmt: skip
    if action.do == "push_through" and len(row) > 1 and _threads(row, ours[0], bench):
        return _along(action, row, bench)
    if action.do in _ASKS:
        asks, words = _ASKS[action.do]
        against, open_ = bench.fits(action, asks)
        if against:
            said = "; ".join(f"{one} does not {words} {what}" for one, what in against)
            msg = f"in the design's shapes {said}"
            raise ActionError(msg)
        if open_:
            why = f"the design's shapes do not show whether {action.part} does {words} "
            why += ", ".join(action.to)
            if action.do == "push_through" or bench.fits(action, "reaches_into") == ([], False):
                return replace(_mutual(bench.counted(names)), parts=about, open=why)
            against_it = told(action.model_copy(update={"do": "put_against"}), bench)
            return replace(against_it, open=why)
    if action.do in _ROUND:
        theirs = [one for name in action.to for one in ones[name]]
        known = _right_way_round(action, bench, ours, theirs)
        if not known and action.do != "stretch_round":
            return replace(
                _mutual(bench.counted(names)),
                parts=about,
                open=f"the design's shapes do not show which of {', '.join(names)} goes round the "
                "other: use put_against there",
            )
    form, how, right = _SAID[action.do]
    if action.do in ("put_against", "set_on") and all(
        any(bench.goes_round(other, one) for name in action.to for other in ones[name])
        for one in ours
    ):
        # It goes into what closes round it, as a collar into the pocket of a wheel.
        form = "Put {part} into {to}"
    to = bench.counted(action.to) if action.to else ""
    them = bench.counted(names if action.do == "set_teeth" else [action.part])
    if action.do != "set_teeth" and them == to and them.startswith("the "):
        # Two alike pieces of one part have one name.
        them, to = f"one {them.removeprefix('the ')}", "the other"
    onto = frozenset(one for name in action.to for one in ones[name])
    main = None if joined is None else _main_of(joined, bench)
    title = form.format(part=them + _with_all(ours, joined, bench), to=to)
    lines = _lines(title, how)
    if (
        action.do in _PUTS
        and main is not None
        and main not in ours
        and set(ours) <= set(joined or ())
    ):
        # A reader knows what was built by its largest part, and not by what is under it.
        whole = bench.counted([main])
        put = f"Put {whole}{_with_all([main], joined, bench)} in its place"
        lines = _lines(f"{put}: {_low(form.format(part=them, to=to))}", how)
        title = f"Put {whole} onto {to}"
    if action.do == "lay_down" and (set(ours) <= bench.apart or bench.there):
        title += _BESIDE
        lines = _lines(title, how)
    tools: tuple[str, ...] = ()
    by = None
    if action.do == "stick":
        by = bench.stuck_by(action)
        tools = (begun(by),)
    one = Told(
        title, lines, right, about, tools, puts=action.do in _PUTS, do=action.do, to=onto, by=by
    )
    return _stuck((action,), (one,), bench) if action.do == "stick" else one


#: Of what was built by itself, when it goes onto the rest.
WITH_ALL = ", with all that you have built onto it,"
_BESIDE = ", beside what you have built"


def _low(text: str) -> str:
    return text[:1].lower() + text[1:]


def size_of(solid: Placed) -> float:
    """How much room a placed part takes, by the box round it."""
    return math.prod(sides_of(solid.bounds))


def _main_of(names: Collection[str], bench: Bench) -> str | None:
    """The part by which a reader knows what was built: the largest of it."""
    them = [one for one in names if bench.parts[bench.kind(one)].role != "fastener"]
    return max(them, key=lambda one: size_of(bench.solids[one]), default=None)


def _threads(row: Sequence[str], shaft: str, bench: Bench) -> bool:
    """Whether the shaft goes through one of them at least, or sits in it all the way."""
    return any(bench.goes_through(shaft, one) for one in dict.fromkeys(row))


def _along(action: Action, row: Sequence[str], bench: Bench) -> Told:
    """How a shaft goes through several things, in the order in which they sit on it.

    What is there already is gone through; what this step brings is put onto the end that has come
    out, before the shaft goes on.

    Raises:
        ActionError: one of them is not on the shaft, or the answer has them in another order.
    """
    shaft = bench.ones(action.part)[0]
    given = [bench.ones(name) for name in action.to]
    named = {one for held in given for one in held}
    off = [one for one in named if one not in row]
    if off:
        msg = f"in the design's shapes {shaft} does not go through {', '.join(sorted(off))}"
        raise ActionError(msg)
    on = bench.strung.get(shaft, set()) - named
    between = [
        one for one in bench.order([shaft], [*named, *on, *bench.coming])
        if bench.parts[bench.kind(one)].role != "fastener"
    ]  # fmt: skip
    ends = [n for n, one in enumerate(between) if one in named]
    late = [one for one in between[min(ends) : max(ends) + 1] if one not in named | on]
    if late:
        first, last = min(ends), max(ends)
        msg = (
            f"{', '.join(dict.fromkeys(late))}: on the shaft between these, and nothing can be "
            "put there once the shaft has gone through. Name them all in `to`, in this order (a "
            f"part with two sides may be named once): {_in_order(shaft, between[first : last + 1])}"
        )
        raise ActionError(msg)
    single = [held[0] for held in given if len(held) == 1]
    # From which end the answer counts says nothing of the end that goes in.
    ways = [list(row), list(reversed(row))]
    if not any(_follows(single, way) for way in ways):
        msg = f"`to` has them in another order than the shaft: {_in_order(shaft, row)}"
        raise ActionError(msg)
    full = bench.order([shaft], [*named, *on])
    if on:
        # What is on it stays at the end that does not go in.
        rows = (full, full[::-1])
        ways = [
            way
            for way in ways
            if any([*(one for one in had if one in on), *way] == had for had in rows)
        ]
        if not ways:
            msg = (
                f"{', '.join(sorted(on))} is on the shaft already and is in the way: "
                f"{_in_order(shaft, full)}"
            )
            raise ActionError(msg)
    # It begins with something that holds it, where one end has that, and at the end from which
    # the picture has it come in: there the way is free.
    comes = bench.comes_from(shaft, [*named, *on])
    ways.sort(key=lambda way: (way[0] in bench.coming, (way == list(row)) is (comes > 0)))
    way = ways[0]
    them = bench.counted([shaft]) + _with_all([shaft], bench.joins.get(action), bench)
    lines = _slid(shaft, way, them, bench)
    through = [one for one in dict.fromkeys(way) if one not in bench.coming] or way[:1]
    return Told(
        f"Push {them} through {bench.counted(through)}", lines, ON_SHAFT,
        frozenset({shaft, *named}), do=action.do, to=frozenset(named),
    )  # fmt: skip


ON_SHAFT = "Each part on the shaft sits where the picture shows it."


def _in_order(shaft: str, row: Sequence[str]) -> str:
    return f"from one end of {shaft} to the other come {', '.join(row)}"


def _follows(given: Sequence[str], row: Sequence[str]) -> bool:
    """Whether ``given`` are in ``row`` in this order, with others between them or not."""
    left = iter(row)
    return all(one in left for one in given)


def _slid(shaft: str, way: Sequence[str], them: str, bench: Bench) -> tuple[str, ...]:
    """The lines that bring a shaft through everything in ``way``, one after the other."""
    names = {one: in_sentence(bench.parts[bench.kind(one)]) for one in way}
    alike = Counter(
        in_sentence(bench.parts[kind]) for one, kind in bench.coming.items() if one != shaft
    )
    had: Counter[str] = Counter()

    def called(one: str) -> str:
        """A loose part, told from those of the same name: "one of the 3 shaft collars"."""
        name = names[one]
        many = the([(bench.parts[bench.kind(one)], alike[name])])
        ours = len({other for other in way if names[other] == name})
        had[name] += 1
        if alike[name] == 1:
            return f"the {name}"
        if had[name] == 1:
            return f"one of {many}" if many.startswith("the 2") or ours == 1 else f"one {name}"
        return f"the last {name}" if had[name] == ours == alike[name] else f"the next {name}"

    def gone(at: int) -> str:
        """What is there already; one of two sides of it, where the shaft goes through both."""
        one = way[at]
        if way.count(one) == 1:
            return f"the {names[one]}"
        if one in way[:at]:
            return f"the other side of the {names[one]}"
        beside = way[at + 1] if at + 1 < len(way) else None
        if beside is None or beside == one:
            return f"one side of the {names[one]}"
        return f"the side of the {names[one]} next to the {names[beside]} in the picture"

    runs: list[tuple[bool, list[int]]] = []
    for at, one in enumerate(way):
        # Nothing that is there to hold it: then it begins with the first of the loose ones.
        loose = one in bench.coming and at > 0
        if runs and runs[-1][0] is loose:
            runs[-1][1].append(at)
        else:
            runs.append((loose, [at]))
    lines: list[str] = []
    for loose, held in runs:
        if loose:
            said = " and then ".join(called(way[at]) for at in held)
            lines.append(f"Put {said} onto the end that has come out.")
        elif not lines:
            said = " and then through ".join(gone(at) for at in held)
            lines.append(f"Push {them} through {said}.{_GENTLY[0]}")
        else:
            said = " and then through ".join(gone(at) for at in held)
            lines.append(f"Push it on through {said}.")
    return tuple(lines)


def _with_all(ours: Collection[str], joined: Collection[str] | None, bench: Bench) -> str:
    """That what was built on a part goes on with it."""
    if joined is None or not set(ours) <= set(joined):
        return ""
    rest = [one for one in joined if one not in ours and bench.parts[bench.kind(one)].role != (
        "fastener"
    )]  # fmt: skip
    return WITH_ALL if rest else ""


#: Whether the part of an action goes round what it goes to.
_ROUND: Mapping[Verb, bool] = {"push_onto": True, "slide_into": False, "stretch_round": True}


def _right_way_round(
    action: Action, bench: Bench, ours: Sequence[str], theirs: Sequence[str]
) -> bool:
    """Hold that what is pushed onto something goes round it, and what is slid in does not.

    Returns:
        Whether the design's shapes show it so, for each pair that touches.

    Raises:
        ActionError: the design's shapes show it the other way round.
    """
    known = True
    for one in ours:
        for other in theirs:
            if not bench.touch(one, other):
                continue
            is_round = bench.goes_round(one, other)
            known = known and is_round is not None
            if is_round is (not _ROUND[action.do]):
                msg = (
                    f"in the design's shapes {one} goes "
                    f"{'into' if _ROUND[action.do] else 'round'} {other}, not the other way"
                )
                raise ActionError(msg)
    return known
