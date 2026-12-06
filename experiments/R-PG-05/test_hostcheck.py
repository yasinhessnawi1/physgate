"""Tests of hostcheck.py (CRITERIA.md §2.6 rule 2), on invented process lists.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_hostcheck.py``.

Every process list here is written by the test; one test reads this host's real list, and only
checks that it can be read and holds this process.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hostcheck as hc  # noqa: E402
import pins  # noqa: E402

ROUND = "/opt/jobs/round/part2_round.sh"
LAUNCH = "/opt/jobs/checkout/scripts/experiment/r_role_01/launch.py"
PLAN = "/opt/jobs/planning runs/plan_launch.sh"
NOW = dt.datetime(2026, 12, 7, 10, 0, tzinfo=dt.UTC)


def block(*lines: str) -> str:
    return "\n".join(["# sheet", "", hc.BEGIN, "```text", *lines, "```", hc.END, "after", ""])


GOOD = block(
    "round = <LAUNCHER:round>",
    "role-launch = <LAUNCHER:r_role_01>",
    "planning = <LAUNCHER:planning>",
)
FILLED = {"<LAUNCHER:round>": ROUND, "<LAUNCHER:r_role_01>": LAUNCH, "<LAUNCHER:planning>": PLAN}


def filled(data: object = None) -> tuple[bytes, str]:
    raw = json.dumps(FILLED if data is None else data, indent=1).encode()
    return raw, pins.sha256_bytes(raw)


def test_the_placeholders_are_read_between_the_markers() -> None:
    assert hc.placeholders(GOOD) == {
        "round": "<LAUNCHER:round>",
        "role-launch": "<LAUNCHER:r_role_01>",
        "planning": "<LAUNCHER:planning>",
    }


def test_the_filled_file_gives_each_label_its_path() -> None:
    raw, digest = filled()
    assert hc.patterns(GOOD, raw, digest) == {
        "round": ROUND,
        "role-launch": LAUNCH,
        "planning": PLAN,
    }


@pytest.mark.parametrize(
    "text",
    [
        "no markers at all",
        GOOD + hc.BEGIN,
        block(),
        block(f"round = {ROUND}"),
        block("round = <the round script's full path>"),
        block("round = <LAUNCHER:round>", "round = <LAUNCHER:other>"),
        block("round = <LAUNCHER:round>", "other = <LAUNCHER:round>"),
        block("Round = <LAUNCHER:round>"),
        block("round <LAUNCHER:round>"),
    ],
)
def test_a_committed_block_that_is_not_named_placeholders_refuses(text: str) -> None:
    with pytest.raises(pins.RefusedError):
        hc.placeholders(text)


@pytest.mark.parametrize(
    ("data", "why"),
    [
        ({k: v for k, v in FILLED.items() if k != "<LAUNCHER:planning>"}, "exactly"),
        ({**FILLED, "<LAUNCHER:extra>": "/opt/x"}, "exactly"),
        ({**FILLED, "<LAUNCHER:round>": "jobs/round/part2_round.sh"}, "absolute"),
        ({**FILLED, "<LAUNCHER:round>": "<LAUNCHER:round>"}, "absolute"),
        ({**FILLED, "<LAUNCHER:round>": 3}, "absolute"),
        (["not", "a", "map"], "exactly"),
    ],
)
def test_a_filled_file_with_another_set_or_a_relative_path_is_refused(
    data: object, why: str
) -> None:
    raw, digest = filled(data)
    with pytest.raises(pins.RefusedError, match=why):
        hc.patterns(GOOD, raw, digest)


def test_a_filled_file_with_another_digest_is_refused() -> None:
    raw, digest = filled()
    with pytest.raises(pins.RefusedError, match="sha256"):
        hc.patterns(GOOD, raw, "0" * 64)
    with pytest.raises(pins.RefusedError, match="sha256"):
        hc.patterns(GOOD, raw + b"\n", digest)
    with pytest.raises(pins.RefusedError, match="JSON"):
        hc.patterns(GOOD, b"not json", pins.sha256_bytes(b"not json"))


LISTED = {"round": ROUND, "role-launch": LAUNCH, "planning": PLAN}


@pytest.mark.parametrize(
    ("command", "found"),
    [
        (f"/bin/bash {ROUND}", ["round"]),
        (f"{ROUND} --seed 1", ["round"]),
        (f"uv run --frozen python {LAUNCH} counted --fills /x/fills.json", ["role-launch"]),
        (f"/usr/bin/python3 {LAUNCH}", ["role-launch"]),
        (f"bash {PLAN} run pan_tilt", ["planning"]),
        ("uv run --frozen physgate baseline run --task t1", []),
        ("physgate per-role design --tier visible", []),
        ("python scripts/experiment/r_role_01/launch.py counted", []),
        ("python launch.py", []),
        (f"python {LAUNCH}.bak", []),
        (f"python /prefix{LAUNCH}", []),
        (f"grep {LAUNCH[1:]} notes.txt", []),
        (f"/bin/bash /opt/jobs/planning runs/other.sh {ROUND}x", []),
    ],
)
def test_a_pattern_matches_only_its_launchers_full_path(command: str, found: list[str]) -> None:
    assert hc.found_in(LISTED, [(100, command)], own=1) == found


def test_a_long_line_matches_and_this_process_is_left_out() -> None:
    long = "x" * 300 + f" python {LAUNCH} " + "--arg " * 100
    assert len(long) > 80
    assert hc.found_in(LISTED, [(100, long)], own=1) == ["role-launch"]
    assert hc.found_in(LISTED, [(100, long)], own=100) == []


def test_the_process_list_is_parsed_from_ps_lines() -> None:
    text = f"  1 /sbin/launchd\n 42 /bin/bash {ROUND}\nnot a line\n123 \n"
    assert hc.parse_ps(text) == [(1, "/sbin/launchd"), (42, f"/bin/bash {ROUND}"), (123, "")]


def files(tmp_path: Path, data: object = None) -> tuple[Path, Path, str]:
    commands = tmp_path / "commands.md"
    commands.write_text(GOOD)
    raw, digest = filled(data)
    (tmp_path / "filled.json").write_bytes(raw)
    return commands, tmp_path / "filled.json", digest


def test_the_line_is_clear_or_the_labels_found_with_the_time(tmp_path: Path) -> None:
    commands, path, digest = files(tmp_path)
    procs = [(5, f"/bin/bash {ROUND}"), (6, f"python {LAUNCH}"), (7, "/sbin/launchd")]
    found = hc.check(path, digest, commands, procs, NOW)
    assert found == {
        "utc": "2026-12-07T10:00:00Z",
        "host": "found",
        "patterns": ["role-launch", "round"],
    }
    assert hc.check(path, digest, commands, [(7, "/sbin/launchd")], NOW) == {
        "utc": "2026-12-07T10:00:00Z",
        "host": "clear",
    }


def test_the_command_line_prints_labels_only_and_refuses_an_unfilled_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commands, path, digest = files(tmp_path)
    given = ["--filled", str(path), "--filled-sha256", digest, "--commands", str(commands)]
    monkeypatch.setattr(hc, "processes", lambda: [(9, f"/bin/bash {ROUND} --secret-arg")])
    assert hc.main(given) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["patterns"] == ["round"]
    assert ROUND not in printed and "secret-arg" not in printed and "/opt" not in printed
    monkeypatch.setattr(hc, "processes", lambda: [(9, "/sbin/launchd")])
    assert hc.main(given) == 0
    capsys.readouterr()
    assert hc.main([*given[:3], "0" * 64, *given[4:]]) == 2
    assert "refused" in capsys.readouterr().out


def test_a_process_list_that_cannot_be_read_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hc, "PS", ("false",))
    with pytest.raises(pins.RefusedError):
        hc.processes()


def test_this_hosts_process_list_is_read_with_whole_lines() -> None:
    procs = hc.processes()
    assert any(pid == os.getpid() for pid, _ in procs)
    assert hc.PS == ("ps", "-axww", "-o", "pid=,command=")


def test_the_committed_sheet_holds_one_placeholder_per_launcher_and_no_path() -> None:
    text = hc.COMMANDS.read_text(encoding="utf-8")
    holders = hc.placeholders(text)
    assert holders == {
        "authoring-round": "<LAUNCHER:authoring_round>",
        "planning-launch": "<LAUNCHER:r_gen_01_planning>",
        "pan-tilt-launch": "<LAUNCHER:pan_tilt_full_run>",
        "ev01-launch": "<LAUNCHER:r_ev_01>",
        "role-launch": "<LAUNCHER:r_role_01>",
    }
    for holder in holders.values():
        assert text.count(holder) >= 2  # in the block, and said in plain words beside it
    unfilled = json.dumps(dict.fromkeys(holders.values(), "")).encode()
    with pytest.raises(pins.RefusedError, match="absolute"):
        hc.patterns(text, unfilled, pins.sha256_bytes(unfilled))
    full = json.dumps({h: f"/opt/jobs/{n}" for n, h in holders.items()}).encode()
    assert list(hc.patterns(text, full, pins.sha256_bytes(full))) == list(holders)
