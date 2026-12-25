"""Check 4: a declared source's own draw raises its bound only where a supply it names feeds it.

A battery rated for 20 W may supply 38 W while it takes 18 W in from a bench supply. The same
battery with no supply behind it takes in nothing, and its rating alone bounds it. Where the
graph leaves open whether something feeds the draw, the source is unchecked, never refused.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import graph, node

from physgate.gate import check_power
from physgate.gate.bounds_table import load_bounds
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.result import CheckRun, Observation
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import PowerDetails, Scope, UncheckedDetails

BATTERY = "electrical.battery"


def battery(
    supply: int, rating: int, draw: int | None, constrains: tuple[str, ...] = ()
) -> dict[str, Any]:
    """A 50 W*h battery that supplies, is rated for and draws what a case says."""
    quantities: dict[str, tuple[float | int, str]] = {
        "energy_capacity": (50, "W*h"),
        "max_discharge_power": (rating, "W"),
        "power_supply": (supply, "W"),
    }
    if draw is not None:
        quantities["power_draw"] = (draw, "W")
    return node(BATTERY, quantities=quantities, constrains=constrains)


def load(watts: int) -> dict[str, Any]:
    return node("electrical.load", quantities={"power_draw": (watts, "W")}, constrains=[BATTERY])


def bench(watts: int) -> dict[str, Any]:
    return node(
        "electrical.bench",
        quantities={"power_supply": (watts, "W"), "rated_output_power": (watts, "W")},
    )


def only(records: Sequence[Observation]) -> Observation:
    """The one record a case expects."""
    assert len(records) == 1, [o.message for o in records]
    return records[0]


def check(tmp_path: Path, scope: Scope, *payloads: dict[str, Any]) -> CheckRun:
    graph(tmp_path / "g", *payloads)
    view = GraphView.read(tmp_path / "g", base_revision=0)
    return check_power.run(CheckContext(view=view, scope=scope, bounds=load_bounds()))


@pytest.mark.parametrize("scope", ["module", "system"])
@pytest.mark.parametrize(("rating", "supply", "draw"), [(20, 38, 18), (10, 100, 90)])
def test_a_draw_no_supply_feeds_does_not_raise_what_a_battery_may_supply(
    tmp_path: Path, scope: Scope, rating: int, supply: int, draw: int
) -> None:
    ran = check(tmp_path, scope, battery(supply, rating, draw), load(supply))
    finding = only(ran.observations)
    assert finding.outcome == "fail" and finding.node == BATTERY
    assert isinstance(finding.details, PowerDetails)
    assert (finding.details.deficit.value, finding.details.deficit.unit) == (draw, "W")
    assert finding.expected == f"a supply of at most {rating} W (max_discharge_power {rating} W)"
    # The refusal says why the draw the node declares is not in the bound.
    assert f"its power_draw of {draw} W is not counted" in finding.message
    assert [q.name for q in finding.quantities] == [
        "power_supply",
        "max_discharge_power",
        "power_draw",
    ]


@pytest.mark.parametrize("scope", ["module", "system"])
def test_the_same_battery_fed_by_a_bench_supply_passes(tmp_path: Path, scope: Scope) -> None:
    fed = battery(38, 20, 18, constrains=("electrical.bench",))
    ran = check(tmp_path, scope, bench(18), fed, load(38))
    assert ran.observations == ()
    assert ran.evaluated > 0


@pytest.mark.parametrize("named", [(), ("electrical.mains",)])
def test_a_supply_within_the_rating_alone_needs_nothing_behind_it(
    tmp_path: Path, named: tuple[str, ...]
) -> None:
    ran = check(tmp_path, "system", battery(38, 38, 18, constrains=named), load(38))
    # The budget, the rating and the discharge rate.
    assert ran.observations == () and ran.evaluated == 3


def test_an_edge_to_a_part_that_supplies_nothing_feeds_no_draw(tmp_path: Path) -> None:
    held = battery(38, 20, 18, constrains=("mechanical.bracket",))
    bracket = node("mechanical.bracket", domain="mechanical", quantities={"mass": (0.1, "kg")})
    finding = only(check(tmp_path, "system", bracket, held, load(38)).observations)
    assert finding.outcome == "fail" and finding.node == BATTERY
    assert finding.value is not None and finding.value.value == 18


def fuse(*constrains: str) -> dict[str, Any]:
    return node(
        "electrical.fuse", quantities={"current_limit": (10, "A")}, constrains=list(constrains)
    )


@pytest.mark.parametrize("leads_to", [(), ("mechanical.bracket",), (BATTERY,)])
def test_a_fuse_that_leads_to_no_supply_feeds_no_draw(
    tmp_path: Path, leads_to: tuple[str, ...]
) -> None:
    # The last one leads back to the battery itself, which cannot feed its own draw.
    held = battery(38, 20, 18, constrains=("electrical.fuse",))
    bracket = node("mechanical.bracket", domain="mechanical", quantities={"mass": (0.1, "kg")})
    ran = check(tmp_path, "system", bracket, fuse(*leads_to), held, load(38))
    finding = only([o for o in ran.observations if o.outcome == "fail"])
    assert finding.node == BATTERY
    assert finding.value is not None and finding.value.value == 18


#: What a battery may name that could feed it without the graph saying so.
UNSAID: dict[str, tuple[dict[str, Any], ...]] = {
    # Another attempt has not written it yet.
    "electrical.mains": (),
    # Its supply stands on the node of the module that produces it.
    "iface.power_bus": (
        node("iface.power_bus", kind="interface", quantities={"supply_voltage": (12, "V")}),
    ),
    # Its own budget is left unchecked for the same missing number.
    "electrical.power": (node("electrical.power", kind="module"),),
    # The bench supply behind the fuse is charged with no draw of the battery's.
    "electrical.fuse": (bench(18), fuse("electrical.bench")),
}


@pytest.mark.parametrize("scope", ["module", "system"])
@pytest.mark.parametrize("named", UNSAID)
def test_a_draw_the_graph_may_still_feed_leaves_the_source_unchecked(
    tmp_path: Path, scope: Scope, named: str
) -> None:
    ran = check(tmp_path, scope, *UNSAID[named], battery(38, 20, 18, constrains=(named,)), load(38))
    assert not [o for o in ran.observations if o.outcome == "fail"]
    record = only([o for o in ran.observations if o.node == BATTERY])
    assert record.outcome == "unchecked"
    assert named in record.message and "18 W" in record.message
    assert record.details == UncheckedDetails(quantities=("power_draw",))
    # The battery's discharge rate, and at system scope its budget, were judged. Its rating
    # was not, so it is not counted among them. A bench supply behind a fuse has
    # its rating judged at both scopes, and its budget at system scope.
    judged = 1 if scope == "module" else 2
    assert ran.evaluated == judged * (2 if named == "electrical.fuse" else 1)


def test_a_supply_past_the_rating_and_the_draw_together_is_refused_whatever_feeds_it(
    tmp_path: Path,
) -> None:
    over = battery(40, 10, 18, constrains=("electrical.mains",))
    finding = only(check(tmp_path, "system", over, load(40)).observations)
    assert finding.outcome == "fail"
    assert finding.message == (
        "electrical.battery supplies 40 W, more than its declared bound of 28 W "
        "(max_discharge_power 10 W plus power_draw 18 W) by 12 W; a source cannot deliver "
        "more than it is rated for"
    )


def test_the_gate_blocks_the_invented_draw_and_never_the_open_one(tmp_path: Path) -> None:
    graph(tmp_path / "bad", battery(38, 20, 18), load(38))
    refused = PhysicsGate().run(GraphView.read(tmp_path / "bad", 0), ["module"], "on")
    assert refused.verdict == "fail" and refused.failing_check == "power"
    graph(tmp_path / "open", battery(38, 20, 18, constrains=("electrical.mains",)), load(38))
    left = PhysicsGate().run(GraphView.read(tmp_path / "open", 0), ["module"], "on")
    assert left.verdict == "pass"
    power = [c for c in left.checks if c.name == "power"]
    assert [c.node for c in power if c.outcome == "unchecked"] == [BATTERY]
