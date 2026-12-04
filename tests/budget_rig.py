"""Runs started as one recorded before a run named its repair budget: it ran under three.

For the rigs and tests whose scripted histories are three attempts long, and the records
committed before the budget was raised to five; a run started now records five on its first
line, and one that records none ran under three (ARCH-030).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from physgate.orchestrator import record
from physgate.orchestrator.budget import BUDGET_BEFORE_RECORDED


@contextmanager
def recorded_before_the_budget() -> Iterator[None]:
    """Every run started inside writes no budget on its first line, so it runs under three."""
    was = record.RUN_BUDGET
    record.RUN_BUDGET = BUDGET_BEFORE_RECORDED
    try:
        yield
    finally:
        record.RUN_BUDGET = was
