"""Where a design's own documents say more of a step, by their file and lines.

An AI says where such lines stand: the file, the first and the last. It writes no word of them, and
no word of them reaches the guide. A note can put a battery back in, lose the condition that stands
in the paragraph after it, or call a step optional, and no rule on its words is known to catch every
one. So its reader is told that the lines are there and where, and what the program knows of their
dangers in its own sentences (:mod:`physgate.build.guide.hazards`).
"""

from __future__ import annotations

from collections.abc import Collection

from physgate.build.guide.schema import FromRun, LineNumber, Unshown
from physgate.build.guide.writer.facts import _Held
from physgate.build.guide.writer.work import Sources


class Pointed(_Held):
    """Lines of a document that a builder must know, by their numbers."""

    file: str
    # A line that is not there costs the note, and never the answer.
    first: int
    last: int


class NotThereError(ValueError):
    """There are no such lines, so nobody can be sent to them."""


def pointer(sources: Sources, one: Pointed, shown: Collection[str]) -> Unshown:
    """Where the lines are that ``one`` points at, for the reader of the step.

    ``shown`` are the files that the one who points was given.

    Raises:
        NotThereError: they are no lines it was shown.
    """
    if one.file not in shown:
        msg = f"{one.file} is no document that this prompt shows"
        raise NotThereError(msg)
    if not 1 <= one.first <= one.last <= len(sources.lines(one.file)):
        msg = f"the design has no lines {one.first} to {one.last} of {one.file}"
        raise NotThereError(msg)
    first, last = (LineNumber(value=at, unit="line") for at in (one.first, one.last))
    return Unshown(source=FromRun(kind="run", file=one.file), first=first, last=last)
