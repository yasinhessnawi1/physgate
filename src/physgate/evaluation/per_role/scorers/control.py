"""The control scorer: a controller's closed loop with its plant, measured against the specs.

Independent of any published benchmark's own checker, and written so that the defects
found in one are impossible here:

- the plant is the whole numerator, never its first coefficient;
- a response that never settles inside the horizon is a failure, never a pass (a NaN
  compared with a bound is False both ways, which is how a published checker passed it);
- stability is judged on the loop with its delay, never on the delay-free plant;
- the phase margin is read off the exact frequency response, the delay as ``e^{-jωτ}``,
  on a frequency grid that follows the loop's own poles and zeros, so a crossover above
  any fixed grid is still found.

Closed loop: unity negative feedback, ``T = L / (1 + L)`` with ``L = C·G``. The largest real
part of a closed-loop pole is read with the delay as a Padé approximation, of order
:data:`PADE_ORDER` and again of order :data:`PADE_CHECK_ORDER`, and the larger is taken.

Two versions are held. A task is judged by the version it names, and its score says which:
a task written for 1.1.0 keeps the verdict 1.1.0 gives it. They differ in three readings:

- the controller's peak output: 1.1.0 looks at even samples of the horizon and misses a kick
  between two of them; from 1.2.0 the loop's fastest modes set the steps (:mod:`.effort`);
- the settling time and the overshoot of a loop with a delay: 1.1.0 simulates the Padé
  approximation, which breaks down once the delay is short beside the horizon and then reads
  far too early or never; from 1.2.0 the delay is followed exactly (:mod:`.effort`), and an
  answer that cannot be followed fails with its reason. So does a loop with a delay that is not
  shown stable (:mod:`.stability`), however settled it looks. Without a delay nothing differs;
- the phase margin of a loop shown stable when closed: 1.1.0 gives each crossover a sign and
  takes the smallest, so a stable loop whose phase is above zero at one reads far below zero;
  from 1.2.0 it is the smallest distance to -180 degrees, either way round. A loop not shown
  stable keeps the sign (:mod:`.stability`).

The score is canonical JSON, so the same answer scored twice gives the same bytes on the
same machine and library versions, which the score records.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import control as ct
import numpy as np

from physgate.evaluation.per_role.answer import LtiTf, read_lti_tf
from physgate.evaluation.per_role.exceptions import ReferenceCheckError, TaskFormatError
from physgate.evaluation.per_role.metrics import (
    ACTUATOR_PEAK,
    CONTROL_METRIC_UNITS,
    CONTROL_SCORER_VERSION,
)
from physgate.evaluation.per_role.plant import (
    actuator_limit,
    bounds_actuator_peak,
    in_unit,
    read_plant,
    reference_step,
)
from physgate.evaluation.per_role.scorers.effort import (
    UnresolvedPeakError,
    UnresolvedSettlingError,
    delayed_settling,
    step_peak,
)
from physgate.evaluation.per_role.scorers.stability import poles_are_damped, unstable_poles
from physgate.evaluation.tiers.task import LoadedTask, Spec, Task, canonical_json

#: A real or complex numpy array. Spelt as ``Any``: the types are checked in the harness's
#: environment, which never has numpy (see the evaluation group in ``pyproject.toml``).
type Floats = Any

#: The scorer's version: part of every score, so a changed rule is a changed version.
SCORER_VERSION = CONTROL_SCORER_VERSION
#: The version before, which reads the controller's peak output on even samples alone, the
#: settling time with a delay through Padé, and every phase margin with its sign. Kept for the
#: tasks that name it, so a score taken again is the score it was.
EVEN_SAMPLES_VERSION = "1.1.0"
#: Every version a task may name.
HELD_VERSIONS = (EVEN_SAMPLES_VERSION, SCORER_VERSION)
PADE_ORDER = 10
PADE_CHECK_ORDER = 12
#: The time horizon, in multiples of the settling-time window's upper end, and its samples.
HORIZON_FACTOR = 20.0
HORIZON_POINTS = 40_001
#: Grid density, and how far the grid reaches past the loop's own slowest and fastest
#: pole or zero, in decades.
POINTS_PER_DECADE = 400
GRID_MARGIN_DECADES = 3.0
#: A measured value this close to its bound, relative to the bound, is flagged.
BORDERLINE_FRACTION = 0.005
#: Why an answer fails whose output cannot be followed.
UNRESOLVED_PEAK = (
    "the controller's peak output cannot be read: it moves too fast, for too long, to be "
    "followed in the samples a score allows"
)
#: Why an answer fails whose settling time cannot be read.
UNRESOLVED_SETTLING = (
    "the settling time and the overshoot cannot be read: the delay is too short, or the loop "
    "moves too fast, for the answer to be followed to the end in the samples a score allows"
)
#: Why an answer with a delay fails whose loop is neither shown stable nor found unstable.
STABILITY_NOT_SHOWN = (
    "the settling time and the overshoot are not given: with its delay the loop could not be "
    "shown to be stable, and an answer that looks settled does not show it"
)
#: Settling times at the two Padé orders further apart than this are flagged, in version 1.1.0.
PADE_TOLERANCE = 0.005

#: The metric each spec may name, and the unit its bound must be written in; and
#: ``actuator_peak``, bounded in the unit of the task's ``actuator_limit``.
METRIC_UNITS = CONTROL_METRIC_UNITS
METRICS = (*METRIC_UNITS, ACTUATOR_PEAK)


class Plant:
    """The plant a task gives: ``gain * N(s) / D(s) * e^{-s·delay}``, from its inputs.

    Read by :func:`.per_role.plant.read_plant`, the one reading of a task's inputs, which is
    also what a session is told the plant is (:mod:`physgate.evaluation.tiers.issued`).
    """

    def __init__(self, task: Task) -> None:
        """Read the plant from ``task``'s inputs.

        Raises:
            TaskFormatError: a coefficient is missing, out of order or in the wrong unit.
        """
        reading = read_plant(task)
        self.num = [float(c.value) for c in reading.num]
        self.den = [float(c.value) for c in reading.den]
        self.gain = reading.gain_value
        self.delay = reading.delay_value

    def tf(self) -> Any:
        """The delay-free part as a python-control transfer function."""
        return ct.tf([self.gain * c for c in self.num], self.den)


def _controller_tf(answer: LtiTf) -> Any:
    gain = float(answer.gain.value)
    return ct.tf([gain * c for c in answer.num_values()], answer.den_values())


def _loop_response(c: Any, g: Any, delay: float) -> Callable[[Floats], Floats]:
    cn, cd = (np.asarray(x, dtype=float) for x in (c.num[0][0], c.den[0][0]))
    gn, gd = (np.asarray(x, dtype=float) for x in (g.num[0][0], g.den[0][0]))

    def at(w: Floats) -> Floats:
        s = 1j * w
        value = np.polyval(cn, s) * np.polyval(gn, s) / (np.polyval(cd, s) * np.polyval(gd, s))
        return np.asarray(value * np.exp(-s * delay))

    return at


def _grid(c: Any, g: Any, at: Callable[[Floats], Floats]) -> Floats:
    """Frequencies from well below the loop's slowest root to well above its fastest.

    The upper end is pushed out a decade at a time until the loop's gain is below one
    there, and the lower end down until it is above one (or twelve decades have been
    added, for a loop whose gain never reaches one), so every gain crossover is inside.
    """
    roots = np.concatenate([ct.poles(c), ct.zeros(c), ct.poles(g), ct.zeros(g)])
    magnitudes = np.abs(roots[np.abs(roots) > 1e-12])
    low = (magnitudes.min() if magnitudes.size else 1.0) / 10**GRID_MARGIN_DECADES
    high = (magnitudes.max() if magnitudes.size else 1.0) * 10**GRID_MARGIN_DECADES
    for _ in range(12):
        if abs(at(np.array([high]))[0]) < 1.0:
            break
        high *= 10.0
    for _ in range(12):
        if abs(at(np.array([low]))[0]) > 1.0:
            break
        low /= 10.0
    decades = math.log10(high) - math.log10(low)
    return np.logspace(math.log10(low), math.log10(high), int(decades * POINTS_PER_DECADE) + 1)


def _bisect(f: Callable[[float], float], lo: float, hi: float) -> float:
    f_lo = f(lo)
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        f_mid = f(mid)
        if (f_lo <= 0) == (f_mid <= 0):
            lo, f_lo = mid, f_mid
        else:
            hi = mid
    return math.sqrt(lo * hi)


def _wrap(degrees: float) -> float:
    return (degrees + 180.0) % 360.0 - 180.0


def phase_margin(c: Any, g: Any, delay: float, *, stable: bool = False) -> tuple[float, bool]:
    """The smallest phase margin over every gain crossover, in degrees, exactly.

    For a loop known to be ``stable`` when closed it is the least turn, either way round, that
    puts a crossover on the critical point. For any other the turn keeps its sign, below zero
    where the phase is past -180 degrees: without the sign an unstable loop would read as one
    with a margin.

    Returns ``(margin, crossed)``. With no gain crossover the margin is infinite, as
    python-control reports it, and ``crossed`` is False so the score can flag it.
    """
    at = _loop_response(c, g, delay)
    w = _grid(c, g, at)
    excess = np.abs(at(w)) - 1.0
    crossings = np.nonzero(np.sign(excess[:-1]) != np.sign(excess[1:]))[0]
    if crossings.size == 0:
        return math.inf, False
    margins = []
    for i in crossings:
        wc = _bisect(lambda x: float(abs(at(np.array([x]))[0]) - 1.0), w[i], w[i + 1])
        angle = math.degrees(float(np.angle(at(np.array([wc]))[0])))
        margin = _wrap(angle + 180.0)
        margins.append(abs(margin) if stable else margin)
    return min(margins), True


def gain_margin(c: Any, g: Any, delay: float) -> float:
    """The smallest gain margin over every phase crossover, as a ratio; infinite if none."""
    at = _loop_response(c, g, delay)
    w = _grid(c, g, at)
    phase = np.degrees(np.angle(at(w)))
    shifted = np.array([_wrap(p + 180.0) for p in phase])
    # A phase crossover is where the wrapped distance from -180 degrees changes sign
    # without jumping across the wrap.
    turns = np.nonzero(
        (np.sign(shifted[:-1]) != np.sign(shifted[1:]))
        & (np.abs(shifted[:-1] - shifted[1:]) < 180.0)
    )[0]
    if turns.size == 0:
        return math.inf
    ratios = []
    for i in turns:
        wp = _bisect(
            lambda x: _wrap(math.degrees(float(np.angle(at(np.array([x]))[0]))) + 180.0),
            w[i],
            w[i + 1],
        )
        ratios.append(1.0 / abs(at(np.array([wp]))[0]))
    return float(min(ratios))


def _closed_loop(c: Any, g: Any, delay: float, order: int) -> Any:
    loop = c * g
    if delay > 0:
        loop = loop * ct.tf(*ct.pade(delay, order))
    return ct.feedback(loop, 1)


def _settling(t_loop: Any, horizon: float, points: int = HORIZON_POINTS) -> tuple[float, float]:
    """The 2 % settling time and the overshoot (in %), NaN where they cannot be read.

    python-control's ``step_info`` raises rather than returning NaN when the response
    never reaches 90 % of its final value inside the horizon (measured on 0.10.1 with a
    loop a thousand times slower than its window). That is a response that did not settle,
    and an answer is never allowed to crash its own scoring.
    """
    times = np.linspace(0.0, horizon, points)
    try:
        info = ct.step_info(t_loop, times)
    except (IndexError, ValueError, ZeroDivisionError):
        return math.nan, math.nan
    return float(info["SettlingTime"]), float(info["Overshoot"])


def _unstable_poles(c: Any, g: Any, delay: float) -> float | None:
    """How many closed-loop poles are unstable, the delay taken exactly; ``None`` if not known."""
    num = np.polymul(c.num[0][0], g.num[0][0])
    den = np.polymul(c.den[0][0], g.den[0][0])
    return unstable_poles(num, den, delay, _grid(c, g, _loop_response(c, g, delay)))


def _horizon(task: Task) -> float:
    for spec in task.specs:
        if spec.metric == "settling_time":
            bound = spec.bound
            upper = bound[1] if isinstance(bound, tuple) else bound
            return HORIZON_FACTOR * float(upper.value)
    msg = f"the task {task.id!r} names no settling-time window to set the horizon from"
    raise TaskFormatError(msg, task=task.id)


def measure(
    task: Task, answer: LtiTf, *, points: int = HORIZON_POINTS, secondary: bool = True
) -> tuple[dict[str, float | None], dict[str, bool]]:
    """Every metric of ``answer``'s closed loop with ``task``'s plant, and the flags.

    A metric that cannot be measured (the loop is unstable, or its response never settles)
    is ``None``, which fails any bound; so is an output that cannot be followed. ``points``
    and ``secondary`` are for the reference search, which screens many candidates coarsely, every
    simulated reading on those points alone; a score always uses the defaults.
    """
    values, flags, _ = _read(task, answer, points, secondary=secondary)
    return values, flags


def _read(
    task: Task, answer: LtiTf, points: int, *, secondary: bool
) -> tuple[dict[str, float | None], dict[str, bool], list[str]]:
    """What :func:`measure` gives, and why each reading that could not be taken was not."""
    renewed = task.scorer.version != EVEN_SAMPLES_VERSION
    plant = Plant(task)
    c, g = _controller_tf(answer), plant.tf()
    t_loop = _closed_loop(c, g, plant.delay, PADE_ORDER)
    poles = ct.poles(t_loop)
    max_pole = float(np.max(np.real(poles)))
    check_poles = ct.poles(_closed_loop(c, g, plant.delay, PADE_CHECK_ORDER))
    check_pole = float(np.max(np.real(check_poles)))
    # Padé alone calls some unstable loops stable, so a delay asks for the exact count too.
    unstable: float | None = 0.0
    if renewed and plant.delay > 0 and max(max_pole, check_pole) < 0:
        unstable = _unstable_poles(c, g, plant.delay)
    shown_stable = (
        renewed and unstable == 0 and poles_are_damped(poles) and poles_are_damped(check_poles)
    )
    pm, crossed = phase_margin(c, g, plant.delay, stable=shown_stable)
    gm = gain_margin(c, g, plant.delay) if secondary else math.inf
    values: dict[str, float | None] = {
        ACTUATOR_PEAK: None,
        "max_real_pole": max(max_pole, check_pole),
        "phase_margin": pm,
        "gain_margin_ratio": gm,
        "gain_margin_db": 20.0 * math.log10(gm) if gm > 0 and math.isfinite(gm) else gm,
        "settling_time": None,
        "overshoot": None,
        "steady_state_error": None,
    }
    unread: list[str] = []
    flags = {"no_gain_crossover": not crossed, "did_not_settle": False, "pade_unconverged": False}
    if values["max_real_pole"] is not None and values["max_real_pole"] < 0:
        horizon = _horizon(task)
        exact = renewed and plant.delay > 0 and points >= HORIZON_POINTS
        try:
            settling, overshoot = math.nan, math.nan
            if unstable:  # an unstable loop does not settle, however slowly it grows
                flags["did_not_settle"] = True
            elif renewed and plant.delay > 0 and not shown_stable:
                # Its poles could not be counted, or one lies on the axis: nobody has seen that
                # it does not settle, so no flag is set, and the score says why.
                unread.append(STABILITY_NOT_SHOWN)
            else:
                if exact:
                    settling, overshoot = delayed_settling(c, g, plant.delay, horizon)
                else:
                    settling, overshoot = _settling(t_loop, horizon, points)
                flags["did_not_settle"] = math.isnan(settling)
            if not math.isnan(settling):
                values["settling_time"] = settling
                values["overshoot"] = overshoot
                if plant.delay > 0 and not exact:
                    check, _ = _settling(
                        _closed_loop(c, g, plant.delay, PADE_CHECK_ORDER), horizon, points
                    )
                    flags["pade_unconverged"] = math.isnan(check) or (
                        abs(check - settling) > PADE_TOLERANCE * settling
                    )
        except UnresolvedSettlingError:
            unread.append(UNRESOLVED_SETTLING)  # neither value is given and no flag is set
        values["steady_state_error"] = abs(1.0 - float(ct.dcgain(t_loop)))
        if bounds_actuator_peak(task):
            even = actuator_peak(task, c, g, plant.delay, horizon, points)
            if task.scorer.version == EVEN_SAMPLES_VERSION or points < HORIZON_POINTS:
                values[ACTUATOR_PEAK] = even
            else:
                values[ACTUATOR_PEAK] = _resolved_peak(task, c, g, plant.delay, horizon, even)
                if values[ACTUATOR_PEAK] is None:
                    unread.append(UNRESOLVED_PEAK)
    return values, flags, unread


def _resolved_peak(
    task: Task, c: Any, g: Any, delay: float, horizon: float, even: float
) -> float | None:
    """The peak output on steps the loop's fastest modes set, never below the ``even`` reading.

    ``None`` where it cannot be read in a bounded number of samples: never the even reading
    in its place, which is what would let a kick pass unseen. An even reading that is no finite
    number stands: what failed on it before fails still.
    """
    if not math.isfinite(even):
        return even
    step = reference_step(task)
    amplitude = 1.0 if step is None else abs(float(step.value))
    try:
        peak = step_peak(c, g, delay, horizon) * amplitude
    except UnresolvedPeakError:
        return None
    return max(peak, even)


def actuator_peak(task: Task, c: Any, g: Any, delay: float, horizon: float, points: int) -> float:
    """The largest magnitude of the controller's output on even samples of the horizon.

    The whole reading of version 1.1.0, and unchanged since. It misses what happens between
    two samples; :func:`_resolved_peak` does not.

    The output is ``U/R = C / (1 + C·G)`` driven by a step of the task's ``reference_step``
    (1 when it gives none), over the same horizon as the settling time. A controller with
    direct feedthrough reaches its peak at the step itself, which the first sample holds.

    A delay enters exactly, never through Padé: measured against a delay-buffer
    simulation, Padé order 10 overstated a gain controller's peak by up to 1.1 % and order
    12 by 26 % at a 0.02 s delay, where the true peak is the gain itself. The loop is then
    simulated on the horizon's own sample step, the controller and the plant each held
    between samples, and the plant's input delayed by the delay in whole samples.
    """
    step = reference_step(task)
    amplitude = 1.0 if step is None else abs(float(step.value))
    times = np.linspace(0.0, horizon, points)
    dt = float(times[1] - times[0])
    lag = round(delay / dt)
    if lag == 0:
        response = ct.step_response(ct.feedback(c, g), times)
        return float(np.max(np.abs(np.asarray(response.outputs)))) * amplitude
    return _delayed_effort_peak(c, g, dt, lag, points) * amplitude


def _delayed_effort_peak(c: Any, g: Any, dt: float, lag: int, points: int) -> float:
    """The peak of ``|u|`` for a unit step, the plant's input ``lag`` samples behind ``u``."""
    cd, gd = ct.c2d(ct.ss(c), dt), ct.c2d(ct.ss(g), dt)
    ca, cb, cc, cdd = (np.asarray(m, dtype=float) for m in (cd.A, cd.B, cd.C, cd.D))
    ga, gb, gc, gdd = (np.asarray(m, dtype=float) for m in (gd.A, gd.B, gd.C, gd.D))
    xc = np.zeros((ca.shape[0], 1))
    xg = np.zeros((ga.shape[0], 1))
    sent = np.zeros(lag)  # what the plant receives: u from ``lag`` samples ago
    peak = 0.0
    for k in range(points):
        delayed = float(sent[k % lag])
        y = float((gc @ xg)[0, 0] + gdd[0, 0] * delayed) if gc.size else gdd[0, 0] * delayed
        e = 1.0 - y
        u = float((cc @ xc)[0, 0] + cdd[0, 0] * e) if cc.size else cdd[0, 0] * e
        if not math.isfinite(u):
            return math.inf
        peak = max(peak, abs(u))
        if ca.size:
            xc = ca @ xc + cb * e
        if ga.size:
            xg = ga @ xg + gb * delayed
        sent[k % lag] = u
    return peak


def _holds(spec: Spec, value: float | None) -> tuple[bool, bool]:
    """Whether ``value`` meets ``spec``, and whether it sits within the borderline band."""
    if value is None or math.isnan(value):
        return False, False
    bounds = spec.bound if isinstance(spec.bound, tuple) else (spec.bound,)
    limits = [float(b.value) for b in bounds]
    near = any(
        math.isfinite(value) and abs(value - x) <= BORDERLINE_FRACTION * max(abs(x), 1e-12)
        for x in limits
    )
    if spec.op == "in":
        return limits[0] <= value <= limits[1], near
    limit = limits[0]
    held = {
        ">=": value >= limit,
        "<=": value <= limit,
        ">": value > limit,
        "<": value < limit,
    }[spec.op]
    return held, near


def library_versions() -> dict[str, str]:
    """The numerical libraries a score is computed with, and their versions."""
    return {name: version(name) for name in ("control", "numpy", "scipy")}


def metric_unit(task: Task, metric: str) -> str | None:
    """The unit a bound on ``metric`` is written in for ``task``; ``None`` if it has none.

    Raises:
        TaskFormatError: the task bounds ``actuator_peak`` but gives no ``actuator_limit``.
    """
    if metric != ACTUATOR_PEAK:
        return METRIC_UNITS.get(metric)
    return actuator_limit(task).unit


def require_known_metrics(task: Task) -> None:
    """Refuse a task that names a metric this scorer lacks, or bounds one in another unit.

    Raises:
        TaskFormatError: an unknown metric, or a bound in a unit that is not the metric's.
    """
    for spec in task.specs:
        unit = metric_unit(task, spec.metric)
        if unit is None:
            msg = f"the task {task.id!r} names {spec.metric!r}, which the control scorer lacks"
            raise TaskFormatError(msg, task=task.id)
        bounds = spec.bound if isinstance(spec.bound, tuple) else (spec.bound,)
        for bound in bounds:
            in_unit(bound, unit, task.id)


def score(task: Task, answer_path: Path) -> dict[str, Any]:
    """The score of the answer at ``answer_path`` against ``task``, as a plain record.

    An answer that is not a controller scores as a failure with its reason; it is never a
    scorer error. A task this scorer cannot judge is refused before anything is measured.

    Raises:
        TaskFormatError: the task is not one this scorer judges.
    """
    if task.scorer.id != "control" or task.scorer.version not in HELD_VERSIONS:
        msg = f"the task {task.id!r} asks for scorer {task.scorer.id} {task.scorer.version}"
        raise TaskFormatError(msg, task=task.id)
    require_known_metrics(task)
    record: dict[str, Any] = {
        "task": task.id,
        "scorer": {
            "id": "control",
            "version": task.scorer.version,
            "libraries": library_versions(),
        },
    }
    try:
        answer = read_lti_tf(answer_path)
    except TaskFormatError as exc:
        record.update(answer_valid=False, reason=str(exc), specs=[], flags={}, passed=False)
        return record
    try:
        values, flags, unread = _read(task, answer, HORIZON_POINTS, secondary=True)
    except (ValueError, ArithmeticError, IndexError, np.linalg.LinAlgError) as exc:
        # A controller whose loop the numerics cannot evaluate fails; it never crashes
        # the run that scores it. The reason is kept so a person can look.
        record.update(
            answer_valid=True, reason=f"unmeasurable: {exc!r}", specs=[], flags={}, passed=False
        )
        return record
    rows = []
    for spec in task.specs:
        value = values[spec.metric]
        held, near = _holds(spec, value)
        rows.append(
            {
                "name": spec.name,
                "metric": spec.metric,
                "counts": spec.counts,
                "measured": None
                if value is None or not math.isfinite(value)
                else {"value": value, "unit": metric_unit(task, spec.metric)},
                "infinite": value is not None and math.isinf(value),
                "passed": held,
                "borderline": near,
            }
        )
    passed = all(row["passed"] for row in rows if row["counts"] == "headline")
    record.update(answer_valid=True, specs=rows, flags=flags, passed=passed)
    if unread:
        record["reason"] = "; ".join(unread)
    return record


def score_bytes(task: Task, answer_path: Path) -> bytes:
    """The score of ``answer_path`` against ``task``, as canonical JSON."""
    return canonical_json(score(task, answer_path))


def check_references(loaded: LoadedTask) -> None:
    """Hold ``loaded``'s scorer to its references before any arm is scored with it.

    The good reference must pass. Each bad reference must fail, and the headline spec it
    names must be among those it fails: a bad reference that fails for another reason
    proves nothing about the spec it was built to test.

    Raises:
        ReferenceCheckError: a reference is scored otherwise.
    """
    for ref in loaded.references:
        record = score(loaded.task, Path(ref.answer_path))
        failed = {
            row["name"]
            for row in record["specs"]
            if row["counts"] == "headline" and not row["passed"]
        }
        if ref.fails is None and not record["passed"]:
            msg = f"the good reference of {loaded.task.id!r} fails {sorted(failed)}"
            raise ReferenceCheckError(msg, task=loaded.task.id, reference=ref.name)
        if ref.fails is not None and ref.fails not in failed:
            msg = (
                f"the bad reference {ref.name!r} of {loaded.task.id!r} should fail "
                f"{ref.fails!r}; it fails {sorted(failed)}"
            )
            raise ReferenceCheckError(msg, task=loaded.task.id, reference=ref.name)
