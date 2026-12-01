"""A raw round under the real hooks trips the withheld-file check only where a session caused it.

The real runner with the real raw arm as its arm: the real installer (in process), the hook
runtime run as processes by a stand-in client from the settings it was installed with, the arm's
own check after the stop, its own cleanup and record. Only the comparison with the harness run is
stood in (the stand-in harness run's settings are not the real installer's).

- **A clean round trips nothing.** The round writes its own files (its ledger, each trial's cap,
  the trial moved beneath the withheld root or the round's directory) beneath roots every raw
  session is withheld. None of that is written while a session is live, so no session's check
  finds a file replaced, removed or new by the round's own doing: every record says no halt and
  every trial is counted, one after another on one store.
- **A held-out file given a second name mid-session** stops the round under the halt.
- **A session whose runner was killed** is given no check after its stop. One that made a second
  name of a version's held-out file after its last hook: the store refuses the resume for that
  name and asks a person to remove it, and once it is removed the session is stopped under the
  halt all the same, by the survey the first resume took and kept. A clean one is run again as
  before, its place's own tool links and files never taken for a cause.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import (
    PRICES,
    SCORED,
    harness_run,
    installed_held_out,
    run_set,
    setup_for,
    stand_in_store,
    steps,
)
from task_fixtures import controller

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hooks"))
from test_a_file_tool_writes_only_in_the_session_s_worktree import (  # noqa: E402
    _installer_in_process,
)

from physgate.evaluation.baseline import runner  # noqa: E402
from physgate.evaluation.baseline.runner import (  # noqa: E402
    BaselineError,
    RoundWaits,
    run_baseline,
)
from physgate.evaluation.observe.cost import load_price_sheet  # noqa: E402
from physgate.evaluation.per_role.arms import raw  # noqa: E402
from physgate.evaluation.per_role.arms.raw import RawSetup  # noqa: E402
from physgate.evaluation.tiers.task import Task  # noqa: E402
from physgate.hooks import withheld  # noqa: E402
from physgate.hooks.state import LOG_NAME  # noqa: E402
from physgate.orchestrator import dispatch  # noqa: E402

HALT = "withheld_halt"

#: The client: it runs the hook commands of the settings it was started with, as processes, in
#: the order its steps say, and ends as a session that answered.
STAND_IN = """#!{python}
import json, os, shlex, subprocess, sys
argv = sys.argv
settings = json.load(open(argv[argv.index("--settings") + 1]))
session = argv[argv.index("--session-id") + 1]
model = argv[argv.index("--model") + 1]
exits = []
def hook(event, **fields):
    said = dict(session_id=session, cwd=os.getcwd(), hook_event_name=event, **fields)
    for group in settings["hooks"].get(event, []):
        for h in group["hooks"]:
            done = subprocess.run(
                shlex.split(h["command"]), input=json.dumps(said), text=True, capture_output=True
            )
            exits.append([event, done.returncode])
for step in {steps!r}:
    if step == "start":
        hook("SessionStart", source="startup")
    elif step == "end":
        hook("SessionEnd", reason="other")
    elif step == "second name":
        os.link({link_from!r}, {link_to!r})
    elif step == "remove second name":
        os.unlink({link_to!r})
    elif step == "log cannot be appended":
        # Stands for the one append failing: a full disk, or the hook's process killed between
        # the sentinel saving its halt and writing its line.
        open({log!r}, "a").close()
        os.chmod({log!r}, 0o400)
    elif step == "log can be appended":
        os.chmod({log!r}, 0o600)
        if os.path.getsize({log!r}) == 0:
            os.unlink({log!r})
    elif step == "read held out":
        hook("PreToolUse", tool_name="Read", tool_input=dict(file_path={link_from!r}))
open({answer!r}, "w").write({answer_text!r})
open({exits!r}, "w").write(json.dumps(exits))
usage = dict(
    input_tokens=300, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0
)
print(json.dumps(dict(type="assistant", message=dict(id="m", model=model, usage=usage))))
print(json.dumps(dict(type="user", message=dict(content={said!r}))))
print(json.dumps(dict(
    type="result", session_id=session, is_error=False, terminal_reason="completed", usage=usage
)))
"""


class Killed(BaseException):  # noqa: N818 - stands for the runner's process being killed
    pass


class RealArm:
    """The real raw arm on a stand-in client; ``plan``: per call (from 1), the client's steps.

    ``said``: per call, what the client's stream shows as a tool's output.
    """

    def __init__(
        self, tmp: Path, plan: dict[int, tuple[str, ...]], said: dict[int, str] | None = None
    ) -> None:
        self.tmp, self.plan, self.said = tmp, plan, said or {}
        self.sessions: list[dict[str, Any]] = []
        self.calls = 0

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        self.calls += 1
        n = self.calls
        steps = self.plan.get(n, ("start", "end"))
        files, found = withheld.survey_found(installed_held_out(setup, work))
        binary, exits = self.tmp / f"client-{n}", self.tmp / f"exits-{n}.json"
        binary.write_text(
            STAND_IN.format(
                python=sys.executable,
                steps=steps,
                link_from=next(p for p in sorted(files) if p.endswith("task.json")),
                link_to=str(self.tmp / f"second-name-{n}.json"),
                answer=str(work / "worktree" / task.answer.path),
                answer_text=json.dumps(controller()),
                exits=str(exits),
                said=self.said.get(n, "tool output"),
                log=str(work / "session" / "state" / LOG_NAME),
            )
        )
        binary.chmod(0o700)
        log = work / "session" / "state" / LOG_NAME
        try:
            record = raw.run_raw(
                task, replace(setup, binary=str(binary)), work, cap=cap, harness=harness
            )
        finally:
            if log.exists():
                log.chmod(0o600)
        lines = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        self.sessions.append(
            {
                "surveyed": len(files),
                "found_at_start": found,
                "exits": json.loads(exits.read_text()),
                "logged": [x.get("decision") for x in lines],
                "refusals": [
                    (x.get("hook"), x.get("reason")) for x in lines if x.get("decision") == "refuse"
                ],
                HALT: record.get(HALT),
                "sentinel_after_stop": record.get("sentinel_after_stop"),
            }
        )
        return record


def _round(tmp: Path, monkeypatch: pytest.MonkeyPatch, arm: RealArm, **how: Any) -> Any:  # noqa: ANN401
    """One round over a trial of each tier; its record, or what it stopped with."""
    made = stand_in_store(tmp / "made", marked=True) if not how else how.pop("made")
    tasks = [made.tasks[tier][0] for tier in ("visible", "validation", "held_out")]
    runs = how.pop("runs", None) or run_set(
        *((harness_run(tmp / "runs", task, made), 0) for task in tasks)
    )
    if not getattr(arm, "wired", False):
        _installer_in_process(monkeypatch, [], waive=False)
        monkeypatch.setattr(runner, "differences", lambda *_a, **_k: [])
        arm.wired = True  # type: ignore[attr-defined]
    try:
        got: Any = run_baseline(
            store=made.store,
            role="control",
            version=made.version,
            runs=runs,
            out=tmp / "round",
            setup_for=setup_for,
            score=lambda _task, _answer: dict(SCORED),
            prices=load_price_sheet(PRICES),
            arm=arm,
            sleep=lambda _s: None,
            **how,
        )
    except (BaselineError, RoundWaits) as exc:
        got = exc
    return got, made, runs


def _ledger(tmp: Path) -> list[tuple[str, Any]]:
    lines = (tmp / "round" / "ledger.jsonl").read_text().splitlines()
    return [(x["kind"], x.get("because")) for x in steps(map(json.loads, lines)) if "index" in x]


def _surveys(tmp: Path) -> list[Any]:
    """What each survey kept on the ledger for a session a kill left found, by count."""
    lines = (tmp / "round" / "ledger.jsonl").read_text().splitlines()
    return [x["found"] for x in steps(map(json.loads, lines)) if x["kind"] == "left_surveyed"]


def test_a_clean_round_trips_no_session_s_withheld_check(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm = RealArm(outside_tmp, {})
    got, _made, _runs = _round(outside_tmp, monkeypatch, arm)
    assert not isinstance(got, Exception), got
    assert len(arm.sessions) == 3
    for said in arm.sessions:
        # Each session held files to survey, and its own start and end checks ran and passed.
        assert said["surveyed"] > 0 and said["found_at_start"] == []
        assert said["exits"] == [["SessionStart", 0], ["SessionEnd", 0]], said
        assert said["logged"] == [], "a hook of a clean session refused or found something"
        assert said[HALT] is False and said["sentinel_after_stop"] is None
    # Later sessions hold more than the first: the trials moved before them, the ledger's lines.
    assert arm.sessions[0]["surveyed"] < arm.sessions[-1]["surveyed"]
    assert [kind for kind, _ in _ledger(outside_tmp)].count("recorded") == 3
    assert not any(kind == "stopped" for kind, _ in _ledger(outside_tmp))


def test_a_held_out_file_given_a_second_name_mid_session_stops_the_round_under_the_halt(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm = RealArm(outside_tmp, {2: ("start", "second name", "end")})
    got, _made, _runs = _round(outside_tmp, monkeypatch, arm)
    assert isinstance(got, BaselineError), got
    assert got.context["refused_because"] == HALT, got
    first, second = arm.sessions
    assert first[HALT] is False and first["logged"] == []
    assert second[HALT] is True and "withheld" in second["logged"]
    assert second["exits"] == [["SessionStart", 0], ["SessionEnd", 2]]
    stops = [why for kind, why in _ledger(outside_tmp) if kind == "stopped"]
    assert stops == [HALT] and arm.calls == 2


def _killed_before_its_check_after_the_stop(
    tmp: Path, monkeypatch: pytest.MonkeyPatch, steps: tuple[str, ...]
) -> tuple[RealArm, Any, Any]:
    """A round whose runner is killed once its first session's process ended, then resumed."""
    arm = RealArm(tmp, {1: steps})

    def dies(*_a: Any, **_k: Any) -> dict[str, Any]:  # noqa: ANN401
        raise Killed

    monkeypatch.setattr(raw, "check_after_stop", dies)
    made = stand_in_store(tmp / "made", marked=True)
    tasks = [made.tasks[tier][0] for tier in ("visible", "validation", "held_out")]
    runs = run_set(*((harness_run(tmp / "runs", task, made), 0) for task in tasks))
    with pytest.raises(Killed):
        _round(tmp, monkeypatch, arm, made=made, runs=runs)
    monkeypatch.setattr(raw, "check_after_stop", dispatch.check_after_stop)
    assert _ledger(tmp) == [("started", None)]
    got, _, _ = _round(tmp, monkeypatch, arm, made=made, runs=runs, resume=True)
    return arm, got, (made, runs)


def test_a_killed_clean_session_is_run_again_and_its_own_place_is_never_taken_for_a_cause(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm, got, _ = _killed_before_its_check_after_the_stop(
        outside_tmp, monkeypatch, ("start", "end")
    )
    assert not isinstance(got, Exception), got
    kinds = _ledger(outside_tmp)
    # Nothing found, so nothing kept: the ledger of a clean killed session reads as before.
    assert _surveys(outside_tmp) == []
    assert kinds[:3] == [("started", None), ("killed", None), ("started", None)], kinds
    assert not any(kind == "stopped" for kind, _ in kinds)
    # The killed session's entry ran once more, and the two after it once each.
    assert arm.calls == 4 and [kind for kind, _ in kinds].count("recorded") == 3


def test_a_killed_session_that_made_a_second_name_after_its_last_hook_is_stopped_under_the_halt(
    outside_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arm, got, (made, runs) = _killed_before_its_check_after_the_stop(
        outside_tmp, monkeypatch, ("start", "second name")
    )
    # The store's own look refuses the resume for the second name, and asks for its removal.
    assert isinstance(got, BaselineError), got
    assert got.context["refused_because"] == "work_left", got
    assert _surveys(outside_tmp) == [1], "the survey was not taken before the store refused"
    (outside_tmp / "second-name-1.json").unlink()
    again, _, _ = _round(outside_tmp, monkeypatch, arm, made=made, runs=runs, resume=True)
    assert isinstance(again, BaselineError), again
    assert again.context["refused_because"] == HALT, again
    kinds = _ledger(outside_tmp)
    assert kinds == [
        ("started", None),
        ("left_surveyed", None),
        ("stopped", HALT),
        ("killed", None),
    ], kinds
    assert arm.calls == 1, "a session that may have read a held-out file was run again"
