"""R-GEN-07: the counts no command prints, read from one run's records (CRITERIA 4, as R-GEN-04 4).

R-GEN-06's counting script, adapted. Every change from it:

1. M1 lists every merge and every reopening (a module may merge twice), names the modules merged
   ``unapproved`` (``autonomy.unapproved_modules``) and the modules recorded complete, reads the last
   printed step, and gives the three counts CRITERIA 4 sets apart, with "no unapproved module and no
   restart". ``merged_at_end`` names the subtask that stands for each module, its last successor, where
   R-GEN-06's named the planned one. The merges a restart superseded are listed by subtask, also where
   the re-issued one merged again (R-GEN-06's listed a module only if its last successor had not merged).
2. M3 counts every (outcome, blocking) pair of the gate's lines, per gate call and per integration call.
   A refusal is still a call with at least one blocking ``fail`` line, and only that. The scripts of
   R-GEN-04 and R-GEN-06 read ``fail`` lines alone and called a ``fail`` that does not block a warning. The
   gate writes its warnings as outcome ``warn``, which they never read, nor ``unchecked``. M3 also gives the
   attempts refused by another check, by the check that refused, and of the write-scope refusals those
   that name a find record or the schematic tool's own files.
3. M5 adds the ``blocked`` verdicts refused for their form and the reviews whose ladder was spent.
4. M9 counts rules, not decisions: ``autonomy.rule_counts`` (the harness's own), then every
   ``rule_applied`` event one by one. The queue's decisions are counted beside it by verb, with the name
   each was resolved under.
5. M10 adds what each restart's re-plan call ended on, and the refused restarts.
6. M12 reads the ``autopilot`` lines of the launch record, where R-GEN-06's had ``run`` and ``resume``. A
   clock that goes back by more than 5 minutes is a new day (R-GEN-06's script: 1 hour), since one of these
   records holds two lines 23 h 6 min apart.
7. M13 prints, for each rejected subtask, the record's own ``by`` beside the name its queue item was
   resolved under, the driver's last printed step and its exit code.
8. M14 (find records) and M15 (review input) are new.
9. ``disputes`` is new: per attempt of a module that disputed a sizing value, the value stated, the value
   the graph held and how it was ruled. With the archive it adds the shell calls on the disputes folder
   that were refused, and by what.
10. The archive of the run is read as a stream for what no reader holds (``--archive``): the queue file,
    each review's packet record, and the session streams. A second mode (``account``) reads the three
    archives for the account's use, as the sessions' own limit notices gave it.

Run with the harness at the registered commit on the import path, so the run's events are read by the
harness's own event reader (``physgate.orchestrator.events.read_events``):

    PYTHONPATH=<checkout at 632fced0>/src python count_measures.py run \
        --events RUN/events.jsonl --logs LOGS --entry N --brief PT --archive RUN.tar.zst > counts.json
    PYTHONPATH=<checkout at 632fced0>/src python count_measures.py account \
        --archives PT=RUN1.tar.zst PL=RUN2.tar.zst PB=RUN3.tar.zst > account_use.json

``LOGS`` holds the readers the launch kit wrote at the run's end: ``ledger.txt`` (``physgate ledger``),
``queue_list.json`` (``physgate queue list``), ``trace.json`` (``physgate trace``), ``cost.json`` (``physgate
cost``), ``assumptions.jsonl`` (``physgate assumptions``), ``autopilot-1.last.json`` and ``autopilot-1.err``
(the driver's last result and why it stopped) and ``launch.log`` (the launch record, read only for the
times the driving process started and ended). Counts, ids, values and times only are printed: no path of a
machine, no user, no session text.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tarfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import IO, Any

from physgate.orchestrator import autonomy
from physgate.orchestrator.events import read_events

TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _ledger(path: Path) -> dict[str, dict[str, Any]]:
    """The last line the ledger reader printed for each subtask."""
    last: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("{"):
            row = json.loads(line)
            last[row["id"]] = row
    return last


def _driver_windows(launch_log: Path, first: datetime) -> list[tuple[datetime, datetime]]:
    """When the driving process (``autopilot``) was alive, from the launch record's own lines.

    A line starts ``HH:MM:SSZ``; the day is carried from the run's first event and moves on when the clock
    goes back. A window opens at ``== autopilot (n)`` and closes at the next ``autopilot exit`` line, or,
    where none was written (a process stopped from outside), at the last line before the next header.
    """
    day = first.date()
    prev: datetime | None = None
    windows: list[tuple[datetime, datetime]] = []
    open_at: datetime | None = None
    last_line_at: datetime | None = None
    stamp = re.compile(r"^(\d\d):(\d\d):(\d\d)Z (.*)$")
    for raw in launch_log.read_text(encoding="utf-8", errors="replace").splitlines():
        m = stamp.match(raw)
        if not m:
            continue
        at = datetime(
            day.year, day.month, day.day, int(m[1]), int(m[2]), int(m[3]), tzinfo=timezone.utc
        )
        if prev is not None and at < prev - timedelta(minutes=5):
            day = day + timedelta(days=1)
            at = at + timedelta(days=1)
        prev = at
        text = m[4]
        if re.match(r"== autopilot \(\d+\)", text):
            if open_at is not None and last_line_at is not None:
                windows.append((open_at, last_line_at))
            open_at = at
        elif re.match(r"autopilot exit", text) and open_at is not None:
            windows.append((open_at, at))
            open_at = None
        last_line_at = at
    if open_at is not None and last_line_at is not None:
        windows.append((open_at, last_line_at))
    return windows


def _alive_seconds(windows: list[tuple[datetime, datetime]], lo: datetime, hi: datetime) -> float:
    spans = sorted((max(a, lo), min(b, hi)) for a, b in windows if b > lo and a < hi)
    total = 0.0
    cur_a: datetime | None = None
    cur_b: datetime | None = None
    for a, b in spans:
        if cur_b is None or a > cur_b:
            if cur_a is not None and cur_b is not None:
                total += (cur_b - cur_a).total_seconds()
            cur_a, cur_b = a, b
        elif b > cur_b:
            cur_b = b
    if cur_a is not None and cur_b is not None:
        total += (cur_b - cur_a).total_seconds()
    return total


def _sum_tokens(rows: list[dict[str, Any]]) -> dict[str, int]:
    out = dict.fromkeys(TOKEN_FIELDS, 0)
    for row in rows:
        for k in TOKEN_FIELDS:
            out[k] += int(row.get(k) or 0)
    return out


_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
#: A session's own stream, and the binary's transcript of it, which alone gives each call a time.
_STREAM = re.compile(
    rf".*/(?:sessions/(?P<role>{_UUID})|review/[^/]+/(?P<review>{_UUID})/session|(?P<plan>decomposition))"
    r"/(?P<what>stdout\.jsonl|config/projects/[^/]+/[^/]+\.jsonl)"
)
_PACKET = re.compile(rf".*/review/[^/]+/({_UUID})/packet\.json")
#: How a call the harness's hook refused is answered, and the words it refuses the disputes folder with.
#: Both are asked for: a call that only prints a file quoting the words was not refused.
_HOOK_ERROR = "PreToolUse:Bash hook error"
_HOOK_REFUSED = "command that names the disputes directory is refused"
_READ_ONLY = "rm: cannot remove"
_DISPUTES = ".physgate/disputes"


def _members(archive: Path) -> Iterator[tuple[str, IO[bytes]]]:
    """Each member of the archive this script reads, by name, as the stream passes it. No other is read."""
    with subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE) as unpacked:
        with tarfile.open(fileobj=unpacked.stdout, mode="r|") as tar:
            for member in tar:
                name = member.name
                if member.isfile() and (
                    _STREAM.fullmatch(name)
                    or _PACKET.fullmatch(name)
                    or re.fullmatch(r"[^/]+/l1/[^/]+/queue\.jsonl", name)
                ):
                    found = tar.extractfile(member)
                    assert found is not None
                    yield name, found
    if unpacked.returncode:
        raise SystemExit(f"the archive did not unpack: exit {unpacked.returncode}")


def _rows(stream: IO[bytes]) -> Iterator[dict[str, Any]]:
    for line in stream:
        if b'"stream_event"' in line[:80]:
            continue  # a partial message: the whole one follows on its own line
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            yield row


def _from_archive(archive: Path) -> dict[str, Any]:
    """The queue items' sources, each review's reading size, and the shell calls on the disputes folder."""
    sources: dict[str, str] = {}
    packets: dict[str, dict[str, int]] = {}
    calls: dict[str, tuple[str, str]] = {}
    answers: dict[str, str] = {}
    for name, stream in _members(archive):
        if name.endswith("/queue.jsonl"):
            for row in _rows(stream):
                if row.get("kind") == "item":
                    sources[row["item_id"]] = str(row.get("source"))
        elif packet := _PACKET.fullmatch(name):
            packets[packet[1]] = json.load(stream).get("reading_size") or {}
        elif (at := _STREAM.fullmatch(name)) and at["role"] and at["what"] == "stdout.jsonl":
            for row in _rows(stream):
                content = (row.get("message") or {}).get("content")
                for part in content if isinstance(content, list) else []:
                    if part.get("type") == "tool_use" and part.get("name") == "Bash":
                        command = str(part["input"].get("command"))
                        if _DISPUTES in command:
                            calls[part["id"]] = (at["role"], command)
                    elif part.get("type") == "tool_result":
                        answers[part["tool_use_id"]] = str(part.get("content"))
    deletes = {
        i for i, (_, c) in calls.items() if re.search(r"\brm\b[^;&|\n]*\.physgate/disputes", c)
    }
    hook = {
        i
        for i in calls
        if answers.get(i, "").startswith(_HOOK_ERROR) and _HOOK_REFUSED in answers[i]
    }
    read_only = {i for i in deletes - hook if _READ_ONLY in answers.get(i, "")}
    return {
        "sources": sources,
        "packets": packets,
        "shell": {
            "shell_calls_naming_the_disputes_folder": len(calls),
            "refused_by_the_hook": len(hook),
            "delete_commands": len(deletes),
            "delete_commands_refused_by_the_hook": len(deletes & hook),
            "delete_commands_past_the_hook_that_failed_read_only": len(read_only),
            "delete_commands_with_another_answer": len(deletes - hook - read_only),
            "sessions_with_a_delete_command": len({calls[i][0] for i in deletes}),
        },
    }


def _disputes(
    ev: list[dict[str, Any]], module_of: dict[str, str], shell: dict[str, int]
) -> dict[str, Any]:
    """Per attempt of each module that disputed a sizing value: what it stated, against what was held."""
    disputing = {module_of[e["subtask_id"]] for e in ev if e["kind"] == "dispute_recorded"}
    if not disputing:
        return {"modules": [], "dispute_lines": 0}
    rows: dict[tuple[str, int], dict[str, Any]] = {}
    for e in ev:
        if e["kind"] == "session_ended" and module_of.get(e["subtask_id"]) in disputing:
            rows[(e["subtask_id"], e["attempt"])] = {
                "subtask": e["subtask_id"],
                "attempt": e["attempt"],
                "disputes": [],
                "refused_by": None,
            }
    held = {}
    for e in ev:
        if e["kind"] == "arbitration_decided":
            c = e["conflict"]
            held[(e["subtask_id"], e["attempt"], c["node_id"], c["quantity"])] = (
                e["held"]["position"]["value"],
                e["level"],
            )
    for e in ev:
        key = (e.get("subtask_id"), e.get("attempt"))
        if e["kind"] == "dispute_recorded":
            at = e["position"]
            value, level = held[(*key, at["node_id"], at["name"])]
            rows[key]["disputes"].append(
                {
                    "quantity": f"{at['node_id']}:{at['name']}",
                    "stated": at["value"],
                    "held": value,
                    "unit": at["unit"],
                    "ruled": level,
                }
            )
        elif e["kind"] == "attempt_rejected" and key in rows:
            rows[key]["refused_by"] = e["finding"]["source"]
    attempts = list(rows.values())
    with_one = [r for r in attempts if r["disputes"]]
    lines = [d for r in attempts for d in r["disputes"]]
    same = [r for r in with_one if all(d["stated"] == d["held"] for d in r["disputes"])]
    return {
        "modules": sorted(disputing),
        "rounds": len({r["subtask"] for r in attempts}),
        "attempts": len(attempts),
        "attempts_with_a_dispute": len(with_one),
        "attempts_whose_every_dispute_states_the_value_the_graph_held": len(same),
        "attempts_without_a_dispute": [
            [r["subtask"], r["attempt"], r["refused_by"]] for r in attempts if not r["disputes"]
        ],
        "reviews_of_these_modules": sum(
            1
            for e in ev
            if e["kind"] in ("review_ran", "review_unavailable")
            and module_of.get(e["subtask_id"]) in disputing
        ),
        "gate_calls_of_these_modules": sum(
            1 for e in ev if e["kind"] == "gate_ran" and module_of.get(e["subtask_id"]) in disputing
        ),
        "dispute_lines": len(lines),
        "dispute_lines_by_quantity": dict(Counter(d["quantity"] for d in lines)),
        "dispute_lines_by_ruling": dict(Counter(d["ruled"] for d in lines)),
        "other_values_stated": {
            q: sorted(
                {d["stated"] for d in lines if d["quantity"] == q and d["stated"] != d["held"]}
            )
            for q in sorted({d["quantity"] for d in lines})
        },
        "values_held": {
            q: sorted({d["held"] for d in lines if d["quantity"] == q})
            for q in sorted({d["quantity"] for d in lines})
        },
        "shell_calls": shell,
        "per_attempt": attempts,
    }


def _finds(ev: list[dict[str, Any]]) -> dict[str, Any]:
    """M14: the parts, how each was had, and every reading of the find records."""
    parts = [
        {"part": c["node"], "choice": c["choice"]}
        for e in ev
        if e["kind"] == "parts_released"
        for c in e["components"]
    ]
    readings = []
    ever_read: set[str] = set()
    for e in ev:
        if e["kind"] != "finds_rechecked":
            continue
        ever_read |= {f["node"] for f in e["finds"] if f["status"] not in ("gone", "missing")}
        readings.append(
            {
                "ts": e["ts"],
                "parts": len(e["finds"]),
                "surfaced": len(e["surfaced"]),
                "by_status": dict(Counter(f["status"] for f in e["finds"])),
                "naming_a_candidate_that_cannot_be_had": sum(
                    1 for f in e["finds"] if f["unavailable"]
                ),
                "changed_or_unreadable": [
                    f["node"] for f in e["finds"] if f["status"] in ("changed", "unreadable")
                ],
            }
        )
    last = next((e for e in reversed(ev) if e["kind"] == "finds_rechecked"), None)
    return {
        "parts_by_choice": dict(Counter(p["choice"] for p in parts)),
        "parts": parts,
        "readings": readings,
        "readings_that_surfaced_a_part": sum(1 for r in readings if r["surfaced"]),
        "parts_to_find_with_no_record_at_any_reading": sorted(
            p["part"] for p in parts if p["choice"] != "have" and p["part"] not in ever_read
        ),
        "last_reading": [
            {
                "part": f["node"],
                "status": f["status"],
                "candidates": sorted(f["facts"]),
                "cannot_be_had": f["unavailable"],
            }
            for f in (last or {"finds": []})["finds"]
        ],
    }


def _review_input(
    ev: list[dict[str, Any]], trace: dict[str, Any], packets: dict[str, dict[str, int]]
) -> dict[str, Any]:
    """M15: each review's required reading in bytes, by kind, and how the review ended."""
    rows = []
    for e in ev:
        if e["kind"] not in ("review_ran", "review_unavailable"):
            continue
        result = e.get("result") or {}
        size = result.get("reading_size") or e.get("reading_size") or {}
        sid = str(result.get("session_id") or e.get("session_id"))
        rows.append(
            {
                "subtask": e["subtask_id"],
                "attempt": e["attempt"],
                "ended": result.get("verdict") or f"no verdict: {e.get('cause')}",
                **{
                    k: size.get(k)
                    for k in (
                        "transcript",
                        "earlier",
                        "diff",
                        "knowledge",
                        "rest",
                        "total",
                        "sessions",
                    )
                },
                "peak_context_tokens": result.get("peak_context_tokens"),
                "equals_trace_reader": trace["review_reading"].get(sid) == size,
                "equals_packet_record": packets.get(sid) == size,
            }
        )
    return {
        "unit": "bytes",
        "reviews": len(rows),
        "equal_to_the_trace_reader": sum(r["equals_trace_reader"] for r in rows),
        "equal_to_the_packet_record": sum(r["equals_packet_record"] for r in rows),
        "rows": rows,
    }


def _checks(call: dict[str, Any]) -> list[dict[str, Any]]:
    return (call.get("result") or {}).get("checks") or []


def _outcomes(calls: list[dict[str, Any]]) -> dict[str, int]:
    """The gate's lines in ``calls`` by outcome and by whether the check blocks."""
    lines = Counter(
        f"{c['outcome']}, {'blocking' if c['blocking'] else 'not blocking'}"
        for e in calls
        for c in _checks(e)
    )
    return dict(sorted(lines.items()))


def _warn_lines(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The gate's ``warn`` lines, alike ones counted once with their number."""
    found = Counter(
        (c["name"], c["node"], c["expected"], c["value"]["value"], c["value"]["unit"])
        for e in calls
        for c in _checks(e)
        if c["outcome"] == "warn"
    )
    return [
        {"check": n, "node": at, "rule_not_held": rule, "by": by, "unit": unit, "lines": lines}
        for (n, at, rule, by, unit), lines in found.items()
    ]


def count(events_path: Path, logs: Path, entry: int, brief: str, archive: Path) -> dict[str, Any]:
    typed = read_events(events_path)
    ev = [e.model_dump(mode="json") for e in typed]
    kept = _from_archive(archive)
    first, last = _ts(ev[0]["ts"]), _ts(ev[-1]["ts"])

    # Which launch counts (CRITERIA 5): a role session after `decomposed`.
    decomposed_seq = next(e["seq"] for e in ev if e["kind"] == "decomposed")
    first_role_session = next(
        (e for e in ev if e["kind"] == "session_spawned" and e["seq"] > decomposed_seq), None
    )

    planned = {e["subtask_id"]: e["assigned_role"] for e in ev if e["kind"] == "subtask_planned"}
    successor_of: dict[str, str] = {}
    restarts = []
    for e in ev:
        if e["kind"] == "subtask_restarted":
            successor_of[e["subtask_id"]] = e["successor"]
            restarts.append(
                {
                    "module": e["subtask_id"],
                    "successor": e["successor"],
                    "number": e["number"],
                    "ts": e["ts"],
                    "reissued": [x["successor"] for x in e.get("superseded") or []],
                }
            )
            for x in e.get("superseded") or []:
                successor_of[x["subtask_id"]] = x["successor"]
    replanned = [e for e in ev if e["kind"] == "restart_replanned"]

    def module_of(sid: str) -> str:
        for root in planned:
            cur = root
            while True:
                if cur == sid:
                    return root
                if cur not in successor_of:
                    break
                cur = successor_of[cur]
        return sid

    role_of: dict[str, str] = {}
    for e in ev:
        if e["kind"] == "subtask_planned":
            role_of[e["subtask_id"]] = e["assigned_role"]
    for old, new in successor_of.items():
        role_of[new] = role_of.get(old, "")

    merges = [
        {"subtask": e["subtask_id"], "attempt": e["attempt"], "ts": e["ts"]}
        for e in ev
        if e["kind"] == "merged"
    ]
    merged = {str(m["subtask"]) for m in merges}
    merged_modules = {module_of(s) for s in merged}

    def last_of(root: str) -> str:
        cur = root
        while cur in successor_of:
            cur = successor_of[cur]
        return cur

    merged_at_end = {m for m in planned if last_of(m) in merged}
    by_role: dict[str, dict[str, int]] = defaultdict(lambda: {"planned": 0, "merged": 0})
    for sid, role in planned.items():
        by_role[role]["planned"] += 1
        by_role[role]["merged"] += int(last_of(sid) in merged)
    roles_merged = sorted(r for r, v in by_role.items() if v["merged"] == v["planned"])

    # M1: complete, by CRITERIA 4's three conditions.
    last_result = json.loads((logs / "autopilot-1.last.json").read_text(encoding="utf-8"))
    stopped = json.loads((logs / "autopilot-1.err").read_text(encoding="utf-8").splitlines()[-1])
    step = last_result["step"]
    unapproved = list(autonomy.unapproved_modules(typed))
    completed = [e["subtask_id"] for e in ev if e["kind"] == "module_completed"]
    closing = {s for s in planned if s.startswith("sizing-closing")}
    domain = [s for s, r in planned.items() if r != "integration" and s not in closing]
    complete = (
        len(merged_at_end) == len(planned)
        and set(domain) <= {module_of(s) for s in completed}
        and step == "done"
    )
    rules = autonomy.rule_counts(typed)
    sign_offs = rules.get("sign_off_auto", 0)

    # M2: attempts, from the ledger reader (attempt_count), per subtask and per module.
    ledger = _ledger(logs / "ledger.txt")
    attempts_sub = {sid: int(row.get("attempt_count") or 0) for sid, row in ledger.items()}
    attempts_mod: dict[str, dict[str, int]] = defaultdict(dict)
    for sid, n in attempts_sub.items():
        attempts_mod[module_of(sid)][sid] = n

    # M3: gate refusals (a gate call on an attempt with at least one blocking `fail` line), by check;
    # warnings (a `fail` line that does not block) apart; the integration call apart.
    refusals = Counter()
    refusal_calls = []
    warnings = Counter()
    gate_calls = 0
    integration_fail_lines = 0
    for e in ev:
        if e["kind"] == "gate_ran":
            gate_calls += 1
            checks = (e.get("result") or {}).get("checks") or []
            blocking = [c for c in checks if c.get("outcome") == "fail" and c.get("blocking")]
            for c in checks:
                if c.get("outcome") == "fail" and not c.get("blocking"):
                    warnings[c.get("name")] += 1
            if blocking:
                refusal_calls.append(
                    {
                        "subtask": e["subtask_id"],
                        "attempt": e["attempt"],
                        "checks": sorted({(c.get("name"), c.get("node")) for c in blocking}),
                    }
                )
                for name in {c.get("name") for c in blocking}:
                    refusals[name] += 1
        elif e["kind"] == "integration_gate_ran":
            checks = (e.get("result") or {}).get("checks") or []
            integration_fail_lines += sum(1 for c in checks if c.get("outcome") == "fail")
    scope = [
        str(e["finding"]["text"])
        for e in ev
        if e["kind"] == "attempt_rejected" and e["finding"]["source"] == "write_scope"
    ]
    calls_of = {
        kind: [e for e in ev if e["kind"] == kind] for kind in ("gate_ran", "integration_gate_ran")
    }
    warned = [e for e in calls_of["gate_ran"] if any(c["outcome"] == "warn" for c in _checks(e))]
    integration_ran = sum(1 for e in ev if e["kind"] == "integration_gate_ran")
    integration_skipped = [e.get("reason") for e in ev if e["kind"] == "integration_gate_skipped"]

    # M4, the part the events can give: a refused (check, node) that no later gate call of the same module blocks.
    later_blocks: dict[str, list[tuple[int, set[tuple[str, Any]]]]] = defaultdict(list)
    for r in refusal_calls:
        later_blocks[module_of(r["subtask"])].append(
            (r["attempt"], {tuple(x) for x in r["checks"]})
        )
    not_blocking_again = 0
    for r in refusal_calls:
        mod = module_of(r["subtask"])
        later_gate_calls = [
            e
            for e in ev
            if e["kind"] == "gate_ran"
            and module_of(e["subtask_id"]) == mod
            and (e["subtask_id"] != r["subtask"] or e["attempt"] > r["attempt"])
            and _ts(e["ts"])
            > _ts(
                next(
                    x["ts"]
                    for x in ev
                    if x["kind"] == "gate_ran"
                    and x["subtask_id"] == r["subtask"]
                    and x["attempt"] == r["attempt"]
                )
            )
        ]
        again = False
        for e in later_gate_calls:
            for c in (e.get("result") or {}).get("checks") or []:
                if (
                    c.get("outcome") == "fail"
                    and c.get("blocking")
                    and (c.get("name"), c.get("node")) in {tuple(x) for x in r["checks"]}
                ):
                    again = True
        if later_gate_calls and not again:
            not_blocking_again += 1

    # M5: the paired reviews, per role; the plan's review apart.
    reviews: dict[str, Counter[str]] = defaultdict(Counter)
    for e in ev:
        if e["kind"] == "review_ran":
            reviews[role_of.get(e["subtask_id"], "?")][
                (e.get("result") or {}).get("verdict") or "none"
            ] += 1
        elif e["kind"] == "review_unavailable":
            reviews[role_of.get(e["subtask_id"], "?")]["unavailable: " + str(e.get("cause"))] += 1
    plan_review = [
        (e.get("result") or {}).get("verdict") for e in ev if e["kind"] == "design_review_ran"
    ]

    # M6: assumptions, once per module, node and quantity; judged by the last review that judged it.
    stated: dict[tuple[str, str, str], None] = {}
    for e in ev:
        if e["kind"] == "assumption_stated":
            a = e["assumption"]
            stated[(module_of(e["subtask_id"]), a["node_id"], a["quantity"])] = None
    judged: dict[tuple[str, str], str] = {}
    for e in ev:
        if e["kind"] == "review_ran":
            for j in (e.get("result") or {}).get("assumptions") or []:
                name = str(j.get("assumption", ""))
                if ":" in name:
                    node, qty = name.rsplit(":", 1)
                    judged[(module_of(e["subtask_id"]), node + ":" + qty)] = str(j.get("result"))
    m6 = Counter()
    for mod, node, qty in stated:
        m6[judged.get((mod, node + ":" + qty), "not judged")] += 1

    # M7: the assumed values standing in the merged design, by how they got there (the assumptions reader).
    standing = []
    apath = logs / "assumptions.jsonl"
    for line in apath.read_text(encoding="utf-8").splitlines() if apath.exists() else []:
        row = json.loads(line) if line.startswith("{") else {}
        if "assumption" in row:
            standing.append(
                {k: row.get(k) for k in ("assumption", "value", "unit", "basis", "how")}
            )

    # M9: decisions by the kind of the item and by verb (the queue list reader, joined by item id).
    q = json.loads((logs / "queue_list.json").read_text(encoding="utf-8"))
    source_of: dict[str, str] = kept["sources"]
    resolved_by = {str(d.get("item_id")): d.get("resolved_by") for d in q.get("decided", [])}
    by_kind = Counter()
    by_verb = Counter()
    for d in q.get("decided", []):
        by_kind[source_of.get(str(d.get("item_id")), "unknown")] += 1
        by_verb[f"{d.get('verb') or ''} {d.get('position') or ''}".strip()] += 1
    open_items = [i.get("item_id") for i in q.get("open", [])]

    # M11: tokens by class, from the trace reader; roles and planner on one model, reviewers on another.
    t = json.loads((logs / "trace.json").read_text(encoding="utf-8"))
    tokens = {
        "planner (claude-opus-5-5)": _sum_tokens([t.get("decomposition_tokens") or {}]),
        "role sessions (claude-opus-5-5)": _sum_tokens(
            [s.get("tokens") or {} for s in t.get("sessions") or []]
        ),
        "reviewers (claude-sonnet-5)": _sum_tokens(list((t.get("reviewer_tokens") or {}).values())),
    }
    cost_text = (logs / "cost.json").read_text(encoding="utf-8")
    cost, end = json.JSONDecoder().raw_decode(cost_text)
    cost_after = [json.loads(x) for x in cost_text[end:].splitlines() if x.strip().startswith("{")]

    # M12: wall time and the part with no driving process alive.
    windows = _driver_windows(logs / "launch.log", first)
    wall = (last - first).total_seconds()
    alive = _alive_seconds(windows, first, last)

    # M13: halts, with their reasons, and the run's end events.
    halts = [
        {"ts": e["ts"], "reason": e.get("reason"), "detail": str(e.get("detail"))[:60]}
        for e in ev
        if e["kind"] == "halted"
    ]
    incidents = [{"ts": e["ts"], "cause": e.get("cause")} for e in ev if e["kind"] == "incident"]
    resolved = [
        {"ts": e["ts"], "cause": e.get("cause"), "by": e.get("by")}
        for e in ev
        if e["kind"] == "incident_resolved"
    ]
    rejected = [
        {
            "ts": e["ts"],
            "subtask": e["subtask_id"],
            "attempt": e.get("attempt"),
            "by_on_the_event": e.get("by"),
            "item_resolved_by": resolved_by.get(str(e.get("item_id"))),
        }
        for e in ev
        if e["kind"] == "subtask_rejected"
    ]

    return {
        "entry": entry,
        "brief": brief,
        "run_id": ev[0]["run_id"],
        "events": len(ev),
        "first_event": ev[0]["ts"],
        "last_event": ev[-1]["ts"],
        "counts_in_k_of_n": first_role_session is not None,
        "first_role_session_after_decomposed": first_role_session["ts"]
        if first_role_session
        else None,
        "M1": {
            "planned_modules": len(planned),
            "merged_modules": len(merged_modules),
            "merged_at_end": sorted(last_of(m) for m in merged_at_end),
            "merged_then_reissued_by_a_restart": sorted(x for x in merged if x in successor_of),
            "by_role": dict(by_role),
            "roles_merged": roles_merged,
            "merges": merges,
            "reopened": [
                {"subtask": e["subtask_id"], "attempt": e["attempt"], "ts": e["ts"]}
                for e in ev
                if e["kind"] == "subtask_reopened"
            ],
            "unapproved": unapproved,
            "completion_declared": sum(1 for e in ev if e["kind"] == "completion_declared"),
            "module_completed": completed,
            "domain_modules": domain,
            "last_step": step,
            "complete": complete,
            "merged_all_not_declared_complete": len(merged_at_end) == len(planned) and not complete,
            "complete_with_sign_offs_by_rule": sign_offs if complete else None,
            "complete_with_n_unapproved_modules": len(unapproved) if complete else None,
            "complete_with_no_unapproved_module_and_no_restart": complete
            and not unapproved
            and not restarts,
        },
        "M2": {
            "attempts_per_module": {m: dict(v) for m, v in attempts_mod.items()},
            "total_attempts": sum(attempts_sub.values()),
        },
        "M3": {
            "gate_calls": gate_calls,
            "refusals": sum(refusals.values()),
            "refusals_by_check": dict(refusals),
            "refusal_calls": refusal_calls,
            "fail_lines_that_do_not_block_by_check": dict(warnings),
            "outcomes_of_the_gate_calls": _outcomes(calls_of["gate_ran"]),
            "outcomes_of_the_integration_calls": _outcomes(calls_of["integration_gate_ran"]),
            "gate_calls_with_a_warn_line": len(warned),
            "gate_calls_with_a_warn_line_by_subtask": dict(
                Counter(e["subtask_id"] for e in warned)
            ),
            "warn_lines": _warn_lines(calls_of["gate_ran"]),
            "warn_lines_of_the_integration_calls": _warn_lines(calls_of["integration_gate_ran"]),
            "outcomes_per_gate_call": [
                {"subtask": e["subtask_id"], "attempt": e["attempt"], **_outcomes([e])}
                for e in calls_of["gate_ran"]
            ],
            "integration_calls": integration_ran,
            "integration_fail_lines": integration_fail_lines,
            "integration_skipped": integration_skipped,
            "write_scope_refusals_naming_a_find_record": sum(".physgate/find/" in t for t in scope),
            "write_scope_refusals_naming_the_schematic_tools_files": sum(
                "skidl_REPL" in t for t in scope
            ),
            "attempts_refused_by_another_check": dict(
                Counter(
                    e["finding"]["source"]
                    for e in ev
                    if e["kind"] == "attempt_rejected"
                    and e["finding"]["source"] not in ("gate", "review", "arbitration")
                )
            ),
        },
        "M4_events_part": {
            "refusals_not_blocking_again_in_a_later_call_of_the_module": not_blocking_again
        },
        "M5": {
            "paired_by_role": {r: dict(c) for r, c in reviews.items()},
            "plan_review": plan_review,
            "blocked_verdicts_refused_for_their_form": rules.get("blocked_refused", 0),
            "blocked_reviews_that_stood": rules.get("blocked_rejected", 0),
            "reviews_whose_no_verdict_ladder_was_spent": rules.get("no_verdict_rejected", 0),
        },
        "M6": {"stated": len(stated), **dict(m6)},
        "M7": {
            "standing": len(standing),
            "by_how": dict(Counter(s["how"] for s in standing)),
            "values": standing,
        },
        "M9": {
            "rules_applied": rules,
            "rules_applied_total": sum(rules.values()),
            "rule_events": sum(1 for e in ev if e["kind"] == "rule_applied"),
            "restart_refused": sum(
                1 for e in ev if e["kind"] == "rule_applied" and e["rule"] == "restart_refused"
            ),
            "by_verb": dict(
                Counter(
                    f"{e.get('verb') or 'no verb'} {e.get('position') or ''}".strip()
                    for e in ev
                    if e["kind"] == "rule_applied"
                )
            ),
            "acts_of_a_person": [
                {"kind": e["kind"], "ts": e["ts"]}
                for e in ev
                if e["kind"] in ("account_resolved", "incident_resolved")
            ],
            "queue_decisions": sum(by_kind.values()),
            "queue_decisions_by_kind": dict(by_kind),
            "queue_decisions_by_verb": dict(by_verb),
            "queue_decisions_resolved_by": dict(Counter(str(x) for x in resolved_by.values())),
            "open_at_end": open_items,
            "applications": [
                {
                    k: e.get(k)
                    for k in ("ts", "rule", "subtask_id", "item_id", "verb", "position", "detail")
                }
                for e in ev
                if e["kind"] == "rule_applied"
            ],
        },
        "M10": {
            "restarts": restarts,
            "replan_calls": len(replanned),
            "replan_answers": [
                {
                    "module": e["subtask_id"],
                    "number": e.get("number"),
                    "ts": e["ts"],
                    "num_turns": e.get("num_turns"),
                    "cause": e.get("cause"),
                    "detail": e.get("detail"),
                }
                for e in replanned
            ],
            "restarted_module_merged": {
                m: m in merged_at_end
                for m in sorted({module_of(str(r["module"])) for r in restarts})
            },
        },
        "M11": {"tokens": tokens, "cost_reader": cost, "cost_reader_after": cost_after},
        "M12": {
            "wall_h": round(wall / 3600, 2),
            "no_driver_alive_h": round((wall - alive) / 3600, 2),
            "driver_windows": [[a.isoformat(), b.isoformat()] for a, b in windows],
        },
        "M13": {
            "last_printed_step": step,
            "not_complete_for": last_result.get("complete_except"),
            "driver_stopped": {
                k: stopped.get(k) for k in ("at", "autopilot_stopped", "drives", "exit")
            },
            "halts": halts,
            "incidents": incidents,
            "incidents_resolved": resolved,
            "subtasks_rejected": rejected,
        },
        "M14": _finds(ev),
        "M15": _review_input(ev, t, kept["packets"]),
        "disputes": _disputes(
            ev, {s: module_of(s) for s in {*planned, *successor_of.values()}}, kept["shell"]
        ),
    }


def account(archives: dict[str, Path]) -> dict[str, Any]:
    """The account's weekly use, as the sessions' own limit notices gave it, and the runs' tokens between.

    A notice carries no time. Its bounds are the last call before it and the first after it in its own
    session's stream, each call's time from the binary's transcript of that session. Tokens are counted
    once per message id.
    """
    notices: list[dict[str, Any]] = []
    calls: list[tuple[str, str, dict[str, int]]] = []
    for run, archive in archives.items():
        streams: dict[str, list[tuple[str, Any]]] = {}
        times: dict[str, dict[str, tuple[str, dict[str, int]]]] = defaultdict(dict)
        for name, stream in _members(archive):
            at = _STREAM.fullmatch(name)
            if at is None:
                continue
            sid = at["role"] or at["review"] or "planner"
            for row in _rows(stream):
                message = row.get("message") or {}
                if at["what"] == "stdout.jsonl":
                    if row.get("type") == "rate_limit_event":
                        streams.setdefault(sid, []).append(("notice", row["rate_limit_info"]))
                    elif row.get("type") == "assistant":
                        streams.setdefault(sid, []).append(("call", message.get("id")))
                elif row.get("type") == "assistant" and message.get("usage"):
                    usage = {k: int(message["usage"].get(k) or 0) for k in TOKEN_FIELDS}
                    times[sid][message["id"]] = (row["timestamp"], usage)
        for sid, rows in streams.items():
            stamps = [times[sid].get(x, (None,))[0] if k == "call" else None for k, x in rows]
            for i, (k, x) in enumerate(rows):
                if k == "notice":
                    notices.append(
                        {
                            "run": run,
                            "after": next((s for s in reversed(stamps[:i]) if s), None),
                            "before": next((s for s in stamps[i:] if s), None),
                            "window": x.get("rateLimitType"),
                            "used": x.get("utilization"),
                            "status": x.get("status"),
                            "extra_usage": x.get("overageStatus"),
                            "extra_usage_reason": x.get("overageDisabledReason"),
                            "on_extra_usage": x.get("isUsingOverage"),
                        }
                    )
        calls += [(ts, run, u) for by_id in times.values() for ts, u in by_id.values()]
    notices.sort(key=lambda n: str(n["before"] or n["after"]))
    calls.sort(key=lambda c: c[0])
    steps: list[dict[str, Any]] = []
    for n in notices:
        if not steps or n["used"] > steps[-1]["used"]:
            steps.append({k: n[k] for k in ("used", "run", "after", "before")})
    for this, following in zip(steps, [*steps[1:], None], strict=True):
        lo = str(this["before"] or this["after"])
        hi = str(following["before"] or following["after"]) if following else "9999"
        inside = [c for c in calls if lo <= c[0] < hi]
        this["tokens_until_the_next_step"] = {
            run: {"calls": len(mine), **_sum_tokens([c[2] for c in mine])}
            for run in archives
            if (mine := [c for c in inside if c[1] == run])
        }
    reasons: dict[str, dict[str, Any]] = {}
    for n in notices:
        first = reasons.setdefault(
            str(n["extra_usage_reason"]),
            {"notices": 0, "first_after": n["after"], "first_before": n["before"]},
        )
        first["notices"] += 1
    return {
        "notices": len(notices),
        "notices_by_run": dict(Counter(n["run"] for n in notices)),
        "windows_named": dict(Counter(str(n["window"]) for n in notices)),
        "statuses": dict(Counter(str(n["status"]) for n in notices)),
        "extra_usage_status": dict(Counter(str(n["extra_usage"]) for n in notices)),
        "on_extra_usage": dict(Counter(str(n["on_extra_usage"]) for n in notices)),
        "extra_usage_reasons": reasons,
        "tokens_in_the_transcripts": {
            run: _sum_tokens([c[2] for c in calls if c[1] == run]) for run in archives
        },
        "lowest_used": min(n["used"] for n in notices),
        "highest_used": max(n["used"] for n in notices),
        "steps": steps,
    }


def main() -> int:
    p = argparse.ArgumentParser()
    modes = p.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("run")
    run.add_argument("--events", type=Path, required=True)
    run.add_argument("--logs", type=Path, required=True)
    run.add_argument("--entry", type=int, required=True)
    run.add_argument("--brief", required=True)
    run.add_argument("--archive", type=Path, required=True)
    use = modes.add_parser("account")
    use.add_argument("--archives", nargs="+", required=True)
    a = p.parse_args()
    found = (
        count(a.events, a.logs, a.entry, a.brief, a.archive)
        if a.mode == "run"
        else account({x.split("=", 1)[0]: Path(x.split("=", 1)[1]) for x in a.archives})
    )
    print(json.dumps(found, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
