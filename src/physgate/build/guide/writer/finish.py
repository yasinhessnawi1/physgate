"""The last of the guide, by code: ways in, cameras, the build pulled apart, cables, warnings.

An author says which parts a step brings, and in which words. Everything that is seen of it is
found here from the solids, so no angle and no distance is ever an author's.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from physgate.build.guide.cutting import with_cells_out
from physgate.build.guide.schema import (
    ArrangedAfter,
    AssemblyStep,
    Cable,
    Drawing,
    Guide,
    Length,
    Move,
)
from physgate.build.guide.shafts import passes_both, rings
from physgate.build.guide.solids import Placed, plus, turned
from physgate.build.guide.warnings import warned
from physgate.build.guide.writer.catalogue import CATALOGUE, Entry
from physgate.build.guide.writer.meshes import middle_of
from physgate.build.guide.writer.places import Resolved, fit_of
from physgate.build.guide.writer.rings import set_apart
from physgate.build.guide.writer.views import (
    End,
    Room,
    body_in,
    cable_between,
    camera_of,
    moves_in,
    pulled_apart,
)

#: How much more of a declared fit two parts may share on the way in than in their place.
ON_THE_WAY_MM3 = 10.0
LEAST_SHARED_MM3 = 1.0
CABLE_MM = 1.2
#: Parts that are stretched over what is in their way, so that no straight way in is needed.
STRETCHES = frozenset({"o_ring"})


def _drawings(resolved: Resolved) -> dict[str, Drawing | None]:
    return {one.id: None if one.drawn is None else one.drawn.name for one in resolved.parts}


def on_the_way(resolved: Resolved) -> Callable[[str, str], float]:
    """How much two placed parts may share while one of them comes in."""
    kinds = {one.id: one.part for one in resolved.instances}
    drawing = _drawings(resolved)

    def allowed(one: str, other: str) -> float:
        fit = fit_of(drawing[kinds[one]], drawing[kinds[other]])
        return LEAST_SHARED_MM3 if fit is None else fit[0] + ON_THE_WAY_MM3

    return allowed


def with_views(
    guide: Guide, resolved: Resolved, brings: Sequence[Sequence[str]]
) -> tuple[Guide, tuple[str, ...]]:
    """``guide`` with its steps' pictures, and the steps no camera shows whole.

    ``brings`` is the placed parts each step brings, in the order they come in.
    """
    kinds = {one.id: one.part for one in resolved.instances}
    drawing = _drawings(resolved)
    allowed = on_the_way(resolved)
    resolved_parts = {one.id: one for one in resolved.parts}
    there: dict[str, Placed] = {}
    steps: list[AssemblyStep] = []
    unseen: list[str] = []
    moves: list[tuple[Move, ...]] = []
    for step, names in zip(guide.assembly, brings, strict=True):
        # Where a step works on one thing, what lies beside it is neither seen nor in the way.
        here = {name: one for name, one in there.items() if name not in step.aside}
        coming, blocked = moves_in(names, here, resolved.solids, kinds, allowed)
        parts = {name: resolved_parts[kinds[name]] for name in (*here, *names)}
        on = [
            ring
            for ring in rings(names, tuple(here), resolved.solids, parts)
            if not passes_both(step.text, ring, parts, names)
        ]
        coming = set_apart(coming, on, resolved.solids)
        blocked = tuple(one for one in blocked if drawing[kinds[one]] not in STRETCHES)
        there |= {name: resolved.solids[name] for name in names}
        # What was put together beside the build goes on before the parts of this step do.
        joined = tuple(
            body_in(move.instances, here, resolved.solids, allowed) for move in step.moves
        )
        here |= {name: resolved.solids[name] for name in names}
        changed: dict[str, object] = {"arrivals": coming, "blocked": blocked, "moves": joined}
        small = [ring.part for ring in on if ring.side is not None and ring.part in names]
        if here:
            camera, whole = camera_of(step.id, coming, here, kinds, joined, small)
            changed["camera"] = camera
            if not whole:
                unseen.append(step.id)
        moves.append(coming)
        steps.append(step.model_copy(update=changed))
    # What goes in after the last step, with the battery, is there in the finished build.
    late = [one.id for one in guide.instances if one.id not in there]
    moves.append(moves_in(late, there, resolved.solids, kinds, allowed)[0])
    apart = pulled_apart(moves, resolved.solids)
    placed = tuple(one.model_copy(update={"apart": apart.get(one.id)}) for one in guide.instances)
    return guide.model_copy(update={"assembly": tuple(steps), "instances": placed}), tuple(unseen)


def _entry(resolved: Resolved, part: str) -> Entry | None:
    number = resolved.numbers.get(part)
    return next((entry for (_, known), entry in CATALOGUE.items() if known == number), None)


def _end(name: str, resolved: Resolved, part: str) -> End:
    """Where a wire leaves a placed part: its own leads, or the middle of its top."""
    solid, entry = resolved.solids[name], _entry(resolved, part)
    if entry is not None and entry.leaves is not None:
        at = plus(turned(solid.turn, entry.leaves.at), solid.at)
        return End(at, turned(solid.turn, entry.leaves.way))
    x, y, _ = middle_of(solid.bounds)
    return End((x, y, solid.bounds[1][2]), (0.0, 0.0, 1.0))


def with_cables(guide: Guide, resolved: Resolved) -> Guide:
    """``guide`` with one cable for each pair the wiring joins and the design places.

    A pair is drawn only where one placed part is each side: of two motors of one kind, nothing
    tells which the wiring means. A cable no way is found for is left out: it is a picture only.
    So is the battery's: it is not there in any step.
    """
    of_part: dict[str, list[str]] = {}
    for one in guide.instances:
        of_part.setdefault(one.part, []).append(one.id)
    when = {
        name: at
        for at, step in enumerate(guide.assembly)
        for move in step.arrivals
        for name in move.instances
    }
    # No wire is drawn to a part that lies beside the build and is in no picture.
    for at, held in enumerate(guide.assembly[:-1]):
        when.update({name: max(when[name], at + 1) for name in held.aside if name in when})
    counts = {part: resolved.numbers.get(part) for part in of_part}
    alone = {
        part: names[0]
        for part, names in of_part.items()
        if len(names) == 1
        and names[0] in when
        and (counts[part] is None or list(counts.values()).count(counts[part]) == 1)
    }
    pairs = {
        frozenset((alone[a], alone[b])): (alone[a], alone[b], a, b, one)
        for one in guide.wiring
        for a, b in [(one.left_part, one.right_part)]
        if a is not None and b is not None and a != b and a in alone and b in alone
    }
    if not pairs:
        return guide
    room = Room(resolved.solids.values())
    cables: list[Cable] = []
    for start, end, a, b, step in pairs.values():
        points = cable_between(room, _end(start, resolved, a), _end(end, resolved, b))
        if points is None:
            continue
        cables.append(
            Cable(
                source=ArrangedAfter(kind="arranged_after_the_run"),
                id=f"cable_{step.id}"[:64],
                name=step.title,
                colour=step.wires[0].colour,
                width=Length(value=CABLE_MM, unit="mm"),
                points=points,
                step=guide.assembly[max(when[start], when[end])].id,
            )
        )
    return guide.model_copy(update={"cables": tuple(cables)})


def finished(
    guide: Guide, resolved: Resolved, brings: Sequence[Sequence[str]]
) -> tuple[Guide, tuple[str, ...]]:
    """``guide`` with its pictures, its cables and the warnings the table asks of it."""
    seen, unseen = with_views(guide, resolved, brings)
    return with_cells_out(warned(with_cables(seen, resolved))), unseen
