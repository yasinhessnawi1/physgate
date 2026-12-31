"""Two runs of one plan that was reviewed are compared line by line, but for clocks and a seal.

The line of a proposed plan holds when its call began and ended, and the line of the plan's review
when the review did and the seal of the call's stream, which carries ids and durations of its own.
No two runs share those five values, so the exact comparison leaves them out on these two kinds of
line, by name. Every other field of the two lines is compared, and so are fields of these names on
any other line.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

import design_review_rig as rig  # noqa: E402

from physgate.evaluation.observe import sequence  # noqa: E402
from physgate.evaluation.observe.rerun import compare_runs  # noqa: E402
from physgate.evaluation.observe.sequence import RunView, first_divergence  # noqa: E402
from physgate.orchestrator.events import DesignReviewRan, PlanProposed  # noqa: E402

PROPOSED, REVIEWED = "plan_proposed", "design_review_ran"
LEFT_OUT = {PROPOSED: {"started", "ended"}, REVIEWED: {"started", "ended", "stream_seal"}}
LATER = "2031-01-01T00:00:00.000000Z"
#: A binary whose request defaults are recorded for the rig's model, at a scripted endpoint.
PINNED: dict[str, Any] = {"endpoint": "http://127.0.0.1:9", "claude_version": "2.1.301"}
OTHER_SEAL = {"length": 7, "sha256": "e" * 64}


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A run whose plan failed its review and was held: escalated, so it is over."""
    return rig.started(tmp_path_factory.mktemp("reviewed"), "on", **PINNED)


def _write(run_dir: Path, lines: list[dict[str, Any]]) -> None:
    text = "".join(json.dumps(one, separators=(",", ":")) + "\n" for one in lines)
    (run_dir / "events.jsonl").write_text(text)


def _of(lines: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    (found,) = [one for one in lines if one["kind"] == kind]
    return found


def test_two_runs_of_a_reviewed_plan_that_differ_in_clocks_and_seal_alone_reproduce(
    run: Path, tmp_path: Path
) -> None:
    again = rig.started(tmp_path, "on", **PINNED)
    lines = rig.lines(again)
    _of(lines, PROPOSED).update(started=LATER, ended=LATER)
    _of(lines, REVIEWED).update(started=LATER, ended=LATER, stream_seal=OTHER_SEAL)
    _write(again, lines)
    compared = compare_runs(run, again)
    assert compared.level == "exact"
    assert compared.exact["events"] is None
    assert compared.reproduced


@pytest.mark.parametrize(
    ("kind", "field"), [(kind, field) for kind in LEFT_OUT for field in sorted(LEFT_OUT[kind])]
)
def test_each_field_left_out_is_left_out_by_name_and_is_needed(
    run: Path, monkeypatch: pytest.MonkeyPatch, kind: str, field: str
) -> None:
    line = _of(rig.lines(run), kind)
    other = copy.deepcopy(line)
    other[field] = OTHER_SEAL if field == "stream_seal" else LATER
    view = RunView(run)
    assert first_divergence("events", [view.line(line)], [view.line(other)]) is None
    monkeypatch.setitem(sequence.DROPPED, kind, sequence.DROPPED[kind] - {field})
    parted = first_divergence("events", [view.line(line)], [view.line(other)])
    assert parted is not None and str(parted.field).split(".")[0] == field


def test_nothing_else_is_left_out_of_the_two_lines_nor_these_fields_of_any_other_line() -> None:
    named = {kind: set(sequence.DROPPED.get(kind, ())) for kind in LEFT_OUT}
    assert named == LEFT_OUT
    assert not set(LEFT_OUT) & set(sequence.DROPPED_AT)
    assert set(sequence.DROPPED_EVERYWHERE) == {"ts"}
    elsewhere = {k: v for k, v in sequence.DROPPED.items() if k not in LEFT_OUT}
    # A spawned process's start was left out before, on its own line alone.
    assert {k for k, v in elsewhere.items() if v & {"started", "ended", "stream_seal"}} == {
        "session_spawned"
    }


def _changed(value: Any) -> Any:  # noqa: ANN401 - JSON of any shape
    """Another value of the same shape: every leaf changed, one more item in an empty list."""
    if isinstance(value, dict):
        return {k: _changed(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_changed(v) for v in value] or ["one more"]
    if isinstance(value, bool) or value is None:
        return "another"
    return value + 1 if isinstance(value, int | float) else f"{value}-another"


MODELS: dict[str, type[PlanProposed] | type[DesignReviewRan]] = {
    PROPOSED: PlanProposed,
    REVIEWED: DesignReviewRan,
}
ENVELOPE = {"ts", "kind"}


@pytest.mark.parametrize(
    ("kind", "field"),
    [
        (kind, field)
        for kind, model in MODELS.items()
        for field in model.model_fields
        if field not in LEFT_OUT[kind] | ENVELOPE
    ],
)
def test_a_difference_in_any_other_field_of_the_two_lines_is_found_and_named(
    run: Path, kind: str, field: str
) -> None:
    line = _of(rig.lines(run), kind)
    other = copy.deepcopy(line)
    # A field the line leaves out (a second call's number, a cause) is one the other line has.
    other[field] = _changed(line[field]) if field in line else "only here"
    view = RunView(run)
    parted = first_divergence("events", [view.line(line)], [view.line(other)])
    assert parted is not None, f"a difference in {kind}.{field} is not found"
    assert str(parted.field).split(".")[0].split("[")[0] == field


@pytest.mark.parametrize(
    "path",
    [
        ("verdict",),
        ("finding",),
        ("reviewer_model",),
        ("usage", 0, "message_id"),
        ("spec_defects",),
    ],
)
def test_a_difference_inside_the_review_s_result_is_found(
    run: Path, path: tuple[str | int, ...]
) -> None:
    line = _of(rig.lines(run), REVIEWED)
    other = copy.deepcopy(line)
    holder: Any = other["result"]
    for step in path[:-1]:
        holder = holder[step]
    holder[path[-1]] = _changed(holder[path[-1]])
    view = RunView(run)
    assert first_divergence("events", [view.line(line)], [view.line(other)]) is not None
