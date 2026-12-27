"""A set's credential files are removed at every end of the command, and after a kill by the next.

A call puts the credential in its own folder while it runs: a login file in ``config`` for a
subscription token, and a debug log at the top of the folder that may hold it. The call removes
both when it ends. The command removes them again when it ends, by its end, by an error and by
each signal a run is stopped by, so a file written after a call's own removal goes too.

A kill runs nothing. So every command first sweeps the set folders beside the one it is given,
whichever folder that is, and its own. The sweep takes nothing of a folder that holds anything a
set does not write (a run's, a decomposition's, a raw trial's), nothing through a link, nothing
of a set another command is making, and nothing of a call a process still runs as. A credential it
leaves in a folder with something else in it is counted, and the command refused: a person looks.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
from pathlib import Path
from typing import Any

import pytest
from concepts_command_rig import run_command
from concepts_rig import FIRST, SECOND, SECRET, stream

import physgate.orchestrator.decompose as decompose
from physgate.concepts.record import RECORD_NAME, read_set
from physgate.orchestrator.credentials import LOGIN_FILE, write_login
from physgate.orchestrator.exceptions import OrchestratorError

TOKEN = "sk-ant-oat01-test-dummy-not-a-token"


def _killed(folder: Path, call: str = "01") -> list[Path]:
    """What a set killed outright in its call leaves in ``folder``: every file that may hold it."""
    where = folder / "alternatives" / call
    left = [
        where / "config" / LOGIN_FILE,
        where / "config" / "debug.log",
        where / "debug.log",
        where / "state" / "key",
    ]
    for path in left:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"token": TOKEN}))
    return left


def test_a_command_on_another_folder_under_the_same_root_removes_what_a_killed_set_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "sets"
    left = _killed(root / "killed-yesterday") + _killed(root / "killed-yesterday", "02")
    # One that had written its record before the kill is a set's folder all the same.
    left += _killed(root / "killed-later")
    (root / "killed-later" / RECORD_NAME).write_text("{}\n")
    (root / "killed-later" / f".{RECORD_NAME}.part").write_text("{")
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
    assert ran.code == 0, ran.err
    assert [str(path) for path in left if path.exists()] == []
    # Only those files went: the folders, and the record, are as the kill left them.
    assert (root / "killed-later" / RECORD_NAME).read_text() == "{}\n"
    assert (root / "killed-yesterday" / "alternatives" / "02" / "config").is_dir()


def test_the_log_at_the_top_of_a_call_s_folder_is_removed_with_the_login_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "sets" / "killed"
    left = _killed(out)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=out)
    assert ran.code == 2 and "written once" in ran.error["error"]
    assert [str(path) for path in left if path.exists()] == []


@pytest.mark.parametrize(
    "beside",
    ["run.json", "raw.json", "params_source.json", "notes.txt", "decomposition"],
)
def test_the_sweep_takes_nothing_of_a_folder_that_holds_what_a_set_does_not_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    beside: str,
) -> None:
    # A real run's folder, a trial's, a decomposition's, or anyone's: it has a folder named as a
    # set's calls' folder is, with the very files in it, and none of them is touched.
    other = tmp_path / "desk" / "not-a-set"
    left = _killed(other)
    (other / beside).write_text("{}\n")
    before = {path: path.read_bytes() for path in other.rglob("*") if path.is_file()}
    from physgate.concepts.cli import remove_left_secrets, sweep

    # Left whole, and counted: a credential that stays on the disk is never passed over in silence.
    assert remove_left_secrets(other) == 1 and sweep(other.parent) == 1
    assert {path: path.read_bytes() for path in other.rglob("*") if path.is_file()} == before
    assert all(path.exists() for path in left)
    # And a command is never made beside a run's folder at all.
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=other.parent / "a-set")
    assert all(path.exists() for path in left)
    assert ran.code == 2 and ran.binary.spawns == []
    if not beside.endswith(".json"):
        assert ran.error["calls_not_cleared"] == "1"


def test_a_file_the_desktop_left_beside_the_calls_hides_no_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "sets"
    clean, looked_at = _killed(root / "killed"), _killed(root / "looked-at")
    (root / "looked-at" / ".DS_Store").write_bytes(b"")
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
    assert ran.code == 2 and ran.binary.spawns == []
    assert ran.error["calls_not_cleared"] == "1" and "a person looks" in ran.error["error"]
    assert not [path for path in clean if path.exists()]
    assert all(path.exists() for path in looked_at)
    # Once the person has removed the credential, the extra file alone is nothing to refuse for.
    for path in looked_at:
        path.unlink()
    again = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
    assert again.code == 0, again.err


def test_a_set_being_made_in_a_folder_with_an_extra_file_is_not_counted(tmp_path: Path) -> None:
    from physgate.concepts.cli import sweep

    live = tmp_path / "being-made"
    left = _killed(live)
    (live / ".DS_Store").write_bytes(b"")
    held = os.open(live, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(held, fcntl.LOCK_SH)
        assert sweep(tmp_path) == 0
    finally:
        os.close(held)
    assert all(path.exists() for path in left) and sweep(tmp_path) == 1


def test_the_sweep_follows_no_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = tmp_path / "elsewhere"
    left = _killed(elsewhere / "a-set")
    root = tmp_path / "sets"
    # The calls' folder is a link, a call's folder is a link, and the set's folder is a link.
    (root / "linked-calls").mkdir(parents=True)
    (root / "linked-calls" / "alternatives").symlink_to(elsewhere / "a-set" / "alternatives")
    (root / "linked-call" / "alternatives").mkdir(parents=True)
    (root / "linked-call" / "alternatives" / "01").symlink_to(
        elsewhere / "a-set" / "alternatives" / "01"
    )
    (root / "linked-set").symlink_to(elsewhere / "a-set")
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
    assert ran.code == 0, ran.err
    assert all(path.exists() for path in left), [str(p) for p in left if not p.exists()]
    for name in ("linked-calls", "linked-call", "linked-set"):
        again = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / name)
        assert again.code == 2
    assert all(path.exists() for path in left), [str(p) for p in left if not p.exists()]


def test_the_sweep_takes_nothing_of_a_set_another_command_is_making(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "sets"
    live = root / "being-made"
    left = _killed(live)
    # The lock a command making the set holds on its folder for as long as it runs.
    held = os.open(live, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(held, fcntl.LOCK_SH)
        ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
        assert ran.code == 0, ran.err
        assert all(path.exists() for path in left), "a live set's login file was removed"
    finally:
        os.close(held)
    # Its command gone, the next one removes what it left.
    after = run_command(tmp_path, monkeypatch, capsys, stream(SECOND), out=root / "another-set")
    assert after.code == 0, after.err
    assert [str(path) for path in left if path.exists()] == []


def test_the_command_holds_its_folder_s_lock_while_its_calls_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "sets" / "set-a"
    real = decompose.call
    seen: list[bool] = []

    def looked_at(brief: str, **given: Any) -> decompose.Outcome:  # noqa: ANN401 - the call's own
        other = os.open(out, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            seen.append(True)
        else:
            seen.append(False)
        finally:
            os.close(other)
        return real(brief, **given)

    monkeypatch.setattr(decompose, "call", looked_at)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), stream(SECOND), out=out)
    assert ran.code == 0, ran.err
    assert seen == [True, True], "the folder could be locked by another while a call ran"


def test_a_call_a_process_still_runs_as_keeps_its_files_and_the_command_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import physgate.concepts.cli as command

    root = tmp_path / "sets"
    left = _killed(root / "killed")
    asked: list[str] = []
    stopped: list[int] = []

    def naming(word: str) -> list[int]:
        asked.append(word)
        return [4_000_000]

    monkeypatch.setattr(command, "processes_naming", naming)
    monkeypatch.setattr(command, "started_at", lambda pid: None)

    def stop(pid: int, started: str | None = None) -> int:
        stopped.append(pid)
        return 0

    monkeypatch.setattr(command, "stop_tree", stop)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
    assert ran.code == 2 and ran.binary.spawns == []
    assert ran.error["calls_not_cleared"] == "1"
    assert all(path.exists() for path in left)
    # It was asked for by the one path only that call's process names, and told to stop.
    assert set(asked) == {str(root / "killed" / "alternatives" / "01" / "settings.json")}
    assert stopped == [4_000_000]
    # Once it is gone the files go.
    monkeypatch.setattr(command, "processes_naming", lambda word: [])
    after = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), out=root / "a-new-set")
    assert after.code == 0, after.err
    assert [str(path) for path in left if path.exists()] == []


def _writes_late(monkeypatch: pytest.MonkeyPatch, out: Path, *, raises: bool) -> list[Path]:
    """The second call finds the first call's process wrote its files again after its removal."""
    real = decompose.call
    late = [
        out / "alternatives" / "01" / "debug.log",
        out / "alternatives" / "01" / "config" / LOGIN_FILE,
    ]
    made: list[int] = []

    def second_finds(brief: str, **given: Any) -> decompose.Outcome:  # noqa: ANN401 - the call's own
        made.append(1)
        if len(made) == 2:
            for path in late:
                path.write_text(json.dumps({"token": TOKEN}))
            if raises:
                msg = "the call could not be made"
                raise OrchestratorError(msg)
        return real(brief, **given)

    monkeypatch.setattr(decompose, "call", second_finds)
    return late


def test_at_its_end_the_command_removes_what_a_call_s_process_wrote_after_the_call_s_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "sets" / "set-a"
    late = _writes_late(monkeypatch, out, raises=False)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), stream(SECOND), out=out)
    assert ran.code == 0, ran.err
    assert [str(path) for path in late if path.exists()] == []
    assert len(read_set(out).alternatives) == 2


def test_an_error_ends_the_command_with_the_files_removed_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "sets" / "set-a"
    late = _writes_late(monkeypatch, out, raises=True)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), stream(SECOND), out=out)
    assert ran.code == 2 and "could not be made" in ran.error["error"]
    assert [str(path) for path in late if path.exists()] == []
    assert len(read_set(out).alternatives) == 1


def test_a_stop_signal_removes_the_files_before_what_the_signal_had_is_called(
    tmp_path: Path,
) -> None:
    from physgate.concepts.cli import removing_on_stop

    left = _killed(tmp_path / "set-a") + _killed(tmp_path / "set-a", "02")
    there: list[list[bool]] = []

    def was(signum: int, frame: object) -> None:
        there.append([path.exists() for path in left])

    before = signal.signal(signal.SIGTERM, was)
    try:
        with removing_on_stop(tmp_path / "set-a"):
            assert signal.getsignal(signal.SIGTERM) is not was
            os.kill(os.getpid(), signal.SIGTERM)
        # Every file was gone when the handler the signal had was reached, and it was reached.
        assert there == [[False] * len(left)]
        assert signal.getsignal(signal.SIGTERM) is was
    finally:
        signal.signal(signal.SIGTERM, before)


def test_the_signals_handled_are_the_ones_a_run_is_stopped_by_and_an_ignored_one_stays_so(
    tmp_path: Path,
) -> None:
    from physgate.concepts.cli import removing_on_stop
    from physgate.orchestrator.stop_signals import STOP_SIGNALS

    before = {each: signal.getsignal(each) for each in STOP_SIGNALS}
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        with removing_on_stop(tmp_path):
            assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN
            inside = {each: signal.getsignal(each) for each in STOP_SIGNALS}
            assert inside[signal.SIGTERM] is inside[signal.SIGINT] is not before[signal.SIGTERM]
        assert signal.getsignal(signal.SIGTERM) == before[signal.SIGTERM]
        assert signal.getsignal(signal.SIGINT) == before[signal.SIGINT]
    finally:
        for each, handler in before.items():
            signal.signal(each, handler)


def test_a_subscription_token_is_in_no_file_the_command_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from concepts_command_rig import params_of

    out = tmp_path / "sets" / "set-a"
    real = decompose.call
    held: list[bool] = []
    written: list[Path] = []

    def looked_at(brief: str, **given: Any) -> decompose.Outcome:  # noqa: ANN401 - the call's own
        outcome = real(brief, **given)
        held.append((given["workdir"] / "config" / LOGIN_FILE).exists())
        return outcome

    def login(config_dir: Path, token: str, **given: Any) -> Path:  # noqa: ANN401 - its own
        written.append(write_login(config_dir, token, **given))
        assert written[-1].is_file() and TOKEN in written[-1].read_text()
        return written[-1]

    monkeypatch.setattr(decompose, "call", looked_at)
    monkeypatch.setattr("physgate.orchestrator.decompose.write_login", login)
    ran = run_command(
        tmp_path,
        monkeypatch,
        capsys,
        stream(FIRST, said=f"the token is {TOKEN}"),
        stream(SECOND),
        params=params_of(auth="subscription"),
        environ={"CLAUDE_CODE_OAUTH_TOKEN": TOKEN},
        out=out,
    )
    assert ran.code == 0, ran.err
    # The mode that writes the login file: written for each call, gone when each ended.
    assert written == [out / "alternatives" / n / "config" / LOGIN_FILE for n in ("01", "02")]
    assert held == [False, False]
    for path in out.rglob("*"):
        assert path.name != LOGIN_FILE and not path.name.startswith("debug"), path
        if path.is_file():
            assert TOKEN.encode() not in path.read_bytes(), path
            assert SECRET.encode() not in path.read_bytes(), path
    assert TOKEN not in ran.out and TOKEN not in ran.err
