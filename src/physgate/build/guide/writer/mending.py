"""What is sound of an answer's steps, where no answer held whole.

One action that the design does not bear out must not cost a reader the assembly. So of the best
answer the sound steps stay. A faulty action is left out, a part that came too early comes later,
and a part that no step brought comes at the end. Each step that was changed so says that this
guide could not check it, and stops: a robot with such a step gets no power
(:mod:`physgate.build.guide.stops`).

Nothing is made up here. A part is moved to a later step or left where it is, and the words of
every step are the program's own, as for an answer that holds.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from physgate.build.guide.check import touching
from physgate.build.guide.schema import Guide
from physgate.build.guide.writer.actions import Action
from physgate.build.guide.writer.notes import Pointed
from physgate.build.guide.writer.steps import Assembly, Fault, Ordered, Step, StepTooLongError

if TYPE_CHECKING:
    from physgate.build.guide.writer.sections import Building

#: How often an answer is mended before it is given up: each time, a part comes later or an action
#: is left out, so that a longer row of them is one that leads nowhere.
_MOST_MENDS = 60
_FLOATS = re.compile(r"^(\S+) floats: nothing there at the end of (\S+) ")
_APART = re.compile(r"the finished build is .* apart are \[(.*)\]")
_HIDDEN = re.compile(r"^(\S+) arrives (?:in|outside the picture of) the step (step_\d+)\b")


@dataclass
class _Part:
    """One step while it is mended."""

    #: The placed parts it brings, and those without a place that it tells of.
    brings: list[str]
    told: list[str]
    actions: list[Action]
    notes: tuple[Pointed, ...] = ()
    #: Whether something of it was wrong, so that it stops.
    doubt: bool = False
    #: Whether an action of it was left out: some step has to stop for that.
    wrong: bool = False
    #: Whether it was in the answer.
    given: bool = True
    #: The kinds that were given a step of their own for its picture.
    shown: set[str] = field(default_factory=set)


class _GivenUpError(Exception):
    """The answer cannot be mended."""


def mended(building: Building, given: Assembly) -> Guide | None:
    """The guide with what is sound of ``given``; none where no step of it is of use."""
    names, told, _ = building.brings(given.steps)
    steps = [
        _Part(
            names[at],
            [one for one, when in told.items() if when == at],
            list(step.actions),
            step.notes,
        )  # fmt: skip
        for at, step in enumerate(given.steps)
    ]
    mend = _Mend(building, given, steps)
    try:
        return mend.guide()
    except _GivenUpError:
        return None


def _without_empty(steps: Sequence[_Part]) -> list[_Part]:
    """``steps`` without those that say nothing.

    One whose only action was wrong said something, and it did not hold. So the step before it
    stops in its place, or the one after it where it was the first, and has its notes.
    """
    kept: list[_Part] = []
    begun = _Part([], [], [])
    for one in steps:
        if one.brings or one.told or one.actions:
            one.doubt, one.notes = one.doubt or begun.wrong, begun.notes + one.notes
            begun = _Part([], [], [])
            kept.append(one)
            continue
        into = kept[-1] if kept else begun
        into.wrong, into.notes = into.wrong or one.wrong, into.notes + one.notes
        into.doubt = into.doubt or one.wrong
    return kept


@dataclass
class _Mend:
    building: Building
    given: Assembly
    steps: list[_Part]

    def __post_init__(self) -> None:
        resolved = self.building.resolved
        self.kind = {one.id: one.part for one in resolved.instances}
        brought = {name for one in self.steps for name in one.brings}
        fasteners = {name for one in self.building.held.joints for name in one.fasteners}
        missed = [one for one in self.kind if one not in brought | fasteners | self.building.later]
        if missed:
            self.steps.append(_Part(missed, [], [], doubt=True, given=False))
        if self.given.front is not None and self.building.front_faults(self.given.front):
            self.given = self.given.model_copy(update={"front": None})

    def guide(self) -> Guide | None:
        """The steps once nothing more is wrong with them.

        Raises:
            _GivenUpError: something of them cannot be mended.
        """
        building = self.building
        for _ in range(_MOST_MENDS):
            self.steps = _without_empty(self.steps)
            ordered = self.ordered()
            doubt = {at for at, one in enumerate(self.steps) if one.doubt}
            try:
                _, _, faults, never = building.steps(ordered, doubt=doubt)
                wrong = [one for one in faults if one.action is not None]
                if self.without(wrong) or self.later(building.order_faults(ordered)):
                    continue
                final, steps, faults, _ = building.steps(ordered, itself=never, doubt=doubt)
            except StepTooLongError as exc:
                self.split(exc.at)
                continue
            if faults:
                raise _GivenUpError
            loose = touching(building.built(final, steps), building.resolved.solids)
            if loose:
                self.floating(loose)
                continue
            guide, why = building.pictured(final, steps)
            if not why:
                return guide if self.of_use() else None
            self.hidden(why)
        raise _GivenUpError

    def ordered(self) -> Ordered:
        """The steps as an answer whose parts are known."""
        steps = tuple(
            Step.model_construct(
                brings=tuple(one.brings), actions=tuple(one.actions), notes=one.notes
            )
            for one in self.steps
        )
        told = {name: at for at, one in enumerate(self.steps) for name in one.told}
        given = self.given.model_copy(update={"steps": steps})
        return Ordered(given, [list(one.brings) for one in self.steps], told)

    def of_use(self) -> bool:
        """Whether a step of the answer brings a part, and something of what it says holds."""
        return any(
            one.given and one.brings and (not one.doubt or one.actions) for one in self.steps
        )

    def without(self, faults: Sequence[Fault]) -> bool:
        """Leave out the faulty actions; whether there were any."""
        for one in sorted(faults, key=lambda one: one.action or 0, reverse=True):
            step = self.steps[one.at]
            if one.action is not None and one.action < len(step.actions):
                del step.actions[one.action]
                step.doubt = step.wrong = True
        return bool(faults)

    def later(self, faults: Sequence[Fault]) -> bool:
        """Bring each part that comes too early in the step it can come in; whether any did."""
        # Where each goes is a number of the steps as they are now, so none is added on the way.
        moves = [(one.part, self.steps[one.at], one.to) for one in faults if one.part is not None]
        end = _Part([], [], [], doubt=True, given=False)
        into = [end if to is None else self.steps[to] for _, _, to in moves]
        for (name, step, _), to in zip(moves, into, strict=True):
            self.move(name, step, to)
        if end.brings or end.told:
            self.steps.append(end)
        return bool(moves)

    def move(self, name: str, step: _Part, to: _Part) -> None:
        """Bring ``name`` in another step. What was done with it is said in neither."""
        for held, other in ((step.brings, to.brings), (step.told, to.told)):
            if name in held:
                held.remove(name)
                other.append(name)
        # The step it leaves is as sound as before, but for what it says of that part.
        said = [one for one in step.actions if {name, self.kind.get(name)} & {one.part, *one.to}]
        gone = [one for one in said if not self.about(one, step)]
        step.actions = [one for one in step.actions if one not in gone]
        step.doubt = step.doubt or bool(gone)
        to.doubt = True
        if not (step.brings or step.told or step.actions):
            # What it said was of that part, and so are its notes: the stop is where the part is.
            to.notes, step.notes = step.notes + to.notes, ()
            to.wrong, step.wrong = to.wrong or step.wrong, False

    def about(self, action: Action, step: _Part) -> bool:
        """Whether a step still brings what an action of it is done with."""
        return any(action.part in (one, self.kind[one]) for one in step.brings)

    def floating(self, why: Sequence[str]) -> None:
        """Bring what nothing holds one step later, or after them all."""
        ids = {f"step_{at + 1}": at for at in range(len(self.steps))}
        found: list[Fault] = []
        for one in why:
            floats, apart = _FLOATS.match(one), _APART.fullmatch(one)
            if floats is not None:
                at = ids[floats[2]]
                to = at + 1 if at + 1 < len(self.steps) else None
                found.append(Fault(at, one, part=floats[1], to=to))
            elif apart is not None:
                for name in re.findall(r"'([^']+)'", apart[1]):
                    at = next(n for n, step in enumerate(self.steps) if name in step.brings)
                    found.append(Fault(at, one, part=name))
        # Alone after them all, and still touched by nothing: there is no step for it.
        if not found or all(self.steps[one.at].brings == [one.part] and one.to is None
                            for one in found):  # fmt: skip
            raise _GivenUpError
        self.later(found)

    def split(self, at: int, first: Collection[str] = ()) -> None:
        """Make two steps of one: ``first``, or the first half of its parts, and then the rest."""
        step = self.steps[at]
        kinds = list(dict.fromkeys(self.kind[one] for one in step.brings))
        if len(kinds) < 2 and not (step.told and step.brings):  # noqa: PLR2004
            raise _GivenUpError
        one_half = set(first or kinds[: max(1, len(kinds) // 2)])
        before = _Part([one for one in step.brings if self.kind[one] in one_half], [], [])
        after = _Part([one for one in step.brings if one not in before.brings], step.told, [])
        later = {name for one in after.brings for name in (one, self.kind[one])}
        for one in step.actions:
            half = after if later & {one.part, *one.to} or after.actions else before
            half.actions.append(one)
        before.notes = step.notes
        for half in (before, after):
            half.doubt, half.given, half.shown = step.doubt, step.given, step.shown | one_half
            half.wrong = step.wrong
        self.steps[at : at + 1] = [before, after]

    def hidden(self, why: Sequence[str]) -> None:
        """Give what another part of its step hides a step of its own, before the others."""
        found = [had for one in why if (had := _HIDDEN.match(one)) is not None]
        for had in found:
            at = int(had[2].removeprefix("step_")) - 1
            if had[1] in {self.kind[one] for one in self.steps[at].brings} - self.steps[at].shown:
                self.split(at, [had[1]])
                return
        raise _GivenUpError
