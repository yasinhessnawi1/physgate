"""``physgate collaborate intake --operator NAME --out DIR --params FILE``: an interview, a brief.

One person, at a terminal, is interviewed by a model about what is to be designed. Each line
the person types is recorded and answered by one call of the model, whose answer is one action
from a closed list (:mod:`.actions`). This command checks each answer and carries it out or
refuses it; the model carries out nothing and has no tool.

**What the person types.** A line is a message to the model, unless it is one of:

- ``/confirm SHA256``: confirm the proposed brief with that sha256. Its bytes are read again
  from the proposal's file, held to the digest and to the brief's form, and frozen as
  ``brief.md``. One interview freezes one brief.
- ``/start SHA256``: ask that a run be started on the frozen brief (:mod:`.start`).
- ``/end``: end the interview. The end of the input ends it too.

Any other line that begins with ``/`` is refused and sent nowhere, so a mistyped command is
never a message. A confirmation and a start are read from the person's own input and from
nowhere else: the model can ask for a start, and only the person's line makes one.

**What the person is shown.** Every line of text the model wrote (a question, a draft, a
proposed brief) begins with a mark no line of this command's own begins with
(:data:`FROM_THE_MODEL`), and is cut to the terminal's width, so no line of it wraps to a line of
the terminal that lacks the mark. A proposal's sha256, its first line and the words to confirm
it are this command's lines, so text of the model's that imitates them is still marked as the
model's.

**What is written.** Only the interview's own folder, which must be absent or empty, be named
as an interview's id is (letters, digits, ``_`` and ``-``), and lie neither in nor beside a
run's folder nor in a tier store or a held-out root (the rule a set of concept alternatives is
held to). In it: the record (``conversation.jsonl``, appended), each call's folder
(``calls/NNNN``), each proposed brief (``proposals/<sha256>.md``, written beside its name and
renamed into place) and the frozen brief. Outside it, one line naming the folder is added to
the list of interviews' folders (:func:`intakes_list`), for the sweep after a kill. No path is
made from anything the model wrote: a
proposal is named by the digest this command computed, and a digest the model or the person
gives is only compared.

**What is read.** The person's input, the environment's credential, the interview's own folder,
the canaries the harness's rubric promotions recorded, the list of interviews' folders, and
the parameters file the run will be started with (``--params``), built into a run's
configuration as a set of concept alternatives builds one and read for its held-out canaries and
roots. A file that is not a run's parameters, or names no held-out canary, refuses the command
before any call. Nothing of a run, a tier store, a held-out set or a review is opened.

**Canaries.** Every prompt before it is sent, every call's stream, every proposed brief and the
brief at its freeze are held to the canaries (the check a person's words are held to before
they reach a role session). One shown ends the interview with status 1 and words for a person;
the stream is left where the call wrote it. The record's first line says how many of each
were looked for.

**The credential.** A call puts it in its own folder while it runs and removes it when it ends.
This command removes it again, with every debug log a call's folder holds, at each end it can
catch: its end, an error and each stop signal. A kill is not caught, so every command first
removes what a killed one left in every folder the list of interviews names
(:func:`sweep_listed`), before anything can refuse it, and again at its end once it opened its
folder; and, once its folder's place is judged, in any interview's folder beside it
(:func:`sweep`): only in a folder that holds what an interview writes and nothing else, only in
its calls' folders, and only while no command holds that interview.

The exit status is 0 when the interview ended; 1 when it stopped on a canary; the waiting
status a run halted on the account's usage limit ends with when a call stopped on that (at once,
or, where a proposed brief waits to be confirmed, when the person ends it: no call is made in
between); and 2
when the command was refused before any call, the record could not be written, a call's
credential files could not all be removed, or an error ended it (named by its kind alone). An
interview's every end but an error writes the record's closing line
(:func:`~physgate.collaborator.record.read_ended_record`).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import locale
import os
import re
import signal
import sys
import termios
import threading
import unicodedata
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import Any

from pydantic import ValidationError

from physgate.briefs.check import brief_problems, intake_problems, refused_character
from physgate.collaborator import call
from physgate.collaborator.actions import (
    ALLOWED_ACTIONS,
    AnswerRefusedError,
    Ask,
    Draft,
    ProposeBrief,
    RequestStart,
    parse,
)
from physgate.collaborator.record import (
    MAX_MESSAGE,
    MAX_REASON,
    RECORD_NAME,
    Line,
    Quantity,
    RecordError,
    StreamRef,
    append,
    check_quotes,
    messages,
    read_record,
    sha256_of,
    write_whole,
)
from physgate.collaborator.schema import answer_schema, schema_sha256
from physgate.collaborator.start import BRIEF_NAME, frozen_sha256, request_start
from physgate.concepts.brief import brief_refusal, run_refusal
from physgate.concepts.settings import call_config
from physgate.knowledge.promote import KNOWLEDGE_ROOT, PROMOTIONS_NAME, canaries
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.common import first_problem, utc_now, utc_stamp
from physgate.orchestrator.credentials import (
    DEBUG_LOG_PREFIX,
    KEY_FILE,
    KEY_HELPER,
    LOGIN_FILE,
    MESSAGING_DIR,
    Credential,
    credential_for,
    remove_debug_logs,
    remove_secrets,
)
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.processes import processes_naming, started_at, stop_tree
from physgate.orchestrator.run_config import RunConfig, endpoint_of, harness_root
from physgate.orchestrator.stop_signals import STOP_SIGNALS, driving, on_stop_signals
from physgate.orchestrator.trajectory import read_sealed
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT
from physgate.roles import require_registered

EXIT_REFUSED = 2
EXIT_STOPPED_ON_A_CANARY = 1
BASE_URL_VARIABLE = "ANTHROPIC_BASE_URL"

CALLS_DIR = "calls"
PROPOSALS_DIR = "proposals"
#: Everything an interview's folder holds at its top. A folder that holds anything else is not
#: swept; a credential left in one is counted (:func:`remove_left_secrets`).
OWN = frozenset({RECORD_NAME, CALLS_DIR, PROPOSALS_DIR, BRIEF_NAME})
_INTAKE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CALL = re.compile(r"^[0-9]{4}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
#: The longest name of the person, in characters; it is written into a brief's sources.
MAX_OPERATOR = 64
#: The most calls one interview makes.
MAX_CALLS = 200

#: How every line of text the model wrote begins when it is shown. No line of the command's own
#: begins so.
FROM_THE_MODEL = "  model | "
#: The width a terminal is taken to have when standard output is none.
DEFAULT_COLUMNS = 80
#: What ends a line of the command's that was cut to fit the terminal.
_CUT = "…"
CONFIRM, START, END = "/confirm", "/start", "/end"
#: Said where a person types at a terminal that is read in its ordinary mode.
LONG_LINES = (
    "[long lines] a line of about 1,000 characters or more may never arrive from this terminal: "
    "write a long message as several"
)
LIMIT_REACHED = "the account's usage limit was reached"
#: What a person can still do once it was, while a proposed brief waits.
AFTER_THE_LIMIT = (
    f"this interview makes no more calls; {CONFIRM} a proposal shown above, {START} a confirmed "
    f"one, or {END}"
)
#: What a person does after an interview stopped on a canary.
CANARY_SEEN = (
    "this interview was stopped because a canary showed: text marked as held-out material or "
    "as the reviewers' was in what was about to be sent, in a call's stream or in a brief. An "
    "interview is no run, so no scan of the exposure register finds it. A person looks at the "
    "record and the stream named here; if the canary is the held-out tier's, that tier's "
    "version is exposed, and a person marks it so in the exposure register, by hand"
)

Say = Callable[[str], None]


def _fail(message: str, **context: str) -> int:
    print(json.dumps({"error": message, **context}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def operator_refusal(name: str) -> str | None:
    """Why ``name`` cannot be the person's name in an interview, or ``None``.

    The name is written into the sources of a brief, inside square brackets and beside a
    semicolon-separated list, and is shown wherever the record is: letters, digits, spaces and
    ``.``, ``_``, ``-``, ``'`` only, beginning and ending with a letter or a digit.
    """
    if not 1 <= len(name) <= MAX_OPERATOR:
        return f"the person's name is 1 to {MAX_OPERATOR} characters"
    if not (name[0].isalnum() and name[-1].isalnum()):
        return "the person's name begins and ends with a letter or a digit"
    if any(not (char.isalnum() or char in " ._-'") for char in name):
        return "the person's name holds letters, digits, spaces and . _ - ' only"
    return refused_character(name)


# ------------------------------------------------------------------- what the person is shown


def terminal_columns() -> int:
    """How many columns the terminal standard output writes to has, now; 80 where it is none.

    Asked of the terminal itself each time text is shown, never of ``COLUMNS``: a variable that
    says the terminal is wider than it is would let a line of the model's wrap unmarked.
    """
    try:
        return os.get_terminal_size(sys.stdout.fileno()).columns
    except (OSError, ValueError, AttributeError):
        return DEFAULT_COLUMNS


def _cells(char: str) -> int:
    """The columns ``char`` may take on a terminal: two for a wide one and an ambiguous one."""
    return 2 if unicodedata.east_asian_width(char) in ("W", "F", "A") else 1


def _breaks(char: str) -> bool:
    """Whether ``char`` ends a piece of the model's text.

    A line break, a control character, one that changes the direction text is read in, or one
    that is not shown.
    """
    return char == "\n" or refused_character(char) is not None


def model_pieces(text: str, columns: int) -> list[str]:
    """``text`` cut into the pieces it is shown in, each after :data:`FROM_THE_MODEL`.

    A piece ends at every line break, at every character that is refused anywhere else
    (:func:`~physgate.briefs.check.refused_character`), which is dropped, and before the
    character that would make the mark and the piece fill the terminal's width: so no piece
    wraps, and nothing the model wrote begins a line of the terminal. A wide character counts
    as two columns. On a terminal narrower than the mark and one column, nothing is held.
    """
    room = max(columns - len(FROM_THE_MODEL) - 1, 1)
    pieces: list[str] = []
    piece: list[str] = []
    used = 0
    for char in text:
        if _breaks(char):
            pieces.append("".join(piece))
            piece, used = [], 0
            continue
        cells = _cells(char)
        if piece and used + cells > room:
            pieces.append("".join(piece))
            piece, used = [], 0
        piece.append(char)
        used += cells
    pieces.append("".join(piece))
    return pieces


def fitted(head: str, text: str, columns: int) -> str:
    """One line of this command's: ``head``, then ``text`` up to its first break, cut to fit.

    For a line of the command's own that shows words of the model's (a proposal's first line):
    the line never fills the terminal's width, so none of the model's words wrap to a line of
    their own.
    """
    room = max(columns - len(head) - 1, 1)
    shown: list[str] = []
    used = 0
    for char in text:
        if _breaks(char):
            break
        if used + _cells(char) > room - _cells(_CUT):
            shown.append(_CUT)
            break
        shown.append(char)
        used += _cells(char)
    return head + "".join(shown)


# --------------------------------------------- the credential's files, at an end and after a kill


def _calls(folder: Path) -> list[Path]:
    """The calls' folders of the interview in ``folder``: real folders, named as a call's is."""
    calls = folder / CALLS_DIR
    if folder.is_symlink() or calls.is_symlink() or not calls.is_dir():
        return []
    return [
        calls / name
        for name in sorted(os.listdir(calls))
        if _CALL.fullmatch(name) and (calls / name).is_dir() and not (calls / name).is_symlink()
    ]


def _left_in(one: Path) -> bool:
    """Whether a call's folder holds anything the removal would take, or cannot be told."""
    config, state = one / "config", one / "state"
    named = (config / LOGIN_FILE, config / MESSAGING_DIR, state / KEY_FILE, state / KEY_HELPER)
    if any(os.path.lexists(path) for path in named):
        return True
    for where in (one, config):
        try:
            if any(name.startswith(DEBUG_LOG_PREFIX) for name in os.listdir(where)):
                return True
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def _remove_in(one: Path) -> None:
    """Remove the credential's files and every debug log from one call's folder, by no link."""
    try:
        remove_secrets(one / "state", one / "config")
    finally:
        remove_debug_logs(one)


def _no_call_runs(one: Path) -> bool:
    """Whether no process started with this call's settings file runs; one that does is stopped.

    Asked only while the interview's folder is locked against every command that holds one, so
    a call still running was left by a command killed outright and its answer is read by
    nothing. A process table that cannot be read, or a call alive after its stop, is no answer.
    """
    settings = str(one / call.SETTINGS_NAME)
    try:
        for pid in processes_naming(settings):
            stop_tree(pid, started_at(pid))
        return not processes_naming(settings)
    except OSError:
        return False


def remove_own(folder: Path) -> int:
    """Remove what this interview's calls left of the credential; never raises.

    Returns how many calls' folders could not be cleared (a count: nothing names a file).
    """
    failed = 0
    try:
        found = _calls(folder)
    except OSError:
        return 1
    for one in found:
        try:
            _remove_in(one)
        except (OSError, OrchestratorError):
            failed += 1
    return failed


def remove_left_secrets(folder: Path) -> int:
    """Remove what an interview killed outright left of its calls' credential in ``folder``.

    Nothing is touched unless ``folder`` is a real folder that holds a record and the calls'
    folder and nothing an interview does not write (:data:`OWN`); this process can take the
    folder's lock for itself alone without waiting (a command holding the interview holds it
    shared); and, for each call's folder that holds any such file, no process started with that
    call's settings file runs once any that did has been stopped. Returns how many calls'
    folders could not be cleared. In a folder that holds a record, the calls' folder and anything
    else besides, nothing is removed and no process is stopped, and each call's folder that holds
    any such file is counted.

    Raises:
        OSError: the folder cannot be listed.
    """
    if folder.is_symlink() or not folder.is_dir():
        return 0
    held = set(os.listdir(folder))
    if not {CALLS_DIR, RECORD_NAME} <= held:
        return 0
    try:
        lock = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return 0
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return 0
        failed = 0
        for one in _calls(folder):
            if not _left_in(one):
                continue
            if not held <= OWN or not _no_call_runs(one):
                failed += 1
                continue
            try:
                _remove_in(one)
            except (OSError, OrchestratorError):
                failed += 1
        return failed
    finally:
        os.close(lock)


def sweep(root: Path) -> int:
    """Remove what killed interviews left of the credential in every folder directly in ``root``.

    Each folder is judged on its own (:func:`remove_left_secrets`); a link is not followed. A
    root that is not there holds nothing. Returns how many calls' folders could not be cleared.

    Raises:
        OSError: the root, or a folder in it, cannot be listed. It names the first such folder
            (``filename``), and is raised once every other folder has been swept.
    """
    try:
        with os.scandir(root) as entries:
            inside = sorted(e.path for e in entries if e.is_dir(follow_symlinks=False))
    except FileNotFoundError:
        return 0
    failed = 0
    closed: OSError | None = None
    for one in inside:
        try:
            failed += remove_left_secrets(Path(one))
        except OSError as exc:
            closed = closed or exc
    if closed is not None:
        raise closed
    return failed


_Handler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


@contextlib.contextmanager
def removing_on_stop(folder: Path, also: Callable[[], None] | None = None) -> Iterator[None]:
    """Inside, a stop signal removes the interview's calls' credential files before anything else.

    Entered inside the harness's own handling of the same signals, which ends the process and
    never returns: so the removal here runs first, and then what the signal had before is
    called. Installed from the main thread only; a signal left ignored stays so; each is put
    back on the way out. ``also`` is what the caller has to put back before the process ends,
    after the removal.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before: dict[int, _Handler] = {}

    def on_stop(signum: int, frame: FrameType | None) -> None:
        remove_own(folder)
        if also is not None:
            with contextlib.suppress(Exception):
                also()
        was = before.get(signum)
        if callable(was):
            was(signum, frame)
            return
        # Nothing of the harness's was there to end the process: end it as the signal would.
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    for signum in STOP_SIGNALS:
        was = signal.getsignal(signum)
        if was == signal.SIG_IGN:
            continue
        before[signum] = was
        signal.signal(signum, on_stop)
    try:
        yield
    finally:
        for each, was in before.items():
            signal.signal(each, was)


# --------------------------------------------------------------------- the interview's folder


def open_folder(folder: Path) -> None:
    """Make the interview's folder, owner-only, with its two folders; it must be absent or empty.

    Raises:
        OSError: it is a link, is not a folder, holds anything, or cannot be made.
    """
    folder.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError):
        folder.mkdir(mode=0o700)
    if folder.is_symlink() or not folder.is_dir() or os.listdir(folder):
        msg = "the interview's folder is a link, is no folder, or already holds something"
        raise OSError(msg)
    for name in (CALLS_DIR, PROPOSALS_DIR):
        (folder / name).mkdir(mode=0o700)


def _read_inside(folder: Path, *names: str) -> bytes | None:
    """A file beneath ``folder``, each step taken without following a link; ``None`` if not so."""
    flags = os.O_RDONLY | os.O_NOFOLLOW
    try:
        fd = os.open(folder, flags | os.O_DIRECTORY)
    except OSError:
        return None
    try:
        for name in names[:-1]:
            nxt = os.open(name, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = nxt
        last = os.open(names[-1], flags, dir_fd=fd)
    except OSError:
        return None
    finally:
        os.close(fd)
    with os.fdopen(last, "rb") as handle:
        return handle.read()


def write_new(path: Path, data: bytes) -> None:
    """Write ``data`` as a new file at ``path``, read-only, through no link, synced.

    Made only if nothing stands at that name (``O_EXCL``), so what stands there is never
    written over, and given no second name: the harness never links a file, since a second
    name is what the check on withheld files halts a session for. A write cut short leaves the
    name taken, and no freeze is recorded for it.

    Raises:
        OSError: something stands at ``path``, or it cannot be written.
    """
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
    try:
        written = 0
        while written < len(data):
            written += os.write(fd, data[written:])
        os.fsync(fd)
    finally:
        os.close(fd)


def proposals_of(folder: Path, lines: Iterable[Line]) -> dict[str, str]:
    """The briefs the interview's proposals hold, by sha256: each held to its digest as read.

    Only a proposal the record says this command wrote, and only where the file still holds
    the bytes with that digest: a file changed since is left out, and its confirmation refused.
    """
    found: dict[str, str] = {}
    for line in lines:
        wrote = line.actor == "deterministic" and line.action == "write_proposal"
        digest = line.arguments.get("brief_sha256")
        if not wrote or line.outcome != "carried_out" or not isinstance(digest, str):
            continue
        data = _read_inside(folder, PROPOSALS_DIR, f"{digest}.md")
        if data is not None and hashlib.sha256(data).hexdigest() == digest:
            found[digest] = data.decode("utf-8")
    return found


# --------------------------------------------------------------------------------- the interview


@dataclass
class Interview:
    """One interview: its folder, its person, what its calls are made with, and where it speaks."""

    folder: Path
    operator: str
    settings: call.CallSettings
    credential: Credential
    base_url: str | None
    check: CanaryCheck
    say: Say
    #: The status the interview ended with, once it has: ``None`` while it goes on.
    ended: int | None = None
    #: Whether a call stopped on the account's usage limit: no call is made after it.
    limited: bool = False

    @property
    def record(self) -> Path:
        """The record's file."""
        return self.folder / RECORD_NAME

    @property
    def intake_id(self) -> str:
        """The interview's id: its folder's name."""
        return self.folder.name

    def _write(self, actor: str, action: str, outcome: str, **fields: Any) -> Line:  # noqa: ANN401 - a line's own fields, validated by the record
        return append(
            self.record,
            at=utc_stamp(utc_now()),
            actor=actor,  # type: ignore[arg-type]
            action=action,
            outcome=outcome,  # type: ignore[arg-type]
            **fields,
        )

    def _by_the_person(self, action: str, **arguments: str) -> Line:
        return self._write("human", action, "recorded", operator=self.operator, arguments=arguments)

    def _by_the_harness(
        self, action: str, outcome: str, reason: str = "", **arguments: Any
    ) -> Line:  # noqa: ANN401 - strings and quantities
        return self._write(
            "deterministic", action, outcome, reason=reason[:MAX_REASON], arguments=arguments
        )

    def _from_the_model(self, text: str) -> None:
        """Show text the model wrote, every line of it marked as the model's.

        The model's text may hold line breaks, and a line of it may be written to look like one
        of this command's own (a proposal's digest, the words to confirm it). So each of its
        lines begins with :data:`FROM_THE_MODEL`, and no line of this command's ever does: what
        the person confirms by is always a line the model could not have written.

        A line of the model's is also cut to the terminal's width, read now (:func:`model_pieces`):
        a line padded to wrap would otherwise put the rest of it at the start of a line of the
        terminal, unmarked.
        """
        for piece in model_pieces(text, terminal_columns()):
            self.say(FROM_THE_MODEL + piece)

    def _first_line(self, digest: str, text: str) -> None:
        """Show the first line of the brief with ``digest``, beside its digest, cut to fit."""
        first = text.split("\n", 1)[0]
        self.say(fitted(f"[first line of {digest[:12]}] ", first, terminal_columns()))

    def _stop_on_canary(self, seen: str, where: str) -> None:
        self._by_the_harness("stop_on_canary", "carried_out", canary=seen, where=where)
        print(
            json.dumps({"error": CANARY_SEEN, "canary": seen, "where": where}, sort_keys=True),
            file=sys.stderr,
        )
        self.ended = EXIT_STOPPED_ON_A_CANARY

    def ended_by_its_input(self) -> None:
        """End the interview because the person's input ended: the harness's line, not theirs."""
        self._end("the person's input ended")

    def _end(self, reason: str = "") -> None:
        """Write the closing line and set the status; after the usage limit both say so."""
        self._by_the_harness("end", "carried_out", LIMIT_REACHED if self.limited else reason)
        self.ended = EXIT_WAITING_FOR_LIMIT if self.limited else 0

    def _a_proposal_waits(self) -> bool:
        """Whether a proposed brief is there to be confirmed, and none has been."""
        lines = read_record(self.record)
        return frozen_sha256(self.folder) is None and bool(proposals_of(self.folder, lines))

    # ------------------------------------------------------------------ what the person types

    def heard(self, typed: str) -> None:
        """Take one line the person typed: a command of theirs, or a message for the model."""
        text = typed.rstrip("\n")
        if not text.strip():
            return
        refused = refused_character(text)
        if len(text) > MAX_MESSAGE or refused is not None:
            why = refused or f"a line is at most {MAX_MESSAGE} characters"
            self.say(f"[not recorded, not sent] {why}")
            return
        word, _, rest = text.strip().partition(" ")
        if word == END and not rest:
            self._by_the_person("end")
            self._end()
        elif word in (CONFIRM, START):
            digest = rest.strip()
            if _SHA256.fullmatch(digest) is None:
                self.say(f"[not recorded] {word} is followed by a brief's sha256, 64 hex digits")
            elif word == CONFIRM:
                self._by_the_person("confirm", brief_sha256=digest)
                self._freeze(digest)
            else:
                self._by_the_person("start", brief_sha256=digest)
                self._start(digest)
        elif word.startswith("/"):
            self.say(f"[not recorded, not sent] the commands are {CONFIRM}, {START} and {END}")
        elif self.limited:
            self.say(f"[not recorded, not sent] {LIMIT_REACHED}; {AFTER_THE_LIMIT}")
        else:
            self._by_the_person("message", text=text, text_sha256=sha256_of(text))
            self._turn()

    def _freeze(self, digest: str) -> None:
        """Freeze the proposal the person confirmed, if it is still the bytes that were proposed.

        The bytes frozen are the ones read here and held to the digest, written under a name of
        their own and given the brief's name only if nothing stands there: never the proposal's
        file by another name, which could change between the check and the freeze.
        """
        lines = read_record(self.record)
        text = proposals_of(self.folder, lines).get(digest)
        why: str | None = None
        if frozen_sha256(self.folder) is not None or os.path.lexists(self.folder / BRIEF_NAME):
            why = "a brief is already frozen in this interview; an interview freezes one"
        elif text is None:
            why = (
                "no proposal with that sha256 was written in this interview, or its file is "
                "no longer the bytes that were proposed"
            )
        else:
            problems = brief_problems(text)
            seen = self.check.seen(text)
            if problems:
                why = "the proposal is not in a brief's form: " + problems[0]
            elif seen is not None:
                self._by_the_harness(
                    "freeze", "refused", "the proposal shows a canary", brief_sha256=digest
                )
                self._stop_on_canary(seen, f"{PROPOSALS_DIR}/{digest}.md")
                return
        if why is not None or text is None:
            self._by_the_harness("freeze", "refused", why or "", brief_sha256=digest)
            self.say(f"[refused] {why}")
            return
        frozen = self.folder / BRIEF_NAME
        write_new(frozen, text.encode("utf-8"))
        self._by_the_harness("freeze", "carried_out", brief_sha256=digest, path=BRIEF_NAME)
        self.say(f"[frozen] {frozen} sha256 {digest}")
        self._first_line(digest, text)

    def _start(self, digest: str) -> None:
        refusal = request_start(self.folder, digest, self.check)
        self._by_the_harness("start", "refused", refusal.reason, brief_sha256=digest)
        self.say(f"[not started] {refusal.reason}")
        if refusal.command is not None:
            self.say(refusal.command)
            self.say(f"the run records the brief's sha256; hold it to {digest}")

    # --------------------------------------------------------------------- one call, one answer

    def _turn(self) -> None:
        """Make one call on the record as it stands, and carry out or refuse its one answer."""
        lines = read_record(self.record)
        made = sum(1 for line in lines if line.actor == "collaborator")
        if made >= MAX_CALLS:
            self.say(f"[not sent] an interview makes at most {MAX_CALLS} calls; {END} ends it")
            return
        prompt = call.prompt_for(lines, proposals_of(self.folder, lines))
        seen = self.check.seen(prompt)
        if seen is not None:
            self._stop_on_canary(seen, RECORD_NAME)
            return
        size = len(prompt.encode("utf-8"))
        if size > call.MAX_PROMPT_BYTES:
            # Not an end: what was proposed and shown can still be confirmed, and the person
            # still ends the interview.
            too_long = "the interview is longer than one call can be sent"
            length = Quantity(value=size, unit="byte")
            self._by_the_harness("not_sent", "refused", too_long, length=length)
            self.say(f"[not sent] {too_long}; {CONFIRM} a proposal shown above, or {END}")
            return
        name = f"{made + 1:04d}"
        workdir = self.folder / CALLS_DIR / name
        answered = call.ask(
            prompt,
            schema=answer_schema(),
            settings=self.settings,
            workdir=workdir,
            credential=self.credential,
            base_url=self.base_url,
            session_id=str(uuid.uuid4()),
        )
        stream = f"{CALLS_DIR}/{name}/{call.STREAM_NAME}"
        of_the_call = {
            "model": self.settings.model,
            "session_id": answered.session_id,
            "claude_version": answered.claude_version,
            "prompt_sha256": answered.prompt_sha256,
            "stream": StreamRef(
                path=stream,
                sha256=answered.stream.sha256,
                length=Quantity(value=answered.stream.length, unit="byte"),
            ),
        }

        def recorded(action: str, outcome: str, reason: str = "", **more: Any) -> None:  # noqa: ANN401 - a line's own fields
            arguments = more.pop("arguments", {})
            if answered.model is not None and answered.model != self.settings.model:
                arguments = {**arguments, "answered_by": answered.model[:200]}
            self._write(
                "collaborator",
                action,
                outcome,
                reason=reason[:MAX_REASON],
                arguments=arguments,
                **of_the_call,
                **more,
            )

        # The stream is read as its seal holds it, and held to the canaries before a word of
        # the answer is shown, recorded or written.
        shown = read_sealed(self.folder / stream, answered.stream)
        seen = self.check.seen(shown.decode("utf-8", errors="replace"))
        if seen is not None:
            recorded(
                "no_answer", "failed", "the call's stream showed a canary; its answer is withheld"
            )
            self._stop_on_canary(seen, stream)
            return
        if answered.cause is not None:
            recorded("no_answer", "failed", answered.cause)
            if answered.cause == "usage_limit":
                self.limited = True
                self.say(
                    f"[no answer] {LIMIT_REACHED}"
                    + (f"; it resets {answered.resets}" if answered.resets else "")
                )
                # An interview is never taken up again, so a proposal the person has not
                # confirmed would be lost with it: confirming one makes no call.
                if self._a_proposal_waits():
                    self.say(f"[no more calls] {AFTER_THE_LIMIT}")
                else:
                    self._end()
            else:
                self.say(
                    f"[no answer] the call gave none ({answered.cause}); write again to ask again"
                )
            return
        claimed = _claimed(answered.answer)
        try:
            action = parse(answered.answer)
        except AnswerRefusedError as exc:
            if claimed is None:
                recorded("no_answer", "failed", str(exc))
            else:
                recorded(claimed, "refused", str(exc))
            self.say(f"[refused] {exc}")
            return
        if isinstance(action, Ask):
            recorded("ask", "accepted", arguments={"question": action.question})
            self._from_the_model(action.question)
        elif isinstance(action, Draft):
            why = check_quotes(self.record, action.quotes)
            if why is not None:
                recorded("draft", "refused", why)
                self.say(f"[refused] {why}")
                return
            recorded(
                "draft",
                "accepted",
                arguments={"section": action.section, "text": action.text},
                quotes=action.quotes,
            )
            self.say(f"[draft of {action.section}]")
            self._from_the_model(action.text)
        elif isinstance(action, ProposeBrief):
            self._proposed(action, recorded)
        elif isinstance(action, RequestStart):
            if frozen_sha256(self.folder) != action.brief_sha256:
                why = "it names a brief the person has not confirmed in this interview"
                recorded("request_start", "refused", why)
                self.say(f"[refused] the model asked to start a run, and {why}")
                return
            recorded("request_start", "accepted", arguments={"brief_sha256": action.brief_sha256})
            self.say(
                "the model asks that a run be started on the frozen brief; it is yours to "
                f"decide: {START} {action.brief_sha256}"
            )

    def _proposed(self, action: ProposeBrief, recorded: Callable[..., None]) -> None:
        """Check a proposed brief; write it as a proposal only if every check holds."""
        why = check_quotes(self.record, action.quotes) or _first(brief_problems(action.markdown))
        if why is None:
            why = _first(
                intake_problems(
                    action.markdown,
                    operator=self.operator,
                    intake_id=self.intake_id,
                    messages=messages(read_record(self.record)),
                    quoted={quote.turn for quote in action.quotes},
                )
            )
        if why is not None:
            recorded("propose_brief", "refused", why)
            self.say(f"[refused, nothing written] {why}")
            return
        data = action.markdown.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        size = Quantity(value=len(data), unit="byte")
        recorded(
            "propose_brief",
            "accepted",
            arguments={"brief_sha256": digest, "length": size},
            quotes=action.quotes,
        )
        path = self.folder / PROPOSALS_DIR / f"{digest}.md"
        if _read_inside(self.folder, PROPOSALS_DIR, f"{digest}.md") != data:
            write_whole(path, data)
        self._by_the_harness(
            "write_proposal",
            "carried_out",
            brief_sha256=digest,
            path=f"{PROPOSALS_DIR}/{digest}.md",
        )
        self.say("[proposed brief]")
        self._from_the_model(action.markdown)
        self.say(f"[proposal] {path} sha256 {digest}")
        self._first_line(digest, action.markdown)
        self.say(f"to confirm exactly these bytes: {CONFIRM} {digest}")


def _first(problems: tuple[str, ...]) -> str | None:
    if not problems:
        return None
    more = f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""
    return problems[0] + more


def _claimed(answer: object) -> str | None:
    """The allowed action an answer says it is, if it says one: never the answer's own text."""
    inner = answer.get("answer") if isinstance(answer, dict) else None
    named = inner.get("action") if isinstance(inner, dict) else None
    return named if isinstance(named, str) and named in ALLOWED_ACTIONS else None


# ----------------------------------------------------------------------------------- the command


#: The flag a person gives when the run holds nothing out, and what the record says either way.
NOTHING_HELD_OUT = "--nothing-held-out"
HELD_OUT_NONE = "nothing held out, by --nothing-held-out"
HELD_OUT_NAMED = "named by the parameters"

#: The interview's stand-ins for what a run's configuration names and an interview has not: it
#: has no seed and no brief yet. The configuration is read for its held-out canaries and roots and
#: is never recorded, so neither is read by anything.
NO_SEED = 0
NO_BRIEF = "0" * 64


def _material(config: RunConfig) -> CanaryCheck:
    """The canaries an interview is held to: the reviewers' material, and the run's held-out ones.

    The reviewers' are every canary the harness's rubric promotions recorded, as a run's check
    reads them; the held-out tier's are the ones the run's parameters name.
    """
    harness = harness_root()
    rubric = canaries(harness / KNOWLEDGE_ROOT / PROMOTIONS_NAME) if harness else frozenset()
    return CanaryCheck(held_out=frozenset(config.held_out_canaries), review_material=rubric)


def _roots(config: RunConfig) -> list[str]:
    """The roots the run's parameters name as held out and as withheld whole."""
    return [*config.held_out, *config.withheld_whole]


def _configuration(
    args: argparse.Namespace, folder: Path, credential: Credential, base_url: str | None
) -> tuple[RunConfig, bytes] | str:
    """The run's configuration the parameters file makes, and the file's bytes; or why not.

    Built as a set of concept alternatives builds one (:func:`~physgate.concepts.settings.
    call_config`): the parameters file a run will be started with, validated whole with what
    is measured here. A file that names no held-out canary is refused: nothing would then hold
    the interview to the held-out tier, unless the person says with :data:`NOTHING_HELD_OUT`
    that the run holds nothing out, which holds only for a file that names no held-out root and
    no held-out canary.
    """
    if args.params is None:
        return "--params names the parameters file the run will be started with"
    try:
        raw = args.params.read_bytes()
        params = json.loads(raw)
    except (OSError, ValueError) as exc:
        return f"the parameters file cannot be read ({type(exc).__name__})"
    if not isinstance(params, dict):
        return "the parameters file holds no object"
    try:
        config = call_config(
            params,
            set_id=folder.name,
            seed=NO_SEED,
            brief_sha256=NO_BRIEF,
            credential=credential,
            base_url=base_url,
        )
        require_registered(config.models.roles)
    except OrchestratorError as exc:
        return f"the parameters are not a run's: {exc}"
    except ValidationError as exc:
        return "the parameters are not a complete configuration: " + first_problem(exc)
    if args.nothing_held_out:
        if config.held_out_canaries or config.held_out:
            return (
                f"{NOTHING_HELD_OUT} says the run holds nothing out, and the parameters name a "
                "held-out root or a held-out canary"
            )
    elif not config.held_out_canaries:
        return (
            "the parameters name no held-out canary, so nothing would hold the interview to "
            f"the held-out tier; for a run that holds nothing out, say so with {NOTHING_HELD_OUT}"
        )
    return config, raw


# ------------------------------------------------- every interview's folder, for the sweep


#: The list of every interview's folder this account opened, one JSON string a line: what the
#: sweep after a kill reads, so a killed interview is cleared by the next one wherever it is.
INTAKES_NAME = "intakes.jsonl"


def intakes_list() -> Path:
    """Where the list of interviews' folders is kept: the account's own state folder."""
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(Path.home(), ".local", "state")
    return Path(state) / "physgate" / INTAKES_NAME


def listed(folder: Path) -> None:
    """Add ``folder`` to the list of interviews' folders, owner-only, through no link."""
    where = intakes_list()
    where.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(where, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (json.dumps(str(folder)) + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def sweep_listed(but: Path | None = None) -> int:
    """Remove what killed interviews left of the credential in every folder the list names.

    Each folder is judged as a folder beside the interview's is (:func:`remove_left_secrets`):
    one that is gone, or is no interview's, is left as it is. ``but`` is not visited. Returns
    how many calls' folders, or listed folders, could not be cleared; never raises.
    """
    try:
        fd = os.open(intakes_list(), os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return 0
    except OSError:
        return 1
    with os.fdopen(fd, "rb") as handle:
        data = handle.read()
    named: list[str] = []
    for raw in data.splitlines():
        try:
            one = json.loads(raw)
        except ValueError:
            continue
        if isinstance(one, str) and os.path.isabs(one) and one not in named:
            named.append(one)
    failed = 0
    for one in named:
        if but is not None and os.path.abspath(one) == str(but):
            continue
        try:
            failed += remove_left_secrets(Path(one))
        except OSError:
            failed += 1
    return failed


def intake(
    args: argparse.Namespace,
    environ: Mapping[str, str],
    typed: Iterable[str],
    say: Say,
    on_stop: Callable[[], None] | None = None,
) -> int:
    """Hold one interview: ``typed`` is what the person types, line by line; ``say`` shows them.

    ``on_stop`` is called when a stop signal ends the interview: what the reader of ``typed`` has
    to put back.

    An error this command does not name ends it with :data:`EXIT_REFUSED` and the error's kind
    alone, never with the status a canary ends it with, and never with the error's words, which
    may hold the model's.
    """
    try:
        return _held(args, environ, typed, say, on_stop)
    except Exception as exc:  # noqa: BLE001 - every error not named below ends the same way
        return _fail("the interview ended on an error", kind=type(exc).__name__)


def _held(
    args: argparse.Namespace,
    environ: Mapping[str, str],
    typed: Iterable[str],
    say: Say,
    on_stop: Callable[[], None] | None,
) -> int:
    refused = operator_refusal(args.operator)
    if refused is not None:
        return _fail(refused)
    folder = Path(os.path.abspath(args.out))
    if _INTAKE_ID.fullmatch(folder.name) is None:
        return _fail(
            "the interview's folder is named as its id: letters, digits, _ and -, 64 at most"
        )
    # What a killed interview left anywhere the list names goes first, whatever refuses this one
    # after: the list names folders this account made, and only interviews' are touched.
    listed_left = sweep_listed()
    if listed_left:
        return _fail(
            "what a killed interview left of its credential, in a folder the list of interviews "
            "names, could not all be removed: a person looks at those folders",
            calls_not_cleared=str(listed_left),
        )
    try:
        credential = credential_for(call.AUTH_MODE, environ)
        base_url = environ.get(BASE_URL_VARIABLE)
        endpoint = endpoint_of(base_url)
        version = call.binary_and_version()[1]
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    made = _configuration(args, folder, credential, base_url)
    if isinstance(made, str):
        return _fail(made)
    config, raw = made
    # Judged by where the frozen brief will lie, before anything is made: the rule a brief is
    # held to before it is shown to a model, which refuses a run's folder and a tier's too.
    placed = brief_refusal(folder / BRIEF_NAME, _roots(config))
    if placed is not None:
        return _fail("the interview's folder is refused as a brief's place is: " + placed)
    # A link above the folder is followed by the disk itself when its ancestors are asked, and
    # a link at the folder's own name is refused when the folder is opened.
    beside = run_refusal(str(folder), "the interview's folder", name_it=True)
    if beside is not None:
        return _fail(beside + "; an interview is held in a folder of its own, under no run root")
    try:
        left = sweep(folder.parent)
    except OSError as exc:
        return _fail(
            "a folder beside the interview's cannot be looked into for what a killed one left: "
            "make it readable, or hold the interview in another place",
            reason=type(exc).__name__,
            folder=str(exc.filename or folder.parent),
        )
    if left:
        return _fail(
            "what a killed interview left of its credential, in a folder beside this one or in "
            "it, could not all be removed: a person looks at those folders",
            calls_not_cleared=str(left),
        )
    settings = call.CallSettings(
        model=call.MODEL,
        effort=call.EFFORT,
        claude_version=version,
        max_output_tokens=call.MAX_OUTPUT_TOKENS,
        max_retries=call.BINARY_MAX_RETRIES,
        wall_clock_s=call.WALL_CLOCK_S,
    )
    check = _material(config)
    try:
        open_folder(folder)
        listed(folder)
    except OSError as exc:
        return _fail(str(exc) or "the interview's folder cannot be made")
    held = Interview(folder, args.operator, settings, credential, base_url, check, say)
    uncleared = 0
    try:
        # Each call puts the credential on disk while it runs. The folder's lock is held, so no
        # other command's sweep takes a file of this interview; a stop signal removes them, and
        # so does every other end of the command.
        with driving(folder), on_stop_signals(), removing_on_stop(folder, on_stop):
            try:
                append(
                    held.record,
                    at=utc_stamp(utc_now()),
                    actor="deterministic",
                    action="open",
                    outcome="carried_out",
                    arguments={
                        "operator": args.operator,
                        "intake_id": folder.name,
                        "model": settings.model,
                        "effort": settings.effort,
                        "claude_version": version,
                        "auth": credential.mode,
                        "endpoint": endpoint,
                        "max_output_tokens": Quantity(
                            value=settings.max_output_tokens, unit="token"
                        ),
                        "schema_sha256": schema_sha256(),
                        "rules_sha256": call.rules_sha256(),
                        "params_sha256": hashlib.sha256(raw).hexdigest(),
                        "held_out_canaries": Quantity(value=len(check.held_out), unit="1"),
                        "held_out": HELD_OUT_NONE if args.nothing_held_out else HELD_OUT_NAMED,
                        "review_canaries": Quantity(value=len(check.review_material), unit="1"),
                    },
                )
                say(
                    f"interview {folder.name} with {args.operator}; write to the model, or "
                    f"{CONFIRM} SHA256, {START} SHA256, {END}"
                )
                if args.nothing_held_out:
                    say(f"[{HELD_OUT_NONE}] no held-out canary is looked for in this interview")
                for line in typed:
                    held.heard(line)
                    if held.ended is not None:
                        break
                else:
                    held.ended_by_its_input()
            finally:
                uncleared = remove_own(folder)
    except (OrchestratorError, RecordError, OSError) as exc:
        context = getattr(exc, "context", {})
        if uncleared:
            context = {**context, "calls_not_cleared": str(uncleared)}
        return _fail(str(exc) or type(exc).__name__, **context)
    finally:
        # What a killed interview left elsewhere is cleared at this end too, not only when
        # another interview starts beside it.
        elsewhere = sweep_listed(but=folder)
        if elsewhere:
            print(
                json.dumps(
                    {
                        "warning": "what a killed interview left of its credential in a folder "
                        "the list of interviews names could not all be removed: a person looks "
                        "at those folders",
                        "calls_not_cleared": str(elsewhere),
                    },
                    sort_keys=True,
                ),
                file=sys.stderr,
            )
    if uncleared:
        return _fail(
            "the interview ended, but a call's credential files could not all be removed: a "
            "person looks at the calls' folders",
            calls_not_cleared=str(uncleared),
        )
    return held.ended or 0


def _lines_of_a_terminal() -> Iterator[str]:
    """What a person types at a terminal, line by line, each line whole.

    A terminal in its ordinary mode hands a program no more than its own buffer holds: on macOS
    a line of 1,024 bytes or more never arrives, and nothing says so. The line editor ``input``
    uses once :mod:`readline` is loaded reads the terminal key by key and has no such limit.
    """
    while True:
        try:
            yield input() + "\n"
        except EOFError:
            return


def _line_editor() -> bool:
    """Whether ``input`` can read this terminal with the line editor, every character whole.

    Only where both ends are the terminal; and only where the locale writes UTF-8, since in any
    other the editor drops a character such as the degree sign without a word.
    """
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    if locale.nl_langinfo(locale.CODESET).upper().replace("-", "") != "UTF8":
        return False
    try:
        import readline  # noqa: F401 - loaded for what it does to input()
    except ImportError:
        return False
    return True


def _intake(args: argparse.Namespace) -> int:
    if not _line_editor():
        if sys.stdin.isatty():
            print(LONG_LINES)
        return intake(args, os.environ, sys.stdin, print)
    terminal = sys.stdin.fileno()
    before = termios.tcgetattr(terminal)

    def as_it_was() -> None:
        # The line editor turns the echo off while it reads; a stop signal ends the process there.
        termios.tcsetattr(terminal, termios.TCSANOW, before)

    return intake(args, os.environ, _lines_of_a_terminal(), print, as_it_was)


def add_parser(subparsers: Any) -> None:  # noqa: ANN401 - argparse's private subparsers type
    """Register ``collaborate intake``."""
    collaborate = subparsers.add_parser(
        "collaborate", help="work with a model on a brief; the model carries out nothing"
    )
    actions = collaborate.add_subparsers(dest="collaborate_action", required=True)
    made = actions.add_parser(
        "intake",
        help="an interview at the terminal that ends in a checked brief a person confirms",
        description=(
            "An interview with one person that ends in a brief. Each answer of the model is one "
            "checked action; every write is a proposal the person confirms by its sha256."
        ),
    )
    made.add_argument(
        "--operator", required=True, help="the person's name, recorded on their lines"
    )
    made.add_argument(
        "--out",
        type=Path,
        required=True,
        help="the interview's folder: absent or empty, and never in or beside a run's folder",
    )
    made.add_argument(
        "--params",
        type=Path,
        required=True,
        help=(
            "the parameters file the run will be started with, validated as a run's: read for "
            "its held-out canaries and roots, so the interview is held to them too"
        ),
    )
    made.add_argument(
        NOTHING_HELD_OUT,
        action="store_true",
        help=(
            "the run holds nothing out: allowed only when the parameters name no held-out root "
            "and no held-out canary, and recorded in the interview's record"
        ),
    )
    made.set_defaults(func=_intake)
