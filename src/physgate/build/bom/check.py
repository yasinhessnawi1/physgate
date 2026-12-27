"""The lines of a recorded run, and each line's verdict against a price sheet.

**The lines** are the plan's parts a person answered "find": the choice is read through
:func:`physgate.orchestrator.parts.parts_choices`, from the run's release line, and the domain and
label from the plan's component list, in the plan's order. They are not a bill of materials a
design produced: a part a person has or makes is no line, and a run that made no parts decision
has no lines at all, which is never a pass.

**What the plan says of a line.** A plan that says how many of each component the design needs
gives each line that count and, where it chose one, the maker's part number
(:func:`physgate.orchestrator.parts.planned_bom_lines`). Such a run is told by its plan alone: a
component of it carries a count or a part number. Then:

- the plan's count is the quantity needed, and the minimum-order rule is judged with it;
- a line whose component has no part number is still a line, marked "part number not chosen".
  Which part would be bought is then not decided, so the line is not passed: the sheet's part
  for the line is shown as a candidate, and a rule that fails on it still fails the line;
- a line whose part number is not, character for character, the one the sheet's entry states is
  read as not found in the sheet: the sheet's figures are of another part, and no rule is judged
  on them;
- where the sheet's entry states no part number at all, there is nothing to compare: the entry
  is the sheet's answer for the line's node, as it is for a run recorded before, the rules are
  judged on it, and the output says the plan's part number was not compared.

A run recorded before a plan said either gives the same lines without a count or a part number,
read exactly as before: nothing is marked, and the minimum-order rule is judged only with a
quantity a person states.

**The rules**, each with its source:

- every line has the five facts of ARCH-120: availability, unit price, minimum order quantity,
  order multiple and lead time to Norway. A missing fact is named;
- a line whose node id no sheet entry names is "not found in the sheet";
- a lead time the sheet holds only in general, not to Norway, is "unverifiable for Norway": the
  lead-time limit is then not judged, and the line is not passed;
- a part that is not purchasable fails (ARCH-120: every line purchasable);
- the frozen risk table's row on sourcing in Norway: a lead time *above* four weeks to Norway
  fails, and so does a minimum order *above* five times the quantity needed. Exactly four weeks
  and exactly five times pass. The second is judged only where a quantity needed is known, and
  a run records none: only a person's stated quantity, given to the check, lets it be judged.

**The import VAT and customs flags**, for a buyer in Norway, by the region the sheet gives the
part's dispatch. Two flags, each with its source:

- ``import_vat`` is flagged on every line shipped from outside Norway, the EEA included. Norwegian
  Customs states that VAT is generally reported or paid on all goods imported into Norway, and that
  free trade agreements do not apply to VAT (toll.no/en/corporate/import/import-guide-for-beginners,
  read 2026-11-30). This is wider than ARCH-120's sentence, which names non-EEA imports only:
  Norway is outside the EU VAT area as well as its customs union, so a part from an EEA country
  carries import VAT too;
- ``customs`` is flagged on every line shipped from outside the EEA: duty may apply, and the rate
  depends on the goods and their origin (ARCH-120: Norway sits outside the EU customs union, so VAT
  and customs handling apply to non-EEA imports and are recorded per line).

A line shipped from Norway gets neither. A line whose region is not stated, or stated as unknown,
has both flags unknown, and its region rule is not judged, so the line is never passed. A flag is
recorded, not priced: no rate, amount or threshold is applied, and a flag neither fails nor passes
a line. No customs flag is not a statement that nothing happens at the border, nor that no duty
is due: Norwegian Customs states that, as a rule, all goods are declared to it on import, that most
goods are free of customs duty, and that duty falls mainly on textiles and foodstuffs (same guide).
Whether duty applies is set by the goods and their origin, not by where the part ships from.

**The verdict** of a line is ``fails`` if any rule judged fails; else ``incomplete`` if the line
is not found, a fact is missing, or a rule is not judged; else ``passes``.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING, Literal

from physgate.build.bom.sheet import FACTS, Count, Entry, RegionName, Sheet
from physgate.orchestrator.parts import parts_choices, planned_bom_lines
from physgate.orchestrator.replay import replay

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from physgate.orchestrator.events import Event
    from physgate.orchestrator.replay import RunState

Verdict = Literal["passes", "incomplete", "fails"]
Outcome = Literal["met", "fails", "not judged"]

#: The frozen risk table's lead-time limit, four weeks to Norway, in days. Above it fails.
LEAD_TIME_LIMIT_DAYS = Fraction(28)

#: The frozen risk table's limit on a minimum order: five times the quantity needed. Above fails.
MINIMUM_ORDER_FACTOR = 5

#: A line's import VAT or customs flag: flagged, not flagged, or unknown because its region is.
Flag = Literal["flagged", "not flagged", "unknown"]

#: The rule, in one table: each region the part ships from and its (import VAT, customs) flags.
#: Import VAT outside Norway, the EEA included: Norwegian Customs states that VAT is generally
#: reported or paid on all goods imported into Norway and that free trade agreements do not apply
#: to VAT (toll.no/en/corporate/import/import-guide-for-beginners, read 2026-11-30). Customs outside
#: the EEA: ARCH-120's non-EEA case, where duty may apply by the goods and their origin.
BORDER_FLAGS: dict[RegionName, tuple[Flag, Flag]] = {
    "norway": ("not flagged", "not flagged"),
    "eea": ("flagged", "not flagged"),
    "non_eea": ("flagged", "flagged"),
    "unknown": ("unknown", "unknown"),
}

#: What the customs flag says where it is raised. Never an amount.
DUTY_MAY_APPLY = "duty may apply; the rate depends on the goods and origin"

#: The rule and its sources, as the help and the output state it.
BORDER_RULE = (
    "Import VAT and customs flags, for a buyer in Norway, by the region the part ships from: "
    "norway is mainland Norway (Svalbard, Jan Mayen and the Norwegian dependencies count as "
    "non_eea, being overseas for customs purposes); eea is the 27 EU countries, Iceland and "
    "Liechtenstein; non_eea is any other place, Switzerland and the United Kingdom included. "
    "Import VAT is flagged on every line shipped from outside Norway, the EEA included: Norwegian "
    "Customs states that VAT is generally reported or paid on all goods imported into Norway and "
    "that free trade agreements do not apply to VAT "
    "(toll.no/en/corporate/import/import-guide-for-beginners, read 2026-11-30). Customs is "
    f"flagged on every line shipped from outside the EEA: {DUTY_MAY_APPLY} (ARCH-120: Norway "
    "sits outside the EU customs union, so VAT and customs handling apply to non-EEA imports and "
    "are recorded per line). A line from Norway gets neither; a region not stated or unknown gets "
    "both as unknown and the line is not passed. A flag is recorded, not priced: no rate or "
    "amount is applied"
)

#: What a line without a customs flag does not say, and the source that says why.
NO_CUSTOMS_FLAG_MEANS = (
    "no customs flag is not a statement that nothing happens at the border, nor that no duty is "
    "due: Norwegian Customs states that, as a rule, all goods are declared to it on import, that "
    "most goods are free of customs duty and that duty falls mainly on textiles and foodstuffs "
    "(same guide); whether duty applies is set by the goods and their origin, not by where the "
    "part ships from"
)

NOT_FOUND = "not found in the sheet"
#: The mark of a line whose component the plan gave no maker's part number.
NOT_CHOSEN = "part number not chosen"
NOT_CHOSEN_MEANS = (
    f"{NOT_CHOSEN}: the plan names no maker's part number for this line, so which part would be "
    "bought is not decided and the line is not passed"
)
UNVERIFIABLE = "unverifiable for Norway: the sheet gives only a generic lead time"
NO_QUANTITY = "quantity needed not recorded: the minimum-order rule is not judged"
UNKNOWN_REGION = (
    "the region the part ships from is not known: its import VAT and customs flags are unknown, "
    "not cleared"
)

#: What each region's flags are said as.
_REGION_SAID: dict[RegionName, str] = {
    "norway": "ships from mainland Norway: not an import, neither import VAT nor customs flagged",
    "eea": "ships from the EEA outside Norway: import VAT flagged, customs not flagged",
    "non_eea": (
        f"ships from outside the EEA: import VAT flagged, customs flagged ({DUTY_MAY_APPLY})"
    ),
    "unknown": UNKNOWN_REGION,
}


#: How the plan's part number for a line stands against the sheet's entry for its node: the
#: same number; the sheet's entry states none, so nothing is compared; another number, so the
#: sheet's figures are of another part; the plan chose none; or the sheet has no entry.
PartNumberStanding = Literal[
    "same", "sheet names none", "another part", "not chosen", "not in sheet"
]

#: Said where the sheet's entry states no part number for a line the plan numbers.
NOT_COMPARED = (
    "the sheet states no part number for this line, so the plan's is not compared: the figures "
    "are the sheet's for the line's node"
)

#: Who gave a line's quantity needed: the run's plan, or a person, to this check.
QuantityBy = Literal["plan", "operator"]


@dataclass(frozen=True)
class Line:
    """One part a person left to find: its plan node id, its domain and its label.

    ``planned`` says the run's plan states how many of each component the design needs; the
    line then carries the plan's count as ``quantity`` and its maker's part number as
    ``part_number``, each ``None`` where the plan gave none for this part. A line of a run
    recorded before a plan said either has ``planned`` false and neither.
    """

    node: str
    domain: str
    label: str
    quantity: Count | None = None
    part_number: str | None = None
    planned: bool = False


@dataclass(frozen=True)
class Finding:
    """What one rule said of one line."""

    rule: Literal["part_number", "availability", "lead_time", "minimum_order", "region"]
    outcome: Outcome
    message: str


@dataclass(frozen=True)
class Border:
    """One line's region and its import VAT and customs flags."""

    region: RegionName
    import_vat: Flag
    customs: Flag


@dataclass(frozen=True)
class LineResult:
    """One line's verdict and everything it rests on."""

    line: Line
    entry: Entry | None
    missing: tuple[str, ...]
    findings: tuple[Finding, ...]
    quantity: Count | None
    verdict: Verdict
    border: Border
    #: Who gave ``quantity``; ``None`` where there is none.
    quantity_by: QuantityBy | None = None
    #: How the plan's part number stands against the sheet's; ``None`` for a line of a run
    #: whose plan gives neither a count nor a part number.
    part_number: PartNumberStanding | None = None


def lines_of(state: RunState) -> tuple[Line, ...]:
    """The plan's parts a person answered "find", in the plan's order.

    A run that asks nothing has none.

    Raises:
        PartsChoiceError: the run asks which parts a person has and is not released yet.
    """
    choices = parts_choices(state)
    components = state.components or ()
    # A plan answered since plans say how many is refused without a count on every component,
    # so one count or one part number anywhere tells such a plan from an older one.
    planned = any(one.quantity is not None or one.part_number is not None for one in components)
    return tuple(
        Line(
            node=one.node,
            domain=one.domain,
            label=one.label,
            quantity=None if one.quantity is None else Count(value=one.quantity.value, unit="1"),
            part_number=one.part_number,
            planned=planned,
        )
        for one in planned_bom_lines(components, choices)
    )


def lines_of_log(log: Sequence[Event]) -> tuple[Line, ...]:
    """The lines of the run whose event log is ``log``, already parsed; nothing is read here.

    Raises:
        OrchestratorError: the log does not replay, or the run asks and is not released.
    """
    return lines_of(replay(list(log)))


def _availability(entry: Entry) -> Finding | None:
    held = entry.facts.availability
    if held is None:
        return None
    if held.status == "not_purchasable":
        return Finding("availability", "fails", "the part is not purchasable")
    return Finding("availability", "met", f"the part is {held.status.replace('_', ' ')}")


def _lead_time(entry: Entry) -> Finding:
    held = entry.facts.lead_time_to_norway
    if held is None:
        return Finding("lead_time", "not judged", "no lead time: the four-week limit is not judged")
    if held.scope != "norway":
        return Finding("lead_time", "not judged", UNVERIFIABLE)
    shown = f"{held.value} {held.unit} to Norway"
    if held.days() > LEAD_TIME_LIMIT_DAYS:
        return Finding("lead_time", "fails", f"{shown} is above the four-week limit")
    return Finding("lead_time", "met", f"{shown} is within the four-week limit")


def _minimum_order(entry: Entry, quantity: Count | None) -> Finding:
    held = entry.facts.minimum_order_quantity
    if held is None:
        return Finding(
            "minimum_order", "not judged", "no minimum order: the five-times rule is not judged"
        )
    if quantity is None:
        return Finding("minimum_order", "not judged", NO_QUANTITY)
    limit = MINIMUM_ORDER_FACTOR * quantity.value
    shown = f"minimum order {held.value} against {quantity.value} needed (limit {limit})"
    if held.value > limit:
        return Finding("minimum_order", "fails", f"{shown} is above five times the need")
    return Finding("minimum_order", "met", f"{shown} is within five times the need")


def border_of(entry: Entry | None) -> Border:
    """The flags of a line whose sheet entry is ``entry``: unknown where no region is known."""
    region: RegionName = "unknown" if entry is None or entry.region is None else entry.region.value
    import_vat, customs = BORDER_FLAGS[region]
    return Border(region=region, import_vat=import_vat, customs=customs)


def _region(border: Border) -> Finding:
    if border.region == "unknown":
        return Finding("region", "not judged", UNKNOWN_REGION)
    return Finding("region", "met", _REGION_SAID[border.region])


def _verdict(entry: Entry | None, missing: tuple[str, ...], found: tuple[Finding, ...]) -> Verdict:
    if any(one.outcome == "fails" for one in found):
        return "fails"
    if entry is None or missing or any(one.outcome == "not judged" for one in found):
        return "incomplete"
    return "passes"


def _compared(line: Line, entry: Entry | None) -> PartNumberStanding | None:
    """How the plan's part number for ``line`` stands against the sheet's entry for its node.

    ``None`` for a line of a run whose plan says neither a count nor a part number: nothing is
    marked there. The comparison is exact, character for character: no case folding, no
    trimming, no partial match.
    """
    if not line.planned:
        return None
    if line.part_number is None:
        return "not chosen"
    if entry is None:
        return "not in sheet"
    held = entry.maker_part_number
    if held is None:
        return "sheet names none"
    return "same" if held.value == line.part_number else "another part"


def _part_number(line: Line, entry: Entry | None) -> Finding | None:
    """What the part-number rule found, where it found anything that bears on the verdict."""
    standing = _compared(line, entry)
    if standing == "not chosen":
        return Finding("part_number", "not judged", NOT_CHOSEN_MEANS)
    if standing == "another part":
        held = None if entry is None else entry.maker_part_number
        stated = "none" if held is None else repr(held.value)
        return Finding(
            "part_number",
            "not judged",
            f"the plan's part number {line.part_number!r} is not the one the sheet states for "
            f"this line ({stated}): the sheet's figures are of another part, and none is judged",
        )
    if standing == "same":
        return Finding(
            "part_number", "met", f"the plan's part number {line.part_number!r} is the sheet's"
        )
    # Not in the sheet, or the sheet names no number: nothing to compare, and no finding.
    return None


def is_another_part(result: LineResult) -> bool:
    """Whether the sheet answered the line's node with another part than the plan's."""
    return result.part_number == "another part"


def check_line(line: Line, sheet: Sheet, quantity: Count | None) -> LineResult:
    """One line's verdict against ``sheet``.

    The quantity needed is the plan's where the line carries one, else ``quantity``, a person's
    statement to this check, else none.
    """
    needed: Count | None = quantity
    quantity_by: QuantityBy | None = None if quantity is None else "operator"
    if line.quantity is not None:
        needed, quantity_by = line.quantity, "plan"
    entry = sheet.entry_for(line.node)
    compared = _compared(line, entry)
    numbered = _part_number(line, entry)
    marked = () if numbered is None else (numbered,)
    if compared == "another part":
        # Another part's figures: the line reads as one the sheet does not hold.
        entry = None
    border = border_of(entry)
    if entry is None:
        return LineResult(
            line, None, FACTS, marked, needed, "incomplete", border, quantity_by, compared
        )
    missing = tuple(name for name in FACTS if getattr(entry.facts, name) is None)
    availability = _availability(entry)
    found = (
        *marked,
        *(() if availability is None else (availability,)),
        _lead_time(entry),
        _minimum_order(entry, needed),
        _region(border),
    )
    verdict = _verdict(entry, missing, found)
    return LineResult(line, entry, missing, found, needed, verdict, border, quantity_by, compared)


def counted_by_the_plan(lines: Iterable[Line], quantities: Mapping[str, Count]) -> tuple[str, ...]:
    """The nodes ``quantities`` names whose quantity the run's plan already states, sorted.

    The plan's count is the run's own record; a person's beside it would be one of two answers,
    and the check would have to pick. A caller refuses such a statement.
    """
    return tuple(
        sorted(line.node for line in lines if line.quantity is not None and line.node in quantities)
    )


def check_lines(
    lines: Iterable[Line], sheet: Sheet, quantities: Mapping[str, Count]
) -> tuple[LineResult, ...]:
    """Every line's verdict, in the order given."""
    return tuple(check_line(line, sheet, quantities.get(line.node)) for line in lines)


def check_log(log: Sequence[Event], sheet: Sheet) -> tuple[LineResult, ...]:
    """Every line's verdict for the run whose parsed event log is ``log``, against ``sheet``.

    A pure read for a caller that has the log's lines and a sheet already: nothing is opened
    here, and no quantity is taken but the plan's own.

    Raises:
        OrchestratorError: the log does not replay, or the run asks and is not released.
    """
    return check_lines(lines_of_log(log), sheet, {})


#: The command's exit status for each outcome over the lines.
EXIT_PASSES = 0
EXIT_FAILS = 1
EXIT_REFUSED = 2
EXIT_INCOMPLETE = 3
EXIT_NO_LINES = 4


def exit_status(results: tuple[LineResult, ...]) -> int:
    """The exit status over the lines.

    0 if there are lines and every one passes; 1 if any fails; 3 if none fails and any is
    incomplete; 4 if there are none.
    """
    if not results:
        return EXIT_NO_LINES
    verdicts = {one.verdict for one in results}
    if "fails" in verdicts:
        return EXIT_FAILS
    if "incomplete" in verdicts:
        return EXIT_INCOMPLETE
    return EXIT_PASSES
