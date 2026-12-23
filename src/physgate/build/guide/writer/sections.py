"""The parts of the guide an AI writes: the form of each answer, and the rules it is held to.

Three are asked for. *Places* says where in the run's files each part's place is recorded, and
never a number (:mod:`.references`). *Assembly* orders the placed parts into steps and says what
to do with them. *Texts* says what the robot is, and what a builder should know of its solid parts.
Wires, power, the program and the tests are asked of nobody: code writes them (:mod:`.fixed`).

Each answer is judged here, and what its words may be stands in :mod:`.said`. A refused answer goes
back with every reason that was found, so one try can mend them all. Where no answer's words pass
and its order does, the steps stand in the program's own plain words. Nothing here draws or places:
:mod:`.finish` does that with an answer that holds.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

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
    Note,
    Setting,
    Text,
    Trouble,
    WrittenAfter,
    WrittenByCode,
)
from physgate.build.guide.writer.catalogue import shown
from physgate.build.guide.writer.draft import AFTER, Draft
from physgate.build.guide.writer.facts import Collected, _Held
from physgate.build.guide.writer.finish import finished
from physgate.build.guide.writer.fixed import BY_CODE, plain_step, power_parts
from physgate.build.guide.writer.places import Resolved, resolve, stands_on
from physgate.build.guide.writer.quantities import Quantity, Reading
from physgate.build.guide.writer.references import References
from physgate.build.guide.writer.said import MOST_LINE, Gate, is_power
from physgate.build.guide.writer.spaces import length, position
from physgate.build.guide.writer.work import Sources, Work

#: The most reasons sent back at once.
MOST_REASONS = 40
_NO_NAME = ("title", "description", "$id", "$comment")
NO_SHA256 = "0" * 64


#: The tools a step may name, by the words the page has for each. None is of the wiring.
TOOLS: Mapping[str, str] = {
    "cloth": "Soft cloth",
    "drill": "Drill",
    "file": "File",
    "glue": "Glue",
    "hex_keys": "Hex keys",
    "pliers": "Pliers",
    "screwdriver": "Screwdriver",
    "spanner": "Spanner",
    "tape": "Tape",
}
Tool = Literal[
    "cloth", "drill", "file", "glue", "hex_keys", "pliers", "screwdriver", "spanner", "tape"
]


class Step(_Held):
    """One step of the assembly, by the parts it brings."""

    title: Line
    #: None where the step brings only parts the program writes about.
    text: Annotated[tuple[Text, ...], Field(max_length=5)] = ()
    tools: Annotated[tuple[Tool, ...], Field(max_length=6)] = ()
    right_when: Text
    #: The parts the step brings, in the order they go on: a part's id for all of it that is
    #: left, or one placed part's own id. A part without a place may be named too: the step then
    #: tells of it.
    brings: Annotated[tuple[Id, ...], Field(max_length=200)]


class Assembly(_Held):
    """The steps, and which way the build goes where it has a front."""

    front: Front | None = None
    #: The figures of the run that the steps point at.
    facts: Annotated[tuple[Reading, ...], Field(max_length=30)] = ()
    steps: Annotated[tuple[Step, ...], Field(min_length=1, max_length=40)]


class Paragraph(_Held):
    """A short titled paragraph."""

    title: Line
    text: Text


class Fault(_Held):
    """What is seen, the likely reason, and what to do."""

    see: Text
    reason: Text
    fix: Text


class About(_Held):
    """What the design is: all that is asked for where it has a danger to life."""

    title: Line
    summary: Text


class Texts(About):
    """The rest of the guide's words."""

    facts: Annotated[tuple[Reading, ...], Field(max_length=30)] = ()
    #: Which of the facts the page lists as figures of the finished build, and as settings of the
    #: printer, by their ids.
    figures: Annotated[tuple[Id, ...], Field(max_length=12)] = ()
    print_settings: Annotated[tuple[Id, ...], Field(max_length=20)] = ()
    notes: Annotated[tuple[Paragraph, ...], Field(max_length=20)] = ()
    troubles: Annotated[tuple[Fault, ...], Field(max_length=40)] = ()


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
    #: The last answer whose order holds and whose words do not, for :meth:`plain`.
    _worded_ill: _Ordered | None = None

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
        gate = Gate(self.draft.guide, self.sources)
        gate.read(given.facts)
        steps = self.steps(ordered, gate)
        if not reasons and gate.reasons:
            self._worded_ill = ordered
        reasons += gate.reasons
        if reasons:
            return tuple(reasons[:MOST_REASONS])
        guide, why = self.held(ordered, steps)
        self.guide = guide if not why else self.guide
        return why

    def plain(self) -> Guide | None:
        """The guide of the last answer whose order holds, in the program's own plain words.

        Each step that no answer's words passed for says only which parts to put where.
        """
        if self._worded_ill is None:
            return None
        gate = Gate(self.draft.guide, self.sources)
        gate.read(self._worded_ill.given.facts)
        guide, why = self.held(self._worded_ill, self.steps(self._worded_ill, gate))
        return None if why else guide

    def held(
        self, ordered: _Ordered, steps: Sequence[AssemblyStep]
    ) -> tuple[Guide, tuple[str, ...]]:
        """The guide with these steps and their pictures, and why it does not pass."""
        guide = self.built(ordered, steps)
        # What stands on what is quick to ask; the pictures of the steps are not.
        reasons = [*touching(guide, self.resolved.solids), *self._front(ordered.given.front)]
        if reasons:
            return guide, tuple(reasons[:MOST_REASONS])
        guide, _ = finished(guide, self.resolved, ordered.brings)
        return guide, passes(guide, self.draft.files).reasons[:MOST_REASONS]

    def _front(self, front: Front | None) -> tuple[str, ...]:
        if front is None or front.at in self.resolved.solids:
            return ()
        return (f"the front is at {front.at}, which is no placed part",)

    def out_of_order(self, ordered: _Ordered) -> list[str]:
        """What comes before something it stands on or hangs from."""
        when = {name: at for at, names in enumerate(ordered.brings) for name in names}
        solids = self.resolved.solids
        small = {one.id for one in self.draft.guide.parts if one.role == "fastener"}
        part_of = {one.id: one.part for one in self.resolved.instances}
        found: list[str] = []
        for name in list(when)[:1]:
            # The first part lies alone. It may not lie on air that a later part is to fill.
            under = [
                one
                for one in when
                if one != name
                and part_of[one] not in small
                and stands_on(solids[name], solids[one])
            ]
            if under:
                found.append(
                    f"step 1 begins with {name}, which stands on {', '.join(under[:3])}: "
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

    def steps(self, ordered: _Ordered, gate: Gate) -> tuple[AssemblyStep, ...]:
        """The steps as the page has them, with the program's own words where only it may write."""
        parts = {one.id: one for one in self.draft.guide.parts}
        part_of = {one.id: one.part for one in self.resolved.instances}
        there: dict[str, int] = dict(ordered.told)
        for at, names in enumerate(ordered.brings):
            for name in names:
                there.setdefault(part_of[name], at)
        done: list[AssemblyStep] = []
        for at, step in enumerate(ordered.given.steps):
            where, before = f"step {at + 1}", len(gate.reasons)
            words = [
                gate.text(f"the text of {where}", one, there=there, at=at) for one in step.text
            ]
            title = gate.text(
                f"the title of {where}", step.title, there=there, at=at, most=MOST_LINE
            )
            right = gate.text(f"right_when of {where}", step.right_when, there=there, at=at)
            here = list(dict.fromkeys(part_of[name] for name in ordered.brings[at]))
            left = [one for one, told in ordered.told.items() if told == at and one not in here]
            own = power_parts(
                [parts[one] for one in here if is_power(parts[one])],
                [parts[one] for one in left if is_power(parts[one])],
            )
            source: WrittenAfter | WrittenByCode = AFTER
            if len(gate.reasons) > before or title is None or right is None:
                rest = [parts[one] for one in (*here, *left) if not is_power(parts[one])]
                title, text, right = plain_step(rest or [parts[one] for one in (*here, *left)])
                words, source = [text] if rest or not own else [], BY_CODE
            said = (*(one for one in words if one is not None), *own)
            if not said:
                gate.reasons.append(f"{where} has no text")
            done.append(
                AssemblyStep(
                    source=source,
                    id=f"step_{at + 1}",
                    title=title,
                    text=said or (right,),
                    tools=tuple(TOOLS[one] for one in dict.fromkeys(step.tools)),
                    right_when=right,
                    arrivals=(Move(instances=tuple(ordered.brings[at]), start=position((0, 0, 1))),)
                    if ordered.brings[at]
                    else (),
                    camera=_ANY_CAMERA,
                )
            )
        return self.linked(done, there)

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
        gate = Gate(self.guide, self.sources)
        guide = self.told(given, gate)
        if not gate.reasons:
            self.written = guide
        return tuple(gate.reasons[:MOST_REASONS])

    def plain(self) -> Guide | None:
        """The guide with what of the last answer passes; the rest of it is left out."""
        if self._last is None:
            return None
        return self.told(self._last, Gate(self.guide, self.sources))

    def told(self, given: About, gate: Gate) -> Guide:
        """``guide`` with those of the words of ``given`` that ``gate`` lets in."""
        changed: dict[str, Any] = {}
        if isinstance(given, Texts):
            gate.read(given.facts)
            changed = self._rest(given, gate)
        title = gate.line("the title", given.title)
        summary = gate.text("the summary", given.summary)
        changed["title"] = title or self.guide.title
        changed["summary"] = summary or self.guide.summary
        return self.guide.model_copy(update=changed)

    def _rest(self, given: Texts, gate: Gate) -> dict[str, Any]:
        def known(what: str, ids: Sequence[str]) -> list[Quantity]:
            for one in ids:
                if one not in gate.facts:
                    gate.reasons.append(f"{what} names the fact {one}, which does not hold")
            return [gate.facts[one] for one in dict.fromkeys(ids) if one in gate.facts]

        if given.print_settings and not self.guide.prints:
            gate.reasons.append("nothing of this design is printed, so it has no print settings")
        settings = known("print_settings", given.print_settings) if self.guide.prints else []
        notes: list[Note] = []
        for at, note in enumerate(given.notes):
            title = gate.line(f"the title of note {at + 1}", note.title)
            text = gate.text(f"note {at + 1}", note.text)
            if title is not None and text is not None:
                notes.append(Note(source=AFTER, title=title, text=text))
        troubles: list[Trouble] = []
        for at, one in enumerate(given.troubles):
            see, reason, fix = (
                gate.text(f"{what} of trouble {at + 1}", text)
                for what, text in (("see", one.see), ("reason", one.reason), ("fix", one.fix))
            )
            if see is not None and reason is not None and fix is not None:
                troubles.append(Trouble(source=AFTER, see=see, reason=reason, fix=fix))
        return {
            "facts": tuple(
                Fact(source=FromRun(kind="run", file=one.file), label=one.label, value=one.value)
                for one in known("figures", given.figures)
            ),
            "print_settings": tuple(
                Setting(source=FromRun(kind="run", file=one.file), name=one.label, value=one.value)
                for one in settings
            ),
            "notes": tuple(notes),
            "troubles": tuple(troubles),
        }
