"""A re-plan's restart is bound to its change and name, refuses a blank answer, and is priced.

The confirming step and replay hold the restart to the person and the change its re-plan was made
for. A run with a re-plan is priced call by call: the re-plan's stream, in its own directory, is
found by the seal its line recorded. Also here: what is refused before the call and what code
refuses of an answer, where a re-plan's line may stand, and that a rejected assumption of a
module's last attempt reaches the re-plan's prompt and its successor.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, FakeMaterial, FakeReviewer, KilledError, Rig, plan
from orch_helpers import CLEAN_HARNESS
from test_a_person_restarts_a_module_that_ended_without_a_merge import ACT, _layer, _reject
from test_a_person_s_restart_may_re_plan_its_module_once import (
    ANSWER,
    BRIEF_SHA256,
    MODEL,
    Endpoint,
    _lines,
    _made,
    _refused,
    _rejected,
    _replan,
    _restart,
    _store,
    stream,
)
from test_a_run_that_admits_assumptions_states_and_judges_them import (
    ID,
    SOURCED,
    AssumingGraph,
    JudgingReviewer,
    _judging,
    _payload,
)

import physgate.orchestrator.replan as replan
from physgate.evaluation.observe.calls import run_calls, stream_seals
from physgate.evaluation.observe.rerun import _restarted
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.budget import REPAIR_BUDGET
from physgate.orchestrator.credentials import LOGIN_FILE
from physgate.orchestrator.decompose import SPEC_MAX_CHARS
from physgate.orchestrator.design_rounds import decomposition_streams
from physgate.orchestrator.events import ProposalsChecked, RestartReplanned, read_events
from physgate.orchestrator.exceptions import RunStateError
from physgate.orchestrator.replay import replay
from physgate.orchestrator.stop_signals import credential_places

#: Where the scripted endpoint takes its stream from.
STREAM = "test_a_person_s_restart_may_re_plan_its_module_once.stream"


class SessionEndpoint(Endpoint):
    """The scripted endpoint, its stream's result naming the call's session as the binary's does."""

    def caller(self, config: Any) -> Any:  # noqa: ANN401
        made = super().caller(config)

        def make(prompt: str, workdir: Path, session_id: str) -> replan.Called:
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(
                    STREAM,
                    lambda answer, **kw: stream(answer, **kw).replace(
                        '"type": "result",',
                        f'"type": "result", "session_id": "{session_id}",',
                    ),
                )
                return made(prompt, workdir, session_id)

        return make


# -- bound to its change and its name ------------------------------------------------------------


@pytest.mark.parametrize(("note", "by"), [("Another change.", "a person"), (None, "another")])
def test_the_confirming_step_is_refused_for_another_change_or_name(
    tmp_path: Path, note: str | None, by: str
) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    made = _made(rig, store, Endpoint())
    assert made.restart is not None
    other: dict[str, Any] = {"by": by} | ({} if note is None else {"note": note})
    with pytest.raises(RunStateError, match="another change or name"):
        _restart(rig, store, **other)

    # Replay holds the restart's line to the same two.
    done = _restart(rig, store, dry_run=False, sha256=made.restart.sha256)
    assert done.line is not None
    lines = _lines(rig)
    forged = json.loads(lines[-1]) | {"by": by}
    if note is not None:
        forged |= {"note": note, "note_sha256": hashlib.sha256(note.encode()).hexdigest()}
    assert "re-plan of its own restart" in _refused(tmp_path, [*lines[:-1], json.dumps(forged)])


# -- what is refused before the call, and of an answer -------------------------------------------


@pytest.mark.parametrize("blank", [" ", "\n\n", "\t \n"])
def test_a_blank_answer_is_refused_and_spends_the_call(tmp_path: Path, blank: str) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    made = _made(rig, store, Endpoint(answers=[{"spec": blank}]))
    assert made.line is not None and made.line.spec is None
    assert made.line.cause == "answer_refused" and "blank" in (made.line.detail or "")
    assert replan.answer_problems(blank, old="x", with_change="x", criteria=(), nodes=()) == [
        "it is blank"
    ]


def test_no_replan_while_the_run_branch_cannot_be_moved(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    store, endpoint = _store(rig), Endpoint()
    store.blocked = "the run's integration worktree has changes no commit holds"
    with pytest.raises(RunStateError, match="cannot be moved"):
        _replan(rig, store, endpoint)
    assert endpoint.sent == []


def test_a_prompt_that_shows_material_is_never_sent(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    endpoint = Endpoint()
    material = FakeMaterial(held_out=("pan-tilt head",))
    with pytest.raises(RunStateError, match="prompt shows material"):
        _replan(rig, _store(rig), endpoint, material=material)
    assert endpoint.sent == [] and not replan.call_dir(rig.run_dir, "s2", 1).exists()


@pytest.mark.parametrize(
    ("answer", "model", "cause", "said"),
    [
        (ANSWER + "MARKER-77\n", MODEL, "material_seen", "held_out"),
        (ANSWER + "x" * SPEC_MAX_CHARS, MODEL, "answer_refused", "characters"),
        (ANSWER, "claude-other-model", "model_mismatch", "claude-other-model"),
    ],
)
def test_an_answer_code_refuses_spends_the_call(
    tmp_path: Path, answer: str, model: str, cause: str, said: str
) -> None:
    rig = _rejected(tmp_path / "run")
    endpoint = Endpoint(answers=[{"spec": answer}])
    material = FakeMaterial(held_out=("MARKER-77",))
    store = _store(rig)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(STREAM, lambda a, **kw: stream(a, model=model))
        shown = _replan(rig, store, endpoint, material=material)
        made = _replan(
            rig, store, endpoint, material=material, dry_run=False, sha256=shown.bound.sha256
        )
    line = made.line
    assert line is not None and line.spec is None and made.restart is None
    assert line.cause == cause and said in (line.detail or "")
    assert "MARKER-77" not in (rig.run_dir / "events.jsonl").read_text()


# -- the line and its place in the log -----------------------------------------------------------


def test_replay_refuses_a_restart_naming_a_spent_replan_or_a_replan_out_of_place(
    tmp_path: Path,
) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    made = _made(rig, store, Endpoint())
    assert made.restart is not None and made.line is not None
    done = _restart(rig, store, dry_run=False, sha256=made.restart.sha256)
    assert done.line is not None
    lines = _lines(rig)
    at = next(i for i, raw in enumerate(lines) if json.loads(raw)["kind"] == "restart_replanned")
    spent = json.loads(lines[at])
    for key in ("spec", "spec_sha256"):
        spent.pop(key)
    spent |= {"cause": "answer_refused", "detail": "it is blank"}
    forged = [*lines[:at], json.dumps(spent), *lines[at + 1 :]]
    assert "one that gave an answer" in _refused(tmp_path, forged)
    second = json.loads(lines[at]) | {"number": 2}
    assert "number" in _refused(tmp_path, [*lines[:at], json.dumps(second)])


def test_replay_refuses_a_replan_while_another_module_s_attempt_is_half_judged(
    tmp_path: Path,
) -> None:
    # s2 fails every attempt and goes to a person; the process is killed in s3's first session.
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    rig = Rig(
        run_dir,
        reviewer=FakeReviewer(verdicts=["pass", *["fail"] * REPAIR_BUDGET, "fail"]),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={**ACT, "brief_sha256": BRIEF_SHA256},
    )
    rig.dispatcher.kill_on = REPAIR_BUDGET + 2
    loop = rig.open()
    loop.start(plan("s1", "s2", "s3"))
    _layer(loop)
    with pytest.raises(KilledError):
        loop.run()
    loop.close()
    _reject(run_dir)
    # The next process takes the reject first; then the review rejects s3's first attempt.
    rig.dispatcher.kill_on = None
    loop = rig.open()
    _layer(loop)
    assert loop.resume().kind == "done"
    loop.close()
    lines = _lines(rig)
    n = 1 + next(
        i
        for i, one in enumerate(map(json.loads, lines))
        if (one["kind"], one.get("subtask_id")) == ("attempt_rejected", "s3")
    )
    # Cut there, s3's attempt is neither left interrupted nor answered: no place for a restart.
    state = replay(read_events(run_dir / "events.jsonl")[:n])
    assert state.subtasks["s2"].status == "rejected" and state.interrupted() is None

    # A re-plan of s2 another run took at its end, put here: its tokens, then its line.
    other = _rejected(tmp_path / "other")
    _made(other, _store(other), Endpoint())
    tokens, line = (json.loads(one) for one in _lines(other)[-2:])
    forged = [*lines[:n], json.dumps(tokens | {"seq": n}), json.dumps(line | {"seq": n + 1})]
    assert "no attempt is in progress" in _refused(tmp_path, forged)


def test_a_replan_line_holds_its_answer_s_digest_and_a_cause_only_in_words(
    tmp_path: Path,
) -> None:
    rig = _rejected(tmp_path / "run")
    line = _made(rig, _store(rig), Endpoint()).line
    assert line is not None
    raw = line.model_dump(mode="json")
    with pytest.raises(ValueError, match="answer digest"):
        RestartReplanned.model_validate({**raw, "spec_sha256": "0" * 64})
    with pytest.raises(ValueError, match="said in words"):
        RestartReplanned.model_validate(
            {**raw, "spec": None, "spec_sha256": None, "cause": "answer_refused"}
        )


# -- its readers ---------------------------------------------------------------------------------


def test_a_run_with_a_replan_is_priced_call_by_call(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    made = _made(rig, _store(rig), SessionEndpoint())
    line = made.line
    assert line is not None and line.spec == ANSWER
    # The first call's stream, where the decomposition leaves it.
    top = rig.run_dir / "decomposition"
    (top / "stdout.jsonl").write_text(
        json.dumps({"type": "result", "session_id": "first", "total_cost_usd": 0.5}) + "\n"
    )
    events = read_events(rig.run_dir / "events.jsonl")
    seals = stream_seals(events)
    assert seals[line.session_id] == line.stream_seal
    own = f"decomposition:{line.session_id}"
    calls = run_calls(rig.run_dir, [own, "decomposition:first"], seals=seals)
    assert calls[own].session_id == line.session_id and not calls[own].seal_broken
    assert calls["decomposition:first"].binary_usd is not None
    assert own in TokenAccount.from_events(events).by_attribution()

    # A re-plan's stream rewritten since is named as one whose seal broke.
    stdout = replan.call_dir(rig.run_dir, "s2", 1) / "stdout.jsonl"
    stdout.write_bytes(stdout.read_bytes() + b"\n")
    assert run_calls(rig.run_dir, [own], seals=seals)[own].seal_broken


def test_a_replan_call_with_no_result_is_unread_not_tampered(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    with pytest.MonkeyPatch.context() as patch:
        # The stream ends before the binary's result.
        patch.setattr(STREAM, lambda a, **kw: stream(a).splitlines(keepends=True)[0])
        line = _made(rig, store, Endpoint()).line
    assert line is not None and line.cause == "no_result"
    (rig.run_dir / "decomposition" / "stdout.jsonl").write_text(
        json.dumps({"type": "result", "session_id": "first"}) + "\n"
    )
    events = read_events(rig.run_dir / "events.jsonl")
    own = f"decomposition:{line.session_id}"
    assert own in TokenAccount.from_events(events).by_attribution()
    assert own not in run_calls(rig.run_dir, [own], seals=stream_seals(events))


def test_a_replan_s_stream_is_named_among_the_decomposition_s_and_its_turns_recorded(
    tmp_path: Path,
) -> None:
    rig = _rejected(tmp_path / "run")
    line = _made(rig, _store(rig), Endpoint()).line
    assert line is not None and line.num_turns == 1
    named = decomposition_streams(read_events(rig.run_dir / "events.jsonl"))
    assert "decomposition/restart-s2-1/stdout.jsonl" in named
    assert (rig.run_dir / "decomposition/restart-s2-1/stdout.jsonl").is_file()


def test_a_planted_link_named_as_a_replan_directory_is_never_followed(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    _made(rig, _store(rig), Endpoint())
    outside = tmp_path / "outside"
    (outside / "config").mkdir(parents=True)
    (outside / "config" / LOGIN_FILE).write_text("not the run's")
    (rig.run_dir / "decomposition" / "restart-planted-1").symlink_to(outside)
    found = {site.config for site in credential_places(rig.run_dir)}
    assert replan.call_dir(rig.run_dir, "s2", 1) / "config" in found
    assert not any("restart-planted-1" in str(place) for place in found)
    # Nor is a stream beneath it read as a call's.
    result = {"type": "result", "session_id": "planted", "total_cost_usd": 0.5}
    (outside / "stdout.jsonl").write_text(json.dumps(result) + "\n")
    assert run_calls(rig.run_dir, ["decomposition:planted"], seals={}) == {}


def test_a_run_with_a_replan_and_no_restart_is_not_rerun(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    log = rig.run_dir / "events.jsonl"
    assert not _restarted(log)
    _made(rig, _store(rig), Endpoint())
    assert _restarted(log)


# -- an assumption the module's last attempt stated ----------------------------------------------


@dataclass
class LastGraph(AssumingGraph):
    """A graph whose s2 states an assumption at its last attempt alone; its successor at once.

    s0 assumes nothing; the successor's later attempts state a sourced value in its place.
    """

    by: dict[str, list[str]] = field(default_factory=dict)

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        own = self.by.setdefault(subtask_id, [])
        if attempt_commit not in own:
            own.append(attempt_commit)
        n = own.index(attempt_commit)
        if subtask_id == "s0" or (subtask_id == "s2" and n < REPAIR_BUDGET - 1):
            return []
        if subtask_id == "s2" or n == 0:
            return [_payload()]
        return [_payload(SOURCED, 0.1)]


def test_an_assumption_the_last_attempt_s_review_rejected_reaches_the_prompt_and_the_successor(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    # Review 1 passes s0; the next REPAIR_BUDGET - 1 fail s2 for its gain; the review of its last
    # attempt rejects its assumption; the one after accepts the successor's sourced one.
    rig = Rig(
        run_dir,
        reviewer=JudgingReviewer(
            verdicts=["pass", *["fail"] * (REPAIR_BUDGET - 1)],
            judge={
                REPAIR_BUDGET + 1: _judging("rejected", REPAIR_BUDGET + 1),
                REPAIR_BUDGET + 2: _judging("accepted", REPAIR_BUDGET + 2),
            },
        ),
        diff=LastGraph(),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={
            **ACT,
            "harness": CLEAN_HARNESS,
            "assumptions": "on",
            "brief_sha256": BRIEF_SHA256,
        },
    )
    loop = rig.open()
    loop.start(plan("s0", "s2"))
    _layer(loop)
    loop.run()
    loop.close()
    _reject(run_dir)
    loop = rig.open()
    _layer(loop)
    loop.resume()
    s2 = loop.state.subtasks["s2"]
    assert s2.status == "rejected"
    assert [len(a.assumptions) for a in s2.attempts] == [0] * (REPAIR_BUDGET - 1) + [1]
    loop.close()

    store, material = _store(rig), FakeMaterial()
    _replan(rig, store, Endpoint(), material=material)
    assert f"{ID} = 0.1 A (basis: conservative_bound)" in material.shown[-1]

    proposal = _restart(rig, store, replan=False).proposal
    _restart(rig, store, replan=False, dry_run=False, sha256=proposal.sha256)
    loop = rig.open()
    _layer(loop)
    loop.resume()
    assert loop.state.subtasks[proposal.successor].status == "done"
    loop.close()
    checks = [
        e
        for e in read_events(run_dir / "events.jsonl")
        if isinstance(e, ProposalsChecked) and e.subtask_id == proposal.successor
    ]
    assert [c.refused_by for c in checks][:2] == ["assumption", None]
