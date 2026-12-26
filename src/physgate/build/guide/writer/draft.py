"""The guide without an author: everything of it that code can say from a run's own records.

What the parts are and where they stand, what to get, to print and to cut, how the wires go, what
the design leaves open: all of it follows from what was collected and resolved, and no model is
asked. What is left for one is the order of the steps and the words round them.

A part that only the wiring list names is a part all the same. It is listed, it is on the
shopping list, and its warnings are asked for, so mains in a netlist ends the building steps as
surely as mains in a find record does. A part with a danger in how it is powered that the wiring
list leaves out is named as such: a list that covers two switches is not the wiring of a robot.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import cycle
from typing import Literal, get_args

from pydantic import ValidationError

from physgate.build.guide.plugs import (
    ENDINGS,
    HALVES,
    HOLDER_TITLE,
    LEAST_OHM,
    NOT_YET_BOUGHT,
    OPEN_PLUG,
    is_switch,
    joined_by,
)
from physgate.build.guide.power import NO_HOLDER_YET, ONE_CELL_V, to_look_at
from physgate.build.guide.said import (
    MADE,
    MADE_UNSAID,
    NO_RECORD,
    RECORDED,
    SHARED,
    USED,
    is_own_word,
    pin_said,
    quoted,
    short_name,
    side,
    the,
    where_said,
)
from physgate.build.guide.schema import (
    NEW_WORDING,
    BatteryPlug,
    Bytes,
    Called,
    Count,
    Drawing,
    FromLog,
    FromRun,
    Given,
    Guide,
    LineNumber,
    Listed,
    MakeItem,
    OpenPoint,
    Part,
    PowerNet,
    Price,
    PrintItem,
    Rail,
    Safety,
    SafetyCategory,
    Shop,
    ShoppingItem,
    Supply,
    Unplaced,
    Volts,
    Wire,
    WireColour,
    WiringStep,
    WrittenAfter,
)
from physgate.build.guide.source import (
    PERSON,
    PERSON_TITLE,
    gives_none,
    is_battery,
    needs_person,
    usb_named,
)
from physgate.build.guide.stops import bare_fuses, drawing_of, tells_of_power
from physgate.build.guide.warnings import GRAVEST, SOLDER_FIRST, TUBE_FIRST, dangerous
from physgate.build.guide.words import (
    in_quotes,
    is_company,
    is_label,
    number_said,
    reads_as_words,
    said_as,
    whole_quotes,
)
from physgate.build.guide.writer.battery import plug_of, points
from physgate.build.guide.writer.catalogue import Entry, entry_of, printed, shown
from physgate.build.guide.writer.facts import (
    Collected,
    Gap,
    MadePiece,
    Offer,
    ShoppingFact,
    WiredJudged,
    WiredNet,
    WiredPart,
    WiredPin,
    Wiring,
)
from physgate.build.guide.writer.fixed import HEX_KEYS, SOLDERING
from physgate.build.guide.writer.joints import named_by_joint
from physgate.build.guide.writer.names import (
    disagrees,
    is_plain,
    labelled,
    named_by,
    noun_of,
    open_name,
)
from physgate.build.guide.writer.netlist import returns, sign_of
from physgate.build.guide.writer.places import A_PART, Resolved, safety_of
from physgate.build.guide.writer.safety import head_of
from physgate.build.guide.writer.shopping import NOT_COUNTED
from physgate.build.guide.writer.work import Sources, Work

AFTER = WrittenAfter(kind="written_after_the_run_by_an_ai")
WIRED_ONLY = "Only the design's wiring list names it, and no record gives it a position."
_CURRENCIES = frozenset(get_args(Price.model_fields["unit"].annotation))
#: What takes or gives power, and is dangerous to connect by a guess.
_POWERED: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery", "motor", "supply"})
_ELECTRIC: frozenset[Drawing] = frozenset(
    {
        "arduino_micro",
        "balboa_board",
        "balboa_kit",
        "camera_module_3",
        "capacitor",
        "cartridge_fuse",
        "gearmotor_25d",
        "lever_switch",
        "lipo_2s_xt60",
        "micro_gearmotor",
        "mpu6050_board",
        "ph_header_3",
        "pigtail_fuse",
        "resistor",
        "round_cell",
        "sharp_ir_sensor",
        "slide_switch_board",
        "tb6612_carrier",
        "xt60_holes",
        "xt60_socket",
    }
)
#: The colours of the wires nothing gives a colour, in turn; black and red are kept for power.
_IN_TURN: tuple[WireColour, ...] = (
    "blue_wire", "yellow_wire", "green_wire", "white_wire", "purple_wire", "grey_wire",
)  # fmt: skip
_CELLS: frozenset[SafetyCategory] = frozenset({"battery", "lithium_battery"})
#: What hangs in the wires, so that its joints are covered.
_HANGS: frozenset[str] = frozenset(
    {"capacitor", "cartridge_fuse", "fuse_holder", "pigtail_fuse", "resistor"}
)
#: The kinds of pin that say neither that power comes from it nor that it is a signal.
_SAYS_NOTHING = frozenset({"", "free", "passive", "power_out", "unspecified"})
_POWER_GROUP: frozenset[SafetyCategory] = frozenset(
    {"battery", "fuse", "lithium_battery", "mains", "supply"}
)
#: How much of a component's own words a shopping line has when it is that component.
_SAME_WORDS = 0.75
_LEAST_WORDS = 3


@dataclass(frozen=True)
class Draft:
    """The guide without its steps and texts, and the bytes of the files it names."""

    guide: Guide
    files: Mapping[str, bytes]
    #: What the design's records call each part that is bought, by its id. For the program's own
    #: reading alone: no word of it is ever shown.
    said: Mapping[str, str] = field(default_factory=dict)


def _name_id(text: str, taken: set[str]) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:50] or "x"
    name = name if name[0].isalpha() else f"n_{name}"
    while name in taken:
        name += "_x"
    taken.add(name)
    return name


def _sentence(text: str) -> str:
    return (text[:1].upper() + text[1:]).rstrip(".") + "."


def _several(names: Sequence[str], most: int) -> str:
    """``names`` in words, ``most`` of them and the number of the rest."""
    held = list(dict.fromkeys(names))
    more = len(held) - most
    return ", ".join(held[:most]) + (f" and {more} more" if more > 0 else "")


def _words(text: str) -> set[str]:
    return {one.strip(".") for one in re.findall(r"[a-z0-9.]+", text.lower())} - {""}


def _same(component: WiredPart, fact: ShoppingFact) -> bool:
    """Whether a component the netlist gives no number is what a shopping line describes."""
    said = _words(component.value or "")
    held = _words(" ".join((fact.part_number, *(one.part for one in fact.offers))))
    return len(said) >= _LEAST_WORDS and len(said & held) >= _SAME_WORDS * len(said)


def _graver(one: SafetyCategory | None, other: SafetyCategory | None) -> bool:
    """Whether ``one`` asks for more care than ``other``; nobody's judgement asks for some."""
    if one is None:
        return other is not None and other == "none"
    return GRAVEST.index(one) < GRAVEST.index(other or "none")


class _Drafter:
    def __init__(self, work: Work, collected: Collected, resolved: Resolved) -> None:
        self.work, self.collected, self.resolved = work, collected, resolved
        self.parts: list[Part] = list(resolved.parts)
        self.unplaced = list(resolved.unplaced)
        self.taken = {one.id for one in self.parts}
        self.facts = {one.part_number: one for one in collected.shopping}
        self.wired = [one for wiring in collected.wiring for one in wiring.parts]
        self.judged = {(one.place.file, one.ref): one for one in collected.components}
        #: The guide's part that each component of the wiring is, in the order they are listed.
        self.part_of: dict[str, str] = {}
        #: Every part the wiring list has a word of.
        self.joined: set[str] = set()
        self.entries: dict[str, Entry | None] = {}
        #: The components that only their words tie to a part, and no number.
        self.by_number: set[tuple[str, str]] = set()
        self.points: list[OpenPoint] = []
        self.files: dict[str, tuple[bytes, str]] = {
            name: (data, "The part's shape, for the picture")
            for name, data in resolved.models.items()
        }
        #: Lines that power goes on and that no check can be told of, by their names.
        self.unchecked: list[str] = []
        self.join()
        self.name()
        self.plug = plug_of(collected, self.parts)
        #: The component that is the robot's own plug, where nobody knows that it is the right one.
        self.open_plug: str | None = None
        self.unsettled()
        #: What to know of a part number that stands for one of several lengths, by part.
        self.lengths: dict[str, str] = {}
        sources = Sources(work)
        for at, part in enumerate(self.parts):
            if part.id in {one.part for one in self.unplaced}:
                named = named_by_joint(part, sources)
                if named is not None:
                    self.parts[at] = part.model_copy(update={"name": named[0][:200]})
                    self.lengths[part.id] = named[1]

    def unsettled(self) -> None:
        """Call the robot's own battery plug an open question, for as long as it is one.

        A part that is named by the half the design chose reads as the one to get and to solder.
        """
        one = None if self.plug is None else self.plug.component
        plug = None if self.plug is None else self.plug.said(None if one is None else one.ref)
        if plug is None or joined_by(self.parts, plug) not in ("not_told", "same"):
            return
        self.open_plug = None if one is None else one.ref
        mine = self.part_of.get(self.open_plug or "")
        refs = [ref for ref, part in self.part_of.items() if part == mine]
        for at, part in enumerate(self.parts):
            if (part.id == mine and len(refs) == 1) or drawing_of(part) in HALVES:
                self.parts[at] = part.model_copy(update={"name": OPEN_PLUG})

    def name(self) -> None:
        """Give each part that only the run names a name a sentence can hold."""
        known = {
            one
            for one, number in self.resolved.numbers.items()
            if number in self.facts and shown(self.facts[number], self.work).entry is not None
        }
        wired: dict[str, list[WiredPart]] = defaultdict(list)
        for one in self.wired:
            if one.ref in self.part_of:
                wired[self.part_of[one.ref]].append(one)
        for at, part in enumerate(self.parts):
            if part.id.startswith("wired_"):
                continue
            said = [part.name] if part.id not in known else []
            # A wiring list may call a known part something that its record does not bear out.
            said += [one.value for one in wired[part.id] if one.value is not None]
            noun = part.name.partition(",")[0] if part.id in known else self.noun(part)
            for name in dict.fromkeys(said):
                found = open_name(noun, name, disagrees(name, part.safety))
                if found is not None:
                    source = part.source if isinstance(part.source, FromRun) else None
                    file = wired[part.id][0].place.file if wired[part.id] else None
                    where = source or FromRun(kind="run", file=file or self.file_of_any())
                    self.points.append(OpenPoint(title=found[0], text=found[1], source=where))
            # The sizes behind a described part's name are the guide's own.
            own = part.id not in self.resolved.numbers and part.role in ("bought", "fastener")
            head, _, rest = part.name.partition(", ") if own else (part.name, "", "")
            if part.id in known or is_plain(head, part.safety):
                continue
            number = self.resolved.numbers.get(part.id) or f"no. {at + 1}"
            number = f"no. {at + 1}" if reads_as_words(number) else number
            named = named_by(self.noun(part), head, number) + (f", {rest}" if rest else "")
            self.parts[at] = part.model_copy(update={"name": named[:200]})

    @staticmethod
    def noun(part: Part) -> str:
        """The guide's own word for a part."""
        return noun_of(part.name, part.safety, part.role)

    def file_of_wiring(self) -> str:
        """The file of the wiring, or any file of a run that has none."""
        wired = [one.place.file for one in self.collected.wiring]
        return wired[0] if wired else self.file_of_any()

    def file_of_any(self) -> str:
        """A file of the run, for a point that is read from no one file."""
        return next(iter(sorted(self.work.names)))

    # -- the wiring's components

    def join(self) -> None:
        """Say which part each component is, and list those nothing else does."""
        of_number: dict[str, list[str]] = defaultdict(list)
        for part, number in self.resolved.numbers.items():
            of_number[number].append(part)
        alone: dict[tuple[str, SafetyCategory | None], list[WiredPart]] = defaultdict(list)
        for one in self.wired:
            judged = self.judged[one.place.file, one.ref]
            fact = self.facts.get(judged.part_number or "")
            if fact is None:
                same = [f for f in self.facts.values() if _same(one, f)]
                fact = same[0] if len(same) == 1 else None
            else:
                self.by_number.add((one.place.file, one.ref))
            if fact is not None:
                makers = [entry_of(by, fact.part_number) for by in fact.makers]
                self.entries[one.ref] = next((e for e in makers if e is not None), None)
            parts = [] if fact is None else of_number[fact.part_number]
            if parts:
                # Where two parts have one number, nothing says which of them the wiring means:
                # the first stands for its picture only, and no cable is drawn to it.
                self.part_of[one.ref] = parts[0]
                self.joined.update(parts)
            if fact is None or _graver(judged.safety.category, fact.safety.category):
                if judged.safety.category == "none":
                    continue
                alone[one.value or one.ref, judged.safety.category].append(one)
        for (value, _), components in alone.items():
            self.alone(value, components)
        names = {one.id: one.name for one in self.parts}
        for number, parts in list(of_number.items()):
            refs = [ref for ref, part in self.part_of.items() if part in parts]
            if len(refs) > 1 and len(parts) > 1:
                text = (
                    f"The wiring calls them {_several(refs, 6)}, and the places of the design call "
                    "them something else. The guide cannot say which is which."
                )
                file = self.facts[number].offers[0].place.file
                source = FromRun(kind="run", file=file)
                title = names[parts[0]]
                self.points.append(OpenPoint(title=title, text=text, source=source))

    def alone(self, value: str, components: list[WiredPart]) -> None:
        """List a part that only the wiring names: its danger is no smaller for it."""
        refs = [one.ref for one in components]
        first = components[0]
        source = FromRun(kind="run", file=first.place.file)
        name = _name_id(f"wired_{first.ref}", self.taken)
        count = Count(value=len(components), unit="piece")
        judged = safety_of(self.judged[first.place.file, first.ref].safety)
        meets = self.by_what_it_joins(first) if refs == [value] else None
        said = self.called(value, refs, judged) if meets is None else f"{meets} ({value})"
        part = Part(
            source=source, id=name, name=said, role="bought",
            count=count, safety=judged,
        )  # fmt: skip
        found = open_name(short_name(part), value, disagrees(value, judged))
        if found is not None:
            self.points.append(OpenPoint(title=found[0], text=found[1], source=source))
        self.parts.append(part)
        self.part_of.update({ref: name for ref in refs if ref not in self.part_of})
        self.joined.add(name)
        self.unplaced.append(Unplaced(source=source, part=name, count=count, why=WIRED_ONLY))

    # -- the open points

    def marked(self, text: str) -> str:
        """``text`` with what the run calls its things in quotes, where that is made of words."""
        numbers = (one for one in self.facts if reads_as_words(one))
        return in_quotes(text, (*numbers, *(one for one in self.work.names if one in text)))

    def named(self, about: str) -> str:
        """What a gap is about, in the words the guide uses for it."""
        number = {number: part for part, number in self.resolved.numbers.items()}
        names = {one.id: one.name for one in self.parts}
        found = names.get(about) or names.get(number.get(about, ""))
        if found is None and about in self.facts:
            found = self.called_by_number(self.facts[about])
        wired = [one for one in self.wired if one.ref == about]
        if found is None and wired:
            found = self.component(wired[0])
        if found is None and re.fullmatch(r"[a-z]+\.[a-z0-9_]+", about):
            # A find record is named after what it was made for.
            mark = about.partition(".")[2]
            words = mark.replace("_", " ").capitalize()
            found = words if is_label(words) else in_quotes(mark, [mark])
        if found is None:
            # Any other name is the run's own, and may be made of words that are an order.
            found = about if about in _OWN_PHRASES or is_label(about) else in_quotes(about, [about])
        return found

    def called_by_number(self, fact: ShoppingFact) -> str:
        """A thing to get, by its own number and by what the guide calls it."""
        known = shown(fact, self.work)
        if known.entry is not None or is_plain(known.name, safety_of(fact.safety)):
            return f"{known.name} ({number_said(fact.part_number)})"
        noun = noun_of(known.name, safety_of(fact.safety), known.role)
        said = labelled(noun, known.name)
        return f"{said} ({number_said(fact.part_number)})"

    def file_of(self, gap: Gap) -> str:
        """The run's file a gap is read from."""
        if gap.places:
            return gap.places[0].file
        number = self.resolved.numbers.get(gap.about, gap.about)
        if number in self.facts:
            return self.facts[number].offers[0].place.file
        part = next((one for one in self.parts if one.id == gap.about), None)
        if part is not None and isinstance(part.source, FromRun):
            return part.source.file
        if gap.about in self.work.names:
            return gap.about
        made = [one.place.file for one in self.collected.made]
        wired = [one.place.file for one in self.collected.wiring]
        return next(iter((*made, *wired, *sorted(self.work.names))))

    def open_points(self, guide: Guide) -> tuple[OpenPoint, ...]:
        """What the design leaves open: its log's points, then each gap, alike ones together.

        ``guide`` is what is written so far: its parts, its wiring and its lines.
        """
        found = [
            OpenPoint(
                title=one.title[:200],
                text=one.text[:1200],
                source=FromLog(
                    kind="run_log",
                    line=LineNumber(
                        value=1 if one.place.line is None else one.place.line.value, unit="line"
                    ),
                ),
            )
            for one in self.collected.open_points
        ]
        placed = {one.part for one in self.resolved.instances}
        alike: dict[tuple[str, str], list[Gap]] = defaultdict(list)
        for gap in (*self.collected.gaps, *self.resolved.gaps):
            if gap.text == NOT_COUNTED:
                # The parts' own counts are known by now, and those that are not are said there.
                continue
            if gap.about in placed and gap.kind == "not_recorded":
                continue
            alike[gap.kind, gap.text].append(gap)
        for (_, text), gaps in alike.items():
            names = [self.named(one.about) for one in gaps]
            found.append(
                OpenPoint(
                    title=whole_quotes(_several(names, 3), 200),
                    text=f"{whole_quotes(self.marked(_sentence(text)), 800)} "
                    f"This is about: {whole_quotes(_several(names, 12), 380)}.",
                    source=FromRun(kind="run", file=self.file_of(gaps[0])),
                )
            )
        found += self.points
        # First of all: without a holder or the right plug the build cannot be wired.
        file = self.file_of_any()
        numbers = self.resolved.numbers
        facts = {one: self.facts[n] for one, n in numbers.items() if n in self.facts}
        first = [*self.no_holder(), *points(guide, self.plug, facts, file)]
        return tuple([*first, *found][:100])

    def no_holder(self) -> list[OpenPoint]:
        """What to get for a loose fuse, where nothing that the design lists holds one."""
        found: list[OpenPoint] = []
        bare = bare_fuses(self.parts)
        for part in self.parts:
            if part.id not in bare:
                continue
            fact = self.facts.get(self.resolved.numbers.get(part.id, ""))
            offer = None if fact is None else fact.offers[0]
            file = offer.place.file if offer is not None else self.file_of_any()
            read = part.source if isinstance(part.source, FromRun) else None
            said = (
                f" Its record speaks of a holder: read it, {_where(offer)}, and ask whether it is "
                "that one."
                if offer is not None and re.search(r"\bholders?\b", offer.part, re.IGNORECASE)
                else ""
            )
            count = "" if part.count is None else f": {part.count.value} to get"
            found.append(
                OpenPoint(
                    title=f"{HOLDER_TITLE}{count}",
                    text=f"{the([(part, None)])[:1].upper()}{the([(part, None)])[1:]} is a loose "
                    "one: it goes into a holder that has the wires, and nothing is soldered to the "
                    f"fuse itself. The design lists no holder.{said}",
                    source=read or FromRun(kind="run", file=file),
                )
            )
        return found

    # -- what to get

    def shopping(self) -> tuple[ShoppingItem, ...]:
        """One line for each thing to get, whichever parts of the build it is."""
        lines: list[ShoppingItem] = []
        ids: set[str] = set()
        gives: dict[str, list[Part]] = defaultdict(list)
        for part in self.parts:
            if part.role in ("bought", "fastener"):
                # Without a number, the same name and picture is the same thing to get.
                alike = f"\0{part.name}{part.drawn}"
                gives[self.resolved.numbers.get(part.id, alike)].append(part)
        beside: dict[str, list[ShoppingFact]] = defaultdict(list)
        for fact in self.facts.values():
            if fact.part_number not in gives and self.supply(fact) is None:
                for offer in fact.offers:
                    beside[offer.place.file].append(fact)
        for number, parts in gives.items():
            known = self.facts.get(number)
            lines.append(
                self.described(parts, ids)
                if known is None
                else self.line(known, parts, beside, ids)
            )
        for fact in self.facts.values():
            supply = self.supply(fact)
            if supply is not None:
                lines.append(self.material(fact, supply, ids))
        return (*lines, *self.tools(ids))

    def supply(self, fact: ShoppingFact) -> Supply | None:
        """What a line is a picture of where it is no part with a place."""
        # Only filament is a material of pieces to this reader: see ``shopping_of``.
        return shown(fact, self.work).supply or ("filament" if fact.material_of else None)

    def described(self, parts: list[Part], ids: set[str]) -> ShoppingItem:
        """A line for a part that no find record is about."""
        part = parts[0]
        return ShoppingItem(
            source=part.source,
            id=_name_id(f"get_{part.id}", ids),
            group=_group(part),
            name=part.name,
            why=NO_RECORD,
            note=self.not_yet(parts).strip() or None,
            gives=tuple(Given(part=one.id, count=one.count) for one in parts),
            safety=part.safety,
        )

    def line(
        self,
        fact: ShoppingFact,
        parts: list[Part],
        beside: Mapping[str, list[ShoppingFact]],
        ids: set[str],
    ) -> ShoppingItem:
        """A line for one part number, with every part of the build it is."""
        offer = fact.offers[0]
        others = [
            self.called_by_number(one)
            for file in dict.fromkeys(one.place.file for one in fact.offers)
            for one in beside.get(file, ())
        ]
        more = (
            f" Its record also offers {_several(others, 4)}, and does not say which was chosen."
            if others
            else ""
        )
        return ShoppingItem(
            source=FromRun(kind="run", file=offer.place.file),
            id=_name_id(f"get_{fact.part_number}", ids),
            group=_group(parts[0]),
            name=f"{parts[0].name} ({number_said(fact.part_number)})"[:200],
            why=USED.format(where=_where(offer)),
            note=(
                self.not_yet(parts)
                + self.lengths.get(parts[0].id, "")
                + " "
                + _when(fact)
                + more[:800]
            ).strip(),
            price=_price(fact),
            price_each=True,
            shops=_shops(fact),
            gives=tuple(Given(part=one.id, count=one.count) for one in parts),
            safety=parts[0].safety,
        )

    def not_yet(self, parts: Sequence[Part]) -> str:
        """That a plug is not to be got before somebody has said which one it is."""
        if not any(one.name == OPEN_PLUG for one in parts):
            return ""
        return f"{NOT_YET_BOUGHT} "

    def material(self, fact: ShoppingFact, supply: Supply, ids: set[str]) -> ShoppingItem:
        """A line for something the pieces are made of, or that is used up."""
        offer = fact.offers[0]
        pieces = [
            words if is_label(words := one.replace("_", " ")) else in_quotes(one, [one])
            for one in fact.material_of
        ]
        use = f". It is for: {_several(pieces, 12)}." if pieces else "."
        other = " It is one of the materials its record offers." if fact.standing == "other" else ""
        return ShoppingItem(
            source=FromRun(kind="run", file=offer.place.file),
            id=_name_id(f"get_{fact.part_number}", ids),
            group="Material",
            name=self.called_by_number(fact)[:200],
            why=RECORDED.format(where=_where(offer)) + use,
            note=_when(fact) + other,
            price=_price(fact),
            shops=_shops(fact),
            supplies=(supply,),
            safety=safety_of(fact.safety),
        )

    def tools(self, ids: set[str]) -> list[ShoppingItem]:
        """The tools the work asks for, from what the work is."""
        roles = {one.role for one in self.parts}
        kinds = {one.safety.category for one in self.parts if one.safety is not None}
        wanted: list[tuple[bool, str, str, tuple[Supply, ...]]] = [
            (
                bool(self.collected.wiring),
                "Multimeter",
                "To check that nothing is joined that should not be, before any power.",
                ("multimeter",),
            ),
            (
                bool(self.collected.wiring),
                SOLDERING,
                "The design does not record how its wires are joined, so some may be soldered.",
                ("soldering_iron", "solder"),
            ),
            (bool(self.collected.wiring), "Wire in several colours", "For the wiring.",
             ("wire_spools",)),
            ("fastener" in roles, HEX_KEYS, "For the screws.", ("hex_keys",)),
            ("printed" in roles, "3D printer", "For the printed parts.", ("printer",)),
            (
                "lithium_battery" in kinds,
                "Charger for lithium batteries, and a fire-safe bag",
                "To charge and store the battery. The charger must be made for its type and its "
                "number of cells.",
                ("battery_charger", "battery_bag"),
            ),
        ]  # fmt: skip
        return [
            ShoppingItem(
                source=AFTER, id=_name_id(f"tool_{name}", ids), group="Tools", name=name, why=why,
                lab=True, supplies=supplies, safety=Safety(category="none"),
            )
            for asked, name, why, supplies in wanted
            if asked
        ]  # fmt: skip

    # -- what to make

    def made(self) -> tuple[tuple[PrintItem, ...], tuple[MakeItem, ...]]:
        """The files to print and to cut, each the run's own bytes."""
        prints: list[PrintItem] = []
        making: list[MakeItem] = []
        pieces = {one.name: one for one in self.collected.made}
        for part in self.parts:
            piece = pieces.get(part.id)
            if piece is None or part.role not in ("printed", "made") or part.count is None:
                continue
            suffix, folder = (".stl", "print") if part.role == "printed" else (".step", "making")
            export = next((one for one in piece.exports if one.file.endswith(suffix)), None)
            if export is None:
                continue
            file = f"{folder}/{part.id}{suffix}"
            what = "to print" if part.role == "printed" else "to cut and bend it by"
            self.files[file] = self.work.read(export.file), f"{part.name}, {what}"
            source = FromRun(kind="run", file=export.file)
            if part.role == "printed":
                text = (
                    "Print it from this file, at its own size. The file has it as the design draws "
                    "it, which may not be how it lies best on the printer."
                )
                prints.append(
                    PrintItem(source=source, part=part.id, count=part.count, text=text, file=file)
                )
                continue
            making.append(
                MakeItem(
                    source=source, part=part.id, count=part.count, material=_material(piece),
                    text=_how(piece), file=file,
                )
            )  # fmt: skip
        return tuple(prints), tuple(making)

    # -- the wires

    def pin(self, pin: WiredPin, component: WiredPart) -> str:
        """What a builder finds at a pin."""
        if (contact := self.contact(pin, component)) is not None:
            return contact
        judged = self.judged[component.place.file, component.ref].safety
        if judged.plus is not None or judged.minus is not None:
            net = self.net_of(pin)
            if net in (judged.plus, judged.minus):
                return "plus leg" if net == judged.plus else "minus leg"
        name = printed(self.entries.get(component.ref), pin.pin, pin.label)
        if name == pin.pin and (component.symbol or "").startswith("Device:"):
            # A loose fuse has a cap of metal at each end, and no legs.
            loose = judged.category == "fuse" and self.drawn_as(component) != "pigtail_fuse"
            return f"{'end' if loose else 'leg'} {pin.pin}"
        return name[:200]

    def contact(self, pin: WiredPin, component: WiredPart) -> str | None:
        """A contact of the robot's own battery plug, by the mark that stands on the part.

        A design numbers the contacts, and one drawing of the same plug has plus on 1 and another
        has it on 2. So which contact it is follows from the battery's own ends on the same line.
        """
        ours = self.plug is not None and self.plug.component == component
        half = self.drawn_as(component) in HALVES or (
            ours and (component.part_number or "").upper() in ENDINGS
        )
        if not ours and not half:
            return None
        net = next(
            net
            for wiring in self.collected.wiring
            for net in wiring.nets
            if any((one.ref, one.pin) == (pin.ref, pin.pin) for one in net.pins)
        )
        ends = {self.sign(one) for one in net.pins if self.stores(one)}
        plus = ends == {"+"}
        if not plus and ends != {"-"}:
            return f"contact {pin.pin}, its mark not recorded" if half else None
        if half:
            return f"contact marked {'+' if plus else '\u2212'}"
        return f"{'plus' if plus else 'minus'} contact"

    def drawn_as(self, component: WiredPart) -> str:
        """The name of the picture that a component of the wiring has; empty where it has none."""
        part = self.part_of.get(component.ref)
        return next((drawing_of(one) for one in self.parts if one.id == part), "")

    def net_of(self, pin: WiredPin) -> str | None:
        for wiring in self.collected.wiring:
            for net in wiring.nets:
                if any((one.ref, one.pin) == (pin.ref, pin.pin) for one in net.pins):
                    return net.name
        return None

    def wiring(self) -> tuple[tuple[Rail, ...], tuple[WiringStep, ...]]:
        """Every wire of the design: the pairs first, then what shares a joint, batteries last."""
        parts = {one.ref: one for one in self.wired}
        rails: dict[str, WireColour] = {}
        wires: dict[tuple[str, str | None], list[Wire]] = defaultdict(list)
        files: dict[tuple[str, str | None], str] = {}
        turn: Iterator[WireColour] = cycle(_IN_TURN)
        for wiring in self.collected.wiring:
            for net in wiring.nets:
                if net.form == "open":
                    continue
                own = [one.colour for one in net.pins if one.colour is not None]
                usual = self.colour(net)
                shared = next(turn) if usual is None else usual
                if net.form == "wire":
                    a, b = net.pins
                    pair = (a.ref, b.ref)
                    if (b.ref, a.ref) in wires:
                        a, b, pair = b, a, (b.ref, a.ref)
                    colour = own[0] if own else shared
                    start, end = self.pin(a, parts[a.ref]), self.pin(b, parts[b.ref])
                    wires[pair].append(Wire(start=start, end=end, colour=colour))
                    files[pair] = wiring.place.file
                    continue
                name = net.name[:200]
                rails[name] = shared
                for pin in net.pins:
                    to = (pin.ref, None)
                    start = self.pin(pin, parts[pin.ref])
                    colour = pin.colour or _own_wire(start) or shared
                    wires[to].append(Wire(start=start, end=name, colour=colour))
                    files[to] = wiring.place.file
        ids: set[str] = set()
        steps: list[tuple[int, WiringStep]] = []
        bare = bare_fuses(self.parts)
        for (left, right), held in wires.items():
            live = [
                self.judged[parts[ref].place.file, ref].safety.category
                in ("battery", "lithium_battery", "supply")
                for ref in (left, right)
                if ref is not None
            ]
            waits = not any(live) and any(
                self.part_of.get(ref or "") in bare for ref in (left, right)
            )
            where = SHARED if right is None else self.component(parts[right])
            title = f"{self.component(parts[left])} to {where}"
            steps.append(
                (
                    2 if any(live) else 0 if right is not None else 1,
                    WiringStep(
                        source=FromRun(kind="run", file=files[left, right]),
                        id=_name_id(f"wire_{left}_{right or 'joints'}", ids),
                        title=title[:200],
                        left=self.component(parts[left]),
                        right=where[:1].upper() + where[1:],
                        left_part=self.part_of.get(left),
                        right_part=None if right is None else self.part_of.get(right),
                        wires=tuple(held[:100]),
                        text=NO_HOLDER_YET if waits else None,
                        stops=any(live) or waits,
                    ),
                )
            )
        steps.sort(key=lambda one: one[0])
        return tuple(Rail(name=n, colour=c) for n, c in rails.items()), tuple(s for _, s in steps)

    def safety(self, one: WiredPart) -> Safety | None:
        """What a component of the wiring was judged to be."""
        return safety_of(self.judged[one.place.file, one.ref].safety)

    @staticmethod
    def called(value: str, refs: Sequence[str], safety: Safety | None) -> str:
        """A component by its value in the wiring list: a label, where that is no plain name."""
        where = _several(refs, 6)
        usb = usb_named(value) if safety is not None and safety.category == "supply" else None
        if usb is not None:
            return f"{usb} ({where})"
        if value in refs:
            # The list has no name for it, or one that no page can print.
            return f"{noun_of('', safety)} ({where})"
        if is_plain(value, safety):
            return f"{value[:150]} ({where})"
        return labelled(noun_of(value, safety), value, where)[:200]

    def component(self, one: WiredPart) -> str:
        if one.ref == self.open_plug:
            return f"{OPEN_PLUG} ({one.ref})"
        names = {part.id: part.name for part in self.parts}
        name = names.get(self.part_of.get(one.ref, ""))
        harmless = self.judged[one.place.file, one.ref].safety.category == "none"
        if name is None and one.value in (None, one.ref) and harmless:
            name = self.by_what_it_joins(one)
        if name is None:
            return self.called(one.value or one.ref, [one.ref], self.safety(one))
        return (name if one.ref in name else f"{name[:150]} ({one.ref})")[:200]

    def called_in_the_design(self, guide: Guide) -> tuple[Called, ...]:
        """What the design calls each part to be looked at that the guide has only a word for."""
        facts: dict[str, ShoppingFact] = {}
        for item in guide.shopping:
            number = next(
                (n for one in item.gives if (n := self.resolved.numbers.get(one.part))), None
            )
            fact = self.facts.get(number or "") or next(
                (one for n, one in self.facts.items() if item.name.endswith(f"({number_said(n)})")),
                None,
            )
            if fact is not None:
                facts[item.name] = fact
        wired = {self.component(one): one for one in self.wired}
        found: list[Called] = []
        for name in to_look_at(guide):
            if not is_own_word(name):
                continue
            one = wired.get(name)
            fact = facts.get(name)
            if one is not None:
                fact = self.facts.get(self.judged[one.place.file, one.ref].part_number or "")
            whole = None if one is None or one.whole == one.ref else one.whole
            raw = whole if fact is None else head_of(fact.offers[0].part)
            said = None if raw is None else said_as(raw)
            if said is not None and tells_of_power(said):
                said = None
            found.append(Called(name=name, said=said, named=bool(raw)))
        return tuple(found)

    def by_what_it_joins(self, one: WiredPart) -> str | None:
        """A name for a component that the list only marks: the part that it is there for.

        A plug that meets each pin of a sensor and nothing more is the sensor's. So it is named
        only after the one part that has a plain name and is on the very same nets.
        """
        wiring = next(held for held in self.collected.wiring if one in held.parts)

        def nets(ref: str) -> set[str]:
            return {
                net.name
                for net in wiring.nets
                if len(net.pins) > 1 and any(pin.ref == ref for pin in net.pins)
            }

        own = nets(one.ref)
        same = [held for held in wiring.parts if held.ref != one.ref and nets(held.ref) == own]
        if len(own) < 2 or len(same) != 1:  # noqa: PLR2004 - one net alone is no sign of it
            return None
        names = {part.id: part.name for part in self.parts}
        name = names.get(self.part_of.get(same[0].ref, "")) or same[0].value or same[0].ref
        if name == same[0].ref or not is_plain(name, self.safety(same[0])):
            return None
        noun = "Plug" if re.match(r"[JP]\d", one.ref) else "Part"
        return f"{noun} for the {name[:1].lower()}{name[1:140]}"

    def tied(self, wiring: Sequence[WiringStep]) -> tuple[str, ...]:
        """The sides of the wiring that are tied to a part by the number that the wiring has."""
        sides = {side for step in wiring for side in (step.left, step.right)}
        names = {True: dict[str, None](), False: dict[str, None]()}
        for one in self.wired:
            names[(one.place.file, one.ref) in self.by_number][self.component(one)] = None
        return tuple(one for one in names[True] if one in sides and one not in names[False])

    def power_nets(self) -> tuple[PowerNet, ...]:
        """The nets that feed something, a battery's own among them, each with its return."""
        found: list[PowerNet] = []
        for wiring in self.collected.wiring:
            carried, home = self.carried(wiring), self.leads_back(wiring)
            back = [one for one in wiring.nets if one.name in home]
            for net in wiring.nets:
                gives = self.source_on(net)
                if (
                    net.name in home
                    or net.form == "open"
                    or not (net.feeds or gives or net.name in carried)
                ):
                    continue
                on = {one.ref for one in net.pins}
                near = max(
                    back, key=lambda one: len(on & {pin.ref for pin in one.pins}), default=None
                )
                source = FromRun(kind="run", file=wiring.place.file)
                if near is None:
                    self.unchecked.append(net.name)
                    text = (
                        f"The wiring list names no net that power returns by from {net.name}, so "
                        "the guide cannot say what to check it against."
                    )
                    self.points.append(OpenPoint(title=net.name[:200], text=text, source=source))
                    continue
                volts = net.volts
                if volts is None and gives is not None and not self.one_of_several(gives):
                    volts = gives.safety.rating
                figure = None
                if volts is not None and volts.unit == "V" and volts.value > 0:
                    figure = Volts(value=float(volts.value), unit="V")
                found.append(
                    PowerNet(
                        source=source, name=net.name, returns=near.name, volts=figure,
                        at=self.probe(net), returns_at=self.probe(near),
                    )
                )  # fmt: skip
        names = Counter(one.name for one in found)
        self.unchecked += [one for one, n in names.items() if n > 1]
        return tuple(one for one in found if names[one.name] == 1)

    def battery_plug(self, wiring: Sequence[WiringStep]) -> BatteryPlug | None:
        """The robot's own battery plug, by the name its pictures have; without one if unwired."""
        if self.plug is None:
            return None
        one = self.plug.component
        name = None if one is None else self.component(one)
        sides = {side.casefold() for step in wiring for side in (step.left, step.right)}
        seen = name is not None and name.casefold() in sides
        return self.plug.said(name if seen else None)

    def unmeasured(self, nets: Sequence[PowerNet]) -> tuple[str, ...]:
        """The lines that the battery's power reaches and that no check of the guide covers.

        From the battery's plus, line by line, through each part that may pass power on. One does
        not where the records say so: a pin of it takes power on that line, as a board's does, or
        it is a connector, a capacitor, a battery, or a resistor of a recorded size.
        """
        known = {one.name for one in nets}
        found = [quoted(one) for one in self.unchecked]
        for wiring in self.collected.wiring:
            parts = {one.ref: one for one in wiring.parts}
            on: dict[str, list[WiredNet]] = defaultdict(list)
            for net in wiring.nets:
                for ref in dict.fromkeys(pin.ref for pin in net.pins):
                    on[ref].append(net)
            carried, home = self.carried(wiring), self.leads_back(wiring)
            todo = [
                net
                for net in wiring.nets
                if net.name in carried
                or any(self.stores(pin) and self.sign(pin) != "-" for pin in net.pins)
            ]
            seen = {net.name for net in todo}
            while todo:
                net = todo.pop()
                if net.name not in known and net.form != "open":
                    # A wire from one part to another has no joint that a picture names.
                    at = self.probe(net) if net.form == "wire" else None
                    found.append(at or quoted(net.name))
                for ref in dict.fromkeys(pin.ref for pin in net.pins):
                    if not self.passes(parts[ref], net):
                        continue
                    after = [
                        one
                        for one in on[ref]
                        if one.name not in seen and one.name not in home and one.form != "open"
                    ]
                    seen |= {one.name for one in after}
                    todo += after
        return tuple(dict.fromkeys(found))

    def stores(self, pin: WiredPin) -> bool:
        """Whether a pin is of a battery, or of a source that nobody has shown to be none."""
        judged = self.judged[pin.place.file, pin.ref].safety
        if judged.category in _CELLS:
            return True
        part = next((one for one in self.parts if one.id == self.part_of.get(pin.ref)), None)
        return judged.category == "supply" and (part is None or is_battery(part))

    def sign(self, pin: WiredPin) -> Literal["+", "-"] | None:
        """Which end of its source a pin is, by the wiring list it stands in."""
        wiring = next(held for held in self.collected.wiring if held.place.file == pin.place.file)
        return sign_of(pin, wiring.nets)

    def leads_back(self, wiring: Wiring) -> frozenset[str]:
        """The lines that power returns by: by their names, or by the minus of a source on them."""
        named = frozenset(one.name for one in wiring.nets if returns(one.name))
        return named or frozenset(
            net.name
            for net in wiring.nets
            if any(self.stores(pin) and self.sign(pin) == "-" for pin in net.pins)
        )

    def is_back(self, net: WiredNet) -> bool:
        """Whether power returns by a line."""
        wiring = next(held for held in self.collected.wiring if net in held.nets)
        return net.name in self.leads_back(wiring)

    def carried(self, wiring: Wiring) -> frozenset[str]:
        """The lines that a part with power of its own may switch on, though none says so.

        A board that takes power gives it on by a pin that its drawing does not call a signal, or
        by an output that leads to nothing but wires, a lamp or a motor.
        """
        home = self.leads_back(wiring)
        fed = {
            pin.ref for net in wiring.nets if net.name not in home for pin in net.pins
            if (pin.kind or "").partition("+")[0] == "power_in"
        }  # fmt: skip

        def gives(pin: WiredPin, net: WiredNet) -> bool:
            kinds = {(one.kind or "").partition("+")[0] for one in net.pins if one.ref != pin.ref}
            kind = (pin.kind or "").partition("+")[0]
            alone = kinds <= _SAYS_NOTHING
            return pin.ref in fed and (kind in _SAYS_NOTHING or (kind == "output" and alone))

        return frozenset(
            net.name
            for net in wiring.nets
            if net.form != "open"
            and net.name not in home
            and any(gives(pin, net) for pin in net.pins)
        )

    def passes(self, one: WiredPart, net: WiredNet) -> bool:
        """Whether power that reaches ``one`` by ``net`` may go on from it to its other lines."""
        kind = self.judged[one.place.file, one.ref].safety.category
        symbol = one.symbol or ""
        if kind in _CELLS or kind in ("motor", "polarised_capacitor"):
            return False
        if symbol.startswith(("Connector", "Device:C")):
            return False
        part = next((p for p in self.parts if p.id == self.part_of.get(one.ref)), None)
        if part is not None and drawing_of(part) == "slide_switch_board":
            return True
        if part is not None and part.drawn is not None and part.drawn.resistance is not None:
            return part.drawn.resistance.value < LEAST_OHM
        # Nor does it go on where the part takes it in, or gives it out itself.
        ends = ("output", "power_in", "power_out")
        return not any(
            pin.ref == one.ref and (pin.kind or "").partition("+")[0] in ends for pin in net.pins
        )

    def one_of_several(self, gives: WiredJudged) -> bool:
        """Whether the voltage stated of a battery is one cell's, and the line may have more."""
        rating = gives.safety.rating
        if gives.safety.category != "battery" or rating is None:
            return False
        part = next((one for one in self.parts if one.id == self.part_of.get(gives.ref)), None)
        count = None if part is None else part.count
        return rating.value <= ONE_CELL_V or (count is not None and count.value > 1)

    def probe(self, net: WiredNet) -> str | None:
        """Where a tip of the meter finds a net: a pin of a part that is shown to give no power.

        None where the net has no such pin: then the person who looks at the parts says where. Best
        it is not the end of a loose fuse, which lies in its holder.
        """
        parts = {(one.place.file, one.ref): one for one in self.wired}

        back = self.is_back(net)

        plug = None if self.plug is None else self.plug.component

        def rank(pin: WiredPin) -> tuple[bool, ...]:
            judged = self.judged[pin.place.file, pin.ref].safety.category
            one = parts[pin.place.file, pin.ref]
            drawn = self.drawn_as(one)
            part = next((p for p in self.parts if p.id == self.part_of.get(one.ref)), None)
            # A joint that has to be covered is measured only where the line has no other place.
            small = judged in ("fuse", "polarised_capacitor") or drawn in _HANGS
            small = small or (one.symbol or "").startswith("Device:R")
            # So is the joint of a wire that a part has of its own.
            wire = self.pin(pin, one).endswith(" wire")
            covered = (small or wire or judged == "motor") and one != plug
            # What lies behind a switch is measured at the switch's own contact.
            beside = back or not is_switch(self.component(one), part)
            loose = drawn == "cartridge_fuse"
            # The robot's own plug is the last resort: with the battery in it no tip gets there, and
            # its minus measured against itself says nothing.
            last = (one == plug, covered) if back else (covered, one == plug)
            return beside, loose, *last

        def shown_none(pin: WiredPin) -> bool:
            part = next((p for p in self.parts if p.id == self.part_of.get(pin.ref)), None)
            judged = self.judged[pin.place.file, pin.ref].safety.category
            live = judged is None or judged in _POWER_GROUP - {"fuse"}
            return not live and (pin.place.file, pin.ref) in self.by_number and gives_none(part)

        for pin in sorted(filter(shown_none, net.pins), key=rank):
            one = parts[pin.place.file, pin.ref]
            return f"{pin_said(self.pin(pin, one))} of {side(self.component(one))}"[:200]
        return None

    def colour(self, net: WiredNet) -> WireColour | None:
        """The colour a net's own part in the build gives it: black back, red and orange out."""
        if self.is_back(net):
            return "black_wire"
        if net.volts is not None:
            return "orange_wire"
        return "red_wire" if net.feeds or self.source_on(net) is not None else None

    def source_on(self, net: WiredNet) -> WiredJudged | None:
        """The battery or supply whose plus pole is on ``net``."""
        for pin in net.pins:
            judged = self.judged[pin.place.file, pin.ref]
            plus = (pin.label or "").startswith("+") and judged.safety.category == "supply"
            if plus or (self.stores(pin) and self.sign(pin) != "-"):
                return judged
        return None

    def wiring_covers(self) -> tuple[tuple[str, ...], str | None]:
        """The powered parts the wiring list leaves out, and a note on what it has and has not."""
        electric = [
            one
            for one in self.parts
            if one.id not in self.joined
            and (
                (one.drawn is not None and one.drawn.name in _ELECTRIC)
                or (one.safety is not None and one.safety.category in _POWERED)
            )
        ]
        unwired = tuple(
            one.id for one in electric if one.safety is not None and one.safety.category in _POWERED
        )
        left = _several([one.name for one in electric], 12)
        if not self.wired:
            if not electric:
                return unwired, None
            return (
                unwired,
                f"The design has no wiring list. It does not say how to connect: {left}.",
            )
        if not electric:
            return unwired, None
        has = Counter((one.value or one.ref) for one in self.wired)
        names = [name if n == 1 else f"{name} ({n} of them)" for name, n in has.items()]
        return unwired, (
            f"The design's wiring list covers only these: {_several(names, 12)[:500]}. It does not "
            f"say how to connect: {left[:500]}. Do not guess at those connections."
        )

    # -- the whole

    def draft(self) -> Draft:
        rails, wiring = self.wiring()
        nets = self.power_nets()
        prints, making = self.made()
        unwired, note = self.wiring_covers()
        shopping = self.shopping()
        run = self.collected.status
        if run.state != "unfinished":
            run = run.model_copy(update={"state": "finished"})
        listed = tuple(
            Listed(
                file=name, sha256=hashlib.sha256(data).hexdigest(),
                size=Bytes(value=len(data), unit="byte"), what=what[:200],
            )
            for name, (data, what) in sorted(self.files.items())
        )  # fmt: skip
        guide = Guide(
            kind="build_guide",
            schema=2,
            wording=NEW_WORDING,
            title="Build guide",
            summary="What the run designed: its parts, what to get, and how it is wired.",
            run=run,
            facts=(),
            notes=(),
            changes=(),
            files=listed,
            parts=tuple(self.parts),
            instances=tuple(self.resolved.instances),
            unplaced=tuple(self.unplaced),
            fits=tuple(self.resolved.fits),
            cables=(),
            assembly=(),
            shopping=shopping,
            print_settings=(),
            prints=prints,
            making=making,
            wiring_note=note,
            wiring_warning=f"{SOLDER_FIRST} {TUBE_FIRST}" if wiring or unwired else None,
            power_nets=nets,
            battery_plug=self.battery_plug(wiring),
            unmeasured=self.unmeasured(nets),
            unwired=unwired,
            tied_by_number=self.tied(wiring),
            rails=rails,
            wiring=wiring,
            program=(),
            tests=(),
            troubles=(),
        )
        points = self.open_points(guide)
        guide = guide.model_copy(update={"open_points": points})
        if needs_person(guide):
            where = FromRun(kind="run", file=self.file_of_wiring())
            stop = OpenPoint(title=PERSON_TITLE, text=PERSON, source=where)
            # First of all: it is what every other point on the power is asked for.
            points = (stop, *points[:99])
        if points and run.state != "unfinished":
            run = run.model_copy(update={"state": "finished_with_open_points"})
        guide = guide.model_copy(update={"open_points": points, "run": run})
        guide = guide.model_copy(update={"called": self.called_in_the_design(guide)})
        guide = without_wiring(guide) if dangerous(guide) else guide
        said = {
            part: "\n".join(one.part for one in self.facts[number].offers)
            for part, number in self.resolved.numbers.items()
            if number in self.facts
        }
        return Draft(guide, {name: data for name, (data, _) in self.files.items()}, said)


def without_wiring(guide: Guide) -> Guide:
    """``guide`` with nothing in it that leads a person to connect or to power it."""
    return guide.model_copy(
        update={
            "rails": (), "wiring": (), "wiring_first": None, "wiring_checks": None,
            "wiring_note": None, "wiring_warning": None, "program": (), "tests": (),
            "battery_plug": None,
            "unmeasured": (), "tied_by_number": (), "called": (),
        }
    )  # fmt: skip


def without_steps(guide: Guide) -> Guide:
    """``guide`` as one that has no assembly to show: its parts, and none in its place."""
    return guide.model_copy(
        update={
            "instances": (), "unplaced": (), "fits": (), "cables": (), "assembly": (),
            "front": None,
        }
    )  # fmt: skip


#: What a gap is about where it is no single thing of the design: words of this program.
_OWN_PHRASES = frozenset({A_PART, "commit", "made pieces", "wiring"})


def _own_wire(pin: str) -> WireColour | None:
    """The colour of the wire that a part has of its own at a pin, by what a builder finds there."""
    said = pin.replace(" ", "_")
    return next((one for one in get_args(WireColour) if one == said), None)


def _group(part: Part) -> str:
    if part.safety is not None and part.safety.category in _POWER_GROUP:
        return "Power"
    if part.role == "fastener":
        return "Screws and small parts"
    if part.drawn is not None and part.drawn.name in _ELECTRIC:
        return "Electronics"
    if part.safety is not None and part.safety.category in ("motor", "polarised_capacitor"):
        return "Electronics"
    return "Mechanical parts"


def _price(fact: ShoppingFact) -> Price | None:
    said = fact.offers[0].price
    if said is None or said.unit not in _CURRENCIES:
        return None
    try:
        return Price.model_validate({"value": float(said.value), "unit": said.unit})
    except ValidationError:
        return None


def _when(fact: ShoppingFact) -> str:
    offer = fact.offers[0]
    return f"Price and stock as the run read them on {offer.read_on[:40]}. Not checked since."


def _shops(fact: ShoppingFact) -> tuple[Shop, ...]:
    page = fact.offers[0].page
    try:
        if page is not None:
            return (Shop(name=page.split("/")[2].removeprefix("www.")[:200], url=page),)
    except (ValidationError, IndexError):
        pass
    # Whoever a record names in other words than a name is to be read there.
    return tuple(
        Shop(name=one) for one in fact.makers if is_company(one) and not tells_of_power(one)
    )


def _where(offer: Offer) -> str:
    """Where the design's own record of a thing to get is: its words are never shown."""
    line = offer.place.line
    return where_said(offer.place.file, None if line is None else line.value)


def _material(piece: MadePiece) -> str | None:
    for one in piece.quotes:
        found = re.search(
            r"(?:\b\d{4} )?\b(?:aluminium|brass|steel) sheet\b(?: [\d.]+ mm)?", one.part
        )
        if found is not None:
            return found[0][:200]
    return None


def _how(piece: MadePiece) -> str:
    if not piece.quotes:
        return MADE_UNSAID
    return MADE.format(where=_where(piece.quotes[0]))


def draft(work: Work, collected: Collected, resolved: Resolved) -> Draft:
    """The guide of a run without its steps and texts: what its records say, and what they lack."""
    return _Drafter(work, collected, resolved).draft()
