"""``physgate collaborate intake --operator NAME --out DIR``: an interview that ends in a brief.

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
(:data:`FROM_THE_MODEL`). A proposal's sha256 and the words to confirm it are this command's
lines, so text of the model's that imitates them is still marked as the model's.

**What is written.** Only the interview's own folder, which must be absent or empty, be named
as an interview's id is (letters, digits, ``_`` and ``-``), and lie neither in nor beside a
run's folder nor in a tier store or a held-out root (the rule a set of concept alternatives is
held to). In it: the record (``conversation.jsonl``, appended), each call's folder
(``calls/NNNN``), each proposed brief (``proposals/<sha256>.md``, written beside its name and
renamed into place) and the frozen brief. No path is made from anything the model wrote: a
proposal is named by the digest this command computed, and a digest the model or the person
gives is only compared.

**What is read.** The person's input, the environment's credential, the interview's own folder,
the canaries the harness's rubric promotions recorded, and, where the person names one with
``--params``, a run's parameters file for its held-out canaries and roots. Nothing of a run, a
tier store, a held-out set or a review is opened.

**Canaries.** Every prompt before it is sent, every call's stream, every proposed brief and the
brief at its freeze are held to the canaries (the check a person's words are held to before
they reach a role session). One shown ends the interview with status 1 and words for a person;
the stream is left where the call wrote it. Without ``--params`` the held-out tier's canaries
are not known here and only the reviewers' material is looked for: the record's first line says
which were.

**The credential.** A call puts it in its own folder while it runs and removes it when it ends.
This command removes it again, with every debug log a call's folder holds, at each end it can
catch: its end, an error and each stop signal. A kill is not caught, so every command first
removes what a killed one left in any interview's folder beside the one it is given
(:func:`sweep`): only in a folder that holds what an interview writes and nothing else, only in
its calls' folders, and only while no command holds that interview.

The exit status is 0 when the interview ended; 1 when it stopped on a canary; the waiting
status a run halted on the account's usage limit ends with when a call stopped on that; and 2
when the command was refused before any call, the record could not be written, or a call's
credential files could not all be removed.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import signal
import sys
import threading
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import Any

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
from physgate.knowledge.promote import KNOWLEDGE_ROOT, PROMOTIONS_NAME, canaries
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.common import utc_now, utc_stamp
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
from physgate.orchestrator.run_config import endpoint_of, harness_root
from physgate.orchestrator.stop_signals import STOP_SIGNALS, driving, on_stop_signals
from physgate.orchestrator.trajectory import read_sealed
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT

EXIT_REFUSED = 2
EXIT_STOPPED_ON_A_CANARY = 1
BASE_URL_VARIABLE = "ANTHROPIC_BASE_URL"

CALLS_DIR = "calls"
PROPOSALS_DIR = "proposals"
#: Everything an interview's folder holds at its top. A folder that holds anything else is not
#: swept, and is no interview's.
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
CONFIRM, START, END = "/confirm", "/start", "/end"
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
    folders could not be cleared.

    Raises:
        OSError: the folder cannot be listed.
    """
    if folder.is_symlink() or not folder.is_dir():
        return 0
    held = set(os.listdir(folder))
    if not {CALLS_DIR, RECORD_NAME} <= held or not held <= OWN:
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
            if not _no_call_runs(one):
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
        OSError: the root, or a folder in it, cannot be listed.
    """
    try:
        with os.scandir(root) as entries:
            inside = sorted(e.path for e in entries if e.is_dir(follow_symlinks=False))
    except FileNotFoundError:
        return 0
    return sum(remove_left_secrets(Path(one)) for one in inside)


_Handler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


@contextlib.contextmanager
def removing_on_stop(folder: Path) -> Iterator[None]:
    """Inside, a stop signal removes the interview's calls' credential files before anything else.

    Entered inside the harness's own handling of the same signals, which ends the process and
    never returns: so the removal here runs first, and then what the signal had before is
    called. Installed from the main thread only; a signal left ignored stays so; each is put
    back on the way out.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before: dict[int, _Handler] = {}

    def on_stop(signum: int, frame: FrameType | None) -> None:
        remove_own(folder)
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
        """
        for line in text.split("\n"):
            self.say(FROM_THE_MODEL + line)

    def _stop_on_canary(self, seen: str, where: str) -> None:
        self._by_the_harness("stop_on_canary", "carried_out", canary=seen, where=where)
        print(
            json.dumps({"error": CANARY_SEEN, "canary": seen, "where": where}, sort_keys=True),
            file=sys.stderr,
        )
        self.ended = EXIT_STOPPED_ON_A_CANARY

    def ended_by_its_input(self) -> None:
        """End the interview because the person's input ended: the harness's line, not theirs."""
        self._by_the_harness("end", "carried_out", "the person's input ended")
        self.ended = 0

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
            self._by_the_harness("end", "carried_out")
            self.ended = 0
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
        part = self.folder / PROPOSALS_DIR / f".{BRIEF_NAME}.part"
        write_whole(part, text.encode("utf-8"))
        os.chmod(part, 0o400)
        try:
            # A rename that never writes over what stands at the brief's name.
            os.link(part, frozen, follow_symlinks=False)
        finally:
            os.unlink(part)
        self._by_the_harness("freeze", "carried_out", brief_sha256=digest, path=BRIEF_NAME)
        self.say(f"[frozen] {frozen} sha256 {digest}")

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
                self.say(
                    "[no answer] the account's usage limit was reached"
                    + (f"; it resets {answered.resets}" if answered.resets else "")
                )
                self.ended = EXIT_WAITING_FOR_LIMIT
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


def _material(params: Mapping[str, Any] | None) -> CanaryCheck:
    """The canaries an interview is held to: the reviewers' material, and a run's held-out ones.

    The reviewers' are every canary the harness's rubric promotions recorded, as a run's check
    reads them. The held-out tier's are known only from a run's parameters, so they are looked
    for only where the person named a parameters file.
    """
    harness = harness_root()
    rubric = canaries(harness / KNOWLEDGE_ROOT / PROMOTIONS_NAME) if harness else frozenset()
    named = (params or {}).get("held_out_canaries")
    held_out = (
        frozenset(one for one in named if isinstance(one, str) and one)
        if isinstance(named, list)
        else frozenset()
    )
    return CanaryCheck(held_out=held_out, review_material=rubric)


def _roots(params: Mapping[str, Any] | None) -> list[str]:
    """The roots the parameters name as held out and as withheld whole, as far as they are text."""
    found: list[str] = []
    for key in ("held_out", "withheld_whole"):
        named = (params or {}).get(key)
        if isinstance(named, list):
            found += [root for root in named if isinstance(root, str) and os.path.isabs(root)]
    return found


def intake(
    args: argparse.Namespace,
    environ: Mapping[str, str],
    typed: Iterable[str],
    say: Say,
) -> int:
    """Hold one interview: ``typed`` is what the person types, line by line; ``say`` shows them."""
    refused = operator_refusal(args.operator)
    if refused is not None:
        return _fail(refused)
    folder = Path(os.path.abspath(args.out))
    if _INTAKE_ID.fullmatch(folder.name) is None:
        return _fail(
            "the interview's folder is named as its id: letters, digits, _ and -, 64 at most"
        )
    params: dict[str, Any] | None = None
    raw = b""
    if args.params is not None:
        try:
            raw = args.params.read_bytes()
            loaded = json.loads(raw)
        except (OSError, ValueError) as exc:
            return _fail("the parameters file cannot be read", reason=type(exc).__name__)
        if not isinstance(loaded, dict):
            return _fail("the parameters file holds no object")
        params = loaded
    # Judged by where the frozen brief will lie, before anything is made: the rule a brief is
    # held to before it is shown to a model, which refuses a run's folder and a tier's too.
    placed = brief_refusal(folder / BRIEF_NAME, _roots(params))
    if placed is not None:
        return _fail("the interview's folder is refused as a brief's place is: " + placed)
    # A link above the folder is followed by the disk itself when its ancestors are asked, and
    # a link at the folder's own name is refused when the folder is opened.
    beside = run_refusal(str(folder), "the interview's folder")
    if beside is not None:
        return _fail(beside + "; an interview is held in a folder of its own, under no run root")
    try:
        left = sweep(folder.parent)
    except OSError as exc:
        return _fail(
            "the folders beside the interview's cannot be looked into for what a killed one left",
            reason=type(exc).__name__,
        )
    if left:
        return _fail(
            "what a killed interview left of its credential, in a folder beside this one or in "
            "it, could not all be removed: a person looks at those folders",
            calls_not_cleared=str(left),
        )
    try:
        credential = credential_for(call.AUTH_MODE, environ)
        base_url = environ.get(BASE_URL_VARIABLE)
        endpoint = endpoint_of(base_url)
        version = call.binary_and_version()[1]
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    settings = call.CallSettings(
        model=call.MODEL,
        effort=call.EFFORT,
        claude_version=version,
        max_output_tokens=call.MAX_OUTPUT_TOKENS,
        max_retries=call.BINARY_MAX_RETRIES,
        wall_clock_s=call.WALL_CLOCK_S,
    )
    check = _material(params)
    try:
        open_folder(folder)
    except OSError as exc:
        return _fail(str(exc) or "the interview's folder cannot be made")
    held = Interview(folder, args.operator, settings, credential, base_url, check, say)
    uncleared = 0
    try:
        # Each call puts the credential on disk while it runs. The folder's lock is held, so no
        # other command's sweep takes a file of this interview; a stop signal removes them, and
        # so does every other end of the command.
        with driving(folder), on_stop_signals(), removing_on_stop(folder):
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
                        "params_sha256": hashlib.sha256(raw).hexdigest()
                        if params is not None
                        else "",
                        "held_out_canaries": Quantity(value=len(check.held_out), unit="1"),
                        "review_canaries": Quantity(value=len(check.review_material), unit="1"),
                    },
                )
                say(
                    f"interview {folder.name} with {args.operator}; write to the model, or "
                    f"{CONFIRM} SHA256, {START} SHA256, {END}"
                )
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
    if uncleared:
        return _fail(
            "the interview ended, but a call's credential files could not all be removed: a "
            "person looks at the calls' folders",
            calls_not_cleared=str(uncleared),
        )
    return held.ended or 0


def _intake(args: argparse.Namespace) -> int:
    return intake(args, os.environ, sys.stdin, print)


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
        help=(
            "the parameters file the run will be started with: read only for its held-out "
            "canaries and roots, so the interview is held to them too"
        ),
    )
    made.set_defaults(func=_intake)
