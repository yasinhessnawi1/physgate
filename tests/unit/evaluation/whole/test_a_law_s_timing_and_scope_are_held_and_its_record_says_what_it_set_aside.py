"""The export holds a law's period, compute delay and scope, and its record says what it set aside.

The period equals the reciprocal of the interface's update rate (else a refusal by name); the
compute delay is flagged, by names of their own, when it leaves out a time-valued quantity of
the interface nodes it draws on or draws on a quantity the interface does not state; a term that
cannot affect the command is no ground for a scope refusal and is taken out, and a law refused
for scope has every other check run on it first. The record carries each mode the loop analysis
will set aside (its states, what feeds them, whether the command reads them) and the pin the
vectors achieve for each term and coefficient.
"""

from __future__ import annotations

import copy
import importlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from physgate.evaluation.whole import law as law_module
from physgate.evaluation.whole.export import record_path

# The helpers of the recorded design's export rows: its graph, its repository, its law file.
helpers: Any = importlib.import_module(
    "test_a_recorded_design_s_law_is_exported_when_it_reproduces_its_own_vectors"
)
INTERFACE: dict[str, Any] = helpers.INTERFACE
COEFFICIENTS: dict[str, Any] = helpers.COEFFICIENTS


def _with(document: dict[str, Any], **sources: Any) -> bytes:
    document = copy.deepcopy(document)
    document.update(sources)
    raw: bytes = helpers._bytes(document)
    return raw


def _interface_with(extra: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(INTERFACE)
    out["firmware.timing"].update(extra)
    return out


# ── the period ──────────────────────────────────────────────────────────────────────────────


def _stateless_graph() -> dict[str, Any]:
    return {
        "angle_gain": (1.6643, "1/rad"),
        "rate_gain": (0.191, "s/rad"),
        "distance_gain": (0.2853 * 0.04, "1/rad"),
        "speed_gain": (1.3421 * 0.04, "s/rad"),
        "update_rate": (100, "Hz"),
        "duty_cycle": (0.9425, "1"),
        "computation_delay_bound": (0.003, "s"),
        "update_lateness_bound": (0.001, "s"),
        "output_data_rate": (208, "Hz"),
    }


def _stateless_law(period: dict[str, Any]) -> dict[str, Any]:
    """The good gains as a law with no memory and no period in any term, its vectors its own.

    The period is in none of its terms, so no vector can notice what the period is: only what
    the run's interface states can hold it.
    """
    names = ("angle_gain", "rate_gain", "distance_gain", "speed_gain")
    document: dict[str, Any] = {
        "form": "sampled_law_file",
        "version": 1,
        "period": period,
        "command_limit": {"quantity": "duty_cycle"},
        "sensor_delay": {"reciprocal_of": "output_data_rate"},
        "compute_delay": {"sum_of": ["computation_delay_bound", "update_lateness_bound"]},
        "coefficients": {name: name for name in names},
        "memory": [],
        "lines": [
            {
                "name": "command",
                "unit": "1",
                "terms": [
                    {"sign": 1, "coefficients": [n], "of": signal}
                    for n, signal in zip(
                        names, ("tilt", "tilt_rate", "wheel_angle", "wheel_speed"), strict=True
                    )
                ],
            }
        ],
        "command": "command",
    }
    body = law_module.Body.model_validate_json(
        json.dumps({k: document[k] for k in ("memory", "lines", "command")})
    )
    graph = _stateless_graph()
    values = {name: graph[name][0] for name in names}
    rows = []
    for n in range(24):
        signals = {
            "tilt": 0.2 * ((n * 5) % 7 - 3) + 0.03,
            "tilt_rate": 0.3 * ((n * 7) % 5 - 2) + 0.05,
            "wheel_angle": 0.4 * ((n * 3) % 7 - 3) + 0.1,
            "wheel_speed": 0.5 * ((n * 5) % 6 - 2) + 0.07,
        }
        duty, _ = law_module.evaluate(body, values, period=0.01, state={}, signals=signals)
        held = min(max(duty, -0.9425), 0.9425)
        counts = int(held * 400 + (0.5 if held >= 0 else -0.5))
        rows.append({**signals, "duty": duty, "counts": counts})
    document["vectors"] = [{"name": "mixed", "rows": rows}]
    return document


def _stateless_export(
    tmp_path: Path, period: dict[str, Any], own: float | None = None, **kwargs: Any
) -> Any:
    graph = _stateless_graph()
    if own is not None:
        graph["my_period"] = (own, "s")
    return helpers._export(
        tmp_path, helpers._bytes(_stateless_law(period)), coefficients=graph, **kwargs
    )


def test_a_stateless_law_exports_at_the_period_the_interface_states(tmp_path: Path) -> None:
    record, out, _, _ = _stateless_export(
        tmp_path, {"reciprocal_of": "update_rate"}, interface=INTERFACE
    )
    assert record.status == "exported", (record.law_reason, record.law_detail)
    assert json.loads(out.read_bytes())["controller"]["period"] == {"value": 0.01, "unit": "s"}


def test_a_period_and_a_compute_delay_from_a_rate_are_the_nearest_float_and_never_rounded_up(
    tmp_path: Path,
) -> None:
    """Only the sensor delay has a floor; written out, 1 / 49 as a float is just below 1 / 49."""
    assert Fraction(repr(1 / 49)) * 49 < 1
    law = _stateless_law({"reciprocal_of": "tick_rate"})
    law["compute_delay"] = {"reciprocal_of": "tick_rate"}
    law["sensor_delay"] = {"reciprocal_of": "output_data_rate"}
    graph = {**_stateless_graph(), "tick_rate": (49, "Hz"), "output_data_rate": (49, "Hz")}
    record, out, _, _ = helpers._export(tmp_path, helpers._bytes(law), coefficients=graph)
    assert record.status == "exported", (record.law_reason, record.law_detail)
    controller = json.loads(out.read_bytes())["controller"]
    assert controller["period"]["value"] == 1 / 49
    assert controller["compute_delay"]["value"] == 1 / 49
    assert Fraction(repr(controller["sensor_delay"]["value"])) * 49 >= 1


@pytest.mark.parametrize(
    ("own", "label"),
    [
        (0.002, "500 Hz, the control node's own quantity"),
        (1 / 208, "208 Hz, the gyro's own"),
        (0.02, "a longer period"),
        (0.0099, "slightly shorter"),
        (0.01 * (1 + 1e-6), "slightly longer"),
    ],
)
def test_a_period_that_is_not_the_reciprocal_of_the_interface_s_update_rate_is_refused(
    tmp_path: Path, own: float, label: str
) -> None:
    # no vector can tell: the period is in none of the law's terms
    record, out, _, _ = _stateless_export(
        tmp_path, {"quantity": "my_period"}, own, interface=INTERFACE
    )
    assert record.status == "law_unverified", (label, record.status)
    assert record.law_reason == "period_is_not_the_interface_s", record.law_detail
    assert "period" in record.law_detail
    assert "update_rate" in record.law_detail
    helpers._nothing_written(out)


def test_the_same_period_by_another_quantity_is_exported_and_held_against_the_interface(
    tmp_path: Path,
) -> None:
    record, _, _, _ = _stateless_export(
        tmp_path, {"quantity": "my_period"}, 0.01, interface=INTERFACE
    )
    assert record.status == "exported", (record.law_reason, record.law_detail)
    assert record.law_timing["period"]["held_against"]["value"] == 0.01
    assert record.law_timing["period"]["no_interface_statement"] is False


def test_the_period_the_interface_states_is_exported_and_held_against_it(tmp_path: Path) -> None:
    record, out, _, _ = helpers._export(tmp_path, interface=INTERFACE)
    assert record.status == "exported"
    held = record.law_timing["period"]
    assert held["held_against"] == {"name": "update_rate", "node": "firmware.timing", "value": 0.01}
    assert held["no_interface_statement"] is False
    assert json.loads(out.read_bytes())["controller"]["period"] == {"value": 0.01, "unit": "s"}


def test_a_period_is_flagged_where_the_interface_states_no_update_rate(tmp_path: Path) -> None:
    document = helpers._file()
    document["coefficients"]["my_period"] = "my_period"
    record, out, _, _ = helpers._export(
        tmp_path,
        _with(document, period={"quantity": "my_period"}),
        coefficients={**COEFFICIENTS, "my_period": (0.01, "s")},
    )
    assert record.status == "exported", (record.law_reason, record.law_detail)
    assert record.law_timing["period"]["no_interface_statement"] is True
    assert "period" in json.loads(out.read_bytes())["controller"]["no_interface_statement"]


# ── a refusal names the node that stated the number ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("node", "stated", "said"),
    [
        (
            {"lamp.status": {"duty_cycle": (0.1, "1")}},
            {"my_limit": (0.75, "1")},
            "is 0.75, above the interface's duty_cycle, 0.1 in the node 'lamp.status' "
            "(the smallest of 2 interface nodes that state one)",
        ),
        (
            {},
            {"my_delay": (0.001, "s")},
            "is 0.001 s, below the interface's 1/output_data_rate, 0.00480769 s from 208 Hz in "
            "the node 'firmware.timing'; a law",
        ),
        (
            {"gyro.second": {"output_data_rate": (208, "Hz")}},
            {"my_delay": (0.001, "s")},
            "the node 'firmware.timing' (the slowest of 2 interface nodes that state one); a law",
        ),
        (
            {},
            {"my_period": (0.02, "s")},
            "is 0.02 s, not the interface's 1/update_rate (0.01 s from 100 Hz in the node "
            "'firmware.timing'); a law",
        ),
        (
            {},
            {"my_limit": (0.96, "1")},
            "is 0.96, above the interface's duty_cycle, 0.9425 in the node 'drive.train'; a law",
        ),
    ],
)
def test_a_timing_refusal_names_the_interface_node_it_is_held_to_and_its_value(
    tmp_path: Path, node: dict[str, Any], stated: dict[str, Any], said: str
) -> None:
    """The number held against may be of another part than the reader has in mind.

    A second interface node can state a duty of its own (a lamp's). The law is refused as before,
    and the refusal says which node to look at.
    """
    own_period = {"my_period": (0.01, "s")}
    graph = {**_stateless_graph(), **own_period, **stated}
    # Control states nothing under the interface's names here, so each is the interface's alone.
    for name in ("duty_cycle", "output_data_rate", "update_rate"):
        del graph[name]
    document = _stateless_law({"quantity": "my_period"})
    document["command_limit"] = {"quantity": "my_limit" if "my_limit" in stated else "limit"}
    document["sensor_delay"] = {"quantity": "my_delay" if "my_delay" in stated else "delay"}
    graph.setdefault("limit", (0.05, "1"))
    graph.setdefault("delay", (0.06, "s"))
    record, out, _, _ = helpers._export(
        tmp_path,
        helpers._bytes(document),
        coefficients=graph,
        interface={**INTERFACE, **node},
    )
    assert record.status == "law_unverified", (record.status, record.law_reason)
    assert said in record.law_detail, record.law_detail
    helpers._nothing_written(out)


# ── the compute delay, by its own flags ─────────────────────────────────────────────────────


def _exported(tmp_path: Path, document: dict[str, Any], **kwargs: Any) -> Any:
    record, out, _, _ = helpers._export(tmp_path, helpers._bytes(document), **kwargs)
    assert record.status == "exported", (record.law_reason, record.law_detail)
    return (
        record,
        json.loads(out.read_bytes())["controller"],
        json.loads(record_path(out).read_text()),
    )


def test_the_recorded_design_names_both_interface_time_bounds_and_is_not_flagged(
    tmp_path: Path,
) -> None:
    record, controller, written = _exported(tmp_path, helpers._file(), interface=INTERFACE)
    timing = record.law_timing["compute_delay"]
    assert timing["flags"] == []
    assert timing["omitted_interface_times"] == []
    assert timing["not_the_interface_s"] == []
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay_omitted"] == []
    assert written["law_timing"]["compute_delay"]["flags"] == []


@pytest.mark.parametrize(
    "source",
    [{"quantity": "update_lateness_bound"}, {"sum_of": ["update_lateness_bound"]}],
    ids=["quantity", "sum_of_one"],
)
def test_a_compute_delay_naming_only_a_1_ms_bound_is_flagged_and_names_what_it_leaves_out(
    tmp_path: Path, source: dict[str, Any]
) -> None:
    document = helpers._file()
    document["compute_delay"] = source
    record, controller, written = _exported(tmp_path, document, interface=INTERFACE)
    assert controller["compute_delay"] == {"value": 0.001, "unit": "s"}
    for flags, omitted in (
        (
            record.law_timing["compute_delay"]["flags"],
            record.law_timing["compute_delay"]["omitted_interface_times"],
        ),
        (controller["compute_delay_flags"], controller["compute_delay_omitted"]),
        (
            written["law_timing"]["compute_delay"]["flags"],
            written["law_timing"]["compute_delay"]["omitted_interface_times"],
        ),
    ):
        assert flags == ["compute_delay_omits_interface_times"]
        assert omitted == ["computation_delay_bound"]
    # a flag of its own, not the no-statement flag: the quantity is the interface's
    assert controller["no_interface_statement"] == []


def test_a_compute_delay_naming_a_2_microsecond_interface_quantity_is_flagged(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    document["compute_delay"] = {"quantity": "dead_time"}
    interface = _interface_with({"dead_time": (2e-6, "s")})
    record, controller, _ = _exported(tmp_path, document, interface=interface)
    assert controller["compute_delay"] == {"value": 2e-6, "unit": "s"}
    assert controller["compute_delay_flags"] == ["compute_delay_omits_interface_times"]
    assert controller["compute_delay_omitted"] == [
        "computation_delay_bound",
        "update_lateness_bound",
    ]
    assert record.law_timing["compute_delay"]["not_the_interface_s"] == []


def test_naming_every_time_quantity_of_the_node_is_not_flagged_even_with_a_tiny_one(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    document["compute_delay"] = {
        "sum_of": ["computation_delay_bound", "update_lateness_bound", "dead_time"]
    }
    interface = _interface_with({"dead_time": (2e-6, "s")})
    _, controller, _ = _exported(tmp_path, document, interface=interface)
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay"]["value"] == pytest.approx(0.004002)


def test_a_compute_delay_drawn_on_a_quantity_the_interface_does_not_state_is_flagged_apart(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    document["compute_delay"] = {"quantity": "short_delay"}
    record, controller, _ = _exported(
        tmp_path,
        document,
        coefficients={**COEFFICIENTS, "short_delay": (0.0005, "s")},
        interface=INTERFACE,
    )
    # it draws on no interface node, so no node's bounds are left out: the one flag
    assert controller["compute_delay_flags"] == ["compute_delay_names_a_non_interface_quantity"]
    assert controller["compute_delay_omitted"] == []
    assert record.law_timing["compute_delay"]["not_the_interface_s"] == ["short_delay"]
    # the existing flag is still there, under its own name
    assert "compute_delay" in controller["no_interface_statement"]


def test_a_quantity_only_control_wrote_in_an_interface_node_is_not_the_interface_s(
    tmp_path: Path,
) -> None:
    # control's own copy of an interface quantity in the interface node is not its statement
    helpers._OWNERS["firmware.timing"] = "control"
    try:
        record, controller, _ = _exported(tmp_path, helpers._file(), interface=INTERFACE)
    finally:
        helpers._OWNERS["firmware.timing"] = "firmware"
    assert controller["compute_delay_flags"] == ["compute_delay_names_a_non_interface_quantity"]
    assert record.law_timing["compute_delay"]["not_the_interface_s"]


def test_a_time_quantity_control_wrote_in_an_interface_node_need_not_be_in_the_sum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = helpers._node

    def node(*args: Any, **kwargs: Any) -> dict[str, Any]:
        made: dict[str, Any] = original(*args, **kwargs)
        if "control_bound" in made["quantities"]:
            made["quantities"]["control_bound"]["written_by"] = "control"
        return made

    monkeypatch.setattr(helpers, "_node", node)
    interface = _interface_with({"control_bound": (0.5, "s")})
    _, controller, _ = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay_omitted"] == []


def test_a_time_quantity_in_another_unit_of_time_is_left_out_all_the_same(tmp_path: Path) -> None:
    # the interface states a 5 ms bound in ms: the sum (in s) cannot name it, so it is flagged
    interface = _interface_with({"jitter": (5, "ms")})
    _, controller, _ = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay_flags"] == ["compute_delay_omits_interface_times"]
    assert controller["compute_delay_omitted"] == ["jitter"]


def test_a_copy_control_writes_of_an_interface_quantity_is_never_the_statement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Control's copy of ``duty_cycle`` (0.5) in an interface node is ignored.

    The statement the limit is held against is the interface owner's (0.9425), and the law's own
    0.9425 is accepted.
    """
    document = helpers._file()
    document["coefficients"]["my_limit"] = "my_limit"
    document["command_limit"] = {"quantity": "my_limit"}
    monkeypatch.setitem(helpers._OWNERS, "control.copy", "control")
    interface = {**INTERFACE, "control.copy": {"duty_cycle": (0.5, "1")}}
    record, _, _ = _exported(
        tmp_path,
        document,
        coefficients={**COEFFICIENTS, "my_limit": (0.9425, "1")},
        interface=interface,
    )
    assert record.law_timing["command_limit"]["held_against"] == {
        "name": "duty_cycle",
        "node": "drive.train",
        "value": 0.9425,
    }
    assert record.law_timing["command_limit"]["no_interface_statement"] is False


# ── the omission flag looks at the interface nodes the compute delay draws on, and no others ──


def _others(record: Any) -> list[str]:
    return list(record.law_timing["compute_delay"]["other_interface_times"])


def test_a_20_ms_bound_in_another_interface_node_is_listed_for_information_and_not_flagged(
    tmp_path: Path,
) -> None:
    """A motor that takes 20 ms to answer, in a node the compute delay never draws on."""
    interface = {**INTERFACE, "drive.train": {"duty_cycle": (0.9425, "1"), "response": (0.02, "s")}}
    record, controller, written = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay"] == {"value": 0.004, "unit": "s"}
    for flags, omitted in (
        (
            record.law_timing["compute_delay"]["flags"],
            record.law_timing["compute_delay"]["omitted_interface_times"],
        ),
        (controller["compute_delay_flags"], controller["compute_delay_omitted"]),
        (
            written["law_timing"]["compute_delay"]["flags"],
            written["law_timing"]["compute_delay"]["omitted_interface_times"],
        ),
    ):
        assert flags == []
        assert omitted == []
    assert _others(record) == ["response"]
    assert written["law_timing"]["compute_delay"]["other_interface_times"] == ["response"]
    assert controller["no_interface_statement"] == []


def test_an_honest_answer_on_an_interface_that_also_holds_a_stop_latency_elsewhere_has_no_flag(
    tmp_path: Path,
) -> None:
    interface = {
        **INTERFACE,
        "drive.train": {"duty_cycle": (0.9425, "1"), "motor_off_latency_max": (0.06, "s")},
    }
    record, controller, _ = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay_omitted"] == []
    assert record.law_timing["compute_delay"]["flags"] == []
    assert _others(record) == ["motor_off_latency_max"]


def test_every_time_quantity_of_the_other_interface_nodes_is_listed_and_never_flagged(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    document["compute_delay"] = {"quantity": "update_lateness_bound"}
    interface = {
        **INTERFACE,
        "drive.train": {"duty_cycle": (0.9425, "1"), "response": (0.02, "s")},
        "sensor.imu": {"settling": (4, "ms"), "ready": (1.0, "us")},
    }
    record, controller, _ = _exported(tmp_path, document, interface=interface)
    # the flag is only for the node it draws on (firmware.timing): its other bound is left out
    assert controller["compute_delay_omitted"] == ["computation_delay_bound"]
    assert _others(record) == ["ready", "response", "settling"]


@pytest.mark.parametrize("unit", ["s", "ms", "us", "\u00b5s", "\u03bcs", "ns"])
def test_a_time_quantity_in_each_unit_of_time_an_undrawn_interface_node_states_is_listed_only(
    tmp_path: Path, unit: str
) -> None:
    interface = {**INTERFACE, "drive.train": {"duty_cycle": (0.9425, "1"), "response": (5, unit)}}
    record, controller, _ = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay_omitted"] == []
    assert _others(record) == ["response"]


def test_a_quantity_that_is_no_time_in_an_undrawn_interface_node_is_not_listed(
    tmp_path: Path,
) -> None:
    interface = {
        **INTERFACE,
        "drive.train": {"duty_cycle": (0.9425, "1"), "gear_ratio": (110.0, "1"), "mass": (2, "kg")},
    }
    record, controller, _ = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay_flags"] == []
    assert _others(record) == []


def test_a_time_quantity_control_wrote_in_an_undrawn_interface_node_is_not_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = helpers._node

    def node(*args: Any, **kwargs: Any) -> dict[str, Any]:
        made: dict[str, Any] = original(*args, **kwargs)
        if "control_response" in made["quantities"]:
            made["quantities"]["control_response"]["written_by"] = "control"
        return made

    monkeypatch.setattr(helpers, "_node", node)
    interface = {
        **INTERFACE,
        "drive.train": {"duty_cycle": (0.9425, "1"), "control_response": (0.02, "s")},
    }
    record, controller, _ = _exported(tmp_path, helpers._file(), interface=interface)
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay_omitted"] == []
    assert _others(record) == []


def test_a_time_quantity_of_a_node_that_is_no_interface_is_not_listed(tmp_path: Path) -> None:
    """A firmware module's own 2 s boot time, written by firmware: no interface states it."""
    settings = {**helpers.SETTINGS, "boot_time": (2, "s")}
    record, controller, _ = _exported(
        tmp_path, helpers._file(), interface=INTERFACE, settings=settings
    )
    assert controller["compute_delay_flags"] == []
    assert controller["compute_delay_omitted"] == []
    assert _others(record) == []


# ── a held state a signal feeds and the command reads is flagged on the export's record ───────

HELD_FLAG = "held_state_fed_by_reference_or_bias_and_read"


def test_the_record_flags_a_held_state_fed_by_a_signal_and_read_by_the_command(
    tmp_path: Path,
) -> None:
    record, out, _, _ = helpers._export(
        tmp_path,
        helpers._bytes(_leak_free_incremental()),
        coefficients=_incremental_graph(),
        interface=INTERFACE,
    )
    assert record.status == "exported", (record.law_reason, record.law_detail)
    assert record.law_held_state_flags == (HELD_FLAG,)
    assert json.loads(record_path(out).read_text())["law_held_state_flags"] == [HELD_FLAG]


def test_the_record_beside_an_answer_of_a_named_structure_has_no_law_field(
    tmp_path: Path,
) -> None:
    exports: Any = importlib.import_module(
        "test_a_harness_run_s_graph_is_exported_as_its_whole_run_answer"
    )
    run = exports._run(tmp_path, *exports._split(exports.FEEDBACK, exports.PARAMETERS))
    record, out = exports._export(run, tmp_path)
    assert record.status == "exported"
    written = json.loads(record_path(out).read_text())
    law_fields = {
        "law_reason",
        "law_detail",
        "law_sha256",
        "law_commit",
        "law_path",
        "vector_rows",
        "law_signals",
        "law_timing",
        "supplied",
        "law_held_modes",
        "law_held_state_flags",
        "law_pins",
    }
    assert law_fields.isdisjoint(written)


def test_the_record_of_a_law_with_no_held_state_carries_no_flag_for_it(tmp_path: Path) -> None:
    record, out, _, _ = helpers._export(tmp_path)
    assert record.law_held_state_flags == ()
    assert json.loads(record_path(out).read_text())["law_held_state_flags"] == []


# ── a term the scorer cannot take, of any weight, in any line, refuses the law by name ───────


def _command(document: dict[str, Any]) -> dict[str, Any]:
    line: dict[str, Any] = next(x for x in document["lines"] if x["name"] == "command")
    return line


def _with_an_unread_line(of: str) -> dict[str, Any]:
    document: dict[str, Any] = helpers._file()
    document["lines"].insert(
        0,
        {
            "name": "scratch",
            "unit": "rad",
            "terms": [{"sign": 1, "coefficients": [], "of": of}],
        },
    )
    return document


@pytest.mark.parametrize("of", ["accelerometer_tilt", "tilt_rate*wheel_angle", "abs(tilt)"])
def test_an_out_of_scope_line_nothing_reads_is_refused_by_name_all_the_same(
    tmp_path: Path, of: str
) -> None:
    record = helpers._refused(
        tmp_path,
        "out_of_scope" if of == "accelerometer_tilt" else "nonlinear",
        law=helpers._bytes(_with_an_unread_line(of)),
    )
    assert "scratch" in record.law_detail


def test_an_out_of_scope_term_of_zero_weight_is_refused_by_name_all_the_same(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    _command(document)["terms"].append(
        {"sign": 1, "coefficients": ["k_zero"], "of": "accelerometer_tilt"}
    )
    document["coefficients"]["k_zero"] = "k_zero"
    helpers._refused(
        tmp_path,
        "out_of_scope",
        law=helpers._bytes(document),
        coefficients={**COEFFICIENTS, "k_zero": (0.0, "1/rad")},
    )


def test_a_zero_weight_term_on_a_signal_the_scorer_takes_is_exported_as_a_zero(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    _command(document)["terms"].append({"sign": 1, "coefficients": ["k_zero"], "of": "wheel_angle"})
    document["coefficients"]["k_zero"] = "k_zero"
    record, controller, _ = _exported(
        tmp_path, document, coefficients={**COEFFICIENTS, "k_zero": (0.0, "1/rad")}
    )
    assert len(_command(controller)["terms"]) == len(_command(helpers._file())["terms"]) + 1
    assert record.status == "exported"


def test_an_out_of_scope_term_the_command_uses_is_refused_by_name(tmp_path: Path) -> None:
    document = helpers._file()
    _command(document)["terms"][0]["of"] = "accelerometer_tilt"
    record = helpers._refused(tmp_path, "out_of_scope", law=helpers._bytes(document))
    assert "accelerometer_tilt" in record.law_detail


def test_a_law_refused_for_scope_has_every_other_check_run_first(tmp_path: Path) -> None:
    live = helpers._file()
    _command(live)["terms"][0]["of"] = "accelerometer_tilt"
    # a unit that does not balance elsewhere is the refusal, not the scope
    units = copy.deepcopy(live)
    next(x for x in units["lines"] if x["name"] == "theta_now")["terms"][1]["coefficients"] = []
    helpers._refused(tmp_path, "units_do_not_balance", law=helpers._bytes(units))
    # a coefficient the graph does not hold
    held = {k: v for k, v in COEFFICIENTS.items() if k != "k_u"}
    for name in ("held", "zero", "floor", "period"):
        (tmp_path / name).mkdir()
    helpers._refused(
        tmp_path / "held", "coefficient_not_held", law=helpers._bytes(live), coefficients=held
    )
    # a coefficient that divides by zero
    dividing = copy.deepcopy(live)
    _command(dividing)["terms"][1]["per"] = ["k_u"]
    helpers._refused(
        tmp_path / "zero",
        "zero_divisor",
        law=helpers._bytes(dividing),
        coefficients={**COEFFICIENTS, "k_u": (0.0, "1")},
    )
    # a sensor delay kinder than the interface's
    kinder = copy.deepcopy(live)
    kinder["coefficients"]["fast_delay"] = "fast_delay"
    kinder["sensor_delay"] = {"quantity": "fast_delay"}
    helpers._refused(
        tmp_path / "floor",
        "delay_or_limit_not_stated_by_the_interface",
        law=helpers._bytes(kinder),
        coefficients={**COEFFICIENTS, "fast_delay": (0.001, "s")},
        interface=INTERFACE,
    )
    # a period that is not the interface's
    quick = copy.deepcopy(live)
    quick["coefficients"]["my_period"] = "my_period"
    quick["period"] = {"quantity": "my_period"}
    helpers._refused(
        tmp_path / "period",
        "period_is_not_the_interface_s",
        law=helpers._bytes(quick),
        coefficients={**COEFFICIENTS, "my_period": (0.002, "s")},
        interface=INTERFACE,
    )


# ── a zero where a reciprocal is taken ──────────────────────────────────────────────────────


def test_a_coefficient_of_zero_where_a_reciprocal_is_taken_is_refused_by_name(
    tmp_path: Path,
) -> None:
    document = helpers._file()
    _command(document)["terms"][1]["per"] = ["k_u"]
    record = helpers._refused(
        tmp_path,
        "zero_divisor",
        law=helpers._bytes(document),
        coefficients={**COEFFICIENTS, "k_u": (0.0, "1")},
    )
    assert "k_u" in record.law_detail


# ── the record carries the pin the vectors achieve, and the modes set aside ──────────────────


def test_the_record_carries_the_pin_each_term_and_coefficient_achieves(tmp_path: Path) -> None:
    record, out, _, _ = helpers._export(tmp_path)
    assert record.status == "exported"
    pins = record.law_pins
    assert {
        f"coefficient {n}" for n in ("k_phi", "k_theta", "k_w", "k_rate", "k_u", "leak")
    } <= set(pins)
    assert sum(1 for key in pins if key.startswith("term ")) == 14
    for key, pin in pins.items():
        assert pin["smallest"] is not None, key
        assert 0.0 < pin["smallest"] <= law_module.PIN_RELATIVE, key
        assert pin["up"] is not None and pin["down"] is not None
    # the loosest pin is the position gain's, about one per cent: the one the margins need told
    assert 0.005 < pins["coefficient k_phi"]["smallest"] < 0.0105
    assert pins["coefficient k_theta"]["smallest"] < 1e-4
    assert json.loads(record_path(out).read_text())["law_pins"] == pins


def test_a_pin_is_the_smallest_change_the_rows_notice_found_by_halving(tmp_path: Path) -> None:
    record, _, _, _ = helpers._export(tmp_path)
    pin = record.law_pins["coefficient k_phi"]["up"]
    values = {
        n: float(COEFFICIENTS[n][0]) for n in ("k_phi", "k_theta", "k_w", "k_rate", "k_u", "leak")
    }
    law = law_module.parse_file(helpers._LAW.read_bytes())
    vectors = law.vectors
    more = {**values, "k_phi": values["k_phi"] * (1 + pin)}
    less = {**values, "k_phi": values["k_phi"] * (1 + pin * 0.99)}
    held = {"period": 0.01, "limit": 0.9425, "full_scale": 400.0}
    assert law_module.reproduce(law, more, vectors, **held)[1] is not None  # type: ignore[arg-type]
    assert law_module.reproduce(law, less, vectors, **held)[1] is None  # type: ignore[arg-type]


def test_the_record_of_a_law_that_holds_a_mode_lists_it(tmp_path: Path) -> None:
    document = _leak_free_incremental()
    record, out, _, _ = helpers._export(
        tmp_path,
        helpers._bytes(document),
        coefficients=_incremental_graph(),
        interface=INTERFACE,
    )
    assert record.status == "exported", (record.law_reason, record.law_detail)
    assert len(record.law_held_modes) == 1
    (mode,) = record.law_held_modes
    assert mode["memory_states"] == ["angle"]
    assert mode["involves_wheel_angle"] is True
    assert mode["fed_by_signals"] == ["tilt_rate"]
    assert mode["fed_by_the_reference"] is False
    assert mode["read_by_the_command"] is True
    assert "grow" in mode["note"]
    assert json.loads(record_path(out).read_text())["law_held_modes"] == [mode]


def test_a_law_that_holds_no_mode_lists_none(tmp_path: Path) -> None:
    record, _, _, _ = helpers._export(tmp_path)
    assert record.law_held_modes == ()


def _incremental_graph() -> dict[str, Any]:
    return {
        "angle_gain": (0.13984913700800736, "1/rad"),
        "rate_gain": (0.13984913700800736 * 0.14, "s/rad"),
        "distance_gain": (0.17308404749760797 * 0.04, "1/rad"),
        "speed_gain": (0.07824347352631594 * 0.04, "s/rad"),
        "decay": (1.0, "1"),
        "update_rate": (100, "Hz"),
        "duty_cycle": (0.9425, "1"),
        "computation_delay_bound": (0.003, "s"),
        "update_lateness_bound": (0.001, "s"),
        "output_data_rate": (208, "Hz"),
    }


def _leak_free_incremental() -> dict[str, Any]:
    """The velocity form with no leak, as a law file, its vectors made by the law itself."""
    document: dict[str, Any] = {
        "form": "sampled_law_file",
        "version": 1,
        "period": {"reciprocal_of": "update_rate"},
        "command_limit": {"quantity": "duty_cycle"},
        "sensor_delay": {"reciprocal_of": "output_data_rate"},
        "compute_delay": {"sum_of": ["computation_delay_bound", "update_lateness_bound"]},
        "coefficients": {
            name: name
            for name in ("angle_gain", "rate_gain", "distance_gain", "speed_gain", "decay")
        },
        "memory": [
            {"name": "angle", "unit": "rad", "next": "angle_now"},
            {"name": "applied", "unit": "1", "next": "command", "applied": True},
        ],
        "lines": [
            {
                "name": "angle_now",
                "unit": "rad",
                "terms": [
                    {"sign": 1, "coefficients": ["decay"], "of": "previous.angle"},
                    {"sign": 1, "coefficients": ["decay", "period"], "of": "tilt_rate"},
                ],
            },
            {
                "name": "command",
                "unit": "1",
                "terms": [
                    {"sign": 1, "of": "previous.applied"},
                    {"sign": 1, "coefficients": ["angle_gain"], "of": "line.angle_now"},
                    {"sign": 1, "coefficients": ["rate_gain"], "of": "tilt_rate"},
                    {"sign": 1, "coefficients": ["distance_gain"], "of": "wheel_angle"},
                    {"sign": 1, "coefficients": ["speed_gain"], "of": "wheel_speed"},
                ],
            },
        ],
        "command": "command",
    }
    body = law_module.Body.model_validate_json(
        json.dumps({k: document[k] for k in ("memory", "lines", "command")})
    )
    graph = _incremental_graph()
    values = {name: graph[name][0] for name in document["coefficients"]}
    state = {"angle": 0.0, "applied": 0.0}
    rows = []
    for n in range(24):
        signals = {
            "tilt_rate": 0.3 * ((n * 7) % 5 - 2) + 0.05,
            "wheel_angle": 0.4 * ((n * 3) % 7 - 3) + 0.1,
            "wheel_speed": 0.5 * ((n * 5) % 6 - 2) + 0.07,
        }
        duty, following = law_module.evaluate(
            body, values, period=0.01, state=state, signals=signals
        )
        held = min(max(duty, -0.9425), 0.9425)
        counts = int(held * 400 + (0.5 if held >= 0 else -0.5))
        rows.append({**signals, "duty": duty, "counts": counts})
        state = {"angle": following["angle"], "applied": counts / 400.0}
    document["vectors"] = [{"name": "mixed", "rows": rows}]
    return document


def test_a_quantity_stated_in_a_node_the_delay_draws_on_and_in_another_is_listed_once_as_omitted(
    tmp_path: Path,
) -> None:
    """``computation_delay_bound`` is in the drawn node (and left out) and in an undrawn one too."""
    document = helpers._file()
    document["compute_delay"] = {"quantity": "update_lateness_bound"}
    interface = {
        **INTERFACE,
        "drive.train": {"duty_cycle": (0.9425, "1"), "computation_delay_bound": (0.003, "s")},
    }
    record, controller, _ = _exported(tmp_path, document, interface=interface)
    assert controller["compute_delay_omitted"] == ["computation_delay_bound"]
    assert record.law_timing["compute_delay"]["omitted_interface_times"] == [
        "computation_delay_bound"
    ]
    assert _others(record) == [], "left out of the delay, so not also listed as information"
