"""Whatever a session writes into a node, the gate answers with a recorded verdict.

An exception out of the gate records nothing: the run stops, no repair is asked for, and a run
that is resumed over the same graph stops again. So the rule is held as a rule: every quantity a
relation reads is written in units of another kind, with an offset, and at sizes no float holds,
in a graph where every relation forms, and then random sparse graphs are judged. The single
writings that did stop the gate are pinned beside it, each with the words of its refusal.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from gate_fixtures import graph, integrated, node

from physgate.gate.catalogue import KINDS, QUANTITIES, RELATION_NAMES
from physgate.gate.graph import ChangeHistory, GraphView
from physgate.gate.runner import PhysicsGate
from physgate.gate.units import LARGEST, UnitRefusedError, bounded, measure
from physgate.orchestrator.protocols import ChangeSet, GateResult, RunningGateMode, Scope
from physgate.state.schema import validate_node

PART, OTHER, MODULE = "electrical.driver", "electrical.motor", "electrical.drive"
SCOPES: tuple[Scope, ...] = ("subtask", "module", "system")
Written = tuple[float | int, str]

#: What a session can put in a quantity that no kind takes: (value or None for a sound one, unit
#: or None for the kind's own).
ODD: tuple[tuple[float | int | None, str | None], ...] = (
    (None, "C"),
    (None, "degC"),
    (None, "delta_degC"),
    (None, "degC*m**2"),
    (None, "1/degC"),
    (None, "dB"),
    (None, "furlongs_per_what"),
    (None, "Ym**99"),
    (10**400, None),
    (-(10**400), None),
    (1e308, None),
    (5e-324, None),
    (0, None),
)


@pytest.fixture(scope="module")
def gate() -> PhysicsGate:
    return PhysicsGate()


def _sound(name: str) -> Written:
    kind = KINDS[QUANTITIES[name].kind]
    return (300 if kind.absolute else 1, kind.canonical)


def _view(*payloads: dict[str, Any]) -> GraphView:
    """The payloads as a graph one attempt wrote, with no store: a sweep writes hundreds."""
    nodes = {p["id"]: validate_node(p) for p in sorted(payloads, key=lambda p: str(p["id"]))}
    return GraphView(
        nodes=nodes,
        revisions={n: at for at, n in enumerate(nodes, start=1)},
        base_revision=0,
        timeline={n: ((at, node_),) for at, (n, node_) in enumerate(nodes.items(), start=1)},
        history=ChangeHistory(
            baseline=0,
            change_sets=(
                ChangeSet(subtask_id="s1", attempt=1, revisions=tuple(range(1, len(nodes) + 1))),
            ),
        ),
    )


def _judged(
    gate: PhysicsGate, view: GraphView, scopes: tuple[Scope, ...], mode: RunningGateMode, what: str
) -> GateResult:
    """The gate's result, dumped as the log dumps it; an exception is the finding."""
    try:
        result = gate.run(view, scopes, mode)
        result.model_dump_json()
    except Exception as exc:  # noqa: BLE001 - any exception is the finding
        pytest.fail(f"the gate gave no verdict on {what}: {type(exc).__name__}")
    return result


@pytest.mark.parametrize("odd", ODD, ids=lambda o: f"{str(o[0])[:6]}-{o[1]}")
def test_every_relation_s_quantity_in_an_odd_writing_gets_a_verdict(
    gate: PhysicsGate, odd: tuple[float | int | None, str | None]
) -> None:
    every = {name: _sound(name) for name in RELATION_NAMES}
    for name in RELATION_NAMES:
        value, unit = _sound(name)
        written = (value if odd[0] is None else odd[0], odd[1] or unit)
        view = _view(
            node(PART, quantities={**every, name: written}, constrains=[OTHER, MODULE]),
            node(OTHER, quantities=every, constrains=[MODULE]),
            node(MODULE, kind="module", quantities=every),
        )
        result = _judged(gate, view, ("system",), "on", f"{name} = {str(written)[:40]}")
        assert result.checks


@pytest.mark.parametrize("seed", range(4))
def test_a_random_sparse_graph_gets_a_verdict(gate: PhysicsGate, seed: int) -> None:
    drawn = random.Random(seed)  # noqa: S311 - a test's draw
    ids = [PART, OTHER, MODULE, "mechanical.plate"]
    for _ in range(60):
        nodes = []
        for node_id in ids:
            quantities = {}
            for name in drawn.sample(sorted(QUANTITIES), drawn.randint(1, 20)):
                value, unit = _sound(name)
                if drawn.random() < 0.15:
                    odd = drawn.choice(ODD)
                    value, unit = (value if odd[0] is None else odd[0]), odd[1] or unit
                elif drawn.random() < 0.4:
                    value = drawn.choice([0, 0.5, 2, 10, -1])
                quantities[name] = (value, unit)
            nodes.append(
                node(
                    node_id,
                    kind="module" if node_id == MODULE else "component",
                    domain=node_id.split(".")[0],
                    quantities=quantities,
                    constrains=drawn.sample([i for i in ids if i != node_id], drawn.randint(0, 3)),
                )
            )
        mode: RunningGateMode = drawn.choice(("on", "observe"))
        _judged(gate, _view(*nodes), SCOPES, mode, f"the graph {nodes}")


JUNCTION: dict[str, Written] = {
    "max_temperature": (125, "degC"),
    "ambient_temperature": (40, "degC"),
    "thermal_resistance": (50, "K/W"),
    "heat_dissipation": (1, "W"),
}


@pytest.mark.parametrize("mode", ["on", "observe"])
@pytest.mark.parametrize(
    ("name", "written", "said"),
    [
        ("max_temperature", (125, "C"), f"max_temperature({PART}) is 125 C"),
        ("max_temperature", (257, "F"), f"max_temperature({PART}) is 257 F"),
        ("ambient_temperature", (40, "V"), f"ambient_temperature({PART}) is 40 V"),
        ("heat_dissipation", (1, "degC"), "multiplies 'kelvin / watt' by 'degree_Celsius'"),
        ("thermal_resistance", (50, "degC"), "multiplies 'degree_Celsius' by 'watt'"),
    ],
)
def test_a_junction_in_a_wrong_temperature_unit_is_refused_by_the_unit_check(
    tmp_path: Path, gate: PhysicsGate, mode: RunningGateMode, name: str, written: Written, said: str
) -> None:
    graph(tmp_path / "g", node(PART, quantities={**JUNCTION, name: written}))
    result = _judged(gate, GraphView.read(tmp_path / "g", 0), ("subtask",), mode, name)
    assert (result.verdict, result.failing_check) == ("fail", "units")
    assert said in result.finding
    # The quantity at fault is among the three a repair is shown.
    assert name in [q.name for q in result.quantities]


def test_the_refusal_of_an_offset_beside_a_unit_with_a_power_is_worded(gate: PhysicsGate) -> None:
    # pint cannot print its own refusal here: a power is a fraction its formatter does not take.
    wrong: dict[str, Written] = {
        **JUNCTION,
        "thermal_resistance": (50, "m**2"),
        "heat_dissipation": (1, "degC"),
    }
    view = _view(node(PART, quantities=wrong))
    result = _judged(gate, view, ("subtask",), "on", "a product of m**2 and degC")
    assert (result.verdict, result.failing_check) == ("fail", "units")
    assert "offset unit (meter ** 2, degree_Celsius)" in result.finding


def test_the_wrong_temperature_unit_is_refused_at_the_integration_call_too(
    tmp_path: Path, gate: PhysicsGate
) -> None:
    root = tmp_path / "g"
    graph(root, node(PART, quantities={**JUNCTION, "max_temperature": (125, "C")}))
    artefact = integrated(root, ChangeHistory(baseline=1, change_sets=()))
    result = gate.check_integration(artefact, mode="on")
    assert (result.verdict, result.failing_check) == ("fail", "units")


def test_the_junction_in_its_own_units_still_passes(tmp_path: Path, gate: PhysicsGate) -> None:
    graph(tmp_path / "g", node(PART, quantities=JUNCTION))
    result = gate.run(GraphView.read(tmp_path / "g", 0), SCOPES, "on")
    assert result.verdict == "pass"


def test_a_store_s_capacity_with_an_offset_unit_is_refused(gate: PhysicsGate) -> None:
    store = node(PART, quantities={"max_discharge_power": (5, "W"), "energy_capacity": (9, "degF")})
    result = _judged(gate, _view(store), ("subtask",), "on", "a capacity in degF")
    assert (result.verdict, result.failing_check) == ("fail", "units")
    assert "multiplies 'degree_Fahrenheit' by '1 / hour'" in result.finding


def test_loads_of_nothing_on_a_mount_with_no_support_are_recorded(gate: PhysicsGate) -> None:
    plate = node("mechanical.plate", domain="mechanical")
    load = node(
        "mechanical.cover",
        domain="mechanical",
        quantities={"mount_position": (0, "m"), "mass": (0, "kg")},
        constrains=["mechanical.plate"],
    )
    result = _judged(gate, _view(plate, load), ("module",), "on", "a mount with no support")
    (record,) = [c for c in result.checks if c.name == "equilibrium" and c.outcome != "pass"]
    assert record.outcome == "unchecked"
    assert record.details.model_dump()["quantities"] == ("mount_position of mechanical.cover",)


@pytest.mark.parametrize("written", [(3, "kg*Ym**99/m**99"), (10**400, "kg"), (5e-324, "kg")])
def test_a_value_too_large_or_small_to_compute_with_is_refused(
    gate: PhysicsGate, written: Written
) -> None:
    whole = node(MODULE, kind="module", quantities={"mass": (5, "kg")})
    part = node(PART, quantities={"mass": written}, constrains=[MODULE])
    result = _judged(gate, _view(whole, part), SCOPES, "on", str(written)[:40])
    assert (result.verdict, result.failing_check) == ("fail", "units")
    assert "to compute with" in result.finding


def _taken(value: float | int) -> bool:
    """Whether the checks compute with a mass of ``value`` kilograms."""
    try:
        bounded(measure(KINDS["mass"], value, "kg"))
    except UnitRefusedError as exc:
        assert "to compute with" in str(exc)
        return False
    return True


def test_the_size_bound_takes_its_two_ends_and_zero_and_nothing_past_them() -> None:
    assert LARGEST == 10**60
    assert [_taken(value) for value in (10**60, 1e-60, 0)] == [True] * 3
    assert [_taken(value) for value in (10**60 + 1, 9e-61)] == [False] * 2


def test_a_quantity_with_an_empty_name_is_refused(tmp_path: Path, gate: PhysicsGate) -> None:
    root = tmp_path / "g"
    part = node(PART, quantities={"": (1, "m")}, constrains=[MODULE])
    graph(root, node(MODULE, kind="module"), part)
    history = ChangeHistory(
        baseline=1, change_sets=(ChangeSet(subtask_id="s1", attempt=1, revisions=(2,)),)
    )
    # With its history, and with none: the propagation check names the quantity in both.
    for told in (history, None):
        view = GraphView.read(root, 0, told)
        result = _judged(gate, view, SCOPES, "on", "a quantity with an empty name")
        assert (result.verdict, result.failing_check) == ("fail", "units")
        assert "under an empty name" in result.finding
