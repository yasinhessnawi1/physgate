"""A person resolves a managed-settings incident at a terminal, and the record says so.

A run's sessions are each held to the policy limits its decomposition call received. Limits that
differ halt the run as a ``managed_settings_changed`` incident: the account's side can change
them, and they are applied with no trace the hooks see. A provider's rollout that makes the
account stricter is such a change too, and without a way to resolve it every run that spans one
is lost. So a person resolves it, by ``physgate incident resolve``:

- it is refused unless a person is at a terminal (:func:`require_interactive`, the promotion
  command's own check), and nothing here offers a way around it;
- it is taken only on the halt of one ``managed_settings_changed`` incident that is a change of
  the policy limits and nothing else, whichever session saw it first: a role session, a review,
  or a session a resume took up. The incident's line names that session and the limits it
  received; a line from before it did is held to its session's end line. Other managed settings,
  another catalog, other flags, or an incident beside it, are not resolved here;
- it shows the change by key and value, read from the two files the record names, each held to
  its digest; a value that is not a flag, a number or null is shown by its kind and size only;
- it records who resolved it, why, both digests and the change, once the person types ``yes``.

The resume then accepts the run, and every later session is held to the new limits. A review that
ran under them before they were accepted gave no verdict, and runs again. The baseline moves by
that line alone; the replay refuses a resolution the record does not support.
A change that only adds restrictions set to ``allowed: false`` is resolved by the owner's rule
as the session ends, recorded the same way with ``by: "rule"``, and never halts the run.

The same command, with the same gate, takes the halt of one ``account_unreconciled`` incident:
a session's account its binary's totals did not bear out, on a stream the runtime alone wrote.
It shows the session, its stream's seal, the totals, the counted lines, the cut responses kept
apart, each boundary's context size and the difference, and, once the person types ``yes``,
writes the difference as a token line of its own (so the account equals the binary's totals)
and the resolution bound to the incident's figures. A difference the totals fall short of in any
class is no line, and is not resolved here.

The same command, with the same gate, releases a run stopped in a session's first seconds: the
halt of one ``start_unrecorded`` incident. The session's first hook writes the record a resume
compares with, and here it is missing. It is taken only for a session the record shows spawned
under the sandbox, and only while the session's files still show nothing of a start (they are read
again, now). A session that removed its own record leaves the same gap, so a person is told that
and decides. The policy limits do not move, and the attempt starts again with a new session.

``trajectory_tampered`` is never resolved: a stream
something else wrote is not an account to settle. Nor is ``foreign_journal_line``: the record holds
at most a fingerprint of what the graph journal held, never the bytes, and no command holds a
journal that was put back to it. That halt is final, and a new run starts from the plan.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Literal, NamedTuple

from physgate.knowledge.promote import PromotionError, require_interactive
from physgate.orchestrator.accounting import UNRECONCILED_LINE, unreconciled_words
from physgate.orchestrator.dispatch import why_not_unstarted
from physgate.orchestrator.events import RULE, AccountResolved, IncidentResolved, TokensUsed
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.managed import (
    PolicyEntry,
    UnshowableKeyError,
    diff_lines,
    policy_diff,
    read_limits,
    session_limits,
)
from physgate.orchestrator.protocols import UnreconciledAccount, Usage
from physgate.orchestrator.record import RunRecord
from physgate.orchestrator.replay import RunState
from physgate.orchestrator.review_root_record import (
    recorded_review_root,
    review_limits,
    run_limits,
)
from physgate.orchestrator.run_config import load_run_config

#: What a person types to record the resolution once the change is shown.
YES = "yes"


class Proposed(NamedTuple):
    """The resolution a halted run's record supports, before anyone confirms it."""

    subtask_id: str | None
    session_id: str
    old_sha256: str | None
    new_sha256: str | None
    changes: tuple[PolicyEntry, ...]
    omitted: int
    #: The incident's own words, which are the policy-limits check's for these two digests.
    detail: str
    #: What kind of session saw the change.
    kind: Literal["session", "review", "leftover"]
    #: For a role session: whether its end line is on the record, so its work is judged.
    ended: bool


def proposed(state: RunState, run_dir: Path) -> Proposed:
    """The change a person would resolve on the run ``state`` replays, read from its files.

    Raises:
        RunStateError: the run is not halted on one ``managed_settings_changed`` incident that is
            a change of the policy limits alone (:meth:`RunState.limits_seen`), it is resolved
            already, or either set of limits is not on disk as the record names it.
    """
    halted, incident = state.halted, state.incident
    if (
        halted is None
        or halted.reason != "incident"
        or incident is None
        or incident.cause != "managed_settings_changed"
        or state.open_incidents != [incident]
    ):
        msg = (
            "only a run halted on one managed-settings incident, on one unreconciled account, "
            "or on one session stopped before its first hook, is resolved here"
        )
        raise RunStateError(msg, halted=halted.detail if halted else "not halted")
    if state.halt_resumable():
        msg = "the incident is resolved already; resume the run"
        raise RunStateError(msg, detail=halted.detail)
    seen, old = state.limits_seen(), state.policy_baseline
    if seen is None:
        msg = (
            "the incident names no session that saw other limits and nothing else: either other "
            "managed settings changed, or what the session received is not certain, or an "
            "earlier version wrote the line without the session. This command does not resolve "
            "it, and the run cannot be resumed"
        )
        raise RunStateError(msg, detail=incident.detail)
    session_id, new = seen
    kind = incident.limits.kind if incident.limits is not None else "session"
    before = None if old is None else run_limits(run_dir, old, state.reviews_limits)
    if new is None:
        after = None
    elif kind == "review":
        after = review_limits(run_dir, session_id, new)
    else:
        after = read_limits(session_limits(run_dir, session_id), new)
    if (old is not None and before is None) or (new is not None and after is None):
        msg = "the policy limits the record names are not on disk as it names them"
        raise RunStateError(msg, baseline=str(old), session=session_id, found=str(new))
    try:
        changes, omitted = policy_diff(before, after)
    except UnshowableKeyError as exc:
        msg = "the policy limits hold a key that cannot be shown as written: not resolved here"
        raise RunStateError(msg, reason=str(exc)) from None
    sub = state.subtasks.get(incident.subtask_id or "")
    return Proposed(
        incident.subtask_id,
        session_id,
        old,
        new,
        changes,
        omitted,
        incident.detail,
        kind,
        ended=sub is not None and bool(sub.attempts) and sub.attempts[-1].session is not None,
    )


def shown(change: Proposed) -> list[str]:
    """What the person is shown before confirming: who, the digests, then the change by key."""
    if change.kind == "review":
        who = [
            f"review session {change.session_id} of subtask {change.subtask_id} received other "
            "policy limits than the run's: it gave no verdict, and the review runs again",
        ]
    elif change.kind == "leftover":
        who = [
            f"left-over session {change.session_id} received other policy limits than the run's: "
            "its work is not taken, and its attempt starts again",
            "its own end recorded no other change: the catalog and flags, where its log was read, "
            "and the managed settings were the run's",
        ]
    else:
        who = [
            f"session {change.session_id} of subtask {change.subtask_id} received other policy "
            "limits than the run's",
        ]
        if not change.ended:
            who.append(
                "it has no end line on the record: its work is not taken, and its attempt "
                "starts again"
            )
    lines = [
        *who,
        f"incident: {change.detail}",
        f"before: {change.old_sha256 or 'no policy limits'}",
        f"after:  {change.new_sha256 or 'no policy limits'}",
    ]
    return lines + (diff_lines(change.changes, change.omitted) or ["(no key differs)"])


def unstarted_shown(state: RunState, run_dir: Path) -> tuple[str, list[str]] | None:
    """The session of a lone ``start_unrecorded`` halt and what a person is shown, or ``None``.

    ``None`` where the run is not halted on one such incident.

    Raises:
        RunStateError: it is resolved already, or the record or the session's files, read again
            now, no longer show a session under the sandbox stopped before its first hook.
    """
    halted, incident = state.halted, state.incident
    if (
        halted is None
        or halted.reason != "incident"
        or incident is None
        or incident.cause != "start_unrecorded"
        or state.open_incidents != [incident]
    ):
        return None
    if state.halt_resumable():
        msg = "the incident is resolved already; resume the run"
        raise RunStateError(msg, detail=halted.detail)
    session_id = state.start_unrecorded()
    why_not = (
        "the record does not show such a session spawned under the sandbox"
        if session_id is None
        else why_not_unstarted(run_dir, session_id)
    )
    if session_id is None or why_not is not None:
        msg = "the session is no longer what its incident says, and is not released here"
        raise RunStateError(msg, detail=incident.detail, why=str(why_not))
    return session_id, [
        f"left-over session {session_id} was stopped, and the record its first hook writes is "
        "missing; its stream is empty, and its hook log holds nothing",
        f"incident: {incident.detail}",
        "a run stopped in the session's first seconds leaves this. So would a session that "
        "removed its own record and left nothing else; the harness cannot tell the two apart",
        "if you release it, its work is not taken, and its attempt starts again with a new session",
    ]


def unreconciled_shown(state: RunState) -> tuple[UnreconciledAccount, list[str]] | None:
    """The figures of a lone ``account_unreconciled`` halt and what a person is shown, or None.

    ``None`` where the run is not halted on one such incident.

    Raises:
        RunStateError: it is resolved already, carries no figures, its words are not its
            figures', or no one line settles its difference.
    """
    halted, incident = state.halted, state.incident
    if (
        halted is None
        or halted.reason != "incident"
        or incident is None
        or incident.cause != "account_unreconciled"
        or state.open_incidents != [incident]
    ):
        return None
    if state.halt_resumable():
        msg = "the incident is resolved already; resume the run"
        raise RunStateError(msg, detail=halted.detail)
    account = incident.account
    if (
        account is None
        or account.session_id is None
        or account.seal_sha256 is None
        or incident.detail != unreconciled_words(account)
    ):
        msg = "the incident carries no figures of its own to resolve it by"
        raise RunStateError(msg, detail=incident.detail)
    settling = account.settling()
    if settling is None:
        msg = (
            "the binary's totals are less than the counted lines in a class: no line settles "
            "the account, and it is not resolved here"
        )
        raise RunStateError(msg, detail=incident.detail)

    def usage(of: Usage) -> str:
        return (
            f"input {of.input_tokens}, output {of.output_tokens}, cache read "
            f"{of.cache_read_input_tokens}, cache write {of.cache_creation_input_tokens}"
        )

    sizes = ", ".join("unnamed" if p is None else str(p) for p in account.pre_tokens)
    lines = [
        f"session {account.session_id} ({account.attribution}) of subtask "
        f"{incident.subtask_id or 'none'}: its account is not its binary's totals",
        f"incident: {incident.detail}",
        f"stream sealed: {account.seal_sha256 or 'unsealed'}",
        f"the binary's totals: {usage(account.totals)}",
        f"the counted lines:   {usage(account.lines)}",
        f"cut responses apart: {usage(account.cut)}",
        f"compaction boundaries: {account.compactions} ({sizes or 'no context size named'})",
        f"difference, written as its own line {UNRECONCILED_LINE}: {usage(settling)}",
        f"the check's words: {account.reason}",
    ]
    return account, lines


def _session_streams(run_dir: Path, account: UnreconciledAccount) -> list[Path]:
    """Every stream the session whose account it is may have written, where the run keeps them.

    A role session's beneath the run directory; a review's beneath the review root the run
    recorded, its first invocation's and each repair resume's.
    """
    kind, _, session_id = (account.attribution or "").partition(":")
    if not session_id or "/" in session_id or session_id in {".", ".."}:
        return []
    places = [run_dir / "sessions" / session_id]
    root = recorded_review_root(run_dir) if kind == "reviewer" else None
    if root is not None:
        places.append(root / session_id / "session")
    return [
        path
        for place in places
        for path in sorted(place.glob("stdout*.jsonl"))
        if path.is_file() and not path.is_symlink()
    ]


def _require_sealed_stream(run_dir: Path, account: UnreconciledAccount) -> None:
    """Refuse unless the session's stream, read again now, is the one its figures were sealed on.

    Raises:
        RunStateError: no stream of the session's is there, or none is the sealed one.
    """
    for path in _session_streams(run_dir, account):
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            # In pieces: a stream may be several gigabytes, and is never held whole.
            for piece in iter(lambda: stream.read(1 << 20), b""):
                digest.update(piece)
        if digest.hexdigest() == account.seal_sha256:
            return
    msg = (
        "the session's stream, read again, is not the one its figures were sealed on: nothing "
        "is resolved from figures whose stream changed or is gone"
    )
    raise RunStateError(msg, seal_sha256=str(account.seal_sha256))


def _resolve_account(
    record: RunRecord,
    account: UnreconciledAccount,
    shown_lines: list[str],
    *,
    by: str,
    reason: str,
    confirm: Callable[[str], str],
    notice: Callable[[str], None],
) -> AccountResolved:
    """Hold the stream to its seal, show the figures, ask, then write the line and resolution."""
    _require_sealed_stream(record.run_dir, account)
    for line in shown_lines:
        notice(line)
    if confirm(f"Type {YES} to record this resolution by {by}: ").strip() != YES:
        msg = "nothing was recorded: the resolution was not confirmed"
        raise RunStateError(msg, by=by)
    settling = account.settling()
    incident = record.state.incident
    if settling is None or account.attribution is None or incident is None:  # pragma: no cover
        msg = "the incident carries no figures of its own to resolve it by"
        raise RunStateError(msg)
    # The line first: a process killed between the two leaves the line, which the next
    # resolution writes again with the same usage, and the account counts once.
    record.emit(
        TokensUsed(
            **record.envelope(),
            attribution=account.attribution,
            message_id=UNRECONCILED_LINE,
            usage=settling,
            unreconciled=True,
        )
    )
    event = AccountResolved(
        **record.envelope(),
        subtask_id=incident.subtask_id,
        by=by,
        reason=reason,
        account=account,
    )
    record.emit(event)
    return event


def _release(
    record: RunRecord, unstarted: tuple[str, list[str]] | None, *, by: str, reason: str
) -> IncidentResolved:
    """Record a person's release of the session stopped before its first hook; no limits move."""
    if unstarted is None:  # pragma: no cover - asked only for one
        msg = "the run is not halted on a session stopped before its first hook"
        raise RunStateError(msg)
    limits = record.state.policy_baseline
    event = IncidentResolved(
        **record.envelope(),
        subtask_id=None,
        session_id=unstarted[0],
        cause="start_unrecorded",
        by=by,
        reason=reason,
        rule=False,
        old_sha256=limits,
        new_sha256=limits,
        changes=(),
    )
    record.emit(event)
    return event


def record_resolution(
    run_dir: Path,
    *,
    by: str,
    reason: str,
    confirm: Callable[[str], str],
    notice: Callable[[str], None],
) -> IncidentResolved | AccountResolved:
    """Show the change, ask, and record the resolution: everything but the terminal check.

    Raises:
        RunStateError: no name or no reason, the rule's name given as a person's, nothing to
            resolve (:func:`proposed`), or anything but ``yes`` typed; nothing is then written.
    """
    by, reason = by.strip(), reason.strip()
    if not by or not reason or by == RULE:
        msg = f"a person resolves an incident by name and with a reason; {RULE!r} is the rule's"
        raise RunStateError(msg, by=by)
    run_dir = Path(run_dir).resolve()
    record = RunRecord(load_run_config(run_dir / "run.json"), run_dir)
    try:
        unreconciled = unreconciled_shown(record.state)
        if unreconciled is not None:
            return _resolve_account(
                record,
                *unreconciled,
                by=by,
                reason=reason,
                confirm=confirm,
                notice=notice,
            )
        unstarted = unstarted_shown(record.state, run_dir)
        change = proposed(record.state, run_dir) if unstarted is None else None
        for line in shown(change) if change is not None else unstarted[1] if unstarted else ():
            notice(line)
        if confirm(f"Type {YES} to record this resolution by {by}: ").strip() != YES:
            msg = "nothing was recorded: the resolution was not confirmed"
            raise RunStateError(msg, by=by)
        if change is None:
            return _release(record, unstarted, by=by, reason=reason)
        event = IncidentResolved(
            **record.envelope(),
            subtask_id=change.subtask_id,
            session_id=change.session_id,
            by=by,
            reason=reason,
            rule=False,
            old_sha256=change.old_sha256,
            new_sha256=change.new_sha256,
            changes=change.changes,
            omitted=change.omitted,
        )
        record.emit(event)
        return event
    finally:
        record.close()


def resolve(run_dir: Path, *, by: str, reason: str) -> IncidentResolved | AccountResolved:
    """Refuse unless a person is at a terminal, then show, ask and record the resolution.

    The one function the command calls. Nothing calls :func:`record_resolution` past this check
    but a test of what it does.

    Raises:
        RunStateError: ``stdin`` is not a terminal, or as :func:`record_resolution`.
    """
    try:
        require_interactive()
    except PromotionError:
        msg = (
            "an incident is resolved only by a person at a terminal: this command refuses to "
            "run non-interactively"
        )
        raise RunStateError(msg, run_dir=str(run_dir)) from None
    return record_resolution(run_dir, by=by, reason=reason, confirm=input, notice=print)
