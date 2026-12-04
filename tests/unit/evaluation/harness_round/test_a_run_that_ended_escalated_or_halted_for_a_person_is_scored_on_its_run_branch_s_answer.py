"""A harness trial is scored on its run branch's answer, however its run ended for a person.

Under ``queue_decisions: record`` nobody acts on a queue item, so a run whose control module merged
ends ``escalated`` with the module's sign-off owed (ARCH-130). That end is no fail: the answer is
merged on the run branch and is scored there as any answer is, so its outcome follows the scorer
both ways, and the run gives the raw arm its figure at once. A run whose module never merged (its
review failed every attempt, so its repair budget is spent and the item waits for a person) ends
``done``, since a module that never merged owes no sign-off, with no answer on its run branch: a
fail, never unscored and never excluded.
A run halted where only a person's decision would continue (an incident) is scored on what its run
branch holds at that end, gives no figure, and stays a counted outcome.

Through the round, on the real loop and the real escalation rules, with no model.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from round_rig import SCORED, Rig, make_rig

from physgate.evaluation.harness_round import HARNESS_ROUNDS, run_round
from physgate.evaluation.tiers.store import withheld_root
from physgate.orchestrator.budget import ATTEMPT_LIMIT
from physgate.orchestrator.events import read_events
from physgate.orchestrator.replay import replay

FAILED = {"passed": False, "flags": {"no_gain_crossover": False}, "specs": []}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return make_rig(tmp_path)


def _assembled(rig: Rig) -> dict[str, Any]:
    (place,) = (withheld_root(rig.made.store, "control") / HARNESS_ROUNDS).iterdir()
    lines = [json.loads(x) for x in (place / "ledger.jsonl").read_text().splitlines()]
    (line,) = [x for x in lines if x["kind"] == "assembled"]
    found: dict[str, Any] = line
    return found


def _sheet(rig: Rig) -> dict[str, Any]:
    (sheet,) = (rig.root / "out").glob("**/*.trial.json")
    found: dict[str, Any] = json.loads(sheet.read_bytes())
    return found


def _last_step(line: dict[str, Any]) -> tuple[str, list[str]]:
    state = replay(read_events(Path(line["run_dir"]) / "events.jsonl"))
    return state.next_step().kind, list(state.sign_offs_open())


def _one_place(rig: Rig, scored: dict[str, Any] | None, **how: Any) -> list[Path]:  # noqa: ANN401
    answers: list[Path] = []

    def scorer(_task: Any, answer: Path) -> dict[str, Any] | None:  # noqa: ANN401
        answers.append(answer)
        return None if scored is None else dict(scored)

    status, summary = run_round(
        rig.inputs(trials=1, tasks=1, seed_base=1, order_seed=1124),
        driver=rig.driver(**how),
        scorer=scorer,
        sleep=lambda _: None,
        only=0,
    )
    assert status in ("done", "done_without_caps"), summary
    return answers


@pytest.mark.parametrize(("scored", "outcome"), [(SCORED, "pass"), (FAILED, "fail")])
def test_a_run_ended_escalated_for_its_owed_sign_off_is_scored_on_its_merged_answer(
    rig: Rig, scored: dict[str, Any], outcome: str
) -> None:
    answers = _one_place(rig, scored)
    line = _assembled(rig)
    step, owed = _last_step(line)
    # The run did not end done: it ended escalated, the merged control module's sign-off owed.
    assert step == "escalated", step
    assert owed, "the run ended escalated for something other than an owed sign-off"
    # The answer the scorer read is the merged one, and its verdict is the trial's, either way.
    assert len(answers) == 1, "the merged answer was not scored exactly once"
    assert line["outcome"] == outcome, line["record"].get("reason")
    assert line["record"]["outcome"] == outcome
    # An ended step gives its figure: the raw pair runs right after it.
    assert line["no_figure"] is None
    assert line["harness_total"] is not None
    assert _sheet(rig)["raw_pair"] == "now"


def test_a_run_whose_module_never_merged_ends_done_with_no_answer_and_fails(
    rig: Rig,
) -> None:
    # The review fails every attempt the budget allows: the module never merges, and its item
    # waits for a person nobody is under the recording rule.
    answers = _one_place(rig, SCORED, review_fails=ATTEMPT_LIMIT)
    line = _assembled(rig)
    step, owed = _last_step(line)
    assert step == "done", step
    assert owed == [], "a module that never merged owes no sign-off"
    assert answers == [], "a run branch with no answer gave the scorer something to read"
    assert line["outcome"] == "fail", line["record"].get("reason")
    assert line["no_figure"] is None
    assert _sheet(rig)["raw_pair"] == "now"


def test_a_run_halted_on_an_incident_is_scored_on_its_branch_at_that_end_and_gives_no_figure(
    rig: Rig,
) -> None:
    # A link beneath the withheld root trips the check on the files no session reads, before the
    # attempt is committed: the run halts on an incident, which only a person continues.
    planted = withheld_root(rig.made.store, "control") / "planted"
    planted.mkdir(parents=True)
    (planted / "x").symlink_to(rig.root)
    answers = _one_place(rig, SCORED)
    line = _assembled(rig)
    step, _owed = _last_step(line)
    assert step == "halted", step
    # Nothing merged before the halt, so the branch holds no answer: a counted fail of the arm.
    assert answers == []
    assert line["outcome"] == "fail", line["record"].get("reason")
    assert line["no_figure"]["because"] == "incident", line["no_figure"]
    assert _sheet(rig)["raw_pair"] == "at_cell_end"
