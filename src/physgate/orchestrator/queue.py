"""The approval queue: what a person decides, with what they need to decide it.

Two append-only files per run. The items file is written only by the
orchestrator, between sessions. An item carries the five things ARCH-130
names: the decision required, the artefact diff, the finding that triggered it,
the most relevant quantities (at most three), and a link to every trajectory
involved.

A person's decision goes into its own file, because a person decides while a
session may be running. The items file is put back by the hook layer if it
changes during a session; the decisions file is only refused to the session's
tools, so a decision appended by ``physgate queue resolve`` meanwhile stands.
Each decision names an open item. Nothing is ever edited, so the two files say
what was asked, what was decided, and when. Every decision is written by one
function, :func:`record_decision`, under a lock on the decisions file, so two
people deciding at once cannot both find an item open.

The item's wording is a template filled by code. The queue is where a model
would be most tempting, since it is prose for a person, and there is none.

**Reading is not writing.** :class:`ApprovalQueue` is the one writer: opening it
creates the files it writes and cuts a torn final line. Anything that only reads
(``physgate queue list``, the operator UI) goes through :func:`read_queue` and
:func:`queue_listing`, which create nothing and cut nothing, and hold every line
to exactly the rules the writer holds it to, through the same parser.
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import stat
import time
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_serializer,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from physgate.orchestrator.arbitration import Held, Standing
from physgate.orchestrator.common import (
    NonEmptyStr,
    Timestamp,
    first_problem,
    utc_stamp,
)

# Exported: the clock a decision's time is written by is the one the UI stamps a view with.
from physgate.orchestrator.common import utc_now as utc_now
from physgate.orchestrator.escalation import CONFIDENCE_FLOOR, Decision
from physgate.orchestrator.events import (
    ContractRuled,
    ContractTested,
    ContractValue,
    DecisionTaken,
    DesignReviewRan,
    Event,
    LeftoverRead,
    OsLayerChecked,
    Position,
    SessionEnded,
    StageEntered,
    SubtaskReopened,
    parse_events,
    read_jsonl,
)
from physgate.orchestrator.exceptions import (
    CorruptEventLogError,
    OrchestratorError,
    QueueError,
    StaleViewError,
)
from physgate.orchestrator.plan import Component, PartNumber, PieceCount, QuantityName
from physgate.orchestrator.protocols import (
    MAX_STATED,
    REJECTING_RESULTS,
    GateResult,
    IndicatorKind,
    QuantityRef,
    SpecDefect,
    StatedAssumption,
)
from physgate.orchestrator.repair import Finding, Writer, held_line
from physgate.orchestrator.sign_off import SignOffReject
from physgate.orchestrator.trajectory import Seal, seal
from physgate.reviewers.scan import ScanHit
from physgate.state import operator_problem
from physgate.state.exceptions import RecordMovedError
from physgate.state.held_file import HeldFile
from physgate.state.schema import NodeIdKey
from physgate.state.write_account import (
    ACCOUNT_NAME,
    Completed,
    Entry,
    WriteAccount,
    account_of,
    read_account,
)

#: The queue's sources (ARCH-130); a blocked review and one with no verdict are kept apart,
#: and a subtask the escalation decision sent to a person while it had attempts left is its
#: own source: no rule forced it there, a backend's answer or its confidence did (ARCH-131).
#: ``drawing_release`` and ``bom_line`` are the two sources no run raises. A command lists a
#: drawing's item after its run has ended, for the signature a drawing is not released without
#: (ARCH-110); another lists one item for each line of the bill of materials that failed its
#: check, for the person who decides whether it goes back to the electrical role (ARCH-120).
QueueSource = Literal[
    "gate_escalation",
    "repair_budget_exhausted",
    "review_unavailable",
    "review_blocked",
    "arbitration",
    "escalation_decision",
    "contract",
    "plan_review",
    "parts",
    "sign_off",
    "drawing_release",
    "bom_line",
]

#: The sources whose items a command lists after a run's end, and that no run raises or acts on.
AFTER_RUN_SOURCES: frozenset[QueueSource] = frozenset({"drawing_release", "bom_line"})


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item_id: NonEmptyStr
    ts: Timestamp


#: What approving an item does: merge the attempt it names, release the run its plan's review
#: holds, sign the values a sign-off item shows (ARCH-130), or record the decision only.
OnApprove = Literal["merge_attempt", "release", "sign", "record_only"]
#: What rejecting an item does: start the next attempt from the note, order the one fix a
#: blocked review gets, end the subtask, end the run its plan's review holds, order the one fix
#: of a module whose sign-off item it is (ARCH-130), or record only.
OnReject = Literal["retry", "fix", "end_subtask", "end_run", "reopen_fix", "record_only"]
#: Why approving an item records only. ``gate``, ``change_check`` and ``reading``: an automated
#: check refused the attempt, and a person overrides the reviewer alone. ``session_limit``: the
#: attempt's session met its own limit, so its work was never judged. ``indicator_in_history``:
#: a review of some attempt of the subtask confirmed a reward-hacking indicator.
#: ``scan_hit``: the scan that runs before review found one, and no review judged it.
#: ``source``: the item's source is not one an approve merges from (an integration failure, an
#: arbitration). ``legacy``: the item was written before items said what a verb does.
WhyRecordOnly = Literal[
    "gate",
    "change_check",
    "reading",
    "session_limit",
    "indicator_in_history",
    "scan_hit",
    "source",
    "legacy",
]
Sha1 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
#: What choosing a position does: order the next attempt to the graph's value, order the one fix
#: to it, end the subtask, resize (the subtask waits for sizing's closing pass, ordered to write
#: the domain's value, then returns to the gate), reopen the other module of a failed contract, or
#: record the decision only; or, on a part's item, declare (the part is one the person has or
#: makes, and what they stated of it is fixed) or find (it is sourced and sized as before).
OnChoose = Literal[
    "retry", "fix", "end_subtask", "resize", "reopen", "record_only", "declare", "find"
]
#: The positions each kind of item offers, in the order the item states them: an arbitration's
#: sizing (the graph's value stands) and domain (the disputing subtask's); a failed contract's
#: producer and consumer (whose merged work stands); a part's have, make and find (ARCH-122).
#: No other kind offers any.
POSITIONS: Mapping[QueueSource, tuple[Position, ...]] = {
    "arbitration": ("sizing", "domain"),
    "contract": ("producer", "consumer"),
    "parts": ("have", "make", "find"),
}


class ConfirmedIndicator(BaseModel):
    """A reward-hacking indicator a review of the subtask confirmed: which attempt, which kind."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    attempt: Annotated[int, Field(ge=1)]
    kind: IndicatorKind
    #: The module's round whose attempt it was, on an indicator an earlier round's subtask
    #: confirmed before a person's restart put another in its place: 1 for the module's first
    #: subtask. Left out of every other indicator, which is the present round's.
    round: Annotated[int, Field(ge=1)] | None = None

    @model_serializer(mode="wrap")
    def _omit_no_round(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.round is None:
            data.pop("round", None)
        return data


class JudgedEarlier(BaseModel):
    """An earlier attempt no review judged itself, and the later attempt whose review judged it.

    The scan's hits in that attempt's streams were put before that review, which answered every
    one: a dismissed one no longer makes approve record only, a confirmed one is in the
    subtask's confirmed indicators (ARCH-133).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    attempt: Annotated[int, Field(ge=1)]
    judged_by: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _a_later_review(self) -> JudgedEarlier:
        if self.judged_by <= self.attempt:
            msg = "an earlier attempt is judged by the review of a later one"
            raise ValueError(msg)
        return self


class ItemConsequence(BaseModel):
    """What each verb will do to an item, and why approve records only when it does (ARCH-133).

    Computed by code from the run's event log when the item is listed, and part of the item's
    line, so a decision bound to the line's digest is bound to this too. The loop computes it
    again when it takes the decision; an item that says otherwise than the log halts the run.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The attempt the item concerns, and the commit that attempt's change check checked: the
    #: only commit an approve may merge. ``None`` for an item about no one attempt.
    attempt: Annotated[int, Field(ge=1)] | None
    attempt_commit: Sha1 | None
    on_approve: OnApprove
    on_reject: OnReject
    why_record_only: WhyRecordOnly | None
    #: Every indicator a review of any attempt of the subtask confirmed, oldest first.
    confirmed_indicators: tuple[ConfirmedIndicator, ...]
    #: What the scan before review found in the attempt's sealed streams, for an item whose
    #: review never judged them; empty otherwise. Every field is written out: a line that
    #: leaves one out is not one the orchestrator wrote, and is refused rather than read as none.
    scan_hits: tuple[ScanHit, ...]
    #: What choosing each position does, for an item whose kind offers positions; left out of
    #: every other item's line, so it is written exactly as before positions existed.
    on_choose: dict[Position, OnChoose] | None = None
    #: Each earlier attempt no review judged itself whose scan hits a later review judged, and
    #: which, on an item where the scan counts. Left out of the line when empty, so every item
    #: listed before is written exactly as it was.
    judged_earlier: tuple[JudgedEarlier, ...] = ()

    @model_serializer(mode="wrap")
    def _omit_absent_choice(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.on_choose is None:
            data.pop("on_choose", None)
        if not self.judged_earlier:
            data.pop("judged_earlier", None)
        return data

    @model_validator(mode="after")
    def _approve_says_what_it_merges_or_why_it_does_not(self) -> ItemConsequence:
        if (self.on_approve == "record_only") != (self.why_record_only is not None):
            msg = "approve acts with no reason not to, or records only and says why"
            raise ValueError(msg)
        if (self.on_approve == "release") != (self.on_reject == "end_run"):
            msg = "a held plan's item releases the run or ends it, and no other item does either"
            raise ValueError(msg)
        if self.on_approve == "merge_attempt" and (
            self.attempt is None or self.attempt_commit is None
        ):
            msg = "an approve that merges names the attempt and the commit it merges"
            raise ValueError(msg)
        if self.on_approve == "sign" and (self.attempt, self.attempt_commit) != (None, None):
            msg = "an approve that signs values is about no one attempt, and names none"
            raise ValueError(msg)
        return self


#: A sha256 in hex, and a geometry hash as a part's record writes it.
_Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_GeometryHash = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
#: A part's name and a file's name beside a drawing, as a drawing's record holds them: plain
#: tokens, so neither can start a line of an item or read as a path out of its folder.
_PartName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
_RecordName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]


class DrawingBound(BaseModel):
    """What a drawing's release item binds: the part, and the bytes of the drawing's record.

    The record names every file of the drawing by its sha256 and the geometry hash it was drawn
    from, so its own digest stands for the whole drawing. A drawing made again has another
    record, and so another item: an approve never carries over to bytes it did not show.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    part: _PartName
    #: The drawing's record by its file's name, and the sha256 of its bytes as they were read.
    record: _RecordName
    record_sha256: _Sha256Hex
    geometry_hash: _GeometryHash


#: The rules of the bill-of-materials check that can fail a line.
BomRule = Literal["availability", "lead_time", "minimum_order"]
#: One line of text, as the check words what it found: no line end, so it starts no line of an
#: item, and bounded.
_OneLine = Annotated[str, StringConstraints(pattern=r"^[^\r\n]{1,400}$")]
#: How a failing line's part number stood against the sheet's entry, in the check's words.
BomCompared = Literal["same", "sheet names none", "not chosen"]


class FailedRule(BaseModel):
    """One rule a line failed, by its name, and what the check found, in the check's words."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    rule: BomRule
    message: _OneLine


class BomLineBound(BaseModel):
    """What a failing line's item binds: the line as the plan gives it, and the sheet it failed on.

    The line by its plan node id, with the plan's maker's part number and count where the plan
    gave them; every rule it failed, named, with what the check found; the price sheet by the
    sha256 of its bytes as they were read; and the role the line is addressed to. A line
    checked against another sheet, or failing otherwise, binds other data and so is another
    item: a decision never carries over to a verdict it did not show.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    node: NodeIdKey
    #: The maker's part number as the plan gave it; ``None`` where the plan chose none.
    part_number: PartNumber | None
    #: How many the design needs, as the plan says it; ``None`` where the plan says none.
    quantity: PieceCount | None
    failed: Annotated[tuple[FailedRule, ...], Field(min_length=1, max_length=3)]
    sheet_sha256: _Sha256Hex
    #: The role a failing line goes back to (ARCH-120).
    role: Literal["electrical"]
    #: How the plan's part number stood against the sheet's entry when the line was judged, in
    #: the check's words: ``same``, the sheet states the plan's own number; ``sheet names
    #: none``, the sheet's entry states no number, so nothing was compared and the figures
    #: judged are the sheet's for the node; ``not chosen``, the plan chose none; ``None``, a
    #: run whose plan gives neither a count nor a number. A failing line has no other standing:
    #: a number the sheet does not hold is never judged.
    compared_with_sheet: BomCompared | None

    @model_validator(mode="after")
    def _the_comparison_is_of_the_number_bound(self) -> BomLineBound:
        numbered = self.compared_with_sheet in ("same", "sheet names none")
        if numbered != (self.part_number is not None):
            msg = "a line's comparison with the sheet is of a part number exactly where it has one"
            raise ValueError(msg)
        return self


class EarlierDecision(BaseModel):
    """A person's decision on an earlier round's item, as the run's log took it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item_id: NonEmptyStr
    verb: Literal["approve", "reject", "choose"] | None
    #: The person's note, quoted as one JSON string and bounded; ``None`` where there was none.
    note: NonEmptyStr | None
    resolved_by: NonEmptyStr


class EarlierRound(BaseModel):
    """A round of the module before a person's restart put the item's subtask in its place.

    Round 1 is the module's first subtask; each restart starts one more. What the person deciding
    the item sees of it: its attempts, the decisions taken on its items, the trajectories of its
    sessions, and the change the restart that ended it was given.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    round: Annotated[int, Field(ge=1)]
    subtask_id: NonEmptyStr
    attempts: Annotated[int, Field(ge=0)]
    decisions: tuple[EarlierDecision, ...]
    trajectories: tuple[NonEmptyStr, ...]
    restarted_by: NonEmptyStr
    #: The restart's change, quoted as one JSON string and bounded.
    change: NonEmptyStr


#: The most stated assumptions an item shows: as many as one attempt may state.
MAX_ITEM_ASSUMPTIONS = MAX_STATED


class QueueItem(_Record):
    """One decision a person has to take."""

    kind: Literal["item"] = "item"
    run_id: NonEmptyStr
    subtask_id: NonEmptyStr
    source: QueueSource
    decision_required: NonEmptyStr
    artefact_diff: str
    triggering_finding: NonEmptyStr
    quantities: Annotated[tuple[QuantityRef, ...], Field(max_length=3)]
    #: At least one, but on a drawing's release item, which may link none: it binds a file's
    #: bytes, and a transcript only where the command that raised it named one. A failing
    #: line's item links none: it binds a check's verdict, which no session gave.
    trajectories: tuple[NonEmptyStr, ...]
    #: What each verb will do. ``None`` on an item written before items said so, or by a run
    #: that only records decisions; either is taken as recording only.
    consequence: ItemConsequence | None = None
    #: What a drawing's release item binds; left out of every other item's line, so each is
    #: written exactly as before drawings had items.
    drawing: DrawingBound | None = None
    #: What a failing line's item binds; left out of every other item's line, so each is
    #: written exactly as before a failing line had an item.
    bom_line: BomLineBound | None = None
    #: A restarted module's earlier rounds, oldest first, on an item of the subtask a person's
    #: restart put in their place; left out of every other item's line, so each is written
    #: exactly as before restarts existed.
    earlier_rounds: tuple[EarlierRound, ...] | None = None
    #: The assumptions the attempt a person decides on stated, at most
    #: :data:`MAX_ITEM_ASSUMPTIONS`, each held to its own bounds: an approve merges them,
    #: judged or not. Left out of every other item's line.
    assumptions: SkipJsonSchema[
        Annotated[tuple[StatedAssumption, ...], Field(max_length=MAX_ITEM_ASSUMPTIONS)]
    ] = ()

    @model_validator(mode="after")
    def _a_failing_line_s_item_alone_binds_a_line(self) -> QueueItem:
        if (self.source == "bom_line") != (self.bom_line is not None):
            msg = "a failing line's item binds its line, and no other item binds one"
            raise ValueError(msg)
        if self.bom_line is None:
            return self
        if self.trajectories:
            msg = "a failing line's item links no trajectory: no session gave its verdict"
            raise ValueError(msg)
        if self.consequence not in (None, bom_line_consequence()):
            msg = "a decision on a failing line's item is recorded, and nothing in a run acts"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_drawing_s_item_alone_binds_a_drawing(self) -> QueueItem:
        if (self.source == "drawing_release") != (self.drawing is not None):
            msg = "a drawing's release item binds its drawing, and no other item binds one"
            raise ValueError(msg)
        if not self.trajectories and self.source not in AFTER_RUN_SOURCES:
            msg = "an item links at least one trajectory"
            raise ValueError(msg)
        if self.drawing is not None and self.consequence not in (
            None,
            drawing_release_consequence(),
        ):
            msg = "a decision on a drawing's release item is recorded, and nothing in a run acts"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_positions_are_its_kind_s(self) -> QueueItem:
        # Held in the set's own order: a dict keeps the order it was read in, so a line with the
        # positions reordered would otherwise read, and write back, in a form no writer wrote.
        stated = None if self.consequence is None else self.consequence.on_choose
        if stated is not None and tuple(stated) != POSITIONS.get(self.source):
            msg = "an item states the positions its kind offers, in their order, and no others"
            raise ValueError(msg)
        if stated is None and self.consequence is not None and self.source in POSITIONS:
            msg = "an item whose kind offers positions states what choosing each does"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_absent_consequence(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        # Left out when absent, so an item with none is written exactly as before it existed.
        data: dict[str, Any] = handler(self)
        if self.consequence is None:
            data.pop("consequence", None)
        if self.drawing is None:
            data.pop("drawing", None)
        if self.bom_line is None:
            data.pop("bom_line", None)
        if self.earlier_rounds is None:
            data.pop("earlier_rounds", None)
        if not self.assumptions:
            data.pop("assumptions", None)
        return data


#: The words a person decides with, mapped onto the free-text decision.
Verb = Literal["approve", "reject", "choose"]


def position_problem(verb: Verb | None, position: Position | None) -> str | None:
    """Why ``position`` cannot go with ``verb``, or ``None``: a position goes with choose alone."""
    if (verb == "choose") != (position is not None):
        return "a position is chosen with choose, and only with it"
    return None


#: The longest note a person's decision carries, in characters: a bound on what reaches a
#: session's prompt, and so a size, not a threshold on anything measured.
MAX_NOTE = 4000
#: The most lines a note holds. With :data:`MAX_NOTE` it keeps the longest note, quoted into the
#: one fix's instruction and again into what that fix's reviewer is told, inside what one read of
#: the review packet shows whole (2,000 lines, 20,000 bytes): a note can never be what makes
#: an order unreadable. A size, like the cap on characters.
MAX_NOTE_LINES = 200

#: Control characters a note may not hold: every C0 control but the tab and the line break,
#: the delete character, and the C1 controls. A note is quoted into a session's prompt, where an
#: escape sequence or a carriage return could make it read as something it is not.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
#: A run of three of the quotation's own fence characters. The note is quoted between fences
#: made longer than any run it holds, so a note made of them would stretch its fences without
#: bound; it holds none, and its quotation stays the size of the note.
_FENCE = re.compile(r"<<<|>>>")


def note_problem(note: str) -> str | None:
    """Why ``note`` cannot be a person's note, or ``None`` if it can.

    One rule for every place a note is held to: where a decision is made, and where a decision
    line is read, so a line the writer would refuse is never read as one it wrote (ARCH-133).
    Besides its size and the control characters, a note holds no Unicode format character (a
    bidirectional override or isolate, a zero-width character, a byte-order mark) and no line or
    paragraph separator: each makes the text a reader sees differ from the text a session reads.
    """
    if not note.strip():
        return "a note says something; leave it out rather than send it blank"
    if len(note) > MAX_NOTE:
        return f"a note is at most {MAX_NOTE} characters"
    if note.count("\n") >= MAX_NOTE_LINES:
        return f"a note is at most {MAX_NOTE_LINES} lines"
    if _CONTROL.search(note):
        return "a note holds no control character but a tab or a line break"
    if any(unicodedata.category(char) in ("Cf", "Zl", "Zp") for char in note):
        return "a note holds no format character, and no line or paragraph separator"
    if _FENCE.search(note):
        return "a note holds no run of three '<' or '>', which its quotation is fenced with"
    return None


#: The most values a decision on a part states, the most texts a made part carries, and the
#: longest of those texts in characters. Bounds on what reaches every role's reading: sizes,
#: not thresholds on anything measured.
MAX_DECLARED = 12
MAX_TEXTS = 8
MAX_TEXT = 500


class DeclaredValue(BaseModel):
    """One value a person states of a part: a finite number with its unit, never a bare number."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    value: Annotated[float, Field(allow_inf_nan=False)] | int
    unit: NonEmptyStr


def text_problem(text: str) -> str | None:
    """Why ``text`` cannot be one of a made part's texts, or ``None``: a note's rules, shorter."""
    if len(text) > MAX_TEXT:
        return f"a made part's text is at most {MAX_TEXT} characters"
    problem = note_problem(text)
    return None if problem is None else f"a made part's text is held as a note is: {problem}"


def _fits_a_float(value: int) -> bool:
    """Whether a whole number is within a finite float's range (one past it cannot be judged)."""
    try:
        float(value)
    except OverflowError:
        return False
    return True


def declared_problem(name: str, stated: DeclaredValue) -> str | None:
    """Why ``stated`` cannot be the value of the quantity called ``name``, or ``None`` if it can.

    The name shadows no quantity a relation reads, as a node's names may not. The unit is
    spelt as the physics gate reads units, which bounds what parsing it costs before any
    parser is handed it. Where the gate's catalogue gives the name a kind, the value has that
    kind's dimension and sign; a name the catalogue does not know is admitted in any unit the
    gate reads, and the gate records it as unchecked. How large a value may be is the gate's
    to judge, never this function's: a part someone owns can still be the wrong part.
    """
    from physgate.gate.catalogue import angles_of, kind_of
    from physgate.gate.units import PINT_ERRORS, UnitRefusedError, measure, parse, pint_message
    from physgate.state.vocabulary import shadowing_quantity_names

    shadowed = shadowing_quantity_names((name,))
    if shadowed:
        return (
            f"{name!r} shadows {shadowed[0][1]!r}, a quantity a relation reads; it is named "
            "by the catalogue's name"
        )
    value = stated.value
    if isinstance(value, bool) or not isinstance(value, int | float):
        return f"{name!r}: the value must be a finite number, not {value!r}"
    if isinstance(value, int) and not _fits_a_float(value):
        # Said without the number: past 4300 digits Python will not even print it.
        return f"{name!r}: the value must be a finite number, and this whole number is too large"
    if not math.isfinite(value):
        return f"{name!r}: the value must be a finite number, not {value!r}"
    kind = kind_of(name)
    try:
        if kind is None:
            parse(stated.value, stated.unit)
        else:
            measure(kind, stated.value, stated.unit, angles=angles_of(name))
    except UnitRefusedError as exc:
        return f"{name!r}: {exc}"
    except PINT_ERRORS as exc:
        return f"{name!r} is not written in a unit of its kind: {pint_message(exc)}"
    return None


class PartsBody(BaseModel):
    """What a choice of have or make states of a part (ARCH-122).

    ``declared`` is each value the person states, by its quantity's name; ``texts`` the
    constraints of a made part that no quantity says. Every value and every text is held to
    its rule wherever a body is built or read, so a line the writer would refuse is never read
    as one it wrote.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    declared: Annotated[dict[QuantityName, DeclaredValue], Field(max_length=MAX_DECLARED)]
    texts: Annotated[tuple[str, ...], Field(max_length=MAX_TEXTS)]

    @model_validator(mode="after")
    def _each_value_and_each_text_holds_its_rule(self) -> PartsBody:
        for name, stated in self.declared.items():
            if (problem := declared_problem(name, stated)) is not None:
                raise ValueError(problem)
        for text in self.texts:
            if (problem := text_problem(text)) is not None:
                raise ValueError(problem)
        return self


def parts_sha256(parts: PartsBody) -> str:
    """The digest of what a decision stated of a part: sha256 of its canonical JSON.

    The names sorted, so two bodies that state the same values have one digest; the texts in
    the order they were given, which is part of what was said.
    """
    canonical = json.dumps(parts.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def parts_problem(
    verb: Verb | None, position: Position | None, parts: PartsBody | None
) -> str | None:
    """Why ``parts`` cannot go with the decision, or ``None``: what each choice on a part states.

    Have states the part's values, at least one, and no text. Make states at least one value or
    one text. Find states nothing, and nor does any other decision.
    """
    if verb != "choose" or position not in ("have", "make", "find"):
        return None if parts is None else "only a choice of have or make states a part's values"
    if position == "find":
        return None if parts is None else "choosing find states nothing of the part"
    if position == "have":
        if parts is None or not parts.declared:
            return "choosing have states at least one value of the part, each with its unit"
        return "choosing have states the part's values, and no text" if parts.texts else None
    if parts is None or not (parts.declared or parts.texts):
        return "choosing make states at least one value or one text the made part must meet"
    return None


#: The longest a person may take to decide an item before it is logged as a decomposition
#: defect: ARCH-130 asks for a median review under one minute.
REVIEW_LIMIT = timedelta(minutes=1)


def counts_review_time(position: Position | None) -> bool:
    """Whether a decision counts under ARCH-130's review-time rule.

    A part's choice (have, make, find; ARCH-122) does not: typing a part's values is data
    entry, not a judgement of the plan, so it is never marked a decomposition defect and
    belongs in no review-time median. Every other decision counts.
    """
    return position not in POSITIONS["parts"]


def review_time(resolution: QueueResolution) -> timedelta | None:
    """How long the person took: from the server's showing of the view to the decision's line.

    ``None`` for a decision with no view on record, never zero: the gap from the item's listing
    to the decision is no review time, since it counts every hour the item waited.
    """
    if resolution.shown_at is None:
        return None
    return _moment(resolution.ts) - _moment(resolution.shown_at)


def _moment(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)


class QueueResolution(_Record):
    """A person's decision on one item.

    ``verb``, ``note`` and ``shown_sha256`` are written for a decision taken with a verb on a
    view of the item (ARCH-133); a free-text decision, and every line written before they
    existed, carries none of them and binds to nothing. ``shown_at`` is when the operator UI's
    server showed the person that view, from its own register, and a decision written over a
    minute after it is marked ``decomposition_defect`` (ARCH-130), except a part's choice, which
    is not counted (a line marked before that exemption still reads back); a decision with no
    view on record (the command line's) carries neither, and has no review time.
    """

    kind: Literal["resolution"] = "resolution"
    decision: NonEmptyStr
    resolved_by: NonEmptyStr
    verb: Verb | None = None
    position: Position | None = None
    note: NonEmptyStr | None = None
    shown_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    shown_at: Timestamp | None = None
    decomposition_defect: Literal[True] | None = None
    #: What a choice of have or make states of a part; left out of every other decision's line.
    parts: PartsBody | None = None

    @model_validator(mode="after")
    def _one_meaning(self) -> QueueResolution:
        # The free text is what every reader of the file reads, and the verb is what the run
        # acts on: one line may not say two things. A verb comes with the digest of the view it
        # was taken on and its text is exactly the verb's; with no verb, nothing binds.
        if (problem := position_problem(self.verb, self.position)) is not None:
            raise ValueError(problem)
        if (problem := parts_problem(self.verb, self.position, self.parts)) is not None:
            raise ValueError(problem)
        took = review_time(self)
        if took is not None and took < timedelta(0):
            msg = "a view is shown before the decision taken on it"
            raise ValueError(msg)
        over = took is not None and took > REVIEW_LIMIT
        marked = self.decomposition_defect is not None
        # A part's choice is never marked now; one an earlier writer marked over a minute still
        # stands, so a run recorded before the exemption reads back as it was written.
        if (over != marked) if counts_review_time(self.position) else (marked and not over):
            msg = (
                "a decision is marked a decomposition defect exactly when it was written over one "
                "minute after its view was shown"
            )
            raise ValueError(msg)
        if self.verb is None:
            if (self.note, self.shown_sha256, self.shown_at) != (None, None, None):
                msg = (
                    "a note, a view's digest or when it was shown belongs to a decision with a verb"
                )
                raise ValueError(msg)
            return self
        if self.shown_sha256 is None:
            msg = "a decision with a verb names the digest of the view it was taken on"
            raise ValueError(msg)
        if self.verb == "reject" and self.note is None:
            msg = "a rejection carries its note"
            raise ValueError(msg)
        if self.note is not None and (problem := note_problem(self.note)) is not None:
            raise ValueError(problem)
        said = self.verb if self.position is None else f"{self.verb} {self.position}"
        if self.decision != (said if self.note is None else f"{said}: {self.note}"):
            msg = "a decision's text is exactly its verb, position and note"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_unbound_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for name in (
            "verb",
            "position",
            "note",
            "shown_sha256",
            "shown_at",
            "decomposition_defect",
            "parts",
        ):
            if data.get(name) is None:
                data.pop(name, None)
        return data


class PersonDecision(BaseModel):
    """A person's decision with a verb: what the decision function binds to a view."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    verb: Verb
    note: Annotated[str, StringConstraints(max_length=MAX_NOTE)] | None
    position: Position | None = None
    #: What a choice of have or make states of a part, and no other decision carries. Whether
    #: the body goes with the choice is the decision line's to hold (``QueueResolution``), which
    #: every decision passes through before it is written.
    parts: PartsBody | None = None

    @model_validator(mode="after")
    def _a_note_is_clean_and_a_rejection_has_one(self) -> PersonDecision:
        if (problem := position_problem(self.verb, self.position)) is not None:
            raise ValueError(problem)
        if self.note is not None:
            if (problem := note_problem(self.note)) is not None:
                raise ValueError(problem)
        elif self.verb == "reject":
            msg = "a rejection says why: its note is required"
            raise ValueError(msg)
        return self

    def text(self) -> str:
        """The free-text decision every reader of the decisions file already reads."""
        return decision_text(self.verb, self.note or "", self.position)


#: The items file, in the run directory.
QUEUE_NAME = "queue.jsonl"

#: The decisions file, beside the items file.
DECISIONS_NAME = "queue_decisions.jsonl"

# -- bounds on every read and every wait --------------------------------------------------
#
# A file in a run directory can be replaced by anything the same user can make: a file far
# larger than any run writes, one that keeps growing, a named pipe that blocks whoever
# opens it. Every read here is therefore capped, every open is non-blocking, and the one
# wait, for the decisions file's lock, ends. Each cap is far above anything a run writes:
# the largest records seen are event logs of about 40 KB and a trajectory of 6.3 MB, and a
# decision line is a few hundred bytes.

#: The most bytes read of the items file, whose items carry an artefact diff each.
QUEUE_READ_CAP = 64 << 20

#: The most bytes read of the decisions file.
DECISIONS_READ_CAP = 16 << 20

#: The most bytes read of a run's event log or of one session's captured stream.
RECORD_READ_CAP = 256 << 20

#: How long a decision waits for the decisions file's lock before it is refused. A decision
#: holds the lock only to read two small files and append one line.
LOCK_WAIT_S = 10.0

#: How often a waiting decision tries the lock again.
LOCK_POLL_S = 0.05


class FileTooLargeError(OSError):
    """A file is larger than the reader's cap, so it is not read at all."""


def _read_fd(fd: int, cap: int) -> bytes:
    """All of ``fd``'s bytes, refusing more than ``cap``: by its size first, then while reading.

    Raises:
        FileTooLargeError: the file is, or grows while it is read, past ``cap``.
    """
    if os.fstat(fd).st_size > cap:
        raise FileTooLargeError(errno.EFBIG, f"larger than {cap} bytes")
    data = bytearray()
    while len(data) <= cap:
        chunk = os.read(fd, min(1 << 20, cap + 1 - len(data)))
        if not chunk:
            return bytes(data)
        data += chunk
    raise FileTooLargeError(errno.EFBIG, f"grew past {cap} bytes while it was read")


def _read_path(path: Path, cap: int) -> bytes | None:
    """The bytes of the regular file at ``path``, or ``None`` if there is none.

    For readers that take the path as given (the writer's own files, a read-only view the
    operator UI has already held to its allowlist). It holds the file to the rules the
    decision function holds it to under its lock: never through a link, a regular file with
    one name. The open never blocks, so a named pipe put in a file's place is refused instead
    of waited on.

    Raises:
        OSError: a link, a second name, not a regular file, or past ``cap``
            (``FileTooLargeError``).
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    try:
        _plain(fd)
        return _read_fd(fd, cap)
    finally:
        os.close(fd)


def _unreadable(path: Path, exc: OSError) -> QueueError:
    """The refusal for a queue file that is not read: too large, or not a plain file."""
    if isinstance(exc, FileTooLargeError):
        msg = "an approval-queue file is larger than this reader reads, so nothing is done with it"
        return QueueError(msg, file=str(path), reason=str(exc.strerror))
    msg = "an approval-queue file is not a plain file with one name, so it is not read"
    return QueueError(msg, file=str(path), reason=exc.strerror or os.strerror(exc.errno or 0))


_ITEM: TypeAdapter[QueueItem] = TypeAdapter(QueueItem)
_DECISION: TypeAdapter[QueueResolution] = TypeAdapter(QueueResolution)

#: The most bytes of an attempt's patch an item carries. An honest attempt's patch is a few kB
#: to tens of kB (a circuit's three text exports are about 7 kB together), while a refused
#: attempt can hold exports of megabytes, and every reader refuses the items file past
#: ``QUEUE_READ_CAP``: 64 MiB / 256 KiB leaves room for 256 items before that cap, and still
#: for about 40 where every byte is one JSON writes as six.
MAX_ITEM_DIFF_BYTES = 256 << 10


def bounded_diff(text: str) -> str:
    """``text`` whole where its UTF-8 is within ``MAX_ITEM_DIFF_BYTES``, else cut at a line end.

    A longer patch is carried as its longest run of whole lines from the start that is within
    the bound, never cut through a line or a character, followed by one line that counts what
    is left out and says where the whole patch is. That line carries counts alone, nothing of
    the text it stands for. Called by the builders that carry an attempt's patch, before the
    item is built, and never held against an item as read: a line listed earlier with a longer
    patch reads back as it was written.
    """
    raw = text.encode()
    if len(raw) <= MAX_ITEM_DIFF_BYTES:
        return text
    kept = raw[: raw.rfind(b"\n", 0, MAX_ITEM_DIFF_BYTES) + 1]
    left = raw[len(kept) :]
    lines = left.count(b"\n") + (0 if left.endswith(b"\n") else 1)
    return (
        f"{kept.decode()}[the patch is cut here: {len(left)} more bytes in {lines} more lines "
        "are left out; the whole patch is the attempt's commit on the run's branch]\n"
    )


def escalation_item(
    *,
    item_id: str,
    run_id: str,
    subtask_id: str,
    findings: tuple[Finding, ...],
    artefact_diff: str,
    trajectories: tuple[str, ...],
    ts: str,
    budget: int,
    spent_by_person: int = 0,
    consequence: ItemConsequence | None = None,
    merged: int = 0,
) -> QueueItem:
    """The item for a subtask whose every attempt was rejected.

    The triggering finding is the last one. The quantities are the last
    finding's that has any, because the most recent evidence is the most
    relevant. An attempt a person rejected from the queue left no finding of its own, so
    ``spent_by_person`` counts those, and ``merged`` the attempts that merged before a person's
    choice on a failed contract reopened the subtask; every attempt is one of the ``budget``
    the run ran under, and the item carries all of their trajectories.

    Raises:
        QueueError: fewer findings or trajectories than attempts were given.
    """
    if (
        not findings
        or spent_by_person < 0
        or merged < 0
        or len(findings) + spent_by_person + merged != budget
        or len(trajectories) != budget
    ):
        msg = "an exhausted budget is escalated with every attempt's finding and trajectory"
        raise QueueError(msg, findings=str(len(findings)), trajectories=str(len(trajectories)))
    with_quantities = [f for f in findings if f.quantities]
    rejected = (
        f"was rejected on all {budget} attempts"
        if not spent_by_person and not merged
        else f"has no attempt left of {budget}: a person rejected {spent_by_person} of "
        "them from the queue, and the others were rejected"
        if not merged
        else f"has no attempt left of {budget}: {merged} merged before a person's choice "
        "reopened it, and the others were rejected"
    )
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=subtask_id,
        source="repair_budget_exhausted",
        decision_required=(
            f"Subtask {subtask_id} {rejected}. Decide whether "
            "to accept the last attempt as it stands, rewrite the subtask's specification, or "
            "split the subtask."
        ),
        artefact_diff=bounded_diff(artefact_diff),
        triggering_finding=findings[-1].text,
        quantities=with_quantities[-1].quantities if with_quantities else (),
        trajectories=trajectories,
        consequence=consequence,
    )


def decided_item(
    *,
    item_id: str,
    run_id: str,
    subtask_id: str,
    decision: Decision,
    findings: tuple[Finding, ...],
    artefact_diff: str,
    trajectories: tuple[str, ...],
    ts: str,
    budget: int,
    attempt: int | None = None,
    consequence: ItemConsequence | None = None,
    all_declared: bool = False,
) -> QueueItem:
    """The item for a rejected subtask the escalation decision sent to a person, attempts left.

    A decision that was not forced makes one: a backend that answered yes, or one whose
    confidence fell below the floor. So does the forced route of a gate rejection for values a
    person declared and nothing else (``all_declared``, as the decision's state says), which
    names those values. The finding and the quantities
    are chosen as for an exhausted budget, from the attempts made so far, each of which links
    its trajectory; ``budget`` is the repair budget the run ran under.

    Raises:
        QueueError: the decision was forced or does not route, or the attempts made so far
            are not each given with a finding and a trajectory.
    """
    # A forced route with attempts left is the gate's rejection for values a person declared
    # and nothing else (ARCH-122): no role can repair one, so no repair attempt was spent.
    declared = all_declared and decision.forced and decision.basis == "forced"
    if all_declared != declared or (
        not declared and (decision.forced or decision.basis not in ("answer", "floor"))
    ):
        msg = "only a decision that routed by its answer or its confidence makes this item"
        raise QueueError(msg, basis=str(decision.basis), forced=str(decision.forced))
    # An attempt a person rejected from the queue has a trajectory and no finding, so there may
    # be fewer findings than trajectories; never more, and never an attempt past the budget.
    number = len(trajectories) if attempt is None else attempt
    if (
        not findings
        or len(findings) > len(trajectories)
        or number != len(trajectories)
        or number >= budget
    ):
        msg = "a decided escalation is sent with each attempt's finding and trajectory so far"
        raise QueueError(msg, findings=str(len(findings)), trajectories=str(len(trajectories)))
    why = (
        f"it answered {decision.answer}"
        if decision.basis == "answer"
        else f"its confidence, {decision.confidence}, is below {CONFIDENCE_FLOOR}"
    )
    with_quantities = [f for f in findings if f.quantities]
    sent = f"and the escalation backend {decision.backend_id} sent it to a person because {why}. "
    if declared:
        named = with_quantities[-1].quantities if with_quantities else ()
        values = ", ".join(f"{q.node_id} {q.name} = {q.value:g} {q.unit}" for q in named)
        sent = (
            f"by the gate, for values a person declared and nothing else ({values}): no role "
            "can change a declared value, so no repair attempt was spent. "
        )
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=subtask_id,
        source="escalation_decision",
        decision_required=(
            f"Subtask {subtask_id} was rejected on attempt {number} of {budget}, "
            + sent
            + "Decide whether to accept the last attempt as it stands, rewrite the subtask's "
            "specification, or split the subtask."
        ),
        artefact_diff=bounded_diff(artefact_diff),
        triggering_finding=findings[-1].text,
        quantities=with_quantities[-1].quantities if with_quantities else (),
        trajectories=trajectories,
        consequence=consequence,
    )


def arbitration_item(
    *,
    item_id: str,
    run_id: str,
    subtask_id: str,
    attempt: int,
    fix: bool,
    rulings: tuple[tuple[QuantityRef, Held, Writer | None, str, Standing], ...],
    artefact_diff: str,
    trajectories: tuple[str, ...],
    ts: str,
    budget: int,
    consequence: ItemConsequence | None = None,
) -> QueueItem:
    """The item for an attempt whose dispute the precedence rule sends to a person (level 3).

    ``rulings`` is each dispute of the attempt ruled above the gate: the domain's typed position,
    sizing's held value and who wrote it, the level and the standing. Both positions are shown,
    and never the dispute's reason, which stays on the run's record; the quantities are the first
    three held values ruled for the queue in a unit the gate's parser takes, and a fix (``fix``)
    is named as the fix a person ordered, never by its place in the budget; any other attempt by
    its place in ``budget``, the repair budget the run ran under.
    """
    from physgate.orchestrator.integration_state import measure

    queued = [(held, standing) for _, held, _, level, standing in rulings if level == "queue"]
    why = []
    if any(s.counted_before for _, s in queued):
        why.append("the quantity was disputed in an earlier attempt")
    if fix:
        why.append("this is a fix a person ordered")
    elif any(not s.attempt_left for _, s in queued):
        why.append("this is the subtask's last attempt")
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=subtask_id,
        source="arbitration",
        decision_required=(
            f"Subtask {subtask_id}, attempt {attempt}{'' if fix else f' of {budget}'}, "
            "disputes a value of a cross node that sizing wrote, and the precedence rule sends it "
            f"to a person: {', and '.join(why)}. Decide which value stands; the reason each "
            "dispute gives is on the run's record."
        ),
        artefact_diff=bounded_diff(artefact_diff),
        triggering_finding="\n".join(
            f"{held_line(held, writer)} The disputing subtask holds it at "
            f"{measure(position.value, position.unit)}."
            for position, held, writer, _, _ in rulings
        ),
        quantities=tuple(h.position for h, _ in queued if parses(h.position))[:3],
        trajectories=trajectories,
        consequence=consequence,
    )


def parses(position: QuantityRef) -> bool:
    """Whether the gate's parser takes ``position``'s unit: no other is shown on an item."""
    from physgate.gate.units import UnitRefusedError, parse

    try:
        parse(position.value, position.unit)
    except UnitRefusedError:
        return False
    return True


#: What a run id or a subtask id is, when an item id is made of it.
_ID_PART = re.compile(r"[A-Za-z0-9_-]{1,128}")


def item_id_for(run_id: str, subtask_id: str, round_: int) -> str:
    """An item's id: the run and the subtask, and from a subtask's second item on, its round.

    A subtask can come back to the queue after a person's reject started another attempt, or
    after the fix a blocked review gets; each time it is a new item, never a reuse of the last.
    The first keeps the id items always had.

    Raises:
        QueueError: the round is not a positive number.
    """
    if isinstance(round_, bool) or round_ < 1:
        msg = "an item's round counts from one"
        raise QueueError(msg, round=str(round_))
    for name in (run_id, subtask_id):
        # An id is a plain token, held whole, so nothing a run or a plan named can make an item
        # id that reads as a path (a separator, a parent step, a line break after the token).
        if _ID_PART.fullmatch(name) is None:
            msg = "an item id is made of plain identifiers"
            raise QueueError(msg, part=name)
    base = f"{run_id}-{subtask_id}"
    return base if round_ == 1 else f"{base}-r{round_}"


#: The subtask field of the item the integration call escalates: it is about the
#: whole design, not one subtask.
INTEGRATION = "integration"


def unavailable_item(
    *,
    item_id: str,
    run_id: str,
    subtask_id: str,
    attempt: int,
    source: Literal["review_unavailable", "review_blocked"],
    cause: str,
    detail: str,
    spec_defects: tuple[SpecDefect, ...],
    artefact_diff: str,
    trajectory: str,
    ts: str,
    consequence: ItemConsequence | None = None,
) -> QueueItem:
    """The item for a subtask whose review blocked it or reached no verdict; no attempt spent.

    A blocked review names what the issued specification lacks, which only the
    decomposition can supply; any other cause names why no verdict was reached. The
    source is the caller's, from the line it escalates, so a no-verdict line a log
    recorded with the legacy blocked cause stays a ``review_unavailable`` item.
    """
    if cause == "blocking_spec_defect":
        lacking = "; ".join(d.finding for d in spec_defects if d.blocking) or detail
        decision = (
            f"The review of subtask {subtask_id}, attempt {attempt}, was blocked: it could "
            f"not decide a safety-critical check because the issued specification lacks its input: "
            f"{lacking}. Decide whether to revise the specification and dispatch again, or "
            "to decide the check yourself. No repair attempt was spent."
        )
    else:
        decision = (
            f"The review of subtask {subtask_id}, attempt {attempt}, reached no verdict "
            f"({cause}: {detail}). Decide whether to review it again, review it yourself, or "
            "set the attempt aside. No repair attempt was spent."
        )
    notes = [f"specification defect: {d.finding}" for d in spec_defects if not d.blocking]
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=subtask_id,
        source=source,
        decision_required=decision if not notes else decision + " Notes: " + "; ".join(notes),
        artefact_diff=bounded_diff(artefact_diff),
        triggering_finding=detail,
        quantities=(),
        trajectories=(trajectory,),
        consequence=consequence,
    )


def integration_item(
    *,
    item_id: str,
    run_id: str,
    result: GateResult,
    run_span: tuple[str, str],
    trajectories: tuple[str, ...],
    ts: str,
    consequence: ItemConsequence | None = None,
    follow_ups: str | None = None,
) -> QueueItem:
    """The item for an integrated design the gate refused (a physics-gate escalation).

    No subtask owns a whole-system failure, so it goes to a person rather than to
    a repair session. ``run_span`` is the run branch's start and head, the design
    that was judged. ``follow_ups`` says how each module sizing's closing pass reached was
    followed up, where any was owed; an item with none keeps its words.

    Raises:
        QueueError: the refusal did not block, or no attempt left a trajectory.
    """
    if result.verdict != "fail" or result.mode != "on":
        msg = "only a blocking integration failure is escalated"
        raise QueueError(msg, verdict=result.verdict, mode=result.mode)
    if not trajectories:
        msg = "an integration item links every merged attempt's trajectory"
        raise QueueError(msg)
    start, head = run_span
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=INTEGRATION,
        source="gate_escalation",
        decision_required=(
            f"The integrated design failed the physics gate's {result.failing_check} check at "
            "system scope, after every subtask had merged. No one subtask owns this. Decide "
            "which module changes, or whether to accept the design as it stands."
            + (f" {follow_ups}" if follow_ups else "")
        ),
        artefact_diff=(
            f"The run branch from {start} to {head}: see `git diff {start} {head}` in the "
            "target repository."
        ),
        triggering_finding=result.finding,
        quantities=result.quantities,
        trajectories=trajectories,
        consequence=consequence,
    )


#: The subtask field of the item a plan's review holds the run on: it is about the whole plan.
PLAN = "plan"


def plan_consequence() -> ItemConsequence:
    """What each verb does to the plan's item: an approve releases the run, a reject ends it."""
    return ItemConsequence(
        attempt=None,
        attempt_commit=None,
        on_approve="release",
        on_reject="end_run",
        why_record_only=None,
        confirmed_indicators=(),
        scan_hits=(),
    )


def plan_item(
    *,
    review: DesignReviewRan,
    spec_commit: str,
    stream: str,
    consequence: ItemConsequence | None,
    earlier: Sequence[DesignReviewRan] = (),
) -> QueueItem:
    """The item a plan its review did not pass holds the run on, built from the review's line.

    It names each earlier round's verdict, then what the review came to (its finding, each rubric
    item it failed and each blocking specification defect, or why there is no verdict), the plan
    by its digest and the commit of its specifications, and the held round's stream as its one
    trajectory.

    Raises:
        QueueError: the review's line holds the run on no item.
    """
    if review.held_item is None:
        msg = "a plan's review that holds nothing raises no item"
        raise QueueError(msg, plan=review.plan_sha256)
    result, why = review.result, review.unavailable
    found = [
        f"round {k}: {one.result.verdict}: {one.result.finding}"
        for k, one in enumerate(earlier, start=1)
        if one.result is not None
    ]
    found += [f"no verdict ({why.cause}): {why.detail}"] if why is not None else []
    rubric = result.items if result is not None else ()
    defects = (*(result.spec_defects if result else ()), *(why.spec_defects if why else ()))
    found += [result.finding] if result is not None else []
    found += [f"{i.item}: {i.result}" for i in rubric if i.result in REJECTING_RESULTS]
    found += [f"blocking specification defect: {d.finding}" for d in defects if d.blocking]
    return QueueItem(
        item_id=review.held_item,
        ts=review.ts,
        run_id=review.run_id,
        subtask_id=PLAN,
        source="plan_review",
        # What deciding it does, in the run it is in: a run that records decisions only ends with
        # the item open, and a decision there is a record that releases nothing.
        decision_required=(
            "The design reviewer did not pass the plan the decomposition submitted, and nothing "
            "has been dispatched. Approve to run the plan as it stands; reject to end the run "
            "with no module dispatched (a new run is a new decomposition)."
            if consequence is not None
            else "The design reviewer did not pass the plan the decomposition submitted, and "
            "nothing has been dispatched. This run records decisions only: it ended with this "
            "item open, and a decision here is recorded and releases nothing (a new run is a new "
            "decomposition)."
        ),
        artefact_diff=(
            f"The plan of digest {review.plan_sha256}, as the run recorded it: see "
            f"{stream} and the specifications commit {spec_commit}."
        ),
        triggering_finding="\n".join(found),
        quantities=(),
        trajectories=(stream,),
        consequence=consequence,
    )


#: The subtask field of a part's item: it is about one component of the plan, not one subtask.
PARTS = "parts"


def parts_item_id(run_id: str, number: int, round_: int) -> str:
    """The id of the item for the ``number``-th component of the plan of round ``round_``.

    The run, ``parts`` and the component's place in its plan, counted from one; from the second
    round on, the round, as every item's id says it.

    Raises:
        QueueError: the number or the round is not a positive number, or the run's id is not a
            plain identifier.
    """
    if isinstance(number, bool) or number < 1:
        msg = "a part's number counts from one"
        raise QueueError(msg, number=str(number))
    return item_id_for(run_id, f"{PARTS}-{number}", round_)


#: A part's item id: the run and the part's number, then its round from the second on.
_PARTS_ID = re.compile(rf"^(?P<base>.+-{PARTS}-[0-9]+)(?:-r(?P<round>[0-9]+))?$")


def parts_round(item_id: str) -> tuple[str, int] | None:
    """A part's item id as the id of its first round and its round; ``None`` if it is not one."""
    found = _PARTS_ID.fullmatch(item_id)
    if found is None:
        return None
    return found["base"], int(found["round"] or 1)


def raised_again_id(item_id: str) -> str | None:
    """The id of the round after a part's ``item_id``; ``None`` if it is not a part's item."""
    held = parts_round(item_id)
    return None if held is None else f"{held[0]}-r{held[1] + 1}"


def earlier_round(item_id: str) -> str | None:
    """The id of the item the part's previous round was listed under; ``None`` for round one."""
    held = parts_round(item_id)
    if held is None or held[1] < 2:
        return None
    base, round_ = held
    return base if round_ == 2 else f"{base}-r{round_ - 1}"


def raised_again_problem(
    earlier: QueueResolution | None, position: Position | None, parts: PartsBody | None
) -> str | None:
    """Why a decision on a part raised again cannot stand, or ``None``.

    The values the earlier round declared are on the part's nodes, and a declared value is never
    taken off a node: the part is had or made again, stating every name it stated before, each
    with the value and unit a person now gives it.
    """
    if earlier is None or earlier.position not in ("have", "make") or earlier.parts is None:
        return None
    if position == "find":
        return (
            "this part was raised again after its values were written: it is had or made, "
            "stating every name it stated before, and choosing find is refused"
        )
    stated = set(parts.declared) if parts is not None else set()
    missing = [name for name in earlier.parts.declared if name not in stated]
    if missing:
        return (
            "this part was raised again after its values were written: it states every name it "
            "stated before, and this decision leaves out " + ", ".join(missing)
        )
    return None


def parts_consequence() -> ItemConsequence:
    """What each choice does to a part's item, and that approve and reject do nothing to it."""
    return ItemConsequence(
        attempt=None,
        attempt_commit=None,
        on_approve="record_only",
        on_reject="record_only",
        why_record_only="source",
        confirmed_indicators=(),
        scan_hits=(),
        on_choose={"have": "declare", "make": "declare", "find": "find"},
    )


def parts_item(
    *,
    item_id: str,
    run_id: str,
    component: Component,
    number: int,
    of: int,
    plan_sha256: str,
    spec_commit: str,
    stream: str,
    ts: str,
    again: str | None = None,
) -> QueueItem:
    """The item a run that asks which parts a person has lists for one component of its plan.

    The plan's words for the part are the plan's, not the harness's: its label is quoted as a
    JSON string, so a line break or a control character in it cannot start a line of the
    item. Nothing is a value yet: the person states each one by choosing have or make. A part
    raised again at the release (``again``, why in plain words) is had or made again.
    """
    names = (*component.own, *component.shared)
    stated = (
        "names no quantity"
        if not names
        else "lists " + ", ".join(names) + " as the quantities a part on hand states"
    )
    choices = (
        "Choose have to state the values of a part you already own, each with its unit; "
        "choose make to state what a part you will make must meet; choose find to have it "
        "sourced and sized as before. Approve and reject decide no part."
    )
    if again is not None:
        choices = (
            f"It is raised again at the release: {again}. Choose have or make again, stating "
            "every name you stated before, each with the value and unit it now has; find is "
            "refused, since the values are already on the part's nodes. Approve and reject "
            "decide no part."
        )
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=PARTS,
        source="parts",
        decision_required=(
            f"Part {number} of {of} in the plan: {json.dumps(component.label)} "
            f"(node {component.node}), which the plan {stated}. Nothing has been dispatched. "
            + choices
        ),
        artefact_diff=(
            f"The plan of digest {plan_sha256}, as the run recorded it: see {stream} and the "
            f"specifications commit {spec_commit}."
        ),
        triggering_finding=(
            f"The run asks which parts a person has; component {component.node} is "
            f"{number} of {of} the plan lists."
            if again is None
            else f"At the release, component {component.node}: {again}"
        ),
        quantities=(),
        trajectories=(stream,),
        consequence=parts_consequence(),
    )


#: What a sign-off item's id is made of beside the run and the module: upper case, which no
#: subtask id starts with, so it never reads as an escalation's id.
SIGN_OFF = "SIGNOFF"


#: What a reject of a sign-off item does, as the item says it, by the record's reason.
_SIGN_OFF_REJECT: Mapping[SignOffReject, str] = {
    "reopen": (
        "Reject, saying why in your note, to order the module's one fix: a session of its role "
        "is told your note and these values, and is gated and reviewed as any attempt. If it "
        "merges you are asked to sign again; if not, the module stays not complete."
    ),
    "used": (
        "Reject to record that you do not sign them: the module stays not complete. Its one fix "
        "after a rejected sign-off was ordered already in this run."
    ),
    "spent": (
        "Reject to record that you do not sign them: the module stays not complete. It has no "
        "attempt left to fix them at."
    ),
    "closed": (
        "Reject to record that you do not sign them: the module stays not complete. It is not "
        "merged now, or the integration call was made, so no fix can be ordered."
    ),
}


def sign_off_item_id(run_id: str, module: str, round_: int) -> str:
    """A sign-off item's id: the run, the marker and the module, and from its second, the round.

    ``module`` is the subtask that planned the module.

    Raises:
        QueueError: the round is not a positive number, or an id part is not a plain identifier.
    """
    if _ID_PART.fullmatch(module) is None:
        msg = "an item id is made of plain identifiers"
        raise QueueError(msg, part=module)
    return item_id_for(run_id, f"{SIGN_OFF}-{module}", round_)


def sign_off_consequence(reject: SignOffReject) -> ItemConsequence:
    """What each verb does to a sign-off item: an approve signs its values.

    A reject orders the module's one fix where ``reject`` is ``reopen``, and records only otherwise.
    """
    return ItemConsequence(
        attempt=None,
        attempt_commit=None,
        on_approve="sign",
        on_reject="reopen_fix" if reject == "reopen" else "record_only",
        why_record_only=None,
        confirmed_indicators=(),
        scan_hits=(),
    )


def sign_off_item(
    *,
    item_id: str,
    run_id: str,
    module: str,
    role: str,
    signs: str,
    merged: tuple[str, int],
    own: bool,
    values: str,
    checks: Sequence[str],
    quantities: tuple[QuantityRef, ...],
    trajectories: tuple[str, ...],
    round_: int,
    ts: str,
    consequence: ItemConsequence | None,
    reject: SignOffReject = "reopen",
    again: bool = False,
) -> QueueItem:
    """The item a module whose role owes a person's sign-off is listed on, raised by code.

    ``module`` is the subtask that planned it; ``merged`` the subtask and attempt whose merge
    raised the item, the module's own (``own``) or one that changed the values it binds; with
    ``again``, the merge after which the values were found moved with no item raised on them.
    ``values`` is every bound value with its node, then their digest, as code renders them; the
    approve binds them through the line's digest (ARCH-133). In a run that records decisions only
    the item has no consequence, and says that a decision on it signs nothing. In one that acts,
    ``reject`` is what a reject does, and the item says why where it records only.

    Raises:
        QueueError: no trajectory is linked.
    """
    if not trajectories:
        msg = "a sign-off item links the module's merged work"
        raise QueueError(msg, item=item_id)
    later = f" again (round {round_})" if round_ > 1 else ""
    owed = (
        f"Module {module} of the {role} role owes a person's sign-off on its {signs}{later} "
        "before it can be declared complete."
    )
    decide = (
        " Approve to sign the values below as they stand: the module may then be declared "
        "complete while they stand, and a later change to them asks again. "
        + _SIGN_OFF_REJECT[reject]
        if consequence is not None
        else " This run records decisions only: the module stays not complete, the run ends "
        "with this item open, and a decision here is recorded and signs nothing."
    )
    subtask, attempt = merged
    if again:
        why = (
            "The values this sign-off binds, as the design-state graph gives them, moved with no "
            f"item raised on them; found after subtask {subtask} merged at attempt {attempt}."
        )
    elif own:
        why = f"The module merged its subtask {subtask} at attempt {attempt}."
    else:
        why = (
            f"Subtask {subtask} merged at attempt {attempt} and changed values this sign-off binds."
        )
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=module,
        source="sign_off",
        decision_required=owed + decide,
        artefact_diff=values,
        triggering_finding="\n".join([why, "What to check:", *checks]),
        quantities=quantities,
        trajectories=trajectories,
        consequence=consequence,
    )


#: What a drawing's release item id is made of beside the run and the part: upper case, as a
#: sign-off's marker is, then the first sixteen digits of the record's sha256.
DRAWING = "DRAWING"
_DRAWING_ID = re.compile(rf"^.+-{DRAWING}-[a-z0-9][a-z0-9_-]{{0,63}}-[0-9a-f]{{16}}$")


def drawing_release_item_id(run_id: str, bound: DrawingBound) -> str:
    """A drawing's release item id: the run, the marker, the part and the record's digest, cut.

    The digest is in the id, so a drawing made again is a new item and the same drawing raised
    twice is the same one.

    Raises:
        QueueError: the run's id is not a plain identifier.
    """
    if _ID_PART.fullmatch(run_id) is None:
        msg = "an item id is made of plain identifiers"
        raise QueueError(msg, part=run_id)
    return f"{run_id}-{DRAWING}-{bound.part}-{bound.record_sha256[:16]}"


def is_drawing_release_id(item_id: str) -> bool:
    """Whether ``item_id`` has the form of a drawing's release item id."""
    return _DRAWING_ID.fullmatch(item_id) is not None


def drawing_release_consequence() -> ItemConsequence:
    """What each verb does to a drawing's release item in its run: it is recorded, nothing acts.

    The signature is the decision's own line. What reads it is the release of the drawing,
    outside the run; the run it was drawn from is over, and neither verb changes it.
    """
    return ItemConsequence(
        attempt=None,
        attempt_commit=None,
        on_approve="record_only",
        on_reject="record_only",
        why_record_only="source",
        confirmed_indicators=(),
        scan_hits=(),
    )


def drawing_release_item(
    *,
    item_id: str,
    run_id: str,
    bound: DrawingBound,
    trajectories: tuple[str, ...] = (),
    ts: str,
) -> QueueItem:
    """The item a drawing waits on for a person's signature before it is released (ARCH-110).

    Raised by a command after the run has ended, never by the run. It binds the bytes of the
    drawing's record, named here by their sha256 and carried as data in the line: the approve is
    bound to the line's digest (ARCH-133), and so to those bytes and no others. Its subtask field
    is the one that says no one subtask, which a run that is opened again reads as nothing of its
    own to rebuild or merge. ``trajectories`` links the transcripts the command names, if any; an
    approve is then held to their seals as every approve is.
    """
    part, sha = bound.part, bound.record_sha256
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=INTEGRATION,
        source="drawing_release",
        decision_required=(
            f"The drawing of part {part} was made after the run ended and is not released. "
            f"Approve to sign it off as the bytes of its record are (sha256 {sha}): the release "
            "command then releases this drawing and no other, and a drawing made again is a new "
            "item. Reject, saying why in your note, to record that it is not released. Neither "
            "changes anything in the run."
        ),
        artefact_diff=(
            f"The drawing's record {bound.record}, sha256 {sha}, of part {part}, drawn from the "
            f"geometry {bound.geometry_hash}. The record names the sheet and every other file "
            "of the drawing by its sha256."
        ),
        triggering_finding=(
            "A drawing is not released without a person's signature (ARCH-110). The drawing's "
            "checker holds its form and its agreement with the part's record, and redraws "
            "nothing: what it does not hold is a person's to look at before signing."
        ),
        quantities=(),
        trajectories=trajectories,
        consequence=drawing_release_consequence(),
        drawing=bound,
    )


#: What a failing line's item id is made of beside the run: upper case, as a drawing's marker
#: is, then the first sixteen digits of the sha256 of what the item binds. A plan's node id
#: holds dots, which no item id does, so the line is in the id by that digest alone.
BOM = "BOM"
_BOM_ID = re.compile(rf"^.+-{BOM}-[0-9a-f]{{16}}$")


def bom_line_sha256(bound: BomLineBound) -> str:
    """The sha256 of what a failing line's item binds, in the one form it is written in."""
    return hashlib.sha256(bound.model_dump_json().encode()).hexdigest()


def bom_line_item_id(run_id: str, bound: BomLineBound) -> str:
    """A failing line's item id: the run, the marker and the digest of what it binds, cut.

    The digest covers the line, the rules it failed and the sheet's bytes, so the same line
    failing the same way on the same sheet is the same item however often it is raised, and a
    line checked against another sheet is a new one.

    Raises:
        QueueError: the run's id is not a plain identifier.
    """
    if _ID_PART.fullmatch(run_id) is None:
        msg = "an item id is made of plain identifiers"
        raise QueueError(msg, part=run_id)
    return f"{run_id}-{BOM}-{bom_line_sha256(bound)[:16]}"


def is_bom_line_id(item_id: str) -> bool:
    """Whether ``item_id`` has the form of a failing line's item id."""
    return _BOM_ID.fullmatch(item_id) is not None


def bom_line_consequence() -> ItemConsequence:
    """What each verb does to a failing line's item in its run: it is recorded, nothing acts.

    The run the line was checked for is over. What reads the decision is whoever plans the
    next run, from the queue's record; neither verb changes this run, and neither orders a part.
    """
    return ItemConsequence(
        attempt=None,
        attempt_commit=None,
        on_approve="record_only",
        on_reject="record_only",
        why_record_only="source",
        confirmed_indicators=(),
        scan_hits=(),
    )


def bom_part_said(bound: BomLineBound) -> str:
    """The part a failing line's item is about, and what of it the sheet's figures were judged for.

    Where the sheet's entry states no part number, the plan's number was compared with nothing:
    the figures that failed are the sheet's for the line's node, and the words say so, never
    that the plan's part failed.
    """
    if bound.part_number is None:
        return "no part number chosen: the sheet's figures for the node were judged"
    if bound.compared_with_sheet == "sheet names none":
        return (
            f"part number {bound.part_number} not compared: the sheet's entry states no part "
            f"number, so what was judged is the sheet's figures for the node {bound.node}"
        )
    return f"part number {bound.part_number}, the one the sheet's entry states"


def bom_line_item(*, item_id: str, run_id: str, bound: BomLineBound, ts: str) -> QueueItem:
    """The item a line of the bill of materials that failed its check waits on (ARCH-120).

    Raised by a command after the run has ended, never by the run. It carries the line, the
    rules it failed and the sheet's sha256 as data in its own line, so a decision bound to the
    line's digest (ARCH-133) is bound to exactly that verdict. Its subtask field is the one that
    says no one subtask, which a run opened again reads as nothing of its own to rebuild or
    merge. Nothing here orders a part, and no decision on it does (ARCH-121).
    """
    number = bom_part_said(bound)
    count = "" if bound.quantity is None else f", {bound.quantity.value} needed"
    failed = "; ".join(f"{one.rule.replace('_', ' ')}: {one.message}" for one in bound.failed)
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=INTEGRATION,
        source="bom_line",
        decision_required=(
            f"For the {bound.role} role: the bill-of-materials line {bound.node} ({number}"
            f"{count}) failed its check after the run ended. Reject, saying in your note what "
            f"should change, to return the line to the {bound.role} role: that is recorded for "
            "the next run. Approve, saying why in your note, to accept the line as it is. "
            "Neither changes anything in this run, and neither orders a part."
        ),
        artefact_diff=(
            f"Line {bound.node}, {number}{count}, checked against the price sheet "
            f"with sha256 {bound.sheet_sha256}. Failed: {failed}."
        ),
        triggering_finding=(
            "A line of the bill of materials that fails its check returns to the electrical "
            f"role with the failing fact named (ARCH-120): {failed}. The check reads a price "
            "sheet and cannot order (ARCH-121)."
        ),
        quantities=(),
        trajectories=(),
        consequence=bom_line_consequence(),
        bom_line=bound,
    )


#: The subtask field of a failed contract's item: it is about a pair of modules, not one subtask.
CONTRACT = "contract"


@dataclass(frozen=True)
class ContractChoice:
    """What choosing one position of a failed contract's item does, and why, as the item says it.

    ``why``: ``reopen``, the other module alone deviates and has an attempt left; ``deviates``, the
    chosen module's own nodes break the contract; ``both``, both modules' do; ``spent``, the other
    module has no attempt left; ``closed``, it cannot be reopened now, or the integration call is
    on the record. A module cannot be reopened while it is not merged (planned, active, waiting,
    escalated, rejected), and when it is done with an earlier merge standing but no merge on its
    last attempt: a sign-off's fix or a follow-up ended unmerged, so no merge is left to start
    another attempt from. ``module`` and ``subtask`` are the other side's, ``attempt`` the one a
    reopen starts.
    """

    why: Literal["reopen", "deviates", "both", "spent", "closed"]
    module: str
    subtask: str
    attempt: int
    fix: bool

    @property
    def effect(self) -> OnChoose:
        """What the choice does: reopen the other module, or record only."""
        return "reopen" if self.why == "reopen" else "record_only"


def _choice_words(choices: Mapping[Position, ContractChoice] | None) -> str:
    """What each position does, one sentence each; the run's own sentence where nothing acts."""
    from physgate.orchestrator import integration_state as render

    if choices is None:
        return "In this run a choice is recorded, and nothing in the run acts on it."
    if all(choice.why == "both" for choice in choices.values()):
        return (
            "Either choice records only: the interface, fixed at decomposition, disagrees with "
            "both modules, and a new decomposition is the remedy."
        )
    words = []
    for position, choice in choices.items():
        lead, other = f"Choosing the {position}", f"module {render.q(choice.module)}"
        if choice.why == "reopen":
            slot = "its one fix" if choice.fix else f"attempt {choice.attempt}"
            words.append(
                f"{lead} keeps its work and reopens {other} for one more attempt ({slot}), told "
                "the interface's values."
            )
        elif choice.why == "deviates":
            words.append(f"{lead} records only: its own nodes break the contract.")
        elif choice.why == "spent":
            words.append(f"{lead} records only: {other} has no attempt left.")
        else:
            words.append(
                f"{lead} records only: {other} cannot be reopened now (it is not merged, or its "
                "last attempt did not merge: a sign-off's fix or a follow-up ended without one), "
                "or integration ran."
            )
    return " ".join(words)


def contract_item_id(run_id: str, pair_number: int, round_: int) -> str:
    """A failed contract's item id: the run, the pair's number, and from its second item, the round.

    The pair's number is its place in the run's recorded pairs, from one.

    Raises:
        QueueError: the pair's number or the round is not a positive number, or the run id is
            not a plain identifier.
    """
    if isinstance(pair_number, bool) or pair_number < 1:
        msg = "a pair's number counts from one"
        raise QueueError(msg, pair=str(pair_number))
    return item_id_for(run_id, f"{CONTRACT}-{pair_number}", round_)


def contract_item(
    *,
    item_id: str,
    run_id: str,
    tested: ContractTested,
    rulings: tuple[ContractRuled, ...],
    round_: int,
    run_span: tuple[str, str],
    trajectories: tuple[str, ...],
    ts: str,
    consequence: ItemConsequence | None = None,
    choices: Mapping[Position, ContractChoice] | None = None,
) -> QueueItem:
    """The item for a failed contract, a clause of which the precedence rule sends to a person.

    Both modules merged, so neither waits on it. Built from the result and its rulings alone: the
    pair by its modules and the subtasks that planned them, which side deviates, and per ruled
    clause the interface's value and each failing node's, with their revisions, each part held to
    its form. Never a node's free-text provenance, nor the clause's own words for a refused unit.

    Raises:
        QueueError: no ruling sends a clause to a person, or no merged attempt left a trajectory.
    """
    from physgate.orchestrator import integration_state as render
    from physgate.orchestrator.arbitration import clause_conflicts

    queued = [r for r in rulings if r.level == "queue"]
    if not queued or not trajectories:
        msg = "a contract item follows a clause ruled for a person, and links the merged work"
        raise QueueError(msg, item=item_id)
    pair = tested.result.pair
    held = {c.conflict: c for c in clause_conflicts(tested.result)}
    unjoined = {c.interface: c.not_joined for c in tested.result.interfaces}

    def side(name: str, subtask: str, module: str) -> str:
        sub = render.held(
            subtask, render.SUBTASK_PATTERN, render.PLANNED_ID_MAX_LENGTH, render.REFUSED_SUBTASK
        )
        return f"module {render.q(module)} ({name}, subtask {sub})"

    deviating = {s for r in queued for s in held[r.conflict].sides}
    who = (
        "Both modules' nodes deviate"
        if len(deviating) == 2
        else f"The {next(iter(deviating))}'s nodes deviate"
    )
    again = f" again (round {round_})" if round_ > 1 else ""
    producer = side("producer", pair.producer.subtask_id, pair.producer.module)
    consumer = side("consumer", pair.consumer.subtask_id, pair.consumer.module)
    start, head = run_span
    return QueueItem(
        item_id=item_id,
        ts=ts,
        run_id=run_id,
        subtask_id=CONTRACT,
        source="contract",
        decision_required=(
            f"The interface contract of {producer} to {consumer} failed{again} "
            "after both merged. The interfaces are fixed at decomposition, and no run changes "
            f"them. {who} from the interface. Decide whose merged work stands: choose producer or "
            f"choose consumer. {_choice_words(choices)}"
        ),
        artefact_diff=(
            f"The run branch from {start} to {head}: see `git diff {start} {head}` in the "
            "target repository."
        ),
        triggering_finding="\n".join(
            _clause_line(r, held[r.conflict].failing, unjoined[r.conflict.interface])
            for r in rulings
        ),
        quantities=tuple(
            r.wanted.position for r in queued if r.wanted is not None and parses(r.wanted.position)
        )[:3],
        trajectories=trajectories,
        consequence=consequence,
    )


def _clause_line(ruling: ContractRuled, failing: tuple[str, ...], unjoined: tuple[str, ...]) -> str:
    """One ruled clause, as the item states it: each value by the registry's names and revision."""
    from physgate.orchestrator import integration_state as render
    from physgate.orchestrator.dispute import QUANTITY_MAX, QUANTITY_PATTERN

    conflict = ruling.conflict
    where = f"Interface {render.held(conflict.interface)}"
    whose = " and the ".join(unjoined)
    joined = f"the {whose} {'is' if len(unjoined) == 1 else 'are'} not joined to it"
    level = "the gate" if ruling.level == "gate" else "a person"
    if conflict.quantity is None or ruling.wanted is None:
        return f"{where} has no quantity, and {joined}. Ruled for {level}."
    name = conflict.quantity
    named = (
        render.q(name)
        if len(name) <= QUANTITY_MAX and QUANTITY_PATTERN.fullmatch(name)
        else "a quantity name the dispute path refuses"
    )

    def holds(value: ContractValue) -> str:
        position = value.position
        return f"{render.measure(position.value, position.unit)} (revision {value.revision})"

    parts = [f"{where}, quantity {named}: the interface holds {holds(ruling.wanted)}"]
    carried = {v.position.node_id: v for v in ruling.found}
    for node in failing:
        found = carried.get(node)
        said = f"holds {holds(found)}" if found is not None else "does not carry it"
        parts.append(f"node {render.held(node)} {said}")
    if unjoined:
        parts.append(joined)
    return "; ".join(parts) + f". Ruled for {level}."


class _Records:
    """The queue's lines read so far, and what they make legal next.

    Shared by the writer and every reader, so a line one accepts the other accepts.
    """

    def __init__(self) -> None:
        self.items: dict[str, QueueItem] = {}
        self.resolved: dict[str, QueueResolution] = {}
        #: Each item's line as recorded, without its terminator: what a view shows is held
        #: to these bytes, not to a re-serialisation of them.
        self.lines: dict[str, bytes] = {}

    def check(self, record: QueueItem | QueueResolution) -> None:
        """Raise ``ValueError`` unless ``record`` may be the next line."""
        if isinstance(record, QueueItem):
            if record.item_id in self.items:
                msg = f"item {record.item_id!r} listed twice"
                raise ValueError(msg)
        elif record.item_id not in self.items or record.item_id in self.resolved:
            msg = f"a decision on {record.item_id!r}, which is not an open item"
            raise ValueError(msg)
        elif record.verb == "choose":
            offered = POSITIONS.get(self.items[record.item_id].source, ())
            if not offered:
                msg = (
                    "a choice is made only on an item whose kind offers positions: an arbitration, "
                    "a failed contract or a part"
                )
                raise ValueError(msg)
            if record.position not in offered:
                msg = f"a position the item's kind does not offer: it offers {', '.join(offered)}"
                raise ValueError(msg)

    def record(self, record: QueueItem | QueueResolution) -> None:
        """Take ``record`` as read; :meth:`check` has passed it."""
        if isinstance(record, QueueItem):
            self.items[record.item_id] = record
        else:
            self.resolved[record.item_id] = record

    def open_items(self) -> list[QueueItem]:
        """Items no decision has been recorded for, oldest first."""
        return [i for k, i in self.items.items() if k not in self.resolved]


def _parse(
    source: Path | bytes,
    adapter: TypeAdapter[QueueItem] | TypeAdapter[QueueResolution],
    records: _Records,
    at: list[tuple[int, QueueResolution]] | None = None,
    *,
    name: str | None = None,
) -> int:
    """Admit every complete line into ``records``; the offset the good lines end at.

    ``source`` is the file, or its bytes as a caller read them through its own descriptor
    (``name`` then names it in a refusal). A final line without its terminator is a write
    still in progress and is not read. With ``at``, each decision is also listed with the
    byte offset its line starts at.

    Raises:
        QueueError: a complete line is not a record of the file's kind, or does not follow
            from the lines before it.
        FileNotFoundError: there is no file at ``source``.
    """
    offset = 0

    def admit(raw: bytes) -> QueueItem | QueueResolution:
        nonlocal offset
        record = adapter.validate_json(raw)
        if record.model_dump_json().encode() + b"\n" != raw:
            # Only the form the writer writes is read. A line the parser takes in another form
            # (a key given twice, of which it keeps the last; keys reordered; an escape for a
            # plain character; space or a carriage return around the record) would have one
            # meaning here and its digest would bind other bytes than any reader of the file
            # sees, so it is refused, never normalised.
            msg = "the line is not in the one form the queue's writer writes"
            raise ValueError(msg)
        records.check(record)
        records.record(record)
        if isinstance(record, QueueItem):
            records.lines[record.item_id] = raw.removesuffix(b"\n")
        elif at is not None:
            at.append((offset, record))
        offset += len(raw)
        return record

    _, good_end, corrupt = read_jsonl(source, admit)
    if corrupt is not None:
        bad_at, reason = corrupt
        msg = "the approval queue holds a line this package could not have written"
        where = name if name is not None else str(source)
        raise QueueError(msg, queue=where, offset=str(bad_at), reason=reason)
    return good_end


@dataclass(frozen=True)
class QueueView:
    """A run's queue as read from disk: every item, and every decision with its line's offset."""

    items: tuple[QueueItem, ...]
    decisions: tuple[tuple[int, QueueResolution], ...]
    #: Each item's digest: the sha256 of its line as recorded (see :func:`item_sha256`).
    digests: Mapping[str, str] = field(default_factory=dict)

    def open_items(self) -> list[QueueItem]:
        """Items no decision has been recorded for, oldest first."""
        decided = {decision.item_id for _, decision in self.decisions}
        return [item for item in self.items if item.item_id not in decided]


def read_queue(run_dir: Path, *, decisions: bytes | None = None) -> QueueView:
    """The queue of the run at ``run_dir``, read without writing anything.

    ``decisions`` is the decisions file's bytes as a caller already read them
    (:func:`decisions_file_bytes`), parsed in place of a second read, so what the caller checked
    of the file is exactly what is parsed.

    Nothing is created: a run directory, or either file, that is missing reads as empty. A
    torn final line is left where it is and not read, since its writer may still be completing
    it; only the writer, which knows no write of its own is in progress, may cut one.

    Raises:
        QueueError: a complete line is not a record, or does not follow from the lines
            before it (an item listed twice, a decision on no open item); or a file is not
            a regular file, or is past its cap.
    """
    records = _Records()
    at: list[tuple[int, QueueResolution]] = []
    if decisions is None:
        files = _read_run_files(
            run_dir, (QUEUE_NAME, QUEUE_READ_CAP), (DECISIONS_NAME, DECISIONS_READ_CAP)
        )
        (items_name, items), (decided_name, decided) = files
    else:
        # The decisions as the caller read them, once: what it checked is what is parsed.
        ((items_name, items),) = _read_run_files(run_dir, (QUEUE_NAME, QUEUE_READ_CAP))
        decided_name, decided = DECISIONS_NAME, decisions
    if items is not None:
        _parse(items, _ITEM, records, at, name=str(Path(run_dir) / items_name))
    if decided is not None:
        _parse(decided, _DECISION, records, at, name=str(Path(run_dir) / decided_name))
    return QueueView(
        items=tuple(records.items.values()),
        decisions=tuple(at),
        digests={k: item_sha256(line) for k, line in records.lines.items()},
    )


def _read_run_files(run_dir: Path, *wanted: tuple[str, int]) -> list[tuple[str, bytes | None]]:
    """Each named file's bytes in ``run_dir``, read as the decision function reads them.

    Never through a link, and only a regular file with one name within its cap, exactly the
    rules :func:`record_decision` holds the same files to under its lock, so every reader of
    the queue reads the bytes a decision was bound to and no others. A file that is not there
    reads as ``None``.

    Raises:
        QueueError: a file is a link, has a second name, is not a regular file or is past its
            cap.
    """
    found: list[tuple[str, bytes | None]] = []
    for name, cap in wanted:
        path = Path(run_dir) / name
        try:
            found.append((name, _read_path(path, cap)))
        except OSError as exc:
            raise _unreadable(path, exc) from None
    return found


def whole_lines(data: bytes) -> bytes:
    """``data`` up to and including its last line break: the lines a reader reads.

    A final line without its terminator is a write still in progress, or one that died; it is
    not read, and the writer may cut it (as :func:`_parse` and the writer treat it).
    """
    return data[: data.rfind(b"\n") + 1]


def decisions_file_bytes(run_dir: Path) -> bytes:
    """The decisions file's bytes, read as every reader of the queue reads them; empty if none.

    Raises:
        QueueError: the file is a link, has a second name, is not a regular file or is past its
            cap.
    """
    ((_, data),) = _read_run_files(run_dir, (DECISIONS_NAME, DECISIONS_READ_CAP))
    return b"" if data is None else data


def events_of_run(run_dir: Path) -> list[Event] | None:
    """The run's event log, read without writing; ``None`` when there is none.

    Raises:
        CorruptEventLogError: the log is not a file this reader reads, or holds a line the
            loop could not have written.
    """
    events_path = Path(run_dir) / EVENTS_NAME
    try:
        ((_, log),) = _read_run_files(run_dir, (EVENTS_NAME, RECORD_READ_CAP))
    except QueueError as exc:
        msg = "the run-event log is not a file this reader reads"
        raise CorruptEventLogError(msg, log=str(events_path), **exc.context) from None
    return None if log is None else parse_events(log, log=str(events_path))


def _windows(events: list[Event]) -> list[tuple[int, int | None, str, bool]]:
    """Each session's window as (start, end, session, whether the OS layer was present).

    A session ran under the state the last ``os_layer_checked`` line before its spawn records;
    with none recorded, it is taken as having run without the layer.
    """
    windows: list[tuple[int, int | None, str, bool]] = []
    layer = False
    open_at: int | None = None
    open_layer = False
    for event in events:
        if isinstance(event, OsLayerChecked):
            layer = event.state.state == "present"
        elif isinstance(event, StageEntered) and event.decisions_bytes is not None:
            open_at, open_layer = event.decisions_bytes, layer
        elif (
            isinstance(event, SessionEnded | LeftoverRead)
            and open_at is not None
            and event.decisions_bytes is not None
        ):
            windows.append((open_at, event.decisions_bytes, event.session_id, open_layer))
            open_at = None
    if open_at is not None:
        windows.append((open_at, None, "still running or not yet resumed", open_layer))
    return windows


def _taken_of(events: list[Event]) -> dict[str, dict[str, object]]:
    """Each decision the run took, by item: its effect, whether it acted, why not, who confirmed.

    A confirmation of a held decision replaces what the held line said, since it is what acted.
    A decision that acts as a reopen and that no ``subtask_reopened`` line names says
    ``reopened: false``: nothing is reopened on the record, because the run has not yet written
    it or because a record an earlier version made ends at a reopen no module could take. The key
    is left out of every other entry, so those keep their shape.
    """
    taken: dict[str, dict[str, object]] = {}
    reopened = {
        e.item_id for e in events if isinstance(e, SubtaskReopened) and e.item_id is not None
    }
    for event in events:
        if isinstance(event, DecisionTaken):
            taken[event.item_id] = {
                "effect": event.effect,
                "acts": event.acts,
                "why_not": event.why_not,
                "confirmed_by": event.confirmed_by,
                "order_too_long": event.order_too_long,
            }
            if event.acts and event.effect == "reopen" and event.item_id not in reopened:
                taken[event.item_id]["reopened"] = False
    return taken


def windows_of(events: list[Event]) -> list[tuple[int, int | None, str]]:
    """The decisions file's byte ranges written while each session ran: (start, end, session).

    A session's window opens at its spawn stage and closes at its end, or at the resume that
    found it left over; a window still open has no end.
    """
    return [(start, end, session) for start, end, session, _ in _windows(events)]


def held_windows_of(events: list[Event]) -> list[tuple[int, int | None]]:
    """The windows of the sessions that ran without the OS layer: (start, end).

    A decision line starting in one may have been written by that session's own shell, which
    nothing but the layer keeps from the decisions file, so it acts only once an operator
    confirms it (ARCH-133). The same windows as :func:`windows_of`, by the same reading.
    """
    return [(start, end) for start, end, _, present in _windows(events) if not present]


def within(offset: int, windows: list[tuple[int, int | None]]) -> bool:
    """Whether a decision line starting at ``offset`` was written inside one of ``windows``."""
    return any(start <= offset and (end is None or offset < end) for start, end in windows)


def session_windows(run_dir: Path) -> list[tuple[int, int | None, str]]:
    """The decisions file's byte ranges written while each session ran: (start, end, session).

    From the event log (:func:`windows_of`). No event log, no windows.
    """
    events = events_of_run(run_dir)
    return [] if events is None else windows_of(events)


def queue_listing(
    run_dir: Path, *, read_stream: Callable[[str], bytes | None] | None = None
) -> dict[str, object]:
    """What ``physgate queue list`` prints: the open items, and every decision with its mark.

    Each open item is listed with its line's digest and each trajectory's seal status, which is
    what a decision bound to it names (ARCH-133). ``read_stream`` returns a session's stream by
    its id, as :func:`trajectory_statuses` takes it; by default it is read from the run
    directory's sessions.

    A decision is not refused for being made while a session ran, since a person may decide
    then; but a session's hidden write could add one too, so a decision whose line starts
    inside a session's window is marked for a person to confirm. Read without writing.

    Raises:
        QueueError: the queue holds a line the writer could not have written.
        CorruptEventLogError: the event log does.
    """
    view = read_queue(run_dir)
    events = events_of_run(run_dir) or []
    windows = windows_of(events)
    taken = _taken_of(events)
    decided = []
    for offset, decision in view.decisions:
        during = [
            sid for start, end, sid in windows if start <= offset and (end is None or offset < end)
        ]
        flag = f"made while session {during[0]} ran; confirm" if during else None
        entry: dict[str, object] = {**decision.model_dump(), "flag": flag}
        if (took := review_time(decision)) is not None:
            # Only where a server's view is on record: a decision with none (the command line's)
            # has no review time, and its entry stays as it always was.
            entry["review_time"] = {"value": took.total_seconds(), "unit": "s"}
        if decision.item_id in taken:
            # What the run did with it, from its own record; absent until it takes the decision,
            # and in every run that only records, whose listing is as it always was.
            entry["taken"] = taken[decision.item_id]
        decided.append(entry)
    with _stream_reader(run_dir, read_stream) as reader:
        listed = [
            {
                **item.model_dump(),
                "item_sha256": view.digests[item.item_id],
                "trajectory_statuses": list(trajectory_statuses(item, events, reader)),
            }
            for item in view.open_items()
        ]
    return {"open": listed, "decided": decided}


@contextlib.contextmanager
def _stream_reader(
    run_dir: Path, given: Callable[[str], bytes | None] | None
) -> Iterator[Callable[[str], bytes | None]]:
    """``given``, or a reader of a session's stream beneath the run directory, never via a link.

    The default opens the run directory once and walks ``sessions/<id>/stdout.jsonl`` beneath
    it without following a link at any step, holding the file to one name, as the decision
    function reads it under its lock. A session directory or a stream that is a link (to a copy
    of the sealed bytes, to anything outside the run) is refused, so it reads as tampered rather
    than as whatever it points at. The id is only ever one :func:`trajectory_session` matched.
    """
    if given is not None:
        yield given
        return
    try:
        dir_fd = os.open(run_dir, _DIR_FLAGS)
    except FileNotFoundError:
        yield lambda session_id: None
        return
    except OSError as exc:
        raise _unreadable(Path(run_dir), exc) from None
    try:
        yield lambda session_id: _read_in(dir_fd, *stream_parts(session_id), cap=RECORD_READ_CAP)
    finally:
        os.close(dir_fd)


def item_sha256(line: bytes) -> str:
    """The digest a view of an item carries: of its line as recorded, without the terminator."""
    return hashlib.sha256(line).hexdigest()


# -- what a person saw of an item's trajectories ----------------------------------------

#: The run directory's sessions, each in a directory named by its id, its captured stream in it.
SESSIONS_NAME = "sessions"
STREAM_NAME = "stdout.jsonl"
EVENTS_NAME = "events.jsonl"
DECOMPOSITION_NAME = "decomposition"
#: What a link to the decomposition's stream reads as, in place of a session's id: no id has a
#: separator in it, so no session is ever read as the decomposition, or the other way round.
DECOMPOSITION_STREAM = f"{DECOMPOSITION_NAME}/{STREAM_NAME}"

#: A session id as the event log's own model accepts it.
_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
#: The highest round a link or a seal is read for: past every repair level the flag allows.
LAST_ROUND = 9
#: The directory of a round after the first, beneath the decomposition's.
_ROUND = re.compile(rf"^round-([2-{LAST_ROUND}])$")
#: Each round's plan file, beneath its round's directory: round 1's too.
PLAN_NAME = "plan.json"


def round_parts(k: int) -> tuple[str, ...]:
    """Where round k's call runs, beneath the run: the decomposition's directory for round 1."""
    return (DECOMPOSITION_NAME,) if k == 1 else (DECOMPOSITION_NAME, f"round-{k}")


def plan_parts(k: int) -> tuple[str, ...]:
    """Where round k's plan file is, beneath the run: in its own round directory, round 1's too."""
    return (DECOMPOSITION_NAME, f"round-{k}", PLAN_NAME)


def round_stream(k: int) -> str:
    """The link to round k's stream: the decomposition's for round 1, its round's own after."""
    return "/".join((*round_parts(k), STREAM_NAME))


#: What an item's trajectory link is found to be, when its view is built and again when a
#: decision is recorded on that view.
TrajectoryStatus = Literal[
    "holds", "tampered", "missing", "no_seal", "not_in_this_run", "too_large"
]


def trajectory_session(link: str) -> str | None:
    """The session id an item's trajectory link names, or ``None`` if it names none.

    A link is the path the session's stream had on the machine that ran it. It is never
    opened as written: only its last three components are read, and they must be the
    sessions directory, a session id, and the stream's name; or the decomposition's directory
    and the stream's name, read as :data:`DECOMPOSITION_STREAM`.
    """
    parts = Path(link).parts
    if parts[-2:] == (DECOMPOSITION_NAME, STREAM_NAME) and parts[-3:-2] != (SESSIONS_NAME,):
        return DECOMPOSITION_STREAM
    held = _ROUND.fullmatch(parts[-2]) if len(parts) >= 3 else None
    if held is not None and parts[-3] == DECOMPOSITION_NAME and parts[-1] == STREAM_NAME:
        return round_stream(int(held.group(1)))
    if len(parts) < 3 or parts[-3] != SESSIONS_NAME or parts[-1] != STREAM_NAME:
        return None
    return parts[-2] if _SESSION_ID.fullmatch(parts[-2]) else None


def stream_parts(session_id: str) -> tuple[str, ...]:
    """Where beneath the run directory the stream a trajectory's id names is read from."""
    if session_id.startswith(f"{DECOMPOSITION_NAME}/"):
        return tuple(session_id.split("/"))
    return (SESSIONS_NAME, session_id, STREAM_NAME)


def recorded_seal(events: list[Event], session_id: str) -> Seal | None:
    """The seal recorded for a session's stream: at its end, or when a resume read it left over.

    A round's stream is sealed by its round's review, which held it to that seal: round k's is the
    k-th review line's, every round before the last having been reviewed.
    """
    rounds = [round_stream(k) for k in range(1, LAST_ROUND + 1)]
    if session_id in rounds:
        reviews = [e.stream_seal for e in events if isinstance(e, DesignReviewRan)]
        k = rounds.index(session_id)
        return reviews[k] if k < len(reviews) else None
    for event in events:
        if (
            isinstance(event, SessionEnded | LeftoverRead)
            and event.session_id == session_id
            and event.trajectory_seal is not None
        ):
            return event.trajectory_seal
    return None


def trajectory_statuses(
    item: QueueItem, events: list[Event], read: Callable[[str], bytes | None]
) -> tuple[TrajectoryStatus, ...]:
    """Each of ``item``'s trajectory links, held to its seal, in the item's order.

    ``read`` returns a session's stream bytes, or ``None`` if there is none; it raises
    ``FileTooLargeError`` for a stream past its cap, which is not read, and any other
    ``OSError`` for a stream it refused to open (a link, a second name, a pipe), which counts
    as tampered, since the runtime writes none of those.
    """
    found: list[TrajectoryStatus] = []
    for link in item.trajectories:
        session_id = trajectory_session(link)
        if session_id is None:
            found.append("not_in_this_run")
            continue
        expected = recorded_seal(events, session_id)
        if expected is None:
            found.append("no_seal")
            continue
        try:
            data = read(session_id)
        except FileTooLargeError:
            found.append("too_large")
            continue
        except OSError:
            found.append("tampered")
            continue
        if data is None:
            found.append("missing")
        else:
            found.append("holds" if seal(data) == expected else "tampered")
    return tuple(found)


class ShownItem(BaseModel):
    """What a person was shown of an item: its line's digest and its trajectories' statuses."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    item_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    trajectories: tuple[TrajectoryStatus, ...]


def queue_files(run_dir: Path) -> tuple[Path, ...]:
    """The files :func:`queue_listing` and :func:`item_view` read, for a caller to vet first."""
    return tuple(Path(run_dir) / name for name in (QUEUE_NAME, DECISIONS_NAME, EVENTS_NAME))


def read_stream(path: Path) -> bytes | None:
    """A session's captured stream at ``path``, capped, or ``None`` if there is none.

    For a reader that has already held the path to its own rules (the operator UI's
    allowlist). The open never blocks; a stream that is not a regular file raises ``OSError``
    and one past its cap ``FileTooLargeError``, which :func:`trajectory_statuses` reads as
    tampered and too large.
    """
    return _read_path(path, RECORD_READ_CAP)


class TrajectoryView(BaseModel):
    """One of an item's trajectory links: the session it names, if any, and its status."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    link: NonEmptyStr
    session_id: NonEmptyStr | None
    status: TrajectoryStatus


class ItemView(BaseModel):
    """An item as a person is shown it: the item, whether it is open, and what was checked.

    ``item_sha256`` and the trajectories' statuses are exactly what a decision on this view
    sends back (:class:`ShownItem`) and what :func:`record_decision` checks again under its
    lock, computed here by the same functions.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    position: Annotated[int, Field(ge=0)]
    item: QueueItem
    item_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    open: bool
    trajectories: tuple[TrajectoryView, ...]

    def shown(self) -> ShownItem:
        """What a decision on this view sends back."""
        return ShownItem(
            item_sha256=self.item_sha256,
            trajectories=tuple(t.status for t in self.trajectories),
        )


def item_view(
    run_dir: Path, position: int, *, read_stream: Callable[[str], bytes | None]
) -> ItemView | None:
    """The item at ``position`` in the run's queue, oldest first, or ``None`` past the end.

    ``read_stream`` returns a session's stream by its id (built from the id, never from the
    link as recorded), as :func:`trajectory_statuses` takes it. Read without writing.

    Raises:
        QueueError: the queue holds a line the writer could not have written, or is not read.
        CorruptEventLogError: the event log does, or is not read.
    """
    view = read_queue(run_dir)
    if not 0 <= position < len(view.items):
        return None
    item = view.items[position]
    events = events_of_run(run_dir) or []
    statuses = trajectory_statuses(item, events, read_stream)
    return ItemView(
        position=position,
        item=item,
        item_sha256=view.digests[item.item_id],
        open=item in view.open_items(),
        trajectories=tuple(
            TrajectoryView(link=link, session_id=trajectory_session(link), status=status)
            for link, status in zip(item.trajectories, statuses, strict=True)
        ),
    )


def statuses_now(run_dir: Path, item_id: str) -> tuple[TrajectoryStatus, ...]:
    """Each of an item's trajectory statuses as they read now: the view the command line shows.

    The command line has no page that showed them; ``physgate queue list`` printed them, and a
    decision bound to the digest it printed is bound to these as the decision function reads
    them again under its lock. Read without writing.

    Raises:
        QueueError: no such item, or a queue file the writer could not have written.
        CorruptEventLogError: the event log does.
    """
    view = read_queue(run_dir)
    item = next((i for i in view.items if i.item_id == item_id), None)
    if item is None:
        raise _not_open(item_id, Path(run_dir) / QUEUE_NAME)
    events = events_of_run(run_dir) or []
    with _stream_reader(run_dir, None) as reader:
        return trajectory_statuses(item, events, reader)


# -- the one decision function ------------------------------------------------------------


def decision_text(verb: Verb, note: str, position: Position | None = None) -> str:
    """The decision as recorded: the verb, its position, and the note after a colon if any.

    A rejection must say why; a choice names its position.

    Raises:
        QueueError: a rejection without a note, a verb that is not one of the three, or a
            position without choose or choose without one.
    """
    if verb not in ("approve", "reject", "choose"):
        msg = "a decision is to approve or to reject, or to choose a position"
        raise QueueError(msg, verb=str(verb))
    if (problem := position_problem(verb, position)) is not None:
        raise QueueError(problem, verb=verb)
    said = verb if position is None else f"{verb} {position}"
    # Blank means nothing but what ``str.strip`` removes; the operator UI's page mirrors this
    # set exactly, so its confirmation shows the decision this function makes.
    if not note.strip():
        if verb == "reject":
            msg = "a rejection says why: its note is required"
            raise QueueError(msg)
        return said
    return f"{said}: {note}"


#: How the decision function opens what it reads and writes: relative to the run directory's
#: descriptor, never through a link, never creating anything, and never waiting (a named pipe
#: in a file's place would otherwise block the open itself).
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_APPEND_FLAGS = os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _open_in(dir_fd: int, name: str, flags: int) -> int:
    """Open ``name`` beneath ``dir_fd``. Its own function so a test can act just before it."""
    return os.open(name, flags, dir_fd=dir_fd)


def _plain(fd: int) -> os.stat_result:
    """``fd``'s status if it is a regular file with one name; otherwise ``OSError``."""
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise OSError(errno.EPERM, "not a regular file with one name")
    return st


def _read_in(dir_fd: int, *parts: str, cap: int) -> bytes | None:
    """The bytes of the file ``parts`` names beneath ``dir_fd``, or ``None`` if it is not there.

    Every directory on the way and the file itself are opened without following a link and
    without waiting, and the file must be regular with one name and at most ``cap`` bytes.

    Raises:
        OSError: a link, a second name, anything else that is not a plain file, or a file
            past ``cap`` (``FileTooLargeError``).
    """
    opened: list[int] = []
    try:
        current = dir_fd
        for name in parts[:-1]:
            current = _open_in(current, name, _DIR_FLAGS)
            opened.append(current)
        fd = _open_in(current, parts[-1], _READ_FLAGS)
        opened.append(fd)
        _plain(fd)
        return _read_fd(fd, cap)
    except FileNotFoundError:
        return None
    finally:
        for fd in reversed(opened):
            os.close(fd)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def record_decision(
    run_dir: Path,
    item_id: str,
    *,
    decision: str | None = None,
    person: PersonDecision | None = None,
    resolved_by: str,
    clock: Callable[[], datetime] | None = None,
    shown: ShownItem | None = None,
    shown_at: datetime | None = None,
    dir_fd: int | None = None,
) -> QueueResolution:
    """Record a person's decision on an open item: the one function that writes a decision.

    ``physgate queue resolve`` and the operator UI both call it, and so does
    :meth:`ApprovalQueue.resolve`. The run directory is ``dir_fd`` when the caller opened it
    (the UI reaches it by a walk no swap can redirect), or ``run_dir`` opened here. In order:

    1. the decisions file is opened for appending beneath the run directory, never through a
       link and never created, and must be a regular file with one name;
    2. an exclusive lock is taken on it, so two deciders cannot both find an item open;
    3. both files are read beneath the run directory the same way (the decisions file must be
       the one locked) and every line held to the writer's rules;
    4. the item must be listed and open, and, when ``shown`` is given, still exactly as it was
       shown: its line's digest and every trajectory's status, read again under the lock;
    5. a torn final line, which only a decider that died mid-write can leave while the lock is
       free, is cut; the decision is appended as one line and synced.

    The decision is ``decision``, free text that binds to nothing, or ``person``, a verb and a
    note bound to the view ``shown`` (ARCH-133): its line then also names the verb, the note and
    the digest of the item line shown. A bound approve, and a choice of the domain's position
    (which carries a session's typed value forward), is refused unless every trajectory shown
    held its seal; a choice of sizing's position binds to any view, as a reject does. An approve
    of a blocked review is refused unless its note says how the blocked check is decided.

    ``shown_at`` is when the operator UI's server showed the view ``shown`` names, from its own
    register; it is written into the same line, marked a decomposition defect when the decision
    comes over a minute after it (ARCH-130), unless it is a part's choice, which is not counted.
    Only a bound decision carries one, and none that the clock would put after the decision: the
    review time is then null, never negative.

    A refusal writes nothing. ``run_dir`` also names the files in a refusal.

    Raises:
        QueueError: the item is not open (unknown, decided, or no queue at all), a file is not
            a plain file, a line is not one the writer could have written, or the decision is
            not a record, or the name it is taken by is one the design-state store would refuse.
        StaleViewError: the item is no longer as ``shown``.
    """
    queue_path = Path(run_dir) / QUEUE_NAME
    if (decision is None) == (person is None):
        msg = "a decision is one of free text or a verb with its note, never both or neither"
        raise QueueError(msg, item=item_id)
    if person is not None and shown is None:
        msg = "a decision with a verb is bound to the view it was taken on, and none was given"
        raise QueueError(msg, item=item_id)
    # An empty name is the record's own refusal below. Any other the store would refuse is
    # refused here: it goes onto every quantity the decision declares, and a line written
    # first cannot be taken back.
    if resolved_by and (problem := operator_problem(resolved_by)) is not None:
        raise QueueError(problem, item=item_id)
    now = (clock or utc_now)()
    if person is None or shown_at is None or shown_at > now:
        shown_at = None
    late = (
        shown_at is not None
        and counts_review_time(person.position if person is not None else None)
        and _moment(utc_stamp(now)) - _moment(utc_stamp(shown_at)) > REVIEW_LIMIT
    )
    try:
        record = QueueResolution(
            item_id=item_id,
            ts=utc_stamp(now),
            decision=person.text() if person is not None else str(decision),
            resolved_by=resolved_by,
            verb=person.verb if person is not None else None,
            position=person.position if person is not None else None,
            note=person.note if person is not None else None,
            parts=person.parts if person is not None else None,
            shown_sha256=shown.item_sha256 if person is not None and shown is not None else None,
            shown_at=None if shown_at is None else utc_stamp(shown_at),
            decomposition_defect=True if late else None,
        )
    except ValidationError as exc:
        msg = "the decision is not one the queue can record"
        raise QueueError(msg, reason=first_problem(exc)) from None
    owned = dir_fd is None
    if dir_fd is None:
        try:
            dir_fd = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        except (FileNotFoundError, NotADirectoryError):
            raise _not_open(item_id, queue_path) from None
    try:
        _decide(dir_fd, Path(run_dir), record, shown)
    finally:
        if owned:
            os.close(dir_fd)
    return record


def _no_decisions_file(
    dir_fd: int, item_id: str, queue_path: Path, decisions_path: Path
) -> QueueError:
    """The refusal when the decisions file is missing: no queue at all, or one that lost it."""
    try:
        os.stat(QUEUE_NAME, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return _not_open(item_id, queue_path)
    msg = (
        "the run's queue lists items but its decisions file is missing, so nothing can be "
        "decided: the queue's writer creates that file with the first item, and this function "
        "never creates it"
    )
    return QueueError(msg, queue=str(queue_path), file=str(decisions_path))


def _not_open(item_id: str, queue_path: Path) -> QueueError:
    msg = f"a decision on {item_id!r}, which is not an open item"
    return QueueError(msg, queue=str(queue_path))


def _at_level5(run_dir: Path) -> bool:
    """Whether the run at ``run_dir`` is at level 5, by its parameters; ``False`` if unreadable."""
    from physgate.orchestrator.run_config import load_run_config  # noqa: PLC0415 - a cycle

    try:
        return load_run_config(run_dir / "run.json").autonomy == "level5"
    except (OSError, ValueError, OrchestratorError):
        return False


def _decide(dir_fd: int, run_dir: Path, record: QueueResolution, shown: ShownItem | None) -> None:
    queue_path, decisions_path = run_dir / QUEUE_NAME, run_dir / DECISIONS_NAME
    try:
        append = _open_in(dir_fd, DECISIONS_NAME, _APPEND_FLAGS)
    except FileNotFoundError:
        raise _no_decisions_file(dir_fd, record.item_id, queue_path, decisions_path) from None
    except OSError as exc:
        raise _unreadable(decisions_path, exc) from None
    try:
        try:
            locked = _plain(append)
        except OSError as exc:
            raise _unreadable(decisions_path, exc) from None
        _lock(append, decisions_path)
        _checked(record.item_id)
        try:
            items = _read_in(dir_fd, QUEUE_NAME, cap=QUEUE_READ_CAP)
        except OSError as exc:
            raise _unreadable(queue_path, exc) from None
        if items is None:
            raise _not_open(record.item_id, queue_path)
        try:
            reading = _open_in(dir_fd, DECISIONS_NAME, _READ_FLAGS)
        except OSError as exc:
            raise _unreadable(decisions_path, exc) from None
        try:
            read = _plain(reading)
            decided = _read_fd(reading, DECISIONS_READ_CAP)
        except OSError as exc:
            raise _unreadable(decisions_path, exc) from None
        finally:
            os.close(reading)
        if (read.st_dev, read.st_ino) != (locked.st_dev, locked.st_ino):
            msg = "the decisions file was replaced while the decision was being made"
            raise QueueError(msg, file=str(decisions_path))
        records = _Records()
        _parse(items, _ITEM, records, name=str(queue_path))
        good_end = _parse(decided, _DECISION, records, name=str(decisions_path))
        try:
            records.check(record)
        except ValueError as exc:
            raise QueueError(str(exc), queue=str(queue_path)) from None
        if shown is not None:
            _require_as_shown(dir_fd, run_dir, records, record.item_id, shown)
        if record.verb is None and records.items[record.item_id].source == "plan_review":
            # Free text binds to nothing, and would close the one item the run is held on.
            msg = "a plan's item is decided by approve or reject, and free text is neither"
            raise QueueError(msg, item=record.item_id)
        if record.verb not in ("approve", "reject") and (
            records.items[record.item_id].source == "sign_off"
        ):
            # Free text binds to nothing and a choice offers nothing, and either would close the
            # item a module's completion waits on with no signature given.
            msg = "a sign-off item is decided by approve or reject, and by nothing else"
            raise QueueError(msg, item=record.item_id)
        if record.verb not in ("approve", "reject") and (
            records.items[record.item_id].source == "drawing_release"
        ):
            # Free text binds to no bytes, and a release reads a signature bound to the record's.
            msg = "a drawing's release item is decided by approve or reject, and by nothing else"
            raise QueueError(msg, item=record.item_id)
        if records.items[record.item_id].source == "bom_line":
            if record.verb not in ("approve", "reject"):
                # Free text binds to no verdict, and a choice offers nothing.
                msg = "a failing line's item is decided by approve or reject, and by nothing else"
                raise QueueError(msg, item=record.item_id)
            if record.note is None:
                # A reject always says why; here an approve does too: it accepts a line the
                # check failed, and the reason is what the record keeps of that.
                msg = "accepting a failing line as it is carries the reason, in its note"
                raise QueueError(msg, item=record.item_id)
        if record.verb != "choose" and records.items[record.item_id].source == "parts":
            # Neither verb, and no free text, says whether the part is had, made or found, and
            # any of them would close the item the run is held on.
            msg = "a part's item is decided by choosing have, make or find, and by nothing else"
            raise QueueError(msg, item=record.item_id)
        if records.items[record.item_id].source == "parts":
            before = earlier_round(record.item_id)
            problem = raised_again_problem(
                records.resolved.get(before) if before is not None else None,
                record.position,
                record.parts,
            )
            if problem is not None and record.position == "find" and _at_level5(run_dir):
                # At level 5 nothing waits for a person: the part's values are taken off its
                # nodes at the release, and it is made and found.
                problem = None
            if problem is not None:
                raise QueueError(problem, item=record.item_id)
        if record.verb is not None and shown is not None:
            _require_bindable(records.items[record.item_id], record, shown)
        if good_end != len(decided):
            os.ftruncate(append, good_end)
        _write_all(append, record.model_dump_json().encode() + b"\n")
        os.fsync(append)
    finally:
        os.close(append)


@contextlib.contextmanager
def _undriven(run_dir: Path, so: str) -> Iterator[None]:
    """Inside, no command drives the run: its directory's lock is held here, exclusively.

    A driving command holds the lock for as long as it drives (``run`` and ``resume`` alone, a
    ``decompose`` alone or shared), and holds the run's write
    account open at the size it made it: a line another process appended there would refuse the
    driver's own next write. So the lock is asked for without waiting, on a descriptor of this
    call's own, and given back at the end. A directory that cannot be opened, or a filesystem
    that refuses the lock, leaves the call unlocked, as it leaves a driving command.

    Raises:
        QueueError: a command is driving the run; ``so`` says what is therefore not done.
    """
    try:
        fd = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        yield
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            msg = (
                f"a command is driving the run, or writing its build guide, so {so}: ask again "
                "once that command has ended"
            )
            raise QueueError(msg) from None
        except OSError:
            pass
        yield
    finally:
        os.close(fd)


def _lock(fd: int, path: Path) -> None:
    """Take the decisions file's lock, waiting at most ``LOCK_WAIT_S``; refuse after that.

    Raises:
        QueueError: the lock was held by another decision for the whole wait.
    """
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= deadline:
                msg = (
                    "another decision held the approval queue's lock for the whole wait, "
                    "so nothing is written; decide again"
                )
                raise QueueError(msg, file=str(path), waited_s=f"{LOCK_WAIT_S:g}") from None
            time.sleep(LOCK_POLL_S)
        else:
            return


def _checked(item_id: str) -> None:
    """Called with the lock held, before anything is read. A seam for the lock's own tests."""


def _require_bindable(item: QueueItem, record: QueueResolution, shown: ShownItem) -> None:
    """Refuse a bound approve, or a choice of the domain, its view cannot carry.

    A trajectory shown that did not hold its seal, or a blocked review approved without saying
    how the check it could not decide is decided. Choosing the domain's position carries a
    session's typed value forward, so it is held to the seals as an approve is; choosing sizing
    keeps the graph's value, as a reject keeps the record, and binds to any view. An approve of
    a drawing's release item that links no trajectory binds on its line's digest alone.
    """
    if record.verb == "choose" and record.position == "domain":
        if not shown.trajectories or any(status != "holds" for status in shown.trajectories):
            msg = (
                "choosing the domain binds to an item every trajectory of which held its seal "
                "when shown, and this one's did not, so the decision is refused"
            )
            raise QueueError(msg, item=item.item_id, shown=",".join(shown.trajectories))
        return
    if record.verb != "approve":
        return
    # A drawing's release item may link no trajectory: its approve binds the bytes its line
    # names. Every other item's approve needs one, and each one linked, on any item, holds.
    none_needed = item.source in AFTER_RUN_SOURCES and not item.trajectories
    if (not shown.trajectories and not none_needed) or any(
        status != "holds" for status in shown.trajectories
    ):
        msg = (
            "an approve binds to an item every trajectory of which held its seal when shown, "
            "and this one's did not, so the decision is refused"
        )
        raise QueueError(msg, item=item.item_id, shown=",".join(shown.trajectories))
    if item.source == "review_blocked" and record.note is None:
        msg = (
            "approving a blocked review decides the check the review could not: the note says "
            "how, and none was given"
        )
        raise QueueError(msg, item=item.item_id)


def _require_as_shown(
    dir_fd: int, run_dir: Path, records: _Records, item_id: str, shown: ShownItem
) -> None:
    """Refuse unless the item is still exactly as ``shown``, read again under the lock."""
    now = item_sha256(records.lines[item_id])
    if now != shown.item_sha256:
        msg = "the item is no longer the one that was shown, so the decision is refused"
        raise StaleViewError(msg, item=item_id, shown=shown.item_sha256, now=now)
    try:
        log = _read_in(dir_fd, EVENTS_NAME, cap=RECORD_READ_CAP)
    except OSError as exc:
        raise _unreadable(run_dir / EVENTS_NAME, exc) from None
    events = parse_events(log, log=str(run_dir / EVENTS_NAME)) if log is not None else []
    statuses = trajectory_statuses(
        records.items[item_id],
        events,
        lambda session_id: _read_in(dir_fd, *stream_parts(session_id), cap=RECORD_READ_CAP),
    )
    if statuses != shown.trajectories:
        msg = "a trajectory of the item is no longer as it was shown, so the decision is refused"
        raise StaleViewError(
            msg, item=item_id, shown=",".join(shown.trajectories), now=",".join(statuses)
        )


# -- a drawing's release item, raised after the run's end ----------------------------------


@dataclass(frozen=True)
class DrawingDecision:
    """A person's decision on a drawing's release item, as its line in the decisions file says."""

    verb: Verb | None
    #: The digest of the item line the decision was taken on; ``None`` for one bound to nothing.
    shown_sha256: str | None
    resolved_by: str
    ts: str
    note: str | None


@dataclass(frozen=True)
class DrawingSignOff:
    """A drawing's release item as the run's queue holds it, and its decision if it has one.

    Plain data for whatever releases a drawing: what the item binds, the digest of its line as
    recorded, and the decision's own fields. Nothing here says whether the drawing is released;
    that is judged against the drawing's bytes, where it is released.
    """

    item_id: str
    item_sha256: str
    part: str
    record: str
    record_sha256: str
    geometry_hash: str
    decision: DrawingDecision | None
    #: Why the items file is not, line for line, what the run's write account names as listed
    #: through the queue's writer; ``None`` when it is.
    item_unaccounted: str | None = None
    #: Whether this item's own line is one the write account names as written in full. Read
    #: only where ``item_unaccounted`` says the file fails: it tells the drawing whose line no
    #: release command listed from one that is refused because of another's.
    own_line_listed: bool = True


def _items_unaccounted(
    held: HeldFile | None, entries: Sequence[Entry], problem: str | None
) -> str | None:
    """Why the items file, as it was when ``held`` was taken, is not all the account names.

    The check a run's opening makes of the same file (``held_records.unaccounted``), from the
    file's first byte to its last: one line no account line names fails it for the whole file.
    The file must also be, after the read, the one that was held and no longer.
    """
    # Imported here: that module reads the dispatcher's ports, which read this package.
    from physgate.orchestrator.held_records import unaccounted

    if held is None:
        return "the items file was not there to hold to the write account"
    why = unaccounted(held, entries, problem)
    if why is not None:
        return why
    try:
        held.require_current()
    except RecordMovedError:
        return "the items file changed while it was read"
    return None


def drawing_sign_offs(run_dir: Path) -> tuple[DrawingSignOff, ...]:
    """Every drawing's release item in the run's queue, oldest first, each with its decision.

    Read without writing, through the reader every listing uses. Where the queue holds a
    drawing's item, the items file is also held to the run's write account, whole, by the check
    a run's opening makes of it, and each item says what was found: a single line no account
    line names fails it for every drawing of the run, and so does a torn final line until the
    run's queue is next opened by its writer. A run directory copied elsewhere holds another
    file than its account names, and fails it too. The decisions file is held to no account:
    whoever decides writes it. A queue with no drawing's item is read exactly as every listing
    reads it, and the account is not opened.

    Raises:
        QueueError: the queue holds a line the writer could not have written, or is not read.
    """
    run_dir = Path(run_dir)
    try:
        held: HeldFile | None = HeldFile(run_dir / QUEUE_NAME)
    except (OSError, RecordMovedError):
        held = None
    view = read_queue(run_dir)
    decided = {decision.item_id: decision for _, decision in view.decisions}
    items_why: str | None = None
    listed: frozenset[str] = frozenset()
    if any(item.drawing is not None for item in view.items):
        entries, problem = read_account(run_dir / ACCOUNT_NAME)
        items_why = _items_unaccounted(held, entries, problem)
        if items_why is not None:
            # The account names a write made in full by the digest of its bytes, the line with
            # its terminator; an item is known by the digest of its line without it. So each
            # line of the file as it lies is asked for both.
            written = frozenset(
                e.sha256 for e in entries if isinstance(e, Completed) and e.record == QUEUE_NAME
            )
            raw = _read_path(run_dir / QUEUE_NAME, QUEUE_READ_CAP) or b""
            listed = frozenset(
                item_sha256(line)
                for line in raw.split(b"\n")
                if hashlib.sha256(line + b"\n").hexdigest() in written
            )
    found: list[DrawingSignOff] = []
    for item in view.items:
        bound = item.drawing
        if bound is None:
            continue
        taken = decided.get(item.item_id)
        found.append(
            DrawingSignOff(
                item_id=item.item_id,
                item_sha256=view.digests[item.item_id],
                part=bound.part,
                record=bound.record,
                record_sha256=bound.record_sha256,
                geometry_hash=bound.geometry_hash,
                decision=None
                if taken is None
                else DrawingDecision(
                    verb=taken.verb,
                    shown_sha256=taken.shown_sha256,
                    resolved_by=taken.resolved_by,
                    ts=taken.ts,
                    note=taken.note,
                ),
                item_unaccounted=items_why,
                own_line_listed=items_why is None or view.digests[item.item_id] in listed,
            )
        )
    return tuple(found)


#: What the queue says of a drawing's release. ``released``: an approve bound to the line of the
#: item that binds this part and exactly these bytes. ``open``: that item has no decision.
#: ``rejected``: it was rejected. ``not_bound``: its decision names no verb, or another line's
#: digest than the item's. ``stale_item``: the part has items, none for these bytes (the drawing
#: was made again since). ``no_item``: the part has none. ``mismatch``: a release file was read
#: and names an item the queue does not hold for these bytes, or other bytes; or the items
#: file holds a line the run's write account does not name, so no release command listed it.
ReleaseStanding = Literal[
    "released", "open", "rejected", "not_bound", "stale_item", "no_item", "mismatch"
]


@dataclass(frozen=True)
class ReleaseClaim:
    """What a release file beside a drawing says: the item it names and the record's sha256."""

    item_id: str
    record_sha256: str


@dataclass(frozen=True)
class ReleaseState:
    """Whether a drawing is released, as the run's queue alone says it, and why not if not."""

    standing: ReleaseStanding
    why: str
    #: The item that binds this part and these bytes, where the queue holds one.
    sign_off: DrawingSignOff | None = None

    @property
    def released(self) -> bool:
        """Whether the drawing is released: only an approve bound to these bytes makes it so."""
        return self.standing == "released"


def _unaccounted_words(run_dir: Path, found: DrawingSignOff) -> str:
    """Why no drawing of a run reads released while its items file fails its write account.

    Says whose line it is: this drawing's own, which no release command listed, or another's,
    named by its part where it is a drawing's, with this drawing's own listing left standing.
    And the way out, which is the same either way.
    """
    others = sorted(
        {s.part for s in drawing_sign_offs(run_dir) if not s.own_line_listed} - {found.part}
    )
    way_out = (
        "The way out: where a listing was cut short, `physgate resume` on the run lets the "
        "queue's writer cut the torn line; any other line was written by something else and "
        "the run's queue file must be looked at, since nothing here removes a line"
    )
    detail = (
        "the run's write account does not name every line of its items file: "
        f"{found.item_unaccounted}"
    )
    if not found.own_line_listed:
        return f"not released: item not raised by the release command ({detail}). {way_out}"
    whose = (
        f"the release item of the drawing of part {', '.join(others)} is not one the release "
        "command listed"
        if others
        else "a line of the items file that is no listed item's (a torn or foreign line)"
    )
    return (
        f"not released: this drawing's own item was listed by the release command, but {whose}, "
        f"and while that stands no drawing of the run reads released ({detail}). {way_out}"
    )


def released(
    run_dir: Path, part: str, record_sha256: str, *, claimed: ReleaseClaim | None = None
) -> ReleaseState:
    """Whether the drawing of ``part`` whose record has ``record_sha256`` is released.

    Answered from the run's queue and nothing else: its items file, held to the run's write
    account (:func:`drawing_sign_offs`), and its decisions file. A drawing is released when the
    item that binds this part and exactly these bytes has an approve bound to the item's own
    line, and the items file is line for line what the account names: an item line appended by
    anything but the release command is a mismatch and never a release. The decisions file is
    held to no account, so the signature is as strong as write access to the run directory's
    decisions file: an approve line appended there by hand, in the writer's form and bound to a
    properly listed item's line, reads as a person's. The OS layer keeps a session from writing
    there; nothing here keeps another process of the operator's user from it. A file beside the
    drawing
    that says so is a copy, never the authority: where one was read, ``claimed`` is what it
    says, and one that names another item than the queue's, or other bytes, is a mismatch and
    never a release, whatever the queue holds. Read without writing.

    Raises:
        QueueError: the queue holds a line the writer could not have written, or is not read.
    """
    of_part = [s for s in drawing_sign_offs(run_dir) if s.part == part]
    found = next((s for s in of_part if s.record_sha256 == record_sha256), None)
    if claimed is not None and (
        found is None or claimed.item_id != found.item_id or claimed.record_sha256 != record_sha256
    ):
        why = (
            "the release file names an item the queue does not hold for this record, or "
            "another record than this one"
        )
        return ReleaseState("mismatch", why, found)
    if found is not None and found.item_unaccounted is not None:
        return ReleaseState("mismatch", _unaccounted_words(run_dir, found), found)
    if found is None:
        if of_part:
            why = (
                "the queue's items for this part bind other bytes: the drawing was made again, "
                "and a drawing made again needs a new item"
            )
            return ReleaseState("stale_item", why)
        return ReleaseState("no_item", "the queue holds no release item for this part")
    decision = found.decision
    if decision is None:
        return ReleaseState("open", "the release item is open: no person has decided it", found)
    if decision.verb == "reject":
        return ReleaseState("rejected", "the release item was rejected", found)
    if decision.verb != "approve" or decision.shown_sha256 != found.item_sha256:
        why = "the decision on the release item is not an approve bound to the item's line"
        return ReleaseState("not_bound", why, found)
    return ReleaseState("released", "an approve is bound to the item that binds this record", found)


def raise_drawing_release(
    run_dir: Path,
    bound: DrawingBound,
    *,
    trajectories: tuple[str, ...] = (),
    clock: Callable[[], datetime] = utc_now,
) -> QueueItem:
    """List the release item of the drawing ``bound`` names in the queue of a run that has ended.

    For a command, after the run; the run's loop never calls it. The item goes into the run's own
    items file through the queue's one writer, and is named in the run's write account before it
    is written, as every line of a held record is: a later opening of the run finds it an
    orchestrator's write. The same drawing raised again is the item already listed, and nothing
    is written; a drawing made again has another sha256 and is listed as a new item beside the
    old one, whose decision does not carry over.

    Refused unless the run is over (:func:`why_not_over`): while a run can still go on, its loop
    holds the items file, a session's start is compared with it, and an open item would change
    what a waiting run does next.

    Raises:
        QueueError: the run has no log or is not over, a command is driving it, it is open in
            this process, keeps no write
            account or one that does not read, already lists an item of this id that binds
            something else, or its queue holds a line the writer could not have written.
        CorruptEventLogError: the run's log does not replay.
    """
    run_dir = Path(run_dir)
    # Held to the end: a command that started driving the run during the raise would find a
    # line in its queue, and one in its account, that it did not write.
    with _undriven(run_dir, "no drawing's release item is listed in its queue"):
        return _raise_drawing_release(run_dir, bound, trajectories, clock)


def _raise_drawing_release(
    run_dir: Path, bound: DrawingBound, trajectories: tuple[str, ...], clock: Callable[[], datetime]
) -> QueueItem:
    """:func:`raise_drawing_release`, inside the run directory's lock."""
    events = events_of_run(run_dir)
    if not events:
        msg = "a drawing's release item is listed in a run's queue, and this is no run"
        raise QueueError(msg, run_dir=str(run_dir))
    view = read_queue(run_dir)
    going = why_not_over(events, view)
    if going is not None:
        msg = "a drawing's release item is listed once its run is over, and this run is not"
        raise QueueError(msg, run_dir=str(run_dir), reason=going)
    run_id = events[0].run_id
    item = drawing_release_item(
        item_id=drawing_release_item_id(run_id, bound),
        run_id=run_id,
        bound=bound,
        trajectories=trajectories,
        ts=utc_stamp(clock()),
    )
    listed = next((i for i in view.items if i.item_id == item.item_id), None)
    if listed is not None:
        if listed.drawing != bound:
            msg = "the run already lists an item of this id that binds another drawing"
            raise QueueError(msg, item=item.item_id)
        return listed
    if account_of(run_dir) is not None:
        # Its record's writer holds the items file at the size it made it, and would refuse its
        # own next line after a line of another writer's.
        msg = "the run is open in this process, so nothing but its own record writes its queue"
        raise QueueError(msg, run_dir=str(run_dir))
    _, problem = read_account(run_dir / ACCOUNT_NAME)
    if problem is not None:
        # An item no account names would read, at the run's next opening, as a line no
        # orchestrator wrote; so none is written where it could not be named.
        msg = "the run's write account cannot name the item, so the item is not listed"
        raise QueueError(msg, run_dir=str(run_dir), reason=problem)
    account = WriteAccount(run_dir / ACCOUNT_NAME)
    try:
        ApprovalQueue(run_dir / QUEUE_NAME, clock=clock, account=account).add(item)
    finally:
        account.close()
    return item


# -- a failing line of the bill of materials, raised after the run's end --------------------

#: What the queue says of a failing line's item. ``open``: no decision. ``accepted``: an
#: approve, with its reason, bound to the item's own line. ``returned``: a reject, with its
#: note, bound to the item's own line: the line goes back to the electrical role, for the next
#: run. ``not_bound``: a decision that names no verb, another line's digest than the item's, or
#: an approve with no reason. ``unaccounted``: the items file holds a line the run's write
#: account does not name, so no command listed it through the queue's writer.
BomStanding = Literal["open", "accepted", "returned", "not_bound", "unaccounted"]


@dataclass(frozen=True)
class BomLineReturn:
    """A failing line's item as the run's queue holds it, and what a person decided of it."""

    item_id: str
    item_sha256: str
    bound: BomLineBound
    standing: BomStanding
    why: str
    #: The person's note: the reason an accepted line is accepted for, or what a returned line
    #: is to change. ``None`` where the item is open or its decision carries none.
    note: str | None = None
    resolved_by: str | None = None
    ts: str | None = None


def _bom_standing(
    digest: str, taken: QueueResolution | None, unaccounted: str | None
) -> tuple[BomStanding, str]:
    """What one failing line's item stands as, and why, from its decision and the account."""
    if unaccounted is not None:
        why = f"the run's write account does not name every line of its items file: {unaccounted}"
        return "unaccounted", why
    if taken is None:
        return "open", "the item is open: no person has decided it"
    if taken.verb is None or taken.shown_sha256 != digest:
        return "not_bound", "the decision is not one taken with a verb on the item's own line"
    if taken.verb == "reject":
        return "returned", "returned to the electrical role, recorded for the next run"
    if taken.verb != "approve" or taken.note is None:
        return "not_bound", "the line is accepted only by an approve that says why"
    return "accepted", "accepted as it is, for the reason its note gives"


def bom_line_returns(run_dir: Path) -> tuple[BomLineReturn, ...]:
    """Every failing line's item in the run's queue, oldest first, each with what was decided.

    Read without writing, through the reader every listing uses. Where the queue holds such an
    item, the items file is also held to the run's write account, whole, by the check a run's
    opening makes of it: one line no account line names makes every failing line's item read
    ``unaccounted``, so an item appended by hand never reads as returned or accepted. The
    decisions file is held to no account: whoever decides writes it. A queue with no failing
    line's item is read exactly as every listing reads it, and the account is not opened.

    Raises:
        QueueError: the queue holds a line the writer could not have written, or is not read.
    """
    run_dir = Path(run_dir)
    try:
        held: HeldFile | None = HeldFile(run_dir / QUEUE_NAME)
    except (OSError, RecordMovedError):
        held = None
    view = read_queue(run_dir)
    if not any(item.bom_line is not None for item in view.items):
        return ()
    entries, problem = read_account(run_dir / ACCOUNT_NAME)
    unaccounted = _items_unaccounted(held, entries, problem)
    decided = {decision.item_id: decision for _, decision in view.decisions}
    found: list[BomLineReturn] = []
    for item in view.items:
        if item.bom_line is None:
            continue
        digest = view.digests[item.item_id]
        taken = decided.get(item.item_id)
        standing, why = _bom_standing(digest, taken, unaccounted)
        found.append(
            BomLineReturn(
                item_id=item.item_id,
                item_sha256=digest,
                bound=item.bom_line,
                standing=standing,
                why=why,
                note=None if taken is None else taken.note,
                resolved_by=None if taken is None else taken.resolved_by,
                ts=None if taken is None else taken.ts,
            )
        )
    return tuple(found)


#: What names a run's failing lines: the lines themselves, or a reading of them from the run's
#: log as it is read under the run directory's lock.
BomLines = Sequence[BomLineBound] | Callable[[Sequence[Event]], Sequence[BomLineBound]]


def raise_bom_lines(
    run_dir: Path,
    bounds: BomLines,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> tuple[QueueItem, ...]:
    """List one item for each failing line ``bounds`` names, in the queue of a run that is over.

    ``bounds`` is the lines, or a function that gives them from the run's log: called with the
    log as it is read here, under the run directory's lock, from which the run's id and whether
    it is over are also read. So no item binds a line read from another log than its run's.

    For a command, after the run; the run's loop never calls it. Each item goes into the run's
    own items file through the queue's one writer, named in the run's write account before it
    is written, so a later opening of the run finds it an orchestrator's write. A line already
    listed for the same verdict on the same sheet is the item already there, and nothing is
    written for it. With no new line to list, the run's queue and its write account are not
    opened, and nothing is written.

    Refused, before anything is written, unless the run is over (:func:`why_not_over`): while a
    run can still go on, its loop holds the items file, and an open item would change what a
    waiting run does next. That holds where ``bounds`` is empty too: whether a run has a failing
    line is asked once it is over, so the answer is the same however often it is asked.

    Raises:
        QueueError: the run has no log or is not over, a command is driving it, it is open in
            this process, keeps no write account or one that does not read, or its queue holds
            a line the writer could not have written.
        CorruptEventLogError: the run's log does not replay.
    """
    run_dir = Path(run_dir)
    # Held to the end, as a drawing's raise holds it: a command that started driving the run
    # meanwhile would find lines in its queue and its account that it did not write.
    with _undriven(run_dir, "no failing line's item is listed in its queue"):
        return _raise_bom_lines(run_dir, bounds, clock)


def _raise_bom_lines(
    run_dir: Path, bounds: BomLines, clock: Callable[[], datetime]
) -> tuple[QueueItem, ...]:
    """:func:`raise_bom_lines`, inside the run directory's lock."""
    events = events_of_run(run_dir)
    if not events:
        msg = "a failing line's item is listed in a run's queue, and this is no run"
        raise QueueError(msg, run_dir=str(run_dir))
    # The lines are read from this log, before whether the run is over is asked of it: a log
    # that does not give its lines says why first, as the check says it.
    lines = tuple(bounds(events) if callable(bounds) else bounds)
    view = read_queue(run_dir)
    going = why_not_over(events, view)
    if going is not None:
        msg = "a failing line's item is listed once its run is over, and this run is not"
        raise QueueError(msg, run_dir=str(run_dir), reason=going)
    run_id = events[0].run_id
    stamp = utc_stamp(clock())
    # Each line once, in the order given: the same line named twice is one item.
    wanted = [
        bom_line_item(item_id=bom_line_item_id(run_id, bound), run_id=run_id, bound=bound, ts=stamp)
        for bound in dict.fromkeys(lines)
    ]
    already = {item.item_id: item for item in view.items}
    for item in wanted:
        there = already.get(item.item_id)
        if there is not None and there.bom_line != item.bom_line:
            msg = "the run already lists an item of this id that binds another line"
            raise QueueError(msg, item=item.item_id)
    new = [item for item in wanted if item.item_id not in already]
    if new:
        opened = account_of(run_dir)
        if opened is not None:
            # The run's own record holds the items file at the size it made it.
            msg = "the run is open in this process, so only its own record writes its queue"
            raise QueueError(msg, run_dir=str(run_dir))
        _, problem = read_account(run_dir / ACCOUNT_NAME)
        if problem is not None:
            # A line no account names would read, at the run's next opening, as one no
            # orchestrator wrote; so none is written where it could not be named.
            msg = "the run's write account cannot name a failing line's item, so none is listed"
            raise QueueError(msg, run_dir=str(run_dir), reason=problem)
        account = WriteAccount(run_dir / ACCOUNT_NAME)
        try:
            queue = ApprovalQueue(run_dir / QUEUE_NAME, clock=clock, account=account)
            for item in new:
                queue.add(item)
        finally:
            account.close()
    return tuple(already.get(item.item_id, item) for item in wanted)


def why_not_over(events: list[Event], view: QueueView) -> str | None:
    """Why the run ``events`` replays as can still go on, or ``None`` when it is over.

    Over: its next step is ``done``; and, in a run that acts on decisions, none of its own items
    is open and it has taken every decision made on one, a held one confirmed. A run that only
    records acts on no decision, so an item it left open moves nothing. A drawing's release item
    and a failing line's item are not the run's own, and neither holds a run open nor is held
    against it.

    Raises:
        CorruptEventLogError: the log does not replay.
    """
    # Imported here: the replay reads this module.
    from physgate.orchestrator.replay import replay

    state = replay(events)
    step = state.next_step().kind
    if step != "done":
        return f"its next step is {step}"
    if not state.acts:
        return None
    own = {item.item_id for item in view.items if item.source not in AFTER_RUN_SOURCES}
    still_open = [item.item_id for item in view.open_items() if item.item_id in own]
    if still_open:
        return f"it acts on decisions, and {still_open[0]} is open"
    for _, decision in view.decisions:
        taken = state.taken.get(decision.item_id)
        held = taken is not None and taken.why_not == "held_os_layer_off"
        if decision.item_id in own and (
            taken is None or (held and decision.item_id not in state.confirmed)
        ):
            return f"it acts on decisions, and has not taken the one on {decision.item_id}"
    return None


class ApprovalQueue:
    """The one writer of a run's approval queue.

    Opening it creates the files and cuts a torn final line, which is right for the writer and
    wrong for anything that only reads: a reader goes through :func:`read_queue`.
    """

    def __init__(
        self,
        path: Path,
        *,
        clock: Callable[[], datetime] = utc_now,
        decisions_refused_later: bool = False,
        account: WriteAccount | None = None,
    ) -> None:
        """Open or create the queue at ``path``.

        ``decisions_refused_later`` is the run's own opener's: a decisions line the reader refuses
        is then refused by the next :meth:`refresh`, where the loop records it, and does not stop
        the run from opening. ``account`` is the run's write account, which names every item
        before it is listed.

        Raises:
            QueueError: a complete line is not a record, or does not follow from the lines
                before it (an item listed twice, a decision on no open item).
        """
        self.path = Path(path)
        if self.path.name != QUEUE_NAME:
            msg = "the approval queue's items file is always named the same in its run directory"
            raise QueueError(msg, queue=str(self.path), expected=QUEUE_NAME)
        self.decisions_path = self.path.with_name(DECISIONS_NAME)
        self._clock = clock
        #: What this writer knows of its items file, taken at its first read.
        self._held: HeldFile | None = None
        self._account = account
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=True)
        self.decisions_path.touch(exist_ok=True)
        try:
            self.refresh()
        except QueueError as exc:
            # A person writes the decisions file: a line of it that does not read is recorded by
            # the loop as an incident at its first read of the decisions, never a run that cannot
            # open. Every item is read by then; the refusal is read again there.
            named = exc.context.get("queue", "")
            if not decisions_refused_later or Path(named) != self.decisions_path:
                raise

    @property
    def held(self) -> HeldFile | None:
        """What this writer knows of its items file, from its first read on."""
        return self._held

    def refresh(self) -> None:
        """Read both files again: a person may have decided since they were last read.

        Raises:
            QueueError: a complete line is not a record of its file's kind, or does not
                follow from the lines before it.
        """
        if self._held is not None:
            # Read again, the items file is still the one this writer holds, at the size it made
            # it: anything else wrote or replaced it, and nothing of it is read.
            self._held.require_current()
        self._records = _Records()
        # The items file has one writer, this one, so a torn tail there is this writer's own
        # interrupted write and is cut. The decisions file is appended to by whoever decides,
        # whenever they decide, so a torn tail there may be a write still in progress: it is
        # left for the decision function to cut, under its lock.
        try:
            items = _read_path(self.path, QUEUE_READ_CAP) or b""
        except OSError as exc:
            raise _unreadable(self.path, exc) from None
        try:
            decided = _read_path(self.decisions_path, DECISIONS_READ_CAP) or b""
        except OSError as exc:
            raise _unreadable(self.decisions_path, exc) from None
        good_end = _parse(items, _ITEM, self._records, name=str(self.path))
        if len(items) != good_end:
            with self.path.open("r+b") as handle:
                handle.truncate(good_end)
        if self._held is None:
            self._held = HeldFile(self.path, account=self._account)
        _parse(decided, _DECISION, self._records, name=str(self.decisions_path))

    def _append(self, record: QueueItem) -> None:
        try:
            self._records.check(record)
        except ValueError as exc:
            raise QueueError(str(exc), queue=str(self.path)) from None
        # Every listed item has a decisions file beside it, so it can always be decided: the
        # decision function never creates one, and refuses a run whose file has gone.
        self.decisions_path.touch(exist_ok=True)
        held = self._held if self._held is not None else HeldFile(self.path, account=self._account)
        held.require_current()
        payload = record.model_dump_json().encode() + b"\n"
        held.intend(payload)
        with self.path.open("ab") as handle:
            opened = os.fstat(handle.fileno())
            if (opened.st_dev, opened.st_ino) != held.identity:
                msg = "the record is no longer the file this writer holds"
                raise RecordMovedError(msg, path=str(self.path))
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        held.wrote(payload)
        self._records.record(record)

    def add(self, item: QueueItem) -> None:
        """List ``item``, synced before returning."""
        self._append(item)

    def resolve(self, item_id: str, *, decision: str, resolved_by: str) -> QueueResolution:
        """Record a person's decision on an open item, through :func:`record_decision`."""
        record = record_decision(
            self.path.parent,
            item_id,
            decision=decision,
            resolved_by=resolved_by,
            clock=self._clock,
        )
        self.refresh()
        return record

    def open_items(self) -> list[QueueItem]:
        """Items no decision has been recorded for, oldest first."""
        return self._records.open_items()

    def items(self) -> list[QueueItem]:
        """Every item, oldest first."""
        return list(self._records.items.values())
