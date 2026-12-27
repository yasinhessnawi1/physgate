"""Whether a loop with a delay is stable, shown without approximating the delay.

With ``L = C G = N / D`` the closed loop's poles are the zeros of ``p(s) = D(s) + N(s) e^(-s d)``.
There are endlessly many, and a Padé approximation moves the fast ones, so it can call an unstable
loop stable. The argument principle counts those in the right half plane exactly: as ``w`` runs
from 0 up without end, ``p(jw)`` turns by ``(n - 2 Z) pi / 2``, with ``n`` the degree of ``D`` and
``Z`` the number of unstable poles.

``p`` is followed up to the last frequency at which the loop's gain comes near one. Past it
``1 + L`` stays in the right half plane, and what is left of the turn is that of ``D`` alone, which
its roots give. A resonance can be narrower than the space between two frequencies of any even
grid, so the frequencies around each root of ``N`` and ``D`` are looked at too.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

#: A real or complex numpy array. Spelt as ``Any``, as in :mod:`.control`: the types are checked
#: where numpy is not installed.
type Floats = Any

#: The farthest ``p`` may turn between two frequencies, in rad, before one is put between them.
MAX_TURN = 0.5
#: How finely the delay's own turn is followed, in rad, and the most frequencies one count holds.
DELAY_TURN = 0.25
MAX_FREQUENCIES = 2**20
#: The gain that counts as near one: below it a loop is past its last crossover.
NEAR_ONE = 0.9
#: Where a root is looked at: this many times its distance to the imaginary axis off its own height.
AROUND = np.concatenate([[0.0], np.geomspace(0.1, 1e3, 33)])
#: How far the count may lie from a whole number.
WHOLE = 0.05
#: ``p`` this small beside its two terms is lost in rounding: a pole on the imaginary axis.
VANISHES = 1e-9
#: A pole whose real part is this small beside its size lies on the imaginary axis as far as
#: rounding can tell: an undamped mode that the controller cancels comes out on either side of it.
UNDAMPED = 1e-6


def poles_are_damped(poles: Floats) -> bool:
    """Whether every one of ``poles`` lies left of the imaginary axis by more than rounding."""
    return bool(np.all(np.real(poles) < -UNDAMPED * np.abs(poles)))


def _around(roots: Floats) -> Floats:
    """The frequencies at and around the height of each of ``roots``, those above zero."""
    offsets = np.concatenate([-AROUND, AROUND])
    near = np.abs(np.imag(roots))[:, None] + np.abs(np.real(roots))[:, None] * offsets
    return near[near > 0]


def unstable_poles(num: Floats, den: Floats, delay: float, frequencies: Floats) -> float | None:
    """How many closed-loop poles of ``num / den e^(-s delay)`` lie right of the imaginary axis.

    ``num`` and ``den`` are the loop's polynomials, highest power first, and ``frequencies`` a grid
    in rad/s that reaches past the last gain crossover. ``inf`` for a loop whose gain does not fall
    below one at high frequency, which a delay always makes unstable; ``None`` where the count
    cannot be made: a pole on the imaginary axis, or a turn that cannot be followed.
    """
    num = np.trim_zeros(np.asarray(num, dtype=float), "f")
    den = np.trim_zeros(np.asarray(den, dtype=float), "f")
    through = abs(num[0] / den[0]) if num.size == den.size else 0.0
    if through >= 1.0:
        return math.inf
    roots = np.roots(den)
    frequencies = np.union1d(frequencies, np.concatenate([_around(roots), _around(np.roots(num))]))

    def terms(w: Floats) -> tuple[Floats, Floats]:
        s = 1j * w
        return np.polyval(den, s), np.polyval(num, s) * np.exp(-s * delay)

    with np.errstate(over="ignore", invalid="ignore"):
        d, n = terms(frequencies)
        near_one = max(NEAR_ONE, (1.0 + through) / 2.0)
        above = np.nonzero(~(np.abs(n) < near_one * np.abs(d)))[0]
        last = min(int(above[-1]) + 1, frequencies.size - 1) if above.size else 0
        top = float(frequencies[last])
        turns = math.ceil(min(top * delay / DELAY_TURN, MAX_FREQUENCIES + 1.0)) + 1
        if turns > MAX_FREQUENCIES:
            return None
        w = np.union1d(np.linspace(0.0, top, turns + 1), frequencies[: last + 1])
        while True:
            d, n = terms(w)
            p = d + n
            if not np.all(np.isfinite(p)) or np.any(np.abs(p) <= VANISHES * (abs(d) + abs(n))):
                return None
            turned = np.angle(p[1:] / p[:-1])
            wide = np.nonzero(np.abs(turned) > MAX_TURN)[0]
            if not wide.size:
                break
            between = (w[wide] + w[wide + 1]) / 2.0
            finer = np.union1d(w, between)
            if finer.size == w.size or finer.size > MAX_FREQUENCIES:
                return None
            w = finer
        # Each root's own turn from ``top`` on: from the angle of j top - r to a quarter turn.
        angles = np.angle(1j * top - roots)
        angles = np.where(np.real(roots) > 0, np.mod(angles, 2.0 * math.pi), angles)
        left = np.sum(math.pi / 2.0 - angles) - np.angle(1.0 + n[-1] / d[-1])
        count = (roots.size * math.pi / 2.0 - float(np.sum(turned)) - float(left)) / math.pi
    if not math.isfinite(count) or abs(count - round(count)) > WHOLE:
        return None
    return float(round(count))


__all__ = ["poles_are_damped", "unstable_poles"]
