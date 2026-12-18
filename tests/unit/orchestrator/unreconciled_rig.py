"""A run whose session's or review's account its binary's totals do not bear out.

The figures stand in for what the account's check reads (``accounting.reconcile``): the totals
exceed the counted lines by a difference no boundary explains. The run's ``accounting_mismatch``
says whether that halts it or is recorded.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from loop_fakes import FakeDispatcher, FakeReviewer, Rig, plan, usage

from physgate.orchestrator.accounting import reconcile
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
REASON = "the per-message account differs from the binary's own totals"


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
    boundary: bool = False,
) -> UnreconciledAccount:
    """The figures the account's own check refuses for totals past ``lines`` by a difference.

    Read through the real check (``accounting.reconcile``), never written by hand, so every
    figure here is one a run can meet. ``short``: totals less than the lines in a class, which no
    line settles. ``boundary``: the stream shows a boundary whose own context size is smaller than
    the difference; else none at all. Neither is explained by the session's own stream.
    """
    counted = plus(*(m.usage for m in lines))
    totals = plus(counted, DIFFERENCE)
    if short:
        totals = totals.model_copy(update={"output_tokens": 0})
    result = {
        "type": "result",
        "modelUsage": {
            "claude-sonnet-5": {
                "inputTokens": totals.input_tokens,
                "outputTokens": totals.output_tokens,
                "cacheReadInputTokens": totals.cache_read_input_tokens,
                "cacheCreationInputTokens": totals.cache_creation_input_tokens,
            }
        },
    }
    try:
        reconcile(
            result,
            lines,
            compactions=1 if boundary else 0,
            message_id="compaction-1",
            pre_tokens=(BOUNDARY_SIZE,) if boundary else (),
        )
    except UnreconciledError as exc:
        return exc.account.model_copy(
            update={
                "session_id": attribution.split(":", 1)[1],
                "attribution": attribution,
                "seal_sha256": STREAM_SEAL,
            }
        )
    msg = "the totals were reconciled; the rig's figures are an account the check refuses"
    raise AssertionError(msg)


#: The bytes a session's stream holds in the rig, and the seal its figures carry: a resolution
#: reads the stream again and holds it to the seal.
STREAM_BYTES = b'{"type":"result"}\n'
STREAM_SEAL = hashlib.sha256(STREAM_BYTES).hexdigest()

#: A boundary's own context size, smaller than :data:`DIFFERENCE`'s input classes.
BOUNDARY_SIZE = 500


#: A role session's lines, as the fake dispatcher reports them for its first call.
ROLE_LINES = (
    MessageUsage(message_id="m1a", usage=usage(10)),
    MessageUsage(message_id="m1b", usage=usage(20)),
)


@dataclass
class UnreconciledDispatcher(FakeDispatcher):
    """The first session's account is unreconciled; ``leftover`` is found by the next resume."""

    short: bool = False
    boundary: bool = False
    leftover: Leftover | None = None
    unreconciled_on: int = 1

    def run(self, request: Any, on_spawn: Any = None) -> SessionReport:  # noqa: ANN401
        report = super().run(request, on_spawn)
        if len(self.requests) != self.unreconciled_on:
            return report
        account = figures(
            f"session:{report.session_id}", ROLE_LINES, short=self.short, boundary=self.boundary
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
    boundary: bool = False
    calls: list[int] = field(default_factory=list)

    def review(self, artefact: Any) -> ReviewResult:  # noqa: ANN401
        result = super().review(artefact)
        self.calls.append(len(self.seen))
        if len(self.seen) != 1:
            return result
        account = figures(f"reviewer:{result.session_id}", REVIEW_LINES, boundary=self.boundary)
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
