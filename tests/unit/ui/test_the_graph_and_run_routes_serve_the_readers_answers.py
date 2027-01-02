"""The graph and run routes serve exactly what the package's own readers answer.

Over six runs the real loop made: three with a test gate, and the physics gate's three-mode
plan rebuilt with the real gate. Each route is held to the reader it calls, independently:
the trace and the gate events to the bytes the command prints; the change list, the graph at a
revision and a node's history to the store itself, opened on a copy; the tokens to the account;
the decisions to the sequence read from the raw log; the status to the loop's own replay.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ui_rig import Live, context_over, fake_ui, real_runs, serving
from ui_three_mode_rig import three_mode_runs

from physgate.evaluation.observe.sequence import decisions
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.common import render_jsonl
from physgate.orchestrator.events import (
    LEVEL5_BY,
    DecisionTaken,
    Decomposed,
    Event,
    EventLog,
    GateRan,
    Halted,
    PartsGateRan,
    PartsWriteDone,
    PartsWriteIntended,
    StageEntered,
    StatedPart,
    WriteDone,
    read_events,
)
from physgate.orchestrator.gate_events import (
    left_open,
    node_gates,
    recorded_gate_checks,
    release_checks,
)
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import load_run_config
from physgate.state.schema import validate_node
from physgate.state.store import Store

PHYSGATE = Path(sys.executable).parent / "physgate"
RUNS = ("run-on", "run-observe", "run-clean", "drive-on", "drive-observe", "drive-off")


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("world")
    runs = real_runs(base)
    three_mode_runs(base, runs)
    return {"root": runs, "ui": fake_ui(base / "checkout")}


@pytest.fixture(scope="module")
def live(world: dict[str, Path]) -> Iterator[Live]:
    with serving(context_over(world["root"], ui_root=world["ui"])) as server:
        yield server


def _get(live: Live, run: str, route: str) -> tuple[int, bytes]:
    status, _, body = live.request("GET", f"/api/runs/0/{run}/{route}")
    return status, body


def _json(live: Live, run: str, route: str) -> Any:  # noqa: ANN401 - a JSON answer of any shape
    status, body = _get(live, run, route)
    assert status == 200, (run, route, body[:300])
    return json.loads(body)


def _cli(*argv: str) -> bytes:
    done = subprocess.run([str(PHYSGATE), *argv], capture_output=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.fixture
def store(
    world: dict[str, Path], tmp_path: Path, request: pytest.FixtureRequest
) -> Iterator[Store]:
    """The run's store itself, opened on a copy so the served run is never written."""
    run: str = request.node.callspec.params["run"]
    copy = tmp_path / "store"
    shutil.copytree(world["root"] / run / "store", copy, symlinks=True)
    opened = Store(copy)
    yield opened
    opened.close()


def _node(payload: dict[str, Any]) -> object:
    return validate_node(payload).model_dump(mode="json")


# -- the run's records ---------------------------------------------------------------------


@pytest.mark.parametrize("run", RUNS)
def test_the_trace_is_the_bytes_the_command_prints(
    world: dict[str, Path], live: Live, run: str
) -> None:
    printed = _cli("trace", "--run-dir", str(world["root"] / run))
    status, served = _get(live, run, "trace")
    assert status == 200 and printed, "comparing two empty outputs proves nothing"
    assert served == printed


@pytest.mark.parametrize("run", ["drive-on", "drive-observe", "drive-off"])
def test_the_real_gate_s_events_are_the_bytes_the_command_prints(
    world: dict[str, Path], live: Live, run: str
) -> None:
    printed = _cli("gate-events", "--run-dir", str(world["root"] / run))
    status, served = _get(live, run, "gate-events")
    assert status == 200 and served == printed


@pytest.mark.parametrize("run", RUNS)
def test_the_trace_s_stages_are_the_log_s_stage_lines_in_order(
    world: dict[str, Path], live: Live, run: str
) -> None:
    steps = _json(live, run, "trace")["steps"]
    lines = [
        e for e in read_events(world["root"] / run / "events.jsonl") if isinstance(e, StageEntered)
    ]
    assert len(steps) > 5
    assert [(s["seq"], s["subtask_id"], s["attempt"], s["stage"]) for s in steps] == [
        (e.seq, e.subtask_id, e.attempt, e.stage) for e in lines
    ]


@pytest.mark.parametrize("run", RUNS)
def test_the_tokens_are_the_account_s(world: dict[str, Path], live: Live, run: str) -> None:
    account = TokenAccount.from_events(read_events(world["root"] / run / "events.jsonl"))
    served = _json(live, run, "tokens")
    assert served["by_attribution"] == {
        a: u.model_dump(mode="json") for a, u in account.by_attribution().items()
    }
    assert served["by_kind"] == {k: u.model_dump(mode="json") for k, u in account.by_kind().items()}
    assert served["total"] == account.total().model_dump(mode="json")
    assert served.get("not_in_binary_totals_billing_unknown") == {
        a: u.model_dump(mode="json") for a, u in account.abandoned().items()
    }
    assert served.get("cut_short_in_binary_totals") == {
        a: u.model_dump(mode="json") for a, u in account.cut_in_binary_totals().items()
    }
    assert (
        served["total"]["output_tokens"] > 0 and served["by_kind"]["routing"]["input_tokens"] == 0
    )


@pytest.mark.parametrize("run", RUNS)
def test_the_decisions_are_the_sequence_read_from_the_raw_log(
    world: dict[str, Path], live: Live, run: str
) -> None:
    raw = [
        json.loads(line) for line in (world["root"] / run / "events.jsonl").read_text().splitlines()
    ]
    served = _json(live, run, "decisions")["decisions"]
    assert served == decisions(raw) and served


def test_the_decisions_carry_the_repair_attempts_finding_keys(live: Live) -> None:
    rejected = [
        d for d in _json(live, "drive-on", "decisions")["decisions"] if d["step"] == "rejected"
    ]
    assert [d["attempt"] for d in rejected] == [1, 2, 3]
    assert all(d["finding_key"].startswith("gate|") for d in rejected)


@pytest.mark.parametrize("run", RUNS)
def test_the_status_is_the_loop_s_own_next_step(
    world: dict[str, Path], live: Live, run: str
) -> None:
    state = replay(read_events(world["root"] / run / "events.jsonl"))
    step = state.next_step()
    served = _json(live, run, "status")
    assert served["next_step"] == {
        "kind": step.kind,
        "subtask_id": step.subtask_id,
        "attempt": step.attempt,
        "point": step.point,
    }
    assert served["halted"] is None and step.kind == "done"
    # None of these runs plans a subtask that declares completion: no module is complete.
    completion = served.get("completion") or {}
    assert completion.get("owner") is False and served.get("owed_halt", "") is None
    assert {m["state"] for m in completion.get("modules", [])} == {"not_declared"}


@pytest.mark.parametrize("run", RUNS)
def test_the_gate_checks_are_the_reader_s(world: dict[str, Path], live: Live, run: str) -> None:
    found = recorded_gate_checks(
        world["root"] / run / "events.jsonl", world["root"] / run / "run.json"
    )
    status, body = _get(live, run, "gate-checks")
    assert status == 200
    assert [json.loads(line) for line in body.splitlines()] == [
        json.loads(c.model_dump_json()) for c in found
    ]


# -- the graph ------------------------------------------------------------------------------


@pytest.mark.parametrize("run", RUNS)
def test_the_change_list_between_any_two_revisions_is_the_store_s(
    live: Live, store: Store, run: str
) -> None:
    head = store.head_revision()
    assert head >= 1
    for since in range(0, head + 1):
        whole = store.diff(since)
        for until in range(since, head + 1):
            served = _json(live, run, f"graph/diff/{since}/{until}")
            want = [c for c in whole if c.revision <= until]
            assert [
                (c["revision"], c["node_id"], c["version"], c["op"]) for c in served["changes"]
            ] == [(c.revision, c.node_id, c.version, c.op) for c in want]
            assert sorted(served["nodes"]) == sorted({c.node_id for c in want})
            for node_id, sides in served["nodes"].items():
                for side, revision in (("before", since), ("after", until)):
                    earlier = [r for r in store.history(node_id) if r <= revision]
                    expected = (
                        None
                        if not earlier
                        else {"revision": earlier[-1], "node": _node(store.payload_at(earlier[-1]))}
                    )
                    assert sides[side] == expected, (since, until, node_id, side)


@pytest.mark.parametrize("run", RUNS)
def test_the_graph_at_any_revision_is_the_store_s(live: Live, store: Store, run: str) -> None:
    head = store.head_revision()
    ids = sorted({c.node_id for c in store.diff(0)})
    for revision in range(0, head + 1):
        served = _json(live, run, f"graph/at/{revision}")
        assert served["revision"] == revision and served["head_revision"] == head
        want = {}
        for node_id in ids:
            earlier = [r for r in store.history(node_id) if r <= revision]
            if earlier:
                want[node_id] = {
                    "revision": earlier[-1],
                    "node": _node(store.payload_at(earlier[-1])),
                }
        assert served["nodes"] == want
    at_head = _json(live, run, f"graph/at/{head}")["nodes"]
    assert at_head == _json(live, run, "graph")["nodes"]


@pytest.mark.parametrize("run", RUNS)
def test_a_node_s_history_is_the_store_s_and_names_its_writer(
    world: dict[str, Path], live: Live, store: Store, run: str
) -> None:
    events = read_events(world["root"] / run / "events.jsonl")
    (decomposed,) = [e for e in events if isinstance(e, Decomposed)]
    baseline = decomposed.head_revision
    wrote = {
        e.revision: {"subtask_id": e.subtask_id, "attempt": e.attempt}
        for e in events
        if isinstance(e, WriteDone)
    }
    for node_id in sorted({c.node_id for c in store.diff(0)}):
        served = _json(live, run, f"graph/history/{node_id}")
        assert served["baseline"] == baseline
        assert [h["revision"] for h in served["history"]] == store.history(node_id)
        for entry in served["history"]:
            assert entry["node"] == _node(store.payload_at(entry["revision"]))
            want = "decomposition" if entry["revision"] <= baseline else wrote[entry["revision"]]
            assert entry["written_by"] == want


@pytest.mark.parametrize("run", RUNS)
def test_the_graph_names_the_call_that_judged_each_node_at_every_revision(
    world: dict[str, Path], live: Live, run: str
) -> None:
    events = read_events(world["root"] / run / "events.jsonl")
    head = _json(live, run, "graph")["head_revision"]
    for revision in range(0, head + 1):
        served = _json(live, run, f"graph/at/{revision}")
        design = {node_id: entry["revision"] for node_id, entry in served["nodes"].items()}
        assert served["judged"] == {
            node_id: gate.model_dump(mode="json")
            for node_id, gate in node_gates(events, design, revision).items()
        }
    assert _json(live, run, "graph")["judged"] == served["judged"]


def test_the_real_gate_s_failures_on_the_merged_design_stay_on_their_parts(live: Live) -> None:
    """Under observe the failing attempt is merged: a part no record names is left as it was."""
    judged = _json(live, "drive-observe", "graph")["judged"]
    checks = [
        json.loads(line)["event"]
        for line in _get(live, "drive-observe", "gate-checks")[1].splitlines()
    ]
    failed = {c["node"] for c in checks if c["outcome"] == "fail"}
    assert failed == {"electrical.drive", "electrical.driver"}
    assert failed <= set(judged) and all(gate["named"] for gate in judged.values())
    for node_id in failed:
        shown = [c for c in checks if c["node"] == node_id and c["seq"] == judged[node_id]["seq"]]
        assert "fail" in {c["outcome"] for c in shown}
    assert _json(live, "drive-off", "graph")["judged"] == {}, "no gate ran"


@pytest.fixture
def stated(world: dict[str, Path], tmp_path: Path) -> Path:
    """A run whose graph a person's stated parts wrote, its log ending with the release's check."""
    root = tmp_path / "runs"
    shutil.copytree(world["root"] / "drive-observe", root / "drive-observe", symlinks=True)
    path = root / "drive-observe" / "events.jsonl"
    recorded = read_events(path)
    opening = recorded[0]
    # What the real gate said of this design, with a failure on the drive among it.
    failed = next(
        e.result
        for e in recorded
        if isinstance(e, GateRan) and "electrical.drive" in {r.node for r in e.result.checks}
    )
    with_store = Store(root / "drive-observe" / "store")
    revisions = {c.node_id: with_store.history(c.node_id)[-1] for c in with_store.diff(0)}
    with_store.close()
    env: dict[str, Any] = {
        "ts": opening.ts,
        "run_id": opening.run_id,
        "gate_mode": opening.gate_mode,
    }
    lines: list[Event] = [opening]
    for node_id, revision in sorted(revisions.items(), key=lambda one: one[1]):
        lines.append(PartsWriteDone(**env, seq=len(lines), node_id=node_id, revision=revision))
    lines.append(PartsGateRan(**env, seq=len(lines), base_revision=0, result=failed))
    path.write_text(render_jsonl(lines))
    return root


def test_the_graph_serves_the_release_s_check_and_no_other_route_lists_it(
    world: dict[str, Path], stated: Path
) -> None:
    run_dir = stated / "drive-observe"
    log = read_events(run_dir / "events.jsonl")
    want = release_checks(log, load_run_config(run_dir / "run.json").sha256())
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        head = _json(server, "drive-observe", "graph")
        assert _json(server, "drive-observe", f"graph/at/{head['head_revision']}") == {
            **head,
            "revision": head["head_revision"],
        }
        for route in ("gate-events", "gate-checks"):
            assert _get(server, "drive-observe", route) == (200, b"")
    assert head["release_checks"] == [check.model_dump(mode="json") for check in want]
    assert "electrical.drive" in {c.event.node for c in want if c.event.outcome == "fail"}
    assert head["judged"]["electrical.drive"] == {"seq": log[-1].seq, "named": True}
    assert _cli("gate-events", "--run-dir", str(run_dir)) == b""


def test_the_release_s_check_has_a_route_of_its_own_and_an_empty_answer_without_one(
    world: dict[str, Path], stated: Path, live: Live
) -> None:
    run_dir = stated / "drive-observe"
    want = release_checks(
        read_events(run_dir / "events.jsonl"), load_run_config(run_dir / "run.json").sha256()
    )
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        status, body = _get(server, "drive-observe", "release-checks")
    assert status == 200 and body.decode() == render_jsonl(want)
    assert {c.event.subtask_id for c in want} == {"parts"}
    for run in RUNS:
        assert _get(live, run, "release-checks") == (200, b"")


def test_the_graph_names_the_parts_the_release_s_check_left_open(
    world: dict[str, Path], stated: Path, live: Live
) -> None:
    log = read_events(stated / "drive-observe" / "events.jsonl")
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        served = _json(server, "drive-observe", "graph")
        head = served["head_revision"]
        design = {node_id: entry["revision"] for node_id, entry in served["nodes"].items()}
        want = list(left_open(log, design, head))
        assert served["left_open"] == want
        assert _json(server, "drive-observe", f"graph/at/{head}")["left_open"] == want
    assert want and set(want) | set(served["judged"]) == set(design)
    assert not set(want) & set(served["judged"])
    for run in RUNS:
        assert _json(live, run, "graph")["left_open"] == []


def _decided(path: Path, by: str) -> list[Event]:
    """The log at ``path`` with each parts write behind its decision, taken by ``by``, and intent.

    The values a decision stated are not read here, so each states none.
    """
    lines: list[Event] = []
    for event in read_events(path):
        if isinstance(event, PartsWriteDone):
            env: dict[str, Any] = {
                "ts": event.ts,
                "run_id": event.run_id,
                "gate_mode": event.gate_mode,
                "seq": 0,
            }
            item_id = f"run-1-parts-{event.revision}"
            lines += [
                DecisionTaken(
                    **env,
                    subtask_id=None,
                    item_id=item_id,
                    verb="choose",
                    position="have",
                    note=None,
                    resolved_by=by,
                    decided_ts=event.ts,
                    decision_offset=0,
                    shown_sha256=None,
                    attempt=None,
                    attempt_commit=None,
                    effect="declare",
                    acts=True,
                    why_not=None,
                    parts_sha256="b" * 64,
                ),
                PartsWriteIntended(
                    **env,
                    node_id=event.node_id,
                    item_id=item_id,
                    parts=StatedPart(declared={}, texts=()),
                    actor_role="electrical",
                    payload_sha256="a" * 64,
                    expected_revision=event.revision,
                ),
            ]
        lines.append(event)
    numbered = [e.model_copy(update={"seq": seq}) for seq, e in enumerate(lines)]
    path.write_text(render_jsonl(numbered))
    return numbered


@pytest.mark.parametrize(("by", "writer"), [("kari", "person"), (LEVEL5_BY, "rule")])
def test_a_node_s_history_says_who_stated_the_values_its_log_line_names(
    world: dict[str, Path], stated: Path, by: str, writer: str
) -> None:
    log = _decided(stated / "drive-observe" / "events.jsonl", by)
    wrote = {e.node_id: e.revision for e in log if isinstance(e, PartsWriteDone)}
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        for node_id, revision in wrote.items():
            served = _json(server, "drive-observe", f"graph/history/{node_id}")["history"]
            assert {h["revision"]: h["written_by"] for h in served}[revision] == writer
            # A revision no line of this log names is nobody's that is known.
            assert {h["written_by"] for h in served if h["revision"] != revision} <= {None}


@pytest.mark.parametrize("line", ["of another node", "that took the values off"])
def test_a_node_s_history_names_nobody_for_a_line(
    world: dict[str, Path], stated: Path, line: str
) -> None:
    path = stated / "drive-observe" / "events.jsonl"
    log = _decided(path, "kari")
    at = next(i for i, e in enumerate(log) if isinstance(e, PartsWriteDone))
    wrote = log[at]
    assert isinstance(wrote, PartsWriteDone)
    if line == "of another node":
        log[at] = wrote.model_copy(update={"node_id": "electrical.other"})
    else:
        log[at - 1] = log[at - 1].model_copy(update={"parts": None})
    path.write_text(render_jsonl(log))
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        served = _json(server, "drive-observe", f"graph/history/{wrote.node_id}")["history"]
    assert {h["revision"]: h["written_by"] for h in served}[wrote.revision] is None


def test_the_graph_is_served_without_the_release_s_check_where_the_configuration_is_gone(
    world: dict[str, Path], stated: Path
) -> None:
    (stated / "drive-observe" / "run.json").write_text("{}")
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        served = _json(server, "drive-observe", "graph")
    assert served["nodes"] and served["release_checks"] == []


@pytest.mark.parametrize("how", ["a second name", "a link out of the roots"])
def test_the_graph_is_served_without_the_release_s_check_where_its_configuration_is_refused(
    world: dict[str, Path], stated: Path, tmp_path: Path, how: str
) -> None:
    config = stated / "drive-observe" / "run.json"
    outside = tmp_path / "elsewhere.json"
    if how == "a second name":
        os.link(config, outside)
    else:
        config.rename(outside)
        config.symlink_to(outside)
    with serving(context_over(stated, ui_root=world["ui"])) as server:
        assert _get(server, "drive-observe", "config")[0] == 403
        served = _json(server, "drive-observe", "graph")
    assert served["nodes"] and served["release_checks"] == []


@pytest.mark.parametrize("run", RUNS)
def test_a_run_with_no_release_check_lists_none_beside_its_graph(live: Live, run: str) -> None:
    assert _json(live, run, "graph")["release_checks"] == []


@pytest.mark.parametrize("log", ["torn", "missing"])
def test_the_graph_is_served_and_names_no_call_where_the_log_cannot_be_read(
    world: dict[str, Path], tmp_path: Path, log: str
) -> None:
    root = tmp_path / "runs"
    shutil.copytree(world["root"] / "drive-observe", root / "drive-observe", symlinks=True)
    path = root / "drive-observe" / "events.jsonl"
    if log == "torn":
        path.write_text("{}\n" + path.read_text())
    else:
        path.unlink()
    with serving(context_over(root, ui_root=world["ui"])) as server:
        served = _json(server, "drive-observe", "graph")
    assert served["nodes"] and served["judged"] == {} and served["release_checks"] == []
    assert served["left_open"] == []


def test_the_graph_is_served_where_the_system_refuses_to_read_the_log(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(_: Path) -> list[object]:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("physgate.ui.readers.read_events", refused)
    for route in ("graph", "graph/at/1"):
        served = _json(live, "drive-observe", route)
        assert served["nodes"] and served["judged"] == {}


def test_a_revision_the_journal_lacks_or_a_backwards_diff_is_not_found(live: Live) -> None:
    for route in (
        "graph/at/999",
        "graph/diff/0/999",
        "graph/diff/2/1",
        "graph/history/electrical.none",
    ):
        status, body = _get(live, "drive-observe", route)
        assert status == 404, (route, body[:200])
    for route in ("graph/at/-1", "graph/at/01", "graph/history/Electrical.x", "graph/history/a"):
        status, _ = _get(live, "drive-observe", route)
        assert status == 404, route


def test_the_status_of_a_run_stopped_mid_way_is_where_it_stopped(
    world: dict[str, Path], tmp_path: Path
) -> None:
    """Every built run ends done, so here one is cut at its first gate line, as a kill would."""
    root = tmp_path / "runs"
    shutil.copytree(world["root"] / "drive-observe", root / "drive-observe", symlinks=True)
    log = root / "drive-observe" / "events.jsonl"
    lines = log.read_text().splitlines(keepends=True)
    cut = next(i for i, line in enumerate(lines) if json.loads(line)["kind"] == "gate_ran")
    log.write_text("".join(lines[:cut]))
    step = replay(read_events(log)).next_step()
    assert step.kind != "done"
    with serving(context_over(root, ui_root=world["ui"])) as server:
        served = _json(server, "drive-observe", "status")
    assert served["next_step"] == {
        "kind": step.kind,
        "subtask_id": step.subtask_id,
        "attempt": step.attempt,
        "point": step.point,
    }


def test_the_status_of_a_halted_run_names_its_halt(world: dict[str, Path], tmp_path: Path) -> None:
    """A halt is a line in the log, and the route serves it: its reason, its detail, its line."""
    root = tmp_path / "runs"
    shutil.copytree(world["root"] / "run-clean", root / "run-clean", symlinks=True)
    path = root / "run-clean" / "events.jsonl"
    config = json.loads((root / "run-clean" / "run.json").read_text())
    log = EventLog(path, run_id=config["run_id"], gate_mode=config["gate_mode"])
    halted = log.emit(Halted, reason="infrastructure_exhausted", detail="the retries ran out")
    log.close()
    state = replay(read_events(path))
    assert state.halted is not None and state.next_step().kind == "halted"
    with serving(context_over(root, ui_root=world["ui"])) as server:
        served = _json(server, "run-clean", "status")
    assert served["next_step"]["kind"] == "halted"
    assert served["halted"] == {
        "seq": halted.seq,
        "reason": "infrastructure_exhausted",
        "detail": "the retries ran out",
    }


def test_the_run_list_names_each_run_s_os_layer_state_or_none(live: Live) -> None:
    # The fixture runs were recorded before the OS layer was measured: each lists none,
    # which the page shows as not recorded, never as present.
    status, _, body = live.request("GET", "/api/runs")
    assert status == 200
    runs = json.loads(body)["runs"]
    assert runs and all("os_layer" in r for r in runs if "error" not in r)
    assert all(r["os_layer"] is None for r in runs if "error" not in r)
