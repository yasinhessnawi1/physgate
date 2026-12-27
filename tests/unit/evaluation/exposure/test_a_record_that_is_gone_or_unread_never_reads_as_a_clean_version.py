"""A record that is gone, unread or passed over never lets a seen version read as unseen.

- **A lost register:** a role that holds a version and has lost its register, its run roots or its
  whole withheld root is given no new, empty one by the next version cut: the cut is refused
  before anything is written, and the pool is left whole.
- **A run root that is itself a run:** the walk enters nothing inside a run, so with a run's
  record at the top of a run root every run beneath it would be missed. Every reader refuses it
  by name, and says what a person does.
- **A stream set aside unscanned:** nobody looked, so the versions the run names are an exposure
  of unknown extent; a run that names no protected tier of the role marks none.
- **A finding with no incident yet:** a run stopped between the line of its findings and their
  incidents says itself that held-out material was read.
- **A run with sessions and no event log:** what its sessions showed is not known, so the
  register refuses until a person has settled that run; a run with neither reads as it did.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from exposure_fixtures import (
    StandInStore,
    api,
    config,
    harness_run,
    incident_in,
    refusal,
    second_version,
    stand_in_store,
    with_run_root,
)

from physgate.cli import main
from physgate.evaluation.tiers.exposure import (
    ExposureError,
    exposed_versions,
    exposure_sources,
    found_exposures,
    mark_exposed,
    record_scan,
    register_lines,
    settle_directory,
)
from physgate.evaluation.tiers.store import withheld_root
from physgate.orchestrator.events import EventLog, FindingsRecorded, Incident


@pytest.fixture
def made(tmp_path: Path) -> StandInStore:
    return stand_in_store(tmp_path / "s")


def _refused(call: Callable[[], object]) -> tuple[str, str]:
    """The reason and the words ``call`` is refused with; ``("", "")`` where it is not."""
    try:
        call()
    except ExposureError as exc:
        return str(exc.context.get("refused_because")), str(exc)
    return "", ""


def _exposed(made: StandInStore) -> set[str] | str:
    """The versions the register marks exposed now, or the reason it refuses to say."""
    found: list[frozenset[str]] = []
    reason, _ = _refused(lambda: found.append(exposed_versions(made.store, "control")))
    return set(found[0]) if found else f"refused: {reason}"


def _incident(run_dir: Path, cause: str) -> None:
    log = EventLog(run_dir / "events.jsonl", run_id="r", gate_mode="on")
    fields: dict[str, Any] = {"subtask_id": None, "cause": cause, "detail": "leftover session x"}
    log.append(Incident(**log.envelope(), **fields))
    log.close()


def _findings(run_dir: Path, *causes: str) -> None:
    log = EventLog(run_dir / "events.jsonl", run_id="r", gate_mode="on")
    fields = {
        **log.envelope(),
        "subtask_id": None,
        "findings": [{"cause": cause, "detail": "session x"} for cause in causes],
        "halt": causes[0],
    }
    log.append(FindingsRecorded.model_validate_json(json.dumps(fields)))
    log.close()


# ------------------------------------------------------------------------------ a lost register


@pytest.mark.parametrize("lost", ["the register", "the run roots", "the withheld root"])
def test_a_version_is_not_cut_over_a_register_that_is_gone(made: StandInStore, lost: str) -> None:
    mark_exposed(made.store, "control", made.version, by="a person", reason="opened by hand")
    withheld = withheld_root(made.store, "control")
    if lost == "the withheld root":
        shutil.rmtree(withheld)
    else:
        name = "register" if lost == "the register" else "run-roots"
        for suffix in (".jsonl", ".head"):
            (withheld / f"{name}{suffix}").unlink()
    before = {p.name for p in (made.store / "control").iterdir()}
    reason, _ = _refused(lambda: second_version(made))
    assert reason == "register_missing", f"with {lost} gone a version was cut: {reason!r}"
    # The pool the second version is drawn from was written under the withheld root by the row.
    after = {p.name for p in (made.store / "control").iterdir()}
    assert after == before | {"withheld"}, "a refused cut left something behind"
    assert len(list((withheld / "pool").iterdir())) == 24, "a refused cut took from the pool"
    assert _refused(lambda: exposed_versions(made.store, "control"))[0] == "register_missing"


def test_a_role_s_first_version_and_the_next_are_cut_beside_a_whole_register(
    made: StandInStore,
) -> None:
    mark_exposed(made.store, "control", made.version, by="a person", reason="opened by hand")
    second = second_version(made)
    assert _exposed(made) == {made.version} != {second.version}


# --------------------------------------------------------------------- a run root that is a run


def _run_at_the_root(made: StandInStore, root: Path, elsewhere: Path) -> Path:
    """A run whose directory is ``root`` itself, and one beneath it that read a held-out task."""
    top = harness_run(elsewhere, made.tasks["visible"][1], made)
    shutil.copytree(top, root, dirs_exist_ok=True)
    inner = harness_run(root / "round" / "0001-1", made.tasks["visible"][2], made, ended=False)
    incident_in(inner)
    return inner


def test_a_run_root_with_a_run_at_its_top_refuses_every_reader_by_name(
    tmp_path: Path, made: StandInStore
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    _run_at_the_root(made, runs, tmp_path / "elsewhere")
    for reader in (exposed_versions, record_scan):
        reason, words = _refused(lambda reader=reader: reader(made.store, "control"))  # type: ignore[misc]
        assert reason == "run_root_is_a_run", f"{reader.__name__} passed over the runs beneath"
        assert str(runs) in words and "a folder of its own beneath" in words, words
    # As the words say: the run moved into a folder of its own, everything beneath is read.
    own = runs / "moved"
    own.mkdir()
    for entry in list(runs.iterdir()):
        if entry.name not in ("moved", "round"):
            entry.rename(own / entry.name)
    assert _exposed(made) == {made.version}


def test_a_folder_that_is_a_run_is_not_added_to_the_run_roots(
    tmp_path: Path, made: StandInStore
) -> None:
    root = tmp_path / "runs"
    _run_at_the_root(made, root, tmp_path / "elsewhere")
    add = api("physgate.evaluation.tiers.exposure.add_run_root")
    reason, words = _refused(lambda: add(made.store, "control", root))
    assert reason == "run_root_would_refuse_the_scan" and "run_root_is_a_run" in words, words


def test_a_measured_run_is_refused_by_that_name_and_a_page_is_told_the_register_is_unread(
    tmp_path: Path, made: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    from physgate.evaluation.tiers.published import TierStatusRefused, read_for_publication

    runs = with_run_root(made, tmp_path / "runs")
    inner = _run_at_the_root(made, runs, tmp_path / "elsewhere")
    run = config(made.tasks["visible"][3], made, withheld_whole=[str(runs)])
    assert "run_root_is_a_run" in str(refusal(run, inner.parent / "next"))
    main(["tiers", "status", "--store", str(made.store)])
    (version,) = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["versions"]
    assert (version["state"], version["because"]) == ("refused", ["run_root_is_a_run"])
    control = read_for_publication(made.store)[0]
    # The version is what its manifest says; it is the look for exposures that could not be made.
    assert isinstance(control, TierStatusRefused) and control.refused == "register_unreadable"


# -------------------------------------------------------------------- a stream nobody could scan


@pytest.mark.parametrize("how", ["an incident", "a findings line with no incident yet"])
def test_a_stream_set_aside_unscanned_is_an_exposure_of_unknown_extent(
    tmp_path: Path, made: StandInStore, how: str
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    if how == "an incident":
        _incident(run, "stream_quarantined")
    else:
        _findings(run, "stream_quarantined", "trajectory_tampered")
    assert _exposed(made) == {made.version}
    found = exposure_sources(made.store, "control")
    assert found == {made.version: frozenset({"raw_record_unchecked"})}, found
    record_scan(made.store, "control")
    lines = [line for line in register_lines(made.store, "control") if line.kind == "exposure"]
    assert [line.source for line in lines] == ["raw_record_unchecked"]
    assert record_scan(made.store, "control") == (0, 1), "the same stream was counted twice"


def test_a_stream_set_aside_marks_only_the_versions_its_run_names(
    tmp_path: Path, made: StandInStore
) -> None:
    second_version(made)
    runs = with_run_root(made, tmp_path / "runs")
    task = made.tasks["visible"][1]
    # The first version's tiers alone; then no tier at all, as a run made for development.
    _incident(harness_run(runs, task, made, ended=False), "stream_quarantined")
    assert _exposed(made) == {made.version}
    shutil.rmtree(runs)
    runs.mkdir()
    bare: dict[str, Any] = {
        "held_out": [],
        "held_out_sha256": [],
        "held_out_canaries": [],
        "reportable": False,
    }
    _incident(harness_run(runs, task, made, ended=False, **bare), "stream_quarantined")
    assert _exposed(made) == set()


def test_a_confirmed_read_is_said_as_one_whatever_else_was_set_aside(
    tmp_path: Path, made: StandInStore
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    _incident(run, "stream_quarantined")
    incident_in(run)
    found = exposure_sources(made.store, "control")
    assert found == {made.version: frozenset({"incident"})}, found


# ------------------------------------------------------------------- a finding with no incident


def test_a_held_out_read_among_a_session_s_findings_is_an_exposure_before_its_incident(
    tmp_path: Path, made: StandInStore
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    _findings(run, "trajectory_tampered", "review_material_read")
    assert _exposed(made) == set(), "another finding marked it"
    _findings(run, "review_material_read", "held_out_read")
    found = exposure_sources(made.store, "control")
    assert found == {made.version: frozenset({"incident"})}, found


def test_a_run_whose_journal_does_not_read_refuses_though_its_findings_name_a_read(
    tmp_path: Path, made: StandInStore
) -> None:
    # The journal may hold a review's exposure too, so what cannot be read of it is never passed
    # over for a finding that is there; settled by a person, the finding still marks the version.
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    _findings(run, "held_out_read", "trajectory_tampered")
    (run / "decomposition").mkdir(exist_ok=True)
    (run / "decomposition" / "rounds.jsonl").write_text("not a line of the journal\n")
    assert _exposed(made) == "refused: register_unreadable"
    settle_directory(made.store, "control", run, by="a person", reason="its journal was cut")
    assert _exposed(made) == {made.version}


@pytest.mark.parametrize(
    ("cause", "source"),
    [("held_out_read", "incident"), ("stream_quarantined", "raw_record_unchecked")],
)
def test_a_finding_whose_incident_was_written_since_is_one_exposure(
    tmp_path: Path, made: StandInStore, cause: str, source: str
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    _findings(run, cause, "trajectory_tampered")
    _incident(run, cause)
    found = found_exposures(made.store, "control")
    assert [(f.source, f.versions) for f in found] == [(source, frozenset({made.version}))], found


# ------------------------------------------------------------------ sessions and no event log


@pytest.mark.parametrize("log", ["gone", "empty"])
def test_a_run_with_sessions_and_no_event_log_refuses_until_a_person_settles_it(
    tmp_path: Path, made: StandInStore, log: str
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    incident_in(run)
    if log == "gone":
        (run / "events.jsonl").unlink()
    else:
        (run / "events.jsonl").write_bytes(b"")
    reason, words = _refused(lambda: exposed_versions(made.store, "control"))
    assert reason == "register_unreadable", "a run that lost its log reads as one that showed none"
    assert "no line of an event log" in words and "tiers settle" in words, words
    settled = _refused(
        lambda: settle_directory(
            made.store, "control", run, by="a person", reason="its log was lost"
        )
    )
    assert settled == ("", ""), f"a person cannot settle it: {settled}"
    assert _exposed(made) == set()


def test_a_sessions_place_that_cannot_be_listed_is_taken_to_hold_a_session(
    tmp_path: Path, made: StandInStore
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    (run / "events.jsonl").unlink()
    shutil.rmtree(run / "sessions")
    (run / "sessions").write_text("no directory\n")
    assert _exposed(made) == "refused: register_unreadable"


@pytest.mark.parametrize("sessions", ["none", "an empty folder"])
def test_a_run_stopped_before_its_first_line_and_its_first_session_reads_as_it_did(
    tmp_path: Path, made: StandInStore, sessions: str
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    (run / "events.jsonl").unlink()
    shutil.rmtree(run / "sessions")
    if sessions == "an empty folder":
        (run / "sessions").mkdir()
    assert _exposed(made) == set()


def test_a_run_that_starts_its_first_session_while_it_is_read_is_not_taken_for_a_lost_one(
    tmp_path: Path, made: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Another trial beneath the same root, just begun: its log is read before its first line, and
    # its first session's directory is made straight after.
    runs = with_run_root(made, tmp_path / "runs")
    run = harness_run(runs, made.tasks["visible"][1], made, ended=False)
    shutil.rmtree(run / "sessions")
    (run / "events.jsonl").write_bytes(b"")

    def read_then_begun(log: Path) -> list[object]:
        (log.parent / "sessions" / "s-1").mkdir(parents=True, exist_ok=True)
        return []

    monkeypatch.setattr("physgate.evaluation.tiers.exposure.read_events", read_then_begun)
    assert _exposed(made) == set()


# ------------------------------------------------------------------- why a check comes too late


@pytest.mark.parametrize("what", ["a run", "a raw trial"])
def test_a_check_refused_for_a_later_run_on_another_version_says_no_run_was_on_this_one(
    tmp_path: Path, made: StandInStore, what: str
) -> None:
    from physgate.evaluation.tiers.exposure import BASELINE_RECORDS, results_refusal

    second = second_version(made)
    task = made.tasks["visible"][1]  # of the first version, beside which the second one lies
    runs = with_run_root(made, tmp_path / "runs")
    if what == "a run":
        harness_run(runs, task, second)
    else:
        record = withheld_root(made.store, "control") / BASELINE_RECORDS / "t1" / "raw.json"
        record.parent.mkdir(parents=True)
        digests = list(config(task, second).held_out_sha256)
        record.write_text(json.dumps({"held_out_seen": False, "held_out_sha256": digests}))
    refused = results_refusal(made.store, "control", second.version)
    assert refused is not None and refused[0] == "version_has_runs", refused
    assert "whichever version it is on" in refused[1], refused[1]
    assert f"before any {'run' if what == 'a run' else 'trial'} on" not in refused[1], refused[1]
