"""R-GEN-06: the counts no command prints, read from one run's records (CRITERIA 4, as R-GEN-04 4).

R-GEN-04's counting script, unchanged but for two points: it reads the cost reader's first JSON object and
keeps any further lines the reader printed after it (in one run the reader printed a warning line), and it
also gives the re-plan calls' causes (M10) and the incidents the harness resolved by its own rule (M13).

Run with the harness at the registered commit on the import path, so the run's events are read by the
harness's own event reader (``physgate.orchestrator.events.read_events``):

    PYTHONPATH=<checkout at 6ff90caf>/src python count_measures.py \
        --events RUN/events.jsonl --logs LOGS --entry N --brief PT > counts-N.json

``LOGS`` holds the readers the launch kit wrote at the run's last stop: ``ledger.txt`` (``physgate ledger``),
``queue_list.json`` (``physgate queue list``), ``trace.json`` (``physgate trace``), ``cost.json`` (``physgate
cost``), ``assumptions.jsonl`` (``physgate assumptions``) and ``launch.log`` (the launch record, read only for the
times each driving process started and ended). Counts, ids and times only are printed: no path, no user, no
session text.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from physgate.orchestrator.events import read_events

TOKEN_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
)


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _events(path: Path) -> list[dict[str, Any]]:
    return [e.model_dump(mode="json") for e in read_events(path)]


def _ledger(path: Path) -> dict[str, dict[str, Any]]:
    """The last line the ledger reader printed for each subtask."""
    last: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("{"):
            row = json.loads(line)
            last[row["id"]] = row
    return last


def _driver_windows(launch_log: Path, first: datetime) -> list[tuple[datetime, datetime]]:
    """When a driving process (``run`` or ``resume``) was alive, from the launch record's own lines.

    A line starts ``HH:MM:SSZ``; the day is carried from the run's first event and moves on when the clock
    goes back. A window opens at ``== run (n)`` or ``== resume (n)`` and closes at the next ``run exit`` or
    ``resume exit`` line, or, where none was written (a process stopped from outside), at the last line before
    the next launch or resume header.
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
        if prev is not None and at < prev - timedelta(hours=1):
            day = day + timedelta(days=1)
            at = at + timedelta(days=1)
        prev = at
        text = m[4]
        if re.match(r"== (run|resume) \(\d+\)", text):
            if open_at is not None and last_line_at is not None:
                windows.append((open_at, last_line_at))
            open_at = at
        elif re.match(r"(run|resume) exit", text) and open_at is not None:
            windows.append((open_at, at))
            open_at = None
        elif text.startswith("== resume.sh") and open_at is not None and last_line_at is not None:
            windows.append((open_at, last_line_at))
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


def count(events_path: Path, logs: Path, entry: int, brief: str) -> dict[str, Any]:
    ev = _events(events_path)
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

    merged = {e["subtask_id"]: e["ts"] for e in ev if e["kind"] == "merged"}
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
    source_of: dict[str, str] = {}
    queue_file = events_path.parent / "queue.jsonl"
    for line in queue_file.read_text(encoding="utf-8").splitlines() if queue_file.exists() else []:
        row = json.loads(line) if line.startswith("{") else {}
        if row.get("kind") == "item":
            source_of[row["item_id"]] = str(row.get("source"))
    by_kind = Counter()
    by_verb = Counter()
    named = []
    for d in q.get("decided", []):
        by_kind[source_of.get(str(d.get("item_id")), "unknown")] += 1
        verb = d.get("verb") or ""
        pos = d.get("position") or ""
        by_verb[f"{verb} {pos}".strip()] += 1
        if (
            verb in ("approve", "reject")
            or "SIGNOFF" in str(d.get("item_id"))
            or source_of.get(str(d.get("item_id"))) != "parts"
        ):
            named.append(
                {
                    "item": d.get("item_id"),
                    "kind": d.get("kind"),
                    "verb": verb,
                    "position": pos,
                    "ts": d.get("ts"),
                }
            )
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
        {"ts": e["ts"], "subtask": e["subtask_id"], "attempt": e.get("attempt"), "by": e.get("by")}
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
            "merged_at_end": sorted(merged_at_end),
            "merged_then_reissued_by_a_restart": sorted(merged_modules - merged_at_end),
            "by_role": dict(by_role),
            "roles_merged": roles_merged,
            "merged_subtasks": merged,
            "completion_declared": sum(1 for e in ev if e["kind"] == "completion_declared"),
            "module_completed": sum(1 for e in ev if e["kind"] == "module_completed"),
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
            "warnings_by_check": dict(warnings),
            "integration_calls": integration_ran,
            "integration_fail_lines": integration_fail_lines,
            "integration_skipped": integration_skipped,
        },
        "M4_events_part": {
            "refusals_not_blocking_again_in_a_later_call_of_the_module": not_blocking_again
        },
        "M5": {
            "paired_by_role": {r: dict(c) for r, c in reviews.items()},
            "plan_review": plan_review,
        },
        "M6": {"stated": len(stated), **dict(m6)},
        "M7": {
            "standing": len(standing),
            "by_how": dict(Counter(s["how"] for s in standing)),
            "values": standing,
        },
        "M9": {
            "decisions": sum(by_kind.values()),
            "by_kind": dict(by_kind),
            "by_verb": dict(by_verb),
            "named": named,
            "open_at_end": open_items,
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
                }
                for e in replanned
            ],
        },
        "M11": {"tokens": tokens, "cost_reader": cost, "cost_reader_after": cost_after},
        "M12": {
            "wall_h": round(wall / 3600, 2),
            "no_driver_alive_h": round((wall - alive) / 3600, 2),
            "driver_windows": [[a.isoformat(), b.isoformat()] for a, b in windows],
        },
        "M13": {
            "halts": halts,
            "incidents": incidents,
            "incidents_resolved": resolved,
            "subtasks_rejected": rejected,
        },
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--events", type=Path, required=True)
    p.add_argument("--logs", type=Path, required=True)
    p.add_argument("--entry", type=int, required=True)
    p.add_argument("--brief", required=True)
    a = p.parse_args()
    print(json.dumps(count(a.events, a.logs, a.entry, a.brief), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
