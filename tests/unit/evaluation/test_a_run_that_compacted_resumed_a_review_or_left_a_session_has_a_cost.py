"""A run is priced whatever its sessions went through, and says where the figure is a lower bound.

A session that compacted has a call on its account that its result's split of cache writes leaves
out; a review resumed to repair its verdict wrote a stream for each resume; a session a killed
orchestrator left has no end line to name its role. Each used to refuse the whole run's cost.
A plan call that left no line used to be missing from a figure that did not say so. A split that
nothing on the record explains is refused as before.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from observe_rig import fake_run, target_repo
from test_a_cost_line_prices_each_call_s_cache_writes_at_the_rate_it_paid import (
    NEW,
    _priced_run,
    result_event,
    write_stream,
)

from physgate.evaluation.observe.calls import (
    REPAIR_STREAM_NAME,
    CacheWrites,
    RecordedCall,
    run_calls,
    stream_seals,
    unnamed_plan_calls,
)
from physgate.evaluation.observe.cost import (
    CostLine,
    DatedSheet,
    explained_differences,
    load_price_sheet,
    price_events,
    price_run,
)
from physgate.evaluation.observe.exceptions import ManifestError, PriceSheetError
from physgate.evaluation.observe.manifest import read_manifest, read_run_events
from physgate.evaluation.per_role.trials import cost_of_line, raw_cost
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.dispatch import captured_from, review_streams, session_lines
from physgate.orchestrator.events import (
    Event,
    LeftoverRead,
    SessionSpawned,
    StageEntered,
    TokensUsed,
    planned_subtasks,
)
from physgate.orchestrator.protocols import MessageUsage, Usage
from physgate.orchestrator.trajectory import seal

SONNET, OPUS = "claude-sonnet-5", "claude-opus-5-5"
MTOK = Decimal(1_000_000)


@pytest.fixture
def new() -> DatedSheet:
    return load_price_sheet(NEW)


@contextmanager
def _a_price_expected() -> Iterator[None]:
    """A cost refused under it fails the row on that, with the refusal's own words."""
    try:
        yield
    except (PriceSheetError, ManifestError) as refused:
        raise AssertionError(f"the run has a cost, and it was refused: {refused}") from refused


def _usage(writes: int, *, inputs: int = 0, output: int = 0) -> Usage:
    return Usage(
        input_tokens=inputs,
        output_tokens=output,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=writes,
    )


def _with(events: Sequence[Event], *lines: tuple[type, dict[str, Any]]) -> list[Event]:
    """``events`` with ``lines`` after them, as the run's log would hold them."""
    last = events[-1]
    shared = {"ts": last.ts, "run_id": last.run_id, "gate_mode": last.gate_mode}
    made = [kind(seq=last.seq + n, **shared, **fields) for n, (kind, fields) in enumerate(lines, 1)]
    return [*events, *made]


def _spent(who: str, usage: Usage, message_id: str, **fields: Any) -> tuple[type, dict[str, Any]]:  # noqa: ANN401
    return TokensUsed, {
        "attribution": who,
        "message_id": message_id,
        "usage": usage,
        **fields,
    }


def _a_session(events: list[Event]) -> tuple[str, Usage]:
    account = TokenAccount.from_events(events).by_attribution()
    who = next(a for a in sorted(account) if a.startswith("session:"))
    return who, account[who]


def _priced(
    run: Path, events: list[Event], new: DatedSheet, calls: dict[str, RecordedCall]
) -> CostLine:
    manifest = read_manifest(run)
    return price_events(manifest.config, manifest.manifest_id, events, new, calls=calls)


# --- a compaction ---------------------------------------------------------------------------------


def test_a_compaction_s_cache_writes_are_priced_apart_and_the_line_is_a_lower_bound(
    tmp_path: Path, new: DatedSheet
) -> None:
    run, reviews = _priced_run(tmp_path)
    events = read_run_events(run)
    who, messages = _a_session(events)
    whole = price_run(run, new, review_roots=(reviews,))
    assert whole.lower_bound is False
    grown = _with(events, _spent(who, _usage(400), "compaction-1", compaction=True))
    account = TokenAccount.from_events(grown).by_attribution()
    calls = run_calls(run, account, (reviews,), seals=stream_seals(grown))
    # The binary's figure counts the compaction, whose writes went to the one-hour cache.
    rates = new.sheet.usd_per_mtok[SONNET]
    assert rates.cache_write_1h is not None
    was = calls[who]
    assert was.binary_usd is not None
    paid = was.binary_usd + 400 * rates.cache_write_1h / MTOK
    calls[who] = was.model_copy(update={"binary_usd": paid})
    with _a_price_expected():
        line = _priced(run, grown, new, calls)
    assert line.usd - whole.usd == 400 * rates.cache_write / MTOK
    assert line.lower_bound is True and line.reconciliation is not None
    assert line.reconciliation.ttl_unread == (who,) and line.reconciliation.unread == ()
    # Low by the two rates' difference on those writes, no more: named, and as explained.
    assert line.reconciliation.differs == (who,)
    assert explained_differences(line, new) == (who,)
    (call,) = [c for c in line.calls if c.attribution == who]
    assert call.cache_writes is not None
    assert call.cache_writes.total() == messages.cache_creation_input_tokens
    # A cent more than those writes could have cost is explained by nothing.
    calls[who] = was.model_copy(update={"binary_usd": paid + Decimal("0.01")})
    assert explained_differences(_priced(run, grown, new, calls), new) == ()


def test_a_split_that_counts_the_compaction_s_writes_is_read_whole(
    tmp_path: Path, new: DatedSheet
) -> None:
    run, reviews = _priced_run(tmp_path)
    events = read_run_events(run)
    who, messages = _a_session(events)
    grown = _with(events, _spent(who, _usage(400), "compaction-1", compaction=True))
    account = TokenAccount.from_events(grown).by_attribution()
    calls = run_calls(run, account, (reviews,), seals=stream_seals(grown))
    every = CacheWrites(five_minute=0, one_hour=messages.cache_creation_input_tokens + 400)
    calls[who] = calls[who].model_copy(update={"cache_writes": every})
    with _a_price_expected():
        line = _priced(run, grown, new, calls)
    assert line.reconciliation is not None and line.reconciliation.ttl_unread == ()
    assert line.lower_bound is False


@pytest.mark.parametrize("off", [-1, 1])
def test_a_split_no_compaction_explains_is_refused(
    tmp_path: Path, new: DatedSheet, off: int
) -> None:
    run, reviews = _priced_run(tmp_path)
    events = read_run_events(run)
    who, messages = _a_session(events)
    grown = _with(events, _spent(who, _usage(400), "compaction-1", compaction=True))
    account = TokenAccount.from_events(grown).by_attribution()
    calls = run_calls(run, account, (reviews,), seals=stream_seals(grown))
    wrong = CacheWrites(five_minute=0, one_hour=messages.cache_creation_input_tokens + off)
    calls[who] = calls[who].model_copy(update={"cache_writes": wrong})
    with pytest.raises(PriceSheetError, match="add up"):
        _priced(run, grown, new, calls)


def _compacted_stream(session_id: str) -> str:
    """A session of two messages, 5,000 cache writes, whose compaction wrote 400 more."""

    def message(name: str, writes: int) -> list[dict[str, Any]]:
        usage = _usage(writes, inputs=10, output=7).model_dump()
        start = {"type": "message_start", "message": {"id": name, "usage": usage}}
        delta = {"type": "message_delta", "usage": {"output_tokens": 7}}
        return [
            {"type": "stream_event", "event": start},
            {"type": "assistant", "message": {"id": name, "model": SONNET, "usage": usage}},
            {"type": "stream_event", "event": delta},
        ]

    boundary = {
        "type": "system",
        "subtype": "compact_boundary",
        "compact_metadata": {"trigger": "auto", "pre_tokens": 167_000},
    }
    totals = {
        "inputTokens": 25,
        "outputTokens": 20,
        "cacheReadInputTokens": 0,
        "cacheCreationInputTokens": 5400,
    }
    result = {
        **result_event(session_id, _usage(5000, inputs=20, output=14), one_hour=5000),
        "subtype": "success",
        "is_error": False,
        "modelUsage": {SONNET: totals},
    }
    lines = [*message("m1", 3000), boundary, *message("m2", 2000), result]
    return "".join(json.dumps(one) + "\n" for one in lines)


def test_the_two_arms_price_one_compacted_session_alike(tmp_path: Path, new: DatedSheet) -> None:
    run = fake_run(tmp_path, "run-a", target_repo(tmp_path))
    events = read_run_events(run)
    config = read_manifest(run).config
    sid = "compacted-1"
    text = _compacted_stream(sid)
    stream = run / "sessions" / sid / "stdout.jsonl"
    stream.parent.mkdir(parents=True)
    stream.write_text(text)
    # The harness arm's account of the session, line for line as its end writes it.
    who = f"session:{sid}"
    lines: tuple[MessageUsage, ...] = session_lines(captured_from(text.encode()))
    assert [m.compaction for m in lines] == [False, False, True]
    own = [_spent(who, m.usage, m.message_id, compaction=m.compaction) for m in lines]
    alone = [e for e in events if not isinstance(e, TokensUsed)]
    grown = _with(alone, *own)
    calls = run_calls(run, [who], seals={})
    with _a_price_expected():
        line = price_events(config, "0" * 64, grown, new, calls=calls)
    harness = cost_of_line(line)
    raw = raw_cost(stream, sid, SONNET, new, subscription=config.auth == "subscription")
    assert harness == raw
    assert harness.lower_bound is True
    assert line.calls[0].model == SONNET


# --- a review resumed to repair its verdict -------------------------------------------------------


def _resumed_review(
    tmp_path: Path, new: DatedSheet, splits: list[int | None], account: int, *, ended: bool = True
) -> tuple[CostLine, str]:
    """A run whose first review wrote ``account`` cache tokens over one stream for each split.

    The last stream's figure is the whole call's, and each earlier one's is its share. With
    ``ended`` false the last resume was killed before its result.
    """
    run, reviews = _priced_run(tmp_path)
    events = read_run_events(run)
    spent = TokenAccount.from_events(events).by_attribution()
    who = next(a for a in sorted(spent) if a.startswith("reviewer:"))
    sid = who.split(":", 1)[1]
    grown = _with(events, _spent(who, _usage(account), "m-repair"))
    whole = TokenAccount.from_events(grown).by_attribution()[who]
    rates = new.sheet.usd_per_mtok[OPUS]
    figure = rates.usd(whole, CacheWrites(five_minute=0, one_hour=account))
    for n, split in enumerate(splits):
        last = n == len(splits) - 1
        name = "stdout.jsonl" if n == 0 else REPAIR_STREAM_NAME.format(n=n)
        usd = float(figure if last else figure / 2)
        result = result_event(sid, _usage(split or 0), one_hour=split, total_cost_usd=usd)
        write_stream(reviews / sid / "session" / name, *([] if last and not ended else [result]))
    calls = run_calls(run, spent, (reviews,), seals=stream_seals(events))
    return _priced(run, grown, new, calls), who


@pytest.mark.parametrize(
    "splits",
    [[1000, 1200], [1000, 200], [1000, 100, 100], [1000, 1100, 1200], [1200, 0], [0, 1200]],
    ids=["whole session", "each its own", "two, own", "two, whole", "no writes", "all in the last"],
)
def test_a_repaired_review_is_priced_over_every_stream_it_wrote(
    tmp_path: Path, new: DatedSheet, splits: list[int]
) -> None:
    with _a_price_expected():
        line, who = _resumed_review(tmp_path, new, list(splits), 1200)
    (call,) = [c for c in line.calls if c.attribution == who]
    assert call.cache_writes == CacheWrites(five_minute=0, one_hour=1200)
    assert call.agrees is True, "the figure read is not the whole call's"
    assert line.lower_bound is False


def test_a_repaired_review_whose_streams_add_up_no_way_is_refused(
    tmp_path: Path, new: DatedSheet
) -> None:
    with pytest.raises(PriceSheetError, match="add up"):
        _resumed_review(tmp_path, new, [1000, 150], 1200)


def test_a_review_whose_repair_has_no_result_is_unread(tmp_path: Path, new: DatedSheet) -> None:
    line, who = _resumed_review(tmp_path, new, [1000, 200], 1200, ended=False)
    assert line.reconciliation is not None and line.lower_bound is True
    assert line.reconciliation.unread == (who,) == line.reconciliation.ttl_unread


def test_a_repair_s_stream_is_named_as_the_reviewer_names_it() -> None:
    repairs = tuple(REPAIR_STREAM_NAME.format(n=n) for n in (1, 2))
    assert review_streams(3) == ("stdout.jsonl", *repairs)


# --- a left-over session --------------------------------------------------------------------------


@pytest.mark.parametrize("stage", ["spawn", "review", None])
@pytest.mark.parametrize("kind", ["session", "reviewer"])
def test_a_left_over_session_is_priced_at_the_model_of_the_role_it_was_spawned_for(
    tmp_path: Path, new: DatedSheet, kind: str, stage: str | None
) -> None:
    run = fake_run(tmp_path, "run-a", target_repo(tmp_path))
    events = read_run_events(run)
    manifest = read_manifest(run)
    planned = next(e for e in events if isinstance(e, StageEntered))
    # Two models of each kind: the left session's role has one of its own, every other the other.
    role_of = {e.subtask_id: e.assigned_role for e in planned_subtasks(events)}
    role = role_of[planned.subtask_id]
    was = manifest.config.models
    own, other = (OPUS, SONNET) if kind == "session" else (SONNET, OPUS)
    field = "roles" if kind == "session" else "reviewers"
    mixed = {**getattr(was, field), role: own, "another": other}
    models = was.model_copy(update={field: mixed})
    config = manifest.config.model_copy(update={"models": models})
    who = f"{kind}:left-1"
    entered = (
        StageEntered,
        {"subtask_id": planned.subtask_id, "attempt": planned.attempt, "stage": stage},
    )
    left = _with(
        events,
        *([entered] if stage is not None else []),
        (SessionSpawned, {"session_id": "left-1", "pid": 7, "started": "then"}),
        (
            LeftoverRead,
            {
                "session_id": "left-1",
                "stopped": True,
                "complete": False,
                "trajectory_seal": seal(b""),
            },
        ),
        _spent(who, _usage(0, output=1000), "m-left", partial=True),
    )
    if stage != ("spawn" if kind == "session" else "review"):
        with pytest.raises(ManifestError, match="does not say which role"):
            price_events(config, manifest.manifest_id, left, new, calls={})
        return
    with _a_price_expected():
        line = price_events(config, manifest.manifest_id, left, new, calls={})
    (call,) = [c for c in line.calls if c.attribution == who]
    assert call.model == own
    assert call.usd == 1000 * new.sheet.usd_per_mtok[own].output / MTOK


# --- a plan call on no line -----------------------------------------------------------------------


@pytest.mark.parametrize("where", ["restart-s2-1", "round-2", "retry", "round-2/retry"])
@pytest.mark.parametrize("streamed", [True, False])
def test_a_plan_call_on_no_line_makes_the_cost_a_lower_bound_and_is_named(
    tmp_path: Path, new: DatedSheet, where: str, streamed: bool
) -> None:
    run, reviews = _priced_run(tmp_path)
    assert price_run(run, new, review_roots=(reviews,)).lower_bound is False
    place = run / "decomposition" / where
    if streamed:
        write_stream(place / "stdout.jsonl", result_event("lost", _usage(5), one_hour=5))
    else:
        place.mkdir(parents=True)
        (place / "settings.json").write_text("{}")
    line = price_run(run, new, review_roots=(reviews,))
    assert line.lower_bound is True and line.reconciliation is not None
    assert line.reconciliation.unread == (f"decomposition/{where}",)
    # Read back as its writer wrote it.
    assert CostLine.model_validate_json(line.model_dump_json()) == line


def test_a_plan_call_on_no_line_marks_a_price_read_without_the_streams_too(
    tmp_path: Path, new: DatedSheet
) -> None:
    run = fake_run(tmp_path, "run-a", target_repo(tmp_path))
    manifest, events = read_manifest(run), read_run_events(run)
    who, _ = _a_session(events)
    # No cache write on any line, so nothing else makes the price a lower bound.
    bare = [e for e in events if not isinstance(e, TokensUsed)]
    spent = _with(bare, _spent(who, _usage(0, output=5), "m-1"))
    for unnamed in ((), ("decomposition/round-2",)):
        line = price_events(manifest.config, manifest.manifest_id, spent, new, unnamed=unnamed)
        assert line.lower_bound is bool(unnamed)


def test_a_directory_no_call_was_started_in_or_a_link_or_a_counted_call_is_not_one(
    tmp_path: Path,
) -> None:
    run, _ = _priced_run(tmp_path)
    events = read_run_events(run)
    top = run / "decomposition"
    (top / "round-1").mkdir(parents=True)
    (top / "round-1" / "plan.json").write_text("{}")
    outside = write_stream(tmp_path / "outside" / "stdout.jsonl", {"type": "result"})
    (top / "restart-planted-1").symlink_to(outside.parent)
    write_stream(top / "round-3" / "stdout.jsonl", result_event("counted", _usage(1)))
    assert unnamed_plan_calls(run, events, ["decomposition:counted"]) == ()
    assert unnamed_plan_calls(run, events, []) == ("decomposition/round-3",)


def test_a_plan_call_s_stream_is_opened_only_as_the_reader_may_open_it(tmp_path: Path) -> None:
    """A reader that may open only some paths is asked before the stream is read."""
    run, _ = _priced_run(tmp_path)
    place = run / "decomposition" / "round-3"
    stream = write_stream(place / "stdout.jsonl", result_event("lost", _usage(1)))
    asked: list[Path] = []

    def refusing(path: Path) -> Path:
        asked.append(path)
        raise PermissionError(path)

    with pytest.raises(PermissionError):
        unnamed_plan_calls(run, read_run_events(run), [], refusing)
    assert asked == [stream]
