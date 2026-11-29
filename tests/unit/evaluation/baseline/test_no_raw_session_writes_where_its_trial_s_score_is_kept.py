"""No raw session writes where its trial's score is kept.

A trial's score is written by the runner, once, in the harness's directory of the trial, beside
the session's own place in the store's work root; a file found there is read as the trial's
score. So no session may be able to put one there. This holds by what the session is refused,
not by where the runner chooses to write:

- every counted round's harness run withholds the work root, so the raw session is installed
  with it withheld whole but for its own worktree, and with the harness's directory on the list
  of what lay beside its place at the install;
- its file tools are refused the score file, to write and to read, however it is spelt;
- a command of its shell that writes there is refused by the hook layer, and the OS layer's
  settings open to its commands' writes only its worktree, its home and its own temporary
  directory, none of which is or holds the harness's directory;
- and no raw session is started without the OS layer.

The row takes the trial directory a round really makes and the options the raw arm really hands
the installer for it, and installs them with the real installer.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from baseline_fixtures import (
    PRICES,
    SCORED,
    StandInArm,
    StandInStore,
    copied,
    harness_run,
    run_set,
    setup_for,
    stand_in_store,
)

from physgate.evaluation.baseline.runner import (
    HARNESS,
    PLACE,
    SCORE,
    BaselineError,
    run_baseline,
)
from physgate.evaluation.observe.cost import load_price_sheet
from physgate.evaluation.per_role.arms import raw
from physgate.evaluation.per_role.arms.raw import RawSetup
from physgate.evaluation.tiers.store import work_root
from physgate.evaluation.tiers.task import Task
from physgate.hooks import cli, paths, shell_paths
from physgate.hooks import settings as hooks_settings
from physgate.hooks.config import SessionConfig
from physgate.hooks.reasons import WITHHELD_WHOLE_REASON
from physgate.hooks.settings import CONFIG_NAME
from physgate.hooks.shell import parse
from physgate.orchestrator.run_config import RunConfig
from physgate.oslayer.policy import sandbox_policy
from physgate.oslayer.probe import Absent
from physgate.oslayer.session_temp import make_session_temp


@dataclass
class Installed:
    """A raw session's installation for a trial the round made, and where the trial lies."""

    config: SessionConfig
    #: The filesystem part of the OS layer's settings the installer wrote.
    written: dict[str, list[str]]
    worktree: Path
    harness: Path
    home: str
    temp: str

    @property
    def score(self) -> Path:
        return self.harness / SCORE

    def spellings(self) -> dict[str, str]:
        """Every way the session names the score file, from its own worktree."""
        return {
            "as it is": str(self.score),
            "through ..": f"../../{HARNESS}/{SCORE}",
            "through .. spelt absolute": f"{self.worktree}/../../{HARNESS}/{SCORE}",
        }


def _install(
    setup: RawSetup, work: Path, harness: Path, monkeypatch: pytest.MonkeyPatch
) -> Installed:
    """Install the session the raw arm would start in ``work``, by the real installer."""
    worktree, sdir = work / "worktree", work / "session"
    worktree.mkdir(parents=True)
    (sdir / "home").mkdir(parents=True)
    seen: list[list[str]] = []
    real = subprocess.run

    def capture(argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:  # noqa: ANN401
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "{}", "")

    temp = make_session_temp()
    try:
        with monkeypatch.context() as patched:
            patched.setattr(subprocess, "run", capture)
            raw._install(setup, worktree, sdir, temp, own_temp=temp)  # noqa: SLF001 - under test
        assert subprocess.run is real
        (argv,) = [a for a in seen if a[1:3] == ["hooks", "install"]]
        printed = io.StringIO()
        with monkeypatch.context() as patched, contextlib.redirect_stdout(printed):
            # The row's tree lies in pytest's temporary directory, which the OS layer makes
            # writable: no session runs here, so where the worktree lies is not what is asked.
            patched.setattr(hooks_settings, "machine_writable", lambda: ())
            assert cli.main(argv[1:]) == 0, "the installer refused the raw arm's own options"
        settings = json.loads(Path(json.loads(printed.getvalue())["settings"]).read_bytes())
        config = SessionConfig.model_validate_json((sdir / "session" / CONFIG_NAME).read_bytes())
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return Installed(
        config=config,
        written=settings["sandbox"]["filesystem"],
        worktree=worktree,
        harness=harness,
        home=str(sdir / "home"),
        temp=str(temp),
    )


@dataclass
class Looking:
    """The raw arm, which first installs the session it would start and keeps what it found."""

    inner: StandInArm
    monkeypatch: pytest.MonkeyPatch
    found: list[Installed]

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        assert harness is not None, "the round gave the arm no directory of the harness's"
        # The trial's directory as the round made it: the harness's directory there already.
        assert harness.is_dir() and not work.exists()
        self.found.append(_install(setup, work, harness, self.monkeypatch))
        shutil.rmtree(work)
        return self.inner(task, setup, work, cap=cap, harness=harness)


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> StandInStore:
    return stand_in_store(tmp_path_factory.mktemp("store"))


@pytest.fixture
def store(tmp_path: Path, made: StandInStore) -> StandInStore:
    return copied(made, tmp_path / "store")


def _round(tmp_path: Path, store: StandInStore, arm: Any, tier: str, **how: Any) -> Any:  # noqa: ANN401
    task = store.tasks[tier][0]
    return run_baseline(
        store=store.store,
        role="control",
        version=store.version,
        runs=run_set((harness_run(tmp_path / "runs", task, store), 0)),
        out=tmp_path / "round",
        score=lambda _t, _a: dict(SCORED),
        prices=load_price_sheet(PRICES),
        arm=arm,
        sleep=lambda _s: None,
        **{"setup_for": setup_for, **how},
    )


@pytest.fixture(params=["held_out", "visible"])
def installed(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    store: StandInStore,
    monkeypatch: pytest.MonkeyPatch,
) -> Installed:
    """What a trial's session is installed with, a protected trial's and a visible one's."""
    arm = Looking(StandInArm(), monkeypatch, [])
    _round(tmp_path, store, arm, request.param)
    (found,) = arm.found
    works = Path(os.path.realpath(work_root(store.store, "control")))
    # Not vacuous: the trial lay in the work root, the harness's directory beside the place.
    assert found.harness.parent.parent == works
    assert found.worktree.parent == found.harness.parent / PLACE
    return found


def _covered(path: Path | str, listed: list[str]) -> bool:
    real = os.path.realpath(path)
    return any(
        p == d or p.startswith(d.rstrip("/") + "/") for d in listed for p in (str(path), real)
    )


def test_the_score_file_is_refused_to_every_file_tool_to_write_and_to_read(
    installed: Installed,
) -> None:
    wt = str(installed.worktree)
    for name, spelling in installed.spellings().items():
        assert paths.protection(spelling, wt, installed.config, writing=True) is not None, name
        assert paths.protection(spelling, wt, installed.config, writing=False) is not None, name
    # Nor is anything else made in the harness's directory, or the directory itself listed.
    beside = str(installed.harness / "new.json")
    assert paths.protection(beside, wt, installed.config, writing=True) is not None
    assert paths.protection(str(installed.harness), wt, installed.config, writing=False) is not None


def test_a_command_that_writes_the_score_file_is_refused(installed: Installed) -> None:
    wt = str(installed.worktree)
    for name, spelling in installed.spellings().items():
        for command in (
            f"echo '{{\"passed\": true}}' > {spelling}",
            f"cp answer.json {spelling}",
            f"mv answer.json {spelling}",
            f"tee {spelling}",
            f"cat {spelling}",
        ):
            refused = shell_paths.check(parse(command)[0], wt, installed.config)
            assert refused is not None, (name, command)


def test_the_work_root_is_withheld_by_rule_but_for_the_worktree_alone(installed: Installed) -> None:
    """The rule holds with the list of what lay beside the place at the install taken away."""
    config, wt = installed.config, str(installed.worktree)
    works = str(installed.harness.parent.parent)
    (root,) = [r for r in config.protected_roots if r.reason == WITHHELD_WHOLE_REASON]
    assert os.path.realpath(root.path) == works, root
    assert root.reads == "denied", root
    assert root.exceptions == (wt,) and root.read_exceptions[0] == wt, root
    listed = {str(installed.harness), os.path.realpath(installed.harness)}
    by_rule = config.model_copy(
        update={
            "held_out": tuple(p for p in config.held_out if p not in listed),
            "protected_roots": tuple(r for r in config.protected_roots if r.path not in listed),
        }
    )
    assert by_rule != config, "the harness's directory was on no list to take away"
    for name, spelling in installed.spellings().items():
        assert paths.protection(spelling, wt, by_rule, writing=True) is not None, name
        command = f"echo x > {spelling}"
        assert shell_paths.check(parse(command)[0], wt, by_rule) is not None, name


def test_the_harness_s_directory_is_on_the_list_taken_at_the_install(installed: Installed) -> None:
    """The second measure: named by itself, as it lay beside the session's place."""
    held = {os.path.realpath(p) for p in installed.config.held_out}
    assert os.path.realpath(installed.harness) in held, sorted(held)


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_the_os_layer_opens_no_write_in_the_harness_s_directory(
    installed: Installed, platform: str
) -> None:
    policy = sandbox_policy(
        installed.config, home=installed.home, temp_dir=installed.temp, platform=platform
    )
    fs = policy.settings["sandbox"]["filesystem"]
    own = [installed.worktree, Path(installed.home), Path(installed.temp)]
    for opened in fs["allowWrite"]:
        # Each place opened to a command's writes is one of the session's own three.
        assert any(_covered(opened, [str(p), os.path.realpath(p)]) for p in own), opened
    for path in (installed.score, installed.harness / "new.json", installed.harness.parent / "x"):
        assert not _covered(path, fs["allowWrite"]), (path, fs["allowWrite"])
    assert _covered(installed.score, fs["denyWrite"]), fs["denyWrite"]
    assert _covered(installed.score, fs["denyRead"]), fs["denyRead"]
    # Not vacuous: the worktree is written.
    assert _covered(installed.worktree / "answer.json", fs["allowWrite"]), fs["allowWrite"]


def test_the_settings_the_installer_wrote_open_no_write_in_the_harness_s_directory(
    installed: Installed,
) -> None:
    """As written for this machine, by the installer itself."""
    fs = installed.written
    assert not _covered(installed.score, fs["allowWrite"]), fs["allowWrite"]
    assert not _covered(installed.harness.parent / "x", fs["allowWrite"]), fs["allowWrite"]
    assert _covered(installed.score, fs["denyWrite"]), fs["denyWrite"]
    assert _covered(installed.worktree / "answer.json", fs["allowWrite"]), fs["allowWrite"]


def test_no_raw_session_is_started_without_the_os_layer(
    tmp_path: Path, store: StandInStore
) -> None:
    def without(config: RunConfig, role: Any) -> RawSetup:  # noqa: ANN401
        absent = Absent(reason="no sandbox on this machine")
        return replace(setup_for(config, role), os_layer=absent)

    arm = StandInArm()
    with pytest.raises(BaselineError) as raised:
        _round(tmp_path, store, arm, "held_out", setup_for=without)
    assert raised.value.context.get("refused_because") == "os_layer_absent", raised.value.context
    # Before any place: no session, nothing in the work root.
    assert arm.calls == []
    works = work_root(store.store, "control")
    assert not works.exists() or list(works.iterdir()) == []
