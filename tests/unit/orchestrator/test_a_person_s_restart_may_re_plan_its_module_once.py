"""A person's restart may have the model write the module's specification again, once.

``physgate restart-role --replan`` in three bound steps: a dry run with the run's brief shows the
prompt's digest and a digest of all of it; the call step names that digest, makes the one call
and records its tokens and the ``restart_replanned`` line, with the answer code checked or why
there is none; the confirming step names the second digest and writes the restart, whose
successor's specification is the answer followed by the person's change. The call is made once
per restart of a module, whatever it answered, and never in a measured run. Replay holds the line
to the restart rules and to its own session's tokens, just before it.

The call here is the re-plan's real invoke, its binary's output scripted: the scripted endpoint
the decomposition's own rows use, its stream built in the shape the pinned binary writes.

Also here: the decomposition's first call keeps its prompt and schema bytes, and a successor may
not state again an assumption its predecessor's reviewer rejected.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, FakeMaterial, FakeReviewer, Rig, plan
from orch_helpers import CLEAN_HARNESS, make_config
from test_a_person_restarts_a_module_that_ended_without_a_merge import (
    ACT,
    NOTE,
    SPEC,
    Store,
    _layer,
    _reject,
)
from test_a_run_that_admits_assumptions_states_and_judges_them import (
    SOURCED,
    AssumingGraph,
    JudgingReviewer,
    _judging,
    _payload,
)
from test_every_pair_sharing_an_interface_is_enumerated_from_the_recorded_plan import (
    BOTH,
    INTEGRATED_PROMPT_SHA256,
    INTEGRATED_SCHEMA_SHA256,
)

import physgate.orchestrator.decompose as decompose
import physgate.orchestrator.replan as replan
from physgate import roles
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.credentials import LOGIN_FILE, Credential, write_login
from physgate.orchestrator.events import (
    Decomposed,
    IntegrationGateRan,
    ProposalsChecked,
    RestartReplanned,
    SubtaskRestarted,
    TokensUsed,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, RunStateError
from physgate.orchestrator.plan import Contribution, SystemRequirement
from physgate.orchestrator.replan import Called, answer_problems, cited, replan_role
from physgate.orchestrator.replay import replay
from physgate.orchestrator.restart import HEADING, Outcome, restart_role
from physgate.orchestrator.run_config import ModelStrings, RunConfig
from physgate.orchestrator.stop_signals import credential_places, remove_left_credentials

#: The run's brief: the decomposition's digest of it is the run's.
BRIEF = b"Build a pan-tilt head whose reset line is held high.\n"
BRIEF_SHA256 = hashlib.sha256(BRIEF).hexdigest()
#: The binary the scripted call is made with: its output is the scripted stream.
FAKE = "/nonexistent/claude"
#: The model the stand-in configuration pins for the decomposition, and so for a re-plan.
MODEL = "claude-sonnet-5"
#: What the model answers: the module's specification, written again.
ANSWER = (
    "Hold the reset line high through a 10 kOhm pull-up to the 3.3 V rail.\n\n"
    "## Acceptance criteria\n\n1. The gain is stated with its unit.\n"
)
API_KEY = Credential(mode="api_key", secret="sk-ant-scripted-key")
TOKEN = Credential(mode="subscription", secret="sk-ant-oat-scripted-token")


class ReplanStore(Store):
    """The run branch, as the restart reads it, with no interface contract issued."""

    def contracts(self, commit: str) -> dict[str, str]:
        return {}


def stream(answer: object, *, model: str = MODEL) -> str:
    """The binary's stream for one structured answer, as the pinned binary writes it."""
    message = {
        "type": "assistant",
        "message": {
            "id": "msg_replan_1",
            "model": model,
            "usage": {"input_tokens": 1800, "output_tokens": 420},
            "content": [],
        },
    }
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "terminal_reason": "completed",
        "num_turns": 1,
        "structured_output": answer,
    }
    return "".join(json.dumps(one) + "\n" for one in (message, result))


@dataclass
class Endpoint:
    """The scripted endpoint: each call answers the next of ``answers``, through the real invoke.

    ``kill``: the call is killed while the binary runs, once its credential is on disk.
    """

    answers: list[object] = field(default_factory=lambda: [{"spec": ANSWER}])
    credential: Credential = API_KEY
    kill: bool = False
    sent: list[dict[str, Any]] = field(default_factory=list)

    def caller(self, config: RunConfig) -> Callable[[str, Path, str], Called]:
        def make(prompt: str, workdir: Path, session_id: str) -> Called:
            def ran(argv: list[str], **kwargs: Any) -> tuple[str, int | None, bool]:  # noqa: ANN401
                # The call's spawn and wait (``run_to_end``), its binary's output scripted.
                assert argv[0] == FAKE
                login = workdir / "config" / LOGIN_FILE
                self.sent.append({"argv": argv, "input": kwargs["prompt"], "login": login.exists()})
                if self.kill:
                    raise KeyboardInterrupt
                answer = self.answers[len(self.sent) - 1]
                return stream(answer), 0, False

            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(replan, "claude_binary", lambda: FAKE)
                patch.setattr(replan, "binary_version", lambda binary=None: config.claude_version)
                patch.setattr(replan, "run_to_end", ran)
                patch.setattr(replan, "traffic_refusal", lambda *a, **k: None)
                patch.setattr(replan, "drift", lambda *a, **k: None)
                return replan.invoke(
                    prompt,
                    config=config,
                    workdir=workdir,
                    base_url=None,
                    credential=self.credential,
                    session_id=session_id,
                )

        return make


def _rejected(run_dir: Path, **overrides: Any) -> Rig:
    """s1 and s3 merge; s2 fails its every attempt, escalates, and a person rejects it."""
    run_dir.mkdir(parents=True, exist_ok=True)
    rig = Rig(
        run_dir,
        reviewer=FakeReviewer(verdicts=["pass", *["fail"] * 5, "pass"]),
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={**ACT, "brief_sha256": BRIEF_SHA256, **overrides},
    )
    loop = rig.open()
    loop.start(plan("s1", "s2", "s3"))
    _layer(loop)
    assert loop.run().kind == "done"
    loop.close()
    _reject(run_dir)
    loop = rig.open()
    _layer(loop)
    assert loop.resume().kind == "done"
    assert loop.state.subtasks["s2"].status == "rejected"
    loop.close()
    return rig


def _store(rig: Rig) -> ReplanStore:
    state = replay(read_events(rig.run_dir / "events.jsonl"))
    assert state.run_head is not None
    return ReplanStore(head_at=state.run_head)


def _replan(rig: Rig, store: ReplanStore, endpoint: Endpoint, **kw: Any) -> replan.Replanned:
    args: dict[str, Any] = {
        "store_for": lambda _config: store,
        "subtask": "s2",
        "role": None,
        "note": NOTE,
        "by": "a person",
        "brief": BRIEF,
        "material": FakeMaterial(),
        "dry_run": True,
        "sha256": None,
        "caller": endpoint.caller,
    }
    args.update(kw)
    return replan_role(rig.run_dir, **args)


def _restart(rig: Rig, store: ReplanStore, **kw: Any) -> Outcome:
    args: dict[str, Any] = {
        "store_for": lambda _config: store,
        "subtask": "s2",
        "role": None,
        "note": NOTE,
        "by": "a person",
        "os_user": "person",
        "material": FakeMaterial(),
        "dry_run": True,
        "sha256": None,
        "replan": True,
    }
    args.update(kw)
    return restart_role(rig.run_dir, **args)


def _made(rig: Rig, store: ReplanStore, endpoint: Endpoint) -> replan.Replanned:
    """The re-plan's dry run, then its call under the digest the dry run printed."""
    shown = _replan(rig, store, endpoint)
    return _replan(rig, store, endpoint, dry_run=False, sha256=shown.bound.sha256)


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _lines(rig: Rig) -> list[str]:
    return (rig.run_dir / "events.jsonl").read_text().splitlines()


def _refused(tmp_path: Path, lines: list[str]) -> str:
    """Why replay refuses the log ``lines`` make; fails where it takes them."""
    path = tmp_path / "forged.jsonl"
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(CorruptEventLogError) as caught:
        replay(read_events(path))
    return str(caught.value.context["reason"])


# -- the three steps -----------------------------------------------------------------------------


def test_a_replanned_restart_issues_the_model_s_specification_and_never_asks_again(
    tmp_path: Path,
) -> None:
    rig = _rejected(tmp_path / "run")
    store, endpoint = _store(rig), Endpoint()
    material = FakeMaterial()
    before = _files(rig.run_dir)

    # The dry run reads only: nothing written, no call, no call directory.
    shown = _replan(rig, store, endpoint, material=material)
    assert shown.line is None and endpoint.sent == []
    assert _files(rig.run_dir) == before
    covered = shown.bound.covered()
    assert covered["replan"] == {
        "brief_sha256": BRIEF_SHA256,
        "prompt_sha256": shown.bound.prompt_sha256,
        "prompt_bytes": shown.bound.prompt_bytes,
    }
    # The prompt is held to the canaries whole, and sends the brief, the old specification
    # and the person's change, each quoted as data.
    prompt = material.shown[-1]
    assert hashlib.sha256(prompt.encode()).hexdigest() == shown.bound.prompt_sha256
    for sent in (BRIEF.decode(), SPEC, NOTE):
        assert sent in prompt
    # What the last review found is code's words from its verdict.
    assert "The review's finding: the gain changed silently" in prompt

    with pytest.raises(RunStateError, match="digest"):
        _replan(rig, store, endpoint, dry_run=False, sha256="0" * 64)
    assert endpoint.sent == []

    made = _replan(rig, store, endpoint, dry_run=False, sha256=shown.bound.sha256)
    assert len(endpoint.sent) == 1 and endpoint.sent[0]["input"] == prompt
    assert replan.SCHEMA in endpoint.sent[0]["argv"]
    line = made.line
    assert isinstance(line, RestartReplanned)
    assert (line.subtask_id, line.number, line.spec, line.cause) == ("s2", 1, ANSWER, None)
    assert line.proposal_sha256 == shown.bound.sha256 and line.brief_sha256 == BRIEF_SHA256
    assert line.prompt_sha256 == shown.bound.prompt_sha256 and line.model == MODEL
    workdir = replan.call_dir(rig.run_dir, "s2", 1)
    written = (workdir / "stdout.jsonl").read_bytes()
    assert line.stream_seal.sha256 == hashlib.sha256(written).hexdigest()
    # Its tokens stand just before it, under its own session.
    events = read_events(rig.run_dir / "events.jsonl")
    spent = events[-2]
    assert isinstance(spent, TokensUsed) and events[-1] == line
    assert spent.attribution == f"decomposition:{line.session_id}"
    assert TokenAccount.from_events(events).decomposition_invocations() == 1
    assert made.difference is not None and "+Hold the reset line high" in made.difference
    assert made.restart is not None and made.restart.replanned == line.seq

    # Never asked again: a second call for this restart is refused before any call.
    for _ in range(2):
        with pytest.raises(RunStateError, match="made once"):
            _replan(rig, store, endpoint)
    assert len(endpoint.sent) == 1

    # The confirming step's dry run gives the digest the call step printed; the restart then
    # issues the answer, the person's change below it.
    confirmed = _restart(rig, store)
    assert confirmed.proposal.sha256 == made.restart.sha256
    with pytest.raises(RunStateError, match="digest"):
        _restart(rig, store, dry_run=False, sha256=shown.bound.sha256)
    done = _restart(rig, store, dry_run=False, sha256=made.restart.sha256)
    restarted = done.line
    assert isinstance(restarted, SubtaskRestarted) and restarted.replanned == line.seq
    issued = store.files[restarted.commit][confirmed.proposal.spec_path]
    assert issued.startswith(ANSWER) and not issued.startswith(SPEC)
    assert HEADING in issued and json.dumps(NOTE) in issued
    assert hashlib.sha256(issued.encode()).hexdigest() == restarted.spec_sha256

    loop = rig.open()
    _layer(loop)
    calls = len(rig.dispatcher.requests)
    assert loop.resume().kind == "done"
    request = rig.dispatcher.requests[calls]
    assert request.subtask_id == restarted.successor and request.spec_commit == restarted.commit
    assert isinstance(loop.state.integration, IntegrationGateRan)
    loop.close()
    assert len(endpoint.sent) == 1


def test_a_replan_s_session_id_is_a_uuid_with_its_dashes(tmp_path: Path) -> None:
    # Given the bare digits, the binary exits before a turn and says so on standard error alone
    # (measured on 2.1.272, 2.1.301 and 2.1.322), and the restart's one re-plan is spent. The
    # scripted endpoint stands in for the binary, so the form is held here.
    rig = _rejected(tmp_path / "run")
    endpoint = Endpoint()
    line = _made(rig, _store(rig), endpoint).line
    argv = endpoint.sent[0]["argv"]
    given = argv[argv.index("--session-id") + 1]
    dashed = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
    assert re.fullmatch(dashed, given), given
    # The line names the session the call was made as.
    assert line is not None and line.session_id == given


def test_a_replan_is_refused_in_a_measured_run(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    store, endpoint = _store(rig), Endpoint()
    made = _made(rig, store, endpoint)
    assert made.line is not None
    lines = _lines(rig)

    # A measured run's first line carries no restart allowance: the re-plan's line is refused.
    first = json.loads(lines[0])
    first.pop("restarts")
    assert "allows no restart" in _refused(tmp_path, [json.dumps(first), *lines[1:]])

    # And the command refuses a run whose configuration is measured, before any call.
    other = _rejected(tmp_path / "measured")
    config = json.loads((other.run_dir / "run.json").read_text())
    clean = CLEAN_HARNESS.model_dump(mode="json")
    measured = {**config, "reportable": True, "harness": clean}
    (other.run_dir / "run.json").write_text(json.dumps(measured))
    with pytest.raises(RunStateError, match="measured run"):
        _replan(other, _store(other), endpoint)
    assert len(endpoint.sent) == 1


# -- what code refuses of an answer ------------------------------------------------------------


def test_a_replan_that_drops_a_criterion_integration_cites_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The criterion numbers of a module the system's requirements cite, read from the record.
    decomposed = Decomposed.model_construct(  # type: ignore[call-arg]
        system_requirements=(
            SystemRequirement(
                requirement="2",
                contributing=(
                    Contribution(module="mechanical", criterion="2"),
                    Contribution(module="control", criterion="1"),
                ),
            ),
            SystemRequirement(
                requirement="3", contributing=(Contribution(module="mechanical", criterion="1"),)
            ),
        )
    )
    assert cited([decomposed], "mechanical") == ("1", "2")
    two = "## Acceptance criteria\n\n1. One.\n2. Two.\n"
    one = "## Acceptance criteria\n\n1. One.\n"
    assert answer_problems(two, old=two, with_change=two, criteria=("1", "2"), nodes=()) == []
    (why,) = answer_problems(one, old=two, with_change=one, criteria=("1", "2"), nodes=())
    assert "criterion 2" in why

    # Through the command: the call is spent, its line says why, and the restart goes on only
    # without a re-plan.
    monkeypatch.setattr(replan, "cited", lambda events, name: ("1", "2"))
    rig = _rejected(tmp_path / "run")
    store, endpoint = _store(rig), Endpoint()
    made = _made(rig, store, endpoint)
    line = made.line
    assert line is not None and line.spec is None and made.restart is None
    assert line.cause == "answer_refused" and "criterion 2" in (line.detail or "")
    with pytest.raises(RunStateError, match="spent without an answer"):
        _restart(rig, store)
    assert _restart(rig, store, replan=False).line is None


def test_a_replan_answer_holds_no_interface(tmp_path: Path) -> None:
    # The schema asks for one specification and nothing else.
    schema = json.loads(replan.SCHEMA)
    assert schema["required"] == ["spec"] and list(schema["properties"]) == ["spec"]
    assert schema["additionalProperties"] is False

    node = {"id": "power.bus", "kind": "interface", "quantities": {}}
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    endpoint = Endpoint(answers=[{"spec": ANSWER, "interface_nodes": [node]}])
    line = _made(rig, store, endpoint).line
    assert line is not None and line.spec is None and line.cause == "invalid_answer"
    # The answer's own words are never repeated in the record.
    assert "power.bus" not in (rig.run_dir / "events.jsonl").read_text()

    # And an answer that drops an interface node the old specification names is refused.
    old = "Drive power.bus at 12 V.\n"
    (why,) = answer_problems(
        "Drive it.\n", old=old, with_change="x", criteria=(), nodes=["power.bus"]
    )
    assert "power.bus" in why
    assert answer_problems(old, old=old, with_change="x", criteria=(), nodes=["power.bus"]) == []
    # The heading the person's change is added under is code's alone.
    forged = f"{ANSWER}\n{HEADING}\n\nAnything.\n"
    (why,) = answer_problems(forged, old=SPEC, with_change=forged, criteria=(), nodes=())
    assert "heading" in why


# -- replay ------------------------------------------------------------------------------------


def test_a_replan_line_without_its_session_s_tokens_is_refused(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    made = _made(rig, store, Endpoint())
    assert made.line is not None
    lines = _lines(rig)
    tokens, line = json.loads(lines[-2]), json.loads(lines[-1])
    assert tokens["kind"] == "tokens_used" and line["kind"] == "restart_replanned"
    replay(read_events(rig.run_dir / "events.jsonl"))

    # Without its tokens: refused.
    alone = [*lines[:-2], json.dumps(line | {"seq": tokens["seq"]})]
    assert "follows the tokens its call spent" in _refused(tmp_path, alone)
    # Another session's tokens before it: refused.
    other = json.dumps(tokens | {"attribution": "decomposition:another"})
    assert "spends just before its line" in _refused(tmp_path, [*lines[:-2], other, lines[-1]])
    # Its session spent elsewhere in the log too, a line of another kind between: refused.
    layer = next(json.loads(one) for one in lines if json.loads(one)["kind"] == "os_layer_checked")
    n = tokens["seq"]
    shifted = [
        *lines[:-2],
        json.dumps(tokens | {"message_id": "msg_earlier"}),
        json.dumps(layer | {"seq": n + 1}),
        json.dumps(tokens | {"seq": n + 2}),
        json.dumps(line | {"seq": n + 3}),
    ]
    assert "spends just before its line" in _refused(tmp_path, shifted)

    # A late decomposition token line no re-plan follows reads as it always did.
    late = [*lines[:-2], json.dumps(tokens | {"attribution": "decomposition:late"})]
    path = tmp_path / "late.jsonl"
    path.write_text("\n".join(late) + "\n")
    replay(read_events(path))


def test_a_second_replan_for_one_restart_is_refused(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    # A call that gave no answer spends the restart's re-plan all the same.
    endpoint = Endpoint(answers=[{"spec": ANSWER, "extra": 1}, {"spec": ANSWER}])
    first = _made(rig, store, endpoint).line
    assert first is not None and first.cause == "invalid_answer"
    with pytest.raises(RunStateError, match="made once"):
        _replan(rig, store, endpoint)
    assert len(endpoint.sent) == 1

    # Replay refuses a second line for the same restart, its own tokens before it.
    lines = _lines(rig)
    tokens, line = json.loads(lines[-2]), json.loads(lines[-1])
    n = line["seq"] + 1
    again = [
        *lines,
        json.dumps(tokens | {"seq": n, "attribution": "decomposition:second"}),
        json.dumps(line | {"seq": n + 1, "session_id": "second"}),
    ]
    assert "re-planned once" in _refused(tmp_path, again)

    # A call killed before its line was written spends it too: its directory is there.
    other = _rejected(tmp_path / "killed")
    killed = Endpoint(kill=True)
    with pytest.raises(KeyboardInterrupt):
        _made(other, _store(other), killed)
    assert replan.call_dir(other.run_dir, "s2", 1).is_dir()
    with pytest.raises(RunStateError, match="spends it"):
        _replan(other, _store(other), Endpoint())


def test_a_restart_names_the_digest_of_the_replanned_specification(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run")
    store = _store(rig)
    made = _made(rig, store, Endpoint())
    assert made.line is not None and made.restart is not None
    # The restart's digest covers the answer's: another answer is another restart.
    covered = made.restart.covered()
    assert covered["replanned"] == made.line.seq
    assert covered["replanned_sha256"] == hashlib.sha256(ANSWER.encode()).hexdigest()
    # A restart without a re-plan covers what it always covered.
    plain = _restart(rig, store, replan=False).proposal.covered()
    assert "replanned" not in plain and "replanned_sha256" not in plain

    done = _restart(rig, store, dry_run=False, sha256=made.restart.sha256).line
    assert done is not None
    lines = _lines(rig)
    restart = json.loads(lines[-1])
    assert restart["replanned"] == made.line.seq
    issued = store.files[done.commit][done.spec_path]
    assert restart["spec_sha256"] == hashlib.sha256(issued.encode()).hexdigest()
    assert issued.startswith(ANSWER)

    # Replay holds the name to the re-plan of this restart, one that answered: its tokens' line,
    # or the restart's own, is none.
    for wrong in (made.line.seq - 1, made.line.seq + 1):
        forged = [*lines[:-1], json.dumps(restart | {"replanned": wrong})]
        assert "re-plan of its own restart" in _refused(tmp_path, forged)
    # A plain restart's line keeps its bytes: no field is written for it.
    other = _rejected(tmp_path / "plain")
    plain_store = _store(other)
    proposal = _restart(other, plain_store, replan=False).proposal
    _restart(other, plain_store, replan=False, dry_run=False, sha256=proposal.sha256)
    assert "replanned" not in json.loads(_lines(other)[-1])


# -- what the slice leaves as it was -----------------------------------------------------------


@pytest.mark.usefixtures("no_law_table")
@pytest.mark.parametrize("run_roles", [("control", "firmware", "integration"), BOTH])
def test_the_first_call_s_prompt_and_schema_keep_their_bytes(
    tmp_path: Path, run_roles: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The register and the law table as the pins were taken: sizing as it will stand once it
    # ships, and no law promoted.
    monkeypatch.setitem(roles.ROLES, roles.SIZING.name, roles.SIZING)
    brief = "Build a robot."
    # The bytes the template and the schema gave before re-plans existed.
    prompt = decompose.prompt_for(brief, run_roles)
    assert hashlib.sha256(prompt.encode()).hexdigest() == INTEGRATED_PROMPT_SHA256[run_roles]
    schema = decompose.plan_schema(run_roles)
    assert hashlib.sha256(schema.encode()).hexdigest() == INTEGRATED_SCHEMA_SHA256

    # And what the first call sends is those bytes: the prompt on stdin, the schema in argv.
    config = make_config(
        models=ModelStrings(
            decomposition=MODEL,
            roles=dict.fromkeys(run_roles, MODEL),
            reviewers=dict.fromkeys(run_roles, "claude-opus-5-5"),
        )
    )
    sent: list[dict[str, Any]] = []
    real_run = subprocess.run

    def ran(argv: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        if isinstance(argv, list) and argv and argv[0] == FAKE:
            sent.append({"argv": argv, "input": kwargs["input"]})
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")
        return real_run(argv, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(decompose, "claude_binary", lambda: FAKE)
        patch.setattr(decompose, "binary_version", lambda binary=None: config.claude_version)
        patch.setattr(subprocess, "run", ran)
        patch.setattr(decompose, "traffic_refusal", lambda *a, **k: None)
        patch.setattr(decompose, "drift", lambda *a, **k: None)
        decompose.call(
            brief, config=config, workdir=tmp_path / "call", base_url=None, credential=API_KEY
        )
    (one,) = sent
    assert one["input"] == prompt
    argv = one["argv"]
    assert argv[argv.index("--json-schema") + 1] == decompose.plan_schema(run_roles, brief)
    assert hashlib.sha256(argv[argv.index("--json-schema") + 1].encode()).hexdigest() == (
        INTEGRATED_SCHEMA_SHA256
    )
    # The re-plan's schema is its own, and is never the plan's.
    assert schema != replan.SCHEMA


def test_a_killed_replan_call_leaves_no_credential(tmp_path: Path) -> None:
    rig = _rejected(tmp_path / "run", auth="subscription")
    killed = Endpoint(credential=TOKEN, kill=True)
    with pytest.raises(KeyboardInterrupt):
        _made(rig, _store(rig), killed)
    (call,) = killed.sent
    assert call["login"], "the call ran with its login on disk"
    workdir = replan.call_dir(rig.run_dir, "s2", 1)
    assert not (workdir / "config" / LOGIN_FILE).exists()
    assert TOKEN.secret not in "".join(
        p.read_text(errors="replace") for p in rig.run_dir.rglob("*") if p.is_file()
    )

    # A process killed outright leaves the file: the next command's sweep finds the re-plan's
    # directory beside the decomposition's rounds, and removes it.
    write_login(workdir / "config", TOKEN.secret, place="plan_call")
    found = {site.config for site in credential_places(rig.run_dir)}
    assert workdir / "config" in found
    assert remove_left_credentials(rig.run_dir) != ()
    assert not (workdir / "config" / LOGIN_FILE).exists()


# -- an assumption its predecessor's reviewer rejected -------------------------------------------


@dataclass
class ChainGraph(AssumingGraph):
    """A graph whose s2 states one assumption every attempt, and whose successor states it first.

    s0 assumes nothing; the successor's later attempts state a sourced value in its place.
    """

    by: dict[str, list[str]] = field(default_factory=dict)

    def proposals(self, subtask_id: str, attempt_commit: str, role: str) -> list[dict[str, Any]]:
        own = self.by.setdefault(subtask_id, [])
        if attempt_commit not in own:
            own.append(attempt_commit)
        if subtask_id == "s0":
            return []
        if subtask_id == "s2" or own.index(attempt_commit) == 0:
            return [_payload()]
        return [_payload(SOURCED, 0.1)]


def test_a_successor_may_not_state_an_assumption_its_predecessor_s_reviewer_rejected(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    graph = ChainGraph()
    # Review 1 passes s0; review 2 rejects s2's assumption; review 3 accepts the successor's
    # sourced one. Without the chain, the successor's first attempt would reach review 3 with the
    # assumption already rejected, and merge on it.
    reviewer = JudgingReviewer(judge={2: _judging("rejected", 2), 3: _judging("accepted", 3)})
    rig = Rig(
        run_dir,
        reviewer=reviewer,
        diff=graph,
        dispatcher=FakeDispatcher(trajectories=run_dir / "sessions"),
        config_overrides={**ACT, "harness": CLEAN_HARNESS, "assumptions": "on"},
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
    assert loop.state.subtasks["s2"].status == "rejected"
    loop.close()

    store = _store(rig)
    proposal = _restart(rig, store, replan=False).proposal
    _restart(rig, store, replan=False, dry_run=False, sha256=proposal.sha256)
    loop = rig.open()
    _layer(loop)
    loop.resume()
    successor = loop.state.subtasks[proposal.successor]
    loop.close()
    events = read_events(run_dir / "events.jsonl")
    checks = [
        e for e in events if isinstance(e, ProposalsChecked) and e.subtask_id == proposal.successor
    ]
    assert [c.refused_by for c in checks][:2] == ["assumption", None]
    assert "stated again as a review rejected it" in (checks[0].reason or "")
    assert successor.status == "done"
    assert len(reviewer.seen) == 3
    replay(events)


# -- the command line --------------------------------------------------------------------------


def test_the_command_takes_a_brief_only_with_replan_and_refuses_another_brief(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import argparse

    from physgate.orchestrator.cli import add_parsers

    rig = _rejected(tmp_path / "run")
    other = tmp_path / "other-brief.md"
    other.write_bytes(BRIEF + b"and something else\n")
    top = argparse.ArgumentParser()
    add_parsers(top.add_subparsers(dest="cmd"))
    common = ["restart-role", "--run-dir", str(rig.run_dir), "--target", str(tmp_path)]
    common += ["--subtask", "s2", "--note", NOTE, "--by", "a person", "--dry-run"]
    before = _files(rig.run_dir)

    alone = top.parse_args([*common, "--brief", str(other)])
    assert alone.func(alone) == 2
    assert "only with --replan" in capsys.readouterr().err

    wrong = top.parse_args([*common, "--replan", "--brief", str(other)])
    assert wrong.func(wrong) == 2
    assert "brief" in json.loads(capsys.readouterr().err)["error"]
    assert _files(rig.run_dir) == before
