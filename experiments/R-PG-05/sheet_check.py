r"""R-PG-05, CRITERIA.md §2.4: the parts sheets' converter calls, counts, readings and record.

Usage (from a checkout whose converter is ``G``'s)::

    python -I sheet_check.py rb  --into <new dir> [--reading <reading.json>] [--record <file>]
    python -I sheet_check.py new <pt|he|wi|ls> <parts_sheet.md> --into <new dir>
        [--drop-prose-line-sha256 <sha256> ...] [--reading <reading.json>]
        [--recheck <recheck.json> [--recheck-table <the table the re-check was taken on>]]
        [--record <file>]

- ``rb``: R-PG-03's own ``sheet_check.py`` ``table`` step makes the edited table (R-PG-02's held
  to ``29f9568c…``, the one word changed by script, the result held to ``0573ef04…``, one
  word-level change); then the fixed call, word for word, is run on it, and its output must be
  ``2efbb6a8…``, 40,095 bytes. Its rule rows are printed against R-PG-03's hand-picked 4 and 18,
  with the rows that differ by id (``rules_check.py``'s ``rb_difference``).
- ``new``: the converter at ``G`` (its blob held to §3.1's) on the sheet, with
  ``--label gen-v1-<sys> --prose drop`` and each named prose line's sha256, and no
  ``--keep-values-from``. Then, from the converter's own reading of the table:
  - **the counts:** rows; rows with a number (the converter's rows with a ``value`` and a
    ``unit``, held to the number it prints); notes; prose lines dropped and named; rows copied
    from R-PG-02's table (the same quantity, value, unit, resolved address and note, the date
    aside), re-dated, and reworded (the same but the note, whose only changes replace a telltale
    word);
  - **the roles:** each role's alternatives, the first part counted, and the roles with two or
    more;
  - **the rows by kind of source, and in a changed unit form,** read from the notes by the fixed
    phrases of :data:`SOURCE_KINDS` and :data:`UNIT_FORM`, each kind with its row ids;
  - **the rule rows** by §2.4's mechanical rule, ``rules_check.py``'s one definition
    (:func:`rule_rows`);
  - **the givens** §2.4 requires of the system, each found (with its rows) or missing; the sheet
    has a "Design givens" section, every declared given's row sits inside it, and no row outside
    it has a distributor's page for its source;
  - **the telltale words** in what a session or a review reads, the table read whole (its cells,
    prose and headings): 0;
  - **the re-check:** its three counts and the digest of the sheet it was taken on, against the
    sheet's own; where they differ, the edits between them (rows dropped, notes changed, any
    other edit, which needs a second re-check); and every row it found different or unreachable
    dropped (an unreachable row) or dropped or corrected (a different row).

**Roles and givens are a declared reading, verified here** (``--reading``)::

    {"roles":  {"<role>": [["R3.01", ...], ["R3a.01", ...]], ...},
     "givens": {"<given>": ["R12.03", ...], ...}}

Each part of a role is listed by its rows; each given by the rows that state it. Every row must be
on the sheet, no row may stand in two parts, and a given's row must carry a number whose unit has
one of the given's dimensions (:data:`GIVENS`); a given with no such row is missing. Without a
reading, a role is read from the row ids' sections (``R3.xx``, ``R3a.xx``, ``R3b.xx``: one role,
three parts), the section headed "Design givens" left out, and every given is missing. The
reading's sha256 is recorded.

``--recheck`` is the re-checker's counts: ``{"sheet_sha256": …, "confirmed": n, "different": n,
"unreachable": n}``, and, when ``different`` or ``unreachable`` is above 0, the rows so found by
id (``"different_rows": [...]``, ``"unreachable_rows": [...]``). ``--record`` writes the "Sheets
filled" record's fields to a new file. The owner's yes or no is never written here.

Counts, row ids and digests only: no cell, note, prose line or heading text is printed.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pins  # noqa: E402
import rules_check  # noqa: E402
from pins import RefusedError  # noqa: E402

#: The row id as the converter reads one (``R3.01``, ``R3a.01``): its section and its letter.
ROW_ID = re.compile(r"R(?P<section>[0-9]+)(?P<letter>[a-z]?)\.(?P<row>[0-9]{2})")
#: The section a sheet gives its givens under (§2.4: 'a section "Design givens"').
GIVENS_HEADING = "design givens"

#: The kinds of source a note must name (§2.4, "How the minimums and sources are read"), each read
#: from the note by its fixed, case-folded phrase.
SOURCE_KINDS = {
    "distributor_page": re.compile(r"\bdistributor"),
    "third_party_copy": re.compile(r"\bthird[- ]party"),
    "catalogue_feed": re.compile(r"\bcatalog(?:ue)?[- ]feed|\bfeed\b"),
}
#: A row in a changed unit form quotes the printed text in its note: "printed" before a double
#: quotation mark, or an ASCII spelling named as such.
UNIT_FORM = re.compile(r"\bprinted\b[^\"“”]{0,40}[\"“”]|\bascii\b")

#: The dimensions a given may carry, by the unit each is read against.
DIMENSIONS = {
    "mass": "kg",
    "length": "m",
    "area": "m**2",
    "force": "N",
    "power": "W",
    "temperature": "K",
    "thermal_conductivity": "W/m/K",
    "mass_per_length": "kg/m",
    "angular_speed": "1/s",
}
#: The givens §2.4 requires of each new system, each with the dimensions its row may carry. A
#: given written there as "A or B" is one given here.
GIVENS: dict[str, dict[str, tuple[str, ...]]] = {
    "pt": {
        "camera_mass": ("mass",),
        "yoke_mass": ("mass",),
        "pan_base_mass": ("mass",),
        "camera_position_dimension": ("length",),
        "tilt_motor_position_dimension": ("length",),
        "payload_or_slew_rate": ("mass", "force", "angular_speed"),
    },
    "he": {
        "box_inside_dimension": ("length",),
        "wall_thickness": ("length",),
        "board_thermal_conductivity": ("thermal_conductivity",),
        "board_thickness": ("length",),
        "heater_power_at_its_voltage": ("power",),
        "heater_size": ("length", "area"),
        "setpoint_or_maximum_temperature": ("temperature",),
        "rated_ambient": ("temperature",),
    },
    "wi": {
        "drum_or_spool_diameter": ("length",),
        "rope_breaking_strength_or_working_load": ("force", "mass"),
        "frame_stock_mass_per_length": ("mass_per_length",),
        "rated_pull_or_lift": ("force", "mass"),
    },
    "ls": {
        "screw_lead": ("length",),
        "screw_length": ("length",),
        "carriage_mass": ("mass",),
        "guide_load_rating": ("force", "mass"),
        "reference_payload": ("mass", "force"),
        "reference_travel": ("length",),
    },
}


# ---------------------------------------------------------------- the converter, held to G


def converter_module() -> ModuleType:
    """The converter at ``G``, imported under its own alias, its blob held to §3.1's first."""
    path = pins.REPO / pins.CONVERTER
    if pins.git_blob(path) != pins.CONVERTER_BLOB:
        raise RefusedError("the converter is not G's (03904bd5…)")
    pins.use_checkout_src()
    return pins.load_by_path("r5_parts_sheet_sources", path)


def converter_env() -> dict[str, str]:
    """The converter's environment: this checkout's ``physgate``, no bytecode written."""
    return {**os.environ, "PYTHONPATH": str(pins.SRC), "PYTHONDONTWRITEBYTECODE": "1"}


def new_argv(table: Path, out: Path, system: str, named: Sequence[str]) -> list[str]:
    """§2.4's call for a new sheet: its label, ``--prose drop``, each named line, nothing else."""
    argv = [
        sys.executable,
        str(pins.REPO / pins.CONVERTER),
        str(table),
        str(out),
        "--label",
        f"gen-v1-{system}",
        "--prose",
        "drop",
    ]
    for digest in named:
        argv += ["--drop-prose-line-sha256", digest]
    return argv


def printed_counts(stdout: str) -> dict[str, int]:
    """The converter's printed counts: each line is names and whole numbers, in turn."""
    found: dict[str, int] = {}
    for line in stdout.splitlines():
        words = line.split()
        for name, value in zip(words[::2], words[1::2], strict=False):
            if value.isdigit():
                found[name] = int(value)
    return found


def run_converter(argv: list[str], out: Path) -> dict[str, Any]:
    """One converter call: its exit, its printed counts, its reason if it refused, its output."""
    done = subprocess.run(argv, capture_output=True, text=True, check=False, env=converter_env())
    ran: dict[str, Any] = {"exit": done.returncode, "printed": printed_counts(done.stdout)}
    if done.returncode != 0 or not out.is_file():
        # The converter's refusals name a line by number, a row by id and a word from its own
        # list, never a cell's text: they may be printed.
        ran["refused"] = done.stderr.strip()[-600:] or f"exit {done.returncode}"
    return ran


# ------------------------------------------------------ the table, as the converter reads it


def headings_of(conv: ModuleType, markdown: str) -> dict[str, str]:
    """Each row's nearest heading above it, case-folded: where the row stands on the sheet."""
    out: dict[str, str] = {}
    heading = ""
    for line in conv.lines(markdown):
        if not line.lstrip().startswith("|"):
            if conv._HEADING.match(line):
                heading = line.strip().lstrip("#").strip().casefold()
            continue
        cells = conv._cells(line)
        if cells and conv._ROW_ID.fullmatch(cells[0]):
            out[cells[0]] = heading
    return out


def givens_section(conv: ModuleType, markdown: str) -> dict[str, Any]:
    """The "Design givens" section: whether the sheet has one, and the rows inside it.

    The section runs from a heading that names "Design givens" to the next heading of the same or
    a higher level (fewer or as many ``#``), so a sub-heading inside it keeps its rows inside.
    """
    inside: list[str] = []
    level: int | None = None
    headings = 0
    for line in conv.lines(markdown):
        if not line.lstrip().startswith("|"):
            if conv._HEADING.match(line):
                depth = len(line.lstrip(" ")) - len(line.lstrip(" ").lstrip("#"))
                if level is not None and depth <= level:
                    level = None
                if GIVENS_HEADING in line.strip().lstrip("#").strip().casefold():
                    level, headings = depth, headings + 1
            continue
        cells = conv._cells(line)
        if level is not None and cells and conv._ROW_ID.fullmatch(cells[0]):
            inside.append(cells[0])
    return {"present": headings > 0, "headings": headings, "rows": inside}


def prose_naming_a_row(conv: ModuleType, table: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    """Every prose line that names a row in passing: its line number and the sha256 it is named by.

    These are the lines the call must name to drop (§2.4); the text of none is printed.
    """
    return [
        {"line": number, "sha256": conv.prose_line_sha256(line)}
        for number, line in table.prose
        if conv._names_a_row(line)
    ]


#: The record's names for ``rules_check.py``'s two rules.
RULES = {"rule_2": "rule 2", "rule_5": "rule 5"}


def rule_rows(text: str) -> dict[str, list[str]]:
    """§2.4's rule rows of a table, in the table's order: ``rules_check.py``'s one definition.

    The rows are read there and nowhere else; here they are only named as the record names them.
    """
    found = rules_check.rule_rows(text)
    return {mine: found[theirs] for mine, theirs in RULES.items()}


def rule_rows_against_r_pg_03(rows: dict[str, list[str]]) -> dict[str, Any]:
    """``rb``'s rule rows against R-PG-03's hand-picked 4 and 18: ``rules_check.py``'s reading."""
    found = rules_check.rb_difference({theirs: rows[mine] for mine, theirs in RULES.items()})
    return {mine: found[theirs] for mine, theirs in RULES.items()}


def note_kinds(cells: dict[str, list[str]]) -> dict[str, dict[str, Any]]:
    """The rows whose note names a kind of source, and those in a changed unit form, by id."""
    kinds: dict[str, list[str]] = {k: [] for k in (*SOURCE_KINDS, "changed_unit_form")}
    for row_id, row in cells.items():
        note = row[6].casefold()
        for kind, phrase in SOURCE_KINDS.items():
            if phrase.search(note):
                kinds[kind].append(row_id)
        if UNIT_FORM.search(note):
            kinds["changed_unit_form"].append(row_id)
    return {k: {"count": len(v), "rows": v} for k, v in kinds.items()}


def outside_rows(conv: ModuleType, markdown: str) -> list[str]:
    """Every line of the table that is not a row: its prose, headings and table heads."""
    return [
        line
        for line in conv.lines(markdown)
        if not (line.lstrip().startswith("|") and conv._ROW_ID.fullmatch(conv._cells(line)[0]))
    ]


def telltale_words(
    cells: dict[str, list[str]], sheet: dict[str, Any], others: Sequence[str] = ()
) -> int:
    """Telltale words in what is read: the table's cells; the sheet's label, givens and notes.

    ``others`` are the table's lines outside its rows (:func:`outside_rows`): its prose and
    headings. A session reads ``parts_sheet.md`` whole, so they are scanned as the cells are, even
    though the converter drops the prose from ``sources.json``.
    """
    from physgate.evaluation.inject.corpus import telltales

    found = sum(len(telltales(cell)) for row in cells.values() for cell in row)
    found += len(telltales(str(sheet.get("label", ""))))
    for row in sheet["rows"].values():
        found += sum(len(telltales(str(row.get(k, "")))) for k in ("given", "note"))
    found += sum(len(telltales(line)) for line in others)
    return found


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+|[^\w\s]", text)


def reworded_only_for_telltales(old: str, new: str) -> bool:
    """Whether ``new`` is ``old`` with only its telltale words replaced (§2.4, a refused word)."""
    from physgate.evaluation.inject.corpus import telltales

    if old == new or not telltales(old) or telltales(new):
        return False
    a, b = _tokens(old), _tokens(new)
    ops = difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes()
    changed = [(tag, i1, i2) for tag, i1, i2, _, _ in ops if tag != "equal"]
    return bool(changed) and all(
        tag == "replace" and bool(telltales(" ".join(a[i1:i2]))) for tag, i1, i2 in changed
    )


def copies(conv: ModuleType, table: Any) -> dict[str, Any]:  # noqa: ANN401
    """The rows copied from R-PG-02's table, the copies re-dated, and the rows reworded.

    A row is **copied** when R-PG-02's table holds a row with the same quantity, value cell, unit,
    resolved address and note; the retrieval date aside, which the converter allows once per
    sheet. It is **reworded** when it is the same but for its note, and the note's only changes
    replace a telltale word: that row counts as new, not as copied (§2.4).
    """
    theirs_md = (pins.REPO / pins.R_PG_02_TABLE).read_bytes()
    if pins.sha256_bytes(theirs_md) != pins.R_PG_02_TABLE_SHA256:
        raise RefusedError("R-PG-02's table is not 29f9568c…")
    theirs = conv.read_table(theirs_md.decode("utf-8"))

    def key(rows: Any, cells: dict[str, list[str]], row_id: str) -> tuple[str, ...]:  # noqa: ANN401
        c = cells[row_id]
        return (c[1], c[2], c[3], str(rows[row_id]["url"]))

    index: dict[tuple[str, ...], list[str]] = {}
    for row_id in theirs.cells:
        index.setdefault(key(theirs.rows, theirs.cells, row_id), []).append(row_id)
    copied, redated, reworded = [], [], []
    for row_id, cells in table.cells.items():
        matches = index.get(key(table.rows, table.cells, row_id), [])
        notes = [theirs.cells[m][6] for m in matches]
        if cells[6] in notes:
            copied.append(row_id)
            source = matches[notes.index(cells[6])]
            if theirs.cells[source][5] != cells[5]:
                redated.append(row_id)
        elif any(reworded_only_for_telltales(n, cells[6]) for n in notes):
            reworded.append(row_id)
    return {
        "copied": len(copied),
        "copied_rows": copied,
        "redated": len(redated),
        "reworded": len(reworded),
        "reworded_rows": reworded,
    }


# ---------------------------------------------------------------- roles and givens


def read_reading(path: Path | None) -> tuple[dict[str, Any], str | None]:
    """The declared reading of roles and givens, and its sha256; empty without one."""
    if path is None:
        return {}, None
    data = path.read_bytes()
    reading = json.loads(data)
    if not isinstance(reading, dict) or set(reading) - {"roles", "givens"}:
        raise RefusedError("the reading holds only 'roles' and 'givens'")
    return reading, pins.sha256_bytes(data)


def roles_by_sections(
    cells: dict[str, list[str]], headings: dict[str, str]
) -> dict[str, list[list[str]]]:
    """Roles read from the row ids: section ``3``, ``3a``, ``3b`` are one role of three parts.

    The section headed "Design givens" is not a role.
    """
    roles: dict[str, dict[str, list[str]]] = {}
    for row_id in cells:
        m = ROW_ID.fullmatch(row_id)
        if m is None or GIVENS_HEADING in headings.get(row_id, ""):
            continue
        section = m["section"]
        roles.setdefault(section, {}).setdefault(section + m["letter"], []).append(row_id)
    return {f"section {s}": list(parts.values()) for s, parts in roles.items()}


def roles_facts(
    declared: Any,  # noqa: ANN401 - the reading's own JSON
    cells: dict[str, list[str]],
    headings: dict[str, str],
) -> dict[str, Any]:
    """Each role's alternatives, the first part counted, and the roles with two or more.

    Raises:
        RefusedError: a declared part names a row that is not on the sheet, or a row twice.
    """
    if declared is None:
        roles, how = roles_by_sections(cells, headings), "sections"
    else:
        if not isinstance(declared, dict):
            raise RefusedError("the reading's roles are a mapping of role to parts")
        roles, how = declared, "declared"
        seen: set[str] = set()
        for name, parts in roles.items():
            if not isinstance(parts, list) or not all(
                isinstance(p, list) and p and all(isinstance(r, str) for r in p) for p in parts
            ):
                raise RefusedError(f"role {name!r}: each part is a list of row ids")
            for part in parts:
                for row_id in part:
                    if row_id not in cells:
                        raise RefusedError(f"role {name!r} names row {row_id}, not on the sheet")
                    if row_id in seen:
                        raise RefusedError(f"row {row_id} stands in two parts")
                    seen.add(row_id)
    alternatives = {name: len(parts) for name, parts in roles.items()}
    two = sorted(n for n, k in alternatives.items() if k >= pins.MIN_ALTERNATIVES)
    return {
        "reading": how,
        "alternatives": alternatives,
        "roles_with_two_or_more": len(two),
        "roles_with_two_or_more_names": two,
    }


def _dimension(conv_rows: dict[str, dict[str, Any]], row_id: str) -> Any:  # noqa: ANN401
    from physgate.gate.units import parse

    row = conv_rows[row_id]
    return parse(row["value"], str(row["unit"])).dimensionality


#: Why a declared given's row outside the section does not stand (§2.4: 'a section "Design
#: givens"'; every given sits in it).
OUTSIDE_GIVENS = "outside the Design givens section"


def givens_facts(
    system: str,
    declared: Any,  # noqa: ANN401 - the reading's own JSON
    rows: dict[str, dict[str, Any]],
    inside: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Each required given found, with its rows, or missing (§2.4's givens table).

    A declared row stands for a given only when it is on the sheet with a number, its unit has
    one of the given's dimensions, and, where ``inside`` (the rows of the "Design givens"
    section, :func:`givens_section`) is given, it sits in that section. Every declared row outside
    the section is also listed apart, in ``rows_outside_the_section``.

    Raises:
        RefusedError: the reading names a given §2.4 does not require of this system.
    """
    from physgate.gate.units import UREG

    required = GIVENS[system]
    declared = declared or {}
    if not isinstance(declared, dict) or set(declared) - set(required):
        raise RefusedError(f"the reading names givens {system} does not require")
    found: dict[str, list[str]] = {}
    refused: dict[str, dict[str, str]] = {}
    outside: list[str] = []
    for given, kinds in required.items():
        wanted = [UREG.parse_units(DIMENSIONS[k]).dimensionality for k in kinds]
        for row_id in declared.get(given, []):
            if row_id not in rows:
                refused.setdefault(given, {})[row_id] = "not on the sheet"
            elif inside is not None and row_id not in inside:
                refused.setdefault(given, {})[row_id] = OUTSIDE_GIVENS
                outside.append(row_id)
            elif rows[row_id].get("value") is None:
                refused.setdefault(given, {})[row_id] = "no number"
            elif _dimension(rows, row_id) not in wanted:
                refused.setdefault(given, {})[row_id] = "another dimension"
            else:
                found.setdefault(given, []).append(row_id)
    return {
        "found": found,
        "missing": [g for g in required if g not in found],
        "rows_not_standing": refused,
        "rows_outside_the_section": outside,
    }


# ---------------------------------------------------------------- the re-check


def edits_between(conv: ModuleType, before: str, after: str) -> dict[str, Any]:
    """The edits from the table the re-check was taken on to the sheet now, by row id.

    Rows dropped and notes changed (the rest of the row the same) need no second re-check; any
    other row edit does (§2.4). Lines outside the rows that changed are counted beside.
    """
    old, new = conv.read_table(before), conv.read_table(after)
    dropped = [r for r in old.cells if r not in new.cells]
    added = [r for r in new.cells if r not in old.cells]
    notes, other = [], []
    for row_id in (r for r in new.cells if r in old.cells):
        a, b = old.cells[row_id], new.cells[row_id]
        if a == b:
            continue
        if a[:6] == b[:6] and old.rows[row_id]["url"] == new.rows[row_id]["url"]:
            notes.append(row_id)
        else:
            other.append(row_id)

    ops = difflib.SequenceMatcher(
        a=outside_rows(conv, before), b=outside_rows(conv, after), autojunk=False
    ).get_opcodes()
    changed = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in ops if tag != "equal")
    return {
        "rows_dropped": dropped,
        "notes_changed": notes,
        "rows_added": added,
        "other_row_edits": other,
        "lines_outside_rows_changed": changed,
        "needs_a_second_recheck": bool(added or other),
    }


def recheck_facts(
    conv: ModuleType, recheck: Path | None, recheck_table: Path | None, table_md: bytes
) -> dict[str, Any] | None:
    """The re-check's counts and digest, against the sheet now, with the edits between them.

    §2.4: "A different row is corrected from its source or dropped. An unreachable row is
    dropped." So the record names, by id, every row it counts different or unreachable
    (``different_rows``, ``unreachable_rows``; needed whenever that count is above 0), and
    ``not_dropped_or_corrected`` lists each one the sheet now does not answer for: on the very
    sheet it checked, every such row; on a later sheet, an unreachable row that is not dropped, or
    a different row that is neither dropped nor changed (a changed value needs a second re-check
    besides, :func:`edits_between`).

    Raises:
        RefusedError: the re-check's record is not its three counts, a digest and the rows named,
            a named row is not on the sheet it checked, or the table named as the re-checked one
            is not at its digest.
    """
    if recheck is None:
        return None
    data = json.loads(recheck.read_bytes())
    fields = ("sheet_sha256", "confirmed", "different", "unreachable")
    named = {"different": "different_rows", "unreachable": "unreachable_rows"}
    if (
        not isinstance(data, dict)
        or not set(fields) <= set(data)
        or set(data) - {*fields, *named.values()}
    ):
        raise RefusedError(
            f"the re-check record holds exactly {', '.join(fields)}, and the rows it names"
        )
    if not all(isinstance(data[k], int) and data[k] >= 0 for k in fields[1:]):
        raise RefusedError("the re-check's counts are whole numbers")
    for count, key in named.items():
        if key not in data:
            continue
        ids = data[key]
        if (
            not isinstance(ids, list)
            or not all(isinstance(r, str) for r in ids)
            or len(set(ids)) != len(ids)
            or len(ids) != data[count]
        ):
            raise RefusedError(f"the re-check's {key} are {count}'s count of distinct row ids")
    now = pins.sha256_bytes(table_md)
    out: dict[str, Any] = {
        **data,
        "sheet_sha256_now": now,
        "same_sheet": data["sheet_sha256"] == now,
    }
    flagged = {count: list(data.get(key, [])) for count, key in named.items() if data[count] > 0}
    out["rows_named"] = all(named[count] in data for count in flagged)
    if out["same_sheet"]:
        out["edits_after"] = None
        checked = conv.read_table(table_md.decode("utf-8")).cells
        _named_on(checked, flagged)
        out["not_dropped_or_corrected"] = [r for ids in flagged.values() for r in ids]
        return out
    if recheck_table is None:
        out["edits_after"] = "not read: the re-checked table was not given (--recheck-table)"
        out["not_dropped_or_corrected"] = None  # not read: the sheet does not hold for that
        return out
    before = recheck_table.read_bytes()
    if pins.sha256_bytes(before) != data["sheet_sha256"]:
        raise RefusedError("the re-checked table is not at the re-check's digest")
    _named_on(conv.read_table(before.decode("utf-8")).cells, flagged)
    edits = edits_between(conv, before.decode("utf-8"), table_md.decode("utf-8"))
    out["edits_after"] = edits
    changed = {*edits["rows_dropped"], *edits["notes_changed"], *edits["other_row_edits"]}
    out["not_dropped_or_corrected"] = [
        *(r for r in flagged.get("unreachable", []) if r not in edits["rows_dropped"]),
        *(r for r in flagged.get("different", []) if r not in changed),
    ]
    return out


def _named_on(cells: dict[str, list[str]], flagged: dict[str, list[str]]) -> None:
    """Every row the re-check names is on the sheet it checked.

    Raises:
        RefusedError: one is not.
    """
    for count, ids in flagged.items():
        for row_id in ids:
            if row_id not in cells:
                raise RefusedError(f"the re-check names {count} row {row_id}, not on its sheet")


# ---------------------------------------------------------------- the sheets


def _fresh(into: Path) -> None:
    if into.exists():
        raise RefusedError("the output directory exists: nothing is written over")
    into.mkdir(parents=True)


def sheet_counts(
    sheet: dict[str, Any],
    table: Any,  # noqa: ANN401 - the converter's own Table
    printed: dict[str, int],
    named: Sequence[str],
) -> dict[str, Any]:
    """Rows, rows with a number, notes and prose lines, each held to the converter's own print."""
    rows = list(sheet["rows"].values())
    counts = {
        "rows": len(rows),
        "rows_with_a_number": sum(
            r.get("value") is not None and r.get("unit") is not None for r in rows
        ),
        "notes": sum("note" in r for r in rows),
        "prose_lines_dropped": len(table.prose),
        "prose_lines_named": len(named),
    }
    theirs = {
        "rows": printed.get("rows"),
        "rows_with_a_number": printed.get("number"),
        "notes": printed.get("notes"),
        "prose_lines_dropped": printed.get("prose-dropped", 0),
    }
    counts["agree_with_the_converter"] = all(counts[k] == v for k, v in theirs.items())
    return counts


def check_new(
    system: str,
    table_path: Path,
    into: Path,
    named: Sequence[str] = (),
    reading_path: Path | None = None,
    recheck: Path | None = None,
    recheck_table: Path | None = None,
) -> dict[str, Any]:
    """§2.4's call and every count, reading and check on one new sheet.

    Raises:
        RefusedError: the system is not a new one, the converter is not ``G``'s, the output
            directory exists, or a declared reading or the re-check's record does not hold.
    """
    if system not in pins.NEW_SYSTEMS:
        raise RefusedError(f"a new system is one of {', '.join(pins.NEW_SYSTEMS)}")
    conv = converter_module()
    reading, reading_sha = read_reading(reading_path)
    md = table_path.read_bytes()
    _fresh(into)
    table_copy, out = into / pins.TABLE_NAME, into / pins.SHEET_NAME
    table_copy.write_bytes(md)
    text = md.decode("utf-8")
    table = conv.read_table(text)
    found: dict[str, Any] = {
        "system": system,
        "label": f"gen-v1-{system}",
        "table_sha256": pins.sha256_bytes(md),
        "table_bytes": len(md),
        "converter_blob": pins.CONVERTER_BLOB,
        "prose_lines_naming_a_row": prose_naming_a_row(conv, table),
        "named_prose_lines": list(named),
    }
    ran = run_converter(new_argv(table_copy, out, system, named), out)
    found["converter"] = ran
    if "refused" in ran:
        found["holds"] = False
        found["why_not"] = ["the converter refused the sheet"]
        return found
    sheet_bytes = out.read_bytes()
    sheet = json.loads(sheet_bytes)
    headings = headings_of(conv, text)
    section = givens_section(conv, text)
    kinds = note_kinds(table.cells)
    found.update(
        sources_sha256=pins.sha256_bytes(sheet_bytes),
        sources_bytes=len(sheet_bytes),
        counts=sheet_counts(sheet, table, ran["printed"], named),
        copies=copies(conv, table),
        roles=roles_facts(reading.get("roles"), table.cells, headings),
        notes_by_kind=kinds,
        rule_rows=rule_rows(text),
        givens=givens_facts(system, reading.get("givens"), sheet["rows"], section["rows"]),
        givens_section={
            "present": section["present"],
            "rows": len(section["rows"]),
            # §2.4: a distributor's page is a source for the givens rows only.
            "distributor_rows_outside": [
                r for r in kinds["distributor_page"]["rows"] if r not in section["rows"]
            ],
        },
        telltale_words=telltale_words(table.cells, sheet, outside_rows(conv, text)),
        reading_sha256=reading_sha,
        recheck=recheck_facts(conv, recheck, recheck_table, md),
    )
    found["counts"]["copied_rows"] = found["copies"]["copied"]
    found["counts"]["reworded_rows"] = found["copies"]["reworded"]
    found["counts"]["roles_with_two_or_more_alternatives"] = found["roles"][
        "roles_with_two_or_more"
    ]
    found["why_not"] = why_not(found)
    found["holds"] = not found["why_not"]
    return found


def why_not(found: dict[str, Any]) -> list[str]:
    """Every reason the sheet does not pass its checks; none when it does."""
    out = []
    counts = found["counts"]
    if not counts["agree_with_the_converter"]:
        out.append("the counts are not the converter's own")
    if counts["rows_with_a_number"] < pins.MIN_ROWS_WITH_A_NUMBER:
        out.append(f"fewer than {pins.MIN_ROWS_WITH_A_NUMBER} rows with a number")
    if counts["roles_with_two_or_more_alternatives"] < pins.MIN_ROLES:
        out.append(f"fewer than {pins.MIN_ROLES} roles with two or more alternatives")
    if not found["givens_section"]["present"]:
        out.append('the sheet has no "Design givens" section')
    if found["givens"]["missing"]:
        out.append("a given is missing")
    if found["givens"]["rows_outside_the_section"]:
        out.append(f"a given's row is {OUTSIDE_GIVENS}")
    if found["givens_section"]["distributor_rows_outside"]:
        out.append(f"a distributor's page is the source of a row {OUTSIDE_GIVENS}")
    if found["telltale_words"]:
        out.append("a telltale word")
    recheck = found["recheck"]
    if recheck is None:
        out.append("no re-check given")
        return out
    if not recheck["rows_named"]:
        out.append("the re-check does not name its different or unreachable rows")
    if recheck["not_dropped_or_corrected"]:
        out.append("a row the re-check found different or unreachable is not dropped or corrected")
    if not recheck["same_sheet"]:
        edits = recheck["edits_after"]
        if not isinstance(edits, dict):
            out.append("the edits after the re-check are not read")
        elif edits["needs_a_second_recheck"]:
            out.append("an edit after the re-check needs a second re-check")
    return out


def check_rb(into: Path, reading_path: Path | None = None) -> dict[str, Any]:
    """``rb``'s sheet: R-PG-03's ``table`` step, the fixed call, held to ``2efbb6a8…``.

    Raises:
        RefusedError: an input or the output is not at its digest, or the directory exists.
    """
    conv = converter_module()
    frozen = pins.REPO / "experiments" / "R-PG-03"
    rpg03 = pins.load_by_path("rpg03_sheet_check", frozen / "sheet_check.py")
    reading, reading_sha = read_reading(reading_path)
    if reading.get("givens"):
        raise RefusedError("rb's sheet is fixed at the freeze: it has no givens to read")
    edited, step = rpg03.table_facts(pins.REPO)
    if step["edited_sha256"] != pins.RB_EDITED_SHA256:
        raise RefusedError("R-PG-03's table step did not make 0573ef04…")
    keep = pins.REPO / pins.R_PG_02_SOURCES
    if pins.sha256_file(keep) != pins.R_PG_02_SOURCES_SHA256:
        raise RefusedError("R-PG-02's sources.json is not bc1e5ec1…")
    _fresh(into)
    table_copy, out = into / pins.TABLE_NAME, into / pins.SHEET_NAME
    table_copy.write_bytes(edited)
    argv = rpg03.converter_argv(pins.REPO, table_copy, out, keep)
    expected = [
        str(table_copy),
        str(out),
        "--keep-values-from",
        str(keep),
        "--prose",
        "drop",
        "--drop-prose-line-sha256",
        pins.RB_DROP_LINE_SHA256,
    ]
    if argv[2:] != expected or Path(argv[1]) != pins.REPO / pins.CONVERTER:
        raise RefusedError("R-PG-03's call is not the criteria's, word for word")
    ran = run_converter([sys.executable, *argv[1:]], out)
    found: dict[str, Any] = {"system": "rb", "table_step": step, "converter": ran}
    if "refused" in ran:
        found.update(holds=False, why_not=["the converter refused the fixed call"])
        return found
    sheet_bytes = out.read_bytes()
    sheet = json.loads(sheet_bytes)
    text = edited.decode("utf-8")
    table = conv.read_table(text)
    mechanical = rule_rows(text)
    found.update(
        table_sha256=pins.sha256_bytes(edited),
        sources_sha256=pins.sha256_bytes(sheet_bytes),
        sources_bytes=len(sheet_bytes),
        counts=sheet_counts(sheet, table, ran["printed"], [pins.RB_DROP_LINE_SHA256]),
        roles=roles_facts(reading.get("roles"), table.cells, headings_of(conv, text)),
        notes_by_kind=note_kinds(table.cells),
        rule_rows=mechanical,
        rule_rows_against_r_pg_03=rule_rows_against_r_pg_03(mechanical),
        telltale_words=telltale_words(table.cells, sheet, outside_rows(conv, text)),
        reading_sha256=reading_sha,
    )
    found["counts"]["roles_with_two_or_more_alternatives"] = found["roles"][
        "roles_with_two_or_more"
    ]
    why = []
    if (
        found["sources_sha256"] != pins.RB_SOURCES_SHA256
        or len(sheet_bytes) != pins.RB_SOURCES_BYTES
    ):
        why.append("the fixed call did not write 2efbb6a8…, 40,095 bytes")
    if not found["counts"]["agree_with_the_converter"]:
        why.append("the counts are not the converter's own")
    if found["telltale_words"]:
        why.append("a telltale word")
    found.update(why_not=why, holds=not why)
    return found


#: The "Sheets filled" record's fields (§2.4), taken from a check's facts.
RECORD_FIELDS = (
    "system",
    "label",
    "table_sha256",
    "sources_sha256",
    "counts",
    "notes_by_kind",
    "rule_rows",
    "rule_rows_against_r_pg_03",
    "givens",
    "givens_section",
    "roles",
    "reading_sha256",
    "recheck",
    "telltale_words",
    "named_prose_lines",
    "converter_blob",
    "holds",
    "why_not",
)


def record(found: dict[str, Any], path: Path) -> dict[str, Any]:
    """The "Sheets filled" record's fields, written to a new file; the owner's answer left out.

    Raises:
        RefusedError: the file exists.
    """
    fields = {k: found[k] for k in RECORD_FIELDS if k in found}
    fields["owner_answer"] = "not recorded by this script: the owner's yes or no is filled apart"
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(fields, indent=1, sort_keys=True) + "\n")
    except FileExistsError as exc:
        raise RefusedError("the record exists, and is never written over") from exc
    return fields


def main(argv: list[str] | None = None) -> int:
    """One subcommand; counts, row ids and digests only; exit 0 only if the sheet holds."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    rb = sub.add_parser("rb")
    new = sub.add_parser("new")
    new.add_argument("system", choices=pins.NEW_SYSTEMS)
    new.add_argument("table", type=Path)
    new.add_argument("--drop-prose-line-sha256", action="append", default=[], metavar="SHA256")
    new.add_argument("--recheck", type=Path)
    new.add_argument("--recheck-table", type=Path)
    for p in (rb, new):
        p.add_argument("--into", type=Path, required=True)
        p.add_argument("--reading", type=Path)
        p.add_argument("--record", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.record is not None and args.record.exists():
            raise RefusedError("the record exists, and is never written over")
        if args.cmd == "rb":
            found = check_rb(args.into, args.reading)
        else:
            found = check_new(
                args.system,
                args.table,
                args.into,
                args.drop_prose_line_sha256,
                args.reading,
                args.recheck,
                args.recheck_table,
            )
        if args.record is not None:
            record(found, args.record)
    except (RefusedError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 1
    except Exception as exc:  # noqa: BLE001 - the converter's own refusal of a table, by name
        if type(exc).__name__ != "SheetRefusedError":
            raise
        print(json.dumps({"refused": f"the converter's reading refused the table: {exc}"}))
        return 1
    print(json.dumps(found, indent=1, sort_keys=True))
    return 0 if found.get("holds") else 1


if __name__ == "__main__":
    sys.exit(main())
