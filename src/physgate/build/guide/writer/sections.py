"""The parts of the guide an AI answers for: the form of each answer, and the rules it is held to.

Three are asked for. *Places* says where in the run's files each part's place is recorded, and
never a number (:mod:`.references`). *Assembly* puts the placed parts into steps, and picks what
to do with them from a closed list (:mod:`.actions`). *Texts* says what the robot is, in listed
words (:mod:`.words`), and which figures of the run to show (:mod:`.quantities`). No sentence of
an AI tells the reader to do anything: every such sentence is the program's own.

Each answer is judged here. A refused answer goes back with every reason that was found, so one
try can mend them all. Where no answer's actions hold and its order does, the actions that hold
stand, and the rest of the step says only which parts to put where. Nothing here draws or places:
:mod:`.finish` does that with an answer that holds.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any

from pydantic import BaseModel, Field, ValidationError

from physgate.build.guide.check import Checked, check, touching
from physgate.build.guide.schema import (
    Angle,
    AssemblyStep,
    Camera,
    Fact,
    FromRun,
    Front,
    Guide,
    Id,
    Line,
    Move,
    Setting,
    Text,
)
from physgate.build.guide.writer import fixed
from physgate.build.guide.writer.actions import Action, ActionError, Bench, in_words, together, told
from physgate.build.guide.writer.catalogue import shown
from physgate.build.guide.writer.draft import AFTER, Draft
from physgate.build.guide.writer.facts import Collected, _Held
from physgate.build.guide.writer.finish import finished
from physgate.build.guide.writer.fixed import BY_CODE
from physgate.build.guide.writer.meshes import middle_of
from physgate.build.guide.writer.places import Resolved, resolve, stands_on
from physgate.build.guide.writer.quantities import Quantity, Reading, ReadingError, quantity
from physgate.build.guide.writer.references import References
from physgate.build.guide.writer.spaces import length, position
from physgate.build.guide.writer.words import unlisted
from physgate.build.guide.writer.work import Sources, Work

#: The most reasons sent back at once.
MOST_REASONS = 40
_NO_NAME = ("title", "description", "$id", "$comment")
NO_SHA256 = "0" * 64


class Step(_Held):
    """One step of the assembly: the parts it brings, and what to do with them, in order."""

    #: The parts the step brings, in the order they go on: a part's id for all of it that is
    #: left, or one placed part's own id. A part without a place may be named too: the step then
    #: tells of it.
    brings: Annotated[tuple[Id, ...], Field(max_length=200)]
    actions: Annotated[tuple[Action, ...], Field(max_length=8)] = ()


class Assembly(_Held):
    """The steps, and which way the build goes where it has a front."""

    front: Front | None = None
    steps: Annotated[tuple[Step, ...], Field(min_length=1, max_length=40)]


class About(_Held):
    """What the design is: all that is asked for where it has a danger to life."""

    title: Line
    summary: Text


class Texts(About):
    """What the design is, and its figures, each by the place the run states it at."""

    #: The figures of the finished build the page lists.
    figures: Annotated[tuple[Reading, ...], Field(max_length=12)] = ()
    #: The settings of the printer, for a design with printed parts.
    print_settings: Annotated[tuple[Reading, ...], Field(max_length=20)] = ()


def schema_of(model: type[BaseModel]) -> str:
    """The JSON schema of an answer, unnamed at its root."""
    schema = {k: v for k, v in model.model_json_schema().items() if k not in _NO_NAME}
    return json.dumps(schema, sort_keys=True, separators=(",", ":"))


def read[T: BaseModel](model: type[T], answer: object) -> tuple[T | None, tuple[str, ...]]:
    """``answer`` in its form, or what of it is not."""
    try:
        return model.model_validate_json(json.dumps(answer)), ()
    except ValidationError as exc:
        return None, tuple(
            f"{'.'.join(str(at) for at in one['loc']) or 'the answer'}: {one['msg']}"
            for one in exc.errors()[:MOST_REASONS]
        )
    except (TypeError, ValueError, RecursionError) as exc:
        return None, (f"the answer is no plain JSON: {exc}"[:300],)


# -- places --------------------------------------------------------------------------------------


@dataclass
class Placing:
    """The judge of the references: what they gave, and the best try so far."""

    work: Work
    collected: Collected
    best: Resolved | None = None
    _said: frozenset[str] = field(default_factory=frozenset)

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the references are sent back; empty where they hold.

        A part the run itself has in two places, or where nothing holds it, is no fault of the
        reader's. So reasons that a second answer brings again word for word are the run's own,
        and are left to stand in the guide as they are.
        """
        given, why = read(References, answer)
        if given is None:
            return why
        found = resolve(self.work, self.collected, given)
        if self.best is None or len(found.instances) >= len(self.best.instances):
            self.best = found
        reasons = [
            f"{one.part}{'' if one.instance is None else f' ({one.instance})'}: {one.why}"
            for one in found.outcomes
            if one.kind == "refused"
        ]
        reasons += [
            f"{one.about}: {one.text}"
            for one in found.gaps
            if one.kind == "unreadable" and one.about in {given.assembly, *_files(given)}
        ]
        said = {one.part for one in given.bought if isinstance(one.part, str)}
        reasons += [
            f"the answer has no word of {one.part_number}: say where the run places it, or list "
            "it without a place"
            for one in self.collected.shopping
            if one.standing != "other"
            and one.part_number not in said
            and not one.material_of
            and shown(one, self.work).supply is None
        ]
        if not found.instances and self.collected.placed:
            reasons.append("no part has a place, and the run has a table of places")
        reasons = list(dict.fromkeys(reasons))
        again, self._said = frozenset(reasons) <= self._said, frozenset(reasons)
        return () if again else tuple(reasons[:MOST_REASONS])


def _files(given: References) -> set[str]:
    return {one.file for one in (*given.poses, *given.centres.values())}


# -- assembly ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Ordered:
    """An answer whose parts are known: what each step brings, and tells of without a place."""

    given: Assembly
    brings: list[list[str]]
    told: dict[str, int]


@dataclass
class Building:
    """The judge of the steps: the guide they make, once it passes the guide's own checker."""

    draft: Draft
    resolved: Resolved
    sources: Sources
    guide: Guide | None = None
    #: The last answer whose order holds and one of whose actions does not, for :meth:`plain`.
    _acted_ill: _Ordered | None = None

    def brings(self, steps: Sequence[Step]) -> tuple[list[list[str]], dict[str, int], list[str]]:
        """The placed parts of each step, the step of each unplaced one, and what does not hold."""
        part_of = {one.id: one.part for one in self.resolved.instances}
        left_out = {one.part for one in self.draft.guide.unplaced}
        done: set[str] = set()
        told: dict[str, int] = {}
        found: list[list[str]] = []
        why: list[str] = []
        # A placed part named alone goes with its own step, whichever step names its kind.
        alone = {name for step in steps for name in step.brings if name in part_of}
        for at, step in enumerate(steps):
            names: list[str] = []
            for one in step.brings:
                here = [one] if one in part_of else []
                here = here or [n for n, part in part_of.items() if part == one and n not in alone]
                if not here and one not in left_out:
                    held = one in part_of.values()
                    what = "is brought already" if held else "is no part of the guide"
                    why.append(f"step {at + 1} brings {one}, which {what}")
                again = [n for n in here if n in done]
                if again:
                    why.append(f"step {at + 1} brings {', '.join(again)} a second time")
                names += [n for n in here if n not in done]
                done.update(here)
                if one in left_out:
                    told.setdefault(one, at)
            found.append(names)
        missed = [name for name in part_of if name not in done]
        if missed:
            why.append(f"no step brings {', '.join(missed)}")
        return found, told, why

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the steps are sent back; empty where the guide they make passes."""
        given, why = read(Assembly, answer)
        if given is None:
            return why
        brings, told, reasons = self.brings(given.steps)
        ordered = _Ordered(given, brings, told)
        reasons += self.out_of_order(ordered)
        reasons += self._front(given.front)
        steps, refused = self.steps(ordered)
        if not reasons and refused:
            self._acted_ill = ordered
        reasons += refused
        if reasons:
            return tuple(reasons[:MOST_REASONS])
        guide, why = self.held(ordered, steps)
        self.guide = guide if not why else self.guide
        return why

    def plain(self) -> Guide | None:
        """The guide of the last answer whose order holds, with those of its actions that hold."""
        if self._acted_ill is None:
            return None
        guide, why = self.held(self._acted_ill, self.steps(self._acted_ill)[0])
        return None if why else guide

    def held(
        self, ordered: _Ordered, steps: Sequence[AssemblyStep]
    ) -> tuple[Guide, tuple[str, ...]]:
        """The guide with these steps and their pictures, and why it does not pass."""
        guide = self.built(ordered, steps)
        # What stands on what is quick to ask; the pictures of the steps are not.
        reasons = touching(guide, self.resolved.solids)
        if reasons:
            return guide, tuple(reasons[:MOST_REASONS])
        guide, _ = finished(guide, self.resolved, ordered.brings)
        return guide, passes(guide, self.draft.files).reasons[:MOST_REASONS]

    def _front(self, front: Front | None) -> list[str]:
        """Why the front does not hold: its part must lie on the side the build is said to face."""
        if front is None:
            return []
        solids = self.resolved.solids
        if front.at not in solids:
            return [f"the front is at {front.at}, which is no placed part"]
        axis, sign = "xy".index(front.forward[1]), 1 if front.forward[0] == "+" else -1
        low = min(one.bounds[0][axis] for one in solids.values())
        high = max(one.bounds[1][axis] for one in solids.values())
        at = middle_of(solids[front.at].bounds)[axis]
        if (at - (low + high) / 2) * sign > 0:
            return []
        return [f"{front.at} does not lie on the {front.forward} side of the build"]

    def out_of_order(self, ordered: _Ordered) -> list[str]:
        """What comes before something it stands on or hangs from."""
        when = {name: at for at, names in enumerate(ordered.brings) for name in names}
        solids = self.resolved.solids
        small = {one.id for one in self.draft.guide.parts if one.role == "fastener"}
        part_of = {one.id: one.part for one in self.resolved.instances}
        found: list[str] = []
        first = next(iter(when), None)
        for name, at in when.items():
            if part_of[name] in small:
                continue
            under = [
                one
                for one in when
                if one != name
                and part_of[one] not in small
                and stands_on(solids[name], solids[one])
            ]
            # The very first part lies on the table alone, so what it stands on comes before it.
            # A later one may be held by its side, or have one of several supports to come.
            if under and (name == first or all(when[one] > at for one in under)):
                found.append(
                    f"step {at + 1} brings {name}, which stands on {', '.join(under[:3])}: "
                    "bring that first"
                )
        for name, at in when.items():
            by = self.resolved.held_by.get(part_of[name])
            if by is not None and ordered.told.get(by, len(ordered.brings)) > at:
                found.append(
                    f"step {at + 1} brings {name}, which {by} holds: name {by} in the brings of "
                    "that step or of one before it"
                )
        return found

    def steps(self, ordered: _Ordered) -> tuple[tuple[AssemblyStep, ...], list[str]]:
        """The steps as the page has them, and why an action of the answer is not among them."""
        parts = {one.id: one for one in self.draft.guide.parts}
        part_of = {one.id: one.part for one in self.resolved.instances}
        when: dict[str, int] = dict(ordered.told)
        there: dict[str, str] = {}
        done: list[AssemblyStep] = []
        refused: list[str] = []
        for at, step in enumerate(ordered.given.steps):
            coming = {name: part_of[name] for name in ordered.brings[at]}
            for part in coming.values():
                when.setdefault(part, at)
            bench = Bench(parts, self.resolved.solids, coming, there, self.sources)
            hold: list[Action] = []
            before = len(refused)
            named = {name for one in step.actions for name in (one.part, *one.to, *one.using)}
            for n, action in enumerate(step.actions):
                try:
                    hold += together(action, told(action, bench), bench, named)
                except ActionError as exc:
                    refused.append(f"step {at + 1}, action {n + 1}: {exc}")
            did = in_words(hold, bench)
            left = [parts[one] for one, n in ordered.told.items() if n == at]
            words = fixed.step_words(parts, coming, did, left)
            done.append(
                AssemblyStep(
                    source=AFTER if did and len(refused) == before else BY_CODE,
                    id=f"step_{at + 1}",
                    title=words.title,
                    text=words.text,
                    tools=words.tools,
                    right_when=words.right_when,
                    arrivals=(Move(instances=tuple(coming), start=position((0, 0, 1))),)
                    if coming
                    else (),
                    camera=_ANY_CAMERA,
                )
            )
            there = {**there, **coming}
        return self.linked(done, when), refused

    def linked(
        self, steps: Sequence[AssemblyStep], there: Mapping[str, int]
    ) -> tuple[AssemblyStep, ...]:
        """The steps with the way on to the wiring, once every part it joins is there."""
        if not self.draft.guide.wiring:
            return tuple(steps)
        joined = {
            side
            for one in self.draft.guide.wiring
            for side in (one.left_part, one.right_part)
            if side is not None
        }
        at = max((there[one] for one in joined if one in there), default=len(steps) - 1)
        return tuple(
            one.model_copy(update={"link": "wire"}) if n == at else one
            for n, one in enumerate(steps)
        )

    def built(self, ordered: _Ordered, steps: Sequence[AssemblyStep]) -> Guide:
        """The draft with these steps, their pictures still to be found."""
        unplaced = tuple(
            one.model_copy(update={"step": steps[ordered.told[one.part]].id})
            if one.part in ordered.told
            else one
            for one in self.draft.guide.unplaced
        )
        return self.draft.guide.model_copy(
            update={"assembly": tuple(steps), "front": ordered.given.front, "unplaced": unplaced}
        )


_ANY_CAMERA = Camera(
    target=position((0, 0, 0)),
    azimuth=Angle(value=0, unit="deg"),
    elevation=Angle(value=0, unit="deg"),
    distance=length(1000),
)


def passes(guide: Guide, files: Mapping[str, bytes]) -> Checked:
    """The checker's answer to a guide as it would be read back."""
    try:
        again = Guide.model_validate_json(guide.model_dump_json(by_alias=True))
    except ValidationError as exc:
        return Checked(
            tuple(
                f"{'.'.join(str(at) for at in one['loc'])}: {one['msg']}"
                for one in exc.errors()[:MOST_REASONS]
            ),
            (),
        )
    return check(again, files, NO_SHA256)


# -- the texts -----------------------------------------------------------------------------------


@dataclass
class Telling:
    """The judge of the rest of the words."""

    guide: Guide
    sources: Sources
    #: Whether the design has a voltage that can kill: nothing but what it is may then be said.
    dangerous: bool
    written: Guide | None = None
    _last: Texts | About | None = None

    @property
    def form(self) -> type[About]:
        """The form of the answer that is asked for."""
        return About if self.dangerous else Texts

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the texts are sent back; empty where they hold."""
        given, why = read(self.form, answer)
        if given is None:
            return why
        self._last = given
        guide, reasons = self.told(given)
        if not reasons:
            self.written = guide
        return tuple(reasons[:MOST_REASONS])

    def plain(self) -> Guide | None:
        """The guide with what of the last answer passes; the rest of it is left out."""
        return None if self._last is None else self.told(self._last)[0]

    def told(self, given: About) -> tuple[Guide, list[str]]:
        """``guide`` with what of ``given`` holds, and why the rest does not."""
        changed: dict[str, Any] = {}
        why: list[str] = []
        for name, text in (("title", given.title), ("summary", given.summary)):
            found = unlisted(text, sentences=name == "summary")
            if found:
                why.append(f"the {name}: not allowed: {', '.join(found)}")
            else:
                changed[name] = text
        if isinstance(given, Texts):
            changed["facts"] = tuple(
                Fact(source=FromRun(kind="run", file=one.file), label=one.label, value=one.value)
                for one in self._read("figures", given.figures, why)
            )
            settings = given.print_settings
            if settings and not self.guide.prints:
                why.append("nothing of this design is printed, so it has no print settings")
                settings = ()
            changed["print_settings"] = tuple(
                Setting(source=FromRun(kind="run", file=one.file), name=one.label, value=one.value)
                for one in self._read("print_settings", settings, why)
            )
        return self.guide.model_copy(update=changed), why

    def _read(self, what: str, given: Sequence[Reading], why: list[str]) -> list[Quantity]:
        """The figures an answer points at; those that are not there are said in ``why``."""
        found: list[Quantity] = []
        for at, one in enumerate(given):
            try:
                found.append(quantity(self.sources, one))
            except ReadingError as exc:
                why.append(f"{what}, number {at + 1}: {exc}")
        return list(dict.fromkeys(found))
