r"""R-PG-05, CRITERIA.md §2.6 rule 2: the host check.

Usage (on the authoring host)::

    python -I hostcheck.py [--commands <commands.md>]

It lists the authoring host's processes, every user's (``ps -axww -o pid=,command=``; on macOS
``-ax`` lists other accounts' processes with their arguments, and ``-ww`` never cuts a long
line), and matches each against the patterns ``commands.md`` lists between its two host-check
markers. It prints one line: ``clear``, or the names of the patterns found, with the time. Nothing
else: no command line, process id or user is printed.

**A pattern is one launcher's full path** (§2.6 rule 2), never a bare subcommand, so a builder's
test or another job's ``physgate`` subcommand does not match. It matches a process whose command
holds that path as one whole word (bounded by the start or end of the command or by whitespace):
the launcher run by its full path, or an interpreter running it by its full path. A launcher run
by a relative path, or a copy of it at another path, does not match; the sheets that start the
other jobs start them by full path.

Each pattern line is ``<name> = <absolute path>``. A pattern that is not an absolute path, that
still holds a placeholder (``<`` or ``>``), or whose name repeats, refuses the check: an unreadable
pattern list, or a process list that cannot be read, is never "clear".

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


def patterns(text: str) -> dict[str, str]:
    """The host-check patterns between ``commands.md``'s two markers, by name.

    Raises:
        RefusedError: the markers are not there once each, or a line is not
            ``<name> = <absolute path>`` with a name that repeats nowhere and no placeholder.
    """
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise RefusedError("commands.md does not hold its host-check markers once each")
    block = text.split(BEGIN, 1)[1].split(END, 1)[0]
    found: dict[str, str] = {}
    for raw in block.splitlines():
        line = raw.strip()
        if not line or line.startswith("```"):
            continue
        name, sep, path = (part.strip() for part in line.partition(" = "))
        if not sep or not NAME.fullmatch(name):
            raise RefusedError("a host-check line is not '<name> = <absolute path>'")
        if name in found:
            raise RefusedError(f"the host-check pattern {name} is listed twice")
        if not path.startswith("/") or "<" in path or ">" in path or "\n" in path:
            raise RefusedError(f"the host-check pattern {name} is not a launcher's full path")
        found[name] = path
    if not found:
        raise RefusedError("commands.md lists no host-check pattern")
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
    commands: Path = COMMANDS,
    procs: list[tuple[int, str]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """The host check's one line: ``clear``, or the pattern names found, with the time."""
    listed = patterns(commands.read_text(encoding="utf-8"))
    at = now if now is not None else pins.now_utc()
    names = found_in(listed, processes() if procs is None else procs, os.getpid())
    if not names:
        return {"utc": pins.utc_text(at), "host": "clear"}
    return {"utc": pins.utc_text(at), "host": "found", "patterns": names}


def main(argv: list[str] | None = None) -> int:
    """Print the host check's line; exit 0 if clear, 1 if a pattern is found, 2 if refused."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--commands", type=Path, default=COMMANDS)
    args = parser.parse_args(argv)
    try:
        line = check(args.commands)
    except (RefusedError, OSError) as exc:
        print(json.dumps({"utc": pins.utc_text(pins.now_utc()), "refused": str(exc)}))
        return 2
    print(json.dumps(line, sort_keys=True))
    return 0 if line["host"] == "clear" else 1


if __name__ == "__main__":
    sys.exit(main())
