"""A version's blind check is one record beside it: written once, read whole, imported once.

The record lies in the role's root, named by the version's id, never inside the version, which is
never written again. A second record of a version is refused and the first kept; a record changed
by hand, a link, an oversized file or one that is not this version's is refused as it is read, and
lies out of place in the role's root, so nothing starts on the store. ``tiers status`` shows each
version's check by its counts alone. A measured run on a version with no check record is refused:
a held-out tier nobody checked is not scored.

The record is written whole: its bytes go to a temporary name beneath the role's withheld root and
are renamed into place under the writers' lock, so a crash leaves no record or a whole one, and a
record that came in the meantime is never replaced. A record that cannot be read is refused in
words that name the file and say what a person does about it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from exposure_fixtures import (
    StandInStore,
    api,
    config,
    harness_run,
    record_check,
    refusal,
    stand_in_store,
    with_run_root,
)

from physgate.cli import main
from physgate.evaluation.tiers.store import leftovers, role_root, version_dir
from physgate.evaluation.tiers.task import id_digest
from physgate.orchestrator.run_config import RunConfig

CHECKS = "physgate.evaluation.tiers.checks"


def _path(made: StandInStore) -> Path:
    path: Path = api(f"{CHECKS}.check_path")(made.store, "control", made.version)
    return path


def _read(made: StandInStore) -> Any:  # noqa: ANN401
    from physgate.evaluation.tiers.manifest import read_version

    manifest = read_version(version_dir(made.store, "control", made.version))
    return api(f"{CHECKS}.read_check")(made.store, "control", made.version, manifest=manifest)


def _reason(exc: BaseException) -> str:
    return str(getattr(exc, "context", {}).get("refused_because"))


@pytest.fixture
def made(tmp_path: Path) -> StandInStore:
    return stand_in_store(tmp_path / "s", flagged=(0,))


@pytest.fixture
def unchecked(tmp_path: Path) -> StandInStore:
    return stand_in_store(tmp_path / "u", checked=False)


def test_the_record_lies_beside_its_version_and_holds_counts_and_digests_alone(
    made: StandInStore,
) -> None:
    path = _path(made)
    assert path.parent == role_root(made.store, "control"), "the record lies in the role's root"
    assert path.name == f"{made.version}.check.json"
    assert not (version_dir(made.store, "control", made.version) / path.name).exists()
    record = _read(made)
    assert (record.tasks, record.all_yes, record.flagged) == (
        8,
        7,
        (id_digest(made.tasks["held_out"][0].id),),
    )
    text = path.read_text()
    for task in made.tasks["held_out"]:
        assert task.id not in text and task.brief not in text, "a held-out task is named"
    assert leftovers(made.store)["work_left"] == 0, "a sound record is out of place"


def test_a_second_record_of_a_version_is_refused_and_the_first_kept(made: StandInStore) -> None:
    before = _path(made).read_bytes()
    with pytest.raises(api(f"{CHECKS}.CheckError")) as refused:
        record_check(made.store, made.version, [])
    assert _reason(refused.value) == "check_recorded", "a second check replaced the first"
    assert _path(made).read_bytes() == before


def _edit(made: StandInStore, how: str) -> None:
    path = _path(made)
    body = json.loads(path.read_text())
    if how == "a flagged task taken out":
        body["flagged"], body["all_yes"] = [], body["all_yes"] + 1
        path.write_text(json.dumps(body))
    elif how == "a count changed":
        body["all_yes"] = 8
        path.write_text(json.dumps(body))
    elif how == "a link":
        other = path.with_name("elsewhere.json")
        path.rename(other)
        path.symlink_to(other)
    elif how == "too large":
        path.write_text(json.dumps({**body, "padding": "x" * (128 * 1024)}))
    elif how == "not a record":
        path.write_text("not a record")
    elif how == "another tier digest":
        # Re-signed, so it names itself: it is the tier the version's manifest names that differs.
        path.unlink()
        record_check(made.store, made.version, [], tier_sha256="f" * 64)


@pytest.mark.parametrize(
    ("how", "reason"),
    [
        ("a flagged task taken out", "check_record_changed"),
        ("a count changed", "check_record_changed"),
        ("a link", "check_record_unreadable"),
        ("too large", "check_record_unreadable"),
        ("not a record", "check_record_unreadable"),
        ("another tier digest", "check_record_not_the_version"),
    ],
)
def test_a_record_changed_by_hand_or_not_the_version_s_is_refused_as_read(
    made: StandInStore, how: str, reason: str
) -> None:
    _edit(made, how)
    with pytest.raises(api(f"{CHECKS}.CheckError")) as refused:
        _read(made)
    assert _reason(refused.value) == reason, "a record that is not the check's own was read"
    if how == "too large":
        assert "larger than any record" in str(refused.value), "read past the record's bound"


@pytest.mark.parametrize("how", ["a flagged task taken out", "a link", "not a record"])
def test_a_record_that_does_not_read_lies_out_of_place_and_nothing_starts(
    made: StandInStore, how: str
) -> None:
    _edit(made, how)
    assert leftovers(made.store)["work_left"] >= 1, "a broken record was taken as in place"


def test_a_stray_file_under_a_record_s_name_lies_out_of_place(unchecked: StandInStore) -> None:
    stray = role_root(unchecked.store, "control") / f"{'e' * 64}.check.json"
    stray.write_text(json.dumps({"id": "a task's copy"}))
    assert leftovers(unchecked.store)["work_left"] == 1


def _status(capsys: pytest.CaptureFixture[str], store: Path) -> dict[str, Any]:
    main(["tiers", "status", "--store", str(store)])
    out = capsys.readouterr().out
    found: dict[str, Any] = json.loads(out.strip().splitlines()[-1])
    return found


def test_tiers_status_shows_each_version_s_check_by_its_counts_alone(
    made: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["tiers", "status", "--store", str(made.store)])
    out = capsys.readouterr().out
    (version,) = json.loads(out.strip().splitlines()[-1])["versions"]
    assert version["check"] == {"tasks": 8, "all_yes": 7, "flagged": 1, "source": "check"}
    assert id_digest(made.tasks["held_out"][0].id) not in out, "status names a flagged task"
    for task in made.tasks["held_out"]:
        assert task.id not in out


def test_tiers_status_shows_a_version_with_no_check_and_a_record_refused(
    unchecked: StandInStore, made: StandInStore, capsys: pytest.CaptureFixture[str]
) -> None:
    (version,) = _status(capsys, unchecked.store)["versions"]
    assert version["check"] is None
    _edit(made, "a count changed")
    (version,) = _status(capsys, made.store)["versions"]
    assert version["check"] == {"refused_because": "check_record_changed"}


def test_a_measured_run_on_a_version_with_no_check_record_is_refused(
    tmp_path: Path, unchecked: StandInStore
) -> None:
    runs = with_run_root(unchecked, tmp_path / "runs")
    said = refusal(config(unchecked.tasks["visible"][0], unchecked), runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said, "an unchecked version was measured"


def test_a_measured_decompose_started_by_hand_asks_before_it_writes_or_calls_anything(
    tmp_path: Path,
    unchecked: StandInStore,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from physgate.orchestrator import cli

    runs = with_run_root(unchecked, tmp_path / "runs")
    run = config(unchecked.tasks["visible"][0], unchecked)
    monkeypatch.setattr(cli, "_config", lambda *_a, **_k: run)
    monkeypatch.setattr(cli, "call", lambda *_a, **_k: pytest.fail("it made its model call"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "not-a-token")
    params, brief = tmp_path / "params.json", tmp_path / "brief.md"
    params.write_text(json.dumps({"auth": run.auth}))
    brief.write_text("a brief\n")
    asked = ["decompose", str(brief), "--seed", "1", "--run-id", "r1", "--params", str(params)]
    asked += ["--target", str(tmp_path / "target"), "--run-dir", str(runs / "r1")]
    code = main([*asked, "--review-root", str(runs / "r1" / "review")])
    said = "".join(capsys.readouterr())
    assert code == 2
    assert "(held_out_unchecked)" in said and "so the check is made first" in said, said
    assert not (runs / "r1").exists(), "the refused run left a directory"
    results = api("physgate.evaluation.tiers.exposure.results_refusal")
    assert results(unchecked.store, "control", unchecked.version) is None


def _of_a_kind(made: StandInStore, kind: str) -> RunConfig:
    """A run on the version's first visible task: reportable, an ablation's, or neither."""
    changes = {
        "reportable": {},
        "ablation": {"reportable": False, "ablation": True},
        "unmeasured": {"reportable": False},
    }[kind]
    return config(made.tasks["visible"][0], made, **changes)


@pytest.mark.parametrize("kind", ["reportable", "ablation"])
def test_a_new_measured_run_is_refused_before_it_leaves_the_version_no_check(
    tmp_path: Path, unchecked: StandInStore, kind: str
) -> None:
    runs = with_run_root(unchecked, tmp_path / "runs")
    run = _of_a_kind(unchecked, kind)
    said = refusal(run, runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said
    assert "so the check is made first" in said, said
    results = api("physgate.evaluation.tiers.exposure.results_refusal")
    assert results(unchecked.store, "control", unchecked.version) is None
    record_check(unchecked.store, unchecked.version, ())
    assert refusal(run, runs / "r1") is None, "a checked version's run was refused"


@pytest.mark.parametrize("why", ["a run", "a measurement"])
def test_a_new_measured_run_is_not_told_to_make_a_check_that_is_refused(
    tmp_path: Path, unchecked: StandInStore, why: str
) -> None:
    runs = with_run_root(unchecked, tmp_path / "runs")
    if why == "a run":
        harness_run(runs, unchecked.tasks["visible"][1], unchecked)
    else:
        count = api("physgate.evaluation.tiers.exposure.record_measurement")
        count(unchecked.store, "control", unchecked.version, measured="experiment", key="a" * 64)
    said = refusal(_of_a_kind(unchecked, "reportable"), runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said
    late = api("physgate.evaluation.tiers.exposure.results_refusal")(
        unchecked.store, "control", unchecked.version
    )
    assert f"and as the store reads now none may be made ({late[0]}): {late[1]}" in said, said
    assert "is made first" not in said, "it asks for a check that is refused"


@pytest.mark.parametrize("why", ["register_unreadable", "PermissionError"])
def test_where_no_look_can_tell_whether_a_check_may_be_made_the_run_is_refused_as_unchecked(
    tmp_path: Path, unchecked: StandInStore, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    from physgate.evaluation.tiers import exposure

    runs = with_run_root(unchecked, tmp_path / "runs")

    def unreadable(*_args: object) -> None:
        if why == "PermissionError":
            raise PermissionError(13, "Permission denied", str(tmp_path / "a-run"))
        raise exposure.ExposureError("a run cannot be read", refused_because=why)

    monkeypatch.setattr(exposure, "results_refusal", unreadable)
    said = refusal(_of_a_kind(unchecked, "reportable"), runs / "r1")
    assert said is not None and "(held_out_unchecked)" in said, said
    assert f"cannot be told ({why})" in said and "a-run" not in said, said
    assert "is made first" not in said


def test_a_run_that_goes_on_and_one_that_is_not_measured_are_answered_as_before(
    tmp_path: Path, unchecked: StandInStore
) -> None:
    runs = with_run_root(unchecked, tmp_path / "runs")
    assert refusal(_of_a_kind(unchecked, "unmeasured"), runs / "r1") is None
    run_dir = harness_run(runs, unchecked.tasks["visible"][0], unchecked)
    said = refusal(_of_a_kind(unchecked, "reportable"), run_dir, new_run=False)
    assert said == (
        f"the version {unchecked.version[:8]} the run is on has no record of its blind check: a "
        "held-out tier nobody checked is not scored, so no run on it is measured "
        "(held_out_unchecked)"
    )


@pytest.mark.parametrize("checked", [True, False])
def test_a_practice_version_is_held_to_its_check_record_as_before(
    tmp_path: Path, checked: bool
) -> None:
    practice = stand_in_store(tmp_path / "p", checked=checked, practice=True)
    runs = with_run_root(practice, tmp_path / "runs")
    said = refusal(_of_a_kind(practice, "reportable"), runs / "r1")
    assert (said is None) is checked, said


def test_a_measured_run_on_a_version_whose_record_was_changed_is_refused(
    tmp_path: Path, made: StandInStore
) -> None:
    runs = with_run_root(made, tmp_path / "runs")
    run = config(made.tasks["visible"][0], made)
    assert refusal(run, runs / "r1") is None
    _edit(made, "a count changed")
    said = refusal(run, runs / "r1")
    assert said is not None and "(check_record_changed)" in said


# -------------------------------------------------------------- written whole, once


def _stray_names(made: StandInStore) -> list[str]:
    """Every name the write may have left beside the record or beneath the withheld root."""
    from physgate.evaluation.tiers.store import withheld_root

    return sorted(
        p.name
        for place in (role_root(made.store, "control"), withheld_root(made.store, "control"))
        for p in place.iterdir()
        if ".check." in p.name and not p.name.endswith(".check.json")
    )


def test_the_record_is_written_whole_and_leaves_no_temporary_name(
    unchecked: StandInStore,
) -> None:
    record = record_check(unchecked.store, unchecked.version, [])
    path = _path(unchecked)
    assert path.stat().st_nlink == 1, "the record has a second name"
    assert _stray_names(unchecked) == [], "the write left a temporary name"
    assert _read(unchecked) == record
    assert leftovers(unchecked.store)["work_left"] == 0


def test_a_write_that_fails_before_the_record_is_in_place_leaves_none(
    unchecked: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A crash after the bytes are written and before they are put in place: no record, not an
    # empty one, and the store is not stopped by what was left.
    checks = __import__(CHECKS, fromlist=["os"])

    def crashed(*_: Any, **__: Any) -> None:  # noqa: ANN401
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(checks.os, "rename", crashed)
    with pytest.raises(api(f"{CHECKS}.CheckError")) as refused:
        record_check(unchecked.store, unchecked.version, [])
    monkeypatch.undo()
    assert _reason(refused.value) == "check_record_unwritten"
    assert not os.path.lexists(_path(unchecked)), "a cut write left a record"
    assert _stray_names(unchecked) == [], "a cut write left its temporary name"
    assert _read(unchecked) is None and leftovers(unchecked.store)["work_left"] == 0


def test_a_record_that_came_while_another_was_written_is_never_replaced(
    made: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The record is there, unseen by the writer's first look; the look under the lock still
    # finds it, and the record is not replaced.
    before = _path(made).read_bytes()
    checks = __import__(CHECKS, fromlist=["os"])
    real = os.path.lexists
    looks: list[str] = []

    def first_look_misses(path: Any) -> bool:  # noqa: ANN401
        looks.append(str(path))
        return False if len(looks) == 1 else real(path)

    monkeypatch.setattr(checks.os.path, "lexists", first_look_misses)
    with pytest.raises(api(f"{CHECKS}.CheckError")) as refused:
        record_check(made.store, made.version, [])
    monkeypatch.undo()
    assert _reason(refused.value) == "check_recorded", "a record was replaced"
    assert _path(made).read_bytes() == before
    assert _stray_names(made) == []


def test_the_harness_puts_a_record_in_place_without_a_second_name(
    unchecked: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks = __import__(CHECKS, fromlist=["os"])

    def linked(*_: Any, **__: Any) -> None:  # noqa: ANN401
        pytest.fail("the record was put in place by a second name")

    monkeypatch.setattr(checks.os, "link", linked)
    record_check(unchecked.store, unchecked.version, [])
    assert _path(unchecked).stat().st_nlink == 1


@pytest.mark.parametrize("how", ["not a record", "a flagged task taken out"])
def test_a_record_that_cannot_be_read_says_which_file_and_what_a_person_does(
    made: StandInStore, how: str
) -> None:
    _edit(made, how)
    with pytest.raises(api(f"{CHECKS}.CheckError")) as refused:
        _read(made)
    words = str(refused.value)
    assert str(_path(made)) in words, "the refusal does not name the file"
    assert "delete it by hand" in words and "deliberate act" in words, words
    assert "refused once the register holds a measurement" in words, words
