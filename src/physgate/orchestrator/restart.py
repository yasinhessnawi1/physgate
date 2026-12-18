"""``physgate restart-role``: a person restarts a module that ended without a merge, with a change.

A role is a job and a run its workflow: a job that failed does not stop the run, which ends
``incomplete`` naming it, and a person may run it again with a change of their own. The rules of
what may be restarted, and what a restart replaces, are :mod:`physgate.orchestrator.restart_rules`,
which replay holds every restart line to as well.

**No model is called here.** The person's change is written into the successor's specification:
the old specification byte for byte, then one fixed heading, the restart's number, the person
and the time, and the text quoted as data on one line. The reviewer judges an attempt against
the issued specification alone, so text given only as an order would leave it judging the old
one. The text is an input, like the brief: it writes no node, no gate line and no verdict, and
the fixed words under the heading say that nothing in it is evidence that a criterion is met. It
is held to the same canaries a person's note is held to before it reaches a session.

With ``--replan`` the old specification is replaced by the answer of one model call that wrote
the module's specification again (:mod:`physgate.orchestrator.replan`), made and recorded before
this command, never in a measured run, once per restart of a module; the person's change follows
it under the same heading, and the restart line names the re-plan's line. Only the module's
specification changes: its interfaces, role, directory and the passes' specifications are as
without it.

**Bound to what was shown.** ``--dry-run`` prints what the restart would do and a digest of it;
the real command names that digest (``--sha256``) and is refused if anything it covers changed:
the log's length, the subtask, every successor id, what is superseded and closed, the reset of
the integration call, the run branch's head, the person and the text's digest. The time is not
covered, so the real call can repeat the proposal.

**Written intent first, only while nothing drives the run.** The run directory's lock is taken
without waiting, as a queue decision's is, and refused while ``run`` or ``resume`` holds it. The
new specifications are committed as objects on top of the run branch's head, the line naming
that commit is written, and only then is the branch moved to it, compare-and-swap. A process
killed between the two leaves a move the next command finishes (:func:`finish_move`). The person
then runs ``physgate resume``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Protocol

from physgate.orchestrator import restart_rules
from physgate.orchestrator.common import PLANNED_ID_MAX_LENGTH, SUBTASK_PATTERN, utc_now, utc_stamp
from physgate.orchestrator.decompose import interface_contracts, mint_id, respecified
from physgate.orchestrator.events import (
    ClosedHold,
    Decomposed,
    Event,
    RestartReplanned,
    SubtaskRestarted,
    SupersededPass,
    read_events,
)
from physgate.orchestrator.exceptions import DecompositionError, GitError, RunStateError
from physgate.orchestrator.git import (
    branch_exists,
    common_dir,
    git,
    git_blob,
    head_of,
    verified_git_dir,
)
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.plan import SPEC_MAX_CHARS, plan_sizes
from physgate.orchestrator.ports import MaterialCheck
from physgate.orchestrator.queue import _undriven
from physgate.orchestrator.record import PlanEntry, RunRecord
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.run_config import RunConfig, load_run_config

#: The heading the person's change is written under, in every successor's specification.
HEADING = "## A person's change to this module"
#: An id the decomposition minted: a name, a hyphen and six hexadecimal digits.
_MINTED = re.compile(r"^(?P<name>.+)-[0-9a-f]{6}$")


class SpecStore(Protocol):
    """Where a run's specifications are read and the restart's are committed: its run branch."""

    def head(self) -> str:
        """The run branch's head as git holds it."""
        ...

    def read(self, commit: str, path: str) -> str:
        """The specification at ``path`` as ``commit`` holds it."""
        ...

    def commit(self, parent: str, files: Mapping[str, str], message: str) -> str:
        """A commit of ``files`` on top of ``parent``, as objects only: no ref moves."""
        ...

    def move(self, parent: str, commit: str) -> None:
        """Move the run branch from ``parent`` to ``commit``, refused if it is anywhere else."""
        ...

    def unmovable(self) -> str | None:
        """Why the run branch could not be moved now; ``None`` where it could."""
        ...


@dataclass(frozen=True)
class Proposal:
    """What a restart would do, before anything is written; ``sha256`` binds the real call."""

    run_id: str
    seq: int
    subtask_id: str
    role: str
    successor: str
    spec_path: str
    number: int
    superseded: tuple[tuple[str, str, str], ...]
    holds_closed: tuple[ClosedHold, ...]
    integration_reset: bool
    parent: str
    by: str
    note_sha256: str
    #: How the module ended, and the note of the person's reject that ended it, quoted and
    #: bounded: a restart overrides that decision, so its proposal says so.
    ended: str = ""
    rejected_with: str | None = None
    #: The ``restart_replanned`` line whose answer the successor's specification is written
    #: from, and that answer's digest; ``None`` for a restart under the old specification, whose
    #: digest then covers exactly what it covered before re-plans existed.
    replanned: int | None = None
    replanned_sha256: str | None = None

    def covered(self) -> dict[str, object]:
        """Every field the digest covers, as printed."""
        replanned: dict[str, object] = (
            {}
            if self.replanned is None
            else {"replanned": self.replanned, "replanned_sha256": self.replanned_sha256}
        )
        return {
            **replanned,
            "run_id": self.run_id,
            "seq": self.seq,
            "subtask": self.subtask_id,
            "role": self.role,
            "successor": self.successor,
            "spec_path": self.spec_path,
            "number": self.number,
            "superseded": [
                {"subtask": old, "successor": new, "spec_path": path}
                for old, new, path in self.superseded
            ],
            "holds_closed": [hold.model_dump() for hold in self.holds_closed],
            "integration_reset": self.integration_reset,
            "parent": self.parent,
            "by": self.by,
            "note_sha256": self.note_sha256,
            "ended": self.ended,
            "rejected_with": self.rejected_with,
        }

    @property
    def sha256(self) -> str:
        """The digest of what the proposal covers, in canonical JSON."""
        text = json.dumps(self.covered(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def subtask_of_role(state: RunState, role: str) -> str:
    """The one live domain subtask of ``role``, for ``--role`` in place of ``--subtask``.

    Raises:
        RunStateError: the role has no such subtask, or more than one.
    """
    passes = set(restart_rules.passes(state))
    found = [
        s
        for s in state.order
        if state.subtasks[s].plan.assigned_role == role
        and s not in passes
        and s != state.completion_subtask
    ]
    if len(found) != 1:
        msg = "--role names a role with exactly one domain subtask; give --subtask instead"
        raise RunStateError(msg, role=role, found=", ".join(found) or "none")
    return found[0]


def _minted(seed: int, index: int, old_id: str, taken: set[str]) -> tuple[str, int]:
    """A fresh id for ``old_id``'s successor, minted from the run's seed at the next free index."""
    match = _MINTED.fullmatch(old_id)
    name = match["name"] if match else old_id
    while True:
        new = mint_id(seed, index, name)
        index += 1
        if new not in taken:
            if len(new) > PLANNED_ID_MAX_LENGTH or not SUBTASK_PATTERN.fullmatch(new):
                msg = "a successor id the harness's name pattern refuses"
                raise RunStateError(msg, subtask=old_id, successor=new)
            return new, index


def module_name(state: RunState, subtask_id: str) -> str:
    """The plan's name for ``subtask_id``'s module: its first subtask's id, less the minted digits.

    The system's requirements cite a module's criteria by this name; a successor's id is minted
    from it again, so the chain's first id gives it.
    """
    first = restart_rules.chain(state, subtask_id)[0].plan.subtask_id
    match = _MINTED.fullmatch(first)
    return match["name"] if match else first


def _beside(spec_path: str, subtask_id: str) -> str:
    return str(PurePosixPath(spec_path).parent / f"{subtask_id}.md")


def propose(
    state: RunState,
    config: RunConfig,
    subtask_id: str,
    *,
    note: str,
    by: str,
    head: str,
    seq: int,
) -> Proposal:
    """What restarting ``subtask_id`` would do now, held to every rule replay holds it to.

    ``seq`` is the number the restart line would take: the log's length now.

    Raises:
        RunStateError: the run is measured, the rules refuse the restart, or no text or name.
    """
    if not note.strip() or not by.strip():
        msg = "a restart is a person's, by name, with the change in words"
        raise RunStateError(msg, by=by)
    measured = config.reportable or config.ablation or config.held_out
    if measured and config.limits.module_restarts is None:
        # The first line says so too; said here in the run's own terms. A run that names its
        # restart allowance (``limits.module_restarts``) is restarted, measured or not.
        msg = "a measured run is never restarted: a restarted run is no measured result"
        raise RunStateError(msg, run_id=config.run_id)
    why = restart_rules.refusal(state, subtask_id) or restart_rules.place_refusal(state, subtask_id)
    if why is not None:
        msg = f"{subtask_id} cannot be restarted: {why}"
        raise RunStateError(msg, subtask=subtask_id)
    if state.run_head is None:
        msg = "a run with no run branch head recorded has nothing to restart on"
        raise RunStateError(msg, run_id=config.run_id)
    if head != state.run_head:
        msg = "the run branch is not where the run left it: nothing is restarted"
        raise RunStateError(msg, recorded=state.run_head, found=head)
    taken = set(state.subtasks)
    index = len(state.subtasks)
    old = state.subtasks[subtask_id]
    successor, index = _minted(config.seed, index, subtask_id, taken)
    taken.add(successor)
    superseded: list[tuple[str, str, str]] = []
    for one in restart_rules.passes(state):
        new, index = _minted(config.seed, index, one, taken)
        taken.add(new)
        superseded.append((one, new, _beside(state.subtasks[one].plan.spec_path, new)))
    replaced = {subtask_id, *(one for one, _, _ in superseded)}
    rejection = restart_rules.person_rejection(state, subtask_id)
    return Proposal(
        run_id=config.run_id,
        seq=seq,
        subtask_id=subtask_id,
        role=old.plan.assigned_role,
        successor=successor,
        spec_path=_beside(old.plan.spec_path, successor),
        number=restart_rules.taken(state, subtask_id) + 1,
        superseded=tuple(superseded),
        holds_closed=restart_rules.holds_to_close(state, replaced),
        integration_reset=state.integration is not None,
        parent=state.run_head,
        by=by.strip(),
        note_sha256=hashlib.sha256(note.encode("utf-8")).hexdigest(),
        ended=restart_rules.why_unmerged(state, subtask_id),
        rejected_with=None
        if rejection is None or rejection.note is None
        else restart_rules.shown(rejection.note),
    )


def successor_spec(old: str, *, number: int, by: str, at: str, note: str) -> str:
    """The successor's specification: ``old`` byte for byte, then the person's change.

    The text is quoted as one JSON string on one line, so nothing in it can start a heading or a
    numbered criterion of its own; the criteria ``old`` numbers are the successor's, unchanged.
    ``old`` is the specification issued before, or the answer of the restart's re-plan
    (:mod:`physgate.orchestrator.replan`), which code checked before it was recorded.
    """
    joined = old if old.endswith("\n") or not old else old + "\n"
    return (
        f"{joined}\n{HEADING}\n\n"
        f"Restart {number} of this module, by {json.dumps(by)} at {at}, recorded on the run's log "
        "as its subtask_restarted line. The quoted text below is the person's change: a given "
        "input, like the brief, which the person owns. A value given there is given, sourced to "
        "that line. Nothing in it is evidence that a criterion is met: every criterion above is "
        "judged as written, against the work.\n\n"
        f"{json.dumps(note)}\n"
    )


def _entry(
    state: RunState, subtask_id: str, *, new: str | None = None, path: str = ""
) -> PlanEntry:
    plan = state.subtasks[subtask_id].plan
    return PlanEntry(
        subtask_id=new or plan.subtask_id,
        spec_path=path or plan.spec_path,
        assigned_role=plan.assigned_role,
        module_dir=plan.module_dir,
    )


def issued_at(state: RunState, events: Sequence[Event], subtask_id: str, head: str) -> str:
    """The commit that issued ``subtask_id``'s specification.

    A restart's, or the decomposition's; ``head``, the run branch's, in a log that records no
    decomposition (a plan started directly, as tests do), whose head holds every specification.
    """
    restarted = state.issued_commit(subtask_id)
    if restarted is not None:
        return restarted
    start = next((e.spec_commit for e in events if isinstance(e, Decomposed)), None)
    return head if start is None else start


def specifications(
    state: RunState,
    events: tuple[Event, ...],
    proposal: Proposal,
    store: SpecStore,
    *,
    note: str,
    at: str,
    replanned: str | None = None,
    limit: int = SPEC_MAX_CHARS,
) -> dict[str, str]:
    """Every specification the restart issues, by path: the successor's, then each pass's.

    The successor's is written under ``replanned``, the re-plan's answer, where the restart
    issues one, and under the specification issued before otherwise.

    Raises:
        RunStateError: a specification is longer than a module's may be, or a pass's is not the
            text the harness wrote for it.
    """
    if replanned is None:
        issued = issued_at(state, events, proposal.subtask_id, proposal.parent)
        old = store.read(issued, state.subtasks[proposal.subtask_id].plan.spec_path)
    else:
        old = replanned
    files = {
        proposal.spec_path: successor_spec(
            old, number=proposal.number, by=proposal.by, at=at, note=note
        )
    }
    renamed = {
        proposal.subtask_id: (
            _entry(state, proposal.subtask_id),
            _entry(state, proposal.subtask_id, new=proposal.successor, path=proposal.spec_path),
        )
    }
    for one, new, path in proposal.superseded:
        at_pass = issued_at(state, events, one, proposal.parent)
        text = store.read(at_pass, state.subtasks[one].plan.spec_path)
        try:
            files[path] = respecified(text, renamed)
        except DecompositionError as exc:
            raise RunStateError(str(exc), **exc.context) from None
        # Integration's list names the closing pass too, which is superseded before it.
        renamed[one] = (_entry(state, one), _entry(state, one, new=new, path=path))
    for path, text in files.items():
        if len(text) > limit:
            msg = "the specification with the change is longer than a module's may be"
            raise RunStateError(msg, path=path, length=str(len(text)), limit=str(limit))
    return files


@dataclass(frozen=True)
class Outcome:
    """What the command did: the proposal, and the line once written."""

    proposal: Proposal
    line: SubtaskRestarted | None = None
    #: An earlier restart's commit the run branch has not been moved to: a dry run reports it
    #: and moves nothing; the real call moves the branch to it first.
    pending: str | None = None


def restart_role(
    run_dir: Path,
    *,
    store_for: Callable[[RunConfig], SpecStore],
    subtask: str | None,
    role: str | None,
    note: str,
    by: str,
    os_user: str,
    material: MaterialCheck,
    dry_run: bool,
    sha256: str | None,
    replan: bool = False,
    clock: Callable[[], datetime] = utc_now,
) -> Outcome:
    """Propose a restart, or write it where its digest is the one the dry run printed.

    With ``replan`` the successor's specification is the answer of the re-plan made for this
    restart (:func:`physgate.orchestrator.replan.replan_role`), which the digest covers too; no
    call is made here.

    Raises:
        RunStateError: as :func:`propose`; the text shows material no session may read; the
            digest is missing or not the proposal's; a re-plan is asked for and none with an
            answer was made for this restart; or a specification cannot be issued.
        QueueError: a command is driving the run.
    """
    run_dir = Path(run_dir).resolve()
    config = load_run_config(run_dir / "run.json")
    store = store_for(config)
    with _undriven(run_dir, "no restart is written"):
        # Read-only up to the digest: the log is replayed, nothing is opened for writing, and an
        # earlier restart's unfinished move is reported, not made.
        events = tuple(read_events(run_dir / "events.jsonl"))
        state = replay(events)
        pending = pending_move(store, events, state)
        head = store.head() if pending is None else pending.commit
        subtask_id = subtask if subtask is not None else subtask_of_role(state, role or "")
        # Both reach the successor's specification, so both are held to the canaries.
        seen = material.seen(note) or material.seen(by)
        if seen is not None:
            msg = f"the change shows material no session may read ({seen}): nothing is written"
            raise RunStateError(msg, subtask=subtask_id)
        proposal = propose(state, config, subtask_id, note=note, by=by, head=head, seq=len(events))
        answer: str | None = None
        if replan:
            proposal, answer = _with_replan(events, proposal)
        why = store.unmovable()
        if why is not None:
            # Checked before anything is written: a line whose branch move cannot be made would
            # leave the run waiting on a move no command can finish.
            msg = f"the run branch cannot be moved, so nothing is restarted: {why}"
            raise RunStateError(msg, subtask=subtask_id)
        if dry_run:
            return Outcome(proposal, pending=None if pending is None else pending.commit)
        if sha256 != proposal.sha256:
            msg = (
                "a restart names the digest its dry run printed, and this is not it: run "
                "the dry run again and read what it would do"
            )
            raise RunStateError(msg, expected=proposal.sha256, given=sha256 or "none")
        if pending is not None:
            store.move(pending.parent, pending.commit)
        record = RunRecord(config, run_dir, clock=clock)
        try:
            if len(record.log.events) != len(events):
                msg = "the run's log changed while the restart was read: nothing is written"
                raise RunStateError(msg, subtask=subtask_id)
            at = utc_stamp(clock())
            files = specifications(
                state,
                events,
                proposal,
                store,
                note=note,
                at=at,
                replanned=answer,
                limit=plan_sizes(config.limits.plan_scale)[0],
            )
            commit = store.commit(
                proposal.parent,
                files,
                f"Specifications for restart {proposal.number} of {proposal.subtask_id}\n\n"
                f"Written by physgate restart-role for run {config.run_id}.\n",
            )
            line = SubtaskRestarted(
                **record.envelope(),
                subtask_id=proposal.subtask_id,
                successor=proposal.successor,
                spec_path=proposal.spec_path,
                spec_sha256=_digest(files[proposal.spec_path]),
                number=proposal.number,
                by=proposal.by,
                os_user=os_user,
                note=note,
                note_sha256=proposal.note_sha256,
                parent=proposal.parent,
                commit=commit,
                superseded=tuple(
                    SupersededPass(
                        subtask_id=old,
                        successor=new,
                        spec_path=path,
                        spec_sha256=_digest(files[path]),
                    )
                    for old, new, path in proposal.superseded
                ),
                holds_closed=proposal.holds_closed,
                integration_reset=proposal.integration_reset,
                proposal_sha256=proposal.sha256,
                replanned=proposal.replanned,
            )
            record.emit(line)
        finally:
            record.close()
        store.move(proposal.parent, commit)
        return Outcome(proposal, line)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replanned_line(
    events: Sequence[Event], subtask_id: str, number: int
) -> RestartReplanned | None:
    """The re-plan made for ``subtask_id``'s restart ``number``, if one was made."""
    return next(
        (
            e
            for e in reversed(events)
            if isinstance(e, RestartReplanned) and (e.subtask_id, e.number) == (subtask_id, number)
        ),
        None,
    )


def _with_replan(events: Sequence[Event], proposal: Proposal) -> tuple[Proposal, str]:
    """``proposal`` bound to the answer its restart's re-plan gave, and that answer.

    Raises:
        RunStateError: no re-plan was made for this restart, it gave no answer, or it was made
            for another change or by another name.
    """
    line = replanned_line(events, proposal.subtask_id, proposal.number)
    if line is None:
        msg = "no re-plan was made for this restart: make it first, with the run's brief"
        raise RunStateError(msg, subtask=proposal.subtask_id, number=str(proposal.number))
    if line.spec is None:
        msg = (
            f"this restart's re-plan was spent without an answer ({line.cause}): restart "
            "without a re-plan"
        )
        raise RunStateError(msg, subtask=proposal.subtask_id, number=str(proposal.number))
    if (line.by, line.note_sha256) != (proposal.by, proposal.note_sha256):
        msg = "this restart's re-plan was made for another change or name: give the same ones"
        raise RunStateError(msg, subtask=proposal.subtask_id, number=str(proposal.number))
    bound = replace(proposal, replanned=line.seq, replanned_sha256=line.spec_sha256)
    return bound, line.spec


def pending_move(
    store: SpecStore, events: tuple[Event, ...], state: RunState
) -> SubtaskRestarted | None:
    """The restart line whose branch move a killed process left unmade; ``None`` if there is none.

    Only where the log's last move of the branch is a restart line and the branch is still at
    that line's parent; anywhere else the loop's own check of the run branch speaks.
    """
    last = next((e for e in reversed(events) if isinstance(e, SubtaskRestarted)), None)
    if last is None or state.run_head != last.commit:
        return None
    return last if store.head() == last.parent else None


def finish_move(store: SpecStore, run_dir: Path) -> bool:
    """Move the run branch to a restart's commit a killed process recorded and did not move to.

    Whether a move was finished. Nothing else is changed, so a move that cannot be made now is
    refused with what to put right, and the same command run again finishes it.

    Raises:
        RunStateError: the move is owed and the branch cannot be moved now.
    """
    log = Path(run_dir) / "events.jsonl"
    if not log.is_file():
        return False
    events = tuple(read_events(log))
    pending = pending_move(store, events, replay(events))
    if pending is None:
        return False
    why = store.unmovable()
    if why is not None:
        msg = (
            f"a restart's move of the run branch to {pending.commit} is owed and cannot be made: "
            f"{why}. Nothing was changed; put that right and run the command again"
        )
        raise RunStateError(msg, commit=pending.commit, parent=pending.parent)
    store.move(pending.parent, pending.commit)
    return True


class GitSpecs:
    """The run branch of a run's target repository, as the restart reads and writes it."""

    def __init__(self, run: RunGit) -> None:
        """Over ``run``'s layout; its run branch must exist."""
        self._run = run

    def head(self) -> str:
        """The run branch's head, read through git."""
        run = self._run
        pinned = verified_git_dir(run.repo, linked=False)
        if not branch_exists(run.repo, run.run_branch, git_dir=pinned):
            msg = "the run has no run branch in the target repository"
            raise RunStateError(msg, branch=run.run_branch)
        return head_of(run.repo, run.run_branch, git_dir=pinned)

    def read(self, commit: str, path: str) -> str:
        """The specification as ``commit`` holds it, read from git's objects."""
        try:
            return git_blob(self._run.repo, f"{commit}:{path}").decode("utf-8")
        except (GitError, UnicodeDecodeError) as exc:
            msg = "a specification the run issued cannot be read from its commit"
            raise RunStateError(msg, commit=commit, path=path) from exc

    def commit(self, parent: str, files: Mapping[str, str], message: str) -> str:
        """A commit of ``files`` on ``parent``'s tree, written as objects; no ref is touched."""
        repo = self._run.repo
        pinned = verified_git_dir(repo, linked=False)
        tree = git(repo, "rev-parse", f"{parent}^{{tree}}", git_dir=pinned).strip()
        for path, text in sorted(files.items()):
            blob = git(repo, "hash-object", "-w", "--stdin", stdin=text, git_dir=pinned).strip()
            tree = self._put(tree, PurePosixPath(path).parts, blob)
        return git(
            repo, "commit-tree", tree, "-p", parent, "-F", "-", stdin=message, git_dir=pinned
        ).strip()

    def _put(self, tree: str | None, parts: tuple[str, ...], blob: str) -> str:
        """``tree`` with the blob at ``parts`` in place, every tree on the way written anew."""
        repo = self._run.repo
        pinned = verified_git_dir(repo, linked=False)
        entries: dict[str, tuple[str, str, str]] = {}
        if tree is not None:
            listing = git(repo, "ls-tree", "-z", tree, git_dir=pinned)
            for row in filter(None, listing.split("\0")):
                meta, name = row.split("\t", 1)
                mode, kind, sha = meta.split(" ")
                entries[name] = (mode, kind, sha)
        head, *rest = parts
        if rest:
            below = entries.get(head)
            if below is not None and below[1] != "tree":
                msg = "a specification's directory is a file on the run branch"
                raise RunStateError(msg, path="/".join(parts))
            entries[head] = (
                "040000",
                "tree",
                self._put(below[2] if below else None, tuple(rest), blob),
            )
        else:
            entries[head] = ("100644", "blob", blob)
        rows = "".join(f"{m} {k} {s}\t{n}\0" for n, (m, k, s) in sorted(entries.items()))
        return git(repo, "mktree", "-z", stdin=rows, git_dir=pinned).strip()

    def contracts(self, commit: str) -> dict[str, str]:
        """Every interface contract ``commit`` issued, by path, read from git's objects."""
        try:
            paths = interface_contracts(self._run.repo, commit)
        except GitError as exc:
            msg = "the interface contracts the run issued cannot be listed from its commit"
            raise RunStateError(msg, commit=commit) from exc
        return {path: self.read(commit, path) for path in paths}

    def unmovable(self) -> str | None:
        """Why the branch cannot be moved in its integration worktree now; ``None`` if it can.

        The worktree must be there, git's own, on the run branch (the fast-forward moves the
        branch it has checked out), with no tracked file changed: what :meth:`move` needs.
        """
        run = self._run
        # Named by its place in the run directory, so a person knows which checkout to put right.
        try:
            where = run.integration.relative_to(run.run_dir).as_posix()
        except ValueError:
            where = run.integration.name
        place = f"the run's integration worktree ({where} in the run directory)"
        try:
            admin = verified_git_dir(run.integration, linked=True, common=common_dir(run.repo))
            on = git(run.integration, "symbolic-ref", "--quiet", "HEAD", git_dir=admin).strip()
            # Tracked changes only, as a fast-forward needs: an untracked file a gate left there
            # does not stop it. Without optional locks (as GIT_OPTIONAL_LOCKS=0), so a dry run's
            # look never rewrites the worktree's index.
            dirty = git(
                run.integration,
                "--no-optional-locks",
                "status",
                "--porcelain",
                "--untracked-files=no",
                git_dir=admin,
            ).strip()
        except (GitError, OSError) as exc:
            return f"{place} cannot be read ({exc})"
        if on != f"refs/heads/{run.run_branch}":
            return f"{place} is not on the run branch"
        if dirty:
            return f"{place} has changes no commit holds"
        return None

    def move(self, parent: str, commit: str) -> None:
        """Fast-forward the run branch from ``parent`` to ``commit`` in its integration worktree.

        Refused unless the branch is at ``parent``: the move is a compare-and-swap. The
        integration worktree, which has the branch checked out, is moved with it, so the next
        merge there starts from the new head.
        """
        run = self._run
        if self.head() != parent:
            msg = "the run branch moved since the restart was written: it is not moved again"
            raise RunStateError(msg, branch=run.run_branch, expected=parent)
        admin = verified_git_dir(run.integration, linked=True, common=common_dir(run.repo))
        git(run.integration, "merge", "--ff-only", "--quiet", commit, git_dir=admin)
