"""Repair instructions, written by code from the finding that rejected an attempt.

No model phrases a repair instruction: that would be a model deciding what the
next attempt is told, which is routing. The wording is a fixed template per
attempt (ARCH-030). The first rejection returns the finding. Every later one the
budget allows returns the finding, the check that failed and the number it
computed, with its unit. The last attempt the budget allows is not repaired at
all: it goes to the approval queue with every attempt's trajectory. The budget is
the run's own, as its first line records it: five for a run started now, three
for a run that records none.

The text is what an agent reads, so it carries reasons and never identifiers
from the process that built this harness.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from physgate.orchestrator.arbitration import Held, same_value
from physgate.orchestrator.budget import require_within_budget
from physgate.orchestrator.common import NonEmptyStr
from physgate.orchestrator.dispute import DISPUTES_DIR, QUANTITY_MAX, QUANTITY_PATTERN, UNIT_MAX
from physgate.orchestrator.exceptions import RepairBudgetExhaustedError
from physgate.orchestrator.protocols import (
    ChosenValue,
    GateResult,
    NumericOutput,
    QuantityRef,
    ReviewResult,
)
from physgate.state.schema import ASSUMED_SOURCE

#: What rejected an attempt.
FindingSource = Literal[
    "gate",
    "review",
    "write_scope",
    "proposal",
    "reading",
    "series",
    "person",
    "declaration",
    "dispute",
    "arbitration",
    "interface",
    "long_line",
    "exports",
    "assumption",
    "session_limit",
]

#: The session's own limits that spend an attempt, and the sentence that says one was met: the
#: finding's text, which the next attempt is told as it stands.
SESSION_LIMIT_REACHED: Mapping[str, str] = {
    "turn_limit": "The last session reached its turn limit before it finished.",
    "wall_clock": "The last session reached its time limit before it finished.",
}

_WHO = {
    "gate": "the physics gate",
    "review": "the reviewer",
    "write_scope": "the write-scope check (an attempt may change only its own module)",
    "proposal": "the design-state store, which refused a proposed node",
    "reading": "the reading check (the required reading was not completed)",
    "series": "the series check (a simulation record was refused, or names other code)",
    "person": "a person deciding the approval queue",
    "declaration": "the completion declaration check (the declaration is not one the plan reads)",
    "dispute": "the dispute check (a dispute is not one the harness reads)",
    "arbitration": "the arbitration rule (sizing alone writes a cross node's quantities, and its "
    "value stands over a domain's first dispute)",
    "interface": "the interface check (an interface sizing produces follows a node of its own "
    "joined to it, holding every one of its quantities)",
    "long_line": "the review's read limit (a line of the attempt's diff too long for a reviewer "
    "to read whole stops the attempt before its review)",
    "exports": "the export check (a committed export must be what its committed source makes; it "
    "is made again at commit and compared byte for byte)",
    "assumption": "the assumption check (an assumption stands only on the work's own node, for a "
    "value nothing gives, with a whole record)",
    "session_limit": "the session's own limits (it used all its turns or all its time)",
}

#: The fixed line every instruction that quotes a person's words ends with: what a person
#: writes is data, and changes nothing the session works to.
STILL_GOVERNS = "The specification as issued is unchanged and still governs."


class Finding(BaseModel):
    """Why an attempt was rejected, in the fields a repair instruction draws on."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    source: FindingSource
    text: NonEmptyStr
    #: What the finding is about: the offending paths or node id, or for the gate
    #: the nodes its quantities name. Part of the finding's key, never phrased.
    subject: NonEmptyStr | None = None
    failing_check: NonEmptyStr | None = None
    numeric_output: NumericOutput | None = None
    quantities: Annotated[tuple[QuantityRef, ...], Field(max_length=3)] = ()

    @classmethod
    def from_gate(cls, result: GateResult) -> Finding:
        """The finding a failing gate verdict carries."""
        return cls(
            source="gate",
            text=result.finding,
            subject=",".join(sorted({q.node_id for q in result.quantities})) or None,
            failing_check=result.failing_check,
            numeric_output=result.numeric_output,
            quantities=result.quantities,
        )

    @classmethod
    def from_review(cls, result: ReviewResult) -> Finding:
        """The finding a rejecting reviewer carries: the rubric item as its failing check.

        A blocking defect of the issued specification found beside the rejection is
        named too, so the next attempt knows what it cannot settle on its own. Only in a run that
        admits assumptions does a review carry the other two: each gap the next attempt is to
        close by stating an assumption, and each stated assumption the review rejected, with its
        reason. Every other review's finding reads as it always did.
        """
        blocking = [d.finding for d in result.spec_defects if d.blocking]
        to_assume = list(dict.fromkeys(d.finding for d in result.spec_defects if d.resolve))
        rejected = [
            f"{a.assumption}: {a.reason}" for a in result.assumptions if a.result == "rejected"
        ]
        text = result.finding
        if to_assume:
            text += (
                " The issued specification lacks an input a check needs, which a defensible "
                "value can supply: "
                + "; ".join(to_assume)
                + ". State an assumption for each: the quantity on a node of your own under the "
                f'source "{ASSUMED_SOURCE}", with its record (its basis, a one-line reason, the '
                "acceptance test for a measurement deferred, and what it affects)."
            )
        if rejected:
            text += (
                " The reviewer rejected a stated assumption: "
                + "; ".join(rejected)
                + ". Correct it, or replace it with one its basis supports."
            )
        if blocking:
            text += (
                " The issued specification also lacks what a check needs: "
                + "; ".join(blocking)
                + ". Do not supply the missing input yourself, for example by inventing a "
                "value the specification does not give: it goes to a person, with the "
                "decomposition."
            )
        return cls(
            source="review",
            text=text,
            subject=result.subject,
            failing_check=result.failing_item,
            numeric_output=result.numeric_output,
        )

    @classmethod
    def from_arbitration(
        cls, sized: Sequence[tuple[Held, Writer | None]], *, deleting: bool = False
    ) -> Finding:
        """The finding of an attempt rejected because sizing's value stands (level 2).

        ``sized`` is each dispute ruled for sizing, in recorded order, with the subtask and role
        whose write put the held revision (``None`` for a node written before the run). The
        graph's value and that provenance are quoted, never the dispute's reason, and never the
        ``source`` or ``written_by`` sizing wrote: both are a session's text. ``quantities``
        stays empty, as a value held exact can be too large to format as a number. ``deleting``
        gives the words a line written before a dispute could be taken back holds.
        """
        how = _delete if deleting else _withdraw
        lines = [ARBITRATION_HEAD, *(held_line(held, writer) for held, writer in sized)]
        lines.append(f"{ARBITRATION_TAIL}; {how([held for held, _ in sized])}.")
        nodes = sorted({held.position.node_id for held, _ in sized})
        return cls(source="arbitration", text="\n".join(lines), subject=",".join(nodes))

    @classmethod
    def from_session_limit(cls, cause: str | None) -> Finding:
        """The finding of an attempt whose session met its own limit: which one, in fixed words.

        Raises:
            ValueError: ``cause`` is neither the turn limit nor the wall clock.
        """
        text = SESSION_LIMIT_REACHED.get(cause or "")
        if text is None:
            msg = f"no limit of a session's own is named {cause!r}"
            raise ValueError(msg)
        return cls(source="session_limit", text=text, subject=cause)

    def key(self) -> str:
        """A stable key for what was found: who refused, about what, by which check.

        Two attempts rejected for the same unfixed thing have the same key, so a
        run can show an agent spending its budget on one finding without anyone
        comparing prose.
        """
        return f"{self.source}|{self.subject or '-'}|{self.failing_check or '-'}"


if TYPE_CHECKING:
    from physgate.orchestrator.events import ContractRuled

#: The subtask and role whose write put a held revision, as the run's log gives them.
Writer = tuple[str, str]
ARBITRATION_HEAD = (
    "Sizing's value stands. Sizing alone writes the quantities of a cross node, and a dispute is "
    "ruled by a fixed precedence: the physics gate first, then sizing, then a person."
)
ARBITRATION_TAIL = (
    "Work to the value the graph holds. A dispute file left in place disputes its quantity again "
    "on the next attempt, and a quantity disputed again goes to a person"
)


def _dispute_paths(helds: Iterable[Held]) -> list[str]:
    """Each held quantity's dispute file, where its node and name are ones a path takes."""
    return [
        f"{DISPUTES_DIR}/{held.position.node_id}.{held.position.name}.json"
        for held in helds
        if _id(held.position.node_id) and _quantity_name(held.position.name)
    ]


def _withdraw(helds: Sequence[Held]) -> str:
    """How each disputed quantity's file is written again to withdraw it, by path where it is held.

    No tool of a session deletes a dispute's file, so none is told to. The unit to write is the
    one :func:`held_line` shows; where that one would not withdraw the dispute, the text says so.
    """
    paths = _dispute_paths(helds)
    text = (
        f"write {' and '.join(paths) or 'its file'} again with the Write tool, with the value and "
        'unit the graph holds, as given above, and a reason such as "Withdrawn.", to withdraw '
        f"{'it' if len(paths) < 2 else 'them'}"
    )
    # Said once for a name two nodes share.
    notes = dict.fromkeys(note for held in helds if (note := _unit_note(held)) is not None)
    return f"{text} ({'; '.join(notes)})" if notes else text


def _unit_note(held: Held) -> str | None:
    """What to do where a dispute in the unit shown would not state the held value, or ``None``."""
    from physgate.orchestrator.integration_state import unit_shown

    shown = unit_shown(held.position.unit)
    name = quantity_named(held.position.name)
    if shown is None:
        return (
            f"the graph holds {name} in a unit the gate's parser refuses, so its dispute cannot "
            "be withdrawn"
        )
    as_shown = held.position.model_copy(update={"unit": shown})
    if len(shown) <= UNIT_MAX and same_value(as_shown, held.position):
        return None
    return (
        f"for {name}, copy the unit from the node's own file instead, or spell the same unit in "
        f"at most {UNIT_MAX} characters"
    )


def _delete(helds: Sequence[Held]) -> str:
    """The words that stood in place of :func:`_withdraw`'s, for a line that holds them."""
    paths = _dispute_paths(helds)
    if not paths:
        return "delete its file to withdraw it"
    return f"delete {' and '.join(paths)} to withdraw {'it' if len(paths) == 1 else 'them'}"


def _id(node_id: str) -> bool:
    from physgate.orchestrator.integration_state import REFUSED_ID, held

    return held(node_id) != REFUSED_ID


def _quantity_name(name: str) -> bool:
    return len(name) <= QUANTITY_MAX and QUANTITY_PATTERN.fullmatch(name) is not None


def quantity_named(name: str) -> str:
    """A cross node's quantity by name, quoted only where a dispute's path would take it."""
    from physgate.orchestrator import integration_state as render

    return render.q(name) if _quantity_name(name) else "a quantity name the dispute path refuses"


def held_line(held: Held, writer: Writer | None) -> str:
    """One held value, as the graph holds it and where it came from, each part held to its form.

    The renderers are integration's issued state's, imported here and not at the top: that module
    reads the run's lines, which hold findings.
    """
    from physgate.orchestrator import integration_state as render

    position = held.position
    name = quantity_named(position.name)
    where = f"at revision {held.revision} of the graph"
    if writer is None:
        by = f"written before the run began, {where}"
    else:
        subtask = render.held(
            writer[0], render.SUBTASK_PATTERN, render.PLANNED_ID_MAX_LENGTH, render.REFUSED_SUBTASK
        )
        role = render.held(
            writer[1], render.ROLE_PATTERN, render.PLANNED_ID_MAX_LENGTH, render.REFUSED_ROLE
        )
        by = f"written by subtask {subtask} in the {role} role, {where}"
    measure = render.measure(position.value, position.unit)
    node = render.held(position.node_id)
    return f"Node {node}, quantity {name}: the design graph holds {measure}, {by}."


def _number(output: NumericOutput) -> str:
    return f"{output.value:g} {output.unit}"


#: How a quantity a person declared is marked where a repair names it.
DECLARED_MARK = "(declared by the person: fixed, and no role changes it)"


def repair_instruction(
    attempt: int, finding: Finding, declared: Collection[tuple[str, str]] = (), *, budget: int
) -> str:
    """The instruction the next attempt starts from, after ``attempt`` was rejected.

    A quantity the finding names that a person declared (``declared``, each ``(node, name)``)
    is named as fixed at every attempt, so the repair goes to what the role can change.
    ``budget`` is the repair budget the run ran under.

    Raises:
        RepairBudgetExhaustedError: ``attempt`` was the last one; it escalates and
            is not repaired.
    """
    require_within_budget(attempt, budget=budget)
    if attempt == budget:
        msg = "the last attempt is escalated, not repaired"
        raise RepairBudgetExhaustedError(msg, attempt=str(attempt))
    lines = [
        f"Attempt {attempt} of {budget} was rejected by {_WHO[finding.source]}.",
        "",
        f"Finding: {finding.text}",
    ]
    if attempt >= 2:
        check = finding.failing_check or "none named; the rejection came from outside the gate"
        lines.append(f"Failing check: {check}")
        number = (
            _number(finding.numeric_output)
            if finding.numeric_output
            else "none; the check reported no number"
        )
        lines.append(f"Computed value: {number}")
    for q in finding.quantities:
        fixed = (q.node_id, q.name) in declared
        if attempt >= 2 or fixed:
            mark = f" {DECLARED_MARK}" if fixed else ""
            lines.append(f"Quantity: {q.node_id} {q.name} = {q.value:g} {q.unit}{mark}")
    remaining = budget - attempt
    lines += [
        "",
        f"Fix what the finding names. {remaining} "
        f"{'attempts remain' if remaining != 1 else 'attempt remains'} "
        "before this goes to a person for a decision.",
    ]
    return "\n".join(lines)


def quoted(text: str) -> list[str]:
    """``text`` between fences, as data: lines of the instruction, never instructions.

    The fences are made long enough that the text holds neither, so nothing in it can close
    its own quotation; the same text always gets the same fences, so the instruction is
    rebuilt byte for byte from the record.
    """
    width = 3
    while "<" * width in text or ">" * width in text:
        width += 1
    return ["<" * width, text, ">" * width]


def with_standing(text: str, told: str | None) -> str:
    """``text``, then what the last session had been told, quoted whole where it was told anything.

    For the instruction after a session that met its own limit: nothing has answered it.
    """
    if told is None:
        return text
    return "\n".join([text, "", "It had been told this, which still stands:", *quoted(told)])


def limit_instruction(attempt: int, finding: Finding, told: str | None, *, budget: int) -> str:
    """The instruction after ``attempt`` ended on its session's own limit.

    The finding's one plain sentence, then what that session was itself told (``told``), quoted
    whole where it was told anything: no attempt has answered it yet, so it still stands.
    ``budget`` is the repair budget the run ran under.

    Raises:
        RepairBudgetExhaustedError: ``attempt`` was the last one; it escalates.
    """
    require_within_budget(attempt, budget=budget)
    if attempt == budget:
        msg = "the last attempt is escalated, not repaired"
        raise RepairBudgetExhaustedError(msg, attempt=str(attempt))
    lines = [with_standing(finding.text, told), ""]
    remaining = budget - attempt
    lines.append(
        f"{remaining} {'attempts remain' if remaining != 1 else 'attempt remains'} "
        "before this goes to a person for a decision."
    )
    return "\n".join(lines)


def person_repair_instruction(
    attempt: int, note: str, finding: Finding | None, *, budget: int
) -> str:
    """The instruction the next attempt starts from, after a person rejected ``attempt``.

    A fixed template: the reviewer's finding when a review rejected the attempt, then the
    person's note, each quoted as data, then the line that nothing quoted changes the
    specification. No model phrases any of it. ``budget`` is the repair budget the run ran
    under.

    Raises:
        RepairBudgetExhaustedError: ``attempt`` was the last one; a person's reject then ends
            the subtask, and there is no next attempt to instruct.
    """
    require_within_budget(attempt, budget=budget)
    if attempt == budget:
        msg = "the last attempt is not repaired"
        raise RepairBudgetExhaustedError(msg, attempt=str(attempt))
    lines = [f"Attempt {attempt} of {budget} was rejected by {_WHO['person']}.", ""]
    if finding is not None:
        lines += [f"The rejection by {_WHO[finding.source]} found:", *quoted(finding.text), ""]
    lines += ["A person wrote:", *quoted(note), "", STILL_GOVERNS]
    remaining = budget - attempt
    lines += [
        "",
        f"Fix what the finding names. {remaining} "
        f"{'attempts remain' if remaining != 1 else 'attempt remains'} "
        "before this goes to a person for a decision.",
    ]
    return "\n".join(lines)


#: The fixed lines a fix's instruction ends with: what the fix may not do, and that it is final.
NO_INPUT_SUPPLIED = "Do not supply an input it lacks."
LAST_ATTEMPT = "This is the last attempt."


def fix_instruction(attempt: int, finding: str, lacking: tuple[str, ...], note: str) -> str:
    """The instruction the one fix a person ordered starts from, after the review of ``attempt``.

    A fixed template: the review's finding and each blocking defect it named, then the person's
    note, each quoted as data, then the lines that the issued specification still governs and
    that this is the last attempt. No model phrases any of it, and nothing of the earlier
    session's trajectory is in it: the worktree holds what was done.
    """
    lines = [f"The review of attempt {attempt} blocked.", "", "The review found:", *quoted(finding)]
    for defect in lacking:
        lines += ["", "It names what the specification lacks:", *quoted(defect)]
    lines += [
        "",
        "A person asked for one attempt to fix it and wrote:",
        *quoted(note),
        "",
        f"{STILL_GOVERNS} {NO_INPUT_SUPPLIED}",
        LAST_ATTEMPT,
    ]
    return "\n".join(lines)


#: The fixed opening of an order a person gave by choosing sizing's value on an arbitration item.
CHOSE_SIZING = (
    "disputed a value of a cross node, and a person chose sizing's value. Sizing alone writes the "
    "quantities of a cross node."
)


def _standing(sized: Sequence[tuple[Held, Writer | None]]) -> list[str]:
    """The values that stand, each as the graph holds it and who wrote it, quoted as data."""
    one = len(sized) == 1
    head = (
        "The value that stands, as the design graph holds it:"
        if one
        else "The values that stand, as the design graph holds them:"
    )
    return [head, *quoted("\n".join(held_line(held, writer) for held, writer in sized)), ""]


def chose_sizing_retry_instruction(
    attempt: int,
    sized: Sequence[tuple[Held, Writer | None]],
    note: str | None,
    *,
    budget: int,
    deleting: bool = False,
) -> str:
    """The next attempt's instruction after a person chose sizing's value on ``attempt``'s dispute.

    A fixed template: the graph's value of each quantity the item ruled above the gate and who
    wrote it, never the dispute's reason or the words sizing typed beside its value, then the
    person's note when there is one, each quoted as data. No model phrases any of it. ``budget``
    is the repair budget the run ran under. ``deleting`` gives the words the order had before a
    dispute could be taken back, only to measure a choice taken then.

    Raises:
        RepairBudgetExhaustedError: ``attempt`` was the last one; the choice orders the fix then.
    """
    require_within_budget(attempt, budget=budget)
    if attempt == budget:
        msg = "the last attempt is not retried; choosing sizing orders the fix"
        raise RepairBudgetExhaustedError(msg, attempt=str(attempt))
    lines = [f"Attempt {attempt} of {budget} {CHOSE_SIZING}", "", *_standing(sized)]
    if note is not None:
        lines += ["A person wrote:", *quoted(note), ""]
    remaining = budget - attempt
    value = "value" if len(sized) == 1 else "values"
    how = _delete if deleting else _withdraw
    lines += [
        f"Work to the {value} the graph holds; {how([h for h, _ in sized])}. A dispute file "
        "left in place disputes its quantity again on the next attempt, and a quantity disputed "
        "again goes to a person.",
        STILL_GOVERNS,
        "",
        f"{remaining} {'attempts remain' if remaining != 1 else 'attempt remains'} before this "
        "goes to a person for a decision.",
    ]
    return "\n".join(lines)


def chose_sizing_fix_instruction(
    attempt: int,
    sized: Sequence[tuple[Held, Writer | None]],
    note: str | None,
    *,
    budget: int,
    deleting: bool = False,
) -> str:
    """The one fix's instruction after a person chose sizing's value on the last attempt's dispute.

    The same quotation as the retry's, then that the fix may not supply an input it lacks and is
    the subtask's last attempt. ``budget`` is the repair budget the run ran under, and
    ``deleting`` as for the retry's.
    """
    it = "it" if len(sized) == 1 else "them"
    lines = [
        f"Attempt {attempt} of {budget}, the subtask's last, {CHOSE_SIZING}",
        "",
        *_standing(sized),
    ]
    if note is not None:
        lines += [f"A person ordered one attempt to work to {it}, and wrote:", *quoted(note), ""]
    else:
        lines += [f"A person ordered one attempt to work to {it}.", ""]
    value = "value" if len(sized) == 1 else "values"
    how = _delete if deleting else _withdraw
    lines += [
        f"Work to the {value} the graph holds; {how([h for h, _ in sized])}. A dispute left "
        "in place goes to a person again, and choosing sizing's value then ends the subtask.",
        f"{STILL_GOVERNS} {NO_INPUT_SUPPLIED}",
        LAST_ATTEMPT,
    ]
    return "\n".join(lines)


#: Where an item id the queue's id pattern refuses would be quoted.
REFUSED_ITEM = "(an item id the queue's id pattern refuses)"
#: An item id as the queue mints one: plain identifiers, joined (``queue.item_id_for``).
ITEM_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


def arbitration_value_instruction(chosen: Sequence[ChosenValue], wrapped: str | None) -> str:
    """Sizing's closing pass's instruction while a person's choice of the domain's value waits.

    A fixed template: each chosen ``{value, unit}`` as the dispute typed it, by node and quantity,
    with the item and the subtask it was chosen for, each part held to its form; then what the
    attempt would otherwise be told, quoted as data. Never the dispute's reason.
    """
    from physgate.orchestrator import integration_state as render

    def line(value: ChosenValue) -> str:
        position = value.position
        name = (
            render.q(position.name)
            if _quantity_name(position.name)
            else "a quantity name the dispute path refuses"
        )
        item = render.held(value.item_id, ITEM_PATTERN, 2 * 128 + 8, REFUSED_ITEM)
        subtask = render.held(
            value.subtask_id,
            render.SUBTASK_PATTERN,
            render.PLANNED_ID_MAX_LENGTH,
            render.REFUSED_SUBTASK,
        )
        return (
            f"Node {render.held(position.node_id)}, quantity {name}: "
            f"{render.measure(position.value, position.unit)}, chosen on queue item {item} for "
            f"subtask {subtask}."
        )

    k = len(chosen)
    lines = [
        f"A person chose a domain's value over sizing's for {k} "
        f"{'quantity' if k == 1 else 'quantities'} of cross nodes. Each is a fixed input of this "
        "pass: write it into its node as given, value and unit. The domain's work waits for this "
        "pass to merge, and is judged again against the graph it leaves.",
        "",
        "The values chosen:",
        *quoted("\n".join(line(value) for value in chosen)),
    ]
    if wrapped is not None:
        lines += ["This attempt also starts from:", *quoted(wrapped)]
    lines.append("The specification as issued otherwise still governs.")
    return "\n".join(lines)


#: How a module joins an interface, in the graph's own terms: the edge a contract clause reads
#: (``contracts.clause.joined``), and what every node so joined is held to.
JOIN_HOW = (
    "in a node of this module's own (never the interface node, which no session writes), list "
    "the interface's id in the node's \"constrains\" array, and carry there every one of the "
    "interface's quantities under the same name, as the interface holds it. A node whose "
    '"constrains" names an interface is held to all of that interface\'s quantities.'
)


def interfaces_named(ids: Sequence[str]) -> str:
    """``interface "a"``, or ``interfaces "a" and "b"``, each id held to the store's pattern."""
    from physgate.orchestrator import integration_state as render

    held = [render.held(i) for i in ids]
    if len(held) == 1:
        return f"interface {held[0]}"
    return f"interfaces {', '.join(held[:-1])} and {held[-1]}"


def conform_clause(
    ruling: ContractRuled,
    nodes: Sequence[str],
    unjoined: bool,
    writers: dict[int, Writer | None],
) -> str:
    """One clause the reopened module fails, as the ruling held it, each part held to its form.

    The interface's value, then each of the module's failing nodes, by revision and writer.

    ``nodes`` are the module's joined nodes that fail the clause, ``unjoined`` whether the module
    is not joined to the interface, and ``writers`` who wrote each found value's revision.
    """
    from physgate.orchestrator import integration_state as render

    where = f"Interface {render.held(ruling.conflict.interface)}"
    name, wanted = ruling.conflict.quantity, ruling.wanted
    if name is None or wanted is None:
        return f"{where} has no quantity, and this module is not joined to it."
    named = render.q(name) if _quantity_name(name) else "a quantity name the dispute path refuses"
    measure = render.measure(wanted.position.value, wanted.position.unit)
    parts = [
        f"{where}, quantity {named}: the interface holds {measure} (fixed at decomposition, "
        f"revision {wanted.revision})"
    ]
    carried = {value.position.node_id: value for value in ruling.found}
    for node in nodes:
        found = carried.get(node)
        if found is None:
            parts.append(f"node {render.held(node)} does not carry it")
            continue
        writer = writers.get(found.revision)
        by = (
            "written before the run began"
            if writer is None
            else "written by subtask "
            + render.held(
                writer[0],
                render.SUBTASK_PATTERN,
                render.PLANNED_ID_MAX_LENGTH,
                render.REFUSED_SUBTASK,
            )
            + " in role "
            + render.held(
                writer[1], render.ROLE_PATTERN, render.PLANNED_ID_MAX_LENGTH, render.REFUSED_ROLE
            )
        )
        held = render.measure(found.position.value, found.position.unit)
        parts.append(f"node {render.held(node)} holds {held} (revision {found.revision}, {by})")
    if unjoined:
        parts.append("this module is not joined to it")
    return "; ".join(parts) + "."


def contract_conform_instruction(
    item_id: str,
    attempt: int,
    clauses: Sequence[str],
    note: str | None,
    joins: Sequence[str] = (),
) -> str:
    """The reopened attempt's instruction: each clause its module fails, and the person's note.

    A fixed template, each part quoted as data; never a session's words, nor a node's free-text
    provenance. ``attempt`` is the one the module merged at. ``joins`` are the interfaces the
    module is not joined to: the instruction names each and the edge that joins it, since a
    clause reads only a joined node and values alone never join one.
    """
    from physgate.orchestrator import integration_state as render

    item = render.held(item_id, ITEM_PATTERN, 2 * 128 + 8, REFUSED_ITEM)
    lines = [
        "A person kept the other module's work on the failed interface contract of queue item "
        f"{item}, and reopened this module, merged at attempt {attempt}, to conform to the "
        "interface. The interfaces are fixed at decomposition. Write each value below into this "
        "module's node, as the interface holds it.",
    ]
    if joins:
        named = interfaces_named(joins)
        lines.append(
            f"This module is not joined to {named}, so the contract reads none of its nodes. "
            f"Join it{' to each' if len(joins) > 1 else ''}: {JOIN_HOW}"
        )
    lines += [
        "",
        "The clauses this module fails:",
        *quoted("\n".join(clauses)),
    ]
    if note is not None:
        lines += ["The person's note:", *quoted(note)]
    lines.append("The specification as issued otherwise still governs.")
    return "\n".join(lines)


def sign_off_fix_instruction(item_id: str, attempt: int, values: str, note: str) -> str:
    """The instruction the one fix a person ordered by rejecting a sign-off item starts from.

    A fixed template: the values the person did not sign, as the item showed them, and the
    person's note, each quoted as data, then the lines that the issued specification still
    governs and that this is the module's one such fix. ``attempt`` is the one the module merged
    at; ``values`` is the item's rendering of every value its sign-off binds, with their digest.
    No model phrases any of it, and nothing of an earlier session's trajectory is in it.
    """
    from physgate.orchestrator import integration_state as render

    item = render.held(item_id, ITEM_PATTERN, 2 * 128 + 8, REFUSED_ITEM)
    lines = [
        f"A person did not sign this module's values on queue item {item}, and ordered one fix "
        f"of the module, merged at attempt {attempt}. The values the person did not sign:",
        *quoted(values),
        "",
        "The person wrote:",
        *quoted(note),
        "",
        f"{STILL_GOVERNS} {NO_INPUT_SUPPLIED}",
        "This is the module's one fix after a rejected sign-off. If it merges, a person is asked "
        "to sign its values again.",
    ]
    return "\n".join(lines)
