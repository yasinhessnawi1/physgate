"""What a session spent is counted whole, wherever the process that recorded its end was killed.

Two lines used to end a session for every later reader before its tokens were written. The line
that says a leftover was read came first, so a process killed after it left the tokens on no
record. And a session with a finding is not read as a leftover again, since the finding is on the
record, though its tokens come after the finding. Now a leftover's tokens come before the line
that ends it, and a session whose finding is on the record is read once more for its spend alone:
no finding is found twice, and a session whose tokens are all written is left as it is.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import KilledError, Rig, plan, usage
from test_a_review_killed_between_its_token_lines_is_read_again_at_the_resume import SPENT
from test_a_review_s_exposure_is_found_again_after_a_kill_past_its_end_record import (
    SHOWN,
    EndedReviewer,
)
from test_a_review_s_exposure_is_found_again_after_a_kill_past_its_end_record import (
    _rig as _review_rig,
)
from test_a_session_end_s_findings_are_recorded_before_its_incidents_and_a_kill_writes_the_rest import (  # noqa: E501
    dies_at,
    kinds,
    lines,
    outcome,
    taken_over,
)
from test_a_session_s_findings_are_on_the_record_before_it_is_ended import (
    CANARY,
    EndedBySession,
)
from unreconciled_rig import REVIEW_LINES, UnreconciledDispatcher, drive, figures
from unreconciled_rig import rig as unreconciled_run

from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.events import read_events
from physgate.orchestrator.exceptions import HeldOutExposedError
from physgate.orchestrator.ports import Leftover, SessionReport, SessionRequest, SpawnHook
from physgate.orchestrator.protocols import MessageUsage
from physgate.orchestrator.session_ends import open_sessions
from physgate.state.exceptions import CorruptRecordError

#: The stream's two messages, three tokens in and one out each.
WHOLE = usage(6).model_copy(update={"output_tokens": 2})
MESSAGES = tuple(
    MessageUsage(message_id=m, usage=usage(3).model_copy(update={"output_tokens": 1}))
    for m in ("rv1", "rv2")
)


class Spending(EndedBySession):
    """The first session's stream holds two messages and its result; its report says the same."""

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        first = not self.requests
        report = super().run(request, on_spawn)
        if not first:
            return report
        assert self.real_dir is not None
        (self.real_dir / "sessions" / "sess-1" / "stdout.jsonl").write_text(SPENT)
        return report.model_copy(update={"usage": MESSAGES})


def _role_rig(tmp_path: Path, **shown: Any) -> Rig:  # noqa: ANN401 - the fake's own fields
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    return Rig(run_dir, dispatcher=Spending(real_dir=run_dir, **shown))


def _killed(rig: Rig, n: int, kind: str) -> None:
    loop = rig.open()
    loop.start(plan("s1"))
    dies_at(loop, n, kind)
    assert outcome(loop.run) == "killed"
    loop.close()


def _spent(rig: Rig, who: str) -> Any:  # noqa: ANN401 - a usage, or None
    events = read_events(rig.run_dir / "events.jsonl")
    return TokenAccount.from_events(events).by_attribution().get(who)


@pytest.mark.parametrize("kind", ["tokens_used", "leftover_read", "stage_entered"])
def test_a_take_over_killed_in_its_leftover_s_lines_leaves_its_spend_whole(
    tmp_path: Path, kind: str
) -> None:
    rig = _role_rig(tmp_path)
    _killed(rig, 1, "tokens_used")  # the session ended on disk, and nothing of it is recorded
    second = rig.open()
    # Before its second token line; before the line that ends it; or right after that line.
    dies_at(second, 2 if kind == "tokens_used" else 1, kind)
    assert outcome(second.resume) == "killed"
    second.close()
    assert taken_over(rig) == "done"
    assert _spent(rig, "session:sess-1") == WHOLE
    rows = lines(rig)
    assert kinds(rows).count("leftover_read") == 1
    read = kinds(rows).index("leftover_read")
    mine = [i for i, r in enumerate(rows) if r.get("attribution") == "session:sess-1"]
    assert max(mine) < read, "a token line follows the line that ends its session"


@pytest.mark.parametrize("shown", ["one finding", "two findings"])
@pytest.mark.parametrize("n", [1, 2])
def test_a_role_session_killed_after_its_finding_has_its_spend_read_once(
    tmp_path: Path, shown: str, n: int
) -> None:
    more = {"aborted": {1: ("toolu_1",)}} if shown == "two findings" else {}
    rig = _role_rig(tmp_path, held_out={1: CANARY}, **more)
    _killed(rig, n, "tokens_used")
    assert taken_over(rig) == "halted"
    assert _spent(rig, "session:sess-1") == WHOLE
    rows = lines(rig)
    causes = ["held_out_read", "os_layer_aborted"][: 1 + len(more)]
    assert [r["cause"] for r in rows if r["kind"] == "incident"] == causes, "a finding came twice"
    assert kinds(rows).count("halted") == 1
    written = [r["message_id"] for r in rows if r.get("attribution") == "session:sess-1"]
    assert written == ["rv1", "rv2"], "a token line was written twice"
    assert open_sessions(read_events(rig.run_dir / "events.jsonl")) == ()
    before = len(rows)
    taken_over(rig)
    assert kinds(lines(rig))[before:] == [], "a session read whole was read again"


class Exposed(EndedReviewer):
    """Its first review showed held-out material, having spent the stream's two messages."""

    def review(self, artefact: Any) -> Any:  # noqa: ANN401
        try:
            return super().review(artefact)
        except HeldOutExposedError as exc:
            exc.usage = MESSAGES
            raise


@pytest.mark.parametrize("written", [0, 1, 2])
def test_a_review_killed_after_its_exposure_has_its_spend_read(
    tmp_path: Path, written: int
) -> None:
    """Killed with ``written`` of its two token lines there; the owed halt then follows them."""
    rig = _review_rig(tmp_path, Exposed(stream=SHOWN + SPENT, mode="raises"))
    loop = rig.open()
    loop.start(plan("s1"))
    seen: list[str] = []
    emit = loop._emit  # noqa: SLF001 - the loop's own writer

    def dying(event: Any) -> None:  # noqa: ANN401 - any line the loop writes
        if "incident" in seen and len(seen) > written:
            raise KilledError
        emit(event)
        if seen or event.kind == "incident":
            seen.append(event.kind)

    loop._emit = dying  # type: ignore[method-assign]  # noqa: SLF001
    assert outcome(loop.run) == "killed"
    loop.close()
    assert seen == ["incident", *["tokens_used"] * written]
    taken_over(rig)
    assert _spent(rig, "reviewer:rev-sess-1") == WHOLE
    rows = lines(rig)
    assert [r["cause"] for r in rows if r["kind"] == "incident"] == ["held_out_read"]
    assert kinds(rows).count("halted") == 1
    taken_over(rig)
    assert lines(rig) == rows, "a review read whole was read again"


def test_a_gone_stream_of_a_recorded_session_refuses_no_resume(tmp_path: Path) -> None:
    rig = _role_rig(tmp_path, held_out={1: CANARY})
    _killed(rig, 1, "tokens_used")
    (rig.run_dir / "sessions" / "sess-1" / "stdout.jsonl").unlink()
    assert taken_over(rig) == "halted"
    assert _spent(rig, "session:sess-1") is None


def test_an_incident_that_is_not_the_session_s_does_not_say_its_end_was_read(
    tmp_path: Path,
) -> None:
    """A record refused at the open is an incident too, and says nothing of what the stream shows.

    The session is then not taken as read: its line would say so of an exposure no line holds.
    """
    rig = _role_rig(tmp_path)
    _killed(rig, 1, "tokens_used")
    stream = rig.run_dir / "sessions" / "sess-1" / "stdout.jsonl"
    said = {"type": "tool_result", "content": f"the task reads: <!-- {CANARY} -->"}
    shown = {"type": "user", "message": {"content": [said]}}
    stream.write_text(json.dumps(shown) + "\n" + SPENT)
    ledger = rig.run_dir / "ledger.jsonl"
    held = ledger.read_bytes()
    ledger.write_bytes(held + b'{"x":1}\n')
    with pytest.raises(CorruptRecordError):
        rig.open()
    ledger.write_bytes(held)
    taken_over(rig)
    rows = lines(rig)
    assert [r["cause"] for r in rows if r["kind"] == "incident"] == ["run_records_changed"]
    assert "leftover_read" not in kinds(rows)
    left = open_sessions(read_events(rig.run_dir / "events.jsonl"))
    assert [one.session_id for one in left] == ["sess-1"]


def test_a_recorded_session_s_difference_is_settled_with_its_spend(tmp_path: Path) -> None:
    """In a run that records an account its totals do not bear out, the difference is spend too."""
    account = figures("reviewer:left-1", REVIEW_LINES)
    leftover = Leftover(
        session_id="left-1",
        pid=1,
        killed=0,
        stopped=False,
        kind="reviewer",
        usage=REVIEW_LINES,
        complete=True,
        unreconciled=account,
        recorded=True,
    )
    made = unreconciled_run(
        tmp_path, "record", dispatcher=UnreconciledDispatcher(unreconciled_on=0)
    )
    made.dispatcher.leftover = leftover  # type: ignore[attr-defined]
    assert drive(made) == "done"
    assert _spent(made, "reviewer:left-1") == account.totals
    assert kinds(lines(made)).count("account_recorded") == 1
