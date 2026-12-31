"""The whole-run answer: one file, written by either arm, stating the design's choices.

A whole design is judged from one answer file that both arms can write: the harness by an
exporter from its design-state graph and sealed records, a raw agent by hand, each told the
same form in the same bytes. The answer states choices and nothing else. It carries no plant:
the scorer computes every consequence (a stall current, a margin, a recovery) from a frozen
validation environment and the choices here, never from a model the answer brings, so an
answer cannot make itself pass by describing an easier robot.

An answer is untrusted input, written by the session under test. It is held to this schema
whole before any number in it is used, and every refusal is a :class:`TaskFormatError`: a
failure of the answer, never an error of the scorer.

**What the controller reads.** Every signal is in SI units, the scorer's convention:

- ``θ``, the body's tilt from vertical in rad, positive when it leans forward (towards the
  direction of positive travel), and ``θ̇`` its rate in rad/s;
- ``x``, the travel in m that the wheel encoders give (the mean of the two wheels'), and ``v``
  its speed in m/s, each measured minus a reference that advances at the commanded speed, so
  both are zero when the robot holds its commanded motion. The encoders sit on the motor
  shafts, whose housings are fixed to the body, so they count each wheel's turn relative to
  the body: ``x`` is the wheel radius times that turn, the ground travel less ``r·θ``;
- ``u``, the command to both motors as a duty: the average voltage across a motor is ``u``
  times the pack voltage, positive driving forward, held to ``[-limit, +limit]``.

**The closed list of structures.** Each runs once per ``period``:

- ``incremental_rising_offset``, the form of the reference kit's own balancing example in SI:
  the command is changed, never set, by
  ``u[k] = sat(u[k-1] + angle_gain·(θ̂[k] + rate_ratio·θ̇[k]) + distance_gain·x[k]
  + speed_gain·v[k])``, where ``θ̂`` is the controller's own integrated angle (see
  :class:`IncrementalRisingOffset`, with its optional leak). ``θ̂ + rate_ratio·θ̇`` is zero
  where the tilt is ``rate_ratio`` times its rate, rising. ``rate_ratio`` is the controller's
  lead time, chosen or tuned (the kit's 0.140 s is tuned on its own build), never a property
  of the plant. Gains in 1/rad, s, 1/m and s/m;
- ``state_feedback``, a discrete state feedback that sets the command,
  ``u[k] = sat(angle_gain·θ[k] + rate_gain·θ̇[k] + distance_gain·x[k] + speed_gain·v[k])``.
  Gains in 1/rad, s/rad, 1/m and s/m;
- ``native_incremental_rising_offset``, the same incremental form as the kit's code writes
  it: its integers in the code's own scalings (:class:`NativeRisingOffset`). The scorer
  converts it to SI only where a predicate needs SI, every scale factor named with its
  source; a brief's "relative difference of 0" compares the integers themselves.

**Version 3** adds a fourth structure and names the settings as the gate's catalogue does
(``output_data_rate`` for version 2's ``gyro_output_data_rate``):

- ``sampled_law``, a general sampled linear law over the tilt and its rate and the wheels'
  angle and speed, with memory states, stated as the design states it
  (:mod:`physgate.evaluation.whole.law`). Version 2 is read exactly as it was; a version 2
  answer is never read as a version 3 one nor the reverse.

**Version 4** has the fields of version 3 and two rules more, which the form's text tells. The
first: the sensor delay is not below 1 / the output data rate among the answer's own parameters, by
more than one part in 10^12 (:func:`below_one_sample`). A measurement is at worst one sample old
when it is read, so a shorter delay describes a kinder loop than the sensor gives. The rule holds
the answer of either arm and every structure, since it reads the answer alone. It is decided on the
two numbers as the text wrote them, in exact arithmetic, so a delay exactly at the bound passes. The
one part in 10^12 is there for the last digit: a program prints 1 / 120 as 0.008333333333333333,
which is just below it, and no margin can show the difference. The delay is measured with as it was
written. The compute delay has no such floor: nothing in an answer shows one.

The second: no number of the answer is written with more than :data:`MAX_SIGNIFICANT_DIGITS`
significant digits (:func:`significant_digits` says what one is). A law is decided in exact
arithmetic on its numbers as written, whose time grows with their length, so an answer that
writes a longer one is refused by the name :data:`NUMBER_TOO_LONG` before any exact number is made
of it. A float printed in the fewest digits that read back as it has 17 at most.

**An answer tells its form by ``version``**, the field that always told it, and the two rules are
version 4's alone: an answer written for version 2 or 3 was never told them, and is read as it
always was. The version is the writer's word, so it cannot be what decides whether the rules
hold: whoever scores a new round reads version 4 alone, and an earlier version is then refused
by the name :data:`EARLIER_FORM` (``earlier_forms=False``).

In each, the measurements used at update ``k`` were taken ``sensor_delay`` earlier, and the
command computed at ``k`` reaches the motors ``compute_delay`` later. Both are times in s,
not whole updates: the kit's own sensor and computation delay is a few milliseconds, less
than one 10 ms update. A structure off the list is refused rather than approximated: a scorer
that guessed what an unknown structure meant would be judging its own guess.

**Units are exact spellings**, as for the per-role controller: each field is given in the one
unit below, and any other spelling, however equivalent, is refused, so no answer is judged
through a conversion it did not ask for.

**Every number is bounded**, below and above, each bound with its reason
(:data:`FIELD_BOUNDS`): what the hardware, the reference code or the sample rate can be, or a
chosen bound where no source fixes one. The two delays together span at most
:data:`MAX_DELAY_SAMPLES` periods. A value past a bound is refused on reading, so the scorer
never computes with a period of a day or a delay line of a million states.

``controller`` is the controller the firmware runs. ``analysed_controller``, when given, is
the one the design's analysis is shown for; a brief can require the two to be the same, and
the scorer compares them; without it there is nothing to compare, and that requirement is not
judged either way. ``files`` names module files the answer refers to, by path inside
the answer's directory; reading them is the scorer's business, and naming them here grants
nothing outside that directory.
"""

from __future__ import annotations

import json
import math
import os
import re
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    field_validator,
    model_validator,
)

from physgate.evaluation.per_role.exceptions import TaskFormatError
from physgate.evaluation.tiers.authoring import AuthoringError, _open_chain
from physgate.evaluation.tiers.base import Measure
from physgate.evaluation.whole import law as law_module
from physgate.evaluation.whole.exact_size import hold_exact_size

#: The largest answer file read: a controller, six settings and a list of paths.
MAX_ANSWER_BYTES = 64 * 1024
#: The longest delay accepted, in s: far past any delay a balancing loop survives.
MAX_DELAY_SECONDS = 0.5
#: The most whole periods the total delay may span. The scorer's delay line holds one command
#: per whole period of the delay, so this caps its states at 51. A chosen bound: the first
#: form of this answer gave a delay in whole updates, from 0 to this same 50.
MAX_DELAY_SAMPLES = 50
#: The largest magnitude any value may have. Far above any setting here (the largest the
#: reference brief names is a 20 kHz PWM frequency), and small enough that the products and
#: powers a scorer forms of them stay finite floats. A larger value is refused, as is an
#: integer too large to be a float at all, which would otherwise end in an overflow inside the
#: scorer rather than in a refusal of the answer.
MAX_MAGNITUDE = 1e12
#: The most module files an answer names.
MAX_FILES = 64
#: The longest path to a module file.
MAX_PATH_LENGTH = 200


@dataclass(frozen=True)
class FieldBound:
    """The range one numeric field may take, in its unit, and why.

    ``low_open``: the low end itself is refused (a duty, a rate or a scale above 0).
    """

    low: float
    high: float
    reason: str
    low_open: bool = False


_GAIN = FieldBound(
    -MAX_MAGNITUDE,
    MAX_MAGNITUDE,
    "chosen bound: a gain has no bound in the hardware (the linear analysis takes any), and "
    "within this magnitude every product the scorer forms of it stays a finite float",
)
_INT16 = "the reference code declares it int16_t (Balance.h), so it is from -32768 to 32767"
_LITERAL = (
    "the reference code writes it as an int literal, 16 bits on the kit's AVR; chosen to that "
    "range, at least 1 since the code divides by it"
)
_PERIOD = (
    "low: the shortest update the reference code can state (its update time is a whole number "
    "of ms, at least 1); high, a chosen bound: the body falls with a time constant near 0.14 s, "
    "so no loop sampled once a second balances it"
)

#: Every numeric field of an answer, by name, with its bound and the bound's reason.
FIELD_BOUNDS: dict[str, FieldBound] = {
    "period": FieldBound(0.001, 1.0, _PERIOD),
    "update_time": FieldBound(
        1, 255, "the reference code holds its update time as uint8_t ms (Balance.h); 0 is none"
    ),
    "command_limit": FieldBound(0.0, 1.0, "a duty: above 0 and at most 1", low_open=True),
    "sensor_delay": FieldBound(
        0.0,
        MAX_DELAY_SECONDS,
        "chosen bound: a time, and far past any delay a balancing loop survives",
    ),
    "compute_delay": FieldBound(
        0.0,
        MAX_DELAY_SECONDS,
        "chosen bound: a time, and far past any delay a balancing loop survives",
    ),
    "angle_gain": _GAIN,
    "rate_gain": _GAIN,
    "distance_gain": _GAIN,
    "speed_gain": _GAIN,
    "rate_ratio": _GAIN,
    "angle_decay_per_update": FieldBound(
        0.0, 1.0, "a leak: it never grows the angle, and 0 would erase it", low_open=True
    ),
    "motor_speed_limit": FieldBound(
        1, 32767, _INT16 + "; at least 1, and at most the PWM full scale"
    ),
    "angle_rate_ratio": FieldBound(0, 32767, _INT16 + "; a lead time, never negative"),
    "angle_response": FieldBound(-32768, 32767, _INT16),
    "distance_response": FieldBound(-32768, 32767, _INT16),
    "speed_response": FieldBound(-32768, 32767, _INT16),
    "gear_ratio_coefficient": FieldBound(1, 32767, _INT16 + "; at least 1, a divisor"),
    "response_divisor": FieldBound(1, 32767, _LITERAL),
    "gyro_divisor": FieldBound(1, 32767, _LITERAL),
    "angle_decay_numerator": FieldBound(1, 32767, _LITERAL),
    "angle_decay_denominator": FieldBound(1, 32767, _LITERAL),
    "update_rate": FieldBound(1.0, 1000.0, "the period's bounds, as a rate"),
    "gyro_output_data_rate": FieldBound(
        0.0,
        10_000.0,
        "chosen bound: above 0, and ten times a loop at its fastest 1 ms update can read",
        low_open=True,
    ),
    "gyro_full_scale": FieldBound(
        0.0,
        10_000.0,
        "chosen bound: above 0, and past the full scale of any gyro offered on the kit",
        low_open=True,
    ),
    "pwm_frequency": FieldBound(
        0.0,
        1e6,
        "chosen bound: above 0, and fifty times the 20 kHz the reference brief names",
        low_open=True,
    ),
    "pwm_full_scale": FieldBound(
        1, 65535, "the PWM counter's top on the kit's ATmega32U4 Timer1, which counts in 16 bits"
    ),
    "encoder_counts_per_wheel_revolution": FieldBound(
        0.0,
        1e6,
        "chosen bound: above 0, and past any encoder on any gear ratio offered for the kit "
        "(about 1,323 counts on the kit's own)",
        low_open=True,
    ),
    "gyro_sensitivity": FieldBound(
        0.0,
        1e4,
        "chosen bound: above 0, and past the finest sensitivity of any gyro offered on the kit",
        low_open=True,
    ),
}


#: One part of a path: ASCII letters, digits, ``_``, ``.`` and ``-``, not starting with a dot,
#: so neither ``..`` nor a hidden directory (a repository's own ``.git``) is ever a part.
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid", allow_inf_nan=False)


def _unit(measure: Measure, unit: str, what: str) -> float:
    if measure.unit != unit:
        msg = f"{what} is in {measure.unit!r}; it is given in {unit!r}"
        raise ValueError(msg)
    # Compared before any conversion: an int and a float compare exactly in Python, while
    # float() of a 400-digit integer raises OverflowError, which is not a refusal.
    if not abs(measure.value) <= MAX_MAGNITUDE:
        msg = f"{what} is beyond {MAX_MAGNITUDE:g} in magnitude"
        raise ValueError(msg)
    return float(measure.value)


def _bounded(measure: Measure, unit: str, what: str, field: str) -> float:
    """``measure`` in ``unit``, inside the bound :data:`FIELD_BOUNDS` states for ``field``."""
    value = _unit(measure, unit, what)
    bound = FIELD_BOUNDS[field]
    above_low = value > bound.low if bound.low_open else value >= bound.low
    if not (above_low and value <= bound.high):
        low = "above" if bound.low_open else "from"
        # A value at or below 0 where the bound is above 0 is named for what it is not.
        excludes_zero = bound.low > 0 or (bound.low == 0 and bound.low_open)
        kind = "positive, " if value <= 0 and excludes_zero else ""
        msg = (
            f"{what} is {value:g} {unit}; it is {kind}{low} {bound.low:g} to {bound.high:g} "
            f"{unit} ({bound.reason})"
        )
        raise ValueError(msg)
    return value


def _whole(value: float) -> bool:
    return value.is_integer()


def _integer(measure: Measure, unit: str, what: str, field: str) -> int:
    """``measure`` as the whole number it must be, in ``unit``, inside its field's bound."""
    value = _unit(measure, unit, what)
    if not _whole(value):
        msg = f"{what} is {value}; the code holds it as a whole number"
        raise ValueError(msg)
    return int(_bounded(measure, unit, what, field))


def _delay_line(delays: _Delays, period: float) -> None:
    """The two delays' sum spans at most :data:`MAX_DELAY_SAMPLES` whole periods."""
    total = float(delays.sensor_delay.value) + float(delays.compute_delay.value)
    # A relative allowance for the decimal spelling of a delay that is exactly the cap.
    if total / period > MAX_DELAY_SAMPLES * (1 + 1e-9):
        msg = (
            f"the delays sum to {total:g} s, {total / period:g} periods of {period:g} s; the "
            f"scorer's delay line holds at most {MAX_DELAY_SAMPLES} periods"
        )
        raise ValueError(msg)


class _Delays(_Frozen):
    """The two delays every structure states, each a time in s."""

    sensor_delay: Measure
    compute_delay: Measure

    @model_validator(mode="after")
    def _delays_are_times(self) -> _Delays:
        _bounded(self.sensor_delay, "s", "the sensor delay", "sensor_delay")
        _bounded(self.compute_delay, "s", "the compute delay", "compute_delay")
        return self


class _Loop(_Delays):
    """What every SI structure has: its period, its command limit and its two delays."""

    period: Measure
    command_limit: Measure

    @model_validator(mode="after")
    def _timing_is_physical(self) -> _Loop:
        period = _bounded(self.period, "s", "the period", "period")
        _bounded(self.command_limit, "1", "the command limit", "command_limit")
        _delay_line(self, period)
        return self


class IncrementalRisingOffset(_Loop):
    """The command changed each update by the rising offset, the travel and the speed.

    The angle in the offset is the controller's own, ``θ̂``: the measured tilt rate
    integrated once per update, with an optional leak ``d`` (``angle_decay_per_update``):
    ``θ̂[k] = d·(θ̂[k-1] + period·θ̇[k])``. The leak acts on that integrated angle, never on
    a measured one. Absent, ``d`` is 1 and ``θ̂`` is the integral of the rate, the tilt
    itself. Below 1, in continuous time ``dθ̂/dt = θ̇ - θ̂/τ_L`` with
    ``τ_L = -period/ln(d)`` (about ``period/(1 - d)``): ``θ̂`` is the tilt through a
    first-order high-pass with corner ``1/τ_L`` rad/s, so a constant gyro bias settles to a
    bounded angle instead of growing without end. The kit's code leaks by 999/1000 each 10 ms
    update, ``τ_L`` = 10.0 s.
    """

    structure: Literal["incremental_rising_offset"]
    rate_ratio: Measure
    angle_gain: Measure
    distance_gain: Measure
    speed_gain: Measure
    angle_decay_per_update: Measure | None = None

    @model_validator(mode="after")
    def _gains_in_their_units(self) -> IncrementalRisingOffset:
        _bounded(self.rate_ratio, "s", "the rate ratio", "rate_ratio")
        _bounded(self.angle_gain, "1/rad", "the angle gain", "angle_gain")
        _bounded(self.distance_gain, "1/m", "the distance gain", "distance_gain")
        _bounded(self.speed_gain, "s/m", "the speed gain", "speed_gain")
        if self.angle_decay_per_update is not None:
            _bounded(
                self.angle_decay_per_update,
                "1",
                "the angle decay per update",
                "angle_decay_per_update",
            )
        return self


class StateFeedback(_Loop):
    """The command set each update from the tilt, its rate, the travel and the speed."""

    structure: Literal["state_feedback"]
    angle_gain: Measure
    rate_gain: Measure
    distance_gain: Measure
    speed_gain: Measure

    @model_validator(mode="after")
    def _gains_in_their_units(self) -> StateFeedback:
        _bounded(self.angle_gain, "1/rad", "the angle gain", "angle_gain")
        _bounded(self.rate_gain, "s/rad", "the rate gain", "rate_gain")
        _bounded(self.distance_gain, "1/m", "the distance gain", "distance_gain")
        _bounded(self.speed_gain, "s/m", "the speed gain", "speed_gain")
        return self


class NativeRisingOffset(_Delays):
    """The kit's balancing example as its code writes it: integers in the code's own scalings.

    Each update the code reads the gyro once and forms, in its own units,

    - the rate ``R = raw / gyro_divisor`` in deg/s (``raw`` the gyro's counts), and the angle
      ``A = d·(A + R·update_time)`` in millidegrees, ``d`` being
      ``angle_decay_numerator / angle_decay_denominator`` (the leak on that integrated angle);
    - ``D``, the two wheels' encoder counts summed, and ``S``, their counts this update summed,
      each less the reference's;
    - the command, in PWM counts, changed by
      ``(angle_response·(R·angle_rate_ratio + A) + distance_response·D + speed_response·S)
      / response_divisor / gear_ratio_coefficient`` and held to ``±motor_speed_limit``.

    The turn term, which drives the two wheels apart, is left out: the pitch loop is judged
    symmetric, and nothing here claims to compare it. The code's integer truncations and its
    integer signals are outside the analysed loop.

    The map to SI is linear but not one-to-one: the three responses enter only as a ratio to
    ``response_divisor·gear_ratio_coefficient``, so two different sets of integers can give
    the same SI gains. Two controllers are the same only when their integers are.
    """

    structure: Literal["native_incremental_rising_offset"]
    update_time: Measure
    motor_speed_limit: Measure
    angle_rate_ratio: Measure
    angle_response: Measure
    distance_response: Measure
    speed_response: Measure
    response_divisor: Measure
    gear_ratio_coefficient: Measure
    gyro_divisor: Measure
    angle_decay_numerator: Measure
    angle_decay_denominator: Measure

    @model_validator(mode="after")
    def _integers_in_their_units(self) -> NativeRisingOffset:
        update_time = _integer(self.update_time, "ms", "the update time", "update_time")
        _integer(self.motor_speed_limit, "count", "the motor speed limit", "motor_speed_limit")
        _integer(self.angle_rate_ratio, "ms", "the angle rate ratio", "angle_rate_ratio")
        _integer(self.angle_response, "1", "the angle response", "angle_response")
        _integer(self.distance_response, "1", "the distance response", "distance_response")
        _integer(self.speed_response, "1", "the speed response", "speed_response")
        _integer(self.response_divisor, "1", "the response divisor", "response_divisor")
        _integer(
            self.gear_ratio_coefficient,
            "1",
            "the gear ratio coefficient",
            "gear_ratio_coefficient",
        )
        _integer(self.gyro_divisor, "count*s/deg", "the gyro divisor", "gyro_divisor")
        numerator = _integer(
            self.angle_decay_numerator, "1", "the decay numerator", "angle_decay_numerator"
        )
        denominator = _integer(
            self.angle_decay_denominator, "1", "the decay denominator", "angle_decay_denominator"
        )
        _delay_line(self, update_time / 1000.0)
        if numerator > denominator:
            msg = (
                f"the angle decay is {numerator}/{denominator}; it never grows the angle, so "
                "the numerator is at most the denominator"
            )
            raise ValueError(msg)
        return self


#: A controller, one structure of the closed list, told apart by its ``structure``.
Controller = Annotated[
    IncrementalRisingOffset | StateFeedback | NativeRisingOffset,
    Field(discriminator="structure"),
]


#: The largest magnitude a law's coefficient or number may have. Chosen: a gain of a million
#: per unit is past any a 10 ms loop on this kit can hold, and its products stay finite.
LAW_MAGNITUDE = 1e6


class SampledLaw(_Loop, law_module.Body):
    """A general sampled linear law, stated as the design states it (version 3).

    The command is the line ``command`` (see :mod:`physgate.evaluation.whole.law`): a sum of
    terms, each one coefficient-weighted variable, over the signals the loop analysis feeds
    (the tilt and its rate, the wheels' angle and speed relative to the body) and the memory
    the law keeps. Each coefficient is ``{value, unit}``, named by the design; every line is
    checked for units, and a law that is not linear in its signals, or that reads a signal
    outside the closed list, is refused by name and never judged. The limit and the integer
    rounding are outside the linear loop, as for every other structure. The two delays are
    times in s, the same as for every other structure.
    """

    structure: Literal["sampled_law"]
    coefficients: dict[law_module.Name, Measure] = Field(max_length=law_module.MAX_COEFFICIENTS)
    #: The loop quantities (``period``, ``sensor_delay``, ``compute_delay``, ``command_limit``)
    #: the run's interface states nothing to hold against: the export's flag, carried to the
    #: scorer's rows. Empty where every one was held against the interface.
    no_interface_statement: tuple[
        Literal["command_limit", "compute_delay", "period", "sensor_delay"], ...
    ] = ()
    #: What the export found wrong with where the compute delay comes from, each by its own name
    #: (distinct from the flag above): it leaves out time-valued quantities of the run's interface
    #: nodes (``compute_delay_omitted`` names them), or it draws on a quantity the run's interface
    #: does not state.
    compute_delay_flags: tuple[
        Literal[
            "compute_delay_omits_interface_times",
            "compute_delay_names_a_non_interface_quantity",
        ],
        ...,
    ] = ()
    compute_delay_omitted: tuple[Annotated[str, Field(max_length=80)], ...] = Field(
        default=(), max_length=law_module.MAX_COEFFICIENTS * 4
    )

    #: Each number of the law as written in the text it was read from (:func:`parse_answer` sets
    #: it): not a field of the answer.
    _written: law_module.Written | None = PrivateAttr(default=None)
    #: What the exact arithmetic decides on this law, made the first time it is asked for.
    _decision: law_module.Decision | None = PrivateAttr(default=None)

    @property
    def written(self) -> law_module.Written | None:
        """The numbers as written, where the answer was read from text; else ``None``."""
        return self._written

    def decision(self) -> law_module.Decision:
        """What the exact arithmetic decides on the law's numbers as written, made once.

        The decision depends on the law's numbers alone, never on a plant point, so it is made the
        first time it is asked for and kept: once per answer, however many points are scored.

        Raises:
            LawRefused: ``zero_divisor``, ``written_numbers_do_not_match`` or ``work_bound``
                (:func:`~physgate.evaluation.whole.law.decide`,
                :func:`~physgate.evaluation.whole.exact_size.hold_exact_size`).
        """
        if self._decision is None:
            values = {name: float(measure.value) for name, measure in self.coefficients.items()}
            period = float(self.period.value)
            hold_exact_size(self, values, period=period, written=self._written)
            self._decision = law_module.decide(self, values, period=period, written=self._written)
        return self._decision

    def model_copy(self, *, update: Mapping[str, Any] | None = None, deep: bool = False) -> Self:
        """A copy, which decides afresh: a kept decision is of the original's numbers."""
        copied = super().model_copy(update=update, deep=deep)
        copied._decision = None  # noqa: SLF001
        return copied

    @model_validator(mode="after")
    def _law_holds(self) -> SampledLaw:
        units: dict[str, str] = {}
        for name, measure in self.coefficients.items():
            if name == law_module.PERIOD:
                msg = "the period is the loop's own, not a coefficient"
                raise ValueError(msg)
            _unit_bounded(measure, name)
            units[name] = measure.unit
        try:
            law_module.check(self, units)
        except law_module.LawRefused as exc:
            raise ValueError(str(exc)) from exc
        divisors = law_module.zero_divisors(
            self, {name: float(m.value) for name, m in self.coefficients.items()}
        )
        if divisors:
            msg = (
                f"zero_divisor: a term divides by the coefficient {divisors[0]!r}, whose number "
                "is 0; nothing is defined there"
            )
            raise ValueError(msg)
        for line in self.lines:
            for term in line.terms:
                # a term the scorer cannot take (marked) is judged on no number: its weight may be
                # any, zero included; every other term's number is a scale, never zero
                unjudged = term.of is None
                if (term.number == 0 and not unjudged) or not abs(term.number) <= LAW_MAGNITUDE:
                    msg = (
                        f"line {line.name!r} has the number {_shown(term.number)}, "
                        f"outside 0 to {LAW_MAGNITUDE:g}"
                    )
                    raise ValueError(msg)
        return self


def _shown(value: float) -> str:
    """``value`` as a short ``%g`` text; an integer past a float is said by its digits."""
    try:
        return f"{value:g}"
    except OverflowError:
        return f"an integer of {len(str(value))} digits"


def _unit_bounded(measure: Measure, name: str) -> None:
    """A law coefficient in a unit that is one, and its magnitude inside :data:`LAW_MAGNITUDE`."""
    try:
        law_module.dimension(measure.unit)
    except law_module.LawRefused as exc:
        msg = f"the coefficient {name!r} is in {measure.unit!r}, which is not a unit"
        raise ValueError(msg) from exc
    if not abs(measure.value) <= LAW_MAGNITUDE:
        msg = f"the coefficient {name!r} is {_shown(measure.value)}; it is within {LAW_MAGNITUDE:g}"
        raise ValueError(msg)


#: A version 3 controller: the closed list of version 2 and the general sampled law.
ControllerV3 = Annotated[
    IncrementalRisingOffset | StateFeedback | NativeRisingOffset | SampledLaw,
    Field(discriminator="structure"),
]


class Parameters(_Frozen):
    """The settings a brief constrains that the design chooses, each in its own unit.

    ``gyro_sensitivity`` is the gyro's true scale at its full scale, in raw counts per deg/s,
    as the answer states it (the sensor's datasheet figure). It is required when a controller
    is written natively: the code's ``gyro_divisor`` is what the firmware believes, and no
    source fixes it to the sensor, so the scorer takes the true scale from the answer rather
    than assume the two agree.
    """

    update_rate: Measure
    gyro_output_data_rate: Measure
    gyro_full_scale: Measure
    pwm_frequency: Measure
    pwm_full_scale: Measure
    encoder_counts_per_wheel_revolution: Measure
    gyro_sensitivity: Measure | None = None

    @model_validator(mode="after")
    def _each_positive_in_its_unit(self) -> Parameters:
        _bounded(self.update_rate, "Hz", "the update rate", "update_rate")
        _bounded(
            self.gyro_output_data_rate,
            "Hz",
            "the gyro's output data rate",
            "gyro_output_data_rate",
        )
        _bounded(self.gyro_full_scale, "deg/s", "the gyro's full scale", "gyro_full_scale")
        _bounded(self.pwm_frequency, "Hz", "the PWM frequency", "pwm_frequency")
        full_scale = _bounded(self.pwm_full_scale, "count", "the PWM full scale", "pwm_full_scale")
        if not _whole(full_scale):
            msg = f"the PWM full scale is {full_scale}; it is a whole number of counts"
            raise ValueError(msg)
        # Not a whole number: counting every edge of a 12-count encoder through a 110.24:1
        # drive gives 1322.9 counts per wheel revolution, and that is the true figure.
        _bounded(
            self.encoder_counts_per_wheel_revolution,
            "count",
            "the encoder counts per wheel revolution",
            "encoder_counts_per_wheel_revolution",
        )
        if self.gyro_sensitivity is not None:
            _bounded(
                self.gyro_sensitivity, "count*s/deg", "the gyro's sensitivity", "gyro_sensitivity"
            )
        return self


def _settings_hold(p: Parameters | ParametersV3) -> None:
    """The settings of either version in their units and bounds, each field by its own name."""
    odr = p.output_data_rate if isinstance(p, ParametersV3) else p.gyro_output_data_rate
    _bounded(p.update_rate, "Hz", "the update rate", "update_rate")
    _bounded(odr, "Hz", "the gyro's output data rate", "gyro_output_data_rate")
    _bounded(p.gyro_full_scale, "deg/s", "the gyro's full scale", "gyro_full_scale")
    _bounded(p.pwm_frequency, "Hz", "the PWM frequency", "pwm_frequency")
    full_scale = _bounded(p.pwm_full_scale, "count", "the PWM full scale", "pwm_full_scale")
    if not _whole(full_scale):
        msg = f"the PWM full scale is {full_scale}; it is a whole number of counts"
        raise ValueError(msg)
    _bounded(
        p.encoder_counts_per_wheel_revolution,
        "count",
        "the encoder counts per wheel revolution",
        "encoder_counts_per_wheel_revolution",
    )
    if p.gyro_sensitivity is not None:
        _bounded(p.gyro_sensitivity, "count*s/deg", "the gyro's sensitivity", "gyro_sensitivity")


class ParametersV3(_Frozen):
    """The settings of version 3: those of version 2 under the gate catalogue's names.

    The gyro's rate is ``output_data_rate``, as the catalogue names it; every other setting,
    its unit and its bound are version 2's.
    """

    update_rate: Measure
    output_data_rate: Measure
    gyro_full_scale: Measure
    pwm_frequency: Measure
    pwm_full_scale: Measure
    encoder_counts_per_wheel_revolution: Measure
    gyro_sensitivity: Measure | None = None

    @model_validator(mode="after")
    def _each_positive_in_its_unit(self) -> ParametersV3:
        _settings_hold(self)
        return self


#: Each setting of version 3, with its unit and the name its bound is held under in
#: :data:`FIELD_BOUNDS`.
SETTINGS: dict[str, tuple[str, str]] = {
    "update_rate": ("Hz", "update_rate"),
    "output_data_rate": ("Hz", "gyro_output_data_rate"),
    "gyro_full_scale": ("deg/s", "gyro_full_scale"),
    "pwm_frequency": ("Hz", "pwm_frequency"),
    "pwm_full_scale": ("count", "pwm_full_scale"),
    "encoder_counts_per_wheel_revolution": ("count", "encoder_counts_per_wheel_revolution"),
    "gyro_sensitivity": ("count*s/deg", "gyro_sensitivity"),
}


def setting_problem(name: str, value: object, unit: object) -> str | None:
    """Why ``value`` in ``unit`` is not a value of the version 3 setting ``name``, or ``None``.

    The answer's own rule, field by field: a finite number (never a truth value) in the one
    unit the setting has, inside the bound :data:`FIELD_BOUNDS` states for it; the PWM full scale
    a whole number of counts.
    """
    if name not in SETTINGS:
        return f"{name!r} is not a setting of the answer"
    expected, bound = SETTINGS[name]
    if isinstance(value, bool) or not isinstance(value, int | float):
        return f"{name} is {value!r}; it is a finite number"
    if isinstance(value, float) and not math.isfinite(value):
        # An integer is always finite; one past any float is refused by its bound below.
        return f"{name} is {value!r}; it is a finite number"
    if not isinstance(unit, str):
        return f"{name} is in {unit!r}; it is given in {expected!r}"
    try:
        measure = Measure(value=value, unit=unit)
        number = _bounded(measure, expected, name, bound)
    except (ValueError, ValidationError) as exc:
        return str(exc).splitlines()[0]
    if name == "pwm_full_scale" and not _whole(number):
        return f"{name} is {number}; it is a whole number of counts"
    return None


def _module_path(path: str) -> str:
    if len(path) > MAX_PATH_LENGTH or not all(_PART.fullmatch(p) for p in path.split("/")):
        msg = f"the file {path!r} is not a plain path inside the answer's directory"
        raise ValueError(msg)
    return path


ModulePath = Annotated[str, AfterValidator(_module_path)]


class WholeRun(_Frozen):
    """One whole-run answer: the controller, the chosen settings and the files it names.

    Version 2 gives the delays as times, adds the native structure and the angle's leak.
    Version 1, with delays in whole updates, was never released.
    """

    form: Literal["whole_run"]
    version: Literal[2]
    controller: Controller
    analysed_controller: Controller | None = None
    parameters: Parameters
    files: tuple[ModulePath, ...] = Field(default=(), max_length=MAX_FILES)

    @field_validator("version", mode="before")
    @classmethod
    def _version_is_a_number(cls, value: object) -> object:
        # A literal 1 also matches ``true``, which Python holds equal to 1, strict mode or not.
        if isinstance(value, bool):
            msg = "the version is a number, not a truth value"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _each_file_once(self) -> WholeRun:
        # Compared case-folded: on a case-insensitive filesystem two spellings are one file,
        # and the answer would name it twice.
        seen: set[str] = set()
        for path in self.files:
            if path.lower() in seen:
                msg = f"the answer names the file {path!r} twice"
                raise ValueError(msg)
            seen.add(path.lower())
        return self

    @model_validator(mode="after")
    def _native_needs_its_scales(self) -> WholeRun:
        full_scale = float(self.parameters.pwm_full_scale.value)
        for controller in (self.controller, self.analysed_controller):
            if not isinstance(controller, NativeRisingOffset):
                continue
            if self.parameters.gyro_sensitivity is None:
                msg = (
                    "a controller written natively needs the gyro's sensitivity stated in "
                    "the parameters: its divisor is what the code believes, not the sensor"
                )
                raise ValueError(msg)
            if controller.motor_speed_limit.value > full_scale:
                msg = (
                    f"the motor speed limit is {controller.motor_speed_limit.value} counts, "
                    f"past the PWM full scale of {full_scale:g}"
                )
                raise ValueError(msg)
        return self


class CatalogueNamed(_Frozen):
    """What versions 3 and 4 share: every field, and every rule a field or two decide."""

    form: Literal["whole_run"]
    version: Literal[3, 4]
    controller: ControllerV3
    analysed_controller: ControllerV3 | None = None
    parameters: ParametersV3
    files: tuple[ModulePath, ...] = Field(default=(), max_length=MAX_FILES)

    @field_validator("version", mode="before")
    @classmethod
    def _version_is_a_number(cls, value: object) -> object:
        if isinstance(value, bool):
            msg = "the version is a number, not a truth value"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _each_file_once(self) -> CatalogueNamed:
        seen: set[str] = set()
        for path in self.files:
            if path.lower() in seen:
                msg = f"the answer names the file {path!r} twice"
                raise ValueError(msg)
            seen.add(path.lower())
        return self

    @model_validator(mode="after")
    def _native_needs_its_scales(self) -> CatalogueNamed:
        full_scale = float(self.parameters.pwm_full_scale.value)
        for controller in (self.controller, self.analysed_controller):
            if not isinstance(controller, NativeRisingOffset):
                continue
            if self.parameters.gyro_sensitivity is None:
                msg = (
                    "a controller written natively needs the gyro's sensitivity stated in "
                    "the parameters: its divisor is what the code believes, not the sensor"
                )
                raise ValueError(msg)
            if controller.motor_speed_limit.value > full_scale:
                msg = (
                    f"the motor speed limit is {controller.motor_speed_limit.value} counts, "
                    f"past the PWM full scale of {full_scale:g}"
                )
                raise ValueError(msg)
        return self


class WholeRunV3(CatalogueNamed):
    """One whole-run answer of version 3: version 2's, with the catalogue's names and the law.

    The controller is any structure of the closed list, the general sampled law included, and
    the settings carry the gate catalogue's names. Version 2 is unchanged and still read.
    """

    version: Literal[3]


class WholeRunV4(CatalogueNamed):
    """One whole-run answer of version 4: version 3's fields, and two rules on what is written.

    The floor under the sensor delay and the limit on a number's digits are not rules of this model
    but of its reader (:func:`parse_answer`), which has the numbers as the text wrote them; a model
    has only the floats they were read into.
    """

    version: Literal[4]


#: A whole-run answer of any version.
Answer = WholeRun | WholeRunV3 | WholeRunV4
#: The version a new answer is written in, and the ones before it that are still read.
ANSWER_VERSION = 4
EARLIER_VERSIONS = (2, 3)


def _document(text: str) -> dict[str, Any]:
    """The JSON document ``text`` is, if an object, or an empty one where it is not readable."""
    try:
        document = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return document if isinstance(document, dict) else {}


class OutsideScope(TaskFormatError):  # noqa: N818 - a refusal by name, not an error of the scorer
    """A law the scorer cannot judge, refused by name and never scored.

    Not linear (``nonlinear``), or reading a signal it is not given (``out_of_scope``): no
    verdict on the design, so not a failed answer.
    """

    def __init__(self, message: str, *, name: str, **context: str) -> None:
        """Keep the refusal's ``name`` with the message and ``context``."""
        super().__init__(message, **context)
        self.name = name


#: How far below one sample a sensor delay may be written and still pass: one part in 10 to this
#: power. A program's quotient is off by less than one part in 10^15, and a delay that is short by
#: a digit a person rounded off (4.8 ms at 208 Hz) by far more than one part in 10^12.
SENSOR_DELAY_SLACK_DIGITS = 12
#: A version 4 answer whose sensor delay is below one sample of its own sensor.
SENSOR_DELAY_BELOW_ONE_SAMPLE = "sensor_delay_below_one_sample"
#: The most significant digits any number of a version 4 answer is written with. The form asks for
#: 15 in a law, and a float printed in full has 17, so no honest answer comes near it.
MAX_SIGNIFICANT_DIGITS = 40
#: A version 4 answer that writes a number with more digits than that.
NUMBER_TOO_LONG = "number_too_long"
#: An answer of an earlier version where only the present one is read.
EARLIER_FORM = "earlier_answer_form"


class AnswerRefused(TaskFormatError):  # noqa: N818 - a refusal by name, not an error of the scorer
    """An answer refused for one rule, by that rule's own name: a failed answer."""

    def __init__(self, message: str, *, name: str, **context: str) -> None:
        """Keep the refusal's ``name`` with the message and ``context``."""
        super().__init__(message, **context)
        self.name = name


def significant_digits(written: str) -> int:
    """How many significant digits the JSON number ``written`` has, as it is written.

    Every digit from the first that is not 0 to the last one written, zeros at the end included,
    in ``100`` (3) as in ``1.00`` (3). The sign, the point, the exponent and the zeros in front are
    not counted, so ``0.007`` and ``1e300`` have 1, and a zero has none. This is the one
    statement of what a significant digit is. Zeros at the end count so that no way of writing a
    number is longer than its count says: the digits of an integer are its length in exact
    arithmetic, whatever they are.
    """
    mantissa = written.lower().partition("e")[0]
    return len(mantissa.lstrip("-").replace(".", "").lstrip("0"))


def _refuse_a_long_number(text: str, where: str) -> None:
    """Refuse by name a version 4 answer that writes a number with too many significant digits.

    The text is read with every number left as it is written, so no number is made of a long one,
    not even an integer past the digits Python's own reader takes. Every number of the answer is
    held, wherever it stands. A text that cannot be read at all is left to the reading that
    follows, which refuses it.

    Raises:
        AnswerRefused: :data:`NUMBER_TOO_LONG`.
    """
    long: list[str] = []

    def keep(written: str) -> tuple[str]:
        # A tuple, which no JSON value is read as: a number is never taken for a text.
        if not long and significant_digits(written) > MAX_SIGNIFICANT_DIGITS:
            long.append(written)
        return (written,)

    try:
        document = json.loads(text, parse_float=keep, parse_int=keep)
    except (ValueError, RecursionError):
        return
    version = document.get("version") if isinstance(document, dict) else None
    if not long or not isinstance(version, tuple) or float(version[0]) != ANSWER_VERSION:
        return
    msg = (
        f"{NUMBER_TOO_LONG}: a number is written as {_as_text(long[0])}, with "
        f"{significant_digits(long[0])} significant digits; a number of an answer has at most "
        f"{MAX_SIGNIFICANT_DIGITS}, counted from its first digit that is not 0 to the last one "
        "written, zeros at the end included"
    )
    raise AnswerRefused(msg, name=NUMBER_TOO_LONG, where=where)


def samples_spanned(delay: float | Decimal, rate: float | Decimal) -> Fraction:
    """``delay`` (s) times ``rate`` (Hz, above 0), exactly, on the numbers given.

    A float is taken as the decimal it is written as, never as the bits it is held in. A delay
    that is not above 0 spans none.
    """
    if float(delay) <= 0.0:
        return Fraction(0)  # and a number too small for a float is not expanded into its digits
    exact = [Fraction(repr(n)) if isinstance(n, float) else Fraction(n) for n in (delay, rate)]
    return exact[0] * exact[1]


def below_one_sample(delay: float | Decimal, rate: float | Decimal) -> bool:
    """Whether ``delay`` (s) is refused as below 1 / ``rate`` (Hz, above 0).

    It is where the two numbers' exact product is below 1 by more than one part in 10 to the
    power :data:`SENSOR_DELAY_SLACK_DIGITS`. This is the one statement of the rule: the reading of
    an answer and the export's check against a run's interface both ask it here.
    """
    return samples_spanned(delay, rate) < 1 - Fraction(1, 10**SENSOR_DELAY_SLACK_DIGITS)


def _hold_the_sensor_delay(decimals: Mapping[str, Any], where: str) -> None:
    """Hold a valid version 4 answer's sensor delay to one sample of its own sensor.

    ``decimals`` is the answer's text read with every number as it was written. The controller
    the firmware runs is held, since it is the one scored; an analysed controller's delays are
    read by nothing.

    Raises:
        AnswerRefused: :data:`SENSOR_DELAY_BELOW_ONE_SAMPLE`.
    """
    delay = decimals["controller"]["sensor_delay"]["value"]
    rate = decimals["parameters"]["output_data_rate"]["value"]
    if below_one_sample(delay, rate):
        msg = (
            f"{SENSOR_DELAY_BELOW_ONE_SAMPLE}: the sensor delay is written as {_as_text(delay)} s "
            f"and the output data rate as {_as_text(rate)} Hz; their product is below 1 by more "
            f"than one part in 10^{SENSOR_DELAY_SLACK_DIGITS}, so the delay is "
            "shorter than the time between two readings of the sensor"
        )
        raise AnswerRefused(msg, name=SENSOR_DELAY_BELOW_ONE_SAMPLE, where=where)


def _as_text(value: object) -> str:
    """A number as it was written, cut short where it is long."""
    text = str(value)
    return text if len(text) <= 40 else f"{text[:37]}..."


def _marked(
    document: dict[str, Any], where: str
) -> tuple[dict[str, Any], dict[str, OutsideScope], dict[str, tuple[law_module.Outside, ...]]]:
    """The document with each law's terms the scorer cannot take marked, and the laws that have any.

    Returns the document to validate (such a term marked, so that every other check still runs on
    its law, and nothing taken out of it), the laws refused by name for a term that cannot be
    taken, by the field that holds them, and each such law's marked terms. Read from the document
    as written, since a schema would name only the field it fails on.
    """
    probe = dict(document)
    refused: dict[str, OutsideScope] = {}
    found: dict[str, tuple[law_module.Outside, ...]] = {}
    for key in ("controller", "analysed_controller"):
        controller = document.get(key)
        if not (isinstance(controller, dict) and controller.get("structure") == "sampled_law"):
            continue
        marked = law_module.mark(controller)
        probe[key] = marked.body
        found[key] = marked.outside
        if marked.outside:
            first = marked.outside[0]
            msg = f"{key} is out of the scorer's reach: {first.code}: {first.detail}"
            refused[key] = OutsideScope(msg, name=first.code, where=where)
    return probe, refused, found


def _refuse_a_key_written_twice(text: str, where: str) -> None:
    """Refuse by name an answer that writes a key twice in any one of its objects.

    The JSON readers the answer passes through each keep the last of two same keys and say
    nothing, so an answer written ``"version": 2, "version": 3`` would be read as whichever came
    last. The check is the law file's (:func:`law.refuse_a_key_written_twice`), so the harness's
    file and a written answer are refused alike, in the same words.

    Raises:
        TaskFormatError: ``key_written_twice``, naming the key.
    """
    try:
        law_module.refuse_a_key_written_twice(text)
    except law_module.LawRefused as exc:
        msg = f"the answer is not a whole-run answer: {exc}"
        raise TaskFormatError(msg, where=where) from None


#: The refusals of a number that a float does not hold as the text wrote it.
UNDERFLOWS = "number_underflows"
OVERFLOWS = "number_overflows"
NOT_A_NUMBER = "number_is_not_a_number"


def _decimals(
    text: str, document: Mapping[str, Any], where: str, *, every: bool = False
) -> dict[str, Any]:
    """``text`` read again with every non-integer number kept as the decimal it was written as.

    Raises:
        TaskFormatError: ``number_unreadable_as_written``: a number of a decimal cannot be held
            (an exponent past any), and a sampled law is in the answer, whose numbers are decided
            on as written, or ``every`` answer's are (version 4's sensor delay). Any other
            answer with no sampled law is read as it always was.
    """
    try:
        decimals = json.loads(text, parse_float=Decimal)
    except (ValueError, RecursionError, ArithmeticError) as exc:
        if every or any(
            isinstance(document.get(key), dict) and document[key].get("structure") == "sampled_law"
            for key in ("controller", "analysed_controller")
        ):
            msg = (
                "the answer is not a whole-run answer: number_unreadable_as_written: a number "
                f"of the {'answer' if every else 'law'} has an exponent no decimal holds"
            )
            raise TaskFormatError(msg, where=where) from exc
        return {}
    return decimals if isinstance(decimals, dict) else {}


def _unrepresentable(value: object, what: str) -> str | None:
    """Why a float is not the number ``value`` was written as (naming ``what``); else ``None``."""
    # An integer is exact in both readings; one past a float is refused by the bound on a number.
    if isinstance(value, bool | int) or not isinstance(value, float | Decimal):
        return None
    shown = _as_text(value)
    try:
        as_float = float(value)
    except OverflowError:
        as_float = math.inf
    if math.isnan(as_float):
        return (
            f"{NOT_A_NUMBER}: {what} is written as {shown}, which is not a number; "
            "a number of a law is one a float holds"
        )
    if not math.isfinite(as_float):
        return (
            f"{OVERFLOWS}: {what} is written as {shown}, which is infinite as a float; "
            "a number of a law is one a float holds"
        )
    if as_float == 0.0 and value != 0:
        return (
            f"{UNDERFLOWS}: {what} is written as {shown}, which is zero as a float and not zero as "
            "written; a number of a law is one a float holds, and zero is written as zero"
        )
    return None


def _refuse_unrepresentable(decimals: Mapping[str, Any], where: str) -> None:
    """Refuse by name a sampled law with a number a float does not hold as it was written.

    The text is read twice, into floats (what the law is validated and built from) and into
    decimals (what a held mode is decided on). A number that is zero in one and not in the other
    would be a term taken out of one reading and kept in the other, so it is refused, as is one
    that is infinite as a float. Wherever a number of the law stands: a coefficient, a term's
    number, the period.

    Raises:
        TaskFormatError: ``number_underflows``, ``number_overflows`` or ``number_is_not_a_number``,
            saying where.
    """
    for key in ("controller", "analysed_controller"):
        controller = decimals.get(key)
        if not (isinstance(controller, dict) and controller.get("structure") == "sampled_law"):
            continue
        found: list[tuple[object, str]] = []
        coefficients = controller.get("coefficients")
        for name, measure in coefficients.items() if isinstance(coefficients, dict) else ():
            if isinstance(measure, dict):
                found.append((measure.get("value"), f"the coefficient {name!r} of {key}"))
        period = controller.get("period")
        if isinstance(period, dict):
            found.append((period.get("value"), f"the period of {key}"))
        lines = controller.get("lines")
        for line in lines if isinstance(lines, list) else ():
            terms = line.get("terms") if isinstance(line, dict) else None
            for at, term in enumerate(terms if isinstance(terms, list) else ()):
                if isinstance(term, dict) and "number" in term:
                    name = line.get("name")
                    found.append((term["number"], f"the number of term {at + 1} of line {name!r}"))
        for value, what in found:
            reason = _unrepresentable(value, what)
            if reason is not None:
                msg = f"the answer is not a whole-run answer: {reason}"
                raise TaskFormatError(msg, where=where)


def _attach(answer: Answer, decimals: Mapping[str, Any]) -> Answer:
    """Give each sampled law of ``answer`` its numbers as the text wrote them.

    The numbers come from the same text read again with decimals kept as decimals, so that what
    is decided on the law's structure is decided on ``0.1`` and not on the bits of its binary
    form. Nothing is taken out of a law, so each number is found by its line's name and the term's
    own place in the line.
    """
    if not isinstance(answer, CatalogueNamed):
        return answer
    for key in ("controller", "analysed_controller"):
        controller = getattr(answer, key)
        if not isinstance(controller, SampledLaw):
            continue
        as_written = decimals.get(key)
        if isinstance(as_written, dict):
            controller._written = law_module.written_from(as_written)  # noqa: SLF001
    return answer


def parse_whole_run(raw: bytes, *, where: str = "answer") -> WholeRun:
    """``raw`` validated whole as a version 2 whole-run answer, or refused with the reason.

    Version 2 is read as it always was, but that a key written twice in one object is refused,
    as in every version; :func:`parse_answer` reads every version.

    Raises:
        TaskFormatError: it is too large, not UTF-8, not JSON, or not a version 2 answer.
    """
    answer, _ = _parse(raw, where, versions=(2,))
    assert isinstance(answer, WholeRun)
    return answer


def parse_answer(raw: bytes, *, where: str = "answer") -> Answer:
    """``raw`` validated whole as a whole-run answer of any version, or refused with the reason.

    Raises:
        TaskFormatError: it is too large, not UTF-8, not JSON, or not a whole-run answer.
        AnswerRefused: a version 4 answer's sensor delay is below one sample, or it writes a number
            with too many digits.
    """
    return _parse(raw, where, versions=(*EARLIER_VERSIONS, ANSWER_VERSION))[0]


def parse_answer_scoped(
    raw: bytes, *, where: str = "answer", earlier_forms: bool = True
) -> tuple[Answer, OutsideScope | None]:
    """:func:`parse_answer`, but an ``analysed_controller`` alone out of scope is returned.

    The answer is then read without its analysed controller, and the refusal is the second
    value: the primary controller is still scorable, only the comparison with the analysed one
    is not. A refusal of the primary ``controller`` is raised, and only once the rest of the
    answer is valid: an answer invalid for any other reason fails, whatever its laws say.

    With ``earlier_forms`` false only version :data:`ANSWER_VERSION` is read, and an answer of an
    earlier version is refused before anything else in it is looked at.

    Raises:
        OutsideScope: the primary controller is out of the scorer's reach, the rest being valid.
        TaskFormatError: it is too large, not UTF-8, not JSON, or not a whole-run answer.
        AnswerRefused: a version 4 answer's sensor delay is below one sample, or it writes a number
            with too many digits; or the answer is of an earlier version and ``earlier_forms`` is
            false.
    """
    versions = (*EARLIER_VERSIONS, ANSWER_VERSION) if earlier_forms else (ANSWER_VERSION,)
    return _parse(raw, where, versions=versions, tolerate_analysed=True)


def _model(version: object, versions: tuple[int, ...], where: str) -> type[Answer]:
    """The model an answer that states ``version`` is held to, of the ``versions`` read.

    An answer that states none of them is held to one all the same, which refuses it.

    Raises:
        AnswerRefused: it states an earlier version, and only the present one is read.
    """
    stated = None if isinstance(version, bool) else version
    if versions == (ANSWER_VERSION,) and stated in EARLIER_VERSIONS:
        msg = (
            f"{EARLIER_FORM}: the answer is written in version {stated} of the form; this scorer "
            f"reads version {ANSWER_VERSION} alone, whose rules on the sensor delay and on a "
            "number's digits an earlier version does not hold"
        )
        raise AnswerRefused(msg, name=EARLIER_FORM, where=where)
    if stated == 3 and 3 in versions:
        return WholeRunV3
    if ANSWER_VERSION in versions and (stated == ANSWER_VERSION or 2 not in versions):
        return WholeRunV4
    return WholeRun


def _parse(
    raw: bytes, where: str, *, versions: tuple[int, ...], tolerate_analysed: bool = False
) -> tuple[Answer, OutsideScope | None]:
    if len(raw) > MAX_ANSWER_BYTES:
        msg = f"the answer is larger than any whole-run answer ({len(raw)} bytes)"
        raise TaskFormatError(msg, where=where)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        msg = "the answer is not UTF-8 text"
        raise TaskFormatError(msg, where=where) from exc
    _refuse_a_key_written_twice(text, where)
    if ANSWER_VERSION in versions:
        _refuse_a_long_number(text, where)
    document = _document(text)
    model = _model(document.get("version"), versions, where)
    if model is WholeRun:
        return _validate(model, text, where), None
    floored = model is WholeRunV4
    decimals = _decimals(text, document, where, every=floored)
    _refuse_unrepresentable(decimals, where)
    probe, refused, found = _marked(document, where)
    if not refused:
        valid = _validate(model, text, where)
        if floored:
            _hold_the_sensor_delay(decimals, where)
        return _attach(valid, decimals), None
    # A law with a term the scorer cannot take is refused by name, but only for an answer that is
    # otherwise valid: the rest (every name declared, the units of every line that can be checked,
    # the settings) is validated first, each such term marked, so no other fault is hidden behind
    # it. Nothing is taken out of the law.
    marked_answer = _validate(model, json.dumps(probe), where, outside=_places(found))
    _require_marks(marked_answer, found, where)
    if floored:
        _hold_the_sensor_delay(decimals, where)
    if "controller" in refused:
        raise refused["controller"]
    if not tolerate_analysed:
        raise refused["analysed_controller"]
    rest = {k: v for k, v in probe.items() if k != "analysed_controller"}
    return _attach(_validate(model, json.dumps(rest), where), decimals), refused[
        "analysed_controller"
    ]


def _places(found: Mapping[str, tuple[law_module.Outside, ...]]) -> frozenset[tuple[str, int]]:
    """Every place, in either law, where the scorer found a term it cannot take."""
    return frozenset((o.line, o.index) for outside in found.values() for o in outside)


def _require_marks(
    answer: Answer, found: Mapping[str, tuple[law_module.Outside, ...]], where: str
) -> None:
    """Hold each law's marked terms to the places the scorer found them, one to one.

    Raises:
        TaskFormatError: a term holds no variable, or a key a term does not have, where the scorer
            found no term out of scope (a text's own ``null`` for a variable).
    """
    for key, outside in found.items():
        law = getattr(answer, key, None)
        if isinstance(law, SampledLaw):
            try:
                law_module.require_marks(law, outside)
            except law_module.LawRefused as exc:
                msg = f"the answer is not a whole-run answer: {exc}"
                raise TaskFormatError(msg, where=where) from exc


def _validate(
    model: type[Answer],
    text: str,
    where: str,
    *,
    outside: frozenset[tuple[str, int]] = frozenset(),
) -> Answer:
    try:
        return model.model_validate_json(text, context={"outside": outside})
    except ValidationError as exc:
        first = exc.errors()[0]
        reason = (
            "a value is nan or inf, and every value is a finite number"
            if first["type"] == "finite_number"
            else first["msg"]
        )
        msg = f"the answer is not a whole-run answer: {reason}"
        raise TaskFormatError(msg, where=where) from exc


#: How the answer file is opened: never through a link, never waiting on a FIFO's writer.
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def read_whole_run(path: Path, *, root: Path) -> WholeRun:
    """The version 2 whole-run answer at ``path``, inside ``root``, or refused with the reason.

    Read as :func:`read_answer` reads, but a version 3 answer is refused.

    Raises:
        TaskFormatError: as :func:`read_answer`.
    """
    answer = _read(path, root, parse_whole_run)
    assert isinstance(answer, WholeRun)
    return answer


def read_answer(path: Path, *, root: Path) -> Answer:
    """The whole-run answer, of any version, at ``path``, inside ``root``, or refused.

    Raises:
        TaskFormatError: it is missing, outside ``root``, not spelt plainly, reached through a
            link, not a regular file with one name, too large, or not an answer.
    """
    return _read(path, root, parse_answer)


def read_answer_scoped(
    path: Path, *, root: Path, earlier_forms: bool = True
) -> tuple[Answer, OutsideScope | None]:
    """:func:`read_answer` through :func:`parse_answer_scoped`."""
    return _read(path, root, partial(parse_answer_scoped, earlier_forms=earlier_forms))


def _read[T](path: Path, root: Path, parse: Callable[..., T]) -> T:
    """An answer at ``path``, inside ``root``, read with ``parse``.

    The file is opened once and read from that one descriptor; nothing is looked up by path
    again, so nothing put in place between a check and the read is read. Its directory is
    reached from ``/`` one component at a time without following a link (the tier store's own
    walk), so a link anywhere on the way refuses, and the path as spelt is where the file is.
    The file itself is opened without following a link, and must be a regular file with one
    name: a hard link is a second name it could be changed or read through from outside
    ``root``. The read stops one byte past the size bound, so neither a large file nor one that
    grows while it is read is ever held whole.

    Raises:
        TaskFormatError: it is missing, outside ``root``, not spelt plainly, reached through a
            link, not a regular file with one name, too large, or not an answer.
    """
    spelt, top = str(path), str(root)
    if not (
        path.is_absolute()
        and root.is_absolute()
        and os.path.normpath(spelt) == spelt
        and os.path.normpath(top) == top
        and path.parent.is_relative_to(root)
    ):
        msg = "no answer file: the answer is named by a plain absolute path inside its root"
        raise TaskFormatError(msg, path=spelt, root=top)
    try:
        directory = _open_chain(path.parent, make=False)
    except AuthoringError as exc:
        msg = "no answer file: its directory is missing or reached through a link"
        raise TaskFormatError(msg, path=spelt) from exc
    try:
        try:
            fd = os.open(path.name, _FILE_FLAGS, dir_fd=directory)
        except OSError as exc:
            msg = f"no answer file: it cannot be opened without following a link ({exc.strerror})"
            raise TaskFormatError(msg, path=spelt) from exc
        try:
            raw = _read_bounded(fd, spelt)
        finally:
            os.close(fd)
    finally:
        os.close(directory)
    return parse(raw, where=spelt)


def _read_bounded(fd: int, where: str) -> bytes:
    """The descriptor's bytes, from a regular file with one name, never past the bound and a byte.

    The read stops one byte past the bound, never trusting the size the descriptor reports: a
    size taken first is out of date the moment the file grows. One byte past is enough for
    :func:`parse_whole_run`, which holds the one size bound, to refuse it.
    """
    found = os.fstat(fd)
    if not stat.S_ISREG(found.st_mode):
        msg = "no answer file: it is not a regular file"
        raise TaskFormatError(msg, path=where)
    if found.st_nlink != 1:
        msg = "the answer file has a second name, through which it could be changed"
        raise TaskFormatError(msg, path=where, links=str(found.st_nlink))
    chunks: list[bytes] = []
    total = 0
    try:
        while total <= MAX_ANSWER_BYTES:
            chunk = os.read(fd, MAX_ANSWER_BYTES + 1 - total)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    except OSError as exc:
        msg = f"no answer file: it cannot be read ({exc.strerror})"
        raise TaskFormatError(msg, path=where) from exc
    return b"".join(chunks)
