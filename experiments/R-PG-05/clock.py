r"""R-PG-05, CRITERIA.md §2.6: the calendar and the cut rules, as code.

Usage (the runner, on the authoring host)::

    python -I clock.py next   --config <clock.json>   before every launch and resume
    python -I clock.py tick   --config <clock.json>   every minute while a turn runs
    python -I clock.py check  --config <clock.json> --system <sys>   before every check
    python -I clock.py states --config <clock.json>   the pair states and their times

``session.py --clock <clock.json>`` makes the per-minute call itself while a turn runs.

**What it reads, and nothing else** (§2.3, §2.6): the clock; its fixed times, ``E1`` (9.12.2026
17:00 UTC), rule 9's void moment (9.12.2026 02:00 UTC) and ``W2``'s close (14.12.2026 18:00 UTC);
the host check's line (``hostcheck.py``, run here); "Proof filled" and each new sheet's decision;
the committed lines that read the counted round's close (``round_closed.py``); and each pair's
state. It reads no check fact and no count. ``clock.json`` names the files::

    {"fills": <file>, "pairs": <file>, "round_closed": <file>, "record": <file>,
     "commands": <commands.md>, "patterns": <the filled patterns, kept outside the repository>,
     "patterns_sha256": <their sha256, as "Proof filled" records it>}

- ``fills``: ``{"proof_filled_utc": <time> | null, "sheets": {"pt": {"decision": "filled" |
  "not filled", "utc": <time>}, ...}}``, from the committed fills; ``filled`` is the owner's yes.
- ``pairs``: ``{"rb": {"state": "waiting" | "running" | "passed" | "capped", "utc": <time>},
  ...}``, the runner's record of each pair; a pair not named is waiting.
- ``round_closed``: one committed line per row (JSON lines), as ``round_closed.py`` printed it,
  with ``committed_utc``, the committer time of the commit that added it, and ``commit``, its id:
  both written by ``fills.py round-closed`` from git. A line of any other form refuses the
  reading, so ``W2`` opens only from that script-written record.
- ``record``: this script's own record (JSON lines, appended, never rewritten). It holds every
  decision with its time; every host-check wait and finding with its time and the patterns found;
  and the facts that hold from the moment they are read: the first allowed launch and each
  sheet's decision then, ``W1`` void, ``W1``'s end, ``W2``'s opening and close, and each pair the
  clock skipped, cut, stopped for ``W2`` or did not run.

**It prints one line,** and its decision is one of ``launch``, ``wait``, ``stop``, ``skip`` or
``not run``, with the system it is for and its reason. ``launch`` is the only one on which the
runner launches or resumes anything. The per-minute ``tick`` prints ``stop`` when a window's end
stops the running turn; otherwise its line has no decision (``null``), because the turn simply
runs on: a host check that is not clear then is recorded, never a stop (rule 2). The ``check``
reading before each check is the tick's, for the pair named: ``stop`` when a window's end has cut
it (or the clock has otherwise ended it, or ``rb`` waits for ``W2``), so that a later check that
holds never makes a cut pair "passed" (rule 5); otherwise no decision, and the check runs.

**The rules, as applied here:**
- **Rule 4.** The first allowed launch is the first reading at which "Proof filled" holds and the
  host check is clear: that is also the sheets' deadline, so every new sheet with no decision by
  then is "not filled" from then on, and a later decision is never read.
- **Rule 9.** ``W1`` is void if no first allowed launch has come by the void moment (a first
  launch at it exactly leaves the 15 hours). The void is recorded at the first reading after it.
- **Rule 3.** ``W1`` runs from the first allowed launch to the end of the order or ``E1``,
  whichever comes first.
- **Rule 2.** Before every launch and resume the host check must be clear, else ``wait``.
- **Rules 1 and 4.** Pairs run in the order ``rb``, ``pt``, ``he``, ``wi``, ``ls``; a pair starts
  only after the one before it has ended; a system "not filled" is skipped (``skip``).
- **Rule 5.** A pair other than ``rb`` is launched only if at least 5 hours remain before its
  window's end, read at that moment; else it and every pair after it are ``not run``, and the order
  has ended. A launched pair's later sessions and resumes run until the window's end.
- **Rules 6 and 5.** At ``E1`` a running ``rb`` is stopped and resumed in ``W2``; any other running
  pair is cut ("not measured", never resumed).
- **Rule 7.** ``W2`` is used only if ``rb``'s set has not passed by ``E1``, or ``W1`` is void. It
  opens at the commit time of the first committed round-close line that reports found, and closes
  at 14.12.2026 18:00 UTC. A pair running then is stopped.
- **Rule 8.** ``rb`` not passed when ``W2`` closes, or ``W2`` never opening when it is needed, is
  ``not run`` for ``rb``: the experiment is "registered, not run". A capped ``rb`` needs no ``W2``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hostcheck  # noqa: E402
import pins  # noqa: E402
import round_closed  # noqa: E402
from pins import RefusedError  # noqa: E402

DECISIONS = ("launch", "wait", "stop", "skip", "not run")
#: The states the runner records for a pair.
RUNNER_STATES = ("waiting", "running", "passed", "capped")
#: The states the clock records for a pair (``held``: ``rb`` stopped at ``E1``, resumed in W2).
CLOCK_STATES = ("cut", "skipped", "not run", "held")
#: A pair in one of these has ended (rule 1).
ENDED = frozenset({"passed", "capped", "cut", "skipped", "not run"})
FILLED = "filled"
NOT_FILLED = "not filled"
CONFIG_KEYS = ("fills", "pairs", "round_closed", "record", "commands", "patterns")
SHA_KEY = "patterns_sha256"


# ---------------------------------------------------------------- the facts read


@dataclass(frozen=True)
class Facts:
    """The recorded events the clock reads (§2.6), other than its own record and the host."""

    proof: dt.datetime | None
    sheets: dict[str, tuple[str, dt.datetime]]
    pairs: dict[str, str]
    round_lines: list[dict[str, Any]]
    pair_times: dict[str, str] = field(default_factory=dict)


@dataclass
class Memory:
    """What the clock's own record holds: the facts fixed at the moment they were read."""

    first_launch: dt.datetime | None = None
    sheets: dict[str, str] = field(default_factory=dict)
    void: bool = False
    w1_end: dt.datetime | None = None
    w2_open: dt.datetime | None = None
    w2_closed: bool = False
    #: Whether ``W2`` is used, fixed when ``W1`` ends (rule 7): never read again afterwards.
    w2_needed: bool = False
    pairs: dict[str, str] = field(default_factory=dict)


def read_fills(data: object) -> tuple[dt.datetime | None, dict[str, tuple[str, dt.datetime]]]:
    """The time of "Proof filled", and each new sheet's decision with its time."""
    if not isinstance(data, dict) or set(data) - {"proof_filled_utc", "sheets"}:
        raise RefusedError("the fills file holds something other than the proof and the sheets")
    proof = data.get("proof_filled_utc")
    when = None if proof is None else pins.parse_utc(str(proof))
    sheets: dict[str, tuple[str, dt.datetime]] = {}
    given = data.get("sheets") or {}
    if not isinstance(given, dict):
        raise RefusedError("the sheets' decisions are not a map")
    for system, decision in given.items():
        if system not in pins.NEW_SYSTEMS or not isinstance(decision, dict):
            raise RefusedError("a sheet's decision is not for a new system")
        word = decision.get("decision")
        if word not in (FILLED, NOT_FILLED):
            raise RefusedError("a sheet's decision is 'filled' or 'not filled'")
        sheets[system] = (str(word), pins.parse_utc(str(decision.get("utc"))))
    return when, sheets


def read_pairs(data: object) -> tuple[dict[str, str], dict[str, str]]:
    """Each pair's state as the runner records it, and its time; a pair not named is waiting."""
    if not isinstance(data, dict):
        raise RefusedError("the pairs file is not a map")
    out = dict.fromkeys(pins.ORDER, "waiting")
    times: dict[str, str] = {}
    for system, given in data.items():
        if system not in pins.ORDER or not isinstance(given, dict):
            raise RefusedError("the pairs file names a system not in the order")
        state = given.get("state")
        if state not in RUNNER_STATES:
            raise RefusedError("a pair's state is not one the runner records")
        out[system] = str(state)
        if given.get("utc") is not None:
            times[system] = pins.utc_text(pins.parse_utc(str(given["utc"])))
    return out, times


def remember(lines: list[dict[str, Any]]) -> Memory:
    """The clock's own record, read back."""
    mem = Memory()
    for line in lines:
        event = line.get("event")
        if event == "first_allowed_launch":
            mem.first_launch = pins.parse_utc(line["utc"])
            mem.sheets = dict(line["sheets"])
        elif event == "w1_void":
            mem.void = True
        elif event == "w1_end":
            mem.w1_end = pins.parse_utc(line["at"])
            mem.w2_needed = bool(line["w2_needed"])
        elif event == "w2_open":
            mem.w2_open = pins.parse_utc(line["at"])
        elif event == "w2_closed":
            mem.w2_closed = True
        elif event == "pair":
            mem.pairs[line["system"]] = line["state"]
    return mem


# ---------------------------------------------------------------- the rules


@dataclass
class Reading:
    """One reading of the clock: its decision, and the lines it adds to the record."""

    now: dt.datetime
    facts: Facts
    mem: Memory
    host: dict[str, Any]
    mode: str
    lines: list[dict[str, Any]] = field(default_factory=list)
    printed: dict[str, Any] = field(default_factory=dict)

    def add(self, event: str, **facts: Any) -> None:  # noqa: ANN401 - a record line's fields
        """One line of the record, with this reading's time."""
        self.lines.append({"utc": pins.utc_text(self.now), "event": event, **facts})

    def state(self, system: str) -> str:
        """A pair's state: the clock's, where it set one that ends the pair; else the runner's."""
        mine = self.mem.pairs.get(system)
        if mine in ENDED:
            return mine
        return self.facts.pairs.get(system, "waiting")

    def set_pair(self, system: str, state: str, why: str) -> None:
        """Record a state the clock gives a pair."""
        self.mem.pairs[system] = state
        self.add("pair", system=system, state=state, why=why)

    def running(self) -> str | None:
        """The pair the runner records as running, if any (one at a time)."""
        found = [s for s in pins.ORDER if self.state(s) == "running"]
        return found[0] if found else None

    def current(self) -> str | None:
        """The first pair in the order that has not ended."""
        for system in pins.ORDER:
            if self.state(system) not in ENDED:
                return system
        return None

    def decide(self, decision: str | None, system: str | None, why: str) -> dict[str, Any]:
        """The printed line; every ``next`` decision and every stop is recorded."""
        line = {
            "utc": pins.utc_text(self.now),
            "mode": self.mode,
            "decision": decision,
            "system": system,
            "why": why,
            "host": self.host.get("host", "refused"),
        }
        if self.mode == "next" or decision is not None:
            self.add("decision", decision=decision, system=system, why=why)
        return line


def host_clear(host: dict[str, Any]) -> bool:
    """Whether the host check's line is ``clear``; a refused check never is."""
    return host.get("host") == "clear"


def _first_launch(r: Reading) -> None:
    """Rule 4: the first reading at which "Proof filled" holds and the host is clear."""
    proof = r.facts.proof
    if r.mem.first_launch is not None or proof is None or proof > r.now or not host_clear(r.host):
        return
    sheets = {}
    for system in pins.NEW_SYSTEMS:
        given = r.facts.sheets.get(system)
        decided = given is not None and given[1] <= r.now
        sheets[system] = given[0] if given is not None and decided else NOT_FILLED
    r.mem.first_launch, r.mem.sheets = r.now, sheets
    r.add("first_allowed_launch", sheets=sheets, proof_filled_utc=pins.utc_text(proof))


def _void(r: Reading) -> None:
    """Rule 9: void if no first allowed launch has come by the void moment."""
    if r.mem.void or r.now <= pins.VOID_MOMENT:
        return
    if r.mem.first_launch is None or r.mem.first_launch > pins.VOID_MOMENT:
        r.mem.void = True
        r.add("w1_void", at=pins.utc_text(pins.VOID_MOMENT))


def _not_run_from(r: Reading, system: str, why: str) -> None:
    """``system`` and every pair after it that has not ended: not run; the order has ended."""
    for later in pins.ORDER[pins.ORDER.index(system) :]:
        if r.state(later) not in ENDED:
            r.set_pair(later, "not run", why)


def _rb_needs_w2(r: Reading) -> bool:
    """Rule 7, read when ``W1`` ends: ``rb``'s set has not passed (nor has ``rb`` capped)."""
    return r.state("rb") not in ("passed", "capped")


def _end_w1(r: Reading) -> dict[str, Any] | None:
    """Rule 3: ``W1`` ends at the end of the order or at ``E1``; at ``E1``, rules 5 and 6."""
    mem = r.mem
    if mem.first_launch is None or mem.void or mem.w1_end is not None:
        return None
    if r.now < pins.E1:
        if r.current() is None:
            mem.w1_end, mem.w2_needed = r.now, _rb_needs_w2(r)
            r.add(
                "w1_end",
                at=pins.utc_text(r.now),
                why="the order has ended",
                w2_needed=mem.w2_needed,
            )
        return None
    running = r.running()
    mem.w1_end, mem.w2_needed = pins.E1, _rb_needs_w2(r)
    r.add("w1_end", at=pins.utc_text(pins.E1), why="E1", w2_needed=mem.w2_needed)
    stopped = None
    if running == "rb":
        r.set_pair("rb", "held", "stopped at E1, resumed once in W2 (rule 6)")
        stopped = r.decide("stop", "rb", "E1: rb's turn stops and is resumed in W2 (rule 6)")
    elif running is not None:
        r.set_pair(running, "cut", "running at E1: not measured, never resumed (rule 5)")
        stopped = r.decide("stop", running, "E1: the pair is cut (rule 5)")
    if not mem.w2_needed:
        current = r.current()
        if current is not None:
            _not_run_from(r, current, "not launched by E1, and W2 is not used (rule 3)")
    return stopped


def _close_w2(r: Reading) -> dict[str, Any] | None:
    """Rule 7's close and rule 8: at ``W2``'s close a running pair stops; no ``rb``, not run."""
    if r.mem.w2_closed or r.now < pins.W2_CLOSE or not _needs_w2_now(r):
        return None
    r.mem.w2_closed = True
    r.add("w2_closed", at=pins.utc_text(pins.W2_CLOSE), opened=r.mem.w2_open is not None)
    running = r.running()
    if running == "rb" and r.mem.w2_open is None:
        running = None  # rb stopped at E1 and never resumed: nothing runs
    stopped = None
    if running is not None and running != "rb":
        r.set_pair(running, "cut", "running at W2's close: not measured (rule 5)")
        stopped = r.decide("stop", running, "W2's close: the pair is cut (rule 5)")
    if r.state("rb") not in ("passed", "capped"):
        r.set_pair("rb", "not run", "rb's set has not passed when W2 closes (rule 8)")
        stopped = r.decide(
            "stop" if running == "rb" else "not run",
            "rb",
            "registered, not run: rb's set has not passed when W2 closes (rule 8)",
        )
    current = r.current()
    if current is not None:
        _not_run_from(r, current, "W2 has closed (rule 7)")
    return stopped


def _needs_w2_now(r: Reading) -> bool:
    """Whether the authoring is in, or waits for, ``W2`` now."""
    return r.mem.void or (r.mem.w1_end is not None and r.mem.w2_needed)


def _w2_open(r: Reading) -> dt.datetime | None:
    """Rule 7: ``W2`` opens at the commit of the first committed line that reports found."""
    if r.mem.w2_open is not None:
        return r.mem.w2_open
    first = round_closed.first_found(r.facts.round_lines)
    if first is None:
        return None
    at = pins.parse_utc(first["committed_utc"])
    if at > r.now or at >= pins.W2_CLOSE:
        return None
    r.mem.w2_open = at
    r.add("w2_open", at=pins.utc_text(at), file=first["file"], mtime_utc=first["mtime_utc"])
    return at


def _record_host(r: Reading) -> None:
    """Every host check that is not clear is recorded with its time and the patterns found."""
    if not host_clear(r.host):
        r.add("host", mode=r.mode, line=r.host)


def read(
    now: dt.datetime, facts: Facts, record: list[dict[str, Any]], host: dict[str, Any], mode: str
) -> Reading:
    """One reading: the sticky facts brought up to ``now``, before any decision."""
    r = Reading(now=now, facts=facts, mem=remember(record), host=host, mode=mode)
    _record_host(r)
    _first_launch(r)
    _void(r)
    return r


def decide_next(
    now: dt.datetime, facts: Facts, record: list[dict[str, Any]], host: dict[str, Any]
) -> Reading:
    """Before every launch and resume: ``launch``, ``wait``, ``stop``, ``skip`` or ``not run``."""
    r = read(now, facts, record, host, "next")
    r.printed = _next(r)
    return r


def _next(r: Reading) -> dict[str, Any]:
    stopped = _end_w1(r)
    if stopped is not None:
        return stopped
    stopped = _close_w2(r)
    if stopped is not None:
        return stopped
    if r.mem.first_launch is None:
        if r.facts.proof is None or r.facts.proof > r.now:
            return r.decide("wait", None, "the first allowed launch: 'Proof filled' does not hold")
        return r.decide("wait", None, "the first allowed launch: the host check is not clear")
    if r.mem.w2_closed:
        return r.decide("stop", None, "the authoring has ended: W2 has closed")
    if r.mem.void or r.mem.w1_end is not None:
        if not _needs_w2_now(r):
            return r.decide("stop", None, "the authoring has ended: W1 has ended, W2 not used")
        if _w2_open(r) is None:
            return r.decide("wait", None, "W2 has not opened: the counted round has not closed")
        end, window = pins.W2_CLOSE, "W2"
    else:
        end, window = pins.E1, "W1"
    if not host_clear(r.host):
        return r.decide("wait", r.current(), f"{window}: the host check is not clear (rule 2)")
    current = r.current()
    if current is None:
        return r.decide("stop", None, f"{window}: the order has ended")
    if r.state(current) == "running":
        return r.decide("launch", current, f"{window}: the launched pair's next step")
    if current != "rb":
        if r.mem.sheets.get(current) != FILLED:
            r.set_pair(current, "skipped", "its sheet is not filled (rule 4)")
            return r.decide("skip", current, f"{window}: its sheet is not filled (rule 4)")
        if end - r.now < pins.LATEST_LAUNCH:
            left = (end - r.now).total_seconds() / 3600
            why = f"{window}: {left:.2f} h left, under the 5 h of rule 5"
            _not_run_from(r, current, why)
            return r.decide("not run", current, why)
    return r.decide("launch", current, f"{window}: the pair's launch")


def decide_tick(
    now: dt.datetime, facts: Facts, record: list[dict[str, Any]], host: dict[str, Any]
) -> Reading:
    """Every minute while a turn runs: ``stop`` at a window's end; otherwise no decision."""
    r = read(now, facts, record, host, "tick")
    stopped = _end_w1(r) or _close_w2(r)
    r.printed = stopped if stopped is not None else r.decide(None, r.running(), "the turn runs on")
    return r


def decide_check(
    now: dt.datetime,
    facts: Facts,
    record: list[dict[str, Any]],
    host: dict[str, Any],
    system: str,
) -> Reading:
    """Before every check of ``system``'s pair: ``stop`` if a window's end has stopped it.

    Rule 5: a launched pair other than ``rb`` that the window's end cuts before its set passes
    reads "not measured", even if a later check would hold. So the clock is read before each
    check as before each launch: at a window's end it applies rules 3, 5, 6 and 7 as the tick
    does, and a pair the clock has cut, not run or skipped is never checked. ``rb`` stopped at
    ``E1`` is checked only once ``W2`` has opened (rule 6). Rule 2's host wait is for launches
    and resumes; a host check not clear here is recorded, never waited on.
    """
    if system not in pins.ORDER:
        raise RefusedError("the system is one of rb, pt, he, wi, ls")
    r = read(now, facts, record, host, "check")
    stopped = _end_w1(r) or _close_w2(r)
    mine = r.mem.pairs.get(system)
    if stopped is not None and stopped.get("system") in (system, None):
        r.printed = stopped
    elif mine in ENDED:
        r.printed = r.decide("stop", system, f"the pair is {mine}: its check is not run")
    elif mine == "held" and (r.mem.w2_open is None or r.mem.w2_closed):
        r.printed = r.decide("stop", system, "rb stopped at E1: its check waits for W2 (rule 6)")
    else:
        r.printed = r.decide(None, system, "the check may run")
    return r


# ---------------------------------------------------------------- the states the experimenter sees


def states(r: Reading, record: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each pair's state in R2's words, with the time it was last set.

    R2's six (waiting, running, passed, capped, cut, skipped), and ``not run`` for a pair rule 5,
    rule 3 or rule 8 did not run. ``rb`` stopped at ``E1`` reads ``waiting`` until ``W2`` opens.
    """
    times: dict[str, str] = {}
    for system, given in r.facts.pair_times.items():
        times[system] = given
    for line in [*record, *r.lines]:
        if line.get("event") == "pair":
            times[line["system"]] = line["utc"]
    out = {}
    for system in pins.ORDER:
        state = r.state(system)
        if r.mem.pairs.get(system) == "held" and r.mem.w2_open is None:
            state = "waiting"
        out[system] = {"state": state, "since_utc": times.get(system)}
    return out


# ---------------------------------------------------------------- the files


def load_config(path: Path) -> tuple[dict[str, Path], str]:
    """``clock.json``: the files the clock reads, the record it appends to, the patterns' sha256."""
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or set(data) != {*CONFIG_KEYS, SHA_KEY}:
        raise RefusedError(f"clock.json names exactly {', '.join((*CONFIG_KEYS, SHA_KEY))}")
    if not isinstance(data[SHA_KEY], str):
        raise RefusedError("clock.json's patterns_sha256 is not a digest")
    out = {}
    for key in CONFIG_KEYS:
        if not isinstance(data[key], str) or not data[key]:
            raise RefusedError(f"clock.json's {key} is not a path")
        given = Path(data[key])
        out[key] = given if given.is_absolute() else path.parent / given
    return out, data[SHA_KEY]


def _json(path: Path, absent: object) -> object:
    """A JSON file, or ``absent`` if there is none yet."""
    if not path.exists():
        return absent
    return json.loads(path.read_bytes())


def _lines(path: Path) -> list[dict[str, Any]]:
    """A JSON-lines file's objects, or none if there is no file yet."""
    if not path.exists():
        return []
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            line = json.loads(raw)
            if not isinstance(line, dict):
                raise RefusedError(f"{path.name} holds a line that is not an object")
            out.append(line)
    return out


def gather(cfg: dict[str, Path]) -> Facts:
    """The recorded events, read from their files."""
    proof, sheets = read_fills(_json(cfg["fills"], {}))
    pairs, times = read_pairs(_json(cfg["pairs"], {}))
    lines = _lines(cfg["round_closed"])
    for line in lines:
        round_closed.parse_line(line)
    return Facts(proof=proof, sheets=sheets, pairs=pairs, round_lines=lines, pair_times=times)


def host_line(cfg: dict[str, Path], sha256: str, now: dt.datetime) -> dict[str, Any]:
    """The host check's line; a check that cannot be made reads as refused, never clear."""
    try:
        return hostcheck.check(cfg["patterns"], sha256, cfg["commands"], now=now)
    except (RefusedError, OSError) as exc:
        return {"utc": pins.utc_text(now), "host": "refused", "why": str(exc)}


def append(path: Path, lines: list[dict[str, Any]]) -> None:
    """Append ``lines`` to the record, synced before anything they decide is done."""
    if not lines:
        return
    with path.open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def run(
    config: Path, mode: str, now: dt.datetime | None = None, system: str | None = None
) -> dict[str, Any]:
    """One reading from the files: its line is printed, its record lines appended.

    Raises:
        RefusedError: a ``check`` reading names no system, or a file is not of its form.
    """
    cfg, sha256 = load_config(config)
    at = now if now is not None else pins.now_utc()
    facts = gather(cfg)
    record = _lines(cfg["record"])
    if mode == "states":
        # Read-only: no host check, no fact brought up to now, nothing appended. A reading of
        # the states never places rule 4's moment or any other.
        mem = Reading(now=at, facts=facts, mem=remember(record), host={}, mode="states")
        return {"utc": pins.utc_text(at), "pairs": states(mem, record)}
    host = host_line(cfg, sha256, at)
    if mode == "next":
        r = decide_next(at, facts, record, host)
    elif mode == "check":
        if system is None:
            raise RefusedError("a reading before a check names its system (--system)")
        r = decide_check(at, facts, record, host, system)
    else:
        r = decide_tick(at, facts, record, host)
    append(cfg["record"], r.lines)
    return r.printed


def ticker(config: Path) -> Any:  # noqa: ANN401 - session.py's Tick
    """The per-minute call ``session.py`` makes while a turn runs: ``"stop"`` or ``""``.

    A reading that fails is written to stderr and never stops the turn: only a window's end,
    read, stops it.
    """

    def tick() -> str:
        try:
            line = run(config, "tick")
        except (RefusedError, OSError, ValueError, KeyError) as exc:
            print(json.dumps({"clock_refused": str(exc)}), file=sys.stderr)
            return ""
        return "stop" if line.get("decision") == "stop" else ""

    return tick


def main(argv: list[str] | None = None) -> int:
    """Print one line; exit 2 if refused.

    ``next``, ``tick``, ``states``: 0 on ``launch``, else 1. ``check``: 0 when the check may run
    (no decision), 1 on ``stop``.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("mode", choices=("next", "tick", "check", "states"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--system", help="check: the pair whose check is next")
    args = parser.parse_args(argv)
    try:
        line = run(args.config, args.mode, system=args.system)
    except (RefusedError, OSError, ValueError, KeyError) as exc:
        print(json.dumps({"utc": pins.utc_text(pins.now_utc()), "refused": str(exc)}))
        return 2
    print(json.dumps(line, sort_keys=True))
    if args.mode == "check":
        return 0 if line.get("decision") is None else 1
    return 0 if line.get("decision") == "launch" else 1


if __name__ == "__main__":
    sys.exit(main())
