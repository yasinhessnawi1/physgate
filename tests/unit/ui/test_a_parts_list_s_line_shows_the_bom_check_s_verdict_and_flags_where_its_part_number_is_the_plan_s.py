"""A parts list's line shows the BOM check's verdict and flags where its part number is the plan's.

The bill-of-materials check keys on a plan node id, which a parts list's line does not hold.
What both can hold is the maker's part number: the plan gives one to a component, and a parts
list may record one in a column. A line of the list is joined to a line of the check when its
cell under that column is, character for character, the part number of exactly one line of the
check. The verdict, the region and the import VAT and customs flags shown are the check's own,
and every answer says they are example prices.

The run here is the shared parts fixture's log, with the plan's count and part number given to
its one part to find, and the wiring module's real files planted in its merged work. The routes
are asked over a live server on loopback. The server reads one sheet, the example fixture
committed with the check; a row that needs a verdict the fixture's node id does not have in it
puts a sheet of its own where the server loads that one, and one row holds that the sheet read
by default is the committed one. Everything is a read: no file changes.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from parts_bom_fixture import LINES
from ui_design_files_rig import CIRCUIT, WIRING, plant_modules
from ui_rig import RECORDER, Live, context_over, fake_ui, serving, write_run

from physgate.build.bom.check import Line, check_lines, check_log
from physgate.build.bom.sheet import EXAMPLE_SHEET, Count, Sheet
from physgate.orchestrator.events import parse_events
from physgate.ui import design_files
from physgate.ui.table import ROUTES

RUN = "run-1"
#: The one part the fixture's person left to find, and the part number these rows give it.
ENCODER = "electrical.wheel_encoder"
NUMBER = "AS5600-ASOM"
HEADER = '"Reference","Value","MPN","Quantity"\n'
ROW = f'"U1","encoder","{NUMBER}","2"\n'
EXAMPLE = {"kind": "example"}
LATE = {"value": 6, "unit": "week", "scope": "norway", "source": EXAMPLE}


def _log(
    *, planned: bool = True, part_number: str | None = NUMBER, until: str | None = None
) -> bytes:
    """The fixture's log; with ``planned``, its plan counts and names the part to find.

    Without it the log is the fixture's own, recorded before plans counted. ``until`` cuts it
    before the first line of that kind.
    """
    lines = [copy.deepcopy(dict(one)) for one in LINES]
    kinds = [one["kind"] for one in lines]
    if until is not None:
        lines = lines[: kinds.index(until)]
    if planned:
        for component in lines[kinds.index("decomposed")]["components"]:
            component["quantity"] = {"value": 1, "unit": "1"}
            if component["node"] == ENCODER:
                component["quantity"] = {"value": 2, "unit": "1"}
                if part_number is not None:
                    component["part_number"] = part_number
    return b"".join(json.dumps(one).encode() + b"\n" for one in lines)


def _sheet(
    *, region: str | None = "eea", number: str | None = NUMBER, node: str = ENCODER, **facts: Any
) -> Sheet:  # noqa: ANN401
    """A sheet with one entry for the part to find: every fact met, unless a row says otherwise."""
    held: dict[str, Any] = {
        "availability": {"status": "in_stock", "source": EXAMPLE},
        "unit_price": {"value": 12.5, "unit": "NOK", "source": EXAMPLE},
        "minimum_order_quantity": {"value": 1, "unit": "1", "source": EXAMPLE},
        "order_multiple": {"value": 1, "unit": "1", "source": EXAMPLE},
        "lead_time_to_norway": {"value": 7, "unit": "d", "scope": "norway", "source": EXAMPLE},
    }
    held.update(facts)
    entry: dict[str, Any] = {
        "answers": [node],
        "description": "a part for the rows",
        "maker": {"value": "A maker", "source": EXAMPLE},
        "maker_part_number": None if number is None else {"value": number, "source": EXAMPLE},
        "facts": held,
    }
    if region is not None:
        entry["region"] = {"value": region, "source": EXAMPLE}
    data = {
        "header": {
            "kind": "example fixture",
            "statement": "An example sheet for these rows, not live distributor data.",
            "written_for": "the rows' own node ids",
            "written_on": "2026-12-01",
        },
        "entries": [entry],
    }
    return Sheet.model_validate_json(json.dumps(data))


def _use(monkeypatch: pytest.MonkeyPatch, sheet: Sheet) -> Sheet:
    """Put ``sheet`` where the server loads its one sheet."""
    monkeypatch.setattr(design_files, "_example_sheet", lambda: sheet)
    return sheet


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    run = tmp_path / "root" / RUN
    write_run(run, RUN)
    (run / "events.jsonl").write_bytes(_log())
    return run


@pytest.fixture
def csv_file(run_dir: Path) -> Path:
    """The wiring module's parts list, in the run's merged work, with a part-number column."""
    path = plant_modules(run_dir)[WIRING].folder / "exports" / f"{CIRCUIT}.csv"
    path.with_name(path.name + ".as-made").write_bytes(path.read_bytes())
    path.write_text(HEADER + ROW)
    return path


@pytest.fixture
def live(tmp_path: Path, run_dir: Path, csv_file: Path) -> Iterator[Live]:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        yield server


def _parts(live: Live) -> dict[str, Any]:
    listed = live.request("GET", f"/api/runs/0/{RUN}/design-files")
    assert listed[0] == 200, listed
    (wiring,) = [m for m in json.loads(listed[2])["modules"] if m["circuits"]]
    status, _, body = live.request("GET", f"/api/runs/0/{RUN}/design-files/{wiring['subtask']}")
    assert status == 200, body[:300]
    (circuit,) = json.loads(body)["circuits"]
    assert circuit["parts_list"]["state"] == "read", circuit["parts_list"]
    return dict(circuit["parts_list"])


def _bom(live: Live) -> dict[str, Any]:
    return dict(_parts(live)["bill_of_materials"])


def _files(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# --- a row joined by its part number -----------------------------------------------------------


def test_a_row_whose_part_number_is_the_plan_s_shows_that_line_s_verdict_region_and_flags(
    live: Live, csv_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    csv_file.write_text(
        HEADER + ROW + '"C1","10u","GRM21BR61A106KE19L","1"\n"J1","header","","1"\n'
    )
    bom = _bom(live)
    assert bom["state"] == "joined" and bom["reason"] == design_files.BOM_KEY
    matched, no_line, no_number = bom["rows"]
    assert matched == {
        "state": "matched",
        "line": {
            "node": ENCODER,
            "label": "Wheel encoder",
            "part_number": NUMBER,
            "verdict": "passes",
            "ships_from": "eea",
            "import_vat": "flagged",
            "customs": "not flagged",
            "failed": [],
            "compared_with_sheet": "same",
        },
    }
    # A part number no line of the check carries, and a row with none, each say which.
    assert no_line == {"state": "no_line", "line": None}
    assert no_number == {"state": "no_part_number", "line": None}
    assert bom["unmatched"] == [] and bom["lines_total"] == 1


def test_a_row_of_a_failing_line_shows_that_it_fails_the_failing_fact_and_both_flags(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet(region="non_eea", lead_time_to_norway=LATE))
    (row,) = _bom(live)["rows"]
    assert row["state"] == "matched"
    assert row["line"]["verdict"] == "fails"
    assert row["line"]["failed"] == ["6 week to Norway is above the four-week limit"]
    assert (row["line"]["ships_from"], row["line"]["import_vat"], row["line"]["customs"]) == (
        "non_eea",
        "flagged",
        "flagged",
    )


def test_a_row_whose_sheet_entry_states_no_part_number_says_the_number_was_not_compared(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The sheet's entry for the node states no part number: its figures are the node's, and the
    # plan's number was compared with nothing. The row says so beside the verdict.
    _use(monkeypatch, _sheet(number=None, lead_time_to_norway=LATE))
    (row,) = _bom(live)["rows"]
    assert row["state"] == "matched"
    assert (row["line"]["part_number"], row["line"]["verdict"]) == (NUMBER, "fails")
    assert row["line"]["compared_with_sheet"] == "sheet names none"


@pytest.mark.parametrize(
    ("region", "flags"),
    [
        ("norway", ("norway", "not flagged", "not flagged", "passes")),
        ("eea", ("eea", "flagged", "not flagged", "passes")),
        ("non_eea", ("non_eea", "flagged", "flagged", "passes")),
        ("unknown", ("unknown", "unknown", "unknown", "incomplete")),
        (None, ("unknown", "unknown", "unknown", "incomplete")),
    ],
    ids=["norway", "eea", "non_eea", "unknown", "not_stated"],
)
def test_the_flags_shown_are_the_check_s_by_the_region_and_an_unknown_region_is_never_cleared(
    live: Live, monkeypatch: pytest.MonkeyPatch, region: str | None, flags: tuple[str, ...]
) -> None:
    _use(monkeypatch, _sheet(region=region))
    (row,) = _bom(live)["rows"]
    line = row["line"]
    assert (line["ships_from"], line["import_vat"], line["customs"], line["verdict"]) == flags


def test_the_verdict_shown_is_the_check_s_own_for_the_run_s_log_and_the_sheet(
    live: Live, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sheet = _use(monkeypatch, _sheet(region="non_eea", lead_time_to_norway=LATE))
    (row,) = _bom(live)["rows"]
    log = parse_events((run_dir / "events.jsonl").read_bytes(), log="rows")
    (own,) = check_log(log, sheet)
    assert row["line"]["verdict"] == own.verdict == "fails"
    assert (row["line"]["ships_from"], row["line"]["import_vat"], row["line"]["customs"]) == (
        own.border.region,
        own.border.import_vat,
        own.border.customs,
    )


def test_every_answer_with_a_verdict_is_labelled_example_prices_and_says_how_it_is_keyed(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    bom = _bom(live)
    assert bom["label"] == "example prices" == design_files.EXAMPLE_PRICES
    assert bom["label_means"] == design_files.EXAMPLE_PRICES_MEAN
    assert "not live distributor data" in bom["label_means"]
    assert "nothing is ordered" in bom["label_means"]
    assert bom["key"] == design_files.BOM_KEY and "maker's part number" in bom["key"]
    assert "exactly as written" in bom["key"]


@pytest.mark.parametrize(
    "cell",
    [NUMBER + " ", " " + NUMBER, NUMBER + "A", NUMBER[:-1], NUMBER.lower(), NUMBER + "\t"],
    ids=repr,
)
def test_a_part_number_that_is_not_exactly_the_plan_s_joins_nothing(
    live: Live, csv_file: Path, monkeypatch: pytest.MonkeyPatch, cell: str
) -> None:
    _use(monkeypatch, _sheet())
    csv_file.write_text(HEADER + f'"U1","encoder","{cell}","2"\n', encoding="utf-8")
    bom = _bom(live)
    assert bom["rows"] == [{"state": "no_line", "line": None}]
    # The line is then listed beside the list, never dropped.
    assert [line["node"] for line in bom["unmatched"]] == [ENCODER]


def test_two_rows_of_one_part_number_each_show_the_one_line(
    live: Live, csv_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    csv_file.write_text(HEADER + ROW + ROW.replace("U1", "U2"))
    bom = _bom(live)
    assert [row["state"] for row in bom["rows"]] == ["matched", "matched"]
    assert bom["unmatched"] == []


# --- a line no row is joined to is never out of sight -------------------------------------------


def test_a_failing_line_with_no_part_number_is_listed_beside_the_list_with_its_failing_fact(
    live: Live, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet(region="non_eea", lead_time_to_norway=LATE))
    (run_dir / "events.jsonl").write_bytes(_log(part_number=None))
    bom = _bom(live)
    assert bom["state"] == "joined"
    assert bom["rows"] == [{"state": "no_line", "line": None}]
    assert bom["unmatched"] == [
        {
            "node": ENCODER,
            "label": "Wheel encoder",
            "part_number": None,
            "verdict": "fails",
            "ships_from": "non_eea",
            "import_vat": "flagged",
            "customs": "flagged",
            "failed": ["6 week to Norway is above the four-week limit"],
            "compared_with_sheet": "not chosen",
        }
    ]


def test_a_list_with_no_part_number_column_joins_nothing_and_still_lists_the_check_s_lines(
    live: Live, csv_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    # The module's real export, as KiCad wrote it: a reference and a value, no part number.
    csv_file.write_bytes(csv_file.with_name(csv_file.name + ".as-made").read_bytes())
    parts = _parts(live)
    assert parts["part_number_column"] is None
    bom = parts["bill_of_materials"]
    assert (bom["state"], bom["reason"]) == ("not_joined", design_files.BOM_NOT_JOINED)
    # The check's lines are listed under this note with their verdicts: it says so, and never
    # that no verdict is shown.
    assert "no verdict is shown" not in bom["reason"]
    assert "no line of this list carries a verdict" in bom["reason"]
    assert "listed below" in bom["reason"]
    assert bom["rows"] == []
    assert [(line["node"], line["verdict"]) for line in bom["unmatched"]] == [(ENCODER, "passes")]
    assert bom["label"] == "example prices"


def test_a_line_of_a_run_recorded_before_plans_gave_a_part_number_is_listed_and_joins_no_row(
    live: Live, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    (run_dir / "events.jsonl").write_bytes(_log(planned=False))
    bom = _bom(live)
    assert bom["rows"] == [{"state": "no_line", "line": None}]
    (line,) = bom["unmatched"]
    # No quantity is recorded, so the check does not pass the line; it has no part number.
    assert (line["node"], line["part_number"], line["verdict"]) == (ENCODER, None, "incomplete")


# --- where the check has nothing to show, the answer says why -----------------------------------


def test_a_run_whose_parts_are_not_released_shows_no_verdict_and_says_why(
    live: Live, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    (run_dir / "events.jsonl").write_bytes(_log(until="parts_write_intended"))
    parts = _parts(live)
    bom = parts["bill_of_materials"]
    assert bom["state"] == "not_joined" and "not released yet" in bom["reason"]
    assert bom["rows"] == [] and bom["unmatched"] == []
    # The list itself is shown as recorded all the same.
    assert parts["rows"] == [["U1", "encoder", NUMBER, "2"]]


def test_a_run_that_left_no_part_to_find_shows_no_verdict_and_says_so(
    live: Live, run_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, _sheet())
    lines = [copy.deepcopy(dict(one)) for one in LINES]
    kinds = [one["kind"] for one in lines]
    lines = lines[: kinds.index("os_layer_checked")]
    del lines[0]["parts_on_hand"]
    del lines[2]["components"]
    (run_dir / "events.jsonl").write_bytes(
        b"".join(json.dumps(one).encode() + b"\n" for one in lines)
    )
    bom = _bom(live)
    assert (bom["state"], bom["reason"]) == ("not_joined", design_files.BOM_NO_LINES)
    assert bom["rows"] == [] and bom["unmatched"] == [] and bom["lines_total"] == 0


# --- two lines of one part number join neither --------------------------------------------------


def _checked(*lines: Line, sheet: Sheet) -> design_files._Checked:
    return design_files._Checked(check_lines(lines, sheet, {}), None)


def _line(node: str, number: str) -> Line:
    return Line(
        node=node,
        domain="electrical",
        label=node,
        quantity=Count(value=1, unit="1"),
        part_number=number,
        planned=True,
    )


def test_a_part_number_two_lines_of_the_check_carry_joins_neither_and_both_are_listed() -> None:
    data = (HEADER + ROW).encode()
    shown = design_files._parts_list(data)
    checked = _checked(
        _line("electrical.encoder_left", NUMBER), _line(ENCODER, NUMBER), sheet=_sheet()
    )
    bom = design_files._joined(shown, data, checked)
    assert bom["rows"] == [{"state": "ambiguous", "line": None}]
    assert [line["node"] for line in bom["unmatched"]] == ["electrical.encoder_left", ENCODER]


def test_past_the_lines_listed_a_row_is_still_joined_and_the_lines_not_listed_are_counted() -> None:
    # More lines than are listed beside a list: a row naming a line past the bound is joined to
    # it, never told no line has its number, and the answer counts the lines it does not list.
    many = design_files.MAX_BOM_LINES + 6
    lines = [_line(f"electrical.part_{i}", f"PN-{i}") for i in range(many)]
    last = f"PN-{many - 1}"
    data = (HEADER + f'"U1","encoder","{last}","2"\n').encode()
    shown = design_files._parts_list(data)
    bom = design_files._joined(shown, data, _checked(*lines, sheet=_sheet()))
    (row,) = bom["rows"]
    assert row["state"] == "matched" and row["line"]["part_number"] == last
    assert bom["lines_total"] == many
    assert bom["unmatched_total"] == many - 1
    assert len(bom["unmatched"]) == design_files.MAX_BOM_LINES
    assert last not in [line["part_number"] for line in bom["unmatched"]]
    # Two lines past the bound that carry one number still join neither.
    twice = (*lines, _line("electrical.part_again", last))
    bom = design_files._joined(shown, data, _checked(*twice, sheet=_sheet()))
    assert bom["rows"] == [{"state": "ambiguous", "line": None}]


def test_a_cell_is_joined_as_the_file_holds_it_and_not_as_it_is_shown() -> None:
    # Shown, a tab is a space; the file's cell is not the plan's part number, and joins nothing.
    checked = _checked(_line(ENCODER, "AS 5600"), sheet=_sheet(number="AS 5600"))
    data = (HEADER + '"U1","encoder","AS\t5600","2"\n').encode()
    shown = design_files._parts_list(data)
    assert shown["rows"] == [["U1", "encoder", "AS 5600", "2"]]
    assert design_files._joined(shown, data, checked)["rows"] == [
        {"state": "no_line", "line": None}
    ]
    as_written = (HEADER + '"U1","encoder","AS 5600","2"\n').encode()
    (row,) = design_files._joined(design_files._parts_list(as_written), as_written, checked)["rows"]
    assert row["state"] == "matched"


# --- a pure read, of the one committed sheet ----------------------------------------------------


def test_the_sheet_read_by_default_is_the_committed_example_and_showing_it_writes_nothing(
    live: Live, run_dir: Path
) -> None:
    before = _files(run_dir.parent)
    sheet = hashlib.sha256(EXAMPLE_SHEET.read_bytes()).hexdigest()
    with RECORDER.recording() as writes:
        bom = _bom(live)
    assert writes == [], writes
    assert _files(run_dir.parent) == before
    assert hashlib.sha256(EXAMPLE_SHEET.read_bytes()).hexdigest() == sheet
    # The one sheet opened is the example fixture committed with the check.
    assert {p for p in RECORDER.opened if p.endswith(".fixture.json")} == {str(EXAMPLE_SHEET)}
    # The committed sheet has no entry for this run's node id: the row is joined to its line by
    # the plan's part number, and the line, not found in the sheet, is not passed.
    assert bom["state"] == "joined" and bom["label"] == "example prices"
    (row,) = bom["rows"]
    assert (row["state"], row["line"]["node"], row["line"]["verdict"]) == (
        "matched",
        ENCODER,
        "incomplete",
    )
    assert (row["line"]["import_vat"], row["line"]["customs"]) == ("unknown", "unknown")


def test_the_list_of_modules_shows_no_parts_list_and_so_reads_no_sheet(live: Live) -> None:
    with RECORDER.recording():
        listed = live.request("GET", f"/api/runs/0/{RUN}/design-files")
    assert listed[0] == 200 and json.loads(listed[2])["modules"]
    assert [p for p in RECORDER.opened if p.endswith(".fixture.json")] == []
    # The module's own answer, which shows the list, does read it.
    with RECORDER.recording():
        _bom(live)
    assert [p for p in RECORDER.opened if p.endswith(".fixture.json")] == [str(EXAMPLE_SHEET)]


def test_showing_the_verdicts_never_opens_the_run_s_queue_and_no_request_names_a_sheet(
    live: Live, run_dir: Path
) -> None:
    for name in ("queue.jsonl", "queue_decisions.jsonl"):
        (run_dir / name).write_bytes(b"")
    with RECORDER.recording():
        _bom(live)
    assert [
        p for p in RECORDER.opened if p.endswith(("queue.jsonl", "queue_decisions.jsonl"))
    ] == []
    # A request that tries to name another sheet is answered without ever reading it.
    with RECORDER.recording():
        listed = live.request("GET", f"/api/runs/0/{RUN}/design-files?sheet=/etc/hosts")
    assert listed[0] in (200, 400, 404)
    assert [p for p in RECORDER.opened if p.endswith("/etc/hosts")] == []
