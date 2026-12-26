"""``physgate autopilot`` restarts a module at level 5, stops on a signal, and leaves no credential.

End to end over the loop with stand-in ports and a scripted re-plan call (a fake credential, never
a real one): a module whose every attempt is rejected is ended by the rule, restarted with a
re-plan, and its successor runs to the run's end, with no person. The restart's line is written
once the restart is taken. A stop signal between drives ends the command at once, with its reason
said and the credential files of every call it made removed; its drives are bounded.

A re-plan's call that is cut off, or that the harness refuses once it has ended, does not cost the
module its restart: the rule's next pass makes it by what the run holds of that one call, in the
same command where that drives again and in the next one otherwise, and never makes the call
again. A person's own re-plan is theirs where it gave an answer, and spent where it gave none.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import signal
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from loop_fakes import FakeDispatcher, FakeMaterial, FakeReviewer, Rig, plan
from test_a_person_restarts_a_module_that_ended_without_a_merge import ACT, SPEC, _layer
from test_a_person_s_restart_may_re_plan_its_module_once import (
    ANSWER,
    BRIEF,
    BRIEF_SHA256,
    MODEL,
    TOKEN,
    Endpoint,
    ReplanStore,
    _made,
    _restart,
    stream,
)

import physgate.orchestrator.replan as replan
from physgate.orchestrator import restart as restart_module
from physgate.orchestrator.autonomy import (
    EXIT_DRIVES_SPENT,
    LEVEL5_BY,
    Driven,
    drive,
    rule_counts,
)
from physgate.orchestrator.autopilot import Ports, _emit, autopilot
from physgate.orchestrator.credentials import LOGIN_FILE, write_login
from physgate.orchestrator.events import (
    RestartReplanned,
    RuleApplied,
    SubtaskRestarted,
    TokensUsed,
    read_events,
)
from physgate.orchestrator.exceptions import QueueError
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import RunConfig, load_run_config


def _level5(
    run_dir: Path,
    *,
    verdicts: Sequence[str] = ("pass", *["fail"] * 5, "pass", "pass"),
    **overrides: object,
) -> Rig:
    """s1 and s3 merge; s2 fails every attempt and waits on its last, with no person to decide.

    ``verdicts`` are the reviews', in order; every review after them passes.
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    rig = Rig(
        run_dir,
        reviewer=FakeReviewer(verdicts=list(verdicts)),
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
        store = stores.setdefault("store", ReplanStore(head_at=state.run_head))
        # A merge moves the run branch. The stand-in merger has no branch, so it is moved here.
        store.head_at = state.run_head
        return store

    stores: dict[str, ReplanStore] = {}
    return Ports(
        store_for=store_for,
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


# -- what an interrupted re-plan leaves ----------------------------------------------------------

#: What the rule's line says of a restart whose re-plan's call left no line of its own: it was
#: cut off, or the harness refused it once it had ended. The words are true of both.
NO_RESULT = "the re-plan's call left no result on the log and is spent"
#: An answer the harness refuses: it holds more than one specification.
REFUSED = {"spec": ANSWER, "extra": 1}
#: The log's lines of a call killed before its own line, and of one whose line was written.
SPENT = ["tokens_used"]
MADE = ["tokens_used", "restart_replanned"]


@dataclass
class KilledInCall(Endpoint):
    """The scripted endpoint, killed in its call number ``number`` alone."""

    number: int = 1

    def caller(self, config: RunConfig) -> Callable[[str, Path, str], replan.Called]:
        self.kill = len(self.sent) + 1 == self.number
        return super().caller(config)


#: Where the scripted endpoint takes its binary's stream from.
STREAM = "test_a_person_s_restart_may_re_plan_its_module_once.stream"


def _miscounted(answer: object) -> str:
    """The call's stream, its result's totals one token more than its one message holds."""
    message, result = stream(answer).splitlines()
    totals = {MODEL: {"inputTokens": 1801, "outputTokens": 420}}
    return f"{message}\n{json.dumps({**json.loads(result), 'modelUsage': totals})}\n"


@dataclass
class RefusedAtItsEnd(Endpoint):
    """The scripted endpoint, its first call run to its end and then refused by the harness.

    Its token count does not add up. Or, where ``meanwhile`` is given, it does, and that is
    called while the call runs: it writes on the run's log.
    """

    meanwhile: Callable[[], object] | None = None

    def caller(self, config: RunConfig) -> Callable[[str, Path, str], replan.Called]:
        make = super().caller(config)

        def first_refused(prompt: str, workdir: Path, session_id: str) -> replan.Called:
            first = not self.sent
            with pytest.MonkeyPatch.context() as patch:
                if first and self.meanwhile is None:
                    patch.setattr(STREAM, _miscounted)
                if first and self.meanwhile is not None:
                    self.meanwhile()
                return make(prompt, workdir, session_id)

        return first_refused


def _killed(*_args: object, **_kwargs: object) -> object:
    raise KeyboardInterrupt


def _command(rig: Rig, tmp_path: Path, ports: Ports, **more: object) -> int:
    """One ``physgate autopilot`` on the run, through ``ports``."""
    return autopilot(
        _args(rig, tmp_path, **more),
        _main(rig, []),  # type: ignore[arg-type]
        ports=ports,
        sleep=lambda _s: pytest.fail("nothing waits for the usage limit here"),
    )


def _login_of_another_process(rig: Rig) -> Path:
    """The login file of s2's re-plan, its call made by a process that is not this one.

    Written by hand: a command removes at its end every login its own process wrote.
    """
    config = replan.call_dir(rig.run_dir, "s2", 1) / "config"
    config.mkdir(parents=True)
    (config / LOGIN_FILE).write_text("{}")
    return config / LOGIN_FILE


def _said(rig: Rig) -> list[tuple[str, str]]:
    """Every line the rule wrote on a restart, made or refused: its name and its words."""
    return [
        (e.rule, e.detail)
        for e in read_events(rig.run_dir / "events.jsonl")
        if isinstance(e, RuleApplied) and e.rule in ("restart_replan", "restart_refused")
    ]


def _replan_lines(rig: Rig) -> list[str]:
    """What the log holds of a re-plan's call: what it spent, then what it came to."""
    return [
        e.kind
        for e in read_events(rig.run_dir / "events.jsonl")
        if isinstance(e, RestartReplanned)
        or (isinstance(e, TokensUsed) and e.attribution.startswith("decomposition:"))
    ]


def _restarts(rig: Rig) -> list[SubtaskRestarted]:
    events = read_events(rig.run_dir / "events.jsonl")
    return [e for e in events if isinstance(e, SubtaskRestarted)]


def _store(rig: Rig, ports: Ports) -> ReplanStore:
    store = ports.store_for(load_run_config(rig.run_dir / "run.json"))
    assert isinstance(store, ReplanStore)
    return store


def _issued(rig: Rig, ports: Ports) -> list[str]:
    """The specification each restart issued its module's successor, in order."""
    files = _store(rig, ports).files
    return [files[e.commit][e.spec_path] for e in _restarts(rig)]


@pytest.mark.parametrize(
    ("killed_in", "answer", "left", "under", "said"),
    [
        pytest.param("the call", {"spec": ANSWER}, [], SPEC, NO_RESULT, id="during its call"),
        pytest.param("its line", {"spec": ANSWER}, SPENT, SPEC, NO_RESULT, id="before its line"),
        pytest.param(
            "the restart", {"spec": ANSWER}, MADE, ANSWER, "re-planned", id="after its answer"
        ),
        pytest.param(
            "the restart", REFUSED, MADE, SPEC, "the re-plan gave no answer", id="after no answer"
        ),
    ],
)
def test_a_killed_replan_does_not_cost_the_module_its_restart(
    tmp_path: Path, killed_in: str, answer: object, left: list[str], under: str, said: str
) -> None:
    rig = _level5(tmp_path / "run")
    first = Endpoint(answers=[answer], kill=killed_in == "the call")
    ports = _ports(rig, first)
    with pytest.MonkeyPatch.context() as patch:
        if killed_in == "its line":
            patch.setattr(replan, "RestartReplanned", _killed)
        elif killed_in == "the restart":
            patch.setattr(restart_module, "restart_role", _killed)
        with pytest.raises(KeyboardInterrupt):
            _command(rig, tmp_path, ports)
    assert len(first.sent) == 1 and _replan_lines(rig) == left
    assert _restarts(rig) == []

    # The next command restarts the module by what the first one left, and asks no model again.
    second = Endpoint()
    ports = replace(ports, caller=second.caller)
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig) == [("restart_replan", said)]
    assert second.sent == []
    assert [(e.subtask_id, e.number) for e in _restarts(rig)] == [("s2", 1)]
    assert [text.startswith(under) for text in _issued(rig, ports)] == [True]
    # Its successor ran to its merge, and the rule is counted once.
    events = read_events(rig.run_dir / "events.jsonl")
    assert replay(events).subtasks[_restarts(rig)[0].successor].status == "done"
    assert rule_counts(events)["restart_replan"] == 1


def test_a_replan_that_gave_no_answer_restarts_its_module_in_the_same_command(
    tmp_path: Path,
) -> None:
    rig = _level5(tmp_path / "run")
    endpoint = Endpoint(answers=[REFUSED])
    ports = _ports(rig, endpoint)
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig) == [("restart_replan", "the re-plan gave no answer")]
    assert len(endpoint.sent) == 1
    assert [text.startswith(SPEC) for text in _issued(rig, ports)] == [True]


def test_a_restart_refused_after_its_replan_is_made_by_the_next_command(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")
    first = Endpoint()
    ports = _ports(rig, first)
    real = replan.replan_role

    def then_a_line(*args: object, **kwargs: object) -> replan.Replanned:
        made = real(*args, **kwargs)  # type: ignore[arg-type]
        if made.line is not None:
            # Another command writes on the run's log: the answer's restart was proposed before it.
            _emit(rig.run_dir)({"rule": "part_make_and_find", "detail": "another command's line"})
        return made

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(replan, "replan_role", then_a_line)
        assert _command(rig, tmp_path, ports) == 0
    ((rule, why),) = _said(rig)
    assert rule == "restart_refused" and "names the digest its dry run printed" in why
    assert len(first.sent) == 1 and _restarts(rig) == []

    second = Endpoint()
    ports = replace(ports, caller=second.caller)
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig)[1:] == [("restart_replan", "re-planned")]
    assert second.sent == []
    assert [text.startswith(ANSWER) for text in _issued(rig, ports)] == [True]


#: Why the harness refuses a call that ran to its end, in the words of the rule's line.
MISCOUNTED = "the restart was refused: the per-message account differs from the binary's own totals"
LOG_CHANGED = (
    "the restart was refused: the run's log changed while the re-plan was made: nothing is written"
)


@pytest.mark.parametrize(
    ("written_meanwhile", "why"),
    [
        pytest.param(False, MISCOUNTED, id="its tokens do not add up"),
        pytest.param(True, LOG_CHANGED, id="the log changed while it ran"),
    ],
)
def test_a_replan_refused_once_it_ended_is_not_said_to_be_cut_off(
    tmp_path: Path, written_meanwhile: bool, why: str
) -> None:
    rig = _level5(tmp_path / "run")

    def another_line() -> None:
        _emit(rig.run_dir)({"rule": "part_make_and_find", "detail": "another command's line"})

    first = RefusedAtItsEnd(meanwhile=another_line if written_meanwhile else None)
    ports = _ports(rig, first)
    assert _command(rig, tmp_path, ports) == 0
    # The binary's whole output is there: the call ended by itself, and is on no line.
    assert (replan.call_dir(rig.run_dir, "s2", 1) / "stdout.jsonl").exists()
    assert len(first.sent) == 1 and _replan_lines(rig) == []
    assert _said(rig) == [("restart_refused", why)] and _restarts(rig) == []

    # No other module was restarted, so that command ended: the next one restarts this one.
    second = Endpoint()
    ports = replace(ports, caller=second.caller)
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig) == [("restart_refused", why), ("restart_replan", NO_RESULT)]
    assert second.sent == []
    assert [text.startswith(SPEC) for text in _issued(rig, ports)] == [True]


def test_a_refused_replan_s_module_restarts_in_the_same_command_where_that_drives_again(
    tmp_path: Path,
) -> None:
    # s2 and s3 each fail every attempt: two modules are owed a restart in one pass.
    rig = _level5(tmp_path / "run", verdicts=["pass", *["fail"] * 10])
    endpoint = RefusedAtItsEnd(answers=[{"spec": ANSWER}] * 2)
    ports = _ports(rig, endpoint)
    assert _command(rig, tmp_path, ports) == 0
    # s2's call is refused and s3 restarts, so the run is driven again; the next pass takes s2.
    assert _said(rig) == [
        ("restart_refused", MISCOUNTED),
        ("restart_replan", "re-planned"),
        ("restart_replan", NO_RESULT),
    ]
    assert [(e.subtask_id, e.number) for e in _restarts(rig)] == [("s3", 1), ("s2", 1)]
    answered, old = _issued(rig, ports)
    assert answered.startswith(ANSWER) and old.startswith(SPEC)
    # One call for each module, and s2's was never made again.
    assert len(endpoint.sent) == 2


def test_a_module_s_second_restart_has_a_replan_of_its_own(tmp_path: Path) -> None:
    # s2 and its successor each fail every attempt, so the module is owed two restarts.
    rig = _level5(tmp_path / "run")
    rig.reviewer.verdicts = ["pass", *["fail"] * 5, "pass", *["fail"] * 5]
    first = KilledInCall(number=2)
    ports = _ports(rig, first)
    with pytest.raises(KeyboardInterrupt):
        _command(rig, tmp_path, ports)
    # The first restart's call, answered and used, spent nothing of the second's, which is a
    # session of its own.
    argvs = [sent["argv"] for sent in first.sent]
    assert len({argv[argv.index("--session-id") + 1] for argv in argvs}) == len(argvs) == 2
    assert _said(rig) == [("restart_replan", "re-planned")]

    # And the second's, cut off, is found under its own number.
    second = Endpoint()
    ports = replace(ports, caller=second.caller)
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig) == [("restart_replan", "re-planned"), ("restart_replan", NO_RESULT)]
    assert second.sent == []
    restarts = _restarts(rig)
    assert [e.number for e in restarts] == [1, 2]
    assert [e.replanned is None for e in restarts] == [False, True]


def test_a_link_where_the_call_s_folder_goes_spends_the_replan_and_is_not_followed(
    tmp_path: Path,
) -> None:
    rig = _level5(tmp_path / "run")
    outside = tmp_path / "outside"
    folder = replan.call_dir(rig.run_dir, "s2", 1)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.symlink_to(outside)
    endpoint = Endpoint()
    ports = _ports(rig, endpoint)
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig) == [("restart_replan", NO_RESULT)]
    assert endpoint.sent == [] and not outside.exists()
    assert [text.startswith(SPEC) for text in _issued(rig, ports)] == [True]


def test_a_cut_off_call_s_credential_is_gone_before_its_module_restarts(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")
    # A call killed outright: its folder and its login file are there, and nothing runs as it.
    login = _login_of_another_process(rig)
    real, there = restart_module.restart_role, []

    def restarting(*args: object, **kwargs: object) -> object:
        there.append(login.exists())
        return real(*args, **kwargs)  # type: ignore[arg-type]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(restart_module, "restart_role", restarting)
        assert _command(rig, tmp_path, _ports(rig, Endpoint())) == 0
    assert there == [False, False], "gone before the dry run, and before the restart"
    assert _said(rig) == [("restart_replan", NO_RESULT)]


def test_a_replan_another_command_is_making_now_is_not_taken_as_cut_off(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")
    # Alive, and no line yet: its folder and login file are there, and it holds the run's lock.
    login = _login_of_another_process(rig)
    endpoint = Endpoint()
    held = os.open(rig.run_dir, os.O_RDONLY | os.O_DIRECTORY)
    log = (rig.run_dir / "events.jsonl").read_bytes()
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(QueueError, match="a command is driving the run"):
            # Its drive finds the run as it stands: a drive of its own would be refused.
            autopilot(
                _args(rig, tmp_path),
                lambda _argv: 0,
                ports=_ports(rig, endpoint),
                sleep=lambda _s: None,
            )
        assert login.exists(), "the call reads it still"
    finally:
        os.close(held)
    # Nothing is written: a line here would have refused the other command's next one.
    assert (rig.run_dir / "events.jsonl").read_bytes() == log
    assert _restarts(rig) == [] and endpoint.sent == []


def _ended_and_owed(rig: Rig, tmp_path: Path, ports: Ports) -> None:
    """End s2 by the rule in the command's one drive, and let a person's drive take that."""
    assert _command(rig, tmp_path, ports, max_drives=1) == EXIT_DRIVES_SPENT
    _main(rig, [])([])  # type: ignore[operator]


def test_a_person_s_own_replan_is_left_for_them_to_confirm(tmp_path: Path) -> None:
    rig = _level5(tmp_path / "run")
    endpoint = Endpoint()
    ports = _ports(rig, endpoint)
    _ended_and_owed(rig, tmp_path, ports)
    store = _store(rig, ports)
    made = _made(rig, store, endpoint)
    assert made.line is not None and made.restart is not None

    # An answer to a person's change is no answer to the rule's: it is neither used nor dropped,
    # by this command or any after it.
    for commands in (1, 2):
        assert _command(rig, tmp_path, ports) == 0
        said = _said(rig)
        assert [rule for rule, _ in said] == ["restart_refused"] * commands
        assert all("made for another change or name" in why for _, why in said)
    assert _restarts(rig) == [] and len(endpoint.sent) == 1
    shown = _restart(rig, store)
    done = _restart(rig, store, dry_run=False, sha256=shown.proposal.sha256)
    assert done.line is not None and done.line.replanned == made.line.seq


@pytest.mark.parametrize(
    ("killed", "said"),
    [
        pytest.param(False, "the re-plan gave no answer", id="it gave no answer"),
        pytest.param(True, NO_RESULT, id="only its folder is left"),
    ],
)
def test_a_person_s_replan_with_no_answer_is_spent_and_the_rule_restarts_the_module(
    tmp_path: Path, killed: bool, said: str
) -> None:
    rig = _level5(tmp_path / "run")
    endpoint = Endpoint(answers=[REFUSED], kill=killed)
    ports = _ports(rig, endpoint)
    _ended_and_owed(rig, tmp_path, ports)
    with pytest.raises(KeyboardInterrupt) if killed else contextlib.nullcontext():
        _made(rig, _store(rig, ports), endpoint)

    # Nothing of it is left to confirm. The restart is the rule's own, and asks no model again.
    assert _command(rig, tmp_path, ports) == 0
    assert _said(rig) == [("restart_replan", said)] and len(endpoint.sent) == 1
    (restarted,) = _restarts(rig)
    assert restarted.by == LEVEL5_BY and restarted.replanned is None
    assert [text.startswith(SPEC) for text in _issued(rig, ports)] == [True]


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
        decide=lambda: ["always more"],  # type: ignore[list-item]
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
