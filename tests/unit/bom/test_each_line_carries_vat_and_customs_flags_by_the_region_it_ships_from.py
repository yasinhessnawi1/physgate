"""Each line carries an import VAT flag and a customs flag, by the region its part ships from.

For a buyer in Norway: import VAT is flagged on every part shipped from outside Norway, the EEA
included (Norwegian Customs: VAT on all goods imported, and free trade agreements do not apply to
VAT); customs is flagged on every part shipped from outside the EEA, where duty may apply
(ARCH-120's non-EEA case). A part shipped from Norway carries neither. One whose region the sheet
does not state, or states as unknown, has both flags unknown and is never passed. A flag is
recorded, not priced, and neither fails nor passes a line by itself. The command shows the region
and the flags in its table and its data, and its help states the rule and both sources.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from bom_helpers import (
    EXAMPLE,
    READ,
    count,
    entry,
    line,
    region,
    sheet,
    sheet_data,
    write_json,
    write_run,
)
from pydantic import ValidationError

from physgate.build.bom.check import (
    BORDER_FLAGS,
    BORDER_RULE,
    UNKNOWN_REGION,
    Border,
    LineResult,
    border_of,
    check_line,
)
from physgate.cli import main

NODE = "electrical.wheel_encoder"


def _judged(ships_from: dict[str, Any], quantity: int | None = 1, **changed: Any) -> LineResult:  # noqa: ANN401
    held = sheet(entry([NODE], ships_from=ships_from, **changed))
    return check_line(line(NODE), held, None if quantity is None else count(quantity))


def _outcome(result: LineResult, rule: str) -> str:
    (found,) = [one for one in result.findings if one.rule == rule]
    return found.outcome


def test_a_part_shipped_from_the_eea_outside_norway_carries_import_vat_and_no_customs_flag() -> (
    None
):
    result = _judged(region("eea"))
    assert result.border == Border(region="eea", import_vat="flagged", customs="not flagged")
    assert _outcome(result, "region") == "met"
    assert result.verdict == "passes"


def test_a_part_shipped_from_norway_carries_neither_flag_and_passes() -> None:
    result = _judged(region("norway"))
    assert result.border == Border(region="norway", import_vat="not flagged", customs="not flagged")
    assert result.verdict == "passes"


def test_a_part_shipped_from_outside_the_eea_is_flagged_for_import_vat_and_customs() -> None:
    result = _judged(region("non_eea"))
    assert result.border == Border(region="non_eea", import_vat="flagged", customs="flagged")
    # A flag is recorded, not a failure: the line's verdict rests on its other rules.
    assert _outcome(result, "region") == "met"
    assert result.verdict == "passes"


def test_a_flagged_line_still_fails_on_its_own_limits() -> None:
    lead = {"value": 29, "unit": "d", "scope": "norway", "source": EXAMPLE}
    result = _judged(region("non_eea"), lead_time_to_norway=lead)
    assert result.border.import_vat == "flagged"
    assert result.verdict == "fails"


def test_a_region_the_sheet_does_not_state_is_unknown_and_never_passed() -> None:
    result = _judged({})
    assert result.border == Border(region="unknown", import_vat="unknown", customs="unknown")
    assert _outcome(result, "region") == "not judged"
    assert any(one.message == UNKNOWN_REGION for one in result.findings)
    assert result.missing == ()  # every other fact is there and both limits are met
    assert result.verdict == "incomplete"


def test_a_region_stated_as_unknown_is_unknown_and_never_passed() -> None:
    result = _judged(region("unknown"))
    assert result.border == Border(region="unknown", import_vat="unknown", customs="unknown")
    assert result.verdict == "incomplete"


def test_an_unknown_region_does_not_hide_a_failure() -> None:
    gone = {"status": "not_purchasable", "source": EXAMPLE}
    assert _judged({}, availability=gone).verdict == "fails"


def test_a_region_read_from_a_named_place_is_flagged_as_the_same_region() -> None:
    read = {"value": "non_eea", "source": READ}
    flagged = Border(region="non_eea", import_vat="flagged", customs="flagged")
    assert _judged(read).border == flagged


def test_a_line_the_sheet_does_not_name_has_both_flags_unknown() -> None:
    result = check_line(line("electrical.other"), sheet(entry([NODE])), count(1))
    assert result.entry is None
    assert result.border == Border(region="unknown", import_vat="unknown", customs="unknown")
    assert border_of(None) == result.border
    assert result.verdict == "incomplete"


def test_a_region_that_carries_a_rate_or_any_other_field_is_refused() -> None:
    # Flags only: the sheet has no place for a VAT rate, a duty or an amount.
    for extra in ({"rate": {"value": 25, "unit": "%"}}, {"vat": "flagged"}, {"duty": 0}):
        with pytest.raises(ValidationError, match="region"):
            sheet(entry([NODE], ships_from={**region("non_eea"), **extra}))


def test_the_rule_is_one_table_over_the_four_regions() -> None:
    assert BORDER_FLAGS == {
        "norway": ("not flagged", "not flagged"),
        "eea": ("flagged", "not flagged"),
        "non_eea": ("flagged", "flagged"),
        "unknown": ("unknown", "unknown"),
    }


# --- the command --------------------------------------------------------------------------------


def _command(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, ships_from: dict[str, Any], *extra: str
) -> tuple[int, str]:
    run = write_run(tmp_path / "run")
    held = write_json(tmp_path / "sheet.json", sheet_data(entry([NODE], ships_from=ships_from)))
    quantities = write_json(
        tmp_path / "q.json",
        {"stated_by": "the operator", "quantities": {NODE: {"value": 1, "unit": "1"}}},
    )
    status = main(
        ["bom", "check", str(run), "--sheet", str(held), "--quantities", str(quantities), *extra]
    )
    return status, capsys.readouterr().out


def test_json_carries_each_line_s_region_and_flags_and_states_the_rule(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out = _command(capsys, tmp_path, region("non_eea"), "--json")
    data = json.loads(out)
    (only,) = data["lines"]
    assert status == 0
    assert data["exit_status"] == 0
    assert only["border"] == {"region": "non_eea", "import_vat": "flagged", "customs": "flagged"}
    assert only["region"] == {"value": "non_eea", "source": EXAMPLE, "example_value": True}
    assert "ARCH-120" in data["border_rule"]
    assert "toll.no" in data["border_rule"]
    assert "all goods are declared" in data["no_customs_flag_means"]


def _bare_numbers(held: object, where: str = "") -> list[str]:
    """Every number in ``held`` that is not the value of an object carrying its unit."""
    if isinstance(held, int | float) and not isinstance(held, bool):
        return [where]
    if isinstance(held, dict):
        return [
            bad
            for key, one in held.items()
            if not (key == "value" and "unit" in held)
            for bad in _bare_numbers(one, f"{where}.{key}")
        ]
    if isinstance(held, list):
        return [bad for i, one in enumerate(held) for bad in _bare_numbers(one, f"{where}[{i}]")]
    return []


def test_every_number_in_a_line_s_data_is_a_value_with_its_unit(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    _, out = _command(capsys, tmp_path, region("non_eea"), "--json")
    (only,) = json.loads(out)["lines"]
    assert only["facts"]["unit_price"]["value"] == 12.5  # the walk has numbers to look at
    assert _bare_numbers(only) == []
    assert _bare_numbers({"a": {"value": 1}, "b": [2]}) == [".a.value", ".b[0]"]


def test_json_says_unknown_for_a_region_not_stated_and_the_command_exits_incomplete(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out = _command(capsys, tmp_path, {}, "--json")
    (only,) = json.loads(out)["lines"]
    assert status == 3
    assert only["region"] is None
    assert only["border"] == {"region": "unknown", "import_vat": "unknown", "customs": "unknown"}
    assert only["verdict"] == "incomplete"


def test_the_table_shows_where_the_part_ships_from_and_its_flags(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, out = _command(capsys, tmp_path, region("non_eea"))
    assert status == 0
    row = next(one for one in out.splitlines() if one.startswith(NODE + " "))
    assert "non-EEA*" in row  # an example region is marked as one
    assert row.count("FLAGGED") == 2
    assert (
        "  import VAT: flagged; customs: flagged "
        "(duty may apply; the rate depends on the goods and origin)"
    ) in out
    assert BORDER_RULE + "." in out  # the rule itself is printed under the table
    status, out = _command(capsys, tmp_path, region("eea"))
    row = next(one for one in out.splitlines() if one.startswith(NODE + " "))
    assert status == 0
    assert "EEA*" in row and "non-EEA" not in row and row.count("FLAGGED") == 1
    assert "  import VAT: flagged; customs: not flagged" in out
    # A line without a customs flag never reads as one that owes no duty.
    assert "No customs flag is not a statement that nothing happens at the border, nor" in out
    assert "whether duty applies is set by the goods and their origin" in " ".join(out.split())
    status, out = _command(capsys, tmp_path, region("norway"))
    row = next(one for one in out.splitlines() if one.startswith(NODE + " "))
    assert status == 0
    assert "Norway*" in row and "FLAGGED" not in row
    assert "  import VAT: not flagged; customs: not flagged" in out
    status, out = _command(capsys, tmp_path, {})
    row = next(one for one in out.splitlines() if one.startswith(NODE + " "))
    assert status == 3
    # Unknown is shown as unknown in every column, never as the "-" of a flag not raised.
    assert row.split()[-4:] == ["UNKNOWN", "UNKNOWN", "UNKNOWN", "INCOMPLETE"]
    assert "  import VAT: unknown; customs: unknown" in out


def test_the_help_states_the_rule_its_source_and_what_no_flag_does_not_say(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["bom", "check", "--help"])
    out = " ".join(capsys.readouterr().out.split())
    assert "Import VAT and customs flags, for a buyer in Norway" in out
    assert (
        "Import VAT is flagged on every line shipped from outside Norway, the EEA included" in out
    )
    assert "free trade agreements do not apply to VAT" in out
    # The help wraps at a hyphen, so the address is looked for with the spaces taken out.
    compact = "".join(out.split())
    assert "toll.no/en/corporate/import/import-guide-for-beginners,read2026-11-30" in compact
    assert "Customs is flagged on every line shipped from outside the EEA" in out
    assert "duty may apply; the rate depends on the goods and origin" in out
    assert "ARCH-120" in out
    assert "A line from Norway gets neither" in out
    assert "norway is mainland Norway (Svalbard, Jan Mayen and the Norwegian dependencies" in out
    assert "eea is the 27 EU countries, Iceland and Liechtenstein" in out
    assert "Switzerland and the United Kingdom included" in out
    assert "nor that no duty is due" in out
    assert "duty falls mainly on textiles and foodstuffs" in out
    assert "region not stated or unknown gets both as unknown and the line is not passed" in out
    assert "no rate or amount is applied" in out
