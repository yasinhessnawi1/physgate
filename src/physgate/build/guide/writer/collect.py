"""Everything code can read of a run, as facts that name where each was read.

The input is the committed work of the run's branch and the bytes of its event log, and nothing
else: no working folder, no session's stream, no review. What cannot be read, or was not
recorded, is listed beside the facts and never filled in.
"""

from __future__ import annotations

from physgate.build.guide.writer.facts import Collected, Gap, Wiring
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


def collect(work: Work, log: bytes) -> Collected:
    """The facts of the run whose merged work is ``work`` and whose event log is ``log``."""
    end = ended(log, work.commit)
    wiring, unwired = _wiring(work)
    made, unmade = pieces_of(work)
    shopping, components, made, unsaid = shopping_of(work, wiring, made)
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
