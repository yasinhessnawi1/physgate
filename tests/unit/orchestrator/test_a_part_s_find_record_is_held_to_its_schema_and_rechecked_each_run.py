"""At level 5 every part no person has is made and found; its find record is held to a schema.

The role session writes one find record per part, ``.physgate/find/<node>.json``: the candidate
parts, each with its part number, maker, key ratings (each a value with its unit), price, where it
can be had and how soon, where the facts were read and on what date. No tool reaches a supplier,
so the record is the session's own research with its sources named. The change check refuses a
record that does not hold to the schema, by its path and why, in a run at level 5; a run at level
4 is told of no find record and admits none. Each evaluation run reads every find record again
and records what changed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from physgate.orchestrator.dispatch import role_prompt
from physgate.orchestrator.find import (
    FIND_DIR,
    FindRecordError,
    changes,
    is_find_path,
    parse,
    recheck,
)


def _record(**fields: Any) -> dict[str, Any]:  # noqa: ANN401 - the record's own fields
    candidate = {
        "part": "Brushed DC gearmotor 12 V 100 rpm",
        "part_number": "GM-12-100",
        "maker": "an example maker",
        "ratings": {
            "rated_voltage": {"value": 12, "unit": "V"},
            "stall_torque": {"value": 1.2, "unit": "N*m"},
        },
        "price": {"value": 18.5, "currency": "EUR"},
        "availability": "in_stock",
        "lead_time": {"value": 5, "unit": "d"},
        "source": "the maker's datasheet, revision C, read by the session",
        "read_on": "2026-12-18",
    }
    return {"node": "mech.drive_motor", "candidates": [candidate], **fields}


def _bytes(record: dict[str, Any]) -> bytes:
    return json.dumps(record).encode()


def test_a_record_that_holds_to_the_schema_is_read() -> None:
    found = parse(_bytes(_record()), node="mech.drive_motor")
    (candidate,) = found.candidates
    assert candidate.part_number == "GM-12-100"
    assert candidate.ratings["rated_voltage"].unit == "V"


@pytest.mark.parametrize(
    "broken",
    [
        {"candidates": []},
        {"node": "mech.other"},
        {"extra": 1},
    ],
)
def test_a_record_that_does_not_hold_is_refused(broken: dict[str, Any]) -> None:
    with pytest.raises(FindRecordError):
        parse(_bytes(_record(**broken)), node="mech.drive_motor")


def test_a_rating_with_no_unit_or_a_price_with_no_currency_is_refused() -> None:
    record = _record()
    record["candidates"][0]["ratings"]["rated_voltage"] = 12
    with pytest.raises(FindRecordError):
        parse(_bytes(record), node="mech.drive_motor")
    record = _record()
    record["candidates"][0]["price"] = {"value": 18.5}
    with pytest.raises(FindRecordError):
        parse(_bytes(record), node="mech.drive_motor")


def test_a_find_record_s_path_is_one_per_node() -> None:
    assert is_find_path(f"{FIND_DIR}/mech.drive_motor.json")
    assert not is_find_path(f"{FIND_DIR}/sub/mech.drive_motor.json")
    assert not is_find_path(f"{FIND_DIR}/mech.drive_motor.txt")


def test_each_run_rechecks_every_record_and_names_what_changed() -> None:
    before = parse(_bytes(_record()), node="mech.drive_motor")
    later = _record()
    later["candidates"][0]["price"] = {"value": 21.0, "currency": "EUR"}
    later["candidates"][0]["availability"] = "lead_time"
    now = parse(_bytes(later), node="mech.drive_motor")
    assert changes(before, now) == (
        "GM-12-100: availability in_stock -> lead_time",
        "GM-12-100: price 18.5 EUR -> 21.0 EUR",
    )
    assert recheck({"mech.drive_motor": before}, {"mech.drive_motor": now}) == {
        "mech.drive_motor": changes(before, now)
    }
    assert recheck({"mech.drive_motor": before}, {}) == {"mech.drive_motor": ("no record now",)}


def test_only_a_level5_session_with_parts_is_told_to_write_find_records() -> None:
    from test_a_completion_declaration_is_one_file_held_where_it_is_written_and_read import (
        REQUEST,
    )

    assert FIND_DIR not in role_prompt(REQUEST)
    assert FIND_DIR in role_prompt(REQUEST, finds=True)
    assert role_prompt(REQUEST, finds=True).startswith(role_prompt(REQUEST))


def test_the_change_check_admits_a_find_record_only_at_level5_and_names_a_broken_one(
    tmp_path: Path,
) -> None:
    from test_the_export_and_regeneration_caps_are_the_run_s_own import MODULE, _commit

    from physgate.orchestrator.merge import write_scope_violations

    path = f"{FIND_DIR}/mech.drive_motor.json"
    repo, base, commit = _commit(tmp_path / "good", {path: _bytes(_record())})
    assert write_scope_violations(repo, base, commit, MODULE, finds=True) == []
    assert write_scope_violations(repo, base, commit, MODULE) != []
    repo, base, commit = _commit(tmp_path / "bad", {path: b"{}"})
    (named,) = write_scope_violations(repo, base, commit, MODULE, finds=True)
    assert named.startswith(f"{path} (not a find record:")
