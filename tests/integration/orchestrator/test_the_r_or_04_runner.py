"""R-OR-03's runner changes (experiments/R-OR-03/CRITERIA.md §8c), each held to what it must do.

None of these starts a run or the binary: the cycles themselves are the experiment, run by
its owner. What is checked here is every piece a cycle's verdict rests on, so that a
cycle's number is the orchestrator's, not the harness's.
"""

from __future__ import annotations

import contextlib
import json
import os
import random
import signal
import subprocess
import sys
import time
from pathlib import Path

import kill_cycles
import pytest
import r_or_04_procs as procs
import r_or_04_torn_writer as torn_writer
from kill_cycles import (
    BINARY_SHA256,
    D_INFRA_RETRY_S,
    DRAW_BASE,
    LANDED,
    SRC_COMMIT,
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

PERL = Path("/usr/bin/perl")
needs_perl = pytest.mark.skipif(not PERL.exists(), reason="no /usr/bin/perl")
darwin = pytest.mark.skipif(sys.platform != "darwin", reason="macOS facts")


# -- 1. pins -----------------------------------------------------------------------------


def test_the_pins_are_the_criteria_s() -> None:
    assert SRC_COMMIT == "1c5e988"
    assert BINARY_SHA256 == "1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99"


def test_src_at_this_commit_is_src_at_the_pinned_commit() -> None:
    repo = kill_cycles.REPO_ROOT
    pinned = subprocess.run(
        ["git", "rev-parse", f"{SRC_COMMIT}:src"], cwd=repo, capture_output=True, text=True
    )
    if pinned.returncode != 0:
        pytest.skip("the pinned commit is not in this checkout's history")
    here = subprocess.run(
        ["git", "rev-parse", "HEAD:src"], cwd=repo, capture_output=True, text=True, check=True
    )
    assert here.stdout == pinned.stdout


# -- 3. the Bash step's position ---------------------------------------------------------


def test_r_and_b_are_read_from_the_script() -> None:
    # Three always-loaded knowledge reads at 1c5e988, the spec, the Bash step, the proposal,
    # the closing text (§5).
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
    name = "r-or-03-heartbeat-test.log"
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


@darwin
@needs_perl
def test_the_fixture_detaches_ignores_term_and_stamps_until_killed(tmp_path: Path) -> None:
    fixture = tmp_path / "fixture.pl"
    fixture.write_bytes((kill_cycles.HERE / "r_or_04_detached_fixture.pl").read_bytes())
    shell = subprocess.Popen(["/bin/sh", "-c", f"{PERL} {fixture}; true"], start_new_session=True)
    side = tmp_path / "side.jsonl"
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
    monkeypatch.setattr(kill_cycles, "SRC_COMMIT", "0000000")
    out = tmp_path / "exists"
    out.mkdir()
    stamp, refused = stamp_and_refusals("detached", "903-904", out)
    assert "the Claude Code binary is not the pinned one" in refused
    assert "src/ is not src/ at 0000000" in refused
    assert f"the output directory {out} already exists" in refused
    assert stamp["R"] == 8 and stamp["b"] == 6
    assert stamp["point7_positive_control"]["passed"]
    assert stamp["arm_letter"] == "F"


@needs_perl
def test_the_driver_refuses_to_run_without_a_binary_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PHYSGATE_CLAUDE_BIN", raising=False)
    _, refused = stamp_and_refusals("fake", "31-40", tmp_path / "new")
    assert "PHYSGATE_CLAUDE_BIN is not set" in refused
    assert not any("pinned one" in r for r in refused)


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


def test_arm_f_s_clock_starts_at_the_process_whose_own_argv_is_the_fixture() -> None:
    fixture = "/private/tmp/r-or-03-abc-seed-31/r-or-03-fixture-abc-31.pl"
    named = {
        10: f"/bin/zsh -c source /tmp/snap && eval '/usr/bin/perl {fixture}; true'",
        11: f"/usr/bin/perl {fixture}",
        12: "sleep 0.1",
    }
    assert kill_cycles.fixture_processes(named, fixture) == [11]
    assert kill_cycles.fixture_processes({10: named[10]}, fixture) == []


def test_point_12_reads_the_largest_stamp_not_the_last_line() -> None:
    beat = heartbeat(b"100.50\n100.10\nnot-a-stamp\n")
    assert beat["last"] == pytest.approx(100.50)
    assert not no_beat_after(beat, stop_epoch=100.30)


def test_the_src_check_refuses_when_a_tree_hash_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kill_cycles, "_git", lambda *args: "")
    assert not kill_cycles.src_matches(SRC_COMMIT)
    monkeypatch.setenv("PHYSGATE_CLAUDE_BIN", "/nonexistent/claude")
    stamp, refused = stamp_and_refusals("fake", "31-40", tmp_path / "new")
    assert stamp["src_is_src_of"] is None
    assert f"src/ is not src/ at {SRC_COMMIT}" in refused
