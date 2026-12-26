"""A process stopped inside a merge leaves a record the next process finishes the merge from.

A merge writes each node of the attempt behind an intent, then each interface the attempt's check
followed, then merges the commit. The next process finds what landed in the journal. A write that
was intended and never landed is written under the intent already on the record, for a person's
approve as for a review's pass. An attempt whose review passed and whose nodes are in the store is
merged as decided: judged again, a second review could reject it and leave its nodes in the
design, and a second change check would follow no interface, since the store already holds the
values. An attempt none of whose nodes landed is judged again, as before.
"""

from __future__ import annotations

import errno
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import test_a_followed_interface_is_written_at_the_merge_and_recomputed_on_replay as followed_rig
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeGraph, FakeMerger, FakeReviewer, KilledError, Rig
from test_a_queue_decision_acts_at_a_boundary import NO_VERDICT, _resume, _rig, _start, decide

from physgate.orchestrator.events import (
    Event,
    Incident,
    Merged,
    Resumed,
    ReviewRan,
    WriteDone,
    WriteIntended,
    read_events,
)
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.replay import replay

pytestmark = pytest.mark.usefixtures("before_the_budget_was_recorded")


class StopError(BaseException):
    """A process stopped: nothing after it runs."""


@dataclass
class Journal(FakeGraph):
    """A journal that holds what was written, and stops the process at a chosen write."""

    lines: list[Any] = field(default_factory=list)
    nodes: dict[str, list[str]] = field(default_factory=dict)
    #: The node whose write stops the process, whether the write lands first, and with what.
    stop_at: str | None = None
    lands: bool = False
    raises: Callable[[], BaseException] = StopError

    def records_after(self, revision: int) -> list[Any]:
        return [line for line in self.lines if line.rev > revision]

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        return [
            {"id": node, "kind": "part", "quantities": {}}
            for node in self.nodes.get(subtask_id, ())
        ]

    def write(self, payload: dict[str, Any], role: str) -> int:
        stops = self.stop_at == payload["id"]
        if stops:
            self.stop_at = None
        if stops and not self.lands:
            raise self.raises()
        rev = len(self.lines) + 1
        self.lines.append(
            SimpleNamespace(rev=rev, op="create", node_id=payload["id"], payload=payload)
        )
        if stops:
            raise self.raises()
        return rev


@dataclass
class StoppedMerger(FakeMerger):
    """Stops the process at its first merge, before or after the merge lands."""

    stop: bool = True
    lands: bool = False

    def merge(self, *args: Any, **kwargs: Any) -> str:
        if self.stop and not self.lands:
            self.stop = False
            raise StopError
        done = super().merge(*args, **kwargs)
        if self.stop:
            self.stop = False
            raise StopError
        return done


@dataclass
class StoppedFollowing(followed_rig.Merging):
    """The followed interface's rig, stopped at its first merge."""

    stop: bool = True

    def merge(self, *args: Any, **kwargs: Any) -> str:
        if self.stop:
            self.stop = False
            raise StopError
        return super().merge(*args, **kwargs)


def _events(rig: Rig) -> list[Event]:
    return read_events(rig.run_dir / "events.jsonl")


def _of(rig: Rig, kind: type[Any]) -> list[Any]:
    return [e for e in _events(rig) if isinstance(e, kind)]


def _until_the_stop(rig: Rig, *ids: str, stop: type[BaseException] = StopError) -> None:
    loop = _start(rig, *ids)
    try:
        with pytest.raises(stop):
            loop.run()
    finally:
        loop.close()


def _resumed(rig: Rig) -> str:
    loop, kind = _resume(rig)
    loop.close()
    return kind


@pytest.mark.parametrize("raises", [StopError, lambda: OSError(errno.ENOSPC, "no space")])
@pytest.mark.parametrize("lands", [False, True])
@pytest.mark.parametrize("node", ["s1.a", "s1.b"])
def test_a_stop_at_a_write_of_an_approved_attempt_is_carried_on_with_one_intent_a_node(
    tmp_path: Path, node: str, lands: bool, raises: Callable[[], BaseException]
) -> None:
    graph = Journal(nodes={"s1": ["s1.a", "s1.b"]})
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(unavailable={1: NO_VERDICT}), diff=graph)
    loop = _start(rig, "s1")
    loop.run()
    loop.close()
    decide(rig.run_dir, "approve")
    graph.stop_at, graph.lands, graph.raises = node, lands, raises
    with pytest.raises(type(raises())):
        _resume(rig)
    try:
        kind = _resumed(rig)
    except ValueError as exc:
        pytest.fail(f"the next process cannot carry the approve on: {exc}")
    assert kind == "done"
    assert [line.node_id for line in graph.lines] == ["s1.a", "s1.b"]
    assert [e.node_id for e in _of(rig, WriteIntended)] == ["s1.a", "s1.b"]
    assert [e.revision for e in _of(rig, WriteDone)] == [1, 2]
    assert len(_of(rig, Merged)) == 1 and _of(rig, Incident) == []
    assert replay(_events(rig)).subtasks["s1"].status == "done"


def test_a_write_that_differs_from_the_intent_on_the_record_is_never_made(tmp_path: Path) -> None:
    graph = Journal(nodes={"s1": ["s1.a"]})
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(unavailable={1: NO_VERDICT}), diff=graph)
    loop = _start(rig, "s1")
    loop.run()
    loop.close()
    decide(rig.run_dir, "approve")
    graph.stop_at = "s1.a"
    with pytest.raises(StopError):
        _resume(rig)
    graph.nodes["s1"] = ["s1.other"]
    with pytest.raises(ValueError, match="write intent"):
        _resume(rig)
    assert graph.lines == []


@pytest.mark.parametrize("lands", [False, True])
def test_a_passed_attempt_whose_nodes_are_in_the_store_is_merged_as_decided(
    tmp_path: Path, lands: bool
) -> None:
    graph = Journal(nodes={"s1": ["s1.a", "s1.b"]})
    rig = _rig(
        tmp_path / "run",
        # A second review of the attempt would reject it.
        reviewer=FakeReviewer(verdicts=["pass", "fail", "pass", "pass"]),
        diff=graph,
        merger=StoppedMerger(lands=lands),
    )
    _until_the_stop(rig, "s1")
    assert _resumed(rig) == "done"
    events = _events(rig)
    assert [(e.subtask_id, e.attempt) for e in _of(rig, ReviewRan)] == [("s1", 1)]
    assert [(e.subtask_id, e.attempt) for e in _of(rig, Merged)] == [("s1", 1)]
    assert _of(rig, Resumed) == [] and _of(rig, Incident) == []
    assert [line.node_id for line in graph.lines] == ["s1.a", "s1.b"]
    state = replay(events)
    assert state.subtasks["s1"].status == "done" and len(state.subtasks["s1"].attempts) == 1


def test_a_passed_attempt_stopped_between_two_of_its_writes_is_merged_as_decided(
    tmp_path: Path,
) -> None:
    graph = Journal(nodes={"s1": ["s1.a", "s1.b"]}, stop_at="s1.b")
    rig = _rig(tmp_path / "run", reviewer=FakeReviewer(verdicts=["pass", "fail"]), diff=graph)
    _until_the_stop(rig, "s1")
    assert _resumed(rig) == "done"
    assert len(_of(rig, ReviewRan)) == 1
    assert [e.node_id for e in _of(rig, WriteIntended)] == ["s1.a", "s1.b"]
    assert [line.node_id for line in graph.lines] == ["s1.a", "s1.b"]


def test_a_passed_attempt_with_nothing_in_the_store_is_judged_again(tmp_path: Path) -> None:
    graph = Journal(nodes={"s1": ["s1.a"]}, stop_at="s1.a")
    rig = _rig(tmp_path / "run", diff=graph)
    _until_the_stop(rig, "s1")
    assert _resumed(rig) == "done"
    assert [e.point for e in _of(rig, Resumed)] == ["verify_reading"]
    assert len(_of(rig, ReviewRan)) == 2 and len(_of(rig, Merged)) == 1


def test_an_attempt_an_older_version_had_begun_to_judge_again_is_judged_to_its_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its nodes are in the store, and the line that took it over dropped its first review."""
    graph = Journal(nodes={"s1": ["s1.a"]})
    reviewer = FakeReviewer(kill_on=2)
    rig = _rig(tmp_path / "run", reviewer=reviewer, diff=graph, merger=StoppedMerger())
    _until_the_stop(rig, "s1")
    with monkeypatch.context() as older:
        older.setattr(Loop, "_merge_begun", lambda _self, _sub: False)
        with pytest.raises(KilledError):
            _resume(rig)
    try:
        kind = _resumed(rig)
    except ValueError as exc:
        pytest.fail(f"an attempt with no review on the record was taken to its merge: {exc}")
    assert kind == "done"
    assert [e.point for e in _of(rig, Resumed)] == ["verify_reading", "verify_reading"]
    assert len(_of(rig, ReviewRan)) == 2 and len(_of(rig, Merged)) == 1
    assert [line.node_id for line in graph.lines] == ["s1.a"]


def test_a_run_branch_moved_since_the_stop_halts_before_the_merge_is_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = followed_rig.rig_of(tmp_path / "run")
    rig.merger = StoppedFollowing()
    with pytest.raises(StopError):
        followed_rig.run(rig)
    monkeypatch.setattr(
        rig.merger, "run_branch_moved", lambda expected, pending: "moved by another"
    )
    assert _resumed(rig) == "halted"
    assert [e.cause for e in _of(rig, Incident)] == ["run_branch_moved"]
    assert _of(rig, Merged) == []


def test_a_stop_after_an_interface_was_followed_keeps_what_the_check_followed(
    tmp_path: Path,
) -> None:
    rig = followed_rig.rig_of(tmp_path / "run")
    rig.merger = StoppedFollowing()
    with pytest.raises(StopError):
        followed_rig.run(rig)
    graph = rig.diff
    assert isinstance(graph, followed_rig.Journal)
    assert [line.node_id for line in graph.journal][-1] == followed_rig.IFACE
    revision = graph.journal[-1].rev
    assert _resumed(rig) == "done"
    # The run branch is given the merged values, and the check after the merge admits the write.
    assert rig.merger.contracts[0] is not None
    assert graph.admitted[0] == frozenset({revision})
    assert _of(rig, Incident) == []


def test_a_stop_at_the_followed_write_itself_is_carried_on_under_its_intent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = followed_rig.rig_of(tmp_path / "run")
    graph = rig.diff
    assert isinstance(graph, followed_rig.Journal)

    def stops(payload: dict[str, Any], role: str, joined: tuple[str, ...]) -> int:
        raise StopError

    with monkeypatch.context() as patched:
        patched.setattr(graph, "follow", stops)
        with pytest.raises(StopError):
            followed_rig.run(rig)
    try:
        kind = _resumed(rig)
    except ValueError as exc:
        pytest.fail(f"the next process cannot finish the followed write: {exc}")
    assert kind == "done"
    intents = [e for e in _of(rig, WriteIntended) if e.node_id == followed_rig.IFACE]
    assert isinstance(rig.merger, followed_rig.Merging)
    assert len(intents) == 1 and rig.merger.contracts[0] is not None
    assert _of(rig, Incident) == []
