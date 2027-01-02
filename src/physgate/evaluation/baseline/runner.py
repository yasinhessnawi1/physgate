"""The baseline round: the raw arm on every trial a set of harness runs made on a tier version.

**What it is given.** A tier-set store, a role and a version id, and the harness run set: one
entry per harness trial, its run directory and its trial number. Nothing names a task. Each
harness run recorded the digest of the brief it was given, and the round finds the run's task
as the one task of the version, in any of its three tiers, with that brief. So the run set,
which a person writes and keeps anywhere, holds no held-out or validation id.

**Everything is refused before any session starts** (:func:`plan`), and before any
credential is read: a store a split or a session's work has not left clean; a version that
is not what its manifest says, or two of whose tasks share a brief, or that the register, read
now, marks exposed (a run may have seen it since the harness runs started); an entry whose run no
task of the version was given, that is listed twice, whose run recorded another endpoint
than the operator's (the record's endpoint is compared, never a destination for the
credential), whose run does not withhold the protected places of every role's root in the
store or did not look for the version's protected canaries and those listed under every
role's root in the store (the raw session withholds exactly what its run did, and looks
for what it looked for), or
whose run is an ablation run (never a baseline trial, in a development round too), whose
run executed another build of the session binary than another run of the set that recorded
one (the account is never compared), or whose run's token account cannot give a cap
(:func:`.arms.compare.harness_total`); and, unless the round is a development one, a
harness run that is not reportable or not from a clean checkout.

**Each trial** runs the raw arm once (:func:`.arms.raw.run_raw`) under a setup derived from
the harness run's own record (:func:`setup_from_run`), capped at that run's total, every class
of token counted. Its answer is scored harness-side by the scorer the caller gives; a session
the machine ended before an answer existed is run once more, whole, after the harness run's
own first infrastructure delay, and if the machine ends it again it is ``unscored``. The pair
is then held equal (:func:`.arms.compare.differences`): any difference but the two a
development round names (``reportable``, ``harness``) refuses the round, with the fields
named and nothing of the task. The trial is assembled by the trial layer
(:func:`.assemble.raw_trial`), excluded where its records say so.

**Where a trial lies.** Every trial, visible or protected, is made where a blind check's work
is: in the role's work root, which every run on the store withholds. Its directory holds two:
the session's own place, which alone is taken out of the run's held-out roots for its session,
and the harness's, beside it, where the copied answer, the session's record and the score are
written and which stays withheld with every other place those roots hold. The round's own
directory, where its finished visible trials and its records lie, is withheld from every
session besides. So a session reads and writes its own place and nothing else of the round. A
record in the role's root names the trial's directory before the session starts.

Once a trial is scored and compared, the harness moves it. A protected trial's whole directory
is renamed beneath the role's withheld root, ``withheld/baseline/<round id>/``: a validation or
held-out task's trial is never in a visible place, at any step. A visible trial's is moved
beneath the round's directory, ``work/<name>``, the destination made new, so one already there
refuses the move. Both are held out: the withheld root from every later session of the store,
the round's directory from every later session of the round (an entry's next session, after the
machine's end or a kill, as much as the next entry's), and a session's withheld-file tripwire
refuses every call of it once it finds one entry there that is not a directory or a regular
file with one name. So before either move every other entry of the trial's directory (the links
to the tool environment's programs, and anything the session made) is removed or made one, and
recorded in the harness's directory of the trial (:mod:`.secured`). Once moved, the store's
held-out roots and the round's directory are surveyed as a session's tripwire surveys them, and
the register read: either not clean stops the round there under its own name, its record of work
kept (:func:`_withheld_clean`). Where the round's directory lies on another filesystem than the
store, a visible trial's move is a copy, file by file: each file read as every file a session
could have reached is read (:func:`.orchestrator.session_files.open_beneath`: no link followed,
a regular file with no other name, under a size bound) and written as a new file, never through
a link; a link (made since the clearing) is copied as the link it is; anything else refuses the
move; and the trial's directory is removed only once the copy is whole. A move that fails
removes what it had made beneath the round's directory. The record is removed once the trial is
moved and checked. A round stopped at any step leaves the
trial's directory where it was, in the work root or moved whole, and the record, and nothing
starts on the store until a person has looked. A setup that cannot be made (no credential,
another binary) is refused before the record is written, so it leaves nothing. A protected
trial's records go beneath the withheld root too; the visible tier's lie in the round's own
directory.

**What it writes,** beside the visible trials: ``evaluation/tiers.json`` and ``baseline.json``
(:mod:`.record`), each a new file, counts and digests only.

**What the blind check flagged is left out.** A round on a version is refused unless the
version's blind check is recorded (:mod:`.tiers.checks`): a held-out tier nobody checked is not
scored. A harness trial of a held-out task the record flags is not run, and the held-out count
leaves it out; the tiers record says how many, with the check record's digest and its source.
The visible and validation tiers are run whole.

**An external task set** (a published benchmark's tasks, ARCH-143) is a source of its own, given
by its directory in place of a version (:func:`_external_tasks`): every task in it is an
external one of the role and of one benchmark, and the set lies outside the store. Its trials
are run as a visible tier's are, since a published task is no protected one, counted under
``external`` alone, and its round writes ``evaluation/external.json`` in place of
``tiers.json``. The store is still named and still refused when not clean, and every harness
run must still withhold its protected places and look for the canaries listed under every
role's root in the store; there is no version, so no version's own are asked for. Whether
an external number may be reported waits on its audit, which is a person's reading
(ARCH-143), never this module's.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import functools
import hashlib
import json
import os
import secrets
import shutil
import signal
import stat
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn, cast, get_args

from pydantic import Field, StringConstraints

from physgate.evaluation.baseline.caps import CellTrial, NoCapError, RawCap, raw_cap
from physgate.evaluation.baseline.pairs import (
    SETTLED_STOPS,
    STOP_CLEARED,
    SUPERSEDED_BY,
    HarnessPlace,
    HarnessRounds,
    PairError,
    RoundCell,
    baseline_lines,
    claim,
    claims,
    round_cell,
    run_key,
    standing,
    superseded_by,
)
from physgate.evaluation.baseline.record import (
    BASELINE_RECORD,
    EXTERNAL_RECORD,
    EXTERNAL_TIERS,
    TIERS_RECORD,
    VERSION_TIERS,
    BaselineRecord,
    ExternalSetRecord,
    SourceTier,
    TierCounts,
    pin_set,
    pin_set_sha256,
    record_bytes,
    tiers_record,
    write_new,
)
from physgate.evaluation.baseline.secured import (
    CLEARED,
    OUTSIDE,
    NameOutsideThePlace,
    PlaceNotCleared,
    clear_for_withholding,
)
from physgate.evaluation.harness_round_reruns import RerunCause, rerun_cause
from physgate.evaluation.observe.cost import DatedSheet
from physgate.evaluation.per_role.arms.compare import ComparisonError, differences, harness_total
from physgate.evaluation.per_role.arms.raw import (
    RawArmError,
    RawSetup,
    clean_left_session,
    held_out_but,
    held_out_seen,
    hold_tools,
    run_raw,
    withheld_halt,
)
from physgate.evaluation.per_role.arms.whole_tree import end_left_tree
from physgate.evaluation.per_role.assemble import (
    OWN_ENDS,
    ExcludedTrial,
    TrialExcludedError,
    raw_ended_by_infrastructure,
    raw_trial,
)
from physgate.evaluation.per_role.dropped import Dropped, dropped_of, summed
from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.per_role.report import TrialRecord
from physgate.evaluation.tiers.authoring import AuthoringError
from physgate.evaluation.tiers.base import _Frozen
from physgate.evaluation.tiers.canaries import store_canaries
from physgate.evaluation.tiers.checks import CheckRecord, LeftOut, left_out, said
from physgate.evaluation.tiers.heldout import tier_digest
from physgate.evaluation.tiers.issued import brief_sha256, given_the_brief_alone, issued_sha256
from physgate.evaluation.tiers.manifest import TierSet, practice_refusal, read_version
from physgate.evaluation.tiers.store import (
    BASELINE_DIR as BASELINE_DIR,
)
from physgate.evaluation.tiers.store import (
    PLACE as PLACE,
)
from physgate.evaluation.tiers.store import (
    WORKING,
    WorkRootHeld,
    WorkRootUnlockable,
    holding_work_root,
    leftover_refusal,
    living_session,
    make_role_root,
    protected_tier_refusal,
    role_root,
    running_session,
    spelling_refusal,
    spelt_as_on_disk,
    version_dir,
    withheld_refusal,
    withheld_root,
    work_refusal,
    work_root,
)
from physgate.evaluation.tiers.task import (
    PROTECTED_TIERS,
    ExternalSource,
    Role,
    Task,
    canonical_json,
    id_digest,
    parse_task,
)
from physgate.orchestrator.binaries import ClaudeBinary, measure
from physgate.orchestrator.canaries import canary_seen
from physgate.orchestrator.common import utc_stamp
from physgate.orchestrator.credentials import Credential, fingerprint, remove_secrets
from physgate.orchestrator.dispatch import (
    MAX_SESSION_FILE_BYTES,
    read_captured,
    read_shown,
    read_stream_file,
)
from physgate.orchestrator.exceptions import InvocationError, RunConfigError, RunStateError
from physgate.orchestrator.managed import answering_models
from physgate.orchestrator.review_root_record import recorded_review_root
from physgate.orchestrator.role_python import RolePython
from physgate.orchestrator.run_config import (
    HarnessState,
    RunConfig,
    load_run_config,
    require_endpoint,
)
from physgate.orchestrator.session_files import (
    FileRefused,
    open_beneath,
    read_beneath,
    read_bounded,
)
from physgate.orchestrator.usage_limit import (
    UsageLimit,
    end_at_the_clock,
    held_at,
    resume_after,
    resume_refusal,
    session_end,
)
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT as EXIT_WAITING_FOR_LIMIT
from physgate.oslayer.probe import Absent, Present
from physgate.reviewers.places import standing_review_material

#: Where a round's finished visible trials lie, beneath the round's own directory.
WORK = "work"
#: The differences a development round is held to without refusing: the harness run's own
#: state. Every other one refuses any round.
DEVELOPMENT_DIFFERENCES = frozenset({"reportable", "harness"})
TRIALS = "trials.jsonl"
SCORE = "score.json"
#: Inside a trial's directory, beside the session's own place (``PLACE``): the harness's.
HARNESS = "harness"

#: A trial's tier: one of a version's three, or ``external`` for an external set's.
TierName = SourceTier


#: The round's own account of where it stands, in its directory: one line per step, each
#: appended and synced before the step it names goes on. It names entries by their place in
#: the run set and sessions by their number, never a task, and holds no outcome.
LEDGER = "ledger.jsonl"
LEDGER_FORMAT = 1
#: How the round left off, in its directory, written whole at each stop: its status and wait.
ROUND_RECORD = "round.json"
#: The exit status while the round waits for a person (a refused credential to replace): the
#: harness round driver's value and name, so one launch script reads both arms alike.
EXIT_WAITING_FOR_A_PERSON = 77
#: The causes a raw session's end is waited on for, as the harness arm names them.
USAGE_LIMIT = "usage_limit"
CREDENTIAL_REFUSED = "credential_refused"
#: The round's own rule for a session its wall clock stopped, under two names, each on the
#: ledger's first line and in the pin set of its ``baseline.json``. The first, ``wait``: one the
#: account's usage limit had blocked by then waits for the reset and is run again. A round that
#: names none reads every such session as the arm's own end, as every round did before the rule.
USAGE_LIMIT_AT_THE_CLOCK = "usage_limit_at_the_clock"
#: The second, ``run_again``, never without the first: one whose credential was refused by then,
#: that had met an API error it had not come back from, or that no model ever answered, is run
#: again as where that ended a session by itself. A name of its own, since the first one speaks
#: of the usage limit alone, and a round that records only that one keeps exactly its meaning.
MACHINE_END_AT_THE_CLOCK = "machine_end_at_the_clock"
#: The rule by the last name a round records of it: ``run_again`` holds ``wait`` as well.
AtTheClock = Literal["wait", "run_again"]
#: What a round begun now records for it.
AT_THE_CLOCK_IN_A_NEW_ROUND: AtTheClock | None = "run_again"


def named_at_the_clock(rule: AtTheClock | None) -> dict[str, str]:
    """``rule`` as a round's records name it: each name and its value; empty for no rule."""
    if rule is None:
        return {}
    named = {USAGE_LIMIT_AT_THE_CLOCK: "wait"}
    if rule == "run_again":
        named[MACHINE_END_AT_THE_CLOCK] = "run_again"
    return named


#: How a round left off: every trial recorded, waiting for the account's usage limit to reset,
#: or waiting for a person. The harness round driver's words.
Status = Literal["done", "waiting_for_limit", "waiting_for_a_person"]
#: How the machine ended a raw session, as the round reads it: the account's usage limit, a
#: refused credential, or any other end of the machine's before an answer existed.
MachineEnd = Literal["usage_limit", "credential_refused", "machine"]
#: What the round does after a session (:func:`next_step`).
Step = Literal["wait_for_limit", "wait_for_a_person", "once_more", "record"]


class BaselineError(PerRoleError):
    """The round cannot be run, or was stopped, for a reason it names: no task content."""


class Stopped(BaseException):  # noqa: N818 - the process told to stop, as an interrupt is
    """A stop signal (SIGTERM, an interrupt, a hang-up) reached the round's process.

    Raised in the main thread by the command's handler (:mod:`.baseline.cli`), so every way out
    of a session runs as it does on any error: the arm ends its session with its process group
    and removes its credential; the round clears the session's place of the credential and the
    sentinel's record, and names the stop on a ``signalled`` line with what it left. The next
    start then goes on as after any kill: the session never ended, so it is run again as if it
    had not run, and nothing is spent.
    """

    def __init__(self, signum: int) -> None:
        """A stop by the signal ``signum``."""
        super().__init__(f"stopped by signal {signum}")
        self.signum = signum
        #: The entry the round was at, and whether a session of it had started.
        self.entry: int | None = None
        self.session_started = False


class RoundWaits(Exception):  # noqa: N818 - a state the round stops in, not a fault
    """The round stopped to wait: for the account's usage limit to reset, or for a person.

    Nothing is spent by it. ``waiting`` names the entry by its place in the run set and why,
    and for the limit the instant after which a start goes on (``resume_after``) and whether a
    person's word would let it go on sooner (``word_helps``).
    """

    def __init__(self, status: Status, round_id: str, waiting: dict[str, Any]) -> None:
        """A wait of the round ``round_id``, of ``status``, at ``waiting``."""
        super().__init__(f"the round waits: {status}")
        self.status = status
        self.round_id = round_id
        self.waiting = waiting

    @property
    def exit_code(self) -> int:
        """The status the command exits with: the harness round driver's for the same wait."""
        if self.status == "waiting_for_limit":
            return EXIT_WAITING_FOR_LIMIT
        return EXIT_WAITING_FOR_A_PERSON

    def printed(self) -> dict[str, Any]:
        """The line the command prints, and the round's record says: the status and the wait."""
        return {"format": 1, "round": self.round_id, "status": self.status, "waiting": self.waiting}


def machine_end(
    record: Mapping[str, Any],
    stream: Path,
    task: Task,
    *,
    at_the_clock: AtTheClock | None = None,
) -> tuple[MachineEnd | None, UsageLimit | None]:
    """How the machine ended a raw session, read from its own record and stream; ``None`` if not.

    A session whose records exclude it is no machine end: it is assembled as excluded, whatever
    else its stream says; one whose record says a canary showed never comes this far, since the
    round stops on it first (:func:`_after_session`). Of
    the rest, a session the arm itself stopped (its cap, its wall clock) is the arm's own end,
    but where the round has a rule for its wall clock (``at_the_clock``) and the session's
    record shows that something else had ended its work by then (:func:`_end_beside_the_clock`).
    Every other session is read as the harness arm reads a role session's end
    (:func:`.orchestrator.usage_limit.session_end`, on the stream's bytes): an end the stream
    names as the account's usage limit is the limit, with the limit as the stream gave it, and
    one whose request was refused for its credential is that; each whether or not the session
    wrote an answer first, since neither is a trial's end. Any other end of the machine's before
    an answer existed (:func:`.per_role.assemble.raw_ended_by_infrastructure`) is ``machine``.

    Raises:
        ReportError: the record is not of ``task``.
    """
    try:
        machine = raw_ended_by_infrastructure(record, stream, task)
    except TrialExcludedError:
        return None, None
    if record.get("end") in OWN_ENDS:
        if at_the_clock is None or record.get("end") != "wall_clock":
            return None, None
        return _end_beside_the_clock(record, stream, at_the_clock)
    end, limit = session_end(
        read_stream_file(stream),
        read_captured(stream).result,
        exit_code=record.get("exit_code"),
        stopped_at_wall_clock=False,
    )
    if end.cause == USAGE_LIMIT and limit is not None:
        return "usage_limit", limit
    if end.cause == CREDENTIAL_REFUSED:
        return "credential_refused", None
    return ("machine" if machine else None), None


def _end_beside_the_clock(
    record: Mapping[str, Any], stream: Path, rule: AtTheClock
) -> tuple[MachineEnd | None, UsageLimit | None]:
    """What had ended a session's work by the time its wall clock stopped it; ``None`` for nothing.

    The session is asked what the harness asks of its own
    (:func:`.orchestrator.usage_limit.end_at_the_clock`), and only what its record shows counts:
    the usage limit under either rule, and under ``run_again`` alone these besides:

    - its credential was refused, whether or not it wrote an answer first;
    - it met an API error it had not come back from, or no model ever answered it, where it left
      no answer: ``machine``, as such an end is where it ended a session by itself. A session
      that did leave one is scored on it, there as here.

    One that another model than its pin answered is neither of the two: the pair check refuses
    it, as it does a session that was at work, and as the round has it refuse one the limit had
    blocked (:func:`_after_session`). Any other end the
    record names beside the clock (its turns, a completed session, a sandbox that would not
    start though a model had answered) leaves the clock the arm's own end. A result that says
    the session completed counts as that only with exit status 0. With any other status, as a
    client the clock stopped leaves, the stream is read instead: a session no model answered is
    ``machine`` there, whatever its result says of completion.
    """
    captured = read_captured(stream)
    end, limit = end_at_the_clock(
        read_stream_file(stream),
        captured.result,
        exit_code=record.get("exit_code"),
        claude_version=record["pins"].get("claude_version"),
    )
    if end.cause == USAGE_LIMIT:
        return ("usage_limit", limit) if limit is not None else (None, None)
    models = answering_models(captured.answered)
    if rule != "run_again" or models not in ([], [record["pins"]["model"]]):
        return None, None
    if end.cause == CREDENTIAL_REFUSED:
        return "credential_refused", None
    faulted = end.cause in ("api_error", "no_result")
    unanswered = end.cause == "sandbox_unavailable" and not models
    if (faulted or unanswered) and record.get("answer") != "found":
        return "machine", None
    return None, None


def next_step(end: MachineEnd | None, once_more_spent: bool) -> Step:
    """What the round does after a session that ended so: the one place its rule is held.

    The account's usage limit and a refused credential are never a trial's end and never spend
    its one more go, however often they come: the round waits, for the reset or for a person,
    and then runs the session again as if it had not run. Any other end of the machine's before
    an answer existed is run once more, once; after that it is recorded, as ``unscored``. Every
    other end is recorded as it is.
    """
    if end == "usage_limit":
        return "wait_for_limit"
    if end == "credential_refused":
        return "wait_for_a_person"
    if end == "machine" and not once_more_spent:
        return "once_more"
    return "record"


def stopped_entry_refusal(index: int, because: str, once_more: str | None = None) -> NoReturn:
    """Refuse to go on past an entry the round stopped on for a cause, after its session started.

    The round's ledger names the stop (a ``stopped`` line): a pair that differs, other pins, an
    error, or a move that failed. A stop is never a kill: a killed round is resumed and its
    entry run again, spending nothing, but an entry stopped for a cause is never given to the
    raw arm again in this round. It may be run once more only as a new round of its one entry,
    once the cause is removed (``--rerun-of`` names this round there), and its first session's
    records are never read. A stop that may be an exposure (a held-out canary shown, a file with
    a name outside the trial's place, a session whose sentinel halted on the withheld-file
    check) is refused here the same and is never run once more, as
    is a trial that no longer lies where the round kept it. A stop of a trial's move alone, or
    on an error once its score was written, is not refused here: the round's resume settles it.

    ``once_more``: what is said of the entry's once more where the usual words would promise
    one it will not be given, or not yet (:func:`_once_more_words`).

    Raises:
        BaselineError: always (``entry_stopped``).
    """
    msg = (
        f"the round stopped on this entry after its session started ({because}); a stopped entry "
        "is never run again in its round, "
    )
    msg += "only once more as a new round of its one entry" if once_more is None else once_more
    raise BaselineError(
        msg,
        entry=str(index),
        refused_because="entry_stopped",
        because=because,
        session_started="true",
    )


class RunSetEntry(_Frozen):
    """One harness trial: the run's directory and the trial's number."""

    run_dir: Annotated[str, StringConstraints(pattern=r"^/.+")]
    trial: Annotated[int, Field(ge=0)]


class RunSet(_Frozen):
    """The harness trials a round is held to, each named by its run, never by its task."""

    format: Literal[1]
    trials: tuple[RunSetEntry, ...] = Field(min_length=1)


@dataclass(frozen=True)
class Planned:
    """One harness trial, read and found, ready for its raw session."""

    index: int
    entry: RunSetEntry
    config: RunConfig
    task: Task
    tier: TierName
    cap: int
    #: Where the harness run's reviews ran, as it recorded it: inside its own run directory
    #: (:func:`_require_reviewed_inside`), withheld from the raw session whole.
    review_root: Path
    #: The step of the cap rule that gave ``cap``, and its inputs (:mod:`.caps`).
    cap_rule: RawCap
    #: The harness trial the entry pairs, as the pair register names it (:mod:`.pairs`): the
    #: harness round and place that placed its run, or the run itself where no round did.
    pair: str = ""

    @property
    def no_figure(self) -> bool:
        """Whether its harness trial gave no figure: its raw trial runs at the end of the cell."""
        return self.cap_rule.rule != "pair"


#: The raw arm: one session on the task, in a new directory, capped; its record.
Arm = Callable[..., dict[str, Any]]
#: The harness-side scorer: the task and the answer's path; the score.
Scorer = Callable[[Task, Path], Mapping[str, Any]]
#: The raw arm's setup for a harness run's record and the task's role.
SetupFor = Callable[[RunConfig, Role], RawSetup]


def setup_from_run(
    config: RunConfig,
    role: Role,
    *,
    binary: str,
    credential: Credential,
    install_bin: Path,
    os_layer: Present | Absent,
    role_python: RolePython | None,
    base_url: str | None,
    harness: HarnessState | None,
) -> RawSetup:
    """The raw arm's setup, every pin taken from the harness run's own record.

    What the record names, the raw session is given: the binary's version, the role's model,
    effort, output-token limit, reasoning display, bounds, held-out roots and canaries,
    network, tool environment and tool servers. What this machine supplies (the binary, the
    credential, the installation, the OS layer and the interpreter as measured now) is
    compared with the record afterwards, never assumed equal; ``harness`` is the checkout the
    round runs from, recorded with every session and held to the harness run's. The endpoint is
    the operator's, ``base_url``, never the record's: the credential goes where the operator
    says, and the record's endpoint is only held against it (:func:`plan`).

    Raises:
        BaselineError: the run pinned no model for the role.
    """
    model = config.models.roles.get(role)
    if model is None:
        msg = "the harness run pinned no model for the role"
        raise BaselineError(msg, role=role)
    return RawSetup(
        binary=binary,
        claude_version=config.claude_version,
        model=model,
        effort=config.effort,
        max_output_tokens=config.max_output_tokens,
        thinking_display=config.thinking_display,
        bounds=config.bounds,
        credential=credential,
        base_url=base_url,
        install_bin=install_bin,
        role_python=role_python,
        held_out=tuple(config.held_out),
        held_out_canaries=tuple(config.held_out_canaries),
        network=config.network,
        os_layer=os_layer,
        # The tools the run's sessions computed and built with, and the servers it offered
        # from them: the raw session is given both as the run recorded them, held to them
        # before and after it runs (``RawSetup``), and offered only the baseline profile's.
        tool_environment=config.tool_environment,
        tool_servers=config.tool_servers,
        held_out_sha256=tuple(config.held_out_sha256),
        # The run roots the harness run withheld whole, where the round's harness runs lie.
        withheld_whole=tuple(config.withheld_whole),
        # The standing review root, where a run made by hand reviews by convention: refused to
        # the raw session whole, every packet, reviewer's record and the key for labels there,
        # where the harness run names a held-out tier. The harness run's own review root is
        # added for each trial (:func:`_one_trial`).
        withheld_reads=standing_review_material(config.held_out),
        harness=harness,
    )


def _tasks(directory: Path) -> dict[str, tuple[TierName, Task]]:
    """Every task of the version at ``directory``, by the digest a run given it records.

    That is the digest of what a session is given for it (:func:`.tiers.issued.issued_sha256`);
    two tasks are still held apart by their briefs alone.

    Raises:
        BaselineError: a task cannot be read, or two share a brief; counts and the tier only.
    """
    found: dict[str, tuple[TierName, Task]] = {}
    for tier in VERSION_TIERS:
        here = directory / tier
        for entry in sorted(p for p in here.iterdir() if p.is_dir() and not p.is_symlink()):
            try:
                task = parse_task((entry / "task.json").read_bytes())
            except (OSError, PerRoleError) as exc:
                # The error may name the task; only its tier is said.
                msg = f"a task of the {tier} tier cannot be read"
                raise BaselineError(msg, tier=tier) from exc
            if brief_sha256(task) in {brief_sha256(t) for _, t in found.values()}:
                msg = "two tasks of the version share a brief, so a run's task cannot be told"
                raise BaselineError(msg, tier=tier)
            found[_issued(task, tier)] = (tier, task)
    return found


def _issued(task: Task, tier: str) -> str:
    """The digest a run given ``task`` records, or the refusal of a task no session can be given.

    Raises:
        BaselineError: the task gives values its scorer cannot read; only the tier is said.
    """
    try:
        return issued_sha256(task)
    except PerRoleError:
        msg = f"a task of the {tier} tier gives values its scorer cannot read"
        raise BaselineError(msg, tier=tier, refused_because="task_not_issuable") from None


def _of(tasks: Mapping[str, tuple[TierName, Task]]) -> list[Task]:
    return [task for _, task in tasks.values()]


def _external_tasks(
    store: Path, role: Role, directory: Path
) -> tuple[ExternalSetRecord, dict[str, tuple[TierName, Task]]]:
    """The external set at ``directory``: its record, and every task by what a run given it records.

    Raises:
        BaselineError: the set holds no task, holds one that is not an external task of the
            role, mixes benchmarks, or two of its tasks share a brief.
    """
    real = directory.resolve()
    entries = sorted(p for p in real.iterdir() if p.is_dir() and not p.is_symlink())
    found: dict[str, tuple[TierName, Task]] = {}
    benchmarks: set[str] = set()
    for entry in entries:
        try:
            task = parse_task((entry / "task.json").read_bytes())
        except (OSError, PerRoleError) as exc:
            msg = "a task of the external set cannot be read"
            raise BaselineError(msg, external=str(directory)) from exc
        if not isinstance(task.source, ExternalSource) or task.role != role:
            # Not named: a tier's task put here may be a protected one.
            msg = f"the external set holds a task that is not an external one of the {role} role"
            raise BaselineError(msg, external=str(directory), tier=task.tier)
        benchmarks.add(task.source.benchmark)
        if brief_sha256(task) in {brief_sha256(t) for _, t in found.values()}:
            msg = "two tasks of the external set share a brief, so a run's task cannot be told"
            raise BaselineError(msg, external=str(directory))
        found[_issued(task, "external")] = ("external", task)
    if not found:
        msg = "the external set holds no task"
        raise BaselineError(msg, external=str(directory))
    if len(benchmarks) != 1:
        msg = "an external set is one benchmark's tasks, and this one mixes several"
        raise BaselineError(msg, external=str(directory), benchmarks=",".join(sorted(benchmarks)))
    record = ExternalSetRecord(
        format=1,
        benchmark=benchmarks.pop(),
        role=role,
        tasks=len(found),
        sha256=tier_digest(real),
    )
    return record, found


def plan(
    store: Path,
    role: Role,
    version: str | None,
    runs: RunSet,
    *,
    base_url: str | None,
    development: bool = False,
    external: Path | None = None,
    cell: RunSet | None = None,
    shakedown: bool = False,
    own_places: frozenset[Path] = frozenset(),
) -> tuple[TierSet | ExternalSetRecord, list[Planned]]:
    """Every harness trial of ``runs``, read and found, or the round refused before it starts.

    The round's source is the store's ``version``, or the external set at ``external``: one.
    Each entry is the harness trial it pairs (:mod:`.pairs`): the harness round's place that
    placed its run, or the run itself where no round did; two entries of one harness trial
    refuse the round. Each entry's cap is taken by the rule of :mod:`.caps`: its harness run's
    total; for one that gives no figure, from its cell, the largest of its task's other trials,
    else the cell's median. The cell is the entry's own harness round's set of its tier
    (:func:`.pairs.round_cell`), found from the entry and never from a file a person names, and
    only once that round has ended; a run no harness round placed has a cell only in a
    development or an external round, its round's own run set. ``cell``, where given, is held to
    be that set, or the round is refused: it is never what a cap is taken from. The rule's step
    and inputs, and the cell's origin, are recorded with each trial. A practice version is
    refused unless the round is told it is a shakedown (``shakedown``). ``own_places``: what a
    round being resumed left in the store's work root and role root itself, which it settles, so
    they do not refuse it.

    Raises:
        BaselineError: the store, the source or an entry refuses the round; it names the
            entry by its place in the run set, never by its task.
    """
    if (version is None) == (external is None):
        msg = "a round names one source: a tier version or an external task set"
        raise BaselineError(msg, refused_because="one_source")
    # Before the store's own scan, which would read a set put in the store as work left there.
    if external is not None and external.resolve().is_relative_to(store.resolve()):
        msg = "an external task set is kept apart from the store's tiers, and this one is in it"
        raise BaselineError(msg, external=str(external))
    refusal = leftover_refusal(store, ignoring=own_places)
    if refusal is not None:
        raise BaselineError(refusal[1], refused_because=refusal[0])
    source: TierSet | ExternalSetRecord
    leaving: frozenset[str] = frozenset()
    if version is not None:
        directory = version_dir(store, role, version)
        source = read_version(directory)
        practice = practice_refusal(source, shakedown=shakedown)
        if practice is not None:
            raise BaselineError(practice[1], refused_because=practice[0])
        tasks = _tasks(directory)
        _require_unexposed(store, role, version)
        leaving = _left_out_ids(store, role, source, tasks)[1]
    else:
        assert external is not None  # one of the two, checked above
        source, tasks = _external_tasks(store, role, external)
    canaries = {task.canary for _, task in tasks.values() if task.canary is not None}
    canaries |= _listed(store)
    of_what = "this version" if version is not None else "this external set"
    planned: list[Planned] = []
    found_trials: list[_Found] = []
    seen: set[str] = set()
    binary_seen: ClaudeBinary | None = None
    rounds = HarnessRounds(store, role)
    for index, entry in enumerate(runs.trials):
        where = {"entry": str(index)}
        place = _place_of(rounds, entry, where)
        pair = run_key(entry.run_dir, entry.trial) if place is None else place.key
        if pair in seen:
            # The same run twice, or two draws of one harness trial: one raw trial a pair.
            msg = "a harness trial is listed twice in the run set"
            raise BaselineError(msg, **where, refused_because="pair_listed_twice")
        seen.add(pair)
        run_dir = Path(entry.run_dir)
        config = load_run_config(run_dir / "run.json")
        try:
            require_endpoint(config, base_url)
        except RunConfigError as exc:
            msg = (
                "the harness run recorded another endpoint than the one given here; the "
                "record names a place to compare with, never one a credential is sent to"
            )
            raise BaselineError(msg, **where, **exc.context) from None
        _require_withheld(store, role, config, canaries, where)
        reviewed = _require_reviewed_inside(run_dir, where)
        found = tasks.get(config.brief_sha256)
        if found is None and given_the_brief_alone(config.brief_sha256, _of(tasks)):
            msg = f"the harness run was given a task of {of_what}'s brief without its values"
            raise BaselineError(msg, **where, refused_because="given_the_brief_alone")
        if found is None:
            msg = f"the harness run was given no task of {of_what}"
            raise BaselineError(msg, **where)
        tier, task = found
        if tier == "held_out" and task.id in leaving:
            # A task the version's check flagged is left out of every held-out count: no raw
            # trial is run on it, and the round's record says how many and which were left out.
            continue
        if config.ablation:
            # Never reportable, which a development round forgives; its own kind it does not:
            # an ablation run's numbers are of a harness with a part taken away.
            msg = "the harness run is an ablation run; no baseline is held to one"
            raise BaselineError(msg, **where)
        if not development and not (config.reportable and config.harness.clean):
            msg = (
                "the harness run is not reportable or not from a clean checkout; no baseline "
                "is held to it but a development round"
            )
            raise BaselineError(msg, **where)
        # The binary is held as the build it is, its bytes and platform, never as a version
        # string: a run that recorded no build cannot be held to the raw session's.
        if config.binary is None:
            msg = "the harness run recorded no build of the session binary to hold a baseline to"
            raise BaselineError(msg, **where, refused_because="binary")
        if binary_seen is not None and binary_seen != config.binary:
            msg = "the harness runs executed different builds of the session binary"
            raise BaselineError(msg, **where, refused_because="binary")
        binary_seen = config.binary
        found_trials.append(_Found(index, entry, config, task, tier, reviewed, place, pair))
    by_hand = development or external is not None
    caps = _Caps(runs, cell, tasks, leaving, by_hand=by_hand)
    if cell is not None:
        caps.hold_the_given_cell(found_trials)
    for each in found_trials:
        rule = caps.rule(each)
        planned.append(
            Planned(
                each.index,
                each.entry,
                each.config,
                each.task,
                each.tier,
                rule.cap,
                each.reviewed,
                rule,
                each.pair,
            )
        )
    return source, planned


@dataclass(frozen=True)
class _Found:
    """One entry of the run set as the plan found it, before its cap."""

    index: int
    entry: RunSetEntry
    config: RunConfig
    task: Task
    tier: TierName
    reviewed: Path
    #: The harness round's place that placed the entry's run, or ``None`` where none did.
    place: HarnessPlace | None
    pair: str


def _place_of(
    rounds: HarnessRounds, entry: RunSetEntry, where: Mapping[str, str]
) -> HarnessPlace | None:
    """The harness round's place the entry's run is a draw of, held to the entry's trial number.

    Raises:
        BaselineError: a harness round's ledger cannot be read, or the entry gives the run
            another trial number than its round's place has (``not_the_place_s_trial``).
    """
    try:
        place = rounds.place_of(entry.run_dir)
    except PairError as exc:
        raise BaselineError(str(exc), **where, **exc.context) from None
    if place is not None and place.trial != entry.trial:
        msg = "the entry gives its harness run another trial number than its round's place has"
        raise BaselineError(msg, **where, refused_because="not_the_place_s_trial")
    return place


class _Caps:
    """Each entry's cap by the rule of :mod:`.caps`, its cell found from the entry."""

    def __init__(
        self,
        runs: RunSet,
        cell: RunSet | None,
        tasks: Mapping[str, tuple[TierName, Task]],
        leaving: frozenset[str],
        *,
        by_hand: bool,
    ) -> None:
        self.runs, self.cell, self.tasks, self.leaving = runs, cell, tasks, leaving
        #: Whether a run no harness round placed may be capped from the round's own run set: in a
        #: development or an external round only, whose figures are never the experiment's.
        self.by_hand = by_hand
        self._given: _Cell | None = None

    def given(self) -> _Cell:
        """The round's own run set, or ``cell``, as the cell of runs no harness round placed."""
        if self._given is None:
            self._given = _cell_trials(self.runs, self.cell, self.tasks, self.leaving)
        return self._given

    def hold_the_given_cell(self, found: Sequence[_Found]) -> None:
        """Hold a cell given by name to be the one the entries' own harness round gives.

        Raises:
            BaselineError: ``cell_not_the_round_s``: the entries are not of one harness round's
                tier, or the cell given is not that round's set of it.
        """
        places = {(f.place.held.round_id, f.place.tier) for f in found if f.place is not None}
        if not places:
            if not self.by_hand:
                msg = "a cell is the harness round's own, and no harness round placed these runs"
                raise BaselineError(msg, refused_because="no_harness_round")
            return
        first = next(f.place for f in found if f.place is not None)
        if len(places) != 1 or any(f.place is None for f in found):
            msg = (
                "a cell given by name is one harness round's set of one tier; these entries are not"
            )
            raise BaselineError(msg, refused_because="cell_not_the_round_s")
        try:
            own = round_cell(first)
        except PairError as exc:
            raise BaselineError(str(exc), **exc.context) from None
        assert self.cell is not None  # called only where one is given
        given = [(os.path.realpath(e.run_dir), e.trial) for e in self.cell.trials]
        if given != [(os.path.realpath(r), t) for r, t, _ in own.trials]:
            msg = (
                "the cell given is not the harness round's own set of the tier; the cap is taken "
                "from the round's own set, and a cell given by name must be it"
            )
            raise BaselineError(msg, refused_because="cell_not_the_round_s")

    def rule(self, found: _Found) -> RawCap:
        """The entry's cap: its run's total, or for one with no figure its cell's rule.

        Raises:
            BaselineError: the entry's cap cannot be taken; it names the entry by its place.
        """
        where = {"entry": str(found.index)}
        run_dir = Path(found.entry.run_dir)
        figure = harness_figure(run_dir)
        if figure is not None:
            # Its own total, the rule's first step, recorded at its place in the cell's run set
            # as before the cell was found from the round: the given cell's place, else its own.
            place = found.index
            if self.cell is not None:
                place = self.given().own(found.entry, found.tier, found.index).place
            return RawCap("pair", figure, ((place, figure),))
        if found.place is None:
            if not self.by_hand:
                msg = (
                    "the harness trial gives no figure, and its cap is taken from its harness "
                    "round's cell; no harness round placed this run"
                )
                raise BaselineError(msg, **where, refused_because="no_harness_round")
            given = self.given()
            return self._capped(
                given.own(found.entry, found.tier, found.index), given.of(found.tier), where
            )
        if not found.place.final:
            msg = (
                "the run is a draw its harness round did not keep; a trial with no figure is "
                "capped only as the draw its round kept"
            )
            raise BaselineError(msg, **where, refused_because="not_the_final_draw")
        try:
            cell = round_cell(found.place)
        except PairError as exc:
            raise BaselineError(str(exc), **where, **exc.context) from None
        trials = self._round_trials(cell, where)
        real = os.path.realpath(found.entry.run_dir)
        own = next(
            t
            for (r, _, _), t in zip(cell.trials, trials, strict=True)
            if os.path.realpath(r) == real
        )
        return replace(self._capped(own, trials, where), cell=cell.origin())

    def _round_trials(self, cell: RoundCell, where: Mapping[str, str]) -> list[CellTrial]:
        """The round's cell as the rule reads it: each trial by its place in the round's set."""
        trials = []
        for place, (run_dir, _, excluded) in enumerate(cell.trials):
            config = load_run_config(Path(run_dir) / "run.json")
            if config.ablation:
                msg = "a trial of the harness round's cell is an ablation run; no cap is from one"
                raise BaselineError(
                    msg, **where, cell_entry=str(place), refused_because="cell_ablation"
                )
            # A trial the round kept as excluded is in its set and gives no figure.
            total = None if excluded else harness_figure(Path(run_dir))
            trials.append(CellTrial(place, config.brief_sha256, total))
        return trials

    @staticmethod
    def _capped(own: CellTrial, cell: Sequence[CellTrial], where: Mapping[str, str]) -> RawCap:
        try:
            return raw_cap(own, cell)
        except NoCapError as exc:
            raise BaselineError(str(exc), **where, **exc.context) from None


def harness_figure(run_dir: Path) -> int | None:
    """The harness run's token total, or ``None`` where it gives no figure: the one reading.

    A run gives no figure where :func:`.arms.compare.harness_total` refuses it: its token
    account cannot show every token it spent (it was ended for good by the machine, it stopped
    where nothing continues it, or a session a killed orchestrator left was read without a
    result), or it halted on an incident. Its raw trial is then capped by the rule of
    :mod:`.caps`.
    """
    try:
        return harness_total(run_dir)
    except ComparisonError:
        return None


@dataclass(frozen=True)
class _Cell:
    """The cell's harness trials, as the cap rule reads them, and where each entry stands in it."""

    trials: tuple[tuple[TierName, CellTrial], ...]
    #: Each trial of the cell by its run directory (resolved) and trial number.
    places: Mapping[tuple[str, int], int]

    def of(self, tier: TierName) -> list[CellTrial]:
        return [trial for here, trial in self.trials if here == tier]

    def own(self, entry: RunSetEntry, tier: TierName, index: int) -> CellTrial:
        place = self.places.get((os.path.realpath(entry.run_dir), entry.trial))
        if place is None:
            msg = "the harness trial is not one of the cell's its cap is taken from"
            raise BaselineError(msg, entry=str(index), refused_because="not_in_the_cell")
        return next(trial for here, trial in self.trials if trial.place == place and here == tier)


def _cell_trials(
    runs: RunSet,
    cell: RunSet | None,
    tasks: Mapping[str, tuple[TierName, Task]],
    leaving: frozenset[str],
) -> _Cell:
    """The cell's harness trials: ``cell``'s, or the round's own run set's where none is given.

    Each is read as the plan reads an entry: its run's task by its brief, its tier, its figure. A
    held-out task the version's check flagged is in no cell.

    Raises:
        BaselineError: a trial of the cell is listed twice, is an ablation run, or its run was
            given no task of the source; it is named by its place in the cell's run set.
    """
    given = runs if cell is None else cell
    trials: list[tuple[TierName, CellTrial]] = []
    places: dict[tuple[str, int], int] = {}
    for place, entry in enumerate(given.trials):
        key = (os.path.realpath(entry.run_dir), entry.trial)
        if key in places:
            msg = "a harness trial is listed twice in the cell's run set"
            raise BaselineError(msg, cell_entry=str(place))
        run_dir = Path(entry.run_dir)
        config = load_run_config(run_dir / "run.json")
        if config.ablation:
            # An ablation run is a harness with a part taken away: its figure is never one of the
            # cell's, so no raw trial's cap is taken from it.
            msg = "a trial of the cell's run set is an ablation run; no cap is taken from one"
            raise BaselineError(msg, cell_entry=str(place), refused_because="cell_ablation")
        brief = config.brief_sha256
        found = tasks.get(brief)
        if found is None and given_the_brief_alone(brief, _of(tasks)):
            msg = "a harness trial of the cell was given a task's brief without its values"
            raise BaselineError(msg, cell_entry=str(place), refused_because="given_the_brief_alone")
        if found is None:
            msg = "a harness trial of the cell was given no task of the round's source"
            raise BaselineError(msg, cell_entry=str(place))
        tier, task = found
        if tier == "held_out" and task.id in leaving:
            continue
        places[key] = place
        trials.append((tier, CellTrial(place, brief, harness_figure(run_dir))))
    return _Cell(tuple(trials), places)


def _check_of(store: Path, role: Role, manifest: TierSet) -> CheckRecord:
    """The version's check record, or the round refused.

    Raises:
        BaselineError: the version has no record (``held_out_unchecked``: no round is held to a
            version whose held-out tier nobody checked), or its record refuses as read.
    """
    from physgate.evaluation.tiers.measure import checked

    try:
        return checked(store, role, manifest)
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "check_record_unreadable")
        raise BaselineError(str(exc), refused_because=reason) from None


def _left_out_ids(
    store: Path, role: Role, manifest: TierSet, tasks: Mapping[str, tuple[TierName, Task]]
) -> tuple[LeftOut, frozenset[str]]:
    """What the version's check leaves out of its held-out tier, and those tasks' ids.

    Raises:
        BaselineError: the version has no check record, its record refuses as read
            (:func:`_check_of`), or a digest it flags is not exactly one held-out task's;
            nothing is named.
    """
    record = _check_of(store, role, manifest)
    held = [task.id for tier, task in tasks.values() if tier == "held_out"]
    by_digest = Counter(id_digest(task) for task in held)
    if any(by_digest[digest] != 1 for digest in record.flagged):
        msg = "the check record flags a task that is not exactly one held-out task of the version"
        raise BaselineError(msg, refused_because="check_record_not_the_tier")
    flagged = set(record.flagged)
    return left_out(record), frozenset(t for t in held if id_digest(t) in flagged)


def _require_unexposed(store: Path, role: Role, version: str) -> None:
    """Refuse a round on a version the register, read now, marks exposed.

    Its harness runs were checked as each started; one may have been seen since (another run's
    held-out read), and a round held to it would count it.

    Raises:
        BaselineError: the version is exposed, or the register cannot be read whole.
    """
    from physgate.evaluation.tiers.exposure import exposed_versions

    try:
        exposed = exposed_versions(store, role)
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "register_unreadable")
        msg = "the register cannot be read whole, so whether the version was seen cannot be told"
        raise BaselineError(msg, refused_because=reason) from None
    if version in exposed:
        msg = (
            f"the version {version[:8]} has been seen since its harness runs started; no round "
            "is held to it until a new version is generated"
        )
        raise BaselineError(msg, refused_because="version_exposed")


def _require_no_check_waits(store: Path, role: Role, version: str) -> None:
    """Refuse a new round while another version of the role waits for its blind check.

    Each protected trial's record is kept beneath the role's withheld root and names every
    version its harness run withheld, so it would end that check for good. Its harness runs have
    mostly ended it already; one made outside the role's run roots has not. A round on an
    external set is not asked: its trials' records lie where no check looks for them.

    Raises:
        BaselineError: such a version waits for its check (``held_out_unchecked``), or whether
            one does cannot be told.
    """
    from physgate.evaluation.tiers.exposure import waiting_beside, waiting_refusal

    try:
        waits = waiting_refusal(waiting_beside(store, role, version), on=version)
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "register_unreadable")
        msg = f"whether another version waits for its blind check cannot be told: {exc}"
        raise BaselineError(msg, refused_because=reason) from None
    if waits is not None:
        raise BaselineError(waits[1], refused_because=waits[0])


def _listed(store: Path) -> set[str]:
    """Every canary the lists under every role's root in ``store`` name, its own role's or not.

    A round looks for them all, as an authoring session does
    (:func:`.tiers.canaries.store_canaries`): another role's protected tier lies in the same
    store, and a canary of it in the raw session's stream is an exposure all the same.

    Raises:
        BaselineError: a list cannot be taken whole, or a tier holds no list; it is never
            read as naming none.
    """
    try:
        return set(store_canaries(store))
    except AuthoringError as exc:
        msg = f"the store's canaries cannot all be read, so no run can be held to them: {exc}"
        raise BaselineError(msg, **exc.context) from None
    except OSError as exc:
        # Its kind and words alone: the path it names may be a protected task's directory.
        msg = "the store's canaries cannot all be read, so no run can be held to them: "
        msg += str(exc.strerror)
        raise BaselineError(msg, refused_because="canary_list_unreadable") from None


def _require_withheld(
    store: Path, role: Role, config: RunConfig, canaries: set[str], where: dict[str, str]
) -> None:
    """Refuse a harness run that does not withhold the store as every run on it must.

    The raw session withholds exactly what the harness run withheld and looks for exactly its
    canaries, since the two are held equal; so a run that left a protected place of the store
    open, or did not look for a protected task's canary, would leave it open to the raw
    session too. Every run on the store withholds, for its own role and every other role whose
    root is in the store, the withheld root and work root and the validation and held-out
    tiers of every version, each spelt as on disk, and looks for every canary of the version's
    protected tasks and of every role's root (:func:`_listed`): what it withholds is the scope
    it looks in. A role with no root in the store has nothing to withhold or to look for.

    Raises:
        BaselineError: a place or a canary is missing; places by path, canaries by count.
    """
    from physgate.evaluation.tiers.exposure import run_roots_refusal

    others = [r for r in get_args(Role) if r != role and os.path.lexists(role_root(store, r))]
    also = [(store, role), *((store, other) for other in others)]
    for refusal in (
        spelling_refusal(config.held_out, also=also),
        withheld_refusal(config.held_out, also=also),
        work_refusal(config.held_out),
        protected_tier_refusal(config.held_out, also=also),
        # The run roots, whole, where the round's harness runs lie: the raw session is given
        # them as the harness run withheld them.
        run_roots_refusal(config, None),
    ):
        if refusal is not None:
            msg = (
                f"the harness run does not withhold the store as every run on it must: {refusal[1]}"
            )
            raise BaselineError(msg, refused_because=refusal[0], **where)
    missing = canaries - set(config.held_out_canaries)
    if missing:
        msg = (
            "the harness run did not look for every canary of the version's protected tasks "
            "and of every role's root in the store"
        )
        raise BaselineError(msg, missing=str(len(missing)), **where)


def _require_reviewed_inside(run_dir: Path, where: dict[str, str]) -> Path:
    """The harness run's review root, as it recorded it, if it lies inside its run directory.

    Its reviews leave the brief, the specification and the answer in each packet, each
    reviewer's record, and the key for labels under its review root. A raw session is withheld
    that root whole, and every later session is withheld it with the run roots, only where it
    lies strictly inside the run's own directory, which is where a measured run reviews
    (:func:`physgate.evaluation.tiers.exposure.review_root_refusal`). A development round is held
    to it too.

    Raises:
        BaselineError: the run recorded no review root, or one that cannot be read, so where its
            reviews ran is unknown; or one outside its directory. Said by what it is, never by
            the path.
    """
    from physgate.evaluation.tiers.exposure import review_root_refusal

    try:
        recorded = recorded_review_root(run_dir)
    except RunStateError:
        recorded = None
    if recorded is None:
        msg = (
            "the harness run recorded no review root that can be read, so where its reviews left "
            "the brief and the answer is unknown and nothing could withhold it from the raw "
            "session"
        )
        raise BaselineError(msg, refused_because="review_root_unrecorded", **where)
    refusal = review_root_refusal(run_dir, recorded, reviewing=True)
    if refusal is not None:
        msg = f"the harness run did not review where every run on the store must: {refusal[1]}"
        raise BaselineError(msg, refused_because=refusal[0], **where)
    return Path(os.path.realpath(recorded))


@dataclass
class _Tally:
    trials: int = 0
    passed: int = 0
    failed: int = 0
    flaky: int = 0
    unscored: int = 0
    excluded: int = 0
    cap: int = 0
    spent: int = 0
    spent_not_in_binary_totals: int = 0
    #: ``None`` once a trial's line states nothing of its dropped sessions.
    dropped: Dropped | None = field(default_factory=lambda: dropped_of(()))

    def counts(self, **coverage: Any) -> TierCounts:  # noqa: ANN401
        return TierCounts(**vars(self), **coverage)


def _working(root: Path, name: str, work: Path) -> Path:
    """Record inside the role's root ``root`` that a session's work lies at ``work``.

    The record's form is the authoring session's, so the same reading of it refuses every
    later run, author and check on the store until a person has looked at the work it names.
    """
    make_role_root(root)
    record = root / f"{name}{WORKING}"
    fd = os.open(record, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (json.dumps({"work": str(work)}) + "\n").encode())
    finally:
        os.close(fd)
    return record


@contextlib.contextmanager
def trial_place(store: Path, role: Role, round_id: str, name: str) -> Iterator[tuple[Path, Path]]:
    """A new trial's directory in the role's work root and its record of work, held while it lives.

    The work root is held (:func:`.tiers.store.holding_work_root`) from the trial's creation
    until the body ends, which the runner leaves only once the trial's session has ended and the
    trial has been moved out: while a trial's or a blind check's place there is held, another
    trial's creation is refused before anything is made. A second measure beside the rule that
    withholds the work root whole from the session but for its own place.

    A session whose runner was killed outright holds nothing, but its process facts lie beside
    its place: while it still runs, the creation is refused just the same.

    Raises:
        BaselineError: ``session_lives``: another place in the work root is held, or a session
            left there still runs; ``work_root_unlockable``: the volume refuses the lock call.
            Nothing is made.
    """
    root = role_root(store, role)
    try:
        with holding_work_root(store, role):
            trial_dir = work_root(store, role) / f"{BASELINE_DIR}-{round_id}-{name}"
            working = _working(root, f"{BASELINE_DIR}-{name}", trial_dir)
            trial_dir.mkdir(mode=0o700, parents=True)
            yield trial_dir, working
    except WorkRootHeld as exc:
        msg = (
            "another session's place in the role's work root is held (a trial's or a blind "
            "check's): no trial is made beside it while that session lives"
        )
        if str(exc):
            msg += f" ({exc})"
        raise BaselineError(msg, refused_because="session_lives") from None
    except WorkRootUnlockable as exc:
        msg = (
            "the role's work root cannot be held on its volume (the lock call failed: "
            f"{exc}): no trial is made where a second one could be made beside it"
        )
        raise BaselineError(msg, refused_because="work_root_unlockable") from None


def _secure(work: Path, place: Path) -> None:
    """Move a protected trial's whole directory from the work root beneath the withheld root.

    Both lie in the role's root, so the move is a rename: the directory is in one or the other.
    """
    place.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if place.exists():
        msg = "a trial's place beneath the withheld root is taken"
        raise BaselineError(msg, refused_because="move")
    shutil.move(str(work), str(place))


def _append(path: Path, line: TrialRecord | ExcludedTrial) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("ab") as out:
        out.write(canonical_json(line.model_dump(mode="json")))
        out.flush()
        os.fsync(out.fileno())


def _now() -> datetime:
    return datetime.now(UTC)


def _inputs_sha256(
    store: Path,
    role: Role,
    version: str | None,
    external: Path | None,
    runs: RunSet,
    development: bool,
    base_url: str | None,
    *,
    cell: RunSet | None = None,
    shakedown: bool = False,
    rerun_of: str | None = None,
    at_the_clock: AtTheClock | None = None,
) -> str:
    """The digest a round's inputs are held to across its starts.

    The cell's run set, the shakedown word, the round re-run and the round's own rule for a
    session its clock stopped are held only where given, so a round given none of them is held to
    the digest its inputs always had.
    """
    given: dict[str, Any] = {
        "store": str(store),
        "role": role,
        "version": version,
        "external": None if external is None else str(external),
        "runs": runs.model_dump(mode="json"),
        "development": development,
        "base_url": base_url,
    }
    if cell is not None:
        given["cell"] = cell.model_dump(mode="json")
    if shakedown:
        given["shakedown"] = True
    if rerun_of is not None:
        given["rerun_of"] = rerun_of
    given.update(named_at_the_clock(at_the_clock))
    return hashlib.sha256(canonical_json(given)).hexdigest()


class Ledger:
    """The round's ledger: its lines as read, and each new one appended and synced."""

    def __init__(self, path: Path, lines: list[dict[str, Any]]) -> None:
        """The ledger at ``path``, holding ``lines``."""
        self.path = path
        self.lines = lines

    @classmethod
    def read(cls, out: Path, *, mend: bool = False) -> Ledger:
        """The ledger of the round in ``out``.

        ``mend``: a last line a kill cut off as it was written is dropped from the file and a
        ``cut`` line says how many bytes it held and their digest. Each line is written before
        the step it names is taken, so a cut line's step was never taken. Only the round itself
        mends its ledger; every reader of a finished round reads it as it is.

        Raises:
            BaselineError: there is none, or a line of it is not whole JSON (``ledger_unread``).
        """
        path = out / LEDGER
        cut = b""
        if mend:
            try:
                cut = _drop_a_cut_line(path)
            except OSError as exc:
                msg = "the round's ledger cannot be read, so where it stands is not known"
                raise BaselineError(
                    msg, refused_because="ledger_unread", error=str(exc.strerror)
                ) from None
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            msg = "the round's ledger cannot be read, so where it stands is not known"
            raise BaselineError(
                msg, refused_because="ledger_unread", error=str(exc.strerror)
            ) from None
        try:
            lines = [json.loads(line) for line in text.splitlines()]
        except ValueError:
            msg = "a line of the round's ledger is not whole, so where it stands is not known"
            raise BaselineError(msg, refused_because="ledger_unread") from None
        if not lines or lines[0].get("kind") != "round":
            msg = "the round's ledger does not begin with the round's own line"
            raise BaselineError(msg, refused_because="ledger_unread")
        ledger = cls(path, lines)
        if cut:
            ledger.add(
                {"kind": "cut", "bytes": len(cut), "sha256": hashlib.sha256(cut).hexdigest()}
            )
        return ledger

    def write(self, line: Mapping[str, Any]) -> None:
        """Append ``line`` to the file, synced.

        Raises:
            OSError: it could not be written.
        """
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, canonical_json(dict(line)))
            os.fsync(fd)
        finally:
            os.close(fd)
        self.lines.append(dict(line))

    def add(self, line: Mapping[str, Any]) -> None:
        """Append ``line``, synced before the step it names goes on; or refuse the start by name.

        What a later start proves of a session, it proves from these lines: one that cannot be
        written is never passed over, and the start goes no further.

        Raises:
            BaselineError: the line could not be written (:data:`NOT_WRITTEN`).
        """
        try:
            self.write(line)
        except OSError as exc:
            msg = (
                "a line of the round's ledger could not be written, so what a later start "
                "would prove from it is not kept: the start goes no further. That is no "
                "finding about any session, and nothing is removed: what keeps the ledger "
                "from being written is put right (a full volume, a directory that cannot be "
                "written), and the round is resumed, which reads again what is there"
            )
            where = {"entry": str(line["index"])} if "index" in line else {}
            raise BaselineError(
                msg,
                refused_because=NOT_WRITTEN,
                line=str(line.get("kind")),
                error=str(exc.strerror),
                **where,
            ) from None
        if line.get("kind") == "stopped":
            # A once more's record says a second stop as soon as its line is written, not
            # only once a refusal leaves the round: a kill between the two leaves it current.
            _write_second_stops(self.path.parent)

    def at_the_clock(self) -> AtTheClock | None:
        """The round's rule for a session its wall clock stopped, as it began; ``None`` for none.

        Raises:
            BaselineError: the first line names a rule not known here, or the second name
                without the first (``ledger_unread``).
        """
        first = self.lines[0]
        named = {
            name: first[name]
            for name in (USAGE_LIMIT_AT_THE_CLOCK, MACHINE_END_AT_THE_CLOCK)
            if first.get(name) is not None
        }
        for rule in (None, *get_args(AtTheClock)):
            if named == named_at_the_clock(rule):
                return cast("AtTheClock | None", rule)
        msg = "the round's ledger names a rule for a session its clock stopped that is not known"
        raise BaselineError(msg, refused_because="ledger_unread")

    def of(self, index: int) -> list[dict[str, Any]]:
        """The entry's lines, in order."""
        return [line for line in self.lines if line.get("index") == index]

    def sessions(self, index: int) -> int:
        """How many sessions of the entry were started."""
        return sum(1 for line in self.of(index) if line["kind"] == "started")

    def recorded(self) -> list[dict[str, Any]]:
        """Every entry's ``recorded`` line, in the order the round recorded them."""
        return [line for line in self.lines if line["kind"] == "recorded"]

    def once_more_spent(self, index: int) -> bool:
        """Whether the entry's one more go was taken: a session the machine ended otherwise."""
        return any(line["kind"] == "machine" for line in self.of(index))

    def stops(self, index: int) -> list[dict[str, Any]]:
        """The entry's ``stopped`` lines that stand, in order: the causes the round stopped on it.

        A stop of a trial's move that a resume settled (a :data:`STOP_CLEARED` line) stands no
        more, nor does any line before it.
        """
        own = self.of(index)
        settled = [at for at, line in enumerate(own) if line["kind"] == STOP_CLEARED]
        since = settled[-1] + 1 if settled else 0
        return [line for line in own[since:] if line["kind"] == "stopped"]

    def stopped(self, index: int) -> dict[str, Any] | None:
        """The entry's first ``stopped`` line that stands: the cause the round stopped on it for."""
        return next(iter(self.stops(index)), None)

    def last(self, index: int, *, skipping: frozenset[str] = frozenset()) -> dict[str, Any] | None:
        """The entry's last line but those of the kinds ``skipping``, or ``None``."""
        lines = [line for line in self.of(index) if line["kind"] not in skipping]
        return lines[-1] if lines else None


def _drop_a_cut_line(path: Path) -> bytes:
    """Cut off the file's last line where it is not whole; the bytes cut, or none.

    Raises:
        OSError: the file cannot be read or cut.
    """
    data = path.read_bytes()
    if not data or data.endswith(b"\n"):
        return b""
    keep = data.rfind(b"\n") + 1
    with path.open("r+b") as handle:
        handle.truncate(keep)
        handle.flush()
        os.fsync(handle.fileno())
    return data[keep:]


#: What a start is refused for where a line of the round's ledger could not be written.
NOT_WRITTEN = "ledger_not_written"


def _waiting_for_limit(
    line: Mapping[str, Any], now: datetime, *, word: bool
) -> dict[str, Any] | None:
    """The wait a ``limit`` line stands at, held to the core's rule at ``now``; ``None`` to go on.

    A reset the client's stream gave is waited for whatever the word says; one it did not give
    is waited for until the core's stated wait after the halt, or until a person's word.
    """
    limit = (
        None
        if line.get("limit") is None
        else UsageLimit.model_validate_json(json.dumps(line["limit"]))
    )
    halted = str(line["halted_at"])
    if resume_refusal(halted, limit, now, limit_reset=word) is None:
        return None
    return {
        "index": line["index"],
        "why": USAGE_LIMIT,
        "resume_after": resume_after(halted, limit),
        "word_helps": resume_refusal(halted, limit, now, limit_reset=True) is None,
    }


def _write_whole(path: Path, data: bytes) -> None:
    """Write ``path`` whole: a new file beside it, synced, renamed over it."""
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(temporary, path)


#: The status a once more's record says where its entry was stopped as well: the entry's
#: second run was its last, and it is not run again.
STOPPED_TWICE = "stopped_twice"


def second_stops(out: Path) -> dict[str, Any] | None:
    """What a once more in ``out`` says of an entry stopped in it; ``None`` where there is none.

    A once more is the entry's second run and its last (:func:`rerun_link`): an entry that
    stands under a stop there (one its resume does not settle, :data:`SETTLED_STOPS`) is never
    run again, and the cell has no raw record of its trial. Said by the round's own ledger:
    ``stopped_twice`` counts such entries (``first`` is how the earlier run ended: a stop, or
    a record a once more was given for), never a silent absence.
    """
    try:
        ledger = Ledger.read(out)
    except (BaselineError, OSError, ValueError):
        return None
    link = ledger.lines[0].get("rerun_of") if ledger.lines else None
    if not isinstance(link, dict):
        return None
    entries = sorted(
        {
            int(line["index"])
            for line in ledger.lines
            if line.get("kind") == "stopped"
            and "index" in line
            and any(
                str(stop.get("because")) not in SETTLED_STOPS
                for stop in ledger.stops(int(line["index"]))
            )
        }
    )
    if not entries:
        return None
    first = str(link.get("because"))
    return {
        "format": 1,
        "round": str(ledger.lines[0].get("round")),
        "status": STOPPED_TWICE if first.startswith("stopped:") else "stopped_in_its_once_more",
        STOPPED_TWICE: len(entries),
        "entries": entries,
        "first": first,
        "earlier_round": str(link.get("round")),
        "not_run": True,
    }


def _write_second_stops(out: Path) -> bool | None:
    """Write what a once more in ``out`` says of a second stop into its ``round.json``.

    ``None`` where there is nothing to say; whether it was written otherwise.
    """
    found = second_stops(out)
    if found is None:
        return None
    try:
        _write_whole(out / ROUND_RECORD, canonical_json(found))
    except OSError:
        return False
    return True


def _says_a_second_stop[**A](run: Callable[A, BaselineRecord]) -> Callable[A, BaselineRecord]:
    """The round's refusal, and its record, name an entry stopped in a once more as not run.

    Whichever refusal a start of such a round ends on (the stop's own, or a later start's for
    the stopped entry), the refusal carries the count and the round's ``round.json`` says it,
    so a pair left with no raw record is named where the round is read, never only missing.
    """

    @functools.wraps(run)
    def said(*args: A.args, **kwargs: A.kwargs) -> BaselineRecord:
        try:
            return run(*args, **kwargs)
        except BaselineError as refused:
            out = kwargs.get("out")
            found = second_stops(out) if isinstance(out, Path) else None
            if isinstance(out, Path) and found is not None:
                refused.context[STOPPED_TWICE] = str(found[STOPPED_TWICE])
                refused.context["not_run"] = "true"
                words = (
                    "stopped twice, not run"
                    if found["status"] == STOPPED_TWICE
                    else "stopped in its once more, not run"
                )
                refused.args = (
                    f"{refused.args[0] if refused.args else refused}; the entry is {words}: "
                    "a once more is an entry's last run, and the cell has no raw record of "
                    "this trial",
                    *refused.args[1:],
                )
                if _write_second_stops(out) is False:
                    refused.context["round_record"] = "not_written"
            raise

    return said


@_says_a_second_stop
def run_baseline(
    *,
    store: Path,
    role: Role,
    runs: RunSet,
    out: Path,
    setup_for: SetupFor,
    score: Scorer,
    prices: DatedSheet,
    arm: Arm = run_raw,
    sleep: Callable[[float], None] = time.sleep,
    development: bool = False,
    base_url: str | None = None,
    version: str | None = None,
    external: Path | None = None,
    resume: bool = False,
    limit_reset: bool = False,
    now: Callable[[], datetime] = _now,
    cell: RunSet | None = None,
    shakedown: bool = False,
    rerun_of: Path | None = None,
    replaces: str | None = None,
) -> BaselineRecord:
    """Run the raw arm on every trial of ``runs``, and write the round's records under ``out``.

    ``out`` is new: a round gets a directory of its own, and its records are never replaced;
    one that lies in a run root, a target, the store or a held-out root is refused before
    anything is made (:func:`_require_out_apart`);
    ``resume`` goes on with the round ``out`` holds, given the same inputs. A round that has
    ended, started again, gives the record it wrote and does nothing else. ``base_url`` is the
    operator's endpoint, ``None`` for the binary's default; every harness run must have recorded
    it, and ``setup_for`` must send the credential there. The round's source is the store's
    ``version`` or the external set at ``external``, exactly one. ``cell`` is the run set of
    every harness trial of the cell the entries' caps are taken from (:func:`plan`); an entry
    whose harness trial gave no figure runs after every other entry of the round. ``shakedown``
    is the word that lets the round run on a practice version.

    **Once more, as a new round of one entry** (``rerun_of``, the earlier round's directory): a
    raw trial whose round stopped on it for a cause, or whose record was excluded for a reason
    its records give for not trusting the answer, or whose harness trial was run once more
    (``replaces``: the run that re-run superseded), is run once more as a new round of its one
    entry, the link held to the earlier round's own records before anything (:func:`rerun_link`)
    and named in this round's ledger and record. The earlier round is kept and never read again
    for a score; whoever gathers the cell's records takes this round's in its place.

    **The round waits, and spends nothing for it.** A session the account's usage limit ended
    stops the round as waiting for the reset (:class:`RoundWaits`, ``waiting_for_limit``), and
    so does one the limit had blocked when the arm's wall clock stopped it, in a round whose first
    line says so (:data:`USAGE_LIMIT_AT_THE_CLOCK`; every round begun now); one
    whose credential was refused stops it as waiting for a person (``waiting_for_a_person``), and
    so does one it was refused by the time its clock came, in a round whose first line says that
    (:data:`MACHINE_END_AT_THE_CLOCK`; every round begun now). By the same line a machine fault
    beside the clock takes the entry's one more go, as one that ended a session by itself does.
    Each is kept where a finished trial lies, named in the ledger with its spend, and is no
    trial: it has no trial record, is never scored, and spends neither the entry's one more go
    nor anything else, however often it comes. Started again with ``resume``, the round runs that
    entry's session again as if it had not run: at once after a refused credential; after the
    limit, only once the core would resume a run halted on it (the reset the client's stream
    gave; where it gave none, the core's stated wait or ``limit_reset``, a person's word, used
    once). A start before then makes nothing and writes nothing, and raises the same wait.

    **A killed round goes on from its own files, however often, and that spends nothing.** Each
    step's ledger line is written before the step: a session's ``started`` line before its
    session, the line that ends it (``limit``, ``credential``, ``machine``, ``moving`` for a trial
    scored and held equal, ``stopped`` for a stop) before its move. Started again, the round
    reads where its entry stands (:func:`_one_trial`): a session whose place holds no record of
    the raw arm's was killed before it ended; its place is cleared of the credential, kept
    where a finished trial lies, named on a ``killed`` line with what it left, and the entry runs
    again as if it had not run. A session whose record is there is finished from its files and
    never run again. A move a kill cut short is finished; a trial line the ledger does not name
    yet is taken as the entry's own where it is the one its files give; a ledger line a kill cut
    is dropped (a ``cut`` line). An entry stopped for a cause is never run again in its round
    (:func:`stopped_entry_refusal`). A round stopped because a trial's directory could not be
    cleared or moved, or left the roots later sessions hold out or the register unclean once
    moved, or because an error came once a trial's score was written (:data:`SETTLED_STOPS`), is
    started again once a person has removed the cause: the clearing, the move and the check are
    made again, and a trial that was scored is recorded from its files, never run a second time
    (:func:`_settled`).

    Raises:
        BaselineError: the round was refused before it started, or stopped for a cause (a pair
            that differs, other pins, an error, a move that failed); ``session_started`` says
            whether a session of the entry had started.
        RoundWaits: the round waits for the usage limit's reset or for a person.
    """
    at_the_clock = AT_THE_CLOCK_IN_A_NEW_ROUND
    if resume:
        ledger = Ledger.read(out, mend=True)
        at_the_clock = ledger.at_the_clock()
    given = _inputs_sha256(
        store,
        role,
        version,
        external,
        runs,
        development,
        base_url,
        cell=cell,
        shakedown=shakedown,
        rerun_of=None if rerun_of is None else str(rerun_of),
        at_the_clock=at_the_clock,
    )
    if resume:
        header = ledger.lines[0]
        if header.get("inputs_sha256") != given:
            msg = "the round is started again on other inputs than it began with"
            raise BaselineError(msg, refused_because="inputs_changed")
        round_id = str(header["round"])
        finished = _ended_record(out)
        if finished is not None:
            # A round that ended is done: started again, it says so with its own record.
            _write_whole(
                out / ROUND_RECORD,
                canonical_json({"format": 1, "round": round_id, "status": "done"}),
            )
            return finished
    elif out.exists():
        msg = "the round's directory exists; each round gets a directory of its own"
        raise BaselineError(msg, out=str(out), refused_because="out_exists")
    # Withheld from every session of the round, by its name: its finished trials and its records
    # lie there. So it is named as the filesystem spells it, as the store's roots are: on a
    # volume that ignores case another case names the same directory, and a session naming it
    # as it is on disk would not be matched by the name withheld.
    withheld_out = os.path.realpath(out)
    try:
        spelt = spelt_as_on_disk(Path(withheld_out))
    except OSError as exc:
        msg = "the round's directory's spelling cannot be judged: a directory on the way is unread"
        raise BaselineError(
            msg, refused_because="out_not_spelt_as_on_disk", error=str(exc.strerror)
        ) from None
    if not spelt:
        msg = (
            "the round's directory is not spelt as the filesystem spells it; name it as it is on "
            "disk, so every session is withheld the spelling that is there"
        )
        raise BaselineError(msg, out=str(out), refused_because="out_not_spelt_as_on_disk")
    # Before this start makes anything in the store: which of the role's roots are not there.
    # Each is made again below, empty, and is no root a survey can be taken over.
    roots = _Roots.before(store, role)
    try:
        if resume:
            # A session this round's own runner left running when it was killed outright is
            # stopped first, its credential's files removed before and after; one of any
            # other is not.
            with _work_root_held(store, role):
                stop_own_left_sessions(store, role, own_places(store, role, round_id), ledger)
            # Before the store says whether a session still runs there, which it says of
            # every place it cannot read process facts in: a place of this round's that is
            # no trial of its is refused for what it is, by what was found in it.
            _require_no_stray_place(store, role, round_id, ledger, out)
        # Before anything else of the store is read: a session an earlier runner left running
        # in the work root (that runner killed outright, its hold gone with it) refuses the
        # round in words.
        living = running_session(store, role)
        if living is not None:
            msg = f"{living}: no round starts while a session left in the work root still runs"
            raise BaselineError(msg, refused_because="session_lives")
        own = own_places(store, role, round_id) if resume else frozenset()
        # Said once, at every start and before anything is asked of a session: a held-out
        # root that is away, by its path, and the way out.
        _require_roots_there(runs, roots)
    except BaselineError:
        # A start refused this early leaves the store as it found it: a root it made in the
        # place of one that is away is taken away again while it is empty, so the next start,
        # of this round or of any other, finds it away as this one did and is not fooled by
        # a directory that only stands in for it.
        roots.unmake()
        raise
    if resume:
        # A work root made again, empty, at an earlier start: not this start's own making,
        # so known only by what the round's records of work say lay in it.
        _require_the_trials_work_root(store, role, round_id, ledger, out)
        # Before the store itself is judged, which may refuse the round and ask a person to
        # remove what it found: what a session a kill left stands in is read now and kept.
        _survey_what_a_kill_left(store, role, round_id, ledger, runs, withheld_out, roots)
        # And what a stop named before its session was cleared left in its place.
        with _work_root_held(store, role):
            _clear_what_stops_left(store, role, round_id, ledger, runs)
    source, planned = plan(
        store,
        role,
        version,
        runs,
        base_url=base_url,
        development=development,
        external=external,
        cell=cell,
        shakedown=shakedown,
        own_places=own,
    )
    _require_out_apart(store, role, Path(withheld_out), planned)
    if not resume:
        if isinstance(source, TierSet):
            _require_no_check_waits(store, role, source.version)
        link = None
        if rerun_of is not None:
            if len(planned) != 1 or len(runs.trials) != 1:
                msg = "a raw trial is run once more as a new round of its one entry"
                raise BaselineError(msg, refused_because="rerun_refused", why="not_one_entry")
            link = rerun_link(store, role, rerun_of, planned[0], replaces=replaces)
        # Looked at, and the round's own lines written, under the work root's hold: no two
        # rounds take the same pair on at once, and no round is made for a pair another holds.
        with _work_root_held(store, role):
            if not development:
                pairs_refusal(store, role, planned, None, link)
            out.mkdir(mode=0o700, parents=True)
            round_id = secrets.token_hex(8)
            ledger = Ledger(out / LEDGER, [])
            first: dict[str, Any] = {
                "kind": "round",
                "format": LEDGER_FORMAT,
                "round": round_id,
                "inputs_sha256": given,
                "started": utc_stamp(now()),
                # The run set itself, so a later round of one of its entries can name this one.
                "runs": runs.model_dump(mode="json"),
            }
            first.update(named_at_the_clock(at_the_clock))
            if link is not None:
                first["rerun_of"] = link
            ledger.add(first)
            if not development:
                take_pairs(store, role, planned, round_id, out, link)
    elif not development:
        # A round begun before it wrote its pairs, or killed before it had, writes them now; and
        # it is held to every other round of its pairs as a new one is. A development round is
        # never counted, so it neither holds a pair nor is held by one.
        link = ledger.lines[0].get("rerun_of")
        with _work_root_held(store, role):
            pairs_refusal(store, role, planned, round_id, link)
            take_pairs(store, role, planned, round_id, out, link)
    protected_root = withheld_root(store, role) / BASELINE_DIR / round_id
    counted = EXTERNAL_TIERS if isinstance(source, ExternalSetRecord) else VERSION_TIERS
    order = in_order(planned)
    done = {int(line["index"]) for line in ledger.recorded()}
    standing = next((trial for trial in order if trial.index not in done), None)
    stood = None if standing is None else ledger.last(standing.index, skipping=STANDING)
    if limit_reset and (stood is None or stood["kind"] != "limit"):
        msg = "the round stands waiting for no usage limit; the word is for none"
        raise BaselineError(msg, refused_because="limit_reset_not_waiting")
    held = _Round(
        store=store,
        role=role,
        out=out,
        withheld_out=withheld_out,
        round_id=round_id,
        protected_root=protected_root,
        ledger=ledger,
        score=score,
        prices=prices,
        sleep=sleep,
        development=development,
        now=now,
        by_index={trial.index: trial for trial in planned},
        pins=_first_pins(ledger, planned, out, protected_root),
        roots=roots,
    )
    for trial in order:
        if trial.index in done:
            continue
        protected = trial.tier in PROTECTED_TIERS
        try:
            ended = _one_trial(trial, held, setup_for, arm, word=limit_reset)
        except BaselineError as refused:
            if refused.context.get("refused_because") != NOT_WRITTEN:
                raise  # the runner's own: it names the entry and fields, never the task
            # A ledger line could not be written, and the start goes no further. What the
            # entry's session showed is named all the same where it can be: a canary's stop,
            # or a halt's, is never left to a later start because another line failed. No
            # error is named, and nothing else is: where neither is found, the refusal stands.
            showed, _read = _showed_under_an_error(trial, held, refused)
            if showed is not None:
                raise _marked_under_an_error(trial, held, showed) from None
            halt, _survey = _halted_under_an_error(trial, held, refused)
            if halt is not None:
                raise halt from None
            raise
        except Exception as exc:
            # Before the error is named: a session that halted on the withheld-file check, or
            # cannot be said not to have, is stopped for that, never for an error, which a trial
            # is run once more for.
            # And before either: a session whose stream showed a held-out canary is stopped
            # for that. Its stop is named first, then the halt's where it halted too, then
            # the canary's mark is made.
            try:
                showed, read = _showed_under_an_error(trial, held, exc)
                halt, survey = _halted_under_an_error(trial, held, exc)
                if showed is not None:
                    try:
                        refusal = _marked_under_an_error(trial, held, showed)
                    except Exception:  # noqa: BLE001 - the stop stands whatever became of the mark
                        refusal = halt or _showed_a_canary(trial.index, None)
                    raise refusal from None
                if halt is not None:
                    raise halt from None
                pair = _other_model_under_an_error(trial, held, exc, read=read, survey=survey)
                if pair is not None:
                    # As an error's own words: chained beside a visible trial's refusal alone.
                    raise pair from (None if protected else exc)
                started = _stopped_on_an_error(
                    ledger,
                    trial.index,
                    exc,
                    scored=_score_written(held, trial.index),
                    read=read,
                    survey=survey,
                )
                owes = started and _survey_still_owed(ledger, trial.index)
                gone = _never_read_words(read) if started else ""
                if not protected:
                    # A visible task may be named: its words are kept, chained, beside the entry.
                    msg = f"a visible trial stopped on an error ({_kind_of(exc)}): {exc}"
                    refusal = BaselineError(
                        msg + _owed_survey_words(owes) + gone,
                        tier=trial.tier,
                        entry=str(trial.index),
                        refused_because="error",
                        session_started=str(started).lower(),
                    )
                    if owes:
                        refusal.context[SURVEY_OWED] = NOT_TAKEN
                    raise refusal from exc
                # A scorer's or an arm's error may name the task, a spec or a value of it; of a
                # protected trial only the tier and the error's kind are said, and nothing
                # chained.
                msg = f"a {trial.tier} trial stopped on an error ({_kind_of(exc)}), not repeated"
                refusal = BaselineError(
                    msg + _owed_survey_words(owes) + gone,
                    tier=trial.tier,
                    entry=str(trial.index),
                    refused_because="error",
                    session_started=str(started).lower(),
                )
                if owes:
                    refusal.context[SURVEY_OWED] = NOT_TAKEN
                raise refusal from None
            finally:
                # Whatever the entry was stopped for: a session the error left with no record
                # of the arm's is cleared of its credential now, with the credential in hand
                # where there is one. No later start may come as far as this entry again.
                _clear_under_an_error(trial, held)
        if isinstance(ended, RoundWaits):
            _write_whole(out / ROUND_RECORD, canonical_json(ended.printed()))
            raise ended
    assert held.pins is not None  # the run set holds at least one trial
    # The round's own rule beside what its sessions ran under: two rounds that differ in it
    # count a session differently, so they are bound to two pin sets.
    pins = {**held.pins, **named_at_the_clock(at_the_clock)}
    tallies = _tallies(ledger, planned, counted, out, protected_root)
    external_set = source if isinstance(source, ExternalSetRecord) else None
    # The record the plan held each flagged digest to one held-out task with.
    check = None if isinstance(source, ExternalSetRecord) else _check_of(store, role, source)
    tiers = (
        None
        if isinstance(source, ExternalSetRecord) or check is None
        else tiers_record(source, said(left_out(check)))
    )
    flagged = 0 if check is None else len(check.flagged)
    baseline = BaselineRecord(
        format=1,
        id=round_id,
        created=now().strftime("%Y-%m-%d"),
        tiers=tiers,
        external=external_set,
        pins=pins,
        pin_set_sha256=pin_set_sha256(pins),
        development=development,
        harness_runs=len({p.entry.run_dir for p in planned}),
        counts={
            tier: tallies[tier].counts(**_coverage(source, planned, tier, flagged))
            for tier in counted
        },
        practice=True if isinstance(source, TierSet) and source.practice else None,
        rerun_of=ledger.lines[0].get("rerun_of"),
        no_figure=_no_figure(planned),
    )
    if external_set is not None:
        _write_end(out / EXTERNAL_RECORD, record_bytes(external_set))
    if tiers is not None:
        _write_end(out / TIERS_RECORD, record_bytes(tiers))
    # Last, and whole or not at all: a round is ended exactly when its record reads.
    _write_end(out / BASELINE_RECORD, record_bytes(baseline))
    _write_whole(
        out / ROUND_RECORD, canonical_json({"format": 1, "round": round_id, "status": "done"})
    )
    return baseline


def _require_out_apart(store: Path, role: Role, out: Path, planned: Sequence[Planned]) -> None:
    """Refuse a round whose directory lies in a run root, a target, the store or a held-out root.

    The round's directory holds its finished visible trials, each a session's whole place. In a
    run root the exposure scan walks it as it walks a run, deeper than it reads, and the
    register then reads as unreadable to every later place; in the target or the store, or any
    root a run holds out, it leaves them unclean. As the harness round refuses its own
    (``out_misplaced``), and before the round makes anything: the role's registered run roots
    and every root its harness runs withhold whole, the target each harness round of the role
    cloned from (as its ledger names it; a run no harness round placed names none), the store,
    and every held-out root of the round's harness runs.

    Raises:
        BaselineError: ``out_misplaced``, naming the kind of place, never the path; or the run
            roots or the harness rounds cannot be read (the reader's own name).
    """
    from physgate.evaluation.tiers.exposure import run_roots

    try:
        roots = [str(root) for root in run_roots(store, role)]
        rounds = HarnessRounds(store, role).every()
    except PerRoleError as exc:
        reason = exc.context.get("refused_because", "register_unreadable")
        msg = f"where the round's directory may lie cannot be told: {exc}"
        raise BaselineError(msg, refused_because=reason) from None
    targets = [
        target
        for held in rounds
        if isinstance(target := (held.lines[0].get("inputs") or {}).get("target_from"), str)
    ]
    configs = [trial.config for trial in planned]
    places = (
        ("run root", [*roots, *(root for config in configs for root in config.withheld_whole)]),
        ("target", targets),
        ("store", [str(store)]),
        ("held-out root", [root for config in configs for root in config.held_out]),
    )
    for name, named in places:
        for place in named:
            there = Path(os.path.realpath(place))
            if out == there or there in out.parents:
                msg = f"the round's directory lies in a {name}; give it a place of its own"
                raise BaselineError(msg, refused_because="out_misplaced")


def raw_rerun_cause(reason: str) -> RerunCause:
    """What a raw trial's exclusion reason is, by the field it begins with; nothing else is read.

    The harness round's own reading for the raw arm (:func:`.harness_round_reruns.rerun_cause`):
    ``untrusted`` runs the trial once more, ``exposure`` and ``unknown`` never do.
    """
    return rerun_cause(reason, "raw")


#: The stops a raw trial is run once more after, as a new round of its one entry, once the
#: cause is removed: never a stop on what may be an exposure (:data:`EXPOSURE_STOPS`), and never
#: a stop its own round's resume settles without a second session (:data:`SETTLED_STOPS`): a
#: failed move or a check around it, or an error that came once the trial's score was written.
#: A second session there would be a second draw after a score exists.
RERUN_STOPS = frozenset({"pair", "pins", "error"})

#: The stop on a session whose own sentinel halted on the withheld-file check, whenever it ran
#: (:func:`.arms.raw.withheld_halt`): a file it was withheld may have had a name it could read
#: it by, and what made the check halt may still lie in the store, where every later session
#: would halt on it too. Not the round's own check once a trial is moved
#: (``withheld_file_unsure``, :func:`_withheld_clean`), which a resume settles.
WITHHELD_HALT = "withheld_halt"

#: The stops on what may be an exposure: a held-out canary a session showed, a file with a name
#: outside the trial's place, a session whose sentinel halted on the withheld-file check. No
#: trial is run once more after one, for whatever reason it is asked: not for the stop, and not
#: because its harness trial was run once more.
EXPOSURE_STOPS = frozenset({"held_out_seen", OUTSIDE, WITHHELD_HALT})

#: The stop on an error that came once the session's score was written where it ran. The trial
#: is finished from its files by its round's resume, never given to the raw arm again.
SCORED_ERROR = "error_after_score"

#: The stop of a settle that did not find the trial where the round keeps it: nothing is left
#: to record, and nothing says what became of it. Never settled, never run once more.
NOT_KEPT = "trial_not_kept"

#: The ledger line written once a trial's copy across filesystems is whole, before its
#: directory in the work root is removed: from it on the copy is the trial.
COPIED = "copied"
#: Before a visible trial's copy to another filesystem begins: the digest of the trial's
#: manifest (every entry's kind, every file's size and hash), so that two copies a kill left
#: are told from one another by what they hold, never by their names.
COPYING = "copying"

#: Why a round is refused for a pair an earlier round holds, by where the pair stands there.
_HELD_BY = {
    "recorded": "the earlier round {round} holds the pair's raw record; it is never given to the "
    "raw arm again, but once more by a round of its one entry (--rerun-of) where the rule allows",
    "stopped": "the earlier round {round} stopped on the pair for a cause; it is run again only "
    "once more, as a round of its one entry (--rerun-of)",
    "started": "a session of the pair started in the earlier round {round} and was not settled; "
    "that round is resumed, never another started",
    "claimed": "the earlier round {round} has the pair still to run; that round is resumed",
    "unread": "the earlier round {round} took the pair on and its ledger cannot be read as its "
    "own, so where the pair stands is not known; a person must look",
}


def pairs_refusal(
    store: Path,
    role: Role,
    planned: Sequence[Planned],
    round_id: str | None,
    link: Mapping[str, Any] | None,
) -> None:
    """Refuse a round for a pair another round holds, before the round's first session.

    Every round that took a pair on wrote a line for it beneath the withheld root
    (:func:`.pairs.claim`); each is read here, in its own ledger (:func:`.pairs.standing`). A
    pair is free for this round where no other round holds it, where the other round runs it no
    more (a once-more runs it in its place, or that round stopped on another entry first, for a
    cause that still stands), or
    where this round is the once-more of that very round (``link``, held by :func:`rerun_link`).

    Raises:
        BaselineError: ``pair_recorded``, ``pair_stopped``, ``pair_started``, ``pair_claimed`` or
            ``pair_unread``, naming the entry and the earlier round.
    """
    for trial in planned:
        try:
            found = claims(store, role, trial.pair)
        except PairError as exc:
            raise BaselineError(str(exc), entry=str(trial.index), **exc.context) from None
        for line in found:
            if line["round"] == round_id:
                continue
            state = standing(line)
            if state in ("superseded", "free"):
                continue
            if (
                link is not None
                and line["round"] == link["round"]
                and state in ("recorded", "stopped")
            ):
                continue
            raise BaselineError(
                _HELD_BY[state].format(round=line["round"]),
                refused_because=f"pair_{state}",
                entry=str(trial.index),
                earlier_round=str(line["round"]),
            )


def take_pairs(
    store: Path,
    role: Role,
    planned: Sequence[Planned],
    round_id: str,
    out: Path,
    link: Mapping[str, Any] | None,
) -> None:
    """Write the round's line for each of its pairs, and a once-more's line on the earlier round.

    Each once, so a start after a kill writes what the kill left unwritten. The earlier round's
    ledger is told which round runs its entry once more in its place (``superseded_by``), so a
    second once-more of it is refused (:func:`rerun_link`) and every reader of the pair takes
    this round's record in its place.

    Raises:
        BaselineError: the earlier round's entry is run once more by another round already.
    """
    for trial in planned:
        claim(store, role, trial.pair, round_id, out, trial.index)
    if link is None:
        return
    earlier = Path(str(link["out"]))
    lines = baseline_lines(earlier) or []
    there = superseded_by(lines, int(link["entry"]))
    if there is not None and there["round"] != round_id:
        raise BaselineError(
            f"the earlier round's entry is run once more already, by the round {there['round']}",
            refused_because="rerun_refused",
            why="rerun_twice",
            entry="0",
            earlier_round=str(there["round"]),
        )
    if there is None:
        Ledger(earlier / LEDGER, lines).add(
            {
                "kind": SUPERSEDED_BY,
                "entry": int(link["entry"]),
                "round": round_id,
                "out": os.path.realpath(out),
            }
        )


def rerun_link(
    store: Path,
    role: Role,
    earlier_out: Path,
    trial: Planned,
    *,
    replaces: str | None,
) -> dict[str, Any]:
    """What makes this one-entry round the once-more of an earlier round's entry; or a refusal.

    Decided from the earlier round's own ledger and its trial line's kind alone, never from a
    score: the earlier entry is the same harness trial's (its run, or the run ``replaces``
    names, the one a re-run harness trial superseded), and either it stopped for a cause
    (:data:`RERUN_STOPS`), or its trial was recorded excluded for a reason its records give for
    not trusting the answer (:func:`raw_rerun_cause`), or, where its harness trial was run once
    more, it ran under the superseded run's total. An entry that stands under a stop on what may
    be an exposure (:data:`EXPOSURE_STOPS`) is refused whichever of these is asked for. And
    whichever is asked for, the once more is given only on proof that the entry's session
    showed nothing (:func:`nothing_shown`): never because no check objected.
    An earlier round that is itself such a
    once-more is never run again: a second stop on the same entry leaves the cell without a
    record. The earlier round's records are kept as they are and never read again for a score.

    Raises:
        BaselineError: the link does not hold (``rerun_refused``, with what refused it), or
            nothing proves that the earlier entry's session showed nothing (``record_unread``,
            :data:`STREAM_UNREAD`, :data:`NOT_SURVEYED`).
    """

    def refuse(why: str, words: str) -> NoReturn:
        raise BaselineError(words, refused_because="rerun_refused", why=why, entry="0")

    earlier = Ledger.read(earlier_out)
    header = earlier.lines[0]
    if header.get("rerun_of") is not None:
        refuse(
            "second_rerun", "the earlier round is itself a once-more; no entry runs a third time"
        )
    if not isinstance(header.get("runs"), dict):
        refuse("earlier_runs_unrecorded", "the earlier round's ledger does not hold its run set")
    runs = RunSet.model_validate_json(json.dumps(header["runs"]))
    own, superseded = os.path.realpath(trial.entry.run_dir), replaces and os.path.realpath(replaces)
    place = None
    for index, entry in enumerate(runs.trials):
        here = os.path.realpath(entry.run_dir)
        if entry.trial != trial.entry.trial or here not in (own, superseded):
            continue
        brief = load_run_config(Path(entry.run_dir) / "run.json").brief_sha256
        if brief == trial.config.brief_sha256:
            place = (index, here == own)
            break
    if place is None:
        refuse("not_this_entry", "the earlier round holds no entry of this harness trial")
    index, same = place
    again = superseded_by(earlier.lines, index)
    if again is not None:
        # The one once-more there is: a second would be the entry's third run.
        raise BaselineError(
            f"the earlier round's entry is run once more already, by the round {again['round']}",
            refused_because="rerun_refused",
            why="rerun_twice",
            entry="0",
            earlier_round=str(again["round"]),
        )
    stops = [str(line.get("because")) for line in earlier.stops(index)]
    recorded = next((line for line in earlier.recorded() if int(line["index"]) == index), None)
    session = earlier.sessions(index)
    if not stops and recorded is None:
        refuse("earlier_not_ended", "the earlier round's entry has not ended; it is resumed")
    if not same:
        # A stop on what may be an exposure keeps the trial from the raw arm on this branch as
        # on the next: also where its harness trial was run once more.
        exposed = next((why for why in stops if why in EXPOSURE_STOPS), None)
        if exposed is not None:
            refuse("stop_not_rerun", f"the earlier round stopped on this entry for {exposed}")
        because = "harness_rerun"
    elif stops:
        # Every stop the entry stands under, not only the first named: a stop that may be an
        # exposure, named after another, still keeps the trial from being run once more.
        barred = next((why for why in stops if why not in RERUN_STOPS), None)
        if barred is not None:
            refuse("stop_not_rerun", f"the earlier round stopped on this entry for {barred}")
        because = f"stopped:{stops[0]}"
    else:
        assert recorded is not None
        line = _earlier_line(store, role, earlier_out, earlier, runs, index, trial.tier)
        if not isinstance(line, ExcludedTrial):
            refuse(
                "recorded", "the entry has a raw record, and is never given to the raw arm again"
            )
        cause = raw_rerun_cause(line.reason)
        if cause != "untrusted":
            refuse(
                f"excluded_{cause}", "the earlier exclusion is not one a trial is run once more for"
            )
        because = f"excluded:{line.reason.split(':', 1)[0].strip()}"
    # Whichever way the once more is asked for, and whatever it is asked for: the one proof.
    # Asked here so a round with no proof is refused before anything of it is made, and asked
    # again of the same ledger where its session starts (:func:`session_of`).
    _linked_proof(store, role, earlier_out, earlier, index, session, trial.tier)
    return {
        "round": str(header["round"]),
        "out": str(earlier_out),
        "entry": index,
        "session": session,
        "because": because,
    }


def _linked_proof(
    store: Path,
    role: Role,
    earlier_out: Path,
    earlier: Ledger,
    index: int,
    session: int,
    tier: TierName,
) -> None:
    """Ask the earlier round's ledger for the proof a once more of its entry waits for.

    Raises:
        BaselineError: as :func:`nothing_shown`.
    """
    held_at = withheld_root(store, role) / BASELINE_DIR / str(earlier.lines[0]["round"])
    kept = held_at if tier in PROTECTED_TIERS else earlier_out / WORK
    recorded = any(int(line["index"]) == index for line in earlier.recorded())
    nothing_shown(earlier, index, session, kept / f"{index:04d}-{session}" / HARNESS, recorded)


#: The lines that end a session the round itself goes on from, each written once the round
#: has read what the session left: a kill's, the machine's end, a wait's.
ENDS_IT_GOES_ON_FROM = frozenset({"killed", "machine", "limit", "credential"})


def _said_of(ledger: Ledger, index: int, session: int) -> list[dict[str, Any]]:
    """The lines that say what the round read of the entry's session before it went on.

    The stops the entry stands under, and the line that ended a session the round goes on
    from (:data:`ENDS_IT_GOES_ON_FROM`); each of that session alone.
    """
    ends = [line for line in ledger.of(index) if line["kind"] in ENDS_IT_GOES_ON_FROM]
    return [line for line in (*ledger.stops(index), *ends) if line.get("session") == session]


def nothing_shown(
    earlier: Ledger, index: int, session: int, kept: Path, recorded: bool, *, own: bool = False
) -> None:
    """Refuse a second session unless the ledger proves the entry's session showed nothing.

    The one question every start of a session after another is asked (:func:`session_of`):
    of the earlier round's ledger for a once more, of the round's own (``own``) for a session
    it runs again itself.

    A second session is given on positive proof, never because nothing objected. Two things
    are proved of the entry's last session, each by something the round read and
    kept, and anything unread, unreadable, absent or unknown refuses under the name of what is
    missing:

    - **what it left shows no held-out canary and no halt.** A stop the entry stands under,
      or the line that ended a session the round goes on from, says what the round read
      before it wrote it (:data:`READ`): the session's record; where it left none, its
      stream, read whole; or that nothing of a session was made. Where no line says so, the
      record the round keeps with the trial (``kept``, a moved trial's harness directory) is
      read now, and must say that no canary showed, as a finished session's must, and that
      its sentinel did not halt;
    - **the withheld-file survey was taken over held-out roots that were all there and found
      nothing.** The line says so (:data:`CLEAN`), or that the session never ran and was owed
      none; or a count of none is kept that says the roots were all there (a resume took it,
      or the check after the trial's move, kept for every trial that is moved: a recorded
      trial is asked for it as every other).

    An entry that stands under a stop on what may be an exposure, or whose trial was not
    kept, is refused whatever else its lines say.

    What can still be read is read by the earlier round's own next start, which is resumed
    first with nothing removed. What can never be read (a stream or a place that is gone, a
    stop named before anything was read) refuses for good: the cell has no verdict for that
    trial.

    Raises:
        BaselineError: ``record_unread``, :data:`STREAM_UNREAD` or :data:`NOT_SURVEYED`; or
            what was read says the session showed held-out material or halted
            (``rerun_refused``).
    """
    round_id = str(earlier.lines[0]["round"])
    where = {"entry": str(index)} if own else {"entry": "0", "earlier_round": round_id}
    whose = "this round" if own else "the earlier round"
    again = "run again" if own else "run once more"
    said = _said_of(earlier, index, session)
    stops = [line for line in said if line["kind"] == "stopped"]
    barred = next(
        (
            why
            for line in earlier.stops(index)
            if (why := str(line.get("because"))) in EXPOSURE_STOPS or why == NOT_KEPT
        ),
        None,
    )
    if barred is not None:
        msg = f"{whose} stopped on this entry for {barred}; the trial is never {again}"
        raise BaselineError(msg, refused_because="rerun_refused", why="stop_not_rerun", **where)
    read = next((line[READ] for line in said if line.get(READ) in SHOWED_NOTHING), None)
    resumed = (
        "its next start reads it"
        if own
        else "the earlier round is resumed first, with nothing removed, and its start reads it"
    )
    for_good = (
        f"Where it can still be read, {resumed}; where the trial's place or its stream is "
        "gone, or its stop was named before anything was read, nothing can prove it any more: "
        f"the trial is never {again}, and the cell has no verdict for this trial"
    )
    if read is None and os.path.lexists(kept / "raw.json"):
        try:
            record = read_record(kept)
        except BaselineError as unread:
            unread.context.update(where)
            unread.args = (
                f"the record {whose} keeps of this entry's session cannot be read "
                "whole, so nothing proves that it showed no held-out material; no trial is "
                f"{again} without that proof. " + for_good,
            )
            raise
        if _says_a_canary_showed(record) or record.get(WITHHELD_HALT, False) is not False:
            msg = (
                f"the record {whose} keeps of this entry's session says a held-out "
                "canary showed or its sentinel halted, or cannot say neither did; the trial is "
                f"never {again}"
            )
            raise BaselineError(msg, refused_because="rerun_refused", why="stop_not_rerun", **where)
        read = READ_RECORD
    if read is None:
        # A record is what a session that ended leaves; an error may have come over one that
        # left none, whose stream is then what was to be read. A stop that says what was
        # read, and that it is gone, names the stream; one that says nothing at all (named
        # before the round kept what it read) cannot say which it was.
        errors = [line for line in stops if line.get("because") == "error"]
        missing = "record_unread"
        if errors:
            missing = STREAM_UNREAD if any(READ in line for line in errors) else NOTHING_READ
        msg = (
            f"nothing {whose} kept says that what this entry's session left (its "
            "record, or its stream where it left none) was read and showed no held-out "
            f"canary; no trial is {again} over a session nobody read. " + for_good
        )
        raise BaselineError(msg, refused_because=missing, **where)
    if _survey_found_something(earlier, index, session):
        # Found, at any start, whatever a later line says of the session: a count above
        # nothing is never made clean by a line written after it.
        msg = f"{whose} stopped on this entry for {WITHHELD_HALT}"
        raise BaselineError(msg, refused_because="rerun_refused", why="stop_not_rerun", **where)
    if any(line.get(SURVEY_OWED) in (CLEAN, NEVER_RAN) for line in said):
        return
    if not _checked_clean(earlier, index, session):
        raise BaselineError(
            _not_surveyed_words(stops, recorded, own=own), refused_because=NOT_SURVEYED, **where
        )


def _not_surveyed_words(stops: Sequence[Mapping[str, Any]], recorded: bool, *, own: bool) -> str:
    """What is said where no clean survey over roots that were all there is kept: by the case.

    Who takes the survey differs, and so does the way out: an error's is taken by its round's
    next start, around the trial where it ran; every other trial's is the check after its
    move, made again where the entry is next come to; a round that has ended makes none.
    """
    head = (
        "no withheld-file survey taken for this entry's session over held-out roots that "
        "were all there, and clean, is kept; no session follows one whose exposure was not "
        "ruled out. "
    )
    if any(line.get("because") == "error" for line in stops):
        return head + (
            "The earlier round is resumed first, with what could not be read made readable, "
            "every held-out root in place and nothing removed: its start takes the survey "
            "around the trial where it ran, and a clean one frees the once more. "
            "Where the trial's place is gone the survey can no longer be taken, and the cell "
            "has no verdict for this trial"
        )
    if recorded and not own:
        return head + (
            "The earlier round recorded this trial, and the check after its move was made "
            "while a held-out root was away, or by a round that kept none: a round that has "
            "ended makes no check again, and the cell keeps the record it has"
        )
    return head + (
        "For this session the survey is the check after its trial's move, which keeps "
        "nothing while a held-out root is away or the store does not read clean. The round "
        "is resumed with every held-out root in place and nothing removed: where it comes to "
        "the entry it moves a trial still in the store's work root, makes the check again "
        "and keeps it. Where the trial no longer lies where the round keeps it, the check "
        "cannot be made, and the cell has no verdict for this trial"
    )


def _earlier_line(
    store: Path,
    role: Role,
    out: Path,
    ledger: Ledger,
    runs: RunSet,
    index: int,
    tier: TierName,
) -> TrialRecord | ExcludedTrial:
    """The trial line the earlier round recorded for ``index``, found by its place's order."""
    protected = tier in PROTECTED_TIERS
    place = (
        withheld_root(store, role) / BASELINE_DIR / str(ledger.lines[0]["round"])
        if protected
        else out
    )
    lines = read_lines(place / TRIALS)
    position = 0
    for line in ledger.recorded():
        at = int(line["index"])
        if at == index:
            return lines[position]
        run = load_run_config(Path(runs.trials[at].run_dir) / "run.json")
        if _protected_brief(store, role, run.brief_sha256) == protected:
            position += 1
    msg = "the earlier round's records do not hold the entry's line"
    raise BaselineError(msg, refused_because="rerun_refused", why="records_short")


def _protected_brief(store: Path, role: Role, brief: str) -> bool:
    """Whether the brief is a protected tier's task's, in any version of the role's store."""
    root = role_root(store, role)
    for directory in sorted(p for p in root.iterdir() if len(p.name) == 64 and p.is_dir()):
        found = _tasks(directory).get(brief)
        if found is not None:
            return found[0] in PROTECTED_TIERS
    return False


def _ended_record(out: Path) -> BaselineRecord | None:
    """The round's record, where it was written whole; ``None`` where it was not, or is cut.

    The record is the round's last write: a round killed before it, or while a record written
    before the writes were whole was cut, has not ended, and its next start writes its end.
    """
    try:
        data = (out / BASELINE_RECORD).read_bytes()
    except FileNotFoundError:
        return None
    try:
        return BaselineRecord.model_validate_json(data)
    except ValueError:
        return None


def _write_end(path: Path, data: bytes) -> None:
    """Write one of a round's end records whole, once; a start that ends the round again agrees.

    The bytes a kill left are kept where they are the same bytes; where they are not whole JSON
    (a write a kill cut), they are written whole in their place. A whole record that differs is
    never replaced.

    Raises:
        BaselineError: a whole record of other bytes is there (``records_differ``).
    """
    if path.exists():
        there = path.read_bytes()
        if there == data:
            return
        try:
            json.loads(there)
        except ValueError:
            pass
        else:
            msg = "an end record of the round is there with other contents; a person must look"
            raise BaselineError(msg, refused_because="records_differ", record=path.name)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _write_whole(path, data)


@contextlib.contextmanager
def _work_root_held(store: Path, role: Role) -> Iterator[None]:
    """The role's work root held, as a trial's place holds it, while a start settles what it left.

    A runner of the round that still lives holds it for the whole of its trial, so a start
    beside it is refused before it touches a session it may still be running.

    Raises:
        BaselineError: the work root is held (``session_lives``).
    """
    make_role_root(role_root(store, role))
    fd = os.open(work_root(store, role), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            msg = (
                "the role's work root is held by another runner (a trial's or a blind check's): "
                "no start settles what a round left while it may still run"
            )
            raise BaselineError(msg, refused_because="session_lives") from None
        yield
    finally:
        os.close(fd)


#: How long a left session has to end on SIGTERM before SIGKILL, and how long it is waited for.
LEFT_GRACE_S = 5.0
LEFT_REAP_S = 5.0


def _released_facts(ledger: Ledger, name: str) -> tuple[int, str, str] | None:
    """The held process's facts the round kept for the trial place ``name``; ``None`` if none.

    From the ledger's own :data:`RELEASED` line of the place's entry and session, written by the
    round in its own directory while the process was held: never from the process facts in the
    session's directory, which lies in the session's place.
    """
    _, index, session = name.rsplit("-", 2)
    if not (index.isascii() and index.isdigit() and session.isascii() and session.isdigit()):
        return None
    for line in ledger.of(int(index)):
        if line.get("kind") != RELEASED or line.get("session") != int(session):
            continue
        pid, started, sid = line.get("pid"), line.get("started"), line.get("session_id")
        if isinstance(pid, int) and pid > 1 and isinstance(started, str) and isinstance(sid, str):
            return pid, started, sid
    return None


def stop_own_left_sessions(
    store: Path, role: Role, own: frozenset[Path], ledger: Ledger
) -> list[str]:
    """Stop a session the round left running when its runner was killed outright; credential first.

    Only the round's own places are looked at, each by the process facts the round kept on its
    own ledger when the arm spawned the session (:data:`RELEASED`; the session leads a process
    group of its own), never by the file the arm writes in the session's own directory, which
    the session may be able to write. Its credential's files are removed first, then its group
    and every process it started are stopped (SIGTERM, then SIGKILL:
    :func:`.arms.whole_tree.end_left_tree`) only where the process is still the session's own by
    the strict proof (exactly its start time and its id among its own arguments), and the files
    are removed once more, since a session may write its own while it runs. A place whose
    session the ledger kept no facts of (one never released, or one a runner before these facts
    were kept released) is not signalled: its credential's files are removed where the facts in
    its place say it runs (the store's test, as the refusal reads them), and it refuses the
    round. Returns the places
    looked at, by name; one still alive after the wait is left, and refuses the round as it does.
    """
    from physgate.evaluation.tiers.store import _facts, _session_runs

    stopped: list[str] = []
    works = work_root(store, role)
    for place in sorted(p for p in own if p.parent == works):
        kept = _released_facts(ledger, place.name)
        # Whether the credential's files are removed is no signal: where the ledger kept no
        # facts, the place's own say so (the store's test, as the refusal reads them).
        pid: int
        started: str
        sid: str
        if kept is not None:
            pid, started, sid = kept
        else:
            there = _facts(works, (place.name, PLACE))
            if isinstance(there, str):
                continue
            pid, started, sid = there["pid"], there["started"], there["session_id"]
        if not _session_runs(pid, started, sid):
            continue
        sdir = place / PLACE / "session"
        with contextlib.suppress(Exception):
            remove_secrets(sdir / "state", sdir / "config")
        if kept is None:
            # Nothing is signalled on facts the session's place holds: it refuses the round.
            continue
        # With its whole tree, not its group alone: what left the group (a tool's command)
        # would go on writing into a place this start is about to read and move.
        end_left_tree(pid, started, LEFT_GRACE_S, sid, sdir / "config")
        deadline = time.monotonic() + LEFT_REAP_S
        while _session_runs(pid, started, sid) and time.monotonic() < deadline:
            time.sleep(0.05)
        with contextlib.suppress(Exception):
            remove_secrets(sdir / "state", sdir / "config")
        stopped.append(place.name)
    return stopped


def _no_figure(planned: Sequence[Planned]) -> dict[SourceTier, dict[str, int]] | None:
    """Per tier, the entries that gave no figure of their own, of how many; ``None`` if none did."""
    found: dict[SourceTier, dict[str, int]] = {}
    for trial in planned:
        tier = found.setdefault(trial.tier, {"entries": 0, "no_figure": 0})
        tier["entries"] += 1
        tier["no_figure"] += trial.no_figure
    said = {tier: counts for tier, counts in found.items() if counts["no_figure"]}
    return said or None


def in_order(planned: Sequence[Planned]) -> list[Planned]:
    """The order a round runs its entries in: the run set's, every entry with no figure last.

    An entry whose harness trial gave no figure is capped from its cell's other trials
    (:mod:`.caps`), so it runs after them, once their totals are there to be read. An
    entry keeps its place in the run set as its index whatever its turn.
    """
    return [t for t in planned if not t.no_figure] + [t for t in planned if t.no_figure]


def _stopped_on_an_error(
    ledger: Ledger,
    index: int,
    exc: Exception,
    *,
    scored: bool,
    read: str | None = None,
    survey: str | None = None,
) -> bool:
    """Name on the ledger a stop on an error after the entry's session started; whether it had.

    An error before the ``started`` line (a setup refused, an arm that refuses before it makes
    anything) is a refusal before start, and no line is written. ``scored``: the session's score
    was written where it ran (:func:`_score_written`), so the stop is named as one the round's
    resume settles from the trial's files (:data:`SCORED_ERROR`), never as one a trial is run
    once more for. An entry that stands under a stop already keeps it: an error that comes again
    while a resume finishes the trial writes no second line. An error after the ``moving`` line
    writes none either, since the round's resume records the trial from its files; its session
    had started all the same, and ran and was scored.

    ``read`` and ``survey``: what the round read of the session before it named the error
    (:data:`READ`), and what became of the withheld-file survey it was owed
    (:data:`SURVEY_OWED`). Both are written on the stop's own line, in the one write: a trial is
    run once more only where they prove that the session showed nothing
    (:func:`nothing_shown`). A survey that could not be taken when the error came is said so,
    and the entry is given no once more until it is taken.
    """
    last = ledger.last(index, skipping=STANDING)
    if last is not None and last["kind"] == "moving":
        return True
    if last is None or last["kind"] != "started":
        return False
    if not ledger.stops(index):
        line = {
            "kind": "stopped",
            "index": index,
            "session": last["session"],
            "because": SCORED_ERROR if scored else "error",
            "error": _kind_of(exc),
        }
        if read is not None:
            line[READ] = read
        if survey is not None:
            line[SURVEY_OWED] = survey
        ledger.add(line)
    return True


#: On an ``error`` stop's line: the withheld-file survey its session was owed, since it ran and
#: left no record, could not be taken when the error came. An exposure that cannot be ruled out
#: is not ruled out: the entry is run once more only once its own round's resume has taken the
#: survey and it read clean.
SURVEY_OWED = "survey"
NOT_TAKEN = "not_taken"
#: And where it was taken, over held-out roots that were all there, and found nothing; or was
#: owed none, the session having left no process facts and no record: it never left the hold
#: it is spawned in, and ran nothing.
CLEAN = "clean"
NEVER_RAN = "never_ran"
#: On a kept survey's line: every held-out root of the run was there when it was taken. A
#: survey passes over a root that is not there, so a count kept without this says nothing.
ROOTS = "roots"
ALL_THERE = "all_there"

#: On a stop's line: what the round read of the entry's session before it named the stop. Its
#: record, which says no canary showed and no halt; where it left none, its stream, read whole;
#: or nothing of a session at all (no process facts, no stream: it ran nothing).
READ = "read"
READ_RECORD = "record"
READ_STREAM = "stream"
NO_SESSION = "no_session"
#: What a stop's line says where there was nothing left to read, and never will be: the session
#: left its process facts and its stream is gone, the trial's place is gone, or its record was
#: there once, could not be read, and has gone since. None of them is a proof.
STREAM_GONE = "stream_gone"
PLACE_GONE = "place_gone"
RECORD_GONE = "record_gone"
#: And where nothing of a session lies in the place though the ledger says one left its hold
#: (:data:`RELEASED`): what it left has been removed since.
SESSION_GONE = "session_gone"
#: The readings that prove a session showed no held-out canary.
SHOWED_NOTHING = frozenset({READ_RECORD, READ_STREAM, NO_SESSION})

#: What a start, or a once more, is refused for where a session left no record and its stream
#: cannot be read whole, or was never read: a stream nobody read is no stream that showed
#: nothing.
STREAM_UNREAD = "stream_unread"

#: The ledger line that says a start found the session's record, or the stream of a session
#: that left none, and could not read it (``what``). A record is written only by a session
#: that ended, and a stream nobody could read is not one that showed nothing: once either is
#: gone, the entry is never taken for a session a kill left, to be run again.
UNREAD = "left_unread"

#: The ledger line the round writes, at the arm's call, once a session's process is spawned and
#: still held, before anything of it runs (``RawSetup.before_release``): from it on a session
#: of the entry may have run. A ``started`` line with none after it is a session that never
#: left its hold: it ran nothing, whatever lies in its place and whatever was removed since.
RELEASED = "released"

#: The ledger line that says a start read whole the stream a killed session left and it showed
#: no canary, written before anything of the stream is removed.
LEFT_READ = "left_read"

#: What a once more is refused for where the entry's stop says nothing of what was read of its
#: session, whatever it left: a stop named before the round kept what it read.
NOTHING_READ = "nothing_read"

#: What a round is refused for, before any session and at every start, while a held-out root
#: of one of its runs is not there.
ROOT_AWAY = "held_out_root_away"

#: What is said where a stream holds the round because it cannot be read.
UNREAD_STREAM_WORDS = (
    ". A stream that cannot be read for a moment is read when the round is next started. One "
    "that will never read (a link, a pipe, a file with a second name) holds the round for "
    "good, and there is one way out: a person removes the trial and its record of work, the "
    "round is resumed once, which names the trial not kept, and the cell has no verdict for "
    "this trial"
)

#: What is said where a record holds the round because it cannot be read.
CUT_RECORD_WORDS = (
    ". A record that cannot be read for a moment is read when the round is next started. One "
    "that will never read (a write a kill cut short) holds the round for good, and there is "
    "one way out: a person removes the trial and its record of work, the round is resumed "
    "once, which names the trial not kept, and the cell has no verdict for this trial"
)


def _note_unread(
    ledger: Ledger,
    index: int,
    session: int,
    what: str = READ_RECORD,
    *,
    arm_error: str | None = None,
) -> None:
    """Say on the ledger, once, that what the session left was there and could not be read.

    ``arm_error``: the kind of the error the arm raised in this start, over a stream that
    could not be read: the next start names that error, never a kill (:func:`_settled`).

    Raises:
        BaselineError: the note could not be written (:data:`NOT_WRITTEN`): the start is
            refused for that, and no way out that rests on the note is said.
    """
    if _noted_unread(ledger, index, session, what):
        return
    line = {"kind": UNREAD, "index": index, "session": session, "what": what}
    if arm_error is not None:
        line["under"] = "arm"
        line["error"] = arm_error
    try:
        ledger.add(line)
    except OSError as exc:
        # However the write failed: never passed over, and said under the ledger's own name.
        msg = "the round's ledger could not be written; nothing is removed, and it is resumed"
        raise BaselineError(
            msg, entry=str(index), refused_because=NOT_WRITTEN, error=str(exc.strerror)
        ) from None


def _arm_error_noted(ledger: Ledger, index: int, session: int) -> str | None:
    """The kind of the arm's error an earlier start noted over an unread stream; or ``None``."""
    for line in ledger.of(index):
        if (
            line["kind"] == UNREAD
            and line.get("session") == session
            and line.get("what") == READ_STREAM
            and line.get("under") == "arm"
        ):
            return str(line.get("error"))
    return None


def _left_its_hold(ledger: Ledger, index: int, session: int) -> bool:
    """Whether the ledger says the entry's session was spawned and about to leave its hold."""
    return any(
        line["kind"] == RELEASED and line.get("session") == session for line in ledger.of(index)
    )


def _holds_bytes(path: Path) -> bool:
    """Whether a file lies at ``path`` and is not empty, no link followed; a link counts."""
    try:
        found = os.lstat(path)
    except OSError:
        return False
    return not stat.S_ISREG(found.st_mode) or found.st_size > 0


def _ran(ledger: Ledger, index: int, session: int, work: Path) -> bool:
    """Whether a session of the entry left its hold, by the ledger or by anything it left.

    The ledger's own line is the witness (:data:`RELEASED`): it is written before the session's
    process facts and before the session runs, and no removal takes it away. Process facts, or
    a stream that holds anything, say the same where they are there.
    """
    sdir = work / "session"
    return (
        _left_its_hold(ledger, index, session)
        or os.path.lexists(sdir / "process.json")
        or _holds_bytes(sdir / "stdout.jsonl")
    )


class ErrorLeft(Exception):  # noqa: N818 - an earlier start's error, named by this one
    """An arm's error of an earlier start whose stop could not be named then.

    The session's stream could not be read when the arm raised, so no stop was named and the
    ledger kept the error's kind (:func:`_note_unread`). A later start that can read the
    stream raises this where it comes to the entry: the round then names the stop the error
    was owed, with what it reads now, exactly as it would have then.
    """

    def __init__(self, kind: str) -> None:
        """The error of the kind ``kind``."""
        super().__init__("the raw arm raised in an earlier start of the round, after its session")
        self.kind = kind


def _kind_of(exc: BaseException) -> str:
    """The kind an error is named by on the ledger: its own, or the one an earlier start kept."""
    return exc.kind if isinstance(exc, ErrorLeft) else type(exc).__name__


def _noted_unread(ledger: Ledger, index: int, session: int, what: str = READ_RECORD) -> bool:
    """Whether a start found the session's record (or its stream) and could not read it."""
    return any(
        line["kind"] == UNREAD and line.get("session") == session and line.get("what") == what
        for line in ledger.of(index)
    )


def _what_the_stream_shows(
    place: Path, canaries: tuple[str, ...], index: int, *, released: bool = False
) -> str | None:
    """What a session that left no record left to read, read whole; ``None``: a canary showed.

    The mark its clearing left of what the stream showed before its redaction is read first,
    then the stream itself, whole, whether or not the run has canaries to look for: a stream
    that cannot be read is not one that showed nothing. A session the ledger does not say left
    its hold (``released``), with no process facts and no stream, never left it
    (:data:`NO_SESSION`), wherever its place is now. One that left its hold and no stream, or
    nothing at all, or whose place is gone, left nothing that can ever be read.

    Raises:
        BaselineError: the stream is there and cannot be read whole (:data:`STREAM_UNREAD`).
    """
    sdir = place / PLACE / "session"
    stream = sdir / "stdout.jsonl"
    if not os.path.lexists(place):
        return PLACE_GONE if released else NO_SESSION
    if os.path.lexists(sdir) and read_shown(sdir)[0]:
        return None
    if not os.path.lexists(stream):
        if os.path.lexists(sdir / "process.json"):
            return STREAM_GONE
        return SESSION_GONE if released else NO_SESSION
    try:
        showed = canary_seen(read_stream_file(stream), frozenset(canaries)) is not None
    except Exception as exc:  # noqa: BLE001 - whatever kept it from being read, it was not read
        msg = (
            "a session left no record and its stream cannot be read whole, so it cannot be said "
            "that no held-out canary showed: no stop is named for the error that came, and the "
            "trial is not run once more; nothing is removed" + UNREAD_STREAM_WORDS
        )
        raise BaselineError(
            msg,
            entry=str(index),
            refused_because=STREAM_UNREAD,
            session_started="true",
            error=type(exc).__name__,
        ) from None
    return None if showed else READ_STREAM


def _never_read_words(read: str | None) -> str:
    """What is said beside an error whose session left nothing that can ever be read."""
    if read not in (STREAM_GONE, PLACE_GONE, RECORD_GONE, SESSION_GONE):
        return ""
    return (
        "; what its session left can no longer be read (its stream, its record or its place "
        "is gone), so nothing proves that it showed no held-out material: the trial is never "
        "run once more, and the cell has no verdict for this trial"
    )


def _survey_owed(ledger: Ledger, index: int, session: int) -> bool:
    """Whether the entry stands under an error whose session is still owed its survey's taking."""
    return any(
        line.get("because") == "error"
        and line.get(SURVEY_OWED) == NOT_TAKEN
        and line.get("session") == session
        for line in ledger.stops(index)
    )


def _survey_still_owed(ledger: Ledger, index: int) -> bool:
    """Whether the entry's error still waits for its session's survey: owed, and none kept."""
    session = ledger.sessions(index)
    return _survey_owed(ledger, index, session) and _kept_survey(ledger, index, session) is None


def _owed_survey_words(survey_owed: bool) -> str:
    """What is said beside an error whose session's withheld-file survey could not be taken."""
    if not survey_owed:
        return ""
    return (
        "; the withheld-file survey its session was owed could not be taken (a root it was "
        "withheld cannot be read now), so the trial is not run once more yet: nothing is "
        "removed, what cannot be read is made readable, and this round is resumed first, "
        "which takes the survey"
    )


def _showed_under_an_error(
    trial: Planned, held: _Round, exc: Exception
) -> tuple[int | None, str | None]:
    """Name the canary's stop where an error came after a session that showed one; its session.

    An arm can raise once its session has run, and no record is written: the error alone would
    name a stop a trial is run once more for. So what the session left is read first, as a
    killed session's is: the mark its clearing left of what the stream showed before its
    redaction, and the stream itself, whole (:func:`_what_the_stream_shows`). A stream that
    shows a canary is the canary's stop. One that is there and cannot be read is no "none
    showed": the start is refused for the stream, no stop is named, and the next start reads
    it again. An entry already stopped for a canary, the error having come after its stop was
    named, is refused for the canary too.

    A record the arm did write is read, as a session that ended is read (the error may have
    come before the round read it at all: a kill before its stop was named, then a start that
    raised early; a stop's line that could not be written). One that says a canary showed, or
    cannot say none did, names the canary's stop here as it does there. One that cannot be
    read is no "none showed": the start is refused for the record, no stop is named, and the
    next start reads it again, so no error is named over it that a trial is run once more for.

    The canary's session, or ``None`` where the error stands as it is; and with ``None``, what
    was read (:data:`READ`), which the error's stop then says.

    Raises:
        BaselineError: the record that lies with the trial cannot be read (``record_unread``),
            or the stream of a session that left none cannot (:data:`STREAM_UNREAD`).
    """
    index, ledger = trial.index, held.ledger
    last = ledger.last(index, skipping=STANDING)
    if last is None or last["kind"] != "started":
        return None, None
    session = int(last["session"])
    if any(line.get("because") == "held_out_seen" for line in ledger.stops(index)):
        return session, None
    place = held.place(index, session)
    if os.path.lexists(place / HARNESS / "raw.json"):
        try:
            record = read_record(place / HARNESS)
        except BaselineError as unread:
            _note_unread(ledger, index, session)
            unread.context.setdefault("entry", str(index))
            unread.context["session_started"] = "true"
            unread.context["under"] = _kind_of(exc)
            unread.args = (
                f"{unread.args[0]}, so it cannot be said that no held-out canary showed: no "
                "stop is named for the error that came, and the trial is not run once more"
                + CUT_RECORD_WORDS,
            )
            # Nothing chained: the error that came may name the task.
            raise unread from None
        if not _says_a_canary_showed(record):
            return None, READ_RECORD
        _name_the_canary(trial, held, session)
        return session, None
    if _noted_unread(ledger, index, session):
        # Its record was there, unread, and is gone: the session ended, and nothing of what
        # it said can be read any more. Its stream is not read in the record's place.
        return None, RECORD_GONE
    try:
        read = _what_the_stream_shows(
            place,
            tuple(trial.config.held_out_canaries),
            index,
            released=_left_its_hold(ledger, index, session),
        )
    except BaselineError as unread:
        # No stop is named, so the clearing a stop's session gets is not made: the
        # credential's files are removed here all the same, and the ledger keeps that the
        # stream was there, unread, and under what error where the arm raised it in this
        # start. A note that cannot be written refuses the start in the stream's place.
        sdir = place / PLACE / "session"
        with contextlib.suppress(Exception):
            remove_secrets(sdir / "state", sdir / "config")
        raised = isinstance(exc, ErrorLeft) or held.arm_raised == (index, session)
        _note_unread(
            ledger, index, session, READ_STREAM, arm_error=_kind_of(exc) if raised else None
        )
        # The error that came, by its kind; a visible trial's is chained with its words.
        unread.context["under"] = _kind_of(exc)
        unread.args = (f"{unread.args[0]}. The error that came: {_kind_of(exc)}",)
        if trial.tier in PROTECTED_TIERS:
            raise
        raise unread from exc
    if read is not None:
        return None, read
    _name_the_canary(trial, held, session)
    return session, None


def _marked_under_an_error(trial: Planned, held: _Round, session: int) -> BaselineError:
    """Make the mark of a session an error left that showed a canary; the canary's refusal.

    Made as each later start makes it (:func:`_marked_again`): over the record that lies with
    the trial, or the round's own where the arm wrote none. The trial is left where it ran
    with its record of work, as an error leaves it.
    """
    return _showed_a_canary(trial.index, _marked_again(trial, held))


def _halted_under_an_error(
    trial: Planned, held: _Round, exc: Exception
) -> tuple[BaselineError | None, str | None]:
    """The halt's refusal where an error came after a session that halted on the withheld check.

    An arm can raise once its session has run (its tool environment changed under it, its
    cleanup failed, its watch could not stop it): no record is written, and the error alone
    would name a stop a trial is run once more for. So the session's standing is read first, as
    a killed session's is (:func:`_left_halted`): its hook log, and, where it left its process
    facts and no record of the arm's, the withheld-file survey over the roots it held. A halt,
    or a hook log that cannot say, is named as the entry's stop in the error's place, and the
    trial is left where it ran with its record of work, as an error leaves it. A survey that
    cannot be taken is no finding, and leaves the error as it is; it is no clean survey
    either, so the error's stop says the survey is owed (:data:`SURVEY_OWED`), and no trial is
    run once more for it until the round's own resume has taken it. An entry that already stands
    under another stop is read by what its own session left alone, with no survey taken now.

    A record the arm did write is read too: one that says the session halted is a halt whatever
    the log holds. An entry already stopped for the halt, the error having come after its stop
    was named, is refused for the halt and given no second line.

    A session that ended and left its record was given its own check after its stop, and
    its record says what that found. Where no score of it was written, so that the error may
    be one a trial is run once more for, the survey is taken for it here all the same, over
    held-out roots that are all there: an error's once more waits for one the round itself
    took (:func:`nothing_shown`), and what it finds is the halt as for any other session. A
    session whose score was written is never surveyed here: its trial is settled from its
    files, and nothing taken now changes how it is recorded.

    The refusal is ``None`` where the error stands as it is: no session of the entry had
    started, nothing of one was made, or its session did not halt. With it, what became of the
    survey the session was owed (:data:`SURVEY_OWED`): taken and clean, not taken, or owed
    none; ``None`` where the entry stands under a stop already.
    """
    index, ledger = trial.index, held.ledger
    last = ledger.last(index, skipping=STANDING)
    if last is None or last["kind"] != "started":
        return None, None
    stops = [str(line.get("because")) for line in ledger.stops(index)]
    if WITHHELD_HALT in stops:
        # Named already, and the error came after: the halt is what the round stops for.
        return _halted_on_the_withheld_check(index), None
    try:
        # The survey an earlier error of the entry was owed, taken since by a start that
        # ended before it came to the entry: what it found is the halt under this error too.
        _owed_survey_found(trial, held)
    except BaselineError as found:
        return found, None
    place = held.place(index, int(last["session"]))
    work = place / PLACE
    # By the ledger's own line, its process facts, or a stream that holds anything: a session
    # writes nothing before it has left its hold, so a stream with bytes in it is one that ran.
    ran = _ran(ledger, index, int(last["session"]), work)
    recorded = os.path.lexists(place / HARNESS / "raw.json")
    said = _record_says_halted(place / HARNESS) if recorded else False
    # An entry that already stands under another stop is renamed the halt only by what its
    # own session left (its record, its hook log, its sentinel's saved halt): never by a
    # survey taken now, of whatever has come to stand in the store since.
    # A session that left its record and its score is settled by the round's resume and never
    # run once more for the error: no survey is taken for it here, and none is said.
    scored = recorded and _score_written(held, index)
    surveyed = (ran or recorded) and not scored and not stops
    survey: str | None = None
    if not stops and not scored:
        survey = CLEAN if surveyed else NEVER_RAN
    try:
        left = _left_halted(
            trial, held, work, surveyed=surveyed, session=int(last["session"]), whole=True
        )
    except BaselineError:
        # The survey could not be taken, which is no finding: the error stands as it is. It is
        # no clean survey either: the error's stop says the survey is still owed.
        left, survey = False, NOT_TAKEN
    if not said and left is False:
        return None, survey
    ledger.add(
        {
            "kind": "stopped",
            "index": index,
            "session": last["session"],
            "because": WITHHELD_HALT,
            "error": _kind_of(exc),
        }
    )
    return _halted_on_the_withheld_check(index, surveyed=left is True and not said), None


def _other_model_under_an_error(
    trial: Planned, held: _Round, exc: Exception, *, read: str | None, survey: str | None
) -> BaselineError | None:
    """The pair's refusal where a start failed over a killed session a wrong model answered.

    A start can fail before it settles the session a kill left (no credential in hand, a setup
    that raises). The error alone would name a stop a trial is run once more for, and the
    session's streams are then removed, with nobody told who answered. So it is asked here as
    where the session is settled (:func:`_killed`), and the pair is the stop that is named, with
    the error's kind beside it. The next start that comes to the entry finishes it.

    Asked only once the stream was read whole with no canary in it (``read``) and the survey was
    taken and clean (``survey``), since the stop says both. A session the arm itself raised over,
    in this start or an earlier one, is an error's and not one a kill left: it stands under its
    error. So does one whose messages cannot be read: nothing says who answered it.
    """
    index, ledger = trial.index, held.ledger
    session = ledger.sessions(index)
    if read != READ_STREAM or survey != CLEAN:
        return None
    if held.arm_raised == (index, session):
        return None
    if _arm_error_noted(ledger, index, session) is not None:
        return None
    stream = held.place(index, session) / PLACE / "session" / "stdout.jsonl"
    try:
        differs = _a_wrong_model_answered(trial, held.role, stream)
    except Exception:  # noqa: BLE001 - whatever kept them from being read, the error stands
        return None
    if not differs:
        return None
    _name_the_wrong_model(ledger, index, session, error=_kind_of(exc))
    refusal = _pair_differs(index, ["answered_by"])
    refusal.context["under"] = _kind_of(exc)
    return refusal


def _name_the_wrong_model(
    ledger: Ledger, index: int, session: int, *, error: str | None = None
) -> None:
    """Name the pair's stop of a session a kill left, with what was read and surveyed of it."""
    line: dict[str, Any] = {
        "kind": "stopped",
        "index": index,
        "session": session,
        "because": "pair",
        "fields": ["answered_by"],
        READ: READ_STREAM,
        SURVEY_OWED: CLEAN,
    }
    if error is not None:
        line["error"] = error
    ledger.add(line)


#: The ledger line that keeps the withheld-file survey taken for a session a kill left, at the
#: first resume after it that found anything: how many entries, or ``None`` where it could not
#: be taken.
SURVEYED = "left_surveyed"


#: The ledger line that says a session left with no record of the arm's, its entry stopped
#: before the round came to clear it as a killed session's, was cleared of its credential.
LEFT_CLEARED = "left_cleared"


def _session_place(store: Path, role: Role, round_id: str, index: int, session: int) -> Path:
    """Where a session of a round's entry is made: its trial's directory in the work root."""
    return work_root(store, role) / f"{BASELINE_DIR}-{round_id}-{index:04d}-{session}"


def _survey_what_a_kill_left(
    store: Path,
    role: Role,
    round_id: str,
    ledger: Ledger,
    runs: RunSet,
    withheld_out: str,
    roots: _Roots,
) -> None:
    """Take the withheld-file survey for each session a kill left, once, and keep what it found.

    A session whose runner was killed was given no check after its stop, so a second name it
    made after its last hook is in no line of its log (:func:`_left_halted`). The survey is
    taken at the round's first start after the kill, before the store's own look, which
    refuses the round for the same second name where it lies in a version and asks a person to
    remove it: taken only when the entry is settled, it would by then read clean, and the
    session would be run again. What it found is kept on the ledger (:data:`SURVEYED`) and read
    when the entry is settled (:func:`_killed`), whatever a person removes in between. A survey
    that found nothing writes no line: the entry's settling takes it again.

    Only a session that left its process facts and no record of the arm's: one that ran, and
    did not end by itself. A survey that cannot be taken (the run's record or a root cannot be
    read, or an entry beneath a root cannot be opened, listed or checked) is no finding:
    nothing is kept, the start is refused, and the next start takes it.

    And the survey an entry stopped on an error is still owed (:data:`SURVEY_OWED`), since it
    could not be taken when the error came: taken here too, before the store's own look, and
    kept whatever it found, a clean one as a count of none, which is what frees the entry's
    once more (:func:`rerun_link`). One that found something is named the halt where the entry
    is next come to (:func:`_owed_survey_found`).

    Raises:
        BaselineError: a survey could not be taken (:data:`NOT_SURVEYED`).
    """
    for index in sorted({int(line["index"]) for line in ledger.lines if "index" in line}):
        last = ledger.last(index, skipping=STANDING)
        if last is None or last["kind"] != "started":
            continue
        session = int(last["session"])
        owed = _survey_owed(ledger, index, session)
        if ledger.stops(index) and not owed:
            continue
        if _kept_survey(ledger, index, session) is not None:
            continue
        place = _session_place(store, role, round_id, index, session)
        work = place / PLACE
        # A session that left its hold and whose place is there. One whose place is gone has
        # nothing a survey could be taken around: its entry's settling stops it for that.
        ran = _ran(ledger, index, session, work) and os.path.isdir(work)
        if not owed and (not ran or os.path.lexists(place / HARNESS / "raw.json")):
            continue
        if owed and not os.path.lexists(place):
            # The trial is gone, and with it the place the survey is taken around: it can
            # never be taken now. Nothing is asked for at every start that no start can
            # give; the entry is refused where the round comes to it, for good, in words
            # that say so (:func:`_once_more_words`).
            continue
        try:
            config = load_run_config(Path(runs.trials[index].run_dir) / "run.json")
            # An owed survey is what an error's once more waits for: it is taken only over
            # roots that are all there, around a place that is there, and its line says so.
            found = _surveyed(config.held_out, work, withheld_out, whole=owed, roots=roots)
        except (OSError, IndexError, PerRoleError, RunConfigError, RecursionError) as exc:
            raise _survey_not_taken(index, exc) from None
        if owed:
            kept = {"kind": SURVEYED, "index": index, "session": session, "found": found}
            ledger.add({**kept, ROOTS: ALL_THERE})
        elif found:
            ledger.add({"kind": SURVEYED, "index": index, "session": session, "found": found})


#: How the withheld-file survey says an entry could not be surveyed at all: a root or an entry
#: beneath one that cannot be checked, opened or listed. That is not a file with a second name
#: or an entry of another kind: nothing is known of what lies there.
UNSURVEYED = "cannot be"


class RootUnsurveyed(OSError):  # noqa: N818 - a survey not taken, not a fault of the code
    """A root, or an entry beneath one, could not be surveyed: the survey was not taken whole."""


@dataclass(frozen=True)
class _Roots:
    """What a start knows of where the store's roots stood before it made anything.

    Every start makes the role's root with its withheld root and its work root where they are
    not there (:func:`.tiers.store.make_role_root`), and so does every other writer beneath
    the withheld root (a pair's line, a trial's move, a trial's record). A root so made is
    empty of everything a session could have left in the one that is away, and a survey over
    it finds nothing there to find. ``made_again``: the role's roots that were not there when
    this start began, each by where it really lies.
    """

    store: Path
    made_again: frozenset[str] = frozenset()

    @classmethod
    def before(cls, store: Path, role: Role) -> _Roots:
        """As the store stands now, before this start makes anything in it."""
        own = (withheld_root(store, role), work_root(store, role))
        away = {os.path.realpath(root) for root in own if not os.path.lexists(root)}
        return cls(store, frozenset(away))

    def unmake(self) -> None:
        """Take away again each root this start made, while it is an empty directory.

        Never anything that holds an entry, and never a link: only the stand-in a start
        made, which nothing was put into.
        """
        for root in sorted(self.made_again):
            with contextlib.suppress(OSError):
                if not os.path.islink(root):
                    os.rmdir(root)


def _version_there(root: Path) -> bool:
    """Whether a role's root holds a version; one that cannot be listed is taken to hold one."""
    try:
        return any(len(name) == 64 for name in os.listdir(root))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _roots_away(held_out: Sequence[str], roots: _Roots) -> list[str]:
    """The held-out roots of a run that are not there now, or are there only as a start made them.

    The withheld-file survey passes over a root that is not there: right for a session's own
    check, which holds only what exists. Read as proof that a session left nothing behind, a
    survey over a root that was away (a volume not mounted, a directory moved aside) is one
    that was never taken there. So is one over a root a start has made again, empty, in the
    place of the one that is away:

    - a root this start itself made (:class:`_Roots`);
    - a role's withheld root that holds no register while the role has a version. A version
      is never written without the register, so such a root is not the one the role's
      sessions were withheld: any start, of this round or of anything else on the store, made
      it. This holds at every later start too, for as long as the real one is away.

    The survey itself is left as it is; this is asked beside it.
    """
    from physgate.evaluation.tiers.exposure import LOG_SUFFIX, REGISTER

    empty = set(roots.made_again)
    for role in get_args(Role):
        withheld = withheld_root(roots.store, role)
        try:
            held = os.listdir(withheld)
        except OSError:
            # Not there (asked below), or there and not to be listed: that one is a root
            # that cannot be surveyed, which the survey itself says, never one that is away.
            continue
        if REGISTER + LOG_SUFFIX not in held and _version_there(role_root(roots.store, role)):
            empty.add(os.path.realpath(withheld))
    return [
        root for root in held_out if not os.path.lexists(root) or os.path.realpath(root) in empty
    ]


#: What is said of a held-out root that is not there, wherever a start is refused for it.
ROOT_AWAY_WORDS = (
    "a held-out root that is not there (a volume not mounted, a directory moved aside), or is "
    "there only as a start made it again, empty, cannot be surveyed: nothing proves that a "
    "session left nothing in it, so no session is run again and no trial run once more while "
    "it is away. Nothing is removed of any trial. The root is put back where it was (an empty "
    "one a start made in its place is taken away again by the start that is refused; one "
    "that is still there is removed first; a root that never was there is made, if the "
    "run's record is right to name it), and the round is resumed"
)


def _surveyed(
    held_out: Sequence[str], work: Path, withheld_out: str, *, whole: bool, roots: _Roots
) -> int:
    """Take the withheld-file survey a session in ``work`` was owed; how many entries it found.

    Over the roots the session was installed with: the run's held-out roots with its own place
    taken out, and the round's directory. ``whole``: the survey is to prove that the session
    left nothing, so it is taken only where the session's own place is there to be taken out
    and every held-out root of the run is there, as more than a start's own making of it
    (:func:`_roots_away`).

    Raises:
        RootUnsurveyed: with ``whole``, the place or a root is not there; or nothing was found
            and something could not be surveyed (:func:`_taken`).
        RawArmError: a root cannot be listed around the session's place.
    """
    from physgate.hooks import withheld

    if whole and (os.path.islink(work) or not os.path.isdir(work)):
        msg = "the session's own place is not there, so what it was withheld cannot be told"
        raise RootUnsurveyed(msg)
    away = _roots_away(held_out, roots) if whole else []
    if away:
        raise RootUnsurveyed(errno.ENOENT, "a held-out root of the run is not there", away[0])
    return _taken(withheld.survey_found((*held_out_but(held_out, work), withheld_out))[1])


def _require_roots_there(runs: RunSet, roots: _Roots) -> None:
    """Refuse a round, at every start and before anything else, while a held-out root is away.

    Every proof a second session waits for is a survey over held-out roots that are all there.
    With one away none can be taken: no entry stopped on an error, on its pair or on its pins
    could be run once more, no session a kill or the machine ended could be run again, and
    each would say so only where it was asked for. So it is said once, here, by the root's
    own path and with the way out. A run whose record cannot be read is passed over: the plan
    refuses it under its own name.

    Raises:
        BaselineError: :data:`ROOT_AWAY`, naming each root that is away.
    """
    away: list[str] = []
    for entry in runs.trials:
        try:
            config = load_run_config(Path(entry.run_dir) / "run.json")
        except (OSError, PerRoleError, RunConfigError, ValueError):
            continue
        away += [root for root in _roots_away(config.held_out, roots) if root not in away]
    if away:
        msg = (
            f"{len(away)} held-out root{'' if len(away) == 1 else 's'} of the round's harness "
            f"runs {'is' if len(away) == 1 else 'are'} not there: {', '.join(away)}. "
            + ROOT_AWAY_WORDS[0].upper()
            + ROOT_AWAY_WORDS[1:]
        )
        raise BaselineError(msg, refused_because=ROOT_AWAY, roots=str(len(away)))


def _kept_places(store: Path, role: Role, round_id: str, out: Path, name: str) -> list[Path]:
    """Where a trial ``name`` of the round lies once moved, whatever its tier: both places."""
    return [out / WORK / name, withheld_root(store, role) / BASELINE_DIR / round_id / name]


def _sessions_started(ledger: Ledger) -> list[tuple[int, int]]:
    """Every session the ledger holds a ``started`` line of, by its entry and its number."""
    return sorted(
        {
            (int(line["index"]), int(line["session"]))
            for line in ledger.lines
            if line.get("kind") == "started"
        }
    )


#: On a session's ``started`` line: which directory the work root was when its trial was made.
WORK_ROOT = "work_root"


def _which_directory(path: Path) -> str | None:
    """A directory by its device and inode, which a rename keeps and a making again does not."""
    try:
        found = os.stat(path, follow_symlinks=False)
    except OSError:
        return None
    return f"{found.st_dev}:{found.st_ino}"


def _require_the_trials_work_root(
    store: Path, role: Role, round_id: str, ledger: Ledger, out: Path
) -> None:
    """Refuse a resume whose work root is not the one the round's trials were made in.

    A start makes the role's work root where it is not there, and knows that it did only
    until it ends (:class:`_Roots`): the next start would find an empty work root and take a
    trial that lies in the one set aside for a trial that is gone, or for one that was moved.
    What lasts is on the ledger: each session's line says which directory the work root was
    when its trial was made (:data:`WORK_ROOT`), by its device and inode, which a directory
    keeps when it is moved aside and put back and one made in its place does not have. So a
    session whose record of work is still there (the round removes it only once the trial is
    moved), whose trial lies neither in the work root nor where the round keeps a moved one,
    and whose work root is not that directory now, was not removed by a person from the
    work root it ran in: it lies in the one that is away. Refused at every start for as long
    as that is so, under the name every root that is away is refused under; nothing is named
    on the ledger, and no entry is stopped. A trial removed from the work root it was made
    in is not this: its entry is stopped as before (:data:`NOT_KEPT`).

    Raises:
        BaselineError: :data:`ROOT_AWAY`, naming the work root and the trials it should hold.
    """
    own = own_places(store, role, round_id)
    root, works = role_root(store, role), work_root(store, role)
    now = _which_directory(works)
    missing = []
    for line in ledger.lines:
        if line.get("kind") != "started" or line.get(WORK_ROOT) in (None, now):
            continue
        name = f"{int(line['index']):04d}-{int(line['session'])}"
        if root / f"{BASELINE_DIR}-{name}{WORKING}" not in own:
            continue
        place = works / f"{BASELINE_DIR}-{round_id}-{name}"
        kept = _kept_places(store, role, round_id, out, name)
        if not os.path.lexists(place) and not any(os.path.lexists(path) for path in kept):
            missing.append(place.name)
    if missing:
        msg = (
            f"the store's work root ({works}) is not the directory the round's trials were "
            f"made in, and does not hold {', '.join(missing)}, which the round's record of "
            "work names there and the round did not move: the work root was moved aside, or "
            "lies on a volume that is not mounted, and a start made an empty one in its "
            "place. Nothing is removed, no entry is stopped and no session is run over a "
            "work root that is not the round's. The work root is put back where it was (the "
            "empty one a start made in its place is removed first), and the round is resumed"
        )
        raise BaselineError(msg, refused_because=ROOT_AWAY, roots="1", trials=str(len(missing)))


#: What a resume is refused for where the work root holds a place of the round's that is no
#: trial of its: not a stop of any entry, and nothing is named on the ledger.
STRAY = "stray_place"
#: How many names of what a stray place holds a refusal says, and how deep it looks for them.
STRAY_NAMES = 12
STRAY_DEPTH = 4


def _manifest(root: Path) -> dict[str, str]:
    """Every entry beneath ``root`` by its name from there: its kind, and a file's size and hash.

    Nothing is followed: a link is its target's text, a directory is a directory, a regular
    file its size and the SHA-256 of its bytes; anything else is named as what cannot be
    compared.

    Raises:
        OSError: an entry could not be read.
    """
    found: dict[str, str] = {}
    for directory, names, files in os.walk(root, followlinks=False, onerror=_raise):
        beneath = Path(directory).relative_to(root)
        for name in (*names, *files):
            path = Path(directory) / name
            mode = os.lstat(path).st_mode
            if stat.S_ISLNK(mode):
                found[str(beneath / name)] = f"link {os.readlink(path)}"
            elif stat.S_ISDIR(mode):
                found[str(beneath / name)] = "directory"
            elif stat.S_ISREG(mode):
                digest, size = hashlib.sha256(), 0
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
                with os.fdopen(fd, "rb") as file:
                    while chunk := file.read(1 << 20):
                        digest.update(chunk)
                        size += len(chunk)
                found[str(beneath / name)] = f"file {size} {digest.hexdigest()}"
            else:
                found[str(beneath / name)] = "neither a directory, a file nor a link"
    return found


def _raise(error: OSError) -> None:
    raise error


def _manifest_sha256(manifest: Mapping[str, str]) -> str:
    """One digest of a manifest: of its entries in the order of their names."""
    return hashlib.sha256(canonical_json(dict(sorted(manifest.items())))).hexdigest()


def _copy_began(ledger: Ledger, index: int, session: int) -> str | None:
    """The digest of the trial's manifest the ledger kept before its copy began; or none."""
    kept = [
        str(line.get("manifest_sha256"))
        for line in ledger.of(index)
        if line["kind"] == COPYING and line.get("session") == session
    ]
    return kept[-1] if kept else None


def _two_copies(place: Path, kept: Path, began: str | None, whole: bool) -> str | None:
    """Why a trial that lies in the work root and where the round keeps it is not one trial.

    A visible trial moved across filesystems is copied, and for a moment lies in both
    places by the round's own doing. Before the copy begins the ledger keeps the digest of
    the trial's manifest (``began``: every entry's kind, every file's size and hash). On a
    resume the two are held to it, by what they hold and never by their names alone:

    - the copy was said whole (``whole``): the kept copy must be the trial the manifest is
      of, and everything still in the work root an entry of it, unchanged. That is what a
      removal cut short left of the source;
    - it was not said whole: both must be the trial the manifest is of. The copy ended and
      the kill came before its line.

    ``None``: so it is, and what lies in the work root is the source of a copy that is
    whole. Anything else is said in words: a copy cut short (it holds less than the trial),
    a place made again after the move, a file changed since, a round that kept no manifest.
    Nothing is removed on any of them.
    """
    if began is None:
        return "the ledger kept no manifest of the trial before a copy of it began"
    try:
        there, here = _manifest(kept), _manifest(place)
    except OSError as exc:
        return f"what lies in one of the two cannot be read ({exc.strerror})"
    apart = sorted(
        name for name in {*there, *here} if there.get(name) != here.get(name) and name in here
    ) + sorted(name for name in there if name not in here)
    where = f"; the two differ at {', '.join(apart[:STRAY_NAMES])}" if apart else ""
    if whole:
        if _manifest_sha256(there) != began:
            return "what the round keeps is not the trial as it was when its copy began" + where
        if any(there.get(name) != what for name, what in here.items()):
            return (
                "the work root holds something that is no part of the trial that was copied" + where
            )
        return None
    if _manifest_sha256(here) != began:
        return "what lies in the work root is not the trial as it was when its copy began" + where
    if _manifest_sha256(there) != began:
        return (
            "what lies beneath the round's directory is not a whole copy of the trial (a "
            "copy a kill cut short, or something else)" + where
        )
    return None


def _found_in(place: Path) -> str:
    """What lies in ``place``, by name, as far as a refusal says it: for a person to look at."""
    found: list[str] = []
    for directory, names, files in os.walk(place, followlinks=False):
        beneath = Path(directory).relative_to(place)
        if len(beneath.parts) + 1 >= STRAY_DEPTH:
            names[:] = []
        found += [f"{beneath / name}/" for name in names]
        found += [str(beneath / name) for name in files]
    if not found:
        return "nothing"
    more = len(found) - STRAY_NAMES
    said = ", ".join(sorted(found)[:STRAY_NAMES])
    return said + (f", and {more} more" if more > 0 else "")


def _stray(place: Path, why: str, kept: Path | None = None) -> BaselineError:
    """The refusal of a resume for a place in the work root that is no trial of the round's."""
    msg = (
        f"the store's work root holds {place.name}, which is no trial of the round's as its "
        f"ledger knows them ({why}). It holds: {_found_in(place)}. "
    )
    if kept is not None:
        msg += (
            f"Where the round keeps that session's trial there lies: {_found_in(kept)}. It "
            "is not touched: a process the session left running may have made the place in "
            "the work root again after the trial was moved, or a kill may have cut short "
            "the trial's copy to another filesystem, and which of the two is the trial is "
            "not proved by the manifest the ledger kept. "
        )
    msg += (
        "The round removes nothing here and moves nothing over a trial it keeps. A person "
        "looks at what lies there and at whether a process of the session still runs, "
        "removes what is not the trial (the place in the work root made after the move; or, "
        "of a copy cut short, what it made beneath the round's directory), and the round is "
        "resumed"
    )
    return BaselineError(msg, refused_because=STRAY, place=place.name)


def _require_no_stray_place(
    store: Path, role: Role, round_id: str, ledger: Ledger, out: Path
) -> None:
    """Refuse a resume while the work root holds a place of the round's that is no trial of its.

    Every place the round makes in the work root is named for a session of an entry, and
    lies there from before the session's line until its trial is moved. So an entry there
    with the round's id in its name is one of three things: the trial of a session the
    ledger started, not yet moved; the empty place of the next session, left by a kill
    before its line (:func:`_clear_unstarted` clears it, or refuses what it holds); or
    something the round did not leave so. A process a session left running can make its
    place again by its full path after the trial was moved, and a person can put anything
    there. Such a place is never cleared away, never moved, and never taken for the trial:
    the kept trial would be the one removed for it. The one case where a trial lies in both
    places by the round's own doing is a visible trial's move across filesystems that a
    kill cut short, which what lies in the two tells apart (:func:`_move_again`).

    Raises:
        BaselineError: :data:`STRAY`, by the place's name and what it holds.
    """
    works = work_root(store, role)
    prefix = f"{BASELINE_DIR}-{round_id}-"
    try:
        names = sorted(name for name in os.listdir(works) if name.startswith(prefix))
    except FileNotFoundError:
        return
    started = set(_sessions_started(ledger))
    for name in names:
        place = works / name
        if place.is_symlink() or not place.is_dir():
            raise _stray(place, "it is no directory")
        index, _, session = name[len(prefix) :].partition("-")
        if not (index.isdigit() and session.isdigit()):
            raise _stray(place, "its name is no session of an entry")
        at = (int(index), int(session))
        if at not in started:
            if (at[0], at[1] - 1) in started or (at[1] == 1 and not ledger.sessions(at[0])):
                continue  # the next session's place: the entry's own settling judges it
            raise _stray(place, "the ledger started no such session, nor the one before it")
        copied = any(
            line["kind"] == COPIED and line.get("session") == at[1] for line in ledger.of(at[0])
        )
        if not copied and any(line.get("because") == "move" for line in ledger.stops(at[0])):
            # A move that failed for what took the trial's place: the entry's own settling
            # refuses for it, and leaves both as they are (:func:`_move_again`).
            continue
        for kept in _kept_places(store, role, round_id, out, name[len(prefix) :]):
            if not os.path.isdir(kept) or kept.is_symlink() or not any(os.scandir(kept)):
                continue
            # Both lie there. By the round's own doing only as the two copies of a move
            # across filesystems, which the manifest kept before the copy began proves.
            why = _two_copies(place, kept, _copy_began(ledger, *at), copied)
            if why is not None:
                raise _stray(
                    place, f"its session's trial lies where the round keeps it: {why}", kept
                )


def _taken(found: Sequence[tuple[str, str]]) -> int:
    """How many entries a withheld-file survey that was taken found; never one it could not read.

    The survey itself never raises for what it cannot open: it names it a problem among the
    others, which is right for a session's own check (it halts on anything it cannot be sure
    of). Read after the session, "could not be opened" is not something the session made
    known: a root without permission for a moment would stop a clean trial for good as an
    exposure. So what was found is counted apart from what could not be surveyed. A real
    finding stands whatever else could not be read; with none, a survey that could not read
    everything was not taken.

    Raises:
        RootUnsurveyed: nothing was found, and something could not be surveyed.
    """
    real = [what for _, what in found if not what.startswith(UNSURVEYED)]
    if found and not real:
        msg = "a root withheld from the session, or an entry beneath one, cannot be surveyed"
        raise RootUnsurveyed(msg)
    return len(real)


#: What a round is refused for where the withheld-file survey of a session a kill left could
#: not be taken. Not a stop of the entry, and no exposure: no line is written, and the next
#: start takes the survey again.
NOT_SURVEYED = "left_survey_not_taken"


def _survey_not_taken(index: int, exc: BaseException) -> BaselineError:
    """The refusal of a start where a killed session's withheld-file survey cannot be taken.

    "Could not be taken" is not "found something": nothing is known of the session by it, so
    nothing is named on the ledger and nothing is kept. The round goes no further now, and
    nothing is counted; a person makes what could not be read readable, removes nothing, and
    resumes, and the survey is taken then.
    """
    msg = (
        "the withheld-file survey for a session a kill or an error left could not be taken "
        f"({type(exc).__name__}): the run's record or a root the session was withheld cannot "
        "be read now. That is no finding about the session, and nothing is recorded of it; the "
        "round goes no further until the survey can be taken. Nothing is removed: what cannot "
        "be read is made readable, the round is resumed, and the survey is taken then"
    )
    away = exc.filename if isinstance(exc, RootUnsurveyed) else None
    if isinstance(away, str):
        msg += f". The root that is away: {away}. " + ROOT_AWAY_WORDS[0].upper()
        msg += ROOT_AWAY_WORDS[1:]
    return BaselineError(
        msg, entry=str(index), refused_because=NOT_SURVEYED, error=type(exc).__name__
    )


def _kept_survey(ledger: Ledger, index: int, session: int | None) -> int | None:
    """How many entries the survey kept for the entry's killed session found; ``None``: none kept.

    Only a survey that was taken is kept, as a count. A line that holds no count (written
    where one that could not be taken was once kept) is passed over, and the survey taken again.
    """
    kept = [
        line.get("found")
        for line in ledger.of(index)
        if line["kind"] == SURVEYED and line.get("session") == session
    ]
    counts = [found for found in kept if isinstance(found, int)]
    return counts[-1] if counts else None


def _survey_found_something(ledger: Ledger, index: int, session: int) -> bool:
    """Whether any survey kept for the entry's session found something, whenever it was taken."""
    return any(
        line["kind"] == SURVEYED
        and line.get("session") == session
        and isinstance(found := line.get("found"), int)
        and found > 0
        for line in ledger.of(index)
    )


def _record_says_halted(harness: Path) -> bool:
    """Whether the raw arm's record in ``harness`` says its session halted, or cannot say no.

    A record that cannot be read says nothing here: the session's hook log is read besides.
    """
    try:
        record = read_record(harness)
    except (OSError, PerRoleError, ValueError):
        return False
    return record.get(WITHHELD_HALT, False) is not False


def _left_halted(
    trial: Planned,
    held: _Round,
    work: Path,
    *,
    surveyed: bool,
    session: int | None = None,
    whole: bool = False,
) -> bool | None:
    """Whether a session that left no record halted on the withheld-file check, or may have.

    Its hook log says where one of its own checks found something
    (:func:`.arms.raw.withheld_halt`). A session that ended by itself is also given the check
    once more after its stop, which is what sees a second name made after its last hook; one a
    kill or an error left was not. With ``surveyed`` the survey is therefore taken here, over
    the roots the session was installed with (the run's held-out roots with its own place taken
    out, and the round's directory), as its sentinel's check takes it: a file with a second
    name, an entry that is no regular file or directory, anything that cannot be checked. What
    it finds is read as the halt. It sees what still stands, not what was replaced or removed:
    the sentinel's own record of the files as they were is gone with the session.

    For a session a kill left (``session``), the survey the round's first start after the kill
    took and kept is the one read (:func:`_survey_what_a_kill_left`): what a person removed
    since does not make it clean.

    ``whole``: a clean survey is to stand as proof for the entry's once more (an error's),
    so it is taken only over held-out roots that are all there (:func:`_surveyed`).

    ``None``: the session's own files cannot say (a hook log that cannot be read).

    Raises:
        BaselineError: the survey could not be taken (:data:`NOT_SURVEYED`): a root, or an
            entry beneath one, that cannot be opened, listed or checked is no finding, and is
            not read as the halt (:func:`_taken`); nor, with ``whole``, is a root that is
            not there.
    """
    said = withheld_halt(work / "session" / "state")
    if said is not False or not surveyed:
        return said
    kept = _kept_survey(held.ledger, trial.index, session)
    if kept is not None:
        return bool(kept)
    try:
        found = _surveyed(
            trial.config.held_out, work, held.withheld_out, whole=whole, roots=held.roots
        )
    except (OSError, RawArmError, RecursionError) as exc:
        # Not a finding, and not a clean survey either: the start is refused, nothing named.
        raise _survey_not_taken(trial.index, exc) from None
    return bool(found)


def _owed_survey_found(trial: Planned, held: _Round) -> None:
    """Name the halt where the survey an error's entry was owed has since found something.

    The survey could not be taken when the error came, and the round's start took it
    (:func:`_survey_what_a_kill_left`). Clean, the error stands and nothing is done here: the
    entry is refused as stopped, and may be run once more. Found something: the session may
    have made it, so the entry is stopped as every possible exposure is, and never run once
    more. The count is kept before the stop is named, so a start that ended between the two
    still refuses the once more (:func:`rerun_link`).

    Raises:
        BaselineError: the survey found something (:data:`WITHHELD_HALT`).
    """
    index, ledger = trial.index, held.ledger
    session = ledger.sessions(index)
    if not _survey_owed(ledger, index, session) or not _kept_survey(ledger, index, session):
        return
    if all(line.get("because") != WITHHELD_HALT for line in ledger.stops(index)):
        ledger.add(
            {
                "kind": "stopped",
                "index": index,
                "session": session,
                "because": WITHHELD_HALT,
                "surveyed": "after_its_error",
            }
        )
    raise _halted_on_the_withheld_check(index)


def _arm_recorded(harness: Path) -> bool | None:
    """Whether the raw arm's own record lies in ``harness``: its session ended and was cleared.

    The round's own record of a session that left none (:func:`_write_what_showed`) is not
    the arm's. ``None``: a record is there and cannot be read, so whose it is cannot be told.
    """
    if not os.path.lexists(harness / "raw.json"):
        return False
    try:
        return read_record(harness).get("written_by") != "round"
    except BaselineError:
        return None


def _ended_by_itself(ledger: Ledger, index: int, session: int, place: Path) -> bool:
    """Whether the entry's session ended and left its record, whatever lies in its place now.

    Read from the ledger and the trial's own score, never from the record's being there: a
    person may have removed it since. A stop that says the session's record was read
    (:data:`READ`), or a score written where the session ran.
    """
    read = any(
        line.get("session") == session and line.get(READ) == READ_RECORD
        for line in ledger.stops(index)
    )
    return read or os.path.lexists(place / HARNESS / SCORE)


def _clear_what_a_stop_left(
    ledger: Ledger,
    index: int,
    place: Path,
    canaries: tuple[str, ...],
    credential: Credential | None,
    living: Callable[[], str | None],
) -> None:
    """Clear, once, a session that left no record of the arm's and whose entry stands stopped.

    A session a kill left is cleared where its entry is settled (:func:`_killed`). An entry
    stopped first is never settled: a start that raised early, before it came to the entry,
    names a stop for the session a kill left (the canary its stream showed, a halt, the error
    itself), and every later start is refused at that stop or before it. So the place kept
    the credential's files, the sentinel's record of the protected paths and the streams as
    the session wrote them, for as long as a person kept the trial. It is cleared here as a
    killed session's is (:func:`.arms.raw.clean_left_session`), wherever such a stop is named
    and at each later start until it is done. Its streams are removed where the credential in
    hand is not the one the session was given, or none is in hand: it could not be scrubbed
    from them; what they showed of a canary is marked first. A clearing that fails is said on
    the ledger and tried again at the next start; it never costs the stop its refusal. A
    session that left its process facts and is not known to have ended (``living``) is not
    cleared yet, as a killed one is not: its next hook would take a new record of the
    protected paths once the old one was removed.

    A session that ended by itself was cleared by its arm, and is left alone whatever stop it
    stands under and whatever a person has removed since (:func:`_ended_by_itself`): its
    streams are a finished session's, never removed here. A record that is there and cannot
    be read leaves the place uncleared too, and the ledger says so, once.

    What the clearing's own scan shows is acted on: where the mark it left says a held-out
    canary showed and the entry does not stand stopped for one, the canary's stop is named,
    before the streams are removed. Its mark in the register is made where the entry is next
    come to (:func:`_marked_again`).
    """
    last = ledger.last(index, skipping=STANDING)
    if last is None or last["kind"] != "started" or not ledger.stops(index):
        return
    session = int(last["session"])
    if _ended_by_itself(ledger, index, session, place):
        # Its session ended and the arm cleared it. A record that has gone since is a trial
        # not kept, never a session left uncleared.
        return
    said = [
        line.get("cleared")
        for line in ledger.of(index)
        if line["kind"] == LEFT_CLEARED and line.get("session") == session
    ]
    if True in said:
        return
    work = place / PLACE
    if not os.path.lexists(work / "session"):
        return
    line: dict[str, Any] = {"kind": LEFT_CLEARED, "index": index, "session": session}
    recorded = _arm_recorded(place / HARNESS)
    if recorded is None and "record_unread" not in said:
        ledger.add({**line, "cleared": "record_unread"})
    if recorded is not False:
        return
    same = credential is not None and last.get("credential") == fingerprint(credential)
    failed: str | None = None
    if os.path.lexists(work / "session" / "process.json") and living() is not None:
        failed = "session_lives"
    else:
        try:
            clean_left_session(work, "" if credential is None else credential.secret, canaries)
        except PerRoleError as exc:
            failed = type(exc).__name__
    if failed is not None:
        if failed not in said:
            ledger.add({**line, "cleared": failed})
        return
    if read_shown(work / "session")[0] and all(
        stop.get("because") != "held_out_seen" for stop in ledger.stops(index)
    ):
        # The scan just made read a canary: the entry is stopped for it, not for whatever it
        # stood under, before the stream that showed it is removed.
        ledger.add(
            {"kind": "stopped", "index": index, "session": session, "because": "held_out_seen"}
        )
    if not same:
        for name in ("stdout.jsonl", "stderr.txt"):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(work / "session" / name)
    ledger.add({**line, "cleared": True, "streams_removed": not same})


def _clear_under_an_error(trial: Planned, held: _Round) -> None:
    """Clear the session an error left, once its entry's stop is named; never raises.

    With the credential the start had in hand for the entry, where its setup came that far.
    """
    try:
        place = held.place(trial.index, held.ledger.sessions(trial.index))
        canaries = tuple(trial.config.held_out_canaries)
        _clear_what_a_stop_left(
            held.ledger,
            trial.index,
            place,
            canaries,
            held.credential,
            lambda: living_session(held.store, held.role),
        )
    except Exception:  # noqa: BLE001, S110 - the entry's refusal is what the start says
        pass


def _stands_for_a_canary(ledger: Ledger, index: int) -> bool:
    """Whether the entry stands stopped for a held-out canary its session showed."""
    return any(line.get("because") == "held_out_seen" for line in ledger.stops(index))


def _named_for_its_mark(trial: Planned, held: _Round) -> None:
    """Name the canary's stop where the mark a clearing left says the session showed one.

    A clearing scans the stream before it scrubs or removes it and marks what it showed in
    the session's own directory. The mark outlives the stream, so an entry that stands under
    another stop with such a mark beside it (the stop's line could not be written, or the
    clearing was made by code that named none) is stopped for the canary here, where the
    entry is come to, before its refusal.
    """
    index, ledger = trial.index, held.ledger
    if _stands_for_a_canary(ledger, index):
        return
    session = ledger.sessions(index)
    sdir = held.place(index, session) / PLACE / "session"
    if os.path.lexists(sdir) and read_shown(sdir)[0]:
        _name_the_canary(trial, held, session)


def _clear_what_stops_left(
    store: Path, role: Role, round_id: str, ledger: Ledger, runs: RunSet
) -> None:
    """At a round's start: clear each session a stop left uncleared, with no credential in hand.

    Before the store is judged, which refuses the round for a version an entry's canary
    marked: no later start comes as far as such an entry. A run whose record cannot be read
    is passed over, which the ledger says once, and its entry cleared at a later start.
    """
    for index in sorted({int(line["index"]) for line in ledger.lines if "index" in line}):
        if not ledger.stops(index):
            continue
        try:
            config = load_run_config(Path(runs.trials[index].run_dir) / "run.json")
        except (OSError, IndexError, PerRoleError, RunConfigError):
            _say_passed_over(ledger, index)
            continue
        place = _session_place(store, role, round_id, index, ledger.sessions(index))
        with contextlib.suppress(OSError):
            _clear_what_a_stop_left(
                ledger,
                index,
                place,
                tuple(config.held_out_canaries),
                None,
                lambda: living_session(store, role),
            )


def _say_passed_over(ledger: Ledger, index: int) -> None:
    """Say on the ledger, once, that an entry's clearing was passed over: its run is unread."""
    last = ledger.last(index, skipping=STANDING)
    if last is None or last["kind"] != "started":
        return
    session = int(last["session"])
    said = [
        line.get("cleared")
        for line in ledger.of(index)
        if line["kind"] == LEFT_CLEARED and line.get("session") == session
    ]
    if True in said or "run_unread" in said:
        return
    with contextlib.suppress(OSError):
        ledger.add(
            {"kind": LEFT_CLEARED, "index": index, "session": session, "cleared": "run_unread"}
        )


def _score_written(held: _Round, index: int) -> bool:
    """Whether the entry's last session left its score, whole, where it ran.

    A fact of the trial's files, not of when the error came: the score file in the session's
    harness directory in the work root, read as the round reads it. A file that is not there,
    or does not read as a score (a write cut short), is no score.
    """
    harness = held.place(index, held.ledger.sessions(index)) / HARNESS
    try:
        found = json.loads(read_beneath(harness, (SCORE,), limit=MAX_SESSION_FILE_BYTES))
    except (OSError, FileRefused, ValueError):
        return False
    return isinstance(found, dict)


def own_places(store: Path, role: Role, round_id: str) -> frozenset[Path]:
    """What the round ``round_id`` left in the role's work root and role root itself.

    Its trials' places in the work root, by the round's id in their names, and every record of
    work in the role's root that names one of them. The round settles them itself
    (:func:`_one_trial`); every other entry there still refuses it as work left.
    """
    works, root = work_root(store, role), role_root(store, role)
    prefix = f"{BASELINE_DIR}-{round_id}-"
    found: set[Path] = set()
    with contextlib.suppress(FileNotFoundError):
        found |= {works / name for name in os.listdir(works) if name.startswith(prefix)}
    with contextlib.suppress(FileNotFoundError):
        for name in os.listdir(root):
            if not (name.startswith(f"{BASELINE_DIR}-") and name.endswith(WORKING)):
                continue
            try:
                named = json.loads(read_beneath(root, (name,), limit=4096)).get("work")
            except (OSError, FileRefused, ValueError, AttributeError):
                continue
            if (
                isinstance(named, str)
                and Path(named).parent == works
                and Path(named).name.startswith(prefix)
            ):
                found.add(root / name)
    return frozenset(found)


#: The lines a step passes over when it asks where an entry stands: a never-started place
#: cleared away is no step of the entry's.
PASSING = frozenset(
    {
        "cleared",
        "signalled",
        STOP_CLEARED,
        COPIED,
        COPYING,
        SURVEYED,
        LEFT_CLEARED,
        UNREAD,
        RELEASED,
        LEFT_READ,
    }
)
#: And, where the entry is settled or goes on: a stop its round's resume settles besides. The
#: step it came in is the line before it, and no entry under any other stop gets that far.
STANDING = PASSING | {"stopped"}


def _how_it_goes_on(
    ledger: Ledger, index: int, round_id: str, now: datetime, *, word: bool
) -> str | None:
    """How the entry's next session may start, as the ledger leaves it; or the round stays put.

    ``None`` for a fresh start; ``waited`` or ``operator`` past a usage limit (the core's rule,
    the person's word used once). Asked once the entry's last session is settled.

    Raises:
        RoundWaits: the entry stands at a usage limit the core would still wait for.
    """
    last = ledger.last(index, skipping=STANDING)
    if last is None or last["kind"] != "limit":
        return None
    if _waiting_for_limit(last, now, word=False) is None:
        return "waited"
    waiting = _waiting_for_limit(last, now, word=word)
    if waiting is None:
        return "operator"
    raise RoundWaits("waiting_for_limit", round_id, waiting)


def _trial_files(
    planned: Planned, session: int, out: Path, protected_root: Path
) -> tuple[Path, Path, Path]:
    """Where a recorded session of ``planned`` lies once moved: its directory, harness, stream."""
    name = f"{planned.index:04d}-{session}"
    directory = protected_root / name if planned.tier in PROTECTED_TIERS else out / WORK / name
    return directory, directory / HARNESS, directory / PLACE / "session" / "stdout.jsonl"


def read_record(harness: Path) -> dict[str, Any]:
    """The raw arm's record a finished session left in its harness directory.

    Read as every file of a finished trial is read: no link followed, under the session file
    bound.

    Raises:
        BaselineError: it cannot be read whole (``record_unread``), naming no path.
    """
    try:
        fd = open_beneath(harness, ("raw.json",))
        try:
            data = read_bounded(fd, MAX_SESSION_FILE_BYTES)
        finally:
            os.close(fd)
        record = json.loads(data)
    except (OSError, FileRefused, ValueError) as exc:
        msg = "a finished session's record cannot be read whole"
        raise BaselineError(
            msg, refused_because="record_unread", error=type(exc).__name__
        ) from None
    if not isinstance(record, dict):
        msg = "a finished session's record is not a record"
        raise BaselineError(msg, refused_because="record_unread")
    return record


def _first_pins(
    ledger: Ledger, planned: list[Planned], out: Path, protected_root: Path
) -> dict[str, Any] | None:
    """The pin set the round's first recorded trial ran under, from its own record; or ``None``."""
    first = next(iter(ledger.recorded()), None)
    if first is None:
        return None
    by_index = {trial.index: trial for trial in planned}
    _, harness, _ = _trial_files(
        by_index[int(first["index"])], int(first["session"]), out, protected_root
    )
    return pin_set(read_record(harness)["pins"])


def read_lines(path: Path) -> list[TrialRecord | ExcludedTrial]:
    """The trial records a round wrote at ``path``, in order; none if it wrote none there."""
    if not path.exists():
        return []
    lines: list[TrialRecord | ExcludedTrial] = []
    for text in path.read_text(encoding="utf-8").splitlines():
        raw = json.loads(text)
        model = ExcludedTrial if "reason" in raw and "outcome" not in raw else TrialRecord
        lines.append(model.model_validate_json(text))
    return lines


def tallied(
    recorded: Sequence[tuple[Planned, Mapping[str, Any], TrialRecord | ExcludedTrial]],
    counted: tuple[SourceTier, ...],
) -> dict[SourceTier, _Tally]:
    """Each tier's counts from its recorded trials' records and lines: summed here alone."""
    tallies = {tier: _Tally() for tier in counted}
    for trial, record, line in recorded:
        tally = tallies[trial.tier]
        tally.trials += 1
        tally.cap += trial.cap
        tally.spent += int(record.get("tokens", 0))
        # Cut tokens the session's count leaves out: the spend is a lower bound by them.
        tally.spent_not_in_binary_totals += int(record.get("tokens_not_in_binary_totals") or 0)
        tally.dropped = summed((tally.dropped, line.dropped))
        if isinstance(line, ExcludedTrial):
            tally.excluded += 1
        elif line.outcome == "pass":
            tally.passed += 1
        elif line.outcome == "fail":
            tally.failed += 1
        elif line.outcome == "flaky":
            tally.flaky += 1
        else:
            tally.unscored += 1
    return tallies


def _tallies(
    ledger: Ledger,
    planned: list[Planned],
    counted: tuple[SourceTier, ...],
    out: Path,
    protected_root: Path,
) -> dict[SourceTier, _Tally]:
    """Each tier's counts, from the records the round wrote and its sessions' own records.

    Read from the files, never from what this process holds, so a round started again counts
    the trials its earlier starts recorded. The lines of each place are in the order the
    ledger recorded its entries.
    """
    by_index = {trial.index: trial for trial in planned}
    written = {
        False: iter(read_lines(out / TRIALS)),
        True: iter(read_lines(protected_root / TRIALS)),
    }
    recorded: list[tuple[Planned, Mapping[str, Any], TrialRecord | ExcludedTrial]] = []
    for line in ledger.recorded():
        trial = by_index[int(line["index"])]
        _, harness, _ = _trial_files(trial, int(line["session"]), out, protected_root)
        trial_line = next(written[trial.tier in PROTECTED_TIERS], None)
        if trial_line is None:
            msg = "the round's ledger records a trial its records do not hold; a person must look"
            raise BaselineError(msg, refused_because="records_short", entry=str(trial.index))
        recorded.append((trial, read_record(harness), trial_line))
    return tallied(recorded, counted)


def _coverage(
    source: TierSet | ExternalSetRecord, planned: list[Planned], tier: SourceTier, flagged: int
) -> dict[str, Any]:
    """How many of ``tier``'s tasks the round ran, of how many, and whether that is all of them.

    Of a version's held-out tier, the ``flagged`` tasks its check flagged are in neither count:
    the plan ran none of them, and no figure counts them.
    """
    if isinstance(source, ExternalSetRecord):
        of = source.tasks
    else:
        of = getattr(source, tier).count - (flagged if tier == "held_out" else 0)
    covered = len({trial.task.id for trial in planned if trial.tier == tier})
    return {"covered": covered, "of": of, "whole": covered == of}


def trial_line(
    trial: Planned,
    role: Role,
    record: Mapping[str, Any],
    stream: Path,
    prices: DatedSheet,
    scored: Mapping[str, Any] | None,
    *,
    unscored: bool,
    dropped: Dropped,
) -> TrialRecord | ExcludedTrial:
    """The record of a raw trial from its session's own record, stream and score.

    ``dropped``: what the entry's sessions before it spent (:func:`dropped_sessions`), stated
    beside the trial's own cost.
    """
    made = raw_trial(
        suite=f"{role}_{trial.tier}",
        task=trial.task,
        trial=trial.entry.trial,
        record=record,
        stream=stream,
        prices=prices,
        score=scored,
        unscored=unscored,
    )
    return made.model_copy(update={"dropped": dropped})


#: The ledger's lines that close a session run again, each with what it spent.
_RUN_AGAIN = frozenset({"limit", "credential", "machine"})


def dropped_sessions(lines: Sequence[Mapping[str, Any]]) -> Dropped:
    """What an entry's sessions that were dropped and run again spent, from its ledger lines.

    A session the usage limit, a refused credential or the machine ended is on a line with its
    tokens; one that was killed left no figure, and where the ledger says no session ran in its
    place nothing was dropped.
    """
    spent: list[object] = []
    for line in lines:
        if line["kind"] in _RUN_AGAIN:
            spent.append(line.get("tokens"))
        elif line["kind"] == "killed" and line.get(READ) != NO_SESSION:
            spent.append(None)
    return dropped_of(spent)


@dataclass
class _Round:
    """A round as one trial's steps need it: where it lies, what it writes with, what it holds."""

    store: Path
    role: Role
    out: Path
    withheld_out: str
    round_id: str
    protected_root: Path
    ledger: Ledger
    score: Scorer
    prices: DatedSheet
    sleep: Callable[[float], None]
    development: bool
    now: Callable[[], datetime]
    by_index: dict[int, Planned]
    #: The pin set of the round's first recorded trial; ``None`` until one is recorded.
    pins: dict[str, Any] | None
    #: Where the store's roots stood before this start made anything (:class:`_Roots`).
    roots: _Roots
    #: The credential the start has in hand for the entry it is at; ``None`` until its setup
    #: gave one. What a session an error left is cleared with (:func:`_clear_under_an_error`).
    credential: Credential | None = None
    #: The entry and session whose arm raised in this start; ``None`` until one does. An
    #: error over a stream that cannot be read is kept as the arm's by it
    #: (:func:`_showed_under_an_error`).
    arm_raised: tuple[int, int] | None = None

    def place(self, index: int, session: int) -> Path:
        """Where a session of the entry is made: its trial's directory in the work root."""
        return _session_place(self.store, self.role, self.round_id, index, session)

    def working(self, index: int, session: int) -> Path:
        """The record in the role's root that names that place while it lies there."""
        name = f"{BASELINE_DIR}-{index:04d}-{session}{WORKING}"
        return role_root(self.store, self.role) / name

    def kept(self, trial: Planned, session: int) -> Path:
        """Where the session's directory lies once moved out: a finished trial's place."""
        return _trial_files(trial, session, self.out, self.protected_root)[0]

    def protected_root_of(self, trial: Planned) -> Path | None:
        return self.protected_root if trial.tier in PROTECTED_TIERS else None


#: What a trial's steps give back: its session's record and number once the trial is recorded,
#: a wait, or ``again`` where the machine's first end is given its one more go.
Ended = tuple[dict[str, Any], int] | RoundWaits


def _one_trial(trial: Planned, held: _Round, setup_for: SetupFor, arm: Arm, *, word: bool) -> Ended:
    """One harness trial's raw trial, until it is recorded or the round waits.

    Each session is named by its number among the entry's (``<index>-<n>``) and is started only
    through the one door there is (:func:`session_of`). What follows each is
    :func:`next_step`'s: a wait, the one more go after the run's own first infrastructure
    delay, or the record of the trial. Before any session, the entry's last session is settled
    from the round's own files (:func:`_settled`): a session a kill left is read and named,
    and whether the entry is run again is the door's to say.
    """
    index, ledger = trial.index, held.ledger
    # Before any record of work: a setup refused here (no credential, another binary) leaves
    # nothing behind for the next round to refuse.
    held.credential = None
    setup = setup_for(trial.config, held.role)
    held.credential = setup.credential
    try:
        built = measure(setup.binary)
    except InvocationError as exc:
        raise BaselineError(str(exc), entry=str(index), refused_because="binary") from None
    if built != trial.config.binary:
        msg = "the binary here is not the build the harness run executed"
        raise BaselineError(msg, entry=str(index), refused_because="binary")
    if not isinstance(setup.os_layer, Present):
        # Before the session, never only after it (``differences``): every raw session is
        # withheld a root whole (the work root around its trial's place, and the run roots), and
        # with the hooks alone a path a command builds as it runs reaches it. The installer
        # refuses such a session too; here the round stops before it makes any place.
        msg = (
            "the OS layer is absent here, and every raw session is withheld a root whole (its "
            "trial's place in the work root, the run roots), which the hooks alone do not hold; "
            "no raw session runs without the layer"
        )
        raise BaselineError(msg, entry=str(index), refused_because="os_layer_absent")
    _require_the_round_s_checkout(ledger, setup, index)
    # A stop of the trial's move, or on an error once its score was written
    # (:data:`SETTLED_STOPS`), is settled below from the round's own files, as a move a kill cut
    # short is: no session is run for it. Any other stop the entry stands under, whichever was
    # named first, refuses the entry in this round for good.
    barred = next(
        (
            why
            for line in ledger.stops(index)
            if (why := str(line.get("because"))) not in SETTLED_STOPS
        ),
        None,
    )
    if barred is not None:
        # An error whose session's survey could not be taken, and has been since: what it
        # found is the halt, named here once and refused for at every later start.
        _owed_survey_found(trial, held)
        # A canary a clearing's scan read and marked beside the session, whatever stop the
        # entry stands under: it is stopped for the canary before it is refused.
        _named_for_its_mark(trial, held)
        # A pair's or pins' stop whose move did not end (it failed, or a kill came first): the
        # move is made again, and the check after it, since the entry's once more waits for
        # both. A move that still fails is this start's refusal, under its own name.
        _moved_for_its_once_more(trial, held)
        # Either line of a halted session that showed a canary: a kill between the two leaves
        # the first alone, and the mark is owed all the same.
        if any(
            line.get("because") in (WITHHELD_HALT, "held_out_seen") for line in ledger.stops(index)
        ):
            _marked_again(trial, held)
        gone = not os.path.lexists(held.place(index, ledger.sessions(index)))
        stopped_entry_refusal(index, barred, _once_more_words(ledger, index, gone=gone))
    _require_before_started(trial, setup, held)
    with _work_root_held(held.store, held.role):
        settled = _settled(trial, held, setup)
    if settled is not None and settled != "again":
        return settled
    if settled is None:
        last = ledger.last(index, skipping=STANDING)
        if last is not None and last["kind"] == "machine":
            # Stopped between the session the machine ended and its one more go: its delay again.
            held.sleep(float(last["delay_s"]))
    try:
        how = _how_it_goes_on(ledger, index, held.round_id, held.now(), word=word)
    except RoundWaits as waits:
        return waits
    while True:
        ended = session_of(trial, held, setup, arm, how)
        how = None
        if ended == "again":
            continue
        return ended


def session_of(
    trial: Planned, held: _Round, setup: RawSetup, arm: Arm, how: str | None
) -> Ended | Literal["again"]:
    """Start a session of the entry: the one door every session of a round's entry goes through.

    A fresh entry's first session, the session a round runs again after a kill, a stop signal,
    a wait or the machine's end, and the one session of a once more (by ``--rerun-of``, with
    ``--replaces`` or without): each is started here and nowhere else, and the raw arm is
    called from nowhere else. A start is allowed on one of two grounds, read from a ledger and
    from nothing a person can take away by removing a file of a trial:

    - **the entry has had no session at all**: this round's ledger holds no ``started`` line
      of it, and the round is no once more of another round's entry; or
    - **the session before it is proved to have shown nothing** (:func:`nothing_shown`): of
      this round's own ledger for a session it runs again, of the earlier round's ledger for
      a once more, asked again here however long ago the link was made.

    Anything else refuses the start under the name of what is missing, before the session's
    line is written and before any place is made.

    The session's line is written first, then its place's harness directory and its cap; the
    arm is given the round's own word to write once its process is spawned and still held
    (:data:`RELEASED`), so the ledger itself says whether a session ever left its hold. A
    line that cannot be written stops the start, and the held process with it.

    ``how``: how the session goes on past a usage limit (:func:`_how_it_goes_on`).

    Raises:
        BaselineError: no proof (as :func:`nothing_shown`), a ledger line that could not be
            written (:data:`NOT_WRITTEN`), or whatever the steps after the session refuse for.
    """
    index, ledger = trial.index, held.ledger
    session = ledger.sessions(index) + 1
    _proved_before(trial, held, session)
    name = f"{index:04d}-{session}"
    # Made in the work root, which every run on the store withholds, whatever the trial's
    # tier: its session is given its own place out of the run's held-out roots and nothing
    # else there, and the round's own directory is withheld from it besides. Two
    # directories, never one: the session's place, where it may leave anything, and the
    # harness's, beside it, where the copied answer, the record and the score are written.
    # The work root is held until the trial is out (:func:`trial_place`).
    with trial_place(held.store, held.role, held.round_id, name) as (trial_dir, working):
        started: dict[str, Any] = {"kind": "started", "index": index, "session": session}
        if how is not None:
            started["limit_reset"] = how
        # The checkout this session runs from, and the credential it is given, by its
        # fingerprint: a later start is held to the first, and a session a kill left is
        # cleared knowing whether the credential it held is the one in hand.
        started["harness"] = _checkout(setup)
        started["credential"] = fingerprint(setup.credential)
        # Which directory the work root is, by the filesystem's own word: a later start
        # tells the one this trial was made in from one made again in its place.
        started[WORK_ROOT] = _which_directory(trial_dir.parent)
        ledger.add(started)

        def released(
            pid: int | None = None, started: str | None = None, session_id: str | None = None
        ) -> None:
            # Before the process facts and before the session runs: no session without it. The
            # held process's facts go with it, in the round's own directory, out of the
            # session's place: a resume signals a left session by these alone.
            line: dict[str, Any] = {"kind": RELEASED, "index": index, "session": session}
            if pid is not None and started is not None and session_id is not None:
                line.update({"pid": pid, "started": started, "session_id": session_id})
            ledger.add(line)

        given = replace(
            setup,
            held_out_carved=str(trial_dir / PLACE),
            held_out_also=(held.withheld_out,),
            # The harness run's own review root, whole: where its reviews left the brief and
            # the answer, refused to the raw session wherever its run lies.
            withheld_reads=(*setup.withheld_reads, str(trial.review_root)),
            before_release=released,
        )
        work, harness = trial_dir / PLACE, trial_dir / HARNESS
        harness.mkdir(mode=0o700)
        # The cap the session runs under, the step of the rule that gave it and its inputs:
        # with the trial, where its records lie.
        write_new(harness / CAP, canonical_json(trial.cap_rule.recorded()))
        try:
            record = arm(trial.task, given, work, cap=trial.cap, harness=harness)
        except Stopped as stop:
            _signalled(trial, held, setup, session, trial_dir, stop)
            raise
        except Exception:
            held.arm_raised = (index, session)
            raise
        return _after_session(trial, held, session, record, trial_dir, working, halted_at=None)


def _proved_before(trial: Planned, held: _Round, session: int) -> None:
    """The door's one question: may the entry's session ``session`` start.

    The session before it, by this round's ledger; and in a once more, at every session, the
    earlier round's session by that round's ledger (:func:`_linked_proof`).

    Raises:
        BaselineError: the session before it is not proved to have shown nothing.
    """
    index, ledger = trial.index, held.ledger
    if session > 1:
        # A session of this round's own: the one before it, by this round's ledger. The check
        # after its trial's move is made again first where it kept nothing then.
        refused = _check_again(trial, held, session - 1)
        kept = held.kept(trial, session - 1) / HARNESS
        try:
            nothing_shown(ledger, index, session - 1, kept, False, own=True)
        except BaselineError as unproved:
            if refused is not None and unproved.context.get("refused_because") == NOT_SURVEYED:
                # Every root is in place and this start made the check: it is the store
                # that does not read clean, and the words must not send a person to look
                # for a root that is away.
                why = str(refused.context.get("refused_because"))
                unproved.context["check"] = why
                unproved.args = (
                    f"{unproved.args[0]}. This start made the check again with every held-out "
                    f"root in place, and it refused ({why}): {refused.args[0]}",
                )
            raise
    # A once more's earlier round is asked at every session of it, not at its first alone: a
    # first session killed before it left its hold never ran, and the one after it follows the
    # earlier round's session, whose proof must still stand in that round's ledger now.
    link = ledger.lines[0].get("rerun_of")
    if link is None:
        # By the ledger, the entry has had no session at all, or only this round's own.
        return
    earlier_out = Path(str(link["out"]))
    _linked_proof(
        held.store,
        held.role,
        earlier_out,
        Ledger.read(earlier_out),
        int(link["entry"]),
        int(link["session"]),
        trial.tier,
    )


def _once_more_words(ledger: Ledger, index: int, *, gone: bool = False) -> str | None:
    """What a stopped entry's refusal says of its once more, where the usual words are not true.

    ``None`` for the usual words. An error whose session left nothing that can be read any
    more is never run once more; one whose survey is still owed, or a pair's or pins' stop
    whose check after the move is not kept, is run once more only once this round's resume
    has made it. ``gone``: the trial's place no longer lies in the store's work root, so a
    survey still owed around it can never be taken.
    """
    session = ledger.sessions(index)
    stops = [line for line in ledger.stops(index) if line.get("session") == session]
    whys = {str(line.get("because")) for line in ledger.stops(index)}
    if whys & (EXPOSURE_STOPS | {NOT_KEPT}):
        return "and it is never run once more"
    for line in stops:
        if line.get("because") != "error":
            continue
        if line.get(READ) not in SHOWED_NOTHING:
            return (
                "and it is never run once more: what its session left was not read, or can no "
                "longer be read, so nothing proves that it showed nothing, and the cell has no "
                "verdict for this trial"
            )
        if line.get(SURVEY_OWED) != NOT_TAKEN or _checked_clean(ledger, index, session):
            continue
        if gone:
            return (
                "and it is never run once more: the withheld-file survey its session is owed "
                "was never taken, and can no longer be, since the trial's place is gone from "
                "the store's work root; nothing proves that its session left nothing beneath a "
                "held-out root, and the cell has no verdict for this trial"
            )
        return (
            "and it is run once more, as a new round of its one entry, only once a resume "
            "of this round has taken the withheld-file survey its session is owed, with "
            "every held-out root in place and nothing removed"
        )
    surveyed = any(line.get(SURVEY_OWED) == CLEAN for line in stops)
    if whys & {"pair", "pins"} and not (surveyed or _checked_clean(ledger, index, session)):
        return (
            "and it is run once more, as a new round of its one entry, only once a resume of "
            "this round has moved its trial and kept the check after the move, with every "
            "held-out root in place and nothing removed"
        )
    return None


def _signalled(
    trial: Planned, held: _Round, setup: RawSetup, session: int, trial_dir: Path, stop: Stopped
) -> None:
    """Clear a session a stop signal ended of its credential, and name the stop on the ledger.

    The arm has ended the session and removed its own credential on its way out; the place is
    cleared once more as a killed session's is (:func:`.arms.raw.clean_left_session`), since a
    session may write its login file while it runs. The place stays in the work root with its
    record of work: the next start keeps it as a killed session's and runs the entry again.
    """
    work = trial_dir / PLACE
    cleared: bool | str = True
    if (work / "session").exists():
        try:
            clean_left_session(work, setup.credential.secret, tuple(trial.config.held_out_canaries))
        except PerRoleError as exc:
            cleared = type(exc).__name__
    stop.entry, stop.session_started = trial.index, True
    held.ledger.add(
        {
            "kind": "signalled",
            "index": trial.index,
            "session": session,
            "signal": signal.Signals(stop.signum).name,
            "cleared": cleared,
        }
    )


#: Beside a trial's record in its harness directory: the cap it ran under, and the rule's step.
CAP = "cap.json"


def _checkout(setup: RawSetup) -> dict[str, Any] | None:
    """The harness checkout a session runs from, as its record holds it: commit, and clean."""
    if setup.harness is None:
        return None
    return {"commit": setup.harness.commit, "clean": setup.harness.clean}


def _require_the_round_s_checkout(ledger: Ledger, setup: RawSetup, index: int) -> None:
    """Refuse a start on another checkout than the round's earlier sessions ran from.

    Every ``started`` line holds the checkout its session ran from; a line written before lines
    held one holds none, which is no checkout this code can be held to.

    Raises:
        BaselineError: ``harness_differs``, before anything of the entry is touched.
    """
    now = _checkout(setup)
    for line in ledger.lines:
        if line.get("kind") == "started" and line.get("harness", "unrecorded") != now:
            msg = (
                "the round is started again from another checkout of the harness than its "
                "sessions ran from; a round continued on other code is two rounds under one name"
            )
            raise BaselineError(msg, entry=str(index), refused_because="harness_differs")


def _require_before_started(trial: Planned, setup: RawSetup, held: _Round) -> None:
    """Hold the checkout, the interpreter and the tools to the harness run's, before any line.

    The pair check holds both after the session too (:func:`.arms.compare.differences`); here a
    drift is a refusal before start, which spends nothing and leaves nothing, never a session.

    Raises:
        BaselineError: ``harness_differs`` (not in a development round, which forgives the
            harness's own state), ``interpreter_differs`` or ``tool_environment_differs``.
    """
    index = trial.index
    recorded_checkout = {"commit": trial.config.harness.commit, "clean": trial.config.harness.clean}
    if not held.development and _checkout(setup) != recorded_checkout:
        # Held after the session too, by the pair check; here a launch from another commit than
        # the harness run's spends no session and no re-run.
        msg = "the harness checkout here is not the one the harness run ran from"
        raise BaselineError(msg, entry=str(index), refused_because="harness_differs")
    here = None if setup.role_python is None else setup.role_python.model_dump(mode="json")
    recorded = trial.config.role_python
    if here != (None if recorded is None else recorded.model_dump(mode="json")):
        msg = "the role's interpreter here is not the one the harness run recorded"
        raise BaselineError(msg, entry=str(index), refused_because="interpreter_differs")
    try:
        hold_tools(setup, held.place(index, held.ledger.sessions(index) + 1) / PLACE)
    except RawArmError as exc:
        msg = f"the tool environment here is not the one the harness run recorded: {exc}"
        raise BaselineError(
            msg, entry=str(index), refused_because="tool_environment_differs"
        ) from None


def _settled(trial: Planned, held: _Round, setup: RawSetup) -> Ended | Literal["again"] | None:
    """Settle the entry's last session from the round's own files; what it then stands at.

    ``None`` where the entry goes on to its next session; ``again`` where that session follows a
    machine end whose delay was slept here; a record or a wait where the last session gives one.

    - last line ``started`` (the session's own line, nothing after it): its place holds the raw
      arm's record, so the session ended and is finished from its files, never run again; or it
      holds none, so it was killed before it ended (:func:`_killed`);
    - last line ``moving``: the trial was scored and held equal; its move is finished and its
      line recorded (:func:`_record_line`);
    - a wait's or a machine end's line, or ``killed``: a move a kill cut short is finished.

    A stop the round's resume settles (:data:`SETTLED_STOPS`) is passed over to the line before
    it, which named the step it came in: the clearing, the move where it was not made and the
    check are made again as after a kill, and what follows is that line's. A scored trial is
    recorded from the files it was scored from, never run again; a session that was no trial
    leaves its entry where a wait or a kill leaves it. A check or a move that still fails stops
    the round again under its name, the trial and its record of work where they were. An entry
    stopped on an error once its score was written stands at its ``started`` line: its session
    is finished from the record and the score it left, and where either is gone the entry is
    stopped for good (:data:`NOT_KEPT`), never taken for a session a kill left and run again.

    A place for the entry's next session that a kill left before its ``started`` line holds
    nothing of a session, and is cleared away (a ``cleared`` line).
    """
    index, ledger = trial.index, held.ledger
    last = ledger.last(index, skipping=STANDING)
    session = ledger.sessions(index)
    outcome: Ended | Literal["again"] | None = None
    if last is not None and last["kind"] == "started":
        place = held.place(index, session)
        record_file = place / HARNESS / "raw.json"
        if ledger.stops(index) and not (
            os.path.lexists(record_file) and os.path.lexists(place / HARNESS / SCORE)
        ):
            _not_kept(trial, held, session)
        if os.path.lexists(record_file):
            try:
                record = read_record(place / HARNESS)
            except BaselineError as unread:
                _note_unread(ledger, index, session)
                unread.context.setdefault("entry", str(index))
                unread.context["session_started"] = "true"
                unread.args = (unread.args[0] + CUT_RECORD_WORDS,)
                raise
            halted = utc_stamp(datetime.fromtimestamp(os.lstat(record_file).st_mtime, UTC))
            outcome = _after_session(
                trial, held, session, record, place, held.working(index, session), halted_at=halted
            )
        elif _noted_unread(ledger, index, session):
            # Its record was there and could not be read, and is gone: the session ended, so
            # it is never a session a kill left, to be run again.
            _not_kept(trial, held, session)
        elif _noted_unread(ledger, index, session, READ_STREAM) and not os.path.lexists(
            place / PLACE / "session" / "stdout.jsonl"
        ):
            # Its stream was there and could not be read, and is gone with nobody having
            # read it: nothing says it showed no canary, so no session is run in its place.
            _not_kept(trial, held, session)
        elif (noted := _arm_error_noted(ledger, index, session)) is not None:
            # The arm raised over this session in an earlier start, and its stream could not
            # be read then: it is an error's session, never one a kill left to be run again.
            # The round names the stop that error was owed, with what it reads now.
            raise ErrorLeft(noted)
        else:
            _killed(trial, held, setup, session, last)
    elif last is not None and last["kind"] == "moving":
        _move_if_left(trial, held, session, settled=lambda: _stop_settled(trial, held, session))
        return _finish_recorded(trial, held, session)
    elif last is not None and last["kind"] in ("limit", "credential", "machine", "killed"):
        _move_if_left(trial, held, session, settled=lambda: _stop_settled(trial, held, session))
    _clear_unstarted(trial, held, ledger.sessions(index) + 1)
    return outcome


def _stop_settled(trial: Planned, held: _Round, session: int) -> None:
    """Say on the ledger that the stops the entry stands under stand no more, once settled.

    Called once the session's directory is cleared, moved and checked (:func:`_move_if_left`),
    which a round stopped on its move had not finished, or once a session stopped on an error
    after its score was written has been read again from its files as far as its step's line
    (:func:`_after_session`); and
    before the trial's record of work is removed: a stop never stands with no record of work
    beside it, so no other round starts on the store, or reads this round's later entries as
    given up, between the two. A kill after this line leaves the record, which the round's next
    start removes as it does after any move a kill cut short. The stop's own line is kept; this
    one says it was settled, and by which session's files.
    """
    stops = [str(line.get("because")) for line in held.ledger.stops(trial.index)]
    if stops:
        held.ledger.add(
            {"kind": STOP_CLEARED, "index": trial.index, "session": session, "stops": stops}
        )


def _killed(
    trial: Planned, held: _Round, setup: RawSetup, session: int, started: Mapping[str, Any]
) -> None:
    """Name and keep a session a kill left before it ended; the entry then runs again.

    The session left no record of the raw arm's, so it was never scored and no score of it can
    have been read: it is no trial and spends nothing. Its process ended (a session that still
    runs refuses the round first); a session whose runner was killed before its process facts
    were written never left the hold it is spawned in, so it ran nothing. What its place holds is
    cleared as a finished session's is (:func:`.arms.raw.clean_left_session`: the credential
    files, the sentinel's record of the protected paths, the secret in its streams), its streams
    scanned for the run's held-out canaries, and the place kept where a finished trial lies. Its
    streams are removed instead where the credential in hand is not the one the session was
    given, since that one could not be scrubbed from them. A canary in them stops the round, and
    so does a halt of its sentinel on the withheld-file check, read from its hook log and from
    the survey its own check after a stop would have taken (:func:`_left_halted`): neither
    session is run again. A survey that cannot be taken refuses the start, unless the stream
    showed a canary: that stop is named by then, and nothing holds up its mark.

    A canary's stop is named as soon as the stream is read: before the streams are removed and
    before the ``killed`` line. The round then writes the register's line of it itself, over a
    record of its own, since the session left none (:func:`_write_what_showed`), and the trial
    is moved with its record of work kept, whatever tier it is on: nothing starts on the store
    until a person has looked.

    **Who answered it** is asked once its stream showed no canary and its sentinel and the
    survey found nothing (:func:`_a_wrong_model_answered`), and before its streams may be
    removed. A session another model than the pinned one answered is not run again: the round
    stops on its pair, as on one that ended. The stream may be cut anywhere. A last line that
    is cut is no message, and each whole one before it counts; a session no model answered is
    run again. The stop's line says what was read and that the survey was clean, so the entry
    can be run once more as a new round of its own, and a start killed after that line is
    finished by the next (:func:`_moved_for_its_once_more`). A start that fails before it comes
    here asks the same (:func:`_other_model_under_an_error`). A stream that an earlier start
    read and removed can no longer be asked, and the entry then goes on.

    **What it proves, on its own line.** The entry is run again only through the one door
    (:func:`session_of`), on what the ``killed`` line says this start read: the session never
    left its hold (the ledger holds no :data:`RELEASED` line of it and its place nothing of a
    session), or its stream was read whole and showed no canary and the withheld-file survey
    was taken over held-out roots that were all there and found nothing. A session that left
    its hold and whose stream, own directory or place is gone, with no line that says the
    stream was read first (:data:`LEFT_READ`), is no session a kill left: the entry is
    stopped for good (:data:`NOT_KEPT`).

    Raises:
        BaselineError: the place could not be cleared or moved (``left_session_not_cleared``,
            ``move``), its stream showed a held-out canary (``held_out_seen``), its sentinel
            halted on the withheld-file check (``withheld_halt``), another model than the pinned
            one answered it (``pair_differs``), its stream cannot be read whole
            (:data:`STREAM_UNREAD`), or what it left is gone (:data:`NOT_KEPT`).
    """
    index, ledger = trial.index, held.ledger
    place = held.place(index, session)
    work = place / PLACE
    stream = work / "session" / "stdout.jsonl"
    canaries = tuple(trial.config.held_out_canaries)
    left: dict[str, Any] = {
        "place": os.path.lexists(place),
        "session": os.path.lexists(work / "session"),
        "process": os.path.lexists(work / "session" / "process.json"),
        "stream": os.path.lexists(stream),
    }
    # Whether a session of it ever left its hold: by the ledger's own line first, which no
    # removal takes away. One that did is run again only once its stream was read whole; an
    # earlier start of this resume may have read it and said so before it removed it.
    ran = _ran(ledger, index, session, work)
    was_read = any(
        line["kind"] == LEFT_READ and line.get("session") == session for line in ledger.of(index)
    )
    if ran and not (left["place"] and left["session"] and (left["stream"] or was_read)):
        # It ran, and what it left (its stream with nobody having read it, its own directory,
        # its whole place) is gone. No kill leaves that. A stream an earlier start read and
        # said so may be gone since; the session's directory and its place may not, since the
        # withheld-file survey is taken around them and nothing below says it was taken where
        # it was not. So the entry is stopped for good and no session is run in its place.
        _not_kept(trial, held, session)
    seen: bool | None = False
    halted: bool | None = False
    differs = False
    if left["process"]:
        # It left its process facts, so it left the hold and ran: it must be known to have ended.
        living = living_session(held.store, held.role)
        if living is not None:
            msg = f"{living}: a session a kill left is not known to have ended"
            raise BaselineError(msg, entry=str(index), refused_because="session_lives")
    if left["session"]:
        try:
            # Its stream scanned before its scrub: what showed is marked, and read below.
            clean_left_session(work, setup.credential.secret, canaries)
        except PerRoleError as exc:
            if ran and left["stream"]:
                # Whatever kept it from being cleared, its stream was there and is not read:
                # kept on the ledger, so a stream gone later is never one that showed nothing.
                _note_unread(ledger, index, session, READ_STREAM)
            msg = (
                "a session a kill left could not be cleared of its credential; it is left where it "
                "ran for a person to look at"
            )
            raise BaselineError(
                msg, entry=str(index), refused_because="left_session_not_cleared", error=str(exc)
            ) from None
        if left["stream"]:
            seen = held_out_seen(stream, canaries)
        if not seen and ran and not was_read:
            # Read whole, whether or not the run has canaries to look for, before the entry
            # is said to run again: a stream that cannot be read is not one that showed none.
            try:
                shows = _what_the_stream_shows(place, canaries, index, released=True)
            except BaselineError:
                _note_unread(ledger, index, session, READ_STREAM)
                raise
            seen = shows is None
            if not seen and shows != READ_STREAM:
                # Gone between this start's two looks at it: it was not read, whatever else
                # the answer is called, and is never said to have been.
                _not_kept(trial, held, session)
        if seen:
            # Before its streams are removed and before the ``killed`` line: a kill of this
            # resume after either must leave an entry that is stopped, never one that reads
            # as a move a kill cut short, whose stream no longer shows what it showed.
            _name_the_canary(trial, held, session)
        elif ran and not was_read:
            # Said before anything of the stream is removed: a kill of this resume after the
            # removal leaves a place with no stream, which was read all the same.
            ledger.add({"kind": LEFT_READ, "index": index, "session": session})
        # Its hook log is kept by the clearing: what its sentinel's withheld-file check found.
        # And where it ran, the survey no check after a stop took for it, before its place is
        # moved: a second name made after its last hook is found by no line of its log. Taken
        # only over held-out roots that are all there: the entry is run again on it.
        try:
            halted = _left_halted(trial, held, work, surveyed=ran, session=session, whole=True)
        except BaselineError:
            if not seen:
                raise
            # The canary's stop is named, and stands whatever the survey would have found:
            # its mark is made in this start, and its refusal is the one said. That the
            # survey could not be taken is kept on the session's line.
            left[SURVEY_OWED] = NOT_TAKEN
        if not seen and halted is False and os.path.lexists(stream):
            differs = _a_wrong_model_answered(trial, held.role, stream)
        if differs:
            # Before the streams are removed and before the ``killed`` line, as the canary's
            # stop is: a kill after either must leave an entry that is stopped. What was read
            # and surveyed is on the stop's own line, since the ``killed`` line may never come.
            _name_the_wrong_model(ledger, index, session)
        if started.get("credential") != fingerprint(setup.credential):
            for name in ("stdout.jsonl", "stderr.txt"):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(work / "session" / name)
            left["streams_removed"] = True
    stands = halted is not False
    if stands:
        # Before the ``killed`` line: an entry whose last line is ``killed`` reads as a move a
        # kill cut short, and is run again; a kill between the two lines must not leave that.
        ledger.add(
            {"kind": "stopped", "index": index, "session": session, "because": WITHHELD_HALT}
        )
    ended: dict[str, Any] = {
        "kind": "killed",
        "index": index,
        "session": session,
        "left": left,
        "held_out_seen": seen,
    }
    if not seen and not stands:
        # What this start read of the session, in the line's own write: the entry is run
        # again only where it says the session showed nothing (:func:`nothing_shown`).
        ended[READ] = READ_STREAM if ran else NO_SESSION
        ended[SURVEY_OWED] = CLEAN if ran else NEVER_RAN
    ledger.add(ended)
    if seen:
        # Its stop is named; now its mark. A session a kill left wrote no record, so the round
        # writes what the register reads of one, and the register's own scan records it.
        shown = _mark_what_showed(
            trial, held, session, {"held_out_seen": True}, place / HARNESS, written_for=trial
        )
        raise _moved_under_its_canary(
            trial, held, session, place, held.working(index, session), shown
        )
    halt: BaselineError | None = None
    if stands and left["place"]:
        halt = _moved_with_its_record(trial, held, session, place, held.working(index, session))
    elif left["place"]:
        _move_or_stop(trial, held, session, place, held.working(index, session))
    else:
        held.working(index, session).unlink(missing_ok=True)
    if stands:
        raise halt or _halted_on_the_withheld_check(index, surveyed=halted is True)
    if differs:
        raise _pair_differs(index, ["answered_by"])


def _pair_differs(index: int, named: Sequence[str]) -> BaselineError:
    """The refusal of a round whose raw session differs from its harness run in ``named``."""
    msg = "the raw arm differs from the harness run in more than the harness: "
    return BaselineError(
        msg + ", ".join(named),
        entry=str(index),
        refused_because="pair_differs",
        session_started="true",
    )


@dataclass(frozen=True)
class _Shown:
    """A halted session's record also says a held-out canary showed, or cannot say it did not.

    ``refused``: why the register took no line of it from the round; ``None`` where it did.
    """

    refused: str | None


def _halted_on_the_withheld_check(
    index: int,
    after_move: str | None = None,
    shown: _Shown | None = None,
    *,
    surveyed: bool = False,
) -> BaselineError:
    """The refusal of a round whose session's own sentinel halted on the withheld-file check.

    ``after_move``: what the trial's move, or the check after it, refused for besides; the
    halt is the stop the round names all the same. ``shown``: the session's record also says a
    held-out canary showed, and whether the round wrote that to the register. ``surveyed``:
    it was the round's own survey that found something, for a session a kill or an error left
    with no check after its stop; the words say so, never that its sentinel halted.

    The words say what a person removes: the record of work, which is all that holds the store
    closed once the trial is moved. The trial is the only witness of what the session did, and
    of a canary where the register holds no line of it.
    """
    found = (
        "the withheld-file survey the round took for a session that was given no check of its "
        "own after its stop found an entry it cannot be sure of"
        if surveyed
        else "the session's own sentinel halted on the withheld-file check"
    )
    head = (
        f"{found}: a file it was withheld "
        "may have had a name it could read it by, and what the check found may still lie in "
        "the store, where every later session would halt on it; the round stops, as every "
        "possible exposure stops it, and the trial is never run once more. Nothing starts on "
        "the store until a person has looked: `tiers scan-exposures` is run first"
    )
    msg = head + ", " + REMOVED_WORDS
    exc = BaselineError(
        msg, entry=str(index), refused_because=WITHHELD_HALT, session_started="true"
    )
    if after_move is not None:
        exc.context["after_move"] = after_move
    if shown is not None:
        exc.context["held_out_seen"] = "true"
        exc.context["version_marked"] = str(shown.refused is None).lower()
        if shown.refused is None:
            said = (
                "; a held-out canary showed in its stream too, and the round has recorded that "
                "in the register: the version is marked exposed whatever is removed"
            )
        else:
            exc.context["mark_refused"] = shown.refused
            # One thing said of what is removed, and when: nothing, until the mark is made.
            msg = head
            said = (
                "; a held-out canary showed in its stream too, and the round's line of it "
                f"did not reach the register ({shown.refused}): " + NOT_MARKED_WORDS
            )
        exc.args = (msg + said,)
    return exc


def _marked_in_the_register(
    held: _Round, harness: Path, written_for: Planned | None = None
) -> _Shown:
    """Record in the register what a halted session's record says of a canary; whether it did.

    The register marks a version from a raw record by scanning the record where it lies, afresh
    at each read, and writes nothing: the mark goes with the record. A halted trial is one a
    person is asked to look at and clear away, so its mark is written now, as the register's
    own scan writes one (:func:`.tiers.exposure.scan_exposures`, over the trial's harness
    directory where the record lies, in the work root: no session is live, the trial's has
    ended). A register that refuses the line, or a scan that fails in any other way, never
    costs the halt: what went wrong is carried, and the trial's kept record marks the version
    for as long as it lies beneath the withheld root.

    ``written_for``: the trial of a session that left no record of the arm's (a kill, an error)
    and showed a canary. The round then writes the record the scan reads
    (:func:`_write_what_showed`) where none lies, inside the same boundary: a record that cannot
    be written is a mark that failed.
    """
    from physgate.evaluation.tiers import exposure

    try:
        if written_for is not None and not os.path.lexists(harness / "raw.json"):
            _write_what_showed(written_for, harness)
        exposure.scan_exposures(held.store, held.role, (harness,))
        # The scan walks the withheld baseline records besides, and counts every finding: a
        # line written or held for another record says nothing of this one. So this record's
        # own line is looked for, by the key the register gives a raw record (its path's).
        own = hashlib.sha256(f"raw\0{harness / 'raw.json'}".encode()).hexdigest()
        marked = any(
            line.kind == "exposure" and line.key == own
            for line in exposure.register_lines(held.store, held.role)
        )
    except PerRoleError as exc:
        return _Shown(str(exc.context.get("refused_because", type(exc).__name__)))
    except Exception as exc:  # noqa: BLE001 - no failure of the mark may cost the halt its stop
        return _Shown(type(exc).__name__)
    return _Shown(None if marked else "names_no_version")


#: What a person is told where the round's line of a canary did not reach the register,
#: wherever the trial lies. A trial beneath the withheld root's baseline records is read by a
#: fresh scan for as long as it lies there; a visible one, and one still in the work root, is
#: read by none, and ``tiers scan-exposures`` reads it only where it is named.
NOT_MARKED_WORDS = (
    "nothing can be relied on to mark the version yet. A later start of the round makes the "
    "mark again where it comes as far as this entry. Until the register holds the line, "
    "a person removes nothing, the trial's record of work no more than the trial (the round "
    "itself has cleared the session's own streams where it could not scrub its credential "
    "from them): with the record gone and no mark, the version would read unexposed. A person "
    "records it with `tiers mark-exposed`, or, where a record lies in the trial's harness "
    "directory, with `tiers scan-exposures --roots` naming that directory; once the register "
    "holds the line, only the trial's record of work is removed, and the trial itself is kept "
    "where it lies"
)

#: What a person removes once a stop on a possible exposure has been looked at, where nothing
#: is owed to the register: the record of work, which is all that holds the store closed.
REMOVED_WORDS = (
    "then only the trial's record of work is removed; the trial itself is kept where it "
    "lies, and one still in the store's work root is removed last, once looked at"
)

#: The stop named beside a halt whose canary the register took no line of: a person must look,
#: and the version is marked only by the trial's own record until one is written.
NOT_MARKED = "version_not_marked"


def _mark_what_showed(
    trial: Planned,
    held: _Round,
    session: int,
    record: Mapping[str, Any],
    harness: Path,
    written_for: Planned | None = None,
) -> _Shown | None:
    """Write a halted session's canary to the register, once its stop is named; what came of it.

    ``None`` where its record says none showed, or that none was looked for (the scan is made
    all the same, and judges that record as the register does). A mark that failed, in any
    way, is named on the ledger beside the halt (:data:`NOT_MARKED`), once, and carried in the
    halt's refusal: the stop stands whatever became of the mark.
    """
    seen = record.get("held_out_seen", True)
    if seen is False:
        return None
    shown = _marked_in_the_register(held, harness, written_for)
    if seen is None:
        return None
    if shown.refused is not None:
        _name_not_marked(trial, held, session, shown.refused)
    return shown


def _name_not_marked(trial: Planned, held: _Round, session: int, why: str) -> None:
    """Name on the ledger, once, that the register took no line of the entry's canary."""
    stops = [str(line.get("because")) for line in held.ledger.stops(trial.index)]
    if NOT_MARKED not in stops:
        held.ledger.add(
            {
                "kind": "stopped",
                "index": trial.index,
                "session": session,
                "because": NOT_MARKED,
                "why": why,
            }
        )


#: The round's own record of a session that left none of the arm's and showed a canary, as it
#: is written while it is not whole.
PART = ".raw.json.part"


def _write_what_showed(trial: Planned, harness: Path) -> None:
    """Write, for a session that left no record, what the register reads of one that showed.

    That a held-out canary showed, and the harness run's held-out digests, which name the
    versions it exposes, as the raw arm's own record holds them: nothing of the task, the
    canary or a path. Beside the trial's other harness files, under the record's name, since
    the register's scan reads a record by that name and nothing else; written apart and
    renamed, so no start reads half of it. Only ever where no record lies: the stop is named
    first, so no resume takes it for the record of a session that ended.

    Raises:
        OSError: it could not be written.
    """
    record = {
        "held_out_seen": True,
        "held_out_sha256": list(trial.config.held_out_sha256),
        "end": "killed",
        "written_by": "round",
    }
    if os.path.islink(harness):
        raise NotADirectoryError(str(harness))
    with contextlib.suppress(FileExistsError):
        os.mkdir(harness, 0o700)
    part = harness / PART
    with contextlib.suppress(FileNotFoundError):
        os.unlink(part)
    write_new(part, canonical_json(record))
    os.replace(part, harness / "raw.json")


def _says_a_canary_showed(record: Mapping[str, Any]) -> bool:
    """Whether a session's record says a held-out canary showed, or cannot say none did.

    As the register reads a record: only one that says none showed (``False``), or that none
    was looked for (``None``), is not one that showed. A record with no such field, or holding
    anything else there, cannot say.
    """
    seen = record.get("held_out_seen", True)
    return seen is not False and seen is not None


def _name_the_canary(trial: Planned, held: _Round, session: int) -> None:
    """Name on the ledger the stop of an entry whose session showed a held-out canary.

    Once: an entry under it is refused before anything of its session is read again.
    """
    held.ledger.add(
        {"kind": "stopped", "index": trial.index, "session": session, "because": "held_out_seen"}
    )


def _showed_a_canary(
    index: int, shown: _Shown | None, after_move: str | None = None
) -> BaselineError:
    """The refusal of a round whose raw session showed a held-out canary in its stream.

    Whatever tier its trial is on: the canary is held-out material of the version, and a
    session that showed it has seen it. ``shown``: whether the round wrote that to the register;
    ``after_move``: what the trial's move, or the check after it, refused for besides.
    """
    head = (
        "a raw session showed a held-out canary in its stream: it has seen held-out material, "
        "whatever tier its trial is on; the round stops, as every exposure stops it, and the "
        "trial is never run once more. Nothing starts on the store until a person has looked"
    )
    msg = head + ": " + REMOVED_WORDS
    exc = BaselineError(
        msg, entry=str(index), refused_because="held_out_seen", session_started="true"
    )
    if after_move is not None:
        exc.context["after_move"] = after_move
    refused = "no_record" if shown is None else shown.refused
    exc.context["version_marked"] = str(refused is None).lower()
    if refused is None:
        said = (
            "; the round has recorded that in the register: the version is marked exposed "
            "whatever is removed"
        )
    else:
        exc.context["mark_refused"] = refused
        # One thing said of what is removed, and when: nothing, until the mark is made.
        msg = head
        said = f"; the round's line of it did not reach the register ({refused}): "
        said += NOT_MARKED_WORDS
    exc.args = (msg + said,)
    return exc


def _moved_under_its_canary(
    trial: Planned,
    held: _Round,
    session: int,
    trial_dir: Path,
    working: Path,
    shown: _Shown | None,
) -> BaselineError:
    """Move the trial of a session that showed a canary, its record of work kept; the refusal.

    As a halted session's (:func:`_moved_with_its_record`): the record of work stays however
    the move and the check after it read, so nothing starts on the store until a person has
    looked, and what the move refused for is carried beside the stop the round names.
    """
    try:
        _move_or_stop(trial, held, session, trial_dir, working, keep=True)
    except BaselineError as exc:
        moved = str(exc.context.get("refused_because"))
        return _showed_a_canary(trial.index, shown, after_move=moved)
    return _showed_a_canary(trial.index, shown)


def _marked_again(trial: Planned, held: _Round) -> _Shown | None:
    """Make a stopped entry's mark again where its round is started again; what came of it.

    The stop is named before the mark is written, so a kill between the two leaves an entry
    that is stopped and a canary the register may hold no line of. Each later start of the
    round reads the session's record where it lies (in the work root, or where a moved trial
    is kept) and makes the same scan: the register holds one line for a record and a version,
    however often it is asked.

    Where the ledger says a canary showed (``held_out_seen``), the mark is owed whatever lies
    with the trial: a record that cannot be read is scanned as it lies, a session that left no
    record is given the round's own, and a trial that is gone is named as a mark that was
    not made (a start comes this far only while the version does not read exposed). ``None``
    where nothing was owed.
    """
    session = held.ledger.sessions(trial.index)
    showed = any(line.get("because") == "held_out_seen" for line in held.ledger.stops(trial.index))
    places = (held.place(trial.index, session), held.kept(trial, session))
    for directory in places:
        harness = directory / HARNESS
        if not os.path.lexists(harness / "raw.json"):
            continue
        try:
            record = read_record(harness)
        except (OSError, PerRoleError, ValueError):
            continue
        return _mark_what_showed(trial, held, session, record, harness)
    if not showed:
        return None
    # Stopped for a canary, and no record that reads lies with the trial. A session that left
    # none of the arm's (a kill, an error), whose stop was named and whose record the round
    # had yet to write: written now where the trial lies, and scanned. A record that is there
    # and cannot be read is never written over: the scan is made over it as it lies, and a
    # record the register cannot read either is a mark that failed, and is named.
    for directory in places:
        if os.path.isdir(directory) and not os.path.islink(directory):
            return _mark_what_showed(
                trial, held, session, {"held_out_seen": True}, directory / HARNESS, trial
            )
    # Nothing of the trial is left to scan, and the round came as far as this entry, so the
    # version does not read exposed: the mark was never made, and now cannot be.
    _name_not_marked(trial, held, session, "trial_gone")
    return _Shown("trial_gone")


def _moved_with_its_record(
    trial: Planned,
    held: _Round,
    session: int,
    trial_dir: Path,
    working: Path,
    shown: _Shown | None = None,
) -> BaselineError:
    """Move a halted session's trial, its record of work kept; the halt's refusal, to raise.

    The record stays however the move and the check after it read, so every other start on
    the store is refused until a person has looked. What the move refused for is named on the
    ledger beside the halt as :func:`_name_the_stop` names it, and the round names the halt.
    """
    try:
        _move_or_stop(trial, held, session, trial_dir, working, keep=True)
    except BaselineError as exc:
        moved = str(exc.context.get("refused_because"))
        return _halted_on_the_withheld_check(trial.index, after_move=moved, shown=shown)
    return _halted_on_the_withheld_check(trial.index, shown=shown)


def _move_if_left(
    trial: Planned, held: _Round, session: int, *, settled: Callable[[], None] | None = None
) -> None:
    """Finish the move of the entry's session a kill or a stop cut short; clear its record of work.

    ``settled`` is called once the check has read clean and before the record of work goes.

    The ledger named the step before the move began. Where the place still lies in the work
    root the move had not ended, and is made again (:func:`_move_again`). Where the trial was
    moved, protected or visible, and its record of work is still there, the kill came before
    the check that follows the move had passed: it is made now (:func:`_withheld_clean`), before
    the record goes.

    Where the entry stands under a stop, the record of work is no witness: a person may have
    removed it with the cause still there, or the trial itself. So the trial must lie where the
    round keeps it (:func:`_require_kept`) and the check is made whether or not the record is
    there; neither is said settled, and nothing is recorded, over a trial that is gone or a
    store that does not read clean.
    """
    index = trial.index
    place, working = held.place(index, session), held.working(index, session)
    if os.path.lexists(place) and _move_again(trial, held, session, place):
        _move_or_stop(trial, held, session, place, working, settled=settled)
        return
    stands = bool(held.ledger.stops(index))
    if stands or os.path.lexists(working):
        try:
            if stands:
                _require_kept(trial, held, session)
            _checked_then(trial, held, None)
        except BaselineError as exc:
            _name_the_stop(trial, held, session, exc)
            raise
    if settled is not None:
        settled()
    working.unlink(missing_ok=True)


def _move_again(trial: Planned, held: _Round, session: int, place: Path) -> bool:
    """Whether the session's directory, still in the work root, is to be moved again.

    A protected trial's move is a rename: its directory is in the work root or moved, and one
    still there is moved. A visible trial's may be a copy across filesystems, so both may be
    there, and which of them is the trial is read from the ledger, never guessed:

    - the copy was whole (its :data:`COPIED` line): the copy is the trial, and what is left in
      the work root is what a removal cut short left of it. That is removed, never moved over
      the copy; ``False``, the trial is moved;
    - nothing lies at the destination, or a directory holding nothing: the move is made again;
    - the entry stands under a failed move and something lies at the destination: it is not
      known to be this round's, and is left as it is for a person; the stop stands;
    - otherwise both are held to the manifest of the trial the ledger kept before the copy
      began (:func:`_two_copies`). Each the trial, file for file: the copy ended and the kill
      came before its line, which is written now, and what is left in the work root is
      removed as above. Anything else (a copy a kill cut short, a place a process the
      session left made again after the move, a file changed since) is refused for a person
      to look at: **what the round keeps is never removed on a resume**, and nothing is
      moved over it. So too for a protected trial that lies in both places, and for a place
      that holds more than a removal cut short left of the trial that was copied.

    Raises:
        BaselineError: ``move`` or :data:`NOT_KEPT`, named as the entry's stop; or
            :data:`STRAY`, which names no stop: the place is a person's to look at.
    """
    kept = held.kept(trial, session)
    index = trial.index
    stopped_on_its_move = any(line.get("because") == "move" for line in held.ledger.stops(index))
    if held.protected_root_of(trial) is not None:
        if os.path.lexists(kept) and not stopped_on_its_move:
            # A rename leaves the trial in one place or the other, never both. (Under a
            # failed move's stop the move is made again and refuses for what took its place.)
            raise _stray(place, "its session's trial lies where the round keeps it", kept)
        return True
    whole = any(
        line["kind"] == COPIED and line.get("session") == session for line in held.ledger.of(index)
    )
    refusal: BaselineError | None = None
    if whole and not os.path.lexists(kept):
        refusal = _gone(index)
    elif whole and (
        why := _two_copies(place, kept, _copy_began(held.ledger, index, session), True)
    ):
        # Not what a removal cut short left of the copy: something made there since.
        raise _stray(place, f"its session's trial lies where the round keeps it: {why}", kept)
    elif whole:
        try:
            shutil.rmtree(place)
        except OSError as exc:
            msg = (
                "a visible trial was copied beneath the round's directory, but its directory in "
                "the store's work root could not be removed; it is left there with its record"
            )
            refusal = BaselineError(msg, refused_because="move", error=str(exc.strerror))
        else:
            return False
    elif not os.path.lexists(kept):
        return True
    elif kept.is_dir() and not kept.is_symlink() and not any(os.scandir(kept)):
        os.rmdir(kept)
        return True
    elif stopped_on_its_move:
        msg = (
            "a visible trial's place beneath the round's directory holds something its move did "
            "not finish there; it is left as it is, and the trial where it ran with its record, "
            "until a person has removed what lies beneath the round's directory"
        )
        refusal = BaselineError(msg, refused_because="move")
    else:
        # Something lies in both places and the copy was never said whole. What the round
        # keeps is never removed for what lies in the work root, whatever either is named:
        # the two are one trial only where each is, file for file, the trial whose manifest
        # the ledger kept before the copy began. Then the copy is whole and is said so, and
        # the work root's is removed as a copy's source is. Anything else is a person's.
        why = _two_copies(place, kept, _copy_began(held.ledger, index, session), False)
        if why is not None:
            raise _stray(place, f"its session's trial lies where the round keeps it: {why}", kept)
        held.ledger.add({"kind": COPIED, "index": index, "session": session})
        return _move_again(trial, held, session, place)
    _name_the_stop(trial, held, session, refusal)
    raise refusal


def _gone(index: int) -> BaselineError:
    """The refusal of a settle whose trial does not lie where the round keeps it."""
    msg = (
        "the round stopped on this entry, and its trial does not lie where the round keeps it: "
        "nothing is left to record, and the trial is never run once more; a person must look"
    )
    return BaselineError(msg, entry=str(index), refused_because=NOT_KEPT)


def _not_kept(trial: Planned, held: _Round, session: int) -> NoReturn:
    """Stop the entry for good: its trial is not where the round keeps it."""
    refusal = _gone(trial.index)
    _name_the_stop(trial, held, session, refusal)
    raise refusal


def _require_kept(trial: Planned, held: _Round, session: int) -> None:
    """Refuse to settle a stop unless the session's directory lies where a moved one is kept.

    A session that ended left the raw arm's record, which is what its trial is recorded from;
    one a kill left has only its directory, and one whose place was gone when the kill was
    read (its ``killed`` line says so) left nothing to keep.

    Raises:
        BaselineError: :data:`NOT_KEPT`.
    """
    last = held.ledger.last(trial.index, skipping=STANDING)
    kept = held.kept(trial, session)
    if last is not None and last["kind"] == "killed":
        there = not dict(last.get("left") or {}).get("place", True) or os.path.lexists(kept)
    else:
        there = os.path.lexists(kept / HARNESS / "raw.json")
    if not there:
        raise _gone(trial.index)


def _clear_unstarted(trial: Planned, held: _Round, session: int) -> None:
    """Clear away the place of a session a kill left before its ``started`` line.

    The line is written before anything of the session is made in the place, so such a place is
    empty: it is removed with its record of work and named on a ``cleared`` line. One that holds
    anything is no place this round left so, and refuses.

    Raises:
        BaselineError: the place holds something (``unstarted_place_holds``).
    """
    index = trial.index
    place, working = held.place(index, session), held.working(index, session)
    there = os.path.lexists(place)
    if not there and not os.path.lexists(working):
        return
    if there:
        if not place.is_dir() or place.is_symlink() or any(os.scandir(place)):
            msg = (
                "a place in the work root that no session of the round started in holds "
                "something; a person must look"
            )
            raise BaselineError(msg, entry=str(index), refused_because="unstarted_place_holds")
        os.rmdir(place)
    working.unlink(missing_ok=True)
    held.ledger.add({"kind": "cleared", "index": index, "session": session})


#: The stops of a trial's move that are named for themselves, not as a failed move: its
#: directory could not be made what the withheld-file tripwire accepts, or, once moved, the
#: held-out roots of the store and of the round or the register do not read clean. With a
#: failed move itself, and an error once a score was written, they are the stops a round's
#: resume settles (:data:`SETTLED_STOPS`).
SECURE_STOPS = frozenset({"place_not_cleared", "withheld_file_unsure", "register_unreadable"})


def _move_or_stop(
    trial: Planned,
    held: _Round,
    session: int,
    trial_dir: Path,
    working: Path,
    *,
    settled: Callable[[], None] | None = None,
    keep: bool = False,
) -> None:
    """Move a session's directory out of the work root, or name the failed move as a stop.

    Every trial's, protected or visible, is checked once it lies where it is moved
    (:func:`_withheld_clean`); a check that fails is the entry's stop under its own name.
    ``settled`` is called once the check has read clean, before the record of work is removed;
    with ``keep`` it is never removed (:func:`_finish`).

    Raises:
        BaselineError: the move failed (``move``), the trial's directory could not be cleared
            or left what a later session holds out unclean (:data:`SECURE_STOPS`), or a file in
            it has a name outside it (``name_outside_the_place``); the ledger names it as the
            entry's stop.
    """
    try:
        _finish(
            trial_dir,
            working,
            held.protected_root_of(trial),
            held.out,
            f"{trial.index:04d}-{session}",
            copied=lambda: held.ledger.add(
                {"kind": COPIED, "index": trial.index, "session": session}
            ),
            copying=lambda sha256: held.ledger.add(
                {
                    "kind": COPYING,
                    "index": trial.index,
                    "session": session,
                    "manifest_sha256": sha256,
                }
            ),
            checked=lambda: _checked_then(trial, held, settled),
            keep=keep,
        )
    except BaselineError as exc:
        _name_the_stop(trial, held, session, exc)
        raise


def _checked_then(trial: Planned, held: _Round, settled: Callable[[], None] | None) -> None:
    """The check after a trial's move, and then ``settled``: both before its record of work goes."""
    there = not _roots_away(trial.config.held_out, held.roots)
    _withheld_clean(trial, held)
    # Kept for what a later session waits on: never for an entry no session ever follows.
    closed = any(
        str(line.get("because")) in EXPOSURE_STOPS or line.get("because") == NOT_KEPT
        for line in held.ledger.stops(trial.index)
    )
    if there and not closed:
        _keep_the_check(trial, held, held.ledger.sessions(trial.index))
    if settled is not None:
        settled()


def _checked_clean(ledger: Ledger, index: int, session: int) -> bool:
    """Whether a survey that found nothing, over roots that were all there, is kept."""
    return any(
        line["kind"] == SURVEYED
        and line.get("session") == session
        and line.get("found") == 0
        and line.get(ROOTS) == ALL_THERE
        for line in ledger.of(index)
    )


def _keep_the_check(trial: Planned, held: _Round, session: int) -> None:
    """Keep, for the session whose trial was moved, that the check after its move was clean.

    Every session after it, in this round or as a once more, is started only on proof that
    the withheld-file survey found nothing over held-out roots that were all there
    (:func:`nothing_shown`). A session that ended by itself is surveyed by the round after its
    trial's move, over every root later sessions hold: that check is the one kept, for every
    trial that is moved, whatever its entry stands at. A check that refused keeps nothing;
    neither does one made with a root away.

    Raises:
        BaselineError: the line could not be written (:data:`NOT_WRITTEN`).
    """
    index, ledger = trial.index, held.ledger
    if not _checked_clean(ledger, index, session):
        kept = {"kind": SURVEYED, "index": index, "session": session, "found": 0}
        ledger.add({**kept, ROOTS: ALL_THERE, "after": "move"})


def _check_again(trial: Planned, held: _Round, session: int) -> BaselineError | None:
    """Make again the check after a session's move that kept nothing then; why it keeps none.

    Where the entry is next come to, with its trial where the round keeps it. A check that
    still refuses, or a root that is still away, keeps nothing, and whatever waits for it
    goes on waiting. The check's own refusal is given back, for whoever then refuses for
    the check that is not kept to say why this start could not make it.

    Raises:
        BaselineError: the check read clean and its line could not be written
            (:data:`NOT_WRITTEN`): never passed over.
    """
    index, ledger = trial.index, held.ledger
    if _checked_clean(ledger, index, session) or not os.path.lexists(held.kept(trial, session)):
        return None
    if _roots_away(trial.config.held_out, held.roots):
        return None
    try:
        _withheld_clean(trial, held)
    except BaselineError as refused:
        return refused
    _keep_the_check(trial, held, session)
    return None


def _moved_for_its_once_more(trial: Planned, held: _Round) -> None:
    """Finish the move of a trial stopped on its pair or its pins, and keep the check after it.

    The stop is named before the move, so a move that failed, or a kill before it, leaves the
    trial in the store's work root under a stop no resume settles: nothing would ever move
    it, the check after the move could never be kept, and the entry's once more would wait
    for good. So where the entry is next come to, a trial that still lies in the work root is
    moved as a finished trial is, checked, and its record of work removed; one that was moved
    and whose check kept nothing is checked again.

    A session a kill left, stopped on its pair from its stream (:func:`_killed`), has no record
    beside it: its stop says that its stream was read. What the start that named the stop did
    not come to is finished here: its ``killed`` line, its move, the check after it, and the
    removal of its record of work.

    Raises:
        BaselineError: the move, or a check around it, refused again, under its own name; the
            trial is where it was, with its record of work. Or a session a kill left is not
            cleared of its credential yet (``left_session_not_cleared``).
    """
    index, ledger = trial.index, held.ledger
    standing = {str(line.get("because")) for line in ledger.stops(index)}
    if not standing or not standing <= {"pair", "pins"}:
        return
    session = ledger.sessions(index)
    place = held.place(index, session)
    if any(
        line.get("session") == session and line.get(READ) == READ_STREAM
        for line in ledger.stops(index)
    ) and (os.path.lexists(place) or os.path.lexists(held.working(index, session))):
        with _work_root_held(held.store, held.role):
            _say_killed(trial, held, session)
            _move_if_left(trial, held, session)
    # Only a trial as the round left it: with the record its stop was named from. One whose
    # record is gone is not moved by a start that cannot say what became of it.
    if os.path.lexists(place / HARNESS / "raw.json"):
        with _work_root_held(held.store, held.role):
            _move_if_left(trial, held, session)
    _check_again(trial, held, session)


def _say_killed(trial: Planned, held: _Round, session: int) -> None:
    """Write the ``killed`` line of a session stopped on its pair, where a kill came before it.

    The round's start has cleared such a session by now, and removed its streams, since it has
    no credential in hand to scrub them with (:func:`_clear_what_stops_left`). One that is not
    cleared is not moved. What the line says was read and surveyed is what the stop's says.

    Raises:
        BaselineError: the session is not cleared (``left_session_not_cleared``).
    """
    index, ledger = trial.index, held.ledger
    last = ledger.last(index, skipping=STANDING)
    if last is None or last["kind"] != "started":
        return
    place = held.place(index, session)
    sdir = place / PLACE / "session"
    cleared = [
        line
        for line in ledger.of(index)
        if line["kind"] == LEFT_CLEARED
        and line.get("session") == session
        and line.get("cleared") is True
    ]
    if os.path.lexists(sdir) and not cleared:
        msg = (
            "a session a kill left could not be cleared of its credential; it is left where it "
            "ran for a person to look at"
        )
        raise BaselineError(
            msg,
            entry=str(index),
            refused_because="left_session_not_cleared",
            session_started="true",
        )
    left: dict[str, Any] = {
        "place": os.path.lexists(place),
        "session": os.path.lexists(sdir),
        "process": os.path.lexists(sdir / "process.json"),
        "stream": os.path.lexists(sdir / "stdout.jsonl"),
    }
    if any(line.get("streams_removed") for line in cleared):
        left["streams_removed"] = True
    ledger.add(
        {
            "kind": "killed",
            "index": index,
            "session": session,
            "left": left,
            "held_out_seen": False,
            READ: READ_STREAM,
            SURVEY_OWED: CLEAN,
        }
    )


def _name_the_stop(trial: Planned, held: _Round, session: int, exc: BaselineError) -> None:
    """Name a failed move, or a check around it, as the entry's stop on the ledger, once.

    The first stop names the entry's. A later one is named besides where it closes the entry
    for good (a name outside the place, a trial that is gone), whatever stopped it first; and
    where the entry stands only under stops a resume settles and this one is another of them,
    so the ledger names what the resume met, not only what it came for. An entry stopped for
    its pair, its pins or an exposure keeps that stop alone: a failed move after it adds none.
    """
    because = exc.context.get("refused_because")
    final = because in (OUTSIDE, NOT_KEPT)
    named = str(because) if because in SECURE_STOPS or final else "move"
    standing = [str(line.get("because")) for line in held.ledger.stops(trial.index)]
    if (
        not standing
        or (final and named not in standing)
        or (named not in standing and all(why in SETTLED_STOPS for why in standing))
    ):
        line = {"kind": "stopped", "index": trial.index, "session": session, "because": named}
        if named == OUTSIDE:
            line["found"] = int(exc.context.get("found", 0))
        held.ledger.add(line)
    exc.context.setdefault("entry", str(trial.index))
    exc.context["session_started"] = "true"


def _withheld_clean(trial: Planned, held: _Round) -> None:
    """Refuse to go on from a trial just moved unless what later sessions hold out reads clean.

    Every later session of the store holds the harness run's held-out roots, the withheld root
    among them, and every later raw session of the round holds the round's own directory
    besides, where a visible trial is moved; its sentinel's tripwire
    (:func:`physgate.hooks.withheld.survey_found`) refuses every call of a session that finds
    one entry there it cannot be sure of; every later place reads the register. So both are
    read here, as they will be read then: a trial that leaves either unclean is never left for
    the next session to halt on. What is found is said by count and kind, never by path.

    Raises:
        BaselineError: ``withheld_file_unsure`` (the tripwire finds a problem, or cannot walk a
            root whole) or ``register_unreadable``.
    """
    from physgate.evaluation.tiers.exposure import exposed_versions
    from physgate.hooks import withheld

    try:
        _, found = withheld.survey_found((*trial.config.held_out, held.withheld_out))
    except RecursionError:
        found = [("", "too deep to walk")]
    if found:
        kinds = sorted({what.split(" (", 1)[0] for _, what in found})
        msg = (
            "once the trial was moved, the held-out roots of the store and of the round hold "
            f"{len(found)} entr{'y' if len(found) == 1 else 'ies'} the withheld-file tripwire "
            f"cannot be sure of ({', '.join(kinds)}); every later session that holds them would "
            "halt on them, so the round stops and nothing starts on the store until a person "
            "has looked"
        )
        raise BaselineError(msg, refused_because="withheld_file_unsure", found=str(len(found)))
    try:
        exposed_versions(held.store, held.role)
    except PerRoleError as exc:
        msg = (
            "once the trial was moved, the register cannot be read whole; no later "
            "place could start, so the round stops and nothing starts on the store until a "
            "person has looked"
        )
        raise BaselineError(
            msg,
            refused_because="register_unreadable",
            read=str(exc.context.get("refused_because", "register_unreadable")),
        ) from None


def _a_wrong_model_answered(trial: Planned, role: Role, stream: Path) -> bool:
    """Whether a model other than the one the harness run pinned for the role answered a session.

    Who answered is read as the pair check reads it (:func:`.per_role.arms.compare.differences`):
    the client's own messages are no model's. A session no model answered had no wrong one.
    """
    pinned = trial.config.models.roles.get(role)
    return any(model != pinned for model in answering_models(read_captured(stream).answered))


def _after_session(
    trial: Planned,
    held: _Round,
    session: int,
    record: dict[str, Any],
    trial_dir: Path,
    working: Path,
    *,
    halted_at: str | None,
) -> Ended | Literal["again"]:
    """What follows a session that ended with ``record``, its directory still in the work root.

    A session that another model than its pin answered is never given back here, whether the
    usage limit, a refused credential or an API error ended it: it goes to the pair check, which
    stops the round on it, as it does on one that ran to its end. One a kill or a stop signal
    ended left no record and does not come here: it is asked the same of its stream where it is
    settled (:func:`_killed`). No round records the rule on its ledger: it changes no trial that is
    recorded, only whether the round goes on, and a line that says such a session was given back
    before the rule stands as it was written.

    ``halted_at``: when a session finished from its files ended (its record's time), where a
    limit's reset given only as wall-clock text is read from; ``None`` for now.
    """
    task, index, ledger = trial.task, trial.index, held.ledger
    run_dir = Path(trial.entry.run_dir)
    work, harness = trial_dir / PLACE, trial_dir / HARNESS
    stream = work / "session" / "stdout.jsonl"
    if record.get(WITHHELD_HALT, False) is not False:
        # Before anything else is read of the session: not a machine's end given one more go,
        # not a wait, not a score. The trial is moved as any stopped trial is, its record of
        # work kept; where the cause lies in the store the check after the move says so too,
        # and this stop stands alone and is the one the round names. The stop is named
        # before anything that can fail: a canary its record says showed is written to the
        # register only then, so no failure of that write leaves the entry without its stop.
        seen = record.get("held_out_seen", True)
        if seen is not False and seen is not None:
            ledger.add(
                {"kind": "stopped", "index": index, "session": session, "because": "held_out_seen"}
            )
        ledger.add(
            {"kind": "stopped", "index": index, "session": session, "because": WITHHELD_HALT}
        )
        shown = _mark_what_showed(trial, held, session, record, harness)
        raise _moved_with_its_record(trial, held, session, trial_dir, working, shown)
    if _says_a_canary_showed(record):
        # Whatever tier the trial is on, and before anything else is read of the session: no
        # wait, no once more, no score, no line. The stop first, then the register's line of
        # it, written by the round: a visible trial lies where no scan reads, and a protected
        # one's mark must not go with the trial a person is asked to look at.
        _name_the_canary(trial, held, session)
        shown = _mark_what_showed(trial, held, session, record, harness)
        raise _moved_under_its_canary(trial, held, session, trial_dir, working, shown)
    end, limit = machine_end(record, stream, task, at_the_clock=ledger.at_the_clock())
    step = next_step(end, ledger.once_more_spent(index))
    if _a_wrong_model_answered(trial, held.role, stream):
        step = "record"  # never a wait and never a once more: the pair check below refuses it
    spent = {"index": index, "session": session, "tokens": int(record.get("tokens", 0))}
    # From here on the session's record was read and says no canary showed and no halt: each
    # line below that the round goes on from says so (:data:`READ`), in its own write.
    if step == "wait_for_limit":
        at = halted_at if halted_at is not None else utc_stamp(held.now())
        limited = held_at(limit, at)
        line = {
            "kind": "limit",
            **spent,
            READ: READ_RECORD,
            "halted_at": at,
            "resume_after": resume_after(at, limited),
            "limit": None if limited is None else limited.model_dump(mode="json"),
        }
        ledger.add(line)
        _move_or_stop(trial, held, session, trial_dir, working)
        waiting = _waiting_for_limit(line, held.now(), word=False)
        if waiting is None:  # its reset is past already: the next start goes on
            waiting = {
                "index": index,
                "why": USAGE_LIMIT,
                "resume_after": line["resume_after"],
                "word_helps": False,
            }
        return RoundWaits("waiting_for_limit", held.round_id, waiting)
    if step == "wait_for_a_person":
        ledger.add({"kind": "credential", **spent, READ: READ_RECORD})
        _move_or_stop(trial, held, session, trial_dir, working)
        return RoundWaits(
            "waiting_for_a_person", held.round_id, {"index": index, "why": CREDENTIAL_REFUSED}
        )
    if step == "once_more":
        delays = trial.config.bounds.infra_retry_delays_s
        delay = delays[0] if delays else 0.0
        ledger.add({"kind": "machine", **spent, READ: READ_RECORD, "delay_s": delay})
        _move_or_stop(trial, held, session, trial_dir, working)
        # Only a session the machine ended is run again, once its trial is out.
        held.sleep(delay)
        return "again"
    scored = _scored(trial, held, record, harness)
    found = differences(
        run_dir,
        work,
        role=held.role,
        task=task,
        record_dir=harness,
        # The pair's own total is read again from its run; a cap the rule took is held as taken.
        cap=trial.cap if trial.no_figure else None,
    )
    allowed = DEVELOPMENT_DIFFERENCES if held.development else frozenset()
    if end == "machine" and not answering_models(read_captured(stream).answered):
        # No model answered: the machine's end, as it was on the first go; there is no
        # model to hold to the pin, and the trial is recorded unscored, never a stop.
        allowed |= {"answered_by"}
    named = sorted({f.split(":", 1)[0] for f in found} - allowed)
    # Before each line below that names the session's step: a session stopped on an error once
    # its score was written, read again from its files, is past that error where its step is
    # named, so the stop stands no more and the entry stands as that line leaves it.
    if named:
        _stop_settled(trial, held, session)
        ledger.add(
            {
                "kind": "stopped",
                "index": index,
                "session": session,
                "because": "pair",
                "fields": named,
                # Named only from a record that was read and says no canary and no halt.
                READ: READ_RECORD,
            }
        )
        _move_or_stop(trial, held, session, trial_dir, working)
        raise _pair_differs(index, named)
    these = pin_set(record["pins"])
    if held.pins is not None and these != held.pins:
        _stop_settled(trial, held, session)
        ledger.add(
            {
                "kind": "stopped",
                "index": index,
                "session": session,
                "because": "pins",
                READ: READ_RECORD,
            }
        )
        _move_or_stop(trial, held, session, trial_dir, working)
        msg = "the round's trials ran under different pins; no one baseline holds them"
        raise BaselineError(
            msg, entry=str(index), refused_because="pins_differ", session_started="true"
        )
    line_of = trial_line(
        trial,
        held.role,
        record,
        stream,
        held.prices,
        scored,
        unscored=end == "machine",
        dropped=dropped_sessions(ledger.of(index)),
    )
    _stop_settled(trial, held, session)
    ledger.add({"kind": "moving", "index": index, "session": session})
    _move_or_stop(trial, held, session, trial_dir, working)
    _record_line(trial, held, line_of, session)
    if held.pins is None:
        held.pins = these
    return record, session


def _scored(
    trial: Planned, held: _Round, record: Mapping[str, Any], harness: Path
) -> Mapping[str, Any] | None:
    """The session's score: the one its harness directory holds, or scored now and written."""
    if record.get("answer") != "found":
        return None
    kept = harness / SCORE
    if os.path.lexists(kept):
        found: Mapping[str, Any] = json.loads(
            read_beneath(harness, (SCORE,), limit=MAX_SESSION_FILE_BYTES)
        )
        return found
    scored = held.score(trial.task, harness / "answer" / trial.task.answer.path)
    write_new(kept, canonical_json(dict(scored)))
    return scored


def _finish_recorded(trial: Planned, held: _Round, session: int) -> Ended:
    """Record a trial whose ``moving`` line was written, from the files it was moved with."""
    kept = held.kept(trial, session)
    record = read_record(kept / HARNESS)
    stream = kept / PLACE / "session" / "stdout.jsonl"
    end, _ = machine_end(record, stream, trial.task, at_the_clock=held.ledger.at_the_clock())
    scored = _scored(trial, held, record, kept / HARNESS)
    line = trial_line(
        trial,
        held.role,
        record,
        stream,
        held.prices,
        scored,
        unscored=end == "machine",
        dropped=dropped_sessions(held.ledger.of(trial.index)),
    )
    _record_line(trial, held, line, session)
    if held.pins is None:
        held.pins = pin_set(record["pins"])
    return record, session


def _record_line(
    trial: Planned, held: _Round, line: TrialRecord | ExcludedTrial, session: int
) -> None:
    """Append the trial's line to its tier's records, then its ``recorded`` ledger line.

    Each place's records hold one line per entry the ledger records there, in that order. A
    line the ledger does not name yet is this entry's, written before a kill: it is kept where
    it is the line the files give, a line a kill cut is dropped (a ``cut`` line), and any other
    line refuses.

    Raises:
        BaselineError: the records hold lines the ledger does not account for
            (``records_differ``).
    """
    protected = trial.tier in PROTECTED_TIERS
    path = (held.protected_root if protected else held.out) / TRIALS
    here = sum(
        1
        for done in held.ledger.recorded()
        if (held.by_index[int(done["index"])].tier in PROTECTED_TIERS) == protected
    )
    written: list[Any] = []
    if path.exists():
        cut = _drop_a_cut_line(path)
        if cut:
            held.ledger.add(
                {
                    "kind": "cut",
                    "file": "protected" if protected else "visible",
                    "bytes": len(cut),
                    "sha256": hashlib.sha256(cut).hexdigest(),
                }
            )
        written = [json.loads(text) for text in path.read_text(encoding="utf-8").splitlines()]
    again = line.model_dump(mode="json")
    if len(written) == here + 1 and "dropped" not in written[-1]:
        again.pop("dropped", None)  # written before it was stated: the rest is held as it was
    if len(written) == here + 1 and written[-1] == again:
        pass  # written before a kill, and the line the files give: kept
    elif len(written) == here:
        _append(path, line)
    else:
        msg = (
            "the round's trial records hold a line its ledger does not account for; a person "
            "must look"
        )
        raise BaselineError(
            msg, entry=str(trial.index), refused_because="records_differ", session_started="true"
        )
    held.ledger.add({"kind": "recorded", "index": trial.index, "session": session})


def _finish(
    trial_dir: Path,
    working: Path,
    protected_root: Path | None,
    out: Path,
    name: str,
    *,
    checked: Callable[[], None] | None = None,
    copied: Callable[[], None] | None = None,
    copying: Callable[[str], None] | None = None,
    keep: bool = False,
) -> None:
    """Move a finished trial out of the work root, then clear its record of work.

    Once every entry of its directory is one the withheld-file tripwire accepts
    (:func:`.secured.clear_for_withholding`, what was changed recorded in its harness's
    directory): a protected trial beneath the withheld root, a visible one beneath the round's
    directory, each held out from later sessions; and then ``checked``. With ``keep`` the
    record of work stays however the move and its check read, so nothing starts on the store
    until a person has looked and removed it.

    Raises:
        BaselineError: the directory could not be cleared (``place_not_cleared``), holds a
            file with a name outside it (``name_outside_the_place``) or could not be moved: the
            trial is where it ran, with its record; or ``checked`` refused: the trial is moved
            and its record of work kept, so nothing starts on the store until a person has
            looked.
    """
    try:
        clear_for_withholding(trial_dir, trial_dir / HARNESS / CLEARED)
    except NameOutsideThePlace as exc:
        # Never removed, never moved: the other name may be a file the session was withheld,
        # read here by this one. Said by count; the record of the clearing holds where.
        msg = (
            f"{exc}, which the clearing never removes: the other name may be a file the session "
            "was withheld, which it could read by the name in its place; the trial is left in "
            "the store's work root with its record, the round stops, and the trial is never run "
            "once more, until a person has looked"
        )
        raise BaselineError(
            msg, refused_because=OUTSIDE, found=str(exc.files), names=str(exc.names)
        ) from None
    except PlaceNotCleared as exc:
        msg = (
            "a trial's directory could not be made what the withheld-file tripwire accepts: "
            f"{exc}; it is left in the store's work root with its record"
        )
        raise BaselineError(msg, refused_because="place_not_cleared") from None
    if protected_root is not None:
        _secure(trial_dir, protected_root / name)
    else:
        _move_out(trial_dir, out / WORK, name, copied, copying)
    if checked is not None:
        checked()
    if not keep:
        working.unlink(missing_ok=True)


def _move_out(
    trial_dir: Path,
    work: Path,
    name: str,
    copied: Callable[[], None] | None = None,
    copying: Callable[[str], None] | None = None,
) -> None:
    """Move a visible trial's whole directory to ``work/name``, made new, nothing followed.

    The destination is made first, so one already there refuses the move; the directory is then
    renamed over that empty one, which only an empty directory lets happen. Across filesystems
    it is copied (:func:`_copy_tree`, at most :data:`MAX_COPY_DEPTH` deep) and removed only once
    the copy is whole and ``copied`` has said so: from then on the copy is the trial, and a
    removal cut short is finished, never the copy made again from what is left
    (:func:`_move_again`). Whatever stops a move, what it made is removed and the trial is left
    where it ran; an interrupt or an exit is then raised on as it came.

    Raises:
        BaselineError: the move failed or was refused; it names no path.
    """
    try:
        os.mkdir(work, 0o700)
    except FileExistsError:
        pass
    except OSError as exc:
        msg = "the round's directory for its finished trials cannot be made"
        raise BaselineError(msg, refused_because="move", error=str(exc.strerror)) from None
    if not stat.S_ISDIR(os.lstat(work).st_mode):
        msg = "the round's directory for its finished trials is not a directory"
        raise BaselineError(msg, refused_because="move")
    destination = work / name
    try:
        os.mkdir(destination, 0o700)
    except OSError as exc:
        msg = "a visible trial's place beneath the round's directory is taken or cannot be made"
        raise BaselineError(msg, refused_because="move", error=str(exc.strerror)) from None
    # What lands at ``work/<name>/place`` is session-made content, cleared of what the tripwire
    # refuses (:func:`_finish`); a link made since is made again as a link, never followed, as a
    # rename on one filesystem carries it, and the check after the move stops the round on it.
    # The harness never reads it by path and never gives it to git. Whoever reads it later reads
    # files a session could have shaped.
    try:
        try:
            os.rename(trial_dir, destination)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            if copying is not None:
                # Before anything is copied: what the trial is, for a resume to hold both
                # copies to if a kill leaves two.
                copying(_manifest_sha256(_manifest(trial_dir)))
            _copy_tree(trial_dir, destination)
        else:
            return
    except BaseException as exc:
        # Any failure of the move, not only the filesystem's or a refused file's (a recursion or
        # memory limit, an interrupt): what it made beneath the round's directory is removed and
        # the trial stays in the work root with its record.
        shutil.rmtree(destination, ignore_errors=True)
        if not isinstance(exc, Exception) or isinstance(exc, BaselineError):
            # An interrupt or an exit stops the round as it would at any other step; so does
            # the round's own refusal (the manifest's line could not be written), by its name.
            raise
        msg = "a visible trial could not be moved beneath the round's directory; it is left "
        msg += "in the store's work root with its record"
        raise BaselineError(msg, refused_because="move", error=_why_not_moved(exc)) from None
    # Outside what removes a failed copy: once this line may be on the ledger the copy is kept,
    # so a line that says it never stands over a copy that was taken away again.
    if copied is not None:
        copied()
    try:
        shutil.rmtree(trial_dir)
    except OSError as exc:
        msg = "a visible trial was copied beneath the round's directory, but its directory in "
        msg += "the store's work root could not be removed; it is left there with its record"
        raise BaselineError(msg, refused_because="move", error=str(exc.strerror)) from None


def _why_not_moved(exc: Exception) -> str:
    """What a failed move's refusal says of its cause: a kind or the filesystem's words, no path."""
    if isinstance(exc, FileRefused):
        return exc.kind
    if isinstance(exc, _TooDeep):
        return "too_deep"
    if isinstance(exc, OSError):
        return str(exc.strerror)
    return type(exc).__name__  # its message may carry a path; its kind is enough


#: Opening a directory to walk it: never through a link.
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC

#: How many directories deep beneath a trial's directory the copy across filesystems goes;
#: a deeper one refuses the move. What the harness itself leaves there (the place's worktree,
#: the role's python environment, the session's records) lies well under 32 levels; 64 keeps a
#: margin over that for what a session makes, while the walk holds at most two descriptors per
#: level (128 at most, half of the smallest usual per-process limit, 256) and a session's
#: ``mkdir x; cd x`` loop cannot make it exhaust descriptors, memory or a recursion limit. A
#: rename on one filesystem moves the tree whole, at any depth, and needs no bound.
MAX_COPY_DEPTH = 64


class _TooDeep(Exception):  # noqa: N818 - a refusal, as FileRefused is
    """A directory beneath a trial lies deeper than :data:`MAX_COPY_DEPTH`."""


@dataclass
class _Level:
    """One directory on the copy's way down: its names beneath the source, both descriptors."""

    names: tuple[str, ...]
    source_fd: int
    destination_fd: int
    #: Its entries not yet copied, the next one last.
    left: list[tuple[str, int]]


def _entries(directory_fd: int) -> list[tuple[str, int]]:
    """A directory's entries and their modes, never following a link; the first name last."""
    with os.scandir(directory_fd) as entries:
        return sorted(
            ((e.name, e.stat(follow_symlinks=False).st_mode) for e in entries), reverse=True
        )


def _copy_tree(source: Path, destination: Path) -> None:
    """Copy everything beneath ``source`` into the empty directory ``destination``.

    Walked without recursion, one directory at a time, at most :data:`MAX_COPY_DEPTH` deep;
    each directory opened from its parent's descriptor without following a link, and held open
    only while the walk is beneath it. Each regular file is read as a session's files are read
    (:func:`.session_files.open_beneath`, under the session file bound) and written as a new
    file; a link is made again as the link it is, never followed; anything else is refused.

    Raises:
        FileRefused: an entry is neither a directory, a regular file with one name nor a link,
            or a file is larger than the bound.
        _TooDeep: a directory lies deeper than the bound.
        OSError: the filesystem refused a step.
    """
    opened: list[int] = []  # every descriptor the walk holds, in the order opened
    try:
        opened.append(os.open(source, _DIRECTORY))
        opened.append(os.open(destination, _DIRECTORY))
        way = [_Level((), opened[0], opened[1], _entries(opened[0]))]
        while way:
            level = way[-1]
            if not level.left:
                way.pop()
                os.close(opened.pop())  # its destination's descriptor, then its source's
                os.close(opened.pop())
                continue
            name, mode = level.left.pop()
            names = (*level.names, name)
            if stat.S_ISDIR(mode):
                if len(names) > MAX_COPY_DEPTH:
                    raise _TooDeep
                os.mkdir(name, 0o700, dir_fd=level.destination_fd)
                opened.append(os.open(name, _DIRECTORY, dir_fd=level.source_fd))
                opened.append(os.open(name, _DIRECTORY, dir_fd=level.destination_fd))
                way.append(_Level(names, opened[-2], opened[-1], _entries(opened[-2])))
            else:
                _copy_entry(source, names, mode, level.source_fd, level.destination_fd)
    finally:
        for fd in reversed(opened):
            os.close(fd)


def _copy_entry(
    anchor: Path, names: tuple[str, ...], mode: int, source_fd: int, destination_fd: int
) -> None:
    """Copy the one entry ``names`` beneath ``anchor`` that is not a directory, or refuse it."""
    name = names[-1]
    if stat.S_ISLNK(mode):
        os.symlink(os.readlink(name, dir_fd=source_fd), name, dir_fd=destination_fd)
    elif stat.S_ISREG(mode):
        fd = open_beneath(anchor, names)
        try:
            data = read_bounded(fd, MAX_SESSION_FILE_BYTES)
            kept = os.fstat(fd).st_mode & 0o700
        finally:
            os.close(fd)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        out = os.open(name, flags, kept | 0o600, dir_fd=destination_fd)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(out, view) :]
        finally:
            os.close(out)
    else:
        raise FileRefused("not_a_file", "neither a directory, a regular file nor a link")
