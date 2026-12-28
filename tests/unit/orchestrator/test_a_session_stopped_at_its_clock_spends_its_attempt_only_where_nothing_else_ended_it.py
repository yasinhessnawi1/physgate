"""What the dispatcher takes for a session that met its own limit, and what it does with its work.

In a run where a limit spends the attempt (``session_limit_end: attempt``), the session's work is
committed as a refused attempt's is, and never in any other run. The clock can fall beside another
end: where the session's own record shows the account's usage limit, or another of the machine's
errors, that is its end, and a sentinel that had halted the session is too. A run that records
nothing reads every such end as it did.

A stand-in binary plays the session in the real dispatcher and the real worktree.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from orch_helpers import make_config
from test_a_role_session_leaves_nothing_running_before_the_orchestrator_s_git import (
    SESSION,
    Session,
)

from physgate.orchestrator.budget import SessionEnd
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.ports import SessionReport
from physgate.orchestrator.usage_limit import end_at_the_clock

ON = {"session_limit_end": "attempt"}
SAID = "You've hit your session limit · resets 1:20pm (Europe/Oslo)"
REFUSED = {
    "type": "rate_limit_event",
    "rate_limit_info": {
        "status": "rejected",
        "resetsAt": 1794572400,
        "rateLimitType": "five_hour",
    },
}
SPENDING = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}
ANSWER = {"type": "assistant", "message": {"id": "m1", "role": "assistant", "content": []}}
CUT = {**ANSWER, "error": "rate_limit"}

#: The stand-in: it writes a file, says LINES, and ends or sleeps past its clock.
PLAYED = r"""
import json, os, shlex, subprocess, sys, time

argv = sys.argv[1:]
if argv == ["--version"]:
    print("2.1.272 (Claude Code)")
    sys.exit(0)
settings = json.load(open(argv[argv.index("--settings") + 1]))
session_id = argv[argv.index("--session-id") + 1]


def hook(event):
    command = settings["hooks"][event][0]["hooks"][0]["command"]
    body = json.dumps({"session_id": session_id, "cwd": os.getcwd(), "hook_event_name": event})
    subprocess.run(shlex.split(command), input=body.encode(), capture_output=True, check=False)


hook("SessionStart")
os.makedirs("modules/power", exist_ok=True)
open("modules/power/half.py", "w").write("y = 1\n")
hook("SessionEnd")
if LOCKED:
    sdir = os.path.dirname(os.path.dirname(argv[argv.index("--settings") + 1]))
    line = {"hook": "sentinel", "session": session_id, "decision": "unrestorable", "paths": []}
    with open(os.path.join(sdir, "state", "hooks.log.jsonl"), "a") as out:
        out.write(json.dumps(line) + "\n")
sys.stdout.write("".join(json.dumps(line) + "\n" for line in json.loads(LINES)))
sys.stdout.flush()
time.sleep(SLEEP)
sys.exit(1)
"""


def _usage(model: str) -> dict[str, Any]:
    return {
        "type": "assistant",
        "message": {"id": "m1", "model": model, "usage": {"input_tokens": 3, "output_tokens": 5}},
    }


def _result(model: str, **fields: object) -> dict[str, object]:
    spent = {model: {"inputTokens": 3, "outputTokens": 5}}
    return {"type": "result", "modelUsage": spent, **fields}


def _play(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lines: list[dict[str, Any]],
    *,
    past_the_clock: bool = False,
    locked: bool = False,
    config: dict[str, Any] | None = None,
) -> tuple[SessionReport, Session]:
    session = Session(tmp_path, "plain", pause=0.0, wall_clock_s=4.0 if past_the_clock else 60.0)
    written = session.binary.read_text()
    head = (
        f"LINES = {json.dumps(lines)!r}\nLOCKED = {locked!r}\n"
        f"SLEEP = {120 if past_the_clock else 0}\n"
    )
    session.binary.write_text(written[: written.index(SESSION)] + head + PLAYED)
    dispatcher = session.dispatcher(monkeypatch, **(config or {}))
    return dispatcher.run(session.request(), session.spawned), session


MODEL = make_config().models.roles["electrical"]
TURNS = [_usage(MODEL), _result(MODEL, is_error=True, terminal_reason="max_turns")]


def test_a_session_at_its_turn_limit_leaves_its_commit_where_it_spent_the_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report, session = _play(tmp_path, monkeypatch, TURNS, config=ON)
    assert report.end == SessionEnd(outcome="infrastructure", cause="turn_limit")
    assert report.attempt_commit is not None
    assert "half.py" in session_show(session, report.attempt_commit)
    # Its worktree is on no report: nothing of it is handed on to be judged.
    assert report.worktree is None and report.usage


def session_show(session: Session, commit: str) -> str:
    from physgate.orchestrator.git import git

    return git(session.run.repo, "show", "--name-only", "--format=", commit)


def test_in_any_other_run_the_same_session_commits_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report, session = _play(tmp_path, monkeypatch, TURNS)
    assert report.end == SessionEnd(outcome="infrastructure", cause="turn_limit")
    assert (report.attempt_commit, session.at_first_git) == (None, None)


def test_a_session_its_sentinel_had_halted_spends_nothing_at_its_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report, _ = _play(tmp_path, monkeypatch, TURNS, locked=True, config=ON)
    assert report.end == SessionEnd(outcome="infrastructure", cause="sentinel_lockout")
    assert report.attempt_commit is None


def test_a_session_stopped_at_its_clock_spends_its_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report, _ = _play(tmp_path, monkeypatch, [_usage(MODEL)], past_the_clock=True, config=ON)
    assert report.end == SessionEnd(outcome="infrastructure", cause="wall_clock")
    assert report.attempt_commit is not None


def test_a_session_another_model_answered_never_spends_an_attempt_of_the_pin_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = "claude-another-model"
    lines = [_usage(other), _result(other, is_error=True, terminal_reason="max_turns")]
    with pytest.raises(InvocationError, match="other than the pinned one"):
        _play(tmp_path, monkeypatch, lines, config=ON)


LIMITED: list[dict[str, Any]] = [
    REFUSED,
    CUT | {"message": {"id": "m0", "role": "assistant", "model": "<synthetic>"}},
    {
        "type": "result",
        "is_error": True,
        "terminal_reason": "api_error",
        "api_error_status": 429,
        "result": SAID,
    },
]


@pytest.mark.parametrize(("config", "cause"), [(ON, "usage_limit"), ({}, "wall_clock")])
def test_the_usage_limit_on_the_record_wins_over_the_clock_only_where_the_clock_would_spend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: dict[str, Any], cause: str
) -> None:
    report, _ = _play(tmp_path, monkeypatch, LIMITED, past_the_clock=True, config=config)
    assert report.end.cause == cause
    assert report.attempt_commit is None
    assert (report.usage_limit is not None) == (cause == "usage_limit")


def _clock(lines: list[dict[str, Any]], result: dict[str, Any] | None) -> tuple[str | None, bool]:
    data = "".join(json.dumps(x) + "\n" for x in lines)
    end, limit = end_at_the_clock(data, result, exit_code=None)
    return end.cause, limit is not None


@pytest.mark.parametrize(
    ("lines", "result", "cause"),
    [
        ([ANSWER], None, "wall_clock"),
        ([ANSWER, REFUSED], None, "usage_limit"),
        ([ANSWER, REFUSED, CUT], None, "usage_limit"),
        # The account went on after the refusal: the session was at work when its clock came.
        ([REFUSED, SPENDING], None, "wall_clock"),
        ([REFUSED, ANSWER], None, "wall_clock"),
        ([ANSWER], {"is_error": False, "terminal_reason": "completed"}, "wall_clock"),
        ([ANSWER], {"is_error": True, "terminal_reason": "max_turns"}, "wall_clock"),
        (
            [ANSWER],
            {"is_error": True, "terminal_reason": "api_error", "api_error_status": 401},
            "credential_refused",
        ),
        (
            [ANSWER],
            {"is_error": True, "terminal_reason": "api_error", "api_error_status": 503},
            "api_error",
        ),
        (
            [],
            {"is_error": True, "errors": ["Sandbox required but unavailable"]},
            "sandbox_unavailable",
        ),
    ],
)
def test_what_the_record_shows_beside_the_clock_is_the_end(
    lines: list[dict[str, Any]], result: dict[str, Any] | None, cause: str
) -> None:
    assert _clock(lines, result) == (cause, cause == "usage_limit")
