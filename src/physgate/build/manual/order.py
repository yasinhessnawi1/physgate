"""The assembly order, derived only from what the close-outs state, and never invented.

A step's ``after`` is the only order a close-out states. From those the steps are put in stages:
a step's stage is one more than the latest stage of the steps it follows, and a step that
follows none is in the first. Steps in one stage have no order stated between them, and the
document says so rather than number them. A component whose close-out states no step is named
as one whose order the design does not state. If no close-out states a step, there is no order
to derive, and the document says only that. A component with no close-out is another case and
is kept apart: nothing was recorded of it, which is not the design stating that it has no step.

A step that follows a step no close-out states, follows itself, or is part of a cycle is refused:
an order with a hole or a loop in it is no order a builder can follow.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from physgate.build.manual.errors import ManualError

if TYPE_CHECKING:
    from physgate.build.manual.closeout import CloseOut, Step

#: What the document says where the design states no order.
NOT_STATED = "order not stated by the design"
#: What it says of a component with no close-out: nothing recorded, which states nothing.
NOT_RECORDED = "order not recorded"


@dataclass(frozen=True)
class Placed:
    """One step, the component whose close-out states it, and the steps it follows."""

    component: str
    step: Step


@dataclass(frozen=True)
class Order:
    """The stages of the steps the design states, and the components it states none for."""

    stages: tuple[tuple[Placed, ...], ...]
    unstated: tuple[str, ...]
    #: The components with no close-out: no record says whether they have a step.
    unrecorded: tuple[str, ...] = ()


def order_of(closeouts: tuple[CloseOut, ...], unrecorded: tuple[str, ...] = ()) -> Order:
    """The stages of every stated step, in the order of ``closeouts`` within a stage.

    ``unrecorded`` names the components that have no close-out.

    Raises:
        ManualError: two steps share an id, a step follows one no close-out states or itself,
            or the steps follow one another in a cycle.
    """
    steps: dict[str, Placed] = {}
    for closeout in closeouts:
        for step in closeout.steps or ():
            if step.id in steps:
                msg = (
                    f"the step id {step.id} is stated by {steps[step.id].component} and by "
                    f"{closeout.component}: a step's id names one step"
                )
                raise ManualError(msg)
            steps[step.id] = Placed(closeout.component, step)
    for placed in steps.values():
        for earlier in placed.step.after:
            if earlier == placed.step.id:
                msg = f"the step {earlier} of {placed.component} follows itself"
                raise ManualError(msg)
            if earlier not in steps:
                msg = (
                    f"the step {placed.step.id} of {placed.component} follows {earlier}, "
                    "which no close-out states"
                )
                raise ManualError(msg)
    stage: dict[str, int] = {}
    left = dict(steps)
    while left:
        ready = [key for key, placed in left.items() if all(e in stage for e in placed.step.after)]
        if not ready:
            msg = f"the steps {', '.join(sorted(left))} follow one another in a cycle"
            raise ManualError(msg)
        for key in ready:
            stage[key] = 1 + max((stage[e] for e in left[key].step.after), default=0)
            del left[key]
    count = max(stage.values(), default=0)
    stages = tuple(
        tuple(placed for key, placed in steps.items() if stage[key] == number)
        for number in range(1, count + 1)
    )
    unstated = tuple(one.component for one in closeouts if one.steps is None)
    return Order(stages=stages, unstated=unstated, unrecorded=unrecorded)
