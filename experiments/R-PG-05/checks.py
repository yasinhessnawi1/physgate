"""R-PG-05, CRITERIA.md §2.5: the checks between turns and between sessions, three rows.

Adapted from R-PG-03's ``authoring.py`` (its ``check_clean``, ``record_passed``, ``assemble``
and ``check_injections``) and R-PG-02's ``twins_fresh.py``. Usage (from the repository root, at
a checkout whose §3.1 hashes are ``G``'s, with ``python -I``)::

    checks.py base       --dir <writer dir> --table <parts_sheet.md> --sheet <sources.json>
                         --work <new dir> --log <records dir> --system <sys> --attempt <n>
                         --round <k>
    checks.py revisions  (the same arguments)
    checks.py record-passed --dir <writer dir> --passed <dir> --what base|revisions
    checks.py injections --passed <dir> --error <error session dir> --table <...> --sheet <...>
                         --into <new corpus dir> --work <new dir> --log <records dir>
                         --system <sys> --attempt <n>

**The base row** (after the writer's turn 1 and after each base fact round):

1. **the turn-1 guard**: a ``clean/*.json`` in the writer's directory (or a ``clean`` that is not
   a plain directory) is an audit failure of the turn. Nothing is deleted; exit 3;
2. the loader (the base's form, its sources, its derivations against the sheet);
3. the source check (``mismatch`` 0);
4. the rule checks (rules 2 and 5 on the base, ``rules_check.py``);
5. the telltale scan of every string of ``base.json``, its label included;
6. Appendix A's completeness of the base: it holds at least five distinct cross-domain edges, or
   the fact "the base holds fewer than five distinct cross-domain edges" goes back;
7. **the gate on the base alone** (``check_base`` at ``G``): no failing record.

**The revisions row** (after turn 2): the loader on ``clean/a01.json`` to ``a20.json``;
completeness (all twenty, and five distinct cross-domain edges a propagation error can sit on,
each a changed node's ``constrains`` edge with both ends in the revision); the source check; the
rule checks (rules 2, 3 and 5); the blindness check on a packet for every twin. **Not the gate.**

**The injections row** (after the error session ends): the corpus assembled from the passed
copies and the injections, then the loader, completeness (``require_complete`` at five per class,
five distinct cross-domain edges) and the blindness check on every item and twin. Nothing goes
back to anyone.

What goes back is bare facts in Appendix B's template (``<work>/message.txt``): the check, the
node, the quantity, the message. What is printed is counts only. Every check is logged in full for
the tally under ``<log>/<system>/attempt-<n>/``: each base round's ``base.json`` as it was
checked (``base-round-<k>.json``) and every base check's facts and full gate result
(``base_checks.jsonl``); the revisions' and the injections' rounds; and, when a set passes, its
manifest digest (``set.json``). The orchestrator reads none of it until the last pair has ended.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import time
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))  # ``python -I`` drops PYTHONPATH
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gate_pass  # noqa: E402
import rules_check  # noqa: E402
import tally5  # noqa: E402

SYSTEMS = ("rb", "pt", "he", "wi", "ls")
IDS = tuple(f"a{k:02d}" for k in range(1, 21))
PER_CLASS = 5
EDGES = 5
AUTHOR_MODEL = "claude-opus-5-5"
FEWER_EDGES = "the base holds fewer than five distinct cross-domain edges"
TURN_1_GUARD = "the turn-1 guard"
TABLE_NAME = "parts_sheet.md"
SHEET_NAME = "sources.json"


class RefusedError(Exception):
    """An input is not one this script can read faithfully."""


def utc() -> str:
    """Now, in UTC, to the second."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def plain_work(work: Path) -> None:
    """Refuse a work directory whose path holds a telltale word or a revision's id.

    A packet's paths are held to the telltale words and to each item's id by the blindness
    check, so such a path would fail every packet, and those facts would go back to the writer.

    Raises:
        RefusedError: the path holds one.
    """
    import re

    from physgate.evaluation.inject.corpus import telltales

    path = str(Path(work).resolve())
    if telltales(path) or re.search(r"(?<![A-Za-z0-9])a[0-9]{2}(?![A-Za-z0-9])", path):
        raise RefusedError(
            "the work directory's path holds a telltale word or a revision's id; every packet "
            "made under it would fail the blindness check. Name another work directory"
        )


def attempt_log(log: Path, system: str, attempt: int) -> Path:
    """An attempt's directory in the records.

    Raises:
        RefusedError: the system is not one of the five, or the attempt is not positive.
    """
    if system not in SYSTEMS or attempt < 1:
        raise RefusedError("the system is one of rb, pt, he, wi, ls; the attempt counts from 1")
    where = log / system / f"attempt-{attempt}"
    where.mkdir(parents=True, exist_ok=True)
    return where


def append(path: Path, line: dict[str, Any]) -> None:
    """One JSON line appended."""
    with path.open("a") as fh:
        fh.write(json.dumps(line, sort_keys=True) + "\n")


def fact(check: str, place: str, node: str, quantity: str, message: str) -> dict[str, str]:
    """One bare fact."""
    return rules_check.fact(check, place, node, quantity, message)


# ---------------------------------------------------------------- the turn-1 guard


def turn_1_guard(directory: Path) -> int:
    """The ``clean/*.json`` entries of a writer's directory, read through no link.

    A ``clean`` that is a link, or anything but a directory, counts as one.
    """
    path = Path(directory) / "clean"
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return 0
    if not stat.S_ISDIR(mode):
        return 1
    return sum(name.endswith(".json") for name in os.listdir(path))


# ---------------------------------------------------------------- shared pieces


def cross_domain_edges(nodes: Iterable[dict[str, Any]]) -> set[tuple[str, str]]:
    """Every ``constrains`` edge between two of ``nodes`` in different domains."""
    by_id = {str(n.get("id")): n for n in nodes}
    found = set()
    for nid, n in by_id.items():
        for target in n.get("constrains") or []:
            t = by_id.get(str(target))
            if t is not None and t.get("domain") != n.get("domain"):
                found.add((nid, str(target)))
    return found


def telltale_facts(raw: Any, place: str) -> list[dict[str, str]]:  # noqa: ANN401 - JSON
    """The telltale scan: every string of a file, keys included."""
    from physgate.evaluation.inject.corpus import strings_of, telltales

    words = sorted({w for s in strings_of(raw) for w in telltales(s)})
    if not words:
        return []
    return [
        fact("the telltale scan", place, "-", "-", f"holds a telltale word: {', '.join(words)}")
    ]


def gate_facts(result: Any, place: str, quantities: dict[str, set[str]]) -> list[dict[str, str]]:  # noqa: ANN401
    """A gate result's failing records as bare facts."""
    out = []
    for r in result.checks:
        if r.outcome != "fail":
            continue
        dumped = r.model_dump(mode="json")
        names = tally5.record_names(dumped, quantities)
        out.append(
            fact(
                f"the gate's {r.name} check",
                place,
                r.node or "-",
                ", ".join(names) or "-",
                r.message,
            )
        )
    return out


def sheet_numbers(sheet: bytes) -> tuple[Any, dict[str, Any], dict[str, list[Any]]]:
    """The sheet read, and its numbers by row and by URL, as the source check reads them."""
    from physgate.evaluation.inject.corpus import _numbers, read_sheet

    sources = read_sheet(sheet)
    numbers = _numbers(sources)
    by_url: dict[str, list[Any]] = {}
    for row_id, row in sources.rows.items():
        if row_id in numbers:
            by_url.setdefault(row.url, []).append(numbers[row_id])
    return sources, numbers, by_url


def source_facts(
    where: str,
    place: str,
    nodes: Iterable[dict[str, Any]],
    numbers: Any,
    by_url: Any,  # noqa: ANN401
) -> list[dict[str, str]]:
    """The source check's mismatches on some nodes."""
    from physgate.evaluation.inject.source_check import _check_node

    return [
        fact("the source check", place, f.node, f.quantity, f.fact())
        for payload in nodes
        for f in _check_node(where, payload, numbers, by_url)
        if f.kind == "mismatch"
    ]


def write_message(work: Path, facts: list[dict[str, str]]) -> None:
    """The facts and, when there are any, Appendix B's message."""
    (work / "facts.json").write_text(json.dumps(facts, indent=1) + "\n")
    if facts:
        (work / "message.txt").write_text(rules_check.message(facts))


def counts(facts: list[dict[str, str]]) -> dict[str, int]:
    """Facts counted by check."""
    return dict(Counter(f["check"] for f in facts))


# ---------------------------------------------------------------- the base row


def check_base_row(directory: Path, table: str, sheet: bytes, work: Path) -> dict[str, Any]:
    """§2.5's first row on a writer's ``base.json``: facts, the gate's result, and the guard."""
    from physgate.evaluation.inject.corpus import Base, _derivations_hold
    from physgate.evaluation.inject.runner import check_base
    from physgate.gate.runner import PhysicsGate

    found: dict[str, Any] = {"turn_1_guard": turn_1_guard(directory), "gate": None}
    raw_bytes = rules_check.read_inside(directory, "base.json")
    found["base_bytes"] = raw_bytes
    facts: list[dict[str, str]] = []
    found["facts"] = facts
    if raw_bytes is None:
        facts.append(fact("the loader", "base.json", "-", "-", "base.json is not there"))
        return found
    _, numbers, by_url = sheet_numbers(sheet)
    try:
        raw = json.loads(raw_bytes)
        base = Base.model_validate_json(raw_bytes, strict=False)
        _derivations_hold(numbers, "base", base.nodes, dimension=True)
    except Exception as exc:  # noqa: BLE001 - the loader's refusal is the fact returned
        facts.append(fact("the loader", "base.json", "-", "-", f"the base does not load: {exc}"))
        return found
    facts += telltale_facts(raw, "base.json")
    facts += source_facts("base", "base.json", base.nodes, numbers, by_url)
    rules = rules_check.check(directory, [], rules_check.Sheet(sheet, table))
    facts += rules["facts"]
    if len(cross_domain_edges(base.nodes)) < EDGES:
        facts.append(fact("completeness", "base.json", "-", "-", FEWER_EDGES))
    work.mkdir(parents=True, exist_ok=True)
    result = check_base(base, work / "base", PhysicsGate())
    found["gate"] = result
    facts += gate_facts(result, "base.json", tally5.graph_quantities(base.nodes))
    return found


def base_row(
    directory: Path,
    table: Path,
    sheet: Path,
    work: Path,
    log: Path,
    system: str,
    attempt: int,
    round_: int,
) -> dict[str, Any]:
    """The base row, logged in full; returns what is printed (counts only).

    Raises:
        RefusedError: ``work`` exists, or this round is already logged.
    """
    if work.exists():
        raise RefusedError("the work directory exists: nothing is written over")
    plain_work(work)
    where = attempt_log(log, system, attempt)
    snapshot = where / f"base-round-{round_}.json"
    if snapshot.exists():
        raise RefusedError("this base round is already logged")
    found = check_base_row(directory, table.read_text(), sheet.read_bytes(), work / "gate")
    work.mkdir(parents=True, exist_ok=True)
    guard = found["turn_1_guard"] > 0
    facts = [] if guard else found["facts"]
    write_message(work, facts)
    if found["base_bytes"] is not None:
        snapshot.write_bytes(found["base_bytes"])
    result = found["gate"]
    gate_fails = [] if result is None else [r for r in result.checks if r.outcome == "fail"]
    base_q = {}
    if found["base_bytes"] is not None and result is not None:
        base_q = tally5.graph_quantities(json.loads(found["base_bytes"])["nodes"])
    append(
        where / "base_checks.jsonl",
        {
            "round": round_,
            "utc": utc(),
            "base_sha256": None
            if found["base_bytes"] is None
            else rules_check.sha256_bytes(found["base_bytes"]),
            "turn_1_guard_failure": guard,
            "clean_files_after_turn_1": found["turn_1_guard"],
            "facts": found["facts"],
            # A return is facts sent back; after a turn-1 guard failure none are, so the gate's
            # failures on that round are logged but are no return (§4.3).
            "returned_by_gate": bool(gate_fails) and not guard,
            "gate_failing_records": len(gate_fails),
            "gate_keys": [
                list(tally5.record_key(r.model_dump(mode="json"), base_q)) for r in gate_fails
            ],
            "gate": None if result is None else result.model_dump(mode="json"),
            "checks_sha256": rules_check.sha256_bytes(Path(__file__).read_bytes()),
        },
    )
    return {
        "row": "base",
        "system": system,
        "attempt": attempt,
        "round": round_,
        "audit_failure": TURN_1_GUARD if guard else None,
        "facts": len(facts),
        "by_check": counts(facts),
        "holds": not guard and not facts,
    }


# ---------------------------------------------------------------- the revisions row


def check_revisions_row(
    directory: Path, table: str, sheet: bytes, work: Path
) -> list[dict[str, str]]:
    """§2.5's second row: the loader, completeness, sources, rules, blindness. Never the gate."""
    from physgate.evaluation.inject.corpus import Base, Patch, _derivations_hold, name_telltales
    from physgate.evaluation.inject.materialise import materialise, require_blind
    from physgate.evaluation.inject.runner import control_id

    facts: list[dict[str, str]] = []
    _, numbers, by_url = sheet_numbers(sheet)
    raw_base = rules_check.read_inside(directory, "base.json")
    try:
        if raw_base is None:
            raise ValueError("base.json is not there")
        base = Base.model_validate_json(raw_base, strict=False)
    except Exception as exc:  # noqa: BLE001 - the loader's refusal is the fact returned
        return [fact("the loader", "base.json", "-", "-", f"the base does not load: {exc}")]
    given = {n["id"]: n for n in base.nodes}
    loaded: dict[str, Any] = {}
    for rid in IDS:
        place = f"clean/{rid}.json"
        if name_telltales(rid):
            facts.append(fact("the loader", place, "-", "-", "the id holds a telltale word"))
        try:
            data = rules_check.read_inside(directory, place)
            if data is None:
                raise ValueError("the revision is not there")
            raw = json.loads(data)
            if raw.get("id") != rid:
                raise ValueError("the file's id is not its name")
            patch = Patch.model_validate(raw["clean"], strict=False)
            _derivations_hold(numbers, rid, patch.nodes, dimension=True)
            for node in patch.nodes:
                before = given.get(node["id"])
                if before is not None and before["kind"] == "interface":
                    raise ValueError(f"{node['id']} rewrites an interface node of the base")
                if before is not None and before["owner_role"] != node["owner_role"]:
                    raise ValueError(f"{node['id']} gives a node of the base another owner")
        except Exception as exc:  # noqa: BLE001 - the loader's refusal is the fact returned
            facts.append(fact("the loader", place, "-", "-", f"the revision does not load: {exc}"))
            continue
        loaded[rid] = patch
    edges: set[tuple[str, str]] = set()
    for patch in loaded.values():
        changed = {
            n["id"]
            for n in patch.nodes
            if json.dumps(given.get(n["id"]), sort_keys=True) != json.dumps(n, sort_keys=True)
        }
        edges |= {e for e in cross_domain_edges(patch.nodes) if e[0] in changed}
    if len(edges) < EDGES:
        facts.append(
            fact(
                "completeness",
                "clean/",
                "-",
                "-",
                "the revisions change fewer than five distinct cross-domain edges, each with its "
                "target written in the same revision",
            )
        )
    for rid, patch in loaded.items():
        place = f"clean/{rid}.json"
        facts += source_facts(f"revision {rid}", place, patch.nodes, numbers, by_url)
        made = materialise(base, patch, work / control_id(0, rid), sheet)
        try:
            require_blind(made, (rid,))
        except Exception as exc:  # noqa: BLE001 - the blindness check's refusal is the fact
            facts.append(fact("the blindness check", place, "-", "-", str(exc)))
    if loaded:
        facts += rules_check.check(directory, list(loaded), rules_check.Sheet(sheet, table))[
            "facts"
        ]
    return facts


def revisions_row(
    directory: Path,
    table: Path,
    sheet: Path,
    work: Path,
    log: Path,
    system: str,
    attempt: int,
    round_: int,
) -> dict[str, Any]:
    """The revisions row, logged; returns what is printed (counts only).

    Raises:
        RefusedError: ``work`` exists.
    """
    if work.exists():
        raise RefusedError("the work directory exists: nothing is written over")
    plain_work(work)
    where = attempt_log(log, system, attempt)
    facts = check_revisions_row(directory, table.read_text(), sheet.read_bytes(), work / "packets")
    work.mkdir(parents=True, exist_ok=True)
    write_message(work, facts)
    append(
        where / "revision_checks.jsonl",
        {"round": round_, "utc": utc(), "facts": facts, "by_check": counts(facts)},
    )
    return {
        "row": "revisions",
        "system": system,
        "attempt": attempt,
        "round": round_,
        "facts": len(facts),
        "by_check": counts(facts),
        "holds": not facts,
    }


# ---------------------------------------------------------------- passed copies


def record_passed(directory: Path, passed: Path, what: str) -> dict[str, Any]:
    """A passed turn's files copied, read-only, into the pair's record, with their digests.

    Every corpus and every later session's copies come from this record alone.

    Raises:
        RefusedError: a file cannot be read, or the record holds it with other bytes.
    """
    rels = ["base.json"] if what == "base" else [f"clean/{rid}.json" for rid in IDS]
    record_path = passed / "passed.json"
    record: dict[str, str] = json.loads(record_path.read_text()) if record_path.is_file() else {}
    for rel in rels:
        data = rules_check.read_inside(directory, rel)
        if data is None:
            raise RefusedError(f"{rel} passed its check but cannot be read")
        dest = passed / rel
        if dest.exists():
            if dest.read_bytes() != data:
                raise RefusedError(f"the record holds the passed copy {rel} with other bytes")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            dest.chmod(0o444)
        record[rel] = rules_check.sha256_bytes(data)
    passed.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return {"recorded": len(rels), "passed_copies": len(record)}


# ---------------------------------------------------------------- the injections row


def injected_nodes(
    key: str, clean: list[dict[str, Any]], injection: dict[str, Any]
) -> list[dict[str, Any]]:
    """R-PG-02's assembly rule: the revision's nodes in order, each replaced or dropped as told.

    Raises:
        RefusedError: a replacement or a drop names a node the revision does not have, a node is
            both replaced and dropped or replaced twice, or the injection changes nothing.
    """
    ids = [n["id"] for n in clean]
    replace = {n["id"]: n for n in injection.get("replace", [])}
    drop = set(injection.get("drop", []))
    if len(replace) != len(injection.get("replace", [])):
        raise RefusedError(f"{key}: a node is replaced twice")
    unknown = (set(replace) | drop) - set(ids)
    if unknown or set(replace) & drop or not (replace or drop):
        raise RefusedError(
            f"{key}: replace and drop name nodes of the revision, apart, at least one"
        )
    return [replace.get(i, n) for i, n in zip(ids, clean, strict=True) if i not in drop]


def assemble(
    system: str, passed: Path, error: Path, table: bytes, sheet: bytes, out: Path
) -> dict[str, str]:
    """The system's corpus from the passed copies and the injections; the injections' digests.

    Raises:
        RefusedError: a passed copy is not at its recorded digest, an injection cannot be read,
            or the corpus exists.
    """
    from physgate.evaluation.inject.corpus import manifest_for, write_manifest

    if out.exists():
        raise RefusedError(f"{out.name} exists: a corpus is never written over")
    record: dict[str, str] = json.loads((passed / "passed.json").read_text())

    def held(rel: str) -> bytes:
        data = rules_check.read_inside(passed, rel)
        if data is None or rules_check.sha256_bytes(data) != record.get(rel):
            raise RefusedError(f"{rel} is not at its recorded digest")
        return data

    digests: dict[str, str] = {}
    (out / "artefacts").mkdir(parents=True)
    (out / "base.json").write_bytes(held("base.json"))
    for rid in IDS:
        c = json.loads(held(f"clean/{rid}.json"))
        raw = rules_check.read_inside(error, f"injections/{rid}.json")
        if raw is None:
            raise RefusedError(f"injections/{rid}.json cannot be read")
        digests[f"injections/{rid}.json"] = rules_check.sha256_bytes(raw)
        i = json.loads(raw)
        if c.get("id") != rid or i.get("id") != rid:
            raise RefusedError(f"{rid}: a file's id is not its name")
        artefact = {
            "id": rid,
            "error_class": i.get("error_class"),
            "expected_check": i.get("expected_check"),
            "assigned_role": c.get("assigned_role"),
            "description": i.get("description"),
            "edge": i.get("edge"),
            "clean": c.get("clean"),
            "injected": {"nodes": injected_nodes(rid, c["clean"]["nodes"], i)},
        }
        (out / "artefacts" / f"{rid}.json").write_text(json.dumps(artefact, indent=1) + "\n")
    (out / TABLE_NAME).write_bytes(table)
    (out / SHEET_NAME).write_bytes(sheet)
    label = f"gen-v1-{system}: one author pair's base and revisions a01 to a20 with their errors"
    write_manifest(out, manifest_for(out, label=label, author_model=AUTHOR_MODEL))
    return digests


def check_injections(corpus_dir: Path, work: Path) -> tuple[list[str], str | None]:
    """§2.5's third row on an assembled corpus: what fails, by kind; and its manifest digest."""
    from physgate.evaluation.inject.corpus import load_corpus, require_complete
    from physgate.evaluation.inject.materialise import materialise, require_blind
    from physgate.evaluation.inject.runner import control_id, review_id

    problems: list[str] = []
    try:
        corpus = load_corpus(corpus_dir)
        require_complete(corpus, per_class=PER_CLASS)
    except Exception as exc:  # noqa: BLE001 - recorded by kind, never returned to an author
        return [f"the loader or completeness: {type(exc).__name__}"], None
    for a in corpus.artefacts:
        for side, patch, place in (
            ("item", a.injected, review_id(0, a.id)),
            ("twin", a.clean, control_id(0, a.id)),
        ):
            made = materialise(corpus.base, patch, work / place, corpus.parts_sheet)
            try:
                require_blind(made, (a.id, a.description))
            except Exception:  # noqa: BLE001 - recorded by kind only
                problems.append(f"the blindness check on an {side}")
    return problems, corpus.manifest_sha256


def injections_row(
    system: str,
    attempt: int,
    passed: Path,
    error: Path,
    table: Path,
    sheet: Path,
    into: Path,
    work: Path,
    log: Path,
) -> dict[str, Any]:
    """The injections row, logged; returns what is printed (counts only).

    Raises:
        RefusedError: ``work`` exists.
    """
    if work.exists():
        raise RefusedError("the work directory exists: nothing is written over")
    plain_work(work)
    where = attempt_log(log, system, attempt)
    try:
        digests = assemble(system, passed, error, table.read_bytes(), sheet.read_bytes(), into)
    except RefusedError as exc:
        problems, manifest, digests = [f"the assembly: {exc}"], None, {}
    else:
        problems, manifest = check_injections(into, work)
    holds = not problems and manifest is not None
    append(
        where / "injection_checks.jsonl",
        {
            "utc": utc(),
            "problems": problems,
            "injections": digests,
            "manifest_sha256": manifest,
            "holds": holds,
        },
    )
    if holds:
        (where / "set.json").write_text(
            json.dumps({"manifest_sha256": manifest, "utc": utc()}, sort_keys=True) + "\n"
        )
    return {
        "row": "injections",
        "system": system,
        "attempt": attempt,
        "problems": dict(Counter(problems)),
        "manifest_sha256": manifest if holds else None,
        "holds": holds,
    }


def main(argv: list[str] | None = None) -> int:
    """One row; counts only. Exit 0 if it holds, 1 on facts or problems, 3 on an audit failure."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    rows = [sub.add_parser("base"), sub.add_parser("revisions")]
    for p in rows:
        p.add_argument("--dir", type=Path, required=True)
        p.add_argument("--round", type=int, required=True)
    i = sub.add_parser("injections")
    i.add_argument("--passed", type=Path, required=True)
    i.add_argument("--error", type=Path, required=True)
    i.add_argument("--into", type=Path, required=True)
    for p in (*rows, i):
        p.add_argument("--table", type=Path, required=True)
        p.add_argument("--sheet", type=Path, required=True)
        p.add_argument("--work", type=Path, required=True)
        p.add_argument("--log", type=Path, required=True)
        p.add_argument("--system", required=True)
        p.add_argument("--attempt", type=int, required=True)
    r = sub.add_parser("record-passed")
    r.add_argument("--dir", type=Path, required=True)
    r.add_argument("--passed", type=Path, required=True)
    r.add_argument("--what", choices=("base", "revisions"), required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "record-passed":
            found = record_passed(args.dir.resolve(), args.passed, args.what)
            print(json.dumps(found, sort_keys=True))
            return 0
        gate_pass.hold_g()
        if args.cmd == "base":
            found = base_row(
                args.dir.resolve(), args.table, args.sheet, args.work, args.log,
                args.system, args.attempt, args.round,
            )  # fmt: skip
        elif args.cmd == "revisions":
            found = revisions_row(
                args.dir.resolve(), args.table, args.sheet, args.work, args.log,
                args.system, args.attempt, args.round,
            )  # fmt: skip
        else:
            found = injections_row(
                args.system, args.attempt, args.passed, args.error.resolve(), args.table,
                args.sheet, args.into, args.work, args.log,
            )  # fmt: skip
    except (RefusedError, gate_pass.RefusedError, rules_check.RefusedError) as exc:
        print(json.dumps({"refused": str(exc)}))
        return 2
    print(json.dumps(found, sort_keys=True))
    if found.get("audit_failure"):
        return 3
    return 0 if found["holds"] else 1


if __name__ == "__main__":
    sys.exit(main())
