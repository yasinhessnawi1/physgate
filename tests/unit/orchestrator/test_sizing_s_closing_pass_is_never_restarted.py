"""Sizing's closing pass is never restarted, under the sizing hold and without it.

The closing pass reconciles what every domain module wrote with sizing's first pass, and every
module's work stands on it; restarting it is not built. The hold lets a rejected first pass be
restarted before anything after it runs, and changes nothing for the closing pass: it is refused
with the words it always was, by the rules, by the command, and by replay.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from accounted import forged_account_before_each_open  # noqa: F401 - the rig's forger
from loop_fakes import FakeMaterial, FakeReviewer
from sizing_restart_rig import (
    ATTEMPTS,
    CLOSING,
    first_pass_rejected,
    rig,
    sizing_registered,  # noqa: F401 - the fixture, by name
)
from test_a_person_restarts_a_module_that_ended_without_a_merge import Store

from physgate.orchestrator import restart_rules
from physgate.orchestrator.events import read_events
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.replay import replay
from physgate.orchestrator.restart import restart_role

pytestmark = pytest.mark.usefixtures("sizing_registered")

#: The words the closing pass is refused a restart with, as they were before the hold.
NEVER = "sizing's passes are never restarted: every module depends on them"


@pytest.mark.parametrize("hold", [True, False], ids=["hold", "no_hold"])
def test_the_closing_pass_is_refused_with_today_s_words(tmp_path: Path, hold: bool) -> None:
    run = rig(tmp_path / "run", hold=hold, reviewer=FakeReviewer(verdicts=["fail"] * ATTEMPTS))
    first_pass_rejected(run)
    state = replay(read_events(run.run_dir / "events.jsonl"))
    assert restart_rules.refusal(state, CLOSING) == NEVER
    with pytest.raises(RunStateError) as caught:
        restart_role(
            run.run_dir,
            store_for=lambda _config: Store(head_at=str(state.run_head)),
            subtask=CLOSING,
            role=None,
            note="Use the larger battery.",
            by="a person",
            os_user="person",
            material=FakeMaterial(),
            dry_run=True,
            sha256=None,
        )
    assert NEVER in str(caught.value)


def test_a_closing_pass_that_ran_is_refused_with_today_s_words_under_the_hold() -> None:
    # The recorded run of the code before the hold, with the hold named on its first line: the
    # closing pass merged there, and is refused as a sizing pass, before it is refused as merged.
    recorded = Path(__file__).parent / "recorded"
    run = recorded / "run_incomplete_after_a_rejected_first_sizing_pass"
    state = replay(read_events(run / "events.jsonl"))
    assert state.subtasks[CLOSING].status == "done"
    state.sizing_hold = True
    assert restart_rules.refusal(state, CLOSING) == NEVER
