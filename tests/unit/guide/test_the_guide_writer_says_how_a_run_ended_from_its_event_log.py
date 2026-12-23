"""How a run ended, from its event log: finished, finished with open points, or unfinished.

The logs are written by the harness's own loop over stand-in ports, so each is one a run could
write. Held here: a module that was never merged makes the run unfinished and is named with the
counts of its rounds and attempts; a merge over a review that rejected it is an open point; a
log that cannot be followed never reads as finished; and no name or label of who decided is
repeated.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from guide_writer_rig import only
from loop_fakes import FakeChanges, FakeDispatcher, FakeGate, FakeReviewer, Rig, plan  # noqa: E402
from sizing_restart_rig import layer  # noqa: E402
from test_a_person_restarts_a_module_that_ended_without_a_merge import (  # noqa: E402
    NOTE,
    _rejected_run,
    _restart,
    _store,
)
from test_at_level5_every_point_a_person_decides_is_a_rule import _emitter  # noqa: E402

from physgate.build.guide.writer.facts import Place  # noqa: E402
from physgate.build.guide.writer.status import Ended, ended, open_points  # noqa: E402
from physgate.orchestrator.autonomy import decide_open_items  # noqa: E402
from physgate.orchestrator.dispute import Dispute  # noqa: E402
from physgate.orchestrator.events import (  # noqa: E402
    Merged,
    ReviewRan,
    SubtaskPlanned,
    read_events,
)
from physgate.orchestrator.protocols import QuantityRef  # noqa: E402
from physgate.orchestrator.queue import (  # noqa: E402
    PersonDecision,
    ShownItem,
    read_queue,
    record_decision,
    statuses_now,
)
from physgate.orchestrator.replay import replay  # noqa: E402
from physgate.oslayer.probe import Present  # noqa: E402

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")


def _read(rig: Rig) -> Ended:
    log = rig.run_dir / "events.jsonl"
    head = replay(read_events(log)).run_head
    return ended(log.read_bytes(), head or "a" * 40)


def _said(end: Ended) -> str:
    """Every sentence a guide would show of it."""
    modules = [one.shows or "" for one in end.status.modules]
    points = [f"{one.title} {one.text}" for one in end.open_points]
    return " ".join([*end.status.why, *modules, *points, *(one.text for one in end.gaps)])


def _run(tmp_path: Path, **parts: object) -> Rig:
    rig = Rig(tmp_path, dispatcher=FakeDispatcher(trajectories=tmp_path / "sessions"), **parts)  # type: ignore[arg-type]
    loop = rig.open()
    loop.start(plan("s1"))
    if "config_overrides" in parts:
        layer(loop)
    loop.run()
    loop.close()
    return rig


def test_a_run_whose_every_module_merged_and_passed_is_finished(tmp_path: Path) -> None:
    end = _read(_run(tmp_path))
    assert end.status.state == "finished"
    assert [(one.module, one.merged, one.shows) for one in end.status.modules] == [
        ("electrical", True, None)
    ]
    assert end.status.why == ()
    assert end.open_points == ()
    assert end.gaps == ()


def test_a_design_that_failed_its_check_as_a_whole_is_unfinished(tmp_path: Path) -> None:
    end = _read(_run(tmp_path, gate=FakeGate(integration_verdict="fail")))
    assert end.status.state == "unfinished"
    assert end.status.why == ("The check of the whole design did not pass.",)


def test_a_run_that_stopped_before_its_work_started_is_unfinished(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    loop = rig.open()
    loop.start(plan("s1"))
    loop.close()
    end = _read(rig)
    assert end.status.state == "unfinished"
    assert end.status.why == (
        "The module electrical was never merged. It never started.",
        "The finished design was never checked as a whole.",
    )


def test_a_module_that_never_merged_is_named_with_its_rounds_and_attempts(tmp_path: Path) -> None:
    rig = _rejected_run(tmp_path / "run")
    first = _read(rig)
    assert first.status.state == "unfinished"
    assert "1 round and 5 attempts, none merged. It had 5 reviews." in first.status.why[0]
    store = _store(rig)
    dry = _restart(rig, store).proposal
    _restart(rig, store, dry_run=False, sha256=dry.sha256)
    end = _read(rig)
    assert "2 rounds and 5 attempts, none merged." in end.status.why[0]
    assert "restarts the run allowed were used." in " ".join(end.status.why)
    # A label of a line, a note on it and a name of who wrote it are all in this log.
    log = (rig.run_dir / "events.jsonl").read_text()
    assert '"by":"person"' in log
    assert NOTE in log
    assert "person" not in _said(end)
    assert NOTE not in _said(end)


def test_the_attempts_that_recorded_a_dispute_are_counted_by_whose_value_it_is(
    tmp_path: Path,
) -> None:
    position = QuantityRef(node_id="sizing.budget", name="mass", value=0.2, unit="kg")
    disputed: dict[str, tuple[Dispute, ...]] = {
        "s1": (Dispute(position=position, reason="a private reason"),)
    }
    rig = _run(
        tmp_path,
        changes=FakeChanges(disputes=disputed),
    )
    end = _read(rig)
    assert (
        "The module electrical was never merged. 1 round and 1 attempt, none merged. "
        "1 of the attempts recorded a dispute over values of sizing. "
        "Its work was never reviewed."
    ) in end.status.why
    halts = [one for one in end.status.why if "halted" in one]
    assert halts == ["The run was halted (incident), and was not resumed."]
    assert "a private reason" not in _said(end)


def test_a_module_merged_over_a_review_that_rejected_it_is_an_open_point(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path,
        reviewer=FakeReviewer(verdicts=["fail"] * 5),
        dispatcher=FakeDispatcher(trajectories=tmp_path / "sessions"),
        config_overrides={
            "autonomy": "level5",
            "queue_decisions": "act",
            "os_layer": PRESENT,
            "held_out": ("/held",),
        },
    )
    loop = rig.open()
    loop.start(plan("s1"))
    layer(loop)
    loop.run()
    applied = decide_open_items(tmp_path, loop.state, _emitter(loop))
    assert [one.rule for one in applied] == ["merge_unapproved"]
    loop.close()
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    end = _read(rig)
    assert end.status.state == "finished_with_open_points"
    (point,) = end.open_points
    assert point.title == "Electrical was merged though its last review did not pass"
    assert "A fixed rule of the run merged it" in point.text
    assert point.place.line is not None
    line = (tmp_path / "events.jsonl").read_text().splitlines()[point.place.line.value - 1]
    assert '"kind":"merged"' in line


def test_a_merge_no_rule_line_names_is_not_said_to_be_a_rule_s(tmp_path: Path) -> None:
    rig = _run(
        tmp_path,
        reviewer=FakeReviewer(verdicts=["fail"] * 5),
        config_overrides={"queue_decisions": "act", "os_layer": PRESENT},
    )
    view = read_queue(tmp_path)
    (item,) = view.open_items()
    record_decision(
        tmp_path,
        item.item_id,
        person=PersonDecision(verb="approve", note="good enough"),
        resolved_by="person",
        shown=ShownItem(
            item_sha256=view.digests[item.item_id],
            trajectories=statuses_now(tmp_path, item.item_id),
        ),
    )
    loop = rig.open()
    layer(loop)
    loop.resume()
    loop.close()
    (point,) = _read(rig).open_points
    assert point.title == "Electrical was merged though its last review did not pass"
    assert "rule" not in point.text


def test_a_log_that_cannot_be_followed_never_reads_as_finished(tmp_path: Path) -> None:
    rig = _run(tmp_path)
    whole = (tmp_path / "events.jsonl").read_bytes().splitlines(keepends=True)
    for broken in (b"", b"not a log\n", b"".join(whole[:3] + whole[4:])):
        end = ended(broken, "a" * 40)
        assert end.status.state == "unfinished"
        assert end.status.why
    assert _read(rig).status.state == "finished"


def test_work_that_is_not_the_log_s_last_merge_never_reads_as_finished(tmp_path: Path) -> None:
    rig = _run(tmp_path)
    end = ended((rig.run_dir / "events.jsonl").read_bytes(), "b" * 40)
    assert [one.kind for one in end.gaps] == ["conflict"]
    assert end.status.state == "unfinished"
    assert "not the work the run's log last merged" in end.status.why[0]


def test_a_merge_of_an_attempt_no_review_read_is_an_open_point() -> None:
    planned = only(SubtaskPlanned, seq=1, subtask_id="s1", assigned_role="electrical")
    passed = SimpleNamespace(verdict="pass")
    review = only(ReviewRan, seq=2, subtask_id="s1", attempt=1, result=passed)
    place = {n: Place(file="events.jsonl", line=None, sha256="0" * 64) for n in (1, 2, 3)}

    def points(attempt: int) -> list[str]:
        merged = only(Merged, seq=3, subtask_id="s1", attempt=attempt)
        return [one.title for one in open_points((planned, review, merged), place)]

    assert points(1) == []
    assert points(2) == ["Electrical was merged without a review"]
