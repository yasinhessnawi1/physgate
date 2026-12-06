"""Tests of clock.py (CRITERIA.md §2.6), at every boundary, on invented events.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_clock.py``.

Every fill, pair state, round-close line and host-check line here is written by the test, and
the clock is given its time; nothing reads this host's clock or processes but the one test of the
command line, whose process list is invented too.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import clock  # noqa: E402
import hostcheck  # noqa: E402
import pins  # noqa: E402

UTC = dt.UTC
H = dt.timedelta(hours=1)
S = dt.timedelta(seconds=1)
T0 = dt.datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
CLEAR = {"utc": "x", "host": "clear"}
BUSY = {"utc": "x", "host": "found", "patterns": ["round"]}
REFUSED = {"utc": "x", "host": "refused", "why": "no list"}
ALL_FILLED = {s: ("filled", T0 - H) for s in pins.NEW_SYSTEMS}


class Run:
    """A run of the clock: its facts, and its record carried from reading to reading."""

    def __init__(self, **facts: Any) -> None:  # noqa: ANN401 - the facts' fields
        self.proof: dt.datetime | None = facts.get("proof", T0 - H)
        self.sheets: dict[str, tuple[str, dt.datetime]] = dict(facts.get("sheets", ALL_FILLED))
        self.pairs: dict[str, str] = dict.fromkeys(pins.ORDER, "waiting")
        self.round: list[dict[str, Any]] = []
        self.record: list[dict[str, Any]] = []

    def facts(self) -> clock.Facts:
        return clock.Facts(self.proof, self.sheets, dict(self.pairs), list(self.round))

    def next(self, at: dt.datetime, host: dict[str, Any] = CLEAR) -> dict[str, Any]:
        r = clock.decide_next(at, self.facts(), self.record, host)
        self.record += r.lines
        return r.printed

    def tick(self, at: dt.datetime, host: dict[str, Any] = CLEAR) -> dict[str, Any]:
        r = clock.decide_tick(at, self.facts(), self.record, host)
        self.record += r.lines
        return r.printed

    def check(self, at: dt.datetime, system: str, host: dict[str, Any] = CLEAR) -> dict[str, Any]:
        """The reading before a check of ``system``'s pair."""
        r = clock.decide_check(at, self.facts(), self.record, host, system)
        self.record += r.lines
        return r.printed

    def events(self, name: str) -> list[dict[str, Any]]:
        return [x for x in self.record if x.get("event") == name]

    def pair_lines(self) -> dict[str, str]:
        return {x["system"]: x["state"] for x in self.events("pair")}

    def close_round(self, committed: dt.datetime, label: str = "visible") -> None:
        self.round.append(
            {
                "utc": pins.utc_text(committed - H),
                "found": True,
                "file": label,
                "mtime_utc": pins.utc_text(committed - 2 * H),
                "w2_closed": False,
                "committed_utc": pins.utc_text(committed),
                "commit": "c" * 40,
            }
        )


def said(line: dict[str, Any]) -> tuple[str | None, str | None]:
    return line["decision"], line["system"]


# ---------------------------------------------------------------- the first allowed launch


def test_before_proof_filled_it_waits() -> None:
    run = Run(proof=None)
    assert said(run.next(T0)) == ("wait", None)
    assert "Proof filled" in run.next(T0)["why"]
    assert run.events("first_allowed_launch") == []


def test_a_proof_filled_later_than_now_is_not_read() -> None:
    run = Run(proof=T0 + H)
    assert said(run.next(T0)) == ("wait", None)


def test_the_host_check_holds_the_first_launch_and_each_wait_is_recorded() -> None:
    run = Run()
    assert said(run.next(T0, BUSY)) == ("wait", None)
    assert said(run.next(T0 + S, REFUSED)) == ("wait", None)
    hosts = run.events("host")
    assert [h["line"]["host"] for h in hosts] == ["found", "refused"]
    assert hosts[0]["line"]["patterns"] == ["round"]
    assert run.events("first_allowed_launch") == []
    assert said(run.next(T0 + 2 * S)) == ("launch", "rb")
    first = run.events("first_allowed_launch")
    assert len(first) == 1 and first[0]["utc"] == pins.utc_text(T0 + 2 * S)


def test_the_sheets_deadline_is_the_first_launch_and_a_later_yes_is_not_read() -> None:
    sheets = {"pt": ("filled", T0 - H), "he": ("not filled", T0 - H), "wi": ("filled", T0 + H)}
    run = Run(sheets=sheets)
    run.next(T0)
    assert run.events("first_allowed_launch")[0]["sheets"] == {
        "pt": "filled",
        "he": "not filled",
        "wi": "not filled",
        "ls": "not filled",
    }
    run.sheets["ls"] = ("filled", T0 + S)
    run.pairs["rb"] = "passed"
    assert said(run.next(T0 + 2 * H)) == ("launch", "pt")
    run.pairs["pt"] = "passed"
    assert said(run.next(T0 + 3 * H)) == ("skip", "he")
    assert said(run.next(T0 + 3 * H)) == ("skip", "wi")
    assert said(run.next(T0 + 3 * H)) == ("skip", "ls")
    assert said(run.next(T0 + 3 * H)) == ("stop", None)
    assert run.events("w1_end")[0]["why"] == "the order has ended"
    assert run.pair_lines() == {"he": "skipped", "wi": "skipped", "ls": "skipped"}


# ---------------------------------------------------------------- rule 9: the void


def test_no_first_launch_by_the_void_moment_voids_w1_only_after_it() -> None:
    run = Run(proof=None)
    run.next(pins.VOID_MOMENT)
    assert run.events("w1_void") == []
    run.next(pins.VOID_MOMENT + S)
    assert len(run.events("w1_void")) == 1
    run.next(pins.VOID_MOMENT + 2 * S)
    assert len(run.events("w1_void")) == 1


def test_a_first_launch_at_the_void_moment_exactly_is_not_void() -> None:
    run = Run()
    assert said(run.next(pins.VOID_MOMENT)) == ("launch", "rb")
    run.pairs["rb"] = "running"
    assert said(run.next(pins.VOID_MOMENT + H)) == ("launch", "rb")
    assert run.events("w1_void") == []


def test_a_first_launch_after_the_void_moment_waits_for_w2() -> None:
    run = Run()
    at = pins.VOID_MOMENT + S
    line = run.next(at)
    assert said(line) == ("wait", None) and "W2" in line["why"]
    assert len(run.events("w1_void")) == 1
    assert len(run.events("first_allowed_launch")) == 1
    run.close_round(dt.datetime(2026, 12, 11, 20, 0, tzinfo=UTC))
    assert said(run.next(dt.datetime(2026, 12, 11, 19, 59, tzinfo=UTC))) == ("wait", None)
    assert said(run.next(dt.datetime(2026, 12, 11, 20, 0, tzinfo=UTC))) == ("launch", "rb")
    assert run.events("w2_open")[0]["at"] == "2026-12-11T20:00:00Z"


# ---------------------------------------------------------------- rule 5: the latest launch


def test_a_pair_launches_with_exactly_five_hours_left() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "passed"
    assert said(run.next(pins.E1 - 5 * H)) == ("launch", "pt")


def test_under_five_hours_the_pair_and_every_later_one_are_not_run() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "passed"
    line = run.next(pins.E1 - 5 * H + S)
    assert said(line) == ("not run", "pt")
    assert run.pair_lines() == dict.fromkeys(("pt", "he", "wi", "ls"), "not run")
    assert said(run.next(pins.E1 - 4 * H)) == ("stop", None)


def test_rb_is_launched_however_little_is_left() -> None:
    run = Run()
    run.next(T0)
    assert said(run.next(pins.E1 - S)) == ("launch", "rb")


def test_a_launched_pairs_later_steps_run_until_the_window_ends() -> None:
    run = Run()
    run.next(T0)
    run.pairs.update(rb="passed", pt="running")
    assert said(run.next(pins.E1 - S)) == ("launch", "pt")


def test_the_host_check_holds_every_launch_and_resume() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    line = run.next(T0 + H, BUSY)
    assert said(line) == ("wait", "rb") and "rule 2" in line["why"]
    assert run.events("host")[-1]["mode"] == "next"


# ---------------------------------------------------------------- rules 3 and 6: E1


def test_during_a_turn_a_busy_host_is_recorded_and_never_stops_it() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    line = run.tick(T0 + H, BUSY)
    assert line["decision"] is None and line["system"] == "rb"
    assert run.events("host")[-1]["mode"] == "tick"
    assert run.events("decision")[-1]["decision"] == "launch"  # ticks add no decision line


def test_rb_running_at_e1_is_stopped_and_resumed_in_w2() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    assert run.tick(pins.E1 - S)["decision"] is None
    assert said(run.tick(pins.E1)) == ("stop", "rb")
    assert run.pair_lines() == {"rb": "held"}
    assert run.events("w1_end")[0]["at"] == pins.utc_text(pins.E1)
    assert said(run.next(pins.E1 + S)) == ("wait", None)
    assert clock.states(clock.read(pins.E1 + S, run.facts(), run.record, CLEAR, "states"), [])[
        "rb"
    ]["state"] == ("waiting")
    run.close_round(dt.datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    assert said(run.next(dt.datetime(2026, 12, 12, 9, 30, tzinfo=UTC))) == ("launch", "rb")
    run.pairs["rb"] = "passed"
    assert said(run.next(dt.datetime(2026, 12, 12, 12, 0, tzinfo=UTC))) == ("launch", "pt")


def test_another_pair_running_at_e1_is_cut_and_the_rest_are_not_run() -> None:
    run = Run()
    run.next(T0)
    run.pairs.update(rb="passed", pt="running")
    assert said(run.tick(pins.E1)) == ("stop", "pt")
    assert run.pair_lines() == {
        "pt": "cut",
        "he": "not run",
        "wi": "not run",
        "ls": "not run",
    }
    line = run.next(pins.E1 + S)
    assert said(line) == ("stop", None) and "W2 not used" in line["why"]


def test_the_runners_call_before_a_resume_at_e1_stops_too() -> None:
    run = Run()
    run.next(T0)
    run.pairs.update(rb="passed", pt="running")
    assert said(run.next(pins.E1)) == ("stop", "pt")


def test_the_clock_before_a_check_cuts_a_pair_the_window_has_ended() -> None:
    """Rule 5: cut before its set passes, a pair reads not measured even if a later check holds."""
    run = Run()
    run.next(T0)
    run.pairs.update(rb="passed", pt="running")
    line = run.check(pins.E1 - S, "pt", BUSY)
    assert said(line) == (None, "pt")  # a busy host is recorded, never waited on, before a check
    assert run.events("host")[-1]["mode"] == "check"
    assert said(run.check(pins.E1, "pt")) == ("stop", "pt")
    assert run.pair_lines()["pt"] == "cut"
    run.pairs["pt"] = "passed"  # the runner writes "passed" after a later check holds
    assert said(run.check(pins.E1 + S, "pt")) == ("stop", "pt")
    state = clock.states(clock.read(pins.E1 + S, run.facts(), run.record, CLEAR, "states"), [])
    assert state["pt"]["state"] == "cut"


def test_a_check_after_the_tick_cut_its_pair_is_stopped() -> None:
    """A pair the clock has already cut is never checked."""
    run = Run()
    run.next(T0)
    run.pairs.update(rb="passed", pt="running")
    assert said(run.tick(pins.E1)) == ("stop", "pt")
    line = run.check(pins.E1 + S, "pt")
    assert said(line) == ("stop", "pt") and "cut" in line["why"]


def test_rb_s_check_after_e1_waits_for_w2_and_never_cuts_it() -> None:
    """Rule 6: rb is never cut by the clock; its pending check is its first step in W2."""
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    assert said(run.check(pins.E1, "rb")) == ("stop", "rb")
    assert run.pair_lines() == {"rb": "held"}
    assert said(run.check(pins.E1 + H, "rb")) == ("stop", "rb")
    run.close_round(dt.datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    assert said(run.next(dt.datetime(2026, 12, 12, 9, 30, tzinfo=UTC))) == ("launch", "rb")
    assert said(run.check(dt.datetime(2026, 12, 12, 9, 40, tzinfo=UTC), "rb")) == (None, "rb")


def test_the_clock_before_a_check_at_w2s_close_cuts_a_pair_running_in_w2() -> None:
    """Rule 5 at W2's close: a non-rb pair running then is cut and its check is not run."""
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    run.tick(pins.E1)
    run.close_round(dt.datetime(2026, 12, 12, 9, 0, tzinfo=UTC))
    assert said(run.next(dt.datetime(2026, 12, 12, 9, 30, tzinfo=UTC))) == ("launch", "rb")
    run.pairs.update(rb="passed", pt="running")
    assert said(run.check(pins.W2_CLOSE - S, "pt")) == (None, "pt")
    assert said(run.check(pins.W2_CLOSE, "pt")) == ("stop", "pt")
    assert run.pair_lines()["pt"] == "cut"
    run.pairs["pt"] = "passed"
    assert said(run.check(pins.W2_CLOSE + S, "pt")) == ("stop", "pt")


def test_a_capped_rb_ends_its_pair_and_needs_no_w2() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "capped"
    assert said(run.next(T0 + H)) == ("launch", "pt")
    run.pairs["pt"] = "running"
    assert said(run.tick(pins.E1)) == ("stop", "pt")
    assert said(run.next(pins.E1 + S))[0] == "stop"


# ---------------------------------------------------------------- rule 7 and 8: W2


def test_w2_opens_at_the_commit_of_the_first_found_line_only() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    run.tick(pins.E1)
    run.round.append(
        {
            "utc": "2026-12-10T08:00:00Z",
            "found": False,
            "file": None,
            "mtime_utc": None,
            "w2_closed": False,
            "committed_utc": "2026-12-10T08:05:00Z",
            "commit": "c" * 40,
        }
    )
    assert said(run.next(dt.datetime(2026, 12, 10, 9, 0, tzinfo=UTC))) == ("wait", None)
    run.close_round(dt.datetime(2026, 12, 13, 10, 0, tzinfo=UTC))
    run.close_round(dt.datetime(2026, 12, 12, 10, 0, tzinfo=UTC), "held_out")
    assert said(run.next(dt.datetime(2026, 12, 12, 10, 0, tzinfo=UTC))) == ("launch", "rb")
    assert run.events("w2_open")[0]["file"] == "held_out"


def test_rule_5_in_w2_reads_w2s_close() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    run.tick(pins.E1)
    run.close_round(pins.W2_CLOSE - 10 * H)
    run.pairs["rb"] = "passed"
    assert said(run.next(pins.W2_CLOSE - 5 * H)) == ("launch", "pt")
    run.pairs["pt"] = "passed"
    assert said(run.next(pins.W2_CLOSE - 5 * H + S)) == ("not run", "he")


def test_a_round_closed_after_w2s_close_never_opens_it() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    run.tick(pins.E1)
    run.close_round(pins.W2_CLOSE)
    assert said(run.next(pins.W2_CLOSE - S)) == ("wait", None)
    line = run.next(pins.W2_CLOSE)
    assert said(line) == ("not run", "rb") and "registered, not run" in line["why"]
    assert run.events("w2_closed")[0]["opened"] is False
    assert run.pair_lines()["ls"] == "not run"


def test_rb_running_at_w2s_close_is_stopped_and_not_run() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    run.tick(pins.E1)
    run.close_round(dt.datetime(2026, 12, 12, 10, 0, tzinfo=UTC))
    run.next(dt.datetime(2026, 12, 12, 10, 0, tzinfo=UTC))
    assert run.tick(pins.W2_CLOSE - S)["decision"] is None
    line = run.tick(pins.W2_CLOSE)
    assert said(line) == ("stop", "rb") and "registered, not run" in line["why"]
    assert run.pair_lines()["rb"] == "not run"
    assert said(run.next(pins.W2_CLOSE + S)) == ("stop", None)


def test_another_pair_running_at_w2s_close_is_cut() -> None:
    run = Run()
    run.next(T0)
    run.pairs["rb"] = "running"
    run.tick(pins.E1)
    run.close_round(dt.datetime(2026, 12, 12, 10, 0, tzinfo=UTC))
    run.pairs.update(rb="passed", pt="running")
    assert said(run.tick(pins.W2_CLOSE)) == ("stop", "pt")
    assert run.pair_lines()["pt"] == "cut"
    assert run.pair_lines()["he"] == "not run"


def test_a_void_w1_whose_w2_never_opens_is_registered_not_run() -> None:
    run = Run(proof=None)
    run.next(pins.VOID_MOMENT + S)
    line = run.next(pins.W2_CLOSE)
    assert said(line) == ("not run", "rb")


def test_w2_is_not_used_when_rb_passed_in_w1() -> None:
    run = Run()
    run.next(T0)
    run.pairs.update(rb="passed", pt="passed", he="passed", wi="passed", ls="running")
    run.tick(pins.E1)
    run.close_round(dt.datetime(2026, 12, 12, 10, 0, tzinfo=UTC))
    assert said(run.next(dt.datetime(2026, 12, 12, 11, 0, tzinfo=UTC)))[0] == "stop"
    assert run.events("w2_open") == []


# ---------------------------------------------------------------- the files and the command line


def files(tmp_path: Path, host_procs: list[tuple[int, str]]) -> Path:
    (tmp_path / "commands.md").write_text(
        f"{hostcheck.BEGIN}\n```text\nround = <LAUNCHER:round>\n```\n{hostcheck.END}\n"
    )
    filled = json.dumps({"<LAUNCHER:round>": "/opt/jobs/round.sh"}).encode()
    (tmp_path / "filled.json").write_bytes(filled)
    fills = {
        "proof_filled_utc": "2026-12-07T09:00:00Z",
        "sheets": {
            s: {"decision": "filled", "utc": "2026-12-07T08:00:00Z"} for s in pins.NEW_SYSTEMS
        },
    }
    (tmp_path / "fills.json").write_text(json.dumps(fills))
    config = {
        "fills": "fills.json",
        "pairs": "pairs.json",
        "round_closed": "round_closed.jsonl",
        "record": "record.jsonl",
        "commands": "commands.md",
        "patterns": "filled.json",
        "patterns_sha256": pins.sha256_bytes(filled),
    }
    (tmp_path / "clock.json").write_text(json.dumps(config))
    return tmp_path / "clock.json"


def test_the_command_line_records_every_decision_and_never_rewrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = files(tmp_path, [])
    monkeypatch.setattr(hostcheck, "processes", lambda: [(9, "/bin/bash /opt/jobs/round.sh")])
    monkeypatch.setattr(pins, "now_utc", lambda: T0)
    assert clock.main(["next", "--config", str(config)]) == 1
    first = (tmp_path / "record.jsonl").read_text()
    monkeypatch.setattr(hostcheck, "processes", lambda: [(9, "/sbin/launchd")])
    assert clock.main(["next", "--config", str(config)]) == 0
    record = (tmp_path / "record.jsonl").read_text()
    assert record.startswith(first)
    lines = [json.loads(x) for x in record.splitlines()]
    assert [x["event"] for x in lines] == ["host", "decision", "first_allowed_launch", "decision"]
    printed = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [p["decision"] for p in printed] == ["wait", "launch"]
    assert "/opt/jobs" not in json.dumps(printed)
    (tmp_path / "pairs.json").write_text(
        json.dumps({"rb": {"state": "running", "utc": "2026-12-07T10:00:00Z"}})
    )
    assert clock.main(["states", "--config", str(config)]) == 1
    states = json.loads(capsys.readouterr().out)["pairs"]
    assert states["rb"] == {"state": "running", "since_utc": "2026-12-07T10:00:00Z"}
    assert states["pt"]["state"] == "waiting"


def test_the_ticker_stops_only_at_a_windows_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = files(tmp_path, [])
    monkeypatch.setattr(hostcheck, "processes", lambda: [(9, "/sbin/launchd")])
    monkeypatch.setattr(pins, "now_utc", lambda: T0)
    clock.main(["next", "--config", str(config)])
    (tmp_path / "pairs.json").write_text(json.dumps({"rb": {"state": "running"}}))
    tick = clock.ticker(config)
    assert tick() == ""
    monkeypatch.setattr(pins, "now_utc", lambda: pins.E1)
    assert tick() == "stop"
    (tmp_path / "pairs.json").write_text("not json")
    assert tick() == ""


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("fills.json", {"proof_filled_utc": "2026-12-07T09:00:00Z", "counts": 3}),
        ("fills.json", {"sheets": {"rb": {"decision": "filled", "utc": "2026-12-07T09:00:00Z"}}}),
        ("fills.json", {"sheets": {"pt": {"decision": "yes", "utc": "2026-12-07T09:00:00Z"}}}),
        ("fills.json", {"proof_filled_utc": "2026-12-07T09:00:00"}),
        ("pairs.json", {"rb": {"state": "cut"}}),
        ("pairs.json", {"xx": {"state": "running"}}),
        (
            "round_closed.jsonl",
            {
                "utc": "2026-12-10T08:00:00Z",
                "found": True,
                "file": "visible",
                "mtime_utc": "2026-12-10T07:00:00Z",
                "w2_closed": False,
                "committed_utc": "2026-12-10T08:05:00Z",
            },
        ),
    ],
)
def test_facts_of_another_form_are_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    body: dict[str, Any],
) -> None:
    config = files(tmp_path, [])
    monkeypatch.setattr(hostcheck, "processes", lambda: [])
    (tmp_path / name).write_text(json.dumps(body))
    assert clock.main(["next", "--config", str(config)]) == 2
    assert "refused" in capsys.readouterr().out


def test_the_command_line_before_a_check_exits_0_only_when_it_may_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``clock.py check --system``: 0 when the check may run, 1 on ``stop``, 2 with no system."""
    config = files(tmp_path, [])
    monkeypatch.setattr(hostcheck, "processes", lambda: [])
    monkeypatch.setattr(pins, "now_utc", lambda: T0)
    assert clock.main(["next", "--config", str(config)]) == 0
    (tmp_path / "pairs.json").write_text(
        json.dumps({"rb": {"state": "running", "utc": "2026-12-07T10:00:00Z"}})
    )
    assert clock.main(["check", "--config", str(config), "--system", "rb"]) == 0
    assert clock.main(["check", "--config", str(config)]) == 2
    monkeypatch.setattr(pins, "now_utc", lambda: pins.E1)
    assert clock.main(["check", "--config", str(config), "--system", "rb"]) == 1
    printed = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert printed[-1]["decision"] == "stop" and printed[-1]["system"] == "rb"


def test_the_config_names_exactly_its_files(tmp_path: Path) -> None:
    (tmp_path / "c.json").write_text(json.dumps({"fills": "f"}))
    with pytest.raises(pins.RefusedError):
        clock.load_config(tmp_path / "c.json")


def test_the_fixed_times_are_the_criterias() -> None:
    assert dt.datetime(2026, 12, 9, 17, 0, tzinfo=UTC) == pins.E1
    assert dt.datetime(2026, 12, 9, 2, 0, tzinfo=UTC) == pins.VOID_MOMENT
    assert dt.datetime(2026, 12, 14, 18, 0, tzinfo=UTC) == pins.W2_CLOSE
    assert pins.LATEST_LAUNCH == 5 * H
    assert pins.E1 - pins.VOID_MOMENT == pins.VOID_HOURS
    assert pins.ORDER == ("rb", "pt", "he", "wi", "ls")


def test_reading_the_states_writes_nothing_and_places_no_moment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = files(tmp_path, [])
    monkeypatch.setattr(pins, "now_utc", lambda: T0)

    def never() -> list[tuple[int, str]]:
        raise AssertionError("the states reading ran the host check")

    monkeypatch.setattr(hostcheck, "processes", never)
    assert clock.main(["states", "--config", str(config)]) == 1
    assert not (tmp_path / "record.jsonl").exists()
    states = json.loads(capsys.readouterr().out)["pairs"]
    assert {s["state"] for s in states.values()} == {"waiting"}
    (tmp_path / "record.jsonl").write_text('{"event": "decision", "utc": "x"}\n')
    before = (tmp_path / "record.jsonl").read_bytes()
    clock.main(["states", "--config", str(config)])
    assert (tmp_path / "record.jsonl").read_bytes() == before


def test_a_filled_pattern_file_of_another_digest_is_never_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = files(tmp_path, [])
    monkeypatch.setattr(hostcheck, "processes", lambda: [(9, "/sbin/launchd")])
    monkeypatch.setattr(pins, "now_utc", lambda: T0)
    (tmp_path / "filled.json").write_text('{"<LAUNCHER:round>": "/opt/jobs/other.sh"}')
    assert clock.main(["next", "--config", str(config)]) == 1
    assert json.loads(capsys.readouterr().out)["host"] == "refused"


def test_commands_md_reads_the_clock_before_every_check_and_w2_from_the_fills() -> None:
    """§13: the command sheet calls the clock before every check, as before every launch."""
    text = (HERE / "commands.md").read_text()
    pair = text[text.index("## 4. One pair") : text.index("## 5. The routes")]
    for kind in ("base", "revisions", "injections"):
        at = pair.index(f"checks.py {kind}")
        assert "clock.py check" in pair[max(0, at - 160) : at], kind
    assert '"round_closed": "fills/round_closed.jsonl"' in text
    assert "fills.py\nround-closed" in text or "fills.py round-closed" in text
