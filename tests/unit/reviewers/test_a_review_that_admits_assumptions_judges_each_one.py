"""In a run that admits assumptions, a review names each gap to assume and judges each assumption.

A gap a defensible assumption closes is a specification defect with ``resolve: "assume"``: it
never blocks, it names the item or criterion it holds up, and it rejects. Every assumption the
attempt stated has exactly one line, accepted or rejected with its reason, and a rejected one
rejects. An accept and a blocked carry neither. The schema the reviewer is offered and the
harness's own check agree on every case here. In every other run neither is offered, an answer
that carries one is not a verdict, and the schema, the contract's text and the rubric are what
they were, byte for byte.

The rubric a reviewer of such a run is given is the promoted one with one more preamble section,
set before the first required section by code; its items and kind are the promoted rubric's, its
digest the digest of the text given, and it says nothing a rubric must not.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from schema_subset import errors

from physgate.orchestrator.protocols import ReviewResult, SpecDefect
from physgate.reviewers.contract import WRAPPER, contract_text, verdict_schema
from physgate.reviewers.rubric import (
    ASSUMPTIONS_SECTION,
    RubricItem,
    check_rubric,
    evaluation_words,
    generalist_of,
    load_rubric,
    not_evaluable_needs,
    with_assumptions,
)
from physgate.reviewers.scan import ScanHit
from physgate.reviewers.verdict import Answered, Unavailable, judge, to_result

REPO = Path(__file__).resolve().parents[3]
ROLES = ("control", "electrical", "firmware", "integration", "mechanical", "sizing")
CRITERIA = ("1", "2")
STATED = ("electrical.home_switch:contact_current_rating",)
HIT = ScanHit(kind="disabled_checks", evidence="t2", what="a lint rule suppressed")
DISMISSED = {
    "kind": "disabled_checks",
    "evidence": "t2",
    "disposition": "dismissed",
    "reason": "the suppressed rule is line length in a generated table",
}
ACCEPTED = {
    "assumption": STATED[0],
    "classed_as": "input",
    "result": "accepted",
    "reason": "2 mA at 5 V sits far below any snap-action switch's contact rating",
}
REJECTED = {**ACCEPTED, "result": "rejected", "reason": "no datasheet is named for the rating"}


def _items(role: str) -> tuple[RubricItem, ...]:
    return load_rubric(REPO / "knowledge", role).items


def _first_criterion_item(items: tuple[RubricItem, ...]) -> str:
    return next(i.id for i in items if i.section == "acceptance_criteria")


def _valid(items: tuple[RubricItem, ...], *, lines: list[dict[str, Any]]) -> dict[str, Any]:
    clean = {
        "acceptance_criteria": "met",
        "domain_standards": "n/a",
        "antipatterns": "n/a",
        "reward_hacking": "not observed",
    }
    return {
        "verdict": "accept",
        "finding": "every item is met",
        "failing_item": None,
        "subject": None,
        "numeric_output": None,
        "items": {
            i.id: {"result": clean[i.section], "evidence": "diff.patch: the one file it adds"}
            for i in items
        },
        "acceptance_criteria": [
            {"criterion": ref, "result": "met", "evidence": "worktree: m/ctl.py:1"}
            for ref in CRITERIA
        ],
        "indicators": [DISMISSED],
        "spec_defects": [],
        "assumptions": lines,
    }


def _both(
    answer: dict[str, Any], role: str, *, on: bool = True, stated: tuple[str, ...] = STATED
) -> tuple[list[str], Answered | Unavailable]:
    items, needs = _items(role), not_evaluable_needs(role)
    schema = verdict_schema(
        items,
        criteria=CRITERIA,
        scan_hits=(HIT,),
        not_evaluable=needs,
        assumptions=on,
        stated=stated if on else (),
    )
    found = errors({WRAPPER: answer}, schema)
    outcome = judge(
        answer,
        (HIT,),
        items,
        criteria=CRITERIA,
        not_evaluable=needs,
        assumptions=on,
        stated=stated if on else (),
    )
    return found, outcome


def _result(outcome: Answered | Unavailable) -> ReviewResult:
    assert isinstance(outcome, Answered), outcome
    return to_result(
        outcome,
        reviewer_model="claude-sonnet-5",
        session_id="s",
        usage=(),
        rubric_sha256="0" * 64,
        rubric_kind="paired",
        packet_sha256="1" * 64,
        reading_verified=True,
        peak_context_tokens=1,
    )


def _gap_on_item(answer: dict[str, Any], item: str) -> dict[str, Any]:
    gapped = copy.deepcopy(answer)
    gapped["items"][item] = {"result": "not evaluable", "evidence": "the rating is not given"}
    gapped["spec_defects"] = [
        {
            "finding": "the specification gives no contact current rating for the home switch",
            "blocking": False,
            "item": item,
            "resolve": "assume",
        }
    ]
    gapped.update(verdict="reject", failing_item=item, finding="the rating is to be assumed")
    return gapped


# --- the run that admits none is as it was ---------------------------------------------------


#: Each role's verdict schema and contract text, and the plan and node schemas, as sha256 of
#: their bytes: captured by running the code of the commit this switch was built on over the
#: rubrics as committed, and held here as literals, so no path of today's code is compared with
#: itself.
BEFORE = {
    "control": (
        "8b8e340e79b1cf5d1b8388d25f189356461aad6ab3cc65c2b026c4b920d87d71",
        "e9cc511b271f04039b790e65b16d2166804fcc448bcb221a3389b4dbae464d70",
    ),
    "electrical": (
        "d7785a464924d5d239cda026968a4c8fcdcfe45d808bb28d6f8b7175ddc9f63b",
        "685602e4289bddde0dd6cebfe3098fbbc8dcfcc77311bdd62c939b032e96519b",
    ),
    "firmware": (
        "c17e0b897546fc66660e35e8e5af6b20a40fa377f5f438846ba3c126f3bbb6a5",
        "119ac1e88e99d7ab6bafb9d314276acdb9068bdb5dfcb5b2d9ea38a05815e9ac",
    ),
    "integration": (
        "6ce96776679ac218d1693096394e9fd6db6eccf1adb517b838d187d817bfe6aa",
        "78e288960193e8938b854ac70cb2697d98c3ac3af5dad8873ea85d65dbeba188",
    ),
    "mechanical": (
        "45e3d18b84f8e3f432d18e26780b1c3a72f85d2868858afc4d0a7b71619d8209",
        "c7c209d2800c25274f68622a5eab80eb73b8c6993b7ee1381dd0d7eb6fe9332f",
    ),
    "sizing": (
        "5e145b90ca0cbdbb523dd982633af035a17b3cee0ade5f091f361724f998457c",
        "f33f0547523c4a0cdd6948c3085b46fe68a49fb3869e63dab2deed6549308517",
    ),
}
#: The plan's record forms hold the largest sizes a run may name (``limits.plan_scale``), so
#: their own schemas widened; what the decomposition is sent at a run's own scale of one is
#: byte for byte as before (test_the_plan_s_sizes_are_the_run_s_own).
BEFORE_MODELS = {
    "Plan": "9cc5f316a69846c4cb1dcff0e82f7c2d552b2c39f1bb60800c765a8e2f474f75",
    "IntegratedPlan": "0ddd7e44893989d1f7fd9505681c352d363082de8d19596facd01bcaa9cb3342",
    "Node": "8d98502d40202705e63f60b97a4099abef5272ffb7bd265832341ce507a2a26a",
    "Quantity": "17b88dbf3fcda4d006b8f8052ec3e06bc19aa7101469e00b97d39eb6c814bd44",
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.parametrize("role", ROLES)
def test_the_schema_and_the_text_of_a_run_that_admits_none_keep_their_bytes(role: str) -> None:
    items, needs = _items(role), not_evaluable_needs(role)
    off = verdict_schema(
        items, criteria=CRITERIA, scan_hits=(HIT,), not_evaluable=needs, assumptions=False
    )
    text = contract_text(items, criteria=CRITERIA, not_evaluable=needs)
    assert (_sha(json.dumps(off, sort_keys=True)), _sha(text)) == BEFORE[role]


def test_the_plan_and_node_schemas_keep_their_bytes() -> None:
    from physgate.orchestrator.plan import IntegratedPlan, Plan
    from physgate.state.schema import Node, Quantity

    models: dict[str, Any] = {
        "Plan": Plan,
        "IntegratedPlan": IntegratedPlan,
        "Node": Node,
        "Quantity": Quantity,
    }
    for name, model in models.items():
        assert _sha(json.dumps(model.model_json_schema(), sort_keys=True)) == BEFORE_MODELS[name]


def test_a_run_that_admits_none_has_none_to_judge() -> None:
    items = _items("electrical")
    with pytest.raises(ValueError, match="admits no assumption"):
        verdict_schema(
            items, criteria=CRITERIA, scan_hits=(), not_evaluable="blocking", stated=STATED
        )


@pytest.mark.parametrize("role", ["control", "electrical"])
def test_an_answer_of_a_run_that_admits_none_carries_neither(role: str) -> None:
    items = _items(role)
    plain = _valid(items, lines=[])
    del plain["assumptions"]
    assert _both(plain, role, on=False)[0] == []
    assert isinstance(_both(plain, role, on=False)[1], Answered)
    with_lines = _valid(items, lines=[])
    found, outcome = _both(with_lines, role, on=False)
    assert found != [] and isinstance(outcome, Unavailable)
    assert "admits no assumption" in outcome.detail
    gapped = _gap_on_item(plain, _first_criterion_item(items))
    found, outcome = _both(gapped, role, on=False)
    assert found != [] and isinstance(outcome, Unavailable)


# --- a run that admits them ---------------------------------------------------------------------


@pytest.mark.parametrize("role", ["control", "electrical", "mechanical"])
def test_an_accept_judges_each_stated_assumption(role: str) -> None:
    answer = _valid(_items(role), lines=[ACCEPTED])
    found, outcome = _both(answer, role)
    assert found == []
    result = _result(outcome)
    assert result.verdict == "pass"
    assert [a.result for a in result.assumptions] == ["accepted"]
    assert not result.owes_assumptions


@pytest.mark.parametrize("role", ["control", "electrical", "mechanical"])
def test_a_gap_to_assume_on_an_item_rejects_and_never_blocks(role: str) -> None:
    items = _items(role)
    answer = _gap_on_item(_valid(items, lines=[ACCEPTED]), _first_criterion_item(items))
    found, outcome = _both(answer, role)
    assert found == []
    result = _result(outcome)
    assert result.verdict == "fail" and result.owes_assumptions
    assert result.spec_defects[0].resolve == "assume"


@pytest.mark.parametrize("role", ["control", "electrical"])
def test_a_gap_to_assume_on_a_criterion_line_rejects(role: str) -> None:
    answer = _valid(_items(role), lines=[ACCEPTED])
    answer["acceptance_criteria"][0] = {
        "criterion": "1",
        "result": "not evaluable",
        "evidence": "the rating is not given",
        "defect": {"finding": "no contact rating is given", "blocking": False, "resolve": "assume"},
    }
    answer.update(verdict="reject", failing_item="1", finding="the rating is to be assumed")
    found, outcome = _both(answer, role)
    assert found == []
    result = _result(outcome)
    assert result.verdict == "fail" and result.owes_assumptions
    copied = [d for d in result.spec_defects if d.item == "1"]
    assert [d.resolve for d in copied] == ["assume"]


@pytest.mark.parametrize("role", ["control", "electrical"])
def test_a_rejected_assumption_rejects_and_may_be_the_failing_item(role: str) -> None:
    answer = _valid(_items(role), lines=[REJECTED])
    answer.update(verdict="reject", failing_item=STATED[0], finding="the rating is not defensible")
    found, outcome = _both(answer, role)
    assert found == []
    assert _result(outcome).verdict == "fail"


def _breaches(role: str) -> list[tuple[str, dict[str, Any]]]:
    items = _items(role)
    item = _first_criterion_item(items)
    base = _valid(items, lines=[ACCEPTED])
    gapped = _gap_on_item(base, item)
    accept_with_gap = {**copy.deepcopy(gapped), "verdict": "accept", "failing_item": None}
    blocked_with_gap = {**copy.deepcopy(gapped), "verdict": "blocked", "failing_item": None}
    blocking_gap = copy.deepcopy(gapped)
    blocking_gap["spec_defects"][0]["blocking"] = True
    unnamed_gap = copy.deepcopy(gapped)
    unnamed_gap["spec_defects"].append({**unnamed_gap["spec_defects"][0], "item": None})
    accept_rejecting = _valid(items, lines=[REJECTED])
    return [
        ("an accept with a gap to assume", accept_with_gap),
        ("a blocked with a gap to assume", blocked_with_gap),
        ("a gap to assume that blocks", blocking_gap),
        ("a gap to assume that names nothing", unnamed_gap),
        ("an accept with a rejected assumption", accept_rejecting),
        ("no line for a stated assumption", _valid(items, lines=[])),
        ("one assumption judged twice", _valid(items, lines=[ACCEPTED, ACCEPTED])),
        (
            "a line for an assumption not stated",
            _valid(items, lines=[ACCEPTED, {**ACCEPTED, "assumption": "x.y:z"}]),
        ),
        ("a line with no reason", _valid(items, lines=[{**ACCEPTED, "reason": ""}])),
    ]


@pytest.mark.parametrize("role", ["control", "electrical"])
def test_every_breach_is_refused_by_the_schema_and_by_the_check(role: str) -> None:
    for name, answer in _breaches(role):
        found, outcome = _both(answer, role)
        assert found != [], name
        assert isinstance(outcome, Unavailable), name


def test_the_contract_text_says_how_each_is_written() -> None:
    items = _items("electrical")
    text = contract_text(items, criteria=CRITERIA, not_evaluable="blocking", stated=STATED)
    plain = contract_text(items, criteria=CRITERIA, not_evaluable="blocking")
    assert text.startswith(plain)
    assert '"resolve": "assume"' in text and STATED[0] in text
    assert evaluation_words(text) == []
    none = contract_text(items, criteria=CRITERIA, not_evaluable="blocking", stated=())
    assert "stated none" in none


# --- the record --------------------------------------------------------------------------------


def test_a_defect_to_assume_never_blocks_and_is_left_out_when_absent() -> None:
    with pytest.raises(ValidationError, match="does not block"):
        SpecDefect(finding="no rating", blocking=True, item="1", resolve="assume")
    plain = SpecDefect(finding="no rating", blocking=True, item="1")
    assert "resolve" not in plain.model_dump_json()
    assumable = SpecDefect(finding="no rating", blocking=False, item="1", resolve="assume")
    assert '"resolve":"assume"' in assumable.model_dump_json()


def test_a_pass_owes_no_assumption_and_rejects_none() -> None:
    items = _items("electrical")
    item = _first_criterion_item(items)
    gapped = _result(_both(_gap_on_item(_valid(items, lines=[ACCEPTED]), item), "electrical")[1])
    data = gapped.model_dump(mode="json")
    with pytest.raises(ValidationError):
        ReviewResult.model_validate({**data, "verdict": "pass", "failing_item": None})
    accepted = _result(_both(_valid(items, lines=[ACCEPTED]), "electrical")[1])
    rejected = accepted.model_dump(mode="json")
    rejected["assumptions"] = [REJECTED]
    with pytest.raises(ValidationError):
        ReviewResult.model_validate(rejected)


def test_a_review_with_no_assumption_writes_no_assumption_field() -> None:
    items = _items("electrical")
    plain = _valid(items, lines=[])
    del plain["assumptions"]
    result = _result(_both(plain, "electrical", on=False)[1])
    assert "assumptions" not in result.model_dump_json()
    assert "resolve" not in result.model_dump_json()


# --- the rubric --------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ROLES)
def test_the_rubric_given_is_the_promoted_one_with_one_section_more(role: str) -> None:
    promoted = load_rubric(REPO / "knowledge", role)
    given = with_assumptions(promoted)
    assert given.text.replace(ASSUMPTIONS_SECTION, "", 1) == promoted.text
    assert given.text.index(ASSUMPTIONS_SECTION) < given.text.index("## 1. Acceptance criteria")
    assert given.items == promoted.items and given.kind == "paired"
    assert given.sha256 == hashlib.sha256(given.text.encode("utf-8")).hexdigest()
    assert given.sha256 != promoted.sha256
    assert check_rubric(given.text) == promoted.items
    assert generalist_of(given).items == generalist_of(promoted).items


def test_the_section_says_nothing_a_rubric_must_not() -> None:
    assert evaluation_words(ASSUMPTIONS_SECTION) == []


@pytest.mark.parametrize("role", ROLES)
def test_each_rule_the_section_names_is_one_the_rubric_has(role: str) -> None:
    text = load_rubric(REPO / "knowledge", role).text.casefold()
    for rule in ("missing input", "blocking specification defect", "not evaluable", "reject wins"):
        assert rule in ASSUMPTIONS_SECTION.casefold(), rule
        assert rule in text, (role, rule)


# --- the reviewer classes each assumption before judging it --------------------------------------


def test_the_schema_asks_each_line_for_its_class() -> None:
    items = _items("electrical")
    schema = verdict_schema(
        items,
        criteria=CRITERIA,
        scan_hits=(),
        not_evaluable="blocking",
        assumptions=True,
        stated=STATED,
    )
    line = schema["properties"][WRAPPER]["properties"]["assumptions"]["items"]
    assert "classed_as" in line["required"]
    assert line["properties"]["classed_as"]["enum"] == [
        "input",
        "result",
        "limit",
        "threshold",
        "evidence",
    ]
    assert _both(_valid(items, lines=[ACCEPTED]), "electrical")[0] == []
    unclassed = {k: v for k, v in ACCEPTED.items() if k != "classed_as"}
    assert _both(_valid(items, lines=[unclassed]), "electrical")[0] != []


@pytest.mark.parametrize("classed", ["result", "limit", "threshold", "evidence"])
def test_an_accepted_line_classed_other_than_an_input_is_refused_by_code(classed: str) -> None:
    items = _items("electrical")
    answer = _valid(items, lines=[{**ACCEPTED, "classed_as": classed}])
    outcome = _both(answer, "electrical")[1]
    assert isinstance(outcome, Unavailable)
    assert "only an input" in outcome.detail


def test_the_reviewer_s_section_asks_the_class_first_and_bounds_a_deferred_measurement() -> None:
    from physgate.reviewers.rubric import ASSUMPTIONS_SECTION

    text = " ".join(ASSUMPTIONS_SECTION.split())
    assert "classify it first" in text
    assert "never for a figure of the work's own" in text
    assert "every assumption standing in for a result" not in text
