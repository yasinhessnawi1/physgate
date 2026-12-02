"""A raw session is ended with every process it started, and nothing else is ever signalled.

A session leads a process group and a POSIX session of its own. A tool's command runs in a
group of its own, so a kill of the session's group leaves it running, handed to init once the
session is dead, and free to make a place again by its full path after the round has read and
moved the trial. These rows spawn a stand-in session whose children do exactly that (one in a
group of its own, one in the session's group, each writing a file by its full path, making
its directory again when it is gone; a third whose parent has ended, so that it is init's
child in a group that is not the session's) and end it both ways the arm does: as the process's own
unreaped child, and as a session an earlier runner left.

The other half: a resume holds no child, so the session's pid may be another process's by
then. Nothing is signalled by a group's or a session's id unless the leader still runs with
exactly its recorded start time and names the session's id after its flag among its own
arguments; with the leader gone only the processes seen while it lived are signalled, each by
its own start time. A start near the recorded one, or the id alone, still refuses the round
(the store's test), and never signals. The facts a resume signals by are the round's own
ledger's, never the file in the session's place; and a child is the session's only by the
marker in its environment, never by its arguments.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from task_fixtures import own_task
from test_the_raw_arm_s_credential_is_handled_as_a_role_session_s import _script, _setup

from physgate.evaluation.baseline import runner
from physgate.evaluation.per_role.arms import raw, whole_tree
from physgate.evaluation.tiers.store import PLACE, _session_runs, work_root
from physgate.evaluation.tiers.task import parse_task
from physgate.orchestrator.dispatch import _LSTART
from physgate.orchestrator.processes import Proc, command_of, started_at, tree

WRITER = (
    "import os, sys, time\n"
    "while True:\n"
    "    os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)\n"
    "    open(sys.argv[1], 'w').write('x')\n"
    "    time.sleep(0.02)\n"
)
#: Starts a writer and ends: the writer is handed to init, in a group that is not the session's.
HANDS_OVER = (
    "import subprocess, sys\n"
    "child = subprocess.Popen([sys.executable, '-c', sys.argv[2], sys.argv[1]])\n"
    "open(sys.argv[1] + '.pid', 'w').write(str(child.pid))\n"
)
LEADER = (
    "import os, subprocess, sys, time\n"
    "out, writer, hands_over = sys.argv[1], sys.argv[2], sys.argv[3]\n"
    "own = subprocess.Popen([sys.executable, '-c', writer, out + '/made/own-group'],"
    " process_group=0)\n"
    "same = subprocess.Popen([sys.executable, '-c', writer, out + '/made/same-group'])\n"
    "os.makedirs(out + '/made', exist_ok=True)\n"
    "subprocess.run([sys.executable, '-c', hands_over, out + '/made/orphan', writer],"
    " process_group=0, check=True)\n"
    "orphan = open(out + '/made/orphan.pid').read()\n"
    "open(out + '/pids.tmp', 'w').write(f'{own.pid} {same.pid} {orphan}')\n"
    "os.rename(out + '/pids.tmp', out + '/pids')\n"
    "time.sleep(300)\n"
)
TASK = parse_task(json.dumps(own_task()).encode())
NEVER = "Thu Jan  1 00:00:00 1970"
#: The session id the stand-in leader carries on its command line, as a real session does.
SID = "s-1"
#: A leader whose one child left its group and its POSIX session (a session of its own); the
#: leader's arguments between the place and the session id are the child's own.
APART = (
    "import subprocess, sys, time\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)',"
    " *sys.argv[2:-2]], start_new_session=True)\n"
    "open(sys.argv[1] + '/apart.tmp', 'w').write(str(child.pid))\n"
    "import os; os.rename(sys.argv[1] + '/apart.tmp', sys.argv[1] + '/apart')\n"
    "time.sleep(300)\n"
)


def _runs(pid: int) -> bool:
    try:
        return started_at(pid) is not None
    except OSError:
        return True


def _marked(config: Path) -> dict[str, str]:
    """This process's environment with the session's own configuration directory set."""
    return {**os.environ, whole_tree.OWN_CONFIG: str(config)}


def _apart(
    tmp_path: Path, config: Path | None, argv: tuple[str, ...] = ()
) -> tuple[subprocess.Popen[bytes], int]:
    """A leader whose child is in a session of its own; the child's environment as given."""
    leader = subprocess.Popen(
        [sys.executable, "-c", APART, str(tmp_path), *argv, "--session-id", SID],
        start_new_session=True,
        env=_marked(config) if config is not None else dict(os.environ),
    )
    deadline = time.monotonic() + 20
    while not (tmp_path / "apart").exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    apart = int((tmp_path / "apart").read_text())
    assert apart in {proc.pid for proc in tree(leader.pid)}
    assert leader.pid not in (os.getpgid(apart), os.getsid(apart))
    return leader, apart


def _shifted(started: str, seconds: float) -> str:
    """The start time ``ps`` would print for a start ``seconds`` later, as a clock set since."""
    at = time.mktime(time.strptime(started, _LSTART)) + seconds
    return time.strftime(_LSTART, time.localtime(at))


def _ended(process: subprocess.Popen[bytes], within: float = 5.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline and process.poll() is None:
        time.sleep(0.05)
    return process.poll() is not None


def _wait_gone(pids: list[int], within: float = 5.0) -> list[int]:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline and any(_runs(pid) for pid in pids):
        time.sleep(0.05)
    return [pid for pid in pids if _runs(pid)]


def _kill(pids: list[int]) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            continue


@pytest.fixture
def session(tmp_path: Path) -> Iterator[tuple[subprocess.Popen[bytes], str, list[int], Path]]:
    """A stand-in session and its two children: the process, its start, their pids, the place."""
    process = subprocess.Popen(
        [sys.executable, "-c", LEADER, str(tmp_path), WRITER, HANDS_OVER, "--session-id", SID],
        start_new_session=True,
        env=_marked(tmp_path / "config"),
    )
    children: list[int] = []
    try:
        deadline = time.monotonic() + 20
        while not (tmp_path / "pids").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        children = [int(pid) for pid in (tmp_path / "pids").read_text().split()]
        while time.monotonic() < deadline and not all(
            (tmp_path / "made" / name).exists() for name in ("own-group", "same-group", "orphan")
        ):
            time.sleep(0.02)
        started = started_at(process.pid)
        assert started is not None
        yield process, started, children, tmp_path / "made"
    finally:
        _kill([*children, process.pid])
        process.wait()


def _never_made_again(made: Path) -> bool:
    shutil.rmtree(made, ignore_errors=True)
    time.sleep(0.4)
    return not made.exists()


def test_the_session_s_own_end_leaves_no_child_that_left_its_group_to_write_again(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, started, children, made = session
    assert os.getpgid(children[0]) != process.pid and os.getsid(children[0]) == process.pid
    # And one no walk by parent pid finds: its parent ended, and its group is not the session's.
    assert children[2] not in {proc.pid for proc in tree(process.pid)}
    assert os.getpgid(children[2]) != process.pid and os.getsid(children[2]) == process.pid
    whole_tree.end_with_its_tree(process, started)
    assert process.returncode is not None
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_session_an_earlier_runner_left_is_ended_with_its_whole_tree(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, started, children, made = session
    left = whole_tree.end_left_tree(process.pid, started, 2.0, SID)
    assert left == []
    process.wait()
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_child_seen_while_the_session_lived_is_ended_by_its_own_start_once_the_leader_is_gone(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process, started, children, made = session
    seen = whole_tree.whole_tree(
        process.pid, lambda: whole_tree.leads_still(process.pid, started, SID)
    )
    assert {proc.pid for proc in seen} >= set(children)
    process.kill()
    process.wait()
    # The leader is gone: nothing may now be signalled by its id, or looked for through it.
    by_id: list[object] = []

    def killpg(*args: object) -> None:
        by_id.append(args)

    def members(leader: int) -> list[Proc]:
        by_id.append(leader)
        return []

    monkeypatch.setattr(os, "killpg", killpg)
    monkeypatch.setattr(whole_tree, "session_members", members)
    left = whole_tree.kill_whole_tree(
        process.pid, seen, lambda: whole_tree.leads_still(process.pid, started, SID)
    )
    assert left == [] and by_id == []
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_pid_that_is_another_process_s_by_now_is_never_signalled_nor_its_group(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    # The stand-in is here the unrelated process that got the dead session's pid: it runs,
    # it leads a group and a session, and its start time is not the recorded one.
    process, _started, children, _made = session
    assert whole_tree.end_left_tree(process.pid, NEVER, 0.2, "s-other") == []
    assert (
        whole_tree.whole_tree(
            process.pid, lambda: whole_tree.leads_still(process.pid, NEVER, "s-other")
        )
        == []
    )
    time.sleep(0.3)
    assert process.poll() is None and all(_runs(pid) for pid in children)


@pytest.mark.parametrize("off", [2, 3600])
def test_a_leader_whose_start_is_not_exactly_the_recorded_one_is_never_signalled_and_refuses(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path], off: int
) -> None:
    # A start near the recorded one (2 s off), or one a clock moved since with the session id
    # on the command line (an hour off): the store still counts the session as running, so the
    # round refuses; but nothing is signalled by a group's or a session's id on that, since the
    # record may name another process and any process may carry the id.
    process, started, children, _made = session
    recorded = _shifted(started, off)
    assert _session_runs(process.pid, recorded, SID) is True
    assert not whole_tree.leads_still(process.pid, recorded, SID)
    assert whole_tree.end_left_tree(process.pid, recorded, 0.5, SID) == []
    time.sleep(0.3)
    assert process.poll() is None, "a leader matching by its id alone was signalled"
    assert all(_runs(pid) for pid in children)


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param((), id="no_session_id"),
        pytest.param((SID,), id="the_id_not_after_its_flag"),
        pytest.param((f"--session-id {SID}",), id="flag_and_id_in_one_argument"),
        pytest.param(("--session-id", "s-10"), id="another_id_it_begins"),
    ],
)
def test_a_leader_with_the_recorded_start_but_not_the_session_s_id_is_never_signalled(
    tmp_path: Path, argv: tuple[str, ...]
) -> None:
    # The start time is exactly the recorded one, but the leader does not name the session's
    # id after its flag, each as an argument of its own: it is not the session.
    leader = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)", *argv],
        start_new_session=True,
        env=_marked(tmp_path / "config"),
    )
    try:
        started = None
        deadline = time.monotonic() + 20
        while started is None and time.monotonic() < deadline:
            started = started_at(leader.pid)
        assert started is not None
        assert not whole_tree.leads_still(leader.pid, started, SID)
        assert whole_tree.end_left_tree(leader.pid, started, 0.5, SID, tmp_path / "config") == []
        time.sleep(0.3)
        assert leader.poll() is None, f"a leader without the session's id was signalled ({argv})"
    finally:
        _kill([leader.pid])
        leader.wait()


def test_an_empty_id_after_its_flag_proves_no_session(tmp_path: Path) -> None:
    # A trailing empty argument (which ps does not show) after the flag, and an empty id kept.
    leader = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)", "--session-id", ""],
        start_new_session=True,
    )
    try:
        started = None
        deadline = time.monotonic() + 20
        while started is None and time.monotonic() < deadline:
            started = started_at(leader.pid)
        assert started is not None
        assert not whole_tree.leads_still(leader.pid, started, "")
        assert whole_tree.end_left_tree(leader.pid, started, 0.2, "") == []
        time.sleep(0.3)
        assert leader.poll() is None, "a leader was signalled on an empty id"
    finally:
        _kill([leader.pid])
        leader.wait()


#: Replaces itself, by ``execve``, with this interpreter run with the arguments and environment
#: given as JSON: an empty first argument and an environment string with no ``=`` are allowed,
#: which Python's own ``execve`` refuses.
EXECS = (
    "import ctypes, json, sys\n"
    "argv, env = json.loads(sys.argv[1]), json.loads(sys.argv[2])\n"
    "def strings(items):\n"
    "    return (ctypes.c_char_p * (len(items) + 1))(*[i.encode() for i in items], None)\n"
    "libc = ctypes.CDLL(None, use_errno=True)\n"
    "libc.execve(sys.executable.encode(), strings(argv), strings(env))\n"
    "sys.exit(f'execve failed: {ctypes.get_errno()}')\n"
)


def test_an_id_in_the_environment_after_an_empty_first_argument_is_never_an_argument(
    tmp_path: Path,
) -> None:
    # The arguments end on the flag and the environment begins with the id. Read as one run of
    # strings with an empty first argument skipped as padding, the id would complete the pair.
    argv = ["", "-c", "import time; time.sleep(300)", "--session-id"]
    env = [SID, "A=1"]
    leader = subprocess.Popen(
        [sys.executable, "-c", EXECS, json.dumps(argv), json.dumps(env)],
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 20
        line = None
        while time.monotonic() < deadline and "--session-id" not in (line or ""):
            line = command_of(leader.pid)
            time.sleep(0.05)
        assert line is not None and "--session-id" in line, "the process was not replaced"
        started = started_at(leader.pid)
        assert started is not None
        found = whole_tree.arguments_and_environment(leader.pid)
        assert found is None or SID not in found[0]
        assert not whole_tree.leads_still(leader.pid, started, SID)
        assert whole_tree.end_left_tree(leader.pid, started, 0.2, SID) == []
        time.sleep(0.3)
        assert leader.poll() is None, "a leader was signalled on an id from its environment"
    finally:
        _kill([leader.pid])
        leader.wait()


def test_the_start_is_asked_after_the_arguments_are_read(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The pid is another's by the time its arguments have been read: they are not the session's.
    process, started, _children, _made = session
    read = []
    real = whole_tree.arguments_and_environment

    def arguments(pid: int) -> tuple[list[str], list[str]] | None:
        read.append(pid)
        return real(pid)

    def start(pid: int) -> str | None:
        return NEVER if read else started

    monkeypatch.setattr(whole_tree, "arguments_and_environment", arguments)
    monkeypatch.setattr(whole_tree, "started_at", start)
    assert not whole_tree.leads_still(process.pid, started, SID)
    assert read == [process.pid]


def test_the_marker_is_read_from_the_environment_alone_never_from_the_arguments(
    tmp_path: Path,
) -> None:
    config = tmp_path / "config"
    marker = f"{whole_tree.OWN_CONFIG}={config}"
    argued = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)", marker],
        env={k: v for k, v in os.environ.items() if k != whole_tree.OWN_CONFIG},
    )
    carried = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)"], env=_marked(config)
    )
    try:
        time.sleep(0.3)
        assert not whole_tree.carries_own_config(argued.pid, config)
        assert whole_tree.carries_own_config(carried.pid, config)
    finally:
        _kill([argued.pid, carried.pid])
        argued.wait()
        carried.wait()


@pytest.mark.parametrize(
    "how",
    [
        "confirmed_by_its_start",
        "confirmed_by_its_id_alone",
        "child_without_the_marker",
        "marker_only_in_its_arguments",
    ],
)
def test_a_child_in_a_session_of_its_own_is_ended_only_with_the_proof_of_its_start_and_marker(
    tmp_path: Path, how: str
) -> None:
    # A session of its own (setsid) is what a session that misbehaves would leave running:
    # found by its parent link down from the leader, and ended with it, but only where the
    # leader is confirmed by exactly its start time and its id (a session id is a token any
    # process can carry) and the child carries the session's own configuration directory in
    # its environment, not merely among its arguments.
    config = tmp_path / "config"
    marked = how not in ("child_without_the_marker", "marker_only_in_its_arguments")
    argv = (f"{whole_tree.OWN_CONFIG}={config}",) if how == "marker_only_in_its_arguments" else ()
    leader, apart = _apart(tmp_path, config if marked else None, argv)
    try:
        started = started_at(leader.pid)
        assert started is not None
        recorded = _shifted(started, 3600) if how == "confirmed_by_its_id_alone" else started
        whole_tree.end_left_tree(leader.pid, recorded, 0.5, SID, config)
        if how == "confirmed_by_its_id_alone":
            # Nothing is signalled: not the leader, its group or its session.
            time.sleep(0.3)
            assert leader.poll() is None, "a leader matching by its id alone was signalled"
            assert _runs(apart)
            return
        # The leader's own group and session are signalled once it passes the strict test.
        assert _ended(leader)
        if how == "confirmed_by_its_start":
            assert _wait_gone([apart]) == [], "the child in a session of its own was not ended"
        else:
            time.sleep(0.3)
            assert _runs(apart), f"a process outside the group and session was signalled ({how})"
    finally:
        _kill([apart, leader.pid])
        leader.wait()


@pytest.fixture
def older(tmp_path: Path) -> Iterator[subprocess.Popen[bytes]]:
    """A process that started a second or more before the session the test spawns next."""
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)"],
        start_new_session=True,
        env=_marked(tmp_path / "config"),
    )
    time.sleep(1.1)
    try:
        yield process
    finally:
        _kill([process.pid])
        process.wait()


def test_a_process_that_started_before_the_leader_is_never_taken_for_its_child(
    older: subprocess.Popen[bytes],
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A pid reused since: the parent link names the leader, the start time says it is older
    # than the leader, so it is no child of the leader's and is never signalled.
    process, started, _children, _made = session
    older_start = started_at(older.pid)
    assert older_start is not None

    def tree_with_the_older(root: int) -> list[Proc]:
        found = tree(root)
        return [*found, Proc(older.pid, root, older_start)] if root == process.pid else found

    monkeypatch.setattr(whole_tree, "tree", tree_with_the_older)
    # It carries the session's marker, so only its start tells it from a child.
    assert whole_tree.carries_own_config(older.pid, _made.parent / "config")
    whole_tree.end_left_tree(process.pid, started, 0.5, SID, _made.parent / "config")
    assert _ended(process)
    time.sleep(0.3)
    assert older.poll() is None, "a process older than the leader was signalled"


def test_a_process_at_a_seen_pid_with_another_start_time_is_not_the_one_seen(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, _started, children, _made = session
    reused = [Proc(pid, 1, NEVER) for pid in (process.pid, *children)]
    assert whole_tree.kill_whole_tree(process.pid, reused, lambda: False) == []
    time.sleep(0.3)
    assert process.poll() is None and all(_runs(pid) for pid in children)


def test_a_pid_taken_by_another_between_the_look_and_the_signal_is_not_signalled(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The look said each was still the process seen; by the signal, each pid is another's.
    # The start time is asked again at the signal itself, never trusted from the look.
    process, _started, children, _made = session
    reused = [Proc(pid, 1, NEVER) for pid in (process.pid, *children)]
    looks = iter([reused])
    monkeypatch.setattr(whole_tree, "_still_running", lambda procs: next(looks, []))
    assert whole_tree.kill_whole_tree(process.pid, reused, lambda: False) == []
    time.sleep(0.3)
    assert process.poll() is None and all(_runs(pid) for pid in children)


def test_a_leader_that_ends_between_two_looks_takes_what_the_second_found_with_it(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path],
) -> None:
    process, _started, _children, _made = session
    # Confirmed before the look and no longer after it: what the look found is dropped,
    # since the id it was found through may have been another's by then.
    answers = iter([True, False])
    assert whole_tree.whole_tree(process.pid, lambda: next(answers, False)) == []


def test_the_arm_s_own_way_out_of_a_session_that_still_runs_ends_its_whole_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    leader = tmp_path / "leader.py"
    argv = ["leader", str(out), WRITER, HANDS_OVER]
    leader.write_text(f"import sys\nsys.argv = {argv!r}\n{LEADER}")
    binary = _script(tmp_path / "claude", f"exec {sys.executable} {leader}\n")

    def interrupted(process: subprocess.Popen[bytes], *_a: object, **_k: object) -> None:
        # The wait for the session is left while it runs: a stop signal, an interrupt.
        deadline = time.monotonic() + 20
        while not (out / "pids").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        raise KeyboardInterrupt

    monkeypatch.setattr(raw, "await_session", interrupted)
    children: list[int] = []
    try:
        with pytest.raises(KeyboardInterrupt):
            raw.run_raw(TASK, _setup(tmp_path, binary), tmp_path / "w", cap=10**9)
        children = [int(pid) for pid in (out / "pids").read_text().split()]
        assert _wait_gone(children) == []
        assert _never_made_again(out / "made")
    finally:
        _kill(children)


def _left_place(tmp_path: Path, facts: dict[str, object]) -> tuple[Path, Path]:
    """A store with one place of a round, its session's process facts as given: store, place."""
    store = tmp_path / "store"
    place = work_root(store, "control") / "baseline-0123456789abcdef-0000-1"
    sdir = place / PLACE / "session"
    sdir.mkdir(parents=True)
    (sdir / "process.json").write_text(json.dumps({**facts, "kind": "raw"}))
    return store, place


def _ledger(tmp_path: Path, facts: dict[str, object] | None) -> runner.Ledger:
    """The round's ledger, its entry 0's first session released with ``facts`` (or none)."""
    released: dict[str, object] = {"kind": runner.RELEASED, "index": 0, "session": 1}
    return runner.Ledger(tmp_path / "ledger.jsonl", [{**released, **(facts or {})}])


def test_a_resume_stops_a_session_its_round_left_with_everything_the_session_started(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path], tmp_path: Path
) -> None:
    process, started, children, made = session
    facts: dict[str, object] = {"pid": process.pid, "started": started, "session_id": SID}
    store, place = _left_place(tmp_path, facts)
    ledger = _ledger(tmp_path, facts)
    assert runner.stop_own_left_sessions(store, "control", frozenset({place}), ledger) == [
        place.name
    ]
    process.wait()
    assert _wait_gone(children) == []
    assert _never_made_again(made)


def test_a_resume_judges_each_session_of_an_entry_by_its_own_release_line(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path], tmp_path: Path
) -> None:
    # Two sessions of one entry: the first's release line names another live process with its
    # own id. The place of the second is judged by the second's line alone: its session is
    # stopped, and the process the first line names is never signalled.
    process, started, children, made = session
    other = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(300)", "--session-id", "s-other"],
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 20
        other_start = None
        while other_start is None and time.monotonic() < deadline:
            other_start = started_at(other.pid)
        first = {"pid": other.pid, "started": other_start, "session_id": "s-other"}
        second = {"pid": process.pid, "started": started, "session_id": SID}
        store = tmp_path / "store"
        place = work_root(store, "control") / "baseline-0123456789abcdef-0000-2"
        sdir = place / PLACE / "session"
        sdir.mkdir(parents=True)
        (sdir / "process.json").write_text(json.dumps({**second, "kind": "raw"}))
        released = {"kind": runner.RELEASED, "index": 0}
        ledger = runner.Ledger(
            tmp_path / "ledger.jsonl",
            [{**released, "session": 1, **first}, {**released, "session": 2, **second}],
        )
        assert runner.stop_own_left_sessions(store, "control", frozenset({place}), ledger) == [
            place.name
        ]
        assert _ended(process, within=15), "the second session was not stopped"
        assert _wait_gone(children) == []
        assert _never_made_again(made)
        assert other.poll() is None, "the process another session's line names was signalled"
    finally:
        _kill([other.pid])
        other.wait()


def test_a_resume_signals_by_its_own_ledger_never_by_the_facts_in_the_session_s_place(
    session: tuple[subprocess.Popen[bytes], str, list[int], Path], tmp_path: Path
) -> None:
    # The file in the session's place names the stand-in, exactly as a session would rewrite
    # it to point a resume at another session of the user's; the ledger, which the round alone
    # writes, says nothing of it. Nothing is signalled, and the stand-in refuses the round.
    process, started, children, _made = session
    facts: dict[str, object] = {"pid": process.pid, "started": started, "session_id": SID}
    store, place = _left_place(tmp_path, facts)
    for ledger in (_ledger(tmp_path, None), _ledger(tmp_path, {**facts, "session_id": "s-2"})):
        runner.stop_own_left_sessions(store, "control", frozenset({place}), ledger)
        time.sleep(0.3)
        assert process.poll() is None, "a session was signalled by the facts in its own place"
        assert all(_runs(pid) for pid in children)
