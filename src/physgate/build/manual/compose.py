"""The manual's text, composed by rule from the inputs: the same inputs give the same bytes.

Five sections after the first page's statement, each always there, each saying so where it has
nothing to show: the parts list with the bill-of-materials check's verdicts, the drawings by
reference to their SVGs with their release state, the wiring as a connection table per netlist,
the assembly order, and each component's notes. Every text that comes from a record is escaped,
so a name or a note can neither break a table nor become markup; every id the records spell is
held to its pattern before it gets here. Numbered lists are not used: a number would read as an
order where none is stated.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from physgate.build.manual.order import NOT_STATED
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
#: Markdown's punctuation that a record's text must not use as markup.
_MARKUP = re.compile(r"([\\`*_{}\[\]<>()#+!|~&])")
#: A line break, a separator or another control character: none may reach the document from a
#: record, or a text could end its line and start a heading or a row of its own.
_BREAK = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def text(value: str) -> str:
    """``value`` as inline text on one line, shown as written and never as markup.

    Each line break or other control character becomes a space, and every markup character is
    escaped.
    """
    return _MARKUP.sub(r"\\\1", _BREAK.sub(" ", value))


def _row(*cells: str) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(headings: tuple[str, ...], rows: Sequence[tuple[str, ...]]) -> list[str]:
    return [_row(*headings), _row(*("---" for _ in headings)), *(_row(*row) for row in rows)]


def _first_page(inputs: Inputs) -> list[str]:
    return [
        TITLE,
        "",
        f"**{STATEMENT}**",
        "",
        (
            "Every section below is composed by fixed rules from the records of run "
            f"{text(inputs.run_id)}: the run's event log, the price sheet, each component's "
            "close-out, the drawings' records and the netlists. Nothing in it was written by a "
            f"model or by hand for this document. Each input is named in {RECORD_FILE}, beside "
            "this file, by its place, its size and its sha256."
        ),
    ]


def _verdict(result: LineResult | None, choice: str) -> str:
    if choice != "find":
        return NOT_CHECKED
    if result is None:
        return "no line of the check"
    return result.verdict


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
        (
            "Quantities needed: none stated, so no minimum order is judged and no line can pass."
            if inputs.quantities_by is None
            else f"Quantities needed: as stated by {text(inputs.quantities_by)}."
        ),
        "",
    ]
    by_node = {one.line.node: one for one in inputs.results}
    drawings: dict[str, list[str]] = {}
    for drawing in inputs.drawings:
        drawings.setdefault(drawing.component, []).append(drawing.part)
    rows = [
        (
            text(one.node),
            text(one.label),
            one.domain,
            DECISIONS[inputs.choices.get(one.node, "find")],
            _verdict(by_node.get(one.node), inputs.choices.get(one.node, "find")),
            ", ".join(text(p) for p in drawings.get(one.node, [])) or "none stated",
        )
        for one in inputs.components
    ]
    out += _table(("Component", "Label", "Domain", "Decision", "Check", "Drawings"), rows)
    for result in inputs.results:
        out += ["", f"Check of {text(result.line.node)}: {result.verdict}."]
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
    return [
        "",
        f"### Drawing {text(drawing.part)}, of {text(drawing.component)}",
        "",
        f"- release: {release}",
        f"- SVG: {text(drawing.svg_file)}, {drawing.svg_size} bytes, sha256 {drawing.svg_sha256}",
        f"- record: {text(drawing.record_file)}",
        f"- geometry hash: {drawing.geometry_hash}",
    ]


def _drawings(inputs: Inputs) -> list[str]:
    out = ["## Drawings"]
    if not inputs.drawings:
        return [*out, "", "No close-out names a drawing."]
    out += [
        "",
        (
            "Each drawing is given by reference to its SVG. A drawing a person has not released "
            f"through the approval queue is marked {NOT_RELEASED}."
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
        f"### Netlist {text(netlist.name)}, of {text(netlist.component)}",
        "",
        f"From {text(netlist.file)}, sha256 {netlist.sha256}.",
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
        return [*out, "", "The plan has no electrical component and no close-out names a netlist."]
    out += ["", "Each net of each netlist, with every pin it connects."]
    for netlist in inputs.netlists:
        out += _netlist(netlist)
    return out


def _order(inputs: Inputs) -> list[str]:
    out = ["## Assembly order", ""]
    order = inputs.order
    if not order.stages:
        return [*out, f"{NOT_STATED[0].upper()}{NOT_STATED[1:]}."]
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
    return out


def _notes(inputs: Inputs) -> list[str]:
    out = ["## Notes per component"]
    labels = {one.node: one.label for one in inputs.components}
    for closeout in inputs.closeouts:
        out += ["", f"### {text(closeout.component)}, {text(labels[closeout.component])}", ""]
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
