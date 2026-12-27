"""Each point that reads what the graph journal holds is reached only by a journal that fits.

The run compares the journal with its fingerprint at every step, and once more where work that can
take minutes lies between that and the next thing that rests on the journal: a session's spawn, a
gate call, a write, a merge's divergence check, a completion line. Each test here changes an older
line in just such a gap and asserts that what comes next was never done: without that point's own
comparison it would be, and the change found one thing too late.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import KilledError, Rig
from plan_hold_rig import again
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    BUDGET,
    DRIVE,
    FW,
    _sizing_registered,  # noqa: F401 - the plan's sizing role, for every test here
    hooked,
    start,
)
from test_a_run_killed_after_a_part_s_journal_line_landed_accounts_for_it_and_commits_the_writes import (  # noqa: E501
    _decided,
)
from test_the_run_finds_a_journal_line_changed_at_any_time_by_its_own_fingerprint import (
    _change,
    _halted_for_the_journal,
    _journal,
    _of,
    _rig,
    _rows,
    _run,
)

from physgate.contracts.graph import nodes_at
from physgate.orchestrator.loop import Loop

SAYS = "no longer holds the bytes it held up to revision"


def _then(owner: Any, name: str, act: Callable[[], None], *, when: int = 1) -> None:  # noqa: ANN401
    """Have ``act`` happen as the ``when``-th call of ``owner``'s method returns."""
    real = getattr(owner, name)
    calls: list[str] = []

    def called(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - the method's own
        answer = real(*args, **kwargs)
        calls.append(name)
        if len(calls) == when:
            act()
        return answer

    setattr(owner, name, called)


def _after_line(loop: Loop, act: Callable[[], None], kind: str, **fields: Any) -> None:  # noqa: ANN401
    """Have ``act`` happen once the first line of ``kind`` with ``fields`` is on the record."""
    emit = loop._emit  # noqa: SLF001 - the one door every line goes through
    acted: list[Any] = []

    def emitting(event: Any) -> None:  # noqa: ANN401 - any line
        emit(event)
        if (
            not acted
            and event.kind == kind
            and all(getattr(event, name) == value for name, value in fields.items())
        ):
            acted.append(event)
            act()

    loop._emit = emitting  # type: ignore[method-assign]  # noqa: SLF001


def _opened(tmp_path: Path) -> tuple[Rig, Loop, Callable[[], None]]:
    rig = _rig(tmp_path)
    loop = rig.open()
    start(loop, sizing=True)
    return rig, loop, lambda: _change(_journal(rig), 1)


def test_a_step_begins_nothing_on_a_changed_journal(tmp_path: Path) -> None:
    rig, loop, change = _opened(tmp_path)
    _then(loop, "_diff", change)
    assert _run(loop, loop.run) == "halted"
    kinds = [row["kind"] for row in _rows(rig)]
    assert kinds[kinds.index("diff_checked") + 1] == "incident"
    _halted_for_the_journal(rig, SAYS)


def test_no_session_is_spawned_after_checks_during_which_the_journal_changed(
    tmp_path: Path,
) -> None:
    rig, loop, change = _opened(tmp_path)
    _after_line(loop, change, "stage_entered", subtask_id=DRIVE, stage="resolve")
    assert _run(loop, loop.run) == "halted"
    spawned = [s for s in _of(rig, "stage_entered") if s["stage"] == "spawn"]
    assert [s["subtask_id"] for s in spawned] == [BUDGET]
    _halted_for_the_journal(rig, SAYS)


def test_the_gate_judges_no_attempt_on_a_changed_journal(tmp_path: Path) -> None:
    rig, loop, change = _opened(tmp_path)
    _after_line(loop, change, "stage_entered", subtask_id=DRIVE, stage="gate")
    assert _run(loop, loop.run) == "halted"
    assert rig.gate is not None and [a.subtask_id for a in rig.gate.seen] == [BUDGET]
    _halted_for_the_journal(rig, SAYS)


def test_no_proposal_is_taken_up_after_a_review_during_which_the_journal_changed(
    tmp_path: Path,
) -> None:
    rig, loop, change = _opened(tmp_path)
    asked: list[str] = []
    _then(rig.diff, "proposals", lambda: asked.append("proposals"))
    _after_line(loop, change, "review_ran", subtask_id=BUDGET)
    assert _run(loop, loop.run) == "halted"
    assert asked == []
    _halted_for_the_journal(rig, SAYS)


def test_no_write_is_intended_on_a_changed_journal(tmp_path: Path) -> None:
    rig, loop, change = _opened(tmp_path)
    _then(rig.diff, "proposals", change)
    assert _run(loop, loop.run) == "halted"
    assert _of(rig, "write_intended") == []
    _halted_for_the_journal(rig, SAYS)


def test_a_merge_during_which_the_journal_changed_is_given_no_clean_check(tmp_path: Path) -> None:
    rig, loop, change = _opened(tmp_path)
    _then(rig.merger, "merge", change)
    assert _run(loop, loop.run) == "halted"
    assert len(_of(rig, "merged")) == 1 and _of(rig, "diff_checked") == []
    _halted_for_the_journal(rig, SAYS)


def test_a_merge_finished_by_a_resume_ends_in_the_halt_when_the_journal_changes_under_it(
    tmp_path: Path,
) -> None:
    """The merge had begun writing, so the resume finishes it before the run's steps begin."""
    rig, loop, change = _opened(tmp_path)

    def dying(*_: Any, **__: Any) -> str:  # noqa: ANN401 - the port's own
        raise KilledError

    merge = rig.merger.merge
    rig.merger.merge = dying  # type: ignore[method-assign]
    assert _run(loop, loop.run) == "killed"
    assert len(_of(rig, "write_done")) == 1
    rig.merger.merge = merge  # type: ignore[method-assign]
    loop = rig.open()
    _then(loop, "_run_branch_holds", change)
    assert _run(loop, loop.resume) == "halted"
    assert _of(rig, "merged") == []
    _halted_for_the_journal(rig, SAYS)


def test_the_integration_call_judges_no_changed_journal(tmp_path: Path) -> None:
    rig, loop, change = _opened(tmp_path)
    real = loop._follow_ups  # noqa: SLF001 - the last work before the call

    def following(*, write: bool) -> bool:
        done = real(write=write)
        if write and all(
            loop.state.subtasks[one].status == "done" for one in loop.state.integrated()
        ):
            change()
        return done

    loop._follow_ups = following  # type: ignore[method-assign]  # noqa: SLF001
    assert _run(loop, loop.run) == "halted"
    assert rig.gate is not None and rig.gate.integrations == []
    _halted_for_the_journal(rig, SAYS)


@pytest.mark.parametrize("gap", ["before the contract results", "before the whole design's result"])
def test_no_completion_rests_on_a_changed_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gap: str
) -> None:
    rig = _rig(tmp_path)
    loop = rig.open()
    hooked(monkeypatch, loop, declared=(FW,))
    start(loop)
    assert rig.gate is not None
    read: list[int] = []

    def reading(root: Path, revision: int) -> Any:  # noqa: ANN401 - the reader's own
        read.append(revision)
        return nodes_at(root, revision)

    monkeypatch.setattr("physgate.orchestrator.loop.nodes_at", reading)
    before: list[tuple[int, int]] = []

    def change() -> None:
        assert rig.gate is not None
        before.append((len(read), len(rig.gate.integrations)))
        _change(_journal(rig), 1)

    seam = "_declaration_holds" if gap == "before the contract results" else "_results_hold"
    real = getattr(loop, seam)

    def held(*args: Any) -> bool:  # noqa: ANN401 - the check's own
        answer: bool = real(*args)
        if not before and loop.state.next_step().kind == "complete":
            change()
        return answer

    setattr(loop, seam, held)
    assert _run(loop, loop.run) == "halted"
    assert before == [(len(read), len(rig.gate.integrations))], "it was read or judged again"
    assert _of(rig, "module_completed") == []
    _halted_for_the_journal(rig, SAYS)


@pytest.mark.parametrize("gap", ["between two writes", "before the gate"])
def test_no_part_is_written_or_judged_on_a_changed_journal(tmp_path: Path, gap: str) -> None:
    run_dir, rig = _decided(tmp_path)
    diff: Any = rig.diff

    def change() -> None:
        lines = [json.loads(raw) for raw in diff.ledger.read_text().splitlines()]
        lines[0]["payload"]["updated"] = "2026-01-02T03:04:05Z"
        diff.ledger.write_text("".join(json.dumps(line) + "\n" for line in lines))

    opened = rig.open

    def opening() -> Loop:
        loop: Loop = opened()
        if gap == "between two writes":
            _after_line(loop, change, "parts_write_done")
        else:
            _then(loop, "_contradicted", change)
        return loop

    rig.open = opening
    assert again(rig) == "halted"
    assert run_dir == rig.run_dir
    assert len(_of(rig, "parts_write_intended")) == (1 if gap == "between two writes" else 3)
    assert rig.gate.releases == [] and _of(rig, "parts_released") == []
    (incident,) = _of(rig, "incident")
    assert incident["cause"] == "foreign_journal_line" and SAYS in incident["detail"]
