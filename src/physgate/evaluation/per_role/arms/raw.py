"""The raw arm: one Claude Code session on what the task gives, and nothing of the harness.

The arm the harness is measured against (ARCH-143). It is invoked exactly as a role
session is (the same binary, model, effort, output-token limit, reasoning display, tools,
interpreter, tool environment, tool servers and OS layer, the same isolated environment), with
two differences only: its
prompt is what a session is given for the task (:func:`.tiers.issued.issued_text`: its brief,
the values it gives and where its answer goes), the same bytes as the harness trial's brief
file, and its hooks are the ``baseline`` profile,
which keeps the held-out tier and the frozen experiments from it and nothing else of the
harness. It may use git in its own work area.

**Its budget** is the harness arm's: the run's total tokens on the same task and trial,
every class counted (input, cache writes, cache reads, output). A watcher reads the
session's stream as it is written, counts each message's final usage once as the run's own
accounting does, and stops the session when the count passes the cap. Usage is known per
message, so the session can pass the cap by at most the message in flight; the count it
reached is recorded, never trimmed.

**Its turn and wall-clock bounds** are a role session's, times the harness's repair budget: a
fixed multiplier, recorded as the arm's one intended difference in its bounds and compared as
such. It is an assumption, not a proof that neither bound binds before the cap: one harness run
can give a role more sessions than the budget (attempts past it, infrastructure retries, several
subtasks of the same role), so a long raw session can meet its turn or clock bound first. Such
an end is the arm's own spending (``wall_clock``), recorded, never trimmed or re-run.

**Its tools** are the harness run's: the tool environment the run recorded, held before the
session and scanned again after it as a role session's is, with its programs first on the
session's search path and its roots read and run but written by no tool; and the servers the
run recorded for the raw agent's profile, offered only where the OS layer contains them.

What the session left is kept as sealed evidence: its stream, its answer, its end and a
record of every pin the comparison with the harness arm is held to. What is not kept is the
hook sentinel's record of the protected paths, which names every entry beneath the withheld
roots: it is removed with the credential once the end check has read it.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from physgate.evaluation.per_role.answer import MAX_ANSWER_BYTES
from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers.issued import issued_sha256, issued_text
from physgate.evaluation.tiers.task import Task
from physgate.hooks.config import SessionConfig
from physgate.hooks.sentinel import LINKED as SENTINEL_LINKED
from physgate.hooks.settings import session_tool_search
from physgate.hooks.state import LOG_NAME
from physgate.orchestrator.accounting import settle
from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.canaries import canary_seen
from physgate.orchestrator.credentials import (
    Credential,
    open_in_session,
    remove_secrets,
    write_key_helper,
    write_login,
)
from physgate.orchestrator.decompose import read_stream
from physgate.orchestrator.dispatch import (
    check_after_stop,
    harness_protection,
    mark_shown,
    read_captured,
    read_session_file,
    read_shown,
    read_stream_file,
    redact,
    review_material_seen,
    runtime_git_paths,
    runtime_paths,
    session_end_command,
    spawn_held,
    write_record,
)
from physgate.orchestrator.exceptions import InvocationError, RunConfigError
from physgate.orchestrator.invocation import (
    NO_TOOL_SERVERS,
    isolated_env,
    role_argv,
    session_python_bytecode,
)
from physgate.orchestrator.managed import answering_models
from physgate.orchestrator.processes import (
    Proc,
    kill_own,
    signal_if_same,
    started_at,
    stop_tree,
    table,
    tree,
)
from physgate.orchestrator.protocols import MessageUsage
from physgate.orchestrator.role_python import RolePython, session_bin
from physgate.orchestrator.run_config import (
    Effort,
    HarnessState,
    Network,
    RunBounds,
    ThinkingDisplay,
    ToolServers,
    endpoint_of,
    harness_root,
)
from physgate.orchestrator.session_files import FileRefused, read_beneath
from physgate.orchestrator.stop_signals import CredentialSite, credential_places
from physgate.orchestrator.tool_environment import (
    changed_while_running,
    forbidden_places,
    hold_before_session,
    profile_launches,
    series_environment,
    session_environment,
    wire_session,
)
from physgate.oslayer.containment import (
    ContainmentError,
    ServerLaunch,
    contained_servers,
    wrappers,
)
from physgate.oslayer.probe import Absent, Present
from physgate.oslayer.session_temp import make_session_temp
from physgate.reviewers.ending import SWEEPS, SessionEnd, await_session
from physgate.toolenv.record import ToolEnvironment

#: How often the watcher reads the stream.
WATCH_S = 0.5
#: The longest the cap may go without a completed reading of the stream: ten readings. A
#: watch that has not read the stream in this long has stopped counting, whether it is stuck
#: in a reading, behind, or gone, and the session is stopped (``watch_stalled``).
HEARTBEAT_S = 5.0
#: The longest a session may run with no stream to count: a session whose stream has not
#: appeared this long after the watch started is stopped (``no_stream``).
NO_STREAM_S = 10.0
#: The longest one call of the checkpoint may run. It runs on a thread of its own, so a slow
#: call never delays the cap; a call past this has hung, and the session is stopped
#: (``watch_stalled``). The bound is on one call, and one call of an author's checkpoint
#: scores every task that changed since the last, seconds each: a burst of tasks written
#: between two readings, or a scorer slowed by contention for the interpreter, can pass it on
#: a sound session. That stall is false, and it fails closed: the session is stopped and none
#: of its tasks is pooled; nothing runs on uncounted.
CHECKPOINT_S = 120.0
#: The ends at which the watch could not hold the session to its cap: what the session did
#: was not counted as the watch meant it to be, and what it made is not taken.
WATCH_FAILURES = frozenset({"watch_failed", "watch_stalled", "no_stream"})
#: The token ceiling the hook installer requires. The raw agent loads nothing always, so it
#: never binds; the token cap is the watcher's.
NO_ALWAYS_LOADED_CEILING = 1_000_000


class RawArmError(PerRoleError):
    """The raw arm could not be set up or run as asked."""


@dataclass(frozen=True)
class RawSetup:
    """Every pin of the raw arm, each the same as the harness arm's role sessions'."""

    binary: str
    claude_version: str
    model: str
    effort: Effort
    max_output_tokens: int
    thinking_display: ThinkingDisplay
    #: A role session's bounds; the raw arm's are these times the repair budget.
    bounds: RunBounds
    credential: Credential
    base_url: str | None
    install_bin: Path
    role_python: RolePython | None
    held_out: tuple[str, ...]
    held_out_canaries: tuple[str, ...]
    network: Network
    os_layer: Present | Absent
    #: Further places withheld from the session's file tools and its shell, without the
    #: held-out tier's tripwire (which refuses every call where any file has a second
    #: name): what a task author must not read beyond the tier, such as the user's home.
    #: Empty for the raw arm, which is held to the harness arm's pins.
    withheld_reads: tuple[str, ...] = ()
    #: Places no tool of the session writes, by the file tools, the shell or the OS layer,
    #: but for ``writable_within`` beneath them: a blind check's whole tier-set store, but its
    #: own directory there. Empty for the raw arm.
    write_protected: tuple[str, ...] = ()
    writable_within: tuple[str, ...] = ()
    #: The tool environment the harness run recorded: the session reads and runs it, writes
    #: none of it, and finds its programs first on its search path. ``None`` where the run
    #: named none.
    tool_environment: ToolEnvironment | None = None
    #: The tool servers the harness run recorded. The session is offered those of the raw
    #: agent's profile (``baseline``), started from :attr:`tool_environment`, and only where
    #: the OS layer contains them, as a role session is offered the role profile's.
    tool_servers: ToolServers | None = None
    #: The session's own directory where it lies inside a held-out root: a protected trial's,
    #: made in the store's work root, which every run withholds. It alone is taken out of the
    #: held-out roots for this session (:func:`held_out_but`), as a blind check's own work is;
    #: every other place they hold stays withheld. ``None`` where the session works outside
    #: every held-out root. ``held_out`` stays the run's list, held equal to the harness's.
    held_out_carved: str | None = None
    #: Further places withheld from this session on top of the run's roots, made after the
    #: harness run ended: a baseline round's own directory, where its finished trials and its
    #: records lie. ``held_out`` stays the run's list, held equal to the harness's.
    held_out_also: tuple[str, ...] = ()
    #: The digests of the harness run's held-out roots, as its record holds them: what names
    #: the versions this session's stream would expose. Recorded beside the pins, not among
    #: them; empty where the session is no raw arm of a run.
    held_out_sha256: tuple[str, ...] = ()
    #: Roots withheld from the session whole, by rule, but for its own place there (the
    #: directory holding its worktree) where one holds it: a blind check's store, and a harness
    #: run's run roots (``withheld_whole`` of its record), where the round's harness runs lie,
    #: which hold none of the place and are withheld with nothing opened. A protected trial's root
    #: is added from the run's held-out roots that hold ``held_out_carved``. Whatever is made in
    #: such a root after the install is withheld as what was there before (``--withheld-whole``).
    withheld_whole: tuple[str, ...] = ()
    #: The harness checkout the session runs from, as measured where it runs: its commit and
    #: whether it is clean. Recorded among the pins and held to the harness run's own record.
    #: ``None`` where none was measured, which no harness run's checkout equals.
    harness: HarnessState | None = None
    #: Called once the session's process is spawned and still held, before anything of the
    #: session runs and before its process facts are written: the caller's own record that a
    #: session is about to leave its hold. Where it raises, the held process is stopped, having
    #: run nothing, and the error is raised on. Not a pin, and never compared.
    before_release: Callable[[], None] | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        """Refuse servers without the environment they start from, as a run's record does."""
        if self.tool_servers is not None and self.tool_environment is None:
            msg = "tool servers start from a tool environment, and the raw arm is given none"
            raise RawArmError(msg)


def spent(
    # The binary's result object: an untyped boundary, only its totals are read.
    result: Mapping[str, Any] | None,
    usages: Iterable[MessageUsage],
) -> tuple[int, int]:
    """The tokens the run's account counts of these lines, and those of cut responses it omits.

    Counted as the harness run's account counts its own (:func:`.accounting.settle`), so the
    raw session's record is in the same tokens the cap is a total of: a response the binary cut
    short is counted where the binary's totals count it, and is the second figure where they
    leave it out or there are no totals. The watch that holds the session to the cap counts
    every line instead (:func:`stream_total`).
    """
    lines = settle(result, usages)
    return (
        sum(m.usage.total() for m in lines if m.counted),
        sum(m.usage.total() for m in lines if not m.counted),
    )


def server_launches_for(setup: RawSetup) -> tuple[ServerLaunch, ...]:
    """How the raw agent's tool servers start, from the setup's records and the register.

    The role sessions' come from the same records by the same code, each its own profile's.

    Raises:
        RawArmError: the register or the bound on an answer is not the one recorded, or a
            server cannot be started from the recorded environment.
    """
    try:
        return profile_launches(setup.tool_servers, setup.tool_environment, "baseline")
    except RunConfigError as exc:
        raise RawArmError(str(exc)) from exc


def offered_servers(setup: RawSetup, temp: Path | None) -> tuple[str, ...]:
    """The servers the raw session is offered by name: none without the OS layer (``temp``)."""
    if setup.tool_servers is None or setup.tool_environment is None or temp is None:
        return ()
    return tuple(setup.tool_servers.profiles.get("baseline", ()))


def contained_servers_for(
    setup: RawSetup,
    launches: tuple[ServerLaunch, ...],
    config_file: Path,
    sdir: Path,
    own_temp: Path | None,
    env: dict[str, str],
) -> tuple[str, tuple[str, ...]]:
    """The session's tool-server configuration, and the wrappers its servers may name.

    As a role session's: none without the OS layer, which alone contains a server the binary
    starts; each server's rules come from the session's own configuration, as installed.

    Raises:
        RawArmError: a server cannot be contained here, so the session is not started.
    """
    if not launches or not isinstance(setup.os_layer, Present):
        return NO_TOOL_SERVERS, ()
    if own_temp is None:
        msg = "a session offered tool servers needs a temporary directory of its own for them"
        raise RawArmError(msg)
    platform = sys.platform
    bwrap = shutil.which("bwrap", path=env["PATH"]) if platform.startswith("linux") else None
    config = SessionConfig.model_validate_json(config_file.read_bytes())
    try:
        servers = contained_servers(
            config,
            launches,
            platform=platform,
            temp_dir=own_temp,
            profiles_dir=sdir / "servers",
            bwrap=bwrap,
        )
    except ContainmentError as exc:
        msg = "a tool server cannot be contained here, so the session is not started"
        raise RawArmError(msg, error=str(exc)) from exc
    return servers, wrappers(platform, bwrap)


def hold_tools(setup: RawSetup, work: Path) -> str | None:
    """Hold the setup's tool environment to its record; the scan to hold it to after the session.

    Measured in full, as a run's first session's is, before anything of the session exists, in
    none of the places a run's environment may not lie in (the raw arm's own directory among
    them). ``None`` with no environment.

    Raises:
        RawArmError: the environment is not the recorded one, or lies where it may not.
    """
    if setup.tool_environment is None:
        return None
    try:
        return hold_before_session(
            setup.tool_environment,
            None,
            forbidden=forbidden_places(
                harness=harness_root(),
                install=setup.install_bin.parent.parent,
                run_dir=work,
                target=None,
            ),
        )
    except InvocationError as exc:
        raise RawArmError(str(exc)) from exc


def stream_total(stream: Path) -> int:
    """Every token the stream's messages started or ended with so far, each message once.

    Read as every session file is (:func:`read_session_file`): a link, a pipe or a file with
    another link at the stream's name raises, and the watch stops the session for it.

    Every line is counted, a response the binary cut short included, with a result or without:
    the cap fails closed. While the session runs there is no result, so nothing yet says
    whether the binary's totals will count a cut response; a watch that left it out until then
    would let the session run past its cap. The session's record counts as the run's account
    does (:func:`spent`); the cap may so stop a session a few cut tokens early, never late.
    """
    text = read_session_file(stream).decode("utf-8", errors="replace")
    _, usages, _ = read_stream(text)
    return sum(m.usage.total() for m in usages)


#: A checkpoint the watch asks at each reading, given the tokens spent so far: a reason to
#: stop the session now, or ``None`` to let it run on. The raw arm has none: its only
#: bound is the cap. A task author has one, on how its tasks keep pace with its spending.
Checkpoint = Callable[[int], str | None]


class BudgetWatch:
    """Threads that stop the session once its stream's token count passes the cap, failing closed.

    The cap is only as good as its counting, so every way the counting can stop stops the
    session too, and the first reason is kept in :attr:`end`:

    - ``budget_exhausted``: the count passed the cap; :attr:`exhausted_at` holds it;
    - a reason the ``check`` returned; :attr:`stopped_for` holds it with the count then;
    - ``watch_failed``: a reading of the stream or the checkpoint raised; :attr:`failure`
      says what;
    - ``watch_stalled``: no reading completed within :data:`HEARTBEAT_S`, a checkpoint call
      ran past :data:`CHECKPOINT_S`, or a watch thread is gone while the session runs;
    - ``no_stream``: the stream had not appeared :data:`NO_STREAM_S` after the start.

    The last three are :data:`WATCH_FAILURES`. A session that ends by itself as the guard
    looks keeps its own end.

    Three threads: the reader counts the stream every :data:`WATCH_S`; the checkpoint, when
    there is one, is asked with the latest count, on a thread of its own, so a slow check
    never delays the count the cap is held to; a guard holds both to their heartbeat and
    stops the session for them when they cannot. A stop that fails kills the session's
    process group instead, and :attr:`stop_error` says why the stop failed; the result of
    such a session is refused (:func:`require_stopped`).
    """

    def __init__(
        self,
        stream: Path,
        cap: int,
        process: subprocess.Popen[bytes],
        started: str,
        check: Checkpoint | None = None,
    ):
        """Watch ``stream``; stop ``process`` (started at ``started``) past ``cap`` tokens."""
        self.stream, self.cap = stream, cap
        self._process, self._started = process, started
        self._check = check
        self.exhausted_at: int | None = None
        self.stopped_for: tuple[str, int] | None = None
        self.end: str | None = None
        self.failure: str | None = None
        self.stop_error: str | None = None
        self._total = 0
        self._since = time.monotonic()
        self._last_read = self._since
        #: When the checkpoint's call in progress began; ``None`` between calls.
        self._asking_since: float | None = None
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._checker = threading.Thread(target=self._ask, daemon=True)
        self._guard = threading.Thread(target=self._hold, daemon=True)

    def start(self) -> None:
        """Begin watching."""
        self._since = self._last_read = time.monotonic()
        self._reader.start()
        if self._check is not None:
            self._checker.start()
        self._guard.start()

    def stop(self) -> None:
        """Stop watching, once the session has ended.

        A thread stuck in a reading is not waited for beyond a heartbeat: the session it
        watched has ended, and the thread is a daemon.
        """
        self._done.set()
        for thread in (self._reader, self._checker, self._guard):
            if thread.is_alive():
                thread.join(timeout=HEARTBEAT_S)

    # -------------------------------------------------------------------- the threads

    def _read(self) -> None:
        try:
            self._read_loop()
        except Exception as exc:  # noqa: BLE001 - a watch that cannot count stops the session
            self._stop("watch_failed", failure=f"reading the stream: {exc!r}")

    def _read_loop(self) -> None:
        while not self._done.wait(WATCH_S):
            if self._process.poll() is not None:
                return
            if not self.stream.exists():
                # A look that found nothing yet is a completed reading too: the guard holds a
                # stream that never appears to a bound of its own.
                with self._lock:
                    self._last_read = time.monotonic()
                continue
            total = stream_total(self.stream)
            with self._lock:
                self._total, self._last_read = total, time.monotonic()
            if total > self.cap:
                self.exhausted_at = total
                self._stop("budget_exhausted")
                return

    def _ask(self) -> None:
        assert self._check is not None  # started only with a checkpoint
        try:
            while not self._done.wait(WATCH_S):
                if self._process.poll() is not None:
                    return
                with self._lock:
                    total, self._asking_since = self._total, time.monotonic()
                reason = self._check(total)
                with self._lock:
                    self._asking_since = None
                if reason is not None:
                    self.stopped_for = (reason, total)
                    self._stop(reason)
                    return
        except Exception as exc:  # noqa: BLE001 - a checkpoint that raises stops the session
            self._stop("watch_failed", failure=f"the checkpoint: {exc!r}")

    def _hold(self) -> None:
        try:
            self._hold_loop()
        except Exception as exc:  # noqa: BLE001 - a guard that cannot look stops the session
            self._stop("watch_failed", failure=f"the guard: {exc!r}")

    def _hold_loop(self) -> None:
        while not self._done.wait(WATCH_S):
            if self._process.poll() is not None or self.end is not None:
                return
            now = time.monotonic()
            with self._lock:
                last_read, asking_since = self._last_read, self._asking_since
            if asking_since is not None and now - asking_since > CHECKPOINT_S:
                self._stall("watch_stalled")
                return
            if not self.stream.exists():
                if now - self._since > NO_STREAM_S:
                    self._stall("no_stream")
                    return
                continue
            gone = not self._reader.is_alive() or (
                self._check is not None and not self._checker.is_alive()
            )
            if gone or now - last_read > HEARTBEAT_S:
                self._stall("watch_stalled")
                return

    def _stall(self, end: str) -> None:
        """Stop the session for ``end``, unless it has ended since the guard looked at it.

        The reader and the checkpoint return once the session has ended, and the guard looks
        at the session before it looks at them: a thread gone, or a bound passed, because the
        session ended in between is no failure of the watch, and the session's own end stands.
        """
        if self._process.poll() is None:
            self._stop(end)

    # ---------------------------------------------------------------------- the stop

    def _stop(self, end: str, *, failure: str | None = None) -> None:
        """Stop the session for ``end``, once: the first reason is the one recorded."""
        with self._lock:
            if self.end is not None:
                return
            self.end, self.failure = end, failure
        try:
            stop_tree(self._process.pid, self._started)
        except Exception as exc:  # noqa: BLE001 - recorded; the group is killed instead
            self.stop_error = repr(exc)
            # The dispatcher's kill of a session it spawned leading a group of its own and
            # has not reaped: the group by its id, with no process table. What left the
            # group is not reached, and the result is refused (require_stopped).
            kill_own(self._process)


def held_out_seen(stream: Path, canaries: tuple[str, ...]) -> bool | None:
    """Whether a held-out canary showed in ``stream``; ``None`` with no canary to look for.

    With nothing to look for, nothing in the stream can show a canary, and "not seen" is a
    claim the record cannot make: it is unknown, for the reader of the record to refuse
    where canaries exist.
    """
    if not canaries:
        return None
    # What the scan before the redaction saw, marked in the session's own directory (``_clean``),
    # is shown whatever the redacted stream reads.
    if read_shown(stream.parent)[0]:
        return True
    return review_material_seen(stream, frozenset(canaries)) is not None


#: The decision the hook sentinel logs when its withheld-file check finds an entry it cannot be
#: sure of (:mod:`physgate.hooks.withheld`), and halts on it.
WITHHELD_DECISION = "withheld"


def withheld_halt(state: Path) -> bool | None:
    """Whether a sentinel of the session halted on the withheld-file check, at any point.

    Read from the session's own hook log in ``state``, whole: the check runs at the session's
    start, at its end, at the first hook of any kind, and once more after the stop, and each
    time it finds something it logs that decision and refuses every call from then on. The end
    check after the stop says no more of it than that it refused (a refusal that needs nothing
    more, as a change put back is), so the log's own line is what tells this halt from any
    other. A file with a second name beneath a held-out root can be read by that name, so the
    session may have had held-out material within reach: the record says so, and its reader
    takes the trial for a possible exposure.

    The line is not the only witness, since one append can be lost: the sentinel saves its
    halt in its own record before it writes the line, and a halted sentinel refuses every later
    check in the halt's own words and logs that refusal. So the saved halt is read too (kept
    beside the session's state by its clearing, or still in the sentinel's record), and so is
    that refusal's line. Another hook's refusal of a read of a held-out root is the defence
    working, and is none of these.

    A log that is not there says nothing was found: a session whose hooks refused nothing
    writes none. One that is there and cannot be read (a link, a file with a second name,
    anything that is no regular file, or one past the bound) cannot say, and ``None`` is what a
    record's reader takes for a possible exposure: whatever made it unreadable was written
    where no session may write. A line that is no record is passed over, and the lines around
    it are read.
    """
    # What does not rest on the one line: the sentinel saves its halt before it writes the
    # line, so a line lost (the append failed, the hook died between the two) leaves the saved
    # halt, kept beside the session's state by its clearing (:func:`keep_withheld_halt`) or
    # still in the sentinel's own record where no clearing ran; and a sentinel already halted
    # writes its refusal, in the halt's own words, at every check after.
    kept = _kept_withheld_halt(state.parent)
    saved = saved_withheld_halt(state)
    if kept is True or saved is True:
        return True
    try:
        data = read_session_file(state / LOG_NAME)
    except InvocationError:
        return None
    for line in data.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        if record.get("decision") == WITHHELD_DECISION or _refused_as_halted_on_withheld(record):
            return True
    return None if kept is None or saved is None else False


#: How the sentinel's refusal on the withheld-file check opens, whatever paths it names: the
#: words it saves as its halt and gives at every call from then on.
WITHHELD_REFUSAL = SENTINEL_LINKED.split("{paths}", maxsplit=1)[0]

#: Beside a session's state, once its place is cleared: that its sentinel's own record said it
#: had halted on the withheld-file check, kept before that record is removed.
HALT_KEPT = "withheld_halt.json"


def _refused_as_halted_on_withheld(record: Mapping[str, Any]) -> bool:
    """Whether a hook log's line is the sentinel's own refusal for a halt on the withheld check.

    A sentinel already halted refuses every call in the words it halted with, and logs the
    refusal: the line of hook ``sentinel``, decision ``refuse``, whose reason opens as that
    halt's does. Any other refusal (another hook's, of a read of a held-out root among them, or
    the sentinel's for another halt) is not this one.
    """
    reason = record.get("reason")
    return (
        record.get("hook") == "sentinel"
        and record.get("decision") == "refuse"
        and isinstance(reason, str)
        and reason.startswith(WITHHELD_REFUSAL)
    )


def saved_withheld_halt(state: Path) -> bool | None:
    """Whether a sentinel's own record in ``state`` says it halted on the withheld-file check.

    Each session's sentinel keeps one record (``sessions/<id>/sentinel/baseline.json``), and
    saves its halt there, in the halt's own words, before it logs anything. Read without
    following a link. No record says nothing: a session none of whose hooks ran has none, and
    a cleared session's is gone (:func:`keep_withheld_halt` kept what it said first). ``None``:
    a record is there and cannot be read, so it cannot say.
    """
    try:
        top = open_in_session(state)
    except InvocationError:
        return None
    if top is None:
        return False
    names: list[str] = []
    try:
        sessions = _beneath(top, "sessions")
        if sessions is not None:
            try:
                names = sorted(os.listdir(sessions))
            finally:
                os.close(sessions)
    except (InvocationError, OSError):
        return None
    finally:
        os.close(top)
    said: bool | None = False
    for name in names:
        try:
            data = read_session_file(state / "sessions" / name / "sentinel" / SENTINEL_RECORDS[0])
            if not data:
                continue
            halted = json.loads(data).get("halted")
        except (InvocationError, ValueError, AttributeError):
            said = None
            continue
        if isinstance(halted, str) and halted.startswith(WITHHELD_REFUSAL):
            return True
    return said


def _kept_withheld_halt(sdir: Path) -> bool | None:
    """What a session's clearing kept of its sentinel's halt; ``False`` where it kept nothing.

    A file that is there and does not read as what the clearing writes cannot say (``None``).
    """
    try:
        data = read_session_file(sdir / HALT_KEPT)
    except InvocationError:
        return None
    if not data:
        return None if os.path.lexists(sdir / HALT_KEPT) else False
    try:
        kept = json.loads(data)["withheld_halt"]
    except (ValueError, KeyError, TypeError):
        return None
    return True if kept is True else None


def keep_withheld_halt(sdir: Path) -> None:
    """Keep, beside a session's state, that its sentinel's record says it halted on the check.

    Called before the sentinel's records are removed (:func:`remove_sentinel_records`): the
    record is the one place that holds the halt where its log line was lost. A record that
    cannot be read is kept as one that cannot say. Nothing is written for a session whose
    sentinel did not halt on the check.

    Raises:
        OSError: it could not be written; the caller then leaves the sentinel's records.
    """
    saved = saved_withheld_halt(sdir / "state")
    if saved is False:
        return
    write_record(sdir.parent, sdir.name, {"withheld_halt": saved}, HALT_KEPT)


def require_stopped(watch: BudgetWatch) -> None:
    """Refuse the result of a session the watch could not stop as it meant to.

    Raises:
        RawArmError: the watch's stop of the session failed; its group was killed instead,
            and whatever ran in it after the cap is not accounted for.
    """
    if watch.stop_error is not None:
        msg = (
            f"the session could not be stopped when its watch said ({watch.end}): "
            f"{watch.stop_error}"
        )
        raise RawArmError(msg, end=watch.end or "", stop_error=watch.stop_error)


#: The bounds the raw session runs at a role session's times the repair budget; every other
#: bound it runs as the harness's role sessions do.
MULTIPLIED_BOUNDS = ("session_max_turns", "session_wall_clock_s")


def raw_bounds(bounds: RunBounds) -> tuple[int, float]:
    """The raw session's turn and wall-clock bounds: a role session's, times the repair budget."""
    return bounds.session_max_turns * REPAIR_BUDGET, bounds.session_wall_clock_s * REPAIR_BUDGET


def raw_bound_values(bounds: RunBounds) -> dict[str, Any]:
    """Every field of ``bounds`` as the raw session runs it, read from the bounds' own fields.

    A bound added to the run's bounds is recorded here without a line written for it, so the
    comparison sees it; only :data:`MULTIPLIED_BOUNDS` are multiplied, by name.
    """
    values: dict[str, Any] = bounds.model_dump(mode="json")
    for name in MULTIPLIED_BOUNDS:
        values[name] = values[name] * REPAIR_BUDGET
    return values


def held_out_but(roots: Iterable[str], own: Path) -> tuple[str, ...]:
    """``roots`` with the directory ``own`` taken out: what a session working in ``own`` withholds.

    A root that holds ``own`` is replaced by every entry beside the way down to it, at each level,
    as they are now: ``own`` and the directories above it are not withheld, every other entry
    beneath the root is. A root that does not hold ``own`` is kept as given.

    Raises:
        RawArmError: a root is ``own`` or lies in it, or a level on the way cannot be listed.
    """
    place = Path(os.path.realpath(own))
    kept: set[str] = set()
    for root in roots:
        resolved = Path(os.path.realpath(root))
        if resolved.is_relative_to(place):
            msg = "a held-out root is the session's own directory or lies in it"
            raise RawArmError(msg, root=root)
        if not place.is_relative_to(resolved):
            kept.add(root)
            continue
        here = resolved
        for part in place.relative_to(resolved).parts:
            try:
                names = os.listdir(here)
            except OSError as exc:
                msg = "a held-out root cannot be listed, so what it holds beside the session's own"
                raise RawArmError(msg + " directory cannot be withheld", place=str(here)) from exc
            kept |= {str(here / name) for name in names if name != part}
            here = here / part
    return tuple(sorted(kept))


def _withheld_whole(setup: RawSetup, place: Path) -> tuple[str, ...]:
    """The roots withheld whole from a session whose own place is ``place``, where it really is.

    Those the caller names, and every held-out root of a protected trial that holds its place
    (``held_out_carved``); each named where it really is, as the place is.
    """
    real = Path(os.path.realpath(place))
    roots = list(setup.withheld_whole)
    if setup.held_out_carved is not None:
        roots += [r for r in setup.held_out if real.is_relative_to(os.path.realpath(r))]
    return tuple(dict.fromkeys(os.path.realpath(r) for r in roots))


def _around(roots: Sequence[str], worktree: Path) -> bool:
    """Whether one of ``roots`` (named where it really is) holds the session's place."""
    place = os.path.realpath(worktree.parent)
    return any(place.startswith(root.rstrip("/") + "/") for root in roots)


def _install(
    setup: RawSetup,
    worktree: Path,
    sdir: Path,
    temp: Path | None,
    *,
    own_temp: Path | None = None,
) -> dict[str, Any]:
    held = setup.held_out
    if setup.held_out_carved is not None:
        if os.path.realpath(worktree.parent) != os.path.realpath(setup.held_out_carved):
            msg = "the session works elsewhere than the directory taken out of its held-out roots"
            raise RawArmError(msg, carved=setup.held_out_carved)
        held = held_out_but(setup.held_out, Path(setup.held_out_carved))
    held = (*held, *setup.held_out_also)
    whole = _withheld_whole(setup, worktree.parent)
    state = sdir / "state"
    state.mkdir(mode=0o700, parents=True)
    (sdir / "config").mkdir(mode=0o700, exist_ok=True)
    helper: list[str] = []
    if setup.credential.mode == "api_key":
        helper = [
            "--api-key-helper",
            str(write_key_helper(state, setup.credential.secret, place="raw_session")),
        ]
    argv = [
        str(setup.install_bin),
        "hooks",
        "install",
        "--profile",
        "baseline",
        "--worktree",
        str(worktree),
        "--state-dir",
        str(state),
        "--target",
        str(sdir / "session"),
        "--claude-config-dir",
        str(sdir / "config"),
        "--user-home",
        str(sdir / "home"),
        "--ceiling",
        str(NO_ALWAYS_LOADED_CEILING),
        *helper,
        # The session's own directory, which holds its login, stream, settings and records: no
        # tool of the raw agent reads it, as no role session's reads the run's. A raw session
        # has no run around it, so its own directory is the whole of what there is to name,
        # and the installer refuses a raw-agent session that names none.
        "--sessions-root",
        str(sdir),
        # The harness checkout is protected from the raw agent and its shell reads denied:
        # what it would find there (the knowledge, the rubrics) is the harness's help.
        *harness_protection(),
        *(arg for root in held for arg in ("--held-out", root)),
        # And the roots that hold the session's own place, withheld whole by rule but for that
        # place: an entry made in them after the install, by anything, is on no list above and
        # withheld all the same.
        # A root that holds none of the place (a run root where the harness runs lie) is withheld
        # whole with nothing opened.
        *(arg for root in whole for arg in ("--withheld-whole", root)),
        *(["--own-place", os.path.realpath(worktree.parent)] if _around(whole, worktree) else []),
        *(arg for root in setup.withheld_reads for arg in ("--review-material", root)),
        *(arg for root in setup.write_protected for arg in ("--protect", root)),
        *(arg for place in setup.writable_within for arg in ("--protect-except", place)),
        # The harness run's tool environment: read and run by the session's commands, written
        # by none, as a role session's.
        *(
            arg
            for root in (setup.tool_environment.roots if setup.tool_environment else ())
            for arg in ("--tool-environment-root", root)
        ),
        *(["--os-layer-temp", str(temp)] if temp is not None else []),
        # The raw agent's tool servers: their admitted tools join its closed list. None
        # without the OS layer, which alone contains them.
        *(arg for name in offered_servers(setup, temp) for arg in ("--tool-server", name)),
        # Without the layer the session still keeps its temporary files in a directory of its
        # own, never in the one every session of the user shares.
        *(["--temp", str(own_temp)] if temp is None and own_temp is not None else []),
        # The session is spawned held (the dispatcher's spawn), which exports its pid as the
        # survivor reaper's canary; the installer refuses a reaped session that does not say so.
        "--spawns-with-canary",
        *(
            ["--os-layer-network", setup.network]
            if temp is not None and setup.network != "open"
            else []
        ),
        # The named interpreter, and the programs of the tool environment, are linked in the
        # session's own directory, which the OS layer keeps from shell commands; it is opened.
        *(
            ["--os-layer-readable", str(sdir / "bin")]
            if temp is not None
            and (setup.role_python is not None or setup.tool_environment is not None)
            else []
        ),
    ]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        msg = "the hook installer refused the raw session"
        raise RawArmError(msg, stderr=done.stderr[-600:])
    if setup.credential.mode == "subscription":
        write_login(sdir / "config", setup.credential.secret, place="raw_session")
    installed: dict[str, Any] = json.loads(done.stdout)
    return installed


def _take_answer(
    worktree: Path, task: Task, out: Path, identity: list[tuple[int, int]] | None = None
) -> str:
    """The raw session's answer, copied for the scorer: the file the brief names, as it is.

    The session may be able to rename or replace the directories it works in (the sandbox
    makes its worktree writable and, with it, the directory that holds the worktree; without
    the OS layer nothing stops its shell), so no component of the way down is followed as a
    path: the session's place and the worktree are each opened as a directory without
    following a link and, where ``identity`` says what was made, are the very directories
    the runner made (device and inode); the answer's name (one plain component, by the
    task's own pattern) is opened from the worktree's descriptor without following a link,
    judged from that descriptor (a regular file with no other link, no larger than any answer)
    and read from it (:func:`~physgate.orchestrator.session_files.read_beneath`).
    ``out`` is in a directory the session never had access to, created new there.
    """
    if identity is not None and len(identity) != 2:
        return "not_a_file"  # nothing to hold the directories to: refused, never taken
    place = worktree.parent
    try:
        data = read_beneath(
            place.parent,
            (place.name, worktree.name, task.answer.path),
            limit=MAX_ANSWER_BYTES,
            identity=() if identity is None else (None, *identity),
        )
    except FileRefused as refused:
        return {"absent": "no_answer", "too_large": "too_large"}.get(refused.kind, "not_a_file")
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    made = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(made, data)
    finally:
        os.close(made)
    return "found"


def run_session(
    prompt: str,
    setup: RawSetup,
    work: Path,
    *,
    cap: int,
    files: Mapping[str, bytes] | None = None,
    check: Checkpoint | None = None,
    identity: list[tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """One session on ``prompt``, as the raw arm runs one, in the new directory ``work``.

    The session works in ``work/worktree``; what it leaves there is the caller's to take.
    ``files`` are written into the worktree, by plain name, before the session starts: a
    session given material to read finds it there, never in its prompt, which any process
    of the same user can list. ``check`` is asked at each reading of the stream, with the
    tokens spent so far, and the session is stopped for any reason it returns; that
    reason is then the record's ``end``. ``identity``, given, receives the device and inode of
    ``work`` and of its worktree as they were made, for :func:`_take_answer`.
    Returns the session's record: how it ended, what it spent, and whether a held-out
    canary showed in its stream.

    Raises:
        RawArmError: ``work`` exists, the session could not be set up, its credential could
            not be removed, or its tool environment is not the recorded one before it or
            changed while it ran.
    """
    if work.exists():
        msg = f"{work} exists; each session gets a directory of its own"
        raise RawArmError(msg, work=str(work))
    # Before anything of the session exists: a refusal here leaves nothing behind.
    launches = server_launches_for(setup)
    at_start = hold_tools(setup, work)
    worktree, sdir = work / "worktree", work / "session"
    # Private from the start: the session's credential is written beneath ``sdir``.
    work.mkdir(mode=0o700, parents=True)
    worktree.mkdir(mode=0o700)
    sdir.mkdir(mode=0o700)
    if identity is not None:
        identity.extend((i.st_dev, i.st_ino) for i in (work.stat(), worktree.stat()))
    subprocess.run(["git", "init", "-q"], cwd=worktree, check=True, capture_output=True)
    for name, data in (files or {}).items():
        if "/" in name or name.startswith("."):
            msg = f"{name!r} is not a plain file name for the worktree"
            raise RawArmError(msg, name=name)
        (worktree / name).write_bytes(data)
    session_id = str(uuid.uuid4())
    # As a role session's: a temporary directory of its own, beneath the one parent no other
    # session reads or writes; where the OS layer runs, it is the layer's too.
    try:
        own_temp = make_session_temp()
    except OSError as exc:
        msg = "no temporary directory of the session's own could be made, so none is started"
        raise RawArmError(msg, error=str(exc)) from exc
    temp = own_temp if isinstance(setup.os_layer, Present) else None
    try:
        record = _run(
            prompt,
            setup,
            work,
            worktree,
            sdir,
            session_id,
            temp,
            cap,
            check,
            own_temp=own_temp,
            launches=launches,
        )
    finally:
        shutil.rmtree(own_temp, ignore_errors=True)
    if setup.tool_environment is not None and at_start is not None:
        # Scanned once more: a change now was made while the session ran, by a write no layer
        # refused, and what the session made was not made on the recorded environment.
        changed = changed_while_running(setup.tool_environment, at_start)
        if changed is not None:
            raise RawArmError(changed, work=str(work))
    return record


def run_raw(
    task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
) -> dict[str, Any]:
    """Run the raw arm once on ``task`` in the new directory ``work``; its record.

    ``cap`` is the harness arm's token total on the same task and trial. ``harness`` is an
    existing directory the session was never given: the copied answer (``answer/``) and the
    record (``raw.json``) are written there, so nothing the session leaves in its own place
    can stand where the harness writes. Left out, they are written in ``work``.

    Raises:
        RawArmError: ``work`` exists, the session could not be set up, or its credential
            could not be removed.
        TaskFormatError: the task's values cannot be read as its scorer reads them; refused
            before anything is set up.
    """
    kept = work if harness is None else harness
    made: list[tuple[int, int]] = []
    prompt = issued_text(task)
    record = run_session(prompt, setup, work, cap=cap, identity=made)
    sent = prompt.encode()
    record.update(
        task=task.id,
        # The prompt as the session was given it, by digest and length: beside the pins'
        # ``brief_sha256``, which is the task's computed again, never these bytes. Not a pin:
        # the pair is held to its pins exactly, and a record written before these has neither.
        prompt_sha256=hashlib.sha256(sent).hexdigest(),
        prompt_bytes=len(sent),
        answer=_take_answer(work / "worktree", task, kept / "answer" / task.answer.path, made),
        pins=pins(task, setup),
        # The harness run's held-out digests, which name the versions a canary in this stream
        # exposes; the run's own record, not a pin the pair is held equal on.
        held_out_sha256=list(setup.held_out_sha256),
    )
    write_record(kept.parent, kept.name, record, "raw.json")
    return record


def _run(
    prompt: str,
    setup: RawSetup,
    work: Path,
    worktree: Path,
    sdir: Path,
    session_id: str,
    temp: Path | None,
    cap: int,
    check: Checkpoint | None = None,
    *,
    own_temp: Path | None = None,
    launches: tuple[ServerLaunch, ...] = (),
) -> dict[str, Any]:
    stdout, stderr = sdir / "stdout.jsonl", sdir / "stderr.txt"
    # One boundary from the first write of the credential to its removal: whatever ends
    # the session (an error, a refusal, the clock, the cap, a kill), the cleanup runs.
    try:
        ended, watch, seconds, after = _session(
            prompt,
            setup,
            worktree,
            sdir,
            session_id,
            temp,
            cap,
            check,
            own_temp=own_temp,
            launches=launches,
        )
    finally:
        _clean(work, sdir, setup.credential.secret, (stdout, stderr), setup.held_out_canaries)
    captured = read_captured(stdout)
    end = watch.end or ("wall_clock" if ended.timed_out else "ended")
    tokens, cut_off = spent(captured.result, captured.usage)
    return {
        "session_id": session_id,
        "end": end,
        "exit_code": ended.exit_code,
        "left_running": list(ended.left_running),
        "wall_clock_s": seconds,
        "tokens": tokens,
        # Responses cut short that the binary's totals leave out: in no count, billing unknown.
        "tokens_not_in_binary_totals": cut_off,
        "cap": cap,
        # The models that answered, the binary's own messages (an error's notice) left out by
        # exact name, as the pair check reads them; the sealed stream keeps what it showed.
        "answered_by": answering_models(captured.answered),
        "held_out_seen": held_out_seen(stdout, setup.held_out_canaries),
        "watch_failure": watch.failure,
        "sentinel_after_stop": after.get("refused"),
        # Whether the session's sentinel halted on the withheld-file check, whenever it ran.
        "withheld_halt": withheld_halt(sdir / "state"),
    }


def _session(
    prompt: str,
    setup: RawSetup,
    worktree: Path,
    sdir: Path,
    session_id: str,
    temp: Path | None,
    cap: int,
    checkpoint: Checkpoint | None = None,
    *,
    own_temp: Path | None = None,
    launches: tuple[ServerLaunch, ...] = (),
) -> tuple[SessionEnd, BudgetWatch, float, dict[str, Any]]:
    """Install, spawn, watch and end the raw session; the credential's removal is the caller's."""
    # As a role session's: what the runtime makes is made first, so it is in the record.
    (sdir / "home").mkdir(mode=0o700, exist_ok=True)
    runtime_paths(worktree, sdir / "home")
    # And what this pin's runtime makes in the work area's own git directory, per platform.
    runtime_git_paths(worktree / ".git", setup.claude_version)
    env = isolated_env(
        home=sdir / "home",
        config_dir=sdir / "config",
        binary=setup.binary,
        claude_version=setup.claude_version,
        max_retries=setup.bounds.binary_max_retries,
        max_output_tokens=setup.max_output_tokens,
        base_url=setup.base_url,
        api_key=None,
    )
    recorded_tools = setup.tool_environment
    wired: dict[str, str] = {}
    if recorded_tools is not None:
        # Before the installation, so the OS layer's rules name the directory of the session's
        # programs as it will stand, as a role session's are.
        tools_temp = own_temp if own_temp is not None else temp
        if tools_temp is None:
            msg = "a session on a tool environment needs a temporary directory of its own"
            raise RawArmError(msg)
        try:
            wired = wire_session(
                recorded_tools, bin_dir=sdir / "bin", temp=tools_temp, taken=tuple(env)
            )
        except InvocationError as exc:
            raise RawArmError(str(exc)) from exc
    installed = _install(setup, worktree, sdir, temp, own_temp=own_temp)
    env.update(installed["spawn_env"])
    if recorded_tools is not None:
        try:
            # The environment's interpreter is the session's ``python3``, its programs first.
            env = session_environment(env, wired, sdir / "bin")
            # Its scripts' records name the environment's code by the run's roots and digest.
            env = series_environment(env, recorded_tools)
        except InvocationError as exc:
            raise RawArmError(str(exc)) from exc
    elif setup.role_python is not None:
        env["PATH"] = f"{session_bin(sdir, setup.role_python)}:{env['PATH']}"
    tool_servers, contained_by = contained_servers_for(
        setup,
        launches,
        Path(installed["config"]),
        sdir,
        own_temp if own_temp is not None else temp,
        env,
    )
    max_turns, wall_clock = raw_bounds(setup.bounds)
    argv = role_argv(
        setup.binary,
        prompt=prompt,
        spawn_args=tuple(installed["spawn_args"]),
        model=setup.model,
        session_id=session_id,
        max_turns=max_turns,
        effort=setup.effort,
        thinking_display=setup.thinking_display,
        tool_servers=tool_servers,
        wrappers=contained_by,
    )
    check = session_end_command(Path(installed["settings"]))
    stdout, stderr = sdir / "stdout.jsonl", sdir / "stderr.txt"

    def while_held(pid: int, started: str) -> None:
        # The caller's record first: no process facts, and no session, without it.
        if setup.before_release is not None:
            setup.before_release()
        record = {"pid": pid, "started": started, "session_id": session_id, "kind": "raw"}
        write_record(sdir.parent, sdir.name, record, "process.json")

    began = time.monotonic()
    with stdout.open("wb") as out, stderr.open("wb") as err:
        process, started = spawn_held(
            argv,
            cwd=worktree,
            env=env,
            out=out,
            err=err,
            session_id=session_id,
            on_spawn=None,
            while_held=while_held,
        )
        try:
            watch = BudgetWatch(stdout, cap, process, started, checkpoint)
            watch.start()
            try:
                ended = await_session(process, started, wall_clock)
            finally:
                watch.stop()
        except BaseException:
            # A way out while the session may still run (a watch that cannot start, a wait that
            # fails or is interrupted, a stop signal): it is ended with everything it started
            # and reaped first, so the caller's cleanup never runs beside a living session,
            # whose next hook would take a new record of the protected paths after the old one
            # was removed, and nothing of it lives on to write in a place the caller has read.
            end_with_its_tree(process, started)
            raise
    seconds = time.monotonic() - began
    require_stopped(watch)
    after = check_after_stop(check, session_id, worktree, env, sdir / "state")
    return ended, watch, seconds, after


#: How long the processes a session left have to be gone once they were killed.
TREE_GONE_S = 2.0


def session_members(leader: int) -> list[Proc]:
    """Every running process in the session's process group or its POSIX session, but its leader.

    A session is spawned leading a group and a POSIX session of its own, each with its pid as
    id. What it starts stays in the POSIX session unless it leaves it by its own call, also
    where it leaves the group (the Bash tool runs each command in a group of its own) and
    also once its parent has ended and it was handed to init, where no walk by parent pid
    finds it any more.

    **Only for a caller that knows the id is still the session's**: once the leader is gone
    and its group empty, its pid may be another process's, and so may the group and the
    session that pid names.

    Raises:
        ProcessTableError: the process table could not be read.
    """
    found = []
    for proc in table().values():
        if proc.pid == leader:
            continue
        with contextlib.suppress(OSError):
            if leader in (os.getpgid(proc.pid), os.getsid(proc.pid)):
                found.append(proc)
    return found


def leads_still(leader: int, started: str) -> bool:
    """Whether the process at ``leader`` is running and is the one that started at ``started``.

    The proof a caller that holds no unreaped child has that a pid, and the group and the
    session it names, are still the session's own. A table that cannot be read proves nothing.
    """
    try:
        return started_at(leader) == started
    except OSError:
        return False


def whole_tree(leader: int, confirmed: Callable[[], bool]) -> list[Proc]:
    """Everything a session started that can be found now: by parent pid, group and session.

    Looked for only while ``confirmed`` says the pid is the session's own (its unreaped
    child's, or a running process with its recorded start time), asked before and after the
    look: what a look found is dropped where the id may have become another's meanwhile. The
    walk by parent pid reaches a descendant that left both the group and the POSIX session,
    for as long as its parents live. The leader itself is left out. A process table that
    cannot be read gives nothing.
    """
    found: dict[tuple[int, str], Proc] = {}

    def by_parent() -> list[Proc]:
        return tree(leader)[1:]

    def by_group_and_session() -> list[Proc]:
        return session_members(leader)

    looks: tuple[Callable[[], list[Proc]], ...] = (by_parent, by_group_and_session)
    for look in looks:
        if not confirmed():
            break
        try:
            seen = look()
        except OSError:
            continue
        if confirmed():
            found.update({(proc.pid, proc.started): proc for proc in seen})
    return list(found.values())


def _still_running(procs: Sequence[Proc]) -> list[Proc]:
    """Those of ``procs`` that still run as the process that was seen; all, if that is unread."""
    try:
        return [proc for proc in procs if started_at(proc.pid) == proc.started]
    except OSError:
        return list(procs)


def kill_whole_tree(leader: int, seen: Sequence[Proc], confirmed: Callable[[], bool]) -> list[Proc]:
    """SIGKILL what a session started and wait for it to be gone; what still runs after that.

    ``seen``: what was found of its tree while the pid was known to be the session's
    (:func:`whole_tree`). Each of those is signalled only while it is still the process that
    was seen, by its start time, checked just before the signal. The group and the POSIX
    session are looked through again at each sweep, since a process being stopped may start
    another, and the group is killed by its id: both only while ``confirmed`` says the pid
    is still the session's own. Once it is not (the leader is gone and its pid may be
    another's), nothing is signalled by an id: only what was seen before.
    """
    known = {(proc.pid, proc.started): proc for proc in seen}
    left: list[Proc] = []
    for _ in range(SWEEPS):
        if confirmed():
            with contextlib.suppress(OSError):
                os.killpg(leader, signal.SIGKILL)
            known.update({(proc.pid, proc.started): proc for proc in whole_tree(leader, confirmed)})
        left = _still_running(list(known.values()))
        if not left:
            break
        for proc in left:
            with contextlib.suppress(OSError):
                signal_if_same(proc, signal.SIGKILL)
        deadline = time.monotonic() + TREE_GONE_S
        while time.monotonic() < deadline and _still_running(left):
            time.sleep(0.05)
    return left


def end_with_its_tree(process: subprocess.Popen[bytes], started: str) -> None:
    """End a session this process spawned, with every process it started, and reap it.

    Killing the session's process group alone misses what left the group: the Bash tool runs
    each command in a group of its own, and once the session is dead such a command is
    handed to init and goes on, free to write by a full path into a place the round has
    since read and moved. So the tree is collected first, while the session lives and its
    children are still its children (:func:`whole_tree`); the session is asked to stop, which
    lets it end its own tools and lets each tool's reaper end what only it can reach
    (:func:`.orchestrator.processes.stop_tree`: SIGTERM, a grace, then SIGKILL of what was
    collected); its group is killed; and whatever was seen, or is still in its group or its
    POSIX session, is killed until a sweep finds nothing. Only then is the session reaped:
    until then its pid is held by this process's unreaped child, so its group and its
    session are no other's, and that is what lets them be signalled by their id.

    What this cannot reach: a process that left the POSIX session by its own call and whose
    parent had ended before the tree was collected. Inside a sandboxed command the command's
    reaper ends such a process when the command ends or is stopped; elsewhere it is found
    by nothing here.
    """

    def unreaped() -> bool:
        return process.returncode is None

    if unreaped():
        seen = whole_tree(process.pid, unreaped)
        with contextlib.suppress(Exception):
            stop_tree(process.pid, started)
        kill_whole_tree(process.pid, seen, unreaped)
    kill_own(process)


def end_left_tree(leader: int, started: str, grace_s: float) -> list[Proc]:
    """End what is left of a session an earlier runner spawned; what of it still runs after.

    For a resume, which holds no child to reap, so nothing holds the session's pid for it:
    once the leader has ended and its group is empty, that pid, and the group and session
    it names, may be another process's. So a group is signalled and the group and session
    looked through **only while the leader runs with its recorded start time**
    (:func:`leads_still`), asked just before each such step. With the leader gone, or never
    confirmed, only the processes seen while it was confirmed are signalled, each while it
    is still the process that was seen, by its own start time; and where nothing was seen
    nothing is signalled at all. What of the session then still runs is left for the round
    to refuse on (it says a session lives), never signalled on a guess.

    The tree is collected first, then the group and everything collected are sent SIGTERM (a
    tool's reaper then ends what only it can reach), and after ``grace_s`` whatever is left
    is killed (:func:`kill_whole_tree`).
    """

    def confirmed() -> bool:
        return leads_still(leader, started)

    seen = whole_tree(leader, confirmed)
    if confirmed():
        with contextlib.suppress(OSError):
            os.killpg(leader, signal.SIGTERM)
    for proc in seen:
        with contextlib.suppress(OSError):
            signal_if_same(proc, signal.SIGTERM)
    deadline = time.monotonic() + grace_s
    while time.monotonic() < deadline and (confirmed() or _still_running(seen)):
        time.sleep(0.05)
    return kill_whole_tree(leader, seen, confirmed)


def clean_left_session(work: Path, secret: str, canaries: tuple[str, ...] = ()) -> None:
    """Clear a raw session's place a killed runner left, as a finished session's is cleared.

    The credential's files and the sentinel's record of the protected paths are removed, and the
    secret is scrubbed from the streams that are there once the stream is scanned for
    ``canaries`` (:func:`_clean`).

    Raises:
        RawArmError: any part of it failed; a record of why lies beside the place.
    """
    sdir = work / "session"
    streams = tuple(p for p in (sdir / "stdout.jsonl", sdir / "stderr.txt") if p.is_file())
    _clean(work, sdir, secret, streams, canaries)


def _clean(
    work: Path, sdir: Path, secret: str, streams: tuple[Path, ...], canaries: tuple[str, ...] = ()
) -> None:
    """Remove the credential and scrub it from the session's streams, or record why not.

    The role session's own helpers, which reach every file through descriptors without
    following a link. A cleanup that fails is recorded beside the session and refuses the
    result: the credential may still be on disk. The session's stream is scanned for
    ``canaries`` as written, before the scrub (which replaces whole a line it cannot read, a line
    every scan counts as the canary), and what it shows is marked in the session's own directory
    first (``mark_shown``): :func:`held_out_seen` reads the mark. A mark that cannot be written
    leaves the streams unscrubbed, and refuses as any failure here does.

    Raises:
        RawArmError: any part of the cleanup failed.
    """
    errors: list[str] = []
    # Found as every clean-up after a kill finds a credential's place (``credential_places``):
    # the trial's place, whose own directory ``sdir`` is.
    try:
        sites = [site for site in credential_places(work.parent) if site.config.parent == sdir]
    except Exception as exc:  # noqa: BLE001 - every failure is recorded and refuses below
        errors.append(repr(exc))
        sites = []
    for site in sites or [CredentialSite.of("raw_session", sdir)]:
        try:
            remove_secrets(site.state, site.config)
        except Exception as exc:  # noqa: BLE001 - every failure is recorded and refuses below
            errors.append(repr(exc))
    try:
        # What the sentinel's record says of a halt on the withheld-file check, kept first:
        # where that fails the record stays, and says it to whoever reads next.
        keep_withheld_halt(sdir)
        remove_sentinel_records(sdir / "state")
    except Exception as exc:  # noqa: BLE001 - every failure is recorded and refuses below
        errors.append(repr(exc))
    marked = True
    stdout = sdir / "stdout.jsonl"
    if canaries and stdout in streams:
        try:
            if canary_seen(read_stream_file(stdout), frozenset(canaries)) is not None:
                mark_shown(sdir, held_out=True)
        except Exception as exc:  # noqa: BLE001 - every failure is recorded and refuses below
            errors.append(repr(exc))
            marked = False
    for stream in streams if marked else ():
        try:
            redact(stream, secret)
        except Exception as exc:  # noqa: BLE001 - every failure is recorded and refuses below
            errors.append(repr(exc))
    if errors:
        # With no secret in hand there is nothing to take out of the words (and an empty one
        # would be "found" between every two characters).
        said = "; ".join(errors)
        record = {"error": said.replace(secret, "[redacted]") if secret else said}
        write_record(work.parent, work.name, record, "cleanup.json")
        msg = "the raw session's credential, or the sentinel's record of its protected paths, "
        msg += "could not be removed: " + record["error"]
        raise RawArmError(msg, work=str(work))


#: The hook sentinel's record of the protected paths as the session started, and the temporary
#: name it is written under first: each lists every entry beneath the session's withheld roots
#: by its path (a protected task's directory is its id), with its size, times and digest.
SENTINEL_RECORDS = ("baseline.json", ".baseline.json.tmp")
_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _beneath(fd: int, name: str) -> int | None:
    """A descriptor on the directory ``name`` in ``fd``, never through a link; ``None`` if absent.

    Raises:
        InvocationError: ``name`` is a link or not a directory.
    """
    try:
        return os.open(name, _DIRECTORY, dir_fd=fd)
    except FileNotFoundError:
        return None
    except OSError as exc:
        msg = "a directory of the session's hook state is a link or not a directory; not followed"
        raise InvocationError(msg, name=name, error=str(exc.strerror)) from None


def remove_sentinel_records(state_dir: Path) -> None:
    """Remove the sentinel's record of the protected paths from every session in ``state_dir``.

    Its last reader is the end check after the stop (:func:`check_after_stop`); after it the
    record is no one's input, and kept it would name the protected tasks wherever the session's
    directory goes next. The hook state is reached as the credential's files are
    (:func:`open_in_session`), each directory beneath it opened without following a link; a
    link at a record's own name is removed, which removes nothing it points at. What lies beside
    the record (the bytes kept of files the session may read, their index, what was moved
    aside) names no protected path, and stays.

    Raises:
        InvocationError: a directory on the way is a link or not a directory, or a record
            could not be removed; it may still be there.
    """
    top = open_in_session(state_dir)
    if top is None:
        return
    try:
        sessions = _beneath(top, "sessions")
        if sessions is None:
            return
        try:
            for name in sorted(os.listdir(sessions)):
                own = _beneath(sessions, name)
                if own is None:
                    continue
                try:
                    sentinel = _beneath(own, "sentinel")
                finally:
                    os.close(own)
                if sentinel is None:
                    continue
                try:
                    for record in SENTINEL_RECORDS:
                        try:
                            os.unlink(record, dir_fd=sentinel)
                        except FileNotFoundError:
                            continue
                        except OSError as exc:
                            msg = "the sentinel's record of the protected paths was not removed"
                            raise InvocationError(msg, error=str(exc.strerror)) from None
                finally:
                    os.close(sentinel)
        finally:
            os.close(sessions)
    finally:
        os.close(top)


def canaries_sha256(canaries: Iterable[str]) -> str:
    """The digest a record holds for a list of held-out canaries: it names none of them."""
    return hashlib.sha256("\n".join(sorted(canaries)).encode()).hexdigest()


def pins(task: Task, setup: RawSetup) -> dict[str, Any]:
    """Everything the raw arm is held equal to the harness arm on, as it ran.

    The tool list is not here: the comparison reads it from the session's generated
    configuration, the list the session was actually given.
    """
    return {
        # No raw session is given an advisor; a field to give one records it here.
        "advisor": None,
        "auth": setup.credential.mode,
        # As the session ran them: the binary's retries as given, the turns and the wall
        # clock a role session's times the repair budget.
        "bounds": raw_bound_values(setup.bounds),
        "endpoint": endpoint_of(setup.base_url),
        "held_out": sorted(setup.held_out),
        # The session's own directory, taken out of those roots for it alone; ``None`` if none.
        "held_out_carved": setup.held_out_carved,
        # The places withheld from it besides, made after the harness run; empty if none.
        "held_out_also": sorted(setup.held_out_also),
        # The canaries its stream was scanned for, which the harness run's must equal.
        "held_out_canaries_sha256": canaries_sha256(setup.held_out_canaries),
        # The roots withheld whole from it; left out where there are none, as before the pin.
        **({"withheld_whole": sorted(setup.withheld_whole)} if setup.withheld_whole else {}),
        "model": setup.model,
        "claude_version": setup.claude_version,
        "effort": setup.effort,
        "max_output_tokens": setup.max_output_tokens,
        "thinking_display": setup.thinking_display,
        "role_python": None if setup.role_python is None else setup.role_python.model_dump(),
        "network": setup.network,
        "os_layer": setup.os_layer.model_dump(),
        # The tools it computed and built with, and the servers it was offered from them, as
        # the harness run recorded both; whether its settings denied the binary's search tool,
        # read from the deny lists it was installed from, as a run records it.
        "tool_environment": (
            None
            if setup.tool_environment is None
            else setup.tool_environment.model_dump(mode="json")
        ),
        "tool_servers": (
            None if setup.tool_servers is None else setup.tool_servers.model_dump(mode="json")
        ),
        "tool_search": session_tool_search(),
        # Whether its Python wrote bytecode, read from what the session was spawned with.
        "python_bytecode": session_python_bytecode(),
        # The digest of what the session was given, as the harness run records its brief file's.
        "brief_sha256": issued_sha256(task),
        "answer": task.answer.model_dump(),
        # The harness checkout it ran from: a baseline is held to one commit with its pair.
        "harness": (
            None
            if setup.harness is None
            else {"commit": setup.harness.commit, "clean": setup.harness.clean}
        ),
    }
