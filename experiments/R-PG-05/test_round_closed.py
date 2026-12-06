"""Tests of round_closed.py (CRITERIA.md §2.6 rule 7), on invented round folders.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_round_closed.py``.

Every report and second-application file here is written by the test. The layout is held to
R-ROLE-01's own ``launch.py``: its cells' places and its designs' place are asked of it.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pins  # noqa: E402
import round_closed as rc  # noqa: E402

NOW = dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC)
FILE_TIME = dt.datetime(2026, 12, 12, 8, 15, 30, tzinfo=dt.UTC)


def launch_module() -> Any:  # noqa: ANN401 - a module
    pins.use_checkout_src()
    path = pins.REPO / "scripts" / "experiment" / "r_role_01" / "launch.py"
    return pins.load_by_path("r_role_01_launch_for_rpg05", path)


def test_the_layout_is_the_launchs_own(tmp_path: Path) -> None:
    launch = launch_module()
    assert launch.LAUNCH_PLACE == rc.LAUNCH_PLACE
    assert launch.ROLE == rc.ROLE
    assert launch.RULE_TWO == rc.RULE_TWO
    base, store = tmp_path / "base", tmp_path / "store"
    fills = launch.Fills(experiment="R-ROLE-01", base=base, store=store)
    where = rc.places(base, store)
    for name, tier in ((rc.VISIBLE, "visible"), (rc.HELD_OUT, "held_out")):
        cell = launch._launch(fills, None, launch.Cell(name, tier, 1, 1), print)
        assert cell.files() / rc.REPORT == where[name]
    assert launch.designs_place(fills) / rc.RULE_TWO == where[rc.RULE_TWO]
    source = (pins.REPO / "scripts/experiment/r_role_01/launch.py").read_text()
    assert 'Cell("visible", "visible",' in source
    assert source.count('Cell("held_out", "held_out",') >= 2
    assert 'report = files / "report.md"' in source
    rule = launch.RuleTwo(m_h=1.0, m_r=1.0, l_1=0.5, plan="nothing")
    path = where[rc.RULE_TWO]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rule.model_dump_json() + "\n")
    assert rc.plan_of(path) == "nothing"


def write(path: Path, text: str = "x", at: dt.datetime = FILE_TIME) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (at.timestamp(), at.timestamp()))
    return path


def rule_two(where: dict[str, Path], plan: str) -> None:
    write(where[rc.RULE_TWO], json.dumps({"m_h": 1.0, "m_r": 2.0, "l_1": 3.0, "plan": plan}))


@pytest.fixture
def round_(tmp_path: Path) -> tuple[Path, Path, dict[str, Path]]:
    base, store = tmp_path / "base", tmp_path / "store"
    return base, store, rc.places(base, store)


def test_nothing_written_is_not_found(round_: tuple[Path, Path, dict[str, Path]]) -> None:
    base, store, _ = round_
    assert rc.reading(base, store, NOW) == {
        "utc": "2026-12-12T09:00:00Z",
        "found": False,
        "file": None,
        "mtime_utc": None,
        "w2_closed": False,
    }


def test_the_visible_report_closes_the_round_by_its_time_alone(
    round_: tuple[Path, Path, dict[str, Path]],
) -> None:
    base, store, where = round_
    report = write(where[rc.VISIBLE])
    report.chmod(0)  # never opened: an unreadable report is read as well as any
    try:
        line = rc.reading(base, store, NOW)
    finally:
        report.chmod(0o600)
    assert line["found"] is True and line["file"] == "visible"
    assert line["mtime_utc"] == "2026-12-12T08:15:30Z"


def test_the_second_application_is_not_read_when_the_visible_report_exists(
    round_: tuple[Path, Path, dict[str, Path]], monkeypatch: pytest.MonkeyPatch
) -> None:
    base, store, where = round_
    write(where[rc.VISIBLE])

    def never(_: Path) -> str:
        raise AssertionError("rule_two.json read")

    monkeypatch.setattr(rc, "plan_of", never)
    assert rc.reading(base, store, NOW)["file"] == "visible"


@pytest.mark.parametrize(
    ("plan", "found"),
    [("nothing", True), ("both", False), ("both_one", False), ("visible_one", False)],
)
def test_the_held_out_report_closes_it_only_under_the_plan_nothing(
    round_: tuple[Path, Path, dict[str, Path]], plan: str, found: bool
) -> None:
    base, store, where = round_
    write(where[rc.HELD_OUT])
    rule_two(where, plan)
    line = rc.reading(base, store, NOW)
    assert line["found"] is found
    assert line["file"] == ("held_out" if found else None)


def test_the_plan_nothing_without_the_held_out_report_is_not_found(
    round_: tuple[Path, Path, dict[str, Path]],
) -> None:
    base, store, where = round_
    rule_two(where, "nothing")
    assert rc.reading(base, store, NOW)["found"] is False


@pytest.mark.parametrize("text", ["not json", "[]", '{"plan": 3}', '{"m_h": 1}', ""])
def test_a_second_application_that_does_not_read_does_not_close_it(
    round_: tuple[Path, Path, dict[str, Path]], text: str
) -> None:
    base, store, where = round_
    write(where[rc.HELD_OUT])
    write(where[rc.RULE_TWO], text)
    assert rc.reading(base, store, NOW)["found"] is False


def test_only_the_field_plan_is_taken(round_: tuple[Path, Path, dict[str, Path]]) -> None:
    _, _, where = round_
    write(where[rc.RULE_TWO], json.dumps({"plan": "nothing", "m_h": "anything", "x": [1]}))
    assert rc.plan_of(where[rc.RULE_TWO]) == "nothing"


def test_a_report_that_is_not_a_regular_file_is_not_found(
    round_: tuple[Path, Path, dict[str, Path]], tmp_path: Path
) -> None:
    base, store, where = round_
    where[rc.VISIBLE].mkdir(parents=True)
    assert rc.reading(base, store, NOW)["found"] is False
    elsewhere = write(tmp_path / "elsewhere.md")
    where[rc.HELD_OUT].parent.mkdir(parents=True)
    where[rc.HELD_OUT].symlink_to(elsewhere)
    rule_two(where, "nothing")
    assert rc.reading(base, store, NOW)["found"] is False


def test_a_shakedown_report_never_closes_the_round(
    round_: tuple[Path, Path, dict[str, Path]],
) -> None:
    base, store, _ = round_
    write(base / "launch" / "shakedown_visible" / "report.md")
    assert rc.reading(base, store, NOW)["found"] is False


def test_the_line_says_when_w2_has_closed(round_: tuple[Path, Path, dict[str, Path]]) -> None:
    base, store, _ = round_
    assert rc.reading(base, store, pins.W2_CLOSE)["w2_closed"] is True
    before = pins.W2_CLOSE - dt.timedelta(seconds=1)
    assert rc.reading(base, store, before)["w2_closed"] is False


def test_the_printed_line_names_no_path(
    round_: tuple[Path, Path, dict[str, Path]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base, store, where = round_
    write(where[rc.VISIBLE])
    assert rc.main(["--base", str(base), "--store", str(store)]) == 0
    printed = capsys.readouterr().out
    assert str(tmp_path) not in printed and "report.md" not in printed
    assert json.loads(printed)["file"] == "visible"


def committed(found: bool, at: str, label: str | None = "visible") -> dict[str, Any]:
    return {
        "utc": at,
        "found": found,
        "file": label if found else None,
        "mtime_utc": "2026-12-12T08:15:30Z" if found else None,
        "w2_closed": False,
        "committed_utc": at,
        "commit": "c" * 40,
    }


def test_the_first_found_line_is_the_earliest_commit() -> None:
    lines = [
        committed(False, "2026-12-12T07:00:00Z"),
        committed(True, "2026-12-12T10:00:00Z"),
        committed(True, "2026-12-12T09:00:00Z", "held_out"),
    ]
    first = rc.first_found(lines)
    assert first is not None and first["committed_utc"] == "2026-12-12T09:00:00Z"
    assert rc.first_found([committed(False, "2026-12-12T07:00:00Z")]) is None


@pytest.mark.parametrize(
    "line",
    [
        {**committed(True, "2026-12-12T09:00:00Z"), "file": "elsewhere"},
        {**committed(True, "2026-12-12T09:00:00Z"), "file": None},
        {**committed(False, "2026-12-12T09:00:00Z"), "file": "visible"},
        {k: v for k, v in committed(True, "2026-12-12T09:00:00Z").items() if k != "committed_utc"},
        {k: v for k, v in committed(True, "2026-12-12T09:00:00Z").items() if k != "commit"},
        {**committed(True, "2026-12-12T09:00:00Z"), "commit": "by hand"},
        {**committed(True, "2026-12-12T09:00:00Z"), "committed_utc": "2026-12-12T09:00:00"},
        {**committed(True, "2026-12-12T09:00:00Z"), "extra": 1},
        ["not", "an", "object"],
    ],
)
def test_a_committed_line_of_another_form_is_refused(line: object) -> None:
    with pytest.raises((pins.RefusedError, ValueError)):
        rc.first_found([line])  # type: ignore[list-item]
