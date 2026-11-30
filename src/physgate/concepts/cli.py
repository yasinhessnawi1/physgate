"""``python -m physgate.concepts propose <brief> --params <file> -n N --seed S --out <folder>``.

Makes one set of concept alternatives and prints one line of JSON saying what it made. It
reads the brief, the parameters file and the credential the parameters' auth mode names from the
environment, as ``physgate decompose`` does; it writes the set's folder and nothing else.

The exit status is 0 when every call asked for was made, whatever each answered (a failed
alternative is a recorded fact, not an error of the command); 1 when the set stopped on a
canary; the waiting status a run halted on the account's usage limit ends with when the set
stopped on that; and 2 when the command was refused before any call, or a call raised.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from physgate.concepts.brief import brief_refusal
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
    ConceptSet,
)
from physgate.concepts.settings import call_config
from physgate.knowledge.library import LibraryError
from physgate.orchestrator import decompose
from physgate.orchestrator.cli import material_check
from physgate.orchestrator.common import first_problem
from physgate.orchestrator.credentials import SECRET_VARIABLE, credential_for, remove_secrets
from physgate.orchestrator.decompose import Outcome
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.run_config import harness_root
from physgate.orchestrator.stop_signals import on_stop_signals
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT
from physgate.roles import require_registered

EXIT_REFUSED = 2
EXIT_STOPPED_ON_A_CANARY = 1
_SET_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
BASE_URL_VARIABLE = "ANTHROPIC_BASE_URL"

SHOWN = "shown, not measured: a set of alternatives is not a run and no number in it is a result"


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
    made.add_argument("--seed", type=int, required=True, help="recorded; names the sessions")
    made.add_argument("--out", type=Path, required=True, help="the set's folder: absent or empty")
    return parser


def _roots(params: Mapping[str, Any]) -> list[str]:
    """The roots the parameters name as held out and as withheld whole, as far as they are text."""
    found: list[str] = []
    for key in ("held_out", "withheld_whole"):
        named = params.get(key)
        if isinstance(named, list):
            found += [root for root in named if isinstance(root, str) and os.path.isabs(root)]
    return found


def remove_left_secrets(folder: Path) -> None:
    """Remove what a set killed outright left of its calls' credential in ``folder``.

    A call puts the credential in its own folder while it runs and removes it when it ends; a
    stop signal removes it too. A kill does neither, so the next command naming the folder
    removes it first, before it refuses the folder as not fresh.
    """
    calls = folder / ALTERNATIVES_DIR
    if folder.is_symlink() or calls.is_symlink() or not calls.is_dir():
        return
    for call in sorted(calls.iterdir()):
        if call.is_dir() and not call.is_symlink():
            remove_secrets(call / "state", call / "config")


def _propose(args: argparse.Namespace, environ: Mapping[str, str]) -> int:
    if not 1 <= args.count <= MOST_ALTERNATIVES:
        return _fail(f"a set asks for 1 to {MOST_ALTERNATIVES} alternatives", asked=str(args.count))
    folder = Path(os.path.abspath(args.out))
    if _SET_ID.fullmatch(folder.name) is None:
        return _fail("the set's folder is named as a run is: letters, digits, _ and -, 64 at most")
    try:
        remove_left_secrets(folder)
        raw = args.params.read_bytes()
        params = json.loads(raw)
    except (OSError, ValueError, OrchestratorError) as exc:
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
        )

    bound: MakeCall = make_call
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
        # Each call puts the credential on disk while it runs: a stop signal removes it.
        with on_stop_signals():
            made = propose(request, bound)
    except (OrchestratorError, LibraryError) as exc:
        return _fail(str(exc), **getattr(exc, "context", {}))
    print(json.dumps(_said(made, folder), sort_keys=True))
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
