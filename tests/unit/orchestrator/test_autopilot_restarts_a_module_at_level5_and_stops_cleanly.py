"""``physgate autopilot`` restarts a module at level 5, stops on a signal, and leaves no credential.

End to end over the loop with stand-in ports and a scripted re-plan call (a fake credential, never
a real one): a module whose every attempt is rejected is ended by the rule, restarted with a
re-plan, and its successor runs to the run's end, with no person. The restart's line is written
once the restart is taken. A stop signal between drives ends the command at once, with its reason
said and the credential files of every call it made removed; its drives are bounded.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
from collections.abc import Sequence
from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, FakeMaterial, FakeReviewer, Rig, plan
from test_a_person_restarts_a_module_that_ended_without_a_merge import ACT, _layer
from test_a_person_s_restart_may_re_plan_its_module_once import (
    BRIEF,
    BRIEF_SHA256,
    TOKEN,
    Endpoint,
    ReplanStore,
)

import physgate.orchestrator.replan as replan
from physgate.orchestrator.autonomy import EXIT_DRIVES_SPENT, Driven, drive, rule_counts
from physgate.orchestrator.autopilot import Ports, autopilot
from physgate.orchestrator.credentials import LOGIN_FILE, write_login
from physgate.orchestrator.events import RuleApplied, SubtaskRestarted, read_events
from physgate.orchestrator.replay import replay


def _level5(run_dir: Path, **overrides: object) -> Rig:
    """s1 and s3 merge; s2 fails every attempt and waits on its last, with no person to decide."""
    run_dir.mkdir(parents=True, exist_ok=True)
    rig = Rig(
        run_dir,
        reviewer=FakeReviewer(verdicts=["pass", *["fail"] * 5, "pass", "pass"]),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={
            **ACT,
            "brief_sha256": BRIEF_SHA256,
            "autonomy": "level5",
            **overrides,
        },
    )
    loop = rig.open()
    loop.start(plan("s1", "s2", "s3"))
    _layer(loop)
    loop.run()
    loop.close()
    return rig


def _main(rig: Rig, seen: list[list[str]]) -> object:
    def main(argv: Sequence[str]) -> int:
        seen.append(list(argv))
        loop = rig.open()
        try:
            _layer(loop)
            loop.resume()
        finally:
            loop.close()
        return 0

    return main


def _ports(rig: Rig, endpoint: Endpoint) -> Ports:
    def store_for(_config: object) -> ReplanStore:
        state = replay(read_events(rig.run_dir / "events.jsonl"))
        assert state.run_head is not None
        return stores.setdefault("store", ReplanStore(head_at=state.run_head))

    stores: dict[str, ReplanStore] = {}
    return Ports(
        store_for=store_for,  # type: ignore[arg-type]
        caller=endpoint.caller,
        material=lambda _config: FakeMaterial(),
    )


def _args(rig: Rig, tmp_path: Path, **more: object) -> argparse.Namespace:
    brief = tmp_path / "brief.md"
    brief.write_bytes(BRIEF)
    return argparse.Namespace(run_dir=rig.run_dir, target=rig.run_dir, brief=brief, rest=[], **more)


def _rules(rig: Rig) -> list[str]:
    return [e.rule for e in read_events(rig.run_dir / "events.jsonl") if isinstance(e, RuleApplied)]


def test_a_module_rejected_at_every_attempt_is_restarted_by_the_rule_and_its_successor_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = _level5(tmp_path / "run")
    assert replay(read_events(rig.run_dir / "events.jsonl")).subtasks["s2"].status == "escalated"
    endpoint = Endpoint()
    seen: list[list[str]] = []
    code = autopilot(
        _args(rig, tmp_path),
        _main(rig, seen),  # type: ignore[arg-type]
        ports=_ports(rig, endpoint),
        sleep=lambda _s: pytest.fail("nothing waits for the usage limit here"),
    )
    assert code == 0
    events = read_events(rig.run_dir / "events.jsonl")
    (restarted,) = [e for e in events if isinstance(e, SubtaskRestarted)]
    assert restarted.subtask_id == "s2" and restarted.replanned is not None
    rules = _rules(rig)
    assert rules[:2] == ["ended_to_restart", "restart_replan"]
    # The restart's line comes after the restart it names.
    index = {id(e): n for n, e in enumerate(events)}
    line = next(e for e in events if isinstance(e, RuleApplied) and e.rule == "restart_replan")
    assert index[id(line)] > index[id(restarted)]
    assert rule_counts(events)["ended_to_restart"] == 1
    assert rule_counts(events)["restart_replan"] == 1
    state = replay(events)
    assert state.subtasks[restarted.successor].status == "done"
    assert len(endpoint.sent) == 1
    # No credential of the call is left, and the command said why it stopped.
    workdir = replan.call_dir(rig.run_dir, "s2", 1)
    assert not (workdir / "config" / LOGIN_FILE).exists()
    said = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert said["autopilot_stopped"] == "ended" and said["exit"] == 0


def test_a_restart_the_harness_refuses_is_said_and_never_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.orchestrator import restart as restart_module
    from physgate.orchestrator.exceptions import RunStateError

    rig = _level5(tmp_path / "run")
    real = restart_module.restart_role

    def refused(*args: object, **kwargs: object) -> object:
        if kwargs.get("dry_run") is False:
            msg = "a restart refused for the test"
            raise RunStateError(msg)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(restart_module, "restart_role", refused)
    code = autopilot(
        _args(rig, tmp_path),
        _main(rig, []),  # type: ignore[arg-type]
        ports=_ports(rig, Endpoint()),
        sleep=lambda _s: None,
    )
    assert code == 0
    events = read_events(rig.run_dir / "events.jsonl")
    assert "restart_replan" not in _rules(rig)
    assert "restart_refused" in _rules(rig)
    assert "restart_refused" not in rule_counts(events)
    assert not any(isinstance(e, SubtaskRestarted) for e in events)


def test_a_stop_signal_while_waiting_ends_the_command_and_leaves_no_credential(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rig = _level5(tmp_path / "run")
    # A call a killed process left: its login file is on disk, and nothing runs as it.
    workdir = replan.call_dir(rig.run_dir, "s2", 1)
    write_login(workdir / "config", TOKEN.secret, place="plan_call")
    limit = 75

    def main(_argv: Sequence[str]) -> int:
        return limit

    def sleep(_seconds: float) -> None:
        os.kill(os.getpid(), signal.SIGTERM)
        pytest.fail("the signal ends the wait")

    import physgate.orchestrator.autopilot as autopilot_module

    with pytest.MonkeyPatch.context() as patch:
        # The run's record names no reset: the command waits a while all the same.
        patch.setattr(autopilot_module, "limit_wait", lambda *a, **k: None)
        code = autopilot(
            _args(rig, tmp_path),
            main,
            ports=_ports(rig, Endpoint()),
            sleep=sleep,
        )
    assert code == 128 + signal.SIGTERM
    assert not (workdir / "config" / LOGIN_FILE).exists()
    said = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert said["autopilot_stopped"] == "SIGTERM"
    # Recorded beside the run's record, never in it.
    from physgate.orchestrator.autopilot import STOPS_FILE

    kept = (rig.run_dir / STOPS_FILE).read_text().splitlines()
    assert json.loads(kept[-1])["autopilot_stopped"] == "SIGTERM"
    assert "autopilot_stopped" not in (rig.run_dir / "events.jsonl").read_text()
    # The handler the command found is put back.
    assert signal.getsignal(signal.SIGTERM) is not None


def test_a_signal_during_a_step_lets_the_step_finish_then_stops() -> None:
    from physgate.orchestrator.autopilot import _Guard, _Stopped

    guard = _Guard()
    wrote: list[str] = []

    def step() -> list[str]:
        guard.handle(signal.SIGINT, None)
        wrote.append("whole")
        return ["done"]

    with pytest.raises(_Stopped):
        guard.step(step)()
    assert wrote == ["whole"]


def test_the_driver_stops_once_its_drives_are_spent_and_says_so() -> None:
    from datetime import UTC, datetime

    said: list[tuple[str, int]] = []
    code = drive(
        run_once=lambda: Driven(0),
        level5=True,
        decide=lambda: ["always more"],  # type: ignore[list-item,return-value]
        restart=lambda: [],
        now=lambda: datetime(2026, 12, 18, tzinfo=UTC),
        sleep=lambda _s: None,
        rounds=3,
        stopped=lambda reason, drives: said.append((reason, drives)),
    )
    assert code == EXIT_DRIVES_SPENT
    assert said == [("drives_spent", 3)]


def test_a_wait_whose_reset_is_unnamed_is_waited_and_never_driven_again_at_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import physgate.orchestrator.autopilot as autopilot_module

    rig = _level5(tmp_path / "run")
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 2:
            os.kill(os.getpid(), signal.SIGINT)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(autopilot_module, "limit_wait", lambda *a, **k: None)
        code = autopilot(
            _args(rig, tmp_path, max_drives=5),
            lambda _argv: 75,
            ports=_ports(rig, Endpoint()),
            sleep=sleep,
        )
    assert code == 128 + signal.SIGINT
    assert len(slept) == 2 and all(s > 200 for s in slept)
    said = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert said["autopilot_stopped"] == "SIGINT"
