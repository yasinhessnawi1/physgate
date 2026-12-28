"""A new measured run waits while a version it withholds can still get its blind check.

A run withholds every version of its role, and no blind check of a version may be made once a run
names it. So a run on a checked version ended for good the check of a newer one beside it, which
could then never be measured. A new measured run is refused while such a version waits, and the
refusal names it and says that its check comes first. A version that can no longer get a check, or
that is a practice one, holds nothing up, and a run that already started goes on as before.

A run that is not measured goes on in every case. Where it uses up a version with no blind check,
the command says so right before its first model call, on its error output, and nothing of it is
recorded. A run that is refused before that call is told nothing.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any

import pytest
from exposure_fixtures import (
    StandInStore,
    api,
    config,
    facts,
    harness_run,
    record_check,
    refusal,
    second_version,
    stand_in_store,
    with_run_root,
)

from physgate.cli import compose, main
from physgate.evaluation.tiers.checks import check_path
from physgate.evaluation.tiers.exposure import (
    ExposureError,
    add_run_root,
    mark_exposed,
    record_measurement,
    results_refusal,
)
from physgate.orchestrator import cli, requirements
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.run_config import RunConfig


@pytest.fixture
def made(tmp_path: Path) -> StandInStore:
    return stand_in_store(tmp_path / "s")


def _run(made: StandInStore, both: StandInStore, **changes: Any) -> RunConfig:  # noqa: ANN401
    """A run on the first, checked version that withholds both."""
    return config(made.tasks["visible"][0], both, **changes)


UNMEASURED: dict[str, Any] = {"reportable": False}
MEASURED: dict[str, dict[str, Any]] = {
    "reportable": {},
    "ablation": {"reportable": False, "ablation": True},
}


@pytest.mark.parametrize("kind", MEASURED)
def test_a_new_measured_run_is_refused_while_another_version_waits_for_its_check(
    tmp_path: Path, made: StandInStore, kind: str
) -> None:
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    run = _run(made, both, **MEASURED[kind])
    said = refusal(run, runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said, said
    assert f"the check of {both.version[:8]} comes first" in said, said
    assert both.version[:9] not in said, "more than the digest's prefix is said"
    assert results_refusal(made.store, "control", both.version) is None
    record_check(made.store, both.version, ())
    assert refusal(run, runs / "r1") is None


def test_a_run_that_already_started_goes_on_beside_a_version_that_waits(
    tmp_path: Path, made: StandInStore
) -> None:
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    assert refusal(_run(made, both), runs / "r1", new_run=False) is None


def test_a_version_does_not_wait_beside_itself(tmp_path: Path) -> None:
    from physgate.evaluation.tiers.exposure import waiting_beside

    first = stand_in_store(tmp_path / "s", checked=False)
    both = second_version(first, checked=False)
    beside = [w.manifest.version for w in waiting_beside(first.store, "control", first.version)]
    assert beside == [both.version]


@pytest.mark.parametrize("why", ["a run", "a measurement", "an exposure", "a practice version"])
def test_a_version_that_can_get_no_check_any_more_or_is_a_practice_one_holds_nothing_up(
    tmp_path: Path, made: StandInStore, why: str
) -> None:
    both = second_version(made, checked=False, practice=why == "a practice version")
    runs = with_run_root(made, tmp_path / "runs")
    if why == "a run":
        harness_run(runs, made.tasks["visible"][1], both, **UNMEASURED)
    elif why == "a measurement":
        record_measurement(made.store, "control", both.version, measured="experiment", key="a" * 64)
    elif why == "an exposure":
        mark_exposed(made.store, "control", both.version, by="a person", reason="opened it")
    assert refusal(_run(made, both), runs / "r1") is None


@pytest.mark.parametrize("root", ["gone", "not read whole"])
def test_a_run_root_that_cannot_be_read_lets_no_run_past_a_version_that_waits(
    tmp_path: Path, made: StandInStore, root: str
) -> None:
    # A person puts the root right and the check is then made, so the version still waits.
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    _cannot_be_read(with_run_root(made, tmp_path / "other"), root)
    late = results_refusal(made.store, "control", both.version)
    assert late is not None and late[0] == "run_roots_unread"
    said = refusal(_run(made, both), runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said, said
    assert late[1] in said, "it does not say what is put right before the check"


def _cannot_be_read(root: Path, how: str) -> None:
    """Take the run root away, or put a link to a directory in it, which no look follows."""
    if how == "gone":
        root.rmdir()
        return
    linked = root.with_name("linked")
    linked.mkdir()
    (root / "link").symlink_to(linked, target_is_directory=True)


@pytest.mark.parametrize("what", ["a run", "a raw trial"])
@pytest.mark.parametrize("root", ["gone", "not read whole"])
def test_a_version_a_run_names_holds_nothing_up_though_another_run_root_cannot_be_read(
    tmp_path: Path, made: StandInStore, what: str, root: str
) -> None:
    # Whatever that root holds, the run that was found has ended the check for good.
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    other = with_run_root(made, tmp_path / "other")
    if what == "a run":
        harness_run(runs, made.tasks["visible"][1], both, **UNMEASURED)
    else:
        digests = list(_run(made, both).held_out_sha256)
        (runs / "t1").mkdir()
        (runs / "t1" / "raw.json").write_text(
            json.dumps({"held_out_seen": False, "held_out_sha256": digests})
        )
    _cannot_be_read(other, root)
    late = results_refusal(made.store, "control", both.version)
    assert late is not None and late[0] == "version_has_runs", late
    assert refusal(_run(made, both), runs / "r1") is None


def test_a_check_record_that_does_not_read_is_no_check(tmp_path: Path, made: StandInStore) -> None:
    both = second_version(made)
    runs = with_run_root(made, tmp_path / "runs")
    record = check_path(made.store, "control", both.version)
    record.write_bytes(record.read_bytes()[:-20])
    said = refusal(_run(made, both), runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said and str(record) in said, said


def test_where_it_cannot_be_told_whether_a_version_waits_the_run_is_refused(
    tmp_path: Path, made: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    _unreadable(monkeypatch)
    said = refusal(_run(made, both), runs / "r1")
    assert said is not None and "(register_unreadable)" in said, said


def _unreadable(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuses(*_: object) -> None:
        raise ExposureError("a run cannot be read", refused_because="register_unreadable")

    monkeypatch.setattr("physgate.evaluation.tiers.exposure.results_refusal", refuses)


def test_a_run_refused_for_another_reason_keeps_that_reason(
    tmp_path: Path, made: StandInStore
) -> None:
    both = second_version(made, checked=False)
    with_run_root(made, tmp_path / "runs")
    said = refusal(_run(made, both), tmp_path / "elsewhere" / "r1")
    assert said is not None and "(run_outside_run_roots)" in said, said


# ---------------------------------------------------------------- a run that is not measured


def _warned(run: RunConfig, run_dir: Path, *, new_run: bool = True) -> list[str]:
    compose()
    shown = facts(run, run_dir, new_run=new_run)
    assert requirements.refusals(shown) == [], "a run that is not measured was refused"
    said: list[str] = api("physgate.orchestrator.requirements.warnings")(shown)
    return said


@pytest.mark.parametrize("which", ["its own version", "a version beside it"])
def test_an_unmeasured_run_that_uses_up_an_unchecked_version_is_told_and_goes_on(
    tmp_path: Path, which: str
) -> None:
    own = which == "its own version"
    first = stand_in_store(tmp_path / "s", checked=not own)
    both = first if own else second_version(first, checked=False)
    runs = with_run_root(first, tmp_path / "runs")
    (said,) = _warned(_run(first, both, **UNMEASURED, withheld_whole=[]), runs / "r1")
    assert both.version[:8] in said and "make the check first" in said, said
    # What it says is so: once the run is there, no check of the version may be made.
    assert results_refusal(first.store, "control", both.version) is None
    harness_run(runs, first.tasks["visible"][0], both, **UNMEASURED)
    late = results_refusal(first.store, "control", both.version)
    assert late is not None and late[0] == "version_has_runs"
    assert _warned(_run(first, both, **UNMEASURED), runs / "r2") == [], "it is used up already"


def test_a_run_that_ends_no_check_is_told_nothing(tmp_path: Path, made: StandInStore) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    assert _warned(_run(made, made, **UNMEASURED), runs / "r1") == [], "every version is checked"
    both = second_version(made, checked=False)
    run = _run(made, both, **UNMEASURED)
    assert _warned(run, tmp_path / "elsewhere" / "r1") == [], "no check looks for a run there"
    assert _warned(run, runs / "r1", new_run=False) == [], "the run started already"
    ended = api("physgate.evaluation.tiers.exposure.checks_ended_by")
    assert ended(made.held_out, runs / "r1") == [], "it does not name it"
    nothing = _run(made, both, **UNMEASURED, held_out=[], held_out_sha256=[], held_out_canaries=[])
    assert _warned(nothing, runs / "r1") == []


def test_a_measured_run_is_refused_and_never_only_told(tmp_path: Path, made: StandInStore) -> None:
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    compose()
    shown = facts(_run(made, both), runs / "r1")
    assert api("physgate.orchestrator.requirements.warnings")(shown) == []
    assert any("held_out_unchecked" in why for why in requirements.refusals(shown))


def test_a_look_that_fails_never_stops_a_run_that_is_not_measured(
    tmp_path: Path, made: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    _unreadable(monkeypatch)
    said = _warned(_run(made, both, **UNMEASURED), runs / "r1")
    assert len(said) == 1 and "cannot be told (register_unreadable)" in said[0], said


def test_a_run_under_the_run_roots_of_another_role_alone_ends_no_check(
    tmp_path: Path, made: StandInStore
) -> None:
    from physgate.evaluation.tiers.exposure import checks_ended_by

    both = second_version(made, checked=False)
    control, other = tmp_path / "control", tmp_path / "other"
    other.mkdir()
    with_run_root(made, control)
    ended = checks_ended_by(both.held_out, control)
    assert [w.manifest.version for w in ended] == [both.version]
    assert checks_ended_by(both.held_out, other) == []
    add_run_root(made.store, "control", other)
    assert [w.manifest.version for w in checks_ended_by(both.held_out, other / "r1")] == [
        both.version
    ]


@pytest.mark.parametrize(
    "kind", ["unmeasured", "two calls", "refused late", "no library", "reportable"]
)
def test_the_command_says_it_right_before_the_planner_s_call_and_to_no_run_that_is_refused(
    tmp_path: Path,
    made: StandInStore,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
) -> None:
    both = second_version(made, checked=False)
    runs = with_run_root(made, tmp_path / "runs")
    changes = {"withheld_whole": [str(runs)]} if kind == "reportable" else UNMEASURED
    run = _run(made, both, **changes)
    started: list[str] = []

    def called(*_: object, **__: object) -> None:
        started.append(capsys.readouterr().err)
        raise OrchestratorError("the row stops here")

    def no_library(*_: object, **__: object) -> None:
        raise OrchestratorError("the planner's files cannot be read")

    monkeypatch.setattr(cli, "_config", lambda *_a, **_k: run)
    monkeypatch.setattr(cli, "read_library", lambda *_a, **_k: {})
    monkeypatch.setattr(cli, "require_nothing_ignored", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "_plan_reviewer", lambda *_a, **_k: None)
    monkeypatch.setattr(cli, "call", called)
    if kind == "two calls":

        def twice(*_: object, make_call: Any, **__: object) -> None:  # noqa: ANN401
            with contextlib.suppress(OrchestratorError):
                make_call("a brief")
            make_call("a brief")

        monkeypatch.setattr(cli, "decompose_in_rounds", twice)
    if kind == "no library":
        monkeypatch.setattr("physgate.orchestrator.design_rounds.planner_prompt", no_library)
    if kind == "refused late":
        (runs / "r1").mkdir()
        (runs / "r1" / "left.txt").write_text("the directory is not fresh")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "not-a-token")
    params, brief = tmp_path / "params.json", tmp_path / "brief.md"
    params.write_text(json.dumps({"auth": run.auth}))
    brief.write_text("a brief\n")
    asked = ["decompose", str(brief), "--seed", "1", "--run-id", "r1", "--params", str(params)]
    asked += ["--target", str(tmp_path / "target"), "--run-dir", str(runs / "r1")]
    assert main([*asked, "--review-root", str(runs / "r1" / "review")]) == 2
    if kind in ("unmeasured", "two calls"):
        said, *again = started
        assert again == ([""] if kind == "two calls" else []), "it was said more than once"
        assert "physgate: warning: no blind check is recorded for" in said, said
        assert both.version[:8] in said
        # Stopped at this call, as it says, the run has left the check possible.
        assert results_refusal(made.store, "control", both.version) is None
        return
    assert started == [], "a refused run made its call"
    shown = "".join(capsys.readouterr())
    assert "warning: no blind check" not in shown, "a run that does not start was warned"
    if kind == "reportable":
        assert f"the check of {both.version[:8]} comes first" in shown
        assert not (runs / "r1").exists()
    assert results_refusal(made.store, "control", both.version) is None
