"""A run's cost: its tokens at a dated sheet's prices, one line per run in a trend file.

ARCH-150 asks for the cost of every run, recorded and trended. The tokens come from
the run's own token account; the prices come from a **dated price sheet**, one JSON
file per date in ``prices/``, which names the page its prices were read from, when,
and the digest of the page as read, and the same for its exchange rate.

**A price change is a decision, not an edit.** A sheet is never edited; a new price
is a new dated sheet. The code holds each sheet's digest beside its date, so an
edited sheet does not load, and every cost line carries its sheet's date and digest,
so the trend's reader refuses a date that arrives with another digest.

**The cost line never mixes auth modes silently.** A run on the subscription is not
billed per token: its figure is what the tokens would cost at list price, and the
line says so in its ``basis``, which the line's own schema ties to the auth mode. A
run on an API key is priced at the sheet's list prices, which is what the tokens
were billed at unless the account has terms the sheet does not know.

A token is priced at the model that spent it: the decomposition model, the model of
the role a session worked for, or the model a reviewer reported, the plan's reviewer
among them. A model the sheet does not price is refused, never priced at zero.

**A cache write is priced at the rate of the cache it went to.** The five-minute and
the one-hour cache are billed at different write rates, and the run's account does
not say which a write went to. The first sheet priced every write at the five-minute
rate, on the premise that the binary sets no time to live; on the subscription it
writes one-hour entries, so every such line was low. A sheet that prices per call
(``cache_write_ttl: per_call``) carries both rates, and each call's writes are split
by what its own result event recorded (``calls.read_call``). A call whose split was
not read is priced at the five-minute rate and named, and the line is marked a
**lower bound** (``lower_bound``) wherever a call's cache lifetime was not read or its
result was not reached, or its stream is not the one sealed when its session ended
(named in ``seal_broken``, and read not at all). A result not reached is a review's under
a review root the reader did not name, which the operator UI's server never can.

**Every call is held to the binary's own figure.** Where a call's result reports
``total_cost_usd``, the line keeps it beside the call's price, and the line's
reconciliation names every call whose two figures disagree, never averaging them away.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.evaluation.observe.calls import (
    CacheWrites,
    RecordedCall,
    run_calls,
    stream_seals,
    unnamed_plan_calls,
)
from physgate.evaluation.observe.exceptions import (
    ManifestError,
    NotEndedError,
    PriceSheetError,
    TrendError,
)
from physgate.evaluation.observe.manifest import Sha256, read_manifest, read_run_events
from physgate.evaluation.observe.ratio import RATIO_KIND, RatioLine
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.common import (
    AuthMode,
    ModelString,
    NonEmptyStr,
    Timestamp,
    first_problem,
)
from physgate.orchestrator.events import (
    LIMIT_CAUSE,
    DesignReviewRan,
    Event,
    LeftoverRead,
    ReviewRan,
    ReviewUnavailable,
    SessionEnded,
    SessionSpawned,
    StageEntered,
    TokensUsed,
    planned_subtasks,
)
from physgate.orchestrator.exceptions import OrchestratorError, RunStateError
from physgate.orchestrator.protocols import Usage
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.run_config import RunConfig
from physgate.orchestrator.session_ends import halted_with, open_sessions
from physgate.orchestrator.usage_limit import resume_after
from physgate.orchestrator.waiting import RESTART

PRICES = Path(__file__).resolve().parent / "prices"

#: Every sheet's digest, by its date: the sheet as it was read and recorded. A sheet
#: whose bytes differ from its digest here does not load.
KNOWN_SHEETS: dict[str, str] = {
    "2026-09-27": "887b0f8875a04c5a0f482836dbaf6b0d9a1bfe42c2b1887f9bb8c9f3ea2dec54",
    "2026-10-16": "7e41d3e899ecc07ca6f64cba2aa29aa17a6964ceba8e99c9cd7b3ab2024f1da6",
}

#: How far a call's price may lie from the binary's own figure and still agree with it: a
#: billionth of a dollar, the noise of the binary's floating-point sum and never a token.
RECONCILE_TOLERANCE_USD = Decimal("0.000000001")

IsoDate = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\d$")]
Url = Annotated[str, StringConstraints(pattern=r"^https://\S+$")]
Price = Annotated[Decimal, Field(ge=0)]
_MTOK = Decimal(1_000_000)
_ZERO = Usage(
    input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ModelPrice(_Frozen):
    """One model's list prices, in USD per million tokens, per token class.

    ``cache_write`` is the five-minute cache's write rate; ``cache_write_1h`` the
    one-hour cache's, on a sheet that prices each call's writes by the cache they went
    to, and absent from one that prices every write at the five-minute rate.
    """

    input: Price
    cache_write: Price
    cache_read: Price
    output: Price
    cache_write_1h: Price | None = None

    def usd(self, usage: Usage, writes: CacheWrites | None = None) -> Decimal:
        """What ``usage`` costs at these prices.

        With ``writes``, the call's cache writes by the cache they went to, each part is
        priced at its own rate; without, every write is priced at the five-minute rate.

        Raises:
            PriceSheetError: ``writes`` does not add up to the cache writes in ``usage``,
                or names one-hour writes these prices give no rate for.
        """
        written = usage.cache_creation_input_tokens * self.cache_write
        if writes is not None:
            if writes.total() != usage.cache_creation_input_tokens:
                msg = "a call's cache writes by time to live do not add up to what it wrote"
                raise PriceSheetError(
                    msg,
                    split=str(writes.total()),
                    written=str(usage.cache_creation_input_tokens),
                )
            if writes.one_hour and self.cache_write_1h is None:
                msg = "the sheet gives no one-hour cache-write rate for a call that paid it"
                raise PriceSheetError(msg)
            written = writes.five_minute * self.cache_write + writes.one_hour * (
                self.cache_write_1h or Decimal(0)
            )
        return (
            usage.input_tokens * self.input
            + written
            + usage.cache_read_input_tokens * self.cache_read
            + usage.output_tokens * self.output
        ) / _MTOK


class ExchangeRate(_Frozen):
    """The USD to NOK rate a sheet converts with, and where and when it was read."""

    usd_to_nok: Annotated[Decimal, Field(gt=0)]
    #: The date the rate is for, which may precede the sheet's (a weekend, a holiday).
    date: IsoDate
    series: NonEmptyStr
    source: Url
    retrieved: Timestamp


class PriceSheet(_Frozen):
    """The prices of one date, with the page they were read from."""

    date: IsoDate
    source: Url
    retrieved: Timestamp
    #: The digest of the page as it was read, kept with the evidence of the reading.
    page_sha256: Sha256
    note: NonEmptyStr
    #: How cache writes are priced. ``5m``: every write at ``cache_write``, the
    #: five-minute rate (the first sheet's premise, that the binary marks its breakpoints
    #: with no time to live; on the subscription it writes one-hour entries). ``per_call``:
    #: each call's writes at the rate of the cache its own result says they went to, so
    #: every model carries ``cache_write_1h`` as well.
    cache_write_ttl: Literal["5m", "per_call"]
    usd_per_mtok: dict[ModelString, ModelPrice]
    exchange: ExchangeRate

    @model_validator(mode="after")
    def _one_hour_rate_follows_the_ttl(self) -> PriceSheet:
        per_call = self.cache_write_ttl == "per_call"
        for model, price in self.usd_per_mtok.items():
            if (price.cache_write_1h is not None) != per_call:
                msg = (
                    f"{model}: a sheet that prices writes per call gives a one-hour rate for "
                    "every model, and a five-minute sheet gives none"
                )
                raise ValueError(msg)
        return self


class DatedSheet(_Frozen):
    """A price sheet as loaded, with the digest of its file."""

    sheet: PriceSheet
    sha256: Sha256


def load_price_sheet(
    date: str, *, directory: Path = PRICES, known: dict[str, str] | None = None
) -> DatedSheet:
    """The price sheet of ``date``, held to the digest recorded for it.

    Raises:
        PriceSheetError: no sheet is recorded for the date, its file is missing or
            not the one recorded, it is incomplete, or it names another date.
    """
    known = KNOWN_SHEETS if known is None else known
    if date not in known:
        msg = "no price sheet is recorded for this date"
        raise PriceSheetError(msg, date=date)
    path = directory / f"{date}.json"
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        msg = "the price sheet recorded for this date is missing"
        raise PriceSheetError(msg, date=date, path=str(path)) from None
    digest = hashlib.sha256(raw).hexdigest()
    if digest != known[date]:
        msg = "the price sheet is not the one recorded for its date: a new price is a new sheet"
        raise PriceSheetError(msg, date=date, recorded=known[date], found=digest)
    try:
        sheet = PriceSheet.model_validate_json(raw)
    except ValidationError as exc:
        msg = "the price sheet is incomplete"
        raise PriceSheetError(msg, date=date, reason=first_problem(exc)) from None
    if sheet.date != date:
        msg = "the price sheet names another date than its file"
        raise PriceSheetError(msg, date=date, named=sheet.date)
    return DatedSheet(sheet=sheet, sha256=digest)


class CostRow(_Frozen):
    """One model's tokens in a run and what they cost."""

    model: ModelString
    tokens: Usage
    usd: Decimal


class CallCost(_Frozen):
    """One call at the line's prices, beside what the binary itself said it cost."""

    #: The account's attribution of the call: ``decomposition:``, ``session:`` or
    #: ``reviewer:`` and its session id.
    attribution: NonEmptyStr
    model: ModelString
    tokens: Usage
    #: Its cache writes by the cache they went to, from its result; ``None`` where no
    #: result was read, and then every write is priced at the five-minute rate. Fewer than
    #: its tokens' writes where the result leaves a compaction's call out of them: the rest is
    #: priced at the five-minute rate.
    cache_writes: CacheWrites | None
    usd: Decimal
    #: The binary's own figure for the call (``total_cost_usd``); ``None`` where no
    #: result reporting one was read.
    binary_usd: Decimal | None
    #: Whether the two figures agree within ``RECONCILE_TOLERANCE_USD``; ``None``
    #: where there is no binary figure to hold the call to.
    agrees: bool | None
    #: The call's stream is not the one sealed when its session ended: nothing in it was
    #: read, and the call is priced as one whose result was not.
    seal_broken: bool = False


class Reconciliation(_Frozen):
    """The line held to the binary's own figures, call by call. A disagreement is named."""

    #: The binary's figures, summed over every call that has one.
    binary_usd: Decimal
    #: The line's figures over the same calls.
    priced_usd: Decimal
    #: The calls whose two figures disagree.
    differs: tuple[NonEmptyStr, ...]
    #: The calls with no binary figure read: no result, or no review root named for it. Also,
    #: by its place beneath the run, each plan call that was started and is on no line of the
    #: log: its spend is in no figure.
    unread: tuple[NonEmptyStr, ...]
    #: The calls with cache writes whose time to live was not read, all of them or a
    #: compaction's: priced at the
    #: five-minute rate, so the line is a lower bound for them.
    ttl_unread: tuple[NonEmptyStr, ...]
    #: The calls whose stream is not the one sealed when their session ended: none of it
    #: read, so each is also unread. Absent from lines written before the seal was held.
    seal_broken: tuple[NonEmptyStr, ...] = ()


class CostLine(_Frozen):
    """One run's cost at one sheet's prices: a line of the trend file."""

    manifest_id: Sha256
    run_id: NonEmptyStr
    started: Timestamp
    auth: AuthMode
    endpoint: NonEmptyStr
    #: What the figure is: the list price of tokens billed on an API key, or, on the
    #: subscription, an estimate of what the tokens would cost at list price.
    basis: Literal["list_price", "list_price_estimate"]
    prices_date: IsoDate
    prices_sha256: Sha256
    usd_to_nok: Decimal
    usd_to_nok_date: IsoDate
    rows: tuple[CostRow, ...]
    usd: Decimal
    nok: Decimal
    #: Some of the run's usage was read from a stream with no result: the figure may
    #: be short of what was spent.
    partial: bool
    #: What reviewing spent, by subtask: every review of its attempts, verdict or not.
    #: The plan's review, before any subtask, is under ``(plan review, round <n>)``, a
    #: line per round. A review left over from a killed orchestrator names no subtask,
    #: and is under ``(left over)``. Absent from lines written before reviews were real.
    review_tokens: dict[NonEmptyStr, Usage] = Field(default_factory=dict)
    #: Every call priced, with the binary's own figure beside it. Empty on a line priced
    #: without the calls' records, as every line before the per-call sheet was.
    calls: tuple[CallCost, ...] = ()
    #: The line held to the binary's figures; ``None`` where the records were not read.
    reconciliation: Reconciliation | None = None
    #: The figure is a lower bound: some call's cache writes were priced at the
    #: five-minute rate because the cache they went to was not read, some call's
    #: result was not reached, or some response was cut short (its usage below, counted or
    #: not). With a reconciliation and no cut response, exactly when it names a call unread.
    #: Absent from lines written before the mark, which read as unmarked.
    lower_bound: bool = False
    #: The usage of responses the binary cut short, by call: what each started with. It is not
    #: in the binary's per-model totals, so no figure of this line prices it; the result's
    #: top-level usage counts it and the API may have billed it, so whether it was billed is
    #: unknown, and a line with any is a lower bound. Left out of a line with none, so such a
    #: line keeps its bytes.
    not_in_binary_totals_billing_unknown: dict[NonEmptyStr, Usage] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    #: The usage of responses the binary cut short that its per-model totals count, by call:
    #: what each started with. It is priced in this line's figures, as the totals count it;
    #: what each streamed before it was cut is in no figure, so a line with any is a lower
    #: bound. Left out of a line with none, so such a line keeps its bytes.
    cut_short_in_binary_totals: dict[NonEmptyStr, Usage] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    #: The difference a recorded or resolved account settled, by call: the binary's totals less
    #: every line of the session's stream, which no line of it explains. Priced in this line's
    #: figures, as the totals count it. Left out of a line with none, so such a line keeps its
    #: bytes.
    unreconciled: dict[NonEmptyStr, Usage] = Field(default_factory=dict, exclude_if=lambda v: not v)

    @model_validator(mode="after")
    def _basis_follows_auth(self) -> CostLine:
        wanted = "list_price_estimate" if self.auth == "subscription" else "list_price"
        if self.basis != wanted:
            msg = f"a run on {self.auth} is costed as {wanted}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_lower_bound_says_so(self) -> CostLine:
        held = self.reconciliation
        cut = self.not_in_binary_totals_billing_unknown or self.cut_short_in_binary_totals
        if held is not None and self.lower_bound != bool(cut or held.unread or held.ttl_unread):
            msg = "a line is a lower bound exactly when it names a call unread or a cut response"
            raise ValueError(msg)
        if cut and not self.lower_bound:
            msg = "a line with a cut response, whose billing is not all known, is a lower bound"
            raise ValueError(msg)
        return self


def _role_model(config: RunConfig, session_id: str) -> str:
    models = set(config.models.roles.values())
    if len(models) != 1:
        msg = "the log does not say which role a session worked for, and roles differ in model"
        raise ManifestError(msg, session_id=session_id)
    return models.pop()


def _one_reviewer_model(config: RunConfig, attribution: str, msg: str) -> str:
    """The run's one pinned reviewer model; ``msg`` refuses a run that pinned several."""
    models = set(config.models.reviewers.values())
    if len(models) == 1:
        return models.pop()
    raise ManifestError(msg, attribution=attribution)


def _plan_review_session(review: DesignReviewRan) -> str | None:
    """The session a plan's review spent under, as its verdict or its unavailable part names."""
    if review.result is not None:
        return review.result.session_id
    return review.unavailable.session_id if review.unavailable is not None else None


def _model_of(attribution: str, config: RunConfig, events: list[Event]) -> str:
    kind, who = attribution.split(":", 1)
    if kind == "decomposition":
        return config.models.decomposition
    if kind == "reviewer":
        for e in events:
            if isinstance(e, ReviewRan) and e.result.session_id == who:
                return e.result.reviewer_model
            if isinstance(e, ReviewUnavailable) and e.session_id == who and e.reviewer_model:
                return e.reviewer_model
            if isinstance(e, DesignReviewRan) and _plan_review_session(e) == who:
                if e.result is not None:
                    return e.result.reviewer_model
                if e.unavailable is not None and e.unavailable.reviewer_model:
                    return e.unavailable.reviewer_model
                # No verdict and no model named: the run's one reviewer model, if it pinned one.
                msg = "the log does not say which model the plan's review ran on; reviewers differ"
                return _one_reviewer_model(config, attribution, msg)
        # A module review's try that ended the run for a while and left no line naming it, only
        # its tokens and the halt or incident written at once with them (by the shared end
        # rule): the review of the subtask whose review stage it was taken at, priced at that
        # subtask's role's reviewer.
        halted = _halted_review(who, events)
        if halted is not None:
            role = _role_of(halted.subtask_id, events)
            if role is not None and role in config.models.reviewers:
                return config.models.reviewers[role]
            msg = "the log does not say which role a halted review was for, and reviewers differ"
            return _one_reviewer_model(config, attribution, msg)
        # A review whose orchestrator died before it recorded anything, found at the resume: the
        # review stage it was spawned at names its subtask, and so its role. A log with no such
        # line names none, and the review is priced at the one reviewer model if the run pinned
        # only one.
        if any(isinstance(e, LeftoverRead) and e.session_id == who for e in events):
            role = _role_of(_spawned_for(who, events, "review") or "", events)
            if role is not None and role in config.models.reviewers:
                return config.models.reviewers[role]
            msg = "the log does not say which role a left-over review was for, and they differ"
            return _one_reviewer_model(config, attribution, msg)
        msg = "a reviewer spent tokens the log records no review for"
        raise ManifestError(msg, attribution=attribution)
    if kind == "session":
        roles = {e.subtask_id: e.assigned_role for e in planned_subtasks(events)}
        for e in events:
            if isinstance(e, SessionEnded) and e.session_id == who:
                if e.subtask_id not in roles:
                    msg = f"a session ended on subtask {e.subtask_id!r}, which no line planned"
                    raise ManifestError(msg, attribution=attribution)
                return config.models.roles[roles[e.subtask_id]]
        # Left over from a killed orchestrator, so no line ends it: the stage it was spawned at
        # names its subtask.
        spawned = _spawned_for(who, events, "spawn")
        if spawned is not None and spawned in roles:
            return config.models.roles[roles[spawned]]
        return _role_model(config, who)
    msg = "tokens attributed to routing have no model to price them at"
    raise ManifestError(msg, attribution=attribution)


def _spawned_for(
    session_id: str, events: list[Event], at: Literal["spawn", "review"]
) -> str | None:
    """The subtask a session was spawned for: its spawn line's place says it.

    The loop enters a subtask's spawn stage and spawns the role session next, before it enters
    any other stage, and a review at the review stage: ``at`` is the stage of the kind of session
    asked for. ``None`` where the log holds no such spawn, as one written before spawns were
    recorded.
    """
    stage: StageEntered | None = None
    for e in events:
        if isinstance(e, StageEntered):
            stage = e
        elif isinstance(e, SessionSpawned) and e.session_id == session_id:
            return stage.subtask_id if stage is not None and stage.stage == at else None
    return None


def _halted_review(session_id: str, events: list[Event]) -> StageEntered | None:
    """The review stage a module review's try was taken at, where the try ended on the halt.

    Its tokens and then the incident or halt the loop wrote at once with them end it, by the
    shared rule (:func:`halted_with`), and no line names it; the stage the loop entered last
    before that halt is the attempt's review. ``None`` where the try ended otherwise, or the
    stage before the halt is not a review's.
    """
    end = halted_with(session_id, events)
    if end is None:
        return None
    at = next(i for i, e in enumerate(events) if e is end)
    stage = next((e for e in reversed(events[:at]) if isinstance(e, StageEntered)), None)
    return stage if stage is not None and stage.stage == "review" else None


def _role_of(subtask_id: str, events: list[Event]) -> str | None:
    planned = (e for e in planned_subtasks(events) if e.subtask_id == subtask_id)
    return next((e.assigned_role for e in planned), None)


#: Where a review's tokens go when the log names no subtask for it.
LEFT_OVER = "(left over)"


def plan_review_label(round_: int) -> str:
    """Where a round's plan review's tokens go: a line of its own, before any subtask."""
    return f"(plan review, round {round_})"


def _reviewed_subtask(session_id: str, events: list[Event]) -> str:
    """The subtask a review session judged, as its review line or its unavailable line says.

    A module review's try that ended the run for a while with no such line judged the subtask
    whose review stage it was taken at (:func:`_halted_review`).

    A plan's review judged no subtask: its line is its round's, by the round its line records,
    or, on a line written before rounds were recorded, by its place among the plan's reviews.
    """
    rounds = 0
    for e in events:
        if isinstance(e, ReviewRan) and e.result.session_id == session_id:
            return e.subtask_id
        if isinstance(e, ReviewUnavailable) and e.session_id == session_id:
            return e.subtask_id
        if isinstance(e, DesignReviewRan):
            rounds += 1
            if _plan_review_session(e) == session_id:
                return plan_review_label(e.round if e.round is not None else rounds)
    halted = _halted_review(session_id, events)
    return LEFT_OVER if halted is None else halted.subtask_id


def _plus(left: Usage, right: Usage) -> Usage:
    return Usage(**{f: getattr(left, f) + getattr(right, f) for f in Usage.model_fields})


def price_run(run_dir: Path, prices: DatedSheet, *, review_roots: Sequence[Path] = ()) -> CostLine:
    """The run's cost at ``prices``: every token the run's account holds, by model and call.

    Each call's result is read from its stream (the reviews' under ``review_roots``),
    for the time to live of its cache writes and the binary's own figure.

    Raises:
        ManifestError: the run's records do not make a manifest, a token's model cannot
            be told from them, or a call's result is another session's.
        PriceSheetError: a model the run used has no price on the sheet, or a call's
            cache writes by time to live do not add up.
    """
    manifest = read_manifest(run_dir)
    events = read_run_events(run_dir)
    attributions = TokenAccount.from_events(events).by_attribution()
    calls = run_calls(run_dir, attributions, review_roots, seals=stream_seals(events))
    unnamed = unnamed_plan_calls(run_dir, events, attributions)
    return price_events(
        manifest.config, manifest.manifest_id, events, prices, calls=calls, unnamed=unnamed
    )


def _price(model: str, prices: DatedSheet) -> ModelPrice:
    price = prices.sheet.usd_per_mtok.get(model)
    if price is None:
        msg = "the price sheet has no price for a model the run used"
        raise PriceSheetError(msg, model=model, date=prices.sheet.date)
    return price


def _split(usage: Usage, compacted: int, recorded: RecordedCall | None) -> CacheWrites | None:
    """The call's cache writes by the cache they went to, as its result says; ``None`` if unread.

    Either they are all the writes the account holds, or all but the ``compacted`` ones: the
    result's split is of the messages, and a compaction's call is no message. Any other
    difference is given as it is, for the price to refuse.
    """
    if recorded is None or recorded.cache_writes is None:
        return None
    written = usage.cache_creation_input_tokens
    whole = recorded.writes_of(written)
    messages = recorded.writes_of(written - compacted) if compacted else None
    return whole or messages or recorded.cache_writes


def _call_cost(  # noqa: PLR0913 - one call, with what its record and its result say
    attribution: str,
    model: str,
    usage: Usage,
    recorded: RecordedCall | None,
    prices: DatedSheet,
    *,
    compacted: int = 0,
) -> CallCost:
    """One call at ``prices``: its writes split as its result says, on a per-call sheet.

    ``compacted`` is how many of its cache-write tokens its compactions' calls wrote. Where the
    result's split leaves them out, no record says which cache they went to: they are priced at
    the five-minute rate, as the raw arm's are, and the call is named as one whose writes were
    not all read.
    """
    writes = _split(usage, compacted, recorded)
    split = writes if prices.sheet.cache_write_ttl == "per_call" else None
    if split is not None and split.total() + compacted == usage.cache_creation_input_tokens:
        split = split.model_copy(update={"five_minute": split.five_minute + compacted})
    usd = _price(model, prices).usd(usage, split)
    binary = recorded.binary_usd if recorded is not None else None
    return CallCost(
        attribution=attribution,
        model=model,
        tokens=usage,
        cache_writes=writes,
        usd=usd,
        binary_usd=binary,
        agrees=None if binary is None else abs(usd - binary) <= RECONCILE_TOLERANCE_USD,
        seal_broken=recorded is not None and recorded.seal_broken,
    )


def _ttl_unread(call: CallCost) -> int:
    """How many of the call's cache-write tokens no result says the cache of."""
    read = 0 if call.cache_writes is None else call.cache_writes.total()
    return max(0, call.tokens.cache_creation_input_tokens - read)


def explained_differences(line: CostLine, prices: DatedSheet) -> tuple[str, ...]:
    """The calls of ``line`` that differ from the binary by no more than their unread writes can.

    Such a call is priced low because some of its writes went to a cache no result names and
    were priced at the five-minute rate. The binary's figure then lies above the call's, and by
    no more than the one-hour rate on those writes adds. Any other difference is unexplained.
    """
    differs = () if line.reconciliation is None else line.reconciliation.differs
    found: list[str] = []
    for call in line.calls:
        price = _price(call.model, prices)
        if call.attribution not in differs or call.binary_usd is None:
            continue
        more = (price.cache_write_1h or price.cache_write) - price.cache_write
        most = _ttl_unread(call) * more / _MTOK
        if 0 < call.binary_usd - call.usd <= most + RECONCILE_TOLERANCE_USD:
            found.append(call.attribution)
    return tuple(found)


def reconcile(calls: Sequence[CallCost], unnamed: Sequence[str] = ()) -> Reconciliation:
    """``calls`` held to the binary's own figures: what agrees, what differs, what was unread.

    ``unnamed`` are the plan calls on no line of the log, each unread as well.
    """
    held = [c for c in calls if c.binary_usd is not None]
    return Reconciliation(
        binary_usd=sum((c.binary_usd or Decimal(0) for c in held), Decimal(0)),
        priced_usd=sum((c.usd for c in held), Decimal(0)),
        differs=tuple(c.attribution for c in held if c.agrees is False),
        unread=(*(c.attribution for c in calls if c.binary_usd is None), *unnamed),
        ttl_unread=tuple(c.attribution for c in calls if _ttl_unread(c)),
        seal_broken=tuple(c.attribution for c in calls if c.seal_broken),
    )


def _compaction_writes(events: Sequence[Event]) -> dict[str, int]:
    """The cache-write tokens of each call's compactions, each line counted once."""
    lines = {
        (e.attribution, e.message_id): e.usage.cache_creation_input_tokens
        for e in events
        if isinstance(e, TokensUsed) and e.compaction
    }
    found: dict[str, int] = {}
    for (attribution, _), written in lines.items():
        found[attribution] = found.get(attribution, 0) + written
    return found


def price_events(
    config: RunConfig,
    manifest_id: str,
    events: list[Event],
    prices: DatedSheet,
    *,
    calls: Mapping[str, RecordedCall] | None = None,
    unnamed: Sequence[str] = (),
) -> CostLine:
    """The cost of the tokens in ``events`` at ``prices``, from records already read.

    ``price_run`` reads them through the run's manifest, which also checks the
    commits it names in the run's repositories. This prices the same records without
    that step, for a reader that may start no process: the operator UI's server,
    which runs no git.

    ``calls`` is what each call's result recorded (``calls.run_calls``). Given, every
    call is priced on its own, its writes split by its result on a sheet that prices
    per call, and held to the binary's own figure; a call it does not hold is priced
    with every write at the five-minute rate and named as unread. Not given, the line
    has the form every line before the per-call sheet had, and on a sheet that prices
    per call every write is priced at the five-minute rate. Either way a line with a
    write whose cache was not read, or a call whose result was not, is marked
    ``lower_bound``. So is a line of a run with ``unnamed`` plan calls
    (``calls.unnamed_plan_calls``), whose spend is on no line of the log.

    A compaction's call is on the account as a line of its own, and its cache writes may be
    left out of the result's split: they are then priced at the five-minute rate and the call
    is named among those whose writes were not all read. A split that differs from the account
    by anything else is refused.

    A response the binary cut short that its per-model totals leave out is priced in no figure;
    the line names its usage apart, its billing unknown. Its call's result splits by time to
    live every cache write it counted, the cut response's among them, so that split is not read
    as the counted writes': the call's writes are priced as unread. One the totals count is
    priced as they count it and named too. The line is a lower bound whenever there is either,
    whatever else it read: what a cut response streamed is in nobody's figure, and the API may
    have billed the one the totals leave out.

    Raises:
        ManifestError: a token's model cannot be told from the records.
        PriceSheetError: a model the run used has no price on the sheet, or a call's
            cache writes by time to live do not add up.
    """
    by_model: dict[str, Usage] = {}
    usd_by_model: dict[str, Decimal] = {}
    reviews: dict[str, Usage] = {}
    priced: list[CallCost] = []
    account = TokenAccount.from_events(events)
    cut = account.abandoned()
    counted_cut = account.cut_in_binary_totals()
    compacted = _compaction_writes(events)
    for attribution, usage in account.by_attribution().items():
        model = _model_of(attribution, config, events)
        by_model[model] = _plus(by_model.get(model, _ZERO), usage)
        recorded = None if calls is None else calls.get(attribution)
        if recorded is not None and attribution in cut:
            recorded = recorded.model_copy(update={"cache_writes": None})
        apart = compacted.get(attribution, 0)
        call = _call_cost(attribution, model, usage, recorded, prices, compacted=apart)
        priced.append(call)
        usd_by_model[model] = usd_by_model.get(model, Decimal(0)) + call.usd
        if attribution.startswith("reviewer:"):
            subtask = _reviewed_subtask(attribution.split(":", 1)[1], events)
            reviews[subtask] = _plus(reviews.get(subtask, _ZERO), usage)
    rows = [
        CostRow(model=model, tokens=usage, usd=usd_by_model[model])
        for model, usage in sorted(by_model.items())
    ]
    usd = sum((r.usd for r in rows), Decimal(0))
    rate = prices.sheet.exchange
    reconciliation = None if calls is None else reconcile(priced, unnamed)
    lower_bound = bool(cut or counted_cut or unnamed) or (
        bool(reconciliation.unread or reconciliation.ttl_unread)
        if reconciliation is not None
        # No call's record was read, so no write's cache was.
        else any(c.tokens.cache_creation_input_tokens for c in priced)
    )
    return CostLine(
        manifest_id=manifest_id,
        run_id=config.run_id,
        started=events[0].ts,
        auth=config.auth,
        endpoint=config.endpoint,
        basis="list_price_estimate" if config.auth == "subscription" else "list_price",
        prices_date=prices.sheet.date,
        prices_sha256=prices.sha256,
        usd_to_nok=rate.usd_to_nok,
        usd_to_nok_date=rate.date,
        rows=tuple(rows),
        usd=usd,
        nok=usd * rate.usd_to_nok,
        partial=any(isinstance(e, TokensUsed) and e.partial for e in events),
        review_tokens=dict(sorted(reviews.items())),
        calls=() if calls is None else tuple(priced),
        reconciliation=reconciliation,
        lower_bound=lower_bound,
        not_in_binary_totals_billing_unknown=dict(sorted(cut.items())),
        cut_short_in_binary_totals=dict(sorted(counted_cut.items())),
        unreconciled=dict(sorted(account.unreconciled().items())),
    )


#: A line of the trend: a run's cost, or a paired-versus-generalist ratio.
TrendLine = CostLine | RatioLine


def _identity(line: TrendLine) -> tuple[str, ...]:
    """What makes two lines the same measurement, at the same sheet's prices."""
    if isinstance(line, CostLine):
        return ("cost", line.manifest_id, line.prices_date)
    ratio = line.ratio
    return ("ratio", ratio.paired.session_id, ratio.generalist.session_id, ratio.prices_date)


def _sheet(line: TrendLine) -> tuple[str, str]:
    if isinstance(line, CostLine):
        return line.prices_date, line.prices_sha256
    return line.ratio.prices_date, line.ratio.prices_sha256


def _admit(line: TrendLine, seen: list[TrendLine], known: dict[str, str], where: str) -> None:
    date, digest = _sheet(line)
    recorded = known.get(date)
    earlier = dict(_sheet(s) for s in seen).get(date)
    for wanted in (recorded, earlier):
        if wanted is not None and wanted != digest:
            msg = "a price sheet date arrives with another digest than it was recorded with"
            raise TrendError(msg, line=where, date=date, recorded=wanted)
    if any(_identity(s) == _identity(line) for s in seen):
        if isinstance(line, CostLine):
            msg = "the trend already holds this run at this sheet's prices"
            raise TrendError(msg, line=where, manifest_id=line.manifest_id)
        msg = "the trend already holds this ratio at this sheet's prices"
        raise TrendError(msg, line=where, generalist=line.ratio.generalist.session_id)


def _parse(raw: str) -> TrendLine:
    """One line, as the one model its shape names; anything else is refused."""
    if not raw.endswith("\n"):
        raise ValueError("the line has no end")
    shape = json.loads(raw)
    if isinstance(shape, dict) and shape.get("kind") == RATIO_KIND:
        return RatioLine.model_validate_json(raw)
    return CostLine.model_validate_json(raw)


def read_trend_lines(path: Path, *, known: dict[str, str] | None = None) -> tuple[TrendLine, ...]:
    """Every line of the trend file, each checked; the one reader of the format.

    A missing file is an empty trend.

    Raises:
        TrendError: a line is neither a cost line nor a ratio line its writer could have
            written, cites a sheet date with another digest than recorded, or repeats a
            run, or a ratio, at a sheet's prices.
    """
    known = KNOWN_SHEETS if known is None else known
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return ()
    lines: list[TrendLine] = []
    for number, raw in enumerate(text.splitlines(keepends=True), 1):
        try:
            line = _parse(raw)
        except (ValidationError, ValueError) as exc:
            reason = first_problem(exc) if isinstance(exc, ValidationError) else str(exc)
            msg = "the trend holds a line its writer could not have written"
            raise TrendError(msg, line=str(number), reason=reason) from None
        _admit(line, lines, known, str(number))
        lines.append(line)
    return tuple(lines)


def read_trend(path: Path, *, known: dict[str, str] | None = None) -> tuple[CostLine, ...]:
    """The trend's cost lines, every line of the file checked (:func:`read_trend_lines`).

    Raises:
        TrendError: as :func:`read_trend_lines`.
    """
    return tuple(line for line in read_trend_lines(path, known=known) if isinstance(line, CostLine))


def _append(path: Path, line: TrendLine, known: dict[str, str] | None) -> None:
    known = KNOWN_SHEETS if known is None else known
    seen = list(read_trend_lines(path, known=known))
    _admit(line, seen, known, str(len(seen) + 1))
    with Path(path).open("ab") as out:
        out.write(line.model_dump_json().encode() + b"\n")
        out.flush()
        os.fsync(out.fileno())


#: The steps a run is over at: nothing more of it runs unless a person orders more. One that
#: waits goes on, and one that owes a restart spends on it. A halted run is over only where no
#: resume and no person can lift its halt (:func:`_ended_for_good`).
OVER = frozenset({"done", "unrun", "escalated"})


def _a_person_may_resolve(state: RunState) -> bool:
    """Whether the record supports a person's resolution of the incident the run halted on.

    As ``physgate incident resolve`` and the replay hold it: one incident alone, of an account
    whose figures one line settles, of a session that saw other policy limits and nothing else,
    or of one stopped before its first hook. Asked of the record and not of the files the command
    shows a person, which may be put back.
    """
    # Imported here: the command's module opens a run's record, which no reader of a cost does.
    from physgate.orchestrator.incident import unreconciled_shown

    incident = state.incident
    if incident is None or state.open_incidents != [incident]:
        return False
    if incident.cause == "account_unreconciled":
        try:
            return unreconciled_shown(state) is not None
        except RunStateError:
            return False
    # The replay's own questions, which hold the person's line on the log as well.
    return state.limits_seen() is not None or state.start_unrecorded() is not None


def _ended_for_good(state: RunState) -> bool:
    """Whether the run is halted, and neither a resume nor a person's word ever lifts the halt.

    A plan call that failed, a full disk, or an incident no command resolves.
    """
    halted = state.halted
    if halted is None or state.halt_resumable():
        return False
    return halted.reason != "incident" or not _a_person_may_resolve(state)


def _plan_waits_for_the_limit(state: RunState) -> bool:
    """Whether the run's plan call was stopped by the account's usage limit.

    By the cause its halt's words begin with: the line may leave the limit itself out.
    """
    halted = state.halted
    return (
        halted is not None
        and halted.reason == "decomposition_failed"
        and halted.detail.split(":", 1)[0].strip() == LIMIT_CAUSE
    )


def require_over(run_dir: Path) -> None:
    """Refuse a run that may spend more, before its cost is put on a trend.

    The trend holds one line per run at a sheet's prices and names the run by its manifest,
    which is the same before and after a resume: a line written too early stays, too low, and
    the whole one is then refused as a repeat. A run whose halt nothing can lift spends no
    more, so its line is whole, unless a session it started has no end on the log.

    A plan the account's usage limit stopped is made again once the limit resets, as the command
    that made it says, in a fresh directory. Made with the same run id and inputs it has the same
    manifest, so the stopped one's line would keep the whole run's off the trend.

    Raises:
        TrendError: the run waits, has more to do, or halted where a resume or a person may
            still take it on; its plan is to be made again after the usage limit; or it ended
            for good with a session that has no end on its log.
    """
    events = read_run_events(run_dir)
    state = replay(events)
    step = state.next_step().kind
    if step in OVER:
        return
    if _plan_waits_for_the_limit(state):
        msg = (
            "the account's usage limit stopped the run's plan, which is made again when the limit "
            "resets: the trend would take this run and the one made again for one and the same, "
            "so its cost is printed without a trend to append to"
        )
        raise TrendError(msg, run_dir=str(run_dir), next_step=step)
    if step == "halted" and _ended_for_good(state):
        # A process killed as it wrote the halt leaves one, and no resume reads it any more.
        left = open_sessions(events, run_dir)
        if not left:
            return
        msg = (
            "the run ended for good, and a session it started has no end on its log, so not all "
            "it spent may be there: its cost could be too low on the trend, and is printed "
            "without one to append to"
        )
        named = ", ".join(one.session_id for one in left)
        raise TrendError(msg, run_dir=str(run_dir), sessions=named)
    msg = (
        "the run is not over, and a trend keeps one line per run: its cost so far is "
        "printed without a trend to append to"
    )
    raise TrendError(msg, run_dir=str(run_dir), next_step=step)


#: What is said of a plan the usage limit stopped: nothing resumes it.
PLAN_MADE_AGAIN = (
    "the run has not ended: the account's usage limit stopped its plan, which is made again and "
    "never resumed. When the limit has reset, make the run again in a new run directory"
)


#: What a run that has not ended stopped on: the limit, the limit in its plan's call (which is made
#: again and not resumed), a person's decision, a fault a resume goes on from, or nothing it wrote.
StoppedOn = Literal["usage_limit", "plan_usage_limit", "person", "fault", "midway"]


def _what_to_do(state: RunState, step: str) -> tuple[StoppedOn, str]:
    """What stopped a run that has not ended, and in plain words what takes it on."""
    halted = state.halted
    if step == "halted" and halted is not None:
        if halted.reason == "usage_limit":
            return "usage_limit", (
                "it paused on the account's usage limit. When the limit has reset, "
                "take it on with `physgate resume`"
            )
        if state.halt_resumable():
            return "fault", (
                f"it halted ({halted.reason}). Repair the cause, then run `physgate resume`"
            )
        return "person", (
            "it halted on an incident a person may resolve. Resolve it with "
            "`physgate incident resolve`, then run `physgate resume`"
        )
    if step == "wait":
        return "person", (
            "it waits for a person. Decide its open items (`physgate queue list` names them), "
            "then run `physgate resume`"
        )
    return "midway", (
        "it is still going, or was stopped midway. Let it end, or run `physgate resume`"
    )


def require_ended(run_dir: Path) -> None:
    """Refuse a run that has not ended, before it is compared with another.

    The one rule for the comparison of a rerun and for the variance over repeats. A run that
    paused has made some of its decisions and not the rest, so what it lacks would be read as
    a difference. Over are the steps in :data:`OVER`, a halt that nothing lifts, and the end of a
    run that owes a restart of its first sizing pass: it goes no further unless a person orders
    one, and a run with a restart is never made again by a rerun.

    Raises:
        NotEndedError: the run paused, waits, was stopped midway or is still going. It names the
            run, what it stopped on (``stopped_on``) and says what to do.
        ManifestError: the run's log is missing or damaged, or is not one a run could have left.
    """
    events = read_run_events(run_dir)
    try:
        state = replay(events)
        step = state.next_step().kind
    except OrchestratorError as exc:
        raise ManifestError(str(exc), **exc.context) from None
    if step in OVER or step == RESTART:
        return
    halted = state.halted
    limit = halted.usage_limit if halted is not None else None
    named = {
        "run_dir": str(run_dir),
        "run_id": events[0].run_id if events else "",
        "next_step": step,
    }
    if _plan_waits_for_the_limit(state) and halted is not None:
        named |= {
            "stopped_on": "plan_usage_limit",
            "resume_after": resume_after(halted.ts, limit),
        }
        raise NotEndedError(PLAN_MADE_AGAIN, **named)
    if step == "halted" and _ended_for_good(state):
        return
    if halted is not None and halted.reason == "usage_limit":
        named["resume_after"] = resume_after(halted.ts, limit)
    stopped_on, what_to_do = _what_to_do(state, step)
    msg = f"the run has not ended, so it is not compared with another: {what_to_do}"
    raise NotEndedError(msg, **named, stopped_on=stopped_on)


def append_cost_line(path: Path, line: CostLine, *, known: dict[str, str] | None = None) -> None:
    """Append ``line`` to the trend at ``path``, after checking the whole file and it.

    Raises:
        TrendError: the file or the line would break a rule ``read_trend_lines`` holds.
    """
    _append(path, line, known)


def append_ratio_line(path: Path, line: RatioLine, *, known: dict[str, str] | None = None) -> None:
    """Append a ratio ``line`` to the trend at ``path``, after checking the whole file and it.

    Raises:
        TrendError: the file or the line would break a rule ``read_trend_lines`` holds.
    """
    _append(path, line, known)
