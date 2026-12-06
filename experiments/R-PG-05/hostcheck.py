r"""R-PG-05, CRITERIA.md §2.6 rule 2: the host check.

Usage (on the authoring host)::

    python -I hostcheck.py --filled <filled patterns.json> --filled-sha256 <sha256>
        [--commands <commands.md>]

It lists the authoring host's processes, every user's (``ps -axww -o pid=,command=``; on macOS
``-ax`` lists other accounts' processes with their arguments, and ``-ww`` never cuts a long
line), and matches each against the launchers' full paths. It prints one line: ``clear``, or the
labels of the patterns found, with the time. Nothing else: no path, command line, process id or
user is printed.

**Where the patterns come from** (ruled 6.12.2026). The committed ``commands.md`` lists, between
its two host-check markers, one line per launcher, ``<label> = <LAUNCHER:<key>>``: a named
placeholder that stands for that launcher's absolute path on the authoring host. The paths name
the host's accounts and private places, so they are never committed: they are filled in a file
kept outside the repository, a JSON object ``{"<LAUNCHER:<key>>": "<absolute path>", ...}``,
whose sha256 "Proof filled" records. Before it is used, that file is held to:
- exactly the committed file's placeholder set;
- every value an absolute path, with no placeholder left in it;
- its sha256, equal to the one given (``--filled-sha256``).

Anything else refuses the check, and a refused check is never "clear" (so the check refuses until
every launcher's path is filled).

**A pattern is one launcher's full path** (§2.6 rule 2), never a bare subcommand, so a builder's
test or another job's ``physgate`` subcommand does not match. It matches a process whose command
holds that path as one whole word (bounded by the start or end of the command or by whitespace):
the launcher run by its full path, or an interpreter running it by its full path. Every launch in
this procedure uses the launcher's absolute path (``commands.md``): a launcher started by a
relative path is a fault of the procedure that started it, not a miss of the check.

**It sees the authoring host only.** A job on the run account on another machine is kept out of
``W1`` by the orchestrator's sequencing alone (R7 item 12).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pins  # noqa: E402
from pins import RefusedError  # noqa: E402

COMMANDS = pins.HERE / "commands.md"
BEGIN = "<!-- host-check patterns begin -->"
END = "<!-- host-check patterns end -->"
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
PS = ("ps", "-axww", "-o", "pid=,command=")


PLACEHOLDER = re.compile(r"<LAUNCHER:[a-z0-9_]+>")


def placeholders(text: str) -> dict[str, str]:
    """The committed sheet's host-check lines: each label's named placeholder.

    Raises:
        RefusedError: the markers are not there once each, or a line is not
            ``<label> = <LAUNCHER:<key>>`` with a label and a placeholder that repeat nowhere.
    """
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise RefusedError("commands.md does not hold its host-check markers once each")
    block = text.split(BEGIN, 1)[1].split(END, 1)[0]
    found: dict[str, str] = {}
    for raw in block.splitlines():
        line = raw.strip()
        if not line or line.startswith("```"):
            continue
        name, sep, holder = (part.strip() for part in line.partition(" = "))
        if not sep or not NAME.fullmatch(name) or not PLACEHOLDER.fullmatch(holder):
            raise RefusedError("a host-check line is not '<label> = <LAUNCHER:<key>>'")
        if name in found or holder in found.values():
            raise RefusedError(f"the host-check line {name} is listed twice")
        found[name] = holder
    if not found:
        raise RefusedError("commands.md lists no host-check pattern")
    return found


def patterns(text: str, filled: bytes, sha256: str) -> dict[str, str]:
    """Each label's launcher path: the committed placeholders, filled from the file kept outside.

    Raises:
        RefusedError: the filled file's sha256 is not the one given, it does not fill exactly the
            committed placeholders, or a value is not an absolute path.
    """
    holders = placeholders(text)
    if pins.sha256_bytes(filled) != sha256:
        raise RefusedError("the filled patterns are not the file whose sha256 was recorded")
    try:
        given = json.loads(filled)
    except ValueError as exc:
        raise RefusedError("the filled patterns are not a JSON object") from exc
    if not isinstance(given, dict) or set(given) != set(holders.values()):
        raise RefusedError("the filled patterns do not fill exactly the committed placeholders")
    found: dict[str, str] = {}
    for name, holder in holders.items():
        path = given[holder]
        if (
            not isinstance(path, str)
            or not os.path.isabs(path)
            or "<" in path
            or ">" in path
            or "\n" in path
        ):
            raise RefusedError(f"the pattern {name} is not a launcher's absolute path")
        found[name] = path
    return found


def processes() -> list[tuple[int, str]]:
    """Every process on this host, every user's, with its whole command line."""
    done = subprocess.run(list(PS), capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RefusedError("the process list could not be read")
    return parse_ps(done.stdout)


def parse_ps(text: str) -> list[tuple[int, str]]:
    """``ps -o pid=,command=``'s lines as (pid, command)."""
    out = []
    for raw in text.splitlines():
        pid, _, command = raw.strip().partition(" ")
        if pid.isdigit():
            out.append((int(pid), command.strip()))
    return out


def holds(command: str, path: str) -> bool:
    """Whether ``command`` holds ``path`` as one whole word."""
    return re.search(r"(?:^|\s)" + re.escape(path) + r"(?:\s|$)", command) is not None


def found_in(listed: dict[str, str], procs: list[tuple[int, str]], own: int) -> list[str]:
    """The names of the patterns some process other than ``own`` holds, sorted."""
    return sorted(
        name
        for name, path in listed.items()
        if any(holds(command, path) for pid, command in procs if pid != own)
    )


def check(
    filled: Path,
    sha256: str,
    commands: Path = COMMANDS,
    procs: list[tuple[int, str]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """The host check's one line: ``clear``, or the labels found, with the time."""
    listed = patterns(commands.read_text(encoding="utf-8"), filled.read_bytes(), sha256)
    at = now if now is not None else pins.now_utc()
    names = found_in(listed, processes() if procs is None else procs, os.getpid())
    if not names:
        return {"utc": pins.utc_text(at), "host": "clear"}
    return {"utc": pins.utc_text(at), "host": "found", "patterns": names}


def main(argv: list[str] | None = None) -> int:
    """Print the host check's line; exit 0 if clear, 1 if a pattern is found, 2 if refused."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--filled", type=Path, required=True)
    parser.add_argument("--filled-sha256", required=True)
    parser.add_argument("--commands", type=Path, default=COMMANDS)
    args = parser.parse_args(argv)
    try:
        line = check(args.filled, args.filled_sha256, args.commands)
    except (RefusedError, OSError) as exc:
        print(json.dumps({"utc": pins.utc_text(pins.now_utc()), "refused": str(exc)}))
        return 2
    print(json.dumps(line, sort_keys=True))
    return 0 if line["host"] == "clear" else 1


if __name__ == "__main__":
    sys.exit(main())
