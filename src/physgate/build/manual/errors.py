"""The one refusal the manual's assembly raises, and how a validation error is put in words."""

from __future__ import annotations

from pydantic import ValidationError


class ManualError(ValueError):
    """The manual cannot be assembled from these inputs; the message names what and why."""


def first_problem(exc: ValidationError) -> str:
    """Where the first validation error is, and what it is."""
    error = exc.errors()[0]
    where = ".".join(str(part) for part in error["loc"]) or "the top level"
    return f"{where}: {error['msg']}"
