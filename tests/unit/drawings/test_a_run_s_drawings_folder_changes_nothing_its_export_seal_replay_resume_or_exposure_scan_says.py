"""A finished run's ``drawings/`` folder changes nothing its export, seal, replay or scans say.

``physgate drawing run RUN`` writes a folder inside a finished run's directory, and a run's
directory is what the run's other readers hold to its records. The folder may lie there only
while each of them says exactly what it said without it. Each reader is run here on a run of its
own rig, the folder is added as the command lays it out (a part's folder, an index, an older
drawing set aside, a release file), and the reader is run again:

- **the whole-design export** writes the same answer and the same record, byte for byte, opens
  and lists nothing in the folder, and leaves the run's own files as they were;
- **a sealed series record** is read back as the same bytes;
- **the run opened again** replays to the same step and resumes as it resumed without the
  folder: the same lines, no incident, no halt, nothing dispatched;
- **the exposure register's walk** finds the same exposures and reads the run root whole;
- **the harness checkout** a run is held to is read as the same state.

A row that could not fail proves nothing, so each reader that looks at the run's directory has a
row where the folder is made to break the reader's own rule, and the reader says so: a second
name for a sealed record, a second name for the event log, a ``run.json`` directly in the folder,
the folder as a link to a directory, a run kept in the harness checkout itself.
"""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_UNIT = Path(__file__).resolve().parents[1]
for _rig in ("orchestrator", "series", "evaluation/exposure"):
    if str(_UNIT / _rig) not in sys.path:
        sys.path.insert(0, str(_UNIT / _rig))

from exposure_fixtures import (  # noqa: E402
    StandInStore,
    config,
    harness_run,
    incident_in,
    refusal,
    stand_in_store,
    with_run_root,
)
from loop_fakes import FakeDispatcher, Rig, plan  # noqa: E402
from orch_helpers import make_config  # noqa: E402
from series_fixture import encode, record_dict  # noqa: E402

from physgate.evaluation.tiers import exposure  # noqa: E402
from physgate.evaluation.whole.export import export_whole_run, record_path  # noqa: E402
from physgate.orchestrator.events import (  # noqa: E402
    Event,
    Halted,
    Incident,
    OsLayerChecked,
    SessionSpawned,
    parse_events,
    read_events,
)
from physgate.orchestrator.exceptions import RunConfigError  # noqa: E402
from physgate.orchestrator.loop import Loop  # noqa: E402
from physgate.orchestrator.replay import replay  # noqa: E402
from physgate.orchestrator.run_config import harness_state, require_harness  # noqa: E402
from physgate.orchestrator.trajectory import Seal, seal  # noqa: E402
from physgate.oslayer.probe import Present  # noqa: E402
from physgate.series.exceptions import RecordTamperedError  # noqa: E402
from physgate.series.reader import read_sealed_bytes  # noqa: E402
from physgate.series.reader import record_path as series_record_path  # noqa: E402
from physgate.state.store import Store  # noqa: E402

_HERE = Path(__file__).resolve().parent
_PLATE = _HERE / "plate_drawing"
_FEATURES = _HERE / "feature_parts" / "plate.features.json"
_PMI = _HERE / "pmi_files" / "plate.pmi.step"
_RECORDED = _UNIT / "evaluation" / "whole" / "recorded_runs"

FOLDER = "drawings"
OLDER = "plate.0123456789abcdef"
#: What the command writes for a part, and the release file a person's approve leaves beside it.
PART_FILES = [
    "plate.drawing.json",
    "plate.features.json",
    "plate.pmi.step",
    "plate.projection.json",
    "plate.release.json",
    "plate.result.json",
    "plate.svg",
]


# --- the folder, as the command lays it out ---------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def add_drawings(run: Path) -> Path:
    """Put a drawings folder in ``run``: one part, its index, an older drawing and a release."""
    folder = run / FOLDER
    part = folder / "plate"
    part.mkdir(parents=True)
    for source in sorted(_PLATE.iterdir()):
        shutil.copyfile(source, part / source.name)
    shutil.copyfile(_FEATURES, part / "plate.features.json")
    shutil.copyfile(_PMI, part / "plate.pmi.step")
    record = _sha256(part / "plate.drawing.json")
    released = {"kind": "drawing_release", "part": "plate", "record_sha256": record}
    (part / "plate.release.json").write_text(json.dumps(released) + "\n", encoding="utf-8")
    older = folder / "_superseded" / OLDER
    older.mkdir(parents=True)
    for source in sorted(part.iterdir()):
        shutil.copyfile(source, older / source.name)
    index = {
        "kind": "drawings",
        "schema": 1,
        "drawings": [
            {"part": "plate", "record": {"file": "plate/plate.drawing.json", "sha256": record}}
        ],
        "superseded": [{"part": "plate", "folder": f"_superseded/{OLDER}"}],
        "not_drawn": [],
    }
    (folder / "drawings.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    return folder


def _digests(run: Path) -> dict[str, str]:
    """Every file of the run outside its drawings folder, by its path and sha256."""
    return {
        str(path.relative_to(run)): _sha256(path)
        for path in sorted(run.rglob("*"))
        if path.is_file() and not path.is_symlink() and FOLDER not in path.relative_to(run).parts
    }


def _watch(patch: pytest.MonkeyPatch) -> list[str]:
    """Every path opened or listed from here on, through ``os`` and ``open``, in order."""
    seen: list[str] = []

    def recording(real: Any) -> Any:  # noqa: ANN401 - any of the four calls
        def call(path: Any, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            seen.append(os.fsdecode(path) if isinstance(path, str | bytes | os.PathLike) else "")
            return real(path, *args, **kwargs)

        return call

    patch.setattr(os, "open", recording(os.open))
    patch.setattr(os, "scandir", recording(os.scandir))
    patch.setattr(os, "listdir", recording(os.listdir))
    patch.setattr(io, "open", recording(io.open))
    patch.setattr(builtins, "open", recording(builtins.open))
    return seen


def _in(folder: Path, seen: list[str]) -> list[str]:
    """What was opened or listed in ``folder``: by its path, or by a name relative to a run."""
    return [
        path
        for path in seen
        if Path(path).is_relative_to(folder)
        or (not os.path.isabs(path) and FOLDER in Path(path).parts)
    ]


def test_the_folder_the_rows_add_is_plain_files_in_real_directories_and_holds_no_run_json(
    tmp_path: Path,
) -> None:
    # Red if the rows' own folder stopped being what the command writes: every row below would
    # then be about another folder.
    run = tmp_path / "run"
    run.mkdir()
    folder = add_drawings(run)
    assert sorted(p.name for p in folder.iterdir()) == ["_superseded", "drawings.json", "plate"]
    assert sorted(p.name for p in (folder / "plate").iterdir()) == PART_FILES
    assert sorted(p.name for p in (folder / "_superseded" / OLDER).iterdir()) == PART_FILES
    entries = sorted(folder.rglob("*"))
    assert not [p for p in entries if p.is_symlink()]
    assert not [p for p in entries if p.is_file() and p.stat().st_nlink != 1]
    assert not [p for p in entries if p.name == "run.json"]


# --- (a) the whole-design export --------------------------------------------------------------

_LOOP = {
    "sensor_delay": (0.0048, "s"),
    "compute_delay": (0.002, "s"),
    "period": (0.01, "s"),
    "command_limit": (0.75, "1"),
    "angle_gain": (1.6643, "1/rad"),
    "rate_gain": (0.191, "s/rad"),
    "distance_gain": (0.2853, "1/m"),
    "speed_gain": (1.3421, "s/m"),
}
_SETTINGS = {
    "update_rate": (100, "Hz"),
    "gyro_output_data_rate": (208, "Hz"),
    "gyro_full_scale": (1000, "deg/s"),
    "pwm_frequency": (20000, "Hz"),
    "pwm_full_scale": (400, "count"),
    "encoder_counts_per_wheel_revolution": (1322.9, "count"),
    "gyro_sensitivity": (28.571, "count*s/deg"),
}


def _node(node_id: str, values: dict[str, tuple[float, str]], owner: str) -> dict[str, Any]:
    return {
        "id": node_id,
        "kind": "module",
        "domain": owner,
        "owner_role": owner,
        "quantities": {
            name: {"value": value, "unit": unit, "source": "fixture", "written_by": owner}
            for name, (value, unit) in values.items()
        },
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "none",
        "updated": "2026-11-20",
    }


def _graph_run(root: Path, recorded: str) -> Path:
    """A run whose store states a controller and its settings, with a recorded run's event log."""
    run = Path(os.path.realpath(root)) / "run"
    (run / "store").mkdir(parents=True)
    (run / "events.jsonl").write_bytes((_RECORDED / f"{recorded}.jsonl").read_bytes())
    store = Store(run / "store")
    try:
        for node in (
            _node("balance.controller", _LOOP, "control"),
            _node("firmware.loop_timing", _SETTINGS, "firmware"),
        ):
            written = store.write_node(node, node["owner_role"])
            assert written.accepted, written.reason
    finally:
        store.close()
    return run


def test_the_export_writes_the_same_answer_and_record_and_reads_nothing_in_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Red if the export came to read, list or digest anything of the run but its store and its
    # event log: the answer's or the record's bytes would differ, or a path in the folder would
    # be opened or listed.
    run = _graph_run(tmp_path, "finished")
    files = _digests(run)
    without = Path(os.path.realpath(tmp_path)) / "without" / "whole_run.json"
    first = export_whole_run(run, without)
    assert first.status == "exported"
    folder = add_drawings(run)
    within = Path(os.path.realpath(tmp_path)) / "with" / "whole_run.json"
    with monkeypatch.context() as patch:
        seen = _watch(patch)
        second = export_whole_run(run, within)
    assert second == first
    assert within.read_bytes() == without.read_bytes()
    assert record_path(within).read_bytes() == record_path(without).read_bytes()
    assert [p for p in seen if p.startswith(str(run))], "the watch saw none of the export's reads"
    assert _in(folder, seen) == []
    assert _digests(run) == files


def test_a_run_the_export_calls_unfinished_is_still_unfinished_with_the_folder_in_it(
    tmp_path: Path,
) -> None:
    # Red if the folder's presence came to count for a run's end.
    run = _graph_run(tmp_path, "unfinished")
    out = Path(os.path.realpath(tmp_path)) / "answers"
    first = export_whole_run(run, out / "first.json")
    add_drawings(run)
    second = export_whole_run(run, out / "second.json")
    assert (first.status, second) == ("unfinished", first)
    assert not out.exists()


# --- (b) a sealed series record ---------------------------------------------------------------


def _sealed(run: Path) -> tuple[Path, Seal]:
    body = encode(record_dict())
    path = series_record_path(run, "control-8f3ac4", 1, "session-1", "step_nominal")
    path.parent.mkdir(parents=True)
    path.write_bytes(body)
    return path, seal(body)


def test_a_sealed_series_record_is_read_back_as_the_same_bytes_with_the_folder_beside_it(
    tmp_path: Path,
) -> None:
    # Red if the seal came to cover more of the run than the record's own file, or the reader
    # came to refuse a run directory holding a name it does not know.
    run = Path(os.path.realpath(tmp_path)) / "run"
    path, held = _sealed(run)
    before = read_sealed_bytes(path, held)
    add_drawings(run)
    assert read_sealed_bytes(path, held) == before
    assert seal(before) == held


def test_a_second_name_for_a_sealed_record_inside_the_folder_is_refused_by_the_reader(
    tmp_path: Path,
) -> None:
    # The reader does look past the bytes: the one thing the folder could do to a sealed record
    # is name its file again, and that is refused. So the folder holds no hard link.
    run = Path(os.path.realpath(tmp_path)) / "run"
    path, held = _sealed(run)
    folder = add_drawings(run)
    os.link(path, folder / "plate" / "step_nominal.json")
    with pytest.raises(RecordTamperedError, match="another name"):
        read_sealed_bytes(path, held)


# --- (c) the run replayed, and opened again ---------------------------------------------------

PRESENT = Present(mechanism="seatbelt", claude_version="2.1.301")
ACT = {"queue_decisions": "act", "os_layer": PRESENT}
HELD = ("events.jsonl", "ledger.jsonl", "queue.jsonl", "writes.jsonl")


def _layer(loop: Loop) -> None:
    loop.record.emit(
        OsLayerChecked.model_validate(
            {**loop.record.envelope(), "state": PRESENT, "as_recorded": None}
        )
    )


def _ended(run: Path, *, act: bool) -> Rig:
    """A run driven to its end and closed, as the process that ran it left it."""
    run.mkdir(parents=True)
    rig = Rig(
        run,
        dispatcher=FakeDispatcher(trajectories=run / "sessions"),
        config_overrides=dict(ACT) if act else {},
    )
    loop = rig.open()
    loop.start(plan("s1"))
    if act:
        _layer(loop)
    assert loop.run().kind == "done"
    loop.close()
    return rig


def _events(run: Path) -> list[Event]:
    return list(read_events(run / "events.jsonl"))


def _again(rig: Rig, *, act: bool) -> tuple[str, list[Event]]:
    """Open the run again as a later command does and resume it: its step, the lines it wrote."""
    was = len(_events(rig.run_dir))
    loop = rig.open()
    try:
        if act:
            _layer(loop)
        kind = loop.resume().kind
    finally:
        loop.close()
    return kind, _events(rig.run_dir)[was:]


def _next(run: Path) -> str:
    """The step the run's event log replays to."""
    log = run / "events.jsonl"
    return replay(parse_events(log.read_bytes(), log=str(log))).next_step().kind


def _said(events: list[Event]) -> list[dict[str, Any]]:
    """Each line but for its place in the log and its time."""
    return [event.model_dump(mode="json", exclude={"seq", "ts"}) for event in events]


@pytest.mark.parametrize("act", [True, False], ids=["act", "record"])
def test_a_run_opened_again_with_the_folder_replays_and_resumes_as_it_did_without_it(
    tmp_path: Path, act: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Red if replay, the opening of the run's records or the resume's checks came to read the
    # run's directory beyond the records they name: another step, another line, an incident, a
    # halt, a session, or a path in the folder opened or listed.
    run = Path(os.path.realpath(tmp_path)) / "run"
    rig = _ended(run, act=act)
    step = _next(run)
    kind, plain = _again(rig, act=act)
    assert (step, kind) == ("done", "done")
    spawned = len(rig.dispatcher.requests)
    records = {name: (run / name).read_bytes() for name in HELD}
    folder = add_drawings(run)
    assert {name: (run / name).read_bytes() for name in HELD} == records
    assert _next(run) == step
    with monkeypatch.context() as patch:
        seen = _watch(patch)
        kind, added = _again(rig, act=act)
    assert kind == "done"
    assert _said(added) == _said(plain)
    assert not [e for e in added if isinstance(e, Incident | Halted | SessionSpawned)]
    assert len(rig.dispatcher.requests) == spawned
    assert [p for p in seen if p.startswith(str(run))], "the watch saw none of the resume's reads"
    assert _in(folder, seen) == []
    assert _next(run) == step


def test_a_second_name_for_the_event_log_inside_the_folder_halts_the_run_opened_again(
    tmp_path: Path,
) -> None:
    # The resume does hold the run's records against the directory: a second name for one of
    # them, wherever it lies, is a change. So the folder holds no hard link to a run's record.
    run = Path(os.path.realpath(tmp_path)) / "run"
    rig = _ended(run, act=False)
    folder = add_drawings(run)
    second = folder / "plate" / "events.jsonl"
    os.link(run / "events.jsonl", second)
    was = len(_events(run))
    loop = rig.open()
    try:
        with pytest.raises(Exception):  # noqa: B017, PT011 - the resume refuses a halted run
            loop.resume()
    finally:
        loop.close()
    incidents = [e for e in _events(run)[was:] if isinstance(e, Incident)]
    assert [e.cause for e in incidents] == ["run_records_changed"]
    assert str(second) in incidents[0].detail
    assert _next(run) == "halted"


# --- (d) the exposure register's walk ---------------------------------------------------------


@pytest.fixture
def made(tmp_path: Path) -> StandInStore:
    return stand_in_store(tmp_path / "s")


def _runs(tmp_path: Path, made: StandInStore) -> tuple[Path, Path, Path]:
    """A registered run root holding a run that ended and a run with a held-out read in its log."""
    root = with_run_root(made, tmp_path / "runs")
    ended = harness_run(root, made.tasks["visible"][1], made)
    exposed = harness_run(root, made.tasks["visible"][2], made, ended=False)
    incident_in(exposed)
    return root, ended, exposed


def _walked(root: Path) -> exposure._Walk:
    walk = exposure._Walk(runs=[], records=[])
    exposure._walk(root, walk, required=True)
    return walk


def test_the_exposure_scan_finds_the_same_and_reads_the_root_whole_with_the_folder_in_each_run(
    tmp_path: Path, made: StandInStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Red if the walk came to enter a run's directory, to parse a file there, or to refuse a
    # name it does not know: another finding, a root not read whole, another refusal of a new
    # measured run, or a path in a folder opened or listed.
    root, ended, exposed = _runs(tmp_path, made)
    asked = config(made.tasks["visible"][0], made)
    before = exposure.survey(made.store, "control", [root])
    assert len(before.findings) == 1, "the rows' exposure was not found: equal would be empty"
    assert (before.missing, before.unread, before.places) == ((), (), ())
    versions = exposure.exposed_versions(made.store, "control")
    said = refusal(asked, root / "r-new")
    walk = _walked(root)
    folders = [add_drawings(ended), add_drawings(exposed)]
    with monkeypatch.context() as patch:
        seen = _watch(patch)
        after = exposure.survey(made.store, "control", [root])
    assert after == before
    assert [p for p in seen if p.startswith(str(root))], "the watch saw none of the walk's reads"
    assert [p for folder in folders for p in _in(folder, seen)] == []
    assert exposure.exposed_versions(made.store, "control") == versions
    assert refusal(asked, root / "r-new") == said
    # What does change: each folder is one more entry of its run's directory, counted against
    # the walk's bound on entries. Nothing beneath it is counted, since it is not entered.
    again = _walked(root)
    assert (again.runs, again.records, again.unread, again.places) == (
        walk.runs,
        walk.records,
        [],
        [],
    )
    assert again.seen == walk.seen + len(folders)


def test_a_run_json_directly_in_the_folder_leaves_the_run_root_not_read_whole(
    tmp_path: Path, made: StandInStore
) -> None:
    # The walk does look at the folder: a file named as a run's configuration directly in it
    # makes it look like a run inside a run. So the command names no file there ``run.json``.
    root, ended, _ = _runs(tmp_path, made)
    folder = add_drawings(ended)
    whole = exposure.survey(made.store, "control", [root])
    # One level further down is not looked at: the walk enters nothing inside a run.
    (folder / "plate" / "run.json").write_text("{}\n", encoding="utf-8")
    assert exposure.survey(made.store, "control", [root]) == whole
    (folder / "run.json").write_text("{}\n", encoding="utf-8")
    hidden = exposure.survey(made.store, "control", [root])
    assert hidden.unread == (root,)
    assert hidden.places == (f"{ended.name}/{FOLDER}",)
    assert hidden.findings == whole.findings


def test_the_folder_as_a_link_to_a_directory_leaves_the_run_root_not_read_whole(
    tmp_path: Path, made: StandInStore
) -> None:
    # A linked directory in a run is not followed and is said. So the folder is a real directory.
    root, ended, _ = _runs(tmp_path, made)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    folder = add_drawings(elsewhere)
    (ended / FOLDER).symlink_to(folder, target_is_directory=True)
    hidden = exposure.survey(made.store, "control", [root])
    assert hidden.unread == (root,)
    assert hidden.places == (f"{ended.name}/{FOLDER}",)


# --- (e) the harness checkout a run is held to ------------------------------------------------


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)  # noqa: S603, S607


def _checkout(root: Path) -> Path:
    """A git checkout with one committed file, standing for the harness's own."""
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".gitignore").write_text("ignored/\n", encoding="utf-8")
    _git(root, "add", "a.py", ".gitignore")
    _git(root, "commit", "-q", "-m", "one")
    return root


def _plain_run(run: Path) -> Path:
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}\n", encoding="utf-8")
    (run / "events.jsonl").write_text("", encoding="utf-8")
    return run


@pytest.mark.parametrize("place", ["beside", "ignored"])
def test_the_harness_checkout_is_read_as_the_same_state_with_the_folder_in_a_run(
    tmp_path: Path, place: str
) -> None:
    # Red if the harness's state came to cover a run's directory: one beside the checkout, or
    # one in a place of the checkout that git is told to ignore.
    harness = _checkout(tmp_path / "harness")
    run = _plain_run(tmp_path / "run" if place == "beside" else harness / "ignored" / "run")
    recorded = harness_state(harness)
    assert recorded.clean
    add_drawings(run)
    assert harness_state(harness) == recorded
    require_harness(make_config(harness=recorded), harness_state(harness))


def test_a_run_kept_in_the_harness_checkout_itself_is_refused_once_the_folder_is_added(
    tmp_path: Path,
) -> None:
    # The state does cover every file of the checkout that is not ignored. A run kept there is
    # held to it as it stood when recorded, so a folder added to it is a changed harness: as
    # every line the run appends to its own log there already is.
    harness = _checkout(tmp_path / "harness")
    run = _plain_run(harness / "runs" / "run")
    recorded = harness_state(harness)
    assert not recorded.clean
    require_harness(make_config(harness=recorded), harness_state(harness))
    add_drawings(run)
    with pytest.raises(RunConfigError) as refused:
        require_harness(make_config(harness=recorded), harness_state(harness))
    assert refused.value.context["changed"] == "uncommitted_sha256"
