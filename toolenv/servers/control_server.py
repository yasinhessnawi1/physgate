"""A tool server for python-control: margins, step and frequency responses, poles and zeros.

Every system is given inline, as a transfer function or a state-space model, so the server
reads no file and writes none. Every quantity it answers is a value with its unit. It is a
working aid for exploring a design: nothing it answers stands behind a reported number, which
comes from a module script that ran the library and recorded its output.

Run on the tool environment's interpreter: ``python -I control_server.py``. It imports nothing
of the harness, and python-control only inside a tool, so the protocol needs no library.

**A sampled loop's margins** are found here and not by the library, whose search leaves out the
Nyquist frequency and can stop above the crossover: the loop is evaluated from far below any
crossover up to and at the Nyquist frequency, and each crossing is closed in on. A continuous
loop's are the library's. Beside both stands whether the closed loop is stable, from its poles.

**A step response's figures** are worked out on a grid of the server's own over the times given,
never on the caller's few samples, and only for a stable system: another has no steady state.
"""

from __future__ import annotations

import math
import os
import sys
import warnings
from collections.abc import Callable
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp_stdio import RefusedError, Server, quantity  # noqa: E402 - the line above finds it

#: Told to every answer's reader, so an answer is never mistaken for evidence.
NOTE = "A working aid: nothing here is evidence. Compute it in a module script and record it."

#: Said where poles lie on the boundary of stability, or where rounding hides on which side.
UNDECIDED = "on the boundary of stability, or too near it for these numbers to tell"
#: Said where one plus the loop has no direct gain left, so nothing follows from closing it.
NOT_DEFINED = "not defined: one plus the loop's direct gain is zero, so it cannot be closed"
#: The most a value of the loop may owe to rounding and still be read, as a share of itself: a
#: tenth of a degree of phase at the most.
TRUSTED = 1e-3
#: A loop surely smaller than this is read as nothing, however much of it rounding made, as at a
#: zero on the unit circle: a gain margin there would be beyond a thousand million.
NOTHING = 1e-9
#: The lowest frequency a sampled loop is evaluated at, as a share of its Nyquist frequency.
LOWEST = 1e-10
#: What is still this far from zero at a change of sign jumped there, and did not cross.
JUMP = 1e-2
#: Steps of the step figures' own grid: for each time constant of the fastest pole, and in all.
STEPS_PER_TIME_CONSTANT = 100
FEWEST_STEPS, MOST_STEPS = 2000, 50_000
#: Fewer steps than this for the fastest pole's time constant, and the answer says so.
COARSE = 5

_NUMBER = {"type": "number"}
_POLYNOMIAL = {"type": "array", "items": _NUMBER, "minItems": 1, "maxItems": 30}
_MATRIX = {
    "type": "array",
    "items": {"type": "array", "items": _NUMBER, "maxItems": 20},
    "maxItems": 20,
}


def _quantity_schema(unit: list[str], items: int | None, what: str) -> dict[str, Any]:
    value: dict[str, Any] = (
        {"type": "number", "minimum": 0}
        if items is None
        else {
            "type": "array",
            "items": {"type": "number", "minimum": 0},
            "minItems": 1,
            "maxItems": items,
        }
    )
    return {
        "type": "object",
        "description": what,
        "additionalProperties": False,
        "required": ["value", "unit"],
        "properties": {"value": value, "unit": {"type": "string", "enum": unit, "maxLength": 8}},
    }


SYSTEM = {
    "type": "object",
    "description": (
        "A linear time-invariant system, given as exactly one of transfer_function or "
        "state_space. Time is in s; frequencies are in rad/s. With sample_time it is sampled, "
        "and its polynomials are in z."
    ),
    "additionalProperties": False,
    "properties": {
        "transfer_function": {
            "type": "object",
            "description": "Coefficients in descending powers of s (or z).",
            "additionalProperties": False,
            "required": ["numerator", "denominator"],
            "properties": {"numerator": _POLYNOMIAL, "denominator": _POLYNOMIAL},
        },
        "state_space": {
            "type": "object",
            "description": "The matrices A, B, C and D, each a list of rows.",
            "additionalProperties": False,
            "required": ["A", "B", "C", "D"],
            "properties": {"A": _MATRIX, "B": _MATRIX, "C": _MATRIX, "D": _MATRIX},
        },
        "sample_time": _quantity_schema(["s"], None, "The sample period of a sampled system."),
    },
}
OMEGA = _quantity_schema(["rad/s", "Hz"], 2000, "The frequencies to evaluate at.")
TIMES = _quantity_schema(["s"], 2000, "The times to evaluate at, increasing from 0.")


def _object(required: list[str], **properties: Any) -> dict[str, Any]:  # noqa: ANN401 - schemas
    return {
        "type": "object",
        "additionalProperties": False,
        "required": required,
        "properties": properties,
    }


def _floats(values: Any) -> list[float | None]:  # noqa: ANN401 - an array of the library's
    return [float(v) if math.isfinite(float(v)) else None for v in values]


def _system(arguments: dict[str, Any], *, siso: bool = True) -> Any:  # noqa: ANN401 - a library system
    given = arguments["system"]
    forms = [form for form in ("transfer_function", "state_space") if form in given]
    if len(forms) != 1:
        raise RefusedError("the system is given as exactly one of transfer_function or state_space")
    sample = given.get("sample_time")
    dt: float = 0
    if sample is not None:
        if sample["value"] <= 0:
            raise RefusedError("a sample time is greater than zero")
        dt = float(sample["value"])
    # Judged before the library is imported: a refusal needs no library.
    os.environ.setdefault("MPLBACKEND", "Agg")
    import control

    if forms[0] == "transfer_function":
        tf = given["transfer_function"]
        if not any(tf["denominator"]):
            raise RefusedError("the denominator is zero")
        system = control.tf(tf["numerator"], tf["denominator"], dt)
    else:
        ss = given["state_space"]
        system = control.ss(ss["A"], ss["B"], ss["C"], ss["D"], dt)
    if siso and (system.ninputs != 1 or system.noutputs != 1):
        raise RefusedError("this tool takes a single-input, single-output system")
    return system


def _omega(given: dict[str, Any]) -> list[float]:
    scale = 2 * math.pi if given["unit"] == "Hz" else 1.0
    return [scale * w for w in given["value"]]


def _verdict(roots: Any, held: Callable[[Any], Any], *, sampled: bool) -> str:  # noqa: ANN401 - numpy arrays
    """Where a system with these poles stands: stable, unstable, or not to be told from them.

    ``held`` answers, for points of the plane, whether rounding is too small to move a pole
    through each. Where that holds all along the boundary, as many poles lie beyond it as were
    found there. Where it holds along a line further out, so do those found beyond that line.
    """
    import numpy as np

    roots = np.asarray(roots, dtype=complex)
    if not len(roots):
        return "stable"
    past = np.abs(roots) - 1 if sampled else roots.real

    def clear(line: float) -> bool:
        # Close about each pole, where the line comes nearest to it.
        beside = np.maximum(np.abs(past - line), 1e-12 * np.abs(roots))[:, None]
        steps = np.linspace(-20, 20, 41) * beside
        if sampled:
            points = (1 + line) * np.exp(1j * (np.angle(roots)[:, None] + steps))
        else:
            points = line + 1j * (roots.imag[:, None] + steps)
        return bool(np.all(held(points.ravel())))

    furthest = float(np.max(past))
    if furthest > 0:
        return "unstable" if any(clear(furthest * k) for k in (0, 0.25, 0.5, 0.75)) else UNDECIDED
    return "stable" if clear(0) else UNDECIDED


def _polynomial_stability(terms: list[Any], *, sampled: bool) -> str:
    """Where the roots of the sum of ``terms`` stand, each a polynomial's coefficients."""
    import numpy as np

    total, sizes = np.zeros(1), np.zeros(1)
    for term in terms:
        total, sizes = np.polyadd(total, term), np.polyadd(sizes, np.abs(term))
    rounding = 4 * len(sizes) * np.finfo(float).eps
    return _verdict(
        np.roots(total),
        lambda s: np.abs(np.polyval(total, s)) > rounding * np.polyval(sizes, np.abs(s)),
        sampled=sampled,
    )


def _matrix_stability(matrix: Any, sizes: Any, *, sampled: bool) -> str:  # noqa: ANN401 - numpy arrays
    """Where the eigenvalues of ``matrix`` stand, its entries worked out from ones of ``sizes``."""
    import numpy as np
    from scipy.linalg import matrix_balance

    if not len(matrix):
        return "stable"
    even, (scale, _) = matrix_balance(matrix, permute=False, separate=True)
    rounding = 4 * len(even) * np.finfo(float).eps * np.linalg.norm(sizes * scale / scale[:, None])
    unit = np.eye(len(even))
    return _verdict(
        np.linalg.eigvals(even),
        lambda s: np.linalg.svd(s[:, None, None] * unit - even, compute_uv=False)[:, -1] > rounding,
        sampled=sampled,
    )


def _given_polynomials(given: dict[str, Any]) -> list[Any]:
    """The numerator and denominator as given: the library drops the poles of a zero numerator."""
    import numpy as np

    parts = (given["transfer_function"][name] for name in ("numerator", "denominator"))
    return [np.trim_zeros(np.asarray(part, dtype=float), "f") for part in parts]


def _own_stability(system: Any, given: dict[str, Any]) -> str:  # noqa: ANN401 - a library system
    """Where the system itself stands, from the form it was given in."""
    import numpy as np

    if hasattr(system, "A"):
        return _matrix_stability(system.A, np.abs(system.A), sampled=bool(system.dt))
    return _polynomial_stability(_given_polynomials(given)[1:], sampled=bool(system.dt))


def _closed_stability(loop: Any, given: dict[str, Any]) -> str:  # noqa: ANN401 - a library system
    """Where the loop stands when closed by unity negative feedback.

    A state-space loop's poles are those of its closed state matrix: the coefficients of a
    polynomial of high order do not hold them.
    """
    import numpy as np

    tiny = 4 * np.finfo(float).eps
    if hasattr(loop, "A"):
        direct = float(loop.D[0, 0])
        if abs(1 + direct) <= tiny * (1 + abs(direct)):
            return NOT_DEFINED
        fed = loop.B @ loop.C / (1 + direct)
        # What rounding makes of one plus the direct gain, it makes of all that is fed back.
        lost = np.abs(fed) * (1 + abs(direct)) / abs(1 + direct)
        where = _matrix_stability(loop.A - fed, np.abs(loop.A) + lost, sampled=bool(loop.dt))
    else:
        num, den = _given_polynomials(given)
        if len(num) == len(den) and abs(num[0] + den[0]) <= tiny * (abs(num[0]) + abs(den[0])):
            return NOT_DEFINED
        where = _polynomial_stability([num, den], sampled=bool(loop.dt))
    return f"{where}, closed by unity negative feedback"


def _sampled_margins(num: Any, den: Any, dt: float) -> tuple[list[tuple[float, float]], ...]:  # noqa: ANN401 - coefficient arrays
    """A sampled loop's gain margins, phase margins and nearest pass of -1, each with its rad/s.

    Last, the ranges of frequency, in rad/s, where the loop could not be read: with several poles
    near ``z = 1`` rounding takes its value, and a margin that lies there is not found.
    """
    import numpy as np
    from scipy.optimize import brentq, minimize_scalar

    if not np.any(num):
        # Nothing comes round the loop: it crosses nothing, and stays one away from -1.
        return [], [], [(1.0, math.nan)], []

    def loop(angle: Any) -> tuple[Any, Any, Any]:  # noqa: ANN401 - a number or an array of them
        """The loop at ``exp(j angle)``, the share of it rounding may have made, and if it is read.

        Near a zero on the unit circle the share is large and the loop is nothing, which is known
        well enough. What the denominator loses is lost of any value, so that is never let pass.
        """
        z = np.exp(1j * np.asarray(angle, dtype=float))
        top, bottom = np.polyval(num, z), np.polyval(den, z)
        eps = 2 * np.finfo(float).eps
        with np.errstate(all="ignore"):
            below = eps * np.sum(np.abs(den)) / np.abs(bottom)
            lost = eps * np.sum(np.abs(num)) / np.abs(top) + below
            most = (np.abs(top) + eps * np.sum(np.abs(num))) / np.abs(bottom)
            return top / bottom, lost, (lost < TRUSTED) | ((below < TRUSTED) & (most < NOTHING))

    # Even in the logarithm from far below any crossover, even up to the Nyquist frequency, and
    # close about each root near the unit circle, where a resonance is narrower than both.
    near = [
        abs(np.angle(root)) + max(abs(1 - abs(root)), 1e-9) * np.linspace(-20, 20, 401)
        for polynomial in (num, den)
        for root in np.roots(polynomial)
    ]
    angles = np.concatenate(
        [np.geomspace(LOWEST * np.pi, np.pi, 20_001), np.linspace(0, np.pi, 5001), *near]
    )
    angles = np.unique(angles[(angles > 0) & (angles < np.pi)])
    values, lost, read = loop(angles)
    # The evaluated angles on either side of each run of unread ones.
    edges = np.concatenate([[0.0], angles[read], [math.pi]])
    places = np.concatenate([[0], np.nonzero(read)[0] + 1, [len(angles) + 1]])
    unread = [
        (float(edges[i]) / dt, float(edges[i + 1]) / dt) for i in np.nonzero(np.diff(places) > 1)[0]
    ]
    angles, values, lost = angles[read], values[read], lost[read]
    if not len(angles):
        raise RefusedError("rounding leaves nothing of the loop to be read at any frequency")

    def across(v: Any) -> Any:  # noqa: ANN401 - a number or an array of them
        """How far the loop is turned from the real axis. Where it is nothing, it has no turn."""
        size = np.abs(v)
        return np.where(size > 0, np.imag(v) / np.where(size > 0, size, 1), 1.0)

    def level(v: Any) -> Any:  # noqa: ANN401 - a number or an array of them
        return np.log(np.maximum(np.abs(v), np.finfo(float).tiny))

    def crossings(of: Callable[[Any], Any]) -> list[float]:
        """The angles where ``of`` passes through zero, and not where it jumps past it."""
        sizes = of(values)
        # A size within the rounding has no sign to go by.
        known = np.nonzero(np.abs(sizes) > lost)[0]
        turns = known[np.nonzero(np.diff(np.sign(sizes[known])))[0]]
        ends = known[np.nonzero(np.diff(np.sign(sizes[known])))[0] + 1]
        found = [
            float(brentq(lambda x: float(of(loop(x)[0])), angles[a], angles[b], xtol=1e-15))
            for a, b in zip(turns, ends, strict=True)
        ]
        return [at for at in found if abs(float(of(loop(at)[0]))) < JUMP and loop(at)[1] < TRUSTED]

    # Where the loop is real and negative: crossing the axis on the way, or at either end, where
    # it is always real.
    real = [*crossings(across)]
    real += [end for end in (0.0, math.pi) if float(loop(end)[1]) < TRUSTED]
    gains = [
        (1 / abs(complex(loop(at)[0])), at / dt)
        for at in sorted(real)
        if complex(loop(at)[0]).real < 0
    ]
    phases = [
        (math.degrees(np.angle(complex(loop(at)[0]))) % 360 - 180, at / dt)
        for at in crossings(level)
    ]
    k = int(np.argmin(np.abs(values + 1)))
    closer = minimize_scalar(
        lambda x: abs(complex(loop(x)[0]) + 1),
        bounds=(angles[max(k - 1, 0)], angles[min(k + 1, len(angles) - 1)]),
        method="bounded",
        options={"xatol": 1e-12},
    )
    nearest = min(
        (float(abs(values[k] + 1)), float(angles[k]) / dt), (float(closer.fun), closer.x / dt)
    )
    return gains, phases, [nearest], unread


def margins(arguments: dict[str, Any]) -> dict[str, Any]:
    """Gain, phase and stability margins of the loop as given, broken where they are claimed."""
    loop = _system(arguments)
    import control
    import numpy as np

    none = (math.inf, math.nan)
    with warnings.catch_warnings(record=True) as warned:
        warnings.simplefilter("always")
        polynomials = control.tf(loop)
        num, den = (np.atleast_1d(p[0][0]) for p in (polynomials.num, polynomials.den))
        if loop.dt:
            every, phases, nearest, unread = _sampled_margins(num, den, float(loop.dt))
            # None found is none there only where the whole loop was read.
            absent = (math.nan, math.nan) if unread else none
            gm, wpc = min(every, key=lambda found: abs(math.log(found[0])), default=absent)
            pm, wgc = min(phases, key=lambda found: abs(found[0]), default=absent)
            sm, wms = nearest[0]
        else:
            unread = []
            gm, pm, sm, wpc, wgc, wms = (float(x) for x in control.stability_margins(loop))
            all_found = control.stability_margins(loop, returnall=True)
            every = [(float(g), float(w)) for g, w in zip(all_found[0], all_found[3], strict=True)]
        closed = _closed_stability(loop, arguments["system"])
    scope = "smallest up to the Nyquist frequency" if loop.dt else "smallest interior minimum"
    partly: dict[str, str] = {}
    if unread:
        scope = "smallest of those found: there may be a smaller one in not_read_between"
        partly = {"note_scope": scope}
    return {
        "gain_margin": quantity(gm, "dimensionless", note_scale="a ratio, not dB", **partly),
        "phase_margin": quantity(pm, "deg", **partly),
        "stability_margin": quantity(sm, "dimensionless", note_scope=scope),
        "phase_crossover_frequency": quantity(wpc, "rad/s"),
        "gain_crossover_frequency": quantity(wgc, "rad/s"),
        "stability_margin_frequency": quantity(wms, "rad/s"),
        "every_gain_margin": [
            {"gain_margin": quantity(g, "dimensionless"), "frequency": quantity(w, "rad/s")}
            for g, w in every
        ],
        "closed_loop": closed,
        "not_read_between": [quantity(list(ends), "rad/s") for ends in unread[:20]],
        "library_warnings": _texts(warned),
        "note": NOTE,
    }


def _texts(warned: list[Any]) -> list[str]:
    """What the library warned of, each text once, printable and cut."""
    texts = ("".join(c if c.isprintable() else " " for c in str(w.message))[:300] for w in warned)
    return list(dict.fromkeys(texts))[:10]


#: Each of a step response's figures: the library's name for it, its unit (the output's, where
#: none is given) and its scope.
_FIGURES: dict[str, tuple[str, str | None, dict[str, str]]] = {
    "rise_time": ("RiseTime", "s", {"note_scope": "10 to 90 percent"}),
    "settling_time": ("SettlingTime", "s", {"note_scope": "within 2 percent"}),
    "overshoot": ("Overshoot", "percent", {}),
    "peak": ("Peak", None, {}),
    "peak_time": ("PeakTime", "s", {}),
}


def _step_figures(
    system: Any,  # noqa: ANN401 - a library system
    given: dict[str, Any],
    end: float,
) -> tuple[dict[str, float], float, str]:
    """The step figures up to ``end``, the time step they were worked out at, and what to know."""
    import control
    import numpy as np

    poles = control.poles(system)
    where = _own_stability(system, given)
    if where != "stable":
        return {}, math.nan, f"The system is {where}: no step figures are given for it."
    if system.dt:
        steps, coarse = round(end / system.dt), False
        if steps > MOST_STEPS * 10:
            return {}, math.nan, "The times given hold too many samples to work out the figures."
        grid = np.arange(steps + 1) * float(system.dt)
    else:
        fastest = max((abs(complex(p)) for p in poles), default=0.0)
        wanted = math.ceil(min(STEPS_PER_TIME_CONSTANT * fastest * end, MOST_STEPS))
        steps = max(wanted, FEWEST_STEPS)
        coarse = fastest * end / steps > 1 / COARSE
        grid = np.linspace(0, end, steps + 1)
    said = ""
    steady = float(np.real(system.dcgain()))
    try:
        info = {k: float(np.real(v)) for k, v in control.step_info(system, T=grid).items()}
    except IndexError:
        # The library looks for the first sample past 90 percent, and there is none.
        info = {}
        said = "The response does not reach 90 percent of its steady state within the times given."
    else:
        if math.isnan(info["SettlingTime"]):
            said = "The response does not settle within the times given: the figures are of those."
        if coarse:
            said += " The fastest pole is quicker than the figures' time step."
    return {**info, "SteadyStateValue": steady}, float(grid[1]), said.strip()


def step_response(arguments: dict[str, Any]) -> dict[str, Any]:
    """The unit step response of the system as given, and its step information."""
    system = _system(arguments)
    import control

    times = arguments["times"]["value"]
    if any(b <= a for a, b in zip(times, times[1:], strict=False)) or times[0] != 0:
        raise RefusedError("times increase strictly from 0")
    unit = arguments.get("output_unit", "dimensionless")
    response = control.step_response(system, T=times)
    figures, step, said = _step_figures(system, arguments["system"], float(times[-1]))
    return {
        "time": quantity(_floats(response.time), "s"),
        "output": quantity(_floats(response.outputs), unit),
        **{
            name: quantity(figures.get(key, math.nan), of or unit, **more)
            for name, (key, of, more) in _FIGURES.items()
        },
        "steady_state_value": quantity(figures.get("SteadyStateValue", math.nan), unit),
        "figures_time_step": quantity(step, "s"),
        "figures_note": said,
        "note": NOTE,
    }


def frequency_response(arguments: dict[str, Any]) -> dict[str, Any]:
    """Magnitude and phase of the system as given, on the frequencies given."""
    system = _system(arguments)
    import control
    import numpy

    # An array, never a list: python-control reads a list or tuple of exactly two
    # frequencies as the limits of a range of its own choosing, not as two frequencies.
    omega = numpy.asarray(_omega(arguments["omega"]), dtype=float)
    magnitude, phase, evaluated = control.frequency_response(system, omega)
    return {
        "omega": quantity(_floats(evaluated), "rad/s"),
        "magnitude": quantity(_floats(magnitude), "dimensionless", note_scale="a ratio, not dB"),
        "phase": quantity(_floats(phase), "rad", note_scope="wrapped to [-pi, pi]"),
        "note": NOTE,
    }


def poles_zeros(arguments: dict[str, Any]) -> dict[str, Any]:
    """The poles and transmission zeros of the system as given."""
    system = _system(arguments, siso=False)
    import control

    unit = "dimensionless" if system.dt else "rad/s"
    plane = "z-plane" if system.dt else "s-plane"

    def roots(values: Any) -> list[dict[str, Any]]:  # noqa: ANN401 - the library's array
        return [
            {"real": quantity(float(v.real), unit), "imaginary": quantity(float(v.imag), unit)}
            for v in values
        ]

    return {
        "poles": roots(control.poles(system)),
        "zeros": roots(control.zeros(system)),
        "plane": plane,
        "note": NOTE,
    }


TOOLS = {
    "margins": (
        "Gain margin (a ratio), phase margin (deg), stability margin and their frequencies "
        "(rad/s) of an open loop given inline, broken where the margins are claimed; every "
        "gain margin when there are several; whether the closed loop is stable, where these "
        "numbers can tell; and the frequencies where rounding hid a sampled loop. Of a loop that "
        "is not stable when closed, the margins do not say how far it is from trouble.",
        _object(["system"], system=SYSTEM),
        margins,
    ),
    "step_response": (
        "The unit step response of a system given inline, on the times given, with rise time "
        "(10-90 %), settling time (2 %), overshoot and peak, worked out on a finer grid over the "
        "same time; none of them for a system that is not stable.",
        _object(
            ["system", "times"],
            system=SYSTEM,
            times=TIMES,
            output_unit={"type": "string", "maxLength": 32, "description": "The output's unit."},
        ),
        step_response,
    ),
    "frequency_response": (
        "Magnitude (a ratio) and phase (rad, wrapped) of a system given inline, on the "
        "frequencies given.",
        _object(["system", "omega"], system=SYSTEM, omega=OMEGA),
        frequency_response,
    ),
    "poles_zeros": (
        "The poles and zeros of a system given inline.",
        _object(["system"], system=SYSTEM),
        poles_zeros,
    ),
}


if __name__ == "__main__":
    Server("control", "1", TOOLS).serve()
