"""The firmware timing graph the timing-budget rows share: a plan's budget and a module's figures.

The shape and the numbers are those of the fourth slice run on the reference brief, under the
catalogue's names: an interface node holding the plan's computation delay budget, and a
component whose ``constrains`` edge names it. No node is of kind ``module``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gate_fixtures import node

from physgate.gate.graph import GraphView
from physgate.state.store import Store

BUDGET = "firmware.loop_timing"
MODULE = "firmware.build_result"

#: What the run's firmware module declared, under the catalogue's names.
DECLARED: dict[str, tuple[float | int, str]] = {
    "update_execution_time": (0.0022745625, "s"),
    "update_rate": (100.0000129, "Hz"),
    "cpu_utilisation": (0.244, "1"),
    "computation_delay": (0.00144725, "s"),
}
#: What the run's plan declared on the interface node.
PLANNED: dict[str, tuple[float | int, str]] = {"computation_delay_budget": (0.002, "s")}
#: The module's computation delay raised past the plan's 2 ms.
LATE = (0.0025, "s")


def payloads(
    declared: dict[str, tuple[float | int, str]] | None = None,
    planned: dict[str, tuple[float | int, str]] | None = None,
) -> list[dict[str, Any]]:
    """The interface node the plan wrote, then the firmware module's node, as the run had them."""
    budget = node(
        BUDGET,
        kind="interface",
        domain="firmware",
        quantities=PLANNED if planned is None else planned,
    )
    module = node(
        MODULE,
        domain="firmware",
        quantities=DECLARED if declared is None else declared,
        constrains=[BUDGET],
    )
    for name, q in budget["quantities"].items():
        q["source"] = f"the plan's ceiling for {name}"
        q["written_by"] = "planner"
    for name, q in module["quantities"].items():
        q["source"] = f"the firmware module's figure for {name}"
    return [budget, module]


def with_values(**changes: tuple[float | int, str] | None) -> dict[str, tuple[float | int, str]]:
    """The module's declared figures with some changed, added or (``None``) left out."""
    declared = dict(DECLARED)
    for name, value in changes.items():
        if value is None:
            declared.pop(name, None)
        else:
            declared[name] = value
    return declared


def view_of(
    root: Path, nodes: list[dict[str, Any]], *, attempt_from: int | None = None
) -> GraphView:
    """The graph of ``nodes``; the nodes from index ``attempt_from`` on are the attempt's own."""
    store = Store(root)
    base = 0
    try:
        for index, payload in enumerate(nodes):
            if attempt_from is not None and index == attempt_from:
                base = store.head_revision()
            assert store.write_node(dict(payload), str(payload["owner_role"])).accepted
    finally:
        store.close()
    return GraphView.read(root, base_revision=base)
