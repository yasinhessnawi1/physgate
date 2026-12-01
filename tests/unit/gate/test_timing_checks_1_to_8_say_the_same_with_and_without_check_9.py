"""Checks 1 to 8 write the same records, byte for byte, with the timing check and without it.

The timing check is a ninth check with records of its own. It reads the graph, never writes it,
forms its own instances, and changes nothing the other checks see or say. So the same graph,
judged by the gate as registered and by a gate with the timing check left out, gives records for
checks 1 to 8 that are identical in every byte, at every scope and in either mode, the same
verdict, and the same catalogue digest: only the timing check's own records differ.

The graphs are every graph the gate's record of its earlier verdicts holds, the graph that
breaks every check, and timing graphs: the reference run's firmware nodes clean and with each
figure past its limit, one that holds every timing name, and one whose timing figures are in
units that do not agree with each other. On that last graph the unit check refuses each name by
its own kind, in both gates alike, and writes nothing about a timing relation: the relations are
the timing check's alone, so no unit failure can block on one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import all_six, node
from timing_fixtures import LATE, PLANNED, payloads, with_values

from physgate.gate import check_units
from physgate.gate.bounds_table import load_bounds
from physgate.gate.catalogue import RELATIONS
from physgate.gate.context import CheckContext
from physgate.gate.graph import GraphView
from physgate.gate.registry import REGISTRY
from physgate.gate.relations import instances
from physgate.gate.runner import PhysicsGate
from physgate.orchestrator.protocols import GateResult, RunningGateMode, Scope, UnitDetails
from physgate.state.store import Store

RECORD = Path(__file__).parent / "gate_before" / "record.json"
SCOPES: tuple[Scope, ...] = ("subtask", "module", "system")
MODES: tuple[RunningGateMode, ...] = ("on", "observe")

#: Every timing name on one node, each rule formed and judged, with its ceilings beside it; the
#: declared utilisation is below the update's own share of 0.8.
EVERY_NAME = [
    node(
        "firmware.loop",
        domain="firmware",
        quantities={
            "update_execution_time": (0.004, "s"),
            "update_rate": (200, "Hz"),
            "cpu_utilisation": (0.75, "1"),
            "cpu_utilisation_limit": (0.7, "1"),
            "computation_delay": (0.003, "s"),
            "computation_delay_budget": (0.002, "s"),
            "periodic_task_count": (3, "1"),
        },
    )
]

#: Timing figures whose units do not agree with one another: a delay in seconds held to a budget
#: in hertz, an execution time in metres beside a rate in radians per second, a utilisation in
#: seconds held to a limit in volts.
MISMATCHED = [
    node(
        "firmware.plan",
        kind="interface",
        domain="firmware",
        quantities={
            "computation_delay_budget": (500, "Hz"),
            "cpu_utilisation_limit": (0.7, "V"),
        },
    ),
    node(
        "firmware.loop",
        domain="firmware",
        quantities={
            "update_execution_time": (0.004, "m"),
            "update_rate": (1256.6, "rad/s"),
            "cpu_utilisation": (0.9, "s"),
            "computation_delay": (0.003, "s"),
            "periodic_task_count": (3, "1"),
        },
        constrains=["firmware.plan"],
    ),
]


def graphs() -> list[tuple[str, list[dict[str, Any]]]]:
    """Every graph the record holds, the graph breaking every check, and the timing graphs."""
    cases = json.loads(RECORD.read_bytes())["cases"]
    held = [(str(c["id"]), list(c["nodes"])) for c in cases if c.get("nodes")]
    late = with_values(
        computation_delay=LATE,
        update_execution_time=(0.011, "s"),
        cpu_utilisation=(1.2, "1"),
        periodic_task_count=(2, "1"),
    )
    limited = {**PLANNED, "cpu_utilisation_limit": (0.5, "1")}
    return [
        *held,
        ("all-six", list(all_six())),
        ("timing-clean", payloads()),
        ("timing-late", payloads(late, limited)),
        ("timing-every-name", EVERY_NAME),
        ("timing-mismatched", MISMATCHED),
        ("all-six-and-timing", [*all_six(), *payloads(late, limited)]),
    ]


def write(root: Path, payloads_: list[dict[str, Any]]) -> GraphView:
    store = Store(root)
    try:
        for payload in payloads_:
            assert store.write_node(dict(payload), str(payload["owner_role"])).accepted
    finally:
        store.close()
    return GraphView.read(root, base_revision=0)


def others(result: GateResult) -> list[str]:
    """Checks 1 to 8's records as the lines a gate event writes, in order."""
    return [r.model_dump_json() for r in result.checks if r.name != "timing"]


Judged = list[tuple[str, RunningGateMode, GateResult, GateResult]]


@pytest.fixture(scope="module")
def judged(tmp_path_factory: pytest.TempPathFactory) -> Judged:
    """(the graph's id, the mode, the gate with check 9, the gate without), over every graph."""
    root = tmp_path_factory.mktemp("graphs")
    with_timing = PhysicsGate()
    without = PhysicsGate(registry=tuple(c for c in REGISTRY if c.name != "timing"))
    assert [c.name for c in REGISTRY][-1] == "timing"
    found: Judged = []
    for k, (cid, nodes) in enumerate(graphs()):
        view = write(root / str(k), nodes)
        found.extend(
            (cid, mode, with_timing.run(view, SCOPES, mode), without.run(view, SCOPES, mode))
            for mode in MODES
        )
    return found


def test_checks_1_to_8_are_byte_identical_with_and_without_the_timing_check(
    judged: Judged,
) -> None:
    assert len(judged) > 1400
    differing = [(cid, mode) for cid, mode, nine, eight in judged if others(nine) != others(eight)]
    assert differing == []
    assert all(len(others(nine)) == len(eight.checks) for _, _, nine, eight in judged)


def test_the_timing_check_changes_no_verdict_and_no_digest(judged: Judged) -> None:
    for _, _, nine, eight in judged:
        assert nine.catalogue_sha256 == eight.catalogue_sha256
        assert (nine.verdict, nine.failing_check, nine.numeric_output, nine.quantities) == (
            eight.verdict,
            eight.failing_check,
            eight.numeric_output,
            eight.quantities,
        )
        assert not any(
            r.name == "timing" and (r.blocking or r.outcome == "fail") for r in nine.checks
        )


def test_the_timing_check_judged_something_on_these_graphs_so_the_comparison_means_something(
    judged: Judged,
) -> None:
    records = [r for _, _, nine, _ in judged for r in nine.checks if r.name == "timing"]
    assert {"pass", "warn", "unchecked"} <= {r.outcome for r in records}
    assert {getattr(r.details, "rule", None) for r in records if r.outcome == "warn"} == {
        "update_fits_period",
        "utilisation_covers_update",
        "utilisation_within_limit",
        "delay_within_budget",
        "rate_monotonic_bound",
    }
    blocked = [cid for cid, _, nine, _ in judged if nine.verdict == "fail"]
    assert "all-six-and-timing" in blocked and "timing-late" not in blocked


def test_the_unit_check_reads_no_timing_relation_on_mismatched_timing_units(
    tmp_path: Path,
) -> None:
    view = write(tmp_path / "g", MISMATCHED)
    # No timing relation is an instance the unit check or any of checks 3 to 6 is handed.
    timing = {name for name, relation in RELATIONS.items() if relation.judged_by == 9}
    assert len(timing) == 5
    assert not timing & {i.relation.name for i in instances(view)}
    assert not timing & {i.relation.name for i in instances(write(tmp_path / "h", EVERY_NAME))}
    # Each mismatched name is refused once, by its own kind; nothing compares two of them.
    for scope in ("subtask", "system"):
        ran = check_units.run(CheckContext(view=view, scope=scope, bounds=load_bounds()))  # type: ignore[arg-type]
        failures = [o for o in ran.observations if o.outcome == "fail"]
        assert sorted(o.message.split(" of ")[0] for o in failures) == [
            "computation_delay_budget",
            "cpu_utilisation",
            "cpu_utilisation_limit",
            "update_execution_time",
            "update_rate",
        ]
        for failure in failures:
            assert isinstance(failure.details, UnitDetails)
            assert "<=" not in failure.details.expression
        # Seven quantities are read, and no relation beside them.
        assert ran.evaluated == 7
