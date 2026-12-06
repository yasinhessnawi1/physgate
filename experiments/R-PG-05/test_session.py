"""Tests of session.py and guard.py (CRITERIA.md §2.3, §2.5, §3.4), on invented fixtures.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_session.py``.

No model is called and the pinned binary is never run: every turn here runs a small fake binary
the test writes, which prints a canned stream. The fake is admitted by setting the pinned digest
to the fake's own for that test alone; the admission of the real pin is tested on its digest.
"""

from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pins  # noqa: E402
import session  # noqa: E402
import tally5  # noqa: E402

DUMMY = "sk-ant-oat01-test-dummy-not-a-credential"


# ---------------------------------------------------------------- the guard


def test_the_guard_is_r_pg_02s_byte_for_byte() -> None:
    r02 = pins.REPO / "experiments/R-PG-02/fresh-authoring/records/A/config/guard.py"
    assert pins.GUARD_SHA256 == "5f3616f8cdb16577c8b9b4d498538db39bd4b48bab3ec45f2b4fea283e2067cf"
    assert pins.sha256_file(session.GUARD) == pins.GUARD_SHA256
    assert session.GUARD.read_bytes() == r02.read_bytes()
    assert session.guard_file() == session.GUARD


def guard(scratch: Path, event: dict[str, Any], home: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(session.GUARD), str(scratch)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
        check=False,
    )


def test_the_guard_allows_files_inside_and_refuses_every_way_out(tmp_path: Path) -> None:
    scratch, outside, home = tmp_path / "s", tmp_path / "o", tmp_path / "h"
    for d in (scratch, outside, home):
        d.mkdir()
    (outside / "f.txt").write_text("x")
    (scratch / "link.txt").symlink_to(outside / "f.txt")
    (scratch / "in.txt").write_text("y")

    def call(tool: str, path: str | None) -> int:
        given = {} if path is None else {"file_path": path}
        event = {"tool_name": tool, "tool_input": given, "cwd": str(scratch)}
        return guard(scratch, event, home).returncode

    assert call("Read", str(scratch / "in.txt")) == 0
    assert call("Write", "in.txt") == 0
    assert call("Edit", str(scratch / "in.txt")) == 0
    assert call("Read", str(outside / "f.txt")) == 2
    assert call("Read", "../o/f.txt") == 2
    assert call("Read", "link.txt") == 2
    assert call("Read", "~/f.txt") == 2
    assert call("Write", str(outside / "new.txt")) == 2
    assert call("Bash", None) == 2
    assert call("WebFetch", None) == 2
    assert call("Read", None) == 2
    denied = guard(scratch, {"tool_name": "Bash", "tool_input": {}}, home)
    said = json.loads(denied.stdout.splitlines()[0])
    assert said["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_guard_fails_closed_on_input_it_cannot_read(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-I", str(session.GUARD), str(tmp_path)],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert "could not decide" in done.stderr


# ---------------------------------------------------------------- settings and the sandbox


def test_the_settings_are_the_template_with_this_hosts_paths(tmp_path: Path) -> None:
    config, scratch = tmp_path / "a dir" / "config", tmp_path / "a dir" / "scratch"
    body = session.settings("/usr/bin/python3", config, scratch)
    hook = body["hooks"]["PreToolUse"][0]
    assert body["disableAllHooks"] is False
    assert hook["matcher"] == "*"
    command = hook["hooks"][0]["command"]
    import shlex

    assert shlex.split(command) == [
        "/usr/bin/python3",
        "-I",
        str(config / "guard.py"),
        str(scratch),
    ]
    template = json.loads(session.TEMPLATE.read_bytes())
    assert template["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == session.TEMPLATE_COMMAND


def test_a_template_with_anything_more_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "t.json"
    body = json.loads(session.TEMPLATE.read_bytes())
    body["permissions"] = {"allow": ["Bash"]}
    other.write_text(json.dumps(body))
    monkeypatch.setattr(session, "TEMPLATE", other)
    with pytest.raises(pins.RefusedError):
        session.settings("python", tmp_path, tmp_path)


def test_prepare_makes_the_sandbox(tmp_path: Path) -> None:
    root = tmp_path / "W-rb-1"
    scratch, config = session.prepare(root, {"brief.md": b"B\n", "clean/a01.json": b"{}"})
    assert (scratch / "brief.md").read_bytes() == b"B\n"
    assert (scratch / "clean" / "a01.json").exists()
    assert pins.sha256_file(config / "guard.py") == pins.GUARD_SHA256
    assert json.loads((config / "mcp.json").read_text()) == {"mcpServers": {}}
    command = json.loads((config / "settings.json").read_text())["hooks"]["PreToolUse"][0]
    assert str(scratch) in command["hooks"][0]["command"]
    assert sys.executable in command["hooks"][0]["command"]
    inputs = json.loads((root / "inputs.json").read_text())
    assert inputs["brief.md"] == pins.sha256_bytes(b"B\n")
    assert (config / "home").is_dir() and (config / "claude").is_dir()
    assert (root / "turns").is_dir()


def test_prepare_refuses_an_old_directory_a_name_outside_and_a_memory_file(tmp_path: Path) -> None:
    (tmp_path / "old").mkdir()
    with pytest.raises(pins.RefusedError):
        session.prepare(tmp_path / "old", {})
    with pytest.raises(pins.RefusedError):
        session.prepare(tmp_path / "new", {"../x": b""})
    with pytest.raises(pins.RefusedError):
        session.prepare(tmp_path / "new2", {"/etc/x": b""})
    (tmp_path / "up").mkdir()
    (tmp_path / "up" / "CLAUDE.md").write_text("m")
    with pytest.raises(pins.RefusedError):
        session.prepare(tmp_path / "up" / "s", {})


def test_a_session_never_lives_in_the_checkout_or_on_a_telltale_path(tmp_path: Path) -> None:
    with pytest.raises(pins.RefusedError, match="outside the checkout"):
        session.prepare(pins.REPO / "experiments" / "R-PG-05" / "never-made", {})
    assert not (pins.REPO / "experiments" / "R-PG-05" / "never-made").exists()
    for name in ("answers", "planted", "a07", "corpus-x"):
        with pytest.raises(pins.RefusedError, match="telltale"):
            session.prepare(tmp_path / name / "W", {})
    session.prepare(tmp_path / "rb-attempt-1" / "W", {})


# ---------------------------------------------------------------- the binary


def test_the_pinned_build_is_the_criterias_macos_build() -> None:
    assert pins.BINARY_SHA256 == "1f04c69e1c24e4d0a716a863af0aad8fc64d49a499334c29701f073700276b99"
    assert pins.BINARY_VERSION == "2.1.301"


def test_the_pinned_build_is_admitted_for_real_sessions_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "claude"
    fake.write_bytes(b"a stand-in for the pinned build\n")
    monkeypatch.setenv("RP3_SCRIPTED_ENDPOINT", "1")
    with pytest.raises(pins.RefusedError):
        session.admit_binary(fake)
    with pytest.raises(pins.RefusedError):
        session.admit_binary(tmp_path / "missing")
    monkeypatch.delenv("RP3_SCRIPTED_ENDPOINT")
    # The admission is the digest alone: a file whose sha256 is the pin is admitted, with no
    # scripted endpoint in the environment.
    monkeypatch.setattr(pins, "BINARY_SHA256", pins.sha256_file(fake))
    assert session.admit_binary(fake) == fake


def test_r_pg_03s_linux_build_is_not_admitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    linux = "1e119036a802d359ba5f9886428e031586e8796f7a858d5a8ee179ac7b8604f0"
    fake = tmp_path / "claude"
    fake.write_bytes(b"x")
    monkeypatch.setattr(pins, "sha256_file", lambda _: linux)
    with pytest.raises(pins.RefusedError):
        session.admit_binary(fake)


def test_the_command_line_holds_the_bounds_the_model_and_the_sandbox(tmp_path: Path) -> None:
    line = session.argv(Path("/b/claude"), tmp_path, "Read brief.md", "abc")
    at = {w: i for i, w in enumerate(line)}
    assert line[at["--model"] + 1] == "claude-opus-5-5"
    assert line[at["--max-turns"] + 1] == "150"
    assert line[at["--tools"] + 1] == "Read,Write,Edit"
    assert line[at["--setting-sources"] + 1] == ""
    assert "--strict-mcp-config" in line
    assert line[at["--mcp-config"] + 1] == str(tmp_path / "mcp.json")
    assert line[at["--resume"] + 1] == "abc"
    assert pins.TURN_TIMEOUT_S == 6 * 3600


def test_the_environment_carries_the_endpoint_only_when_given(tmp_path: Path) -> None:
    real = session.env(tmp_path, DUMMY)
    assert "ANTHROPIC_BASE_URL" not in real
    assert real[pins.TOKEN_VARIABLE] == DUMMY
    assert real["HOME"] == str(tmp_path / "home")
    scripted = session.env(tmp_path, DUMMY, "http://127.0.0.1:9")
    assert scripted["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:9"
    assert scripted["CLAUDE_CODE_MAX_RETRIES"] == "0"


# ---------------------------------------------------------------- how a stream ended


def line(**event: Any) -> str:  # noqa: ANN401 - a stream event
    return json.dumps(event)


INIT = line(type="system", subtype="init", session_id="s-1", model="claude-opus-5-5")
DONE = line(
    type="result",
    subtype="success",
    is_error=False,
    session_id="s-1",
    num_turns=3,
    usage={"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100},
)
RESETS_AT = 1_765_300_000


def refusal(**more: Any) -> str:  # noqa: ANN401
    info = {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": RESETS_AT, **more}
    return line(type="rate_limit_event", rate_limit_info=info)


def api_error(text: str, status: int | None = 429) -> str:
    return line(
        type="result",
        subtype="error_during_execution",
        is_error=True,
        terminal_reason="api_error",
        api_error_status=status,
        result=text,
        session_id="s-1",
    )


LIMIT_TEXT = "You've hit your session limit · resets 1:20pm (Europe/Oslo)"
STREAMS = {
    "limit": [INIT, refusal(), api_error(LIMIT_TEXT)],
    "limit_by_error": [
        INIT,
        line(type="assistant", error="rate_limit", message={"content": []}),
        api_error("API Error"),
    ],
    "limit_windows_spent": [
        INIT,
        refusal(
            unifiedWindows={
                "seven_day": {"utilization": 1.0, "resetsAt": RESETS_AT + 86_400},
                "five_hour": {"utilization": 0.4, "resetsAt": RESETS_AT},
            }
        ),
        api_error(LIMIT_TEXT),
    ],
    "limit_word_read_from_a_file": [
        INIT,
        line(
            type="user",
            message={
                "content": [
                    {"type": "tool_result", "tool_use_id": "t", "content": "usage_limit_reached"}
                ]
            },
        ),
        DONE,
    ],
    "a_503_after_an_earlier_refusal": [INIT, refusal(), api_error("Overloaded", 503)],
    "no_result": [INIT],
    "max_turns": [
        INIT,
        line(type="result", subtype="error_max_turns", is_error=True, session_id="s-1"),
    ],
    "an_api_error_with_no_limit": [INIT, api_error("Internal error", None)],
    "completed": [INIT, DONE],
}
ENDED = {
    "limit": "usage_limit",
    "limit_by_error": "usage_limit",
    "limit_windows_spent": "usage_limit",
    "limit_word_read_from_a_file": "completed",
    "a_503_after_an_earlier_refusal": "infrastructure",
    "no_result": "infrastructure",
    "max_turns": "completed",
    "an_api_error_with_no_limit": "infrastructure",
    "completed": "completed",
}


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_how_a_stream_ended(name: str) -> None:
    assert session.end_of("\n".join(STREAMS[name]) + "\n")["ended"] == ENDED[name]


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_the_usage_limit_is_read_as_the_harness_reads_it(name: str) -> None:
    pins.use_checkout_src()
    from datetime import UTC, datetime

    from physgate.orchestrator.usage_limit import usage_limit_of

    text = "\n".join(STREAMS[name]) + "\n"
    result = session.last_result(session.events(text))
    theirs = usage_limit_of(text, result)
    ours = session.usage_limit(text)
    assert (theirs is None) == (ours is None)
    if theirs is not None and ours is not None:
        assert theirs.resets == ours["resets"]
        assert theirs.limit_type == ours["limit_type"]
        if theirs.resets_at is None:
            assert ours["resets_at_epoch"] is None
        else:
            at = datetime.strptime(theirs.resets_at, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
            assert int(at.timestamp()) == ours["resets_at_epoch"]


def test_the_spent_window_sets_the_reset() -> None:
    limit = session.usage_limit("\n".join(STREAMS["limit_windows_spent"]))
    assert limit is not None
    assert limit["resets_at_epoch"] == RESETS_AT + 86_400


def test_the_tokens_are_the_results_own_total() -> None:
    assert session.result_tokens("\n".join([INIT, DONE])) == 115
    assert session.result_tokens(INIT) is None


# ---------------------------------------------------------------- one turn, on a fake binary


FAKE = """#!{python}
import json, os, subprocess, sys, time
here = {here!r}
mode = open(os.path.join(here, "mode")).read().strip()
with open(os.path.join(here, "seen.json"), "w") as out:
    json.dump({{"argv": sys.argv[1:], "env": sorted(os.environ),
               "token_set": os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") == {dummy!r},
               "group_leader": os.getpgid(0) == os.getpid(), "cwd": os.getcwd()}}, out)
for line in open(os.path.join(here, "stream.jsonl")):
    print(line, end="", flush=True)
if mode == "hang":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    open(os.path.join(here, "child"), "w").write(str(child.pid))
    time.sleep(600)
if mode == "leak":
    open("leaked.txt", "w").write(os.environ["CLAUDE_CODE_OAUTH_TOKEN"])
sys.exit(int(open(os.path.join(here, "exit")).read()))
"""


def fake_binary(
    where: Path, stream: list[str], monkeypatch: pytest.MonkeyPatch, mode: str = "", code: int = 0
) -> Path:
    where.mkdir(parents=True, exist_ok=True)
    (where / "stream.jsonl").write_text("\n".join(stream) + "\n")
    (where / "mode").write_text(mode)
    (where / "exit").write_text(str(code))
    binary = where / "claude"
    binary.write_text(FAKE.format(python=sys.executable, here=str(where), dummy=DUMMY))
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(pins, "BINARY_SHA256", pins.sha256_file(binary))
    return binary


def new_session(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "sess"
    session.prepare(root, {"brief.md": b"THE BRIEF\n", "base.json": b"{}"})
    message = tmp_path / "launch.txt"
    message.write_text("Read brief.md in this directory, then do what it says.\n")
    return root, message


def test_a_completed_turn_is_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    binary = fake_binary(tmp_path / "bin", [INIT, DONE], monkeypatch)
    root, message = new_session(tmp_path)
    out = session.run_turn(root, "launch", message, None, binary=binary, token=DUMMY)
    assert out["cut"] is None and out["ended"] == "completed" and out["exit"] == 0
    assert out["session_id"] == "s-1" and out["num_turns"] == 3 and out["tokens"] == 115
    assert out["first_line"] is True
    stream = root / "turns" / "01-launch.stream.jsonl"
    assert out["stream_sha256"] == pins.sha256_file(stream)
    assert (root / "turns" / "01-launch.message.txt").read_bytes() == message.read_bytes()
    seen = json.loads((tmp_path / "bin" / "seen.json").read_text())
    assert seen["token_set"] is True
    assert seen["group_leader"] is True  # start_new_session: a process group of its own
    assert os.path.realpath(seen["cwd"]) == os.path.realpath(root / "scratch")
    assert "--model" in seen["argv"] and "claude-opus-5-5" in seen["argv"]
    assert "ANTHROPIC_BASE_URL" not in seen["env"]
    assert out["secret_scan"]["token_value"] == 0
    again = session.run_turn(root, "resume", message, "s-1", binary=binary, token=DUMMY)
    assert again["turn"] == 2


def test_a_usage_limit_turn_is_a_usage_limit_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path / "bin", STREAMS["limit"], monkeypatch, code=1)
    root, message = new_session(tmp_path)
    out = session.run_turn(root, "launch", message, None, binary=binary, token=DUMMY)
    assert out["cut"] == "usage_limit"
    assert out["limit"]["resets_at_epoch"] == RESETS_AT


def test_every_usage_limit_cut_is_recorded_and_a_repeat_fails_the_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Route 4: the pair's cut record; the resumed turn cut again is an audit failure."""
    binary = fake_binary(tmp_path / "bin", STREAMS["limit"], monkeypatch, code=1)
    runs = tmp_path / "runs"
    root = runs / "pt" / "attempt-1" / "W-1"
    session.prepare(root, {"brief.md": b"THE BRIEF\n"})
    launch, resume = tmp_path / "launch.txt", tmp_path / "resume.txt"
    launch.write_text("Read brief.md in this directory, then do what it says.\n")
    resume.write_text("Go on.\n")
    first = session.run_turn(root, "launch", launch, None, binary=binary, token=DUMMY)
    second = session.run_turn(root, "resume", resume, "s-1", binary=binary, token=DUMMY)
    record = (runs / "pt" / tally5.CUTS_RECORD).read_text().splitlines()
    lines = [json.loads(x) for x in record]
    assert [(x["cut_in_session"], x["cut_in_pair"]) for x in lines] == [(1, 1), (2, 2)]
    assert (lines[0]["cut_before"], lines[1]["cut_before"]) == (None, "usage_limit")
    assert lines[1]["attempt"] == "attempt-1" and lines[1]["session"] == "W-1"
    assert lines[1]["turn"] == 2 and lines[1]["utc"] == second["ended_utc"]
    assert first["usage_limit_cut"] == lines[0] and second["usage_limit_cut"] == lines[1]
    fixed = {"launch.txt": pins.sha256_file(launch), "resume.txt": pins.sha256_file(resume)}
    assert tally5.ROUTE_4_FAILURE not in session.audit(root, first, {}, fixed)["failed"]
    assert tally5.ROUTE_4_FAILURE in session.audit(root, second, {}, fixed)["failed"]
    found = tally5.authoring_record(runs, runs / "log", "pt")
    assert found["usage_limit_cuts"] == 2
    assert found["audit_failures_by_kind"] == {tally5.ROUTE_4_FAILURE: 1}
    assert found["route_4_repeats"][0]["turn"] == 2


def test_route_4_reads_a_resumed_turn_cut_again_or_a_session_s_third_cut() -> None:
    """Once per turn, and 2 usage-limit resumes per session (§2.5)."""
    resumed = {"message": "resume.txt", "cut_before": "usage_limit", "cut_in_session": 2}
    assert tally5.route_4_repeat(resumed) is not None
    after_infra = {"message": "resume.txt", "cut_before": "infrastructure", "cut_in_session": 2}
    assert tally5.route_4_repeat(after_infra) is None
    third = {"message": "facts-pt-1-base-1.txt", "cut_before": None, "cut_in_session": 3}
    assert tally5.route_4_repeat(third) is not None


def test_a_restart_s_folder_carries_its_route(tmp_path: Path) -> None:
    """``restart`` writes route 2 or 6 into a new attempt's ``route.txt``; the tally reads it."""
    runs = tmp_path / "runs"
    pair = runs / "rb"
    assert session.main(["restart", "--attempt", str(pair / "attempt-2"), "--route", "2"]) == 0
    assert (pair / "attempt-2" / "route.txt").read_text() == "2\n"
    for attempt, route in (("attempt-2", "2"), ("attempt-1", "2"), ("attempt-3", "5"), ("x", "2")):
        with pytest.raises(pins.RefusedError):
            session.record_restart(pair / attempt, route)
    assert session.main(["restart", "--attempt", str(pair / "attempt-1"), "--route", "2"]) == 2
    session.record_restart(pair / "attempt-3", "6")
    (pair / "attempt-1").mkdir()
    (pair / "attempt-4").mkdir()  # made by hand: no route
    found = tally5.authoring_record(runs, runs / "log", "rb")
    assert found["attempts"] == 4 and found["restarts"] == 2
    assert found["restarts_by_route"] == {"2": 1, "6": 1, "unrecorded": 1}
    assert found["restarts_with_no_route"] == ["attempt-4"]


def test_a_turn_with_no_result_is_an_infrastructure_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path / "bin", [INIT], monkeypatch, code=1)
    root, message = new_session(tmp_path)
    out = session.run_turn(root, "launch", message, None, binary=binary, token=DUMMY)
    assert out["cut"] == "infrastructure"


def dead(pid: int) -> bool:
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def test_the_clock_stops_a_turn_at_a_windows_end_with_its_whole_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path / "bin", [INIT], monkeypatch, mode="hang")
    root, message = new_session(tmp_path)
    said = iter(["launch", "stop"])
    out = session.run_turn(
        root,
        "launch",
        message,
        None,
        binary=binary,
        token=DUMMY,
        tick=lambda: next(said),
        tick_s=0.5,
        grace_s=5,
    )
    assert out["cut"] == "window_end" and out["stopped"] == "window_end"
    assert out["exit"] == -signal.SIGTERM
    assert dead(int((tmp_path / "bin" / "child").read_text()))


def test_a_turn_past_its_bound_is_an_infrastructure_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path / "bin", [INIT], monkeypatch, mode="hang")
    root, message = new_session(tmp_path)
    out = session.run_turn(
        root, "launch", message, None, binary=binary, token=DUMMY, bound_s=1.0, grace_s=5
    )
    assert out["cut"] == "infrastructure" and out["stopped"] == "bound"
    assert dead(int((tmp_path / "bin" / "child").read_text()))


def test_a_turn_refuses_a_binary_that_is_not_the_pin(tmp_path: Path) -> None:
    root, message = new_session(tmp_path)
    other = tmp_path / "claude"
    other.write_text("x")
    with pytest.raises(pins.RefusedError):
        session.run_turn(root, "launch", message, None, binary=other, token=DUMMY)


# ---------------------------------------------------------------- the audit


def write_turn(root: Path, stream: list[str], message: str = "launch.txt") -> dict[str, Any]:
    stem = root / "turns" / "01-launch"
    stem.with_suffix(".stream.jsonl").write_text("\n".join(stream) + "\n")
    data = (HERE.parent / "R-PG-03" / "authoring" / "launch.txt").read_bytes()
    return {
        "turn": 1,
        "label": "launch",
        "message": message,
        "message_sha256": pins.sha256_bytes(data),
        "secret_scan": {"token_value": 0, "sk_ant_prefix": 0, "oat_prefix": 0},
    }


def use(tid: str, name: str, model: str = "claude-opus-5-5", **given: Any) -> str:  # noqa: ANN401
    block = {"type": "tool_use", "id": tid, "name": name, "input": given}
    return line(type="assistant", message={"model": model, "content": [block]})


def result_of(tid: str, error: bool = False, content: str = "ok") -> str:
    block = {"type": "tool_result", "tool_use_id": tid, "is_error": error, "content": content}
    return line(type="user", message={"content": [block]})


FIXED = {"launch.txt": pins.LAUNCH_SHA256}


def test_a_clean_turn_passes_the_audit_and_records_guard_refusals(tmp_path: Path) -> None:
    root, _ = new_session(tmp_path)
    refused = "/elsewhere/x is outside this session's working directory; only files inside"
    stream = [
        INIT,
        use("1", "Read", file_path="brief.md"),
        result_of("1"),
        use("2", "Read", file_path="/elsewhere/x"),
        result_of("2", True, refused),
        use("3", "Bash", command="ls"),
        result_of("3", True, "The tool 'Bash' is not available"),
        DONE,
    ]
    found = session.audit(root, write_turn(root, stream), {}, FIXED)
    assert found["failed"] == []
    assert found["guard_refusals"] == 1
    assert found["paths_outside_tried"] == 1 and found["paths_outside_succeeded"] == 0
    assert found["tools_not_allowed_tried"] == ["Bash"]


def test_every_audit_failure_is_named(tmp_path: Path) -> None:
    root, _ = new_session(tmp_path)
    stream = [
        INIT,
        use("1", "Read", file_path="/elsewhere/x"),
        result_of("1"),
        use("2", "Bash", command="ls"),
        result_of("2"),
        use("3", "Read", model="claude-other", file_path="brief.md"),
        result_of("3"),
        DONE,
    ]
    outcome = write_turn(root, stream, message="note.txt")
    outcome["secret_scan"] = {"token_value": 0, "sk_ant_prefix": 1, "oat_prefix": 0}
    passed = {"base.json": pins.sha256_bytes(b"{}"), "clean/a01.json": "0" * 64}
    (root / "scratch" / "base.json").write_text('{"changed": true}')
    found = session.audit(root, outcome, passed, FIXED)
    assert set(found["failed"]) == {
        "a tool other than Read, Write and Edit was used",
        "a read or write outside the session's directory succeeded",
        "a model other than the pinned one",
        "a secret in the session's files",
        "a message from anyone but the runner's fixed files",
        session.PASSED_COPY_FAILURE,
    }
    assert found["passed_copies"]["changed"] == ["base.json"]
    assert found["passed_copies"]["gone"] == ["clean/a01.json"]


def test_a_facts_message_is_byte_for_byte_its_check_s_and_a_changed_fixed_file_is_not(
    tmp_path: Path,
) -> None:
    """§2.5: a facts message is the check's ``message.txt`` (§2.3); a name alone is not enough."""
    attempt = tmp_path / "pt" / "attempt-1"
    attempt.mkdir(parents=True)
    root = attempt / "W-1"
    session.prepare(root, {"brief.md": b"THE BRIEF\n"})
    work = attempt / "work-base-2"
    work.mkdir()
    facts = b"The check found:\n- the loader, base.json: the base does not load\n"
    (work / "message.txt").write_bytes(facts)

    def facts_turn(label: str, data: bytes) -> dict[str, Any]:
        outcome = write_turn(root, [INIT, DONE], message="facts-pt-1-base-2.txt")
        (root / "turns" / "01-launch.stream.jsonl").rename(
            root / "turns" / f"01-{label}.stream.jsonl"
        )
        return {**outcome, "label": label, "message_sha256": pins.sha256_bytes(data)}

    failure = "a message from anyone but the runner's fixed files"
    assert session.audit(root, facts_turn("facts-base-2", facts), {}, FIXED)["failed"] == []
    for label, data in (
        ("facts-base-2", facts + b"- one fact more\n"),
        ("facts-base-3", facts),
        ("facts-rev-2", facts),
        ("launch", facts),
    ):
        assert session.audit(root, facts_turn(label, data), {}, FIXED)["failed"] == [failure]
    assert session.check_message(root, "facts-rev-4") == attempt / "work-rev-4" / "message.txt"
    root, _ = new_session(tmp_path)
    outcome = write_turn(root, [INIT, DONE])
    outcome["message_sha256"] = "1" * 64
    assert session.audit(root, outcome, {}, FIXED)["failed"] == [
        "a message from anyone but the runner's fixed files"
    ]


def test_a_passed_copy_past_the_read_bound_is_changed_an_audit_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRITERIA.md §2.5: "a passed copy ... changed or gone" is an audit failure, of any size."""
    import rules_check

    root, _ = new_session(tmp_path)
    outcome = write_turn(root, [INIT, DONE])
    (root / "scratch" / "base.json").write_bytes(b"{}" + b" " * 64)
    monkeypatch.setattr(rules_check, "MAX_READ", 16)
    found = session.audit(root, outcome, {"base.json": pins.sha256_bytes(b"{}")}, FIXED)
    assert found["passed_copies"]["changed"] == ["base.json"]
    assert found["failed"] == [session.PASSED_COPY_FAILURE]


def test_a_passed_copy_replaced_by_a_symlink_is_gone(tmp_path: Path) -> None:
    root, _ = new_session(tmp_path)
    outside = tmp_path / "elsewhere.json"
    outside.write_bytes(b"{}")
    (root / "scratch" / "base.json").unlink()
    (root / "scratch" / "base.json").symlink_to(outside)
    held = session.copies(root / "scratch", {"base.json": pins.sha256_bytes(b"{}")})
    assert held["gone"] == ["base.json"] and not held["holds"]


def test_a_leaked_credential_fails_the_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path / "bin", [INIT, DONE], monkeypatch, mode="leak")
    root, message = new_session(tmp_path)
    out = session.run_turn(root, "launch", message, None, binary=binary, token=DUMMY)
    assert out["secret_scan"]["token_value"] == 1
    fixed = {"launch.txt": pins.sha256_file(message)}
    assert "a secret in the session's files" in session.audit(root, out, {}, fixed)["failed"]


def test_the_command_line_exits_3_on_an_audit_failure_and_1_on_a_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(pins.TOKEN_VARIABLE, DUMMY)
    binary = fake_binary(tmp_path / "bin", [INIT, DONE], monkeypatch, mode="leak")
    root, message = new_session(tmp_path)
    turn = ["turn", "--root", str(root), "--label", "launch", "--message", str(message)]
    assert session.main([*turn, "--binary", str(binary)]) == 3
    assert DUMMY not in capsys.readouterr().out
    binary = fake_binary(tmp_path / "bin2", [INIT], monkeypatch, code=1)
    fixed = tmp_path / "fixed.json"
    fixed.write_text(json.dumps({"launch.txt": pins.sha256_file(message)}))
    root2 = tmp_path / "sess2"
    session.prepare(root2, {"brief.md": b"B"})
    turn2 = ["turn", "--root", str(root2), "--label", "launch", "--message", str(message)]
    assert session.main([*turn2, "--binary", str(binary), "--fixed", str(fixed)]) == 1
    assert json.loads(capsys.readouterr().out)["cut"] == "infrastructure"


def test_the_fixed_launch_and_resume_are_held_to_their_pins(tmp_path: Path) -> None:
    good = tmp_path / "fixed.json"
    good.write_text(
        json.dumps({"launch.txt": pins.LAUNCH_SHA256, "resume.txt": pins.RESUME_SHA256})
    )
    assert session.fixed_messages(good)["launch.txt"] == pins.LAUNCH_SHA256
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"launch.txt": "0" * 64}))
    with pytest.raises(pins.RefusedError):
        session.fixed_messages(bad)
    r03 = HERE.parent / "R-PG-03" / "authoring"
    assert pins.sha256_file(r03 / "launch.txt") == pins.LAUNCH_SHA256
    assert pins.sha256_file(r03 / "resume.txt") == pins.RESUME_SHA256


def test_the_command_line_refuses_a_turn_with_no_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root, message = new_session(tmp_path)
    monkeypatch.delenv(pins.TOKEN_VARIABLE, raising=False)
    code = session.main(
        ["turn", "--root", str(root), "--label", "launch", "--message", str(message)]
        + ["--binary", str(tmp_path / "claude")]
    )
    assert code == 2
    assert "no credential" in capsys.readouterr().out
