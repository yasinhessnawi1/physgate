"""A component's close-out: what the manual says of one component beyond the run's own records.

No writer in a run produces a close-out today: a role's session leaves its module's files, the
run's event log names the plan's components and a person's decision on each, and nothing records
how a component is assembled or what a builder should know of it. So the layout is fixed here,
small and closed, and a run's records map onto it as the package's docstring says.

A component need not have one: the manual then says no notes and no order are recorded for it.
Where there is one, it is ``closeouts/<node id>.json``:

- ``component``: the plan's node id of the component, the file's own name without ``.json``;
- ``drawings``: the drawings of the component's parts, by part name; each is the folder
  ``drawings/<part>/`` holding ``<part>.drawing.json`` and the SVG that record names;
- ``netlists``: the wiring definitions the component's module made, by name; each is
  ``wiring/<name>.net``, the netlist the circuit helper writes. Where two modules export one
  name, that is the module's name, ``--`` and the netlist's own, as the folder holds it;
- ``steps``: the assembly steps the design states for the component, or ``null`` where it
  states none. A step's ``after`` names the steps it follows; that is the only order a step
  carries, and the list's own order says nothing;
- ``notes``: what a builder should know of the component, in the design's words.

Every text is bounded and holds no control character, so a note cannot reach past its line in
the document.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.build.manual.errors import ManualError, first_problem

#: The layout's version. A reader that meets another number does not guess.
SCHEMA = 1
#: The most bytes a close-out may hold before it is read.
MAX_CLOSEOUT_BYTES = 256 << 10
#: The longest note and step text, in characters.
MAX_TEXT_CHARS = 2000
#: The most notes, steps, drawings or netlists one close-out may name.
MAX_ITEMS = 64

#: A plan's node id, as the design-state graph spells one.
NodeId = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$", max_length=128)
]
#: A part's name, as the geometry helper and the drawing record spell it.
PartName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
#: A step's id: unique across the whole design.
StepId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
#: A text in the design's words: printable, one line, bounded.
Words = Annotated[
    str,
    StringConstraints(
        min_length=1, max_length=MAX_TEXT_CHARS, pattern=r"^[^\x00-\x1f\x7f-\x9f\u2028\u2029]+$"
    ),
]


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Step(_Closed):
    """One assembly step the design states, and the steps it follows."""

    id: StepId
    text: Words
    after: Annotated[tuple[StepId, ...], Field(max_length=MAX_ITEMS)] = ()


class CloseOut(_Closed):
    """One component's close-out."""

    schema_: Literal[1] = Field(alias="schema")
    kind: Literal["component close-out"]
    component: NodeId
    drawings: Annotated[tuple[PartName, ...], Field(max_length=MAX_ITEMS)]
    netlists: Annotated[tuple[PartName, ...], Field(max_length=MAX_ITEMS)]
    #: ``None``: the design states no step for this component. An empty list is refused, so
    #: "no step" is never written two ways.
    steps: Annotated[tuple[Step, ...], Field(min_length=1, max_length=MAX_ITEMS)] | None
    notes: Annotated[tuple[Words, ...], Field(max_length=MAX_ITEMS)]


def _unique(names: tuple[str, ...], what: str, component: str) -> None:
    if len(set(names)) != len(names):
        msg = f"the close-out of {component} names one of its {what} twice"
        raise ManualError(msg)


def parse_closeout(data: bytes, name: str) -> CloseOut:
    """The close-out in ``data``, read from the file ``name``.

    Raises:
        ManualError: it is not a close-out of this layout, or names one thing twice.
    """
    try:
        closeout = CloseOut.model_validate_json(data)
    except ValidationError as exc:
        msg = f"{name} is not a close-out of this layout ({first_problem(exc)})"
        raise ManualError(msg) from None
    _unique(closeout.drawings, "drawings", closeout.component)
    _unique(closeout.netlists, "netlists", closeout.component)
    for step in closeout.steps or ():
        _unique(step.after, f"step {step.id}'s predecessors", closeout.component)
    return closeout
