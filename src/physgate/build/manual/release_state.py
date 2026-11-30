"""Whether a drawing is released: the answer of the run's approval queue, held to the bytes read.

ARCH-110 asks a person's sign-off on every drawing before it reaches a workshop. The sign-off is
an approve in the approval queue of the run the drawing was made from, bound to the item that
binds the drawing's part and the sha256 of its record's bytes. That queue is the one authority.
A release file beside a drawing is a copy of what the queue held when it was written, and a
session could have written one: this module never reads it, and it releases nothing by itself.

Nothing here reaches the queue. The answer comes in (:class:`Queue`), as the run's directory is
named where the manual is assembled, and is judged here against the bytes the manual read:

- no run named: the queue was not asked, the drawing is not released, and the document says so;
- the queue says released: taken only if the item it read binds this part and exactly the
  sha256 of the record's bytes as the manual read them; an answer about anything else releases
  nothing;
- anything else the queue says (no item, an open item, a reject, an item of older bytes, a
  release file it does not bear out): not released, with the queue's word and its reason.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

#: The words a drawing that is not released is marked with, wherever it is shown.
NOT_RELEASED = "not released, not for manufacture"
#: Why no drawing is released where no run was named.
NOT_ASKED = (
    "no run was named, so the approval queue was not asked; only an approve in the queue of "
    "the run releases a drawing"
)
#: What is said of a release file that lies beside a drawing whose queue was not asked.
FILE_ALONE = "the release file beside the drawing is a copy and releases nothing by itself"
#: The standing of a drawing whose queue was not asked, and of an answer the bytes do not bear.
NOT_ASKED_STANDING = "not_asked"
NOT_BORNE_OUT = "not_borne_out"


class SignedOff(Protocol):
    """The release item the queue read, as far as the manual holds it to a drawing."""

    @property
    def item_id(self) -> str:
        """The item's id."""

    @property
    def part(self) -> str:
        """The part the item binds."""

    @property
    def record_sha256(self) -> str:
        """The sha256 of the record's bytes the item binds."""


class Standing(Protocol):
    """What the run's approval queue says of one drawing."""

    @property
    def released(self) -> bool:
        """Whether the queue says the drawing is released."""

    @property
    def standing(self) -> str:
        """The queue's word for where the drawing stands."""

    @property
    def why(self) -> str:
        """Why, in a sentence."""

    @property
    def sign_off(self) -> SignedOff | None:
        """The item that binds this part and these bytes, where the queue holds one."""


@dataclass(frozen=True)
class Queue:
    """The approval queue of the run named: the run's id, and how it is asked about a record."""

    run_id: str
    #: Asked with the place of a drawing's record in the folder; answers for its bytes there.
    ask: Callable[[Path], Standing]


@dataclass(frozen=True)
class Release:
    """A drawing's release state, where it stands in a word, and the reason in words."""

    released: bool
    standing: str
    reason: str
    item: str | None


def release_of(
    part: str, record_sha256: str, answer: Standing | None, *, run_id: str, file_beside: bool
) -> Release:
    """The release state of the drawing of ``part`` whose record's bytes have ``record_sha256``.

    ``answer`` is what the queue of run ``run_id`` said of it, or ``None`` where no run was
    named; ``file_beside`` says whether a release file lies beside the record.
    """
    if answer is None:
        reason = f"{NOT_ASKED}; {FILE_ALONE}" if file_beside else NOT_ASKED
        return Release(False, NOT_ASKED_STANDING, reason, None)
    signed = answer.sign_off
    item = None if signed is None else signed.item_id
    if not answer.released:
        said = answer.standing.replace("_", " ")
        reason = f"the approval queue says {said}: {answer.why}"
        return Release(False, answer.standing, reason, item)
    if (
        answer.standing != "released"
        or signed is None
        or signed.part != part
        or signed.record_sha256 != record_sha256
    ):
        reason = (
            "the approval queue's answer is not of an item that binds this part and exactly "
            "this record's bytes"
        )
        return Release(False, NOT_BORNE_OUT, reason, item)
    reason = (
        f"an approve in the approval queue of run {run_id} is bound to item {signed.item_id}, "
        "which binds exactly this record's bytes"
    )
    return Release(True, "released", reason, signed.item_id)
