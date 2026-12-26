"""Everything code can read of a run, as facts that name where each was read.

The input is the committed work of the run's branch and the bytes of its event log, and nothing
else: no working folder, no session's stream, no review. What cannot be read, or was not
recorded, is listed beside the facts and never filled in.
"""

from __future__ import annotations

from physgate.build.guide.source import usb_named
from physgate.build.guide.words import named
from physgate.build.guide.writer.facts import (
    Collected,
    Gap,
    Judged,
    ShoppingFact,
    WiredJudged,
    Wiring,
)
from physgate.build.guide.writer.made import pieces_of, placed_of
from physgate.build.guide.writer.netlist import wiring_of
from physgate.build.guide.writer.shopping import shopping_of
from physgate.build.guide.writer.status import ended
from physgate.build.guide.writer.work import Work, WorkError

NETLIST = ".net"


def _wiring(work: Work) -> tuple[tuple[Wiring, ...], tuple[Gap, ...]]:
    held: list[Wiring] = []
    gaps: list[Gap] = []
    for name in work.names:
        if not name.startswith("modules/") or not name.endswith(NETLIST):
            continue
        try:
            held.append(wiring_of(work, name))
        except WorkError as exc:
            gaps.append(Gap(kind="unreadable", about=name, text=str(exc), places=work.places(name)))
    if not held and not gaps:
        text = "the run has no netlist, so its wiring is not known"
        gaps.append(Gap(kind="not_recorded", about="wiring", text=text))
    return tuple(held), tuple(gaps)


def _in_names(
    wiring: tuple[Wiring, ...],
    components: tuple[WiredJudged, ...],
    shopping: tuple[ShoppingFact, ...],
) -> tuple[tuple[Wiring, ...], tuple[WiredJudged, ...], tuple[ShoppingFact, ...]]:
    """The wiring with names a guide may print, once everything has been judged by its own words.

    A guide prints what the wiring calls its parts, pins and nets in the middle of what it tells a
    reader to do. What is no name there is replaced: a part by its reference, a net by its number.
    """
    nets: dict[str, str] = {}
    for held in wiring:
        for net in held.nets:
            nets.setdefault(net.name, named(net.name, f"net {len(nets) + 1}"))

    def legs(found: Judged) -> Judged:
        sides = {side: getattr(found, side) for side in ("plus", "minus")}
        return found.model_copy(update={k: v and nets.get(v, v) for k, v in sides.items()})

    plain = tuple(
        held.model_copy(
            update={
                "parts": tuple(
                    one.model_copy(
                        update={
                            "value": usb_named(one.value or "") or named(one.value, "") or None,
                            "whole": one.value,
                        }
                    )
                    for one in held.parts
                ),
                "nets": tuple(
                    net.model_copy(
                        update={
                            "name": nets[net.name],
                            "pins": tuple(
                                pin.model_copy(update={"label": named(pin.label, "") or None})
                                for pin in net.pins
                            ),
                        }
                    )
                    for net in held.nets
                ),
            }
        )
        for held in wiring
    )
    return (
        plain,
        tuple(one.model_copy(update={"safety": legs(one.safety)}) for one in components),
        tuple(one.model_copy(update={"safety": legs(one.safety)}) for one in shopping),
    )


def collect(work: Work, log: bytes) -> Collected:
    """The facts of the run whose merged work is ``work`` and whose event log is ``log``."""
    end = ended(log, work.commit)
    wiring, unwired = _wiring(work)
    made, unmade = pieces_of(work)
    shopping, components, made, unsaid = shopping_of(work, wiring, made)
    wiring, components, shopping = _in_names(wiring, components, shopping)
    gaps = [*end.gaps, *unwired, *unmade, *unsaid]
    if not made:
        text = "the run has no made piece with a file and a measured shape"
        gaps.append(Gap(kind="not_recorded", about="made pieces", text=text))
    placed = placed_of(work, made)
    for piece in made:
        if not any(row.piece == piece.name for row in placed):
            text = "no table of the run places it by its shape, so how many and where is not known"
            gaps.append(
                Gap(kind="not_recorded", about=piece.name, text=text, places=(piece.place,))
            )
    return Collected(
        commit=work.commit,
        status=end.status,
        log=end.log,
        open_points=end.open_points,
        wiring=wiring,
        components=components,
        shopping=shopping,
        made=made,
        placed=placed,
        gaps=tuple(gaps),
    )
