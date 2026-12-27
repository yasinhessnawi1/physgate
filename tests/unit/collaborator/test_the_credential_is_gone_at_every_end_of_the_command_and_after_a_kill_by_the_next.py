"""The credential is gone at every end of the command, and after a kill by the next command.

The credential lives in the collaborator's own process. A call puts a subscription token in its
own folder as the binary's login file while it runs, and removes it, with every debug log (which
may hold it), when it ends. The command removes them again at each end it can catch. A kill runs
nothing, so every command first sweeps the interviews' folders beside the one it is given: only
a folder that holds what an interview writes and nothing else, only its calls' folders, through
no link, and never one another command holds.

Every credential here is a dummy.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
from pathlib import Path
from typing import Any

import pytest
from collaborator_rig import (
    FIRST_MESSAGE,
    KEY,
    TOKEN,
    TYPED,
    answers,
    ask,
    hold,
    own_list,
    stream,
)

from physgate.collaborator import call, cli
from physgate.collaborator.cli import CALLS_DIR, remove_left_secrets, removing_on_stop, sweep
from physgate.collaborator.record import RECORD_NAME
from physgate.orchestrator.credentials import LOGIN_FILE, write_login


def _holding(top: Path, secret: str) -> list[str]:
    """Every file beneath ``top`` whose bytes hold ``secret``."""
    return sorted(
        str(path.relative_to(top))
        for path in top.rglob("*")
        if path.is_file() and secret.encode() in path.read_bytes()
    )


def test_a_subscription_token_is_a_file_only_while_its_call_runs_and_in_no_file_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers(), auth="subscription")

    assert held.code == 0 and len(held.binary.spawns) == 4
    for spawn in held.binary.spawns:
        # Each call saw its own login file, in its own folder, and no token in its environment.
        assert TOKEN in spawn["login"]
        assert TOKEN not in json.dumps(spawn["env"]) and TOKEN not in " ".join(spawn["argv"])
        assert Path(spawn["env"]["CLAUDE_CONFIG_DIR"]).parent.parent == held.folder / CALLS_DIR
    assert _holding(tmp_path, TOKEN) == []
    assert not list(held.folder.rglob(LOGIN_FILE))
    assert held.lines[0].arguments["auth"] == "subscription"


def test_an_api_key_goes_in_the_call_s_environment_and_in_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers())

    for spawn in held.binary.spawns:
        assert spawn["env"]["ANTHROPIC_API_KEY"] == KEY and spawn["login"] is None
        # An environment built from nothing: the test process's own is not passed on.
        assert Path(spawn["env"]["HOME"]).parent.parent == held.folder / CALLS_DIR
        assert not {"USER", "LOGNAME", "SHELL", "PWD", "CLAUDE_CODE_OAUTH_TOKEN"} & set(
            spawn["env"]
        )
    assert _holding(tmp_path, KEY) == []


def test_a_token_the_stream_shows_is_replaced_before_the_stream_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    leaked = stream(ask(f"Is your token {TOKEN}?"))
    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], leaked, auth="subscription")

    assert _holding(tmp_path, TOKEN) == []
    written = (held.folder / CALLS_DIR / "0001" / "stdout.jsonl").read_text()
    assert "[redacted: the credential]" in written
    # The answer is read from the stream as written: what is recorded and shown is replaced too.
    assert TOKEN not in held.shown and "[redacted: the credential]" in held.shown
    assert held.lines[2].arguments["question"] == "Is your token [redacted: the credential]?"


def test_a_debug_log_the_binary_left_anywhere_in_the_call_s_folder_goes_with_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def leaves(workdir: Path) -> None:
        (workdir / "debug.log").write_text(f"Authorization: Bearer {TOKEN}")
        (workdir / "config" / "debug-1.txt").write_text(TOKEN)

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        auth="subscription",
        leaves=leaves,
    )

    assert held.code == 0 and _holding(tmp_path, TOKEN) == []


@pytest.mark.parametrize(
    "failure",
    [
        OSError("the binary could not be started"),
        subprocess.TimeoutExpired(cmd="claude", timeout=1.0),
        RuntimeError("anything else"),
    ],
)
def test_a_call_that_fails_to_start_or_runs_out_of_time_leaves_no_token_behind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: BaseException,
) -> None:
    def leaves(workdir: Path) -> None:
        (workdir / "debug.log").write_text(TOKEN)

    try:
        held = hold(
            tmp_path,
            monkeypatch,
            capsys,
            [FIRST_MESSAGE],
            failure,
            auth="subscription",
            leaves=leaves,
        )
    except RuntimeError:
        held = None

    assert _holding(tmp_path, TOKEN) == []
    assert not list(tmp_path.rglob(LOGIN_FILE))
    if isinstance(failure, subprocess.TimeoutExpired):
        assert held is not None and held.lines[2].reason == "wall_clock"
    elif held is not None:
        assert held.code == 2


def test_a_missing_credential_refuses_the_interview_before_a_folder_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        auth="subscription",
        environ={},
    )

    assert held.code == 2 and "CLAUDE_CODE_OAUTH_TOKEN is not set" in held.error["error"]
    assert not held.folder.exists() and held.binary.spawns == []


# ------------------------------------------------------------------------------ after a kill


def _killed(folder: Path, call: str = "0001") -> list[Path]:
    """What an interview killed outright in its call leaves in ``folder``."""
    where = folder / CALLS_DIR / call
    (where / "config").mkdir(parents=True)
    (folder / "proposals").mkdir(exist_ok=True)
    (folder / RECORD_NAME).write_text("a killed interview's record\n")
    write_login(where / "config", TOKEN, place="plan_call")
    (where / "debug.log").write_text(TOKEN)
    (where / "config" / "debug.log").write_text(TOKEN)
    (where / "settings.json").write_text("{}\n")
    return [where / "config" / LOGIN_FILE, where / "debug.log", where / "config" / "debug.log"]


def test_the_next_command_removes_what_a_killed_interview_left_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _killed(tmp_path / "interviews" / "killed-1") + _killed(
        tmp_path / "interviews" / "killed-2", "0007"
    )

    held = hold(tmp_path, monkeypatch, capsys, TYPED, *answers(), auth="subscription")

    assert held.code == 0
    assert not [path for path in left if os.path.lexists(path)]
    assert _holding(tmp_path, TOKEN) == []
    # Only the credential's files went: the killed interview's record and settings stand.
    assert (tmp_path / "interviews" / "killed-1" / RECORD_NAME).exists()
    assert (tmp_path / "interviews" / "killed-1" / CALLS_DIR / "0001" / "settings.json").exists()


def test_a_folder_that_holds_anything_an_interview_does_not_write_is_not_swept(
    tmp_path: Path,
) -> None:
    # Left whole, and counted: a credential that stays on the disk is never passed over in silence.
    extras = (("a-run", "run.json"), ("a-set", "concepts.json"), ("other", ".DS_Store"))
    for at, (name, extra) in enumerate(extras, start=1):
        left = _killed(tmp_path / name)
        (tmp_path / name / extra).write_text("{}")
        assert sweep(tmp_path) == at
        assert all(path.exists() for path in left), name
    bare = _killed(tmp_path / "no-record")
    (tmp_path / "no-record" / RECORD_NAME).unlink()
    assert sweep(tmp_path) == len(extras) and all(path.exists() for path in bare)


def test_a_folder_that_cannot_be_listed_is_named_once_every_other_was_swept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    beside = tmp_path / "interviews"
    closed = beside / "a-closed-folder"
    closed.mkdir(parents=True)
    left = _killed(beside / "killed")
    # It may be entered and not listed, so it is known to be no run's and the sweep still stops.
    closed.chmod(0o100)
    try:
        held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()))
    finally:
        closed.chmod(0o700)

    assert held.code == 2 and held.binary.spawns == []
    assert held.error["folder"] == str(closed) and held.error["reason"] == "PermissionError"
    assert not [path for path in left if path.exists()]


def test_a_folder_beside_the_interview_that_cannot_be_entered_is_named_in_the_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closed = tmp_path / "interviews" / "b-closed"
    closed.mkdir(parents=True)
    (tmp_path / "interviews" / "a-open").mkdir()
    closed.chmod(0o000)
    try:
        held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()))
    finally:
        closed.chmod(0o700)

    assert held.code == 2 and held.binary.spawns == []
    assert f"cannot be looked into ({closed})" in held.error["error"]


def test_an_interview_another_command_holds_is_never_swept(tmp_path: Path) -> None:
    folder = tmp_path / "live"
    left = _killed(folder)
    lock = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_SH)
        assert remove_left_secrets(folder) == 0
        assert all(path.exists() for path in left)
    finally:
        os.close(lock)
    assert remove_left_secrets(folder) == 0
    assert not [path for path in left if path.exists()]


def test_the_sweep_follows_no_link_out_of_an_interview_s_folder(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    kept = _killed(outside)
    for shape in ("folder", "calls", "call"):
        folder = tmp_path / "root" / shape
        folder.parent.mkdir(exist_ok=True)
        if shape == "folder":
            folder.symlink_to(outside, target_is_directory=True)
            continue
        folder.mkdir()
        (folder / RECORD_NAME).write_text("x\n")
        if shape == "calls":
            (folder / CALLS_DIR).symlink_to(outside / CALLS_DIR, target_is_directory=True)
        else:
            (folder / CALLS_DIR).mkdir()
            (folder / CALLS_DIR / "0001").symlink_to(
                outside / CALLS_DIR / "0001", target_is_directory=True
            )

    assert sweep(tmp_path / "root") == 0
    assert all(path.exists() for path in kept)


def test_a_call_a_process_still_runs_as_is_stopped_before_its_files_are_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "killed"
    left = _killed(folder)
    settings = str(folder / CALLS_DIR / "0001" / "settings.json")
    asked: list[str] = []

    def naming(word: str) -> list[int]:
        asked.append(word)
        return [4242]

    # A process that names the call's settings file and will not go: no answer, nothing taken.
    monkeypatch.setattr(cli, "processes_naming", naming)
    monkeypatch.setattr(cli, "stop_tree", lambda pid, started=None: 0)
    monkeypatch.setattr(cli, "started_at", lambda pid: "then")

    assert remove_left_secrets(folder) == 1
    assert asked and set(asked) == {settings}
    assert all(path.exists() for path in left)


def test_what_the_sweep_cannot_remove_refuses_the_command_before_any_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _killed(tmp_path / "interviews" / "killed")
    monkeypatch.setattr(cli, "_no_call_runs", lambda one: False)

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()))

    assert held.code == 2 and held.error["calls_not_cleared"] == "1"
    assert held.binary.spawns == [] and not held.folder.exists()


def test_a_stop_signal_removes_the_calls_files_before_the_process_ends(tmp_path: Path) -> None:
    folder = tmp_path / "live"
    left = _killed(folder)
    ended: list[int] = []
    before = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, lambda signum, frame: ended.append(signum))
    try:
        with removing_on_stop(folder):
            os.kill(os.getpid(), signal.SIGTERM)
            # What the signal had before was called after the removal, and only then.
            assert ended == [signal.SIGTERM]
            assert not [path for path in left if path.exists()]
        assert signal.getsignal(signal.SIGTERM) is not before
    finally:
        signal.signal(signal.SIGTERM, before)


def test_a_binary_that_changed_its_version_mid_interview_ends_it_and_leaves_no_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Asked once when the interview opens, then before each call: the third answer is another.
    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE, "And more."],
        stream(ask()),
        stream(ask()),
        auth="subscription",
        versions=("2.1.322", "2.1.322", "2.1.301"),
    )

    assert held.code == 2 and len(held.binary.spawns) == 1
    assert held.error["reported"] == "2.1.301" and held.error["recorded"] == "2.1.322"
    assert _holding(tmp_path, TOKEN) == []


def test_the_command_s_end_removes_what_was_written_after_a_call_s_own_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = call.ask
    late: list[Path] = []

    def ask_then_a_late_write(prompt: str, **given: Any) -> Any:  # noqa: ANN401 - the call's own
        answered = real(prompt, **given)
        # As a binary still alive after its call would: its login file and a log, written again.
        late.append(write_login(given["workdir"] / "config", TOKEN, place="plan_call"))
        late.append(given["workdir"] / "debug.log")
        late[-1].write_text(TOKEN)
        return answered

    monkeypatch.setattr(call, "ask", ask_then_a_late_write)

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()), auth="subscription")

    assert held.code == 0 and len(late) == 2
    assert not [path for path in late if os.path.lexists(path)]
    assert _holding(tmp_path, TOKEN) == []


def _left_by_hand(folder: Path, call: str = "0001") -> list[Path]:
    """What a killed interview leaves, written as files and by no writer of the credential's."""
    where = folder / CALLS_DIR / call
    (where / "config").mkdir(parents=True, exist_ok=True)
    (folder / "proposals").mkdir(exist_ok=True)
    (folder / RECORD_NAME).write_text("a killed interview's record\n")
    (where / "config" / LOGIN_FILE).write_text(json.dumps({"token": TOKEN}))
    (where / "debug.log").write_text(TOKEN)
    (where / "settings.json").write_text("{}\n")
    return [where / "config" / LOGIN_FILE, where / "debug.log"]


def test_a_killed_interview_the_list_names_is_cleared_at_another_s_start_wherever_it_lies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    listed = own_list(monkeypatch, tmp_path)
    far = tmp_path / "elsewhere" / "deep" / "killed-far"
    left = _left_by_hand(far)
    cli.listed(far)

    seen_at_the_first_call: list[list[Path]] = []

    def looked(_workdir: Path) -> None:
        if not seen_at_the_first_call:
            seen_at_the_first_call.append([path for path in left if os.path.lexists(path)])

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        TYPED,
        *answers(),
        out=tmp_path / "here" / "next-1",
        leaves=looked,
    )

    assert held.code == 0
    # Gone before the first call was made: at the start, not only at the end.
    assert seen_at_the_first_call == [[]]
    assert not [path for path in left if os.path.lexists(path)]
    assert (far / RECORD_NAME).exists() and (far / CALLS_DIR / "0001" / "settings.json").exists()
    assert listed.read_text().splitlines() == [json.dumps(str(far)), json.dumps(str(held.folder))]


def test_a_killed_interview_the_list_names_is_cleared_at_another_s_end_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    own_list(monkeypatch, tmp_path)
    far = tmp_path / "elsewhere" / "killed-later"
    far.mkdir(parents=True)
    cli.listed(far)
    left: list[Path] = []

    def killed_meanwhile(_workdir: Path) -> None:
        # Another interview, listed before this one began, is killed while this one's call runs.
        left.extend(_left_by_hand(far))

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        out=tmp_path / "here" / "next-2",
        leaves=killed_meanwhile,
    )

    assert held.code == 0 and left
    assert not [path for path in left if os.path.lexists(path)]


def test_a_listed_folder_that_is_gone_is_passed_over_and_one_with_more_in_it_left_and_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    listed = own_list(monkeypatch, tmp_path)
    other = tmp_path / "a-run"
    kept = _left_by_hand(other)
    (other / "run.json").write_text("{}")
    cli.listed(other)
    cli.listed(tmp_path / "gone")
    listed.write_text(listed.read_text() + "not json\n" + json.dumps("relative/path") + "\n")

    held = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()))

    assert held.code == 2 and held.error["calls_not_cleared"] == "1"
    assert all(path.exists() for path in kept)
    for path in kept:
        path.unlink()
    again = hold(tmp_path, monkeypatch, capsys, [FIRST_MESSAGE], stream(ask()))
    assert again.code == 0


def test_an_error_the_command_does_not_name_ends_it_with_its_own_status_and_its_kind_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    try:
        held = hold(
            tmp_path,
            monkeypatch,
            capsys,
            [FIRST_MESSAGE],
            RuntimeError(f"words of no one's that name {TOKEN}"),
            auth="subscription",
        )
    except RuntimeError:
        pytest.fail("an error the command does not name escaped it")

    # Not 1, the status a canary ends it with, nor a traceback's.
    assert held.code == cli.EXIT_REFUSED == 2
    assert held.error == {"error": "the interview ended on an error", "kind": "RuntimeError"}
    assert TOKEN not in held.err
    assert not list(tmp_path.rglob(LOGIN_FILE))


def test_a_killed_interview_the_list_names_is_cleared_though_this_one_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    own_list(monkeypatch, tmp_path)
    far = tmp_path / "elsewhere" / "killed-before"
    left = _left_by_hand(far)
    cli.listed(far)

    held = hold(
        tmp_path,
        monkeypatch,
        capsys,
        [FIRST_MESSAGE],
        stream(ask()),
        auth="subscription",
        environ={},
    )

    assert held.code == 2 and "CLAUDE_CODE_OAUTH_TOKEN is not set" in held.error["error"]
    assert not [path for path in left if os.path.lexists(path)]
