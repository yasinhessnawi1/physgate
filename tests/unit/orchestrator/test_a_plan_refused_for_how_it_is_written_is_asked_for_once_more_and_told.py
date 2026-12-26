"""A plan refused only for how it is written is asked for once more, and its designer told why.

Three rules of a plan are held by code and said nowhere before the answer: a module's directory
is plain names joined by single slashes, as every reader of a run takes it; a run holds a bounded
number of interface nodes; and a quantity's name is not nearly a relation's own. A plan that
breaks one of them, and nothing else, is refused as a unit's spelling is: the call is made once
more, with the reason. One with any other fault is refused as before, and never asked for again.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from replan_rig import BRIEF, plan_of

from physgate.orchestrator import decompose
from physgate.orchestrator.decompose import MAX_INTERFACE_NODES, Outcome, judge, retry_prompt
from physgate.orchestrator.plan import Plan

MODEL = "claude-sonnet-5"
ROLES = ["electrical"]


def _answer(
    module_dir: str = "modules/power",
    *,
    names: tuple[str, ...] = ("v_bus",),
    nodes: int = 1,
    role: str = "electrical",
) -> dict[str, Any]:
    """The rig's plan as an answer, its directory, its quantities' names and its nodes given."""
    answer: dict[str, Any] = json.loads(plan_of(1).model_dump_json())
    answer["modules"][0] |= {"module_dir": module_dir, "role": role}
    (node,) = answer["interface_nodes"]
    (bus,) = node["quantities"].values()
    node["quantities"] = dict.fromkeys(names, bus)
    answer["interface_nodes"] = [{**node, "id": f"iface.bus_{n}"} for n in range(nodes)]
    return answer


def _judged(answer: dict[str, Any]) -> tuple[str | None, str, Plan | None]:
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 1,
        "structured_output": answer,
    }
    cause, detail, plan, _model, _turns = judge(
        result,
        exit_code=0,
        timed_out=False,
        model=MODEL,
        roles=ROLES,
        answered=frozenset({MODEL}),
        brief=BRIEF,
    )
    return cause, detail, plan


def _asked_again(cause: Any, detail: str) -> str | None:  # noqa: ANN401 - a cause of judge's
    """What the one more call is sent, where the first was sent ``the first prompt``."""
    refused = Outcome(
        session_id="s", ok=False, cause=cause, detail=detail, plan=None, usage=(), model=MODEL,
        num_turns=1,
    )  # fmt: skip
    return retry_prompt(BRIEF, ROLES, "the first prompt", refused)


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        pytest.param(_answer("modules/power/"), "write it as modules/power", id="a slash last"),
        pytest.param(_answer("modules//power"), "write it as modules/power", id="two slashes"),
        pytest.param(_answer("modules/./power"), "write it as modules/power", id="a dot part"),
        pytest.param(_answer("modules/.power"), "begins with a dot", id="a hidden name"),
        pytest.param(_answer("modules/-power"), "begins with a dot or a hyphen", id="an option"),
        pytest.param(
            _answer(nodes=MAX_INTERFACE_NODES + 1),
            f"at most {MAX_INTERFACE_NODES} are allowed",
            id="too many interfaces",
        ),
        pytest.param(
            _answer(names=("gear_ratio_1",)), "shadows 'gear_ratio'", id="nearly a relation's name"
        ),
    ],
)
def test_a_plan_wrong_in_its_form_alone_is_refused_once_with_its_reason(
    answer: dict[str, Any], said: str
) -> None:
    cause, detail, plan = _judged(answer)
    assert (cause, plan) == ("schema_refused", None)
    assert said in detail
    again = _asked_again(cause, detail)
    assert again is not None and again.startswith("the first prompt\n")
    assert decompose.RETRY_SENTENCE in again and said in again


def test_every_problem_of_its_form_is_told_at_once() -> None:
    cause, detail, _ = _judged(
        _answer("modules/power/", names=("gear_ratio_1",), nodes=MAX_INTERFACE_NODES + 1)
    )
    assert cause == "schema_refused"
    for said in ("modules/power/", "gear_ratio_1", "interface nodes; at most"):
        assert said in detail


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(_answer("modules/power/", role="control"), id="beside a role not in the run"),
        pytest.param(_answer("modules/../power"), id="outside the modules' space"),
        pytest.param(_answer("modules/.git/power"), id="under git's own directory"),
    ],
)
def test_a_plan_wrong_in_more_than_its_form_is_not_asked_for_again(answer: dict[str, Any]) -> None:
    cause, detail, plan = _judged(answer)
    assert (cause, plan) == ("invalid_plan", None)
    assert _asked_again(cause, detail) == "the first prompt"


@pytest.mark.parametrize("module_dir", ["modules/power", "modules/Power_2.b/left-side", "power"])
def test_a_plain_directory_and_the_most_interfaces_are_taken(module_dir: str) -> None:
    cause, detail, plan = _judged(_answer(module_dir, nodes=MAX_INTERFACE_NODES))
    assert (cause, detail) == (None, "a plan")
    assert plan is not None and plan.modules[0].module_dir == module_dir
