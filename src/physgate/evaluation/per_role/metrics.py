"""The metrics each scorer computes, and the unit a bound on each is written in.

Kept apart from the scorers, which need the evaluation's numerical libraries, so that the
task authoring and splitting, which run in the harness's own environment, can name them.
"""

from __future__ import annotations

#: The control scorer's version: part of every task and every score, so a changed rule is
#: a changed version. 1.1.0 added ``actuator_peak``; every 1.0.0 metric is unchanged.
#: 1.2.0 changes three readings and leaves every other as it was. ``actuator_peak`` is read on
#: steps the loop's fastest modes set, where 1.1.0 read it on even samples and missed a kick
#: between two. ``settling_time`` and ``overshoot`` of a loop with a delay come from the delayed
#: loop itself, where 1.1.0 took them from a Padé approximation that a short delay breaks; a loop
#: with a delay that is not shown stable gets neither.
#: ``phase_margin`` of a loop shown stable when closed is its distance to the critical point,
#: where 1.1.0 gave it a sign that reads some sound loops as far past it. A task that names 1.1.0
#: is still judged by 1.1.0; a new task names this one.
CONTROL_SCORER_VERSION = "1.2.0"

#: The control metric bounded in the unit of the task's own actuator: a controller's output
#: is a torque, a voltage or a force, so its unit is the one the task gives its input
#: ``actuator_limit`` in, and every bound on the metric is written in that unit.
ACTUATOR_PEAK = "actuator_peak"
#: The input that names the actuator's limit, and with it the unit of its output.
ACTUATOR_LIMIT = "actuator_limit"
#: The optional input giving the reference step's amplitude, in the plant output's unit.
REFERENCE_STEP = "reference_step"

#: The control scorer's metrics.
CONTROL_METRIC_UNITS: dict[str, str] = {
    "max_real_pole": "1/s",
    "phase_margin": "deg",
    "settling_time": "s",
    "steady_state_error": "1",
    "gain_margin_ratio": "1",
    "gain_margin_db": "dB",
    "overshoot": "percent",
}
