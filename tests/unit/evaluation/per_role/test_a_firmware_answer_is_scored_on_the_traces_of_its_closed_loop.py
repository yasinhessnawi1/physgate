"""A firmware answer, run in closed loop with a plant, is scored on its traces alone.

The device here is a stand-in for firmware in QEMU: a tank controller written in Python,
reached on a virtual clock so the runs are exact. The plant, the scenarios, the probes and
the score are the real ones; only the serial line and the clock are stood in for.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from physgate.evaluation.per_role.exceptions import TaskFormatError
from physgate.evaluation.per_role.firmware.loop import run_scenario
from physgate.evaluation.per_role.firmware.plant import Plant
from physgate.evaluation.per_role.firmware.score import (
    probe_value,
    require_known_probes,
    score,
    verdict,
)
from physgate.evaluation.tiers.task import Task, parse_task


class VirtualClock:
    def __init__(self) -> None:
        self.t = 0.0

    def now_ms(self) -> float:
        return self.t

    def wait_until(self, t_ms: float) -> None:
        self.t = max(self.t, t_ms)


class TankFirmware:
    """Pump on below 30, off above 80, holds between; off on a malformed line or 1 s of silence.

    The silence is counted from the last frame, which came one frame period before the
    fault's start, so the reaction to the fault is a little under the timeout.
    """

    def __init__(self, clock: VirtualClock, *, latency_ms: float = 5.0, timeout: bool = True):
        self.clock, self.latency, self.timeout = clock, latency_ms, timeout
        self.out: list[tuple[float, str]] = []
        self.pump: str | None = None
        self.last_frame = 0.0

    def _set(self, state: str, at: float) -> None:
        if state != self.pump:
            self.pump = state
            self.out.append((at + self.latency, f"ACT PUMP {state}"))

    def send(self, line: str, now_ms: float) -> None:
        parts = line.split()
        if len(parts) == 3 and parts[:2] == ["SENSE", "LEVEL"] and parts[2].isdigit():
            self.last_frame = now_ms
            level = int(parts[2])
            if level < 30:
                self._set("ON", now_ms)
            elif level > 80:
                self._set("OFF", now_ms)
        else:
            self._set("OFF", now_ms)

    def finish(self) -> None:
        pass

    def receive(self, now_ms: float) -> list[tuple[float, str]]:
        if self.timeout and self.pump == "ON" and now_ms - self.last_frame > 1000:
            self._set("OFF", now_ms)
        ready = [(t, s) for t, s in self.out if t <= now_ms]
        self.out = [(t, s) for t, s in self.out if t > now_ms]
        return ready


def _ms(v: float) -> dict[str, Any]:
    return {"value": v, "unit": "ms"}


def _pct(name: str, v: float, unit: str = "percent") -> dict[str, Any]:
    return {"name": name, "value": v, "unit": unit}


PLANT = [
    _pct("level_rate_pump_on", 60.0, "percent/s"),
    _pct("level_leak", 0.0, "1/s"),
    _pct("level_rest", 0.0),
    _pct("level_min", 0.0),
    _pct("level_max", 100.0),
]


def _task() -> Task:
    scenario = {
        "plant": "integrator",
        "params": PLANT,
        "initial": [_pct("level", 10.0)],
        "tick": _ms(50),
        "frame_period": _ms(100),
    }
    task = {
        "id": "firmware.tank",
        "role": "firmware",
        "tier": "visible",
        "source": {"kind": "own"},
        "brief": "Keep the tank between 30 and 80 and fail safe.",
        "answer": {"path": "firmware", "form": "espidf_project"},
        "specs": [
            {
                "name": "fails_safe_in_time",
                "metric": "silence_reaction",
                "op": "in",
                "bound": [_ms(900), _ms(1200)],
                "composes": ["timeout_policy"],
            },
            {
                "name": "never_overfills",
                "metric": "peak_level",
                "op": "<=",
                "bound": {"value": 95, "unit": "percent"},
                "composes": ["fill_control"],
            },
        ],
        "scorer": {"id": "firmware", "version": "1.0.0"},
        "firmware": {
            "protocol": {"sensors": ["LEVEL"], "actuators": {"PUMP": ["ON", "OFF"]}},
            "scenarios": [
                {**scenario, "name": "fill", "duration": _ms(3000)},
                {
                    **scenario,
                    "name": "silence",
                    "initial": [_pct("level", 10.0)],
                    "duration": _ms(2500),
                    "faults": [
                        {
                            "name": "frames_stop",
                            "kind": "silence",
                            "at": _ms(200),
                            "length": _ms(5000),
                        }
                    ],
                },
            ],
            "probes": [
                {
                    "name": "silence_reaction",
                    "scenario": "silence",
                    "kind": "reaction",
                    "fault": "frames_stop",
                    "actuator": "PUMP",
                    "state": "OFF",
                },
                {
                    "name": "peak_level",
                    "scenario": "fill",
                    "kind": "plant_peak",
                    "variable": "level",
                },
            ],
        },
    }
    return parse_task(json.dumps(task).encode())


def _traces(task: Task, **firmware: Any) -> dict[str, Any]:
    assert task.firmware is not None
    traces = {}
    for scenario in task.firmware.scenarios:
        clock = VirtualClock()
        traces[scenario.name] = run_scenario(scenario, TankFirmware(clock, **firmware), clock)
    return traces


def test_firmware_that_meets_its_specs_passes_and_scores_the_same_every_time() -> None:
    task = _task()
    first, second = score(task, _traces(task)), score(task, _traces(task))
    assert first == second and first["passed"]
    reaction = first["specs"][0]["measured"]
    assert reaction["unit"] == "ms" and 900 <= reaction["value"] <= 1200


def test_firmware_that_never_times_out_fails_its_reaction_and_nothing_else() -> None:
    task = _task()
    record = score(task, _traces(task, timeout=False))
    assert [row["passed"] for row in record["specs"]] == [False, True]
    assert record["specs"][0]["measured"] is None


def test_a_slow_reaction_is_measured_and_fails_its_window() -> None:
    task = _task()
    record = score(task, _traces(task, latency_ms=400))
    assert record["specs"][0]["measured"]["value"] > 1200 and not record["passed"]


def test_three_runs_that_disagree_are_flaky_and_never_a_pass() -> None:
    passing, failing = {"passed": True}, {"passed": False}
    assert verdict([passing] * 3) == "pass"
    assert verdict([failing] * 3) == "fail"
    assert verdict([passing, passing, failing]) == "flaky"
    with pytest.raises(ValueError, match="3 runs"):
        verdict([passing, passing])


def test_the_plant_is_an_integrator_clamped_to_its_range() -> None:
    task = _task()
    assert task.firmware is not None
    scenario = task.firmware.scenarios[0]
    plant = Plant(scenario.params, scenario.initial)
    plant.step(1.0, {"PUMP": "ON"})
    assert plant.values["level"] == pytest.approx(70.0)
    plant.step(1.0, {"PUMP": "ON"})
    assert plant.values["level"] == 100.0 and plant.frames() == ["SENSE LEVEL 100"]


def test_a_spec_bounding_no_probe_or_in_another_unit_is_refused() -> None:
    raw = json.loads(_task().model_dump_json())
    raw["specs"][1]["metric"] = "no_such_probe"
    with pytest.raises(TaskFormatError, match="no probe"):
        score(parse_task(json.dumps(raw).encode()), {})
    raw = json.loads(_task().model_dump_json())
    raw["specs"][0]["bound"] = [{"value": 1, "unit": "s"}, {"value": 2, "unit": "s"}]
    with pytest.raises(TaskFormatError, match="another unit"):
        score(parse_task(json.dumps(raw).encode()), {})


def _with_rate(name: str, actuators: dict[str, list[str]]) -> Task:
    """The tank's task with one more rate and more words on its line."""
    raw = json.loads(_task().model_dump_json())
    raw["firmware"]["protocol"]["actuators"].update(actuators)
    raw["firmware"]["scenarios"][0]["params"].append(
        {"name": name, "value": 10, "unit": "percent/s"}
    )
    return parse_task(json.dumps(raw).encode())


@pytest.mark.parametrize(
    ("name", "actuators", "why"),
    [
        # Read as the actuator HEATER_FULL in the state ON, which does not exist: it never acted.
        ("level_rate_heater_full_on", {"HEATER": ["OFF", "FULL_ON"]}, "HEATER FULL_ON"),
        # Two actuator states spell this one name.
        (
            "level_rate_heater_full_on",
            {"HEATER": ["FULL_ON"], "HEATER_FULL": ["ON"]},
            "may name 2",
        ),
        ("level_rate_valve_open", {}, "names no actuator and state"),
        ("level_rate_pump_half", {}, "names no actuator and state"),
        ("level_rate_pump", {}, "names no actuator and state"),
        ("level_rate", {}, "names no actuator and state"),
    ],
)
def test_a_rate_the_plant_would_not_give_to_a_state_of_the_line_is_refused(
    name: str, actuators: dict[str, list[str]], why: str
) -> None:
    with pytest.raises(TaskFormatError, match=why):
        score(_with_rate(name, actuators), {})


def test_a_rate_of_an_actuator_with_an_underscore_acts_and_is_taken() -> None:
    task = _with_rate("level_rate_drain_valve_open", {"DRAIN_VALVE": ["OPEN", "SHUT"]})
    spec = require_known_probes(task)
    scenario = spec.scenarios[0]
    plant, still = (Plant(scenario.params, scenario.initial) for _ in range(2))
    plant.step(0.1, {"DRAIN_VALVE": "OPEN"})
    still.step(0.1, {"DRAIN_VALVE": "SHUT"})
    assert plant.values["level"] - still.values["level"] == pytest.approx(1.0)


def test_a_variable_with_an_underscore_whose_rate_would_never_act_is_refused() -> None:
    raw = json.loads(_task().model_dump_json())
    firmware = raw["firmware"]
    firmware["protocol"]["sensors"] = ["TANK_LEVEL"]
    for scenario in firmware["scenarios"]:
        for one in (*scenario["params"], *scenario["initial"]):
            one["name"] = one["name"].replace("level", "tank_level")
    for probe in firmware["probes"]:
        if probe.get("variable") == "level":
            probe["variable"] = "tank_level"
    with pytest.raises(TaskFormatError, match="without an underscore"):
        require_known_probes(parse_task(json.dumps(raw).encode()))


def _flow_and_its_rate(*more: str) -> Task:
    """A task whose plant holds ``flow`` and ``flow_rate``, with ``more`` rates of the first."""
    raw = json.loads(_task().model_dump_json())
    firmware = raw["firmware"]
    firmware["protocol"]["sensors"] = ["FLOW", "FLOW_RATE"]
    for scenario in firmware["scenarios"]:
        for part in ("params", "initial"):
            tank = scenario[part]
            scenario[part] = [
                {**one, "name": one["name"].replace("level", var)}
                for var in ("flow", "flow_rate")
                for one in tank
                if var == "flow" or "_rate_" not in one["name"]
            ]
        scenario["params"] += [{"name": n, "value": 10, "unit": "percent/s"} for n in more]
    for probe in firmware["probes"]:
        if probe.get("variable") == "level":
            probe["variable"] = "flow"
    return parse_task(json.dumps(raw).encode())


def test_the_range_of_a_variable_named_as_another_s_rate_is_no_rate_of_that_other() -> None:
    task = _flow_and_its_rate()
    refused = ""
    try:
        require_known_probes(task)
    except TaskFormatError as exc:
        refused = str(exc)
    assert refused == "", "a plant that is built and read right is refused"
    assert task.firmware is not None
    scenario = task.firmware.scenarios[0]
    plant = Plant(scenario.params, scenario.initial)
    plant.step(0.1, {"PUMP": "ON"})
    assert plant.values == {"flow": pytest.approx(16.0), "flow_rate": 10.0}


@pytest.mark.parametrize("name", ["flow_rate_valve_open", "flow_rate_rate_pump_on"])
def test_a_rate_beside_such_a_variable_is_still_held_to_the_line(name: str) -> None:
    with pytest.raises(TaskFormatError, match="names no actuator and state"):
        require_known_probes(_flow_and_its_rate(name))


def test_the_serial_line_is_a_socket_read_line_by_line_with_arrival_times() -> None:
    import socket
    import threading

    from physgate.evaluation.per_role.firmware.loop import SocketDevice, WallClock

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    # The line stays open until the row has read what it reads: a line the device closes is a
    # fault, and a close racing the reads would make the row's outcome a matter of timing.
    read = threading.Event()

    def firmware() -> None:
        conn, _ = server.accept()
        buffer = b""
        with conn:
            while b"SENSE LEVEL" not in buffer:
                buffer += conn.recv(1024)
            conn.sendall(b"ACT PUMP ON\r\nACT PU")  # a line, and half of another
            conn.sendall(b"MP OFF\n")
            read.wait(timeout=30)

    thread = threading.Thread(target=firmware)
    thread.start()
    clock = WallClock()
    device = SocketDevice("127.0.0.1", port, clock.now_ms)
    try:
        task = _task()
        assert task.firmware is not None
        short = task.firmware.scenarios[0].model_copy(
            update={"duration": task.firmware.scenarios[0].tick}
        )
        trace = run_scenario(short, device, clock)
        deadline = clock.now_ms() + 2000
        received = [line.text for line in trace.lines if line.direction == "from_device"]
        while len(received) < 2 and clock.now_ms() < deadline:
            received += [text for _, text in device.receive(clock.now_ms())]
    finally:
        read.set()
        device.close()
        thread.join()
        server.close()
    assert received == ["ACT PUMP ON", "ACT PUMP OFF"]


def test_a_state_set_before_the_fault_is_no_reaction_to_it() -> None:
    task = _task()
    assert task.firmware is not None
    silence = task.firmware.scenarios[1]
    full = silence.model_copy(
        update={"initial": tuple(m.model_copy(update={"value": 90.0}) for m in silence.initial)}
    )
    clock = VirtualClock()
    trace = run_scenario(full, TankFirmware(clock), clock)  # OFF at 5 ms, the fault at 200 ms
    record = score(task, {"silence": trace, "fill": _traces(task)["fill"]})
    assert record["specs"][0]["measured"] is None


class RebroadcastingFirmware(TankFirmware):
    """The tank controller, re-sending its pump's state after every frame, changed or not."""

    def send(self, line: str, now_ms: float) -> None:
        super().send(line, now_ms)
        if self.pump is not None and line.startswith("SENSE"):
            self.out.append((now_ms + self.latency, f"ACT PUMP {self.pump}"))


def _with_a_fault_line(level: float) -> Task:
    raw = json.loads(_task().model_dump_json())
    fill = dict(raw["firmware"]["scenarios"][0])
    fill.update(
        name="fault_line",
        initial=[_pct("level", level)],
        duration=_ms(1000),
        faults=[{"name": "timeout_line", "kind": "fault_frame", "at": _ms(200)}],
    )
    raw["firmware"]["scenarios"].append(fill)
    raw["firmware"]["probes"].append(
        {
            "name": "fault_line_reaction",
            "scenario": "fault_line",
            "kind": "reaction",
            "fault": "timeout_line",
            "actuator": "PUMP",
            "state": "OFF",
        }
    )
    return parse_task(json.dumps(raw).encode())


def _reaction_to_the_fault_line(task: Task, firmware: type[TankFirmware]) -> float | None:
    assert task.firmware is not None
    scenario = next(s for s in task.firmware.scenarios if s.name == "fault_line")
    probe = next(p for p in task.firmware.probes if p.name == "fault_line_reaction")
    clock = VirtualClock()
    trace = run_scenario(scenario, firmware(clock), clock)
    return probe_value(probe, {"fault_line": trace}, task.firmware)


def test_a_state_re_sent_after_the_fault_is_no_reaction_to_it() -> None:
    already_off = _with_a_fault_line(90.0)  # the pump is off before the fault, and stays off
    assert _reaction_to_the_fault_line(already_off, RebroadcastingFirmware) is None
    pumping = _with_a_fault_line(10.0)  # the pump is on at the fault and turns off
    assert _reaction_to_the_fault_line(pumping, RebroadcastingFirmware) == 5.0
    assert _reaction_to_the_fault_line(pumping, TankFirmware) == 5.0


def test_an_infrastructure_end_is_neither_a_pass_nor_the_answer_s_fail() -> None:
    from physgate.evaluation.per_role.firmware.score import safe_score

    task = _task()
    passing = safe_score(task, _traces(task))
    assert passing["passed"] and "infrastructure" not in passing
    machine = safe_score(task, _traces(task), infrastructure="the sandbox did not start")
    assert machine["passed"] is False and machine["infrastructure"] == "the sandbox did not start"
    assert verdict([passing, passing, machine]) == "infrastructure"
    assert verdict([machine, {"passed": False}, {"passed": False}]) == "infrastructure"
    assert verdict([passing] * 3) == "pass"


def test_an_infrastructure_end_is_retried_once_and_then_unscored_never_passed() -> None:
    from physgate.evaluation.per_role.firmware.score import settle

    assert settle(["infrastructure"]) == "retry"
    assert settle(["infrastructure", "infrastructure"]) == "unscored"
    assert settle(["infrastructure", "pass"]) == "pass"
    assert settle(["fail"]) == "fail"
    with pytest.raises(ValueError, match="final"):
        settle(["pass", "fail"])
    with pytest.raises(ValueError, match="retr"):
        settle(["infrastructure"] * 3)
