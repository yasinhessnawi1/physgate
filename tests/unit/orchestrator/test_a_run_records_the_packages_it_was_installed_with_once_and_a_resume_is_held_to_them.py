"""A run records every package of its hooks' installation once, and a resume is held to that list.

The list stands on the run's first installation line, which is written before anything is spawned.
A later command compares what it finds with it, wherever the installation lies and whether it was
built or found, and adds no list of its own. A run recorded before the list existed has a first
installation line without one: it goes on as it did, on any packages, and gains no list, since
what its earlier sessions ran on is not known.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeDispatcher, FakeGate, FakeReviewer, Rig, plan
from test_the_physgate_command_starts_and_decides import _run_args, fake_binary

from physgate.cli import main
from physgate.evaluation.observe.sequence import RunView
from physgate.orchestrator import cli as orchestrator_cli
from physgate.orchestrator.cli import Registrations
from physgate.orchestrator.events import InstallChecked, first_install, read_events
from physgate.orchestrator.install import (
    MANIFEST_NAME,
    build_record_path,
    install_manifest,
    write_build_record,
)
from physgate.orchestrator.loop import Loop
from physgate.orchestrator.packages import InstalledPackage

LISTED = [{"name": "physgate", "version": "0.0.0"}, {"name": "pint", "version": "0.26.1"}]
PACKAGES = tuple(InstalledPackage(**one) for one in LISTED)
#: An installation line as it was written before the list existed.
OLD_LINE = (
    '{"seq":1,"ts":"2026-12-20T12:00:00.000000Z","run_id":"run-1","gate_mode":"on",'
    '"kind":"install_checked","path":"/i","action":"checked","seconds":0.35,"entries":2114}'
)


class WentOnError(Exception):
    """The command passed every check and wrote its lines: the loop was about to be driven."""


@pytest.fixture
def run_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy-not-a-credential")
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(fake_binary(tmp_path, "2.1.272")))
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)

    def driven(self: Loop, *_args: Any, **_kwargs: Any) -> Any:  # noqa: ANN401
        raise WentOnError

    monkeypatch.setattr(Loop, "run", driven)
    monkeypatch.setattr(Loop, "resume", driven)
    rig = Rig(tmp_path / "run")
    loop = rig.open()
    loop.start(plan("s1"))
    loop.close()
    return rig.run_dir


def _give(tmp_path: Path, command: str, install: Path | None = None) -> int | str:
    """The command's exit status, or ``went on`` where it came to drive the run."""
    args = [command, *_run_args(tmp_path)[1:]]
    if install is not None:
        args[args.index("--install") + 1] = str(install)
    registrations = Registrations(gate=FakeGate(), reviewers={"electrical": FakeReviewer()})
    try:
        return main(args, registrations)
    except WentOnError:
        return "went on"


def _goes_on(tmp_path: Path, command: str, install: Path | None = None) -> None:
    assert _give(tmp_path, command, install) == "went on"


def _lines(run_dir: Path) -> list[dict[str, Any]]:
    found = [json.loads(raw) for raw in (run_dir / "events.jsonl").read_text().splitlines()]
    return [one for one in found if one["kind"] == "install_checked"]


def _holding_another_pint(tmp_path: Path) -> Path:
    """Another whole installation, held to its own build, with another version of one package."""
    other = tmp_path / "other"
    shutil.copytree(tmp_path / "install", other)
    (stated,) = other.glob("lib/python3.12/site-packages/pint-*.dist-info/METADATA")
    stated.write_text("Name: Pint\nVersion: 0.26.2\n")
    (other / MANIFEST_NAME).unlink()
    (other / MANIFEST_NAME).write_text(json.dumps(install_manifest(other)))
    write_build_record(other)
    return other


def test_the_first_command_records_the_list_and_a_later_one_adds_none(
    tmp_path: Path, run_dir: Path
) -> None:
    _goes_on(tmp_path, "run")
    _goes_on(tmp_path, "resume")
    first, second = _lines(run_dir)
    assert first.get("packages") == LISTED
    assert "packages" not in second


def test_a_resume_on_other_packages_is_refused_and_writes_nothing(
    tmp_path: Path, run_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _goes_on(tmp_path, "run")
    other = _holding_another_pint(tmp_path)
    before = (run_dir / "events.jsonl").read_bytes()
    capsys.readouterr()
    assert _give(tmp_path, "resume", other) == 2
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert "packages this run recorded when it started" in error["error"]
    assert error["other_version"] == "pint 0.26.2, not 0.26.1"
    assert (run_dir / "events.jsonl").read_bytes() == before
    _goes_on(tmp_path, "resume")  # on the packages it recorded, it goes on


def test_an_installation_built_for_a_resume_is_held_to_the_list_too(
    tmp_path: Path,
    run_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _goes_on(tmp_path, "run")
    other = _holding_another_pint(tmp_path)

    def build(dest: Path, _root: Path) -> Path:
        shutil.copytree(other, dest)
        shutil.copy(build_record_path(other), build_record_path(dest))
        return dest / "bin" / "physgate"

    monkeypatch.setattr(orchestrator_cli, "prepare_install", build)
    capsys.readouterr()
    assert _give(tmp_path, "resume", tmp_path / "fresh") == 2
    assert "packages this run recorded when it started" in capsys.readouterr().err


@pytest.mark.parametrize("other", [False, True], ids=["the same packages", "another version"])
def test_a_run_recorded_before_the_list_goes_on_and_gains_none(
    tmp_path: Path, run_dir: Path, other: bool
) -> None:
    old = json.loads(OLD_LINE)
    log = run_dir / "events.jsonl"
    old["seq"] = len(log.read_text().splitlines())
    # Appended as an earlier process would have left it, through no account of this one's.
    log.write_bytes(log.read_bytes() + json.dumps(old, separators=(",", ":")).encode() + b"\n")
    _run_args(tmp_path)
    _goes_on(tmp_path, "resume", _holding_another_pint(tmp_path) if other else None)
    assert len(_lines(run_dir)) == 2
    assert not any("packages" in one for one in _lines(run_dir))


def test_only_the_first_installation_line_lists_the_run_s_packages() -> None:
    first = InstallChecked.model_validate_json(OLD_LINE)
    later = first.model_copy(update={"seq": 2, "packages": PACKAGES})
    assert first_install([first, later]) is first
    assert first_install([later, first]) is later
    assert first_install([]) is None


def test_a_line_written_before_the_list_reads_back_with_its_bytes() -> None:
    line = InstallChecked.model_validate_json(OLD_LINE)
    assert line.packages is None and line.model_dump_json() == OLD_LINE


def test_a_line_with_the_list_reads_back_whole_and_an_empty_list_is_refused() -> None:
    given = {**json.loads(OLD_LINE), "packages": LISTED}
    line = InstallChecked.model_validate_json(json.dumps(given))
    assert line.packages == PACKAGES
    assert json.loads(line.model_dump_json()) == given
    with pytest.raises(ValueError, match="packages"):
        InstallChecked.model_validate_json(json.dumps({**given, "packages": []}))


def _ends(root: Path, packages: tuple[InstalledPackage, ...] | None) -> tuple[bytes, Any]:
    rig = Rig(root, dispatcher=FakeDispatcher())
    loop = rig.open()
    loop.start(plan("s1"))
    line = InstallChecked(
        **loop.record.envelope(),
        path="/i",
        action="checked",
        seconds=0.1,
        entries=1,
        packages=packages,
    )
    loop.record.emit(line)
    assert loop.run().kind == "done"
    statuses = {name: one.status for name, one in loop.state.subtasks.items()}
    loop.close()
    assert line in read_events(root / "events.jsonl")
    return (root / "ledger.jsonl").read_bytes(), statuses


def test_replay_comes_to_the_same_state_with_and_without_the_list(tmp_path: Path) -> None:
    with_list, without = _ends(tmp_path / "a", PACKAGES), _ends(tmp_path / "b", None)
    assert with_list == without


def test_a_rerun_of_a_run_recorded_before_the_list_does_not_part_from_it_there(
    tmp_path: Path, run_dir: Path
) -> None:
    view = RunView(run_dir)
    old = json.loads(OLD_LINE)
    assert view.line({**old, "packages": LISTED}) == view.line(old)
