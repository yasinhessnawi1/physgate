"""``physgate bom check <run>``: the parts a person left to find, checked against a price sheet.

Reads the run's event log and the sheet, prints a table and a verdict per line (or the same as
data with ``--json``), and writes nothing. No network call is made and nothing can be ordered.
A line carries the plan's count and maker's part number where the run's plan gives them; a run
recorded before plans said either is read as before.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

from physgate.build.bom.check import (
    BORDER_RULE,
    DUTY_MAY_APPLY,
    EXIT_REFUSED,
    NO_CUSTOMS_FLAG_MEANS,
    NOT_CHOSEN,
    NOT_COMPARED,
    NOT_FOUND,
    LineResult,
    check_lines,
    exit_status,
    is_another_part,
    lines_of,
)
from physgate.build.bom.sheet import (
    EXAMPLE_SHEET,
    FACTS,
    Availability,
    Count,
    LeadTime,
    Named,
    Price,
    Quantities,
    Region,
    Sheet,
    SheetError,
    SourcedCount,
    load_quantities,
    load_sheet,
)
from physgate.orchestrator.events import parse_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.replay import replay

if TYPE_CHECKING:
    from collections.abc import Mapping

EVENTS = "events.jsonl"

SHOWN = "shown, not measured: an offline check against an example sheet, not live distributor data"
LINES_ARE = (
    "the plan's parts a person answered 'find', not a bill of materials a design produced; "
    "a run with no parts decision has no lines, and no lines is not a pass"
)
#: What the plan gives a line, said once for each kind of run.
PLAN_GIVES = (
    "the run's plan says how many of each component the design needs: each line carries the "
    "plan's count, which is the quantity needed, and the plan's maker's part number, or the mark "
    f"'{NOT_CHOSEN}' where the plan gave none; such a line is not passed, and neither is one "
    "whose part number is not exactly the one the sheet states; where the sheet states none, "
    "the plan's is not compared"
)
PLAN_GIVES_NEITHER = (
    "the run's plan was recorded before plans said how many of a component or its part number: "
    "the lines carry neither, and nothing is marked"
)
LEFT_OUT = (
    "not in this check: a live distributor (it needs credentials, and which distributor to use "
    "is not chosen here) and the measurement the risk table asks for. This check lists nothing "
    "for a person: a failing line is listed for a person's decision by a separate command, "
    "after the run's end. The check only reads: it cannot order"
)
TORN = (
    "log: its last line is cut mid-write (no line end) and is left out, as the run's reader "
    "leaves it out"
)
EXAMPLE_MARK = "*"
EXAMPLE_NOTE = (
    f"{EXAMPLE_MARK} example value: written for the demonstration, not a price or a figure "
    "read from a distributor"
)

DESCRIPTION = (
    f"Check a recorded run's parts against an offline price sheet. Lines: {LINES_ARE}. "
    "Each line is given the five facts ARCH-120 asks (availability, unit price, minimum order "
    "quantity, order multiple, lead time to Norway) or has the missing ones named; a lead time "
    "that is only generic is marked unverifiable for Norway; a lead time above four weeks to "
    "Norway and a minimum order above five times the quantity needed fail. Where the run's plan "
    "says how many of each component the design needs, that count is the quantity needed and "
    "each line carries the plan's maker's part number: a line with none is marked "
    f"'{NOT_CHOSEN}' and is not passed, and a line whose part number is not exactly the sheet's "
    "is read as not found in the sheet; where the sheet states no part number for a line, the "
    "plan's is not compared and the output says so. A run recorded before plans said either "
    "records no "
    "quantity needed, so the minimum-order rule is judged only for the quantities --quantities "
    "states; --quantities is refused for a line the plan already counts. "
    f"{BORDER_RULE}; {NO_CUSTOMS_FLAG_MEANS}. "
    "Verdict per line: passes, incomplete or fails. Exit status: 0 every line passes, "
    "1 a line fails, 3 none fails and a line is incomplete, 4 no lines, 2 refused. "
    f"The default sheet is an example fixture. This is {SHOWN}; {LEFT_OUT}."
)


def add_parser(subparsers: Any) -> None:  # noqa: ANN401 - argparse's private subparsers type
    """Register ``bom check``."""
    bom = subparsers.add_parser("bom", help="the parts to buy, checked offline (read only)")
    actions = bom.add_subparsers(dest="bom_action", required=True)
    check = actions.add_parser(
        "check",
        help="check the parts a person answered 'find' against an offline price sheet",
        description=DESCRIPTION,
    )
    check.add_argument("run", type=Path, help="the recorded run's directory (read, never written)")
    check.add_argument(
        "--sheet",
        type=Path,
        default=EXAMPLE_SHEET,
        help="the price sheet (default: the committed example fixture)",
    )
    check.add_argument(
        "--quantities",
        type=Path,
        help=(
            "a file of the quantity needed per node id, each {value, unit: '1'}, as a person "
            "states it: an operator's input, recorded as such in the output; refused for a "
            "line the run's plan already counts"
        ),
    )
    check.add_argument("--json", action="store_true", help="print the same as data")
    check.set_defaults(func=_check)


def _refuse(message: str, **context: str) -> int:
    print(json.dumps({"error": message, **context}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def _check(args: argparse.Namespace) -> int:
    run_dir: Path = args.run.resolve()
    events = run_dir / EVENTS
    if not events.is_file():
        return _refuse("no run-event log in the run directory", run_dir=str(run_dir))
    try:
        sheet = load_sheet(args.sheet)
        given = None if args.quantities is None else load_quantities(args.quantities)
    except SheetError as exc:
        return _refuse(str(exc))
    try:
        raw = events.read_bytes()
        # A last line with no line end is a process stopped mid-write: the log's reader leaves it
        # out, and the output says so rather than answer as if the log were whole.
        torn = bool(raw) and not raw.endswith(b"\n")
        log = parse_events(raw, log=str(events))
        if not log:
            return _refuse("the run-event log holds no line: it is not a run", run_dir=str(run_dir))
        lines = lines_of(replay(log))
    except OSError as exc:
        return _refuse(f"the run-event log cannot be read: {exc.strerror}", run_dir=str(run_dir))
    except OrchestratorError as exc:
        return _refuse(str(exc), **exc.context)
    quantities: Mapping[str, Count] = {} if given is None else given.quantities
    strays = sorted(set(quantities) - {line.node for line in lines})
    if strays:
        return _refuse(
            "the quantities name a node that is no line of this run", nodes=", ".join(strays)
        )
    counted = sorted(
        line.node for line in lines if line.quantity is not None and line.node in quantities
    )
    if counted:
        # The plan's count is the run's own record; a person's beside it would be one of two
        # answers, and the check would have to pick.
        return _refuse(
            "the quantities name a line the run's plan already counts", nodes=", ".join(counted)
        )
    results = check_lines(lines, sheet, quantities)
    status = exit_status(results)
    if args.json:
        data = _data(run_dir, sheet, given, args.quantities, results, status, torn=torn)
        print(json.dumps(data, indent=1))
    else:
        print(_table(run_dir, sheet, given, args.quantities, results, torn=torn))
    return status


# --- the data ---------------------------------------------------------------------------------


def _is_example(
    fact: Named | Availability | Price | SourcedCount | LeadTime | Region | None,
) -> bool:
    return fact is not None and fact.source.kind == "example"


def _fact_data(fact: Availability | Price | SourcedCount | LeadTime | Region | None) -> object:
    if fact is None:
        return None
    return {**fact.model_dump(mode="json"), "example_value": _is_example(fact)}


def _result_data(result: LineResult) -> dict[str, object]:
    entry = result.entry
    facts = (
        None if entry is None else {name: _fact_data(getattr(entry.facts, name)) for name in FACTS}
    )
    line = result.line
    return {
        "node": result.line.node,
        "domain": result.line.domain,
        "label": result.line.label,
        "plan": (
            None
            if not line.planned
            else {
                "quantity": None
                if line.quantity is None
                else line.quantity.model_dump(mode="json"),
                "part_number": line.part_number,
                "part_number_state": "chosen" if line.part_number is not None else NOT_CHOSEN,
                "compared_with_sheet": result.part_number,
            }
        ),
        "found_in_sheet": entry is not None,
        "sheet_holds_another_part": is_another_part(result),
        "description": None if entry is None else entry.description,
        "maker": None if entry is None else entry.maker.model_dump(mode="json"),
        "maker_part_number": (
            None
            if entry is None or entry.maker_part_number is None
            else entry.maker_part_number.model_dump(mode="json")
        ),
        "facts": facts,
        "region": None if entry is None else _fact_data(entry.region),
        "border": {
            "region": result.border.region,
            "import_vat": result.border.import_vat,
            "customs": result.border.customs,
        },
        "missing": list(result.missing),
        "findings": [
            {"rule": one.rule, "outcome": one.outcome, "message": one.message}
            for one in result.findings
        ],
        "quantity_needed": (
            None
            if result.quantity is None
            else {**result.quantity.model_dump(mode="json"), "stated_by": result.quantity_by}
        ),
        "verdict": result.verdict,
    }


def _data(
    run_dir: Path,
    sheet: Sheet,
    given: Quantities | None,
    quantities_file: Path | None,
    results: tuple[LineResult, ...],
    status: int,
    *,
    torn: bool,
) -> dict[str, object]:
    return {
        "shown": SHOWN,
        "lines_are": LINES_ARE,
        "plan_gives": _plan_gives(results),
        "left_out": LEFT_OUT,
        "border_rule": BORDER_RULE,
        "no_customs_flag_means": NO_CUSTOMS_FLAG_MEANS,
        "run": str(run_dir),
        "torn_last_line": torn,
        "sheet": sheet.header.model_dump(mode="json"),
        "quantities": (
            None
            if given is None
            else {
                "operator_input": True,
                "stated_by": given.stated_by,
                "file": str(quantities_file),
            }
        ),
        "lines": [_result_data(one) for one in results],
        "summary": _summary(results),
        "exit_status": status,
    }


def _plan_gives(results: tuple[LineResult, ...]) -> str | None:
    """What the plan gives the lines, or ``None`` where there is no line to say it of."""
    if not results:
        return None
    return PLAN_GIVES if results[0].line.planned else PLAN_GIVES_NEITHER


def _summary(results: tuple[LineResult, ...]) -> dict[str, int]:
    counts = Counter(one.verdict for one in results)
    return {"lines": len(results), **{v: counts[v] for v in ("passes", "incomplete", "fails")}}


# --- the table --------------------------------------------------------------------------------


def _marked(
    text: str, fact: Named | Availability | Price | SourcedCount | LeadTime | Region
) -> str:
    return text + (EXAMPLE_MARK if _is_example(fact) else "")


def _cell(name: str, result: LineResult) -> str:
    if result.entry is None:
        return "-"
    fact = getattr(result.entry.facts, name)
    if fact is None:
        return "MISSING"
    if isinstance(fact, Availability):
        return _marked(fact.status.replace("_", " "), fact)
    if isinstance(fact, LeadTime):
        where = "Norway" if fact.scope == "norway" else "generic"
        return _marked(f"{fact.value} {fact.unit} ({where})", fact)
    if isinstance(fact, Price):
        return _marked(f"{fact.value} {fact.unit}", fact)
    assert isinstance(fact, SourcedCount)
    return _marked(f"{fact.value}", fact)


HEADINGS = (
    "line",
    "domain",
    "part number",
    "needed",
    "available",
    "unit price",
    "min order",
    "multiple",
    "lead time",
    "ships from",
    "import VAT",
    "customs",
    "verdict",
)

#: How each region is shown in the table.
_REGION_SHOWN = {"norway": "Norway", "eea": "EEA", "non_eea": "non-EEA", "unknown": "UNKNOWN"}


def _ships_from(result: LineResult) -> str:
    region = None if result.entry is None else result.entry.region
    shown = _REGION_SHOWN[result.border.region]
    return shown if region is None else _marked(shown, region)


def _flag(flag: str) -> str:
    return "-" if flag == "not flagged" else flag.upper()


def _numbered(result: LineResult) -> str:
    """The plan's part number, the mark where it gave none, or a dash where plans gave neither."""
    line = result.line
    if not line.planned:
        return "-"
    return NOT_CHOSEN.upper() if line.part_number is None else line.part_number


def _needed(result: LineResult) -> str:
    """The quantity needed and who gave it, or a dash where no one did."""
    if result.quantity is None:
        return "-"
    return f"{result.quantity.value} ({result.quantity_by})"


def _rows(results: tuple[LineResult, ...]) -> list[tuple[str, ...]]:
    return [
        (
            one.line.node,
            one.line.domain,
            _numbered(one),
            _needed(one),
            *(_cell(name, one) for name in FACTS),
            _ships_from(one),
            _flag(one.border.import_vat),
            _flag(one.border.customs),
            one.verdict.upper(),
        )
        for one in results
    ]


def _grid(rows: list[tuple[str, ...]]) -> list[str]:
    widths = [max(len(row[i]) for row in [HEADINGS, *rows]) for i in range(len(HEADINGS))]
    lines = [
        "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()
        for row in [HEADINGS, *rows]
    ]
    lines.insert(1, "  ".join("-" * width for width in widths))
    return lines


def _part(result: LineResult) -> str:
    entry = result.entry
    if entry is None:
        if is_another_part(result):
            return (
                f"{NOT_FOUND} for the plan's part number: its entry for this line is another part"
            )
        return NOT_FOUND
    number = entry.maker_part_number
    named = _marked(entry.maker.value, entry.maker)
    named += " " + (
        _marked(number.value, number) if number is not None else "(part number not stated)"
    )
    return f"{entry.description}; {named}"


def _reasons(result: LineResult) -> list[str]:
    said = [f"{result.line.node} ({result.line.domain}) '{result.line.label}': {result.verdict}"]
    said.append(f"  part: {_part(result)}")
    if result.entry is not None:
        said.append(f"  missing: {', '.join(result.missing) if result.missing else 'none'}")
    if result.line.planned:
        number = result.line.part_number
        said.append(f"  plan's part number: {NOT_CHOSEN if number is None else number}")
        if result.part_number == "sheet names none":
            said.append(f"  part number: not compared: {NOT_COMPARED}")
    if result.quantity is not None:
        quantity = result.quantity
        by = "the plan's count" if result.quantity_by == "plan" else "operator's input"
        said.append(f"  quantity needed: {quantity.value} (unit {quantity.unit}, {by})")
    said.extend(
        f"  {one.rule.replace('_', ' ')}: {one.outcome}: {one.message}" for one in result.findings
    )
    border = result.border
    customs = border.customs + (f" ({DUTY_MAY_APPLY})" if border.customs == "flagged" else "")
    said.append(f"  import VAT: {border.import_vat}; customs: {customs}")
    return said


def _table(
    run_dir: Path,
    sheet: Sheet,
    given: Quantities | None,
    quantities_file: Path | None,
    results: tuple[LineResult, ...],
    *,
    torn: bool,
) -> str:
    header = sheet.header
    out = [
        f"physgate bom check: {SHOWN}.",
        f"run: {run_dir}",
        *([TORN] if torn else []),
        f"lines: {LINES_ARE}.",
        *([f"plan: {gives}."] if (gives := _plan_gives(results)) is not None else []),
        f"sheet: {header.kind}, written for {header.written_for}, on {header.written_on}: "
        f"{header.statement}",
        (
            "quantities: none given by a person"
            if given is None
            else f"quantities: operator's input, stated by {given.stated_by} in {quantities_file}"
        ),
        "",
    ]
    if not results:
        out.append("no lines: the run made no parts decision, or a person answered 'find' to none.")
        out.append("No lines is not a pass.")
    else:
        out.extend(_grid(_rows(results)))
        out.append("")
        for one in results:
            out.extend(_reasons(one))
        summary = _summary(results)
        out.append("")
        out.append(
            f"{summary['lines']} lines: {summary['passes']} pass, {summary['incomplete']} "
            f"incomplete, {summary['fails']} fail."
        )
        out.append(EXAMPLE_NOTE + ".")
        out.append(BORDER_RULE + ".")
        out.append(NO_CUSTOMS_FLAG_MEANS[0].upper() + NO_CUSTOMS_FLAG_MEANS[1:] + ".")
    out.append(LEFT_OUT[0].upper() + LEFT_OUT[1:] + ".")
    return "\n".join(out)
