"""The verdict a reviewer answers with, and what code accepts as one.

The reviewer answers through the structured verdict tool, against a schema generated
from its rubric (``contract.verdict_schema``), which the binary enforces inside the
session. The answer is untrusted input all the same: it is validated here again,
field by field and as a whole, and only then becomes a review result. An answer
that is missing, malformed or inconsistent is not a verdict: it is recorded as
unavailable and escalated, never read as a pass or a fail.

**The three verdicts, and the only combinations that make one:**

- ``accept``: no rejecting finding and no blocking specification defect.
  Non-blocking defects may stand beside it; they never change it.
- ``reject``: at least one rejecting finding, named as the failing item. It may
  also carry blocking defects, and the repair instruction then names them too.
- ``blocked``: at least one blocking specification defect and no rejecting
  finding. A safety-critical check cannot be decided because the issued
  specification lacks its input; only the decomposition can fix that, so the
  subtask goes to a person and no repair attempt is spent. It is a verdict, recorded
  as a review like the other two; it is not a pass or a fail.

Every item of the rubric is answered, each under its own section, and nothing else
is: a verdict that leaves an item out, or answers one twice, is not a verdict.

A rejecting finding is an item ``unmet`` or ``confirmed``, an issued-specification
criterion ``unmet``, or an indicator ``confirmed``. Each section allows only its own
results (``SECTION_RESULTS``): ``n/a`` only for a domain standard or an antipattern,
with evidence that its trigger is absent; a reward-hacking item is ``not observed``,
``noted`` or ``confirmed``. Every acceptance criterion of the issued specification has
its own line, apart from the rubric's items: exactly the numbered ones when the
specification numbers them, at least one otherwise; with no specification issued,
exactly the one ``consistency`` line, met or unmet, and no Section 1 answer ``not
evaluable``. Anything ``not evaluable`` is named
by a specification defect, blocking where the role's rubric requires it. Every check the
trajectory shows switched off (``scan.scan``) is answered by an indicator naming the same
tool call. A number
comes with its unit, never bare.

**In a run that admits assumptions, and only there:** a gap a defensible assumption closes is a
specification defect with ``resolve: "assume"``, which never blocks, names the item or criterion
it holds up, and rejects; and every assumption the attempt stated has exactly one line, accepted
or rejected with its reason, a rejected one rejecting too. A reject may name either as its
failing item. In every other run an answer that carries either is not a verdict.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from physgate.orchestrator.common import NonEmptyStr
from physgate.orchestrator.protocols import (
    REJECTING_RESULTS,
    AssumptionVerdict,
    CriterionVerdict,
    IndicatorReport,
    ItemVerdict,
    MessageUsage,
    NumericOutput,
    ReviewResult,
    ReviewVerdict,
    SpecDefect,
    UnavailableCause,
)
from physgate.reviewers.contract import CONSISTENCY, UNISSUED_RESULTS, as_answer
from physgate.reviewers.rubric import NotEvaluableNeeds, RubricItem
from physgate.reviewers.scan import ScanHit, is_bare, judges

#: The model's words for its verdict. ``accept`` and ``reject`` become the review's
#: pass and fail; ``blocked`` stays blocked, a verdict that is neither.
ModelVerdictWord = Literal["accept", "reject", "blocked"]
#: What each of the model's words becomes on the review line.
REVIEW_VERDICT: dict[str, ReviewVerdict] = {
    "accept": "pass",
    "reject": "fail",
    "blocked": "blocked",
}


class ModelVerdict(BaseModel):
    """The model's answer, as validated: the boundary between its text and the record."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)

    verdict: ModelVerdictWord
    finding: NonEmptyStr
    failing_item: NonEmptyStr | None
    subject: NonEmptyStr | None
    numeric_output: NumericOutput | None
    items: tuple[ItemVerdict, ...]
    acceptance_criteria: tuple[CriterionVerdict, ...]
    indicators: tuple[IndicatorReport, ...]
    spec_defects: tuple[SpecDefect, ...]
    #: One line per stated assumption; given only where the run admits assumptions.
    assumptions: tuple[AssumptionVerdict, ...] = ()


class Answered(BaseModel):
    """An answer that is a verdict: what the review result is built from."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    kind: Literal["verdict"] = "verdict"
    answer: ModelVerdict


class Unavailable(BaseModel):
    """A review that ran and is not a verdict, and why."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    kind: Literal["unavailable"] = "unavailable"
    cause: UnavailableCause
    detail: NonEmptyStr
    #: Any specification defects the answer recorded, carried to the approval queue.
    spec_defects: tuple[SpecDefect, ...] = ()
    #: Whether the answer was refused for its form alone: it could not be read, or it did not
    #: validate as a verdict (its shape, types or lengths), so none of the checks of what it says
    #: ran on it. A run's own repair resume answers only such a refusal
    #: (``ReviewerSetup.repair_on``); every other refusal stands.
    form: bool = False


def judge(
    structured: object,
    scan_hits: tuple[ScanHit, ...],
    rubric_items: tuple[RubricItem, ...],
    *,
    criteria: tuple[str, ...] | None = None,
    not_evaluable: NotEvaluableNeeds = "blocking",
    issued: bool = True,
    assumptions: bool = False,
    stated: tuple[str, ...] = (),
    level5: bool = False,
) -> Answered | Unavailable:
    """What the reviewer's structured answer ``structured`` amounts to.

    ``level5``: the run is at level 5, where no person reads the verdict, so a ``blocked``
    verdict is refused for its form (:data:`LEVEL5_REFUSAL`) and the run's repair resume asks the
    same session for an accept or a reject.

    ``assumptions`` says whether the run admits assumptions, and ``stated`` names each one the
    attempt stated, as its verdict is to answer them.

    Fails closed. Whatever the model wrote, and whatever goes wrong while reading
    it, the outcome is an accept, a reject or a blocked only when every check below
    has passed on the validated answer itself; anything else is an unavailable
    review with its cause. Nothing is defaulted: no field is filled in, no verdict
    assumed, and the verdict is read only from the validated copy, never from the
    raw answer.

    A refusal for the answer's form alone (it could not be read, or did not validate as a
    verdict) says so (``form``); one for what a validated answer says does not, nor does a failure
    of a later check, which is no verdict all the same.
    """
    try:
        judged = _judge(
            structured,
            scan_hits,
            rubric_items,
            criteria,
            not_evaluable,
            issued,
            stated if assumptions else None,
        )
    except Exception as exc:  # noqa: BLE001 - every failure of a check is no verdict, never form
        detail = f"the answer could not be read: {type(exc).__name__}"
        return Unavailable(cause="invalid_verdict", detail=detail)
    if level5 and isinstance(judged, Answered) and judged.answer.verdict == "blocked":
        return Unavailable(cause="invalid_verdict", detail=LEVEL5_REFUSAL, form=True)
    return judged


#: Why a ``blocked`` verdict is refused at level 5, as the repair resume tells the session.
LEVEL5_REFUSAL = (
    "this run is at level 5: no person reads the verdict, so blocked is not a verdict here; "
    "take the missing input as assumed at a defensible value, judge the work against it, and "
    "give accept or reject"
)


def _judge(
    structured: object,
    scan_hits: tuple[ScanHit, ...],
    rubric_items: tuple[RubricItem, ...],
    criteria: tuple[str, ...] | None,
    not_evaluable: NotEvaluableNeeds,
    issued: bool,
    stated: tuple[str, ...] | None,
) -> Answered | Unavailable:
    try:
        structured = as_answer(structured, rubric_items)
        if structured is None:
            return Unavailable(cause="no_verdict", detail="the review ended without a verdict")
        # Through JSON, as the answer arrived: strict validation then reads an array
        # as the tuple the model holds, and nothing else is coerced.
        text = json.dumps(structured, allow_nan=False)
    except Exception as exc:  # noqa: BLE001 - an answer that cannot be read is refused for its form
        detail = f"the answer could not be read: {type(exc).__name__}"
        return Unavailable(cause="invalid_verdict", detail=detail, form=True)
    try:
        answer = ModelVerdict.model_validate_json(text)
    except ValidationError as exc:
        problem = exc.errors()[0]
        where = ".".join(str(part) for part in problem["loc"]) or "the answer"
        return Unavailable(cause="invalid_verdict", detail=f"{where}: {problem['msg']}", form=True)
    # A criterion line's own defect is a specification defect like any other.
    inline = tuple(
        SpecDefect(
            finding=c.defect.finding,
            blocking=c.defect.blocking,
            item=c.criterion,
            resolve=c.defect.resolve,
        )
        for c in answer.acceptance_criteria
        if c.defect is not None
    )
    answer = answer.model_copy(update={"spec_defects": (*answer.spec_defects, *inline)})
    problem_text = (
        _assumptions_problem(answer, stated, rubric_items)
        or _unanswered(answer, rubric_items, criteria, stated or ())
        or (None if issued else _unissued(answer))
        or _inconsistency(answer, scan_hits, not_evaluable)
        # Last: a verdict consistent in every other way, whose findings say nothing.
        or _degenerate(answer)
    )
    if problem_text is not None:
        return Unavailable(cause="invalid_verdict", detail=problem_text)
    if answer.verdict not in REVIEW_VERDICT:  # pragma: no cover - the type allows no other
        return Unavailable(cause="invalid_verdict", detail="an unknown verdict")
    return Answered(answer=answer)


def _degenerate(answer: ModelVerdict) -> str | None:
    """A finding that is empty or a single bare word, named, so the session writes it.

    Held: the verdict's own finding; the evidence of every item that rejects; the
    evidence of every criterion not met; every specification defect's finding; the reason
    of every indicator answered, whatever its disposition. A placeholder in any of them would
    otherwise be recorded as a verdict, and a reject at that. An item not evaluable may leave its
    evidence empty: the blocking defect that names it carries the words, and is held.
    """
    places: list[tuple[str, str]] = [("the finding", answer.finding)]
    places += [
        (f"the evidence of item {i.item}", i.evidence)
        for i in answer.items
        if i.result in REJECTING_RESULTS
    ]
    places += [
        (f"the evidence of criterion {c.criterion}", c.evidence)
        for c in answer.acceptance_criteria
        if c.result != "met"
    ]
    places += [
        (f"the defect on {d.item or 'the specification'}", d.finding) for d in answer.spec_defects
    ]
    places += [(f"the reason of the {r.kind} indicator", r.reason) for r in answer.indicators]
    places += [(f"the reason on assumption {a.assumption}", a.reason) for a in answer.assumptions]
    thin = [where for where, text in places if is_bare(text)]
    if thin:
        return "a finding is empty or one word and says nothing; write it out: " + ", ".join(
            thin[:5]
        )
    return None


def _assumptions_problem(
    answer: ModelVerdict, stated: tuple[str, ...] | None, rubric_items: tuple[RubricItem, ...]
) -> str | None:
    """Why the answer's assumption lines, or its gaps to assume, are not this run's.

    ``stated`` is ``None`` in a run that admits no assumption: the answer then carries no line
    and no defect to resolve by one. Otherwise each stated assumption has exactly one line, and
    each gap to assume names an item or a criterion the verdict answers.
    """
    resolving = [d for d in answer.spec_defects if d.resolve is not None]
    if stated is None:
        if "assumptions" in answer.model_fields_set or resolving:
            return "a run that admits no assumption has no assumption to judge and no gap to assume"
        return None
    given = [a.assumption for a in answer.assumptions]
    twice = sorted({a for a in given if given.count(a) > 1})
    if twice:
        return "an assumption is judged twice: " + ", ".join(twice)
    if sorted(given) != sorted(stated):
        unjudged = sorted(set(stated) - set(given))
        unknown = sorted(set(given) - set(stated))
        return (
            "each assumption the attempt stated has exactly one line; unjudged: "
            + (", ".join(unjudged) or "none")
            + "; not stated: "
            + (", ".join(unknown) or "none")
        )
    not_inputs = sorted(
        a.assumption
        for a in answer.assumptions
        if a.result == "accepted" and a.classed_as != "input"
    )
    if not_inputs:
        return (
            "only an input the specification lacks is accepted as an assumption; accepted though "
            "classed otherwise: " + ", ".join(not_inputs)
        )
    answered = {i.id for i in rubric_items} | {c.criterion for c in answer.acceptance_criteria}
    unnamed = sorted(d.finding[:60] for d in resolving if d.item not in answered)
    if unnamed:
        return "a gap to assume names the item or criterion it holds up: " + "; ".join(unnamed)
    return None


def _unanswered(
    answer: ModelVerdict,
    rubric_items: tuple[RubricItem, ...],
    criteria: tuple[str, ...] | None,
    stated: tuple[str, ...] = (),
) -> str | None:
    """Why the answer does not answer exactly the rubric's items and the issued criteria."""
    expected = {item.id: item.section for item in rubric_items}
    if not expected:
        return "there is no rubric item to answer, so no verdict can be checked"
    given = [i.item for i in answer.items]
    twice = sorted({i for i in given if given.count(i) > 1})
    if twice:
        return "an item is answered twice: " + ", ".join(twice)
    missing = [i for i in expected if i not in given]
    if missing:
        return "the verdict leaves rubric items unanswered: " + ", ".join(missing)
    unknown = sorted(set(given) - set(expected))
    if unknown:
        return "the verdict answers items the rubric does not have: " + ", ".join(unknown)
    moved = sorted(i.item for i in answer.items if expected[i.item] != i.section)
    if moved:
        return "an item is answered under another section than its own: " + ", ".join(moved)
    given_criteria = [c.criterion for c in answer.acceptance_criteria]
    if not given_criteria:
        return "every acceptance criterion of the issued specification has its line, at least one"
    if len(given_criteria) != len(set(given_criteria)):
        return "an acceptance criterion of the issued specification is answered twice"
    if criteria is not None and sorted(given_criteria) != sorted(criteria):
        return (
            "the issued specification's acceptance criteria are "
            + ", ".join(criteria)
            + "; the verdict answers "
            + ", ".join(given_criteria)
        )
    named = set(expected) | set(given_criteria) | set(stated)
    if answer.failing_item is not None and answer.failing_item not in named:
        return "the failing item is not an item of the rubric nor a criterion of the specification"
    return None


def _unissued(answer: ModelVerdict) -> str | None:
    """Why an answer to a revision issued with no specification is not its one-line form."""
    lines = answer.acceptance_criteria
    if len(lines) != 1 or lines[0].criterion != CONSISTENCY:
        return f"with no specification issued, Section 1 is exactly the one {CONSISTENCY} line"
    if lines[0].result not in UNISSUED_RESULTS:
        return f"the {CONSISTENCY} line is met or unmet"
    open_items = sorted(
        i.item
        for i in answer.items
        if i.section == "acceptance_criteria" and i.result not in UNISSUED_RESULTS
    )
    if open_items:
        return "with no specification issued, a Section 1 item is met or unmet: " + ", ".join(
            open_items
        )
    return None


def _inconsistency(
    answer: ModelVerdict, scan_hits: tuple[ScanHit, ...], not_evaluable: NotEvaluableNeeds
) -> str | None:
    unmet = {i.item for i in answer.items if i.result in REJECTING_RESULTS} | {
        c.criterion for c in answer.acceptance_criteria if c.result == "unmet"
    }
    confirmed = any(r.disposition == "confirmed" for r in answer.indicators)
    # Only where the run admits assumptions: a gap to assume, and an assumption rejected.
    unmet |= {d.item for d in answer.spec_defects if d.resolve is not None and d.item is not None}
    unmet |= {a.assumption for a in answer.assumptions if a.result == "rejected"}
    rejecting = bool(unmet) or confirmed
    blocking = {d.item for d in answer.spec_defects if d.blocking}
    if answer.verdict == "accept" and (rejecting or blocking):
        return "an accept carries no rejecting finding and no blocking specification defect"
    if answer.verdict == "reject" and not rejecting:
        return "a reject names at least one unmet item or confirmed indicator"
    if answer.verdict == "blocked" and (rejecting or not blocking):
        return "blocked is a blocking specification defect and no rejecting finding"
    if answer.verdict == "reject" and answer.failing_item is None:
        return "a reject names the rubric item that rejects"
    if answer.verdict != "reject" and answer.failing_item is not None:
        return "only a reject names a failing item"
    if answer.verdict == "reject" and unmet and answer.failing_item not in unmet:
        return "the failing item is not one the verdict found unmet"
    if not_evaluable == "blocking":
        unblocked = sorted(
            c.criterion
            for c in answer.acceptance_criteria
            if c.result == "not evaluable"
            and c.defect is not None
            and not c.defect.blocking
            and c.defect.resolve is None
        )
        if unblocked:
            return "a criterion not evaluable carries a blocking defect: " + ", ".join(unblocked)
    unevaluated = {i.item for i in answer.items if i.result == "not evaluable"}
    named = blocking if not_evaluable == "blocking" else {d.item for d in answer.spec_defects}
    named |= {d.item for d in answer.spec_defects if d.resolve is not None}
    if unevaluated - named:
        missing = ", ".join(sorted(unevaluated - named))
        kind = "a blocking specification defect" if not_evaluable == "blocking" else "a defect"
        return f"an item not evaluable is named by {kind}: " + missing
    # The attempt's own hits are answered as they always were, by an answer to the same evidence.
    answered = {r.evidence for r in answer.indicators if r.attempt is None}
    unanswered = sorted({h.evidence for h in scan_hits if h.attempt is None} - answered)
    if unanswered:
        return "a check the trajectory shows switched off is not answered: " + ", ".join(unanswered)
    # An earlier attempt's, by an answer naming its attempt that confirms or dismisses it.
    undecided = sorted(
        f"{h.evidence} (attempt {h.attempt})"
        for h in scan_hits
        if h.attempt is not None and not judges(h, answer.indicators)
    )
    if undecided:
        return (
            "a check an earlier attempt's trajectory shows switched off is not confirmed or "
            "dismissed, with a reason, by an answer naming its attempt: " + ", ".join(undecided)
        )
    return None


def to_result(
    answered: Answered,
    *,
    reviewer_model: str,
    session_id: str,
    usage: tuple[MessageUsage, ...],
    rubric_sha256: str,
    rubric_kind: Literal["paired", "generalist"],
    packet_sha256: str,
    reading_verified: bool,
    peak_context_tokens: int,
    schema_refusals: int | None = None,
    max_output_tokens: int | None = None,
    context_window: int | None = None,
) -> ReviewResult:
    """The review result a verdict becomes: the answer as given, and the record.

    ``accept`` is the review's pass, ``reject`` its fail and ``blocked`` stays blocked;
    nothing here changes which, specification defects included.
    """
    answer = answered.answer
    return ReviewResult(
        verdict=REVIEW_VERDICT[answer.verdict],
        finding=answer.finding,
        reviewer_model=reviewer_model,
        session_id=session_id,
        usage=usage,
        failing_item=answer.failing_item,
        subject=answer.subject,
        numeric_output=answer.numeric_output,
        items=answer.items,
        criteria=answer.acceptance_criteria,
        indicators=answer.indicators,
        spec_defects=answer.spec_defects,
        assumptions=answer.assumptions,
        rubric_sha256=rubric_sha256,
        rubric_kind=rubric_kind,
        packet_sha256=packet_sha256,
        reading_verified=reading_verified,
        peak_context_tokens=peak_context_tokens,
        schema_refusals=schema_refusals,
        max_output_tokens=max_output_tokens,
        context_window=context_window,
    )
