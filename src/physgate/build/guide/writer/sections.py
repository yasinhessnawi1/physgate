"""The parts of the guide an AI writes: the form of each answer, and the rules it is held to.

Four are asked for. *Places* says where in the run's files each part's place is recorded, and
never a number (:mod:`.references`). *Assembly* orders the placed parts into steps and says what
to do. *Wiring* says each connection in words and what to check. *Texts* is the rest: the
summary, the figures, the program, the first tests and what may go wrong.

Each answer is judged here, quick rules first, and what an answer may not say stands in
:mod:`.said`. A refused answer goes back with every reason that was found, so one try can mend
them all. Nothing here draws or places: :mod:`.finish` does that with an answer that holds.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, ValidationError

from physgate.build.guide.check import Checked, check, touching
from physgate.build.guide.schema import (
    Angle,
    AssemblyStep,
    Camera,
    DoList,
    DoStep,
    Fact,
    Figure,
    FromRun,
    Front,
    Guide,
    Id,
    Line,
    Move,
    Note,
    Setting,
    Shown,
    ShownPart,
    ShownSupply,
    Text,
    Trouble,
)
from physgate.build.guide.writer.catalogue import shown
from physgate.build.guide.writer.draft import AFTER, Draft
from physgate.build.guide.writer.facts import Collected, _Held
from physgate.build.guide.writer.finish import finished
from physgate.build.guide.writer.places import Resolved, resolve
from physgate.build.guide.writer.references import References
from physgate.build.guide.writer.said import Do, Figures, Said, Sources, figures_in, refused
from physgate.build.guide.writer.spaces import length, position
from physgate.build.guide.writer.work import Work

#: The most reasons sent back at once.
MOST_REASONS = 40
_NO_NAME = ("title", "description", "$id", "$comment")
NO_SHA256 = "0" * 64


class Step(Said):
    """One step of the assembly, by the parts it brings."""

    title: Line
    text: Annotated[tuple[Text, ...], Field(min_length=1, max_length=8)]
    tools: Annotated[tuple[Line, ...], Field(max_length=20)] = ()
    right_when: Text
    warning: Text | None = None
    link: Literal["wire", "program", "test"] | None = None
    #: The parts the step brings, in the order they go on: a part's id for all of it that is
    #: left, or one placed part's own id. A part without a place may be named too: the step then
    #: tells of it.
    brings: Annotated[tuple[Id, ...], Field(max_length=200)]


class Assembly(_Held):
    """The steps, and which way the build goes where it has a front."""

    front: Front | None = None
    steps: Annotated[tuple[Step, ...], Field(min_length=1, max_length=40)]


class WireWords(Said):
    """What to say beside one picture of the wiring."""

    step: Id
    text: Text


class Wiring(_Held):
    """The words of the wiring, and what to check before any power."""

    texts: Annotated[tuple[WireWords, ...], Field(max_length=100)]
    checks: Annotated[tuple[Do, ...], Field(min_length=1, max_length=20)]


class Things(_Held):
    """A titled list of things to do."""

    title: Line
    intro: Text | None = None
    steps: Annotated[tuple[Do, ...], Field(min_length=1, max_length=40)]


class Number(Said):
    """One figure of the finished build."""

    label: Line
    value: Figure


class Paragraph(Said):
    """A short titled paragraph."""

    title: Line
    text: Text


class Set(Said):
    """One print setting."""

    name: Line
    value: Line


class Fault(Said):
    """What is seen, the likely reason, and what to do."""

    see: Text
    reason: Text
    fix: Text


class Texts(_Held):
    """The rest of the guide's words."""

    title: Line
    summary: Text
    summary_cites: Said = Said()
    facts: Annotated[tuple[Number, ...], Field(max_length=12)] = ()
    notes: Annotated[tuple[Paragraph, ...], Field(max_length=20)] = ()
    print_settings: Annotated[tuple[Set, ...], Field(max_length=20)] = ()
    program: Annotated[tuple[Things, ...], Field(max_length=5)] = ()
    tests: Annotated[tuple[Things, ...], Field(max_length=5)] = ()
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


def known_to(guide: Guide) -> Figures:
    """The figures the guide's own facts say, which a text may repeat without a line."""
    texts = [one.name for one in guide.parts]
    texts += [one.name for one in guide.shopping]
    for net in guide.power_nets:
        texts.append(net.name if net.volts is None else f"{net.volts.value:g} V")
    for part in guide.parts:
        rating = None if part.safety is None else part.safety.rating
        if rating is not None:
            texts.append(f"{rating.value:g} {rating.unit}")
    return frozenset().union(*(figures_in(one) for one in texts))


@dataclass
class Building:
    """The judge of the steps: the guide they make, once it passes the guide's own checker."""

    draft: Draft
    resolved: Resolved
    sources: Sources
    guide: Guide | None = None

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
        known = known_to(self.draft.guide)
        brings, told, reasons = self.brings(given.steps)
        for at, step in enumerate(given.steps):
            texts = (step.title, *step.text, *step.tools, step.right_when, step.warning)
            reasons += refused(f"step {at + 1}", texts, step, self.sources, known)
        if reasons:
            return tuple(reasons[:MOST_REASONS])
        guide = self.built(given, brings, told)
        # What stands on what is quick to ask; the pictures of the steps are not.
        reasons = [
            *touching(guide, self.resolved.solids),
            *(self._front(given.front) if given.front is not None else ()),
        ]
        if reasons:
            return tuple(reasons[:MOST_REASONS])
        guide, _ = finished(guide, self.resolved, brings)
        held = passes(guide, self.draft.files)
        if not held.reasons:
            self.guide = guide
        return held.reasons[:MOST_REASONS]

    def _front(self, front: Front) -> tuple[str, ...]:
        if front.at in self.resolved.solids:
            return ()
        return (f"the front is at {front.at}, which is no placed part",)

    def built(self, given: Assembly, brings: list[list[str]], told: Mapping[str, int]) -> Guide:
        """The draft with these steps, their pictures still to be found."""
        steps = tuple(
            AssemblyStep(
                source=AFTER,
                id=f"step_{at + 1}",
                title=step.title,
                text=step.text,
                tools=step.tools,
                right_when=step.right_when,
                warning=step.warning,
                link=step.link,
                arrivals=(Move(instances=tuple(names), start=position((0, 0, 1))),)
                if names
                else (),
                camera=_ANY_CAMERA,
            )
            for at, (step, names) in enumerate(zip(given.steps, brings, strict=True))
        )
        unplaced = tuple(
            one.model_copy(update={"step": steps[told[one.part]].id}) if one.part in told else one
            for one in self.draft.guide.unplaced
        )
        return self.draft.guide.model_copy(
            update={"assembly": steps, "front": given.front, "unplaced": unplaced}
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


# -- wiring --------------------------------------------------------------------------------------


def do_steps(prefix: str, given: Sequence[Do]) -> tuple[DoStep, ...]:
    """Things to do as the guide shows them, each with its pictures."""

    def shows(one: Do) -> tuple[Shown, ...]:
        held: list[Shown] = [ShownPart(kind="part", part=p) for p in dict.fromkeys(one.parts)]
        held += [ShownSupply(kind="supply", supply=s) for s in dict.fromkeys(one.supplies)]
        return tuple(held[:4])

    return tuple(
        DoStep(
            source=AFTER,
            id=f"{prefix}_{at + 1}",
            title=one.title,
            text=one.text,
            right_when=one.right_when,
            warning=one.warning,
            shows=shows(one),
        )
        for at, one in enumerate(given)
    )


def _done_well(
    where: str, given: Sequence[Do], guide: Guide, sources: Sources, known: Figures
) -> list[str]:
    parts = {one.id for one in guide.parts}
    found: list[str] = []
    for at, one in enumerate(given):
        name = f"{where} {at + 1}"
        texts = (one.title, one.text, one.right_when, one.warning)
        found += refused(name, texts, one, sources, known)
        found += [f"{name} pictures {part}, no part of the guide" for part in one.parts
                  if part not in parts]  # fmt: skip
    return found


@dataclass
class Connecting:
    """The judge of the wiring's words."""

    guide: Guide
    sources: Sources
    written: Wiring | None = None

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the words are sent back; empty where they hold."""
        given, why = read(Wiring, answer)
        if given is None:
            return why
        known = known_to(self.guide)
        steps = Counter(one.id for one in self.guide.wiring)
        asked = Counter(one.step for one in given.texts)
        reasons = [f"the wiring has no picture {one}" for one in asked if one not in steps]
        reasons += [f"{one} is worded twice" for one, n in asked.items() if n > 1]
        reasons += [f"the picture {one} has no words" for one in steps if one not in asked]
        for one in given.texts:
            reasons += refused(f"the words of {one.step}", (one.text,), one, self.sources, known)
        reasons += _done_well("check", given.checks, self.guide, self.sources, known)
        if not reasons:
            self.written = given
        return tuple(reasons[:MOST_REASONS])


def with_wiring(guide: Guide, given: Wiring) -> Guide:
    """``guide`` with the words of its wiring."""
    words = {one.step: one.text for one in given.texts}
    return guide.model_copy(
        update={
            "wiring": tuple(
                one.model_copy(update={"text": words.get(one.id)}) for one in guide.wiring
            ),
            "wiring_checks": DoList(
                id="wiring_checks",
                title="Before any power",
                steps=do_steps("wiring_check", given.checks),
            ),
        }
    )


# -- the texts -----------------------------------------------------------------------------------


@dataclass
class Telling:
    """The judge of the rest of the words."""

    guide: Guide
    sources: Sources
    #: Whether the run has a program to put on the robot.
    programmed: bool
    dangerous: bool
    written: Texts | None = None

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the texts are sent back; empty where they hold."""
        given, why = read(Texts, answer)
        if given is None:
            return why
        known = known_to(self.guide)

        def ask(where: str, texts: Sequence[str | None], said: Said) -> list[str]:
            return refused(where, texts, said, self.sources, known)

        reasons = ask("the summary", (given.title, given.summary), given.summary_cites)
        for one in given.facts:
            texts = (one.label, f"{one.value.value:g} {one.value.unit}")
            reasons += ask(f"the figure {one.label}", texts, one)
            if not one.cites:
                reasons.append(f"the figure {one.label} cites no line")
        for note in given.notes:
            reasons += ask(f"the note {note.title}", (note.title, note.text), note)
        for setting in given.print_settings:
            reasons += ask(f"the setting {setting.name}", (setting.name, setting.value), setting)
        for fault in given.troubles:
            reasons += ask("a trouble", (fault.see, fault.reason, fault.fix), fault)
        for kind, lists in (("program", given.program), ("test", given.tests)):
            for things in lists:
                reasons += ask(f"the {kind} list {things.title}", (things.title, things.intro),
                               Said())  # fmt: skip
                where = f"the {kind} list {things.title}, step"
                reasons += _done_well(where, things.steps, self.guide, self.sources, known)
        if given.print_settings and not self.guide.prints:
            reasons.append("nothing of this design is printed, so it has no print settings")
        if self.dangerous and (given.program or given.tests):
            reasons.append("a design with a voltage that can kill has no program and no test steps")
        elif self.programmed != bool(given.program):
            reasons.append(
                "the design has a program: say how to put it on the robot"
                if self.programmed
                else "the design has no program, so there is none to put on the robot"
            )
        if not reasons:
            self.written = given
        return tuple(reasons[:MOST_REASONS])


def with_texts(guide: Guide, given: Texts, program: str | None) -> Guide:
    """``guide`` with these words; ``program`` is the file its first program step offers."""

    def lists(kind: str, held: Sequence[Things]) -> tuple[DoList, ...]:
        return tuple(
            DoList(
                id=f"{kind}_{at + 1}",
                title=one.title,
                intro=one.intro,
                steps=do_steps(f"{kind}_{at + 1}_step", one.steps),
            )
            for at, one in enumerate(held)
        )

    programs = lists("program", given.program)
    if programs and program is not None:
        first = programs[0]
        step = first.steps[0].model_copy(update={"file": program})
        first = first.model_copy(update={"steps": (step, *first.steps[1:])})
        programs = (first, *programs[1:])
    changed: dict[str, Any] = {
        "title": given.title,
        "summary": given.summary,
        "facts": tuple(
            Fact(
                source=FromRun(kind="run", file=one.cites[0].file),
                label=one.label,
                value=one.value,
            )
            for one in given.facts
        ),
        "notes": tuple(Note(source=AFTER, title=one.title, text=one.text) for one in given.notes),
        "print_settings": tuple(
            Setting(source=AFTER, name=one.name, value=one.value) for one in given.print_settings
        ),
        "program": programs,
        "tests": lists("test", given.tests),
        "troubles": tuple(
            Trouble(source=AFTER, see=one.see, reason=one.reason, fix=one.fix)
            for one in given.troubles
        ),
    }
    return guide.model_copy(update=changed)
