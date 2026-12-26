"""The parts of the guide an AI answers for: the form of each answer, and the rules it is held to.

Three are asked for. *Places* says where in the run's files each part's place is recorded, and
never a number (:mod:`.references`). *Assembly* puts the placed parts into steps, and picks what
to do with them from a closed list (:mod:`.actions`). *Texts* says what the robot is, in listed
words (:mod:`physgate.build.guide.words`), and which figures of the run to show
(:mod:`.quantities`). No sentence of an AI tells the reader to do anything: every such sentence is
the program's own.

Each answer is judged here. A refused answer goes back with every reason that was found, so one
try can mend them all. Where no answer's actions hold and its order does, the actions that hold
stand, and the rest of the step says only which parts to put where. Nothing here draws or places:
:mod:`.finish` does that with an answer that holds.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any

from pydantic import BaseModel, ValidationError

from physgate.build.guide import power
from physgate.build.guide.check import AT_FRONT, TOUCH_MM, Checked, check, touching
from physgate.build.guide.cutting import cuts
from physgate.build.guide.hazards import OF_A_BATTERY, dangers
from physgate.build.guide.power import BY_CODE
from physgate.build.guide.said import is_power, short_name, the
from physgate.build.guide.schema import (
    DRAWN_SIZES,
    MOST_UNSHOWN,
    Angle,
    AssemblyStep,
    Camera,
    Fact,
    FromRun,
    Front,
    Guide,
    Line,
    Move,
    OpenPoint,
    Setting,
    Text,
    Unshown,
)
from physgate.build.guide.solids import Vec, touches
from physgate.build.guide.source import is_battery, stop_first
from physgate.build.guide.stops import (
    BATTERY_IN,
    bare_fuses,
    drawing_of,
    is_question,
    is_strap,
    is_washer,
    on_wires,
)
from physgate.build.guide.warnings import gives_power, warned
from physgate.build.guide.words import unlisted
from physgate.build.guide.writer import fixed, tables
from physgate.build.guide.writer.actions import (
    Action,
    ActionError,
    Bench,
    Making,
    alike,
    in_words,
    size_of,
    together,
    told,
)
from physgate.build.guide.writer.catalogue import shown
from physgate.build.guide.writer.draft import AFTER, Draft
from physgate.build.guide.writer.facts import Collected, _Held
from physgate.build.guide.writer.finish import finished, on_the_way
from physgate.build.guide.writer.joints import Held, Joint, held_together, thread_of
from physgate.build.guide.writer.mending import mended
from physgate.build.guide.writer.meshes import middle_of
from physgate.build.guide.writer.notes import NotThereError, Pointed, pointer
from physgate.build.guide.writer.places import WHICH_WAY, Resolved, resolve, side_of, stands_on
from physgate.build.guide.writer.prompts import shown_for
from physgate.build.guide.writer.quantities import (
    FIGURES,
    SETTINGS,
    Known,
    Quantity,
    Reading,
    ReadingError,
    quantity,
)
from physgate.build.guide.writer.references import Bought, Described, References
from physgate.build.guide.writer.rings import asked_of, in_turn, on_shafts, without
from physgate.build.guide.writer.spaces import length, position
from physgate.build.guide.writer.steps import Assembly, Fault, Ordered, Step, StepTooLongError
from physgate.build.guide.writer.tables import forward_of
from physgate.build.guide.writer.views import camera_of, moves_in
from physgate.build.guide.writer.work import Sources, Work

#: The most reasons sent back at once.
MOST_REASONS = 40
#: The most figures a guide lists.
MOST_FIGURES = 12
#: And the most open points a guide lists.
MOST_POINTS = 100
_NO_NAME = ("title", "description", "$id", "$comment")
NO_SHA256 = "0" * 64


class About(_Held):
    """What the design is: all that is asked for where it has a danger to life."""

    title: Line
    summary: Text


class Texts(About):
    """What the design is, and its figures, each by the place the run states it at."""

    #: The figures of the finished build the page lists.
    figures: tuple[Reading, ...] = ()
    #: The settings of the printer, for a design with printed parts.
    print_settings: tuple[Reading, ...] = ()


def _plain(schema: dict[str, Any]) -> dict[str, Any]:
    """``schema`` without the one keyword of pydantic's that JSON Schema does not know.

    The binary refuses a whole call for it. It only repeats what the ``oneOf`` beside it says, for
    each form in there has its own constant. Names of fields are not keywords, and stay.
    """
    kept: dict[str, Any] = {}
    for word, held in schema.items():
        if word == "discriminator":
            continue
        if word in ("properties", "$defs"):
            kept[word] = {name: _plain(one) for name, one in held.items()}
        elif isinstance(held, dict):
            kept[word] = _plain(held)
        elif word in ("oneOf", "anyOf", "allOf", "prefixItems"):
            kept[word] = [_plain(one) for one in held]
        else:
            kept[word] = held
    return kept


def schema_of(model: type[BaseModel]) -> str:
    """The JSON schema of an answer, unnamed at its root."""
    schema = {k: v for k, v in _plain(model.model_json_schema()).items() if k not in _NO_NAME}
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
    #: The entries of the last answer that are no part of the guide, and why, for the record.
    left_out: tuple[str, ...] = ()
    _said: frozenset[str] = field(default_factory=frozenset)

    def _not_chosen(self, given: References) -> set[str]:
        """The part numbers that are an alternative of another, by the record or by the places.

        A record may offer two makers' nuts and count both. Where the design places the one, the
        other with the same count is what it did not take.
        """
        placed = {
            one.part for one in given.bought if one.at is not None and isinstance(one.part, str)
        }
        facts = self.collected.shopping
        taken = {
            (offer.node, one.count.value)
            for one in facts
            if one.part_number in placed and one.count is not None
            for offer in one.offers
        }
        return {
            one.part_number
            for one in facts
            if one.part_number not in placed
            and (
                one.standing == "other"
                or (one.standing == "counted" and one.count is not None
                    and any((offer.node, one.count.value) in taken for offer in one.offers))
            )
        }  # fmt: skip

    def _without_idle(self, given: References) -> References:
        """``given`` without the entries that are nothing to place and nothing to get.

        A sleeve round a screw is read from its joint's row, and there is no picture of one: drawn
        as a washer it would be told of as a washer. An alternative that the design places nowhere
        is what it did not choose.
        """
        other = self._not_chosen(given)
        kept: list[Bought] = []
        left: list[str] = []
        for one in given.bought:
            if _no_part(one) is not None:
                left.append(f"{one.id}: {_no_part(one)}")
            elif _is_fit(one):
                left.append(f"{one.id}: the program reads it from the row of its joint")
            elif one.at is None and isinstance(one.part, str) and one.part in other:
                left.append(
                    f"{one.id}: {one.part} is an alternative that the design places nowhere"
                )
            else:
                kept.append(one)
        self.left_out = tuple(left)
        gone = {one.id for one in given.bought} - {one.id for one in kept}
        held = {part: by for part, by in given.held_by.items() if not {part, by} & gone}
        return given.model_copy(update={"bought": tuple(kept), "held_by": held}) if left else given

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the references are sent back; empty where they hold.

        A part the run itself has in two places, or where nothing holds it, is no fault of the
        reader's. So reasons that a second answer brings again word for word are the run's own,
        and are left to stand in the guide as they are.
        """
        given, why = read(References, answer)
        if given is None:
            return why
        whole, given = given, self._without_idle(given)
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
        other = self._not_chosen(given)
        reasons += [
            f"the answer has no word of {one.part_number}: say where the run places it, or list "
            "it without a place"
            for one in self.collected.shopping
            if one.part_number not in said | other
            and not one.material_of
            and shown(one, self.work).supply is None
        ]
        if not found.instances and self.collected.placed:
            reasons.append("no part has a place, and the run has a table of places")
        reasons = list(dict.fromkeys(reasons))
        # A name that nothing has is the reader's own slip, however often it comes.
        slips = _unknown(whole, self.collected)
        if slips:
            self._said = frozenset(reasons)
            return tuple((*slips, *reasons)[:MOST_REASONS])
        again, self._said = frozenset(reasons) <= self._said, frozenset(reasons)
        return () if again else tuple(reasons[:MOST_REASONS])


def _is_fit(one: Bought) -> bool:
    """Whether an entry is a sleeve or the like, which the program reads from its joint's row."""
    return isinstance(one.part, Described) and tables.FIT.search(one.part.name or "") is not None


def _no_part(one: Bought) -> str | None:
    """Why an entry that the answer describes is no part that a reader could take in the hand."""
    if not isinstance(one.part, Described) or not one.part.name:
        return None
    name = one.part.name
    if tables.only_wires(name):
        return (
            "wires, leads and headers are no part: the program tells of every wire by the wiring "
            "list. Leave the entry out, in held_by too: a small part that its wires alone hold "
            "needs no holder"
        )
    things = tables.in_one(name)
    if len(things) > 1:
        return (
            f"its name stands for several things ({', '.join(things)}): give each an entry of its "
            "own, and each its own place or none"
        )
    return None


def _unknown(given: References, collected: Collected) -> list[str]:
    """The names in ``given`` that nothing has: what they stand for would be lost without a word."""
    found: list[str] = []
    for one in given.bought:
        if not isinstance(one.part, Described) or _is_fit(one):
            continue
        if (why := _no_part(one)) is not None:
            found.append(f"{one.id}: {why}")
            continue
        takes = DRAWN_SIZES.get(one.part.drawing, ())
        odd = [name for name in one.part.sizes if name not in takes]
        if odd:
            none = " and no size ".join(odd)
            has = f"its sizes are {', '.join(takes)}" if takes else "it takes none"
            found.append(f"{one.id}: the drawing {one.part.drawing} has no size {none}: {has}")
    if given.weighed is not None and given.weighed not in given.centres:
        found.append(f"weighed: there is no list {given.weighed} among your centres")
    placed = {one.id: one.at is not None for one in given.bought}
    made = {one.name for one in collected.made}
    for part, by in given.held_by.items():
        if part not in placed and part not in made:
            found.append(
                f"held_by: there is no part {part}: name it by its `id` in `bought`, or by the "
                "name of a piece made for this design"
            )
        if by not in placed and by not in made:
            found.append(f"held_by: there is no part {by} to hold {part}: name an `id` of `bought`")
        elif placed.get(by):
            found.append(
                f"held_by: {by} has a place of its own: what it holds has to touch it there, and "
                "is not named here"
            )
    return found


def _files(given: References) -> set[str]:
    return {one.file for one in (*given.poses, *given.centres.values())}


# -- assembly ------------------------------------------------------------------------------------


#: That a tape has glue of its own, and what says that it has none.
_STICKS = re.compile(
    r"\bself[- ]adhesive\b|\badhesive[- ]backed\b|\bdouble[- ]sided\b"
    r"|\b(?:tape|film|foam|pad|strip)s?,? with (?:an? )?(?:[a-z]+ ){0,2}adhesive\b"
    r"|\badhesive (?:tape|film|foam|pad|strip)s?\b",
    re.IGNORECASE,
)
_NO_STICK = re.compile(
    r"\b(?:no|not|without)\b[^.;,]*\badhesive\b|\bnon[- ]?adhesive\b|\badhesive[- ]free\b",
    re.IGNORECASE,
)


def sticks_by_itself(said: str) -> bool:
    """Whether ``said``, what a design records of a tape, gives it glue of its own.

    That something is a tape says nothing of it: tape of PTFE is sold with glue and without.
    """
    return _STICKS.search(said) is not None and _NO_STICK.search(said) is None


_SET_SCREW = re.compile(r"(?<!no )(?<!without )\bset[- ]?screw", re.IGNORECASE)


@dataclass
class _Noted:
    """Where the design's documents say more of one step, by the lines its answer points at."""

    unshown: list[Unshown] = field(default_factory=list)
    #: What the guide says itself of the dangers that those lines speak of.
    dangers: dict[str, None] = field(default_factory=dict)


@dataclass
class Building:
    """The judge of the steps: the guide they make, once it passes the guide's own checker."""

    draft: Draft
    resolved: Resolved
    sources: Sources
    guide: Guide | None = None
    #: What the design's shapes leave open of the last answer's actions, for the record.
    #: Why the answer's front is left out, where the shapes cannot settle it.
    _no_front: tuple[str, ...] = ()
    left_out: tuple[str, ...] = ()
    _asked: dict[tuple[str, str, str], bool | None] = field(default_factory=dict)
    _rounds: dict[tuple[str, str], tuple[tuple[float, float], ...]] = field(default_factory=dict)
    #: The step in which what each part is first built into was begun.
    _first_in: Mapping[str, int] = field(default_factory=dict)
    #: The answers that were in their form and did not hold, each with how much was wrong.
    _tries: list[tuple[int, Assembly]] = field(default_factory=list)

    @cached_property
    def pointable(self) -> frozenset[str]:
        """The run's files that the reader of the steps was shown, whose lines it may point at."""
        return shown_for("assembly", self.sources)

    def _notes(self, steps: Sequence[Step]) -> tuple[list[_Noted], list[str]]:
        """Where the lines are that each step points at; and which are not there.

        One that is not there costs the step nothing, and no try.
        """
        found: list[_Noted] = []
        left: list[str] = []
        for at, step in enumerate(steps):
            ours = _Noted()
            found.append(ours)
            for n, one in enumerate(step.notes):
                try:
                    there = pointer(self.sources, one, self.pointable)
                except NotThereError as exc:
                    left.append(f"step {at + 1}, note {n + 1}: {exc}")
                    continue
                if there not in ours.unshown and len(ours.unshown) < MOST_UNSHOWN:
                    ours.unshown.append(there)
                said = " ".join(self.sources.lines(one.file)[one.first - 1 : one.last])
                ours.dangers.update(dict.fromkeys(dangers(said)))
        return found, left

    @cached_property
    def _never_there(self) -> dict[str, re.Pattern[str]]:
        """What the design's joints count on and no list has, each with the word for it."""
        them = {one.lacks for one in self.held.joints if one.lacks is not None}
        return {one: re.compile(rf"\b{re.escape(one)}s?\b", re.IGNORECASE) for one in sorted(them)}

    def _for_nothing(self, notes: Iterable[Pointed]) -> list[str]:
        """The parts nobody can get that ``notes`` describe work for: a hole, or a cut."""
        said = " ".join(
            " ".join(self.sources.lines(one.file)[one.first - 1 : one.last])
            for one in notes
            if one.file in self.pointable
        )
        return [
            name for name, word in self._never_there.items() if cuts(said) and word.search(said)
        ]

    def _where_it_is_done(
        self, steps: Sequence[Step], missed: Mapping[str, int]
    ) -> tuple[Step, ...]:
        """The steps, with each note on work for a part nobody can get where that part is missed.

        ``missed`` are the numbers of the first steps that fasten something with such a part. Of
        any other note nothing says which step it is about, so it stays where the answer has it.
        """
        found = [list(step.notes) for step in steps]
        for at, step in enumerate(steps):
            for one in step.notes:
                to = min((missed.get(name, 0) - 1 for name in self._for_nothing([one])), default=-1)
                if to > at and len(found[to]) < MOST_UNSHOWN and one not in found[to]:
                    found[at].remove(one)
                    found[to].append(one)
        return tuple(
            step.model_copy(update={"notes": tuple(held)})
            for step, held in zip(steps, found, strict=True)
        )

    @cached_property
    def _clamped(self) -> dict[str, bool]:
        """The placed parts that only a set screw of their own holds on a shaft.

        Each with whether the design says that it has one. What a joint's screw goes into is held
        by that one, as a collar in the hub of a wheel is.
        """
        by_joint = [one for one in self._held.joints if one.form == "set"]
        parts = {one.id: one for one in self.draft.guide.parts}
        says = {
            given.part
            for item in self.draft.guide.shopping
            if _SET_SCREW.search(item.name)
            for given in item.gives
        }
        says |= {one for one, words in self.draft.said.items() if _SET_SCREW.search(words)}
        found: dict[str, bool] = {}
        for one in self.resolved.instances:
            drawn = parts[one.part].drawn
            if parts[one.part].role == "fastener" or drawn is None:
                continue
            if fixed.HELD_BY_SET_SCREW.fullmatch(drawn.name) is None:
                continue
            if not any(one.id in j.holds or self._touch(one.id, j.screw) for j in by_joint):
                found[one.id] = one.part in says
        return found

    def _asked_first(self, ordered: Ordered, told_at: Mapping[str, int]) -> dict[str, int]:
        """The steps that ask for the parts without a place that others are held by.

        What such a part holds cannot be put on before anybody knows where it goes. So its
        question ends the step before the first that needs it.
        """
        part_of = {one.id: one.part for one in self.resolved.instances}
        found = dict(told_at)
        for at, names in enumerate(ordered.brings):
            for name in names:
                by = self.resolved.held_by.get(part_of[name])
                if by is not None and by in told_at:
                    found[by] = min(found[by], max(at - 1, 0))
        needed = set(self.resolved.held_by.values())
        return {
            name: min(at, max(told_at[name] - 1, 0)) if name in needed else at
            for name, at in found.items()
        }

    @cached_property
    def _held(self) -> Held:
        return held_together(self.resolved, self.sources, self.boards)

    @cached_property
    def held(self) -> Held:
        """How the design holds its parts together, but for what holds its battery."""
        late = {one.screw for one in self._last_joints}
        return replace(
            self._held, joints=tuple(one for one in self._held.joints if one.screw not in late)
        )

    @cached_property
    def _batteries(self) -> frozenset[str]:
        them = {one.id for one in self.draft.guide.parts if is_battery(one)}
        return frozenset(one.id for one in self.resolved.instances if one.part in them)

    @cached_property
    def _last_joints(self) -> tuple[Joint, ...]:
        return tuple(one for one in self._held.joints if self._batteries & set(one.holds))

    @cached_property
    def later(self) -> frozenset[str]:
        """The placed parts that go in after the wiring: the battery, its strap and its screws.

        Nobody wires or solders beside a battery, so no step of the assembly brings one.
        """
        parts = {one.id: one for one in self.draft.guide.parts}
        straps = {
            one.id
            for one in self.resolved.instances
            if one.id in self.resolved.solids
            and is_strap(parts[one.part])
            and any(self._touch(one.id, battery) for battery in self._batteries)
        }
        screws = {name for joint in self._last_joints for name in joint.fasteners}
        return self._batteries | straps | screws

    @cached_property
    def unasked(self) -> frozenset[str]:
        """The placed pieces that no answer brings: the fasteners of a joint, and what is later."""
        return self.later | {name for joint in self.held.joints for name in joint.fasteners}

    @cached_property
    def _told_by_joint(self) -> frozenset[str]:
        """The fasteners without a place that are told of with the joints that take them."""
        return frozenset(self.held.small) | self.held.by_joint

    @cached_property
    def unsaid(self) -> frozenset[str]:
        """The parts without a place that no answer has to name: the program speaks of them."""
        parts = {one.id: one for one in self.draft.guide.parts}
        left = [parts[one.part] for one in self.draft.guide.unplaced]
        return self._told_by_joint | {
            one.id for one in left if is_washer(one) or is_battery(one) or is_strap(one)
        }

    def _touch(self, one: str, other: str) -> bool:
        return touches(self.resolved.solids[one], self.resolved.solids[other], TOUCH_MM)

    def _without_later(self, given: Assembly) -> Assembly:
        """The answer without what no step brings: a step that was about nothing else goes too."""
        here = {one.part for one in self.resolved.instances if one.id not in self.later}
        them = self.later | {one.part for one in self.resolved.instances} - here
        steps: list[Step] = []
        notes: tuple[Pointed, ...] = ()
        for step in given.steps:
            brings = tuple(one for one in step.brings if one not in them)
            actions: list[Action] = []
            for one in step.actions:
                to = tuple(name for name in one.to if name not in them)
                if one.part not in them and (to or not one.to):
                    actions.append(one.model_copy(update={"to": to}))
            if brings or actions or not step.brings:
                kept = {"brings": brings, "actions": tuple(actions), "notes": notes + step.notes}
                steps.append(step.model_copy(update=kept))
                notes = ()
            else:
                # What it points at is of use all the same: the next step says it, or the last.
                notes += step.notes
        if steps and notes:
            steps[-1] = steps[-1].model_copy(update={"notes": steps[-1].notes + notes})
        return given.model_copy(update={"steps": tuple(steps)}) if steps else given

    def _by_piece(self, given: Assembly) -> Assembly:
        """The answer with its front named by the piece, where it names a part of one piece."""
        front = given.front
        self._no_front = ()
        if front is None:
            return given
        if front.at not in self.resolved.solids:
            them = [one.id for one in self.resolved.instances if one.part == front.at]
            if len(them) != 1:
                return given
            front = front.model_copy(update={"at": them[0]})
        if not self.front_faults(front) and abs(self._forward_of(front)) < AT_FRONT:
            # The shapes cannot settle it: the guide says no front, and the record says why.
            self._no_front = (
                f"front: {front.at} lies too near the middle to show which side is {front.forward}",
            )
            front = None
        return given.model_copy(update={"front": front})

    def _forward_of(self, front: Front) -> float:
        """How far its piece lies to the side the build faces: 1 at its edge, 0 in the middle."""
        solids = self.resolved.solids
        axis, sign = "xy".index(front.forward[1]), 1 if front.forward[0] == "+" else -1
        low = min(one.bounds[0][axis] for one in solids.values())
        high = max(one.bounds[1][axis] for one in solids.values())
        at = middle_of(solids[front.at].bounds)[axis]
        return (at - (low + high) / 2) * sign / ((high - low) / 2)

    def last_of_all(self, guide: Guide) -> fixed.Last | None:
        """How the battery goes into the finished build of ``guide``; none where it has no place."""
        if not self._batteries:
            return None
        solids = self.resolved.solids
        kinds = {one.id: one.part for one in self.resolved.instances}
        parts = {one.id: one for one in guide.parts}
        there = {name: solid for name, solid in solids.items() if name not in self.later}
        them, allowed = sorted(self._batteries), on_the_way(self.resolved)
        coming, shut = moves_in(them, there, solids, kinds, allowed)
        camera, seen = camera_of(BATTERY_IN, coming, solids, kinds)
        over = {
            name
            for name in there
            if parts[kinds[name]].role != "fastener"
            and any(self._covers(name, one) for one in shut)
        }
        # Only what the battery goes in without is worth undoing.
        bare = {name: solid for name, solid in there.items() if name not in over}
        if moves_in(them, bare, solids, kinds, allowed)[1]:
            over = set()
        at = {
            kinds[name]: n + 1
            for n, step in enumerate(guide.assembly)
            for move in step.arrivals
            for name in move.instances
            if name in over
        }
        bench = Bench(
            parts, solids, {name: kinds[name] for name in self.later},
            {name: kinds[name] for name in there}, self._held,
        )  # fmt: skip
        return fixed.Last(
            batteries=tuple(sorted(self._batteries)),
            straps=tuple(sorted({kinds[one] for one in self.later if is_strap(parts[kinds[one]])})),
            shut=bool(shut),
            over=tuple(sorted(at.items(), key=lambda one: (one[1], one[0]))),
            did=tuple(in_words(alike(self._last_joints, bench), bench)),
            seen_from=(camera.azimuth, camera.elevation)
            if seen and camera.elevation.value > 0
            else None,
        )

    @cached_property
    def forward(self) -> str | None:
        """The way the design's own frame faces, where its files state one: "x forward"."""
        return forward_of(self.sources)

    @cached_property
    def washers(self) -> str | None:
        """What is said first of washers that no picture shows, where the build has some."""
        parts = {one.id: one for one in self.draft.guide.parts}
        left = [parts[one.part] for one in self.draft.guide.unplaced]
        them = [one.id for one in left if one.role == "fastener" and is_washer(one)]
        if not them:
            return None
        told = self.held.both_ends and all(
            one in self.held.small and self.held.small[one][1] == 2  # noqa: PLR2004
            for one in them
        )
        return fixed.WASHERS if told else fixed.WASHERS_UNSAID

    @cached_property
    def _tapes(self) -> dict[str, bool]:
        """The tapes that no table sticks on, each with whether the design records glue on it."""
        said: dict[str, str] = {}
        for item in self.draft.guide.shopping:
            for given in item.gives:
                said[given.part] = f"{said.get(given.part, '')} {item.name}."
        for part, words in self.draft.said.items():
            said[part] = f"{said.get(part, '')} {words}"
        return {
            one.id: sticks_by_itself(f"{one.name}. {said.get(one.id, '')}")
            for one in self.draft.guide.parts
            if one.drawn is not None
            and one.drawn.name == "foam_tape"
            and one.id not in self.held.glue
        }

    @cached_property
    def bare(self) -> frozenset[str]:
        """The loose fuses that nothing in the design's lists holds."""
        return bare_fuses(self.draft.guide.parts)

    @cached_property
    def hung(self) -> frozenset[str]:
        """The small parts that their wires alone may hold."""
        return on_wires(self.draft.guide)

    @cached_property
    def _sizes(self) -> dict[str, float]:
        """How much room each placed part takes."""
        return {name: size_of(solid) for name, solid in self.resolved.solids.items()}

    @cached_property
    def boards(self) -> frozenset[str]:
        """The parts the wiring joins."""
        return frozenset(
            side
            for one in self.draft.guide.wiring
            for side in (one.left_part, one.right_part)
            if side is not None
        )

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
        # What fastens a joint comes with it, in whatever step that is made.
        with_joint = self.unasked
        by_code = {part_of[name] for name in with_joint} | self._told_by_joint
        part_of = {name: part for name, part in part_of.items() if name not in with_joint}
        for at, step in enumerate(steps):
            names: list[str] = []
            for one in step.brings:
                here = [one] if one in part_of else []
                here = here or [n for n, part in part_of.items() if part == one and n not in alone]
                if not here and one in with_joint | by_code:
                    continue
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
        self.left_out = ()
        given, why = read(Assembly, answer)
        if given is None:
            return why
        given = self._by_piece(self._without_later(given))
        brings, told, reasons = self.brings(given.steps)
        ordered = Ordered(given, brings, told)
        self._first_in = {}
        try:
            ordered, steps, faults, _ = self.steps(ordered)
        except StepTooLongError as exc:
            reasons += [*self.out_of_order(ordered), *self.front_faults(given.front), str(exc)]
            self._tries.append((len(reasons), given))
            return tuple(reasons[-MOST_REASONS:])
        # Asked of the parts as the answer brings them: no screw stands on anything.
        reasons += self.out_of_order(Ordered(given, brings, told))
        reasons += self.front_faults(given.front)
        reasons += [one.why for one in faults]
        if reasons:
            # What stands on what is told too, so that one try can mend it with the rest.
            reasons += self._floating(self.built(ordered, steps))
            self._tries.append((len(reasons), given))
            return tuple(dict.fromkeys(reasons))[:MOST_REASONS]
        guide, why = self.pictured(ordered, steps)
        if why:
            self._tries.append((len(why), given))
            return why
        self.guide = guide
        return ()

    def plain(self) -> Guide | None:
        """The guide with what is sound of the best answer, or of the next best (:mod:`.mending`).

        The best is the one with the least that is wrong, and of two alike the later one.
        """
        for _, given in sorted(reversed(self._tries), key=lambda one: one[0]):
            guide = mended(self, given)
            if guide is not None:
                return guide
        return None

    def pictured(
        self, ordered: Ordered, steps: Sequence[AssemblyStep]
    ) -> tuple[Guide, tuple[str, ...]]:
        """The guide with these steps and their pictures, and why it does not pass."""
        guide = self.built(ordered, steps)
        # What stands on what is quick to ask; the pictures of the steps are not.
        reasons = self._floating(guide)
        if reasons:
            return guide, tuple(reasons[:MOST_REASONS])
        guide, _ = finished(guide, self.resolved, ordered.brings)
        # The words and checks of the wiring are the program's own, and are written after these.
        whole = warned(power.with_wiring(guide))
        return guide, passes(whole, self.draft.files).reasons[:MOST_REASONS]

    def _floating(self, guide: Guide) -> list[str]:
        """What touches nothing when it is put on, and what it does touch in the finished build."""
        said: list[str] = []
        for why in touching(guide, self.resolved.solids):
            name = why.partition(" floats: nothing there")[0]
            meets = [
                one for one in self.resolved.solids
                if name != why and one != name and one not in self.unasked
                and self._touch(name, one)
            ]  # fmt: skip
            hint = f". It touches {', '.join(meets[:4])}: bring it with that or after it"
            said.append(why + (hint if meets else ""))
        return said

    def front_faults(self, front: Front | None) -> list[str]:
        """Why the front does not hold: its part must lie on the side the build is said to face."""
        if front is None:
            return []
        solids = self.resolved.solids
        if front.at not in solids:
            return [f"the front is at {front.at}: name one piece with a place, by its own id"]
        if self.forward is not None and front.forward != self.forward:
            return [f"the design's own files say that {self.forward} is forward"]
        if self._forward_of(front) > -AT_FRONT:
            return []
        return [
            f"{front.at} lies to the other side of the build than {front.forward}: name a piece on "
            "that side, or leave `front` out"
        ]

    def out_of_order(self, ordered: Ordered) -> list[str]:
        """What comes before something it stands on or hangs from, in words."""
        return [one.why for one in self.order_faults(ordered)]

    def order_faults(self, ordered: Ordered) -> list[Fault]:
        """What comes before something it stands on or hangs from."""
        when = {name: at for at, names in enumerate(ordered.brings) for name in names}
        solids = self.resolved.solids
        small = {one.id for one in self.draft.guide.parts if one.role == "fastener"}
        part_of = {one.id: one.part for one in self.resolved.instances}
        found: list[Fault] = []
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
                # What is put together beside the build stands on it only once it is put there.
                and self._first_in.get(one, 0) == self._first_in.get(name, 0)
            ]
            # The very first part lies on the table alone, so what it stands on comes before it.
            # A later one may be held by its side, or have one of several supports to come.
            if under and (name == first or all(when[one] > at for one in under)):
                why = f"which stands on {', '.join(under[:3])}: bring that first"
                to = min(when[one] for one in under)
                if to == at:
                    # The first part of all, and what it stands on comes in the same step.
                    order = ordered.brings[at]
                    why += f" (list it before {name})" if under[0] in order else ""
                found.append(Fault(at, f"step {at + 1} brings {name}, {why}", part=name, to=to))
        found += self._power_before_last(ordered, when)
        for name, at in when.items():
            by = self.resolved.held_by.get(part_of[name])
            # What rests on something else too, as the first plate does, waits for nothing.
            beside = [one for one, then in when.items() if then <= at and one != name]
            rests = name == first or any(self._touch(name, one) for one in beside)
            if by is not None and not rests and ordered.told.get(by, len(ordered.brings)) > at:
                why = (
                    f"step {at + 1} brings {name}, which {by} holds: name {by} in the brings of "
                    "that step or of one before it"
                )
                found.append(Fault(at, why, part=name, to=ordered.told.get(by)))
        return found

    def _power_before_last(self, ordered: Ordered, when: Mapping[str, int]) -> list[Fault]:
        """What comes with a source of power or after it: only what covers or holds it may.

        Someone who turns metal keys beside a battery can join its ends, and a board that is set
        down beside it can too.
        """
        parts = {one.id: one for one in self.draft.guide.parts}
        part_of = {one.id: one.part for one in self.resolved.instances}
        sources = {name for name in when if gives_power(parts[part_of[name]])}
        first: dict[str, int] = {name: when[name] for name in sources}
        first |= {
            one: at for one, at in ordered.told.items() if one in parts and gives_power(parts[one])
        }
        found: list[Fault] = []
        for source, at in first.items():
            late = [
                name
                for name, then in when.items()
                if then >= at
                and name not in sources
                and (
                    part_of[name] in self.boards
                    or is_power(parts[part_of[name]])
                    or source not in sources
                    or not self._keeps(name, source)
                )
            ]
            if late:
                why = (
                    f"step {at + 1} brings {source}, a source of power, and {', '.join(late[:3])} "
                    "come with it or after it: bring it last, in a step of its own"
                )
                found.append(Fault(at, why, part=source))
        return found

    def _keeps(self, name: str, source: str) -> bool:
        """Whether a part lies against a source of power, or over it, as a strap or a lid does."""
        return self._touch(name, source) or self._covers(name, source)

    def _covers(self, name: str, under: str) -> bool:
        """Whether a part lies over another."""
        (low, high), (start, top) = (self.resolved.solids[one].bounds for one in (name, under))
        over = all(low[i] < top[i] and high[i] > start[i] for i in (0, 1))
        return over and low[2] >= top[2] - TOUCH_MM

    def steps(
        self, ordered: Ordered, itself: Collection[str] = (), doubt: Collection[int] = ()
    ) -> tuple[Ordered, tuple[AssemblyStep, ...], list[Fault], list[str]]:
        """The steps as the page has them, and why an action of the answer is not among them.

        First the order, with what each step fastens brought by it; last the screws of the joints
        that no step makes. ``itself`` are screws whose joints the program makes unasked, and
        ``doubt`` the steps that stop because something of them did not hold.

        Raises:
            StepTooLongError: a step says more than its card has room for.
        """
        parts = {one.id: one for one in self.draft.guide.parts}
        part_of = {one.id: one.part for one in self.resolved.instances}
        told_at = {one: at for one, at in ordered.told.items() if one not in self._told_by_joint}
        told_at = self._asked_first(ordered, self._never_named(ordered, told_at) | told_at)
        end, lists = self._before_power(ordered), self.held.listed
        when: dict[str, int] = {}
        # What lies apart on the table, the build and what is put together beside it, and the step
        # in which the first of what each part belongs to was laid down.
        bodies: list[dict[str, str]] = []
        began: dict[str, int] = {}
        first_in: dict[str, int] = {}
        made: set[str] = set()
        strung: dict[str, set[str]] = {}
        subjects: list[str | None] = []
        done: list[AssemblyStep] = []
        refused: list[Fault] = []
        brings: list[list[str]] = []
        ready: dict[str, int] = {}
        missed: dict[str, int] = {}
        # First of all, for a step that does too much ends this early, and no note is lost by it.
        _, open_ = self._notes(ordered.given.steps)
        self.left_out = (*self._no_front, *open_)[:MOST_REASONS]
        for at, step in enumerate(ordered.given.steps):
            coming = {name: part_of[name] for name in self._onto_first(ordered, at)}
            site, apart = self._site(step, coming, bodies)
            start = min((began[name] for name in site), default=at)
            bench = Bench(
                parts, self.resolved.solids, coming, site, self.held, made, self._asked,
                beside=[one for one in bodies if one is not site], apart=apart, strung=strung,
                rounds=self._rounds, allowed=on_the_way(self.resolved),
            )  # fmt: skip
            hold: list[Action | Making] = []
            before = len(refused)
            named = {name for one in step.actions for name in (one.part, *one.to)}

            def make(
                joints: Sequence[Joint],
                bench: Bench = bench,
                hold: list[Action | Making] = hold,
                made: set[str] = made,
            ) -> None:
                hold += alike(joints, bench)
                made |= {one.screw for one in joints}

            for n, action in enumerate(step.actions):
                try:
                    said = told(action, bench)
                    if action.do == "fasten":
                        make(bench.joints_of(action))
                        continue
                    ours = bench.ones(action.part)
                    if any(bench.fastened(ours, bench.ones(name)) for name in action.to):
                        msg = f"{action.part} is fastened there before it is put in its place"
                        raise ActionError(msg)  # noqa: TRY301
                    hold += together(action, said, bench, named)
                except ActionError as exc:
                    bench.undo(action)
                    why = f"step {at + 1}, action {n + 1}: {exc}"
                    refused.append(Fault(at, why, action=n))
            # What holds a part of the power is in no answer's hands.
            make(
                [
                    one
                    for one in bench.ready()
                    if one.screw in itself or any(is_power(parts[part_of[h]]) for h in one.holds)
                ]
            )
            for one in bench.ready():
                ready.setdefault(one.screw, at)
            on = on_shafts(bench, hold)
            late = {ring.row: ring for ring in on if ring.late is not None}
            for ring in late.values():
                early, by = ring.late or ("", "")
                why = (
                    f"step {at + 1}: {early} sits on {ring.shaft} behind {by}, which is on it "
                    f"already: bring both in one step, or {by} in a later one than {early}"
                )
                refused.append(Fault(at, why))
            on = asked_of(late, on)
            did, sides = in_turn(in_words(without(hold, on, bench), bench), on, bench)
            open_ += [f"step {at + 1}: {one.open}" for one in did if one.open is not None]
            labels = {
                joint.label for one in hold if isinstance(one, Making) for joint in one.joints
            }
            told_at.update(
                {one: at for one, (label, _) in self.held.small.items() if label in labels}
            )
            fasteners = [
                name
                for one in hold
                if isinstance(one, Making)
                for joint in one.joints
                for name in joint.fasteners
            ]
            coming = {**coming, **{name: part_of[name] for name in fasteners}}
            left = [
                parts[one]
                for one, n in told_at.items()
                if n == at and one not in self._told_by_joint
            ]
            for part in (*coming.values(), *(one for one, n in told_at.items() if n == at)):
                when.setdefault(part, at)
            words = fixed.step_words(
                parts,
                coming,
                did,
                left,
                self.held,
                self.hung,
                self._sizes,
                self._clamped,
                self.bare,
                self._tapes,
            )
            joining = fixed.on_the_table(self.draft.guide, coming)
            text = [*joining, *words.text]
            unnamed = self.held.unnamed if at == end else ()
            text += [*sides, *fixed.of_unnamed(unnamed)]
            threads = {
                one.thread
                for one in (*unnamed, *(j for kind in coming.values() for j in lists.get(kind, ())))
            }
            for name in self.held.by_joint:
                if thread_of(parts[name]) in threads:
                    told_at.setdefault(name, at)
            if at in doubt:
                text.insert(0, fixed.DOUBT)
            remarks = list(words.remarks)
            for name in dict.fromkeys(one.lacks for one in did if one.lacks is not None):
                count = sum(one.lacks_count for one in did if one.lacks == name)
                keeps = name in self.held.keeps
                torque = [
                    one.lacks_torque
                    for one in did
                    if one.lacks == name and one.lacks_torque is not None
                ]
                text.append(
                    fixed.lacking(name, missed.get(name), keeps=keeps, count=count, torque=torque)
                )
                if name not in missed:
                    remarks.append(fixed.LOOK_AT_EACH.format(name=name))
                missed.setdefault(name, at + 1)
            moved, start = self._moved(bench, began, start)
            for since in {began[name] for name in moved}:
                now = done[since]
                puts = fixed.PUT_ON_LATER.format(at=at + 1)
                done[since] = now.model_copy(update={"remarks": (puts, *now.remarks)})
            first_in.update(dict.fromkeys(coming, start))
            began.update(dict.fromkeys((*site, *coming), start))
            if at == 0 and self.washers is not None:
                remarks.insert(0, self.washers)
            front = ordered.given.front
            if front is not None and front.at in coming and front.forward == self.forward:
                named_so = the([(parts[coming[front.at]], None)])
                text.append(fixed.FRONT.format(part=named_so))
            text = fixed.questions_first(text)
            try:
                fixed.within(text)
            except fixed.TooMuchError as exc:
                raise StepTooLongError(at, str(exc)) from exc
            done.append(
                AssemblyStep(
                    source=AFTER if step.actions and len(refused) == before else BY_CODE,
                    id=f"step_{at + 1}",
                    title=words.title,
                    text=tuple(text),
                    remarks=tuple(remarks),
                    tools=(*fixed.for_the_joints(self.draft.guide, joining), *words.tools),
                    right_when=words.right_when,
                    arrivals=(Move(instances=tuple(coming), start=position((0, 0, 1))),)
                    if coming
                    else (),
                    moves=(Move(instances=moved, start=position((0, 0, 1))),) if moved else (),
                    aside=tuple(name for body in bench.beside for name in body),
                    camera=_ANY_CAMERA,
                    stops=any(map(is_question, text)),
                )
            )
            subjects.append(words.subject)
            bodies = [one for one in ({**site, **coming}, *bench.beside) if one]
            brings.append(list(coming))
        never = [one for one in self.held.joints if one.screw not in made]
        for one in never:
            holds = " and ".join(one.holds)
            at = ready.get(one.screw, len(brings) - 1) + 1
            why = (
                f"no step fastens {holds}, which {one.screw} holds together: add a fasten to step "
                f"{at} or to a later one"
            )
            refused.append(Fault(at - 1, why))
        for body in bodies:
            name = next(iter(body))
            at = began[name]
            if at != min(began.values()):
                why = (
                    f"step {at + 1} lays {name} on the table beside the build, and no later step "
                    "puts it onto the rest: add an action that does"
                )
                acts = ordered.given.steps[at].actions
                laid = next(n for n, one in enumerate(acts) if one.do == "lay_down")
                refused.append(Fault(at, why, action=laid))
        apart_told = self._told_apart(done, subjects, ordered.given.front)
        done = self._more_of(done, apart_told, brings)
        self._first_in = first_in
        self.left_out = (*self._no_front, *open_)[:MOST_REASONS]
        # What a note is about is known once each step has said what it fastens.
        moved_to = self._where_it_is_done(ordered.given.steps, missed)
        notes, _ = self._notes(moved_to)
        # A step with no battery in it has nothing to say of piercing one.
        live = {at for one, at in told_at.items() if is_battery(parts[one])}
        live |= {
            at for at, names in enumerate(brings) for n in names if is_battery(parts[part_of[n]])
        }
        done = [
            step.model_copy(
                update={
                    **self._asked_of_notes(at, step, given),
                    "unshown": tuple(said.unshown),
                    "warning": " ".join(
                        one for one in said.dangers if at in live or one not in OF_A_BATTERY
                    )
                    or None,
                }
            )
            for at, (step, given, said) in enumerate(zip(done, moved_to, notes, strict=True))
        ]  # fmt: skip
        ordered = replace(ordered, brings=brings, told=told_at)
        return ordered, self.linked(done, when), refused, [one.screw for one in never]

    def _asked_of_notes(self, at: int, step: AssemblyStep, given: Step) -> dict[str, Any]:
        """The lines of ``step`` with what its notes leave to be asked, and that it then stops."""
        asks = [fixed.not_for(name) for name in self._for_nothing(given.notes)]
        text = fixed.questions_first((*step.text, *asks))
        try:
            fixed.within(text)
        except fixed.TooMuchError as exc:
            raise StepTooLongError(at, str(exc)) from exc
        return {"text": tuple(text), "stops": step.stops or bool(asks)}

    def _more_of(
        self,
        plain: Sequence[AssemblyStep],
        steps: Sequence[AssemblyStep],
        brings: Sequence[Sequence[str]],
    ) -> list[AssemblyStep]:
        """The steps, each with a word on parts that a step before it has brought others of.

        ``plain`` are the steps before their titles told two alike apart: such a title says it.
        """
        parts = {one.id: one for one in self.draft.guide.parts}
        kind = {one.id: one.part for one in self.resolved.instances}
        seen: dict[str, list[int]] = {}
        found: list[AssemblyStep] = []
        for at, (was, step, names) in enumerate(zip(plain, steps, brings, strict=True), start=1):
            ours = Counter(
                kind[one] for one in names if one in kind and parts[kind[one]].role != "fastener"
            )
            again = [(parts[one], n) for one, n in ours.items() if short_name(parts[one]) in seen]
            if again and was.title == step.title:
                before = sorted({n for one, _ in again for n in seen[short_name(one)]})
                more = fixed.others_again(again, before)
                step = step.model_copy(update={"remarks": (*step.remarks, more)[:20]})  # noqa: PLW2901
            for one in ours:
                seen.setdefault(short_name(parts[one]), []).append(at)
            found.append(step)
        return found

    def _told_apart(
        self, steps: Sequence[AssemblyStep], subjects: Sequence[str | None], front: Front | None
    ) -> list[AssemblyStep]:
        """The steps with no two titles alike: the left one and the right one, or first and second.

        Left and right are of the build seen from behind, so only where its front is known.
        """
        found = list(steps)
        same: dict[str, list[int]] = {}
        for at, step in enumerate(steps):
            same.setdefault(step.title, []).append(at)
        solids = self.resolved.solids
        low = [min(one.bounds[0][i] for one in solids.values()) for i in range(3)] if solids else []
        high = [max(one.bounds[1][i] for one in solids.values()) for i in range(3)] if low else []
        if front is not None and front.at not in solids:
            front = None
        parts = {one.id: one for one in self.draft.guide.parts}
        part_of = {one.id: one.part for one in self.resolved.instances}
        for title, them in same.items():
            if len(them) == 1:
                continue
            names = [subjects[at] for at in them]
            sides = [
                side_of(solids[one].bounds, (_vec(low), _vec(high)), front.forward)
                if one is not None and front is not None
                else "middle"
                for one in names
            ]
            by_side = sorted(sides) == ["left", "right"]
            for n, (at, one) in enumerate(zip(them, names, strict=True)):
                which = sides[n] if by_side else fixed.nth(n)
                called = None if one is None else the([(parts[part_of[one]], 1)])
                if called is None or called not in title:
                    new = f"{title}, the {which} time"
                else:
                    new = title.replace(called, f"the {which} {called.removeprefix('the ')}", 1)
                update: dict[str, Any] = {"title": new}
                if by_side and front is not None:
                    seen = fixed.sides_said(the([(parts[part_of[front.at]], 1)]))
                    if self._called_otherwise(steps[at], which):
                        other = "right" if which == "left" else "left"
                        seen = f"{seen} {fixed.OTHER_SIDE.format(side=other)}"
                    update["remarks"] = (seen, *steps[at].remarks)
                found[at] = steps[at].model_copy(update=update)
        return found

    def _called_otherwise(self, step: AssemblyStep, side: str) -> bool:
        """Whether the design's own list calls a part of ``step`` by the other side's name."""
        part_of = {one.id: one.part for one in self.resolved.instances}
        kinds = {part_of[name] for move in step.arrivals for name in move.instances}
        words = {
            word
            for kind in kinds
            if kind in self.resolved.rows
            for word in re.findall(r"[a-z]+", self.resolved.rows[kind][1].lower())
        }
        return ({"left", "right"} - {side}).pop() in words and side not in words

    def _site(
        self, step: Step, coming: Mapping[str, str], bodies: Sequence[dict[str, str]]
    ) -> tuple[dict[str, str], frozenset[str]]:
        """What ``step`` works on, of what lies on the table; and the parts that begin a new one."""
        if not bodies:
            return {}, frozenset()

        def of(name: str) -> dict[str, str] | None:
            if any(name in one for one in coming.items()):
                return None
            return next((body for body in bodies if any(name in one for one in body.items())), None)

        named = [body for one in step.actions for name in (*one.to, one.part) if (body := of(name))]
        laid = frozenset(
            name
            for one in step.actions
            for name, kind in coming.items()
            if one.do == "lay_down" and one.part in (name, kind)
        )
        if named:
            # What is laid down to be built on, and put onto the rest in the same step.
            put = {
                one.part for one in step.actions if one.do != "lay_down" and any(map(of, one.to))
            }
            both = {name for name in laid if put & {name, coming[name]}}
            return named[0], frozenset(both)
        if laid:
            return {}, laid
        # With no word of it, a step goes on with what its parts touch, and first with the build.
        return next(
            (body for body in bodies if any(self._touch(a, b) for a in coming for b in body)),
            bodies[0],
        ), frozenset()

    def _moved(
        self, bench: Bench, began: Mapping[str, int], start: int
    ) -> tuple[tuple[str, ...], int]:
        """What of an earlier step moves in this one, and where what it is now part of began.

        Of two things that are put together, the one that was begun first is the build.
        """
        joined = [name for names in bench.joins.values() for name in names]
        if not joined:
            return (), start
        first = min(start, *(began[name] for name in joined))
        ours = [name for name in bench.there if name not in joined]
        return tuple(name for name in (*ours, *joined) if began[name] != first), first

    def _onto_first(self, ordered: Ordered, at: int) -> list[str]:
        """The parts step ``at`` brings, each after those that its actions put it onto or into."""
        names = list(ordered.brings[at])
        part_of = {one.id: one.part for one in self.resolved.instances}

        def ones(name: str) -> set[str]:
            return {one for one in names if name in (one, part_of[one])}

        onto: dict[str, set[str]] = {}
        for action in ordered.given.steps[at].actions:
            if action.do == "fasten":
                continue
            for one in ones(action.part):
                for name in action.to:
                    onto.setdefault(one, set()).update(ones(name) - {one})
        found: list[str] = []
        while names:
            # Two that each go onto the other keep the order they were given in.
            one = next((one for one in names if not onto.get(one, set()) & set(names)), names[0])
            names.remove(one)
            found.append(one)
        return found

    def settled(self) -> set[str]:
        """The placed parts whose way round the text of their step says, though no list does."""
        kinds = {one.id: one.part for one in self.resolved.instances}
        set_in = {joint.screw for joint in self.held.joints if joint.form == "set"}
        return {
            one.id
            for one in self.draft.guide.instances
            if one.unsure == WHICH_WAY
            and (one.id in set_in or kinds[one.id] in self.held.inside & set(self.held.glue))
        }

    def _before_power(self, ordered: Ordered) -> int:
        """The last step before the first that brings what gives power, or the last of all."""
        parts = {one.id: one for one in self.draft.guide.parts}
        part_of = {one.id: one.part for one in self.resolved.instances}
        live = [
            at
            for at, names in enumerate(ordered.brings)
            if any(gives_power(parts[part_of[name]]) for name in names)
        ]
        return max(0, min(live, default=len(ordered.brings)) - 1)

    def _never_named(self, ordered: Ordered, told: Mapping[str, int]) -> dict[str, int]:
        """The step of each part without a place that the answer names in none.

        A question that no step asks is one that nobody answers. It is asked in the last step
        before the power goes in, and a fuse belongs where its holder is told of.
        """
        parts = {one.id: one for one in self.draft.guide.parts}
        last, before = len(ordered.brings) - 1, self._before_power(ordered)
        holder = next(
            (at for one, at in told.items() if drawing_of(parts[one]) == "fuse_holder"), before
        )
        found: dict[str, int] = {}
        for one in self.draft.guide.unplaced:
            part = parts[one.part]
            if one.part in told or one.part in self._told_by_joint or is_washer(part):
                continue
            loose = drawing_of(part) == "cartridge_fuse"
            found[one.part] = holder if loose else last if gives_power(part) else before
        return found

    def linked(
        self, steps: Sequence[AssemblyStep], there: Mapping[str, int]
    ) -> tuple[AssemblyStep, ...]:
        """The steps with the way on to the wiring, once every part it joins is there.

        A step that stops has no way on.
        """
        if not self.draft.guide.wiring:
            return tuple(steps)
        at = max((there[one] for one in self.boards if one in there), default=len(steps) - 1)
        return tuple(
            one.model_copy(update={"link": "wire"}) if n == at and not one.stops else one
            for n, one in enumerate(steps)
        )

    def built(self, ordered: Ordered, steps: Sequence[AssemblyStep]) -> Guide:
        """The draft with these steps, their pictures still to be found."""
        unplaced = tuple(
            one.model_copy(update={"step": steps[ordered.told[one.part]].id})
            if one.part in ordered.told
            else one
            for one in self.draft.guide.unplaced
        )
        open_ = tuple(
            OpenPoint(title=title[:200], text=text[:1200], source=FromRun(kind="run", file=file))
            for title, text, file in self.held.open
        )
        points = stop_first((*open_, *self.draft.guide.open_points), MOST_POINTS)
        settled = self.settled()
        return self.draft.guide.model_copy(
            update={
                "instances": tuple(
                    one.model_copy(update={"unsure": None}) if one.id in settled else one
                    for one in self.draft.guide.instances
                ),
                "assembly": tuple(steps),
                "front": ordered.given.front,
                "unplaced": unplaced,
                "open_points": points,
            }
        )


def _vec(one: Sequence[float]) -> Vec:
    return one[0], one[1], one[2]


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
    return check(again, files, NO_SHA256, finished=False)


# -- the texts -----------------------------------------------------------------------------------


@dataclass
class Telling:
    """The judge of the rest of the words."""

    guide: Guide
    sources: Sources
    #: Whether the design has a voltage that can kill: nothing but what it is may then be said.
    dangerous: bool
    written: Guide | None = None
    #: The figures of the last answer that are not shown, and why.
    left_out: tuple[str, ...] = ()
    _last: Texts | About | None = None

    @property
    def form(self) -> type[About]:
        """The form of the answer that is asked for."""
        return About if self.dangerous else Texts

    def judge(self, answer: object) -> tuple[str, ...]:
        """Why the texts are sent back; empty where they hold.

        A figure that does not hold is left out, and costs no more than itself. Only where an
        answer pointed at figures and none of them holds is it asked for again.
        """
        self.left_out = ()
        given, why = read(self.form, answer)
        if given is None:
            return why
        self._last = given
        guide, reasons, left = self.told(given)
        self.left_out = tuple(left[:MOST_REASONS])
        if isinstance(given, Texts) and given.figures and not guide.facts:
            reasons += self.left_out
        if not reasons:
            self.written = guide
        return tuple(reasons[:MOST_REASONS])

    def plain(self) -> Guide | None:
        """The guide with what of the last answer passes; the rest of it is left out."""
        return None if self._last is None else self.told(self._last)[0]

    def told(self, given: About) -> tuple[Guide, list[str], list[str]]:
        """``guide`` with what of ``given`` holds: why its words do not, and why which figures."""
        changed: dict[str, Any] = {}
        why: list[str] = []
        left: list[str] = []
        for name, text in (("title", given.title), ("summary", given.summary)):
            found = unlisted(text, sentences=name == "summary")
            if found:
                why.append(f"the {name}: not allowed: {', '.join(found)}")
            else:
                changed[name] = text
        if isinstance(given, Texts):
            figures = self._read("figures", given.figures, FIGURES, left)
            if (over := len(figures) - MOST_FIGURES) > 0:
                rest = "1 is" if over == 1 else f"{over} are"
                left.append(f"figures: a guide lists {MOST_FIGURES} of them, so {rest} left out")
            changed["facts"] = tuple(
                Fact(source=FromRun(kind="run", file=one.file), label=one.label, value=one.value)
                for one in figures[:MOST_FIGURES]
            )
            settings = given.print_settings
            if settings and not self.guide.prints:
                left.append("nothing of this design is printed, so it has no print settings")
                settings = ()
            changed["print_settings"] = tuple(
                Setting(source=FromRun(kind="run", file=one.file), name=one.label, value=one.value)
                for one in self._read("print_settings", settings, SETTINGS, left)
            )
        return self.guide.model_copy(update=changed), why, left

    def _read(
        self, what: str, given: Sequence[Reading], known: Mapping[str, Known], why: list[str]
    ) -> list[Quantity]:
        """The figures an answer points at, one of each name; ``why`` says what of the rest."""
        found: dict[str, Quantity] = {}
        for at, one in enumerate(given):
            try:
                read = quantity(self.sources, one, known)
            except ReadingError as exc:
                why.append(f"{what}, number {at + 1}: {exc}")
                continue
            if found.setdefault(read.label, read) != read:
                why.append(f"{what}, number {at + 1}: an earlier one is the {one.what} already")
        return list(found.values())
