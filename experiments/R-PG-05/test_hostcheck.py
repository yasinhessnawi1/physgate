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


GOOD = block(f"round = {ROUND}", f"role-launch = {LAUNCH}", f"planning = {PLAN}")


def test_the_patterns_are_read_between_the_markers() -> None:
    assert hc.patterns(GOOD) == {"round": ROUND, "role-launch": LAUNCH, "planning": PLAN}


@pytest.mark.parametrize(
    "text",
    [
        "no markers at all",
        GOOD + hc.BEGIN,
        block(),
        block("round = relative/path.sh"),
        block("round = <the round script's full path>"),
        block(f"round = {ROUND}", f"round = {LAUNCH}"),
        block(f"Round = {ROUND}"),
        block(f"round {ROUND}"),
    ],
)
def test_a_pattern_list_that_is_not_full_paths_refuses(text: str) -> None:
    with pytest.raises(pins.RefusedError):
        hc.patterns(text)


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


def test_the_line_is_clear_or_the_names_found_with_the_time(tmp_path: Path) -> None:
    commands = tmp_path / "commands.md"
    commands.write_text(GOOD)
    procs = [(5, f"/bin/bash {ROUND}"), (6, f"python {LAUNCH}"), (7, "/sbin/launchd")]
    found = hc.check(commands, procs, NOW)
    assert found == {
        "utc": "2026-12-07T10:00:00Z",
        "host": "found",
        "patterns": ["role-launch", "round"],
    }
    assert hc.check(commands, [(7, "/sbin/launchd")], NOW) == {
        "utc": "2026-12-07T10:00:00Z",
        "host": "clear",
    }


def test_the_command_line_prints_names_only_and_refuses_an_unreadable_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = tmp_path / "commands.md"
    commands.write_text(GOOD)
    monkeypatch.setattr(hc, "processes", lambda: [(9, f"/bin/bash {ROUND} --secret-arg")])
    assert hc.main(["--commands", str(commands)]) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["patterns"] == ["round"]
    assert ROUND not in printed and "secret-arg" not in printed
    monkeypatch.setattr(hc, "processes", lambda: [(9, "/sbin/launchd")])
    assert hc.main(["--commands", str(commands)]) == 0
    capsys.readouterr()
    commands.write_text(block("round = <fill>"))
    assert hc.main(["--commands", str(commands)]) == 2
    assert "refused" in capsys.readouterr().out


def test_a_process_list_that_cannot_be_read_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hc, "PS", ("false",))
    with pytest.raises(pins.RefusedError):
        hc.processes()


def test_this_hosts_process_list_is_read_with_whole_lines() -> None:
    procs = hc.processes()
    assert any(pid == os.getpid() for pid, _ in procs)
    assert hc.PS == ("ps", "-axww", "-o", "pid=,command=")


def test_the_committed_sheet_refuses_the_check_until_its_patterns_are_filled() -> None:
    text = hc.COMMANDS.read_text(encoding="utf-8")
    with pytest.raises(pins.RefusedError, match="full path"):
        hc.patterns(text)
    block_ = text.split(hc.BEGIN, 1)[1].split(hc.END, 1)[0]
    names = [x.split(" = ")[0] for x in block_.splitlines() if " = " in x]
    assert names == [
        "authoring-round",
        "planning-launch",
        "pan-tilt-launch",
        "ev01-launch",
        "role-launch-sh",
        "role-launch-py",
    ]
    filled = text.replace(block_, "\n" + "\n".join(f"{n} = /opt/jobs/{n}" for n in names) + "\n")
    assert list(hc.patterns(filled)) == names
