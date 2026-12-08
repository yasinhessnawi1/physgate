"""R-EV-01's launch: the isolation probe's ten seeds, as CRITERIA.md §4.6 says, and nothing else.

``launch.sh`` beside this file runs it with the evaluation environment's interpreter, from a clean
checkout of the run commit, at a plain terminal in the account that holds the store. It never
imports the harness: it calls ``physgate tiers status`` and ``physgate tiers probe`` exactly as
§4.2 writes them, and reads their one printed line and their exit code.

Commands:

- ``run --store STORE``: one launch. It reads the launch records of earlier attempts and decides
  from them alone which attempt this would be, whether §7.2 allows it, and when that attempt's
  limit ends. It then refuses, running nothing, where §4.6 says it does: ``CLAUDECODE`` set or a
  standard input that is no terminal; the person's two statements of §4.4 not given; a checkout
  that is not clean or not at a run commit §4.6 allows (a second attempt: not the first attempt's
  run commit, or another Python); a pinned file of §4.1 whose digest differs; a ``.probe-*`` entry
  beneath the withheld root; a status entry of the version that is not what §4.1 requires. A
  refused launch is written, with its UTC time and its reason, to the log of refused launches;
  where §7.2 says the refusal ends the experiment, the log says so and every later launch is
  refused. Otherwise it records §4.5 before seed 1, runs the seeds 1 to 10 in order (each seed's
  start written before its call, its end and exit code after it), checks §7.1 after each seed and
  stops at the first void condition, makes the checks that follow the last seed, and prints the
  quantities of §5, the reading of §6, and whether §7.2 requires a second attempt and by when.
- ``practice``: the same launch on a practice store that ``physgate tiers practice`` builds in a
  new temporary directory, with that store's own version, counts and digest in place of §4.1's.
  It writes nothing beneath any other store, and its run is no measurement of any real version.
- ``lines --store STORE --out FILE``: once the experiment has its ending, every exit-0 line of
  every attempt, verbatim, in the order run, written to ``FILE`` (which must not exist), for the
  commit that adds ``RESULT.md`` (§4.6, "The published lines"). Refused before the ending.

What it writes: only in the folder ``r-ev-01`` directly beneath the role's withheld root. There
each attempt has a folder of its own holding its launch record (``launch-record.jsonl``, one JSON
event a line, each written whole and synced before the next step) and each call's standard
output and exit code; refused launches go to ``refused-launches.jsonl`` beside them. Standard
error is not kept. Nothing is written in the checkout.

What it prints: counts, digests, fixed reason words and the reading. Never a task, a brief, a
path of the store, the host, or any error's own words.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import platform
import re
import signal
import socket
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROLE = "control"
WITHHELD = "withheld"
#: The seeds of §4.3, in the order they run.
SEEDS = tuple(range(1, 11))
#: The first attempt starts within this of the freeze; a second within this of the first's end.
LIMIT = timedelta(hours=72)
#: §6: the undecided share "composes" allows, as a fraction: one task in eight.
UNDECIDED_NUMERATOR, UNDECIDED_DENOMINATOR = 1, 8
#: The folder of §4.6 beneath the role's withheld root, and what it holds.
FOLDER = "r-ev-01"
ATTEMPT_PREFIX = "launch-"
RECORD = "launch-record.jsonl"
REFUSED_LOG = "refused-launches.jsonl"
#: What the probe names the place it builds answers in, beneath the withheld root.
PROBE_ENTRY = ".probe-"
#: §4.2's command, run from the checkout's root.
UV_ENV = {"UV_PROJECT_ENVIRONMENT": ".venv-evaluation"}
PHYSGATE = ("uv", "run", "--frozen", "--group", "evaluation", "physgate")
#: The exit code recorded where the command could not be started at all (§7.1 item 2).
ENVIRONMENT_FAILED = 127
#: The refs a run commit is looked for on: the remote's master, or the bundle's copy of it that
#: the account holding the store fetches, or a local master.
MASTER_REFS = ("refs/remotes/origin/master", "refs/remotes/handoff/master", "refs/heads/master")
#: The reasons a status entry gives for a held-out tier a run exposed (§7.1 item 9).
EXPOSED = frozenset({"exposed", "exposed_unchecked"})
#: A refusal at seed 1 that means the version cannot be probed: the experiment ends (§7.2).
UNPROBEABLE = frozenset({"version_exposed", "version_unknown", "tier_changed"})
#: The words of the two statements of §4.4, as the person is asked them.
STATEMENTS = {
    "plain_terminal": (
        "I am at a plain terminal, not inside a harness session or a Claude Code session."
    ),
    "no_live_run": "No real-model run and no review round is live on this machine.",
}
#: What the practice store's own manifest and stand-in check record say (``tiers practice``).
PRACTICE_MODEL = "practice"
PRACTICE_CHECK_SOURCE = "imported"
PRACTICE_IMPLEMENTER = "practice"
#: Refusals that say the experiment already has its ending: no launch after them is allowed.
FINAL = frozenset({"experiment_ended", "experiment_has_its_ending"})
#: The launch script whose adding commit §4.6 and §7.2 name.
SCRIPT = "experiments/R-EV-01/probe_launch.py"


@dataclass(frozen=True)
class Expected:
    """What the status entry of the version must show at launch (§4.1)."""

    version: str
    model: str
    held_out_count: int
    held_out_sha256: str
    check: Mapping[str, Any]

    def as_json(self) -> dict[str, Any]:
        """The values, as the launch record keeps them."""
        return {
            "version": self.version,
            "model": self.model,
            "held_out_count": self.held_out_count,
            "held_out_sha256": self.held_out_sha256,
            "check": dict(self.check),
        }


@dataclass(frozen=True)
class Registered:
    """What CRITERIA.md fixes: the freeze, the twenty pinned files and the version's entry."""

    freeze_sha: str
    freeze_at: datetime
    pins: Mapping[str, str]
    expected: Expected
    script: str = SCRIPT


#: The twenty files of §4.1 with their sha256, as its table holds them.
PINS: dict[str, str] = {
    "src/physgate/evaluation/tiers/probe.py": (
        "e51be2e49df3c3ce047dbc64e6d901b35c4e3008e4991e45c0f3358bb0c28c91"
    ),
    "src/physgate/evaluation/per_role/probe.py": (
        "ba4e4ccd0667b965d443a473471f39906abe89d9a13bc97b9358d37234bebb1d"
    ),
    "src/physgate/evaluation/per_role/synthesise.py": (
        "7f1d3db404d69a275c05d29d13bf145dd9856c289397f552396f0593f7c3e773"
    ),
    "src/physgate/evaluation/per_role/scorers/control.py": (
        "7cdfb2eae302634a6a907a99aa85bfe9e8a9b669fd671176f4f2217dd76fe847"
    ),
    "src/physgate/evaluation/per_role/metrics.py": (
        "f088aa59df998f4fcf444b55cc72c37fe2015a6057c71b449c7addc1494559af"
    ),
    "src/physgate/evaluation/per_role/plant.py": (
        "7be4085ddd82914a9f3a447fb91a0a534e8c6a1502b8cfb5660ccba973a4cbf2"
    ),
    "src/physgate/evaluation/per_role/scenario.py": (
        "ccd0c84b69413eed10576e82c02a4ba8486db3facb5cdfb5ee19da1e61b3eeb5"
    ),
    "src/physgate/evaluation/per_role/answer.py": (
        "2b2357dd37609b60a1938c51c8953afd418b598654dd19f9cc0731b54ff3da7d"
    ),
    "src/physgate/evaluation/tiers/scenario.py": (
        "a5d4d0fd18af79ac513beaa91382f4425c8cbb7f0f1d947760fd404c80de1d0b"
    ),
    "src/physgate/evaluation/tiers/task.py": (
        "acbc511ff126ed7e40087e32185a907be2e45a3983fd05efc80ab22f2a1ef6bd"
    ),
    "src/physgate/evaluation/tiers/heldout.py": (
        "5426e466eb09c3d5381fa19379af2075613d7bb1608badc1fa029ade03e577aa"
    ),
    "src/physgate/evaluation/tiers/manifest.py": (
        "f0e2b192ebdb0baad1e4355b93c2f40d31fa97894b27acc6da4c937ee05375b8"
    ),
    "src/physgate/evaluation/tiers/exposure.py": (
        "8dc7191564241a58617cea9d5766b5d3f872aec3954a53d40abb4bb7c4d02cf3"
    ),
    "src/physgate/evaluation/tierset_cli.py": (
        "18254f2aa20280eccc608a8f94508d7c24c820607905684bfca08acbc7c18bcc"
    ),
    "src/physgate/evaluation/tiers/base.py": (
        "c247807a9de68fb5c69dc789fce92eb87d1c69e919f02f7170c58d557752ab27"
    ),
    "src/physgate/unit_spelling.py": (
        "fb7d9c43a7970d7c2a131d71adb510b483a077cd1a034b1b826de53caafdac26"
    ),
    "src/physgate/evaluation/per_role/exceptions.py": (
        "d2d59e1edcab233ddc51ade7e9de02511204a36d9c21234915b487ba2fa426bf"
    ),
    "src/physgate/evaluation/tiers/store.py": (
        "fa525fdcdf1e84133f45d7f0f1e3a2351889a8a17bc2e6f0cb535ca9473e253e"
    ),
    "src/physgate/evaluation/tiers/authoring.py": (
        "b58bf5eeb74709cf8a77bc8e54b0473d304989db98c2d72af6f1bb46c9996eac"
    ),
    "uv.lock": "809dd68135b6b1e637ce7512c6fc7514a1ebfec0c840f84fd20d3c230534707f",
}

#: The registered experiment: this file's freeze SHA and its commit time, and §4.1.
REGISTERED = Registered(
    freeze_sha="f81a2b5690c04e9a8484daa7729a1988d74c4032",
    freeze_at=datetime(2026, 12, 8, 19, 3, 41, tzinfo=UTC),
    pins=PINS,
    expected=Expected(
        version="61914feb9cf1ca55a2f787e1c094c80caf8a283d9914c1e2c6fac6afe808cb30",
        model="claude-sonnet-5",
        held_out_count=8,
        held_out_sha256="1a5ebec8049fcbde02ff079d80894e7dd5621838d4680c1b5a6a8b505f5e64d9",
        check={"all_yes": 8, "flagged": 0, "source": "check", "tasks": 8},
    ),
)

# ------------------------------------------------------------------------------ the world


@contextlib.contextmanager
def _holding_signals() -> Iterator[Callable[[], bool]]:
    """An interrupt or a stopping signal is noted, never raised: the launch records, then stops."""
    came: list[int] = []

    def note(signum: int, _frame: object) -> None:
        came.append(signum)

    stopping = [signal.SIGINT, signal.SIGTERM, signal.SIGHUP]
    before = {sig: signal.signal(sig, note) for sig in stopping}
    try:
        yield lambda: bool(came)
    finally:
        for sig, handler in before.items():
            signal.signal(sig, handler)


def _print(text: str) -> None:
    """Print one line; a terminal gone (a hang-up) never stops the launch before it records."""
    with contextlib.suppress(OSError):
        print(text, flush=True)


@dataclass
class World:
    """What the launch touches outside itself, so a test can stand in for each part."""

    repo: Path
    #: Runs ``physgate <args>`` as §4.2 does; its standard output and exit code.
    physgate: Callable[[Sequence[str]], tuple[bytes, int]]
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    isatty: Callable[[], bool] = lambda: sys.stdin.isatty()
    ask: Callable[[str], str] = input
    say: Callable[[str], None] = field(default_factory=lambda: _print)
    python: str = platform.python_version()
    host: str = field(default_factory=socket.gethostname)
    system: str = field(default_factory=platform.platform)
    #: Holds every interrupt and stopping signal off the launch while an attempt runs; yields
    #: whether one came.
    holding: Callable[[], contextlib.AbstractContextManager[Callable[[], bool]]] = field(
        default_factory=lambda: _holding_signals
    )
    tempdir: Callable[[], Path] = lambda: Path(tempfile.mkdtemp(prefix="r-ev-01-practice-"))


def _run_physgate(repo: Path) -> Callable[[Sequence[str]], tuple[bytes, int]]:
    def run(args: Sequence[str]) -> tuple[bytes, int]:
        try:
            process = subprocess.Popen(  # noqa: S603 - §4.2's command, fixed
                [*PHYSGATE, *args],
                cwd=repo,
                env={**os.environ, **UV_ENV},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            # The environment failed before the command ran: no line, and an exit of its own.
            return b"", ENVIRONMENT_FAILED
        out, _ = process.communicate()
        return out, process.returncode

    return run


def _git(repo: Path, *args: str) -> tuple[str, int]:
    done = subprocess.run(  # noqa: S603 - git, fixed arguments
        ["git", "-C", str(repo), *args],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout, done.returncode


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------------------ the records


class RecordError(Exception):
    """A launch record or the refused log cannot be read whole."""


def _sync(fd: int) -> None:
    """Sync ``fd`` to the disk itself: on macOS ``fsync`` alone stops at the drive's cache."""
    full = getattr(fcntl, "F_FULLFSYNC", None)
    if full is not None:
        try:
            fcntl.fcntl(fd, full)
        except OSError:
            os.fsync(fd)
        return
    os.fsync(fd)


def _sync_dir(path: Path) -> None:
    """Sync the directory ``path``, so an entry made in it lasts a power loss."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        _sync(fd)
    finally:
        os.close(fd)


def _mkdir(path: Path) -> None:
    """Make the directory ``path`` (mode 700) where it is not there, and sync its parent."""
    if not path.is_dir():
        path.mkdir(mode=0o700)
        _sync_dir(path.parent)


def _append(path: Path, event: Mapping[str, Any]) -> None:
    """Append one event as one line, synced before anything follows."""
    data = (json.dumps(event, sort_keys=True) + "\n").encode()
    new = not path.exists()
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, data)
        _sync(fd)
    finally:
        os.close(fd)
    if new:
        _sync_dir(path.parent)


def _write_new(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, data)
        _sync(fd)
    finally:
        os.close(fd)
    _sync_dir(path.parent)


def _events(path: Path) -> list[dict[str, Any]]:
    """The events of a record; a last line torn by a stop mid-write is passed over.

    Raises:
        RecordError: any other line is not one event.
    """
    raw = path.read_bytes().split(b"\n")
    found: list[dict[str, Any]] = []
    for at, line in enumerate(raw):
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            if at == len(raw) - 1:
                continue
            raise RecordError(path.name) from None
        if not isinstance(event, dict):
            raise RecordError(path.name)
        found.append(event)
    return found


@dataclass
class SeedRun:
    """One seed's call as the record holds it."""

    seed: int
    started: str
    ended: str | None = None
    exit: int | None = None
    stdout: bytes | None = None


@dataclass
class Attempt:
    """One attempt's launch record, read back."""

    folder: Path
    events: list[dict[str, Any]]

    @property
    def launch(self) -> dict[str, Any]:
        """The launch event, written before seed 1."""
        return next(e for e in self.events if e.get("event") == "launch")

    @property
    def after(self) -> dict[str, Any] | None:
        """The checks after the last seed, where written."""
        return next((e for e in self.events if e.get("event") == "after"), None)

    def seeds(self) -> list[SeedRun]:
        """Each seed started, in the order the record holds; its end and output where written.

        Raises:
            RecordError: the record's seeds are not the registered order, or an output kept does
                not match its record.
        """
        runs: list[SeedRun] = []
        for event in self.events:
            if event.get("event") == "seed_start":
                runs.append(SeedRun(seed=int(event["seed"]), started=str(event["at"])))
            elif event.get("event") == "seed_end":
                if not runs or runs[-1].seed != event.get("seed") or runs[-1].ended is not None:
                    raise RecordError(RECORD)
                run = runs[-1]
                run.ended, run.exit = str(event["at"]), int(event["exit"])
                kept = self.folder / _stdout_name(run.seed)
                run.stdout = kept.read_bytes() if kept.is_file() else None
                if run.stdout is None or _sha256(run.stdout) != event.get("stdout_sha256"):
                    raise RecordError(kept.name)
        if [r.seed for r in runs] != list(SEEDS[: len(runs)]):
            raise RecordError(RECORD)
        return runs

    def end(self) -> datetime:
        """The latest UTC time the record holds: the attempt's end (§7.2)."""
        return max(_parse_utc(str(e["at"])) for e in self.events if "at" in e)


def _stdout_name(seed: int) -> str:
    return f"seed-{seed:02d}.stdout"


def _exit_name(seed: int) -> str:
    return f"seed-{seed:02d}.exit"


def read_attempts(folder: Path) -> list[Attempt]:
    """Every attempt beneath ``folder``, in the order made: a launch record whose seed 1 started.

    A launch folder whose record holds no start of seed 1 is no attempt (§7.2: an attempt begins
    when seed 1's command starts).

    Raises:
        RecordError: a record cannot be read whole.
    """
    if not folder.is_dir():
        return []
    attempts: list[Attempt] = []
    for place in sorted(folder.iterdir()):
        if not place.name.startswith(ATTEMPT_PREFIX) or not (place / RECORD).is_file():
            continue
        events = _events(place / RECORD)
        if any(e.get("event") == "seed_start" and e.get("seed") == SEEDS[0] for e in events):
            if not any(e.get("event") == "launch" for e in events):
                raise RecordError(RECORD)
            attempts.append(Attempt(place, events))
    return attempts


def read_ending(folder: Path) -> dict[str, Any] | None:
    """The refused launch, if any, that §7.2 says ended the experiment.

    Raises:
        RecordError: the log cannot be read whole.
    """
    log = folder / REFUSED_LOG
    if not log.is_file():
        return None
    return next((e for e in _events(log) if e.get("ends_experiment")), None)


# ------------------------------------------------------------------------------ the lines

ANSWER_KEYS = ("asked", "found", "not_found", "pass", "fail", "unscored", "flaky")
TASK_KINDS = (
    "tasks_passed_by_a_single_requirement_answer",
    "tasks_failed_by_every_single_requirement_answer",
    "tasks_undecided",
)
LINE_KEYS = frozenset(
    {"format", "role", "version", "tier", "tier_sha256", "seed", "method", "findings"}
    | {"measurement"}
)
HEX64 = re.compile(r"^[0-9a-f]{64}$")
WORD = re.compile(r"^[a-z_]{1,64}$")


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def result_line(stdout: bytes) -> dict[str, Any] | None:
    """The probe's result line, where ``stdout`` is exactly one line that reads as one."""
    try:
        text = stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = text.splitlines()
    if len(lines) != 1:
        return None
    try:
        line = json.loads(lines[0])
    except ValueError:
        return None
    if not isinstance(line, dict) or set(line) != LINE_KEYS:
        return None
    findings, measurement = line["findings"], line["measurement"]
    shaped = (
        _count(line["format"])
        and _count(line["seed"])
        and all(isinstance(line[k], str) for k in ("role", "version", "tier", "tier_sha256"))
        and isinstance(line["method"], dict)
        and isinstance(findings, dict)
        and set(findings) == {"tasks", "requirements_per_task", "answers", *TASK_KINDS}
        and isinstance(measurement, dict)
        and set(measurement) == {"key", "count"}
    )
    if not shaped:
        return None
    sizes, answers = findings["requirements_per_task"], findings["answers"]
    shaped = (
        all(_count(findings[k]) for k in ("tasks", *TASK_KINDS))
        and isinstance(sizes, dict)
        and all(k.isdigit() and _count(v) for k, v in sizes.items())
        and isinstance(answers, dict)
        and set(answers) == set(ANSWER_KEYS)
        and all(_count(v) for v in answers.values())
        and isinstance(measurement["key"], str)
        and HEX64.match(measurement["key"]) is not None
        and _count(measurement["count"])
    )
    return line if shaped else None


def refusal_word(stdout: bytes | None) -> str | None:
    """A refusal line's fixed reason word, where the output holds one; never its words."""
    try:
        said = json.loads((stdout or b"").decode("utf-8"))
    except ValueError:
        return None
    word = said.get("refused_because") if isinstance(said, dict) else None
    return word if isinstance(word, str) and WORD.match(word) else None


def version_entry(stdout: bytes, version: str) -> tuple[str | None, dict[str, Any] | None]:
    """The version's own entry of a status line, or why the line holds none (§4.6, §7.2)."""
    try:
        said = json.loads(stdout.decode("utf-8"))
    except ValueError:
        return "status_unreadable", None
    if not isinstance(said, dict) or "refused_because" in said:
        return "status_refused", None
    entries = said.get("versions")
    if not isinstance(entries, list):
        return "status_unreadable", None
    found = [
        e
        for e in entries
        if isinstance(e, dict) and e.get("role") == ROLE and e.get("version") == version
    ]
    if len(found) != 1:
        return "version_not_in_status", None
    if found[0].get("state") == "refused":
        return "version_refused", found[0]
    return None, found[0]


def entry_facts(entry: Mapping[str, Any]) -> dict[str, Any]:
    """What of an entry §4.1 reads: counts, digests and fixed words only."""
    held_out = (entry.get("tiers") or {}).get("held_out") or {}
    return {
        "state": entry.get("state"),
        "because": entry.get("because"),
        "model": entry.get("model"),
        "held_out_count": held_out.get("count"),
        "held_out_sha256": held_out.get("sha256"),
        "check": entry.get("check"),
    }


def differences(entry: Mapping[str, Any], expected: Expected) -> list[str]:
    """Each field of §4.1's launch condition the entry does not show."""
    facts = entry_facts(entry)
    wanted = {"state": "fresh", **expected.as_json()}
    wanted.pop("version")
    return [name for name, value in wanted.items() if facts.get(name) != value]


# ------------------------------------------------------------------------------ the judgement


@dataclass
class Judged:
    """One attempt read against §7.1: its causes, its lines and its valid lines."""

    number: int
    run_commit: str
    python: str
    end: datetime
    seeds_run: list[int]
    exits: dict[int, int | None]
    lines: dict[int, dict[str, Any]]
    valid: dict[int, dict[str, Any]]
    causes: list[tuple[int, int | None, str]]
    deviations: list[str]
    unprobeable: bool

    @property
    def items(self) -> set[int]:
        """The items of §7.1 that hold."""
        return {item for item, _, _ in self.causes}

    @property
    def void(self) -> bool:
        """Whether any item of §7.1 holds."""
        return bool(self.causes)


def _sums_hold(findings: Mapping[str, Any]) -> bool:
    a, sizes = findings["answers"], findings["requirements_per_task"]
    return bool(
        a["found"] + a["not_found"] == a["asked"]
        and a["pass"] + a["fail"] + a["unscored"] + a["flaky"] == a["found"]
        and sum(findings[k] for k in TASK_KINDS) == findings["tasks"]
        and sum(sizes.values()) == findings["tasks"]
        and a["asked"] == sum(int(k) * v for k, v in sizes.items())
    )


def _line_causes(
    line: dict[str, Any],
    seed: int,
    before: Mapping[str, Any],
    earlier: list[dict[str, Any]],
    expected: Expected,
) -> list[tuple[int, str]]:
    """§7.1 items 3 to 8 for one result line, against the record and the attempt's earlier lines."""
    found: list[tuple[int, str]] = []
    f = line["findings"]
    if line["tier_sha256"] != before.get("held_out_sha256") or any(
        e["tier_sha256"] != line["tier_sha256"] for e in earlier
    ):
        found.append((3, "the tier changed between seeds"))
    asked = {"version": expected.version, "role": ROLE, "tier": "held_out", "format": 1}
    if any(line[k] != v for k, v in asked.items()) or line["seed"] != seed:
        found.append((4, "the line is not the version's"))
    if f["tasks"] != before.get("held_out_count") or any(
        e["findings"]["requirements_per_task"] != f["requirements_per_task"] for e in earlier
    ):
        found.append((5, "the tier's shape changed"))
    if any(e["method"] != line["method"] for e in earlier):
        found.append((6, "the method changed"))
    if not _sums_hold(f):
        found.append((7, "the counts break their own sums"))
    if earlier and line["measurement"]["count"] != earlier[-1]["measurement"]["count"] + 1:
        found.append((8, "the count skipped"))
    return found


def judge(
    attempt: Attempt,
    number: int,
    registered: Registered,
    expected: Expected,
    first: Judged | None,
    *,
    final: bool,
) -> Judged:
    """``attempt`` read against §7.1; items 9, 10 and 14 only where ``final``.

    Raises:
        RecordError: the record cannot be read whole.
    """
    launch = attempt.launch
    _, entry = version_entry(str(launch["status_before"]["stdout"]).encode(), expected.version)
    before = entry_facts(entry or {})
    runs = attempt.seeds()
    causes: list[tuple[int, int | None, str]] = []
    deviations: list[str] = []
    lines: dict[int, dict[str, Any]] = {}
    exits: dict[int, int | None] = {}
    line_bad: set[int] = set()
    unprobeable = False
    for run in runs:
        exits[run.seed] = run.exit
        here: list[tuple[int, str]] = []
        if run.exit is None:
            here.append((2, "a seed started with no end or exit code after it"))
        elif run.exit == 1:
            word = refusal_word(run.stdout)
            here.append((1, f"a refusal ({word or 'no reason word'})"))
            unprobeable = unprobeable or (run.seed == SEEDS[0] and word in UNPROBEABLE)
        elif run.exit != 0:
            here.append((2, f"exit code {run.exit}"))
        else:
            line = result_line(run.stdout or b"")
            if line is None:
                here.append((2, "an exit 0 whose output is not one result line"))
            else:
                lines[run.seed] = line
                earlier = [lines[s] for s in sorted(lines) if s < run.seed]
                here += _line_causes(line, run.seed, before, earlier, expected)
                if number == 1 and run.seed == SEEDS[0] and line["measurement"]["count"] != 1:
                    deviations.append(
                        f"measurement.count at seed 1 of the first attempt is "
                        f"{line['measurement']['count']}, not 1: the version was measured before"
                    )
                repeated = first.lines.get(run.seed) if first is not None else None
                if (
                    repeated is not None
                    and repeated["measurement"]["key"] != line["measurement"]["key"]
                ):
                    here.append((12, "a repeated seed gave another answer"))
        if here:
            line_bad.add(run.seed)
        causes += [(item, run.seed, words) for item, words in here]
    pins_before = launch.get("pins")
    after = attempt.after
    if pins_before != dict(registered.pins) or (
        after is not None and after.get("pins") != dict(registered.pins)
    ):
        causes.append((13, None, "the instrument differs from the pinned files"))
    if final:
        if after is not None and "status" in after:
            _, later = version_entry(str(after["status"]["stdout"]).encode(), expected.version)
            facts = entry_facts(later or {})
            because = facts.get("because") or []
            if facts.get("state") == "stale" and EXPOSED.intersection(because):
                causes.append((9, None, "the version was exposed"))
        if after is not None and _count(after.get("probe_entries")) and after["probe_entries"]:
            causes.append((10, None, "a .probe-* entry was left beneath the withheld root"))
        status_after = (after or {}).get("status")
        readable = isinstance(status_after, dict) and (
            version_entry(str(status_after.get("stdout", "")).encode(), expected.version)[1]
            is not None
        )
        if after is None or not readable or not _count(after.get("probe_entries")):
            causes.append(
                (14, None, "no readable status entry or no .probe-* count after the last seed")
            )
        elif after.get("interrupted") and not causes:
            causes.append((14, None, f"cut short by an interrupt after seed {len(runs)}"))
        elif len(runs) < len(SEEDS) and not causes:
            causes.append((14, None, f"cut short after seed {len(runs)}"))
    whole = not ({12, 13} & {item for item, _, _ in causes})
    valid = {s: line for s, line in lines.items() if whole and s not in line_bad}
    return Judged(
        number=number,
        run_commit=str(launch["run_commit"]),
        python=str(launch["python"]),
        end=attempt.end(),
        seeds_run=[r.seed for r in runs],
        exits=exits,
        lines=lines,
        valid=valid,
        causes=causes,
        deviations=deviations,
        unprobeable=unprobeable,
    )


def judge_all(
    attempts: Sequence[Attempt], registered: Registered, expected: Expected
) -> list[Judged]:
    """Every attempt judged in order, a second against the first (§7.1 item 12).

    Raises:
        RecordError: a record cannot be read whole, or more than two attempts are recorded.
    """
    if len(attempts) > 2:
        raise RecordError("more than two attempts")
    judged: list[Judged] = []
    for number, attempt in enumerate(attempts, start=1):
        first = judged[0] if judged else None
        judged.append(judge(attempt, number, registered, expected, first, final=True))
    return judged


# ------------------------------------------------------------------------------ the reading


@dataclass
class Reading:
    """§5's quantities and §6's reading over the attempts so far, and §7.2's next step."""

    verdict: str
    why: str
    p_max: int | None
    seeds_with_a_pass: int
    undecided: tuple[int, int]
    second_attempt_by: datetime | None

    @property
    def ended(self) -> bool:
        """Whether the experiment has its ending: no further attempt."""
        return self.second_attempt_by is None


def _p(line: Mapping[str, Any]) -> int:
    return int(line["findings"]["tasks_passed_by_a_single_requirement_answer"])


def reading(judged: Sequence[Judged], now: datetime) -> Reading:
    """§6 read in its order over the attempts ``judged``, at the moment ``now`` (§7.2's limits)."""
    passes: dict[int, int] = {}
    for one in judged:
        for seed, line in one.valid.items():
            passes[seed] = max(passes.get(seed, 0), _p(line))
    last = judged[-1]
    undecided = (
        sum(int(v["findings"]["tasks_undecided"]) for v in last.valid.values()),
        sum(int(v["findings"]["tasks"]) for v in last.valid.values()),
    )
    seeds_with_a_pass = sum(1 for p in passes.values() if p >= 1)
    p_max = max(passes.values()) if passes else None

    def read(verdict: str, why: str, by: datetime | None = None) -> Reading:
        return Reading(verdict, why, p_max, seeds_with_a_pass, undecided, by)

    if any(12 in one.items for one in judged):
        return read("no verdict", "a repeated seed gave another answer (§7.1 item 12)")
    if seeds_with_a_pass:
        return read("does not compose", "P_s >= 1 on a valid line (§6 item 2)")
    if not last.void:
        u, t = undecided
        if u * UNDECIDED_DENOMINATOR > t * UNDECIDED_NUMERATOR:
            return read("inconclusive", "no pass, and the undecided share is above 12.5 % (§6)")
        return read(
            "composes (no counterexample found)",
            "no pass, and the undecided share is at most 12.5 % (§6)",
        )
    if len(judged) == 1:
        if last.unprobeable:
            return read("no verdict", "the version cannot be probed: a refusal at seed 1 (§7.2)")
        by = last.end + LIMIT
        if now > by:
            return read("no verdict", "no second attempt started within §7.2's limit")
        return read("void", "the first attempt is void with no pass: §7.2 requires a second", by)
    return read("no verdict", "two void attempts with no pass (§6 item 5)")


# ------------------------------------------------------------------------------ the launch


class RefusedLaunchError(Exception):
    """A launch refused before seed 1: its reason word, fixed words, and whether it ends it."""

    def __init__(
        self, reason: str, words: str, *, ends: bool = False, extra: Mapping[str, Any] | None = None
    ) -> None:
        """Name the reason, the words, and whether §7.2 ends the experiment here."""
        super().__init__(words)
        self.reason, self.words, self.ends = reason, words, ends
        self.extra: dict[str, Any] = dict(extra or {})


@dataclass
class Launch:
    """One launch's place and what it holds to."""

    world: World
    registered: Registered
    expected: Expected
    store: Path
    mode: str

    @property
    def withheld(self) -> Path:
        """The role's withheld root."""
        return self.store / ROLE / WITHHELD

    @property
    def folder(self) -> Path:
        """The folder of §4.6 beneath the withheld root."""
        return self.withheld / FOLDER

    def git(self, *args: str) -> tuple[str, int]:
        """Git in the checkout."""
        return _git(self.world.repo, *args)

    def say(self, text: str) -> None:
        """Print one line; every line of a practice launch says it is one."""
        self.world.say(f"practice: {text}" if self.mode == "practice" else text)


def _probe_entries(withheld: Path) -> int:
    """How many ``.probe-*`` entries lie directly beneath ``withheld``, by name, never opened."""
    return sum(1 for name in os.listdir(withheld) if name.startswith(PROBE_ENTRY))


def _pins_on_disk(repo: Path, pins: Mapping[str, str]) -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for path in pins:
        try:
            found[path] = _sha256((repo / path).read_bytes())
        except OSError:
            found[path] = None
    return found


def _commit_facts(launch: Launch) -> dict[str, Any]:
    """The run commit, whether the checkout is clean, and the pinned files' digests, as on disk."""
    head, _ = launch.git("rev-parse", "HEAD")
    status, code = launch.git("status", "--porcelain", "--untracked-files=all")
    return {
        "run_commit": head.strip(),
        "clean": code == 0 and status == "",
        "pins": _pins_on_disk(launch.world.repo, launch.registered.pins),
    }


def _status(launch: Launch) -> dict[str, Any]:
    out, code = launch.world.physgate(["tiers", "status", "--store", str(launch.store)])
    return {"stdout": out.decode("utf-8", errors="replace"), "exit": code}


def _freeze_time(launch: Launch) -> datetime:
    """The freeze SHA's commit time, read from git and held to the registered one."""
    sha = launch.registered.freeze_sha
    out, code = launch.git("show", "-s", "--format=%ct", sha)
    if code != 0 or not out.strip().isdigit():
        raise RefusedLaunchError("not_a_run_commit", "the checkout does not hold the freeze commit")
    at = datetime.fromtimestamp(int(out.strip()), tz=UTC)
    if at != launch.registered.freeze_at:
        raise RefusedLaunchError(
            "freeze_time_differs", "the freeze commit's time is not the registered one"
        )
    return at


def _which_attempt(launch: Launch, now: datetime) -> tuple[int, datetime, list[Judged]]:
    """From the records alone: this launch's attempt, its limit, and the attempts before it.

    Raises:
        RefusedLaunchError: §7.2 allows no attempt now.
    """
    try:
        ending = read_ending(launch.folder)
        attempts = read_attempts(launch.folder)
        judged = judge_all(attempts, launch.registered, launch.expected)
    except (RecordError, OSError, KeyError, ValueError, TypeError):
        raise RefusedLaunchError(
            "launch_record_unreadable", "an earlier launch record cannot be read whole"
        ) from None
    if ending is not None:
        raise RefusedLaunchError(
            "experiment_ended", f"an earlier refused launch ended it ({ending['refused_because']})"
        )
    freeze_at = _freeze_time(launch)
    if not judged:
        by = freeze_at + LIMIT
        if now > by:
            raise RefusedLaunchError(
                "first_limit_passed",
                f"seed 1 of the first attempt had to start by {_utc(by)}: no verdict",
                ends=True,
            )
        return 1, by, judged
    read = reading(judged, now)
    if read.ended:
        raise RefusedLaunchError(
            "experiment_has_its_ending", f"the attempts recorded read: {read.verdict} ({read.why})"
        )
    assert read.second_attempt_by is not None
    return 2, read.second_attempt_by, judged


def _session_and_statements(launch: Launch) -> dict[str, str]:
    world = launch.world
    if "CLAUDECODE" in world.env:
        raise RefusedLaunchError("inside_a_claude_code_session", "CLAUDECODE is set")
    if not world.isatty():
        raise RefusedLaunchError("not_at_a_terminal", "standard input is no terminal")
    given: dict[str, str] = {}
    for name, words in STATEMENTS.items():
        try:
            answer = world.ask(f"{words}\nType yes if this is true: ").strip()
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer != "yes":
            raise RefusedLaunchError(
                "statements_not_given", "the two statements of §4.4 were not given"
            )
        given[name] = f"{words} yes"
    return given


def _run_commit(launch: Launch, first: Judged | None) -> dict[str, Any]:
    """The checkout as §4.6 allows a run commit, or why not."""
    reg = launch.registered
    facts = _commit_facts(launch)
    head = facts["run_commit"]
    if not facts["clean"]:
        raise RefusedLaunchError("checkout_not_clean", "git status --porcelain is not empty")
    _, ancestor = launch.git("merge-base", "--is-ancestor", reg.freeze_sha, head)
    if ancestor != 0:
        raise RefusedLaunchError(
            "not_a_run_commit", "the run commit does not descend from the freeze"
        )
    added_log, _ = launch.git("log", "--diff-filter=A", "--format=%H", head, "--", reg.script)
    added = added_log.split()
    if not added:
        raise RefusedLaunchError(
            "not_a_run_commit", "the run commit does not hold the launch script"
        )
    adding = added[-1]
    on = [
        ref
        for ref in MASTER_REFS
        if launch.git("rev-parse", "--verify", "-q", ref)[1] == 0
        and launch.git("merge-base", "--is-ancestor", head, ref)[1] == 0
    ]
    if not on:
        raise RefusedLaunchError("not_a_run_commit", "the run commit is on no master ref")
    if launch.git("cat-file", "-e", f"{adding}^{{commit}}")[1] != 0:
        raise RefusedLaunchError("git_unreadable", "git cannot read the adding commit")
    at_adding: dict[str, str | None] = {}
    for path in reg.pins:
        if launch.git("cat-file", "-e", f"{adding}:{path}")[1] != 0:
            at_adding[path] = None  # the file is absent at the adding commit
            continue
        shown = subprocess.run(  # noqa: S603 - git, fixed arguments
            ["git", "-C", str(launch.world.repo), "show", f"{adding}:{path}"],  # noqa: S607
            capture_output=True,
            check=False,
        )
        if shown.returncode != 0:
            raise RefusedLaunchError("git_unreadable", "git cannot show a pinned file")
        at_adding[path] = _sha256(shown.stdout)
    if at_adding != dict(reg.pins):
        raise RefusedLaunchError(
            "instrument_moved",
            "the commit that adds the launch script does not hold every pinned digest: "
            "no verdict (§7.2)",
            ends=True,
            extra={"adding_commit": adding},
        )
    if facts["pins"] != dict(reg.pins):
        differ = sorted(p for p, d in facts["pins"].items() if d != reg.pins[p])
        raise RefusedLaunchError(
            "pins_differ", f"{len(differ)} pinned file(s) differ", extra={"differ": differ}
        )
    if first is not None and head != first.run_commit:
        raise RefusedLaunchError(
            "not_the_first_attempt_s_commit", "a second attempt runs at the first's"
        )
    if first is not None and launch.world.python != first.python:
        raise RefusedLaunchError(
            "python_differs", "a second attempt runs on the first's Python version"
        )
    return {**facts, "adding_commit": adding, "master_refs": on}


def _check_status(launch: Launch, status: Mapping[str, Any]) -> None:
    reason, entry = version_entry(str(status["stdout"]).encode(), launch.expected.version)
    if reason is not None:
        raise RefusedLaunchError(
            reason, "the status line holds no entry of the version that can be read"
        )
    assert entry is not None
    differ = differences(entry, launch.expected)
    if differ:
        raise RefusedLaunchError(
            "version_not_as_registered",
            f"the version's entry differs from §4.1 in {', '.join(differ)}: no verdict (§7.2)",
            ends=True,
        )


def _refuse(launch: Launch, refused: RefusedLaunchError, number: int | None) -> int:
    """Write a refused launch to its log (where there is a withheld root) and say why."""
    event = {
        "at": _utc(launch.world.now()),
        "refused_because": refused.reason,
        "words": refused.words,
        "attempt": number,
        "mode": launch.mode,
        "ends_experiment": refused.ends,
        **refused.extra,
    }
    if launch.withheld.is_dir() and not launch.withheld.is_symlink():
        _mkdir(launch.folder)
        _append(launch.folder / REFUSED_LOG, event)
    launch.say(json.dumps({"refused_because": refused.reason}))
    launch.say(f"refused before seed 1: {refused.words}")
    if "differ" in refused.extra:
        launch.say("pinned files that differ: " + ", ".join(refused.extra["differ"]))
    if refused.ends:
        launch.say("R-EV-01 ends here with no verdict (§7.2).")
    elif refused.reason in FINAL:
        launch.say("The experiment has its ending: no further launch is allowed (§7.2).")
    else:
        launch.say("No attempt began. Remove the cause and launch again, within §7.2's limit.")
    return 1


def _after(launch: Launch, interrupted: bool) -> dict[str, Any]:
    world = launch.world
    return {
        "event": "after",
        "interrupted": interrupted,
        **_commit_facts(launch),
        "python": world.python,
        "host": world.host,
        "system": world.system,
        "status": _status(launch),
        "probe_entries": _probe_entries(launch.withheld),
        "freeze_sha": launch.registered.freeze_sha,
        "at": _utc(world.now()),
    }


def _seed_line(seed: int, code: int | None, stdout: bytes) -> str:
    line = result_line(stdout) if code == 0 else None
    if line is None:
        word = refusal_word(stdout) if code == 1 else None
        return f"seed {seed}: exit {code}" + (f", refused_because {word}" if word else "")
    f, a = line["findings"], line["findings"]["answers"]
    answers = " ".join(f"{k} {a[k]}" for k in ANSWER_KEYS)
    return (
        f"seed {seed}: exit 0, T {f['tasks']}, "
        f"P {f['tasks_passed_by_a_single_requirement_answer']}, "
        f"F {f['tasks_failed_by_every_single_requirement_answer']}, "
        f"U {f['tasks_undecided']}; answers {answers}; "
        f"measurement.count {line['measurement']['count']}, key {line['measurement']['key']}"
    )


def _say_reading(launch: Launch, judged: Sequence[Judged], read: Reading) -> None:
    this = judged[-1]
    say = launch.say
    say(
        f"R-EV-01, attempt {this.number}: seeds run {len(this.seeds_run)}, "
        f"valid lines {len(this.valid)}"
    )
    for one in judged:
        for seed in one.seeds_run:
            if seed in one.lines:
                say(f"  attempt {one.number} " + _seed_line(seed, 0, _dump(one.lines[seed])))
            else:
                say(f"  attempt {one.number} seed {seed}: exit {one.exits.get(seed)}")
    first = next((one.lines[s] for one in judged for s in sorted(one.lines)), None)
    if first is not None:
        sizes = json.dumps(first["findings"]["requirements_per_task"], sort_keys=True)
        say(f"requirements_per_task (first line): {sizes}")
        say(f"method.libraries: {json.dumps(first['method'].get('libraries'), sort_keys=True)}")
        say(f"tier_sha256: {first['tier_sha256']}")
    u, t = read.undecided
    share = f"{u}/{t} = {100 * u / t:.2f} %" if t else "none (no valid line)"
    say(
        f"P_max {read.p_max}; seeds with a pass {read.seeds_with_a_pass}; "
        f"undecided share (attempt {this.number}) {share}"
    )
    for one in judged:
        for item, where, words in one.causes:
            at = f" at seed {where}" if where is not None else ""
            say(f"void, attempt {one.number}: §7.1 item {item}{at}: {words}")
        for words in one.deviations:
            say(f"deviation, attempt {one.number}: {words}")
    say(f"reading: {read.verdict} ({read.why})")
    if read.second_attempt_by is not None:
        say(
            f"§7.2 requires a second attempt: its seed 1 must start by "
            f"{_utc(read.second_attempt_by)}, at run commit {this.run_commit}"
        )
    else:
        say("§7.2: no further attempt.")


def _dump(line: Mapping[str, Any]) -> bytes:
    return (json.dumps(line, sort_keys=True) + "\n").encode()


def _seeds(
    launch: Launch,
    place: Path,
    number: int,
    first: Judged | None,
    started: datetime,
    interrupted: Callable[[], bool],
) -> None:
    """The seeds in order, each start written before its call and its end after; stops at void."""
    world = launch.world
    record = place / RECORD
    for seed in SEEDS:
        at = started if seed == SEEDS[0] else world.now()
        _append(record, {"event": "seed_start", "seed": seed, "at": _utc(at)})
        out, code = world.physgate(
            [
                "tiers", "probe",
                "--withheld", str(launch.withheld),
                "--version", launch.expected.version,
                "--seed", str(seed),
            ]
        )  # fmt: skip
        _write_new(place / _stdout_name(seed), out)
        _write_new(place / _exit_name(seed), f"{code}\n".encode())
        line = result_line(out) if code == 0 else None
        _append(
            record,
            {
                "event": "seed_end",
                "seed": seed,
                "exit": code,
                "stdout_sha256": _sha256(out),
                "probe": None
                if line is None
                else {k: line[k] for k in ("version", "tier_sha256", "seed", "method")}
                | {"measurement": line["measurement"]},
                "at": _utc(world.now()),
            },
        )
        launch.say(_seed_line(seed, code, out))
        attempt = Attempt(place, _events(record))
        now_judged = judge(attempt, number, launch.registered, launch.expected, first, final=False)
        moved = _pins_on_disk(world.repo, launch.registered.pins) != dict(launch.registered.pins)
        if now_judged.void or moved or interrupted():
            if moved:
                launch.say("a pinned file changed while the attempt ran: stopping")
            if interrupted():
                launch.say("an interrupt came: stopping after this seed's call")
            break


def run_launch(launch: Launch) -> int:
    """One launch, as §4.6 says: the refusals, then an attempt, then its reading."""
    world = launch.world
    if not launch.withheld.is_dir() or launch.withheld.is_symlink():
        launch.say(json.dumps({"refused_because": "not_a_store"}))
        launch.say("refused before seed 1: the store holds no control withheld root")
        return 1
    number: int | None = None
    try:
        number, by, judged = _which_attempt(launch, world.now())
        first = judged[0] if judged else None
        statements = _session_and_statements(launch)
        commit = _run_commit(launch, first)
        entries = _probe_entries(launch.withheld)
        if entries:
            raise RefusedLaunchError(
                "probe_entry_left",
                f"{entries} .probe-* entr(ies) beneath the withheld root: a person removes them "
                "unopened, then launches again",
            )
        status = _status(launch)
        try:
            _check_status(launch, status)
        except RefusedLaunchError as refused:
            refused.extra = {**refused.extra, "status": status}
            raise
        # One reading of the clock: the limit is held to it, and it is seed 1's recorded start.
        started = world.now()
        if started > by:
            raise RefusedLaunchError(
                "first_limit_passed" if number == 1 else "second_limit_passed",
                f"seed 1 had to start by {_utc(by)}: no verdict",
                ends=True,
            )
    except RefusedLaunchError as refused:
        return _refuse(launch, refused, number)
    except KeyboardInterrupt:
        stopped = RefusedLaunchError("interrupted_before_seed_1", "an interrupt before seed 1")
        return _refuse(launch, stopped, number)
    except Exception as exc:  # noqa: BLE001 - only the error's type is said, never its words
        failed = RefusedLaunchError(
            "launch_error", f"the launch stopped before seed 1 on {type(exc).__name__}"
        )
        return _refuse(launch, failed, number)

    place = launch.folder / f"{ATTEMPT_PREFIX}{started.strftime('%Y%m%dT%H%M%SZ')}"
    while place.exists():
        place = place.with_name(place.name + "x")
    _mkdir(launch.folder)
    _mkdir(place)
    record = place / RECORD
    _append(
        record,
        {
            "event": "launch",
            "attempt": number,
            "mode": launch.mode,
            "limit": _utc(by),
            "freeze_sha": launch.registered.freeze_sha,
            "store": str(launch.store),
            "statements": statements,
            **commit,
            "python": world.python,
            "host": world.host,
            "system": world.system,
            "status_before": status,
            "probe_entries": entries,
            "expected": launch.expected.as_json(),
            "at": _utc(started),
        },
    )
    launch.say(f"R-EV-01 attempt {number} ({launch.mode}): seed 1 must start by {_utc(by)}")
    with world.holding() as interrupted:
        try:
            _seeds(launch, place, number, first, started, interrupted)
        except Exception as exc:
            # Recorded by type only, never its words; the record as it stands then decides.
            _append(record, {"event": "crash", "type": type(exc).__name__, "at": _utc(world.now())})
            raise
        finally:
            _append(record, _after(launch, interrupted()))
        attempt = Attempt(place, _events(record))
        ended = world.now()
        this = judge(attempt, number, launch.registered, launch.expected, first, final=True)
        this.end = max(this.end, ended)
        all_judged = [*judged, this]
        read = reading(all_judged, ended)
        _append(
            record,
            {
                "event": "reading",
                "verdict": read.verdict,
                "why": read.why,
                "p_max": read.p_max,
                "seeds_with_a_pass": read.seeds_with_a_pass,
                "undecided": list(read.undecided),
                "causes": [list(c) for c in this.causes],
                "deviations": this.deviations,
                "second_attempt_by": None
                if read.second_attempt_by is None
                else _utc(read.second_attempt_by),
                "at": _utc(ended),
            },
        )
        _append(record, {"event": "end", "at": _utc(ended)})
    _say_reading(launch, all_judged, read)
    launch.say(f"launch record sha256: {_sha256(record.read_bytes())}")
    log = launch.folder / REFUSED_LOG
    launch.say(
        "refused-launch log sha256: "
        + (_sha256(log.read_bytes()) if log.is_file() else "none (no launch was refused)")
    )
    return 0


def write_lines(launch: Launch, out: Path) -> int:
    """Every exit-0 line of every attempt, verbatim and in order, once the experiment has ended."""
    try:
        if read_ending(launch.folder) is not None:
            judged: list[Judged] = []
            ended_by_log = True
        else:
            judged = judge_all(read_attempts(launch.folder), launch.registered, launch.expected)
            ended_by_log = False
    except (RecordError, OSError, KeyError, ValueError, TypeError):
        launch.say(json.dumps({"refused_because": "launch_record_unreadable"}))
        return 1
    if not ended_by_log and (not judged or not reading(judged, launch.world.now()).ended):
        launch.say(json.dumps({"refused_because": "no_ending_yet"}))
        launch.say("the experiment has no ending yet: no line is copied")
        return 1
    if out.exists() or out.is_symlink():
        launch.say(json.dumps({"refused_because": "out_exists"}))
        return 1
    kept: list[bytes] = []
    for attempt in read_attempts(launch.folder):
        for run in attempt.seeds():
            if run.exit == 0 and result_line(run.stdout or b"") is not None:
                kept.append((run.stdout or b"").rstrip(b"\n") + b"\n")
    data = b"".join(kept)
    _write_new(out, data)
    if judged:
        read = reading(judged, launch.world.now())
        launch.say(f"reading: {read.verdict} ({read.why})")
    launch.say(f"exit-0 lines copied: {len(kept)}; sha256 {_sha256(data)}")
    return 0


# ------------------------------------------------------------------------------ the command


def practice_expected(line: bytes, registered: Registered) -> Expected | None:
    """The practice store's own version, counts and digest, from ``tiers practice``'s line."""
    try:
        said = json.loads(line.decode("utf-8"))
        held_out = said["held_out"]
        version = said["version"]
        count, digest = held_out["count"], held_out["sha256"]
    except (ValueError, KeyError, TypeError):
        return None
    if said.get("practice") is not True or version == registered.expected.version:
        return None
    if not (isinstance(version, str) and _count(count) and isinstance(digest, str)):
        return None
    check = {"all_yes": count, "flagged": 0, "source": PRACTICE_CHECK_SOURCE, "tasks": count}
    return Expected(version, PRACTICE_MODEL, count, digest, check)


def main(
    argv: Sequence[str] | None = None,
    world: World | None = None,
    registered: Registered = REGISTERED,
) -> int:
    """The launch's command line; its exit code (0 an attempt ran, 1 refused, 2 usage)."""
    parser = argparse.ArgumentParser(prog="launch.sh", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="one launch of R-EV-01 on the real store")
    run.add_argument("--store", type=Path, required=True)
    commands.add_parser("practice", help="the same launch on a new practice store")
    lines = commands.add_parser("lines", help="the exit-0 lines, once there is an ending")
    lines.add_argument("--store", type=Path, required=True)
    lines.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[2]
    world = world or World(repo=repo, physgate=_run_physgate(repo))
    try:
        return _command(args, world, registered)
    except Exception as exc:  # noqa: BLE001 - only the error's type is said, never its words
        prefix = "practice: " if args.command == "practice" else ""
        world.say(prefix + json.dumps({"refused_because": "launch_error"}))
        world.say(
            f"{prefix}the launch stopped on an error ({type(exc).__name__}); its words are not "
            "shown. Where an attempt had begun, its record as it stands decides (§7.1 items 2 "
            "and 14)."
        )
        return 1


def _command(args: argparse.Namespace, world: World, registered: Registered) -> int:
    if args.command == "practice":
        store = world.tempdir() / "store"
        out, code = world.physgate(
            ["tiers", "practice", "--store", str(store), "--implementer-model",
             PRACTICE_IMPLEMENTER]
        )  # fmt: skip
        expected = practice_expected(out, registered) if code == 0 else None
        if expected is None:
            word = refusal_word(out) or "practice_not_built"
            world.say("practice: " + json.dumps({"refused_because": word}))
            return 1
        world.say(f"practice: store built (its version {expected.version[:12]}): {store}")
        practice = replace(registered, expected=expected)
        return run_launch(Launch(world, practice, expected, store, "practice"))
    store = args.store.expanduser().absolute()
    launch = Launch(world, registered, registered.expected, store, "real")
    if args.command == "lines":
        return write_lines(launch, args.out.expanduser().absolute())
    return run_launch(launch)


if __name__ == "__main__":
    sys.exit(main())
