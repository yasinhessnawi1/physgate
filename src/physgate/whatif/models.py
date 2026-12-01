"""The closed register of code models a recorded simulation may be run again with.

A model here is harness code, written once and read by a person; it is never a role's script
and never taken from a record. Each one states the shape of record it computes (axis, traces,
input names), the parameters it reads, the domain it holds for, and its solver. A record that
fits no model, or more than one, is refused: there is nothing to run it again with.

**The one model today, ``transfer_function_step.v1``.** The response of a single-input,
single-output linear time-invariant system, at rest before the first recorded time, to a step
of constant size applied at that time:

    G(s) = (b_0 + b_1 s + ... + b_m s^m) / (a_0 + a_1 s + ... + a_n s^n)

A record fits when its axis is time, it has exactly one trace, and its inputs are ``step``
(the step's size), ``numerator_s0`` to ``numerator_s<m>`` and ``denominator_s0`` to
``denominator_s<n>`` (the coefficient of each power of ``s``, none left out), with
1 <= n <= :data:`MAX_ORDER` and m <= n, and nothing else but an optional ``seed``, which the
model does not read. Units are held, not assumed, and the coefficients may be the physical
ones (a stiffness, a damping, a mass): the time axis converts to ``s``; ``denominator_s<k>``
over the unit of ``denominator_s0`` converts to ``s**k``; and ``numerator_s<k>`` times the
step's unit, over the trace's unit and the unit of ``denominator_s0``, converts to ``s**k``. So
the response comes out in the trace's own unit, and a coefficient in a unit of another kind is
refused by name.

**Its domain.** Every coefficient, counted in those units, and the step at most
:data:`MAX_MAGNITUDE` in size; the leading denominator coefficient at least :data:`MIN_LEADING`
in size (zero is another system, of a lower order); every time on the axis at most
:data:`MAX_TIME` seconds in size, and strictly increasing once in seconds; no more than
:data:`MAX_SUBSTEPS` solver steps over the recorded axis; a response that stays within
:data:`MAX_RESPONSE`. An unstable system is inside the domain while its response stays there.

**Its solver, ``rk4_fixed_substeps.v1``.** The system in controllable canonical form, divided
through by the leading coefficient, integrated by the classical fourth-order Runge-Kutta
method. Each recorded interval is cut into equal substeps, the fewest for which the substep
times ``1 + max |a_k / a_n|`` (Cauchy's bound on the size of every pole) is at most
:data:`SUBSTEP_BOUND`. It uses addition, subtraction, multiplication and division of doubles
only, in one fixed order, so the same inputs give the same bytes wherever IEEE doubles do: no
exponential, root or trigonometric function of a maths library takes part. Its error grows
with what is recorded: about ``SUBSTEP_BOUND**4 / 120`` (1.3e-9) for each unit of a pole's size
times the time recorded, where the response does not decay. So a long record of a lightly
damped or growing response can lie past the tolerance below, and is then refused at its base
case rather than run.

**The tolerance a base case is held to.** :data:`TOLERANCE`, 1e-6 of the trace's largest
magnitude (the larger of the recorded and the recomputed), on every sample. It is relative to
the trace's scale and not to each sample, since a ratio per sample fails wherever the trace
crosses zero. Measured: against the closed form of an underdamped second-order system the
solver's largest difference is 9.1e-13 of the scale, and against an independent fixed-step
integration of a third-order loop 1.1e-13 (one run each, the fixtures of this package's rows,
which hold both below 1e-9), so 1e-6 leaves the solver more than three orders of margin and
is three orders below the three significant figures a reported value is held to its record
with. A record made by a coarser integration than that is refused, not matched loosely.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from physgate.gate import units
from physgate.series.record import Input, Record
from physgate.whatif.exceptions import (
    NO_CODE_MODEL,
    NOT_THE_UNIT,
    OUTSIDE_THE_DOMAIN,
    WhatIfRefusedError,
)

#: The largest relative difference, on the trace's scale, a base case may show.
TOLERANCE: Final = 1e-6
#: The highest order of denominator the step model takes.
MAX_ORDER: Final = 8
#: The largest size of a coefficient or of the step, in the model's units.
MAX_MAGNITUDE: Final = 1e12
#: The smallest size of the leading denominator coefficient, in the model's units.
MIN_LEADING: Final = 1e-12
#: The largest substep, as a fraction of the reciprocal of the bound on the poles.
SUBSTEP_BOUND: Final = 0.02
#: The most solver steps one run may take over the whole recorded axis.
MAX_SUBSTEPS: Final = 2_000_000
#: The largest size of a time on the axis, in seconds (some 31 700 years). The bound is on
#: the axis because every later number is made from it: with the sizes above, a time within
#: it times the bound on the poles stays a finite double, so the count of solver steps is a
#: number and the run is then refused by :data:`MAX_SUBSTEPS`, never by an overflow.
MAX_TIME: Final = 1e12
#: The largest size a response may reach.
MAX_RESPONSE: Final = 1e150

#: An input the role is told to record with every run. No model here reads it.
SEED: Final = "seed"

_COEFFICIENT = re.compile(r"^(numerator|denominator)_s(0|[1-9][0-9]?)$")


class Model(Protocol):
    """One code model of the register."""

    name: str
    solver: str

    def misfit(self, record: Record) -> str | None:
        """Why ``record`` is not a run of this model, or None when its shape is this model's."""

    def parameters(self, record: Record) -> tuple[str, ...]:
        """The inputs of ``record`` this model reads, each of which may be changed."""

    def settings(self) -> dict[str, Input]:
        """The solver's settings, each a value with its unit."""

    def run(self, record: Record, inputs: Mapping[str, Input]) -> tuple[tuple[float, ...], ...]:
        """The traces of ``record``, in its units, computed from ``inputs`` on its x axis."""


def refusal_text(exc: Exception) -> str:
    """Why the unit registry refused, as text; its own formatter cannot always say."""
    if isinstance(exc, units.UnitRefusedError):
        return str(exc)
    try:
        return units.pint_message(exc)
    except Exception:  # noqa: BLE001 - the formatter fails on some of pint's own errors
        return f"the unit registry refused it ({type(exc).__name__})"


def _brought(  # noqa: PLR0913 - one quantity, what it is scaled by, and how to name it
    name: str,
    value: float | int,
    unit: str,
    wanted: str,
    target: str,
    *,
    times: Sequence[str] = (),
    over: Sequence[str] = (),
) -> float:
    """``value`` in ``unit``, times and over one of each unit given, as a number of ``target``.

    Everything the unit registry does for the model happens here, so whatever it raises (an
    unknown unit, another kind, an offset unit in a product) is a refusal that names the
    input, never an error of the program.
    """
    try:
        quantity = units.parse(value, unit)
        for factor in times:
            quantity = quantity * units.parse(1, factor)
        for divisor in over:
            quantity = quantity / units.parse(1, divisor)
        return float(quantity.to(target).magnitude)
    except Exception as exc:  # noqa: BLE001 - pint raises several unrelated types
        msg = f"{name} is in {unit!r}, which is not {wanted}: {refusal_text(exc)}"
        raise WhatIfRefusedError(NOT_THE_UNIT, msg, name=name, unit=unit) from None


def _power_of_seconds(power: int) -> str:
    return "dimensionless" if power == 0 else f"s**{power}"


@dataclass(frozen=True)
class _System:
    """A step run in the model's units: normalised coefficients, the step, the times in s."""

    alpha: tuple[float, ...]
    beta: tuple[float, ...]
    step: float
    times: tuple[float, ...]


class TransferFunctionStep:
    """The step response of a linear time-invariant system from rest (see the module)."""

    name = "transfer_function_step.v1"
    solver = "rk4_fixed_substeps.v1"

    def _orders(self, names: Sequence[str]) -> tuple[int, int] | str:
        """The numerator's and the denominator's order, or why the inputs are not this model's."""
        found: dict[str, set[int]] = {"numerator": set(), "denominator": set()}
        for name in names:
            if name in ("step", SEED):
                continue
            matched = _COEFFICIENT.fullmatch(name)
            if matched is None:
                return f"the input {name!r} is not one the model reads"
            found[matched.group(1)].add(int(matched.group(2)))
        if "step" not in names:
            return "the inputs name no step"
        for part, powers in found.items():
            if not powers:
                return f"the inputs name no {part}_s0"
            if powers != set(range(max(powers) + 1)):
                missing = min(set(range(max(powers) + 1)) - powers)
                return f"the inputs leave out {part}_s{missing}"
        m, n = max(found["numerator"]), max(found["denominator"])
        if not 1 <= n <= MAX_ORDER:
            return f"the denominator's order is from 1 to {MAX_ORDER}, not {n}"
        if m > n:
            return "the numerator's order is higher than the denominator's"
        return m, n

    def misfit(self, record: Record) -> str | None:
        """Why ``record`` is not a step run of this model, or None when its shape is."""
        if record.axis != "time":
            return "the axis is not time"
        if len(record.traces) != 1:
            return f"the record has {len(record.traces)} traces, and the model computes one"
        orders = self._orders(sorted(record.inputs))
        return orders if isinstance(orders, str) else None

    def parameters(self, record: Record) -> tuple[str, ...]:
        """Every input of ``record`` but the seed."""
        return tuple(name for name in sorted(record.inputs) if name != SEED)

    def settings(self) -> dict[str, Input]:
        """The substep bound the solver cuts each recorded interval by."""
        return {"substep_bound": Input(value=SUBSTEP_BOUND, unit="dimensionless")}

    def _system(self, record: Record, inputs: Mapping[str, Input]) -> _System:
        orders = self._orders(sorted(inputs))
        if isinstance(orders, str):
            raise WhatIfRefusedError(NO_CODE_MODEL, orders, model=self.name)
        m, n = orders
        trace = record.traces[0]
        step = inputs["step"]
        lowest = inputs["denominator_s0"].unit
        a = []
        for k in range(n + 1):
            name, target, given = (
                f"denominator_s{k}",
                _power_of_seconds(k),
                inputs[f"denominator_s{k}"],
            )
            wanted = f"{lowest} times {target}"
            a.append(_brought(name, given.value, given.unit, wanted, target, over=(lowest,)))
        b = []
        for k in range(m + 1):
            name, target, given = f"numerator_s{k}", _power_of_seconds(k), inputs[f"numerator_s{k}"]
            wanted = f"{trace.unit} per {step.unit}, times {lowest}, times {target}"
            b.append(
                _brought(
                    name,
                    given.value,
                    given.unit,
                    wanted,
                    target,
                    times=(step.unit,),
                    over=(trace.unit, lowest),
                )
            )
        size = float(step.value)
        for name, value in (
            [("step", size)]
            + [(f"denominator_s{k}", v) for k, v in enumerate(a)]
            + [(f"numerator_s{k}", v) for k, v in enumerate(b)]
        ):
            if not math.isfinite(value) or abs(value) > MAX_MAGNITUDE:
                msg = f"{name} is at most {MAX_MAGNITUDE:g} in size in the model's units"
                raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg, name=name)
        if abs(a[n]) < MIN_LEADING:
            msg = (
                f"denominator_s{n}, the leading coefficient, is at least {MIN_LEADING:g} in size "
                "in the model's units: with it zero the system is another one, of a lower order"
            )
            raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg, name=f"denominator_s{n}")
        axis = record.x
        second = _brought(axis.name, 1, axis.unit, "a time", "s")
        times = tuple(t * second for t in axis.values)
        if any(not math.isfinite(t) or abs(t) > MAX_TIME for t in times):
            msg = (
                f"every time on the axis is at most {MAX_TIME:g} s in size: past it the steps "
                "between two times are no longer numbers the solver can count"
            )
            raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg, name=axis.name)
        alpha = tuple(a[k] / a[n] for k in range(n))
        beta = tuple((b[k] if k <= m else 0.0) / a[n] for k in range(n + 1))
        return _System(alpha=alpha, beta=beta, step=size, times=times)

    def run(self, record: Record, inputs: Mapping[str, Input]) -> tuple[tuple[float, ...], ...]:
        """The one trace of ``record``, in its unit, computed from ``inputs`` on its times.

        Raises:
            WhatIfRefusedError: a unit is not of the kind the model needs, or a parameter or
                the response lies outside the model's domain.
        """
        system = self._system(record, inputs)
        return (_step_response(system),)


def _step_response(system: _System) -> tuple[float, ...]:
    """The response at each time, by the solver the module describes."""
    alpha, beta, u, times = system.alpha, system.beta, system.step, system.times
    n = len(alpha)
    pole_bound = 1.0 + max(abs(value) for value in alpha)
    read = tuple(beta[k] - alpha[k] * beta[n] for k in range(n))
    direct = beta[n] * u

    def rate(x: Sequence[float]) -> list[float]:
        last = u
        for k in range(n):
            last -= alpha[k] * x[k]
        return [*x[1:], last]

    def output(x: Sequence[float]) -> float:
        value = direct
        for k in range(n):
            value += read[k] * x[k]
        if not math.isfinite(value) or abs(value) > MAX_RESPONSE:
            msg = f"the response leaves {MAX_RESPONSE:g} in size before the axis ends"
            raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
        return value

    intervals = [later - earlier for earlier, later in zip(times, times[1:], strict=False)]
    wanted = [interval * pole_bound / SUBSTEP_BOUND for interval in intervals]
    if any(not math.isfinite(steps) or steps <= 0 for steps in wanted):
        # Two times a double cannot tell apart once in seconds, or a product past a double.
        msg = (
            "the steps between two recorded times cannot be counted: the times are not "
            "strictly increasing in seconds, or the poles are too fast for the axis"
        )
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
    cuts_of = [max(1, math.ceil(steps)) for steps in wanted]
    if sum(cuts_of) > MAX_SUBSTEPS:
        msg = (
            f"the run needs more than {MAX_SUBSTEPS} solver steps over the recorded axis "
            f"({sum(cuts_of)}): its poles are too fast for the length recorded"
        )
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
    state = [0.0] * n
    found = [output(state)]
    for interval, cuts in zip(intervals, cuts_of, strict=True):
        h = interval / cuts
        for _ in range(cuts):
            k1 = rate(state)
            k2 = rate([x + h / 2 * k for x, k in zip(state, k1, strict=True)])
            k3 = rate([x + h / 2 * k for x, k in zip(state, k2, strict=True)])
            k4 = rate([x + h * k for x, k in zip(state, k3, strict=True)])
            state = [
                x + h / 6 * (p + 2 * q + 2 * r + s)
                for x, p, q, r, s in zip(state, k1, k2, k3, k4, strict=True)
            ]
        found.append(output(state))
    return tuple(found)


#: Every model a record may be run again with.
REGISTER: Final[tuple[Model, ...]] = (TransferFunctionStep(),)


def model_of(record: Record) -> Model:
    """The one model of the register ``record`` is a run of.

    Raises:
        WhatIfRefusedError: no model, or more than one, computes a record of this shape.
    """
    reasons = {model.name: model.misfit(record) for model in REGISTER}
    fitting = [model for model in REGISTER if reasons[model.name] is None]
    if len(fitting) == 1:
        return fitting[0]
    if fitting:
        names = ", ".join(model.name for model in fitting)
        msg = f"more than one code model computes a record of this shape ({names})"
        raise WhatIfRefusedError(NO_CODE_MODEL, msg, record=record.id)
    why = "; ".join(f"{name}: {reason}" for name, reason in reasons.items())
    msg = f"no code model computes this record, so there is nothing to run it again with ({why})"
    raise WhatIfRefusedError(NO_CODE_MODEL, msg, record=record.id)
