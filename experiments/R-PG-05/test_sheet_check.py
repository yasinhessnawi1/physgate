"""Tests of sheet_check.py (CRITERIA.md §2.4), on invented sheets and R-PG-02's published table.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_sheet_check.py``.

No sheet of this experiment is read: every new sheet here is written by the test. ``rb``'s check
runs R-PG-03's ``table`` step and the fixed call on R-PG-02's published table, as the freeze did.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pins  # noqa: E402
import sheet_check as sc  # noqa: E402

DATE = "05.12.2026"
HEAD = (
    "| Row | Quantity | Value | Unit | Source URL | Retrieved | Note |\n"
    "|---|---|---|---|---|---|---|\n"
)


def row(rid: str, quantity: str, value: str, unit: str, note: str = "-", date: str = DATE) -> str:
    url = f"https://example.invalid/{rid}"
    return f"| {rid} | {quantity} | {value} | {unit} | {url} | {date} | {note} |"


def r02_cells() -> dict[str, list[str]]:
    conv = sc.converter_module()
    text = (pins.REPO / pins.R_PG_02_TABLE).read_text(encoding="utf-8")
    table = conv.read_table(text)
    return {k: [*v[:4], str(table.rows[k]["url"]), *v[5:]] for k, v in table.cells.items()}


def as_line(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def sheet_text(
    *,
    roles: int = 6,
    parts: int = 2,
    rows_per_part: int = 6,
    givens: dict[str, tuple[str, str, str]] | None = None,
    extra: tuple[str, ...] = (),
    prose: tuple[str, ...] = (),
) -> str:
    """An invented sheet in R-PG-02's form: a stand-in line, one table per part, the givens."""
    out = ["**Stand-in design, not the reference solution.**", "", "# Parts sheet", ""]
    out += [*prose, ""]
    for s in range(1, roles + 1):
        for p in range(parts):
            sid = f"{s}{'abcdefgh'[p - 1] if p else ''}"
            out += [f"## {sid}. Part {s} option {p + 1}", "", HEAD.rstrip("\n")]
            for k in range(1, rows_per_part + 1):
                out.append(row(f"R{sid}.{k:02d}", f"mass of piece {k}", f"{k}.5", "g"))
            out.append("")
    if givens:
        n = roles + 1
        out += [f"## {n}. Design givens: the reference product", "", HEAD.rstrip("\n")]
        for k, (quantity, value, unit) in enumerate(givens.values(), start=1):
            out.append(row(f"R{n}.{k:02d}", quantity, value, unit))
        out.append("")
    if extra:
        out += ["## 20. Others", "", HEAD.rstrip("\n"), *extra, ""]
    return "\n".join(out) + "\n"


WI_GIVENS = {
    "drum_or_spool_diameter": ("drum diameter", "40", "mm"),
    "rope_breaking_strength_or_working_load": ("rope breaking strength", "1200", "N"),
    "frame_stock_mass_per_length": ("extrusion mass per length", "0.5", "kg/m"),
    "rated_pull_or_lift": ("rated lift", "5", "kg"),
}


def wi_reading(n_roles: int = 6) -> dict[str, Any]:
    givens = {g: [f"R{n_roles + 1}.{k:02d}"] for k, g in enumerate(WI_GIVENS, start=1)}
    return {"givens": givens}


def write(tmp: Path, name: str, data: str | dict[str, Any]) -> Path:
    path = tmp / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def recheck_of(table: Path, tmp: Path, name: str = "recheck.json") -> Path:
    sha = pins.sha256_file(table)
    return write(tmp, name, {"sheet_sha256": sha, "confirmed": 1, "different": 0, "unreachable": 0})


# ---------------------------------------------------------------- the mechanical readings


def test_the_rule_rows_are_rules_check_s_one_definition() -> None:
    """The record's rule rows are ``rules_check.rule_rows``'s, only renamed; no matching here."""
    import rules_check

    lines = [
        row("R1.01", "Absolute  Maximum supply", "6", "V"),
        row("R1.02", "supply", "6", "V", "abs max rating"),
        row("R1.03", "speed", "400", "rpm", "typ. at 6 V"),
        row("R1.04", "speed", "400", "rpm", "TYPICAL value"),
        row("R1.05", "peak efficiency", "80", "%"),
        row("R1.06", "nominal voltage", "6", "V", "nominal"),
        row("R1.07", "typing speed", "4", "Hz", "abs. max"),
    ]
    text = "# Parts sheet\n\n## 1. Part\n\n" + HEAD + "\n".join(lines) + "\n"
    found = sc.rule_rows(text)
    theirs = rules_check.rule_rows(text)
    assert found == {"rule_2": theirs["rule 2"], "rule_5": theirs["rule 5"]}
    assert found == {"rule_2": ["R1.01", "R1.02"], "rule_5": ["R1.03", "R1.04", "R1.05"]}
    assert not hasattr(sc, "RULE_2_PHRASES") and not hasattr(sc, "RULE_5_PHRASES")


def test_the_kinds_of_source_and_the_unit_forms_are_read_from_the_notes() -> None:
    cells = {
        "R1.01": ["R1.01", "q", "1", "g", "u", DATE, "distributor's product page"],
        "R1.02": ["R1.02", "q", "1", "g", "u", DATE, "a third-party copy of the maker's sheet"],
        "R1.03": ["R1.03", "q", "1", "g", "u", DATE, "the maker's catalogue feed"],
        "R1.04": ["R1.04", "q", "12", "V", "u", DATE, 'printed as "12V", split'],
        "R1.05": ["R1.05", "q", "1", "g", "u", DATE, "ASCII spelling of the unit"],
        "R1.06": ["R1.06", "q", "1", "g", "u", DATE, "printed on the drawing"],
    }
    kinds = sc.note_kinds(cells)
    assert kinds["distributor_page"]["rows"] == ["R1.01"]
    assert kinds["third_party_copy"]["rows"] == ["R1.02"]
    assert kinds["catalogue_feed"]["rows"] == ["R1.03"]
    assert kinds["changed_unit_form"] == {"count": 2, "rows": ["R1.04", "R1.05"]}


@pytest.mark.parametrize(
    ("old", "new", "reworded"),
    [
        ("it answered within the bound", "it responded within the bound", True),
        ("it answered within the bound", "it responded within a bound", False),
        ("it replied within the bound", "it responded within the bound", False),
        ("it answered within the bound", "it answered within the bound", False),
        ("it answered within the bound", "it answers within the bound", False),
    ],
    ids=["the-word-only", "another-word-too", "no-telltale-before", "unchanged", "still-telltale"],
)
def test_a_note_is_reworded_only_for_its_telltale_word(old: str, new: str, reworded: bool) -> None:
    sc.converter_module()  # physgate from this checkout
    assert sc.reworded_only_for_telltales(old, new) is reworded


def test_roles_read_from_sections_count_the_first_part_and_leave_out_the_givens() -> None:
    cells = {r: [r] for r in ("R1.01", "R1a.01", "R1b.01", "R2.01", "R3.01", "R3a.01", "R4.01")}
    headings = {r: "part" for r in cells} | {"R4.01": "4. design givens: a reference"}
    roles = sc.roles_by_sections(cells, headings)
    assert roles == {
        "section 1": [["R1.01"], ["R1a.01"], ["R1b.01"]],
        "section 2": [["R2.01"]],
        "section 3": [["R3.01"], ["R3a.01"]],
    }
    facts = sc.roles_facts(None, cells, headings)
    assert facts["roles_with_two_or_more"] == 2 and facts["reading"] == "sections"


def test_a_declared_role_reading_is_held_to_the_sheet() -> None:
    cells = {r: [r] for r in ("R1.01", "R2.01", "R3.01")}
    ok = sc.roles_facts({"a": [["R1.01"], ["R2.01"]], "b": [["R3.01"]]}, cells, {})
    assert ok["alternatives"] == {"a": 2, "b": 1} and ok["roles_with_two_or_more"] == 1
    with pytest.raises(pins.RefusedError, match="not on the sheet"):
        sc.roles_facts({"a": [["R9.01"], ["R2.01"]]}, cells, {})
    with pytest.raises(pins.RefusedError, match="two parts"):
        sc.roles_facts({"a": [["R1.01"], ["R1.01"]]}, cells, {})
    with pytest.raises(pins.RefusedError, match="list of row ids"):
        sc.roles_facts({"a": ["R1.01"]}, cells, {})


def test_a_given_stands_only_on_a_row_with_a_number_of_its_dimension() -> None:
    sc.converter_module()
    rows: dict[str, dict[str, Any]] = {
        "R1.01": {"value": 40, "unit": "mm"},
        "R1.02": {"value": 1200, "unit": "N"},
        "R1.03": {"value": None, "unit": None, "given": "0.5 kg per m"},
        "R1.04": {"value": 5, "unit": "kg"},
        "R1.05": {"value": 3, "unit": "V"},
    }
    reading = {
        "drum_or_spool_diameter": ["R1.01"],
        "rope_breaking_strength_or_working_load": ["R1.05", "R1.02"],
        "frame_stock_mass_per_length": ["R1.03"],
        "rated_pull_or_lift": ["R1.04", "R9.99"],
    }
    found = sc.givens_facts("wi", reading, rows)
    assert found["found"] == {
        "drum_or_spool_diameter": ["R1.01"],
        "rope_breaking_strength_or_working_load": ["R1.02"],
        "rated_pull_or_lift": ["R1.04"],
    }
    assert found["missing"] == ["frame_stock_mass_per_length"]
    assert found["rows_not_standing"] == {
        "rope_breaking_strength_or_working_load": {"R1.05": "another dimension"},
        "frame_stock_mass_per_length": {"R1.03": "no number"},
        "rated_pull_or_lift": {"R9.99": "not on the sheet"},
    }
    assert sc.givens_facts("wi", None, rows)["missing"] == list(sc.GIVENS["wi"])
    with pytest.raises(pins.RefusedError, match="does not require"):
        sc.givens_facts("wi", {"camera_mass": ["R1.04"]}, rows)


def test_every_system_s_givens_are_the_criteria_s_count() -> None:
    assert {s: len(g) for s, g in sc.GIVENS.items()} == {"pt": 6, "he": 8, "wi": 4, "ls": 6}
    for givens in sc.GIVENS.values():
        assert all(set(kinds) <= set(sc.DIMENSIONS) for kinds in givens.values())


# ---------------------------------------------------------------- a new sheet, end to end


def test_a_new_sheet_that_meets_every_check_holds(tmp_path: Path) -> None:
    table = write(tmp_path, "parts_sheet.md", sheet_text(givens=WI_GIVENS))
    reading = write(tmp_path, "reading.json", wi_reading())
    found = sc.check_new(
        "wi", table, tmp_path / "out", reading_path=reading, recheck=recheck_of(table, tmp_path)
    )
    assert found["holds"], found["why_not"]
    assert found["converter"]["exit"] == 0
    assert found["counts"]["rows"] == 76 and found["counts"]["rows_with_a_number"] == 76
    assert found["counts"]["agree_with_the_converter"]
    assert found["counts"]["roles_with_two_or_more_alternatives"] == 6
    assert found["givens"]["missing"] == []
    assert found["telltale_words"] == 0
    assert found["label"] == "gen-v1-wi"
    written = json.loads((tmp_path / "out" / "sources.json").read_bytes())
    assert written["label"] == "gen-v1-wi"
    assert found["sources_sha256"] == pins.sha256_file(tmp_path / "out" / "sources.json")
    assert (tmp_path / "out" / "parts_sheet.md").read_bytes() == table.read_bytes()


@pytest.mark.parametrize(
    ("kwargs", "why"),
    [
        ({"rows_per_part": 4}, "fewer than 60 rows with a number"),
        ({"roles": 6, "parts": 1, "rows_per_part": 11}, "fewer than 5 roles"),
    ],
    ids=["rows", "roles"],
)
def test_a_sheet_below_a_minimum_does_not_hold(
    tmp_path: Path, kwargs: dict[str, int], why: str
) -> None:
    shape = {"roles": 6, "parts": 2, "rows_per_part": 6, **kwargs}
    text = sheet_text(
        roles=shape["roles"],
        parts=shape["parts"],
        rows_per_part=shape["rows_per_part"],
        givens=WI_GIVENS,
    )
    table = write(tmp_path, "parts_sheet.md", text)
    reading = write(tmp_path, "reading.json", wi_reading(kwargs.get("roles", 6)))
    found = sc.check_new(
        "wi", table, tmp_path / "o", reading_path=reading, recheck=recheck_of(table, tmp_path)
    )
    assert not found["holds"]
    assert any(w.startswith(why) for w in found["why_not"])


def test_a_missing_given_and_a_missing_recheck_do_not_hold(tmp_path: Path) -> None:
    table = write(tmp_path, "parts_sheet.md", sheet_text(givens=WI_GIVENS))
    found = sc.check_new("wi", table, tmp_path / "o")
    assert "a given is missing" in found["why_not"] and "no re-check given" in found["why_not"]


def test_the_converter_s_refusal_is_printed_and_does_not_hold(tmp_path: Path) -> None:
    bad = sheet_text(givens=WI_GIVENS, extra=(row("R20.01", "a mass", "1", "g", "it answered"),))
    found = sc.check_new("wi", write(tmp_path, "t.md", bad), tmp_path / "o")
    assert not found["holds"] and found["converter"]["exit"] == 1
    assert "answer" in found["converter"]["refused"]


def test_a_prose_line_naming_a_row_is_listed_by_digest_and_dropped_only_by_name(
    tmp_path: Path,
) -> None:
    text = sheet_text(givens=WI_GIVENS, prose=("The drum (see R7.01) sets the rope's bend.",))
    table = write(tmp_path, "parts_sheet.md", text)
    first = sc.check_new("wi", table, tmp_path / "o1")
    assert not first["holds"] and "refused" in first["converter"]
    named = first["prose_lines_naming_a_row"]
    assert len(named) == 1 and len(named[0]["sha256"]) == 64
    second = sc.check_new(
        "wi",
        table,
        tmp_path / "o2",
        [named[0]["sha256"]],
        write(tmp_path, "reading.json", wi_reading()),
        recheck_of(table, tmp_path),
    )
    assert second["holds"], second["why_not"]
    assert second["counts"]["prose_lines_dropped"] == 2  # the line above, and the stand-in line
    assert second["counts"]["prose_lines_named"] == 1


def test_copied_redated_and_reworded_rows_are_counted_against_r_pg_02_s_table(
    tmp_path: Path,
) -> None:
    theirs = r02_cells()
    copied = [*theirs["R1.03"][:5], DATE, theirs["R1.03"][6]]
    reworded = [*theirs["R6.05"][:5], DATE, theirs["R6.05"][6].replace("answered", "responded")]
    other = [*theirs["R1.04"][:5], DATE, "a note of its own"]
    extra = tuple(
        as_line(["R20." + f"{k:02d}", *c[1:]]) for k, c in enumerate([copied, reworded, other], 1)
    )
    table = write(tmp_path, "parts_sheet.md", sheet_text(givens=WI_GIVENS, extra=extra))
    found = sc.check_new("wi", table, tmp_path / "o")
    assert found["converter"]["exit"] == 0, found["converter"]
    assert found["copies"]["copied_rows"] == ["R20.01"]
    assert found["copies"]["redated"] == 1
    assert found["copies"]["reworded_rows"] == ["R20.02"]
    assert found["counts"]["copied_rows"] == 1 and found["counts"]["reworded_rows"] == 1


def test_a_sheet_with_a_telltale_word_in_a_quantity_does_not_hold(tmp_path: Path) -> None:
    extra = (row("R20.01", "planted mass", "1", "g"),)
    table = write(tmp_path, "parts_sheet.md", sheet_text(givens=WI_GIVENS, extra=extra))
    found = sc.check_new(
        "wi",
        table,
        tmp_path / "o",
        reading_path=write(tmp_path, "reading.json", wi_reading()),
        recheck=recheck_of(table, tmp_path),
    )
    assert found["telltale_words"] == 1 and "a telltale word" in found["why_not"]


# ---------------------------------------------------------------- the re-check


def test_edits_after_the_recheck_are_read_by_row(tmp_path: Path) -> None:
    before = sheet_text(
        givens=WI_GIVENS, extra=(row("R20.01", "a", "1", "g"), row("R20.02", "b", "2", "g"))
    )
    dropped = before.replace(row("R20.02", "b", "2", "g") + "\n", "")
    noted = dropped.replace(row("R20.01", "a", "1", "g"), row("R20.01", "a", "1", "g", "p. 4"))
    conv = sc.converter_module()
    edits = sc.edits_between(conv, before, noted.replace("# Parts sheet", "# The parts sheet"))
    assert edits["rows_dropped"] == ["R20.02"] and edits["notes_changed"] == ["R20.01"]
    assert edits["lines_outside_rows_changed"] == 1
    assert not edits["needs_a_second_recheck"]
    valued = before.replace(row("R20.01", "a", "1", "g"), row("R20.01", "a", "3", "g"))
    assert sc.edits_between(conv, before, valued)["other_row_edits"] == ["R20.01"]
    assert sc.edits_between(conv, before, valued)["needs_a_second_recheck"]
    added = before.replace(
        row("R20.02", "b", "2", "g"),
        row("R20.02", "b", "2", "g") + "\n" + row("R20.03", "c", "1", "g"),
    )
    assert sc.edits_between(conv, before, added)["rows_added"] == ["R20.03"]


def test_a_recheck_on_an_earlier_table_needs_that_table_and_its_digest(tmp_path: Path) -> None:
    old = write(
        tmp_path, "old.md", sheet_text(givens=WI_GIVENS, extra=(row("R20.01", "a", "1", "g"),))
    )
    now = write(tmp_path, "now.md", sheet_text(givens=WI_GIVENS))
    reading = write(tmp_path, "reading.json", wi_reading())
    recheck = recheck_of(old, tmp_path)
    unread = sc.check_new("wi", now, tmp_path / "o1", reading_path=reading, recheck=recheck)
    assert "the edits after the re-check are not read" in unread["why_not"]
    read = sc.check_new(
        "wi", now, tmp_path / "o2", reading_path=reading, recheck=recheck, recheck_table=old
    )
    assert read["holds"] and read["recheck"]["edits_after"]["rows_dropped"] == ["R20.01"]
    with pytest.raises(pins.RefusedError, match="not at the re-check's digest"):
        sc.check_new(
            "wi", now, tmp_path / "o3", reading_path=reading, recheck=recheck, recheck_table=now
        )
    bad = write(tmp_path, "bad.json", {"sheet_sha256": "x", "confirmed": 1})
    with pytest.raises(pins.RefusedError, match="exactly"):
        sc.check_new("wi", now, tmp_path / "o4", recheck=bad)


def recheck_naming(
    table: Path, tmp: Path, name: str, different: list[str], unreachable: list[str], named: bool
) -> Path:
    """A re-check's record on ``table``, its rows found different or unreachable named or not."""
    data: dict[str, Any] = {
        "sheet_sha256": pins.sha256_file(table),
        "confirmed": 1,
        "different": len(different),
        "unreachable": len(unreachable),
    }
    if named:
        data |= {"different_rows": different, "unreachable_rows": unreachable}
    return write(tmp, name, data)


def test_a_recheck_s_different_or_unreachable_row_on_the_sheet_it_checked_fails_it(
    tmp_path: Path,
) -> None:
    """§2.4: a different row is corrected or dropped; an unreachable row is dropped."""
    text = sheet_text(givens=WI_GIVENS, extra=(row("R20.01", "a", "1", "g"),))
    table = write(tmp_path, "parts_sheet.md", text)
    reading = write(tmp_path, "reading.json", wi_reading())
    for k, (different, unreachable, named) in enumerate(
        [([], ["R20.01"], True), (["R20.01"], [], True), ([], ["R20.01"], False)]
    ):
        recheck = recheck_naming(table, tmp_path, f"r{k}.json", different, unreachable, named)
        found = sc.check_new("wi", table, tmp_path / f"o{k}", reading_path=reading, recheck=recheck)
        assert not found["holds"], (different, unreachable, named)
        if named:
            assert found["recheck"]["not_dropped_or_corrected"] == ["R20.01"]
        else:
            assert (
                "the re-check does not name its different or unreachable rows" in (found["why_not"])
            )


def test_a_recheck_s_rows_on_an_earlier_sheet_must_be_dropped_or_corrected_since(
    tmp_path: Path,
) -> None:
    """On a later sheet an unreachable row is gone, a different row gone or changed."""
    a, b = row("R20.01", "a", "1", "g"), row("R20.02", "b", "2", "g")
    old = write(tmp_path, "old.md", sheet_text(givens=WI_GIVENS, extra=(a, b)))
    reading = write(tmp_path, "reading.json", wi_reading())
    recheck = recheck_naming(old, tmp_path, "r.json", ["R20.01"], ["R20.02"], True)

    def check(name: str, *extra: str) -> dict[str, Any]:
        now = write(tmp_path, f"{name}.md", sheet_text(givens=WI_GIVENS, extra=extra))
        return sc.check_new(
            "wi",
            now,
            tmp_path / name,
            reading_path=reading,
            recheck=recheck,
            recheck_table=old,
        )

    fixed = check("fixed", row("R20.01", "a", "1", "g", "p. 4 of the maker's sheet"))
    assert fixed["holds"], fixed["why_not"]
    kept = check("kept", row("R20.01", "a", "1", "g", "p. 4"), b)
    assert not kept["holds"] and kept["recheck"]["not_dropped_or_corrected"] == ["R20.02"]
    untouched = check("untouched", a)
    assert not untouched["holds"]
    assert untouched["recheck"]["not_dropped_or_corrected"] == ["R20.01"]
    stray = recheck_naming(old, tmp_path, "s.json", ["R20.09"], [], True)
    with pytest.raises(pins.RefusedError, match="not on its sheet"):
        sc.check_new("wi", old, tmp_path / "stray", recheck=stray)
    miscounted = write(
        tmp_path,
        "m.json",
        {**json.loads(recheck.read_text()), "different_rows": ["R20.01", "R20.02"]},
    )
    with pytest.raises(pins.RefusedError, match="count"):
        sc.check_new("wi", old, tmp_path / "miscounted", recheck=miscounted)


# ---------------------------------------------------------------- the givens section


def test_the_givens_section_runs_to_the_next_heading_of_its_level() -> None:
    """A sub-heading inside the section keeps its rows inside it."""
    conv = sc.converter_module()
    text = "\n".join(
        [
            "## 1. Part",
            HEAD.rstrip("\n"),
            row("R1.01", "a", "1", "g"),
            "## 2. Design givens",
            "### 2a. The drum",
            HEAD.rstrip("\n"),
            row("R2.01", "b", "1", "g"),
            "#### a note heading",
            HEAD.rstrip("\n"),
            row("R2.02", "c", "1", "g"),
            "## 3. Others",
            HEAD.rstrip("\n"),
            row("R3.01", "d", "1", "g"),
        ]
    )
    section = sc.givens_section(conv, text + "\n")
    assert section["present"] and section["rows"] == ["R2.01", "R2.02"]
    assert not sc.givens_section(conv, "## 1. Part\n")["present"]


def test_a_sheet_with_no_givens_section_does_not_hold(tmp_path: Path) -> None:
    """§2.4: 'Each sheet has a section "Design givens"'."""
    table = write(tmp_path, "parts_sheet.md", sheet_text())
    found = sc.check_new("wi", table, tmp_path / "o", recheck=recheck_of(table, tmp_path))
    assert not found["givens_section"]["present"]
    assert 'the sheet has no "Design givens" section' in found["why_not"]


def test_every_given_s_row_sits_in_the_design_givens_section(tmp_path: Path) -> None:
    """Every given sits in the Design givens section; a row elsewhere does not stand for one."""
    elsewhere = tuple(
        row(f"R20.{k:02d}", *given) for k, given in enumerate(WI_GIVENS.values(), start=1)
    )
    text = sheet_text(givens=WI_GIVENS, extra=elsewhere)
    table = write(tmp_path, "parts_sheet.md", text)
    outside = {g: [f"R20.{k:02d}"] for k, g in enumerate(WI_GIVENS, start=1)}
    found = sc.check_new(
        "wi",
        table,
        tmp_path / "o",
        reading_path=write(tmp_path, "reading.json", {"givens": outside}),
        recheck=recheck_of(table, tmp_path),
    )
    assert not found["holds"]
    assert found["givens"]["rows_outside_the_section"] == [f"R20.0{k}" for k in range(1, 5)]
    assert f"a given's row is {sc.OUTSIDE_GIVENS}" in found["why_not"]


def test_a_distributor_s_page_is_a_source_only_inside_the_givens_section(tmp_path: Path) -> None:
    """§2.4: a distributor's product page, for a reference product's givens rows only."""
    reading = write(tmp_path, "reading.json", wi_reading())
    note = "the distributor's product page"
    outside = sheet_text(givens=WI_GIVENS, extra=(row("R20.01", "a", "1", "g", note),))
    table = write(tmp_path, "outside.md", outside)
    found = sc.check_new(
        "wi", table, tmp_path / "o1", reading_path=reading, recheck=recheck_of(table, tmp_path)
    )
    assert found["givens_section"]["distributor_rows_outside"] == ["R20.01"]
    assert not found["holds"]
    inside = sheet_text(givens=WI_GIVENS).replace(
        row("R7.01", *WI_GIVENS["drum_or_spool_diameter"]),
        row("R7.01", *WI_GIVENS["drum_or_spool_diameter"], note),
    )
    assert inside != sheet_text(givens=WI_GIVENS)
    table = write(tmp_path, "inside.md", inside)
    found = sc.check_new(
        "wi", table, tmp_path / "o2", reading_path=reading, recheck=recheck_of(table, tmp_path)
    )
    assert found["holds"], found["why_not"]
    assert found["notes_by_kind"]["distributor_page"]["rows"] == ["R7.01"]


@pytest.mark.parametrize(
    "where",
    [{"prose": ("The base was planted here.",)}, {"heading": "## 20. Planted parts"}],
    ids=["prose", "heading"],
)
def test_a_telltale_word_in_the_prose_or_a_heading_does_not_hold(
    tmp_path: Path, where: dict[str, Any]
) -> None:
    """A session reads ``parts_sheet.md`` whole, prose and headings with the rows."""
    text = sheet_text(givens=WI_GIVENS, prose=where.get("prose", ()))
    if "heading" in where:
        text += f"\n{where['heading']}\n"
    table = write(tmp_path, "parts_sheet.md", text)
    found = sc.check_new(
        "wi",
        table,
        tmp_path / "o",
        reading_path=write(tmp_path, "reading.json", wi_reading()),
        recheck=recheck_of(table, tmp_path),
    )
    assert found["converter"]["exit"] == 0, found["converter"]
    assert found["telltale_words"] == 1 and "a telltale word" in found["why_not"]


# ---------------------------------------------------------------- the refusals and the record


def test_a_converter_other_than_g_s_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pins, "git_blob", lambda _path: "0" * 40)
    with pytest.raises(pins.RefusedError, match="not G's"):
        sc.check_new("wi", write(tmp_path, "t.md", sheet_text()), tmp_path / "o")


def test_nothing_is_written_over(tmp_path: Path) -> None:
    (tmp_path / "o").mkdir()
    with pytest.raises(pins.RefusedError, match="exists"):
        sc.check_new("wi", write(tmp_path, "t.md", sheet_text()), tmp_path / "o")
    with pytest.raises(pins.RefusedError, match="new system"):
        sc.check_new("rb", write(tmp_path, "t.md", sheet_text()), tmp_path / "p")


def test_the_record_holds_the_sheets_filled_fields_and_never_the_owner_s_answer(
    tmp_path: Path,
) -> None:
    table = write(tmp_path, "parts_sheet.md", sheet_text(givens=WI_GIVENS))
    reading = write(tmp_path, "reading.json", wi_reading())
    out = tmp_path / "record.json"
    code = sc.main(
        [
            "new",
            "wi",
            str(table),
            "--into",
            str(tmp_path / "o"),
            "--reading",
            str(reading),
            "--recheck",
            str(recheck_of(table, tmp_path)),
            "--record",
            str(out),
        ]
    )
    assert code == 0
    fields = json.loads(out.read_bytes())
    for key in ("table_sha256", "sources_sha256", "counts", "rule_rows", "givens", "recheck"):
        assert key in fields
    assert fields["telltale_words"] == 0
    assert fields["reading_sha256"] == pins.sha256_file(reading)
    assert "not recorded" in fields["owner_answer"]
    assert (
        sc.main(["new", "wi", str(table), "--into", str(tmp_path / "p"), "--record", str(out)]) == 1
    )


# ---------------------------------------------------------------- rb


def test_rb_s_sheet_is_made_by_r_pg_03_s_step_and_the_fixed_call(tmp_path: Path) -> None:
    found = sc.check_rb(tmp_path / "rb")
    assert found["holds"], found["why_not"]
    assert found["table_step"]["edited_sha256"] == pins.RB_EDITED_SHA256
    assert found["sources_sha256"] == pins.RB_SOURCES_SHA256
    assert found["sources_bytes"] == pins.RB_SOURCES_BYTES
    against = found["rule_rows_against_r_pg_03"]
    assert against["rule_2"]["rpg03_rows"] == 4 and against["rule_5"]["rpg03_rows"] == 18
    for rule in ("rule_2", "rule_5"):
        mech = set(found["rule_rows"][rule])
        assert set(against[rule]["only_here"]) <= mech
        assert against[rule]["rows"] == len(mech)
    # The rows rules_check.py reads off the same table, by the same rule.
    import rules_check

    edited = (tmp_path / "rb" / pins.TABLE_NAME).read_text(encoding="utf-8")
    theirs = rules_check.rule_rows(edited)
    assert found["rule_rows"] == {"rule_2": theirs["rule 2"], "rule_5": theirs["rule 5"]}
    # R-PG-03's own sheet_check.py and this one live side by side in one process.
    assert sys.modules["sheet_check"] is sc
    assert str(sys.modules["rpg03_sheet_check"].__file__).endswith("R-PG-03/sheet_check.py")
    assert str(pins.REPO / "experiments" / "R-PG-03") not in sys.path
