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

import re
from collections.abc import Iterable
from pathlib import PurePosixPath
from typing import Literal

from physgate.build.guide.writer import safety
from physgate.build.guide.writer.facts import (
    Figure,
    Gap,
    MadePiece,
    Offer,
    Pieces,
    Place,
    ShoppingFact,
    WiredNet,
    WiredPart,
    Wiring,
    pieces,
)
from physgate.build.guide.writer.work import Work, WorkError
from physgate.orchestrator.find import FIND_DIR, FindRecordError, parse

#: What a find record calls how many are needed, among its ratings.
QUANTITY = "quantity_needed"
_NUMBER = re.compile(rb'(?<!\\)"part_number"\s*:')
_PAGE = re.compile(r"(?:https://)?((?:[a-z0-9-]+\.)+[a-z]{2,}/[^\s,;)]+)", re.IGNORECASE)
_FILAMENT = re.compile(r"\bfilament\b", re.IGNORECASE)
_IN_MODULE = 4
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


def _page(said: str) -> str | None:
    found = _PAGE.match(said)
    return None if found is None else f"https://{found[1]}"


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
                    places=(work.place(name),),
                )
            )
            continue
        lines = [data.count(b"\n", 0, one.start()) + 1 for one in _NUMBER.finditer(data)]
        held[name] = tuple(
            (
                one.part_number,
                one.maker,
                Offer(
                    node=record.node,
                    part=one.part,
                    price=Figure(value=one.price.value, unit=one.price.currency),
                    availability=one.availability,
                    said_source=one.source,
                    page=_page(one.source),
                    read_on=one.read_on.isoformat(),
                    ratings={k: Figure(value=v.value, unit=v.unit) for k, v in one.ratings.items()},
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


def _count(
    number: str, offers: tuple[Offer, ...], refs: tuple[str, ...]
) -> tuple[Pieces | None, Gap | None]:
    """How many are needed, where the wiring or a record says, and where the two disagree."""
    stated = {
        int(one.ratings[QUANTITY].value)
        for one in offers
        if QUANTITY in one.ratings and float(one.ratings[QUANTITY].value).is_integer()
    }
    said = stated | ({len(refs)} if refs else set())
    if len(said) == 1:
        return pieces(said.pop()), None
    places: tuple[Place, ...] = tuple(one.place for one in offers)
    if said:
        text = f"the run says {' and '.join(str(one) for one in sorted(said))} of it are needed"
        return None, Gap(kind="conflict", about=number, text=text, places=places)
    text = "the run does not record how many are needed"
    return None, Gap(kind="not_recorded", about=number, text=text, places=places)


def _unsaid(candidates: tuple[tuple[str, str, Offer], ...], *, wired: bool) -> Gap | None:
    """That a record of several candidates does not say which of them, or whether all, are meant."""
    if wired or len(candidates) == 1:
        return None
    counted = [number for number, _, offer in candidates if QUANTITY in offer.ratings]
    text = (
        f"its record counts {' and '.join(counted)} and does not say if one replaces the other"
        if len(counted) > 1
        else f"its record names {len(candidates)} candidates and does not say which was chosen"
    )
    places = tuple(offer.place for _, _, offer in candidates)
    return Gap(kind="not_recorded", about=candidates[0][2].node, text=text, places=places)


def shopping_of(
    work: Work, wiring: tuple[Wiring, ...], made: tuple[MadePiece, ...]
) -> tuple[tuple[ShoppingFact, ...], tuple[MadePiece, ...], tuple[Gap, ...]]:
    """What to buy; the made pieces with their quotes; and what the run does not say of either."""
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
            else f"the wiring calls it {part.part_number}, which is more than one part number"
            if named
            else f"no find record names its part number {part.part_number}"
        )
        gaps.append(Gap(kind="not_recorded", about=part.ref, text=why, places=(part.place,)))
    held: dict[tuple[str, str], list[Offer]] = {}
    standing: dict[tuple[str, str], set[str]] = {}
    material: dict[tuple[str, str], set[str]] = {}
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
            key = (number, maker)
            held.setdefault(key, []).append(offer)
            counted = QUANTITY in offer.ratings
            standing.setdefault(key, set()).add(
                "wired"
                if number in wired
                else "other"
                if wired
                else "counted"
                if counted
                else "other"
                if at
                else "first"
            )
            if _FILAMENT.search(safety.head_of(offer.part)):
                about = _pieces_named(offer.node, made)
                material.setdefault(key, set()).update(about)
                for one in about:
                    how[one].add("printed")
    shopping: list[ShoppingFact] = []
    for key in sorted(held):
        number, maker = key
        offers = tuple(held[key])
        of_it = tuple(one for one in parts if wired_as.get(one.ref) == number)
        refs = tuple(sorted(one.ref for one in of_it))
        rank = next(one for one in _RANKS if one in standing[key])
        count, gap = _count(number, offers, refs)
        if gap is not None and rank != "other":
            gaps.append(gap)
        ratings: dict[str, Figure] = {}
        for offer in offers:
            ratings = {**offer.ratings, **ratings}
        shopping.append(
            ShoppingFact(
                part_number=number,
                maker=maker,
                standing=rank,
                count=count,
                refs=refs,
                material_of=tuple(sorted(material.get(key, ()))),
                offers=offers,
                safety=safety.judge(offers[0].part, ratings, of_it, nets),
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
    return tuple(shopping), tuple(after), tuple(gaps)
