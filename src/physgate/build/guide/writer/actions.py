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
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import Field

from physgate.build.guide.check import TOUCH_MM
from physgate.build.guide.schema import Id, Part
from physgate.build.guide.solids import Bounds, Placed, shared_box, touches
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.joints import Form, Held, Joint, drawing_of
from physgate.build.guide.writer.meshes import sides_of
from physgate.build.guide.writer.places import stands_on
from physgate.build.guide.writer.said import begun, in_sentence, is_power, short_name, the

Verb = Literal[
    "lay_down", "set_on", "hold_under", "put_against", "slide_into", "push_onto", "push_through",
    "stretch_round", "set_teeth", "fasten", "stick",
]  # fmt: skip
#: How far one part must reach into another for it to go into, onto or through it.
_INTO_MM = 0.5
#: How finely a part is cut to see how far it reaches: this many lines each way.
_CUTS = 6
#: In how many directions one part is looked for round another, and the share that may miss it.
_AROUND = 8
_ODD_ONES = 0.1


class Action(_Held):
    """One thing to do: with which part, and to which others."""

    do: Verb
    part: Id
    to: Annotated[tuple[Id, ...], Field(max_length=6)] = ()


@dataclass(frozen=True)
class Told:
    """An action as the page has it."""

    title: str
    text: str
    right_when: str
    parts: frozenset[str]
    tools: tuple[str, ...] = ()
    #: Whether the reader is to ask someone before going on.
    stops: bool = False
    #: The parts between those a joint is said to hold together: they go in before the rest.
    between: frozenset[str] = frozenset()
    #: What has to be done before anything else of the step.
    before: str | None = None
    #: Whether some of it, as the washers of a joint, is in no picture.
    unseen: bool = False


class ActionError(ValueError):
    """The design does not bear the action out: why, for the AI that gave it."""


STUCK = "What you have stuck on does not come off when you pull it lightly."
_GENTLY = " Push straight and evenly, and force nothing."
#: How each action is said, of ``{part}`` and ``{to}``, how it is done, and what is then to be seen.
_SAID: Mapping[Verb, tuple[str, str, str]] = {
    "lay_down": ("Lay {part} on the table", "", ""),
    "set_on": ("Set {part} on {to}", "", ""),
    "hold_under": ("Hold {part} under {to}", "", ""),
    "put_against": ("Put {part} against {to}", "", ""),
    "slide_into": ("Slide {part} into {to}", _GENTLY, "It is in as far as the picture shows."),
    "push_onto": ("Push {part} onto {to}", _GENTLY, "It is on as far as the picture shows."),
    "push_through": (
        "Push {part} through {to}", _GENTLY, "It comes out on the far side, as the picture shows.",
    ),
    "stretch_round": (
        "Stretch {part} round {to}",
        " Put the ring in its place on one side, and work it round with your fingers, a little at "
        "a time. Use nothing sharp.",
        "The rubber sits evenly all the way round.",
    ),
    "set_teeth": (
        "Set the teeth of {part} between each other",
        "",
        "The teeth reach into each other, and do not press hard.",
    ),
    "fasten": ("Fasten {part} to {to}", "", ""),
    "stick": ("Stick {part} to {to}", "", STUCK),
}  # fmt: skip
AS_SHOWN = "Each part sits as it does in the picture."
#: The same where the picture lacks a part of the step.
AS_FAR_AS_SHOWN = "What the picture shows sits the same way in front of you."
#: How each kind of joint is made, and what is then to be seen. Each holds for every one of its
#: kind: what depends on the design is said only where the design was found to be so.
_MADE: Mapping[Form, tuple[str, str]] = {
    "nut": (
        "Put each screw through, and turn its nut on with your fingers. Then hold the nut with the "
        "spanner and turn the screw until it is snug, and no further.",
        "Nothing you have fastened wobbles",
    ),
    "nut_in_pocket": (
        "Lay each nut in its pocket first: the pocket keeps it from turning. Hold it there with a "
        "finger, put the screw through, and turn the screw until it is snug, and no further.",
        "Nothing you have fastened wobbles",
    ),
    "metal": (
        "There is no nut: the thread is in the metal behind. Start each screw with your fingers, "
        "so that it goes in straight. Then turn it until it is snug, and no further.",
        "The head of each screw lies flat, and nothing you have fastened wobbles",
    ),
    "plastic": (
        "There is no nut: the screw turns into the plastic. Turn it slowly and straight, and stop "
        "as soon as its head lies flat. Turned further, it breaks its own thread.",
        "The head of each screw lies flat, and nothing you have fastened wobbles",
    ),
    "set": (
        "A set screw has no head. It goes in from the side until its end presses on the shaft. If "
        "the shaft has a flat side, that side must face the screw first. Then turn it until it is "
        "firm, and no further.",
        "What you have fastened does not slide on its shaft when you pull it lightly",
    ),
    "unknown": (
        "Turn each screw until it is snug, and no further.", "Nothing you have fastened wobbles",
    ),
}  # fmt: skip
_TAPE = (
    "Stick the tape on the part first. Peel off its backing, put the part in its place, and press "
    "it down for a moment."
)
_GLUE = (
    "Use it as its maker says, and let nothing pull on the part until the time its maker gives for "
    "drying is over."
)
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


@dataclass(frozen=True)
class Bench:
    """What lies before the reader at one step: every part there is by then, and where it goes."""

    parts: Mapping[str, Part]
    solids: Mapping[str, Placed]
    #: The placed parts this step brings, and those of the steps before it: each with its kind.
    coming: Mapping[str, str]
    there: Mapping[str, str]
    #: How the build is held together, and the screws of the joints that are made by now.
    held: Held = field(default_factory=Held)
    made: set[str] = field(default_factory=set)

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

    def goes_round(self, one: str, other: str) -> bool | None:
        """Whether ``one`` goes round ``other`` where they meet; none where neither does."""
        a, b = self.solids[one], self.solids[other]
        box = shared_box(a, b)
        if box is None:
            return None
        ways = {_wider(a, b, box, axis) for axis in range(3)} - {None}
        return ways.pop() if len(ways) == 1 else None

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


def _section(solid: Placed, box: Bounds, axis: int, across: int) -> tuple[float, float] | None:
    """How far a part reaches along ``across`` in the stretch of ``box`` along ``axis``."""
    third = 3 - axis - across
    low, high = solid.bounds
    ends: list[float] = []
    for n in range(_CUTS):
        for m in range(_CUTS):
            start = [0.0, 0.0, 0.0]
            start[axis] = box[0][axis] + (box[1][axis] - box[0][axis]) * (n + 0.5) / _CUTS
            start[third] = low[third] + (high[third] - low[third]) * (m + 0.5) / _CUTS
            way = tuple(1.0 if one == across else 0.0 for one in range(3))
            spans = solid.spans((start[0], start[1], start[2]), (way[0], way[1], way[2]))
            ends += [at for span in spans for at in span]
    return (min(ends), max(ends)) if ends else None


def _wider(a: Placed, b: Placed, box: Bounds, axis: int) -> bool | None:
    """Whether ``a`` lies all round ``b`` across ``axis`` where both are, or ``b`` round ``a``.

    Seen from the middle of the thinner one, the other is then the last thing met on every side.
    """
    sides = [one for one in range(3) if one != axis]
    sections = [[_section(one, box, axis, across) for across in sides] for one in (a, b)]
    wide = [[one for one in held if one is not None] for held in sections]
    if any(len(held) < len(sides) for held in wide):
        return None
    thin = min(wide, key=lambda held: math.prod(high - low for low, high in held))
    middle = [0.0, 0.0, 0.0]
    for across, (low, high) in zip(sides, thin, strict=True):
        middle[across] = (low + high) / 2
    met = [0, 0]
    for n in range(_CUTS):
        middle[axis] = box[0][axis] + (box[1][axis] - box[0][axis]) * (n + 0.5) / _CUTS
        start = middle[0], middle[1], middle[2]
        for turn in range(_AROUND):
            way = [0.0, 0.0, 0.0]
            way[sides[0]] = math.cos(2 * math.pi * turn / _AROUND)
            way[sides[1]] = math.sin(2 * math.pi * turn / _AROUND)
            ends = [
                max((end for _, end in one.spans(start, (way[0], way[1], way[2]))), default=0.0)
                for one in (a, b)
            ]
            if max(ends) > 0:
                met[ends[1] > ends[0]] += 1
    if not any(met) or min(met) > _ODD_ONES * sum(met):
        return None
    return met[0] > met[1]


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


@dataclass(frozen=True)
class Making:
    """Joints of one kind between parts of the same names, made in one go."""

    joints: tuple[Joint, ...]


def alike(joints: Sequence[Joint], bench: Bench) -> list[Making]:
    """``joints`` in groups that one sentence is true of."""
    groups: dict[tuple[object, ...], list[Joint]] = {}
    for one in joints:
        names = tuple(short_name(bench.parts[bench.kind(held)]) for held in one.holds)
        screws = tuple(short_name(bench.parts[bench.kind(held)]) for held in one.fasteners)
        key = names, screws, one.form, one.back, one.lacks, one.past, one.label
        groups.setdefault(key, []).append(one)
    return [Making(tuple(held)) for held in groups.values()]


def _turn_back(degrees: int) -> str:
    return {90: "a quarter turn", 180: "half a turn", 360: "one full turn"}.get(
        degrees, f"by {degrees} degrees"
    )


def lacking(name: str, *, again: bool = False) -> str:
    """That the design has a ``name`` round each screw and none to buy or to make."""
    if again:
        return f"The {name} is missing here too."
    return (
        f"Each of these holes also takes a {name}, and the design lists none to buy or to make: "
        "see the open points on the page Overview."
    )


def _washers(making: Making, bench: Bench) -> tuple[str, str | None]:
    """Where the washers of a joint lie, as far as the design's tables say it.

    The second text is of those that go in before the parts do.
    """
    first, held = making.joints[0], bench.held
    said: list[str] = []
    before: str | None = None
    for kind, (label, each) in held.small.items():
        if label != first.label:
            continue
        # Two kinds of washer differ by their sizes alone, so those are said too.
        name = _sized(bench.parts[kind])
        if held.both_ends and first.form in ("nut", "nut_in_pocket") and each == 2:  # noqa: PLR2004
            said.append(f"Put one {name} under the head of each screw, and one under its nut.")
        elif held.both_ends and first.form == "metal" and first.lacks and each == 2:  # noqa: PLR2004
            # What goes round the screw ends where the thread begins: at the part behind.
            behind, above = (
                in_sentence(bench.parts[bench.kind(one)])
                for one in (first.holds[-1], first.holds[0])
            )
            before = (
                f"Before the {above} goes on, lay one {name} round each screw hole of the {behind}."
            )
            said.append(
                f"Put a second {name} under the head of each screw. The first one is already "
                f"between the {above} and the {behind}."
            )
        else:
            said.append(
                f"The design has {each} of these for each screw: {name}. Its tables do not say "
                "where in the joint they lie."
            )
    return " ".join(said), before


def _sized(part: Part) -> str:
    """A washer with what tells it from another: "washer (height 0.5 mm, outside 6 mm)"."""
    rest = part.name.partition(",")[2].strip()
    name = in_sentence(part)
    return f"{name} ({rest})" if rest else name


def made(making: Making, bench: Bench) -> Told:
    """How the joints of ``making`` are made, in the guide's own words."""
    joints, first = making.joints, making.joints[0]

    def counted(ones: Iterable[str]) -> str:
        kinds = Counter(bench.kind(one) for one in dict.fromkeys(ones))
        return the((bench.parts[kind], n) for kind, n in kinds.items())

    heads = list(dict.fromkeys(one.holds[0] for one in joints))
    # Of what a set screw goes through, the shaft is what it holds the rest to.
    others = [one.holds[-1:] if first.form == "set" else one.holds[1:] for one in joints]
    title = f"Fasten {counted(heads)} to {counted(one for held in others for one in held)}"
    text = f"{title} with {counted(one for held in joints for one in held.fasteners)}"
    each, left = divmod(len(joints), len(heads))
    if len(heads) > 1 and not left:
        name = in_sentence(bench.parts[bench.kind(heads[0])])
        text += f", {'one' if each == 1 else each} for each {name}"
    how, right = _MADE[first.form]
    if first.back is not None and first.form == "nut":
        how = (
            "Put each screw through, and turn its nut on until it just touches. Then turn the nut "
            f"back {_turn_back(first.back)}: the design leaves this joint a little loose on "
            "purpose, so that nothing is squeezed."
        )
        right = "The nuts are on and squeeze nothing"
    washers, before = _washers(making, bench)
    said = [f"{text}.", washers, how]
    through = [one for one in first.holds[1:-1] if drawing_of(bench.parts[bench.kind(one)])
               == "shaft_collar"]  # fmt: skip
    if first.form == "set" and through:
        name = in_sentence(bench.parts[bench.kind(through[0])])
        said.append(f"The set screw goes through the thread of the {name}.")
    if first.lacks is not None:
        said.append(lacking(first.lacks))
    if first.past:
        right += ", and the end of each screw comes out of its nut"
    fasteners = [bench.parts[bench.kind(one)] for held in joints for one in held.fasteners]
    tools = [one for one in map(tool_for, fasteners) if one is not None]
    return Told(
        title, " ".join(filter(None, said)), f"{right}.",
        frozenset(one for held in joints for one in (*held.holds, *held.fasteners)),
        tuple(dict.fromkeys(tools)),
        between=frozenset(one for held in joints for one in held.holds[1:-1])
        if first.form == "set"
        else frozenset(),
        before=before, unseen=bool(washers),
    )  # fmt: skip


def way_of_sticking(by: str) -> str:
    """How a part is stuck on with ``by``: glue, or tape."""
    return _TAPE if by.endswith("tape") else _GLUE


def in_words(actions: Sequence[Action | Making], bench: Bench) -> list[Told]:
    """The actions of one step that hold, each told once: what is done alike in one sentence."""
    said: list[Told] = []
    held: list[list[Action | Making]] = []
    for one in actions:
        last = held[-1][0] if held else None
        if (
            isinstance(one, Action)
            and isinstance(last, Action)
            and one.do in _TOGETHER
            and (one.do, one.to) == (last.do, last.to)
        ):
            held[-1].append(one)
        else:
            held.append([one])
    for same in held:
        each = [
            (made(one, bench), "", "") if isinstance(one, Making)
            else (told(one, bench), one.part, one.do) for one in same
        ]  # fmt: skip
        first = same[0]
        if len(same) == 1 or isinstance(first, Making):
            said += [one for one, *_ in each if one.text not in [had.text for had in said]]
            continue
        form, how, _ = _SAID[first.do]
        title = form.format(
            part=bench.counted([part for _, part, _ in each]),
            to=bench.counted(first.to) if first.to else "",
        )
        about = frozenset(part for one, *_ in each for part in one.parts)
        said.append(Told(title, f"{title}.{how}", each[0][0].right_when, about))
    return said


def told(action: Action, bench: Bench) -> Told:
    """The action in the guide's own words; of one that fastens, only its title.

    Raises:
        ActionError: a part of it is not there, is the program's to write about, or does not
            stand as the action says.
    """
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
    if action.do != "fasten" and not all(one in bench.coming for one in ours):
        msg = f"this step does not bring {action.part}, so nothing is done with it here"
        raise ActionError(msg)
    alone = action.do in ("lay_down", "set_teeth")
    if alone == bool(action.to):
        msg = f"{action.do} takes {'no' if alone else 'a'} `to`"
        raise ActionError(msg)
    if action.do == "lay_down" and any(
        bench.touch(one, other) for one in ours for other in bench.there
    ):
        msg = f"{action.part} goes onto what is there, not on the table"
        raise ActionError(msg)
    if action.do == "set_teeth" and not (
        all("gear" in drawing_of(bench.parts[bench.kind(one)]) for one in ours)
        and len(ours) == 2  # noqa: PLR2004
        and bench.touch(*ours)
    ):
        msg = f"{action.part} is not two gears that meet"
        raise ActionError(msg)
    if action.do == "stretch_round" and any(
        drawing_of(bench.parts[bench.kind(one)]) != "o_ring" for one in ours
    ):
        msg = f"{action.part} is no rubber ring"
        raise ActionError(msg)
    if action.do in _ASKS and not bench._every(action, _ASKS[action.do][0]):
        msg = (
            f"in the design's shapes {action.part} does not {_ASKS[action.do][1]} "
            f"{', '.join(action.to)}"
        )
        raise ActionError(msg)
    if action.do in _ROUND:
        _right_way_round(action, bench, ours, [one for name in action.to for one in ones[name]])
    form, how, right = _SAID[action.do]
    to = bench.counted(action.to) if action.to else ""
    title = form.format(part=bench.counted([action.part]), to=to)
    text = f"{title}.{how}"
    tools: tuple[str, ...] = ()
    if action.do == "stick":
        by = bench.stuck_by(action)
        text, tools = f"{title} with {by}. {way_of_sticking(by)}", (begun(by),)
    return Told(title, text, right, frozenset(one for held in ones.values() for one in held), tools)


#: Whether the part of an action goes round what it goes to.
_ROUND: Mapping[Verb, bool] = {"push_onto": True, "slide_into": False, "stretch_round": True}


def _right_way_round(
    action: Action, bench: Bench, ours: Sequence[str], theirs: Sequence[str]
) -> None:
    """Hold that what is pushed onto something goes round it, and what is slid in does not.

    Raises:
        ActionError: the design's shapes show it the other way round.
    """
    for one in ours:
        for other in theirs:
            if not bench.touch(one, other):
                continue
            if bench.goes_round(one, other) is (not _ROUND[action.do]):
                msg = (
                    f"in the design's shapes {one} goes "
                    f"{'into' if _ROUND[action.do] else 'round'} {other}, not the other way"
                )
                raise ActionError(msg)
