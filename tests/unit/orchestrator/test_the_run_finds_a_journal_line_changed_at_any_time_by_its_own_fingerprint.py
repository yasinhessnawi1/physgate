"""The run finds an older line of the graph journal changed, whenever that happened.

A session's sentinel compares the journal only while that session runs and calls a tool. So a line
changed between two sessions, during a review or the gate's own work, or while no process drove the
run was read as if the run had written it. Now each line that says a write of the run landed also
holds the sha256 of the journal's bytes up to that write's line, as the decomposition's line does
(tested in a file of its own), and every read of the journal by the loop is held to the newest one,
before the next step. A journal that is changed, cut, missing or unreadable is the incident the run
already has for a journal it did not write; one that only grew is judged by the rules for the new
lines, as before.

The rig is the loop's own over a real graph store: the plan's two interfaces at revisions 1 and 2,
then one node a module.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import KilledError, Rig
from plan_hold_rig import again
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    BUDGET,
    DRIVE,
    StoreGraph,
    _sizing_registered,  # noqa: F401 - the plan's sizing role, for every test here
    rig_for,
    start,
)
from test_a_run_killed_after_a_part_s_journal_line_landed_accounts_for_it_and_commits_the_writes import (  # noqa: E501
    _decided,
)

from physgate.hooks import runtime
from physgate.hooks.registry import REGISTRY
from physgate.hooks.settings import worktree_identity
from physgate.hooks.state import LOG_NAME
from physgate.orchestrator.events import (
    Decomposed,
    PartsWriteDone,
    WriteDone,
    WriteIntended,
    read_events,
)
from physgate.orchestrator.exceptions import InvocationError, RunStateError
from physgate.orchestrator.incident import record_resolution
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.replay import replay
from physgate.state.exceptions import JournalChangedError
from physgate.state.store import (
    JOURNAL_NAME,
    JournalLine,
    Store,
    journal_fingerprint,
    journal_lines_in,
    read_graph_journal,
    require_fingerprint,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from hook_helpers import event, write_config  # noqa: E402

CAUSE = "foreign_journal_line"
TESTS = Path(__file__).resolve().parents[2]


class Kept(StoreGraph):
    """The graph port over the real journal's own bytes, as the run's is."""

    def journal_bytes(self) -> bytes:
        return read_graph_journal(self.root)

    def records_in(self, data: bytes, revision: int) -> list[JournalLine]:
        return journal_lines_in(data, revision, str(self.root / JOURNAL_NAME))


def _rig(tmp_path: Path, **fields: Any) -> Rig:  # noqa: ANN401 - the rig's own
    rig = rig_for(tmp_path, **fields)
    graph = rig.diff
    assert isinstance(graph, StoreGraph)
    rig.diff = Kept(root=graph.root, writes=graph.writes)
    return rig


def _journal(rig: Rig) -> Path:
    return rig.diff.root / JOURNAL_NAME


def _rows(rig: Rig) -> list[dict[str, Any]]:
    return [json.loads(raw) for raw in (rig.run_dir / "events.jsonl").read_text().splitlines()]


def _of(rig: Rig, kind: str) -> list[dict[str, Any]]:
    return [row for row in _rows(rig) if row["kind"] == kind]


def _change(path: Path, revision: int) -> None:
    """Change one line to another the store could have written: only its bytes tell."""
    raw = path.read_bytes().split(b"\n")
    line = json.loads(raw[revision - 1])
    line["payload"]["updated"] = "2026-01-02T03:04:05Z"
    raw[revision - 1] = json.dumps(line, sort_keys=True, separators=(",", ":")).encode()
    path.write_bytes(b"\n".join(raw))
    journal_lines_in(path.read_bytes(), 0, "journal")  # and every rule for the lines takes it


def _cut(path: Path, revision: int) -> None:
    path.write_bytes(b"\n".join(path.read_bytes().split(b"\n")[: revision - 1]) + b"\n")


def _gone(path: Path, _revision: int) -> None:
    path.unlink()


def _unreadable(path: Path, _revision: int) -> None:
    path.unlink()
    path.mkdir()


DAMAGE: dict[str, tuple[Callable[[Path, int], None], str]] = {
    "changed": (_change, "no longer holds the bytes it held up to revision"),
    "cut": (_cut, "is missing or ends before revision"),
    "gone": (_gone, "is missing or ends before revision"),
    "unreadable": (_unreadable, "could not be read"),
}


def _run(loop: Loop, call: Callable[[], Any]) -> str:
    try:
        return str(call().kind)
    except KilledError:
        return "killed"
    except JournalChangedError as exc:
        return f"raised {exc}"
    finally:
        loop.close()


def _halted_for_the_journal(rig: Rig, says: str) -> None:
    """One incident, one halt, and neither a resume nor a command goes on from it."""
    (incident,) = _of(rig, "incident")
    assert incident["cause"] == CAUSE and says in incident["detail"], incident
    # After the halt only the merged module's worktree is cleared away, as after any halt.
    after = [row["kind"] for row in _rows(rig) if row["seq"] > _of(rig, "halted")[0]["seq"]]
    assert set(after) <= {"worktree_removed"} and len(_of(rig, "halted")) == 1
    before, asked = (rig.run_dir / "events.jsonl").read_bytes(), len(rig.dispatcher.requests)
    loop = rig.open()
    with pytest.raises(RunStateError, match="that halt is final: no command lifts"):
        _run(loop, loop.resume)
    with pytest.raises(RunStateError, match="is resolved here"):
        record_resolution(
            rig.run_dir, by="a", reason="b", confirm=lambda _q: "yes", notice=lambda _t: None
        )
    assert (rig.run_dir / "events.jsonl").read_bytes() == before
    assert len(rig.dispatcher.requests) == asked


# --- the two functions ----------------------------------------------------------------------------


def test_the_fingerprint_is_of_the_exact_bytes_up_to_and_including_the_revision_s_line() -> None:
    data = b"one\ntwo\nthree\ntorn"
    assert journal_fingerprint(data, 2) == hashlib.sha256(b"one\ntwo\n").hexdigest()
    assert journal_fingerprint(data, 0) == hashlib.sha256(b"").hexdigest()
    assert journal_fingerprint(data, 3) == hashlib.sha256(b"one\ntwo\nthree\n").hexdigest()
    assert journal_fingerprint(data, 4) is None, "a line still being written is no line"


def test_growth_alone_fits_and_a_changed_or_shorter_journal_does_not() -> None:
    held = str(journal_fingerprint(b"one\ntwo\n", 2))
    require_fingerprint(b"one\ntwo\nthree\n", 2, held)
    for data, says in ((b"onE\ntwo\n", "no longer holds"), (b"one\n", "ends before revision 2")):
        with pytest.raises(JournalChangedError, match=says):
            require_fingerprint(data, 2, held)


# --- what is recorded -----------------------------------------------------------------------------


def test_every_landed_write_records_the_fingerprint_of_the_journal_up_to_it(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    loop = rig.open()
    start(loop, sizing=True)
    _run(loop, loop.run)
    done = _of(rig, "write_done")
    assert [one["revision"] for one in done] == [3, 4, 5, 6]
    data = _journal(rig).read_bytes()
    lines = data.splitlines(keepends=True)
    for one in done:
        upto = b"".join(lines[: one["revision"]])
        assert one.get("journal_sha256") == hashlib.sha256(upto).hexdigest()
    assert _of(rig, "incident") == []


# --- whenever it is changed -----------------------------------------------------------------------


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_journal_changed_while_no_process_drives_the_run_stops_the_resume_before_anything_starts(
    tmp_path: Path, damage: str
) -> None:
    rig = _rig(tmp_path)
    rig.dispatcher.kill_on = 2
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "killed"
    before = len(_rows(rig))
    harm, says = DAMAGE[damage]
    harm(_journal(rig), 1)
    loop = rig.open()
    assert _run(loop, loop.resume) == "halted"
    assert len(rig.dispatcher.requests) == 2, "a session was started on that journal"
    assert [row["kind"] for row in _rows(rig)[before:]][:2] == ["incident", "halted"]
    _halted_for_the_journal(rig, says)


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_journal_changed_during_a_review_merges_nothing(tmp_path: Path, damage: str) -> None:
    rig = _rig(tmp_path)
    harm, says = DAMAGE[damage]
    review = rig.reviewer.review

    def reviewing(artefact: Any) -> Any:  # noqa: ANN401 - the port's own
        verdict = review(artefact)
        if artefact.subtask_id == DRIVE:
            harm(_journal(rig), 3)
        return verdict

    rig.reviewer.review = reviewing  # type: ignore[method-assign]
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    assert [m["subtask_id"] for m in _of(rig, "merged")] == [BUDGET]
    assert [w["expected_revision"] for w in _of(rig, "write_intended")] == [3]
    _halted_for_the_journal(rig, says)


@pytest.mark.parametrize("restored", [False, True], ids=["still changed", "changed back"])
@pytest.mark.parametrize("killed", [False, True], ids=["halted", "killed before its halt"])
def test_the_finding_is_one_incident_and_one_halt_that_ends_as_any_halt_does(
    tmp_path: Path, killed: bool, restored: bool
) -> None:
    rig = _rig(tmp_path)
    kept: list[bytes] = []
    assert rig.gate is not None
    check = rig.gate.check

    def judging(artefact: Any, *, mode: Any) -> Any:  # noqa: ANN401 - the port's own
        if artefact.subtask_id == DRIVE:
            kept.append(_journal(rig).read_bytes())
            _change(_journal(rig), 3)
        return check(artefact, mode=mode)

    rig.gate.check = judging  # type: ignore[method-assign]
    loop = rig.open()
    start(loop, sizing=True)
    if killed:
        emit = loop._emit  # noqa: SLF001 - the one door every line of the loop goes through

        def dying(event: Any) -> None:  # noqa: ANN401 - any line
            if event.kind == "halted":
                raise KilledError
            emit(event)

        loop._emit = dying  # type: ignore[method-assign]  # noqa: SLF001
    assert _run(loop, loop.run) == ("killed" if killed else "halted")
    if restored:
        _journal(rig).write_bytes(kept[0])
    if killed:
        assert _rows(rig)[-1]["kind"] == "incident"
        loop = rig.open()
        assert _run(loop, loop.resume) == "halted"
    _halted_for_the_journal(rig, "up to revision 3")
    # The merged module's worktree is removed as at any halt, once.
    assert [row["subtask_id"] for row in _of(rig, "worktree_removed")] == [BUDGET]


def test_a_journal_changed_while_the_gate_judges_reaches_no_reviewer(tmp_path: Path) -> None:
    rig = _rig(tmp_path)
    assert rig.gate is not None
    check = rig.gate.check

    def judging(artefact: Any, *, mode: Any) -> Any:  # noqa: ANN401 - the port's own
        result = check(artefact, mode=mode)
        if artefact.subtask_id == DRIVE:
            _change(_journal(rig), 3)
        return result

    rig.gate.check = judging  # type: ignore[method-assign]
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    assert [r["subtask_id"] for r in _of(rig, "review_ran")] == [BUDGET]
    _halted_for_the_journal(rig, "up to revision 3")


def test_a_journal_changed_while_a_session_runs_is_found_though_its_sentinel_said_nothing(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    rig.dispatcher.during[2] = lambda: _change(_journal(rig), 1)
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    assert [m["subtask_id"] for m in _of(rig, "merged")] == [BUDGET]
    _halted_for_the_journal(rig, "up to revision 3")


def test_a_journal_changed_while_the_run_waits_to_retry_starts_no_session(tmp_path: Path) -> None:
    rig = _rig(tmp_path, delays=(1.0,))
    rig.dispatcher.infra[2] = "api_error"

    class Waiting(list[float]):
        def append(self, seconds: float) -> None:
            super().append(seconds)
            _change(_journal(rig), 3)

    rig.slept = Waiting()
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    assert rig.slept == [1.0] and len(rig.dispatcher.requests) == 2
    _halted_for_the_journal(rig, "up to revision 3")


def test_the_journal_is_settled_before_the_run_s_first_write(tmp_path: Path) -> None:
    """No line on the record holds a fingerprint yet: this process took one when it began."""
    rig = _rig(tmp_path)
    rig.dispatcher.during[1] = lambda: _change(_journal(rig), 1)
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    assert _of(rig, "write_intended") == []
    _halted_for_the_journal(rig, "up to revision 2")


def test_a_journal_that_ends_before_the_recorded_head_is_not_settled(tmp_path: Path) -> None:
    rig = _rig(tmp_path)
    loop = rig.open()
    start(loop, sizing=True)
    _cut(_journal(rig), 2)
    shutil.rmtree(rig.diff.root / "nodes")  # or the store itself would refuse to open
    assert _run(loop, loop.run) == "halted"
    assert rig.dispatcher.requests == []
    _halted_for_the_journal(rig, "ends before revision 2")


def test_a_journal_that_only_grew_is_judged_by_the_rules_for_new_lines(tmp_path: Path) -> None:
    rig = _rig(tmp_path)

    def grow() -> None:
        path = _journal(rig)
        line = json.loads(path.read_bytes().splitlines()[-1])
        line |= {"rev": line["rev"] + 1, "version": line["version"] + 1, "op": "write"}
        with path.open("ab") as handle:
            handle.write(json.dumps(line).encode() + b"\n")

    rig.dispatcher.during[2] = grow
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    _halted_for_the_journal(rig, "journal revision 4, a write of")
    assert "was not written by the orchestrator" in _of(rig, "incident")[0]["detail"]


# --- a process killed between the journal's line and the run log's --------------------------------


def _killed_before_the_done_line(rig: Rig, revision: int) -> None:
    loop = rig.open()
    start(loop, sizing=True)
    emit = loop._emit  # noqa: SLF001 - the loop's own writer

    def dying(event: Any) -> None:  # noqa: ANN401 - any line
        if isinstance(event, WriteDone) and event.revision == revision:
            raise KilledError
        emit(event)

    loop._emit = dying  # type: ignore[method-assign]  # noqa: SLF001
    assert _run(loop, loop.run) == "killed"
    assert len(_journal(rig).read_bytes().splitlines()) == revision


def test_a_write_that_landed_unrecorded_is_recovered_with_the_fingerprint_of_the_bytes_judged(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    _killed_before_the_done_line(rig, 4)
    data = _journal(rig).read_bytes()
    loop = rig.open()
    _run(loop, loop.resume)
    recovered = _of(rig, "write_done")[1]
    assert (recovered["revision"], recovered.get("journal_sha256")) == (
        4,
        hashlib.sha256(data).hexdigest(),
    )
    assert _of(rig, "incident") == []


def test_a_recovery_records_no_fingerprint_over_an_older_line_that_was_changed(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    _killed_before_the_done_line(rig, 4)
    _change(_journal(rig), 3)
    loop = rig.open()
    assert _run(loop, loop.resume) == "halted"
    assert [w["revision"] for w in _of(rig, "write_done")] == [3]
    _halted_for_the_journal(rig, "up to revision 3")


@pytest.mark.parametrize("line", ["the older one", "its own"])
def test_a_write_records_no_fingerprint_where_the_journal_changed_as_it_was_made(
    tmp_path: Path, line: str
) -> None:
    rig = _rig(tmp_path)
    write = rig.diff.write

    def writing(payload: dict[str, Any], role: str) -> int:
        revision = write(payload, role)
        if revision == 4:
            _change(_journal(rig), 3 if line == "the older one" else 4)
        return revision

    rig.diff.write = writing  # type: ignore[method-assign]
    loop = rig.open()
    start(loop, sizing=True)
    assert _run(loop, loop.run) == "halted"
    assert [w["revision"] for w in _of(rig, "write_done")] == [3]
    says = "up to revision 3" if line == "the older one" else "revision 4 is not the write of"
    _halted_for_the_journal(rig, says)


# --- the writes a person's parts decisions owe ----------------------------------------------------


@pytest.mark.parametrize("killed", [False, True], ids=["written", "recovered"])
def test_every_parts_write_records_the_fingerprint_too(tmp_path: Path, killed: bool) -> None:
    run_dir, rig = _decided(tmp_path)
    diff: Any = rig.diff
    real = diff.declare

    def declare(payload: dict[str, Any], item_ids: tuple[str, ...]) -> int:
        revision: int = real(payload, item_ids)
        if killed and revision == 4:
            raise KilledError
        return revision

    diff.declare = declare
    if killed:
        assert again(rig) == "killed"
        diff.declare = real
    again(rig)
    done = [json.loads(raw) for raw in (run_dir / "events.jsonl").read_text().splitlines()]
    done = [row for row in done if row["kind"] == "parts_write_done"]
    lines = diff.journal_bytes().splitlines(keepends=True)
    assert len(done) == 3
    for one in done:
        upto = b"".join(lines[: one["revision"]])
        assert one.get("journal_sha256") == hashlib.sha256(upto).hexdigest()


@pytest.mark.parametrize("when", ["as the write was made", "between two processes"])
def test_a_parts_write_over_a_changed_older_line_is_not_recorded(tmp_path: Path, when: str) -> None:
    """The words of an older node are changed, which the check of declared values never reads."""
    run_dir, rig = _decided(tmp_path)
    diff: Any = rig.diff
    real = diff.declare

    def declare(payload: dict[str, Any], item_ids: tuple[str, ...]) -> int:
        revision: int = real(payload, item_ids)
        if len(diff.declared) == 3:
            lines = [json.loads(raw) for raw in diff.ledger.read_text().splitlines()]
            lines[0]["payload"]["updated"] = "2026-01-02T03:04:05Z"
            diff.ledger.write_text("".join(json.dumps(line) + "\n" for line in lines))
            if when != "as the write was made":
                raise KilledError
        return revision

    diff.declare = declare
    if when != "as the write was made":
        assert again(rig) == "killed"
        diff.declare = real
    assert again(rig) == "halted"
    rows = [json.loads(raw) for raw in (run_dir / "events.jsonl").read_text().splitlines()]
    assert [row["kind"] for row in rows].count("parts_write_done") == 2
    (incident,) = [row for row in rows if row["kind"] == "incident"]
    assert incident["cause"] == CAUSE and "no longer holds the bytes" in incident["detail"]
    assert "parts_released" not in {row["kind"] for row in rows}


# --- logs without the field -----------------------------------------------------------------------


def _without_the_field(loop: Loop, wanted: Callable[[int], bool] = lambda _rev: True) -> None:
    """Have the loop write the lines an older version wrote, at the revisions ``wanted`` names."""
    emit = loop._emit  # noqa: SLF001 - the loop's own writer

    def older(event: Any) -> None:  # noqa: ANN401 - any line
        if isinstance(event, WriteDone) and wanted(event.revision):
            event = event.model_copy(update={"journal_sha256": None})
        emit(event)

    loop._emit = older  # type: ignore[method-assign]  # noqa: SLF001


def test_a_run_whose_log_holds_no_fingerprint_goes_on_and_its_next_write_starts_the_record(
    tmp_path: Path,
) -> None:
    rig = _rig(tmp_path)
    rig.dispatcher.kill_on = 3
    loop = rig.open()
    start(loop, sizing=True)
    _without_the_field(loop)
    assert _run(loop, loop.run) == "killed"
    assert all("journal_sha256" not in w for w in _of(rig, "write_done")), "not an older log"
    assert replay(read_events(rig.run_dir / "events.jsonl")).journal_print is None
    rig.dispatcher.kill_on = None
    loop = rig.open()
    _run(loop, loop.resume)
    done = _of(rig, "write_done")
    assert ["journal_sha256" in w for w in done] == [False, False, True, True]
    assert _of(rig, "incident") == []


def test_a_later_line_without_the_field_is_no_proof_of_the_journal(tmp_path: Path) -> None:
    rig = _rig(tmp_path)
    rig.dispatcher.kill_on = 3
    loop = rig.open()
    start(loop, sizing=True)
    _without_the_field(loop, lambda revision: revision == 4)
    assert _run(loop, loop.run) == "killed"
    first, second = _of(rig, "write_done")
    assert "journal_sha256" not in second
    held = replay(read_events(rig.run_dir / "events.jsonl")).journal_print
    assert held == (3, first["journal_sha256"])
    _change(_journal(rig), 2)
    loop = rig.open()
    assert _run(loop, loop.resume) == "halted"
    _halted_for_the_journal(rig, "up to revision 3")


RECORDED = [p for p in sorted(TESTS.rglob("*.jsonl")) if b'write_done"' in p.read_bytes()]


@pytest.mark.parametrize("log", RECORDED, ids=lambda p: p.stem[:60])
def test_a_recorded_log_replays_with_no_journal_and_its_lines_keep_their_bytes(log: Path) -> None:
    events = read_events(log)
    state = replay(events)
    assert state.journal_print is None and state.journal_head > 0
    landed = [e for e in events if isinstance(e, Decomposed | WriteDone | PartsWriteDone)]
    assert landed and all("journal_sha256" not in e.model_dump_json() for e in landed)


def test_a_replay_reads_no_journal(tmp_path: Path) -> None:
    rig = _rig(tmp_path)
    loop = rig.open()
    start(loop, sizing=True)
    _run(loop, loop.run)
    events = read_events(rig.run_dir / "events.jsonl")
    held = replay(events).journal_print
    shutil.rmtree(rig.diff.root)
    assert replay(events).journal_print == held == (6, _of(rig, "write_done")[-1]["journal_sha256"])
    assert any(isinstance(e, WriteIntended) for e in events)


# --- a session whose hooks refuse before the sentinel ---------------------------------------------


@pytest.mark.parametrize("moved", [True, False], ids=["moved", "in place"])
def test_a_change_while_the_worktree_was_moved_is_on_no_hook_s_record_and_stops_the_next_resume(
    tmp_path: Path, moved: bool
) -> None:
    """The hooks refuse such a session's calls before the sentinel compares the journal.

    The calls go through the hooks' own entry point, over the run's own store. With the worktree
    in place the sentinel says that the journal was changed; with it moved no hook does, and the
    command ends with an error. The next resume finds the change by the run's fingerprint, before
    it starts anything.
    """
    rig = _rig(tmp_path)
    home = tmp_path / "session"
    (home / "worktree").mkdir(parents=True)
    recorded = worktree_identity(str(home / "worktree"))
    assert recorded is not None

    def hook(name: str, **fields: Any) -> tuple[int, list[str]]:  # noqa: ANN401 - the event's own
        argv = [name, "--hooks", "sentinel", "--config", str(config), "--config-sha256", sha]
        code = runtime.main(argv, json.dumps(event(name, **fields)), REGISTRY)
        log = home / "state" / LOG_NAME
        lines = log.read_text().splitlines() if log.exists() else []
        return code, [str(json.loads(line).get("reason")) for line in lines]

    config, sha, _ = write_config(
        home,
        store_root=str(rig.diff.root),
        worktree_identity=recorded.model_dump(),
        protected_roots=[
            {"path": str(rig.diff.root), "reason": "it holds the graph", "watch": "journal"}
        ],
    )
    said: list[str] = []

    def session() -> None:
        assert hook("SessionStart", source="startup") == (0, [])
        if moved:
            (home / "worktree").rename(home / "moved-away")
            (home / "worktree").mkdir()
        _change(_journal(rig), 1)
        code, reasons = hook("PreToolUse", tool_name="Bash", tool_input={"command": "true"})
        assert code == 2
        said.extend(reasons)
        raise InvocationError("the session's worktree is not the one it was given")

    rig.dispatcher.during[2] = session
    loop = rig.open()
    start(loop, sizing=True)
    with pytest.raises(InvocationError):
        _run(loop, loop.run)
    if moved:
        assert said == [runtime.WORKTREE_MOVED]
    else:
        assert any("journal" in one for one in said) and runtime.WORKTREE_MOVED not in said
    assert _of(rig, "incident") == []
    before = len(_rows(rig))
    loop = rig.open()
    assert _run(loop, loop.resume) == "halted"
    assert len(rig.dispatcher.requests) == 2, "a session was started on that journal"
    assert [row["kind"] for row in _rows(rig)[before:]][:2] == ["incident", "halted"]
    _halted_for_the_journal(rig, "up to revision 3")


def test_the_store_is_a_real_one(tmp_path: Path) -> None:
    """The rig's change is one the store itself opens over: nothing but the bytes shows it."""
    rig = _rig(tmp_path)
    _change(_journal(rig), 1)
    store = Store(rig.diff.root)
    try:
        assert store.head_revision() == 2
    finally:
        store.close()
