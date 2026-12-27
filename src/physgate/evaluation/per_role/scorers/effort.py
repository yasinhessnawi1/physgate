"""The controller's peak output, and the answer of a loop with a delay, on steps its modes set.

A controller answers a step with what its poles hold: a kick through two poles at 1e4 rad/s is
over in a millisecond, and even samples over a long horizon can all miss it. Here the instants
follow the modes instead. A mode ``p`` is sampled :data:`SAMPLES_PER_MODE` times in ``1/|p|`` while
it is large, and more and more sparsely as it dies, so a fast mode costs few samples however long
the horizon is.

**Without a delay** the output is ``C / (1 + C G)`` driven by a step, and the modes are the closed
loop's. Each instant is computed exactly, with the matrix exponential.

**With a delay** ``d`` on the plant's input the plant hears, in ``[k d, (k + 1) d)``, what the
controller said one interval before. Inside an interval the loop is therefore open: its modes are
those of the controller and of the plant, and every jump lies at an interval's start. All intervals
share one set of instants, dense at the start, and one linear map takes the output on an interval to
the output on the next. The delay is never rounded and never approximated; between two instants the
delayed output is taken as a straight line.

The same walk reads the plant's output, and from it the settling time and the overshoot of a loop
with a delay (:func:`delayed_settling`). It goes to the end of the horizon: a loop is settled only
where nothing after it is seen to leave the band.

A reading is taken twice, the second time on half the step. The two must agree within
:data:`TOLERANCE`, or the step is halved again. A reading that would need more than
:data:`MAX_SAMPLES` instants, or more than :data:`MAX_INTERVAL_SAMPLES` in one interval, is not
given: :class:`UnresolvedPeakError` or :class:`UnresolvedSettlingError` says so, and the answer
fails.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, NamedTuple

import numpy as np
from scipy.linalg import expm, matrix_balance

#: A real numpy array. Spelt as ``Any``, as in :mod:`.control`: the types are checked where numpy
#: is not installed.
type Floats = Any

#: The largest relative difference between a reading and the one on half its step.
TOLERANCE = 1e-3
#: The samples in ``1/|p|`` of a mode ``p``, at the first reading. The second has twice as many: a
#: mode's top then lies within ``(1/20)^2 / 8``, 0.03 %, of a sample.
SAMPLES_PER_MODE = 10
#: A mode is sampled in full until it has fallen by ``exp(-FULL)``: a kick through ten equal poles
#: tops where each has fallen by ``exp(-9)``. It is over once it has fallen by ``exp(-DECAY)``.
FULL = 10.0
DECAY = 40.0
#: In between the step widens by this factor each time the mode falls by the factor's square,
#: which leaves the error of a straight line between two samples no larger than it was.
#: The reading on half the step does not make up for these three: with ``FULL`` at 1 a kick through
#: nine equal poles is read low and the two readings agree. ``DECAY`` and ``WIDER`` carry a margin:
#: at 10 and at 100 they were seen to misread only kicks of more poles than an answer may have.
WIDER = 4.0
#: The fewest samples in one delay interval, at the first reading.
SAMPLES_PER_INTERVAL = 32
#: The most instants one reading computes, and the most one delay interval holds.
MAX_SAMPLES = 2**23
MAX_INTERVAL_SAMPLES = 2**12
#: With a delay, the loop is at rest once a whole interval lies this close to the final value,
#: relative to the largest value seen, the output and every state alike: an output can stand still
#: while the plant has yet to answer. Far below the tolerance, because a reading that stops early
#: stops as early on half the step, and the two agree on the same wrong value.
AT_REST = 1e-6
#: A response is settled once it stays closer than this to its final value, relative to that value.
SETTLED_WITHIN = 0.02
#: Two readings of an overshoot below this many percent agree when they lie within
#: :data:`TOLERANCE` of this: beside an overshoot near none, a relative difference says nothing.
SMALL_OVERSHOOT = 10.0
_BLOCK = 2**12


class UnresolvedError(Exception):
    """The loop moves too fast, for too long, to be followed in the samples allowed."""


class UnresolvedPeakError(UnresolvedError):
    """The controller's peak output cannot be followed in the samples allowed."""


class UnresolvedSettlingError(UnresolvedError):
    """The plant's output cannot be followed to the end of the horizon in the samples allowed."""


def _realise(num: Floats, den: Floats) -> tuple[Floats, Floats, Floats, float]:
    """``num / den`` (highest power first, proper) as a balanced state space ``A, B, C, D``.

    The companion form of a loop with poles far apart holds numbers far apart; balancing it (by
    powers of two, so exactly) keeps its slow modes from drowning in its fast ones.
    """
    den = np.trim_zeros(np.asarray(den, dtype=float), "f")
    num = np.trim_zeros(np.asarray(num, dtype=float), "f") / den[0]
    den = den / den[0]
    order = den.size - 1
    num = np.concatenate([np.zeros(order + 1 - num.size), num])
    through = float(num[0])
    a = np.zeros((order, order))
    b = np.zeros((order, 1))
    if order == 0:
        return a, b, np.zeros((1, 0)), through
    a[0] = -den[1:]
    a[1:, :-1] = np.eye(order - 1)
    b[0, 0] = 1.0
    c = (num[1:] - through * den[1:]).reshape(1, order)
    balanced, t = matrix_balance(a, permute=False)
    return balanced, np.linalg.solve(t, b), c @ t, through


def _polynomials(tf: Any) -> tuple[Floats, Floats]:
    return tf.num[0][0], tf.den[0][0]


def _steps(
    poles: Floats, length: float, per_mode: int, fewest: int, most: int
) -> list[tuple[float, int]]:
    """``(step, count)`` for each stretch of ``[0, length]``, the step set by the modes still alive.

    Raises:
        UnresolvedError: they come to more than ``most``.
    """
    wanted: set[tuple[float, float]] = set()  # (until when, samples per second)
    for p in poles:
        rate = abs(p) * per_mode
        if p.real >= 0:
            wanted.add((length, rate))
            continue
        fallen = FULL
        while fallen < DECAY and fallen / -p.real < length:
            wanted.add((fallen / -p.real, rate))
            rate /= WIDER
            fallen += 2.0 * math.log(WIDER)
        wanted.add((min(length, DECAY / -p.real), rate))
    stretches: list[tuple[float, int]] = []
    start, total = 0.0, 0
    for end in sorted({until for until, _ in wanted} | {length}):
        fastest = max((rate for until, rate in wanted if until > start), default=0.0)
        span = end - start
        # Counted as a float first: the count of a mode at 1e300 rad/s is no integer to build.
        count = max(math.ceil(min(span * fastest, most + 1.0)), 1)
        count = max(count, math.ceil(fewest * span / length))
        total += count
        if total > most:
            msg = f"more than {most} samples"
            raise UnresolvedError(msg)
        stretches.append((span / count, count))
        start = end
    return stretches


def _direct_peak(closed: Any, horizon: float, per_mode: int) -> float:
    """The peak of ``|u|`` for a unit step into the stable ``closed``, exact at each instant."""
    a, b, c, d = _realise(*_polynomials(closed))
    if not a.size:
        return abs(d)
    # The state's distance from where it ends, which only decays: x' = A x.
    rest = np.linalg.solve(a, -b)
    final = float((c @ rest)[0, 0]) + d
    x = -rest
    peak = abs(float((c @ x)[0, 0]) + final)
    for step, count in _steps(np.linalg.eigvals(a), horizon, per_mode, 1, MAX_SAMPLES):
        once = expm(a * step)
        block, width, power = once @ x, 1, once
        while width < min(count, _BLOCK):
            block = np.hstack([block, power @ block])
            power = power @ power
            width *= 2
        done = 0
        while done < count:
            here = block[:, : count - done]
            peak = max(peak, float(np.max(np.abs(c @ here + final))))
            done += here.shape[1]
            x = here[:, -1:]
            block = power @ block
        if not math.isfinite(peak):
            return math.inf
    return peak


class _Interval(NamedTuple):
    """One delay interval of the loop, as linear maps of what is known at its start.

    What is known is ``known``: the delayed output at every instant, the state at the interval's
    start (the plant's, then the controller's) and a one for the reference.
    """

    at: Floats  #: the instants, from 0 to the delay
    said: Floats  #: ``known`` to the controller's output at each instant
    answered: Floats  #: ``known`` to the plant's output at each instant
    after: Floats  #: ``known`` to the state at the interval's end
    rest: Floats  #: where the loop comes to rest: the state, then the controller's output
    rest_answer: float  #: and the plant's output there

    def begin(self) -> Floats:
        """``known`` at the step: before it the plant hears nothing."""
        known = np.zeros(self.after.shape[1])
        known[-1] = 1.0
        return known


def _interval(controller: Any, plant: Any, delay: float, finer: int) -> _Interval:
    """The loop within one delay interval, on ``finer`` times the samples of a first reading.

    Raises:
        UnresolvedError: one interval holds more samples than are allowed.
    """
    ca, cb, cc, cd = _realise(*_polynomials(controller))
    ga, gb, gc, gd = _realise(*_polynomials(plant))
    n_c, n_g = ca.shape[0], ga.shape[0]
    n = n_g + n_c
    # Open within an interval: the plant hears w = u(t - delay), the controller 1 - y.
    a = np.block([[ga, np.zeros((n_g, n_c))], [-cb @ gc, ca]])
    from_w = np.vstack([gb, -cb * gd])
    from_r = np.vstack([np.zeros((n_g, 1)), cb])
    out = np.hstack([-cd * gc, cc])
    out_w, out_r = -cd * gd, cd
    level = np.hstack([gc, np.zeros((1, n_c))])
    poles = np.concatenate([np.linalg.eigvals(ga), np.linalg.eigvals(ca)])
    stretches = _steps(
        poles,
        delay,
        SAMPLES_PER_MODE * finer,
        SAMPLES_PER_INTERVAL * finer,
        MAX_INTERVAL_SAMPLES,
    )
    nodes = 1 + sum(count for _, count in stretches)
    # The state and the output at each instant, as a linear map of (w at every instant, the
    # state at the interval's start, 1).
    state = np.zeros((n, nodes + n + 1))
    state[:, nodes : nodes + n] = np.eye(n)
    output = np.zeros((nodes, nodes + n + 1))
    answered = np.zeros((nodes, nodes + n + 1))
    at = np.zeros(nodes)

    def note(k: int) -> None:
        output[k] = (out @ state)[0]
        output[k, k] += out_w
        output[k, -1] += out_r
        answered[k] = (level @ state)[0]
        answered[k, k] += gd

    note(0)
    k = 0
    for step, count in stretches:
        # Over one step w runs from w0 to w1 in a straight line: x' = A x + Bw w + Br.
        held = np.zeros((n + 3, n + 3))
        held[:n, :n] = a * step
        held[:n, n : n + 1] = from_w * step
        held[:n, n + 2 : n + 3] = from_r * step
        held[n, n + 1] = 1.0
        moved = expm(held)
        by_x, by_w, by_slope, by_r = (
            moved[:n, :n],
            moved[:n, n],
            moved[:n, n + 1],
            moved[:n, n + 2],
        )
        for _ in range(count):
            state = by_x @ state
            state[:, k] += by_w - by_slope
            state[:, k + 1] += by_slope
            state[:, -1] += by_r
            k += 1
            at[k] = at[k - 1] + step
            note(k)
    # Where the loop comes to rest: a constant state and a constant output that give each other.
    whole = np.block([[a, from_w], [out, np.array([[out_w - 1.0]])]])
    rest = np.linalg.solve(whole, -np.vstack([from_r, [[out_r]]])).ravel()
    rest_answer = float((level @ rest[:n])[0]) + gd * float(rest[-1])
    return _Interval(at, output, answered, state, rest, rest_answer)


def _delayed_peak(controller: Any, plant: Any, delay: float, horizon: float, finer: int) -> float:
    """The peak of ``|u|`` for a unit step, the plant's input ``delay`` behind ``u``."""
    at, output, _, state, rest, _ = loop = _interval(controller, plant, delay, finer)
    nodes, n = at.size, state.shape[0]
    known = loop.begin()
    peak, largest = 0.0, np.abs(rest[:n])
    begun, computed = 0.0, 0
    while begun <= horizon:
        computed += nodes
        if computed > MAX_SAMPLES:
            msg = f"more than {MAX_SAMPLES} samples"
            raise UnresolvedError(msg)
        with np.errstate(over="ignore", invalid="ignore"):  # a loop that grows is caught below
            said = output @ known
            after = state @ known
        if not (np.all(np.isfinite(said)) and np.all(np.isfinite(after))):
            return math.inf
        peak = max(peak, float(np.max(np.abs(said[begun + at <= horizon]), initial=0.0)))
        largest = np.maximum(largest, np.abs(after))
        if np.max(np.abs(said - rest[-1])) <= AT_REST * peak and np.all(
            np.abs(after - rest[:n]) <= AT_REST * largest
        ):
            break
        known[:nodes] = said
        known[nodes : nodes + n] = after
        begun += delay
    return peak


def _delayed_settling(
    controller: Any, plant: Any, delay: float, horizon: float, finer: int
) -> tuple[float, float]:
    """The settling time and the overshoot of one walk; both NaN where it does not settle."""
    loop = _interval(controller, plant, delay, finer)
    nodes, n = loop.at.size, loop.after.shape[0]
    if (math.floor(horizon / delay) + 1.0) * nodes > MAX_SAMPLES:
        msg = f"more than {MAX_SAMPLES} samples"
        raise UnresolvedError(msg)
    final, band = loop.rest_answer, SETTLED_WITHIN * abs(loop.rest_answer)
    side = math.copysign(1.0, final)
    known = loop.begin()
    settled, top, inside = 0.0, 0.0, False
    begun = 0.0
    while begun <= horizon:
        with np.errstate(over="ignore", invalid="ignore"):  # a loop that grows is caught below
            answered = (loop.answered @ known)[begun + loop.at <= horizon]
            said, after = loop.said @ known, loop.after @ known
        if not (np.all(np.isfinite(said)) and np.all(np.isfinite(after))):
            return math.nan, math.nan
        top = max(top, float(np.max(side * answered)))
        off = np.abs(answered - final)
        outside = np.nonzero(off >= band)[0]
        inside = not outside.size or int(outside[-1]) < off.size - 1
        if outside.size:
            k = int(outside[-1])
            settled = begun + float(loop.at[k])
            if inside:  # where the straight line between the two samples meets the band
                share = float((off[k] - band) / (off[k] - off[k + 1]))
                settled += share * float(loop.at[k + 1] - loop.at[k])
        known[:nodes] = said
        known[nodes : nodes + n] = after
        begun += delay
    if not inside:
        return math.nan, math.nan
    return settled, 100.0 * max(top / abs(final) - 1.0, 0.0)


def delayed_settling(
    controller: Any, plant: Any, delay: float, horizon: float
) -> tuple[float, float]:
    """The 2 % settling time in s and the overshoot in percent, for a unit step of the reference.

    The settling time is when the plant's output comes within the band around its final value for
    the last time in ``[0, horizon]``. Both are NaN where it is outside the band at the horizon's
    end, or grows past every number. ``delay`` is the plant's input delay in s, above zero.

    Raises:
        UnresolvedSettlingError: the samples allowed cannot follow the output, or two readings on
            ever finer steps do not come to agree within them.
    """

    def agree(last: tuple[float, float], now: tuple[float, float]) -> bool:
        if math.isnan(last[0]) or math.isnan(now[0]):
            return math.isnan(last[0]) and math.isnan(now[0])
        return abs(now[0] - last[0]) <= TOLERANCE * now[0] and abs(
            now[1] - last[1]
        ) <= TOLERANCE * max(now[1], SMALL_OVERSHOOT)

    finer = 1
    try:
        last = _delayed_settling(controller, plant, delay, horizon, finer)
        while True:
            finer *= 2
            now = _delayed_settling(controller, plant, delay, horizon, finer)
            if agree(last, now):
                return now
            last = now
    except UnresolvedError as exc:
        raise UnresolvedSettlingError(*exc.args) from exc


def step_peak(controller: Any, plant: Any, delay: float, horizon: float) -> float:
    """The largest ``|u|`` in ``[0, horizon]`` for a unit step of the reference.

    ``controller`` and ``plant`` are python-control transfer functions, ``delay`` the plant's
    input delay in s. Infinite where the output grows past every number.

    Raises:
        UnresolvedPeakError: the samples allowed cannot follow the output, or two readings on
            ever finer steps do not come to agree within them.
    """
    if delay > 0:
        read: Callable[[int], float] = lambda finer: _delayed_peak(  # noqa: E731
            controller, plant, delay, horizon, finer
        )
    else:
        closed = controller.feedback(plant)
        read = lambda finer: _direct_peak(closed, horizon, SAMPLES_PER_MODE * finer)  # noqa: E731
    finer = 1
    try:
        last = read(finer)
        while math.isfinite(last):
            finer *= 2
            now = read(finer)
            if math.isfinite(now) and abs(now - last) <= TOLERANCE * now:
                return max(now, last)
            last = now
    except UnresolvedError as exc:
        raise UnresolvedPeakError(*exc.args) from exc
    return math.inf


__all__ = [
    "TOLERANCE",
    "UnresolvedPeakError",
    "UnresolvedSettlingError",
    "delayed_settling",
    "step_peak",
]
