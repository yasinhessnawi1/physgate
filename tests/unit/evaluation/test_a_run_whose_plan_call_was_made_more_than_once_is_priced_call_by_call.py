"""A run whose plan call was made more than once is priced, each call from its own stream.

The first call of a round whose output its schema refused is made once more, in a directory of
its own, and a plan that is made again in a later round runs in that round's directory. The
account names each call by its session and never says where it ran. The price used to look for a
second call where only the first one writes, found the first one's result, and refused the run.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_a_cost_line_prices_each_call_s_cache_writes_at_the_rate_it_paid import (
    NEW,
    _priced_run,
    result_event,
    write_stream,
)

from physgate.evaluation.observe.calls import run_calls, stream_seals, unnamed_plan_calls
from physgate.evaluation.observe.cost import load_price_sheet, price_events
from physgate.evaluation.observe.exceptions import ManifestError
from physgate.evaluation.observe.manifest import read_manifest, read_run_events
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.events import Decomposed, Event, TokensUsed
from physgate.orchestrator.protocols import Usage

SPENT = Usage(
    input_tokens=10, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=50
)
NOTHING = Usage(
    input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0
)
LATER = ["retry", "round-2", "round-2/retry", "round-10"]


def _stream(run: Path, where: str, session: str, cost: float, usage: Usage = SPENT) -> Path:
    event = result_event(
        session, usage, one_hour=usage.cache_creation_input_tokens, total_cost_usd=cost
    )
    return write_stream(run / "decomposition" / where / "stdout.jsonl", event)


def _started_only(run: Path, where: str, session: str) -> Path:
    """A call's stream as a killed call leaves it: the binary's first line, and no result."""
    place = run / "decomposition" / where / "stdout.jsonl"
    place.parent.mkdir(parents=True, exist_ok=True)
    first = {"type": "system", "subtype": "init", "session_id": session}
    place.write_text(json.dumps(first) + "\n")
    return place


def _figures(run: Path, sessions: Sequence[str]) -> dict[str, Decimal | None]:
    """The binary's figure read for each session's call; a refusal fails the row on its words."""
    who = [f"decomposition:{s}" for s in sessions]
    try:
        found = run_calls(run, who, seals={})
    except ManifestError as refused:
        raise AssertionError(f"each call has its own stream, and one was refused: {refused}") from (
            refused
        )
    return {name.split(":", 1)[1]: call.binary_usd for name, call in found.items()}


@pytest.mark.parametrize("where", LATER)
def test_each_plan_call_is_read_from_the_stream_that_is_its_own(tmp_path: Path, where: str) -> None:
    _stream(tmp_path, ".", "first", 0.25)
    _stream(tmp_path, where, "second", 0.5)
    assert _figures(tmp_path, ["first", "second"]) == {
        "first": Decimal("0.25"),
        "second": Decimal("0.5"),
    }


@pytest.mark.parametrize("where", LATER)
def test_a_later_plan_call_with_no_result_is_unread_and_never_another_s(
    tmp_path: Path, where: str
) -> None:
    _stream(tmp_path, ".", "first", 0.25)
    _started_only(tmp_path, where, "second")
    assert _figures(tmp_path, ["first", "second"]) == {"first": Decimal("0.25")}


def test_a_plan_call_whose_stream_is_nowhere_is_refused_as_before(tmp_path: Path) -> None:
    _stream(tmp_path, ".", "first", 0.25)
    _stream(tmp_path, "retry", "second", 0.5)
    with pytest.raises(ManifestError, match="another session's result"):
        run_calls(tmp_path, ["decomposition:third"], seals={})


def test_two_streams_that_say_they_are_one_plan_call_s_are_refused(tmp_path: Path) -> None:
    _stream(tmp_path, ".", "first", 0.25)
    _stream(tmp_path, "retry", "first", 0.01)
    with pytest.raises(ManifestError, match="two streams"):
        run_calls(tmp_path, ["decomposition:first"], seals={})


@pytest.mark.parametrize("link", ["retry", "round-2", "round-2/retry", "retry/stdout.jsonl"])
def test_a_later_plan_call_s_stream_is_never_read_through_a_link(tmp_path: Path, link: str) -> None:
    outside = _stream(tmp_path / "outside", ".", "planted", 0.01)
    place = tmp_path / "decomposition" / link
    place.parent.mkdir(parents=True)
    place.symlink_to(outside if link.endswith(".jsonl") else outside.parent)
    assert _figures(tmp_path, ["planted"]) == {}


@pytest.mark.parametrize("where", LATER)
def test_no_later_plan_call_is_read_where_the_plan_s_own_directory_is_a_link(
    tmp_path: Path, where: str
) -> None:
    _stream(tmp_path / "outside", where, "planted", 0.01)
    (tmp_path / "decomposition").symlink_to(tmp_path / "outside" / "decomposition")
    assert _figures(tmp_path, ["planted"]) == {}


def _planned_twice(events: Sequence[Event]) -> list[Event]:
    """The run's log with what two plan calls spent, after the lines it has."""
    last = events[-1]
    shared: dict[str, Any] = {"ts": last.ts, "run_id": last.run_id, "gate_mode": last.gate_mode}
    spent = [
        TokensUsed(
            seq=last.seq + n,
            **shared,
            attribution=f"decomposition:{who}",
            message_id=f"plan-{n}",
            usage=SPENT,
        )
        for n, who in enumerate(("first", "second"), 1)
    ]
    return [*events, *spent]


def test_a_run_whose_plan_call_was_made_again_has_a_whole_cost(tmp_path: Path) -> None:
    run, reviews = _priced_run(tmp_path)
    sheet = load_price_sheet(NEW)
    manifest = read_manifest(run)
    model = manifest.config.models.decomposition
    # 10 input, 100 output and 50 one-hour writes, by hand from the sheet's rates.
    rate = sheet.sheet.usd_per_mtok[model]
    assert rate.cache_write_1h is not None
    usd = (10 * rate.input + 100 * rate.output + 50 * rate.cache_write_1h) / Decimal(1_000_000)
    _stream(run, ".", "first", float(usd))
    _stream(run, "retry", "second", float(usd))
    events = _planned_twice(read_run_events(run))
    account = TokenAccount.from_events(events).by_attribution()
    try:
        calls = run_calls(run, account, (reviews,), seals=stream_seals(events))
    except ManifestError as refused:
        raise AssertionError(f"the run has a cost, and it was refused: {refused}") from refused
    line = price_events(
        manifest.config,
        manifest.manifest_id,
        events,
        sheet,
        calls=calls,
        unnamed=unnamed_plan_calls(run, events, account),
    )
    plans = {c.attribution: c for c in line.calls if c.attribution.startswith("decomposition:")}
    assert {plans[f"decomposition:{s}"].usd for s in ("first", "second")} == {usd}
    assert all(plans[f"decomposition:{s}"].agrees for s in ("first", "second"))
    assert line.lower_bound is False


# --- the first call's own place, searched for spend no line names ---------------------------------


def _never_planned(run: Path) -> list[Event]:
    """The run's log without the line that says its first plan call wrote a stream."""
    return [e for e in read_run_events(run) if not isinstance(e, Decomposed)]


@pytest.mark.parametrize("left", ["a result", "no result", "settings alone"])
def test_a_first_plan_call_on_no_line_is_named(tmp_path: Path, left: str) -> None:
    run, _ = _priced_run(tmp_path)
    top = run / "decomposition"
    if left == "a result":
        _stream(run, ".", "lost", 0.5)
    elif left == "no result":
        _started_only(run, ".", "lost")
    else:
        top.mkdir(parents=True, exist_ok=True)
        (top / "stdout.jsonl").unlink(missing_ok=True)
        (top / "settings.json").write_text("{}")
    assert unnamed_plan_calls(run, _never_planned(run), []) == ("decomposition",)
    # Where the log says the call wrote it, it is not one.
    assert unnamed_plan_calls(run, read_run_events(run), []) == ()


@pytest.mark.parametrize("where", [".", "retry", "round-2"])
@pytest.mark.parametrize("ended", [True, False])
def test_a_plan_call_the_account_holds_is_not_one_with_or_without_its_result(
    tmp_path: Path, where: str, ended: bool
) -> None:
    run, _ = _priced_run(tmp_path)
    (run / "decomposition" / "stdout.jsonl").unlink(missing_ok=True)
    if ended:
        _stream(run, where, "counted", 0.5)
    else:
        _started_only(run, where, "counted")
    events = _never_planned(run)
    assert unnamed_plan_calls(run, events, ["decomposition:counted"]) == ()
    assert len(unnamed_plan_calls(run, events, ["decomposition:other"])) == 1


@pytest.mark.parametrize(
    ("usage", "cost", "named"),
    [(NOTHING, 0, False), (NOTHING, 0.1, True), (SPENT, 0, True), (SPENT, 0.1, True)],
)
def test_a_plan_call_whose_result_says_it_spent_nothing_hides_no_spend(
    tmp_path: Path, usage: Usage, cost: float, named: bool
) -> None:
    run, _ = _priced_run(tmp_path)
    _stream(run, ".", "refused", cost, usage)
    assert bool(unnamed_plan_calls(run, _never_planned(run), [])) is named
