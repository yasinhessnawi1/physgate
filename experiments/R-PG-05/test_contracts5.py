"""The contracts between R-PG-05's scripts, on invented fixtures (``commands.md`` §0 and §4).

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_contracts5.py``,
under a temporary directory whose path holds no telltale word (``physgate`` is one).

No model is called and the pinned binary is never run: the one turn here runs
``test_session.py``'s fake binary, admitted for this test alone.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks  # noqa: E402
import fixture5  # noqa: E402
import gate_pass  # noqa: E402
import pins  # noqa: E402
import rules_check  # noqa: E402
import session  # noqa: E402
import sheet_check  # noqa: E402
import tally5  # noqa: E402
import test_session  # noqa: E402


def test_one_refusal_and_one_set_of_values_across_the_scripts() -> None:
    """One refusal class, and the admitted pair's values the ones every other script reads."""
    assert checks.RefusedError is rules_check.RefusedError
    assert checks.RefusedError is pins.RefusedError
    # The admitted pair holds its own values; every other script takes them from pins.
    assert pins.ORDER == gate_pass.SYSTEMS == tally5.SYSTEMS == checks.SYSTEMS
    assert pins.G == gate_pass.G
    assert gate_pass.BLOBS[pins.CONVERTER] == pins.CONVERTER_BLOB
    assert tally5.SHEET_NAME == pins.SHEET_NAME
    assert tally5.FACTS_PREFIX == pins.FACTS_PREFIX == session.FACTS_PREFIX == "facts-"


def test_a_pair_s_sessions_checks_and_tally_share_one_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``$RUNS/<sys>/attempt-<n>/W-<k>`` and ``E-<k>``, ``$RUNS/log/<sys>/attempt-<n>/``."""
    runs = tmp_path / "runs"
    assert not pins.telltale_path(runs), "run under a --basetemp whose path holds no telltale word"
    attempt, log = runs / "pt" / "attempt-1", runs / "log"
    table, sheet = fixture5.write_inputs(tmp_path / "inputs")

    # The writer's session, made and run as commands.md §4.1 makes and runs it.
    writer = attempt / "W-1"
    session.prepare(writer, {"brief.md": b"THE BRIEF\n", "parts_sheet.md": table.read_bytes()})
    binary = test_session.fake_binary(
        tmp_path / "bin", [test_session.INIT, test_session.DONE], monkeypatch
    )
    message = tmp_path / "launch.txt"
    message.write_text("Read brief.md in this directory, then do what it says.\n")
    outcome = session.run_turn(
        writer, "launch", message, None, binary=binary, token=test_session.DUMMY
    )
    assert outcome["cut"] is None
    fixture5.write_writer(writer / "scratch", revisions=False)  # what the turn wrote

    # checks.py reads the session's scratch and logs under $LOG/<sys>/attempt-<n>/.
    found = checks.base_row(
        writer / "scratch", table, sheet, attempt / "work-base-1", log, "pt", 1, 1
    )
    assert found["holds"] and found["audit_failure"] is None, found
    assert (log / "pt" / "attempt-1" / "base-round-1.json").is_file()
    checks.record_passed(writer / "scratch", attempt / "passed", "base")
    passed = json.loads((attempt / "passed" / "passed.json").read_text())
    audit = session.audit(writer, outcome, passed, {"launch.txt": pins.sha256_file(message)})
    assert audit["failed"] == [] and audit["passed_copies"]["holds"]

    # Turn 2 and the error session; the set passes and its digest is logged.
    fixture5.write_writer(writer / "scratch", revisions=True)
    checks.record_passed(writer / "scratch", attempt / "passed", "revisions")
    error = attempt / "E-1"
    session.prepare(error, {"brief.md": b"THE BRIEF\n"})
    fixture5.write_injections(error / "scratch")
    made = checks.injections_row(
        "pt", 1, attempt / "passed", error / "scratch", table, sheet, runs / "pt" / "set-1",
        attempt / "work-inj", log,
    )  # fmt: skip
    assert made["holds"], made

    # tally5.py reads both trees by the same names.
    returns = tally5.base_returns(log, "pt")
    assert (returns["base_designs"], returns["returned"]) == (1, 0)
    first = tally5.first_base(log, "pt", made["manifest_sha256"])
    assert first == (log / "pt" / "attempt-1" / "base-round-1.json").read_bytes()
    record = tally5.authoring_record(runs, log, "pt")
    assert (record["attempts"], record["sessions"], record["replacements"]) == (1, 2, 0)
    assert (record["turns"], record["model_turns"], record["tokens"]) == (1, 3, 115)
    assert record["audit_failures_by_kind"] == {} and record["turns_with_no_audit"] == 0
    clock = record["wall_clock"]
    assert clock["started_utc"] == outcome["started_utc"]
    assert clock["ended_by"] == "the last check"
    last = json.loads((log / "pt" / "attempt-1" / "injection_checks.jsonl").read_text())
    assert clock["ended_utc"] == last["utc"]


def test_sheet_check_s_record_gives_the_tally_its_sheet_size(tmp_path: Path) -> None:
    """``sheet_check.py --record``'s fields are the ones ``tally5.py`` reads (§6.4 item 11)."""
    table = tmp_path / "parts_sheet.md"
    table.write_text(fixture5.table_text())
    import fills

    found = sheet_check.check_new("pt", table, tmp_path / "out")
    sheet_check.record(found, tmp_path / "pt-record.json")
    filled = tmp_path / "fills"  # commands.md's $FILLS: fills.py puts the record there
    fills.sheet("pt", filled, tmp_path / "pt-record.json", "not filled", None)
    fields = json.loads((filled / tally5.SHEETS_DIR / "pt.json").read_text())
    sheet = (tmp_path / "out" / pins.SHEET_NAME).read_bytes()
    size = tally5.sheet_size(fields, sheet, "pt")
    assert size == {
        "rows_with_a_number": found["counts"]["rows_with_a_number"],
        "roles_with_two_or_more_alternatives": found["roles"]["roles_with_two_or_more"],
    }
    with pytest.raises(tally5.TallyError):
        tally5.sheet_size(fields, sheet + b" ", "pt")
