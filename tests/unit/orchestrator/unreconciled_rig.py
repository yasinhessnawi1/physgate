"""A run whose session's or review's account its binary's totals do not bear out.

The figures stand in for what the account's check reads (``accounting.reconcile``): the totals
exceed the counted lines by a difference no boundary explains. The run's ``accounting_mismatch``
says whether that halts it or is recorded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan, usage

from physgate.orchestrator.events import read_events
from physgate.orchestrator.exceptions import UnreconciledError
from physgate.orchestrator.ports import Leftover, SessionReport
from physgate.orchestrator.protocols import (
    MessageUsage,
    ReviewResult,
    UnreconciledAccount,
    Usage,
)

ZERO = Usage(
    input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0
)
DIFFERENCE = Usage(
    input_tokens=5, output_tokens=3, cache_read_input_tokens=900, cache_creation_input_tokens=40
)
REASON = "the binary's totals are not the lines and what the compactions could spend"


def plus(*usages: Usage) -> Usage:
    return Usage(
        input_tokens=sum(u.input_tokens for u in usages),
        output_tokens=sum(u.output_tokens for u in usages),
        cache_read_input_tokens=sum(u.cache_read_input_tokens for u in usages),
        cache_creation_input_tokens=sum(u.cache_creation_input_tokens for u in usages),
    )


def figures(
    attribution: str,
    lines: tuple[MessageUsage, ...],
    *,
    short: bool = False,
    explained: bool = True,
) -> UnreconciledAccount:
    """The figures of an account whose totals exceed its lines by :data:`DIFFERENCE`.

    ``short``: totals less than the lines in a class, which no line settles. ``explained``: the
    stream shows a boundary whose own context size covers the difference; else none at all.
    """
    counted = plus(*(m.usage for m in lines))
    totals = plus(counted, DIFFERENCE)
    if short:
        totals = totals.model_copy(update={"output_tokens": 0})
    return UnreconciledAccount(
        totals=totals,
        lines=counted,
        cut=ZERO,
        compactions=1 if explained else 0,
        pre_tokens=(990_000,) if explained else (),
        reason=REASON,
        session_id=attribution.split(":", 1)[1],
        attribution=attribution,
        seal_sha256="c" * 64,
    )


#: A role session's lines, as the fake dispatcher reports them for its first call.
ROLE_LINES = (
    MessageUsage(message_id="m1a", usage=usage(10)),
    MessageUsage(message_id="m1b", usage=usage(20)),
)


@dataclass
class UnreconciledDispatcher(FakeDispatcher):
    """The first session's account is unreconciled; ``leftover`` is found by the next resume."""

    short: bool = False
    explained: bool = True
    leftover: Leftover | None = None
    unreconciled_on: int = 1

    def run(self, request: Any, on_spawn: Any = None) -> SessionReport:  # noqa: ANN401
        report = super().run(request, on_spawn)
        if len(self.requests) != self.unreconciled_on:
            return report
        account = figures(
            f"session:{report.session_id}", ROLE_LINES, short=self.short, explained=self.explained
        )
        return report.model_copy(update={"account_unreconciled": account})

    def stop_leftovers(self) -> list[Leftover]:
        found, self.leftover = self.leftover, None
        return [found] if found is not None else []


REVIEW_LINES = (MessageUsage(message_id="r1", usage=usage(7)),)


@dataclass
class UnreconciledReviewer(FakeReviewer):
    """The first review's account is unreconciled: raised under halt, carried under record."""

    record: bool = False
    explained: bool = True
    calls: list[int] = field(default_factory=list)

    def review(self, artefact: Any) -> ReviewResult:  # noqa: ANN401
        result = super().review(artefact)
        self.calls.append(len(self.seen))
        if len(self.seen) != 1:
            return result
        account = figures(f"reviewer:{result.session_id}", REVIEW_LINES, explained=self.explained)
        if self.record:
            return result.model_copy(update={"usage": REVIEW_LINES, "unreconciled": account})
        raise UnreconciledError(REASON, account=account, lines=REVIEW_LINES)


def rig(
    tmp_path: Path,
    mode: str,
    *,
    dispatcher: FakeDispatcher | None = None,
    reviewer: FakeReviewer | None = None,
) -> Rig:
    made = Rig(
        tmp_path,
        dispatcher=dispatcher or UnreconciledDispatcher(),
        reviewer=reviewer or FakeReviewer(),
        config_overrides={"accounting_mismatch": mode},
    )
    loop = made.open()
    loop.record.start(plan("s1"))
    loop.close()
    return made


def drive(made: Rig, *, resume: bool = False) -> str:
    loop = made.open()
    try:
        return (loop.resume() if resume else loop.run()).kind
    finally:
        loop.close()


def kinds(tmp_path: Path) -> list[str]:
    return [e.kind for e in read_events(tmp_path / "events.jsonl")]
