"""What a step puts on a shaft beside something larger: told in its turn, and shown apart.

Where such a part sits, and what goes on first, is read from the shapes by :mod:`..shafts`, which
the checker asks as well. The writer slides the solids themselves along the shaft beside that, and
where the two do not agree the step asks. An AI says no more than that the two belong together.
"""

from __future__ import annotations

import contextlib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from physgate.build.guide.check import OVERLAP_MM3
from physgate.build.guide.schema import Move, Position
from physgate.build.guide.shafts import CLEAR_MM, Ring, rings, words
from physgate.build.guide.solids import Placed, Vec, overlap
from physgate.build.guide.writer.actions import Action, ActionError, Bench, Making, Told, told
from physgate.build.guide.writer.spaces import position

#: How far the small part is slid each way, in millimetres.
_SLID_MM = (0.5, 1.0, 2.0, 4.0, 8.0)
_PUTS = frozenset({"set_on", "hold_under", "put_against", "slide_into", "push_onto"})


def _slides(one: Placed, other: Placed, axis: int, way: int) -> bool:
    """Whether ``one`` can move that way past ``other``."""
    here = overlap(one, other)
    for far in _SLID_MM:
        by = [0.0, 0.0, 0.0]
        by[axis] = way * far
        if overlap(one.moved((by[0], by[1], by[2])), other) > here + OVERLAP_MM3:
            return False
    return True


def agreed(ring: Ring, solids: Mapping[str, Placed]) -> Ring:
    """``ring``, with no side of it where sliding the solids does not show the same one."""
    if ring.side is None:
        return ring
    out = _slides(solids[ring.part], solids[ring.beside], ring.axis, ring.way)
    in_ = _slides(solids[ring.part], solids[ring.beside], ring.axis, -ring.way)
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
    return tuple(
        agreed(ring, bench.solids)
        for ring in rings(tuple(bench.coming), tuple(bench.there), bench.solids, parts)
        if not any({ring.shaft, ring.part, ring.beside} <= held for held in passed)
    )


def without(
    hold: Sequence[Action | Making], on: Sequence[Ring], bench: Bench
) -> list[Action | Making]:
    """``hold`` without what it does with the small parts, and with each larger one put on."""
    small = {one.part for one in on}
    kept: list[Action | Making] = []
    for one in hold:
        if isinstance(one, Making) or one.do not in _PUTS:
            kept.append(one)
            continue
        ours = bench.ones(one.part)
        to = tuple(name for name in one.to if not set(bench.ones(name)) <= small)
        if to == one.to and not small & set(ours):
            kept.append(one)
            continue
        for name in ours:
            if name in small or not to:
                continue
            kept += _again(one.model_copy(update={"part": name, "to": to}), bench)
    for ring in on:
        if ring.beside not in bench.coming or ring.side is None:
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
    """``did`` with each small part put on in its turn, and what to ask where that is not known."""
    kinds = {**bench.there, **bench.coming}
    parts = {name: bench.parts[kind] for name, kind in kinds.items()}
    found: list[Told] = list(did)
    asks: list[str] = []
    for ring in on:
        said = words(ring, on, parts, bench.coming)
        lines = () if ring.side is None or any(said in one.lines for one in found) else (said,)
        if ring.side is None:
            asks.append(said)
        put = Told(
            f"Put {bench.counted([ring.part])} onto the shaft", lines, "", frozenset({ring.part}),
            do="put_against", to=frozenset(),
        )  # fmt: skip
        turns = [n for n, one in enumerate(found) if _is_on(one, ring.beside)]
        fastens = [n for n, one in enumerate(found) if one.do == "fasten"]
        end = min((n for n in fastens if ring.beside in found[n].parts), default=len(found))
        at = min(turns, default=end) if ring.side == "inner" else max(turns, default=end - 1) + 1
        found.insert(at, put)
    return found, list(dict.fromkeys(asks))


def _is_on(one: Told, name: str) -> bool:
    if one.do == "push_through":
        return name in one.to
    return one.do in _PUTS and name in one.parts - one.to


def set_apart(
    moves: Sequence[Move], on: Sequence[Ring], solids: Mapping[str, Placed]
) -> tuple[Move, ...]:
    """``moves`` with what goes on a shaft in the order of the words, each waiting by itself."""
    turn = [(name, move.start) for move in moves for name in move.instances]
    for ring in on:
        names = [name for name, _ in turn]
        if ring.side is None or ring.part not in names:
            continue
        # What goes on later waits further out.
        near, far = (ring.beside, ring.part) if ring.side == "outer" else (ring.part, ring.beside)
        starts = {name: start.value for name, start in turn}
        if far in starts:
            wait = _out(ring, solids[near], starts.get(near, (0.0, 0.0, 0.0)), solids[far])
            turn[names.index(far)] = (far, position(wait))
        if ring.beside in starts:
            moved = turn.pop(names.index(ring.part))
            at = [name for name, _ in turn].index(ring.beside)
            turn.insert(at + (ring.side == "outer"), moved)
    single = {name for ring in on for name in (ring.part, ring.beside)}
    return _grouped(turn, single)


def _out(ring: Ring, near: Placed, start: Vec, far: Placed) -> Vec:
    """Where ``far`` waits, clear of ``near`` where that waits."""
    axis, way = ring.axis, ring.way
    end, begin = (1, 0) if way > 0 else (0, 1)
    out = [0.0, 0.0, 0.0]
    out[axis] = (
        way * max(0.0, way * start[axis])
        + near.bounds[end][axis]
        - far.bounds[begin][axis]
        + way * CLEAR_MM
    )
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
