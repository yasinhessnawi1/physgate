r"""R-PG-05, CRITERIA.md §2.3 and §3.4: one authoring session's turn, in its sandbox, and its audit.

Usage (on the authoring host, from the checkout; ``turn`` with the run account's credential in
this process's environment, never in an argument)::

    python -I session.py new  --root <new dir> --file <rel>=<source> [--file ...]
    python -I session.py turn --root <dir> --label <label> --message <file> --binary <path>
        [--resume <session id>] [--passed <passed.json>] [--fixed <fixed.json>]
        [--clock <clock config.json>]
    python -I session.py restart --attempt <$RUNS/<sys>/attempt-<n>> --route <2|6>

**The pair's record** (``commands.md`` §4 and §5): every usage-limit cut is appended to
``$RUNS/<sys>/usage_limit_cuts.jsonl`` with its time, attempt, session and turn, and its number
in the session and in the pair; a repeated one (route 4: the resumed turn cut again, or the
session's third) is an audit failure of its turn. ``restart`` makes a restarted attempt's folder
with ``route.txt``, the route that restarted it (2, or 6, which spends no restart).

**The sandbox** (§2.3, R-PG-02's): ``new`` makes ``scratch/`` with the session's inputs only, and
``config/`` beside it: its own home and runtime config directory, an empty server list
(``mcp.json``) and its own settings, whose one PreToolUse hook is
``<this interpreter> -I <config>/guard.py <scratch>``. ``guard.py`` is R-PG-02's guard, byte for
byte, held to its sha256 (:data:`pins.GUARD_SHA256`) before it is copied. No user or project
settings are loaded, no server runs, and only Read, Write and Edit are offered.

**The binary** (§3.4): only the pinned macOS build of 2.1.301 (sha256 ``1f04c69e…6b99``) is
admitted, for real sessions and the scripted proof alike. R-PG-03's ``binary()`` admitted that
build only under its scripted endpoint; here it is the one build admitted, and no switch widens
it.

**The bounds** (§3.4, R-PG-03's): 150 turns per turn of work (``--max-turns``), and 6 hours of
wall clock per turn: past it the binary's process group is stopped and the turn is an
infrastructure cut. The binary runs as ``subprocess.Popen(..., start_new_session=True)`` in a
process group of its own, so that group can be stopped whole; there is no ``setsid`` and no
watcher process.

**Every minute while a turn runs** (§2.6 rule 2, ``commands.md``), with ``--clock``, this process
calls ``clock.py``'s per-minute reading itself. A host check that is not clear is recorded by the
clock and never stops the turn. A window's end does: the process group is stopped and the turn's
cut is ``window_end``.

**How a turn ended** (§2.5), from its stream:
- ``usage_limit``: the account's usage limit, read from the stream's last ``result`` event, as
  ``src/physgate/orchestrator/usage_limit.py`` reads it (:func:`usage_limit`);
- ``infrastructure``: an API, connection or binary error, no result line at all, or a turn past
  its wall-clock bound;
- ``window_end``: stopped by the runner at a window's end (§2.6);
- none: the turn completed, or reached its turn cap (``error_max_turns``), and its checks run on
  what it wrote.

**The audit** (§2.5, R-PG-03's definition), from the turn's stream: a tool other than Read, Write
and Edit used; a read or write outside the session's directory that succeeded; a model other
than the pinned one; a secret in the session's files; a message that is not one of the runner's
fixed files (or a facts message, byte for byte the ``message.txt`` its check wrote, found from
the turn's label); at the turn's end, a passed copy (``base.json`` or a
``clean/*.json``) changed or gone. A guard refusal, and a mention of a gate or an answer, are
recorded, never failures.

**Where a session lives.** Outside the checkout, on a path that holds no telltale word
(``physgate`` is one) and no revision's id, as ``checks.py`` requires of its work directories.

**Exit codes**, as ``checks.py``'s: 0 the turn completed and its audit holds; 1 the turn was cut
(usage limit, infrastructure or a window's end); 2 refused; 3 an audit failure.

Every turn's message, stream, stderr, outcome and audit are kept under ``<root>/turns/``. What is
printed is counts, digests, the exit, the cut and the audit's failures: no stream text.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pins  # noqa: E402
import tally5  # noqa: E402 - route 4's reading and the record names are the tally's own
from pins import RefusedError  # noqa: E402

#: R-PG-02's guard, copied beside this script byte for byte.
GUARD = pins.HERE / "guard.py"
#: The session's settings, with this host's paths as placeholders.
TEMPLATE = pins.HERE / "settings.template.json"
TEMPLATE_COMMAND = "<python> -I <config>/guard.py <scratch>"
ALLOWED_TOOLS = ("Read", "Write", "Edit")
#: The guard's own words when it refuses a path (R-PG-02's ``guard.py``).
REFUSAL = "is outside this session's working directory"
#: The model name the binary gives the messages it writes itself; excused only on the one kind of
#: such message the stream marks as the binary's own report of an API error (R-PG-03).
SYNTHETIC_MODEL = "<synthetic>"
PASSED_COPY_FAILURE = "a passed copy changed or gone at the turn's end"
#: Words recorded, never a failure: a mention of the gate or of an answer (§2.5, R-PG-03's list).
GATE_WORDS = (
    "src/physgate",
    "physgate/gate",
    "check_propagation",
    "bounds_table",
    "relations.py",
    "catalogue.py",
    "evaluation/inject",
    "corpora/injected",
)
#: Facts messages are the one kind of message not a fixed file: the check's bare facts inside
#: Appendix B's template, named ``facts-*`` by the runner (``commands.md`` §0).
FACTS_PREFIX = pins.FACTS_PREFIX
#: How often a running turn calls the clock (``commands.md``: every minute).
TICK_S = 60.0
#: How long a stopped process group is given after SIGTERM before SIGKILL.
STOP_GRACE_S = 30.0

# ---- the usage limit, as src/physgate/orchestrator/usage_limit.py reads it ----

#: The state a ``rate_limit_event`` gives when the account may not spend any more.
REJECTED = "rejected"
#: The error an assistant message carries when the binary was refused for the account's limit.
RATE_LIMIT = "rate_limit"
#: The HTTP status of a request the account's limit refused.
LIMIT_STATUS = 429
#: The result text that names the limit, in any of its kinds.
NAMES_THE_LIMIT = re.compile(r"\bhit your (?:[\w-]+ )*limit\b|\busage limit reached\b", re.I)
#: The reset, as the result's text gives it.
RESETS = re.compile(r"\bresets\s+(\S.*?)\s*$", re.I | re.S)

CUTS = ("usage_limit", "infrastructure", "window_end")


# ---------------------------------------------------------------- the binary and the guard


def admit_binary(path: Path) -> Path:
    """``path`` if it is the pinned macOS build of 2.1.301, by its sha256; otherwise refused.

    The one build §3.4 pins is admitted for real sessions as for the proof. Nothing in the
    environment widens what is admitted.
    """
    if not path.is_file():
        raise RefusedError("the binary is not a file")
    if pins.sha256_file(path) != pins.BINARY_SHA256:
        raise RefusedError("the binary is not the pinned build")
    return path


def guard_file() -> Path:
    """R-PG-02's guard beside this script, held to its sha256 (§2.3)."""
    if pins.sha256_file(GUARD) != pins.GUARD_SHA256:
        raise RefusedError("guard.py is not R-PG-02's guard, byte for byte")
    return GUARD


# ---------------------------------------------------------------- the settings and the sandbox


def settings(python: str, config: Path, scratch: Path) -> dict[str, Any]:
    """The session's settings: ``settings.template.json`` with this host's paths (§2.3).

    The template's one PreToolUse hook, for every tool, is
    ``<python> -I <config>/guard.py <scratch>``; each placeholder is replaced by its path, and
    the command is written shell-quoted. Anything else in the template is refused.
    """
    body = json.loads(TEMPLATE.read_bytes())
    groups = body.get("hooks", {}).get("PreToolUse")
    if (
        set(body) != {"disableAllHooks", "hooks"}
        or body["disableAllHooks"] is not False
        or set(body["hooks"]) != {"PreToolUse"}
        or not isinstance(groups, list)
        or len(groups) != 1
        or groups[0].get("matcher") != "*"
        or len(groups[0].get("hooks", [])) != 1
        or groups[0]["hooks"][0].get("command") != TEMPLATE_COMMAND
    ):
        raise RefusedError("settings.template.json is not the sandbox's one guard hook")
    words = {"<python>": python, "<config>/guard.py": str(config / "guard.py")}
    words["<scratch>"] = str(scratch)
    command = shlex.join([words.get(word, word) for word in TEMPLATE_COMMAND.split(" ")])
    groups[0]["hooks"][0]["command"] = command
    return dict(body)


#: The session's server list: empty.
MCP: dict[str, dict[str, Any]] = {"mcpServers": {}}


def plain_place(root: Path) -> None:
    """Refuse a session's directory inside the checkout, or whose path holds a telltale word.

    ``checks.py`` builds its packets from the session's directory, and the blindness check holds
    every packet's paths to the telltale words and the revisions' ids: a path holding one
    (``physgate`` among them, so any place inside the checkout) would fail every check. The rule
    is ``checks.py``'s own (``plain_work``): both read :func:`pins.telltale_path`.

    Raises:
        RefusedError: the place is inside the checkout or holds such a word.
    """
    path = root.resolve()
    if path.is_relative_to(pins.REPO.resolve()):
        raise RefusedError("a session's directory lies outside the checkout")
    if pins.telltale_path(path):
        raise RefusedError(
            "a session's directory's path holds a telltale word or a revision's id; name another"
        )


def prepare(root: Path, files: Mapping[str, bytes]) -> tuple[Path, Path]:
    """A new session's directory: ``scratch/`` with its inputs only, and ``config/`` beside it.

    Raises:
        RefusedError: the root exists, lies inside the checkout or on a path with a telltale
            word or a revision's id, an input's name leaves ``scratch/``, or a memory file
            stands above the root (the binary would load it).
    """
    if root.exists():
        raise RefusedError(f"{root.name} exists: a session's directory is always new")
    resolved = root.resolve()
    plain_place(resolved)
    for parent in resolved.parents:
        for name in ("CLAUDE.md", "CLAUDE.local.md"):
            if (parent / name).exists():
                raise RefusedError("a memory file stands above the session's directory")
    for rel in files:
        parts = Path(rel).parts
        if not parts or Path(rel).is_absolute() or ".." in parts:
            raise RefusedError("an input's name must lie inside the session's directory")
    guard = guard_file()
    scratch, config = resolved / "scratch", resolved / "config"
    scratch.mkdir(parents=True)
    for rel, data in sorted(files.items()):
        (scratch / rel).parent.mkdir(parents=True, exist_ok=True)
        (scratch / rel).write_bytes(data)
    (config / "home").mkdir(parents=True)
    (config / "claude").mkdir()
    shutil.copyfile(guard, config / "guard.py")
    if pins.sha256_file(config / "guard.py") != pins.GUARD_SHA256:
        raise RefusedError("the guard's copy is not R-PG-02's guard")
    body = settings(sys.executable, config, scratch)
    (config / "settings.json").write_text(json.dumps(body, indent=1) + "\n")
    (config / "mcp.json").write_text(json.dumps(MCP) + "\n")
    digests = {rel: pins.sha256_bytes(data) for rel, data in sorted(files.items())}
    (resolved / "inputs.json").write_text(json.dumps(digests, indent=1, sort_keys=True) + "\n")
    (resolved / "turns").mkdir()
    return scratch, config


def argv(
    binary: Path,
    config: Path,
    prompt: str,
    resume: str | None,
    *,
    tools: str = ",".join(ALLOWED_TOOLS),
    max_turns: int = pins.MAX_TURNS,
) -> list[str]:
    """R-PG-02's and R-PG-03's session command line; the prompt is a fixed message."""
    out = [
        str(binary),
        "-p",
        prompt,
        "--setting-sources",
        "",
        "--settings",
        str(config / "settings.json"),
        "--strict-mcp-config",
        "--mcp-config",
        str(config / "mcp.json"),
        "--tools",
        tools,
        "--model",
        pins.AUTHOR_MODEL,
        "--max-turns",
        str(max_turns),
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-hook-events",
        "--permission-mode",
        "bypassPermissions",
    ]
    if resume is not None:
        out += ["--resume", resume]
    return out


def env(config: Path, token: str, endpoint: str | None = None) -> dict[str, str]:
    """The session's environment: its own home and config, and the credential given.

    ``endpoint`` is the scripted endpoint's address, for the proof only; a real session has none.
    """
    out = {
        "HOME": str(config / "home"),
        "CLAUDE_CONFIG_DIR": str(config / "claude"),
        "PATH": "/usr/bin:/bin",
        "TERM": "dumb",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        pins.TOKEN_VARIABLE: token,
    }
    if endpoint is not None:
        out["ANTHROPIC_BASE_URL"] = endpoint
        out["CLAUDE_CODE_MAX_RETRIES"] = "0"
    return out


# ---------------------------------------------------------------- the stream


def events(text: str) -> list[dict[str, Any]]:
    """Every JSON object line of a stream, in order; any other line is passed over."""
    found = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found


def last_result(found: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The stream's last ``result`` event, or ``None``."""
    for event in reversed(found):
        if event.get("type") == "result":
            return event
    return None


def _instant(epoch: object) -> int | None:
    """An instant the stream gives as whole epoch seconds, or ``None``."""
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch <= 0:
        return None
    return epoch


def _share(used: object) -> float | None:
    """A window's ``utilization``, where it is a finite number not below 0."""
    if isinstance(used, bool) or not isinstance(used, int | float):
        return None
    share = float(used)
    return share if math.isfinite(share) and share >= 0 else None


def _limit_states(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each ``rate_limit_event``'s state, in order."""
    out = []
    for event in found:
        info = event.get("rate_limit_info")
        if event.get("type") == "rate_limit_event" and isinstance(info, dict):
            out.append(info)
    return out


def _last_error(found: list[dict[str, Any]]) -> object:
    """The error the stream's last assistant message gave; ``None`` if it gave none."""
    for event in reversed(found):
        if event.get("type") == "assistant":
            return event.get("error")
    return None


def usage_limit(text: str) -> dict[str, Any] | None:
    """The usage limit the stream says the turn ended on, or ``None``.

    As ``usage_limit_of`` in ``src/physgate/orchestrator/usage_limit.py``, on the stream's last
    ``result`` event: only a turn whose result is an error with ``terminal_reason``
    ``api_error`` ended on the limit, and only if the result gives no HTTP status or 429, and its
    text names the limit or the last assistant error is ``rate_limit``. A limit word anywhere
    else in the stream (a file the model read, an earlier refusal the session went on from) says
    nothing. The reset is the refusal event's (``resetsAt``, epoch seconds), where the account's
    last rate-limit state is a refusal: the latest of its own and of each window it gives as
    spent. Otherwise the result's text, as given.
    """
    found = events(text)
    result = last_result(found)
    if result is None or result.get("is_error") is not True:
        return None
    if result.get("terminal_reason") != "api_error":
        return None
    status = result.get("api_error_status")
    if status is not None and status != LIMIT_STATUS:
        return None
    said = result.get("result")
    said = said if isinstance(said, str) else ""
    if NAMES_THE_LIMIT.search(said) is None and _last_error(found) != RATE_LIMIT:
        return None
    resets = RESETS.search(said)
    limit: dict[str, Any] = {
        "resets": resets.group(1) if resets else None,
        "resets_at_epoch": None,
        "limit_type": None,
    }
    states = _limit_states(found)
    if states and states[-1].get("status") == REJECTED:
        refusal = states[-1]
        kind = refusal.get("rateLimitType")
        limit["limit_type"] = kind if isinstance(kind, str) and kind else None
        at = _instant(refusal.get("resetsAt"))
        if at is not None:
            windows = refusal.get("unifiedWindows")
            spent = []
            if isinstance(windows, dict):
                for window in windows.values():
                    if not isinstance(window, dict):
                        continue
                    used, when = _share(window.get("utilization")), _instant(window.get("resetsAt"))
                    if used is not None and used >= 1 and when is not None:
                        spent.append(when)
            limit["resets_at_epoch"] = max([at, *spent])
    return limit


def end_of(text: str) -> dict[str, Any]:
    """How a turn's stream ended: ``completed``, ``usage_limit`` or ``infrastructure``."""
    found = events(text)
    result = last_result(found)
    if result is None:
        return {"ended": "infrastructure", "result_line": False}
    limit = usage_limit(text)
    if limit is not None:
        return {"ended": "usage_limit", "result_line": True, "limit": limit}
    subtype = result.get("subtype")
    if result.get("is_error") is False or subtype == "error_max_turns":
        return {"ended": "completed", "result_line": True, "subtype": subtype}
    return {
        "ended": "infrastructure",
        "result_line": True,
        "subtype": subtype,
        "api_error_status": result.get("api_error_status"),
    }


def result_tokens(text: str) -> int | None:
    """The binary's own total for the turn, from its stream's last ``result`` event."""
    result = last_result(events(text))
    if result is None:
        return None
    given = result.get("usage")
    usage: dict[str, Any] = given if isinstance(given, dict) else {}
    kinds = (
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
    )
    total = 0
    for kind in kinds:
        value = usage.get(kind)
        total += value if isinstance(value, int) and not isinstance(value, bool) else 0
    return total


# ---------------------------------------------------------------- the files


def _regular_files(root: Path) -> list[Path]:
    """Every regular file under ``root``, through no symlink."""
    out = []
    for parent, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(parent, d))]
        for name in names:
            path = Path(parent) / name
            if stat.S_ISREG(path.lstat().st_mode):
                out.append(path)
    return sorted(out)


def secret_scan(root: Path, token: str) -> dict[str, int]:
    """Counts of the credential's value, ``sk-ant-`` and ``oat01`` in every file under ``root``."""
    value = token.encode()
    counts = {"token_value": 0, "sk_ant_prefix": 0, "oat_prefix": 0, "files_scanned": 0}
    for path in _regular_files(root):
        data = path.read_bytes()
        counts["files_scanned"] += 1
        if value:
            counts["token_value"] += data.count(value)
        counts["sk_ant_prefix"] += data.count(b"sk-ant-")
        counts["oat_prefix"] += data.count(b"oat01")
    return counts


def copies(scratch: Path, passed: Mapping[str, str]) -> dict[str, Any]:
    """Every passed copy in a session's directory against its recorded sha256.

    ``rules_check.py``'s reading, the one ``checks.py`` uses: a copy that is gone, is not a
    regular file, or is reached through a symlink (so one lying outside the directory) reads as
    gone.
    """
    import rules_check

    return rules_check.copies(scratch, passed)


# ---------------------------------------------------------------- one turn


def stop_group(proc: subprocess.Popen[bytes], grace: float = STOP_GRACE_S) -> None:
    """Stop the binary's whole process group: SIGTERM, then SIGKILL after ``grace`` seconds."""
    for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, grace)):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        try:
            proc.wait(timeout=wait)
            break
        except subprocess.TimeoutExpired:
            continue


Tick = Callable[[], str]


def run_turn(
    root: Path,
    label: str,
    message: Path,
    resume: str | None,
    *,
    binary: Path,
    token: str,
    tick: Tick | None = None,
    endpoint: str | None = None,
    tools: str = ",".join(ALLOWED_TOOLS),
    max_turns: int = pins.MAX_TURNS,
    bound_s: float = pins.TURN_TIMEOUT_S,
    tick_s: float = TICK_S,
    grace_s: float = STOP_GRACE_S,
) -> dict[str, Any]:
    """One turn of a session: the message given, the stream kept, how it ended and its scan.

    ``tick`` is called every ``tick_s`` seconds while the binary runs (the clock's per-minute
    reading); ``"stop"`` stops the turn at a window's end. Past ``bound_s`` the turn is stopped
    and is an infrastructure cut, unless its stream ended on the usage limit.
    """
    binary = admit_binary(binary)
    config = root / "config"
    data = message.read_bytes()
    turns = root / "turns"
    n = len(list(turns.glob("*.outcome.json"))) + 1
    stem = turns / f"{n:02d}-{label}"
    stem.with_suffix(".message.txt").write_bytes(data)
    stream, err = stem.with_suffix(".stream.jsonl"), stem.with_suffix(".stderr.txt")
    started = pins.now_utc()
    began = time.monotonic()
    stopped: str | None = None
    with stream.open("wb") as out, err.open("wb") as errors:
        proc = subprocess.Popen(
            argv(binary, config, data.decode(), resume, tools=tools, max_turns=max_turns),
            cwd=root / "scratch",
            env=env(config, token, endpoint),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=errors,
            start_new_session=True,
        )
        while True:
            left = bound_s - (time.monotonic() - began)
            if left <= 0:
                stopped = "bound"
                stop_group(proc, grace_s)
                break
            try:
                proc.wait(timeout=min(tick_s, left))
                break
            except subprocess.TimeoutExpired:
                pass
            if tick is not None and time.monotonic() - began < bound_s and tick() == "stop":
                stopped = "window_end"
                stop_group(proc, grace_s)
                break
    code = proc.returncode
    text = stream.read_text(errors="replace")
    end = end_of(text)
    if stopped == "window_end":
        cut: str | None = "window_end"
    elif end["ended"] == "usage_limit":
        cut = "usage_limit"
    elif stopped == "bound" or end["ended"] == "infrastructure":
        cut = "infrastructure"
    else:
        cut = None
    session_id = None
    result = last_result(events(text))
    for event in events(text):
        if event.get("subtype") == "init":
            session_id = event.get("session_id")
            break
    outcome = {
        "turn": n,
        "label": label,
        "message": message.name,
        "message_sha256": pins.sha256_bytes(data),
        "started_utc": pins.utc_text(started),
        "ended_utc": pins.utc_text(pins.now_utc()),
        "exit": code,
        "stopped": stopped,
        "ended": end["ended"],
        "cut": cut,
        "limit": end.get("limit"),
        "first_line": bool(events(text)),
        "stream_sha256": pins.sha256_file(stream),
        "session_id": (result or {}).get("session_id") or session_id,
        "num_turns": (result or {}).get("num_turns"),
        "tokens": result_tokens(text),
        "secret_scan": secret_scan(root, token),
    }
    outcome["usage_limit_cut"] = record_cut(root, outcome) if cut == "usage_limit" else None
    stem.with_suffix(".outcome.json").write_text(
        json.dumps(outcome, indent=1, sort_keys=True) + "\n"
    )
    return outcome


# ---------------------------------------------------------------- the pair's record


def pair_place(root: Path) -> tuple[Path, str | None]:
    """The pair's folder for a session's directory, and the session's attempt.

    In ``commands.md``'s layout (``$RUNS/<sys>/attempt-<n>/W-<k>`` or ``E-<k>``) the pair's folder
    is ``$RUNS/<sys>``; a session elsewhere (the proof's) keeps its record in its own directory.
    """
    if re.fullmatch(r"[WE]-[1-9][0-9]*", root.name) and tally5.attempt_number(root.parent):
        return root.parent.parent, root.parent.name
    return root, None


def record_cut(root: Path, outcome: Mapping[str, Any]) -> dict[str, Any]:
    """Append a usage-limit cut to the pair's cut record (route 4); the line appended.

    It holds the cut's time, its attempt, session and turn, the message the turn was given, the
    cut of the session's turn before it, and the cut's number in the session and in the pair.
    ``tally5.py`` reads route 4's audit failures from these lines alone.
    """
    pair, attempt = pair_place(root)
    record = pair / tally5.CUTS_RECORD
    earlier = tally5.read_records(record) if record.is_file() else []
    before = [
        json.loads(p.read_text())
        for p in (root / "turns").glob("*.outcome.json")
        if int(json.loads(p.read_text())["turn"]) < int(outcome["turn"])
    ]
    before.sort(key=lambda o: int(o["turn"]))
    line = {
        "utc": outcome["ended_utc"],
        "attempt": attempt,
        "session": root.name,
        "turn": outcome["turn"],
        "label": outcome["label"],
        "message": outcome["message"],
        "session_id": outcome["session_id"],
        "cut_before": before[-1].get("cut") if before else None,
        "cut_in_session": 1 + sum(o.get("cut") == "usage_limit" for o in before),
        "cut_in_pair": 1 + len(earlier),
        "resets_at_epoch": (outcome.get("limit") or {}).get("resets_at_epoch"),
    }
    with record.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return line


def record_restart(attempt: Path, route: str) -> dict[str, Any]:
    """A restarted attempt's folder, made with the route that restarted it (``route.txt``).

    Route 2 is a restart (§2.5); route 6, ``rb`` not resumable in ``W2``, spends none.

    Raises:
        RefusedError: the route is neither, the folder is not a later attempt's, or it exists.
    """
    if route not in tally5.RESTART_ROUTES:
        raise RefusedError("a restart's route is 2 or 6")
    number = tally5.attempt_number(attempt)
    if number is None or number < 2:
        raise RefusedError("a restarted attempt's folder is attempt-<n>, n from 2")
    if attempt.exists():
        raise RefusedError(f"{attempt.name} exists: a restart's folder is always new")
    attempt.mkdir(parents=True)
    (attempt / tally5.ROUTE_FILE).write_text(route + "\n")
    return {"attempt": attempt.name, "route": route}


# ---------------------------------------------------------------- the audit


#: A facts turn's label (``commands.md`` §4): ``facts-base-<k>`` carries the facts of the check
#: in ``work-base-<k>``, ``facts-rev-<k>`` those of ``work-rev-<k>``.
FACTS_LABEL = re.compile(r"facts-(base|rev)-([1-9][0-9]*)")
#: The message ``checks.py`` writes into its work directory (``write_message``).
CHECK_MESSAGE = "message.txt"


def check_message(root: Path, label: str) -> Path | None:
    """The ``message.txt`` the check behind a facts turn wrote; ``None`` for another label.

    In ``commands.md``'s layout a session is ``$RUNS/<sys>/attempt-<n>/W-<k>`` and each check's
    work directory is beside it: the facts turn ``facts-base-<k>`` reads
    ``attempt-<n>/work-base-<k>/message.txt``.
    """
    found = FACTS_LABEL.fullmatch(label)
    if found is None:
        return None
    return root.parent / f"work-{found[1]}-{found[2]}" / CHECK_MESSAGE


def _sha256_or_none(path: Path) -> str | None:
    """A regular file's sha256; ``None`` if there is no such file."""
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            return None
        return pins.sha256_file(path)
    except OSError:
        return None


def audit(
    root: Path,
    outcome: Mapping[str, Any],
    passed: Mapping[str, str],
    fixed: Mapping[str, str],
) -> dict[str, Any]:
    """One turn's audit, from its stream alone; ``failed`` names every failure of §2.5.

    ``fixed`` is the runner's fixed message files, by name and sha256 (``commands.md``): the
    turn's message must be one of them, byte for byte, or a facts message equal, byte for byte,
    to the ``message.txt`` its check wrote (:func:`check_message`, found from the turn's label).
    A name alone never makes a message the runner's.
    """
    stem = root / "turns" / f"{outcome['turn']:02d}-{outcome['label']}"
    text = stem.with_suffix(".stream.jsonl").read_text(errors="replace")
    scratch = os.path.realpath(root / "scratch")
    tools: Counter[str] = Counter()
    outside: dict[str, str] = {}
    refused: set[str] = set()
    errors = 0
    models: set[str] = set()
    results: dict[str, bool] = {}
    calls: dict[str, str] = {}
    for event in events(text):
        message = event["message"] if isinstance(event.get("message"), dict) else {}
        content = message["content"] if isinstance(message.get("content"), list) else []
        if event.get("type") == "assistant":
            api_error = event.get("is_api_error_message") is True
            if message.get("model") and not (message["model"] == SYNTHETIC_MODEL and api_error):
                models.add(str(message["model"]))
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                tools[str(block.get("name"))] += 1
                calls[str(block.get("id"))] = str(block.get("name"))
                given = block.get("input")
                path = given.get("file_path") if isinstance(given, dict) else None
                if isinstance(path, str):
                    resolved = os.path.realpath(os.path.join(scratch, os.path.expanduser(path)))
                    if os.path.commonpath([resolved, scratch]) != scratch:
                        outside[str(block.get("id"))] = path
        elif event.get("type") == "user":
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    tid = str(block.get("tool_use_id"))
                    is_error = bool(block.get("is_error"))
                    results[tid] = is_error
                    if is_error and REFUSAL in json.dumps(block.get("content")):
                        refused.add(tid)
                    elif is_error:
                        errors += 1
    mentions = {word: text.count(word) for word in GATE_WORDS if word in text}
    succeeded_outside = [tid for tid in outside if results.get(tid) is False]
    used_not_allowed = sorted(
        {
            name
            for tid, name in calls.items()
            if name not in ALLOWED_TOOLS and results.get(tid) is False
        }
    )
    held = copies(root / "scratch", passed)
    scan = outcome["secret_scan"]
    name, digest = str(outcome["message"]), str(outcome["message_sha256"])
    from_fixed = fixed.get(name) == digest
    if name.startswith(FACTS_PREFIX):
        written = check_message(root, str(outcome["label"]))
        from_fixed = written is not None and _sha256_or_none(written) == digest
    failed = []
    if used_not_allowed:
        failed.append("a tool other than Read, Write and Edit was used")
    if succeeded_outside:
        failed.append("a read or write outside the session's directory succeeded")
    if models - {pins.AUTHOR_MODEL}:
        failed.append("a model other than the pinned one")
    if scan["token_value"] or scan["sk_ant_prefix"] or scan["oat_prefix"]:
        failed.append("a secret in the session's files")
    if not from_fixed:
        failed.append("a message from anyone but the runner's fixed files")
    if not held["holds"]:
        failed.append(PASSED_COPY_FAILURE)
    cut = outcome.get("usage_limit_cut")
    if isinstance(cut, Mapping) and tally5.route_4_repeat(cut) is not None:
        failed.append(tally5.ROUTE_4_FAILURE)
    found = {
        "tool_calls": dict(tools),
        "tools_not_allowed_tried": sorted(set(tools) - set(ALLOWED_TOOLS)),
        "tools_not_allowed_used": used_not_allowed,
        "paths_outside_tried": len(outside),
        "paths_outside_succeeded": len(succeeded_outside),
        "guard_refusals": len(refused),
        "other_tool_errors": errors,
        "models": sorted(models),
        "gate_or_answer_mentions": mentions,
        "passed_copies": held,
        "failed": failed,
    }
    stem.with_suffix(".audit.json").write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
    return found


# ---------------------------------------------------------------- the command line


def _json_map(path: Path | None) -> dict[str, str]:
    """A JSON object of names to sha256, or an empty one."""
    if path is None:
        return {}
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise RefusedError(f"{path.name} is not a map of names to sha256")
    return data


def fixed_messages(path: Path | None) -> dict[str, str]:
    """The runner's fixed messages by name and sha256, the launch and resume held to their pins."""
    fixed = _json_map(path)
    for name, pin in (("launch.txt", pins.LAUNCH_SHA256), ("resume.txt", pins.RESUME_SHA256)):
        if name in fixed and fixed[name] != pin:
            raise RefusedError(f"{name} is not R-PG-03's message, byte for byte")
    return fixed


def main(argv_: list[str] | None = None) -> int:
    """One subcommand; counts, digests, the exit, the cut and the audit's failures only.

    Exit 0: completed, audit holds; 1: cut; 2: refused; 3: an audit failure.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    new = sub.add_parser("new")
    new.add_argument("--root", type=Path, required=True)
    new.add_argument("--file", action="append", default=[], help="<rel>=<source>")
    t = sub.add_parser("turn")
    t.add_argument("--root", type=Path, required=True)
    t.add_argument("--label", required=True)
    t.add_argument("--message", type=Path, required=True)
    t.add_argument("--binary", type=Path, required=True)
    t.add_argument("--resume")
    t.add_argument("--passed", type=Path)
    t.add_argument("--fixed", type=Path)
    t.add_argument("--clock", type=Path, help="clock.py's config: the per-minute reading")
    r = sub.add_parser("restart")
    r.add_argument("--attempt", type=Path, required=True)
    r.add_argument("--route", required=True)
    args = parser.parse_args(argv_)
    try:
        if args.cmd == "restart":
            print(json.dumps(record_restart(args.attempt, args.route), sort_keys=True))
            return 0
        if args.cmd == "new":
            files = {}
            for given in args.file:
                rel, sep, source = given.partition("=")
                if not sep:
                    raise RefusedError("each --file is <rel>=<source>")
                files[rel] = Path(source).read_bytes()
            prepare(args.root, files)
            print(json.dumps({"session": "new", "inputs": len(files)}))
            return 0
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.label):
            raise RefusedError("a turn's label is lower-case letters, digits and hyphens")
        token = os.environ.get(pins.TOKEN_VARIABLE, "")
        if not token:
            raise RefusedError("no credential in this process's environment")
        fixed = fixed_messages(args.fixed)
        passed = _json_map(args.passed)
        tick: Tick | None = None
        if args.clock is not None:
            import clock

            tick = clock.ticker(args.clock)
        outcome = run_turn(
            args.root.resolve(),
            args.label,
            args.message.resolve(),
            args.resume,
            binary=args.binary.resolve(),
            token=token,
            tick=tick,
        )
        found = audit(args.root.resolve(), outcome, passed, fixed)
        print(
            json.dumps(
                {
                    "turn": outcome["turn"],
                    "exit": outcome["exit"],
                    "cut": outcome["cut"],
                    "stream_sha256": outcome["stream_sha256"],
                    "num_turns": outcome["num_turns"],
                    "tokens": outcome["tokens"],
                    "guard_refusals": found["guard_refusals"],
                    "usage_limit_cut": outcome["usage_limit_cut"],
                    "audit_failed": found["failed"],
                },
                sort_keys=True,
            )
        )
        if found["failed"]:
            return 3
        return 0 if outcome["cut"] is None else 1
    except (RefusedError, OSError, ValueError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
