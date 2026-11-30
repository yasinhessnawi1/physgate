"""Whether a drawing is released, read from the release record beside it, and never assumed.

ARCH-110 asks a person's sign-off on every drawing before it reaches a workshop. The sign-off is
not in the drawing's record (signing would change the bytes the sign-off binds), so a release is
a file of its own beside the record, ``<part>.release.json``: the sha256 of the drawing record's
bytes it releases, the approval queue's item that decided it, and the decision. This module reads
only those three fields, and the release command's writer is the authority on the file; a field
it adds is no concern of the manual's.

A drawing is released only when that file is there, names this record's bytes exactly and the
decision is an approve. No file, a reject, or a release of another version of the record: not
released, and the document says which. A file that is there and cannot be read so is refused:
it is an input the manual would otherwise pass over in silence.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from physgate.build.manual.errors import ManualError, first_problem

#: The words a drawing that is not released is marked with, wherever it is shown.
NOT_RELEASED = "not released, not for manufacture"


class _Read(BaseModel):
    """The fields of the release record read here; the release command's file may hold more."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)

    drawing_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    item: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
    decision: Literal["approve", "reject"]


@dataclass(frozen=True)
class Release:
    """A drawing's release state, and the reason in words."""

    released: bool
    reason: str
    item: str | None


def release_of(record_bytes: bytes, release_bytes: bytes | None, name: str) -> Release:
    """The release state of the drawing whose record is ``record_bytes``.

    ``release_bytes`` is the release record beside it, read from the file ``name``, or ``None``
    where there is none.

    Raises:
        ManualError: a release record is there and is not one this manual reads.
    """
    if release_bytes is None:
        return Release(False, "no release record is beside the drawing", None)
    try:
        held = _Read.model_validate_json(release_bytes)
    except ValidationError as exc:
        msg = f"{name} is not a release record this manual reads ({first_problem(exc)})"
        raise ManualError(msg) from None
    if held.drawing_sha256 != hashlib.sha256(record_bytes).hexdigest():
        return Release(False, "its release names another version of the drawing", held.item)
    if held.decision != "approve":
        return Release(False, f"item {held.item} rejected it", held.item)
    return Release(True, f"released by an approve on item {held.item}", held.item)
