"""What a step may tell a reader to do with solid parts: a closed list, each held to the design.

An AI picks an action and names the parts by their ids. The sentence is written here, and it is
written only where the design's own shapes bear it out: what is set on something lies on it, what
is pushed through something goes through it, a screw reaches what it is said to hold. So a step can
be in an odd order or leave something unsaid, and it can say nothing that is not so.

Parts of the power are never in an action. What a step says of them is in :mod:`.fixed`.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field

from physgate.build.guide.check import TOUCH_MM
from physgate.build.guide.schema import Id, Part
from physgate.build.guide.solids import Placed, shared_box, touches
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.meshes import sides_of
from physgate.build.guide.writer.places import stands_on
from physgate.build.guide.writer.said import begun, is_power, short_name, the
from physgate.build.guide.writer.work import Sources

Verb = Literal[
    "lay_down", "set_on", "hold_under", "put_against", "slide_into", "push_onto", "push_through",
    "stretch_round", "set_teeth", "fasten", "stick",
]  # fmt: skip
#: How far one part must reach into another for it to go into, onto or through it.
_INTO_MM = 0.5
#: What a run's own line must say for a reader to be told to use it.
_STUCK_BY: Mapping[str, re.Pattern[str]] = {
    "glue": re.compile(r"\b(?:glue[ds]?|adhesive|epoxy|bonded|cyanoacrylate)\b", re.IGNORECASE),
    "foam tape": re.compile(r"\bfoam tape\b", re.IGNORECASE),
    "double-sided tape": re.compile(r"\bdouble-sided tape\b", re.IGNORECASE),
}
#: A line that says one of these of it says that it is not so, or not settled.
_NOT_SO = re.compile(r"\b(?:not?|never|without|instead|unless|may|could|or|if)\b", re.IGNORECASE)


class LineOf(_Held):
    """A line of a file of the run."""

    file: str
    line: Annotated[int, Field(ge=1)]


class Action(_Held):
    """One thing to do: with which part, to which others, using which fasteners."""

    do: Verb
    part: Id
    to: Annotated[tuple[Id, ...], Field(max_length=6)] = ()
    #: The screws, nuts, washers and spacers that hold it; for "fasten" alone.
    using: Annotated[tuple[Id, ...], Field(max_length=8)] = ()
    #: The line of the run that says that it is glued or taped; for "stick" alone.
    said_at: LineOf | None = None


@dataclass(frozen=True)
class Told:
    """An action as the page has it."""

    title: str
    text: str
    right_when: str
    parts: frozenset[str]
    tools: tuple[str, ...] = ()


class ActionError(ValueError):
    """The design does not bear the action out: why, for the AI that gave it."""


#: How each action is said, of ``{part}`` and ``{to}``, and what is then to be seen.
_SAID: Mapping[Verb, tuple[str, str]] = {
    "lay_down": ("Lay {part} on the table", ""),
    "set_on": ("Set {part} on {to}", ""),
    "hold_under": ("Hold {part} under {to}", ""),
    "put_against": ("Put {part} against {to}", ""),
    "slide_into": ("Slide {part} into {to}", ""),
    "push_onto": ("Push {part} onto {to}", ""),
    "push_through": ("Push {part} through {to}", ""),
    "stretch_round": ("Stretch {part} round {to}", "The rubber sits evenly all the way round."),
    "set_teeth": (
        "Set the teeth of {part} between each other",
        "The teeth reach into each other, and do not press hard.",
    ),
    "fasten": ("Fasten {part} to {to}", "Nothing you have fastened in this step wobbles."),
    "stick": ("Stick {part} to {to}", "What you have stuck on does not come off when you pull it "
              "lightly."),
}  # fmt: skip
AS_SHOWN = "Each part sits as it does in the picture."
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


def _kind(part: Part) -> str:
    return "" if part.drawn is None else part.drawn.name


def tool_for(part: Part) -> str | None:
    """What turns or holds the fastener ``part``, by its standard; none where that is not known."""
    size = re.search(r"\bM(\d+(?:\.\d+)?)\b", part.name)
    kind = _kind(part).removesuffix("_m2")
    kind = "nut" if kind.endswith("nut") else kind
    return None if size is None else _TOOL.get((kind, size[1]))


@dataclass(frozen=True)
class Bench:
    """What lies before the reader at one step: every part there is by then, and where it goes."""

    parts: Mapping[str, Part]
    solids: Mapping[str, Placed]
    #: The placed parts this step brings, and those of the steps before it: each with its kind.
    coming: Mapping[str, str]
    there: Mapping[str, str]
    sources: Sources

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
        return self.coming.get(one) or self.there[one]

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

    def reaches_into(self, one: str, other: str) -> bool:
        """Whether two placed parts take up the same stretch in every direction, and touch."""
        box = shared_box(self.solids[one], self.solids[other])
        return box is not None and min(sides_of(box)) >= _INTO_MM and self.touch(one, other)

    def goes_through(self, one: str, other: str) -> bool:
        """Whether ``one`` reaches into ``other`` and out of it again at both ends."""
        if not self.reaches_into(one, other):
            return False
        a, b = self.solids[one].bounds, self.solids[other].bounds
        return any(
            a[0][i] <= b[0][i] + TOUCH_MM
            and a[1][i] >= b[1][i] - TOUCH_MM
            and all(
                a[0][j] >= b[0][j] - TOUCH_MM and a[1][j] <= b[1][j] + TOUCH_MM
                for j in range(3)
                if j != i
            )
            for i in range(3)
        )

    def _every(self, action: Action, fits: str) -> bool:
        """Whether each of the part, and each kind it goes to, has one it ``fits`` to."""
        ours = self.ones(action.part)
        theirs = [self.ones(name) for name in action.to]
        test = getattr(self, fits)
        return all(any(test(a, b) for held in theirs for b in held if a != b) for a in ours) and (
            all(any(test(a, b) for a in ours for b in held if a != b) for held in theirs)
        )

    def rests_on(self, one: str, other: str) -> bool:
        """Whether ``one`` lies on the top of ``other``."""
        return stands_on(self.solids[one], self.solids[other])

    def lies_under(self, one: str, other: str) -> bool:
        """Whether ``other`` lies on the top of ``one``."""
        return stands_on(self.solids[other], self.solids[one])

    def held(self, action: Action) -> None:
        """Hold that the fasteners join the part to each of the others.

        Raises:
            ActionError: one of them reaches neither, or something is left loose.
        """
        for name in action.using:
            if any(self.parts[self.kind(one)].role != "fastener" for one in self.ones(name)):
                msg = f"{name} is no screw, nut, washer or spacer"
                raise ActionError(msg)
        joined = [one for name in action.using for one in self.ones(name)]
        ours = self.ones(action.part)
        theirs = [one for name in action.to for one in self.ones(name)]
        for loose in joined:
            if not any(self.touch(loose, one) for one in (*ours, *theirs, *joined) if one != loose):
                msg = f"{loose} touches nothing that it is said to hold"
                raise ActionError(msg)
        group = {one: one for one in (*ours, *theirs, *joined)}

        def root(one: str) -> str:
            while group[one] != one:
                one = group[one]
            return one

        for one in joined:
            for other in group:
                if other != one and self.touch(one, other):
                    group[root(one)] = root(other)
        # A screw may end in a thread that is drawn as a hole a little wider than itself.
        for a in ours:
            for b in theirs:
                if self.touch(a, b):
                    group[root(a)] = root(b)
        met = {root(one) for one in theirs}
        if any(root(one) not in met for one in ours):
            msg = f"the design's shapes do not show {action.part} held to {', '.join(action.to)}"
            raise ActionError(msg)

    def stuck_by(self, action: Action) -> str:
        """What the run says the part is stuck on with.

        Raises:
            ActionError: the line it is said at does not say it of this part.
        """
        at = action.said_at
        lines = () if at is None else self.sources.lines(at.file)
        if at is None or at.line > len(lines):
            msg = "to stick something needs the line of the design that says with what"
            raise ActionError(msg)
        line = lines[at.line - 1]
        names = {self.parts[self.kind(one)] for one in self.ones(action.part)}
        words = {
            w for one in names for w in re.findall(r"[a-z]{3,}", f"{one.id} {one.name}".lower())
        }
        said = [by for by, pattern in _STUCK_BY.items() if pattern.search(line)]
        if (
            len(said) != 1
            or _NOT_SO.search(line)
            or not words & set(re.findall(r"[a-z]{3,}", line.lower()))
        ):
            msg = f"line {at.line} of {at.file} does not say plainly with what it is stuck on"
            raise ActionError(msg)
        return said[0]


#: What of the design's shapes each action asks for.
_ASKS: Mapping[Verb, tuple[str, str]] = {
    "set_on": ("rests_on", "lie on the top of"),
    "hold_under": ("lies_under", "lie under"),
    "put_against": ("touch", "touch"),
    "slide_into": ("reaches_into", "reach into"),
    "push_onto": ("reaches_into", "reach over"),
    "push_through": ("goes_through", "go through"),
    "stretch_round": ("reaches_into", "go round"),
    "stick": ("touch", "touch"),
}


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


def in_words(actions: Sequence[Action], bench: Bench) -> list[Told]:
    """The actions of one step that hold, each told once: what is done alike in one sentence."""
    said: list[Told] = []
    held: list[list[Action]] = []
    for one in actions:
        last = held[-1][0] if held else None
        if last is not None and one.do in _TOGETHER and (one.do, one.to) == (last.do, last.to):
            held[-1].append(one)
        else:
            held.append([one])
    for alike in held:
        each = [told(one, bench) for one in alike]
        if len(alike) == 1:
            said += [each[0]] if each[0].text not in [one.text for one in said] else []
            continue
        form, _ = _SAID[alike[0].do]
        parts = bench.counted([one.part for one in alike])
        to = bench.counted(alike[0].to) if alike[0].to else ""
        title = form.format(part=parts, to=to)
        about = frozenset(part for one in each for part in one.parts)
        said.append(Told(title, f"{title}.", each[0].right_when, about))
    return said


def told(action: Action, bench: Bench) -> Told:
    """The action in the guide's own words.

    Raises:
        ActionError: a part of it is not there, is the program's to write about, or does not
            stand as the action says.
    """
    names = (action.part, *action.to, *action.using)
    ones = {name: bench.ones(name) for name in names}
    kinds = {bench.kind(one) for held in ones.values() for one in held}
    for kind in kinds:
        if is_power(bench.parts[kind]):
            msg = f"only the program writes about {kind}"
            raise ActionError(msg)
    if not any(one in bench.coming for held in ones.values() for one in held):
        msg = f"it is about nothing that this step brings: {', '.join(names)}"
        raise ActionError(msg)
    alone = action.do in ("lay_down", "set_teeth")
    if alone == bool(action.to) or bool(action.using) != (action.do == "fasten"):
        msg = f"{action.do} takes {'no' if alone else 'a'} `to`, and only fasten takes `using`"
        raise ActionError(msg)
    if (action.said_at is not None) != (action.do == "stick"):
        msg = "`said_at` goes with stick, and with nothing else"
        raise ActionError(msg)
    ours = ones[action.part]
    if action.do == "lay_down" and any(
        bench.touch(one, other) for one in ours for other in bench.there
    ):
        msg = f"{action.part} goes onto what is there, not on the table"
        raise ActionError(msg)
    if action.do == "set_teeth" and not (
        all("gear" in _kind(bench.parts[bench.kind(one)]) for one in ours)
        and len(ours) == 2  # noqa: PLR2004
        and bench.touch(*ours)
    ):
        msg = f"{action.part} is not two gears that meet"
        raise ActionError(msg)
    if action.do == "stretch_round" and any(
        _kind(bench.parts[bench.kind(one)]) != "o_ring" for one in ours
    ):
        msg = f"{action.part} is no rubber ring"
        raise ActionError(msg)
    if action.do in _ASKS and not bench._every(action, _ASKS[action.do][0]):
        msg = (
            f"in the design's shapes {action.part} does not {_ASKS[action.do][1]} "
            f"{', '.join(action.to)}"
        )
        raise ActionError(msg)
    form, right = _SAID[action.do]
    to = bench.counted(action.to) if action.to else ""
    title = form.format(part=bench.counted([action.part]), to=to)
    text, tools = f"{title}.", []
    if action.do == "fasten":
        bench.held(action)
        text = f"{title} with {bench.counted(action.using)}."
        fasteners = [bench.parts[kind] for kind in dict.fromkeys(
            bench.kind(one) for name in action.using for one in ones[name]
        )]  # fmt: skip
        if any(_kind(one).startswith("screw") for one in fasteners):
            text += " Turn each screw until it is snug, and no further."
        tools = [one for one in map(tool_for, fasteners) if one is not None]
    if action.do == "stick":
        by = bench.stuck_by(action)
        text, tools = f"{title} with {by}.", [begun(by)]
    return Told(
        title, text, right or AS_SHOWN, frozenset(one for held in ones.values() for one in held),
        tuple(dict.fromkeys(tools)),
    )  # fmt: skip
