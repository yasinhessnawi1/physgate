"""The own tool servers, run from a provisioned tool environment, answer with the pinned libraries.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``). The
servers are run as provisioned, from its ``servers/`` directory on its interpreter, and asked
about a fixture loop whose answers are known in closed form or measured on the pinned
python-control: ``L(s) = 4(s + 1) / (s (s + 1)^2) = 4 / (s (s + 1))``. Then the pinned binary
connects to both through a generated tool-server configuration, lists their tools and calls
one, against the scripted endpoint.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from physgate.orchestrator.invocation import NO_TOOL_SERVERS, role_argv

pytestmark = pytest.mark.integration

NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
ENV = Path(NAMED) if NAMED else None
needs_env = pytest.mark.skipif(ENV is None, reason="no provisioned tool environment named")
BINARY = os.environ.get("PHYSGATE_CLAUDE_BIN", "")

OPENING = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "t", "version": "0"},
}
LOOP = {"transfer_function": {"numerator": [4, 4], "denominator": [1, 2, 1, 0]}}
CLOSED = {"transfer_function": {"numerator": [4, 4], "denominator": [1, 2, 5, 4]}}
PENDULUM = """<mujoco><worldbody><body pos="0 0 1"><joint name="hinge" type="hinge" axis="0 1 0"/>
<geom type="capsule" size=".05" fromto="0 0 0 0 0 -0.5" mass="1"/></body></worldbody>
<actuator><motor joint="hinge" gear="1"/></actuator></mujoco>"""


def _command(script: str, *args: str) -> list[str]:
    assert ENV is not None
    path = ENV / "servers" / script
    assert path.is_file(), f"the environment holds no {script}"
    return [str(ENV / "venv" / "bin" / "python"), "-I", str(path), *args]


class Client:
    def __init__(self, argv: list[str], home: Path) -> None:
        env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "MPLBACKEND": "Agg"}
        self.process = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, cwd=home
        )
        self.n = 0
        assert self.request("initialize", OPENING)["result"]["serverInfo"]["version"] == "1"

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self.process.stdin is not None and self.process.stdout is not None
        self.n += 1
        line = {"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}
        self.process.stdin.write(json.dumps(line).encode() + b"\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        assert isinstance(answer, dict)
        return answer

    def call(self, tool: str, **arguments: Any) -> dict[str, Any]:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})["result"]
        assert result["isError"] is False, result["content"][0]["text"]
        answer = result["structuredContent"]
        assert json.loads(result["content"][0]["text"]) == answer
        assert isinstance(answer, dict)
        return answer

    def refusal(self, tool: str, **arguments: Any) -> str:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})["result"]
        assert result["isError"] is True
        return str(result["content"][0]["text"])

    def close(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()
        assert self.process.wait(timeout=30) == 0


@pytest.fixture
def control(tmp_path: Path) -> Iterator[Client]:
    client = Client(_command("control_server.py"), tmp_path)
    yield client
    client.close()


@pytest.fixture
def mujoco(tmp_path: Path) -> Iterator[tuple[Client, Path]]:
    root = tmp_path / "worktree"
    root.mkdir()
    client = Client(_command("mujoco_server.py", "--root", str(root)), tmp_path)
    yield client, root
    client.close()


@needs_env
def test_margins_are_the_pinned_library_s_with_their_units(control: Client) -> None:
    answer = control.call("margins", system=LOOP)
    assert answer["gain_margin"] == {"value": None, "unit": "dimensionless", "note": "infinite",
                                     "note_scale": "a ratio, not dB"}  # fmt: skip
    assert answer["phase_margin"]["unit"] == "deg"
    assert answer["phase_margin"]["value"] == pytest.approx(28.0202, abs=1e-3)
    assert answer["gain_crossover_frequency"]["unit"] == "rad/s"
    # |L(jw)| = 4 / (w sqrt(1 + w^2)) = 1 where w^2 = (sqrt(65) - 1) / 2.
    assert answer["gain_crossover_frequency"]["value"] == pytest.approx(
        math.sqrt((math.sqrt(65) - 1) / 2), rel=1e-6
    )
    assert answer["stability_margin"]["value"] == pytest.approx(0.43799, abs=1e-4)


def _tf(numerator: list[float], denominator: list[float], sample: float = 0) -> dict[str, Any]:
    system: dict[str, Any] = {
        "transfer_function": {"numerator": numerator, "denominator": denominator}
    }
    return system | ({"sample_time": {"value": sample, "unit": "s"}} if sample else {})


@needs_env
def test_a_sampled_integrator_s_margins_are_those_of_its_closed_form(control: Client) -> None:
    # L = 0.1 / (z - 1) at 10 ms. At the Nyquist frequency L = -1/20: the gain margin is 20.
    # |z - 1| = 2 sin(a / 2) = 0.1 at the crossover, and the phase there is -90 deg - a / 2.
    answer = control.call("margins", system=_tf([0.1], [1, -1], 0.01))
    half = math.asin(0.05)
    assert answer["gain_margin"]["value"] == pytest.approx(20, rel=1e-9)
    assert answer["phase_crossover_frequency"]["value"] == pytest.approx(math.pi / 0.01, rel=1e-9)
    assert answer["phase_margin"]["value"] == pytest.approx(90 - math.degrees(half), abs=1e-6)
    assert answer["gain_crossover_frequency"]["value"] == pytest.approx(200 * half, rel=1e-9)
    assert answer["closed_loop"].startswith("stable")
    assert answer["not_read_between"] == [] and answer["library_warnings"] == []
    # A crossover a hundred thousandth of a radian a sample is found as well as a quick one.
    slow = control.call("margins", system=_tf([1e-5], [1, -1], 0.01))
    assert slow["gain_crossover_frequency"]["value"] == pytest.approx(1e-3, rel=1e-6)
    assert slow["phase_margin"]["value"] == pytest.approx(90, abs=1e-3)
    # Nothing it answers is infinite past the gain margin either, and it says what that means.
    past = control.call("margins", system=_tf([2.02], [1, -1], 0.01))
    assert past["gain_margin"]["value"] == pytest.approx(1 / 1.01, rel=1e-9)
    assert past["closed_loop"].startswith("unstable")


@needs_env
def test_an_unstable_sampled_speed_loop_is_not_given_infinite_margins(control: Client) -> None:
    # A PI speed loop at 2 ms whose closed-loop poles are -2.91 and 0.963.
    loop = _tf([3.7704, -3.6254], [1, -1.8187, 0.8187], 0.002)
    answer = control.call("margins", system=loop)
    assert answer["gain_margin"]["value"] == pytest.approx(3.6374 / 7.3958, rel=1e-6)
    assert answer["closed_loop"].startswith("unstable")
    assert answer["stability_margin"]["value"] is not None


@needs_env
def test_a_slow_crossover_of_a_fast_sampled_loop_is_found(control: Client) -> None:
    loop = _tf([0.000467, 0.000438], [1, -1.818731, 0.818731], 0.01)
    answer = control.call("margins", system=loop)
    at = answer["gain_crossover_frequency"]["value"]
    assert at == pytest.approx(0.5, abs=0.02)
    there = control.call("frequency_response", system=loop, omega={"value": [at], "unit": "rad/s"})
    assert there["magnitude"]["value"][0] == pytest.approx(1, rel=1e-6)
    phase = math.degrees(there["phase"]["value"][0])
    assert answer["phase_margin"]["value"] == pytest.approx(180 + phase, abs=1e-6)
    assert 87 < answer["phase_margin"]["value"] < 89


@needs_env
def test_a_jump_across_the_axis_is_no_margin_and_a_narrow_peak_s_crossings_are_found(
    control: Client,
) -> None:
    # A pole on the unit circle at 1 rad a sample: the phase jumps there, with no crossing.
    for gain in (0.01, -0.01):
        ringing = control.call("margins", system=_tf([gain], [1, -2 * math.cos(1), 1], 1.0))
        at = [found["frequency"]["value"] for found in ringing["every_gain_margin"]]
        assert all(abs(frequency - 1) > 0.05 for frequency in at), (gain, at)
    # Nearly on it, a peak a millionth of a radian wide that alone rises above one.
    radius = 1 - 1e-6
    narrow = control.call(
        "margins", system=_tf([1e-5, 0], [1, -2 * radius * math.cos(1), radius**2], 1.0)
    )
    assert narrow["gain_crossover_frequency"]["value"] == pytest.approx(1, abs=1e-4)


@needs_env
def test_what_rounding_hides_of_a_sampled_loop_is_named(control: Client) -> None:
    # Four poles a ten-thousandth from z = 1: their product is lost in the coefficients.
    pole, clustered = 1 - 1e-4, [1.0]
    for _ in range(4):
        clustered = [
            a - pole * b for a, b in zip([*clustered, 0.0], [0.0, *clustered], strict=True)
        ]
    answer = control.call("margins", system=_tf([1e-12], clustered, 0.01))
    assert answer["not_read_between"], answer
    low, high = answer["not_read_between"][0]["value"]
    assert low < high and answer["not_read_between"][0]["unit"] == "rad/s"
    # A margin not found may lie there, so it is not said to be infinite.
    assert answer["phase_margin"]["value"] is None and answer["phase_margin"]["note"] == "none"
    # Of a loop as good as nothing the denominator's loss is still named: any value may be wrong.
    faint = control.call("margins", system=_tf([1e-30], clustered, 0.01))
    assert faint["not_read_between"] and faint["phase_margin"].get("note") == "none"
    # Six zeros at 0.99, and enough gain that what rounding makes there is not nothing.
    zeros = [1.0]
    for _ in range(6):
        zeros = [a - 0.99 * b for a, b in zip([*zeros, 0.0], [0.0, *zeros], strict=True)]
    loud = control.call("margins", system=_tf([1e7 * c for c in zeros], [1.0, *([0.0] * 6)], 0.01))
    assert loud["not_read_between"] and loud["closed_loop"].startswith("unstable")
    whole = control.call("margins", system=_tf([0.1], [1, -0.5], 0.01))
    assert whole["not_read_between"] == [] and whole["phase_margin"]["note"] == "infinite"


@needs_env
@pytest.mark.parametrize(("gain", "said"), [(7.9, "stable"), (8.1, "unstable")])
def test_a_continuous_loop_s_margins_come_with_whether_it_is_stable_when_closed(
    control: Client, gain: float, said: str
) -> None:
    # K / (s + 1)^3 closes stably up to K = 8.
    answer = control.call("margins", system=_tf([gain], [1, 3, 3, 1]))
    assert answer["gain_margin"]["value"] == pytest.approx(8 / gain, rel=1e-6)
    assert answer["closed_loop"] == f"{said}, closed by unity negative feedback"


#: What is said of poles on the boundary, and of those that rounding does not tell from it.
BOUNDARY = "on the boundary of stability, or too near it for these numbers to tell"


def _diagonal_when_closed(poles: list[float]) -> dict[str, Any]:
    """A sampled state-space loop whose poles are ``poles`` when it is closed."""
    back = [0.0005 + 0.0001 * k for k in range(len(poles))]
    matrix = [
        [gain + (pole if i == k else 0) for k, gain in enumerate(back)]
        for i, pole in enumerate(poles)
    ]
    model = {"A": matrix, "B": [[1]] * len(poles), "C": [back], "D": [[0]]}
    return {"state_space": model, "sample_time": {"value": 0.01, "unit": "s"}}


@needs_env
@pytest.mark.parametrize(("order", "slowest"), [(12, 0.999), (9, 0.999), (9, 1.001), (3, 1.001)])
def test_a_state_space_loop_is_called_stable_by_its_own_closed_poles(
    control: Client, order: int, slowest: float
) -> None:
    # Of these orders the polynomials' coefficients do not hold the slow poles.
    poles = [0.9 + (slowest - 0.9) * k / (order - 1) for k in range(order)]
    answer = control.call("margins", system=_diagonal_when_closed(poles))
    said = "stable" if slowest < 1 else "unstable"
    assert answer["closed_loop"] == f"{said}, closed by unity negative feedback"


@needs_env
def test_a_state_space_loop_with_a_direct_gain_is_closed_with_it(control: Client) -> None:
    # x' = 3x + u, y = 2x + D u: closed, the pole is 3 - 2 / (1 + D).
    for direct, said in ((-0.5, "stable"), (0.0, "unstable"), (1.0, "unstable")):
        system = {"state_space": {"A": [[3]], "B": [[1]], "C": [[2]], "D": [[direct]]}}
        assert control.call("margins", system=system)["closed_loop"].startswith(f"{said},")
    system = {"state_space": {"A": [[-3]], "B": [[1]], "C": [[2]], "D": [[-1]]}}
    assert control.call("margins", system=system)["closed_loop"].startswith("not defined")


@needs_env
def test_poles_that_the_coefficients_do_not_hold_are_not_said_to_be_stable_or_not(
    control: Client,
) -> None:
    # Eight poles at 0.99: rounding of the coefficients alone moves them past one.
    clustered = [1.0]
    for _ in range(8):
        clustered = [
            a - 0.99 * b for a, b in zip([*clustered, 0.0], [0.0, *clustered], strict=True)
        ]
    system = _tf([1e-18], clustered, 0.01)
    answer = control.call("margins", system=system)
    assert answer["closed_loop"] == f"{BOUNDARY}, closed by unity negative feedback"
    step = control.call("step_response", system=system, times={"value": [0, 1], "unit": "s"})
    assert step["rise_time"]["value"] is None and BOUNDARY in step["figures_note"]


@needs_env
@pytest.mark.parametrize(
    "system",
    [
        _tf([-1], [1]),
        _tf([-1], [1], 0.1),
        _tf([-1, 0], [1, 1]),
        _tf([-0.3, 0], [0.1 + 0.2, 1]),
    ],
)
def test_a_loop_that_cannot_be_closed_is_not_called_stable(
    control: Client, system: dict[str, Any]
) -> None:
    assert control.call("margins", system=system)["closed_loop"].startswith("not defined")


@needs_env
def test_a_loop_of_no_gain_crosses_nothing_and_keeps_its_own_poles(control: Client) -> None:
    for system, said in (
        (_tf([0], [1, -0.5], 0.1), "stable"),
        (_tf([0], [1, -1.5], 0.1), "unstable"),
        (_tf([0], [1, 1]), "stable"),
        (_tf([0], [1, -1]), "unstable"),
    ):
        answer = control.call("margins", system=system)
        assert answer["gain_margin"]["note"] == answer["phase_margin"]["note"] == "infinite"
        assert answer["closed_loop"].startswith(f"{said},")
        assert answer["not_read_between"] == answer["library_warnings"] == []
    sampled = control.call("margins", system=_tf([0], [1, -0.5], 0.1))
    assert sampled["stability_margin"]["value"] == 1
    # It is one away at every frequency, so none is named.
    assert sampled["stability_margin_frequency"].get("note") == "none"


@needs_env
@pytest.mark.parametrize(
    ("system", "gain"),
    [
        # The bilinear rule puts two zeros at the Nyquist frequency.
        (_tf([0.0025, 0.005, 0.0025], [1, -1.8, 0.81], 0.01), None),
        (_tf([1, 2, 1], [10, -2, 1], 0.01), None),
        # A notch at 1 rad a sample. Turned round, its gain margin is at standstill.
        (_tf([0.1, -0.2 * math.cos(1), 0.1], [1, -1.2, 0.4], 1.0), None),
        (
            _tf([-0.1, 0.2 * math.cos(1), -0.1], [1, -1.2, 0.4], 1.0),
            0.2 / (0.2 - 0.2 * math.cos(1)),
        ),
    ],
)
def test_a_zero_on_the_unit_circle_is_not_taken_for_rounding(
    control: Client, system: dict[str, Any], gain: float | None
) -> None:
    answer = control.call("margins", system=system)
    assert answer["not_read_between"] == [] and answer["library_warnings"] == []
    assert answer["phase_margin"]["note"] == "infinite"
    if gain is None:
        assert answer["gain_margin"]["note"] == "infinite" and answer["every_gain_margin"] == []
    else:
        assert answer["gain_margin"]["value"] == pytest.approx(gain, rel=1e-9)
        assert all(one["gain_margin"]["value"] < 1e3 for one in answer["every_gain_margin"])


@needs_env
def test_the_least_margin_of_a_loop_read_in_part_is_called_the_least_of_those_found(
    control: Client,
) -> None:
    answer = control.call(
        "margins", system=_diagonal_when_closed([0.9 + 0.009 * k for k in range(12)])
    )
    assert answer["not_read_between"] and answer["gain_margin"]["value"] is not None
    for name in ("gain_margin", "phase_margin", "stability_margin"):
        assert answer[name].get("note_scope", "").startswith("smallest of those found")
    whole = control.call("margins", system=_tf([0.1], [1, -0.5], 0.01))
    assert "note_scope" not in whole["gain_margin"]
    assert whole["stability_margin"]["note_scope"] == "smallest up to the Nyquist frequency"


@needs_env
def test_a_crossing_seen_from_both_sides_of_what_was_not_read_is_still_a_margin(
    control: Client,
) -> None:
    # A resonance met three times, near 2 rad a sample. In 60 digits the least gain margin is
    # 7.99965. The loop turns through the axis within the range that rounding hides.
    radius, resonance = 0.9999, [1.0]
    for _ in range(3):
        one, two = [*resonance, 0.0, 0.0], [0.0, *resonance, 0.0]
        three = [0.0, 0.0, *resonance]
        resonance = [
            a - 2 * radius * math.cos(2) * b + radius**2 * c
            for a, b, c in zip(one, two, three, strict=True)
        ]
    answer = control.call("margins", system=_tf([(1 - radius) ** 3], resonance, 1.0))
    low, high = answer["not_read_between"][0]["value"]
    assert low < answer["phase_crossover_frequency"]["value"] < high
    assert answer["gain_margin"]["value"] == pytest.approx(7.99965, rel=1e-3)


@needs_env
def test_a_gain_margin_at_standstill_is_found(control: Client) -> None:
    # L = -1 / (z - 0.5) is -2 at 0 rad/s, and nowhere else real and negative.
    answer = control.call("margins", system=_tf([-1], [1, -0.5], 0.1))
    assert answer["gain_margin"]["value"] == pytest.approx(0.5)
    assert answer["phase_crossover_frequency"]["value"] == 0


#: Runs the server's own margins with a library that warns of one thing of its own. Which loops
#: make the numerical library warn differs between processors, so no loop is relied on for it.
WARNED = """
import json, runpy, sys, warnings
import control
real = control.stability_margins
def warning(*args, **kwargs):
    warnings.warn("the figures may be\\ninexact")
    return real(*args, **kwargs)
control.stability_margins = warning
server = runpy.run_path(sys.argv[1])
print(json.dumps(server["margins"](json.loads(sys.argv[2]))["library_warnings"]))
"""


@needs_env
def test_what_the_library_warns_of_is_in_the_answer(tmp_path: Path) -> None:
    python, _, script = _command("control_server.py")
    done = subprocess.run(
        [python, "-I", "-c", WARNED, script, json.dumps({"system": LOOP})],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "MPLBACKEND": "Agg"},
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    # Said twice by the library, told once, on one line.
    assert json.loads(done.stdout) == ["the figures may be inexact"]


@needs_env
def test_a_loop_with_an_s_left_in_both_has_its_phase_margin(control: Client) -> None:
    # 1 / s, where the library divides nothing by nothing at 0 rad/s.
    answer = control.call("margins", system=_tf([1, 0], [1, 0, 0]))
    assert answer["phase_margin"]["value"] == pytest.approx(90)


@needs_env
@pytest.mark.parametrize(
    "system",
    [_tf([5e-8], [1, -(1 - 5e-8)], 1e-6), _tf([1], [1, 1e6 + 1e-6, 1])],
)
def test_a_slow_stable_system_is_not_taken_for_one_on_the_boundary(
    control: Client, system: dict[str, Any]
) -> None:
    step = control.call("step_response", system=system, times={"value": [0, 0.01], "unit": "s"})
    assert "boundary" not in step["figures_note"]
    assert step["steady_state_value"]["value"] == pytest.approx(1)


FIGURES = ("rise_time", "settling_time", "overshoot", "peak", "peak_time", "steady_state_value")


@needs_env
@pytest.mark.parametrize(
    ("system", "said"),
    [
        (_tf([4], [1, -0.2, 4]), "unstable"),
        (_tf([1], [1, -0.001]), "unstable"),
        (_tf([1], [1, 0]), BOUNDARY),
        (_tf([4], [1, 0, 4]), BOUNDARY),
        (_tf([1], [1, -1.001], 0.1), "unstable"),
        (_tf([1], [1, 1], 0.1), BOUNDARY),
        # One pole on it and one well past it.
        (_tf([1], [1, -2.2, 1.2], 0.1), "unstable"),
        (_tf([1], [1, -5, 0]), "unstable"),
        # Poles met twice there, which are found a little to each side of it.
        (_tf([1], [1, -2, 1], 0.1), BOUNDARY),
        (_tf([1], [1, 0, 8, 0, 16]), BOUNDARY),
    ],
)
def test_a_system_that_is_not_stable_is_given_its_samples_and_no_step_figure(
    control: Client, system: dict[str, Any], said: str
) -> None:
    times = [round(0.1 * i, 6) for i in range(101)]
    step = control.call("step_response", system=system, times={"value": times, "unit": "s"})
    assert len(step["output"]["value"]) == 101
    assert {name: step[name]["value"] for name in FIGURES} == dict.fromkeys(FIGURES)
    assert f"is {said}:" in step["figures_note"]


@needs_env
@pytest.mark.parametrize(
    ("system", "steady"),
    [(_tf([1], [1, 0.5]), 2), (_tf([0.1], [1, -0.9], 0.1), 1)],
)
def test_a_stable_system_is_given_its_step_figures(
    control: Client, system: dict[str, Any], steady: float
) -> None:
    times = [round(0.1 * i, 6) for i in range(201)]
    step = control.call("step_response", system=system, times={"value": times, "unit": "s"})
    assert step["steady_state_value"]["value"] == pytest.approx(steady)
    assert all(step[name]["value"] is not None for name in FIGURES), step
    assert step["figures_note"] == ""


@needs_env
def test_a_response_cut_short_keeps_its_samples_and_says_what_the_times_do_not_hold(
    control: Client,
) -> None:
    lag = _tf([1], [1, 1])
    short = control.call("step_response", system=lag, times={"value": [0, 1, 2], "unit": "s"})
    assert short["output"]["value"] == pytest.approx([0, 1 - math.exp(-1), 1 - math.exp(-2)])
    assert short["rise_time"]["value"] is None and short["overshoot"]["value"] is None
    assert short["steady_state_value"]["value"] == pytest.approx(1)
    assert "90 percent" in short["figures_note"]
    longer = control.call("step_response", system=lag, times={"value": [0, 1.5, 3], "unit": "s"})
    assert longer["rise_time"]["value"] == pytest.approx(math.log(9), abs=0.01)
    assert longer["settling_time"]["value"] is None
    assert "does not settle" in longer["figures_note"]


@needs_env
def test_step_figures_do_not_depend_on_how_far_apart_the_times_are(control: Client) -> None:
    ringing, lag = _tf([100], [1, 2, 100]), _tf([1], [1, 1])
    for spacing in (0.63, 0.063):
        times = [round(i * spacing, 6) for i in range(round(6.93 / spacing) + 1)]
        step = control.call("step_response", system=ringing, times={"value": times, "unit": "s"})
        assert step["time"]["value"] == pytest.approx(times)
        # exp(-pi z / sqrt(1 - z^2)) at a damping ratio of 0.1, at pi / (10 sqrt(1 - z^2)).
        assert step["overshoot"]["value"] == pytest.approx(72.92, abs=0.05)
        assert step["peak_time"]["value"] == pytest.approx(0.3157, abs=0.005)
        assert step["figures_time_step"]["value"] < 0.005
    coarse = control.call("step_response", system=lag, times={"value": [0, 5, 10, 15], "unit": "s"})
    assert coarse["rise_time"]["value"] == pytest.approx(math.log(9), abs=0.02)
    # A sampled system's own samples, also those the caller passed over.
    sampled = control.call(
        "step_response", system=_tf([0.1], [1, -0.9], 0.1),
        times={"value": [0, 5, 10, 15], "unit": "s"},
    )  # fmt: skip
    assert sampled["rise_time"]["value"] == pytest.approx(2.1, abs=0.11)
    assert sampled["figures_time_step"]["value"] == pytest.approx(0.1)


@needs_env
def test_a_pole_too_quick_for_the_figures_grid_is_said(control: Client) -> None:
    stiff = _tf([1e6], [1, 1e6 + 1, 1e6])
    step = control.call("step_response", system=stiff, times={"value": [0, 5, 10], "unit": "s"})
    assert step["rise_time"]["value"] == pytest.approx(math.log(9), abs=0.02)
    assert "quicker than" in step["figures_note"]


@needs_env
def test_the_frequency_response_is_the_loop_s_on_the_grid_given(control: Client) -> None:
    answer = control.call(
        "frequency_response", system=LOOP, omega={"value": [1.0, 10.0], "unit": "rad/s"}
    )
    assert answer["omega"] == {"value": [1.0, 10.0], "unit": "rad/s"}
    assert answer["magnitude"]["value"][0] == pytest.approx(4 / math.sqrt(2), rel=1e-9)
    assert answer["phase"]["unit"] == "rad"
    assert answer["phase"]["value"][0] == pytest.approx(-3 * math.pi / 4, rel=1e-9)
    in_hertz = control.call(
        "frequency_response", system=LOOP, omega={"value": [1 / (2 * math.pi)], "unit": "Hz"}
    )
    assert in_hertz["omega"]["value"][0] == pytest.approx(1.0)


@needs_env
def test_the_closed_loop_step_and_its_poles(control: Client) -> None:
    times = [i * 0.05 for i in range(401)]
    step = control.call(
        "step_response", system=CLOSED, times={"value": times, "unit": "s"}, output_unit="rad"
    )
    assert step["time"]["unit"] == "s" and len(step["time"]["value"]) == 401
    assert step["output"]["unit"] == "rad"
    assert step["output"]["value"][-1] == pytest.approx(1.0, abs=0.02)
    assert step["overshoot"]["unit"] == "percent" and step["overshoot"]["value"] > 30
    assert step["settling_time"]["unit"] == "s"
    roots = control.call("poles_zeros", system=CLOSED)
    assert roots["plane"] == "s-plane"
    poles = sorted((p["real"]["value"], p["imaginary"]["value"]) for p in roots["poles"])
    expected = [(-1.0, 0.0), (-0.5, -math.sqrt(15) / 2), (-0.5, math.sqrt(15) / 2)]
    for found, wanted in zip(poles, expected, strict=True):
        assert found == pytest.approx(wanted, abs=1e-9)
    assert [z["real"]["value"] for z in roots["zeros"]] == pytest.approx([-1.0])
    sampled = control.call(
        "poles_zeros",
        system={"transfer_function": {"numerator": [1, 0], "denominator": [1, -0.5]},
                "sample_time": {"value": 0.01, "unit": "s"}},
    )  # fmt: skip
    assert sampled["plane"] == "z-plane"
    assert sampled["poles"][0]["real"] == {"value": 0.5, "unit": "dimensionless"}


@needs_env
def test_a_model_is_loaded_stepped_and_reset_with_every_state_in_its_unit(
    mujoco: tuple[Client, Path],
) -> None:
    client, root = mujoco
    (root / "models").mkdir()
    (root / "models" / "pendulum.xml").write_text(PENDULUM)
    info = client.call("load_model", path="models/pendulum.xml")
    assert info["timestep"] == {"value": 0.002, "unit": "s"}
    assert info["integrator"] == "mjINT_EULER"
    assert info["gravity"] == {"value": [0.0, 0.0, -9.81], "unit": "m/s^2"}
    stepped = client.call("step", steps=100, controls=[0.5])
    assert stepped["time"]["value"] == pytest.approx(0.2) and stepped["time"]["unit"] == "s"
    joint = stepped["joints"][0]
    assert joint["name"] == "hinge" and joint["type"] == "hinge"
    assert joint["angle"]["unit"] == "rad" and joint["angle"]["value"][0] != 0
    assert joint["angular_velocity"]["unit"] == "rad/s"
    assert client.call("reset")["time"]["value"] == 0.0
    assert "1 actuators" in client.refusal("step", steps=1, controls=[1.0, 2.0])
    inline = client.call("load_model", xml=PENDULUM)
    assert inline["actuators"] == 1
    outside = root.parent / "outside.xml"
    outside.write_text(PENDULUM)
    assert "outside" in client.refusal("load_model", path=str(outside))


@needs_env
@pytest.mark.skipif(not BINARY, reason="no pinned Claude Code binary named")
def test_the_pinned_binary_connects_to_both_servers_lists_their_tools_and_calls_one(
    tmp_path: Path,
) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
    from scripted_endpoint import DUMMY_KEY, Script, serving, text, tool

    worktree, home, config = tmp_path / "wt", tmp_path / "home", tmp_path / "config"
    for directory in (worktree, home, config):
        directory.mkdir()
    servers = {
        "control": {"type": "stdio", "command": _command("control_server.py")[0],
                    "args": _command("control_server.py")[1:]},
        "mujoco": {"type": "stdio", "command": _command("mujoco_server.py")[0],
                   "args": _command("mujoco_server.py", "--root", str(worktree))[1:]},
    }  # fmt: skip
    argv = role_argv(
        BINARY,
        prompt="compute the margins",
        spawn_args=("--setting-sources", ""),
        model="claude-sonnet-5",
        session_id="44444444-4444-4444-8444-444444444444",
        max_turns=3,
        effort="low",
        thinking_display="omitted",
    )
    argv[argv.index(NO_TOOL_SERVERS)] = json.dumps({"mcpServers": servers})
    script = Script(main=[tool("mcp__control__margins", system=LOOP), text("done")])
    with serving(script) as (api, url):
        done = subprocess.run(
            argv,
            env={
                "HOME": str(home),
                "PATH": "/usr/bin:/bin",
                "TERM": "dumb",
                "CLAUDE_CONFIG_DIR": str(config),
                "CLAUDE_CODE_MAX_RETRIES": "0",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "DISABLE_AUTOUPDATER": "1",
                "DISABLE_TELEMETRY": "1",
                "MAX_MCP_OUTPUT_TOKENS": "25000",
                "ANTHROPIC_BASE_URL": url,
                "ANTHROPIC_API_KEY": DUMMY_KEY,
            },  # fmt: skip
            cwd=worktree,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    init = next(json.loads(line) for line in done.stdout.splitlines() if '"subtype":"init"' in line)
    assert {s["name"]: s["status"] for s in init["mcp_servers"]} == {
        "control": "connected",
        "mujoco": "connected",
    }
    offered = {name for request in api.requests for name in request.offered_tools}
    assert {n for n in offered if n.startswith("mcp__")} == {
        "mcp__control__margins", "mcp__control__step_response", "mcp__control__frequency_response",
        "mcp__control__poles_zeros", "mcp__mujoco__load_model", "mcp__mujoco__step",
        "mcp__mujoco__state", "mcp__mujoco__reset", "mcp__mujoco__model_info",
    }  # fmt: skip
    assert api.failures == []
    answered = api.requests[-1].last_user
    assert '"phase_margin"' in answered and "28.020" in answered


def _tetrahedron() -> bytes:
    """A binary STL of a small tetrahedron: the least mesh MuJoCo loads."""
    import struct

    v = [(0.0, 0.0, 0.0), (0.1, 0.0, 0.0), (0.0, 0.1, 0.0), (0.0, 0.0, 0.1)]
    faces = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    out = b"\0" * 80 + struct.pack("<I", len(faces))
    for face in faces:
        out += struct.pack("<3f", 0, 0, 0)
        for index in face:
            out += struct.pack("<3f", *v[index])
        out += b"\0\0"
    return out


@needs_env
def test_a_mesh_under_the_worktree_is_read_for_mujoco_and_one_outside_is_not(
    mujoco: tuple[Client, Path],
) -> None:
    client, root = mujoco
    (root / "models" / "meshes").mkdir(parents=True)
    (root / "models" / "meshes" / "tetra.stl").write_bytes(_tetrahedron())
    model = (
        '<mujoco><asset><mesh name="t" file="meshes/tetra.stl"/></asset><worldbody><body>'
        '<freejoint/><geom type="mesh" mesh="t"/></body></worldbody></mujoco>'
    )
    (root / "models" / "robot.xml").write_text(model)
    loaded = client.call("load_model", path="models/robot.xml")
    assert loaded["bodies"] == 2
    free = client.call("step", steps=10)["joints"][0]
    assert free["type"] == "free" and free["position"]["unit"] == "m"
    (root.parent / "outside.stl").write_bytes(_tetrahedron())
    escaping = model.replace("meshes/tetra.stl", "../../outside.stl")
    assert "may not" in client.refusal("load_model", xml=escaping)
    (root / "models" / "meshes" / "link.stl").symlink_to(root.parent / "outside.stl")
    linked = model.replace("meshes/tetra.stl", "meshes/link.stl")
    (root / "models" / "linked.xml").write_text(linked)
    assert "outside the worktree" in client.refusal("load_model", path="models/linked.xml")


def _servo(stiffness: float) -> str:
    """A cart on a slide held by a position servo, stepped at 10 ms."""
    return (
        '<mujoco><option timestep="0.01" integrator="Euler"/><worldbody><body>'
        '<joint name="x" type="slide" axis="1 0 0" damping="1"/>'
        '<geom type="box" size=".1 .05 .02" mass="0.5"/></body></worldbody>'
        f'<actuator><position joint="x" kp="{stiffness}"/></actuator></mujoco>'
    )


@needs_env
def test_a_simulation_that_blows_up_is_refused_every_time_and_never_answered_as_at_rest(
    mujoco: tuple[Client, Path], tmp_path: Path
) -> None:
    client, _ = mujoco
    client.call("load_model", xml=_servo(60000))
    for _ in range(3):
        said = client.refusal("step", steps=20, controls=[0.1])
        assert "BADQACC" in said and "back at its start" in said, said
        state = client.call("state")
        assert state["time"]["value"] == 0.0 and state["controls"] == [0.0]
    # A few steps that end before it blows up are still answered.
    early = client.call("step", steps=3, controls=[0.1])
    assert early["time"]["value"] == pytest.approx(0.03)
    # A control past what the library takes is dropped by it, and so refused here.
    assert "BADCTRL" in client.refusal("step", steps=1, controls=[1e11])
    # The library's own log is not left in the folder the server was started in.
    assert not list(tmp_path.rglob("MUJOCO_LOG.TXT"))
    client.call("load_model", xml=_servo(60))
    calm = client.call("step", steps=500, controls=[0.1])
    assert calm["time"]["value"] == pytest.approx(5.0)
    assert calm["joints"][0]["position"]["value"][0] == pytest.approx(0.1, abs=0.02)


@needs_env
def test_a_mesh_without_a_name_is_named_after_its_file_as_the_library_names_it(
    mujoco: tuple[Client, Path],
) -> None:
    client, root = mujoco
    (root / "meshes").mkdir()
    (root / "meshes" / "wheel.v2.stl").write_bytes(_tetrahedron())
    model = (
        '<mujoco><asset><mesh{} file="meshes/wheel.v2.stl"/></asset><worldbody><body>'
        '<freejoint/><geom type="mesh" mesh="{}"/></body></worldbody></mujoco>'
    )
    assert client.call("load_model", xml=model.format("", "wheel.v2"))["bodies"] == 2
    assert client.call("load_model", xml=model.format(' name="tyre"', "tyre"))["bodies"] == 2
    assert "not found" in client.refusal("load_model", xml=model.format(' name="tyre"', "wheel.v2"))


@needs_env
def test_mujoco_s_own_refusal_is_one_bounded_line_with_no_path_of_the_machine(
    mujoco: tuple[Client, Path],
) -> None:
    client, root = mujoco
    (root / "broken.xml").write_text(
        '<mujoco><worldbody><geom type="mesh" mesh="none"/></worldbody></mujoco>'
    )
    text = client.refusal("load_model", path="broken.xml")
    assert text.startswith('{"error": "MuJoCo refused the model: ')
    assert len(text) < 400 and "\\n" not in text
    assert str(root) not in text and os.path.realpath(root) not in text
