"""The run's one model call, through the real binary against the scripted endpoint.

Criterion: ``decompose`` makes exactly one model call, writes at least one interface
node and one ledger line per subtask, and a second run with the same seed and
pinned model produces the same ledger ids. Counted at the endpoint as well as in
the account, because a call is one invocation and the binary could have sent more
than one request inside it.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from git_rig import config, recorded_version, run_params, target_repo
from knowledge_fixture import build_fixture_library
from scripted_endpoint import (  # noqa: E402
    DUMMY_KEY,
    DUMMY_OAUTH_TOKEN,
    Script,
    serving,
    text,
    tool,
)

from physgate.orchestrator.accounting import TokenAccount  # noqa: E402
from physgate.orchestrator.canaries import CanaryCheck  # noqa: E402
from physgate.orchestrator.credentials import Credential  # noqa: E402
from physgate.orchestrator.decompose import call, start_run  # noqa: E402
from physgate.orchestrator.design_rounds import decompose_in_rounds  # noqa: E402
from physgate.orchestrator.events import (  # noqa: E402
    Decomposed,
    DecompositionRetried,
    Halted,
    TokensUsed,
    read_events,
)
from physgate.orchestrator.exceptions import PlanRefusedError  # noqa: E402
from physgate.orchestrator.git import head_of  # noqa: E402
from physgate.state.store import Store  # noqa: E402
from physgate.state.task_ledger import TaskLedger  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (os.environ.get("PHYSGATE_CLAUDE_BIN") or shutil.which("claude")),
        reason="no Claude Code binary on this machine",
    ),
]

NODE: dict[str, Any] = {
    "id": "power.bus",
    "kind": "interface",
    "domain": "electrical",
    "owner_role": "electrical",
    "quantities": {
        "voltage": {"value": 12, "unit": "V", "source": "brief", "written_by": "electrical"}
    },
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": "sha256:0",
    "updated": "2026-09-26T00:00:00Z",
}
PLAN: dict[str, Any] = {
    "modules": [
        {
            "name": "power",
            "role": "electrical",
            "module_dir": "modules/power",
            "spec": "Size the supply.",
        },
        {
            "name": "drive",
            "role": "electrical",
            "module_dir": "modules/drive",
            "spec": "Drive the motors.",
        },
    ],
    "interface_nodes": [NODE],
}


def decompose_once(
    root: Path,
    seed: int,
    steps: list[dict[str, Any]],
    answer_as: str | None = None,
    credential: Credential | None = None,
) -> tuple[Any, Any, Path]:
    repo = target_repo(root)
    cfg = config().model_copy(update={"seed": seed, "target_head": head_of(repo, "master")})
    with serving(Script(main=steps, answer_as=answer_as)) as (api, url):
        outcome = call(
            "Build a self-balancing robot.",
            config=cfg,
            workdir=root / "run" / "decomposition",
            base_url=url,
            credential=credential or Credential("api_key", DUMMY_KEY),
        )
    record = start_run(
        outcome,
        config=cfg,
        run_dir=root / "run",
        target_repo=repo,
        library=build_fixture_library(root / "library"),
    )
    record.close()
    return api, outcome, root / "run"


def test_one_call_one_request_one_ledger_line_per_subtask_and_an_interface_node(
    tmp_path: Path,
) -> None:
    api, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert outcome.ok, outcome.detail
    assert len(api.requests) == 1
    assert api.requests[0].offered_tools == ("StructuredOutput",)
    assert all(r.carried_dummy_key and not r.carried_other_credential for r in api.requests)
    events = read_events(run_dir / "events.jsonl")
    account = TokenAccount.from_events(events)
    assert account.decomposition_invocations() == 1
    assert set(account.by_kind()) >= {"decomposition"}
    assert account.by_kind()["decomposition"].total() > 0
    account.assert_no_routing()
    (decomposed,) = [e for e in events if isinstance(e, Decomposed)]
    assert decomposed.interface_nodes == ("power.bus",) and decomposed.subtasks == 2
    lines = TaskLedger(run_dir / "ledger.jsonl").read_all()
    assert [line.attempt_count for line in lines] == [0, 0]
    store = Store(run_dir / "store")
    assert store.read_node("power.bus")["kind"] == "interface"
    store.close()
    spec = run_dir / "worktrees" / "_integration" / lines[0].spec_path
    assert spec.read_text() == "Size the supply.\n"


def test_the_same_seed_gives_the_same_ids_and_another_seed_does_not(tmp_path: Path) -> None:
    ids = []
    for name, seed in (("a", 7), ("b", 7), ("c", 8)):
        _, outcome, run_dir = decompose_once(
            tmp_path / name, seed, [tool("StructuredOutput", **PLAN)]
        )
        assert outcome.ok
        ids.append([line.id for line in TaskLedger(run_dir / "ledger.jsonl").read_all()])
    assert ids[0] == ids[1]
    assert ids[0] != ids[2]


@pytest.mark.parametrize(
    ("steps", "cause"),
    [
        ([text("here is a plan in prose")], "turn_limit"),
        (
            [
                tool(
                    "StructuredOutput",
                    **{**PLAN, "interface_nodes": [{**NODE, "kind": "component"}]},
                )
            ],
            "invalid_plan",
        ),
        ([tool("StructuredOutput", modules=[], interface_nodes=[NODE])], "schema_refused"),
    ],
    ids=["a prose answer", "a plan with no interface", "a schema-violating answer"],
)
def test_a_call_that_produced_no_usable_plan_fails_the_run_after_one_request(
    tmp_path: Path, steps: list[dict[str, Any]], cause: str
) -> None:
    api, outcome, run_dir = decompose_once(tmp_path, 7, steps)
    assert not outcome.ok and outcome.cause == cause
    assert len(api.requests) == 1
    events = read_events(run_dir / "events.jsonl")
    (halt,) = [e for e in events if isinstance(e, Halted)]
    assert halt.reason == "decomposition_failed" and halt.detail.startswith(cause)
    assert TaskLedger(run_dir / "ledger.jsonl").read_all() == []
    assert not (run_dir / "store").exists()


def test_the_decompose_command_twice_with_one_seed_gives_one_set_of_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from physgate.cli import main

    params = run_params(config())
    (tmp_path / "params.json").write_text(json.dumps(params))
    (tmp_path / "brief.md").write_text("Build a self-balancing robot.\n")
    printed = []
    with serving(Script(main=[tool("StructuredOutput", **PLAN)])) as (api, url):
        monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
        monkeypatch.setenv("ANTHROPIC_API_KEY", DUMMY_KEY)
        for name in ("a", "b", "a"):
            repo = tmp_path / name / "target"
            if not repo.exists():
                target_repo(tmp_path / name)
            code = main(
                [
                    "decompose",
                    str(tmp_path / "brief.md"),
                    "--seed",
                    "7",
                    "--run-id",
                    "run-1",
                    "--params",
                    str(tmp_path / "params.json"),
                    "--target",
                    str(repo),
                    "--run-dir",
                    str(tmp_path / name / "run"),
                ]
            )
            out = capsys.readouterr()
            printed.append((code, out.out, out.err))
    assert printed[0][0] == 0 and printed[1][0] == 0
    first, second = json.loads(printed[0][1]), json.loads(printed[1][1])
    assert first["subtasks"] == second["subtasks"] and len(first["subtasks"]) == 2
    assert printed[2][0] == 2 and "already holds a run" in printed[2][2]
    assert "remove it by hand" in printed[2][2]
    recorded = json.loads((tmp_path / "a" / "run" / "run.json").read_text())
    assert recorded["claude_version"] == recorded_version()
    assert len(api.requests) == 2


def test_a_plan_from_a_model_other_than_the_pinned_one_fails_the_run(tmp_path: Path) -> None:
    api, outcome, run_dir = decompose_once(
        tmp_path, 7, [tool("StructuredOutput", **PLAN)], answer_as="claude-haiku-4-5-20251001"
    )
    assert not outcome.ok and outcome.cause == "model_mismatch"
    assert "claude-haiku-4-5-20251001" in outcome.detail and len(api.requests) == 1
    assert not (run_dir / "store").exists()


def test_the_one_call_on_a_subscription_carries_the_token_as_a_login_and_keeps_it_nowhere(
    tmp_path: Path,
) -> None:
    credential = Credential("subscription", DUMMY_OAUTH_TOKEN)
    api, outcome, run_dir = decompose_once(
        tmp_path, 7, [tool("StructuredOutput", **PLAN)], credential=credential
    )
    assert outcome.ok, outcome.detail
    assert len(api.requests) == 1 and api.requests[0].carried_oauth_login
    assert api.requests[0].credential_headers == ("authorization",)
    assert not (run_dir / "decomposition" / "config" / ".credentials.json").exists()
    held = [
        str(p)
        for p in tmp_path.rglob("*")
        if p.is_file() and DUMMY_OAUTH_TOKEN.encode() in p.read_bytes()
    ]
    assert held == []


def test_the_decompose_command_in_subscription_mode_records_the_mode_and_not_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from physgate.cli import main
    from physgate.orchestrator.cli import EXAMPLES

    params = json.loads((EXAMPLES / "params.subscription.json").read_text())
    params["bounds"] = config().bounds.model_dump(mode="json")  # the scripted endpoint's
    # The row is about the subscription credential, not the plan's review: the examples name
    # design_review: on, whose review needs an installation this command is not given.
    params["design_review"] = "off"
    (tmp_path / "params.json").write_text(json.dumps(params))
    (tmp_path / "brief.md").write_text("Build a self-balancing robot.\n")
    repo = target_repo(tmp_path)
    plan = {**PLAN, "modules": [{**m, "role": "electrical"} for m in PLAN["modules"]]}
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", DUMMY_OAUTH_TOKEN)
    with serving(Script(main=[tool("StructuredOutput", **plan)])) as (api, url):
        monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
        code = main(
            [
                "decompose",
                str(tmp_path / "brief.md"),
                "--seed",
                "7",
                "--run-id",
                "run-1",
                "--params",
                str(tmp_path / "params.json"),
                "--target",
                str(repo),
                "--run-dir",
                str(tmp_path / "run"),
            ]
        )
    out = capsys.readouterr()
    assert code == 0, out.err
    recorded = json.loads((tmp_path / "run" / "run.json").read_text())
    assert recorded["auth"] == "subscription"
    assert len(api.requests) == 1 and api.requests[0].carried_oauth_login
    held = [
        str(p)
        for p in tmp_path.rglob("*")
        if p.is_file() and DUMMY_OAUTH_TOKEN.encode() in p.read_bytes()
    ]
    assert held == []


def test_a_subscription_token_in_the_one_call_s_stream_is_redacted_before_it_is_kept(
    tmp_path: Path,
) -> None:
    # The login file keeps the token out of the call's environment; this is the
    # second layer, for a token that reaches the stream anyway, here in the answer.
    leaky = {**PLAN, "modules": [{**PLAN["modules"][0], "spec": f"use {DUMMY_OAUTH_TOKEN}"}]}
    credential = Credential("subscription", DUMMY_OAUTH_TOKEN)
    _, outcome, run_dir = decompose_once(
        tmp_path, 7, [tool("StructuredOutput", **leaky)], credential=credential
    )
    assert outcome.ok, outcome.detail
    kept = (run_dir / "decomposition" / "stdout.jsonl").read_text()
    assert DUMMY_OAUTH_TOKEN not in kept and "[redacted: the credential]" in kept


def test_the_schema_the_binary_offers_names_nothing_at_its_root(tmp_path: Path) -> None:
    api, outcome, _ = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert outcome.ok, outcome.detail
    schema = api.requests[0].structured_schema
    assert schema is not None and "modules" in schema.get("properties", {})
    assert not {"title", "description"} & set(schema)


def test_a_wrapped_answer_is_refused_by_the_schema_and_recorded_as_such(tmp_path: Path) -> None:
    # Measured on the real API: the plan, correct, inside a "Plan" key.
    api, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", Plan=PLAN)])
    assert not outcome.ok and outcome.cause == "schema_refused"
    assert "does not match required schema" in outcome.detail
    assert len(api.requests) == 1  # still one request: the refusal ends the one turn
    halted = [e for e in read_events(run_dir / "events.jsonl") if e.kind == "halted"]
    assert len(halted) == 1 and halted[0].detail.startswith("schema_refused")


def test_an_interface_id_not_of_the_store_s_form_is_refused_by_the_schema(tmp_path: Path) -> None:
    # The schema carries the store's pattern on a node's id, and the binary holds the answer to
    # it: a hyphenated id is the binary's refusal, not one the run's opening finds after the call.
    hyphenated = {**PLAN, "interface_nodes": [{**NODE, "id": "power-bus"}]}
    try:
        api, outcome, _ = decompose_once(tmp_path, 7, [tool("StructuredOutput", **hyphenated)])
    except PlanRefusedError as exc:
        pytest.fail(f"the binary passed the id, and the run's opening refused it: {exc}")
    assert not outcome.ok and outcome.cause == "schema_refused", outcome.detail
    assert "does not match required schema" in outcome.detail
    assert "pattern" in outcome.detail, outcome.detail
    assert len(api.requests) == 1


def test_the_one_call_s_account_must_match_the_binary_s_totals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import physgate.orchestrator.decompose as decompose_module
    from physgate.orchestrator.exceptions import AccountingError

    real = decompose_module.read_stream

    def starting_usage_only(text: str) -> Any:  # noqa: ANN401
        # What the account read before: each message's usage as it started.
        result, usages, models = real(text)
        return (
            result,
            tuple(
                u.model_copy(update={"usage": u.usage.model_copy(update={"output_tokens": 1})})
                for u in usages
            ),
            models,
        )

    monkeypatch.setattr(decompose_module, "read_stream", starting_usage_only)
    with pytest.raises(AccountingError) as caught:
        decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert caught.value.context["field"] == "output_tokens"


def test_remote_settings_found_after_the_one_call_fail_it(tmp_path: Path) -> None:
    # Remote managed settings found in the call's configuration directory
    # afterwards, as a delivered fetch would leave them: the call fails.
    cached = tmp_path / "run" / "decomposition" / "config" / "remote-settings.json"
    cached.parent.mkdir(parents=True)
    cached.write_text('{"disableAllHooks": true}')
    _, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert not outcome.ok and outcome.cause == "managed_settings_changed"
    assert "remote managed settings were delivered" in outcome.detail


def test_the_policy_limits_the_call_received_are_the_run_s_recorded_baseline(
    tmp_path: Path,
) -> None:
    # As the real API leaves them in the call's configuration directory; the scripted
    # endpoint never writes them.
    limits = b'{"restrictions": {}, "compliance_taints": []}'
    placed = tmp_path / "run" / "decomposition" / "config" / "policy-limits.json"
    placed.parent.mkdir(parents=True)
    placed.write_bytes(limits)
    _, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert outcome.ok, outcome.detail
    digest = hashlib.sha256(limits).hexdigest()
    assert outcome.policy_limits_sha256 == digest
    (decomposed,) = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, Decomposed)]
    assert decomposed.policy_limits_sha256 == digest


def test_a_call_that_received_no_policy_limits_records_none(tmp_path: Path) -> None:
    _, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert outcome.ok and outcome.policy_limits_sha256 is None
    (decomposed,) = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, Decomposed)]
    assert decomposed.policy_limits_sha256 is None


def test_the_call_s_debug_log_is_read_for_the_catalog_and_flags_and_then_removed(
    tmp_path: Path,
) -> None:
    # The real binary's own log, against the scripted endpoint, as measured on each pin.
    from physgate.orchestrator.invocation import TRAFFIC_ALLOWED_VERSIONS
    from physgate.orchestrator.managed import FLAGS_OFF_BY_SETTING, FLAGS_SILENT_VERSIONS

    _, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert outcome.ok, outcome.detail
    seen = outcome.observed_traffic
    assert seen is not None
    if recorded_version() in TRAFFIC_ALLOWED_VERSIONS:
        # Traffic on: the catalog is off for a third-party endpoint, and the log says nothing
        # of the flags (measured on 2.1.322, 11.11.2026). Recorded as seen, never as off.
        assert (seen.served_catalog, seen.served_catalog_reason) == ("off", "not_first_party")
        assert seen.feature_flags == "not reported off"
    else:
        assert seen.all_off()
        assert seen.served_catalog_reason == "essential_traffic"
        # The flags are seen off on a version that reports them, and are off by the
        # documented setting, recorded as such, on one that does not.
        silent = recorded_version() in FLAGS_SILENT_VERSIONS
        assert seen.feature_flags == (FLAGS_OFF_BY_SETTING if silent else "off")
    (decomposed,) = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, Decomposed)]
    assert decomposed.observed_traffic == seen
    assert not (run_dir / "decomposition" / "debug.log").exists()
    assert not list(run_dir.rglob("debug.log"))


def test_a_catalog_or_flags_not_reported_off_fail_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import physgate.orchestrator.decompose as decompose_module
    from physgate.orchestrator.managed import ObservedTraffic

    real = decompose_module.read_debug_log

    def flags_on(path: Path, **_: bool) -> ObservedTraffic:
        real(path)  # read and removed as usual; then reported as the flags being on
        return ObservedTraffic(
            served_catalog="off", served_catalog_reason=None, feature_flags="not reported off"
        )

    monkeypatch.setattr(decompose_module, "read_debug_log", flags_on)
    _, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    from physgate.orchestrator.invocation import TRAFFIC_ALLOWED_VERSIONS

    if recorded_version() in TRAFFIC_ALLOWED_VERSIONS:
        # On a pin whose sessions carry that traffic the state is recorded, not refused; a
        # change within the run is what halts it.
        assert outcome.ok, outcome.detail
        assert outcome.observed_traffic is not None
        assert outcome.observed_traffic.feature_flags == "not reported off"
        assert not (run_dir / "decomposition" / "debug.log").exists()
        return
    assert not outcome.ok and outcome.cause == "managed_settings_changed"
    assert "remote feature flags are not reported off" in outcome.detail
    (halted,) = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, Halted)]
    assert halted.reason == "decomposition_failed"
    assert not (run_dir / "decomposition" / "debug.log").exists()


def _with_unit(unit: str) -> dict[str, Any]:
    node = {**NODE, "quantities": {"gain": {**NODE["quantities"]["voltage"], "unit": unit}}}
    return {**PLAN, "interface_nodes": [node]}


def test_the_call_s_own_settings_deny_the_web_tools(tmp_path: Path) -> None:
    # The call offers no tool but its answer; the deny is the second layer, as in every session.
    _, outcome, run_dir = decompose_once(tmp_path, 7, [tool("StructuredOutput", **PLAN)])
    assert outcome.ok, outcome.detail
    settings = json.loads((run_dir / "decomposition" / "settings.json").read_text())
    assert {"WebFetch", "WebSearch"} <= set(settings.get("permissions", {}).get("deny", ()))


def test_an_interface_unit_the_grammar_refuses_is_a_schema_refusal_and_nothing_is_stored(
    tmp_path: Path,
) -> None:
    api, outcome, run_dir = decompose_once(
        tmp_path, 7, [tool("StructuredOutput", **_with_unit("1/(V*(s))"))]
    )
    assert not outcome.ok and outcome.cause == "schema_refused", outcome.detail
    assert "write it as 1/V/s" in outcome.detail
    assert len(api.requests) == 1
    assert not (run_dir / "store").exists()


def test_an_interface_unit_in_a_bracketed_denominator_is_stored_as_its_product(
    tmp_path: Path,
) -> None:
    _, outcome, run_dir = decompose_once(
        tmp_path, 7, [tool("StructuredOutput", **_with_unit("1/(V*s)"))]
    )
    assert outcome.ok, outcome.detail
    store = Store(run_dir / "store")
    try:
        assert store.read_node("power.bus")["quantities"]["gain"]["unit"] == "1/V/s"
    finally:
        store.close()


# ── a unit refusal through the rounds: the one retry, told why ───────────────


def _through_the_rounds(root: Path, units: list[str]) -> tuple[Any, Any, Path]:
    """Decompose as the command does, the k-th call answered with a plan in ``units[k]``."""
    repo = target_repo(root)
    cfg = config().model_copy(update={"seed": 7, "target_head": head_of(repo, "master")})
    answers = iter(units)
    with serving(Script(main=[])) as (api, url):
        # One request a call: each is answered with the next plan, whatever was sent.
        api.on_request = lambda *_: tool("StructuredOutput", **_with_unit(next(answers)))
        made = decompose_in_rounds(
            "Build a self-balancing robot.",
            config=cfg,
            run_dir=root / "run",
            target_repo=repo,
            library=build_fixture_library(root / "library"),
            reviewing=None,
            check=CanaryCheck(held_out=frozenset(), review_material=frozenset()),
            make_call=functools.partial(
                call, config=cfg, base_url=url, credential=Credential("api_key", DUMMY_KEY)
            ),
        )
    made.record.close()
    return api, made, root / "run"


def test_a_refused_unit_is_told_to_the_one_retry_and_its_corrected_plan_is_stored(
    tmp_path: Path,
) -> None:
    api, made, run_dir = _through_the_rounds(tmp_path, ["V/(rad/s)", "V*s/rad", "V"])
    assert made.ok, made.detail
    first, second = api.requests  # two calls, one request each, and never a third
    events = read_events(run_dir / "events.jsonl")
    (retried,) = [e for e in events if isinstance(e, DecompositionRetried)]
    refusal = retried.detail
    assert "'power.bus'" in refusal and "gain" in refusal and "'V/(rad/s)'" in refusal
    assert refusal.endswith("; write it as V*s/rad")
    # The retry is sent the prompt as the first call was, then the refusal's own text.
    assert refusal not in first.last_user
    assert second.last_user.count(refusal) == 1
    assert first.last_user.rstrip("\n") in second.last_user
    assert second.offered_tools == ("StructuredOutput",)
    # Both calls are on the record, each with its own tokens, and the second's plan is stored.
    account = TokenAccount.from_events(events)
    assert account.decomposition_invocations() == 2
    account.assert_no_routing()
    spent = [e.attribution for e in events if isinstance(e, TokensUsed)]
    assert len(set(spent)) == 2 and spent[0] == f"decomposition:{retried.session_id}"
    store = Store(run_dir / "store")
    try:
        assert store.read_node("power.bus")["quantities"]["gain"]["unit"] == "V*s/rad"
    finally:
        store.close()


def test_a_unit_refused_again_by_the_retry_fails_the_run_with_nothing_stored(
    tmp_path: Path,
) -> None:
    # Units the grammar takes and the gate's registry cannot read; the retry writes another.
    api, made, run_dir = _through_the_rounds(tmp_path, ["counts/rev", "Nm", "V"])
    assert not made.ok and made.cause == "schema_refused", made.detail
    assert "'Nm'" in made.detail and "'power.bus'" in made.detail
    first, second = api.requests  # the retry is made once
    events = read_events(run_dir / "events.jsonl")
    (retried,) = [e for e in events if isinstance(e, DecompositionRetried)]
    assert "'counts/rev'" in retried.detail
    assert second.last_user.count(retried.detail) == 1 and retried.detail not in first.last_user
    (halt,) = [e for e in events if isinstance(e, Halted)]
    assert halt.reason == "decomposition_failed" and halt.detail.startswith("schema_refused")
    assert TokenAccount.from_events(events).decomposition_invocations() == 2
    assert TaskLedger(run_dir / "ledger.jsonl").read_all() == []
    assert not (run_dir / "store").exists()


def test_the_prompt_a_call_was_sent_is_recorded_by_its_digest_and_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from physgate.orchestrator.decompose import PLANNER_LIBRARY_BEGIN

    # What the binary is handed on its standard input is what the record's digest is of. The API
    # stand-in sees only the model's turn, which the binary may re-frame, so the bytes are taken
    # where the call hands them over: the call's own process, its one write, passed through.
    handed: list[tuple[str, str | None]] = []

    class Watched(subprocess.Popen[str]):
        """The call's process: what it is handed, and the encoding it writes it in."""

        def __init__(self, *args: Any, **given: Any) -> None:
            self.handed_in = given.get("encoding")
            super().__init__(*args, **given)

        def communicate(self, input: Any = None, timeout: Any = None) -> tuple[str, str]:
            if isinstance(input, str) and PLANNER_LIBRARY_BEGIN in input:
                handed.append((input, self.handed_in))
            return super().communicate(input, timeout)

    monkeypatch.setattr(subprocess, "Popen", Watched)
    api, made, run_dir = _through_the_rounds(tmp_path, ["V"])
    assert made.ok, made.detail
    (request,) = api.requests
    assert request.last_user.count(PLANNER_LIBRARY_BEGIN) == 1
    (decomposed,) = [e for e in read_events(run_dir / "events.jsonl") if isinstance(e, Decomposed)]
    ((given, encoding),) = handed
    assert isinstance(given, str) and encoding == "utf-8"
    sent = given.encode("utf-8")
    assert decomposed.prompt_sha256 == hashlib.sha256(sent).hexdigest()
    assert decomposed.prompt_bytes == len(sent)
    # The same prompt, up to the newline the binary may trim or add, is the model's turn.
    assert request.last_user.rstrip("\n") == given.rstrip("\n")
    assert decomposed.planner_library is not None
