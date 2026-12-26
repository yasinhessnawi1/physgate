"""What to buy, from the run's find records: merged by part number, joined to the wiring.

The records lie in the harness's own folder or in a module's ``find`` folder, and both are read.
Three kinds of candidate are told apart by what they name, never by their words alone: one whose
part number is a file the run exported is a quote for a piece the run made, and goes with that
piece; so does whatever its record names beside it; every other is a thing to buy.

A record holds candidates and does not say which was chosen. The wiring says it for what is
wired, and a needed quantity for what is counted. For the rest the first is called first, and
the gap is said.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath
from typing import Literal

from physgate.build.guide.stops import tells_of_power
from physgate.build.guide.words import is_company
from physgate.build.guide.writer import safety
from physgate.build.guide.writer.facts import (
    Figure,
    Gap,
    Judged,
    MadePiece,
    Offer,
    Pieces,
    Place,
    ShoppingFact,
    WiredJudged,
    WiredNet,
    WiredPart,
    Wiring,
    pieces,
    stated,
)
from physgate.build.guide.writer.work import Work, WorkError
from physgate.orchestrator.find import FIND_DIR, FindRecordError, parse

NOT_COUNTED = "the run does not record how many are needed"
#: What a find record calls how many are needed, among its ratings.
QUANTITIES = ("quantity_needed", "quantity")
#: The most of one part a build takes, as the guide's own layout counts.
MOST_PIECES = 10_000
#: The largest figure a record's rating or price is taken for one.
MOST_FIGURE = 1e12
_NUMBER = re.compile(rb'(?<!\\)"part_number"\s*:\s*("(?:[^"\\]|\\.)*")?')
_PAGE = re.compile(r"(?:https://)?((?:[a-z0-9-]+\.)+[a-z]{2,}/[^\s,;)]+)", re.IGNORECASE)
_FILAMENT = re.compile(r"\bfilament\b", re.IGNORECASE)
_IN_MODULE = 4
#: What a unit looks like, in a text that a guide prints.
_UNIT = re.compile(r"[^\s\u201c\u201d]{1,12}")
Standing = Literal["wired", "counted", "first", "other"]
_RANKS: tuple[Standing, ...] = ("wired", "counted", "first", "other")


def find_files(work: Work) -> tuple[str, ...]:
    """Every find record's file, in either place a run keeps them."""
    found: list[str] = []
    for name in work.names:
        path = PurePosixPath(name)
        parts = path.parts
        own = len(parts) == _IN_MODULE and parts[0] == "modules" and parts[2] == "find"
        if path.suffix == ".json" and (str(path.parent) == FIND_DIR or own):
            found.append(name)
    return tuple(found)


#: How a record says of a later offer that it does the work of the first, and is no part beside it.
_INSTEAD = re.compile(
    r"\bsame (?:use|job|purpose|function|part)\b|\balternatives?\b|\bequivalent\b"
    r"|\binstead\b|\bsubstitute\b",
    re.IGNORECASE,
)


def _page(said: str) -> str | None:
    found = _PAGE.match(said)
    return None if found is None else f"https://{found[1]}"


def _lines(data: bytes, numbers: list[str]) -> list[int | None] | None:
    """The line of each part number in a find record; none where they are not all found once."""
    found = list(_NUMBER.finditer(data))
    if [one[1] for one in found] != [json.dumps(number).encode() for number in numbers]:
        return None
    return [data.count(b"\n", 0, one.start()) + 1 for one in found]


def _is_figure(value: float) -> bool:
    return -MOST_FIGURE <= value <= MOST_FIGURE


def offers_of(work: Work) -> tuple[dict[str, tuple[tuple[str, str, Offer], ...]], tuple[Gap, ...]]:
    """Each record's candidates as (part number, maker, offer), by its file; and what fails."""
    held: dict[str, tuple[tuple[str, str, Offer], ...]] = {}
    gaps: list[Gap] = []
    for name in find_files(work):
        try:
            data = work.read(name)
            record = parse(data, node=PurePosixPath(name).stem)
        except (WorkError, FindRecordError) as exc:
            gaps.append(
                Gap(
                    kind="unreadable",
                    about=name,
                    text=f"the find record cannot be read: {exc}",
                    places=work.places(name),
                )
            )
            continue
        lines = _lines(data, [one.part_number for one in record.candidates])
        if lines is None:
            text = "the find record is read, and the line of each part number in it cannot be told"
            gaps.append(Gap(kind="unreadable", about=name, text=text, places=work.places(name)))
            lines = [None] * len(record.candidates)
        for one in record.candidates:
            wild = [said for said, v in one.ratings.items() if not _is_figure(v.value)]
            wild += [] if _is_figure(one.price.value) else ["the price"]
            if wild:
                text = f"its record gives a figure that is none for {', '.join(wild)}"
                places = work.places(name)
                gaps.append(Gap(kind="unreadable", about=one.part_number, text=text, places=places))
        held[name] = tuple(
            (
                one.part_number,
                one.maker,
                Offer(
                    node=record.node,
                    part=one.part,
                    price=Figure(value=one.price.value, unit=one.price.currency)
                    if _is_figure(one.price.value)
                    else None,
                    availability=one.availability,
                    said_source=one.source,
                    page=_page(one.source),
                    read_on=one.read_on.isoformat(),
                    ratings={
                        k: Figure(value=v.value, unit=v.unit)
                        for k, v in one.ratings.items()
                        if _is_figure(v.value)
                    },
                    place=work.place(name, line),
                ),
            )
            for one, line in zip(record.candidates, lines, strict=True)
        )
    return held, tuple(gaps)


def numbers_in(said: str | None, known: set[str]) -> list[str]:
    """The known part numbers a component's own field names: itself, or whole words of it.

    A run may write the maker before the number, or a note after it.
    """
    if said is None:
        return []
    if said in known:
        return [said]
    return sorted({word for word in re.split(r"[\s,;()]+", said) if word in known})


def _pieces_named(node: str, made: Iterable[MadePiece]) -> list[str]:
    return [one.name for one in made if node.rpartition(".")[2] == one.name]


def _counted(offer: Offer) -> list[str]:
    """The names by which an offer says how many are needed."""
    return [one for one in QUANTITIES if one in offer.ratings]


def _count(
    number: str, offers: tuple[Offer, ...], refs: tuple[str, ...]
) -> tuple[Pieces | None, Gap | None]:
    """How many are needed, where the wiring or a record says, and where the two disagree."""
    places: tuple[Place, ...] = tuple(one.place for one in offers)
    figures = {one.ratings[name].value for one in offers for name in _counted(one)}
    wrong = sorted(one for one in figures if not 1 <= one <= MOST_PIECES or one != int(one))
    if wrong:
        text = f"the run says {' and '.join(map(str, wrong))} of it are needed, which is no count"
        return None, Gap(kind="unreadable", about=number, text=text, places=places)
    said = {int(one) for one in figures} | ({len(refs)} if refs else set())
    if len(said) == 1:
        return pieces(said.pop()), None
    if said:
        text = f"the run says {' and '.join(str(one) for one in sorted(said))} of it are needed"
        return None, Gap(kind="conflict", about=number, text=text, places=places)
    text = NOT_COUNTED
    return None, Gap(kind="not_recorded", about=number, text=text, places=places)


def _unsaid(candidates: tuple[tuple[str, str, Offer], ...], *, wired: bool) -> Gap | None:
    """That a record of several candidates does not say which of them, or whether all, are meant."""
    if wired or len(candidates) == 1:
        return None
    counted = [
        number
        for at, (number, _, offer) in enumerate(candidates)
        if _counted(offer) and not (at and _INSTEAD.search(offer.part))
    ]
    text = (
        f"its record counts {' and '.join(counted)} and does not say if one replaces the other"
        if len(counted) > 1
        else f"its record names {len(candidates)} candidates and does not say which was chosen"
    )
    places = tuple(offer.place for _, _, offer in candidates)
    return Gap(kind="not_recorded", about=candidates[0][2].node, text=text, places=places)


#: What a company's name says of its form, and nothing of who it is.
_FORMS = frozenset({
    "ab", "as", "bv", "co", "company", "corp", "corporation", "gmbh", "inc", "incorporated",
    "limited", "llc", "ltd", "nv", "oy", "plc", "sa", "sas", "srl", "the",
})  # fmt: skip


def _who(maker: str) -> frozenset[str]:
    said = re.split(r"[^a-z0-9]+", safety.plain(maker).casefold())
    return frozenset(one for one in said if one) - _FORMS


def makers_of(said: Iterable[str]) -> tuple[str, ...]:
    """The makers that ``said`` names, each once: "Accu" and "ACCU Ltd" are one.

    One whose words are all in the other's name is the same, and the longer name is kept.
    """
    kept: list[str] = []
    for maker in dict.fromkeys(said):
        own = _who(maker)
        same = [one for one in kept if (its := _who(one)) and own and (its <= own or own <= its)]
        longest = max([*same, maker], key=lambda one: len(_who(one)))
        kept = [one for one in kept if one not in same] + [longest]
    return tuple(kept)


def _two_things(about: str, name: str, held: tuple[Figure, ...], places: tuple[Place, ...]) -> Gap:
    said = " and ".join(
        f"{one.value:g} {one.unit if _UNIT.fullmatch(one.unit) else 'of a unit that is none'}"
        for one in sorted(held, key=lambda one: (one.unit, one.value))
    )
    return Gap(
        kind="conflict",
        about=about,
        text=f"the run says two things of {name}: {said}",
        places=places,
    )


def _disagree(
    number: str,
    offers: tuple[Offer, ...],
    ratings: Mapping[str, tuple[Figure, ...]],
    judged: Judged,
) -> tuple[Gap, ...]:
    """The ratings its records state in two ways: none of them is taken.

    What is needed of it is no rating: each record says it of its own use.
    """
    apart = len({one.node for one in offers}) > 1
    said = {
        name: held
        for name, held in ratings.items()
        if len(held) > 1 and name not in QUANTITIES and not (apart and name.endswith("_needed"))
    }
    if judged.over and not any(set(judged.over) <= set(held) for held in said.values()):
        said["the rating its warning needs"] = judged.over
    places = tuple(one.place for one in offers)
    return tuple(_two_things(number, name, held, places) for name, held in said.items())


def _judged(
    of_it: tuple[WiredPart, ...], nets: tuple[WiredNet, ...], offers: tuple[Offer, ...], number: str
) -> Judged:
    """What a thing to buy is, from every record that names it and every place it is wired."""
    said = tuple(dict.fromkeys(one.part for one in offers))
    return safety.judge(said[0], stated(offers), of_it, nets, said[1:], number)


def components_of(
    parts: tuple[WiredPart, ...],
    nets: tuple[WiredNet, ...],
    wired_as: Mapping[str, str],
    held: Mapping[str, list[Offer]],
) -> tuple[WiredJudged, ...]:
    """Every component of the wiring, judged from its record where it has one, and its own words."""
    found: list[WiredJudged] = []
    for part in parts:
        number = wired_as.get(part.ref)
        offers = tuple(held.get(number or "", ()))
        judged = (
            _judged((part,), nets, offers, number)
            if number is not None and offers
            else safety.judge(
                part.value or part.ref, {}, (part,), nets, number=part.part_number or ""
            )
        )
        found.append(WiredJudged(ref=part.ref, part_number=number, safety=judged, place=part.place))
    return tuple(found)


def shopping_of(
    work: Work, wiring: tuple[Wiring, ...], made: tuple[MadePiece, ...]
) -> tuple[
    tuple[ShoppingFact, ...], tuple[WiredJudged, ...], tuple[MadePiece, ...], tuple[Gap, ...]
]:
    """What to buy; what is wired; the made pieces with their quotes; and what is not said."""
    records, unread = offers_of(work)
    gaps = list(unread)
    parts: tuple[WiredPart, ...] = tuple(one for each in wiring for one in each.parts)
    nets: tuple[WiredNet, ...] = tuple(one for each in wiring for one in each.nets)
    exported = {PurePosixPath(one.file).name: piece.name for piece in made for one in piece.exports}
    quotes: dict[str, list[Offer]] = {one.name: [] for one in made}
    how: dict[str, set[str]] = {one.name: set() for one in made}
    known = {number for candidates in records.values() for number, _, _ in candidates}
    wired_as: dict[str, str] = {}
    for part in parts:
        named = numbers_in(part.part_number, known)
        if len(named) == 1:
            wired_as[part.ref] = named[0]
            continue
        why = (
            "the wiring gives it no part number"
            if part.part_number is None
            else "the wiring gives it more than one part number"
            if named
            else f"no find record names its part number {part.part_number}"
            if re.fullmatch(r"[\w./+-]{1,40}", part.part_number)
            else "no find record names the part number that the wiring gives it"
        )
        gaps.append(Gap(kind="not_recorded", about=part.ref, text=why, places=(part.place,)))
    # A part number is one thing to buy, whoever its records say makes it.
    held: dict[str, list[Offer]] = {}
    makers: dict[str, list[str]] = {}
    standing: dict[str, set[str]] = {}
    material: dict[str, set[str]] = {}
    for candidates in records.values():
        ordered = [exported[number] for number, _, _ in candidates if number in exported]
        if ordered:
            # The record is about a piece the run made: who makes it, and what it is cut from.
            quotes[ordered[0]] += [offer for _, _, offer in candidates]
            how[ordered[0]].add("made")
            continue
        wired = {number for number, _, _ in candidates if number in wired_as.values()}
        unsaid = _unsaid(candidates, wired=bool(wired))
        if unsaid is not None:
            gaps.append(unsaid)
        for at, (number, maker, offer) in enumerate(candidates):
            held.setdefault(number, []).append(offer)
            makers.setdefault(number, []).append(maker)
            counted = bool(_counted(offer))
            standing.setdefault(number, set()).add(
                "wired"
                if number in wired
                else "other"
                if wired or (at and _INSTEAD.search(offer.part))
                else "counted"
                if counted
                else "other"
                if at
                else "first"
            )
            if _FILAMENT.search(safety.head_of(offer.part)):
                about = _pieces_named(offer.node, made)
                material.setdefault(number, set()).update(about)
                for one in about:
                    how[one].add("printed")
    shopping: list[ShoppingFact] = []
    for number in sorted(held):
        offers = tuple(held[number])
        by = makers_of(makers[number])
        if len(by) > 1:
            names = [one for one in by if is_company(one) and not tells_of_power(one)]
            text = f"the run names {len(by)} makers of it, and does not say which" + (
                f": {' and '.join(names)}" if len(names) == len(by) else ""
            )
            places = tuple(one.place for one in offers)
            gaps.append(Gap(kind="conflict", about=number, text=text, places=places))
        of_it = tuple(one for one in parts if wired_as.get(one.ref) == number)
        refs = tuple(sorted(one.ref for one in of_it))
        rank = next(one for one in _RANKS if one in standing[number])
        count, gap = _count(number, offers, refs)
        if gap is not None and rank != "other":
            gaps.append(gap)
        judged = _judged(of_it, nets, offers, number)
        gaps += _disagree(number, offers, stated(offers), judged)
        shopping.append(
            ShoppingFact(
                part_number=number,
                makers=by,
                standing=rank,
                count=count,
                refs=refs,
                material_of=tuple(sorted(material.get(number, ()))),
                offers=offers,
                safety=judged,
            )
        )
    after: list[MadePiece] = []
    for piece in made:
        way = how[piece.name]
        after.append(
            piece.model_copy(
                update={
                    "how": next(iter(way)) if len(way) == 1 else None,
                    "quotes": tuple(quotes[piece.name]),
                }
            )
        )
        if len(way) != 1:
            text = (
                "the run records two ways of making it"
                if way
                else "no find record says how it is made"
            )
            gaps.append(
                Gap(
                    kind="conflict" if way else "not_recorded",
                    about=piece.name,
                    text=text,
                    places=(piece.place,),
                )
            )
    components = components_of(parts, nets, wired_as, held)
    for wired_one in components:
        if (over := wired_one.safety.over) and wired_one.part_number is None:
            name = "the rating its warning needs"
            gaps.append(_two_things(wired_one.ref, name, over, (wired_one.place,)))
    return tuple(shopping), components, tuple(after), tuple(gaps)
