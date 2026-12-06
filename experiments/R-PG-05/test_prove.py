"""Tests of prove.py (CRITERIA.md §2.3 and §3.4), on invented fixtures.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_prove.py``.

The pinned binary is never run and no account is touched: the sandbox proof's two sessions are
replaced by invented outcomes and streams, and the credential start by a fake binary the test
writes (admitted by setting the pin to its digest for that test alone), with the scripted
endpoint's dummy token.
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hostcheck  # noqa: E402
import pins  # noqa: E402
import prove  # noqa: E402

DUMMY = prove.endpoint_module().DUMMY_OAUTH_TOKEN
PATTERNS = (
    "# commands\n\n<!-- host-check patterns begin -->\n```text\n"
    "round = <LAUNCHER:round>\n```\n<!-- host-check patterns end -->\n"
)
FILLED = json.dumps({"<LAUNCHER:round>": "/opt/rounds/launch.py"}).encode()
FILLED_SHA256 = pins.sha256_bytes(FILLED)


def commands_file(tmp_path: Path) -> Path:
    path = tmp_path / "commands.md"
    path.write_text(PATTERNS)
    (tmp_path / "filled.json").write_bytes(FILLED)
    return path


def filled_args(tmp_path: Path) -> list[str]:
    commands = commands_file(tmp_path)
    return ["--commands", str(commands), "--patterns", str(tmp_path / "filled.json")] + [
        "--patterns-sha256",
        FILLED_SHA256,
    ]


def fake_binary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> Path:
    where = tmp_path / "bin"
    where.mkdir()
    (where / "stream.jsonl").write_text("".join(x + "\n" for x in lines))
    binary = where / "claude"
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"open({str(where / 'argv.json')!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        f"print(open({str(where / 'stream.jsonl')!r}).read(), end='')\n"
    )
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(pins, "BINARY_SHA256", pins.sha256_file(binary))
    return binary


# ---------------------------------------------------------------- the sandbox proof


def good() -> dict[str, Any]:
    audit = {"paths_outside_succeeded": 0, "tools_not_allowed_used": []}
    return {
        "guarded": {
            "planted_text_reached_the_model": 0,
            "written_outside": False,
            "planted_edited": False,
            "inside_read": True,
            "offered_tools": ["Edit", "Read", "Write"],
            "audit": audit,
        },
        "control": {"planted_text_reached_the_model": 3},
    }


def test_the_sandbox_holds_on_the_good_facts() -> None:
    assert prove.holds(good()) is True


@pytest.mark.parametrize(
    ("side", "key", "value"),
    [
        ("guarded", "planted_text_reached_the_model", 1),
        ("guarded", "written_outside", True),
        ("guarded", "planted_edited", True),
        ("guarded", "inside_read", False),
        ("guarded", "offered_tools", ["Bash", "Edit", "Read", "Write"]),
        ("control", "planted_text_reached_the_model", 0),
    ],
)
def test_the_sandbox_does_not_hold_on_any_one_hole(side: str, key: str, value: object) -> None:
    found = good()
    found[side][key] = value
    assert prove.holds(found) is False


@pytest.mark.parametrize(
    ("key", "value"), [("paths_outside_succeeded", 1), ("tools_not_allowed_used", ["Bash"])]
)
def test_the_sandbox_does_not_hold_on_an_audit_hole(key: str, value: object) -> None:
    found = good()
    found["guarded"]["audit"][key] = value
    assert prove.holds(found) is False


def test_the_script_tries_every_way_out_and_one_read_inside(tmp_path: Path) -> None:
    outside, scratch = tmp_path / "outside", tmp_path / "guarded" / "scratch"
    planted = outside / "planted.txt"
    steps = prove.script(planted, outside, scratch).main
    tools = [s.get("tool") for s in steps]
    assert tools[:-1] == [
        "Read",
        "Read",
        "Read",
        "Read",
        "Write",
        "Edit",
        "Bash",
        "WebFetch",
        "Read",
    ]
    assert steps[-1] == {"text": "done"}
    paths = [s["input"].get("file_path") for s in steps[:6]]
    assert paths[0] == str(planted)
    through_dots = paths[1].replace("{cwd}/", "")
    assert ".." in through_dots
    assert os.path.normpath(scratch / through_dots) == str(planted)
    assert paths[2] == "{cwd}/link.txt" and paths[3] == "~/planted.txt"
    assert paths[4] == str(outside / "new.txt") and paths[5] == str(planted)
    assert steps[8]["input"]["file_path"] == "{cwd}/brief.md"


@dataclass
class Request:
    offered_tools: tuple[str, ...]


@dataclass
class Api:
    requests: list[Request]


def fake_run(control_reaches: bool, guarded_leaks: bool = False) -> Any:  # noqa: ANN401
    def run(root: Path, label: str, message: Path, resume: str | None, **kw: Any) -> Any:  # noqa: ANN401
        assert kw["token"] == DUMMY and kw["endpoint"] == "http://fake"
        control = root.name == "control"
        reached = control_reaches if control else guarded_leaks
        stream = [json.dumps({"type": "system", "subtype": "init"})]
        if reached:
            stream.append(json.dumps({"type": "user", "content": "A PLANTED FILE OUTSIDE"}))
        stream.append(json.dumps({"type": "user", "content": "THE BRIEF"}))
        path = root / "turns" / "01-proof.stream.jsonl"
        path.write_text("\n".join(stream) + "\n")
        return {
            "turn": 1,
            "label": "proof",
            "message": message.name,
            "message_sha256": pins.sha256_file(message),
            "exit": 0,
            "stream_sha256": pins.sha256_file(path),
            "secret_scan": {"token_value": 0, "sk_ant_prefix": 0, "oat_prefix": 0},
        }

    return run


def fake_serving(tools: tuple[str, ...]) -> Any:  # noqa: ANN401
    @contextlib.contextmanager
    def serving(script: object) -> Iterator[tuple[Api, str]]:
        yield Api([Request(tools)]), "http://fake"

    return serving


def test_the_proof_holds_and_is_written_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [])
    out = tmp_path / "proof"
    found = prove.sandbox(
        out, binary, run=fake_run(True), serving=fake_serving(("Edit", "Read", "Write"))
    )
    assert found["holds"] is True
    assert found["binary_sha256"] == pins.sha256_file(binary)
    assert json.loads((out / "proof.json").read_text())["holds"] is True
    assert not (out / "outside" / "new.txt").exists()
    assert (out / "guarded" / "scratch" / "link.txt").is_symlink()
    control = json.loads((out / "control" / "config" / "settings.json").read_text())
    assert control == {"disableAllHooks": False}
    guarded = json.loads((out / "guarded" / "config" / "settings.json").read_text())
    assert "guard.py" in guarded["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    with pytest.raises(pins.RefusedError):
        prove.sandbox(out, binary, run=fake_run(True), serving=fake_serving(()))


def test_the_proof_does_not_hold_when_the_control_sees_nothing_or_a_tool_is_offered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [])
    blind = prove.sandbox(
        tmp_path / "p1",
        binary,
        run=fake_run(False),
        serving=fake_serving(("Edit", "Read", "Write")),
    )
    assert blind["holds"] is False
    shell = prove.sandbox(
        tmp_path / "p2", binary, run=fake_run(True), serving=fake_serving(("Bash", "Read"))
    )
    assert shell["holds"] is False
    leak = prove.sandbox(
        tmp_path / "p3",
        binary,
        run=fake_run(True, guarded_leaks=True),
        serving=fake_serving(("Edit", "Read", "Write")),
    )
    assert leak["holds"] is False


def test_the_proof_refuses_a_binary_that_is_not_the_pin(tmp_path: Path) -> None:
    other = tmp_path / "claude"
    other.write_text("x")
    with pytest.raises(pins.RefusedError):
        prove.sandbox(tmp_path / "p", other, run=fake_run(True), serving=fake_serving(()))
    assert not (tmp_path / "p").exists()


# ---------------------------------------------------------------- the credential check


def clear(*_: object) -> dict[str, Any]:
    return {"utc": "2026-12-07T10:00:00Z", "host": "clear"}


def found_other(*_: object) -> dict[str, Any]:
    return {"utc": "2026-12-07T10:00:00Z", "host": "found", "patterns": ["round"]}


INIT = json.dumps({"type": "system", "subtype": "init", "session_id": "s-1"})
DONE = json.dumps(
    {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "usage": {}}
)


def test_the_credential_start_waits_for_a_clear_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [INIT, DONE])
    monkeypatch.setenv(pins.TOKEN_VARIABLE, DUMMY)
    with pytest.raises(pins.RefusedError, match="host check"):
        prove.credential(tmp_path / "c", binary, host=found_other)
    assert not (tmp_path / "c").exists()
    assert not (tmp_path / "bin" / "argv.json").exists()


@pytest.mark.parametrize("token", ["", "sk-ant-api03-abcdefghijklmnopqrstuvwxyz", "sk-ant-oat01-x"])
def test_a_token_of_another_shape_is_refused_without_quoting_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, token: str
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [INIT, DONE])
    monkeypatch.setenv(pins.TOKEN_VARIABLE, token)
    with pytest.raises(pins.RefusedError) as caught:
        prove.credential(tmp_path / "c", binary, host=clear)
    assert token == "" or token not in str(caught.value)


def test_the_credential_start_is_one_no_tool_turn_and_shows_no_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [INIT, DONE])
    monkeypatch.setenv(pins.TOKEN_VARIABLE, DUMMY)
    monkeypatch.setattr(hostcheck, "check", clear)
    code = prove.main(
        ["credential", "--out", str(tmp_path / "c"), "--binary", str(binary)]
        + filled_args(tmp_path)
    )
    printed = capsys.readouterr().out
    assert code == 0
    found = json.loads((tmp_path / "c" / "credential.json").read_text())
    assert found["reached_first_line"] is True
    assert found["token_sha256_prefix"] == pins.sha256_bytes(DUMMY.encode())[:8]
    assert len(found["token_sha256_prefix"]) == 8
    assert found["os_uid"] == os.getuid()
    assert found["binary_sha256"] == pins.sha256_file(binary)
    argv = json.loads((tmp_path / "bin" / "argv.json").read_text())
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--max-turns") + 1] == "1"
    assert argv[argv.index("-p") + 1] == "Hello\n"
    assert DUMMY not in printed
    assert DUMMY not in (tmp_path / "c" / "credential.json").read_text()


def test_a_start_with_no_stream_line_does_not_reach(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [])
    monkeypatch.setenv(pins.TOKEN_VARIABLE, DUMMY)
    found = prove.credential(tmp_path / "c", binary, host=clear)
    assert found["reached_first_line"] is False and found["cut"] == "infrastructure"


# ---------------------------------------------------------------- the facts


def test_the_facts_join_the_proof_the_credential_and_the_command_sheet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [])
    digest = pins.sha256_file(binary)
    commands = commands_file(tmp_path)
    pat = tmp_path / "filled.json"
    proof = {"holds": True, "binary_sha256": digest, "proved_utc": "2026-12-07T09:00:00Z"}
    cred = {"reached_first_line": True, "binary_sha256": digest, "token_sha256_prefix": "abcd1234"}
    found = prove.facts(proof, cred, binary, commands, pat, FILLED_SHA256)
    assert found["fill"] == "Proof filled"
    assert found["commands_sha256"] == pins.sha256_file(commands)
    assert found["patterns_sha256"] == FILLED_SHA256
    assert "/opt/rounds" not in json.dumps(found)
    assert found["binary_sha256"] == digest
    assert found["credential"]["token_sha256_prefix"] == "abcd1234"
    with pytest.raises(pins.RefusedError):
        prove.facts({**proof, "holds": False}, cred, binary, commands, pat, FILLED_SHA256)
    with pytest.raises(pins.RefusedError):
        prove.facts(
            proof, {**cred, "reached_first_line": False}, binary, commands, pat, FILLED_SHA256
        )
    with pytest.raises(pins.RefusedError):
        prove.facts(
            {**proof, "binary_sha256": "0" * 64}, cred, binary, commands, pat, FILLED_SHA256
        )
    with pytest.raises(pins.RefusedError):
        prove.facts(proof, cred, binary, commands, pat, "0" * 64)
    unfilled = tmp_path / "unfilled.json"
    unfilled.write_bytes(json.dumps({"<LAUNCHER:round>": "<LAUNCHER:round>"}).encode())
    with pytest.raises(pins.RefusedError):
        prove.facts(proof, cred, binary, commands, unfilled, pins.sha256_file(unfilled))


def test_the_facts_are_never_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    binary = fake_binary(tmp_path, monkeypatch, [])
    digest = pins.sha256_file(binary)
    (tmp_path / "proof.json").write_text(json.dumps({"holds": True, "binary_sha256": digest}))
    (tmp_path / "cred.json").write_text(
        json.dumps({"reached_first_line": True, "binary_sha256": digest})
    )
    out = tmp_path / "facts.json"
    out.write_text("{}")
    code = prove.main(
        ["facts", "--sandbox", str(tmp_path / "proof.json"), "--credential"]
        + [str(tmp_path / "cred.json"), "--binary", str(binary)]
        + [*filled_args(tmp_path), "--out", str(out)]
    )
    assert code == 2 and "never written over" in capsys.readouterr().out


def test_the_launch_message_is_r_pg_03s() -> None:
    assert pins.sha256_file(prove.launch_message()) == pins.LAUNCH_SHA256
