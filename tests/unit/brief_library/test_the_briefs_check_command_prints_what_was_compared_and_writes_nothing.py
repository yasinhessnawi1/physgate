"""``physgate briefs check`` says what it compared, who confirmed the sheet, and no more.

It opens no file in a folder named as a tier store's, exits 0 whatever the answers are when the
files are sound, and writes nothing.
"""

from __future__ import annotations

import hashlib
import json
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from library_files import BRIEF, CONFIRMED, SHEET, VALUES, changed

from physgate.brief_library import cli as brief_library_cli
from physgate.cli import main

SOUND = ["briefs", "check", str(BRIEF), "--sheet", str(SHEET)]


def _confirm(entry: dict[str, str], confirmations: dict[str, Any]) -> None:
    confirmations["confirmed"].append(entry)


def test_the_table_opens_with_what_it_is_and_lists_the_worst_first(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([*SOUND, "--values", str(VALUES), "--confirmed", str(CONFIRMED)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == (
        "Compares recorded numbers with written limits. Nothing was built or tested."
    )
    assert "not confirmed by a person" in lines[1]
    assert "does not mean the criterion is met" in lines[2]
    assert lines[4] == (
        "31 criteria: 1 not met, 2 records disagree, 18 not shown, 2 given, "
        "8 number within limit (1 of these on an assumed value)"
    )
    rows = [line for line in lines if line.startswith("criterion ")]
    assert len(rows) == 31
    assert [row.split(":")[0] for row in rows[:3]] == ["criterion 7", "criterion 8", "criterion 15"]
    assert not [row for row in rows if row.split(": ")[1].startswith("met")]
    # A recorded condition is printed beside its value and drops nothing.
    assert [line for line in lines if "0.214 N*m" in line and "outside the control profile" in line]
    assert [line for line in lines if line.startswith("notice: clause 13b")]


def test_the_same_is_given_as_data(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*SOUND, "--values", str(VALUES), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["sound"] is True
    assert found["confirmed_by_a_person"] is False
    assert "Nothing was built or tested" in found["statement"]
    said = {one["number"]: one["answer"] for one in found["criteria"]}
    assert (said["7"], said["6"]) == ("not met", "number within limit")
    pan = found["criteria"][6]["clauses"][0]["instances"][0]
    assert (pan["name"], pan["lines"][0]["for"]) == ("pan", ["pan"])


def test_a_sheet_is_confirmed_only_by_its_own_digest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for digest, said in (
        (hashlib.sha256(SHEET.read_bytes()).hexdigest(), "The sheet is confirmed by a person."),
        ("0" * 64, "The sheet is not confirmed by a person"),
    ):
        entry = {"sheet_sha256": digest, "by": "a person", "on": "2026-12-28"}
        listed = tmp_path / "confirmed.json"
        listed.write_bytes(changed(CONFIRMED, partial(_confirm, entry)))
        assert main([*SOUND, "--confirmed", str(listed)]) == 0
        assert capsys.readouterr().out.startswith(said)


def test_a_brief_alone_is_held_to_its_form(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["briefs", "check", str(BRIEF)]) == 0
    assert "has the form" in capsys.readouterr().out
    bad = tmp_path / "bad.md"
    bad.write_text("no title\n", encoding="utf-8")
    assert main(["briefs", "check", str(bad)]) == 1
    assert "refused: the first line is the brief's title" in capsys.readouterr().out


def test_a_file_that_is_not_sound_is_refused_with_no_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    values = tmp_path / "values.json"
    values.write_bytes(changed(VALUES, lambda v: v["values"][0].update(clause="7z")))
    assert main([*SOUND, "--values", str(values)]) == 1
    out = capsys.readouterr().out
    assert "refused: value 1 (clause 7z)" in out
    assert "criterion" not in out
    assert main([*SOUND, "--values", str(tmp_path / "none.json")]) == 1
    assert "is not a file" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["x" * 300, "x/" * 2_500])
@pytest.mark.parametrize("place", ["brief", "--sheet", "--values", "--confirmed"])
def test_a_path_the_system_cannot_look_up_is_refused_without_a_crash(
    place: str, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["briefs", "check", name] if place == "brief" else [*SOUND, place, name]
    assert main(argv) == 1
    assert "refused: " in capsys.readouterr().out


@pytest.mark.parametrize("option", ["--values", "--confirmed"])
def test_an_option_that_needs_a_sheet_is_refused_without_one(option: str) -> None:
    assert main(["briefs", "check", str(BRIEF), option, str(VALUES)]) == 2


@pytest.mark.parametrize("place", ["brief", "--sheet", "--values", "--confirmed"])
def test_a_path_in_a_folder_named_as_a_tier_store_s_is_refused_before_it_is_opened(
    place: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    inside = tmp_path / "validation" / "file"
    inside.parent.mkdir()
    inside.write_text("never read", encoding="utf-8")
    opened: list[Path] = []
    real = Path.open

    def recorded(self: Path, *args: object, **kwargs: object) -> object:
        opened.append(self)
        return real(self, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(Path, "open", recorded)
    options = {"--sheet": SHEET, "--values": VALUES, "--confirmed": CONFIRMED}
    argv = ["briefs", "check", str(inside if place == "brief" else BRIEF)]
    for option, path in options.items():
        argv += [option, str(inside if place == option else path)]
    assert main(argv) == 1
    assert "is not opened" in capsys.readouterr().out
    assert inside not in opened


def test_the_command_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    before = {path: path.read_bytes() for path in (BRIEF, SHEET, VALUES, CONFIRMED)}
    assert main([*SOUND, "--values", str(VALUES), "--confirmed", str(CONFIRMED)]) == 0
    assert list(tmp_path.iterdir()) == []
    assert {path: path.read_bytes() for path in before} == before


def test_the_help_says_what_the_check_cannot_see() -> None:
    assert "cannot see a limit written in words" in brief_library_cli.DESCRIPTION
