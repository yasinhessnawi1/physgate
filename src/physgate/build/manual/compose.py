"""The manual's text, composed by rule from the inputs: the same inputs give the same bytes.

Five sections after the first page's statement, each always there, each saying so where it has
nothing to show: the parts list with the bill-of-materials check's verdicts, the drawings by
reference to their SVGs with their release state, the wiring as a connection table per netlist,
the assembly order, and each component's notes. Every text that comes from a record is escaped,
so a name or a note can neither break a table nor become markup; every id the records spell is
held to its pattern before it gets here. Numbered lists are not used: a number would read as an
order where none is stated.

What no record states is said to be not recorded, and is never filled in: a component with no
close-out has no notes recorded and no place in the order recorded, and a drawing or a netlist
no close-out names is shown with no component. "Not recorded" (there is no close-out) is kept
apart from "not stated" (a close-out is there and states none).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from physgate.build.bom.check import NOT_COMPARED
from physgate.build.manual.order import NOT_RECORDED, NOT_STATED
from physgate.build.manual.record import RECORD_FILE, STATEMENT
from physgate.build.manual.release_state import NOT_RELEASED

if TYPE_CHECKING:
    from collections.abc import Sequence

    from physgate.build.bom.check import LineResult
    from physgate.build.manual.inputs import Drawing, Inputs, Netlist
    from physgate.build.manual.netlist import Pin

TITLE = "# Assembly manual"
#: The words for a person's decision on a component of the plan.
DECISIONS = {
    "have": "a person has it",
    "make": "a person makes it",
    "find": "to buy",
}
NOT_CHECKED = "not checked: only a part to buy is checked against the price sheet"
#: What is printed for a component the folder holds no close-out for.
NO_NOTES = "no notes recorded for this component"
NO_CLOSEOUT = "the folder holds no close-out for it"
#: Said over the connection tables: what the netlists hold that the tables do not give.
NO_VALUES = (
    "A part is given by its reference alone: its value and its footprint are not shown here, and "
    "are in the netlist file named with each table, where the design states them."
)
#: Markdown's punctuation that a record's text must not use as markup.
_MARKUP = re.compile(r"([\\`*_{}\[\]<>()#+!|~&])")
#: A line break, a separator or another control character: none may reach the document from a
#: record, or a text could end its line and start a heading or a row of its own. The marks that
#: turn the direction of the text after them are among them (U+061C, U+200E, U+200F, U+202A to
#: U+202E, U+2066 to U+2069): one would show a record's text in another order than its bytes.
_BREAK = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
#: What a viewer makes a link of with no markup around it: the separator after an address's
#: scheme, and the prefix of a bare host name, in any case.
_ADDRESS = re.compile(r"://|[wW]{3}\.")


def _unlinked(found: re.Match[str]) -> str:
    return found.group(0).replace("/", "\\/").replace(".", "\\.")


def text(value: str) -> str:
    """``value`` as inline text on one line, shown as written and never as markup.

    Each line break, other control character or direction mark becomes a space, every markup
    character is escaped, and a bare address is escaped where a viewer would otherwise make a
    link of it: it reads as written and leads nowhere.
    """
    return _ADDRESS.sub(_unlinked, _MARKUP.sub(r"\\\1", _BREAK.sub(" ", value)))


def _row(*cells: str) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(headings: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> list[str]:
    return [_row(*headings), _row(*("---" for _ in headings)), *(_row(*row) for row in rows)]


def _first_page(inputs: Inputs) -> list[str]:
    held = len(inputs.closeouts)
    closeouts = (
        "none" if not held else f"{held} of the plan's {len(inputs.components)} components have one"
    )
    return [
        TITLE,
        "",
        f"**{STATEMENT}**",
        "",
        (
            "Every section below is composed by fixed rules from the records of run "
            f"{text(inputs.run_id)}: the run's event log, the price sheet, the close-outs the "
            f"folder holds ({closeouts}), the drawings' records and the netlists. What no record "
            "states is said to be not recorded and is not filled in. Nothing in it was written "
            f"by a model or by hand for this document. Each input is named in {RECORD_FILE}, "
            "beside this file, by its place, its size and its sha256."
        ),
    ]


def _verdict(result: LineResult | None, choice: str) -> str:
    if choice != "find":
        return NOT_CHECKED
    if result is None:
        return "no line of the check"
    return result.verdict


def _quantities(inputs: Inputs) -> str:
    """Whose quantities the lines are judged with, taken from the lines themselves."""
    stated = None if inputs.quantities_by is None else text(inputs.quantities_by)
    planned = any(one.quantity_by == "plan" for one in inputs.results)
    if not planned:
        return (
            "Quantities needed: none stated, so no minimum order is judged and no line can pass."
            if stated is None
            else f"Quantities needed: as stated by {stated}."
        )
    if all(one.quantity_by == "plan" for one in inputs.results):
        return "Quantities needed: as the run's plan counts them."
    others = (
        "a line the plan does not count has none, so its minimum order is not judged and it "
        "cannot pass"
        if stated is None
        else f"for a line the plan does not count, as stated by {stated}"
    )
    return f"Quantities needed: as the run's plan counts them; {others}."


def _plan_s_part(result: LineResult) -> list[str]:
    """The part number the plan chose for a line, and that it was not compared where it was not.

    Nothing for a line of a run whose plan gives neither a count nor a part number.
    """
    if result.part_number is None:
        return []
    number = result.line.part_number
    out = [f"- the plan's part number: {'not chosen' if number is None else text(number)}"]
    if result.part_number == "sheet names none":
        out.append(f"- part number: not compared: {NOT_COMPARED}")
    return out


def _parts(inputs: Inputs) -> list[str]:
    header = inputs.sheet
    out = [
        "## Parts list",
        "",
        (
            f"The price sheet is an {text(header.kind)}, written for {text(header.written_for)} "
            f"on {header.written_on.isoformat()}: {text(header.statement)}"
        ),
        "",
        _quantities(inputs),
        "",
    ]
    by_node = {one.line.node: one for one in inputs.results}
    closed_out = {one.component for one in inputs.closeouts}
    drawings: dict[str, list[str]] = {}
    for drawing in inputs.drawings:
        if drawing.component is not None:
            drawings.setdefault(drawing.component, []).append(drawing.part)
    rows = [
        (
            text(one.node),
            text(one.label),
            one.domain,
            DECISIONS[inputs.choices.get(one.node, "find")],
            _verdict(by_node.get(one.node), inputs.choices.get(one.node, "find")),
            (
                ", ".join(text(p) for p in drawings.get(one.node, [])) or "none stated"
                if one.node in closed_out
                else "not recorded"
            ),
        )
        for one in inputs.components
    ]
    out += _table(("Component", "Label", "Domain", "Decision", "Check", "Drawings"), rows)
    for result in inputs.results:
        out += ["", f"Check of {text(result.line.node)}: {result.verdict}.", *_plan_s_part(result)]
        if result.entry is None:
            out.append("- not found in the price sheet")
        else:
            out.append(f"- missing facts: {', '.join(result.missing) or 'none'}")
        out += [
            f"- {one.rule.replace('_', ' ')}: {one.outcome}: {text(one.message)}"
            for one in result.findings
        ]
    return out


def _drawing(drawing: Drawing) -> list[str]:
    release = (
        f"released ({text(drawing.release.reason)})"
        if drawing.release.released
        else f"**{NOT_RELEASED}** ({text(drawing.release.reason)})"
    )
    if drawing.component is None:
        heading = [
            f"### Drawing {text(drawing.part)}",
            "",
            (
                "- component: not recorded: no close-out names this drawing, and no other "
                "record in the folder says which component it is of"
            ),
        ]
    else:
        heading = [f"### Drawing {text(drawing.part)}, of {text(drawing.component)}", ""]
    return [
        "",
        *heading,
        f"- release: {release}",
        f"- SVG: {text(drawing.svg_file)}, {drawing.svg_size} bytes, sha256 {drawing.svg_sha256}",
        f"- record: {text(drawing.record_file)}",
        f"- geometry hash: {drawing.geometry_hash}",
    ]


def _drawings(inputs: Inputs) -> list[str]:
    out = ["## Drawings"]
    if not inputs.drawings:
        return [*out, "", "The folder holds no drawing, and no close-out names one."]
    asked = (
        (
            "No run was named when this manual was assembled, so the approval queue was not "
            f"asked and every drawing is marked {NOT_RELEASED}."
        )
        if inputs.asked_run is None
        else (
            "Whether a drawing is released was asked of the approval queue of run "
            f"{text(inputs.asked_run)}, for exactly the bytes of the drawing's record in the "
            "folder. A drawing that queue does not hold an approve for is marked "
            f"{NOT_RELEASED}."
        )
    )
    out += [
        "",
        (
            f"Each drawing is given by reference to its SVG. {asked} A release file beside a "
            "drawing is a copy and never the answer."
        ),
    ]
    for drawing in inputs.drawings:
        out += _drawing(drawing)
    return out


def _pin(pin: Pin) -> str:
    named = f"{text(pin.ref)} pin {text(pin.pin)}"
    return named if pin.function is None else f"{named} ({text(pin.function)})"


def _netlist(netlist: Netlist) -> list[str]:
    out = [
        "",
        (
            f"### Netlist {text(netlist.name)}"
            if netlist.component is None
            else f"### Netlist {text(netlist.name)}, of {text(netlist.component)}"
        ),
        "",
        f"From {text(netlist.file)}, sha256 {netlist.sha256}.",
        "",
    ]
    if netlist.exported is not None:
        which = (
            " (two of the plan's folders end in that name; the output of the command that laid "
            "this folder out says which)"
            if len(netlist.exported.modules) > 1
            else ""
        )
        out += [
            (
                f"By its name this is the netlist {text(netlist.exported.own)} of the module "
                f"{' or '.join(text(one) for one in netlist.exported.modules)}{which}: another "
                "module exports one of that name too, so the folder holds each with its module's "
                "name in front."
            ),
            "",
        ]
    if netlist.component is None:
        out += [
            (
                "Component not recorded: no close-out names this netlist, and no other record "
                "in the folder says which component it is of."
            ),
            "",
        ]
    if not netlist.nets:
        return [*out, "The netlist defines no net."]
    rows = [
        (
            text(net.name),
            "; ".join(_pin(pin) for pin in sorted(net.pins, key=lambda p: (p.ref, p.pin)))
            or "no pin",
        )
        for net in sorted(netlist.nets, key=lambda n: n.name)
    ]
    return out + _table(("Net", "Connects"), rows)


def _wiring(inputs: Inputs) -> list[str]:
    out = ["## Wiring"]
    if not inputs.netlists:
        return [
            *out,
            "",
            (
                "The plan has no electrical component, no close-out names a netlist and the "
                "folder holds none."
            ),
        ]
    out += ["", f"Each net of each netlist, with every pin it connects. {NO_VALUES}"]
    for netlist in inputs.netlists:
        out += _netlist(netlist)
    return out


def _order(inputs: Inputs) -> list[str]:
    out = ["## Assembly order", ""]
    order = inputs.order
    unrecorded = ", ".join(text(one) for one in order.unrecorded)
    if not inputs.closeouts:
        return [
            *out,
            (
                f"{NOT_RECORDED[0].upper()}{NOT_RECORDED[1:]}: the folder holds no close-out, "
                "and no other record of the run states an assembly order."
            ),
        ]
    if not order.stages:
        out.append(f"{NOT_STATED[0].upper()}{NOT_STATED[1:]}.")
        if unrecorded:
            out += ["", f"For {unrecorded}: {NOT_RECORDED} ({NO_CLOSEOUT})."]
        return out
    out.append(
        "Derived only from the steps each close-out says another follows. Steps in one stage "
        "have no order stated between them."
    )
    for number, stage in enumerate(order.stages, start=1):
        out += ["", f"### Stage {number}", ""]
        for placed in stage:
            after = f" (after {', '.join(placed.step.after)})" if placed.step.after else ""
            out.append(
                f"- {placed.step.id}, of {text(placed.component)}{after}: {text(placed.step.text)}"
            )
    if order.unstated:
        named = ", ".join(text(one) for one in order.unstated)
        out += ["", f"For {named}: {NOT_STATED}."]
    if unrecorded:
        out += ["", f"For {unrecorded}: {NOT_RECORDED} ({NO_CLOSEOUT})."]
    return out


def _notes(inputs: Inputs) -> list[str]:
    out = ["## Notes per component"]
    closeouts = {one.component: one for one in inputs.closeouts}
    for component in inputs.components:
        out += ["", f"### {text(component.node)}, {text(component.label)}", ""]
        closeout = closeouts.get(component.node)
        if closeout is None:
            out.append(f"{NO_NOTES} ({NO_CLOSEOUT})")
        else:
            out += [f"- {text(note)}" for note in closeout.notes] or ["No note stated."]
    return out


def compose(inputs: Inputs) -> bytes:
    """The manual's bytes, composed from ``inputs``: UTF-8, Unix line ends, one at the end."""
    sections = [
        _first_page(inputs),
        _parts(inputs),
        _drawings(inputs),
        _wiring(inputs),
        _order(inputs),
        _notes(inputs),
    ]
    lines = [line for section in sections for line in [*section, ""]]
    return ("\n".join(lines).rstrip("\n") + "\n").encode("utf-8")
