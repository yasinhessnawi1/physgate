"""A planning call that ended before a model answered it is recorded with its own cause.

The call's debug log is read for the served model catalog and the feature flags, and a log that
is missing reads as neither seen off. A binary that ends early leaves none, so its call was
recorded as managed settings that changed, and why it really ended was nowhere. The call keeps
its cause now, the words on the catalog behind it. That is for a missing log alone: a log that is
there and does not say the catalog was off refuses the call as before, and so does a call a model
answered under a catalog not seen off, whatever else is wrong with it.

The binary here is a script that writes a scripted stream; no model is asked.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from orch_helpers import make_config

import physgate.orchestrator.decompose as decompose
import physgate.orchestrator.replan as replan
from physgate.orchestrator.credentials import Credential

MODEL = "claude-sonnet-5"
KEY = Credential(mode="api_key", secret="sk-ant-scripted-key")
CATALOG = "the binary's served model catalog is not reported off"
#: What a call came to: its cause, its detail, and whether it gave an answer.
Ended = tuple[str | None, str, bool]


def _planned(workdir: Path) -> Ended:
    done = decompose.call(
        "Build a robot.", config=make_config(), workdir=workdir, base_url=None, credential=KEY
    )
    return done.cause, done.detail, done.plan is not None


def _replanned(workdir: Path) -> Ended:
    done = replan.invoke(
        "Write it again.", config=make_config(), workdir=workdir, base_url=None, credential=KEY,
        session_id="00000000-0000-4000-8000-000000000000",
    )  # fmt: skip
    return done.cause, done.detail, done.answer is not None


BOTH = pytest.mark.parametrize("made", [_planned, _replanned], ids=["a plan", "a re-plan"])


@pytest.fixture
def binary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Path]:
    """Stand a script in for the binary: it writes ``stream`` and its debug ``log``, if any."""

    def stand_in(*stream: dict[str, Any], code: int = 0, log: str | None = None) -> Path:
        script = tmp_path / "claude"
        text = "".join(json.dumps(one) + "\n" for one in stream)
        script.write_text(
            f"#!{sys.executable}\nimport sys\nsys.stdin.read()\nlog = {log!r}\n"
            "if log is not None:\n"
            "    open(sys.argv[sys.argv.index('--debug-file') + 1], 'w').write(log)\n"
            f"sys.stdout.write({text!r})\nsys.exit({code})\n"
        )
        script.chmod(0o755)
        for module in (decompose, replan):
            monkeypatch.setattr(module, "claude_binary", lambda: str(script))
            monkeypatch.setattr(
                module, "binary_version", lambda binary=None: make_config().claude_version
            )
            monkeypatch.setattr(module, "drift", lambda *_a, **_k: None)
        return tmp_path / "call"

    return stand_in


def _said(model: str) -> dict[str, Any]:
    usage = {"input_tokens": 1, "output_tokens": 1}
    return {
        "type": "assistant",
        "message": {"id": "m1", "model": model, "usage": usage, "content": []},
    }


def _result(**more: Any) -> dict[str, Any]:  # noqa: ANN401 - the stream's own fields
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 1,
        **more,
    }


@BOTH
def test_a_binary_that_ends_with_no_stream_is_not_called_a_changed_setting(
    binary: Callable[..., Path], made: Callable[[Path], Ended]
) -> None:
    cause, detail, answered = made(binary(code=1))
    assert (cause, answered) == ("no_result", False)
    assert detail.startswith("the call ended with no_result; ") and CATALOG in detail


@BOTH
def test_a_call_only_the_binary_itself_wrote_to_keeps_its_cause(
    binary: Callable[..., Path], made: Callable[[Path], Ended]
) -> None:
    cause, detail, answered = made(binary(_said("<synthetic>"), _result()))
    assert (cause, answered) == ("model_mismatch", False)
    assert CATALOG in detail


@BOTH
@pytest.mark.parametrize(
    "log",
    [
        pytest.param("[servedCatalog] on\n", id="the catalog was served"),
        pytest.param("[startup] ready\n", id="the catalog is not named"),
        pytest.param("", id="nothing was written"),
    ],
)
@pytest.mark.parametrize(
    ("stream", "code"),
    [
        pytest.param([], 1, id="no stream"),
        pytest.param([_said("<synthetic>"), _result()], 0, id="the binary's own message"),
    ],
)
def test_a_log_that_does_not_say_the_catalog_was_off_refuses_a_call_no_model_answered(
    binary: Callable[..., Path],
    made: Callable[[Path], Ended],
    stream: list[dict[str, Any]],
    code: int,
    log: str,
) -> None:
    cause, detail, answered = made(binary(*stream, code=code, log=log))
    assert (cause, answered) == ("managed_settings_changed", False)
    assert detail.startswith(CATALOG)


@BOTH
def test_a_log_that_says_the_catalog_was_off_leaves_the_cause_alone(
    binary: Callable[..., Path], made: Callable[[Path], Ended]
) -> None:
    said = "[servedCatalog] off (essential_traffic)\nGrowthBook is off for this session\n"
    cause, detail, answered = made(binary(code=1, log=said))
    assert (cause, detail, answered) == ("no_result", "the call ended with no_result", False)


@BOTH
def test_a_changed_setting_is_the_cause_whatever_else_ended_the_call(
    binary: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, made: Callable[[Path], Ended]
) -> None:
    where = binary(code=1)
    for module in (decompose, replan):
        monkeypatch.setattr(module, "drift", lambda *_a, **_k: "the policy limits changed")
    cause, detail, answered = made(where)
    assert (cause, answered) == ("managed_settings_changed", False)
    assert detail.startswith("the policy limits changed; ") and CATALOG in detail


@BOTH
@pytest.mark.parametrize(
    "result",
    [
        pytest.param({"structured_output": {"spec": "Hold it."}}, id="an answer"),
        pytest.param({"structured_output": None}, id="no answer"),
        pytest.param({"terminal_reason": "refusal"}, id="another end"),
    ],
)
def test_a_call_a_model_answered_is_refused_for_a_catalog_not_seen_off(
    binary: Callable[..., Path], made: Callable[[Path], Ended], result: dict[str, Any]
) -> None:
    cause, detail, answered = made(binary(_said(MODEL), _result(**result)))
    assert (cause, answered) == ("managed_settings_changed", False)
    assert detail.startswith(CATALOG)
