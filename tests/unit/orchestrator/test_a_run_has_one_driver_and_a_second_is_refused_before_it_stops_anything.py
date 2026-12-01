"""A run has one driver: a second ``run`` or ``resume`` is refused before it stops anything.

The first thing a resume does with the sessions it finds running is stop them, as what a dead
driver left. Two commands on one run used to hold its lock together, so the second took the
first's live session for a leftover and stopped it. Now the command's own door takes the run
directory's lock alone: a second driver is refused there, by name, with nothing removed, stopped
or written. The lock is the kernel's, so a driver killed outright holds it no longer and the run
resumes; of two asked at one moment, one drives.

The drivers here go through the door itself (``cli._drive``); what a driver then does is stood in
for: the first one waits, as on a session, and the second does what a resume does first, with the
real stop of the real process the record names.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from left_session import INSTALL_BIN, sentinel_installed, spawn_logged
from loop_fakes import FakeDispatcher, Rig

from physgate.cli import main
from physgate.orchestrator import cli, credentials, stop_signals
from physgate.orchestrator.cli import Registrations
from physgate.orchestrator.credentials import LOGIN_FILE, Credential, write_login
from physgate.orchestrator.dispatch import ClaudeDispatcher
from physgate.orchestrator.events import LeftoverStopped, read_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.merge import RunGit
from physgate.orchestrator.ports import Leftover
from physgate.orchestrator.processes import started_at

CHILD = Path(__file__).resolve().parent / "one_driver_child.py"
REFUSAL = "another command is driving this run"
DUMMY = "dummy-not-a-credential"
#: How long another command's look at the run holds its lock here; a real one is far shorter.
LOOK_S = 0.4


def _tree(top: Path) -> dict[str, bytes | None]:
    """Every name under ``top`` with its file's bytes (None for a directory)."""
    found: dict[str, bytes | None] = {}
    for where, dirs, files in os.walk(top):
        for name in dirs:
            found[os.path.relpath(os.path.join(where, name), top)] = None
        for name in files:
            path = Path(where) / name
            found[os.path.relpath(path, top)] = path.read_bytes()
    return found


def _args(run_dir: Path) -> argparse.Namespace:
    return argparse.Namespace(
        run_dir=run_dir,
        target=run_dir.parent / "target",
        install=run_dir.parent / "install",
        review_root=None,
    )


class Driver:
    """A ``resume`` in a process of its own, let in by the door and waiting where it would drive."""

    def __init__(
        self, base: Path, run_dir: Path, *, go: Path | None = None, stubborn: bool = False
    ) -> None:
        self.ready = base / f"ready-{uuid.uuid4().hex}"
        self.err_path = base / f"{self.ready.name}.err"
        with self.err_path.open("wb") as err:
            self.process = subprocess.Popen(
                [sys.executable, str(CHILD), str(run_dir), str(self.ready)]
                + (["stubborn"] if stubborn else [] if go is None else [str(go)]),
                stdout=subprocess.DEVNULL,
                stderr=err,
            )

    def inside(self) -> bool:
        return Path(f"{self.ready}.{self.process.pid}").exists()

    def wait_inside(self) -> None:
        deadline = time.monotonic() + 120
        while not self.inside():
            assert self.process.poll() is None, self.said()
            assert time.monotonic() < deadline, "the first driver was never let in"
            time.sleep(0.05)

    def said(self) -> str:
        return self.err_path.read_text(errors="replace")

    def kill(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()


@pytest.fixture
def base(tmp_path: Path) -> Path:
    # As the door resolves it: a refusal names the run directory by that path.
    return Path(os.path.realpath(tmp_path))


@pytest.fixture
def drivers() -> Iterator[list[Driver]]:
    made: list[Driver] = []
    yield made
    for each in made:
        each.kill()


@dataclass
class Session:
    """A role session running on the record of ``run_dir``, as a driver's own session is."""

    run_dir: Path
    session_id: str
    process: subprocess.Popen[bytes]
    started: str

    def running(self) -> bool:
        return started_at(self.process.pid) == self.started

    def stops(self) -> list[tuple[str, int]]:
        events = read_events(self.run_dir / "events.jsonl")
        return [(e.session_id, e.pid) for e in events if isinstance(e, LeftoverStopped)]

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()


@pytest.fixture
def session(base: Path) -> Iterator[Session]:
    run_dir = base / "run"
    session_id = str(uuid.uuid4())
    # Its command line names its id, and it leads a group of its own, as the runtime's does.
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(600)", "--session-id", session_id],
        start_new_session=True,
    )
    deadline = time.monotonic() + 30
    while (started := started_at(process.pid)) is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert started is not None, "the session was never listed"
    sdir = run_dir / "sessions" / session_id
    sdir.mkdir(parents=True)
    record = {"pid": process.pid, "started": started, "session_id": session_id}
    (sdir / "process.json").write_text(json.dumps(record))
    (sdir / "stdout.jsonl").write_text("")
    sentinel_installed(sdir, base / "guarded")
    spawn_logged(run_dir, [(session_id, process.pid, started)])
    made = Session(run_dir, session_id, process, started)
    yield made
    made.close()


@dataclass
class RealStop(FakeDispatcher):
    """The fake's sessions; the stop and end of what a resume finds running are the real ones."""

    real_dir: Path | None = None

    def stop_leftovers(self) -> list[Leftover]:
        from orch_helpers import make_config

        assert self.real_dir is not None
        self._held = ClaudeDispatcher(
            config=make_config(),
            run=RunGit(repo=self.real_dir, run_dir=self.real_dir, run_id="run-1"),
            store_root=self.real_dir / "store",
            install_bin=INSTALL_BIN,
            binary="/nonexistent/claude",
            base_url=None,
            credential=Credential("api_key", "sk-ant-test-dummy-not-a-credential"),
            review_root=self.real_dir.parent / "no-review-root",
        )
        return self._held.stop_leftovers()

    def end_leftovers(self) -> None:
        self._held.end_leftovers()


@pytest.fixture
def resumes(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The door's drive, in this process, is what a resume does first; each one let in is listed."""
    let_in: list[Path] = []

    def resume(args: argparse.Namespace, **_kwargs: object) -> int:
        let_in.append(args.run_dir)
        loop = Rig(args.run_dir, dispatcher=RealStop(real_dir=args.run_dir)).open()
        try:
            loop.resume()
        except OrchestratorError:
            return 1  # what the resume came to is not the row's matter: what it stopped is
        finally:
            loop.close()
        return 0

    monkeypatch.setattr(cli, "_drive_run", resume)
    return let_in


@pytest.fixture
def let_in(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The door's drive, in this process, does nothing; each run a driver was let into is listed."""
    runs: list[Path] = []

    def drive(args: argparse.Namespace, **_kwargs: object) -> int:
        runs.append(args.run_dir)
        return 0

    monkeypatch.setattr(cli, "_drive_run", drive)
    return runs


def _refused(capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    lines = [line for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    said: dict[str, str] = json.loads(lines[-1]) if lines else {}
    return said


# --- a second driver ---------------------------------------------------------------------------


def test_a_second_resume_of_a_driven_run_is_refused_before_it_stops_the_driver_s_session(
    base: Path,
    session: Session,
    drivers: list[Driver],
    resumes: list[Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = Driver(base, session.run_dir)
    drivers.append(first)
    first.wait_inside()
    before = _tree(session.run_dir)
    status = cli._drive(_args(session.run_dir), resume=True, registrations=None)  # noqa: SLF001
    assert session.running(), (
        f"a second resume stopped the live driver's session as a leftover: {session.stops()}"
    )
    assert resumes == [], "a second driver was let in beside the first"
    assert status == 2
    said = _refused(capsys)
    assert REFUSAL in said["error"] and "one driver at a time" in said["error"], said
    assert said.get("run_dir") == str(session.run_dir)
    if "driver_pid" in said:  # where the kernel lists who holds a lock
        assert said["driver_pid"] == str(first.process.pid)
        assert f"(process {first.process.pid})" in said["error"]
    # Nothing removed, nothing written: every name and byte of the run directory as it was.
    assert _tree(session.run_dir) == before
    assert first.process.poll() is None, "the refusal ended the first driver"


@pytest.mark.parametrize("command", ["run", "resume"])
def test_each_driving_command_is_refused_by_name_while_another_drives(
    base: Path,
    command: str,
    let_in: list[Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir = base / "run"
    run_dir.mkdir()
    argv = [command, "--run-dir", str(run_dir), "--target", str(base / "target")]
    argv += ["--install", str(base / "install"), "--review-root", str(base / "rs")]
    with stop_signals.driving_alone(run_dir):
        assert main(argv, Registrations()) == 2
    assert let_in == []
    assert REFUSAL in _refused(capsys)["error"]


def test_a_run_whose_decomposition_is_still_being_made_is_refused_too(
    base: Path, let_in: list[Path], capsys: pytest.CaptureFixture[str]
) -> None:
    run_dir = base / "run"
    run_dir.mkdir()
    # What a decompose holds around its calls and its plan's review.
    with stop_signals.driving(run_dir):
        assert cli._drive(_args(run_dir), resume=True, registrations=None) == 2  # noqa: SLF001
    assert let_in == []
    assert REFUSAL in _refused(capsys)["error"]


def test_a_refused_driver_removes_no_credential_file_of_the_driven_run(
    base: Path, monkeypatch: pytest.MonkeyPatch, let_in: list[Path]
) -> None:
    monkeypatch.setattr(credentials, "_held", {})
    run_dir = base / "run"
    config = run_dir / "sessions" / str(uuid.uuid4()) / "config"
    config.mkdir(parents=True)
    with stop_signals.driving_alone(run_dir):
        # Written by the driver before its session's spawn: no process names the session yet.
        write_login(config, DUMMY, place="role_session")
        assert cli._drive(_args(run_dir), resume=True, registrations=None) == 2  # noqa: SLF001
        assert (config / LOGIN_FILE).exists(), "a refused driver swept the driven run"
    # Nothing drives it now: the next driver's sweep removes it, as it always did.
    assert cli._drive(_args(run_dir), resume=True, registrations=None) == 0  # noqa: SLF001
    assert not (config / LOGIN_FILE).exists()
    assert let_in == [run_dir]


# --- a decompose is a driver too ---------------------------------------------------------------


@pytest.fixture
def decomposes(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The decompose behind its door does nothing; each directory one was let into is listed."""
    runs: list[Path] = []

    def decompose(args: argparse.Namespace, **_kwargs: object) -> int:
        runs.append(args.run_dir)
        return 0

    monkeypatch.setattr(cli, "_decompose_run", decompose)
    return runs


def _decompose(base: Path, run_dir: Path) -> int:
    argv = ["decompose", str(base / "brief.md"), "--seed", "1", "--run-id", "r"]
    argv += ["--params", str(base / "p.json"), "--target", str(base / "t")]
    return main([*argv, "--run-dir", str(run_dir)], Registrations())


@pytest.mark.parametrize("held", ["driving_alone", "driving"], ids=["driven", "decomposing"])
def test_a_decompose_of_a_run_being_driven_or_decomposed_is_refused_before_it_stops_anything(
    base: Path,
    held: str,
    decomposes: list[Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(credentials, "_held", {})
    run_dir = base / "run"
    config = run_dir / "sessions" / str(uuid.uuid4()) / "config"
    config.mkdir(parents=True)
    with getattr(stop_signals, held)(run_dir):
        # Written by the command that holds the directory, for a session it has yet to start.
        write_login(config, DUMMY, place="role_session")
        before = _tree(run_dir)
        assert _decompose(base, run_dir) == 2
        # The stop of the plan's review a killed decompose left lies behind the door.
        assert decomposes == [], "a decompose was let in beside the command that holds the run"
        assert _tree(run_dir) == before
    said = _refused(capsys)
    assert REFUSAL in said["error"], said
    assert said.get("run_dir") == str(run_dir)
    # Nothing holds it now: the next decompose is let in, and sweeps first, as it always did.
    assert _decompose(base, run_dir) == 0
    assert decomposes == [run_dir]
    assert not (config / LOGIN_FILE).exists()


def test_a_decompose_let_into_a_directory_holds_it_alone_and_its_own_shared_hold_asks_no_more(
    base: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(stop_signals, "_said_unlocked", False, raising=False)
    run_dir = base / "run"
    run_dir.mkdir()
    seen: list[str] = []

    def probe() -> str:
        fd = os.open(run_dir, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return "alone"
        else:
            return "shared or free"
        finally:
            os.close(fd)

    def decompose(*_args: object, **_kwargs: object) -> int:
        seen.append(probe())
        # What the command holds around its calls and its plan's review.
        with stop_signals.driving(run_dir):
            seen.append(probe())
        seen.append(probe())
        return 0

    monkeypatch.setattr(cli, "_decompose_run", decompose)
    assert _decompose(base, run_dir) == 0
    assert seen == ["alone", "alone", "alone"]
    assert "lock" not in capfd.readouterr().err, "the hold inside was asked of the kernel again"
    # Given back at the command's end, and no longer counted as held: a shared hold is real again.
    with stop_signals.driving(run_dir):
        fd = os.open(run_dir, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)


def test_a_decompose_into_a_directory_not_yet_made_is_let_in(
    base: Path, decomposes: list[Path]
) -> None:
    assert _decompose(base, base / "run") == 0
    assert decomposes == [base / "run"]


# --- a driver that died ------------------------------------------------------------------------


def test_a_driver_killed_outright_leaves_the_run_resumable_and_nothing_that_says_it_drives(
    base: Path,
    session: Session,
    drivers: list[Driver],
    resumes: list[Path],
) -> None:
    before = _tree(session.run_dir)
    first = Driver(base, session.run_dir)
    drivers.append(first)
    first.wait_inside()
    # The door itself wrote nothing in the run directory: no file stands for the lock.
    assert _tree(session.run_dir) == before
    first.process.kill()  # SIGKILL: nothing of the driver's own runs after it
    first.process.wait()
    assert session.running(), "the kill ended the session with its driver"
    assert _tree(session.run_dir) == before
    status = cli._drive(_args(session.run_dir), resume=True, registrations=None)  # noqa: SLF001
    assert status != 2, "a driver that died still refuses the run's resume"
    assert resumes == [session.run_dir]
    # Now it is what a dead driver left, and the resume stops it and says so on the record.
    assert session.stops() == [(session.session_id, session.process.pid)]
    session.process.wait(timeout=30)
    assert not session.running()


def test_a_resume_while_the_driver_is_still_stopping_is_told_so_and_let_in_once_it_has_ended(
    base: Path,
    drivers: list[Driver],
    let_in: list[Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir = base / "run"
    (run_dir / stop_signals.STOPPING_AT).mkdir(parents=True)
    before = _tree(run_dir)
    first = Driver(base, run_dir, stubborn=True)
    drivers.append(first)
    first.wait_inside()
    # While it drives, a second is told it is driven.
    assert cli._drive(_args(run_dir), resume=True, registrations=None) == 2  # noqa: SLF001
    assert REFUSAL in _refused(capsys)["error"]
    # Told to stop, it ends its session first, which ignores it for the stop's whole grace.
    first.process.send_signal(signal.SIGTERM)
    assert cli._drive(_args(run_dir), resume=True, registrations=None) == 2  # noqa: SLF001
    said = _refused(capsys)
    assert first.process.poll() is None, "the driver's stop was over before the second asked"
    assert "the run is still being stopped" in said["error"], said
    assert "try again in a few seconds" in said["error"]
    assert REFUSAL not in said["error"]
    assert said.get("run_dir") == str(run_dir)
    assert let_in == []
    first.process.wait(timeout=60)
    assert cli._drive(_args(run_dir), resume=True, registrations=None) == 0  # noqa: SLF001
    assert let_in == [run_dir]
    assert _tree(run_dir) == before, "saying it is stopping wrote in the run directory"


@pytest.mark.parametrize("there", [False, True], ids=["not yet made", "there"])
def test_each_door_tells_its_command_whether_the_directory_was_there_when_it_began(
    base: Path, monkeypatch: pytest.MonkeyPatch, there: bool
) -> None:
    run_dir = base / "run"
    if there:
        run_dir.mkdir()
    told: list[object] = []

    def behind(*_args: object, **kwargs: object) -> int:
        told.append(kwargs.get("was_there"))
        return 0

    monkeypatch.setattr(cli, "_drive_run", behind)
    monkeypatch.setattr(cli, "_decompose_run", behind)
    assert cli._drive(_args(run_dir), resume=False, registrations=None) == 0  # noqa: SLF001
    assert _decompose(base, run_dir) == 0
    assert told == [there, there]


def test_a_session_that_outlives_its_driver_does_not_hold_the_driver_s_lock(base: Path) -> None:
    run_dir = base / "run"
    run_dir.mkdir()
    with stop_signals.driving_alone(run_dir):
        # Started while the lock is held, and given every descriptor its parent lets it have.
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(600)"], close_fds=False
        )
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held_on = False
        except BlockingIOError:
            held_on = True
        assert child.poll() is None
        assert not held_on, "a process the driver started holds the run's lock after it"
    finally:
        os.close(fd)
        child.kill()
        child.wait()


# --- two at one moment -------------------------------------------------------------------------


def test_of_two_resumes_started_at_the_same_moment_one_drives_and_the_other_is_refused(
    base: Path, session: Session, drivers: list[Driver]
) -> None:
    go = base / "go"
    before = _tree(session.run_dir)
    pair = [Driver(base, session.run_dir, go=go) for _ in range(2)]
    drivers.extend(pair)
    time.sleep(3)  # both loaded and waiting for the word
    go.write_text("")
    deadline = time.monotonic() + 120
    while not (
        sum(d.inside() for d in pair) == 1 and sum(d.process.poll() is not None for d in pair) == 1
    ):
        assert not all(d.inside() for d in pair), "both resumes were let in"
        assert time.monotonic() < deadline, [d.said() for d in pair]
        time.sleep(0.05)
    (winner,) = [d for d in pair if d.inside()]
    (loser,) = [d for d in pair if d is not winner]
    assert loser.process.returncode == 2, loser.said()
    assert REFUSAL in loser.said()
    assert winner.process.poll() is None
    assert session.running(), "the refused resume stopped a session"
    assert _tree(session.run_dir) == before


# --- one driver, as before ---------------------------------------------------------------------


def test_a_lone_driver_is_let_in_writes_nothing_at_the_door_and_holds_the_lock_alone(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = base / "run"
    (run_dir / "sessions").mkdir(parents=True)
    (run_dir / "run.json").write_text('{"run_id": "run-1"}')
    before = _tree(run_dir)
    seen: list[tuple[str, dict[str, bytes | None]]] = []

    def drive(*_args: object, **_kwargs: object) -> int:
        for name, how in (("shared", fcntl.LOCK_SH), ("exclusive", fcntl.LOCK_EX)):
            fd = os.open(run_dir, os.O_RDONLY)
            try:
                fcntl.flock(fd, how | fcntl.LOCK_NB)
            except BlockingIOError:
                seen.append((name, _tree(run_dir)))
            finally:
                os.close(fd)
        return 7

    monkeypatch.setattr(cli, "_drive_run", drive)
    # What the drive returns is what the command returns.
    assert cli._drive(_args(run_dir), resume=True, registrations=None) == 7  # noqa: SLF001
    # Neither a second driver's hold nor a sweep's is given while it drives.
    assert seen == [("shared", before), ("exclusive", before)]
    assert _tree(run_dir) == before
    # Given back at its end.
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(fd)


def test_another_command_s_look_at_the_run_does_not_refuse_a_driver(
    base: Path, let_in: list[Path]
) -> None:
    run_dir = base / "run"
    run_dir.mkdir()
    fd = os.open(run_dir, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    # A look or a sweep: held for a moment, well inside the driver's wait.
    assert stop_signals.DRIVER_WAIT_S >= 4 * LOOK_S
    release = threading.Timer(LOOK_S, os.close, args=(fd,))
    release.start()
    try:
        status = cli._drive(_args(run_dir), resume=True, registrations=None)  # noqa: SLF001
    finally:
        release.join()
    assert status == 0
    assert let_in == [run_dir]


def test_a_filesystem_that_refuses_locks_leaves_a_driver_unlocked_unswept_and_says_so_once(
    base: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(credentials, "_held", {})
    monkeypatch.setattr(stop_signals, "_said_unlocked", False, raising=False)
    run_dir = base / "run"
    config = run_dir / "sessions" / str(uuid.uuid4()) / "config"
    config.mkdir(parents=True)
    write_login(config, DUMMY, place="role_session")

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOLCK, "no locks available")

    monkeypatch.setattr(fcntl, "flock", refuse)
    refused: list[OSError] = []
    ran = 0
    for _ in range(2):
        try:
            with stop_signals.driving_alone(run_dir):
                ran += 1
        except OSError as exc:
            refused.append(exc)
    assert refused == [], "a lock the filesystem refuses stopped the run"
    assert ran == 2
    # Without the lock nothing is concluded to be left: the leftovers' stop removes it after.
    assert (config / LOGIN_FILE).exists()
    said = [line for line in capfd.readouterr().err.splitlines() if "lock" in line]
    assert len(said) == 1, said


# --- who drives --------------------------------------------------------------------------------


def test_the_driver_is_named_by_the_kernel_s_own_list_of_locks_and_by_nothing_else(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = base / "run"
    run_dir.mkdir()
    held = os.stat(run_dir)
    file = f"{os.major(held.st_dev):02x}:{os.minor(held.st_dev):02x}:{held.st_ino}"
    other = f"{os.major(held.st_dev):02x}:{os.minor(held.st_dev):02x}:{held.st_ino + 1}"
    elsewhere = f"{os.major(held.st_dev) + 1:02x}:{os.minor(held.st_dev):02x}:{held.st_ino}"
    listed = base / "locks"
    listed.write_text(
        f"1: POSIX  ADVISORY  WRITE 111 {file} 0 EOF\n"  # another kind of lock on it
        f"2: FLOCK  ADVISORY  WRITE 222 {other} 0 EOF\n"  # a lock on another file
        f"7: FLOCK  ADVISORY  WRITE 555 {elsewhere} 0 EOF\n"  # the same number on another disk
        f"3: -> FLOCK  ADVISORY  WRITE 333 {file} 0 EOF\n"  # one waiting for it
        f"4: FLOCK  ADVISORY  WRITE -1 {file} 0 EOF\n"  # held by no one process
        "5: FLOCK  ADVISORY\n"
        f"6: FLOCK  ADVISORY  WRITE 4242 {file} 0 EOF\n"
    )
    fd = os.open(run_dir, os.O_RDONLY)
    try:
        assert stop_signals._lock_holder(fd, listed) == 4242  # noqa: SLF001
        assert stop_signals._lock_holder(fd, base / "no-such-list") is None  # noqa: SLF001
        listed.write_text("\n".join(listed.read_text().splitlines()[:6]) + "\n")
        assert stop_signals._lock_holder(fd, listed) is None  # noqa: SLF001
    finally:
        os.close(fd)
    listed.write_text(f"1: FLOCK  ADVISORY  WRITE 4242 {file} 0 EOF\n")
    monkeypatch.setattr(stop_signals, "KERNEL_LOCKS", listed)
    with (
        stop_signals.driving_alone(run_dir),
        pytest.raises(stop_signals.RunDrivenError, match=r"\(process 4242\)") as refused,
        stop_signals.driving_alone(run_dir),
    ):
        pass
    assert refused.value.context == {"run_dir": str(run_dir), "driver_pid": "4242"}
    monkeypatch.setattr(stop_signals, "KERNEL_LOCKS", base / "no-such-list")
    with (
        stop_signals.driving_alone(run_dir),
        pytest.raises(stop_signals.RunDrivenError) as bare,
        stop_signals.driving_alone(run_dir),
    ):
        pass
    assert bare.value.context == {"run_dir": str(run_dir)}
    assert "(process" not in str(bare.value)
