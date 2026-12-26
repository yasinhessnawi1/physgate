"""The plan call and a re-plan count a compaction's own call once, through their own entry points.

Each reads its binary's stream as a role session's end does: where the stream shows a
``compact_boundary``, the binary's totals less the messages are the compaction's call, recorded as
one line marked as one; with none, any difference refuses. Only the boundaries the runtime wrote
count, those up to the stream's first result: one after it never passes a real difference off as
a compaction. The binary is stood in for as the plan call's and the re-plan's own tests stand it
in: only its stream and its result are scripted.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from orch_helpers import make_config
from test_a_person_s_restart_may_re_plan_its_module_once import (
    MODEL,
    Endpoint,
    _made,
    _rejected,
    _store,
    stream,
)

import physgate.orchestrator.decompose as decompose
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.events import TokensUsed, read_events
from physgate.orchestrator.exceptions import AccountingError
from physgate.orchestrator.record import DecompositionCall, RunRecord

#: The re-plan's endpoint takes its stream from here.
STREAM = "test_a_person_s_restart_may_re_plan_its_module_once.stream"
#: The real run's difference: the compaction's call, input only.
COMPACTION_INPUT = 2_109
BOUNDARY = json.dumps(
    {
        "type": "system",
        "subtype": "compact_boundary",
        "compact_metadata": {"trigger": "auto", "pre_tokens": 167_000},
    }
)


def _plan_stream(*, after_result: bool = False) -> str:
    """One message, a boundary (before the result, or after it), and totals over both calls."""
    usage = {"input_tokens": 392, "output_tokens": 7}
    message = [
        {
            "type": "stream_event",
            "event": {"type": "message_start", "message": {"id": "msg_plan", "usage": usage}},
        },
        {"type": "assistant", "message": {"id": "msg_plan", "model": MODEL, "usage": usage}},
        {"type": "stream_event", "event": {"type": "message_delta", "usage": usage}},
    ]
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "modelUsage": {MODEL: {"inputTokens": 392 + COMPACTION_INPUT, "outputTokens": 7}},
    }
    lines = [json.dumps(e) for e in message]
    lines = [*lines, json.dumps(result), BOUNDARY] if after_result else [*lines, BOUNDARY]
    if not after_result:
        lines.append(json.dumps(result))
    return "".join(line + "\n" for line in lines)


def _called(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stdout: str) -> decompose.Outcome:
    def ran(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:  # noqa: ANN401
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(decompose, "claude_binary", lambda: "/nonexistent/claude")
    monkeypatch.setattr(decompose, "binary_version", lambda binary=None: "2.1.272")
    monkeypatch.setattr(decompose, "run_call", ran)
    # No binary ran, so no debug log or managed tier says anything; only the stream is read.
    monkeypatch.setattr(decompose, "traffic_refusal", lambda *a, **k: None)
    monkeypatch.setattr(decompose, "drift", lambda *a, **k: None)
    return decompose.call(
        "Build a robot.\n",
        config=make_config(),
        workdir=tmp_path / "decomposition",
        base_url=None,
        credential=Credential(mode="api_key", secret="sk-ant-test-dummy-not-a-credential"),
    )


def _envelope() -> Any:  # noqa: ANN401 - an envelope as the log fills one in
    return {"seq": 1, "ts": "2026-12-15T00:00:00.000000Z", "run_id": "run-1", "gate_mode": "on"}


def test_the_plan_call_that_compacted_records_one_marked_compaction_line_counted_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outcome = _called(tmp_path, monkeypatch, _plan_stream())
    call = DecompositionCall(session_id="dec-1", usage=outcome.usage)
    lines = [e for e in RunRecord._spent(call, _envelope, ()) if isinstance(e, TokensUsed)]
    marked = [(e.attribution, e.message_id, e.usage.input_tokens) for e in lines if e.compaction]
    assert marked == [("decomposition:dec-1", "compaction-1", COMPACTION_INPUT)]
    spent = TokenAccount.from_events(lines).by_attribution()["decomposition:dec-1"]
    assert (spent.input_tokens, spent.output_tokens) == (392 + COMPACTION_INPUT, 7)


def test_a_boundary_after_the_plan_call_s_result_is_not_counted_and_the_account_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stdout = _plan_stream(after_result=True)
    assert decompose.compact_boundaries(stdout) == 0
    with pytest.raises(AccountingError) as refused:
        _called(tmp_path, monkeypatch, stdout)
    assert refused.value.context["field"] == "input_tokens"


def _compacted(answer: object, **kw: Any) -> str:  # noqa: ANN401
    """The re-plan's stream, compacted once: its message, a boundary, then totals over both."""
    message, result = stream(answer, **kw).splitlines()
    ended = json.loads(result)
    ended["modelUsage"] = {MODEL: {"inputTokens": 1800 + COMPACTION_INPUT, "outputTokens": 420}}
    return "".join(line + "\n" for line in (message, BOUNDARY, json.dumps(ended)))


def test_a_re_plan_that_compacted_records_one_marked_compaction_line_counted_once(
    tmp_path: Path,
) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(STREAM, _compacted)
        line = _made(rig, store, Endpoint()).line
    assert line is not None
    events = read_events(rig.run_dir / "events.jsonl")
    own = f"decomposition:{line.session_id}"
    marked = [
        (e.message_id, e.usage.input_tokens)
        for e in events
        if isinstance(e, TokensUsed) and e.attribution == own and e.compaction
    ]
    assert marked == [("compaction-1", COMPACTION_INPUT)]
    spent = TokenAccount.from_events(events).by_attribution()[own]
    assert (spent.input_tokens, spent.output_tokens) == (1800 + COMPACTION_INPUT, 420)
