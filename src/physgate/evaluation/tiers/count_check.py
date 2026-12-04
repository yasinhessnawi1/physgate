"""The count check: one reading of a tier-set store, in counts only, with the register's own code.

    python -I -B -m physgate.evaluation.tiers.count_check --store S [--expect ROLE.COUNT=N ...]

For each role (``control``, ``firmware``, ``whole_run``) it reads, as the exposure register reads
them (:mod:`physgate.evaluation.tiers.exposure`): the role's versions; its run roots registered,
not there, and not read whole; the directories beneath them settled by hand; the run directories;
the run-less decomposition directories, and of them those that would mark a version of the role
and those that would refuse every reader of the register; the versions with an exposure line in
the register; and the versions exposed on a fresh scan. It is what protects a tier set before it
is measured on: a store that should hold one version and nothing else is shown to hold exactly
that, and a store whose run roots were registered for a round is shown to hold those and still
nothing else.

**Counts only.** It prints fixed words and numbers, never a name, a path, an id, a digest or a
brief, on its refusals too: a read that refuses is said by the error's class and the register's
own one-word reason, never by the error's text, which names paths. Its output is sent on from the
terminal that holds the held-out tier, so anything else in it would carry that tier out. A command
line it refuses is refused in fixed words too, repeating nothing of what was typed.

**Expected counts.** ``--expect ROLE.COUNT=N``, as often as needed, names a count and what it must
be; once any is given, every count not named is expected to be 0. It exits 0 only when every read
succeeded and, where counts were expected, every count is as expected; 1 otherwise, so a count
that could not be read never passes; 2 for a command line it refuses. A ``--store`` that is not a
directory is refused (exit 1) rather than read as an empty store, since an empty store reads 0 on
every line, which is the shape that passes.

What it does on the machine, so whoever runs it knows:

- it reads each role's register and run-roots log as every reader does: under the readers' shared
  lock, whose lock file the reader opens with ``O_CREAT`` (a store with a version has it already);
- it reads every version as every reader of the register does, each tier's digest recomputed from
  the tier's bytes in this process, the protected tiers' too; nothing of them is printed;
- it walks the registered run roots and the withheld root's baseline records with the register's
  own walk, reads each run-less decomposition directory with the register's own reading, and for a
  review no command has scanned, scans its streams in memory and asks the process table whether
  that review's session still runs; nothing is signalled;
- it writes nothing: the register keeps what a scan of a finished review's stream came to beside
  it, and this check turns that off in its own process for as long as it reads (bytecode is the
  interpreter's own matter: run it with ``-B``).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn, get_args

from physgate.evaluation.tiers import exposure
from physgate.evaluation.tiers.manifest import TierSet
from physgate.evaluation.tiers.store import withheld_root
from physgate.evaluation.tiers.task import Role

#: Each count, by the key ``--expect`` names it with, and the words it is printed with.
LINES: tuple[tuple[str, str], ...] = (
    ("versions", "versions of the role"),
    ("run_roots_registered", "run roots registered"),
    ("run_roots_not_there", "run roots not there"),
    ("run_roots_not_read_whole", "run roots not read whole"),
    ("settled_by_hand", "directories settled by hand"),
    ("run_directories", "run directories"),
    ("run_less_decomposition_directories", "run-less decomposition directories"),
    ("would_mark_a_version", "  that would mark a version of the role"),
    ("would_refuse_every_reader", "  that would refuse every reader of the register"),
    ("versions_with_an_exposure_line", "versions with an exposure line in the register"),
    ("versions_exposed_on_a_fresh_scan", "versions exposed on a fresh scan"),
)
KEYS: tuple[str, ...] = tuple(key for key, _ in LINES)
ROLES: tuple[Role, ...] = get_args(Role)
#: The counts the walk of the run roots gives; a walk that refuses refuses each of them.
WALKED: tuple[str, ...] = KEYS[2:9]
#: A word of the register's own (a reason, an error's class) that may be printed: letters and
#: underscores alone, so it can name nothing on the machine.
_WORD = re.compile(r"[A-Za-z_]{1,60}")
_EXPECT = re.compile(r"(?P<role>[a-z_]+)\.(?P<key>[a-z_]+)=(?P<value>[0-9]{1,9})")


@dataclass(frozen=True)
class Refused:
    """A read that refused: the error's class and the register's reason, as plain words."""

    error: str
    reason: str

    def __str__(self) -> str:
        """The refusal in fixed words."""
        return f"refused (error {self.error}, reason {self.reason})"


Count = int | Refused
Counts = dict[str, Count]


def _refused(exc: BaseException) -> Refused:
    context = getattr(exc, "context", None)
    reason = context.get("refused_because") if isinstance(context, dict) else None
    error = type(exc).__name__
    return Refused(
        error=error if _WORD.fullmatch(error) else "unnamed",
        reason=reason if isinstance(reason, str) and _WORD.fullmatch(reason) else "unnamed",
    )


def _read[T](read: Callable[[], T]) -> T | Refused:
    try:
        return read()
    except Exception as exc:  # noqa: BLE001 - only its class and the register's word are said
        return _refused(exc)


@contextmanager
def _keeping_no_scans() -> Iterator[None]:
    """The register's reads keep no scan while the body runs, in this process; then as before."""
    was = exposure.KEEP_SCANS
    exposure.KEEP_SCANS = False
    try:
        yield
    finally:
        exposure.KEEP_SCANS = was


def _walked(store: Path, role: Role, roots: Sequence[Path], known: Mapping[str, TierSet]) -> Counts:
    """What the register's own walk of the run roots finds, as its survey walks them, counted."""
    settled = exposure._settled(store, role)  # noqa: SLF001 - the register's own reading
    walk = exposure._Walk(runs=[], records=[], settled=settled)  # noqa: SLF001
    for root in roots:
        exposure._walk(root, walk, required=True)  # noqa: SLF001
    withheld = withheld_root(store, role)
    exposure._walk(withheld / exposure.BASELINE_RECORDS, walk, required=False, trials=True)  # noqa: SLF001
    runs = set(walk.runs)
    found = set(walk.decompositions)
    marking = refusing = 0
    for directory in sorted(found):
        try:
            findings = exposure._decomposition_findings(directory, known, settled, withheld)  # noqa: SLF001
        except Exception:  # noqa: BLE001 - the register's own refusal, of whatever kind
            refusing += 1
            continue
        marking += bool(findings)
    return {
        "run_roots_not_there": len(walk.missing),
        "run_roots_not_read_whole": len(set(walk.unread)),
        # A hand mark settles a directory only while it is the directory a person looked at.
        "settled_by_hand": sum(
            exposure._settle_key(d) in settled  # noqa: SLF001
            for d in sorted(found | runs)
        ),
        "run_directories": len(runs),
        "run_less_decomposition_directories": len(found),
        "would_mark_a_version": marking,
        "would_refuse_every_reader": refusing,
    }


def role_counts(store: Path, role: Role) -> Counts:
    """Every count of one role of ``store``, each a number or the refusal of its read."""
    known = _read(lambda: exposure.versions(store, role))
    roots = _read(lambda: exposure.run_roots(store, role))
    counts: Counts = {
        "versions": known if isinstance(known, Refused) else len(known),
        "run_roots_registered": roots if isinstance(roots, Refused) else len(roots),
    }
    if isinstance(known, Refused):
        counts.update(dict.fromkeys(WALKED, known))
    elif isinstance(roots, Refused):
        counts.update(dict.fromkeys(WALKED, roots))
    else:
        walked = _read(lambda: _walked(store, role, roots, known))
        counts.update(dict.fromkeys(WALKED, walked) if isinstance(walked, Refused) else walked)
    counts["versions_with_an_exposure_line"] = _read(
        lambda: len(
            {
                line.version
                for line in exposure.register_lines(store, role)
                if line.kind == "exposure"
            }
        )
    )
    counts["versions_exposed_on_a_fresh_scan"] = _read(
        lambda: len(exposure.exposed_versions(store, role))
    )
    return counts


def store_counts(store: Path) -> dict[Role, Counts]:
    """Every count of every role of ``store``, read once each, and nothing written."""
    with _keeping_no_scans():
        return {role: role_counts(store, role) for role in ROLES}


def differences(
    found: Mapping[Role, Counts], expected: Mapping[tuple[str, str], int]
) -> list[tuple[Role, str, Count, int]]:
    """Each count that is not as expected: a count not named in ``expected`` is expected 0."""
    return [
        (role, key, got, want)
        for role in ROLES
        for key in KEYS
        if (got := found[role][key]) != (want := expected.get((role, key), 0))
    ]


class _CommandLineRefused(Exception):  # noqa: N818 - a refusal said in fixed words, not a fault
    """The command line is not one this check reads; nothing of it is repeated."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse's own words repeat what was typed, a path among it: none of it is said.
        raise _CommandLineRefused


def _expectation(text: str) -> tuple[str, str, int]:
    found = _EXPECT.fullmatch(text)
    if found is None or found["role"] not in ROLES or found["key"] not in KEYS:
        raise _CommandLineRefused
    return found["role"], found["key"], int(found["value"])


def _parser() -> _Parser:
    keys = ", ".join(KEYS)
    parser = _Parser(
        prog="python -I -B -m physgate.evaluation.tiers.count_check",
        description="One reading of a tier-set store, in counts only; nothing is written.",
    )
    parser.add_argument("--store", type=Path, required=True, help="the tier-set store")
    parser.add_argument(
        "--expect",
        action="append",
        default=[],
        metavar="ROLE.COUNT=N",
        help=(
            f"a count and what it must be; once any is given, every count not named is expected "
            f"to be 0. ROLE is one of {', '.join(ROLES)}; COUNT is one of {keys}"
        ),
    )
    return parser


def _report(found: Mapping[Role, Counts], expected: Mapping[tuple[str, str], int] | None) -> int:
    for role in ROLES:
        print(f"== {role}")
        for key, words in LINES:
            print(f"{words} [{key}]: {found[role][key]}")
    refused = sum(isinstance(c, Refused) for counts in found.values() for c in counts.values())
    print(f"reads refused: {refused}")
    if expected is None:
        print("expected counts: none given")
        return 1 if refused else 0
    differ = differences(found, expected)
    if not differ:
        print("expected counts: every count as expected")
    else:
        print(f"expected counts: {len(differ)} differ")
        for role, key, got, want in differ:
            print(f"  differs: {role}.{key}: read {got}, expected {want}")
    return 1 if refused or differ else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Read the store in counts only, print them, and compare them with the counts expected."""
    try:
        try:
            args = _parser().parse_args(argv)
            expected: dict[tuple[str, str], int] = {}
            for role, key, value in map(_expectation, args.expect):
                if expected.setdefault((role, key), value) != value:
                    raise _CommandLineRefused
        except _CommandLineRefused:
            print("the command line is refused: see --help for what it reads")
            return 2
        store: Path = args.store
        if not store.is_dir():
            print("the store is not a directory: nothing was read")
            return 1
        found = store_counts(store.resolve())
        return _report(found, expected if args.expect else None)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - nothing but a class name is said
        name = type(exc).__name__
        print(f"the count check failed: {name if _WORD.fullmatch(name) else 'unnamed'}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
