"""Copy one phase of R-OR-04's driver records into the experiment's evidence, redacted.

`experiments/R-OR-04/CRITERIA.md` section 8b: the records are copied into the experiment's
evidence unchanged, with one exception, because the repository is public. The stamps hold the
absolute path of the user's home directory and the machine's host name. This script replaces,
in every evidence file, the home directory's path by `~` and the host name by `<host>`, and
changes nothing else. It writes `SHA256SUMS` over the redacted files beside them, and a second
`SHA256SUMS` over the raw files to a path outside the repository, whose own sha256 it prints
for `RESULT.md` to cite.

The files of one phase are, per arm, the driver's `<arm>.log` and `<arm>/results.json`; they
are written as `<arm>.log` and `<arm>_results.json`. The script works on bytes, so every byte
outside a replaced span is the raw file's byte. It refuses, and writes nothing, if a file is
missing, if the destination already holds a file, if the raw sums would land inside the
repository or over an existing file, or if the user's name or the host name is still found in
a redacted file (a place the two rules do not cover, which this script may not change).

Usage::

    python scripts/experiment/r_or_04/redact_evidence.py \
        --source <out>/registered --dest experiments/R-OR-04/evidence/registered \
        --raw-sums <private path>/registered.raw.SHA256SUMS
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import socket
import sys
from dataclasses import dataclass
from pathlib import Path

ARMS = ("fake", "real", "tool", "session-request", "session-tool", "torn", "detached")
HOME_TOKEN = b"~"
HOST_TOKEN = b"<host>"


class RefusedError(Exception):
    """The script will not write: the reason is the message."""


@dataclass(frozen=True)
class Redacted:
    """One evidence file: its name in the evidence, its raw and redacted bytes, the counts."""

    name: str
    raw: bytes
    redacted: bytes
    home_replaced: int
    host_replaced: int


def host_forms(hosts: list[str]) -> list[str]:
    """Each host name and its short form (before the first dot), longest first, no repeats."""
    forms: set[str] = set()
    for host in hosts:
        if host:
            forms.add(host)
            forms.add(host.split(".", 1)[0])
    return sorted((f for f in forms if f), key=lambda f: (-len(f), f))


def redact(data: bytes, home: str, hosts: list[str]) -> tuple[bytes, int, int]:
    """Replace the home path by `~` and each host form by `<host>`; return the counts."""
    home_re = re.compile(re.escape(home.rstrip("/").encode()) + rb"(?![A-Za-z0-9._-])")
    data, home_n = home_re.subn(HOME_TOKEN, data)
    host_n = 0
    for form in host_forms(hosts):
        host_re = re.compile(
            rb"(?<![A-Za-z0-9.-])" + re.escape(form.encode()) + rb"(?![A-Za-z0-9-])",
            re.IGNORECASE,
        )
        data, n = host_re.subn(HOST_TOKEN, data)
        host_n += n
    return data, home_n, host_n


def leftovers(data: bytes, home: str, hosts: list[str]) -> list[str]:
    """What a redacted file still names: the user's name or any host form."""
    found: list[str] = []
    user = Path(home.rstrip("/")).name
    if user and user.encode().lower() in data.lower():
        found.append("the user's name")
    for form in host_forms(hosts):
        if form.encode().lower() in data.lower():
            found.append("the host name")
            break
    return found


def sums(files: dict[str, bytes]) -> bytes:
    """A `shasum -a 256` style listing, one line per file, sorted by name."""
    lines = [f"{hashlib.sha256(files[name]).hexdigest()}  {name}\n" for name in sorted(files)]
    return "".join(lines).encode()


def repository_of(path: Path) -> Path | None:
    """The nearest folder at or above `path` that holds `.git`, if any."""
    for each in (path, *path.parents):
        if (each / ".git").exists():
            return each
    return None


def plan(source: Path, home: str, hosts: list[str]) -> list[Redacted]:
    """Read and redact every file of the phase in memory; refuse before anything is written."""
    out: list[Redacted] = []
    for arm in ARMS:
        for raw_path, name in (
            (source / f"{arm}.log", f"{arm}.log"),
            (source / arm / "results.json", f"{arm}_results.json"),
        ):
            if not raw_path.is_file():
                raise RefusedError(f"missing record: {name}")
            raw = raw_path.read_bytes()
            redacted, home_n, host_n = redact(raw, home, hosts)
            left = leftovers(redacted, home, hosts)
            if left:
                raise RefusedError(f"{name} still names {' and '.join(left)} after the two rules")
            out.append(Redacted(name, raw, redacted, home_n, host_n))
    return out


def run(source: Path, dest: Path, raw_sums: Path, home: str, hosts: list[str]) -> dict[str, object]:
    """Write the redacted phase, its `SHA256SUMS` and the private raw sums; return the counts."""
    if not home or home.rstrip("/") in ("", "/"):
        raise RefusedError("no home directory to replace")
    if dest.exists() and any(dest.iterdir()):
        raise RefusedError("the destination already holds files")
    raw_sums = raw_sums.resolve()
    if raw_sums.exists():
        raise RefusedError("the raw sums file already exists")
    repo = repository_of(dest.resolve().parent if not dest.exists() else dest.resolve())
    if repo is not None and raw_sums.is_relative_to(repo):
        raise RefusedError("the raw sums must be kept outside the repository")
    files = plan(source, home, hosts)
    dest.mkdir(parents=True, exist_ok=True)
    for each in files:
        (dest / each.name).write_bytes(each.redacted)
    redacted_sums = sums({each.name: each.redacted for each in files})
    (dest / "SHA256SUMS").write_bytes(redacted_sums)
    raw_listing = sums({each.name: each.raw for each in files})
    raw_sums.parent.mkdir(parents=True, exist_ok=True)
    raw_sums.write_bytes(raw_listing)
    return {
        "files": {
            each.name: {"home": each.home_replaced, "host": each.host_replaced} for each in files
        },
        "home_replaced": sum(each.home_replaced for each in files),
        "host_replaced": sum(each.host_replaced for each in files),
        "redacted_sums_sha256": hashlib.sha256(redacted_sums).hexdigest(),
        "raw_sums_sha256": hashlib.sha256(raw_listing).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    """The command: print the counts as JSON and exit 0, or the refusal and exit 2."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--source", type=Path, required=True, help="one phase's out folder")
    parser.add_argument("--dest", type=Path, required=True, help="the phase's evidence folder")
    parser.add_argument("--raw-sums", type=Path, required=True, help="private, outside the repo")
    parser.add_argument("--home", default=str(Path.home()), help="default: this user's home")
    parser.add_argument(
        "--host", action="append", default=None, help="default: this machine's host name"
    )
    args = parser.parse_args(argv)
    hosts = args.host if args.host else [socket.gethostname()]
    try:
        report = run(args.source, args.dest, args.raw_sums, args.home, hosts)
    except RefusedError as why:
        print(json.dumps({"refused": str(why)}))
        return 2
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
