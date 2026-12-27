"""``python -m physgate.concepts propose <brief> --params <file> -n N --seed S --out <folder>``.

Makes one set of concept alternatives and prints one line of JSON saying what it made. It
reads the brief, the parameters file and the credential the parameters' auth mode names from the
environment, as ``physgate decompose`` does; it writes the set's folder and nothing else.

The exit status is 0 when every call asked for was made, whatever each answered (a failed
alternative is a recorded fact, not an error of the command); 1 when the set stopped on a
canary; the waiting status a run halted on the account's usage limit ends with when the set
stopped on that; and 2 when the command was refused before any call, a call raised, or a
call's credential files could not all be removed.

**A canary.** A set is no run, so no register command finds what one of its streams showed.
The command therefore says so on its error stream, in one line of JSON: which alternative's
stream showed it, where that stream is kept, and that a person marks the tier version exposed
by hand in the exposure register (:data:`BY_A_PERSON`). The stream is left where the
call wrote it; the record says the set stopped on a canary and which alternative was withheld.

**The credential.** A call puts the credential in its own folder while it runs and removes it
when it ends. This command removes it again, with every debug log a call's folder holds, when
it ends by any way it can catch: its end, an error, and each signal a run is stopped by. A kill
is not caught, so every command first removes what a killed one left in any set's folder beside
the one it is given (:func:`sweep`): only in a folder that holds what a set writes and nothing
else, only in its calls' folders, and only while no command is making that set. A folder that
holds anything else and still a credential in a call's folder is left as it is and counted as one
a person must look at, so the command is refused and says so.

A set is never made in or beside a run's folder: the exposure register walks every folder
beneath a run root and would walk the set's.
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
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import FrameType
from typing import Any

from pydantic import ValidationError

from physgate.concepts.brief import brief_refusal, run_refusal
from physgate.concepts.propose import (
    MakeCall,
    SetRequest,
    open_folder,
    propose,
)
from physgate.concepts.record import (
    ALTERNATIVES_DIR,
    MOST_ALTERNATIVES,
    RECORD_NAME,
    SEED_MEANING,
    ConceptSet,
)
from physgate.concepts.settings import call_config
from physgate.knowledge.library import LibraryError
from physgate.orchestrator import decompose
from physgate.orchestrator.cli import material_check
from physgate.orchestrator.common import first_problem
from physgate.orchestrator.credentials import (
    DEBUG_LOG_PREFIX,
    KEY_FILE,
    KEY_HELPER,
    LOGIN_FILE,
    MESSAGING_DIR,
    SECRET_VARIABLE,
    credential_for,
    remove_debug_logs,
    remove_secrets,
)
from physgate.orchestrator.decompose import Outcome
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.processes import processes_naming, started_at, stop_tree
from physgate.orchestrator.run_config import harness_root
from physgate.orchestrator.stop_signals import STOP_SIGNALS, driving, on_stop_signals
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT
from physgate.roles import require_registered

EXIT_REFUSED = 2
EXIT_STOPPED_ON_A_CANARY = 1
_SET_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
BASE_URL_VARIABLE = "ANTHROPIC_BASE_URL"

SHOWN = "shown, not measured: a set of alternatives is not a run and no number in it is a result"

#: How a person marks a tier version exposed, in plain words. The register's commands are the
#: evaluation's and are named nowhere in the product: its own help says how they are given.
BY_A_PERSON = (
    "A person marks that version exposed in the exposure register, by hand, at a terminal: "
    "the help of the evaluation's own command for the tier store's versions says how"
)
#: What a person does after a set stopped on a canary of the held-out tier.
HELD_OUT_SEEN = (
    "this set of alternatives was stopped because held-out material showed: a call's stream "
    "showed a canary of the held-out tier the parameters name, so that tier's version is "
    "exposed. A set is no run, so no scan of the register finds what its stream holds. "
    + BY_A_PERSON
)
#: What a person does after a set stopped on a canary of the reviewers' material.
REVIEW_MATERIAL_SEEN = (
    "this set of alternatives was stopped because a call's stream showed a canary of the "
    "reviewers' material. No tier version is marked for that; a person looks at the stream "
    "and at where the brief came from"
)
#: What is said when the sentence written for the next call showed a canary and was not sent.
SENTENCE_SEEN = (
    "this set of alternatives was stopped because the sentence written for the next call "
    "showed a canary, so it was never sent and no stream holds it. A person looks at the "
    "earlier alternatives' plans; if the held-out tier's canary is in one, that tier's "
    "version is exposed. " + BY_A_PERSON
)
#: Everything a set's folder holds at its top: the record, the record while it is written, and
#: the calls' folders. A folder that holds anything else is not swept; a credential left in one is
#: counted (:func:`remove_left_secrets`).
OWN = frozenset({RECORD_NAME, f".{RECORD_NAME}.part", ALTERNATIVES_DIR})
#: How a call's folder is named beneath the calls' folder.
_CALL = re.compile(r"^[0-9]{2}$")
#: The call's settings file in its folder: the one path only that call's process names.
_SETTINGS = "settings.json"


def _fail(message: str, **context: str) -> int:
    print(json.dumps({"error": message, **context}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def build_parser() -> argparse.ArgumentParser:
    """The command's parser: one subcommand, every parameter explicit."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.concepts",
        description="Concept alternatives for one brief, recorded side by side. " + SHOWN + ".",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    made = commands.add_parser("propose", help="make one set of alternatives for a brief")
    made.add_argument("brief", type=Path, help="the brief; never one of a tier or a held-out set")
    made.add_argument("--params", type=Path, required=True, help="a run's parameters file")
    made.add_argument(
        "-n",
        dest="count",
        type=int,
        required=True,
        help=f"how many alternatives to ask for, 1 to {MOST_ALTERNATIVES}",
    )
    made.add_argument("--seed", type=int, required=True, help="recorded; " + SEED_MEANING)
    made.add_argument(
        "--out",
        type=Path,
        required=True,
        help="the set's folder: absent or empty, and never in or beside a run's folder",
    )
    return parser


def _roots(params: Mapping[str, Any]) -> list[str]:
    """The roots the parameters name as held out and as withheld whole, as far as they are text."""
    found: list[str] = []
    for key in ("held_out", "withheld_whole"):
        named = params.get(key)
        if isinstance(named, list):
            found += [root for root in named if isinstance(root, str) and os.path.isabs(root)]
    return found


def _calls(folder: Path, named: str) -> list[Path]:
    """The calls' folders in the folder ``named`` in ``folder``: real, and named as a call's is."""
    calls = folder / named
    if folder.is_symlink() or calls.is_symlink() or not calls.is_dir():
        return []
    return [
        calls / name
        for name in sorted(os.listdir(calls))
        if _CALL.fullmatch(name) and (calls / name).is_dir() and not (calls / name).is_symlink()
    ]


def _no_call_runs(call: Path) -> bool:
    """Whether no process started with ``call``'s settings file runs now; one that does is stopped.

    Asked only while the set's folder is locked against every command that makes a set, so a
    call still running was left by a command killed outright and its answer is read by nothing.
    A process table that cannot be read, or a call still alive after its stop, is no answer.
    """
    settings = str(call / _SETTINGS)
    try:
        for pid in processes_naming(settings):
            stop_tree(pid, started_at(pid))
        return not processes_naming(settings)
    except OSError:
        return False


def _left_in(call: Path) -> bool:
    """Whether ``call``'s folder holds anything the removal would take, or cannot be told."""
    config, state = call / "config", call / "state"
    named = (config / LOGIN_FILE, config / MESSAGING_DIR, state / KEY_FILE, state / KEY_HELPER)
    if any(os.path.lexists(path) for path in named):
        return True
    for where in (call, config):
        try:
            if any(name.startswith(DEBUG_LOG_PREFIX) for name in os.listdir(where)):
                return True
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def _remove_in(call: Path) -> None:
    """Remove the credential's files and every debug log from one call's folder.

    Reached without following a link, as a session's are. The call's own debug log lies at the
    top of its folder and may hold the credential, so it goes with the files in ``config``.
    """
    try:
        remove_secrets(call / "state", call / "config")
    finally:
        remove_debug_logs(call)


def remove_own(folder: Path, calls_dir: str = ALTERNATIVES_DIR) -> int:
    """Remove what the calls of the set this command made left of the credential; never raises.

    For the command's own end, whichever way it ends. Returns how many calls' folders could
    not be cleared (a count, so nothing names or prints a file).
    """
    failed = 0
    try:
        calls = _calls(folder, calls_dir)
    except OSError:
        return 1
    for call in calls:
        try:
            _remove_in(call)
        except (OSError, OrchestratorError):
            failed += 1
    return failed


def remove_left_secrets(
    folder: Path,
    own: frozenset[str] = OWN,
    calls_dir: str = ALTERNATIVES_DIR,
    *,
    count_others: bool = True,
) -> int:
    """Remove what a set killed outright left of its calls' credential in ``folder``.

    ``own`` is what such a folder holds and ``calls_dir`` the calls' folder in it: a set's by
    default, and the guide writer's work folder's where its command asks.

    A kill runs none of the removals a command's end runs. Nothing is touched unless all of
    this holds, so that no folder but a set's, and no set being made, loses a file:

    - ``folder`` is a real folder that holds the calls' folder and nothing a set does not write
      (``own``): a run's folder, a raw trial's and a decomposition's each hold a record of
      their own and are left whole;
    - this process takes the folder's lock for itself alone, without waiting: a command making
      the set holds it shared for as long as it runs (the lock a run's commands hold on a run's
      directory), so a set being made is never swept;
    - for each call's folder that holds any such file, no process started with that call's
      settings file runs, once any that did has been stopped.

    Only a call's ``state`` and ``config`` folders' credential files and its debug logs are
    removed. Returns how many calls' folders could not be cleared. In a folder that holds the
    calls' folder and anything else besides (a file the desktop put there), nothing is removed
    and no process is stopped, and each call's folder that holds any such file is counted;
    without ``count_others`` it is passed over, as the guide writer passes it over.

    Raises:
        OSError: the folder cannot be listed.
    """
    if folder.is_symlink() or not folder.is_dir():
        return 0
    held = set(os.listdir(folder))
    if calls_dir not in held or not (count_others or held <= own):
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
        for call in _calls(folder, calls_dir):
            if not _left_in(call):
                continue
            if not held <= own or not _no_call_runs(call):
                failed += 1
                continue
            try:
                _remove_in(call)
            except (OSError, OrchestratorError):
                failed += 1
        return failed
    finally:
        os.close(lock)


def sweep(
    root: Path,
    own: frozenset[str] = OWN,
    calls_dir: str = ALTERNATIVES_DIR,
    *,
    count_others: bool = True,
) -> int:
    """Remove what killed sets left of the credential in every set's folder directly in ``root``.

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
    return sum(
        remove_left_secrets(Path(one), own, calls_dir, count_others=count_others) for one in inside
    )


_Handler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None


@contextlib.contextmanager
def removing_on_stop(
    folder: Path, calls_dir: str = ALTERNATIVES_DIR, also: Callable[[], None] | None = None
) -> Iterator[None]:
    """Inside, a stop signal removes the set's calls' credential files before anything else.

    Entered inside the harness's own handling of the same signals, which ends the process and
    never returns: so the removal here runs first, and then what the signal had before is
    called. It covers what that handling does not hold: a call's own debug log. Installed from
    the main thread only; a signal left ignored stays so; each is put back on the way out.
    ``also`` is what the caller has to say before the process ends, after the removal.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before: dict[int, _Handler] = {}

    def on_stop(signum: int, frame: FrameType | None) -> None:
        remove_own(folder, calls_dir)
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


def _canary_words(made: ConceptSet, folder: Path) -> dict[str, str]:
    """What the command says, for a person, of the canary its set stopped on."""
    last = made.alternatives[-1] if made.alternatives else None
    if last is None or last.status != "withheld":
        return {"error": SENTENCE_SEEN}
    words = HELD_OUT_SEEN if last.canary == "held_out" else REVIEW_MATERIAL_SEEN
    return {
        "error": words,
        "alternative": f"{last.index:02d}",
        "canary": last.canary,
        "stream": str(folder / last.stream.path),
    }


def _propose(args: argparse.Namespace, environ: Mapping[str, str]) -> int:
    if not 1 <= args.count <= MOST_ALTERNATIVES:
        return _fail(f"a set asks for 1 to {MOST_ALTERNATIVES} alternatives", asked=str(args.count))
    folder = Path(os.path.abspath(args.out))
    if _SET_ID.fullmatch(folder.name) is None:
        return _fail("the set's folder is named as a run is: letters, digits, _ and -, 64 at most")
    # A link above the folder is followed by the disk itself when its ancestors are asked, and
    # a link at the folder's own name is refused when the folder is opened.
    beside = run_refusal(str(folder), "the set's folder", name_it=True)
    if beside is not None:
        return _fail(beside + "; a set is made in a folder of its own, under no run root")
    try:
        left = sweep(folder.parent)
    except OSError as exc:
        return _fail(
            "the folders beside the set's cannot be looked into for what a killed set left",
            reason=str(exc),
        )
    if left:
        return _fail(
            "what a killed set left of its credential, in a folder beside the set's or in it, "
            "could not all be removed: a person looks at those folders",
            calls_not_cleared=str(left),
        )
    try:
        raw = args.params.read_bytes()
        params = json.loads(raw)
    except (OSError, ValueError) as exc:
        return _fail("the parameters file cannot be read", reason=str(exc))
    if not isinstance(params, dict):
        return _fail("the parameters file holds no object")
    # Judged by its path, before a byte of it is read.
    refused = brief_refusal(args.brief, _roots(params))
    if refused is not None:
        return _fail(refused)
    try:
        brief_bytes = args.brief.read_bytes()
        brief = brief_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return _fail("the brief cannot be read as UTF-8 text", reason=str(exc))
    try:
        mode = params.get("auth")
        credential = next(
            (credential_for(known, environ) for known in SECRET_VARIABLE if known == mode), None
        )
        config = call_config(
            params,
            set_id=folder.name,
            seed=args.seed,
            brief_sha256=hashlib.sha256(brief_bytes).hexdigest(),
            credential=credential,
            base_url=environ.get(BASE_URL_VARIABLE),
        )
        require_registered(config.models.roles)
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    except ValidationError as exc:
        return _fail("the parameters are not a complete configuration", reason=first_problem(exc))
    if credential is None:  # the configuration validated, so the mode is a known one
        return _fail("the parameters name no auth mode")
    held = credential

    def make_call(brief: str, *, workdir: Path, prompt: str, session_id: str) -> Outcome:
        # The run's own call, looked up when it is made: its module's name for it is the seam.
        return decompose.call(
            brief,
            config=config,
            workdir=workdir,
            base_url=environ.get(BASE_URL_VARIABLE),
            credential=held,
            prompt=prompt,
            session_id=session_id,
            # No run starts from it and it is never asked for again.
            sketch=True,
        )

    bound: MakeCall = make_call
    uncleared = 0
    try:
        open_folder(folder)
        request = SetRequest(
            folder=folder,
            brief=brief,
            brief_sha256=config.brief_sha256,
            params_sha256=hashlib.sha256(raw).hexdigest(),
            config=config,
            library=harness_root(),
            count=args.count,
            seed=args.seed,
            check=material_check(config),
        )
        # Each call puts the credential on disk while it runs. The folder's lock is held, so
        # no other command's sweep takes a file of this set; a stop signal removes them, and
        # so does every other end of the command.
        with driving(folder), on_stop_signals(), removing_on_stop(folder):
            try:
                made = propose(request, bound)
            finally:
                uncleared = remove_own(folder)
    except (OrchestratorError, LibraryError, OSError) as exc:
        # A file error too: left to end the process by itself it would end it with the status
        # that says a canary was seen.
        if uncleared:
            return _fail(str(exc), **getattr(exc, "context", {}), calls_not_cleared=str(uncleared))
        return _fail(str(exc), **getattr(exc, "context", {}))
    print(json.dumps(_said(made, folder), sort_keys=True))
    if made.stopped_on == "canary_seen":
        # Said first: a removal that failed as well never takes these words away.
        print(json.dumps(_canary_words(made, folder), sort_keys=True), file=sys.stderr)
    if uncleared:
        return _fail(
            "the set was made, but a call's credential files could not all be removed: a "
            "person looks at the calls' folders",
            calls_not_cleared=str(uncleared),
        )
    if made.stopped_on == "canary_seen":
        return EXIT_STOPPED_ON_A_CANARY
    if made.stopped_on == "usage_limit":
        return EXIT_WAITING_FOR_LIMIT
    return 0


def _said(made: ConceptSet, folder: Path) -> dict[str, object]:
    return {
        "set_id": made.set_id,
        "record": str(folder / RECORD_NAME),
        "asked": made.asked.value,
        "alternatives": [
            {"index": one.index, "status": one.status, "session_id": one.session_id}
            for one in made.alternatives
        ],
        "stopped_on": made.stopped_on,
        "note": SHOWN,
    }


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    """Run the command; ``environ`` is the process's own unless a caller names another."""
    args = build_parser().parse_args(argv)
    return _propose(args, os.environ if environ is None else environ)
