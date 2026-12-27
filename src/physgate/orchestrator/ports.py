"""What the loop needs from the world, as narrow Protocols it is handed.

The loop decides; these do. A session is spawned and waited for, an attempt's
changes are checked before the gate, an accepted attempt's nodes are written
into the canonical store and the attempt merged, and the graph is diffed. Each
is a Protocol so the stage machine is tested over fakes with no process, no git
and no tokens, and so the real implementations
(the dispatcher, the git plumbing, the proposal apply) plug in without the loop
changing. None of them decides anything the loop should decide.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from physgate.orchestrator.arbitration import Withdrawn
from physgate.orchestrator.budget import ATTEMPT_LIMIT, SessionEnd
from physgate.orchestrator.common import NonEmptyStr
from physgate.orchestrator.declaration import Declaration
from physgate.orchestrator.dispute import Dispute
from physgate.orchestrator.followed import FollowedInterface
from physgate.orchestrator.install import InstallFacts
from physgate.orchestrator.managed import FlagCache, ObservedTraffic, SessionManaged
from physgate.orchestrator.protocols import (
    AdmittedExport,
    IssuedState,
    MergedInterface,
    MessageUsage,
    UnreconciledAccount,
)
from physgate.orchestrator.run_config import RunBounds
from physgate.orchestrator.trajectory import Seal
from physgate.orchestrator.usage_limit import AccountWindow, UsageLimit
from physgate.series.seal import SeriesCheck, SessionSeries
from physgate.state.divergence import Divergence
from physgate.state.store import JournalLine, Payload

SessionId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


#: What a role session is for: an attempt of the subtask, or the one fix a person ordered after
#: a review that blocked (ARCH-133). Only the prompt's closing block reads it; the session is
#: installed, enforced and judged as any attempt's is.
RequestKind = Literal["attempt", "fix"]


class SessionRequest(_Frozen):
    """One attempt to hand to a fresh role session."""

    subtask_id: NonEmptyStr
    attempt: Annotated[int, Field(ge=1, le=ATTEMPT_LIMIT)]
    assigned_role: NonEmptyStr
    spec_path: NonEmptyStr
    module_dir: NonEmptyStr
    model: NonEmptyStr
    repair_instruction: NonEmptyStr | None
    bounds: RunBounds
    #: The commit that issued the specification, when a decomposition issued it.
    spec_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")] | None = None
    #: An ordinary attempt, or the fix a person ordered; a fix always carries its instruction.
    kind: RequestKind = "attempt"
    #: Integration's issued state, for a session of integration's subtask: the dispatcher writes it
    #: where the session reads it and adds it to the required reading.
    issued_state: IssuedState | None = None
    #: The parts record, for every session of a run whose decisions named parts: the bytes the
    #: release line names, which the dispatcher writes as files where the session reads them and
    #: adds to the required reading.
    parts_record: IssuedState | None = None
    #: Whether the session is told how to dispute a value of a cross node: a role that may, in a
    #: plan that holds the work of the role that writes those values.
    disputes: bool = False
    #: How often a person's choice reopened the merged subtask: its session runs in that
    #: reopen's own worktree and branch.
    reopened: Annotated[int, Field(ge=0)] = 0
    #: The interface nodes the plan's contract pairs hold the subtask's role to, as producer or
    #: consumer, in id order: the session is told to join each.
    interfaces: tuple[NonEmptyStr, ...] = ()
    #: For a later attempt of a subtask that reads an interface revised at a merge after its
    #: worktree was cut: each such interface as merged, in id order. Empty for every other session.
    merged_interfaces: tuple[MergedInterface, ...] = ()

    @model_validator(mode="after")
    def _a_fix_is_told_what_to_fix(self) -> SessionRequest:
        if self.kind == "fix" and self.repair_instruction is None:
            msg = "the fix a person ordered starts from its instruction, and none was given"
            raise ValueError(msg)
        return self


class SessionReport(_Frozen):
    """What a finished session left behind."""

    session_id: SessionId
    end: SessionEnd
    attempt_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")] | None
    trajectory: NonEmptyStr | None
    worktree: NonEmptyStr | None
    reading_verified: bool
    node_files_halted: bool
    #: The hook log's record of every append to the graph journal during the session.
    hook_journal_appends: tuple[NonEmptyStr, ...] = ()
    #: Whether the session's sentinel found the graph journal rewritten or replaced: the bytes
    #: it held earlier are not there as they were. Never set for a journal that only grew.
    journal_rewritten: bool = False
    usage: tuple[MessageUsage, ...]
    #: What changed in the managed-settings tier during the session, if anything.
    managed_drift: NonEmptyStr | None = None
    #: The captured stream's digest and length when the session ended.
    trajectory_seal: Seal | None = None
    #: Why the stream is not one the runtime alone wrote (a forged tail), if it is not.
    trajectory_tampered: NonEmptyStr | None = None
    #: The figures of the session's account where the binary's totals do not bear it out, with
    #: the session, its attribution and its stream's seal: the run's ``accounting_mismatch``
    #: says whether that halts it or is recorded. ``usage`` is then the lines as read, each cut
    #: response no settling marked kept apart.
    account_unreconciled: UnreconciledAccount | None = None
    #: The digest of the policy limits the invocation received, if it received any.
    policy_limits_sha256: NonEmptyStr | None = None
    #: The served catalog and feature flags the session's own debug log showed, on a pin whose
    #: sessions carry that traffic; ``None`` on the earlier pins, whose sessions write no log.
    observed_traffic: ObservedTraffic | None = None
    #: The remote feature flags the session's binary held when it ended, counted and
    #: digested, on a pin whose sessions fetch them; ``None`` otherwise.
    flag_cache: FlagCache | None = None
    #: Whether a model answered the session at least once (:func:`managed.model_answered`).
    #: A report that does not say is taken as answered, so its limits are judged.
    model_answered: bool = True
    #: A canary of reviewer material found in the session's own stream, if one was:
    #: the session read what only reviewers read, by a path no hook could judge.
    review_material_seen: NonEmptyStr | None = None
    #: A held-out task's canary found in the session's own stream, if one was: the session
    #: displayed held-out material verbatim, by a path no hook could judge. ``None`` proves
    #: nothing: a split, encoded or unprinted read leaves no canary in the stream.
    held_out_seen: NonEmptyStr | None = None
    #: The issued specification's digest, read before the session was spawned.
    issued_spec_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    #: The series records the session left: sealed, refused or discarded. Collected before
    #: the attempt was committed, so none of them is in the commit.
    series: SessionSeries = SessionSeries()
    #: What the OS layer's placeholder sweep found at a path it names and would not
    #: remove (a link, a second name, a replaced directory), if anything: the session
    #: shaped its worktree where only the sandbox writes.
    placeholders_refused: NonEmptyStr | None = None
    #: What the held-out and answer-key tripwire found before the attempt was committed
    #: (a second name, a changed file, one it could not check), if anything.
    withheld_problems: NonEmptyStr | None = None
    #: The tool calls whose result carries bubblewrap's own line, by their ids: a possible
    #: abort (a command can print the line itself), never a denial and never a reach, and
    #: recorded beside every other finding, never in place of one.
    os_layer_aborted: tuple[NonEmptyStr, ...] = ()
    #: The shell commands whose survivor reaper could not be heard from: Claude Code cut the
    #: end of the output, where its ``done`` line stands (``reaper_unverified`` in the hook
    #: layer's log). What the command started may have lived on, so it is an incident.
    reaper_unverified: tuple[NonEmptyStr, ...] = ()
    #: The account's usage limit the session ended on, as its stream named it, for an end whose
    #: cause is ``usage_limit``; ``None`` for every other end.
    usage_limit: UsageLimit | None = None
    #: How full the account's usage windows were at the last rate-limit event the session's
    #: stream gave; empty where it gave none.
    account_windows: tuple[AccountWindow, ...] = ()


#: How a reason a hook layer's log says nothing of a session's reaping begins, where it stands
#: among the commands whose survivor reaper was not heard from: no command is taken as heard from.
HOOK_LOG_UNREAD = "the hook log cannot be read"


#: Whose session a leftover was, as its tokens are attributed: ``session`` or ``reviewer``.
SessionKind = Literal["session", "reviewer"]


class RecordAtStart(_Frozen):
    """One of the run's held records as a role session's sentinel found it when the session started.

    ``identity`` is the file's device and inode, ``None`` where there was no file or something
    other than one (then ``size`` is 0 for no file, -1 for something else); ``sha256`` is the
    digest of the ``size`` bytes it held.
    """

    path: NonEmptyStr
    identity: tuple[int, int] | None
    size: Annotated[int, Field(ge=-1)]
    sha256: str
    #: Its permission bits then, ``None`` where the record does not say.
    mode: Annotated[int, Field(ge=0)] | None = None


class Leftover(_Frozen):
    """A session a previous orchestrator left without an end, found at a resume.

    ``stopped`` is whether it was still running and had to be stopped. Its usage
    is what its captured stream shows, each message's final usage; ``complete``
    is whether the stream holds the binary's result (a stopped session's never
    does, so its usage is partial and has nothing to be checked against).
    """

    session_id: SessionId
    pid: Annotated[int, Field(ge=1)]
    killed: Annotated[int, Field(ge=0)]
    stopped: bool
    usage: tuple[MessageUsage, ...] = ()
    complete: bool = False
    #: The stream's seal as the resume read it.
    seal: Seal | None = None
    #: Why the stream is not the runtime's alone (a tail, or an account the result
    #: does not bear out), if it is not. Then its usage ends at the runtime's result.
    tampered: NonEmptyStr | None = None
    #: The figures of its account where the binary's totals do not bear it out, read as its
    #: session's end reads them: halted on or recorded as the run's ``accounting_mismatch`` says.
    unreconciled: UnreconciledAccount | None = None
    #: Whose session it was: a role's, or a reviewer's, which its tokens are put to.
    kind: SessionKind = "session"
    #: A held-out task's canary found in its stream, if one was, as at a normal session
    #: end: the session displayed held-out material verbatim. ``None`` proves nothing.
    held_out_seen: NonEmptyStr | None = None
    #: A rubric's canary found in a role session's stream, as at a normal session end:
    #: the session displayed reviewer material. Not looked for in a reviewer's own
    #: stream, which holds its rubric's canary by right. ``None`` proves nothing.
    review_material_seen: NonEmptyStr | None = None
    #: Who set this session's gone stream aside, and why, if a person did (a quarantine marker
    #: in its directory, "who: why"). Only ever for a stream that is gone.
    quarantine: NonEmptyStr | None = None
    #: Whether the stream was read and scanned. A quarantined session's never was: its
    #: held-out and reviewer-material scans say nothing.
    scan: Literal["scanned", "unscanned (stream gone)"] = "scanned"
    #: Whether its own run ended it, and died before the record said so: then what that end showed
    #: beside the stream is read again from the session's directory (the four below). A session
    #: left running, which its run never ended, has them at their defaults.
    taken_up: bool = False
    #: Whether the record already holds what its end showed, and its orchestrator died before all
    #: it spent was written: only its spend is taken, and nothing of it is a finding again.
    recorded: bool = False
    #: As at a session end: the tool calls whose result carries bubblewrap's own line, read only
    #: where the record shows the session spawned under the OS layer.
    os_layer_aborted: tuple[NonEmptyStr, ...] = ()
    #: As at a session end: the shell commands whose survivor reaper was not heard from.
    reaper_unverified: tuple[NonEmptyStr, ...] = ()
    #: As at a session end: what the placeholder sweep recorded it refused, under the OS layer.
    #: For a session its run never ended, what the resume's own sweep refused.
    placeholders_refused: NonEmptyStr | None = None
    #: A role session's: what its run found changed among the paths the session may not write, and
    #: refused the attempt for. The run died of it, or was ended, before the record said so.
    protected_changed: NonEmptyStr | None = None
    #: As at a session end: the digest of the policy limits its invocation left, if any. Compared
    #: with the run's first only for a session taken up: for one that is not, nothing was read.
    policy_limits_sha256: NonEmptyStr | None = None
    #: For a session taken up whose end record names other policy limits than its configuration
    #: directory holds: what disagrees, which is a finding of its own.
    policy_limits_unsure: NonEmptyStr | None = None
    #: For a session taken up: the remote managed settings its configuration directory shows were
    #: delivered into it, and what its own end saw changed in the managed tier.
    managed_drift: NonEmptyStr | None = None
    #: For a session taken up: the conditions its own end saw it run under, as that end kept them
    #: apart from the session. ``None`` where nothing says it: then no change of its policy limits
    #: is known to be one of the limits alone, and no person may accept it.
    conditions: SessionManaged | None = None
    #: A role session's: the run's held records as its sentinel found them when it started, which
    #: the resume holds the records to, with its own writers, before it acts on them; ``None``
    #: where its sentinel's record names none, which the resume takes as a change. Empty where
    #: no start was read at all: a dispatcher that installs no sentinel, or a session whose start
    #: was not recorded.
    records_at_start: tuple[RecordAtStart, ...] | None = ()
    #: Whether a role session was stopped before its first hook wrote its record: under the OS
    #: layer, its stop confirmed, its stream empty and its hook log holding nothing. A finding of
    #: its own, which a person may release; in any other case the resume is refused.
    start_unrecorded: bool = False
    #: As at a session end, for every role session left without an end on the record: whether its
    #: sentinel found the graph journal rewritten or replaced, read from its hook log again.
    journal_rewritten: bool = False


class ChangeCheck(_Frozen):
    """The verdict on an attempt's changes before the gate sees them."""

    refused_by: (
        Literal[
            "proposal",
            "write_scope",
            "series",
            "declaration",
            "dispute",
            "interface",
            "long_line",
            "exports",
            "assumption",
        ]
        | None
    )
    reason: NonEmptyStr | None
    #: The offending paths or node id, for the finding's key.
    subject: NonEmptyStr | None = None
    graph_root: NonEmptyStr
    #: The node ids the attempt proposed, sorted as its proposals are read; empty
    #: when it was refused before they were read. What the escalation decision's state
    #: reports as the changed-node summary (ARCH-131).
    proposed: tuple[NonEmptyStr, ...] = ()
    #: Every proposed quantity that names a simulation record, held to it: passes included.
    series_checks: tuple[SeriesCheck, ...] = ()
    #: What the attempt declares complete, read from the commit checked: an attempt of the role
    #: that owns completion alone, and ``None`` when it holds no declaration. Never on the change
    #: check's own line: the loop records it on a line of its own, after an accepted check.
    declaration: Declaration | None = None
    #: Every dispute the attempt holds, read from the commit checked, sorted by node and quantity.
    #: Never on the change check's own line: the loop records each on a line of its own.
    disputes: tuple[Dispute, ...] = ()
    #: Each dispute the loop found taken back after a ruling (``RunState.withdraws``), moved here
    #: from :attr:`disputes`. The checker leaves it empty: it reads a commit, never the rulings.
    withdrawn: tuple[Withdrawn, ...] = ()
    #: Each interface the attempt's nodes revise, derived at this check, in id order;
    #: empty unless the check was asked to follow and something differed.
    followed: tuple[FollowedInterface, ...] = ()
    #: The exports the commit-time rule admitted (``merge.admitted_exports``), for the attempt
    #: the reviewer is handed. Never on the change check's own line.
    exports: tuple[AdmittedExport, ...] = ()
    #: How many sets of exports the check made again from their committed sources and found
    #: equal (``derived.HeldExports.regenerated``): 0 when the change touched none, and
    #: ``None`` when the check was refused before it reached the exports.
    exports_regenerated: Annotated[int, Field(ge=0)] | None = None


class WorktreeRemoval(_Frozen):
    """What happened when a subtask's worktree was removed, and how long it took."""

    path: NonEmptyStr
    outcome: Literal["removed", "refused", "timed_out", "absent"]
    seconds: Annotated[float, Field(ge=0)]
    detail: NonEmptyStr | None


#: Told a role session's session id, pid and start time once it is spawned and before it
#: runs anything; the loop records them in the run's event log.
SpawnHook = Callable[[str, int, str], None]


@runtime_checkable
class RecordsSpawns(Protocol):
    """A reviewer whose sessions are recorded in the run's event log when they are spawned."""

    def record_spawns(self, hook: SpawnHook) -> None:
        """Tell ``hook`` each session's id, pid and start time, before it runs anything."""
        ...


@runtime_checkable
class TellsPromptsSent(Protocol):
    """A dispatcher that tells, for a role session it spawned, the prompt that session was sent."""

    def prompt_sent(self, session_id: str) -> tuple[str, int] | None:
        """The sha256 and byte length of the prompt ``session_id`` was spawned with, if known.

        Known from before the session's spawn is told, so the spawn's line can hold it.
        """
        ...


@runtime_checkable
class RemovesLeftCredentials(Protocol):
    """A dispatcher that removes the credential files a killed orchestrator's sessions left."""

    def remove_left_credentials(self) -> list[str]:
        """Remove those of every session nothing runs as; the sessions whose files are left."""
        ...


#: Told a review session's id once the review's own scan of its stream showed a held-out canary,
#: before the stream is redacted: the redaction may replace the very line the scan counted.
ShownHook = Callable[[str], None]


@runtime_checkable
class RecordsShown(Protocol):
    """A reviewer that says a review's scan showed a held-out canary before its redaction."""

    def record_shown(self, hook: ShownHook) -> None:
        """Tell ``hook`` each session whose scan showed a canary, before its stream is redacted."""
        ...


class Dispatcher(Protocol):
    """Runs one attempt in a fresh session in the subtask's worktree."""

    def run(self, request: SessionRequest, on_spawn: SpawnHook | None = None) -> SessionReport:
        """Spawn, wait within the request's bounds, stop, and report."""
        ...

    def stop_leftovers(self) -> list[Leftover]:
        """Stop every session a previous orchestrator left running; say which, and what it spent.

        None is ended: one the loop has not recorded is found again by the next process.
        """
        ...

    def end_leftovers(self) -> None:
        """End the leftovers the last stop found, once the loop has recorded their findings."""
        ...

    def environment(self) -> InstallFacts | None:
        """What the hooks' installation and the session state directory are, on this machine."""
        ...


class ChangeChecker(Protocol):
    """Checks an attempt's write scope and pre-checks its node proposals."""

    def check(
        self,
        subtask_id: str,
        attempt_commit: str,
        role: str,
        *,
        series: SessionSeries | None = None,
        follows: int | None = None,
        find_nodes: frozenset[str] = frozenset(),
    ) -> ChangeCheck:
        """Check the attempt commit's changes and the session's series records.

        ``follows`` is the attempt's number when it is due to follow its role's interfaces
        (``RunState.follows``), and ``None`` otherwise. ``find_nodes``: the parts the session
        was told to write a find record for (a run at level 5): only theirs are in scope. Never
        writes the canonical store.
        """
        ...

    def declaration_at(self, commit: str, declaring: str) -> Declaration | None:
        """The completion declaration ``commit`` holds, read and parsed as :meth:`check` reads one.

        ``declaring`` is the subtask whose attempt made the declaration; ``None`` when the commit
        holds none.

        Raises:
            DeclarationError: what the commit holds there is not a declaration.
        """
        ...


class Merger(Protocol):
    """Applies an accepted attempt and merges it into the run branch."""

    def merge(
        self,
        subtask_id: str,
        attempt: int,
        attempt_commit: str,
        message: str,
        reopen: int = 0,
        contracts: Mapping[str, str] | None = None,
        records: Mapping[str, str] | None = None,
    ) -> str:
        """Merge exactly ``attempt_commit`` and return the merge commit.

        Idempotent: a merge already made is returned, not redone. Refuses a commit
        that is no longer what the subtask's branch points at. ``contracts`` are interface
        contract files, by path, the merge commit writes with these bytes: the revisions the
        attempt followed. ``records`` is the closing record the merge of integration's attempt
        writes (``carried.CLOSING_RECORD_PATH``), by path, with the bytes given.
        """
        ...

    def artefact_diff(self, attempt_commit: str) -> str:
        """The attempt's diff against where it started, for a person to read."""
        ...

    def module_text(self, attempt_commit: str, module_dir: str) -> str:
        """Every file under ``module_dir`` as ``attempt_commit`` holds it, as one text."""
        ...

    def module_unread(self, attempt_commit: str, module_dir: str) -> tuple[str, ...]:
        """The files under ``module_dir`` that ``module_text`` left out for their size, by name."""
        ...

    def review_base(self, attempt_commit: str) -> str:
        """Where the attempt left the run branch: the commit its review diffs against."""
        ...

    def run_branch_moved(self, expected: str, pending: str | None) -> str | None:
        """Why the run branch is not where the run left it, or ``None`` if it is.

        ``expected`` is the last merge the run recorded (or where the run started).
        ``pending`` is a checked commit whose merge may have landed without being
        recorded, when a process died between the two; a merge of exactly it onto
        ``expected`` is where the run left the branch, too.
        """
        ...

    def remove_worktree(self, subtask_id: str, reopen: int = 0) -> WorktreeRemoval:
        """Remove a subtask's worktree without force; never its branch. Never raises.

        ``reopen`` is how often the subtask was reopened: each reopen has a worktree of its own.
        """
        ...


class GraphPort(Protocol):
    """The canonical graph store, as the loop reads and writes it.

    The loop holds one store handle across steps. Reading the journal's newest
    records never opens a store, since opening runs recovery, which writes; the
    handle is opened only after that read has found nothing foreign.
    """

    @property
    def root(self) -> Path:
        """The canonical store's directory, for a reader that never writes it."""
        ...

    def journal_bytes(self) -> bytes:
        """The canonical journal's bytes in one read, read-only; empty where there is none.

        Raises ``OSError`` where it is there and could not be read.
        """
        ...

    def records_in(self, data: bytes, revision: int) -> list[JournalLine]:
        """The journal records after ``revision`` in bytes :meth:`journal_bytes` gave.

        So the lines the loop judges and the bytes it holds to a fingerprint are the same read.
        """
        ...

    def hold(self) -> None:
        """Open the store handle if it is not open, and keep it.

        Called right after the journal was found to hold nothing foreign, so any
        later append the orchestrator did not make leaves the handle stale and
        its next write refuses, instead of being replayed by a later open.
        """
        ...

    def commit(self, message: str) -> None:
        """Commit the store's files, so the graph is committed (ARCH-010)."""
        ...

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[Payload]:
        """The node proposals the attempt commit added or changed, validated under ``role``."""
        ...

    def write(self, payload: Payload, role: str) -> int:
        """Write one node through the store's guards and return its revision.

        Raises ``StoreRefusalError`` for a refusal and ``StoreStaleError`` when the
        journal moved underneath the handle.
        """
        ...

    def follow(self, payload: Payload, role: str, joined: tuple[str, ...]) -> int:
        """Write an interface's followed revision through the store's own method; its revision.

        Raises ``StoreRefusalError`` for a revision that is not the derivation the store holds
        it to, and ``StoreStaleError`` when the journal moved underneath the handle.
        """
        ...

    def declare(self, payload: Payload, item_ids: tuple[str, ...]) -> int:
        """Write a node a person's decisions owe through the store's ``declare``; its revision.

        Raises ``StoreRefusalError`` for a node the store does not hold to be the declared
        revision of ``item_ids``, and ``StoreStaleError`` when the journal moved underneath the
        handle.
        """
        ...

    def withdraw(self, payload: Payload) -> int:
        """Take a part's declared values off its node through the store's ``withdraw``.

        Its revision. At level 5 only, for a part a rule had whose values the release blocked.
        Raises ``StoreRefusalError`` for a node the store does not hold to be that node with only
        declared quantities dropped, and ``StoreStaleError`` when the journal moved underneath
        the handle.
        """
        ...

    def divergences(
        self, since: int, acting_role: str, admitted: frozenset[int] = frozenset()
    ) -> tuple[Divergence, ...]:
        """Every node changed after ``since`` by a role that does not own it, or against a duty.

        A duty is one the role register gives a cross-cutting role: the cross nodes, which
        only their owner writes, and completion, whose owner writes no node. An interface
        node made after ``since``, created as one or turned into one, is named too, and so is an
        interface rewritten at any revision but the ``admitted`` ones, the step's followed
        revisions. Each entry says which of these it is, so the loop records a write past the
        store's own guard apart from a duty's breach.
        """
        ...

    def reopen(self) -> tuple[int, tuple[str, ...]]:
        """Close and reopen the store; return the node files recovery repaired and moved aside."""
        ...


#: What material a text shows that no role session may read: the held-out tier's, or a
#: reviewer's (a rubric).
MaterialSeen = Literal["held_out", "review_material"]


@runtime_checkable
class MaterialCheck(Protocol):
    """Whether text bound for a role session shows material no session may read.

    The loop holds a person's note, and the review verdict a fix is told, to it before either
    reaches a session (ARCH-133). Built by the command from the run's held-out canaries and the
    harness's rubric promotions, so the loop names no harness path.
    """

    def seen(self, text: str) -> MaterialSeen | None:
        """The kind of material ``text`` shows, or ``None`` if it shows none looked for."""
        ...
