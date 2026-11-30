"""Series records for the what-if tests, each written by independent code through the real writer.

A base case is only evidence when the recorded curve was not computed by the model under test.
So each fixture script here computes its curve its own way (a closed form, or its own fixed-step
integration of the physical equation) and records it through the run's series writer, as a
role's script does. The scripts run as real processes with ``-E -s -B``, as the series tests
run theirs. The record is then copied out of the outbox to where a sealed record would lie, and
its digest taken, standing in for a session's end: no run and no log is made here.

Each curve is a fixture's, labelled as such in its title: nothing here is a result of a design.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import physgate.series.writer as writer_module

_PREAMBLE = """import math, os, sys
here = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(here, ".physgate", "lib", "series_writer.py")):
    here = os.path.dirname(here)
sys.path.insert(0, os.path.join(here, ".physgate", "lib"))
import series_writer
"""

#: A mass on a spring with a damper, pushed by a constant force from rest: the closed form of
#: the underdamped response, in millimetres, on times in seconds. The parameters are fixtures.
MASS = 0.5
DAMPING = 0.8
STIFFNESS = 20.0
FORCE = 2.0
SPRING_SCRIPT = (
    _PREAMBLE
    + """
m, c, k, force = {mass!r}, {damping!r}, {stiffness!r}, {force!r}
wn = math.sqrt(k / m)
zeta = c / (2.0 * math.sqrt(k * m))
wd = wn * math.sqrt(1.0 - zeta * zeta)
times = [0.004 * i for i in range(1001)]
xs = [
    1000.0 * force / k * (1.0 - math.exp(-zeta * wn * t)
        * (math.cos(wd * t) + zeta / math.sqrt(1.0 - zeta * zeta) * math.sin(wd * t)))
    for t in times
]
series_writer.record(
    "spring_step",
    title="Fixture mass on a spring, force step, closed form; not a design's result",
    axis="time",
    x=("time", "s", times),
    traces=[("displacement", "mm", xs)],
    inputs={{
        "seed": (7, "dimensionless"),
        "step": (force, "N"),
        "numerator_s0": (1, "dimensionless"),
        "denominator_s0": (k, "N/m"),
        "denominator_s1": (c, "N*s/m"),
        "denominator_s2": (m, "kg"),
    }},
    group="step",
)
"""
)

#: A unity-feedback loop ``K / (s (s + 1) (0.1 s + 1))`` stepped by one metre, integrated by the
#: script's own fourth-order Runge-Kutta on the physical equation at a fixed step of 1 ms,
#: recorded every 20 ms on a time axis in milliseconds. The gain is a fixture.
GAIN = 2.0
LOOP_SCRIPT = (
    _PREAMBLE
    + """
gain = {gain!r}


def f(x):
    y, v, a = x
    return (v, a, (gain * (1.0 - y) - v - 1.1 * a) / 0.1)


x = (0.0, 0.0, 0.0)
dt = 0.001
times, ys = [0.0], [0.0]
for n in range(1, 10001):
    k1 = f(x)
    k2 = f(tuple(xi + dt / 2 * ki for xi, ki in zip(x, k1)))
    k3 = f(tuple(xi + dt / 2 * ki for xi, ki in zip(x, k2)))
    k4 = f(tuple(xi + dt * ki for xi, ki in zip(x, k3)))
    x = tuple(xi + dt / 6 * (p + 2 * q + 2 * r + s) for xi, p, q, r, s in zip(x, k1, k2, k3, k4))
    if n % 20 == 0:
        times.append(float(n))
        ys.append(x[0])
series_writer.record(
    "loop_step",
    title="Fixture loop, unit step, the script's own integration; not a design's result",
    axis="time",
    x=("time", "ms", times),
    traces=[("position", "m", ys)],
    inputs={{
        "step": (1.0, "m"),
        "numerator_s0": (gain, "1/s"),
        "denominator_s0": (gain, "1/s"),
        "denominator_s1": (1, "dimensionless"),
        "denominator_s2": (1.1, "s"),
        "denominator_s3": (0.1, "s**2"),
    }},
    group="step",
)
"""
)


def spring_script(**changed: float) -> str:
    """The spring fixture's script, with any of its four parameters changed."""
    given = {"mass": MASS, "damping": DAMPING, "stiffness": STIFFNESS, "force": FORCE} | changed
    return SPRING_SCRIPT.format(**given)


def loop_script(gain: float = GAIN) -> str:
    """The loop fixture's script at ``gain``."""
    return LOOP_SCRIPT.format(gain=gain)


def spring_displacement_mm(
    t: float, *, mass: float = MASS, damping: float = DAMPING, stiffness: float = STIFFNESS
) -> float:
    """The closed form the spring fixture records, for the tests' own expectations."""
    import math

    wn = math.sqrt(stiffness / mass)
    zeta = damping / (2.0 * math.sqrt(stiffness * mass))
    wd = wn * math.sqrt(1.0 - zeta * zeta)
    decay = math.exp(-zeta * wn * t)
    swing = math.cos(wd * t) + zeta / math.sqrt(1.0 - zeta * zeta) * math.sin(wd * t)
    return 1000.0 * FORCE / stiffness * (1.0 - decay * swing)


def recorded(root: Path, script: str, record_id: str) -> tuple[Path, str]:
    """Run ``script`` in a stand-in worktree under ``root``; the record's copy and its sha256.

    The copy lies in ``root/sealed``, outside the worktree, where nothing marks a run.
    """
    base = Path(os.path.realpath(root)) / f"worktree-{record_id}"
    lib = base / ".physgate" / "lib"
    lib.mkdir(parents=True)
    (lib / "series_writer.py").write_bytes(Path(writer_module.__file__).read_bytes())
    module = base / "modules" / "control"
    module.mkdir(parents=True)
    (module / "sim.py").write_text(script, encoding="utf-8")
    environment = {"PATH": os.environ.get("PATH", ""), "HOME": str(base)}
    done = subprocess.run(  # noqa: S603 - the test interpreter, on a script written here
        [sys.executable, "-E", "-s", "-B", str(module / "sim.py")],
        cwd=base,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    data = (base / ".physgate" / "series" / f"{record_id}.json").read_bytes()
    sealed = Path(os.path.realpath(root)) / "sealed"
    sealed.mkdir(exist_ok=True)
    (sealed / f"{record_id}.json").write_bytes(data)
    return sealed / f"{record_id}.json", hashlib.sha256(data).hexdigest()
