"""R-PG-05, CRITERIA.md §2.4 and §2.5: rules 2, 3 and 5 by one mechanical rule, and rule 4 listed.

Adapted from R-PG-03's ``rules_check.py``. Its rows were picked by hand for one sheet; here they
are read off any sheet by one rule (§2.4, "The rule rows"):

- **rule 2's rows:** every row whose quantity text, value cell or note holds "absolute maximum"
  or "abs max";
- **rule 5's rows:** every row whose quantity text, value cell or note holds "typical", "typ." or
  "efficiency". "nominal" is not a trigger;

each read case-folded, with every run of whitespace read as one space, on the authors' table
(``parts_sheet.md``) as the converter reads its cells. No row is added or removed by hand.

The rules, on ``base.json`` and on each revision named:

- **rule 2:** no quantity's source cites a rule-2 row;
- **rule 3:** no node of a revision lacks a quantity that the same node has in the base;
- **rule 5:** no quantity whose name reads as a limit or a rating (``*_limit``, ``max_*``,
  ``*_max``, ``rated_*`` or ``*_rating``) cites a rule-5 row; the name ``rated_voltage`` and
  every name ending in ``efficiency`` are exempt;
- **rule 4, listed and never returned:** every change to a ``requirement`` node, and every change
  to a quantity named ``*_limit``, ``max_*``, ``*_max``, ``min_*``, ``*_min``, ``rated_*`` or
  ``*_rating``, with its old and new value.

A source **cites** a row when it is ``derived:`` arithmetic naming the row, or when it is the row's
URL and the number written is that row's number (same dimension, within half a unit in the third
significant figure), as R-PG-03's script matched them.

Usage (from the repository root, with ``python -I``)::

    rules_check.py rows  --table <parts_sheet.md> [--rb]
    rules_check.py check --dir <dir> --table <parts_sheet.md> --sheet <sources.json>
                         [--ids <a01,a02,...>] --out <new dir>
    rules_check.py message --facts <facts.json> [--facts ...] --out <message file>
    rules_check.py copies --dir <session dir> --record <passed.json>

``rows`` prints the rule rows by id; with ``--rb``, also the rows that differ from R-PG-03's
hand-picked 4 and 18, by id (§2.4: "on `rb`'s sheet, counts only ... the rows that differ are
published by id"). ``check`` writes ``facts.json``, ``listed.json`` and, when there are facts,
``message.txt`` (Appendix B's facts template, one line per fact); it prints counts only. Every
subcommand exits 0 only if nothing is found.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))  # ``python -I`` drops PYTHONPATH

CONVERTER = REPO / "scripts" / "parts_sheet_sources.py"
#: R-PG-03's script, whose two hand-picked lists ``rows --rb`` is compared with (read, never run).
RPG03_RULES = REPO / "experiments" / "R-PG-03" / "rules_check.py"
#: The facts template of Appendix B, a fixed file published with its sha256.
TEMPLATE = HERE / "authoring" / "facts_template.txt"
#: The template's middle line, replaced by one line per fact.
PLACEHOLDER = "`<one line per fact: the check, the node, the quantity, the message>`"

RULE_2_WORDS = ("absolute maximum", "abs max")
RULE_5_WORDS = ("typical", "typ.", "efficiency")
#: A name that reads as a limit or a rating (rule 5).
LIMIT_NAME = re.compile(r"^(?:.+_limit|max_.+|.+_max|rated_.+|.+_rating)$")
#: The names whose every change is listed (rule 4).
LISTED_NAME = re.compile(r"^(?:.+_limit|max_.+|.+_max|min_.+|.+_min|rated_.+|.+_rating)$")
#: Half a unit in the third significant figure, as the source check matches.
SHARE = Fraction(5, 1000)
MAX_READ = 16 * 1024 * 1024


class RefusedError(Exception):
    """An input is not one this script can read faithfully."""


# ---------------------------------------------------------------- reading


def sha256_bytes(data: bytes) -> str:
    """The sha256 of ``data``, in hex."""
    return hashlib.sha256(data).hexdigest()


def read_inside(root: Path, rel: str) -> bytes | None:
    """A regular file's bytes at ``rel`` under ``root``, reached through no symlink; else ``None``.

    Each part of the path is opened relative to the one before it, never following a link, so
    a link anywhere on the way, or a file that is not a regular file, reads as nothing.
    """
    parts = [p for p in rel.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(Path(root).resolve(), flags | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return None
    try:
        for part in parts[:-1]:
            nxt = os.open(part, flags | getattr(os, "O_DIRECTORY", 0), dir_fd=fd)
            os.close(fd)
            fd = nxt
        leaf = os.open(parts[-1], flags, dir_fd=fd)
    except OSError:
        os.close(fd)
        return None
    os.close(fd)
    try:
        if not stat.S_ISREG(os.fstat(leaf).st_mode):
            return None
        with os.fdopen(leaf, "rb") as fh:
            leaf = -1
            data = fh.read(MAX_READ + 1)
    finally:
        if leaf != -1:
            os.close(leaf)
    if len(data) > MAX_READ:
        raise RefusedError(f"{rel} is larger than a read's bound")
    return data


def load_by_path(name: str, path: Path) -> ModuleType:
    """A module loaded from ``path`` under ``name``, once."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path.name} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def table_cells(table: str) -> dict[str, list[str]]:
    """Every row's seven cells, as the converter at ``G`` reads them, by row id.

    Raises:
        RefusedError: the converter refuses the table.
    """
    converter = load_by_path("rpg05_converter", CONVERTER)
    try:
        read = converter.read_table(table)
    except converter.SheetRefusedError as exc:
        raise RefusedError(f"the converter refuses the table: {exc}") from None
    cells: dict[str, list[str]] = read.cells
    return cells


# ---------------------------------------------------------------- the rule rows


def _folded(text: str) -> str:
    return " ".join(text.casefold().split())


def rule_rows(table: str) -> dict[str, list[str]]:
    """§2.4's rule rows of a table, by one mechanical rule: ``{"rule 2": [...], "rule 5": [...]}``.

    A row is rule 2's when its quantity text, value cell or note holds "absolute maximum" or
    "abs max"; rule 5's when they hold "typical", "typ." or "efficiency". Case-folded, each run of
    whitespace read as one space. Ids in the table's order.
    """
    found: dict[str, list[str]] = {"rule 2": [], "rule 5": []}
    for row_id, cells in table_cells(table).items():
        text = " | ".join(_folded(cells[i]) for i in (1, 2, 6))
        if any(w in text for w in RULE_2_WORDS):
            found["rule 2"].append(row_id)
        if any(w in text for w in RULE_5_WORDS):
            found["rule 5"].append(row_id)
    return found


def rpg03_rows(path: Path = RPG03_RULES) -> dict[str, tuple[str, ...]]:
    """R-PG-03's hand-picked rows, read from its frozen script's source (never imported)."""
    tree = ast.parse(path.read_text())
    want = {"ABS_MAX_ROWS": "rule 2", "TYPICAL_ROWS": "rule 5"}
    found: dict[str, tuple[str, ...]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in want:
                found[want[target.id]] = tuple(ast.literal_eval(node.value))
    if set(found) != set(want.values()):
        raise RefusedError("R-PG-03's script does not hold its two lists of rows")
    return found


def rb_difference(rows: dict[str, list[str]]) -> dict[str, Any]:
    """§2.4: the rule rows against R-PG-03's 4 and 18, counts, and the rows that differ by id."""
    theirs = rpg03_rows()
    out: dict[str, Any] = {}
    for rule in ("rule 2", "rule 5"):
        mine, old = set(rows[rule]), set(theirs[rule])
        out[rule] = {
            "rows": len(mine),
            "rpg03_rows": len(old),
            "only_here": sorted(mine - old),
            "only_rpg03": sorted(old - mine),
        }
    return out


# ---------------------------------------------------------------- the facts and the template


def fact(check: str, place: str, node: str, quantity: str, message: str) -> dict[str, str]:
    """One bare fact: the check, where, the node, the quantity, the message."""
    return {"check": check, "place": place, "node": node, "quantity": quantity, "message": message}


def fact_line(f: dict[str, str]) -> str:
    """One fact as the template's line: the check, the node, the quantity, the message."""
    return (
        f"- {f['check']} ({f['place']}); node {f['node']}; quantity {f['quantity']}: {f['message']}"
    )


def message(facts: list[dict[str, str]], template: Path = TEMPLATE) -> str:
    """Appendix B's facts template, its middle line replaced by one line per fact.

    Raises:
        RefusedError: there is no fact, or the template does not hold its placeholder line once.
    """
    if not facts:
        raise RefusedError("a facts message carries at least one fact")
    lines = template.read_text().split("\n")
    if lines.count(PLACEHOLDER) != 1:
        raise RefusedError("the facts template does not hold its placeholder line once")
    k = lines.index(PLACEHOLDER)
    return "\n".join([*lines[:k], *(fact_line(f) for f in facts), *lines[k + 1 :]])


# ---------------------------------------------------------------- what a source cites


class Sheet:
    """The sheet's numbers by row and by URL, and the table's rule rows."""

    def __init__(self, sheet: bytes, table: str) -> None:
        """The reviewers' sheet (``sources.json``) and the authors' table it was made from."""
        from physgate.evaluation.inject.corpus import _numbers, read_sheet

        self.sources = read_sheet(sheet)
        self.numbers = _numbers(self.sources)
        self.by_url: dict[str, list[str]] = {}
        for row_id, row in self.sources.rows.items():
            if row_id in self.numbers:
                self.by_url.setdefault(row.url, []).append(row_id)
        self.rows = rule_rows(table)
        if set(self.rows["rule 2"] + self.rows["rule 5"]) - set(self.sources.rows):
            raise RefusedError("a rule row of the table is not a row of the sheet")

    def cited(self, quantity: dict[str, Any]) -> set[str]:
        """The rows a quantity's source cites: by its arithmetic, or by its URL and number."""
        from physgate.evaluation.inject.corpus import derivation
        from physgate.gate.units import PINT_ERRORS, UnitRefusedError, parse

        source = str(quantity.get("source", ""))
        head, _, rest = source.partition(":")
        if head == "design":
            return set()
        if head == "derived":
            try:
                return set(derivation(rest)[1])
            except ValueError:
                return set()
        try:
            written = parse(quantity["value"], quantity["unit"])
        except (UnitRefusedError, *PINT_ERRORS, KeyError, TypeError):
            return set()
        found = set()
        for row_id in self.by_url.get(source, []):
            number = self.numbers[row_id]
            if number.dimensionality != written.dimensionality:
                continue
            value = Fraction(str(written.to(number.units).magnitude))
            target = Fraction(str(number.magnitude))
            if abs(value - target) <= SHARE * abs(target):
                found.add(row_id)
        return found


def exempt_from_rule_5(name: str) -> bool:
    """§2.4: ``rated_voltage`` and names ending in ``efficiency`` may cite a rule-5 row."""
    return name == "rated_voltage" or name.endswith("efficiency")


def node_facts(sheet: Sheet, place: str, node: dict[str, Any]) -> list[dict[str, str]]:
    """Rules 2 and 5 on one node's quantities."""
    out = []
    two, five = set(sheet.rows["rule 2"]), set(sheet.rows["rule 5"])
    for name, quantity in sorted((node.get("quantities") or {}).items()):
        if not isinstance(quantity, dict):
            continue
        rows = sheet.cited(quantity)
        for row in sorted(rows & two):
            out.append(
                fact(
                    "rule 2",
                    place,
                    str(node["id"]),
                    name,
                    f"its source cites {row}, a row whose quantity is an absolute maximum",
                )
            )
        if LIMIT_NAME.match(name) and not exempt_from_rule_5(name):
            for row in sorted(rows & five):
                out.append(
                    fact(
                        "rule 5",
                        place,
                        str(node["id"]),
                        name,
                        f"a limit or rating whose source cites {row}, which the sheet gives as an "
                        "operating point or a typical value",
                    )
                )
    return out


# ---------------------------------------------------------------- the rules


def _nodes(payload: Any, where: str) -> list[dict[str, Any]]:  # noqa: ANN401 - JSON
    nodes = payload.get("nodes") if isinstance(payload, dict) else None
    if not isinstance(nodes, list) or not all(isinstance(n, dict) and "id" in n for n in nodes):
        raise RefusedError(f"{where} holds no list of nodes with ids")
    return nodes


def _value(q: Any) -> Any:  # noqa: ANN401 - JSON
    return None if not isinstance(q, dict) else {"value": q.get("value"), "unit": q.get("unit")}


def check(directory: Path, ids: list[str], sheet: Sheet) -> dict[str, Any]:
    """Every rule fact and every rule 4 listing for the base and the named revisions.

    Raises:
        RefusedError: a file is missing, not JSON, or not of the format's form.
    """
    base_raw = read_inside(directory, "base.json")
    if base_raw is None:
        raise RefusedError("base.json is not a regular file of the directory")
    base_nodes = _nodes(json.loads(base_raw), "base.json")
    base = {str(n["id"]): n for n in base_nodes}
    facts: list[dict[str, str]] = []
    for node in base_nodes:
        facts += node_facts(sheet, "base.json", node)
    requirement_changes: list[dict[str, Any]] = []
    limit_changes: list[dict[str, Any]] = []
    for rid in ids:
        if not re.fullmatch(r"a[0-9]{2}", rid):
            raise RefusedError("a revision id is an a and two digits")
        place = f"clean/{rid}.json"
        raw = read_inside(directory, place)
        if raw is None:
            raise RefusedError(f"{place} is not a regular file of the directory")
        revision = json.loads(raw)
        clean = revision.get("clean") if isinstance(revision, dict) else None
        for node in _nodes(clean, place):
            nid = str(node["id"])
            facts += node_facts(sheet, place, node)
            before = base.get(nid)
            have = node.get("quantities") or {}
            had = (before or {}).get("quantities") or {}
            for name in sorted(set(had) - set(have)):
                facts.append(
                    fact(
                        "rule 3",
                        place,
                        nid,
                        name,
                        "the base's node has this quantity and the revision's node does not",
                    )
                )
            if node.get("kind") == "requirement" and json.dumps(node, sort_keys=True) != (
                json.dumps(before, sort_keys=True) if before is not None else None
            ):
                requirement_changes.append({"place": place, "node": nid, "new": before is None})
            for name in sorted(set(had) | set(have)):
                if LISTED_NAME.match(name) and _value(had.get(name)) != _value(have.get(name)):
                    limit_changes.append(
                        {
                            "place": place,
                            "node": nid,
                            "quantity": name,
                            "old": _value(had.get(name)),
                            "new": _value(have.get(name)),
                        }
                    )
    return {
        "facts": facts,
        "listed": {"requirement_changes": requirement_changes, "limit_changes": limit_changes},
    }


def copies(directory: Path, record: dict[str, str]) -> dict[str, Any]:
    """Every passed copy in a session's directory against its recorded sha256."""
    changed, gone = [], []
    for rel, digest in sorted(record.items()):
        data = read_inside(directory, rel)
        if data is None:
            gone.append(rel)
        elif sha256_bytes(data) != digest:
            changed.append(rel)
    return {
        "passed_copies": len(record),
        "changed": changed,
        "gone": gone,
        "holds": not changed and not gone,
    }


def counts(found: dict[str, Any], ids: list[str]) -> dict[str, Any]:
    """What ``check`` prints: counts only."""
    return {
        "revisions": len(ids),
        "facts": {
            r: sum(f["check"] == r for f in found["facts"]) for r in ("rule 2", "rule 3", "rule 5")
        },
        "listed": {k: len(v) for k, v in found["listed"].items()},
    }


def main(argv: list[str] | None = None) -> int:
    """One subcommand; counts or row ids only; exit 0 only if nothing is found."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rows")
    r.add_argument("--table", type=Path, required=True)
    r.add_argument("--rb", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("--dir", type=Path, required=True)
    c.add_argument("--table", type=Path, required=True)
    c.add_argument("--sheet", type=Path, required=True)
    c.add_argument("--ids", default="")
    c.add_argument("--out", type=Path, required=True)
    m = sub.add_parser("message")
    m.add_argument("--facts", type=Path, action="append", required=True)
    m.add_argument("--out", type=Path, required=True)
    k = sub.add_parser("copies")
    k.add_argument("--dir", type=Path, required=True)
    k.add_argument("--record", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "rows":
            rows = rule_rows(args.table.read_text())
            out: dict[str, Any] = {"rows": rows, "counts": {k: len(v) for k, v in rows.items()}}
            if args.rb:
                out["against_rpg03"] = rb_difference(rows)
            print(json.dumps(out, sort_keys=True))
            return 0
        if args.cmd == "check":
            if args.out.exists():
                raise RefusedError("the output directory exists: nothing is written over")
            ids = [x for x in args.ids.split(",") if x]
            sheet = Sheet(args.sheet.read_bytes(), args.table.read_text())
            found = check(args.dir.resolve(), ids, sheet)
            args.out.mkdir(parents=True)
            (args.out / "facts.json").write_text(json.dumps(found["facts"], indent=1) + "\n")
            (args.out / "listed.json").write_text(json.dumps(found["listed"], indent=1) + "\n")
            if found["facts"]:
                (args.out / "message.txt").write_text(message(found["facts"]))
            print(json.dumps(counts(found, ids), sort_keys=True))
            return 1 if found["facts"] else 0
        if args.cmd == "message":
            facts = [f for path in args.facts for f in json.loads(path.read_text())]
            if args.out.exists():
                raise RefusedError("the message exists: nothing is written over")
            args.out.write_text(message(facts))
            print(json.dumps({"facts": len(facts)}))
            return 0
        record = json.loads(args.record.read_text())
        held = copies(args.dir.resolve(), record)
        print(json.dumps(held, sort_keys=True))
        return 0 if held["holds"] else 1
    except RefusedError as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
