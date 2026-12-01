"""The manual assembles from a run's records into one document with parts, drawings and wiring.

End to end on the fixture folder, through the command a person runs: one Markdown document that
says on its first page it is assembled by rule and not validated by a build, then the parts list
with the bill-of-materials check's verdicts, each drawing by reference to its SVG, the wiring as
a connection table, the assembly order the close-outs state and each component's notes; and a
record naming every input the folder holds.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from manual_helpers import (
    BATTERY,
    FIXTURE,
    FIXTURE_FILES,
    SECTIONS,
    copy_fixture,
    edit_json,
    manual_of,
    section,
)
from parts_bom_fixture import EVENT_LOG

from physgate.build.manual.record import STATEMENT, load_record

#: A text that would start a section and a list of its own if its line breaks reached the page.
BREAKING = "x\n\n## Assembly order\n\n- do this first"


def test_the_fixture_s_event_log_is_the_shared_parts_fixture_run() -> None:
    # The manual's rows read the same synthetic run as the parts and bill-of-materials rows.
    assert (FIXTURE / "events.jsonl").read_bytes() == EVENT_LOG


def test_the_command_writes_one_document_and_its_record_and_says_where(tmp_path: Path) -> None:
    out = tmp_path / "out"
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "physgate.build.manual",
            "assemble",
            str(FIXTURE),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert (done.returncode, done.stderr) == (0, "")
    assert json.loads(done.stdout) == {"manual": "manual.md", "record": "manual.inputs.json"}
    assert sorted(p.name for p in out.iterdir()) == ["manual.inputs.json", "manual.md"]


def test_the_first_page_says_it_is_assembled_by_rule_and_not_validated_by_a_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manual = manual_of(FIXTURE, tmp_path / "out", capsys)
    first = manual.split("\n## ", 1)[0]
    assert manual.startswith("# Assembly manual\n\n**" + STATEMENT + "**\n")
    assert "not been validated by a build" in first
    assert "run run-1" in first


def test_every_section_is_there_once_in_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manual = manual_of(FIXTURE, tmp_path / "out", capsys)
    places = [manual.index(f"\n{heading}\n") for heading in SECTIONS]
    assert places == sorted(places)
    assert all(manual.count(f"\n{heading}\n") == 1 for heading in SECTIONS)


def test_the_parts_list_carries_each_component_s_decision_and_the_check_s_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = section(manual_of(FIXTURE, tmp_path / "out", capsys), "## Parts list")
    assert (
        "| electrical.wheel\\_encoder | Wheel encoder | electrical | to buy | passes "
        "| none stated |" in parts
    )
    assert (
        "| electrical.motor\\_driver | Motor driver board | electrical | a person has it "
        "| not checked" in parts
    )
    assert (
        "| electrical.battery\\_pack | Battery pack | electrical | a person makes it | not checked"
        in parts
    )
    assert (
        "| mechanical.chassis\\_plate | Chassis plate | mechanical | a person has it | not checked"
        in parts
    )
    assert "| plate |" in parts
    assert "Check of electrical.wheel\\_encoder: passes." in parts
    assert "- lead time: met: 10 d to Norway is within the four-week limit" in parts
    assert "example fixture" in parts
    assert "Quantities needed: as stated by the fixture's operator." in parts


def test_without_quantities_the_part_to_buy_cannot_pass_and_the_list_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    (folder / "quantities.json").unlink()
    parts = section(manual_of(folder, tmp_path / "out", capsys), "## Parts list")
    assert "| to buy | incomplete |" in parts
    assert "Quantities needed: none stated" in parts


def test_the_drawing_is_given_by_reference_to_its_svg(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drawings = section(manual_of(FIXTURE, tmp_path / "out", capsys), "## Drawings")
    svg = (FIXTURE / "drawings/plate/plate.svg").read_bytes()
    assert "### Drawing plate, of mechanical.chassis\\_plate" in drawings
    assert (
        f"- SVG: drawings/plate/plate.svg, {len(svg)} bytes, "
        f"sha256 {hashlib.sha256(svg).hexdigest()}" in drawings
    )
    assert "<svg" not in drawings


def test_the_wiring_is_a_connection_table_of_every_net(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wiring = section(manual_of(FIXTURE, tmp_path / "out", capsys), "## Wiring")
    assert "### Netlist board, of electrical.motor\\_driver" in wiring
    rows = [line for line in wiring.splitlines() if line.startswith("| ") and "---" not in line]
    assert rows == [
        "| Net | Connects |",
        "| /ENC\\_A | J2 pin 1 |",
        "| /ENC\\_B | J2 pin 2 |",
        "| /VIN | J1 pin 1; U1 pin 6 (VM) |",
        "| GND | J1 pin 2; J2 pin 4; U1 pin 8 (GND) |",
    ]


def test_the_order_is_staged_from_the_steps_the_close_outs_say_follow_others(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    order = section(manual_of(FIXTURE, tmp_path / "out", capsys), "## Assembly order")
    stage = {name: order.index(f"### Stage {name}") for name in ("1", "2", "3")}
    assert stage["1"] < order.index("- mount-plate,") < stage["2"]
    assert stage["2"] < order.index("- fit-driver,") < stage["3"]
    assert stage["2"] < order.index("- fit-encoder,") < stage["3"]
    assert stage["3"] < order.index(
        "- wire-encoder, of electrical.motor\\_driver (after fit-driver, fit-encoder)"
    )
    assert "For electrical.battery\\_pack: order not stated by the design." in order


def test_each_component_s_notes_are_given_and_a_component_with_none_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    notes = section(manual_of(FIXTURE, tmp_path / "out", capsys), "## Notes per component")
    assert "- Supply up to 12 V on J1; the driver's stall current is 30 A." in notes
    assert "### electrical.wheel\\_encoder, Wheel encoder\n\nNo note stated." in notes


def test_the_record_names_every_input_the_folder_holds_by_size_and_sha256(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    manual = manual_of(FIXTURE, out, capsys).encode()
    record = load_record(out / "manual.inputs.json")
    held = sorted(str(p.relative_to(FIXTURE)) for p in FIXTURE.rglob("*") if p.is_file())
    assert held == sorted(FIXTURE_FILES)
    assert {one.file: one.role for one in record.inputs} == FIXTURE_FILES
    for one in record.inputs:
        data = (FIXTURE / one.file).read_bytes()
        assert (one.size.value, one.sha256) == (len(data), hashlib.sha256(data).hexdigest())
    assert record.manual.sha256 == hashlib.sha256(manual).hexdigest()
    assert record.statement == STATEMENT


def test_a_record_s_text_is_shown_as_written_and_never_as_markup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    note = "Use the *red* lead | not <b>the</b> [black](x) one & `tick` #1"
    edit_json(folder / BATTERY, lambda d: d.update(notes=[note]))
    notes = section(manual_of(folder, tmp_path / "out", capsys), "## Notes per component")
    assert (
        "- Use the \\*red\\* lead \\| not \\<b\\>the\\</b\\> \\[black\\]\\(x\\) one \\& "
        "\\`tick\\` \\#1"
    ) in notes


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("see http://evil.example/a now", "see http:\\/\\/evil.example/a now"),
        ("see HTTPS://evil.example", "see HTTPS:\\/\\/evil.example"),
        ("at www.evil.example or WWW.evil.example", "at www\\.evil.example or WWW\\.evil.example"),
        ("ftp://host and x://y", "ftp:\\/\\/host and x:\\/\\/y"),
    ],
    ids=["http", "https in capitals", "a bare host name", "any scheme"],
)
def test_a_bare_address_in_a_record_s_text_is_shown_as_written_and_is_no_link(
    written: str, shown: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    edit_json(folder / BATTERY, lambda d: d.update(notes=[written]))
    notes = section(manual_of(folder, tmp_path / "out", capsys), "## Notes per component")
    assert f"- {shown}\n" in notes + "\n"
    assert "://" not in notes and "www." not in notes.lower()


@pytest.mark.parametrize(
    "mark",
    ["\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069",
     "\u200e", "\u200f", "\u061c"],
    ids=lambda mark: f"U+{ord(mark):04X}",
)  # fmt: skip
def test_a_mark_that_turns_the_direction_of_text_never_reaches_the_document(
    mark: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = copy_fixture(tmp_path / "in")
    edit_json(folder / BATTERY, lambda d: d.update(notes=[f"fit the {mark}dael der{mark} first"]))
    manual = manual_of(folder, tmp_path / "out", capsys)
    assert mark not in manual
    assert "- fit the  dael der  first" in section(manual, "## Notes per component")


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("price_sheet.json", lambda d: d["header"].update(statement=BREAKING)),
        ("quantities.json", lambda d: d.update(stated_by=BREAKING)),
    ],
)
def test_a_line_break_in_a_record_s_text_starts_no_heading_or_list_of_its_own(
    name: str,
    change: Callable[[Any], None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = copy_fixture(tmp_path / "in")
    edit_json(folder / name, change)
    manual = manual_of(folder, tmp_path / "out", capsys)
    assert manual.count("\n## Assembly order\n") == 1
    assert "\n- do this first" not in manual
    assert "x  \\#\\# Assembly order  - do this first" in section(manual, "## Parts list")
