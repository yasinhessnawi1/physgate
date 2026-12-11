"""The drawing package's own reader of a restart line agrees with the orchestrator's.

The package imports nothing of the harness, so it reads the line itself; this holds the two
readers equal on a restart line, on one with ids that are not text, and on any other line.
"""

from __future__ import annotations

import pytest

from physgate.build.drawings import stale
from physgate.orchestrator.events import restarted_as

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
