"""The status serves a module that ended on a recorded approve as the command line prints it.

A run the real loop made: a person approves a module whose attempt a check had refused, so the
approve is only recorded. The page says from this answer alone whether the module may be started
again, so the served row and the printed one are the same.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from ui_rig import context_over, fake_ui, serving

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
import test_an_approve_that_was_only_recorded_ends_its_module as approved  # noqa: E402
from accounted import forged_account_before_each_open  # noqa: E402, F401 - the rig's forger

from physgate.orchestrator.events import read_events  # noqa: E402
from physgate.orchestrator.replay import replay  # noqa: E402
from physgate.orchestrator.waiting import printed_step  # noqa: E402


@pytest.mark.parametrize("decided", [False, True], ids=["item_open", "approve_recorded"])
def test_the_served_row_is_the_printed_one(tmp_path: Path, decided: bool) -> None:
    root = tmp_path / "runs"
    make = approved._approved_run if decided else approved._open_run
    rig = make(root / "one")
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    printed, _ = printed_step(state.next_step().kind, state)
    with serving(context_over(root, ui_root=fake_ui(tmp_path / "checkout"))) as live:
        status, _, body = live.request("GET", "/api/runs/0/one/status")
    assert status == 200, body[:300]
    rows = json.loads(body)["complete_except"]
    assert rows == printed["complete_except"]
    assert [(r["subtask"], r["restartable"]) for r in rows] == [("s2", decided)]
    assert ("waits on a person's decision" in rows[0]["why"]) is not decided
