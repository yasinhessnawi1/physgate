"""The one refusal the what-if package raises.

It carries its ``kind``, one of :data:`KINDS`, so a caller can tell the refusals apart without
reading the sentence, and a ``context`` mapping like the rest of the system's exceptions.
"""

from __future__ import annotations

from typing import Final

#: The source record is not the bytes its digest names, or cannot be read as sealed.
NOT_THE_SEALED_BYTES: Final = "not_the_sealed_bytes"
#: The bytes are not a series record the format admits.
NOT_A_RECORD: Final = "not_a_record"
#: No model of the register computes a record of this shape.
NO_CODE_MODEL: Final = "no_code_model"
#: A change is not one that can be made: not a number, a name twice, no change given.
NOT_A_CHANGE: Final = "not_a_change"
#: A change names something that is not a parameter the record states and the model reads.
NOT_A_PARAMETER: Final = "not_a_parameter"
#: A changed value's unit is not of the kind the recorded one is.
NOT_THE_UNIT: Final = "not_the_unit"
#: A change leaves the parameter exactly as recorded.
CHANGES_NOTHING: Final = "changes_nothing"
#: A parameter, recorded or changed, lies outside what the model states it holds for.
OUTSIDE_THE_DOMAIN: Final = "outside_the_domain"
#: The model does not reproduce the recorded samples from the record's own inputs.
BASE_CASE_NOT_REPRODUCED: Final = "base_case_not_reproduced"
#: The place to write into is not one a what-if may be written into.
NOT_A_PLACE_TO_WRITE: Final = "not_a_place_to_write"

KINDS: Final = (
    NOT_THE_SEALED_BYTES,
    NOT_A_RECORD,
    NO_CODE_MODEL,
    NOT_A_CHANGE,
    NOT_A_PARAMETER,
    NOT_THE_UNIT,
    CHANGES_NOTHING,
    OUTSIDE_THE_DOMAIN,
    BASE_CASE_NOT_REPRODUCED,
    NOT_A_PLACE_TO_WRITE,
)


class WhatIfRefusedError(Exception):
    """A what-if that cannot be run exactly, and why. Nothing was written."""

    def __init__(self, kind: str, message: str, **context: str) -> None:
        """Store the refusal's ``kind`` and ``context`` alongside the message."""
        super().__init__(message)
        self.kind = kind
        self.context: dict[str, str] = dict(context)
