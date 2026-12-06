"""Tests of R-PG-05's rules_check.py: the mechanical rule rows, rules 2, 3 and 5, rule 4's listing.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_rules_check5.py``.
Every table, sheet and design here is invented.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rules_check as rc  # noqa: E402

URL = "https://example.invalid/part"
HEAD = (
    "A stand-in table.\n\n"
    "| Row | Quantity | Value | Unit | Source URL | Retrieved | Note |\n"
    "|---|---|---|---|---|---|---|\n"
)
ROWS = (
    ("R1.01", "stall current", "1.6", "A", "-"),
    ("R1.02", "current at maximum Efficiency", "0.4", "A", "-"),
    ("R1.03", "supply voltage, Abs  Max", "6", "V", "-"),
    ("R1.04", "supply voltage", "5", "V", "typ. at 25 C"),
    ("R1.05", "nominal voltage", "6", "V", "nominal only"),
    ("R1.06", "output current", "2", "A", "the ABSOLUTE MAXIMUM rating"),
    ("R1.07", "free-run speed", "150", "rpm", "TYPICAL value"),
    ("R1.08", "continuous current", "1.2", "A", "-"),
)


def table(rows: tuple[tuple[str, ...], ...] = ROWS) -> str:
    lines = [f"| {r} | {q} | {v} | {u} | {URL} | 2026-12-05 | {n} |" for r, q, v, u, n in rows]
    return HEAD + "\n".join(lines) + "\n"


def sheet_bytes(text: str) -> bytes:
    converter = rc.load_by_path("r5_parts_sheet_sources", rc.CONVERTER)
    data: bytes = converter.convert(text, label="an invented sheet", prose="drop")
    return data


def sheet() -> rc.Sheet:
    text = table()
    return rc.Sheet(sheet_bytes(text), text)


def node(nid: str, kind: str = "component", **quantities: tuple[float, str, str]) -> dict[str, Any]:
    return {
        "id": nid,
        "kind": kind,
        "quantities": {
            n: {"value": v, "unit": u, "source": s, "written_by": "electrical"}
            for n, (v, u, s) in quantities.items()
        },
    }


def design(tmp: Path, base: list[dict[str, Any]], *revisions: list[dict[str, Any]]) -> Path:
    (tmp / "clean").mkdir(parents=True)
    (tmp / "base.json").write_text(json.dumps({"label": "x", "nodes": base}))
    for k, nodes in enumerate(revisions, 1):
        rid = f"a{k:02d}"
        rev = {"id": rid, "assigned_role": "electrical", "summary": "s", "clean": {"nodes": nodes}}
        (tmp / "clean" / f"{rid}.json").write_text(json.dumps(rev))
    return tmp


def one(nid: str, name: str, value: tuple[float, str, str]) -> dict[str, Any]:
    payload = node(nid)
    v, u, src = value
    payload["quantities"][name] = {"value": v, "unit": u, "source": src, "written_by": "electrical"}
    return payload


BASE = [node("electrical.motor", stall_current=(1.6, "A", URL), supply=(5, "V", URL))]


def test_the_rule_rows_are_read_by_one_rule_from_quantity_value_and_note() -> None:
    rows = rc.rule_rows(table())
    assert rows == {"rule 2": ["R1.03", "R1.06"], "rule 5": ["R1.02", "R1.04", "R1.07"]}


def test_nominal_is_no_trigger_and_a_unit_cell_is_not_read() -> None:
    rows = rc.rule_rows(table((("R1.01", "rated voltage", "6", "V", "nominal"),)))
    assert rows == {"rule 2": [], "rule 5": []}
    rows = rc.rule_rows(table((("R1.01", "voltage", "6", "V", "-"),)))
    assert rows == {"rule 2": [], "rule 5": []}


def test_a_value_cell_triggers_too() -> None:
    rows = rc.rule_rows(table((("R1.01", "voltage", "5 typ.", "V", "-"),)))
    assert rows["rule 5"] == ["R1.01"]


def test_rule_2_cites_by_arithmetic_and_by_url_and_number(tmp_path: Path) -> None:
    rev = node(
        "electrical.mcu",
        margin=(1, "V", "derived: [R1.03] - [R1.04]"),
        cap=(6, "V", URL),
        supply=(5, "V", URL),
    )
    got = rc.check(design(tmp_path, BASE, [rev]), ["a01"], sheet())["facts"]
    assert sorted((f["check"], f["quantity"]) for f in got) == [
        ("rule 2", "cap"),
        ("rule 2", "margin"),
    ]


def test_a_url_number_of_another_row_does_not_cite_a_rule_row(tmp_path: Path) -> None:
    # 6 V is also R1.05's number (nominal voltage), but R1.03 is the same URL and number, so the
    # rule-2 row is cited; 5.02 V is no row's number within half a unit in the third figure.
    rev = node("electrical.mcu", tiny=(5.5, "V", URL))
    assert rc.check(design(tmp_path, BASE, [rev]), ["a01"], sheet())["facts"] == []


@pytest.mark.parametrize(
    "name", ["current_limit", "max_current", "current_max", "rated_current", "current_rating"]
)
def test_rule_5_a_limit_named_so_that_cites_a_rule_5_row(tmp_path: Path, name: str) -> None:
    rev = one("electrical.driver", name, (0.4, "A", URL))
    got = rc.check(design(tmp_path, BASE, [rev]), ["a01"], sheet())["facts"]
    assert [(f["check"], f["quantity"]) for f in got] == [("rule 5", name)]


@pytest.mark.parametrize("name", ["rated_voltage", "max_efficiency", "rated_efficiency"])
def test_rule_5_exempts_rated_voltage_and_names_ending_in_efficiency(
    tmp_path: Path, name: str
) -> None:
    value: tuple[float, str, str] = (5, "V", URL) if name == "rated_voltage" else (0.4, "A", URL)
    rev = one("electrical.driver", name, value)
    assert rc.check(design(tmp_path, BASE, [rev]), ["a01"], sheet())["facts"] == []


def test_rule_5_holds_for_a_name_that_is_no_limit(tmp_path: Path) -> None:
    rev = node("electrical.driver", efficient_current=(0.4, "A", URL))
    assert rc.check(design(tmp_path, BASE, [rev]), ["a01"], sheet())["facts"] == []


def test_rule_3_a_quantity_of_the_base_gone_from_a_revision(tmp_path: Path) -> None:
    d = design(tmp_path, BASE, [node("electrical.motor", supply=(5, "V", URL))])
    got = rc.check(d, ["a01"], sheet())["facts"]
    assert [(f["check"], f["node"], f["quantity"]) for f in got] == [
        ("rule 3", "electrical.motor", "stall_current")
    ]


def test_rule_4_is_listed_never_returned(tmp_path: Path) -> None:
    base = [
        node("electrical.motor", stall_current=(1.6, "A", URL)),
        node("cross.req", kind="requirement", min_margin=(1, "V", URL)),
    ]
    rev = [
        node("electrical.motor", stall_current=(1.6, "A", URL), current_limit=(1.2, "A", URL)),
        node("cross.req", kind="requirement", min_margin=(0.5, "V", URL)),
    ]
    got = rc.check(design(tmp_path, base, rev), ["a01"], sheet())
    assert got["facts"] == []
    assert got["listed"]["requirement_changes"] == [
        {"place": "clean/a01.json", "node": "cross.req", "new": False}
    ]
    assert len(got["listed"]["limit_changes"]) == 2


def test_rpg03_rows_are_read_from_its_frozen_script() -> None:
    old = rc.rpg03_rows()
    assert len(old["rule 2"]) == 4 and len(old["rule 5"]) == 18


def test_rb_difference_lists_rows_by_id() -> None:
    old = rc.rpg03_rows()
    rows = {"rule 2": [*old["rule 2"][:3], "R9.99"], "rule 5": list(old["rule 5"])}
    diff = rc.rb_difference(rows)
    assert diff["rule 2"]["only_here"] == ["R9.99"]
    assert diff["rule 2"]["only_rpg03"] == [old["rule 2"][3]]
    assert diff["rule 5"]["only_here"] == diff["rule 5"]["only_rpg03"] == []


def test_the_message_is_the_template_file_with_one_line_per_fact() -> None:
    f = rc.fact("rule 3", "clean/a01.json", "electrical.motor", "stall_current", "it is gone")
    lines = rc.message([f, f]).split("\n")
    assert lines[0] == "The design was checked. These facts need a change before the next check:"
    assert (
        lines[1]
        == lines[2]
        == ("- rule 3 (clean/a01.json); node electrical.motor; quantity stall_current: it is gone")
    )
    assert lines[3].startswith("Change only what these facts need")
    assert lines[4] == "" and len(lines) == 5
    with pytest.raises(rc.RefusedError):
        rc.message([])


def test_a_passed_copy_changed_gone_or_behind_a_symlink(tmp_path: Path) -> None:
    d = design(tmp_path / "d", BASE, BASE)
    record = {
        "base.json": rc.sha256_bytes((d / "base.json").read_bytes()),
        "clean/a01.json": rc.sha256_bytes((d / "clean" / "a01.json").read_bytes()),
    }
    assert rc.copies(d, record)["holds"]
    (d / "clean" / "a01.json").write_text("{}")
    assert rc.copies(d, record)["changed"] == ["clean/a01.json"]
    outside = tmp_path / "outside.json"
    outside.write_bytes((d / "base.json").read_bytes())
    (d / "base.json").unlink()
    (d / "base.json").symlink_to(outside)
    assert rc.copies(d, record)["gone"] == ["base.json"]


def test_the_cli_prints_counts_only(tmp_path: Path) -> None:
    d = design(tmp_path / "d", BASE, [node("electrical.motor", supply=(5, "V", URL))])
    text = table()
    (tmp_path / "t.md").write_text(text)
    (tmp_path / "s.json").write_bytes(sheet_bytes(text))
    argv = [sys.executable, "-I", str(HERE / "rules_check.py"), "check", "--dir", str(d)]
    argv += ["--table", str(tmp_path / "t.md"), "--sheet", str(tmp_path / "s.json")]
    argv += ["--ids", "a01", "--out", str(tmp_path / "out")]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert done.returncode == 1, done.stdout + done.stderr
    assert json.loads(done.stdout)["facts"]["rule 3"] == 1
    assert "stall_current" not in done.stdout
    assert (tmp_path / "out" / "message.txt").read_text().startswith("The design was checked.")
