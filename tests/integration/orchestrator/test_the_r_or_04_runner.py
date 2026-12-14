"""R-OR-04's runner (experiments/R-OR-04/CRITERIA.md §8c), each piece held to what it must do.

R-OR-03's runner tests, carried over and extended for R-OR-04's changes.

None of these starts a run or the binary: the cycles themselves are the experiment, run by
its owner. What is checked here is every piece a cycle's verdict rests on, so that a
cycle's number is the orchestrator's, not the harness's.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import os
import random
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, cast

import kill_cycles
import pytest
import r_or_04_procs as procs
import r_or_04_torn_writer as torn_writer
from kill_cycles import (
    BINARY_SHA256,
    D_INFRA_RETRY_S,
    DRAW_BASE,
    LANDED,
    TOOL_ARMS,
    harness_files,
    heartbeat,
    heartbeat_command,
    no_beat_after,
    no_growth,
    parses,
    script_shape,
    session_script,
    stamp_and_refusals,
    torn_kept,
)
from pydantic import BaseModel

from physgate.knowledge import loader
from physgate.orchestrator.dispatch import ClaudeDispatcher
from physgate.orchestrator.loop import LEFTOVER_HALTS
from physgate.oslayer.session_temp import session_temps_root

PERL = Path("/usr/bin/perl")
needs_perl = pytest.mark.skipif(not PERL.exists(), reason="no /usr/bin/perl")
darwin = pytest.mark.skipif(sys.platform != "darwin", reason="macOS facts")


# -- 1. pins -----------------------------------------------------------------------------


def test_the_binary_pin_is_the_criteria_s_and_the_commit_pin_is_a_parameter() -> None:
    assert BINARY_SHA256 == "1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99"
    # The pinned commit is filled at the criteria's freeze and passed to every run; the driver
    # holds no commit of its own.
    assert not hasattr(kill_cycles, "SRC_COMMIT")
    assert kill_cycles.ALLOWED_PREFIXES == ("tests/", "experiments/R-OR-04/")


def _git(repo: Path, *args: str) -> str:
    env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(repo),
    }
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    for path in ("src/pkg/a.py", "tests/t.py", "uv.lock", "experiments/R-OR-04/CRITERIA.md"):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(f"# {path}\n")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "s.py").write_text("x = 1\n")
    _git(repo, "init", "-q", "-b", "master")
    _record(repo, "pin")
    return repo, _git(repo, "rev-parse", "HEAD")


def _record(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def test_the_pin_rule_lets_a_run_commit_change_only_the_harness_and_the_experiment(
    tmp_path: Path,
) -> None:
    repo, pin = _repo(tmp_path)
    (repo / "tests" / "t.py").write_text("# changed\n")
    (repo / "experiments" / "R-OR-04" / "RUN.md").write_text("run\n")
    _record(repo, "runner")
    facts, refused = kill_cycles.pin_facts(pin, repo)
    assert refused == []
    assert facts["src_is_src_of_pin"] is True
    assert facts["src_tree"] == _git(repo, "rev-parse", f"{pin}:src")
    assert sorted(facts["changed_against_pin"]) == [
        "experiments/R-OR-04/RUN.md",
        "tests/t.py",
    ]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ("src/pkg/a.py", "src/ is not src/ at the pinned commit"),
        ("uv.lock", "outside tests/ and experiments/R-OR-04/"),
        ("experiments/R-OR-03/RUN.md", "outside tests/ and experiments/R-OR-04/"),
    ],
)
def test_the_pin_rule_refuses_any_other_change(tmp_path: Path, change: str, why: str) -> None:
    repo, pin = _repo(tmp_path)
    (repo / change).parent.mkdir(parents=True, exist_ok=True)
    (repo / change).write_text("# changed\n")
    _record(repo, "outside")
    _, refused = kill_cycles.pin_facts(pin, repo)
    assert any(why in r for r in refused), refused


def test_a_file_moved_into_tests_still_names_the_place_it_left(tmp_path: Path) -> None:
    repo, pin = _repo(tmp_path)
    _git(repo, "mv", "scripts/s.py", "tests/s.py")
    _record(repo, "move")
    facts, refused = kill_cycles.pin_facts(pin, repo)
    assert "scripts/s.py" in facts["changed_outside_allowed"]
    assert refused


def test_the_pin_must_be_a_full_hash_of_a_commit_here(tmp_path: Path) -> None:
    repo, pin = _repo(tmp_path)
    for wrong in (pin[:7], "f" * 40, "master"):
        facts, refused = kill_cycles.pin_facts(wrong, repo)
        assert any("not the full hash of a commit" in r for r in refused), wrong
        assert facts["src_is_src_of_pin"] is False


def test_r_and_b_are_read_from_the_script() -> None:
    # Three always-loaded knowledge reads, the spec, the interface contract, the Bash step,
    # the proposal, the closing text (§5).
    assert len(list(loader.always_loaded("electrical"))) == 3
    assert session_script().main[4]["input"]["file_path"].endswith("interfaces/iface.bus.json")
    assert script_shape(session_script()) == (8, 6)
    assert session_script().main[5]["tool"] == "Bash"


def test_a_script_without_exactly_one_bash_step_is_refused() -> None:
    script = session_script()
    script.main.append(script.main[5])
    with pytest.raises(ValueError, match="2 Bash steps"):
        script_shape(script)


# -- kill anchors ------------------------------------------------------------------------


def test_each_arm_draws_from_its_own_seeded_generator() -> None:
    assert DRAW_BASE == {
        "fake": 40_000,
        "real": 50_000,
        "tool": 60_000,
        "session-request": 70_000,
        "session-tool": 80_000,
        "torn": 90_000,
        "detached": 100_000,
    }
    assert set(LANDED) == set(DRAW_BASE)
    assert D_INFRA_RETRY_S == (1.0,)


def test_the_torn_draw_is_file_then_write_then_cut_from_one_generator() -> None:
    counts = {"events.jsonl": 40, "ledger.jsonl": 12, "store/journal.jsonl": 3}
    f, n, rng = torn_writer.draw(31, counts)
    mirror = random.Random(90_031)
    assert f == mirror.randrange(3)
    assert n == mirror.randint(1, counts[torn_writer.FILES[f]])
    assert rng.randint(1, 500) == mirror.randint(1, 500)


# -- 4. the heartbeat --------------------------------------------------------------------


def test_points_12_and_13_fail_on_a_heartbeat_with_no_line_that_parses() -> None:
    empty = heartbeat(b"")
    garbled = heartbeat(b"1796411703.N\n1796411703.N\n")
    assert garbled["parsed"] == 0
    for beat in (empty, garbled):
        assert not no_beat_after(beat, stop_epoch=2e9)
        assert not no_growth(beat["size"], beat["size"], beat)


def test_points_12_and_13_judge_a_heartbeat_that_parses() -> None:
    beat = heartbeat(b"100.25\n100.35\n")
    assert beat["last"] == pytest.approx(100.35)
    assert no_beat_after(beat, stop_epoch=100.40)
    assert not no_beat_after(beat, stop_epoch=100.30)
    assert not no_beat_after(beat, stop_epoch=None)
    assert no_growth(14, 14, beat)
    assert not no_growth(14, 21, beat)


@needs_perl
def test_the_heartbeat_command_stamps_sub_second_time_into_the_temporary_directory(
    tmp_path: Path,
) -> None:
    name = "r-or-04-heartbeat-test.log"
    command = heartbeat_command(name)
    assert name in command and "$TMPDIR" in command and "%N" not in command
    shell = subprocess.Popen(
        ["/bin/bash", "-c", command],
        env={"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path)},
        start_new_session=True,
    )
    try:
        time.sleep(1.0)
    finally:
        os.killpg(shell.pid, signal.SIGKILL)
        shell.wait()
    beat = heartbeat((tmp_path / name).read_bytes())
    assert beat["parsed"] >= 3
    stamps = [float(r) for r in (tmp_path / name).read_text().split()]
    assert any(s != int(s) for s in stamps)
    assert abs(stamps[-1] - time.time()) < 5


# -- 2. the session check on macOS (point 7) ---------------------------------------------


@needs_perl
def test_the_point_7_positive_control_sees_a_process_left_in_a_known_session(
    tmp_path: Path,
) -> None:
    mode = procs.GETSID if procs.getsid_readable() else procs.PGID
    control = procs.positive_control(kill_cycles.left_running, tmp_path / "a", mode)
    assert control["passed"], control
    assert control["reported_after_kill"] == []


@needs_perl
def test_the_positive_control_also_holds_on_the_process_group_fallback(tmp_path: Path) -> None:
    control = procs.positive_control(kill_cycles.left_running, tmp_path / "b", procs.PGID)
    assert control["passed"], control


@needs_perl
def test_a_control_that_sees_nothing_fails(tmp_path: Path) -> None:
    control = procs.positive_control(lambda run_dir, mode: [], tmp_path / "c", procs.GETSID)
    assert not control["passed"]


def test_getsid_reads_another_session_here() -> None:
    assert procs.getsid_readable()


# -- 7. arm F: the fixture and the facts its landing check reads ----------------------------


@darwin
def test_the_kernel_s_ignored_signals_are_read_for_another_process() -> None:
    ignoring = subprocess.Popen(
        [str(PERL), "-e", "$SIG{TERM}=$SIG{HUP}=$SIG{INT}=q(IGNORE); sleep 30"]
    )
    plain = subprocess.Popen(["sleep", "30"])
    try:
        time.sleep(0.5)
        ignored = procs.ignored_signals(ignoring.pid)
        assert ignored is not None
        assert {"SIGTERM", "SIGHUP", "SIGINT"} <= set(ignored)
        assert not {"SIGTERM", "SIGHUP", "SIGINT"} & set(procs.ignored_signals(plain.pid) or [])
    finally:
        ignoring.kill()
        plain.kill()
        ignoring.wait()
        plain.wait()
    assert procs.ignored_signals(ignoring.pid) is None


def _run_dir_with_session(tmp_path: Path, subtask: str, *, home: bool = True) -> Path:
    run_dir = tmp_path / "run"
    sdir = run_dir / "sessions" / "sess-1"
    sdir.mkdir(parents=True)
    if home:
        (sdir / "home").mkdir()
    record = {
        "pid": os.getpid(),
        "started": "never",
        "session_id": "sess-1",
        "argv": ["claude", "-p", f"You work on subtask {subtask} now"],
    }
    (sdir / "process.json").write_text(json.dumps(record))
    return run_dir


def test_arm_f_s_fixture_is_written_into_the_session_s_home_and_run_through_home(
    tmp_path: Path,
) -> None:
    run_dir = _run_dir_with_session(tmp_path, "sub-a")
    name = kill_cycles.fixture_name("abcd1234", 43)
    where, command = kill_cycles.place_fixture(run_dir, "sub-a", name, place="home")
    assert where == run_dir / "sessions" / "sess-1" / "home"
    assert name == "r-or-04-fixture-abcd1234-43.pl"
    assert (where / name).read_bytes() == (
        kill_cycles.HERE / "r_or_04_detached_fixture.pl"
    ).read_bytes()
    assert os.access(where / name, os.X_OK)
    # Not the last command, so the shell waits for the fixture rather than becoming it.
    assert command == f'/usr/bin/perl "$HOME/{name}"; true'
    assert kill_cycles.FIXTURE_PLACE == "own-temp"


def test_arm_f_s_placement_refuses_without_a_live_session_or_its_home(tmp_path: Path) -> None:
    run_dir = _run_dir_with_session(tmp_path / "a", "sub-a")
    with pytest.raises(LookupError, match="no live session"):
        kill_cycles.place_fixture(run_dir, "sub-b", "f.pl", place="home")
    (run_dir / "sessions" / "sess-1" / "ended.json").write_text("{}")
    with pytest.raises(LookupError, match="no live session"):
        kill_cycles.place_fixture(run_dir, "sub-a", "f.pl", place="home")
    bare = _run_dir_with_session(tmp_path / "b", "sub-a", home=False)
    with pytest.raises(LookupError, match="home is not there"):
        kill_cycles.place_fixture(bare, "sub-a", "f.pl", place="home")
    with pytest.raises(LookupError, match="no such place"):
        kill_cycles.place_fixture(bare, "sub-a", "f.pl", place="tmp")


@darwin
def test_the_own_temp_fallback_finds_the_session_s_temporary_directory(tmp_path: Path) -> None:
    named = tmp_path / "named"
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        env={"PATH": "/usr/bin:/bin", "CLAUDE_CODE_TMPDIR": str(named)},
    )
    try:
        time.sleep(0.3)
        # Read from the environment where ``ps`` shows it, or else from the parent's newest
        # child made no later than the spawn.
        root = tmp_path / "pgs"
        root.mkdir()
        (root / "older").mkdir()
        time.sleep(0.05)
        (root / "newest").mkdir()
        spawned = time.time()
        time.sleep(0.05)
        (root / "later").mkdir()
        found = kill_cycles.own_temp_of(child.pid, spawned, root=str(root))
        assert found in (named, root / "newest")
        plain = subprocess.Popen(["sleep", "30"], env={"PATH": "/usr/bin:/bin"})
        try:
            assert kill_cycles.own_temp_of(plain.pid, spawned, root=str(root)) == root / "newest"
            assert kill_cycles.own_temp_of(plain.pid, None, root=str(root)) is None
        finally:
            plain.kill()
            plain.wait()
    finally:
        child.kill()
        child.wait()


@darwin
@needs_perl
def test_the_fixture_detaches_ignores_term_and_stamps_until_killed(tmp_path: Path) -> None:
    run_dir = _run_dir_with_session(tmp_path, "sub-a")
    name = kill_cycles.fixture_name("abcd1234", 43)
    home, command = kill_cycles.place_fixture(run_dir, "sub-a", name, place="home")
    fixture = home / name
    # As the session's shell runs it: with HOME the session's home.
    shell = subprocess.Popen(
        ["/bin/sh", "-c", command],
        env={"PATH": "/usr/bin:/bin", "HOME": str(home)},
        start_new_session=True,
    )
    side = home / "side.jsonl"
    tmp_path = home
    try:
        deadline = time.monotonic() + 10
        records: dict[str, dict[str, object]] = {}
        while time.monotonic() < deadline and "detached" not in records:
            records = kill_cycles.side_records(tmp_path)
            time.sleep(0.05)
        started, detached = records["started"], records["detached"]
        pid = int(str(detached["pid"]))
        assert started["pgid"] == started["sid"] == shell.pid
        assert detached["pgid"] == detached["sid"] == detached["setsid"] == pid
        assert detached["ppid"] == shell.pid
        assert detached["ignored"] == ["TERM", "HUP", "INT"]
        assert procs.session_of(pid) == pid != procs.session_of(shell.pid)
        assert procs.group_of(pid) == pid != procs.group_of(shell.pid)
        assert "SIGTERM" in (procs.ignored_signals(pid) or [])
        # The wait starts at the process whose own argv is the fixture, $HOME expanded.
        named = kill_cycles.commands([shell.pid, pid])
        assert kill_cycles.fixture_processes(named, fixture) == [pid]
        time.sleep(0.5)
        os.kill(pid, signal.SIGTERM)
        time.sleep(0.5)
        assert procs.session_of(pid) == pid, "TERM stopped the fixture"
        before = heartbeat((tmp_path / "heartbeat.log").read_bytes())
        assert before["parsed"] >= 3
        os.kill(pid, signal.SIGKILL)
        shell.wait(timeout=10)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(shell.pid, signal.SIGKILL)
    assert side.exists()


def test_arm_f_stamps_its_fixture_and_every_arm_its_imports() -> None:
    common = harness_files("real")
    assert "tests/integration/orchestrator/kill_cycles.py" in common
    assert "tests/integration/orchestrator/scripted_endpoint.py" in common
    assert "tests/integration/orchestrator/r_or_04_torn_writer.py" in common
    assert "tests/stand_in_roles.py" in common
    assert "tests/integration/orchestrator/r_or_04_detached_fixture.pl" not in common
    assert "tests/integration/orchestrator/r_or_04_detached_fixture.pl" in harness_files("detached")
    assert all(len(v) == 64 for v in harness_files("detached").values())
    assert set(TOOL_ARMS) == {"tool", "session-tool", "detached"}


# -- 6. arm E: the torn writer and points 14 and 15 ---------------------------------------


_TEAR = """
import json, pathlib, sys
sys.path.insert(0, {here!r})
import r_or_04_torn_writer as torn_writer
root = pathlib.Path({root!r})
torn_writer.install(root)
handle = (root / "run" / "events.jsonl").open("ab")
for i in range(1, 50):
    line = json.dumps({{"seq": i, "pad": "x" * (10 + i)}}).encode() + b"\\n"
    handle.write(line)
    handle.flush()
print("all written", flush=True)
"""


def test_the_torn_writer_tears_the_drawn_write_syncs_marks_and_blocks(tmp_path: Path) -> None:
    run = tmp_path / "run"
    (run / "store").mkdir(parents=True)
    counts = {"events.jsonl": 20, "ledger.jsonl": 20, "store/journal.jsonl": 20}
    seed = next(s for s in range(1, 500) if torn_writer.draw(s, counts)[0] == 0)
    f, n, rng = torn_writer.draw(seed, counts)
    marker = tmp_path / "marker.json"
    spec = {"mode": "tear", "seed": seed, "counts": counts, "marker": str(marker)}
    (tmp_path / torn_writer.SPEC).write_text(json.dumps(spec))
    script = _TEAR.format(here=str(kill_cycles.HERE), root=str(tmp_path))
    proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 30
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists()
        time.sleep(0.2)
        assert proc.poll() is None, "the writer did not block"
    finally:
        proc.send_signal(signal.SIGKILL)
        out, _ = proc.communicate()
    assert b"all written" not in out
    torn = json.loads(marker.read_text())
    expected_length = len(json.dumps({"seq": n, "pad": "x" * (10 + n)}))
    assert torn["n"] == n and torn["L"] == expected_length
    assert torn["c"] == rng.randint(1, expected_length)
    data = (run / "events.jsonl").read_bytes()
    assert data.count(b"\n") == n - 1
    assert kill_cycles.torn_tail(data) == torn["c"]
    logged = torn_writer.writes(tmp_path)
    assert [w["write"] for w in logged] == list(range(1, n + 1))


def test_point_14_holds_when_the_torn_tail_is_dropped_and_the_resume_writes_whole_lines() -> None:
    whole = b'{"a":1}\n{"a":2}\n'
    at_kill = whole + b'{"a":'
    assert torn_kept(whole + b'{"a":3}\n', at_kill, c=5, length=7, dropped=[5])
    assert torn_kept(whole, at_kill, c=5, length=7, dropped=[5])


def test_point_14_fails_when_the_torn_bytes_stay_on_their_own_or_joined() -> None:
    whole = b'{"a":1}\n'
    at_kill = whole + b'{"a":'
    assert not torn_kept(whole + b'{"a":\n', at_kill, c=5, length=7, dropped=[])
    assert not torn_kept(whole + b'{"a":{"a":3}\n', at_kill, c=5, length=7, dropped=[])
    assert not torn_kept(whole + b'{"a":', at_kill, c=5, length=7, dropped=[])
    assert not torn_kept(b'{"a":9}\n', at_kill, c=5, length=7, dropped=[5])


def test_point_14_with_a_whole_record_torn_off_its_newline_needs_the_reader_s_drop() -> None:
    whole = b'{"a":1}\n'
    at_kill = whole + b'{"a":2}'
    assert torn_kept(whole + b'{"a":2}\n', at_kill, c=7, length=7, dropped=[7])
    assert not torn_kept(whole + b'{"a":2}\n', at_kill, c=7, length=7, dropped=[0])
    assert torn_kept(whole + b'{"a":3}\n', at_kill, c=7, length=7, dropped=[])


def test_point_15_refuses_a_line_that_is_not_a_record_of_its_file() -> None:
    assert parses("ledger.jsonl", b"") == (True, "")
    assert not parses("ledger.jsonl", b'{"a":\n')[0]
    assert not parses("store/journal.jsonl", b'{"rev":1}\n')[0]
    assert not parses("events.jsonl", b'{"seq":0}')[0]


# -- 8. refusals and stamps --------------------------------------------------------------


@needs_perl
def test_the_driver_refuses_an_existing_output_a_wrong_binary_and_another_src(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    impostor = tmp_path / "claude"
    impostor.write_text("#!/bin/sh\necho 2.1.301 '(Claude Code)'\n")
    impostor.chmod(0o755)
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", str(impostor))
    out = tmp_path / "exists"
    out.mkdir()
    stamp, refused = stamp_and_refusals("detached", "991-992", out, "0" * 40)
    assert "the Claude Code binary is not the pinned one" in refused
    assert "src/ is not src/ at the pinned commit" in refused
    assert f"the output directory {out} already exists" in refused
    assert stamp["experiment"] == "R-OR-04"
    assert stamp["R"] == 8 and stamp["b"] == 6
    assert stamp["leftover_halts"] == list(LEFTOVER_HALTS)
    assert stamp["pin"] == "0" * 40
    assert stamp["src_tree"] == kill_cycles._git("rev-parse", "HEAD:src")
    assert stamp["fixture_place"] == "own-temp"
    assert stamp["limits_s"] == {"anchor": 600.0, "recovery": 900.0}
    assert stamp["point7_positive_control"]["passed"]
    assert stamp["arm_letter"] == "F"


@needs_perl
def test_the_driver_refuses_to_run_without_a_binary_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
    stamp, refused = stamp_and_refusals("fake", "43-52", tmp_path / "new", "0" * 40)
    assert "PHYSGATE_CLAUDE_BIN is not set" in refused
    assert not any("pinned one" in r for r in refused)
    assert stamp["limits_s"] == {"anchor": 900.0, "recovery": 900.0}
    assert stamp["fixture_place"] is None


_PINNED = Path(os.environ.get("PHYSGATE_CLAUDE_BIN", "/nonexistent"))


@pytest.mark.integration
@pytest.mark.skipif(
    not _PINNED.is_file() or kill_cycles._sha256(_PINNED) != BINARY_SHA256,
    reason="needs the pinned 2.1.301 binary named by PHYSGATE_CLAUDE_BIN",
)
def test_arm_e_s_reference_counts_every_line_the_real_writers_append(tmp_path: Path) -> None:
    # The stand-in session's whole run through the command, in count mode: every line of
    # the three files that the orchestrator's process wrote is one logged write, and each
    # file receives at least one, so ``n = randint(1, W_f)`` can always be drawn.
    from kill_cycles import reference_run
    from scripted_endpoint import DUMMY_KEY, serving

    from physgate.orchestrator.install import prepare_install

    install = tmp_path / "install"
    prepare_install(install, kill_cycles.REPO_ROOT)
    with serving(session_script()) as (_, url):
        env = {**os.environ, "ANTHROPIC_API_KEY": DUMMY_KEY, "ANTHROPIC_BASE_URL": url}
        ref = reference_run(tmp_path, "torn", env, str(install))
    assert ref["exit"] == 0 and ref["step"] == "done"
    run_dir = tmp_path / "reference" / "run"
    logged = torn_writer.writes(tmp_path / "reference")
    for name in torn_writer.FILES:
        assert ref["W"][name] >= 1, name
        data = (run_dir / name).read_bytes()
        lengths = [len(row) for row in data.split(b"\n")[:-1]]
        # Lines start_run wrote in this process come first; the child's follow, one per write.
        assert lengths[len(lengths) - ref["W"][name] :] == ref["line_lengths"][name], name
    assert len(logged) == sum(ref["W"].values())


# -- review fixes, 4.12.2026 ---------------------------------------------------------------


def test_arm_f_s_clock_starts_at_the_process_whose_own_argv_is_the_fixture(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    fixture = home / "r-or-04-fixture-abc-43.pl"
    fixture.write_text("1;\n")
    other = tmp_path / "r-or-04-fixture-abc-43.pl"
    other.write_text("1;\n")
    linked = tmp_path / "linked-home"
    linked.symlink_to(home)
    named = {
        10: f"/bin/zsh -c source /tmp/snap && eval '/usr/bin/perl \"$HOME/{fixture.name}\"; true'",
        11: f"/usr/bin/perl {fixture}",
        12: "sleep 0.1",
        13: f"/usr/bin/perl {other}",
        14: f"/usr/bin/perl {linked / fixture.name}",
    }
    assert kill_cycles.fixture_processes(named, fixture) == [11, 14]
    assert kill_cycles.fixture_processes({10: named[10]}, fixture) == []


def test_point_12_reads_the_largest_stamp_not_the_last_line() -> None:
    beat = heartbeat(b"100.50\n100.10\nnot-a-stamp\n")
    assert beat["last"] == pytest.approx(100.50)
    assert not no_beat_after(beat, stop_epoch=100.30)


def test_the_pin_check_refuses_when_git_cannot_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kill_cycles, "_git", lambda *args, **kwargs: None)
    facts, refused = kill_cycles.pin_facts("a" * 40)
    assert facts["src_is_src_of_pin"] is False
    assert "src/ is not src/ at the pinned commit" in refused
    assert "the paths the run's commit changes against the pin could not be read" in refused
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", "/nonexistent/claude")
    stamp, refused = stamp_and_refusals("fake", "43-52", tmp_path / "new", "a" * 40)
    assert stamp["dirty"] is True
    assert "the tree is not clean" in refused


# -- R-OR-04: the stand-in port, the importers, the heartbeat's place -----------------------


def test_the_names_the_suite_s_other_tests_import_keep_their_meaning() -> None:
    for name in (
        "SUBTASKS",
        "Anchor",
        "build",
        "child",
        "printed_step",
        "session_of",
        "session_script",
        "left_running",
        "node",
    ):
        assert hasattr(kill_cycles, name), name
    assert list(inspect.signature(kill_cycles.child).parameters) == [
        "root",
        "arm",
        "mode",
        "install",
    ]
    built = inspect.signature(kill_cycles.build).parameters
    assert list(built)[:2] == ["root", "url"]
    assert built["infra_retry_delays_s"].default == ()
    assert inspect.signature(kill_cycles.left_running).parameters["mode"].default == procs.GETSID
    assert len(kill_cycles.SUBTASKS) == 2


def test_the_stand_in_port_answers_the_command_s_three_questions_through_a_real_dispatcher(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[dict[str, Any]] = []

    class Real:
        def __init__(self, **kwargs: Any) -> None:  # noqa: ANN401
            built.append(kwargs)

        def os_layer(self) -> str:
            return "layer"

        def held_tool_environment(self) -> None:
            return None

        def regeneration_withheld(self) -> tuple[str, ...]:
            return ("/withheld",)

    monkeypatch.setattr(kill_cycles, "REAL_DISPATCHER", Real)
    run = cast(Any, object())
    port = kill_cycles._fake_dispatcher(run=run, config="cfg", binary="/b", review_root="/r")
    assert built == [{"run": run, "config": "cfg", "binary": "/b", "review_root": "/r"}]
    assert cast(object, port.os_layer()) == "layer"
    assert port.held_tool_environment() is None
    assert port.regeneration_withheld() == ("/withheld",)
    # The real dispatcher has all three, as the command calls them.
    for method in ("os_layer", "held_tool_environment", "regeneration_withheld"):
        assert callable(getattr(ClaudeDispatcher, method))


def test_the_heartbeat_is_found_beneath_the_sessions_own_temporary_parent(tmp_path: Path) -> None:
    name = "r-or-04-heartbeat-x-tool-seed-43.log"
    nested = tmp_path / "a1b2c3d" / "claude-501"
    nested.mkdir(parents=True)
    (nested / name).write_text("1.0\n")
    assert kill_cycles.find_heartbeat(name, [], root=str(tmp_path)) == str(nested / name)
    (tmp_path / "a1b2c3d" / name).write_text("1.0\n")
    assert kill_cycles.find_heartbeat(name, [], root=str(tmp_path)) == str(
        tmp_path / "a1b2c3d" / name
    )
    assert kill_cycles.find_heartbeat("absent.log", [], root=str(tmp_path)) is None
    assert session_temps_root().endswith(f"pgs-{os.getuid()}")


# -- R-OR-04: the tool anchor makes its step when the request arrives ------------------------


def test_the_tool_anchor_makes_its_step_when_the_anchored_request_arrives() -> None:
    anchor = kill_cycles.ToolAnchor()
    made: list[str] = []

    def make() -> dict[str, Any]:
        made.append("now")
        return {"tool": "Bash", "input": {"command": "x"}}

    anchor.arm("sub-a", 6, make)
    assert anchor("main", "/w/sub-a", 4) is None and made == []
    assert anchor("side", "/w/sub-a", 5) is None
    assert anchor("main", "/w/sub-a", 5) == {"tool": "Bash", "input": {"command": "x"}}
    assert made == ["now"] and anchor.fired.is_set() and anchor.error is None
    assert anchor("main", "/w/sub-a", 5) is None  # once only


def test_a_placement_that_fails_is_kept_and_the_script_s_own_step_is_served() -> None:
    anchor = kill_cycles.ToolAnchor()

    def fail() -> dict[str, Any]:
        raise LookupError("no live session")

    anchor.arm("sub-a", 6, fail)
    assert anchor("main", "/w/sub-a", 5) is None
    assert anchor.fired.is_set()
    assert anchor.error is not None and "no live session" in anchor.error


# -- R-OR-04: 16-F, the poller and its classes ----------------------------------------------


@darwin
def test_the_kernel_record_gives_a_start_time_and_reads_a_zombie_as_gone() -> None:
    child = subprocess.Popen(["sleep", "30"])
    try:
        first = procs.kernel_start(child.pid)
        assert first is not None
        assert abs(first[0] + first[1] / 1e6 - time.time()) < 10
        assert procs.kernel_start(child.pid) == first
        started = time.monotonic()
        for _ in range(500):
            procs.kernel_start(child.pid)
        # Fast enough for a poll every few milliseconds, which ``ps`` of the machine is not.
        assert (time.monotonic() - started) / 500 < 0.002
        child.kill()
        deadline = time.monotonic() + 5
        while procs.kernel_start(child.pid) is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        # Not yet waited for: a zombie, which is gone.
        assert procs.kernel_start(child.pid) is None
    finally:
        child.kill()
        child.wait()
    assert procs.kernel_start(child.pid) is None


@darwin
def test_the_poller_orders_two_ends_and_shows_its_interval() -> None:
    first = subprocess.Popen(["sleep", "30"])
    second = subprocess.Popen(["sleep", "30"])
    try:
        poller = kill_cycles.GonePoller(
            {
                "fixture": (first.pid, procs.kernel_start(first.pid)),
                "session": (second.pid, procs.kernel_start(second.pid)),
            }
        )
        poller.start()
        time.sleep(0.2)
        first.kill()
        time.sleep(0.2)
        second.kill()
        deadline = time.monotonic() + 5
        while len(poller.gone) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        record = poller.stop()
    finally:
        for child in (first, second):
            child.kill()
            child.wait()
    gone = record["first_seen_gone"]
    assert 0 < gone["fixture"]["poll"] < gone["session"]["poll"]
    assert record["interval_s"] <= 0.01
    assert isinstance(record["interval_kept"], bool)
    assert record["polls"] >= gone["session"]["poll"]
    assert 0 < record["largest_gap_s"] < 0.1
    assert (
        kill_cycles.class_16f(gone["fixture"]["poll"], gone["session"]["poll"], fixture_alive=False)
        == kill_cycles.GONE_BEFORE
    )


def test_a_pid_with_another_start_or_none_read_is_gone_at_the_first_poll() -> None:
    poller = kill_cycles.GonePoller({"fixture": (os.getpid(), (1, 2)), "session": (None, None)})
    poller.start()
    record = poller.stop()
    assert record["first_seen_gone"]["fixture"]["poll"] == 0
    assert record["first_seen_gone"]["session"]["poll"] == 0


@pytest.mark.parametrize(
    ("fixture", "session", "alive", "expected"),
    [
        (3, 7, False, "fixture gone before the session"),
        (7, 7, False, "fixture gone with or after the session"),
        (9, 7, False, "fixture gone with or after the session"),
        (0, 7, False, "order unseen"),
        (3, 0, False, "order unseen"),
        (3, None, False, "order unseen"),
        (None, 7, False, "order unseen"),
        (None, None, True, "not stopped"),
        (3, 7, True, "not stopped"),
    ],
)
def test_16f_classes(fixture: int | None, session: int | None, alive: bool, expected: str) -> None:
    assert kill_cycles.class_16f(fixture, session, fixture_alive=alive) == expected


def _cycle_f(seed: int, point16: bool, cls: str, kept: bool = True) -> dict[str, Any]:
    return {
        "seed": seed,
        "point_16": {"16 the SIGKILL fallback ran": point16},
        "16F": {"class": cls, "poller": {"interval_kept": kept}},
    }


def test_c1_16_is_counted_apart_from_c1() -> None:
    results = [
        _cycle_f(43, True, kill_cycles.GONE_WITH_OR_AFTER),
        _cycle_f(44, False, kill_cycles.GONE_BEFORE),
        _cycle_f(45, False, kill_cycles.ORDER_UNSEEN, kept=False),
    ]
    assert kill_cycles.sixteen_summary(results) == {
        "c1_16": 1,
        "16F_classes": {
            kill_cycles.GONE_WITH_OR_AFTER: 1,
            kill_cycles.GONE_BEFORE: 1,
            kill_cycles.ORDER_UNSEEN: 1,
        },
        "16F_interval_kept": 2,
    }


def test_point_16_is_not_a_check_of_c1_nor_a_harness_miss() -> None:
    source = inspect.getsource(kill_cycles.cycle_real)
    assert 'checks["16' not in source
    assert '"harness_miss": not landed,' in source


def test_the_survivor_reaper_s_lines_are_read_from_the_session_s_stream(tmp_path: Path) -> None:
    sdir = tmp_path / "sess"
    sdir.mkdir()
    (sdir / "stdout.jsonl").write_bytes(
        b'{"type":"user","text":"physgate-reaper: stopped 2"}\n{"type":"assistant"}\n'
    )
    (sdir / "stdout-repair-1.jsonl").write_bytes(b'{"text":"physgate-reaper: done"}\n')
    found = kill_cycles.reaper_lines(sdir)
    assert len(found) == 2 and all("physgate-reaper:" in line for line in found)
    assert kill_cycles.reaper_lines(tmp_path / "none") == []


# -- R-OR-04: halts (R7, C4), refusals, the reference's stop (§2, R8) ----------------------


def _line[M: BaseModel](model: type[M], **fields: object) -> M:
    """An event line of ``model``, with what every line carries."""
    env = {"ts": "2026-12-08T00:00:00.000000Z", "run_id": "run-1", "gate_mode": "on"}
    return model.model_validate({**env, **fields})


def test_a_halt_is_recorded_with_its_reason_cause_findings_and_by_design_on_a_leftover() -> None:
    from physgate.orchestrator.events import (
        Event,
        FindingsRecorded,
        Halted,
        Incident,
        SessionFinding,
    )

    events: list[Event] = [
        _line(
            FindingsRecorded,
            seq=1,
            subtask_id=None,
            findings=(
                SessionFinding(cause="run_records_changed", detail="ledger grew"),
                SessionFinding(cause="reaper_unverified", detail="no done line"),
            ),
            halt="reaper_unverified",
        ),
        _line(Incident, seq=2, subtask_id=None, cause="run_records_changed", detail="ledger"),
        _line(Incident, seq=3, subtask_id=None, cause="reaper_unverified", detail="no line"),
        _line(Halted, seq=4, reason="incident", detail="reaper_unverified"),
        _line(Incident, seq=5, subtask_id="s", cause="no_progress", detail="stuck"),
        _line(Halted, seq=6, reason="incident", detail="no_progress in s"),
        _line(Halted, seq=7, reason="infrastructure_exhausted", detail="schedule spent"),
    ]
    halts = kill_cycles.recovery_halts(events)
    assert [(h["reason"], h["cause"], h["by_design"]) for h in halts] == [
        ("incident", "reaper_unverified", True),
        ("incident", "no_progress", False),
        ("infrastructure_exhausted", None, False),
    ]
    assert [f["cause"] for f in halts[0]["findings"]] == [
        "run_records_changed",
        "reaper_unverified",
    ]
    assert [i["cause"] for i in halts[1]["incidents"]] == ["no_progress"]
    results = [
        {"seed": 43, "halted": True, "halts": halts[:1]},
        {"seed": 44, "halted": True, "halts": halts[1:2]},
        {"seed": 45, "halted": False, "halts": []},
        {"seed": 46, "halted": True, "halts": halts[2:]},
    ]
    summary = kill_cycles.halted_summary(results)
    assert summary["count"] == 3
    assert summary["by_reason"] == {"incident": 2, "infrastructure_exhausted": 1}
    assert summary["by_incident_cause"] == {"reaper_unverified": 1, "no_progress": 1}
    assert summary["by_design"] == 1
    assert set(summary["seeds"]) == {"43", "44", "46"}


def test_the_repair_budget_is_read_from_the_run_s_opening_line() -> None:
    from physgate.orchestrator.events import Halted, RunStarted

    started = _line(RunStarted, seq=0, config_sha256="0" * 64, repair_budget=5)
    assert kill_cycles.repair_budget([started]) == 5
    assert kill_cycles.repair_budget([]) is None
    halted = _line(Halted, seq=0, reason="disk_full", detail="full")
    assert kill_cycles.repair_budget([halted]) is None


def test_a_recovery_with_no_halt_and_no_done_keeps_what_it_printed(tmp_path: Path) -> None:
    out = tmp_path / "resume.out"
    out.write_text('noise\n{\n  "error": "the run may not continue"\n}\n')
    refusal = kill_cycles.printed_refusal(out)
    assert refusal["last_printed"] is not None and "may not continue" in refusal["last_printed"]
    assert "noise" in refusal["output_tail"]
    out.write_text('{\n  "step": "halted"\n}\n{\n  "step": "done"\n}\n')
    assert kill_cycles.printed_step(out) == "done"
    assert kill_cycles.printed_refusal(tmp_path / "none")["last_printed"] is None


def _reference(**update: Any) -> dict[str, Any]:  # noqa: ANN401
    ref: dict[str, Any] = {
        "exit": 0,
        "step": "done",
        "os_layer": [{"state": "present", "mechanism": "seatbelt", "claude_version": "2.1.301"}],
        "W": {name: 3 for name in torn_writer.FILES},
    }
    return {**ref, **update}


def test_the_os_layer_stop_applies_to_the_real_binary_arms_only() -> None:
    absent = [{"state": "absent", "reason": "no sandbox-exec"}]
    for arm in kill_cycles.REAL:
        assert kill_cycles.reference_stop(arm, _reference()) is None
        why = kill_cycles.reference_stop(arm, _reference(os_layer=absent))
        assert why is not None and "OS layer present" in why
        assert kill_cycles.reference_stop(arm, _reference(os_layer=[])) is not None
    for arm in kill_cycles.STAND_IN:
        assert kill_cycles.reference_stop(arm, _reference(os_layer=absent)) is None
        assert kill_cycles.reference_stop(arm, _reference(os_layer=[])) is None
    assert set(kill_cycles.REAL) == {"real", "tool", "session-request", "session-tool", "detached"}


def test_every_arm_stops_on_a_reference_not_done() -> None:
    for arm in kill_cycles.ARMS:
        assert kill_cycles.reference_stop(arm, _reference(step="halted")) is not None
        assert kill_cycles.reference_stop(arm, _reference(exit=None)) is not None
    empty = _reference(W={**{name: 3 for name in torn_writer.FILES}, "ledger.jsonl": 0})
    assert kill_cycles.reference_stop("torn", empty) is not None


def test_the_driver_s_limits_are_r8_s() -> None:
    assert kill_cycles.REACH_S == 600.0
    assert kill_cycles.ANCHOR_S == 900.0
    assert kill_cycles.RECOVERY_S == 900.0
    assert kill_cycles.POLL_S <= 0.01


# -- R-OR-04: the run script's seeds and pin --------------------------------------------------


def test_the_run_script_fixes_the_criteria_s_seeds_and_passes_the_pin() -> None:
    script = (kill_cycles.REPO_ROOT / "experiments" / "R-OR-04" / "run_arm.sh").read_text()
    assert 'shakedown) seeds="991-992"' in script
    assert 'registered) seeds="43-52"' in script
    assert '--pin "$pin"' in script
    assert "R-OR-03" not in script.replace("R-OR-03's", "")
    assert os.access(kill_cycles.REPO_ROOT / "experiments" / "R-OR-04" / "run_arm.sh", os.X_OK)


def test_threading_is_not_left_running_by_a_stopped_poller() -> None:
    before = threading.active_count()
    poller = kill_cycles.GonePoller({"fixture": (os.getpid(), procs.kernel_start(os.getpid()))})
    poller.start()
    poller.stop()
    assert threading.active_count() == before


# -- R-OR-04: what arm E's drop record reads, and a log no reader takes --------------------


def test_every_reader_arm_e_records_a_drop_of_names_its_file_and_its_torn_tail() -> None:
    from physgate.orchestrator.events import EventLog
    from physgate.state.store import Store
    from physgate.state.task_ledger import TaskLedger

    # ``record_drops`` reads these names; a missing one would read as no drop at all.
    assert isinstance(inspect.getattr_static(TaskLedger, "torn_tail_bytes"), property)
    assert isinstance(inspect.getattr_static(Store, "torn_tail_bytes"), property)
    assert "self.journal_path" in inspect.getsource(Store.__init__)
    assert "self.torn_tail_bytes" in inspect.getsource(EventLog.__init__)
    assert "self.path" in inspect.getsource(TaskLedger.__init__)
    assert "self.path" in inspect.getsource(EventLog.__init__)


def test_a_log_no_reader_takes_fails_its_points_and_is_recorded(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    log.write_bytes(b'{"seq": 0, "kind": "nonsense"}\n')
    events, why = kill_cycles.events_or_why(log)
    assert events == [] and why is not None
    store = tmp_path / "store"
    store.mkdir()
    (store / "journal.jsonl").write_bytes(b'{"rev": "x"}\n')
    records, why = kill_cycles.journal_or_why(store)
    assert records == [] and why is not None


# -- review, 8.12.2026: the pin tied to the criteria, the readings' timing, R1 ---------------

_FROZEN = """# R-OR-04

## 2. What is under test

- **Orchestrator code:** `src/physgate/` exactly as at commit
  `{pin}`, a commit on `master` named when this file is
  frozen.
- **Distance to the delivered code.** The *delivered commit* is `{other}`.

## 3. The arms
"""


def test_the_pin_is_read_from_the_criteria_s_section_2() -> None:
    pin, other = "a" * 40, "b" * 40
    assert kill_cycles.criteria_pin(_FROZEN.format(pin=pin, other=other)) == (pin, None)
    draft = kill_cycles.CRITERIA.read_text()
    named, why = kill_cycles.criteria_pin(draft)
    if "FILL AT FREEZE: master commit" in draft:
        assert named is None and why is not None and "not frozen" in why
    short, why = kill_cycles.criteria_pin(_FROZEN.format(pin="a02b5ea", other=other))
    assert short is None and why is not None and "not a full commit hash" in why
    assert kill_cycles.criteria_pin("# nothing\n")[1] == (
        "CRITERIA.md section 2 names no pinned commit"
    )


@needs_perl
def test_the_driver_refuses_a_pin_other_than_the_criteria_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    criteria = tmp_path / "CRITERIA.md"
    criteria.write_text(_FROZEN.format(pin="a" * 40, other="b" * 40))
    monkeypatch.setattr(kill_cycles, "CRITERIA", criteria)
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", "/nonexistent/claude")
    stamp, refused = stamp_and_refusals("fake", "43-52", tmp_path / "new", "c" * 40)
    assert stamp["criteria_pin"] == "a" * 40
    assert f"--pin {'c' * 40} is not the pin CRITERIA.md section 2 names, {'a' * 40}" in refused
    criteria.write_text(
        "## 2. What\n\n- **Orchestrator code:** exactly as at commit\n"
        "  `[FILL AT FREEZE: master commit]`\n"
    )
    _, refused = stamp_and_refusals("fake", "43-52", tmp_path / "new", "c" * 40)
    assert any("not frozen" in r for r in refused)


def test_the_pin_must_be_an_ancestor_of_the_run_s_commit(tmp_path: Path) -> None:
    repo, pin = _repo(tmp_path)
    _git(repo, "checkout", "-q", "-b", "aside")
    (repo / "tests" / "aside.py").write_text("# aside\n")
    _record(repo, "aside")
    aside = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "master")
    (repo / "tests" / "t.py").write_text("# on master\n")
    _record(repo, "on master")
    _, refused = kill_cycles.pin_facts(aside, repo)
    assert "the pinned commit is not an ancestor of the run's commit" in refused
    _, refused = kill_cycles.pin_facts(pin, repo)
    assert refused == []


def test_points_7_10_and_11_are_read_at_the_recovery_s_exit_and_13_three_seconds_on() -> None:
    source = inspect.getsource(kill_cycles.cycle_real)
    exit_reads = source.index("still_there = [p for p in at_kill")
    judged = source.index("verdict = judge(")
    carriers = source.index("carriers = carrying(marker)")
    quiet = source.index("time.sleep(QUIET_S)")
    later = source.index('"three_seconds_later"') if '"three_seconds_later"' in source else -1
    assert exit_reads < quiet and judged < quiet and carriers < quiet
    assert source.index("data = beat.read()") > quiet
    assert later > quiet
    # Arm D's line count at the kill comes from the same read as the files' snapshot.
    assert 'killed_at = snapshot["events.jsonl"].count(b"\\n")' in source


def test_the_marked_wait_is_bounded_by_the_anchor_s_limit() -> None:
    source = inspect.getsource(kill_cycles.cycle_real)
    assert "until = min(time.monotonic() + SEEN_S, deadline)" in source


@needs_perl
def test_every_recorded_session_still_alive_is_stopped_with_its_tree(tmp_path: Path) -> None:
    from physgate.orchestrator.processes import started_at

    leader = subprocess.Popen(
        [str(PERL), "-e", "my $p = fork(); if ($p == 0) { exec 'sleep', '60' } sleep 60;"],
        start_new_session=True,
    )
    stranger = subprocess.Popen(["sleep", "60"])
    try:
        time.sleep(0.3)
        run_dir = tmp_path / "run"
        for sid, pid, start in (
            ("alive", leader.pid, started_at(leader.pid)),
            ("other", stranger.pid, "Mon Jan  1 00:00:00 2001"),
        ):
            (run_dir / "sessions" / sid).mkdir(parents=True)
            record = {"pid": pid, "started": start, "session_id": sid}
            (run_dir / "sessions" / sid / "process.json").write_text(json.dumps(record))
        found = kill_cycles.stop_recorded_sessions(run_dir)
        leader.wait(timeout=5)
        assert len(found) == 1 and found[0]["session_id"] == "alive"
        assert leader.pid in found[0]["killed"] and len(found[0]["killed"]) == 2
        assert found[0]["still_alive"] == []
        # A record whose start is not the live process's is never signalled.
        assert stranger.poll() is None
    finally:
        for child in (leader, stranger):
            child.kill()
            child.wait()


def test_a_timed_out_recovery_stops_what_it_started() -> None:
    source = inspect.getsource(kill_cycles.recover)
    assert "resume.wait()" in source and "stop_recorded_sessions" in source
    real = inspect.getsource(kill_cycles.cycle_real)
    assert real.count("stop_recorded_sessions(") == 2


def test_the_stand_in_s_session_ids_follow_from_the_cycle_not_from_chance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(kill_cycles, "commit_attempt", lambda *args, **kwargs: "c" * 40)
    monkeypatch.setattr("time.sleep", lambda s: None)
    run = SimpleNamespace(open_subtask=lambda subtask: tmp_path / subtask, repo=tmp_path)
    request = SimpleNamespace(subtask_id="sub-a", attempt=1, module_dir="modules/sub-a")

    def ids(label: str) -> list[str]:
        session = kill_cycles.SlowFakeSession(cast(Any, run), label)
        return [session(cast(Any, request)).session_id for _ in range(2)]

    first, again, other = ids("seed-43:run"), ids("seed-43:run"), ids("seed-43:resume")
    assert first == again and first[0] != first[1]
    assert not set(first) & set(other)
    assert "uuid" not in inspect.getsource(kill_cycles)
