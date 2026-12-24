"""The form of the assembly's answer, and what is found to be wrong with one."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from pydantic import Field

from physgate.build.guide.schema import Front, Id
from physgate.build.guide.writer.actions import Action
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.notes import Pointed


class Step(_Held):
    """One step of the assembly: the parts it brings, and what to do with them, in order."""

    #: The parts the step brings, in the order they go on: a part's id for all of it that is
    #: left, or one placed part's own id. A part without a place may be named too: the step then
    #: tells of it. Screws, nuts and washers come with the joint they are for, named or not.
    brings: Annotated[tuple[Id, ...], Field(max_length=200)]
    actions: Annotated[tuple[Action, ...], Field(max_length=8)] = ()
    #: The lines of the design's own documents that a builder has to know at this step. More than a
    #: step shows cost no try: the program leaves the rest out, and says so.
    notes: Annotated[tuple[Pointed, ...], Field(max_length=100)] = ()


class Assembly(_Held):
    """The steps, and which way the build goes where it has a front."""

    front: Front | None = None
    steps: Annotated[tuple[Step, ...], Field(min_length=1, max_length=40)]


@dataclass(frozen=True)
class Ordered:
    """An answer whose parts are known: what each step brings, and tells of without a place."""

    given: Assembly
    brings: list[list[str]]
    told: dict[str, int]


@dataclass(frozen=True)
class Fault:
    """One thing that does not hold: in which step, and why, for the AI that gave it."""

    at: int
    why: str
    #: Which of the step's actions it is about.
    action: int | None = None
    #: The part that comes too early, and the step it can come in; none for one after them all.
    part: str | None = None
    to: int | None = None


class StepTooLongError(ValueError):
    """A step says more than its card has room for."""

    def __init__(self, at: int, why: str) -> None:
        """Keep which step it is."""
        super().__init__(f"step {at + 1} {why}: split it into two or more")
        self.at = at
