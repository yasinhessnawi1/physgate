"""The settling-time check an author is told to run is the one the control scorer holds.

The author brief tells every authoring session that a task needs a headline settling-time
specification, ``<=`` or ``in`` with its upper bound, because the scorer takes its simulation
horizon from it and refuses a task with none. Here the brief's own example task is read back
and given to the scorer: as written, with ``in`` in place of ``<=``, and with no settling-time
specification at all.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from physgate.evaluation.per_role.exceptions import TaskFormatError
from physgate.evaluation.per_role.scorers import control
from physgate.evaluation.tiers.authoring import author_brief
from physgate.evaluation.tiers.task import parse_task


def _example() -> tuple[dict[str, Any], dict[str, Any]]:
    """The brief's example task.json and good answer, as plain dicts."""
    brief = author_brief("control")
    task_at = brief.index("\n  task.json:\n") + len("\n  task.json:\n")
    good_head = "\n  references/good/answer.json:\n"
    good_at = brief.index(good_head)
    bad_at = brief.index("\n  references/bad_overshoot/expect.json:\n")
    task = json.loads(brief[task_at:good_at])
    good = json.loads(brief[good_at + len(good_head) : bad_at])
    return task, good


def test_the_example_s_settling_time_bound_sets_the_horizon_whether_at_most_or_within() -> None:
    task, _ = _example()
    assert control._horizon(parse_task(json.dumps(task).encode())) == control.HORIZON_FACTOR * 4.4
    (settling,) = [s for s in task["specs"] if s["metric"] == "settling_time"]
    settling["op"] = "in"
    settling["bound"] = [{"value": 0.1, "unit": "s"}, {"value": 4.4, "unit": "s"}]
    assert control._horizon(parse_task(json.dumps(task).encode())) == control.HORIZON_FACTOR * 4.4


def test_a_task_with_no_settling_time_specification_is_refused_by_the_scorer(
    tmp_path: Path,
) -> None:
    task, good = _example()
    task["specs"] = [s for s in task["specs"] if s["metric"] != "settling_time"]
    # What is left still composes two requirements, so the schema takes it as a task.
    (overshoot,) = task["specs"]
    overshoot["composes"] = ["damping", "speed"]
    parsed = parse_task(json.dumps(task).encode())
    with pytest.raises(TaskFormatError, match="no settling-time window"):
        control._horizon(parsed)
    answer = tmp_path / "answer.json"
    answer.write_text(json.dumps(good))
    with pytest.raises(TaskFormatError, match="no settling-time window"):
        control.score(parsed, answer)
