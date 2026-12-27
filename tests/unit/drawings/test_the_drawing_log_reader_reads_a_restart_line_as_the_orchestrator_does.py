"""The drawing package's own reader of a restart line agrees with the orchestrator's.

The package imports nothing of the harness, so it reads the line itself; this holds the two
readers equal on a restart line, on one with ids that are not text, and on any other line. The
plan's components are read the same way, and held equal to the orchestrator's replay over every
event log recorded in this repository that replays.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from physgate.build.drawings import stale
from physgate.orchestrator.events import parse_events, restarted_as
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.replay import replay

LINES: list[dict[str, object]] = [
    {"kind": "subtask_restarted", "subtask_id": "a", "successor": "a-r1"},
    {
        "kind": "subtask_restarted",
        "subtask_id": "a",
        "successor": "a-r1",
        "superseded": [{"subtask_id": "c", "successor": "c-r1"}, "x", {"subtask_id": 3}],
    },
    {"kind": "subtask_restarted", "subtask_id": 1, "successor": None, "superseded": "no"},
    {"kind": "subtask_planned", "subtask_id": "a", "successor": "a-r1"},
    {},
]


@pytest.mark.parametrize("line", LINES)
def test_both_readers_give_the_same_pairs(line: dict[str, object]) -> None:
    assert stale._restarted_as(line) == restarted_as(line)  # noqa: SLF001


def test_a_restart_line_gives_its_pairs() -> None:
    assert stale._restarted_as(LINES[1]) == [("a", "a-r1"), ("c", "c-r1")]  # noqa: SLF001


UNIT = Path(__file__).resolve().parents[1]


def _recorded() -> list[Path]:
    """Every recorded file whose first line starts a run."""
    return [
        path
        for path in sorted(UNIT.rglob("*.jsonl"))
        if b'"run_started"' in path.read_bytes().split(b"\n", 1)[0]
    ]


def test_the_components_read_from_a_recorded_log_are_the_ones_its_replay_gives(
    tmp_path: Path,
) -> None:
    listed, none = 0, 0
    for path in _recorded():
        raw = path.read_bytes()
        try:
            state = replay(parse_events(raw, log=str(path)))
        except OrchestratorError:
            continue
        (tmp_path / stale.EVENTS).write_bytes(raw)
        wanted = (
            None
            if state.components is None
            else tuple((one.node, one.domain) for one in state.components)
        )
        assert stale.read_log(tmp_path).components == wanted, path.name
        listed, none = listed + (wanted is not None), none + (wanted is None)
    # Both kinds of run are among them, or the row would hold only half of the rule.
    assert listed >= 1 and none >= 1, (listed, none)
