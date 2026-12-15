"""The raw arm counts a compaction's own call once, as the harness arm counts a role session's.

The two arms' tokens are compared, so neither may leave out what the other counts. The call that
writes a compaction's summary is in the binary's totals and is no message of the stream: where
the raw session's stream shows a boundary, its record counts that call once, the same figure the
harness's account of a role session holds; with none, the count is what it always was.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from test_the_raw_arm_s_credential_is_handled_as_a_role_session_s import TASK, _script, _setup

from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms import raw
from physgate.evaluation.per_role.trials import raw_cost
from physgate.orchestrator.accounting import settle
from physgate.orchestrator.dispatch import captured_from, session_lines

MODEL = "claude-opus-5-5"
#: The real run's figures: 392 input tokens in the messages, 2,501 in the binary's totals.
TOTALS_INPUT = 2_501
TOTALS_OUTPUT = 14
BOUNDARY = {
    "type": "system",
    "subtype": "compact_boundary",
    "compact_metadata": {"trigger": "auto", "pre_tokens": 167_000},
}


def _message(message_id: str, input_tokens: int) -> list[dict[str, Any]]:
    usage = {"input_tokens": input_tokens, "output_tokens": 7}
    return [
        {
            "type": "stream_event",
            "event": {"type": "message_start", "message": {"id": message_id, "usage": usage}},
        },
        {"type": "assistant", "message": {"id": message_id, "model": MODEL, "usage": usage}},
        {"type": "stream_event", "event": {"type": "message_delta", "usage": usage}},
    ]


def _stream(*, boundaries: int, totals_input: int = TOTALS_INPUT) -> str:
    events = [
        *_message("msg_before", 200),
        *([BOUNDARY] * boundaries),
        *_message("msg_after", 192),
        {
            "type": "result",
            "session_id": "s-1",
            "subtype": "success",
            "is_error": False,
            "usage": {},
            "modelUsage": {
                MODEL: {"inputTokens": totals_input, "outputTokens": TOTALS_OUTPUT},
            },
        },
    ]
    return "".join(json.dumps(e) + "\n" for e in events)


def _spent(stream: str) -> tuple[int, int]:
    captured = captured_from(stream.encode())
    return raw.spent(captured.result, captured.usage, compactions=captured.compactions)


def test_a_raw_session_with_one_boundary_counts_the_compaction_call_once() -> None:
    tokens, cut_off = _spent(_stream(boundaries=1))
    assert (tokens, cut_off) == (TOTALS_INPUT + TOTALS_OUTPUT, 0)


def test_the_raw_arm_s_count_is_the_harness_arm_s_for_the_same_stream() -> None:
    stream = _stream(boundaries=1)
    harness = sum(m.usage.total() for m in session_lines(captured_from(stream.encode())))
    assert _spent(stream)[0] == harness


def test_a_raw_session_with_no_boundary_is_counted_as_before() -> None:
    # The same difference with no boundary: the raw arm never refused it, and still does not.
    captured = captured_from(_stream(boundaries=0).encode())
    before = sum(m.usage.total() for m in settle(captured.result, captured.usage))
    assert _spent(_stream(boundaries=0)) == (before, 0) == (392 + 14, 0)


def test_a_boundary_whose_totals_no_compaction_explains_counts_the_messages_alone() -> None:
    # Totals below the messages are no compaction's call: the harness's account refuses them,
    # and the raw arm keeps its figure as it always was and says why.
    stream = _stream(boundaries=1, totals_input=100)
    assert _spent(stream) == (392 + 14, 0)
    captured = captured_from(stream.encode())
    line, refused = raw.compaction_of(
        captured.result, captured.usage, compactions=captured.compactions
    )
    assert line is None and refused is not None and "less than" in refused


def test_a_raw_session_s_record_counts_its_compaction_call_once(tmp_path: Path) -> None:
    stream = tmp_path / "stream.jsonl"
    stream.write_text(_stream(boundaries=1))
    binary = _script(tmp_path / "claude", f"cat '{stream}'\n")
    record = raw.run_raw(TASK, _setup(tmp_path, binary), tmp_path / "w", cap=10**9)
    assert record["tokens"] == TOTALS_INPUT + TOTALS_OUTPUT
    assert record["tokens_not_in_binary_totals"] == 0
    assert "compaction_refused" not in record


def test_a_trial_whose_compaction_the_totals_do_not_bear_out_is_recorded_and_flagged(
    tmp_path: Path,
) -> None:
    stream = tmp_path / "stream.jsonl"
    stream.write_text(_stream(boundaries=1, totals_input=100))
    binary = _script(tmp_path / "claude", f"cat '{stream}'\n")
    record = raw.run_raw(TASK, _setup(tmp_path, binary), tmp_path / "w", cap=10**9)
    assert record["tokens"] == 392 + 14
    assert "less than the per-message account" in record["compaction_refused"]
    kept = json.loads((tmp_path / "w" / "raw.json").read_text())
    assert kept["compaction_refused"] == record["compaction_refused"]


def test_the_cap_watch_the_record_and_the_cost_count_a_compacted_session_alike(
    tmp_path: Path,
) -> None:
    path = tmp_path / "stdout.jsonl"
    path.write_text(_stream(boundaries=1))
    every = TOTALS_INPUT + TOTALS_OUTPUT
    assert raw.stream_total(path) == every
    assert _spent(path.read_text())[0] == every
    cost = raw_cost(path, "s-1", MODEL, load_price_sheet("2026-10-16"), subscription=True)
    assert cost.tokens == every
    # 2,501 input at $4 and 14 output at $20, per million: the compaction's call priced too.
    assert cost.usd == Decimal(TOTALS_INPUT * 4 + TOTALS_OUTPUT * 20) / 1_000_000
    assert cost.lower_bound is False


def test_with_no_boundary_the_cap_watch_and_the_cost_count_the_messages_as_before(
    tmp_path: Path,
) -> None:
    path = tmp_path / "stdout.jsonl"
    path.write_text(_stream(boundaries=0))
    assert raw.stream_total(path) == 392 + 14
    cost = raw_cost(path, "s-1", MODEL, load_price_sheet("2026-10-16"), subscription=True)
    assert cost.tokens == 392 + 14
