"""What a step puts on a shaft beside something larger: told in its turn, and shown apart.

Where such a part sits, and what goes on first, is read from the shapes by :mod:`..shafts`, which
the checker asks as well. The writer slides the solids themselves along the shaft beside that, and
where the two do not agree the step asks. An AI says no more than that the two belong together.
"""

from __future__ import annotations

import contextlib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from physgate.build.guide.check import OVERLAP_MM3, TOUCH_MM
from physgate.build.guide.schema import Move, Position
from physgate.build.guide.shafts import CLEAR_MM, Ring, rings, words
from physgate.build.guide.solids import Placed, Vec, overlap, touches
from physgate.build.guide.writer.actions import (
    Action,
    ActionError,
    Bench,
    Making,
    Told,
    size_of,
    told,
)
from physgate.build.guide.writer.spaces import position

#: How far the small part is slid each way, in millimetres.
_SLID_MM = (0.5, 1.0, 2.0, 4.0, 8.0)
#: And how much further, where the next part of a row lies some way off.
_FURTHER_MM = (12.0, 16.0, 24.0, 32.0)
_PUTS = frozenset({"set_on", "hold_under", "put_against", "slide_into", "push_onto"})


def _slides(one: Placed, other: Placed, axis: int, way: int) -> bool:
    """Whether ``one`` can move that way past ``other``."""
    here = overlap(one, other)
    for far in _SLID_MM if touches(one, other, TOUCH_MM) else (*_SLID_MM, *_FURTHER_MM):
        by = [0.0, 0.0, 0.0]
        by[axis] = way * far
        if overlap(one.moved((by[0], by[1], by[2])), other) > here + OVERLAP_MM3:
            return False
    return True


def agreed(ring: Ring, solids: Mapping[str, Placed]) -> Ring:
    """``ring``, with no side of it where sliding the solids does not show the same one."""
    if ring.side is None:
        return ring
    out = _slides(solids[ring.part], solids[ring.next_to], ring.axis, ring.way)
    in_ = _slides(solids[ring.part], solids[ring.next_to], ring.axis, -ring.way)
    return ring if (out, in_) == (ring.side == "outer", ring.side == "inner") else replace(
        ring, side=None
    )  # fmt: skip


def on_shafts(bench: Bench, hold: Sequence[Action | Making]) -> tuple[Ring, ...]:
    """What the step puts on a shaft beside something, but for what a shaft is pushed through."""
    kinds = {**bench.there, **bench.coming}
    parts = {name: bench.parts[kind] for name, kind in kinds.items()}
    passed = [
        {name for given in (one.part, *one.to) for name in bench.ones(given)}
        for one in hold
        if isinstance(one, Action)
        and one.do == "push_through"
        and set(bench.ones(one.part)) <= set(bench.coming)
    ]
    found = [
        agreed(ring, bench.solids)
        for ring in rings(tuple(bench.coming), tuple(bench.there), bench.solids, parts)
        if not any({ring.shaft, ring.part, ring.beside} <= held for held in passed)
    ]
    # One that is not known leaves the order of its whole row open, and that is one question.
    return asked_of({ring.row for ring in found if ring.side is None}, found)


def asked_of(rows: Collection[tuple[str, ...]], on: Sequence[Ring]) -> tuple[Ring, ...]:
    """``on`` with nothing said to be known of ``rows``."""
    return tuple(replace(one, side=None) if one.row in rows else one for one in on)


def without(
    hold: Sequence[Action | Making], on: Sequence[Ring], bench: Bench
) -> list[Action | Making]:
    """``hold`` without what it does with what a row tells of, and with its largest part put on."""
    small = {one.part for one in on}
    in_row = {name for one in on for name in one.row}
    kept: list[Action | Making] = []
    for one in hold:
        if isinstance(one, Making) or one.do not in _PUTS:
            kept.append(one)
            continue
        ours = bench.ones(one.part)
        # What does not sit in the row itself may still go against a part of it.
        to = tuple(
            name for name in one.to if not set(ours) & in_row or not set(bench.ones(name)) <= small
        )
        if to == one.to and not small & set(ours):
            kept.append(one)
            continue
        for name in ours:
            if name in small or not to:
                continue
            kept += _again(one.model_copy(update={"part": name, "to": to}), bench)
    for ring in on:
        if ring.beside in small or ring.beside not in bench.coming or ring.side is None:
            continue
        if any(isinstance(one, Action) and _puts_on(one, ring, bench) for one in kept):
            continue
        at = next(
            (
                n
                for n, one in enumerate(kept)
                if isinstance(one, Making) and any(ring.beside in held.holds for held in one.joints)
            ),
            len(kept),
        )
        kept[at:at] = _again(Action(do="push_onto", part=ring.beside, to=(ring.shaft,)), bench)
    return kept


def _again(action: Action, bench: Bench) -> list[Action | Making]:
    """``action`` as one of the step's own, where the shapes bear it out."""
    with contextlib.suppress(ActionError):
        # What is on the shaft by now was put there by the action that this one takes the place of.
        bench.words[action] = told(action, replace(bench, strung={}, words={}))
        return [action]
    return []


def _puts_on(one: Action, ring: Ring, bench: Bench) -> bool:
    if one.do == "push_through":
        return ring.beside in {name for given in one.to for name in bench.ones(given)}
    return one.do in _PUTS and ring.beside in bench.ones(one.part)


def in_turn(did: Sequence[Told], on: Sequence[Ring], bench: Bench) -> tuple[list[Told], list[str]]:
    """``did`` with each part of a row put on in its turn, and what to ask where it is not known."""
    kinds = {**bench.there, **bench.coming}
    parts = {name: bench.parts[kind] for name, kind in kinds.items()}
    found: list[Told] = list(did)
    asks: list[str] = []
    for ring in on:
        said = words(ring, on, parts, bench.coming)
        lines = () if ring.side is None or any(said in one.lines for one in found) else (said,)
        if ring.side is None:
            asks.append(said)
        if ring.part in bench.coming:
            title, about = f"Put {bench.counted([ring.part])} onto the shaft", {ring.part}
            put = Told(title, lines, "", frozenset(about), do="put_against", to=frozenset())
        else:
            # Nothing is done with it any more: it is only told where it sits.
            put = Told("Look at the shaft", lines, "", frozenset())
        turns = [n for n, one in enumerate(found) if _is_on(one, ring.next_to)]
        fastens = [n for n, one in enumerate(found) if one.do == "fasten"]
        end = min((n for n in fastens if ring.next_to in found[n].parts), default=len(found))
        at = min(turns, default=end) if ring.side == "inner" else max(turns, default=end - 1) + 1
        found.insert(at, put)
    return _after_the_row(found, on), list(dict.fromkeys(asks))


def _after_the_row(did: Sequence[Told], on: Sequence[Ring]) -> list[Told]:
    """``did`` with what goes against a part of a row told once that part is on the shaft."""
    small = {ring.part for ring in on}
    in_row = {name for ring in on for name in ring.row}
    found = list(did)
    for one in did:
        if one.do not in _PUTS or not one.to & small or (one.parts - one.to) & in_row:
            continue
        puts = [n for n, held in enumerate(found) if any(_is_on(held, name) for name in one.to)]
        at = found.index(one)
        if max(puts, default=at) > at:
            found.insert(max(puts), found.pop(at))
    return found


def _is_on(one: Told, name: str) -> bool:
    if one.do == "push_through":
        return name in one.to
    return one.do in _PUTS and name in one.parts - one.to


def set_apart(
    moves: Sequence[Move], on: Sequence[Ring], solids: Mapping[str, Placed]
) -> tuple[Move, ...]:
    """``moves`` with what goes on a shaft in the order of the words, each waiting by itself."""
    turn = [(name, move.start) for move in moves for name in move.instances]
    rows = {ring.row: ring for ring in on if ring.side is not None}
    for row, ring in rows.items():
        starts = {name: start.value for name, start in turn}
        ours = [name for name in row if name in starts]
        for at, name in enumerate(row):
            if name in starts and at:
                # What goes on later waits further out.
                inner = [solids[one].moved(_along(ring, starts.get(one))) for one in row[:at]]
                starts[name] = _out(ring, inner, solids[name])
        # The largest keeps its turn among the rest, and the others come right before or after it.
        main = max(ours, key=lambda name: size_of(solids[name]), default=None)
        if main is None:
            continue
        rest = [(name, start) for name, start in turn if name not in ours or name == main]
        at = [name for name, _ in rest].index(main)
        rest[at : at + 1] = [(name, position(starts[name])) for name in ours]
        turn = rest
    return _grouped(turn, {name for row in rows for name in row})


def _along(ring: Ring, start: Vec | None) -> Vec:
    """How far out along the shaft something waits that starts at ``start``."""
    out = [0.0, 0.0, 0.0]
    if start is not None:
        out[ring.axis] = ring.way * max(0.0, ring.way * start[ring.axis])
    return out[0], out[1], out[2]


def _out(ring: Ring, inner: Sequence[Placed], far: Placed) -> Vec:
    """Where ``far`` waits, clear of all of ``inner`` where these wait."""
    axis, way = ring.axis, ring.way
    end, begin = (1, 0) if way > 0 else (0, 1)
    out = [0.0, 0.0, 0.0]
    edge = max(way * one.bounds[end][axis] for one in inner)
    out[axis] = way * edge - far.bounds[begin][axis] + way * CLEAR_MM
    return out[0], out[1], out[2]


def _grouped(turn: Sequence[tuple[str, Position]], single: Collection[str]) -> tuple[Move, ...]:
    """The moves again: what comes in side by side stays together, and these each alone."""
    found: list[tuple[list[str], Position]] = []
    for name, start in turn:
        if found and found[-1][1] == start and not {name, *found[-1][0]} & set(single):
            found[-1][0].append(name)
        else:
            found.append(([name], start))
    return tuple(Move(instances=tuple(names), start=start) for names, start in found)
