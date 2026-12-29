"""A what-if over a finished run's own design: its exported law on a stated plant, in time.

A series record of a real run names the session's script and no model, so the what-if
package's first model (:mod:`physgate.whatif`) cannot run it again. A finished run's design
does have a code model: the whole-design export writes the run's control law as lines (a
version 4 answer, or a version 3 one from before that version, whose controller is a
``sampled_law``) with a record beside it that names the answer's digest. This module steps a
linear plant in time under that law, with one or more parameters changed, and makes a record that
is always labelled a what-if.

**Where it lives.** In the evaluation's package, because it runs only on the evaluation's frozen
plant and on the evaluation's own law and plant modules: it is the evaluation's model, and the
harness's core reaches it only through the operator UI's readers. It shares the what-if
package's label, refusal kinds and place rule (:mod:`physgate.whatif`).

**What is run.** The export's law, as its lines, with the limit and the rounding to whole
counts, on the linear plant of one plant parameter file at its stated values: the same loop the
whole-design scorer's linear time run steps (the same matrices, the same cuts of a period at the
update, the landing of a command, the instant a reading is taken and the output points, the
same timeline: rest, a speed reference that ramps to its demand, a push on the tilt rate). It
is stepped once on the export's unchanged values (the base) and once with the changes, at the
plant's stated values only: no corner of a range, and the push at its nominal size only.

**What is imported and what is restated.** The law's own shape, its unit check and its one
evaluator, and the plant file's reader and its two derivations, are the evaluation's own,
imported (:mod:`physgate.evaluation.whole.law`, :mod:`physgate.evaluation.whole.plant`): both
are standard library and pydantic only. The evaluation's time run itself needs numerical
libraries the harness's environment never has, and its answer reader reaches the evaluation's
tier code, which the product never imports. So what those do is restated here in the standard
library: the plant's matrices, the exact hold of a segment, the cuts, the timeline, the stepping,
and the reading of an exported answer. Rows hold each restated piece to the evaluation's own.

**What the base rests on.** The export records no time run: no series and no number of one. So
there is no recorded base case to reproduce, and none is claimed. The base rests on exactly
this, and the record says so (:data:`RESTS_ON`): the answer's bytes are the ones the export's
record names by digest; the record says the export ended ``exported`` with a sampled law; the
plant file is a frozen plant the evaluation judges on, by its digest (any other is refused:
the plant is the evaluation's, never the run's own model of itself); and the base series
is computed here, by this code, from those unchanged values. It is not a record of the run.

**The closed list of what may be changed** (:func:`parameters`): each coefficient the exported
law names, in the unit the export holds it in, within the bound the answer's form holds a law's
coefficient to (:data:`LAW_MAGNITUDE`), and never 0 where a term divides by it; and each plant
parameter the powered loop reads, under ``plant_`` and its name, in the plant file's unit,
from a tenth to ten times the file's value (:data:`PLANT_SPAN`). The period, the two delays and
the limit are the run's interface's and are not changed here. Nothing is converted: a change
states its value in the parameter's own unit, and another unit is refused.

**Its solver, ``exact_hold_taylor.v1``.** Each segment of a period is held exactly:
``e^{A h}`` and ``∫ e^{A s} ds · B`` from one exponential of the block matrix, made by scaling
the block until its largest column sum is at most a half, a Taylor series of
:data:`TAYLOR_TERMS` terms, and squaring back. Only addition, subtraction, multiplication and
division of doubles, in one fixed order, so the same inputs give the same bytes wherever IEEE
doubles do.

**What a number here can bear.** The command is rounded to whole counts, so the loop is not
smooth: a difference in the last bit grows until a count flips. The evaluation's own two runs
of one design differ in the third or fourth figure for that reason, and so can this code's and
the evaluation's. A what-if's curve is therefore good to that figure, not to the last digit.

**The numbers read off a run are given to what the model bears** (:data:`DECIMALS`): the
steady speed to 1e-4 m/s, the peak tilt to 0.1 deg and a fall's instant to 0.01 s, which is
what the rounding to whole counts leaves them; the curves are given as computed.

**The work is bounded before any step** (:data:`MAX_WORK`): a run costs its updates times the
law's size and the cuts of a period, known from the answer alone, and one past the bound is
refused. So a caller that computes in its own process knows the most one what-if can take.

Nothing here opens a file, writes, starts a process or reaches a network: bytes in, a record
out. The frozen plant's file is read once, when the module is loaded.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Final, Literal, Protocol

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.evaluation.whole import law as law_module
from physgate.evaluation.whole import plant as plant_module
from physgate.whatif.exceptions import (
    CHANGES_NOTHING,
    NO_CODE_MODEL,
    NOT_A_CHANGE,
    NOT_A_PARAMETER,
    NOT_A_RECORD,
    NOT_THE_SEALED_BYTES,
    NOT_THE_UNIT,
    OUTSIDE_THE_DOMAIN,
    WhatIfRefusedError,
)
from physgate.whatif.record import LABEL as LABEL

#: The marker every what-if of a whole design carries. A later shape is a new marker.
FORMAT: Final = "whatif_whole_design.v1"
#: The model and its solver, by name.
MODEL: Final = "whole_design_linear_time.v1"
SOLVER: Final = "exact_hold_taylor.v1"
#: How a what-if file's name ends, as every what-if's does.
SUFFIX: Final = ".whatif.json"
#: What every record says its base rests on, word for word.
RESTS_ON: Final = (
    "The base is computed here from the export's unchanged values; it is not a record of the "
    "run. The export records no time run, so there is no recorded base case and none was "
    "reproduced. What was held: the answer's bytes are the ones the export's record names by "
    "digest, the record says the export ended exported with a sampled law, and the plant file "
    "is a frozen plant the evaluation judges on, named here by its digest and its version: "
    "the evaluation's plant, not the run's own model of itself."
)

#: The largest answer, export record and plant file read, in bytes.
MAX_ANSWER_BYTES: Final = 64 * 1024
MAX_EXPORT_RECORD_BYTES: Final = 1024 * 1024
MAX_PLANT_BYTES: Final = 256 * 1024
#: The most bytes one what-if of a whole design holds.
MAX_WHAT_IF_BYTES: Final = 2 * 1024 * 1024

#: The bounds an exported answer's loop quantities are held to, as the answer's form holds them.
MIN_PERIOD: Final = 0.001
MAX_PERIOD: Final = 1.0
MAX_DELAY: Final = 0.5
MAX_DELAY_PERIODS: Final = 50
MAX_FULL_SCALE: Final = 65535
#: The largest size of a law's coefficient or of a term's number, as the answer's form has it.
LAW_MAGNITUDE: Final = 1e6
#: How far from the plant file's value a plant parameter may be set: a tenth to ten times.
PLANT_SPAN: Final = 10.0
#: What a changed plant parameter is named with, before the plant file's own name for it.
PLANT_PREFIX: Final = "plant_"
#: The most parameters one what-if changes.
MAX_CHANGES: Final = 8

# The timeline, the evaluation's linear time run's own numbers (a row holds each equal).
REST_TIME: Final = 1.0
RAMP_ACCELERATION: Final = 1.0
DEMAND_SPEED: Final = 1.25
PUSH_TIME: Final = 20.0
HOLD_LENGTH: Final = 2.0
SPEED_AVERAGE: Final = 0.5
OBSERVE: Final = 4.0
PUSH_RATE: Final = 1.5
FELL_TILT: Final = math.radians(70.0)
OUTPUT_SPACING: Final = 2.5e-3
INDEX_TOLERANCE: Final = 1e-9
FRACTION_EPSILON: Final = 1e-12

#: The terms of the Taylor series of one segment's exponential, after scaling: with the block's
#: largest column sum at most a half, the first term left out is below 1e-24 of the result.
TAYLOR_TERMS: Final = 18
#: The most halvings of a segment's block: past it the plant's numbers are not a plant's.
MAX_HALVINGS: Final = 60
#: What one cut of a period costs an update, and what setting one cut up costs, in the units
#: of one factor of one term of the law; and what a term costs before its factors.
TERM_WEIGHT: Final = 4
SEGMENT_WEIGHT: Final = 8
SETUP_WEIGHT: Final = 4_000
#: The most work one run may do (the base and the changed run are each one): its updates times
#: the law's size (lines, terms and every factor of a term) and the cuts' weight, and the cuts'
#: set-up. Chosen so that one what-if at the bound, both runs and paced, takes well under a
#: second on a laptop busy with other work (load average 12 to 18). Measured there, the
#: slowest of each of ten law shapes (many plain terms, terms of eight factors, on 2 to 5 ms
#: periods; slow periods of up to 340 cuts), three times each: at 2,000,000 up to 0.89 s plain
#: and 0.99 s paced, so the bound is three quarters of that; at 1,500,000 up to 0.49 s plain
#: and 0.57 s paced. The recorded design's law costs 309,600 on its 10 ms period (both runs
#: 0.06 s); the same law on a 1 ms period costs 2,096,000 and is refused.
MAX_WORK: Final = 1_500_000
#: How much work a run does between two calls of its pace (see :func:`simulate`): an update
#: calls it after this many units of the law and its cuts, and setting up each cut calls it once.
PACE_UNITS: Final = 4_000
#: The decimals each number read off a run is given to, in its unit: what the model bears. The
#: command is rounded to whole counts, so a last bit grows until a count flips. The
#: evaluation's own second run (its tilt rate moved by 1e-12 rad/s) moves the steady speed by
#: 6e-5 m/s and the peak tilt by 0.011 deg, and this model's lie 1.4e-6 m/s and 0.014 deg from
#: the evaluation's: so the speed to 1e-4 m/s and the tilt to 0.1 deg. A fall's instant is a
#: cut's, and is given to 0.01 s. The curves are given as computed.
DECIMALS: Final[Mapping[str, tuple[int, str]]] = {
    "steady_speed": (4, "m/s"),
    "peak_tilt_after_push": (1, "deg"),
    "fell_at": (2, "s"),
}
#: The most samples a what-if's axis holds: a longer run is thinned to every n-th update.
MAX_SAMPLES: Final = 1201

#: The plant parameters the powered loop reads: every one but the gearbox's Coulomb friction.
LOOP_INPUTS: Final = plant_module.LOOP_INPUTS

#: The frozen plant's file as the evaluation ships it, read once here, and its digest.
FROZEN_PLANT_NAME: Final = "plant_v0.json"
FROZEN_PLANT: Final = (Path(plant_module.__file__).parent / FROZEN_PLANT_NAME).read_bytes()

#: The files that can change a what-if's numbers or its bytes: this module, and the two of the
#: evaluation's it computes with, each named from the package's root.
CODE_FILES: Final = (
    "evaluation/whole/whatif/whole_design.py",
    "evaluation/whole/law.py",
    "evaluation/whole/plant.py",
)


def code_digest() -> str:
    """One sha256 over :data:`CODE_FILES`: each file's name, its length, then its bytes.

    A line ending of carriage return and line feed is hashed as a line feed, so a checkout
    that rewrites line endings gives the same digest.
    """
    root = Path(__file__).parents[3]
    digest = hashlib.sha256()
    for name in CODE_FILES:
        data = root.joinpath(*name.split("/")).read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


#: The digest of the code, made once: the files do not change while the process runs.
CODE_SHA256: Final = code_digest()

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FileName = Annotated[str, StringConstraints(pattern=r"^[^/\\\x00-\x1f]{1,255}$")]
ParameterName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
UnitText = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


def _a_number(value: float | int) -> float | int:
    # A truth value is an integer to Python; an integer past a double is no number here.
    try:
        finite = not isinstance(value, bool) and math.isfinite(float(value))
    except OverflowError:
        finite = False
    if not finite:
        msg = "a value is a finite number, never a truth value"
        raise ValueError(msg)
    return value


class Quantity(_Frozen):
    """A value with its unit, the unit spelt as its source spells it."""

    value: Annotated[float | int, AfterValidator(_a_number)]
    unit: UnitText


# ── the exported answer, its record and the plant, as read ───────────────────────────────────


class ExportedLaw(law_module.Body):
    """An exported answer's controller: a sampled law, its loop quantities and coefficients."""

    structure: Literal["sampled_law"]
    period: Quantity
    command_limit: Quantity
    sensor_delay: Quantity
    compute_delay: Quantity
    coefficients: dict[law_module.Name, Quantity] = Field(max_length=law_module.MAX_COEFFICIENTS)
    no_interface_statement: tuple[Annotated[str, Field(max_length=80)], ...] = Field(
        default=(), max_length=8
    )
    compute_delay_flags: tuple[Annotated[str, Field(max_length=80)], ...] = Field(
        default=(), max_length=8
    )
    compute_delay_omitted: tuple[Annotated[str, Field(max_length=80)], ...] = Field(
        default=(), max_length=law_module.MAX_COEFFICIENTS * 4
    )

    @model_validator(mode="after")
    def _the_loop_is_one_the_answer_s_form_admits(self) -> ExportedLaw:
        period = _held_to(self.period, "s", "the period", MIN_PERIOD, MAX_PERIOD)
        limit = _held_to(self.command_limit, "1", "the command limit", 0.0, 1.0)
        if limit == 0:
            msg = "the command limit is above 0"
            raise ValueError(msg)
        sensor = _held_to(self.sensor_delay, "s", "the sensor delay", 0.0, MAX_DELAY)
        compute = _held_to(self.compute_delay, "s", "the compute delay", 0.0, MAX_DELAY)
        if (sensor + compute) / period > MAX_DELAY_PERIODS * (1 + 1e-9):
            msg = f"the two delays span more than {MAX_DELAY_PERIODS} periods"
            raise ValueError(msg)
        units: dict[str, str] = {}
        for name, held in self.coefficients.items():
            if name == law_module.PERIOD:
                msg = "the period is the loop's own, not a coefficient"
                raise ValueError(msg)
            if not abs(held.value) <= LAW_MAGNITUDE:
                msg = f"the coefficient {name!r} is past {LAW_MAGNITUDE:g} in size"
                raise ValueError(msg)
            units[name] = held.unit
        try:
            for unit in units.values():
                law_module.dimension(unit)
            law_module.check(self, units)
        except law_module.LawRefused as exc:
            raise ValueError(str(exc)) from None
        values = {name: float(held.value) for name, held in self.coefficients.items()}
        if law_module.zero_divisors(self, values):
            msg = "a term divides by a coefficient whose number is 0"
            raise ValueError(msg)
        for line in self.lines:
            for term in line.terms:
                if term.number == 0 or not abs(term.number) <= LAW_MAGNITUDE:
                    msg = f"line {line.name!r} has a number that is 0 or past {LAW_MAGNITUDE:g}"
                    raise ValueError(msg)
        return self


def _held_to(held: Quantity, unit: str, what: str, low: float, high: float) -> float:
    if held.unit != unit:
        msg = f"{what} is in {held.unit!r}; an exported answer gives it in {unit!r}"
        raise ValueError(msg)
    if not low <= held.value <= high:
        msg = f"{what} is {held.value!r} {unit}; it is from {low:g} to {high:g}"
        raise ValueError(msg)
    return float(held.value)


class ExportedSettings(_Frozen):
    """An exported answer's settings. The model reads the PWM full scale alone."""

    update_rate: Quantity
    output_data_rate: Quantity
    gyro_full_scale: Quantity
    pwm_frequency: Quantity
    pwm_full_scale: Quantity
    encoder_counts_per_wheel_revolution: Quantity
    gyro_sensitivity: Quantity | None = None

    @model_validator(mode="after")
    def _the_full_scale_is_whole_counts(self) -> ExportedSettings:
        scale = _held_to(self.pwm_full_scale, "count", "the PWM full scale", 1, MAX_FULL_SCALE)
        if scale != math.floor(scale):
            msg = "the PWM full scale is a whole number of counts"
            raise ValueError(msg)
        return self


class ExportedAnswer(_Frozen):
    """A whole-run answer as the export writes one for a design that states its law."""

    form: Literal["whole_run"]
    version: Literal[3, 4]
    controller: ExportedLaw
    parameters: ExportedSettings
    files: tuple[Annotated[str, Field(max_length=200)], ...] = Field(default=(), max_length=64)


class ExportRecord(BaseModel):
    """What this module reads of the record the export writes beside its answer."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)

    status: Literal["exported"]
    structure: Literal["sampled_law"]
    answer: FileName
    answer_sha256: Sha256
    law_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,64}$")] | None = None
    sign_offs_owed: tuple[Annotated[str, Field(max_length=200)], ...] = Field(
        default=(), max_length=64
    )


def _problem(exc: ValidationError) -> str:
    first = exc.errors()[0]
    where = ".".join(str(part) for part in first["loc"]) or "the document"
    return f"{where}: {first['msg']}"


def read_export(answer: bytes, export_record: bytes) -> tuple[ExportedAnswer, ExportRecord]:
    """The exported answer ``answer`` holds, held to the record the export wrote beside it.

    Raises:
        WhatIfRefusedError: either is too large; the record is not the record of an export
            that ended ``exported``; the answer's bytes are not the ones the record names; the
            export's controller is a named structure, which this model does not step; or the
            answer is not one the export writes.
    """
    if len(export_record) > MAX_EXPORT_RECORD_BYTES or len(answer) > MAX_ANSWER_BYTES:
        msg = (
            f"an exported answer holds at most {MAX_ANSWER_BYTES} bytes and its record at most "
            f"{MAX_EXPORT_RECORD_BYTES}"
        )
        raise WhatIfRefusedError(NOT_A_RECORD, msg)
    try:
        stated = json.loads(export_record)
    except (ValueError, RecursionError):
        stated = None
    if not isinstance(stated, dict):
        msg = "the export's record is not a JSON object"
        raise WhatIfRefusedError(NOT_A_RECORD, msg)
    if stated.get("status") == "exported" and stated.get("structure") != "sampled_law":
        named = ascii(stated.get("structure"))
        msg = (
            f"the export's controller is {named if len(named) <= 40 else named[:37] + '...'}, "
            "a named structure: "
            f"{MODEL} steps a law stated as lines, so there is nothing to run this one with"
        )
        raise WhatIfRefusedError(NO_CODE_MODEL, msg)
    try:
        record = ExportRecord.model_validate_json(export_record)
    except ValidationError as exc:
        msg = f"not the record of an export that ended exported: {_problem(exc)}"
        raise WhatIfRefusedError(NOT_A_RECORD, msg) from None
    found = hashlib.sha256(answer).hexdigest()
    if found != record.answer_sha256:
        msg = (
            f"the answer's bytes are not the ones its export's record names: the record says "
            f"sha256 {record.answer_sha256}, the bytes are {found}"
        )
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg)
    try:
        text = answer.decode("utf-8")
        law_module.refuse_a_key_written_twice(text)
        read = ExportedAnswer.model_validate_json(text)
    except UnicodeDecodeError:
        msg = "the answer is not text in UTF-8"
        raise WhatIfRefusedError(NOT_A_RECORD, msg) from None
    except law_module.LawRefused as exc:
        raise WhatIfRefusedError(NOT_A_RECORD, f"not an exported answer: {exc}") from None
    except ValidationError as exc:
        msg = f"not an answer the export writes for a sampled law: {_problem(exc)}"
        raise WhatIfRefusedError(NOT_A_RECORD, msg) from None
    if any(name.startswith(PLANT_PREFIX) for name in read.controller.coefficients):
        msg = (
            f"the law names a coefficient that begins {PLANT_PREFIX!r}, which is how a plant "
            "parameter is named here: the two could not be told apart"
        )
        raise WhatIfRefusedError(NO_CODE_MODEL, msg)
    return read, record


def read_plant(plant: bytes) -> plant_module.PlantFile:
    """The plant parameter file ``plant`` holds, by the evaluation's own reader.

    Raises:
        WhatIfRefusedError: it is too large or is not a plant parameter file.
    """
    if len(plant) > MAX_PLANT_BYTES:
        msg = f"a plant parameter file holds at most {MAX_PLANT_BYTES} bytes"
        raise WhatIfRefusedError(NOT_A_RECORD, msg)
    try:
        return plant_module.parse_plant(plant)
    except plant_module.PlantError as exc:
        raise WhatIfRefusedError(NOT_A_RECORD, f"the plant file is refused: {exc}") from None


# ── the closed list of parameters ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Parameter:
    """One parameter a what-if may change: its value and unit as stated, and its domain."""

    name: str
    group: Literal["law", "plant"]
    value: float | int
    unit: str
    low: float
    high: float
    #: Whether 0 is refused inside the range: a coefficient some term divides by.
    never_zero: bool
    domain: str


def parameters(answer: ExportedAnswer, plant: plant_module.PlantFile) -> tuple[Parameter, ...]:
    """Every parameter that may be changed: the law's coefficients, then the loop's plant."""
    law = answer.controller
    divisors = {name for line in law.lines for term in line.terms for name in term.per}
    found = []
    for name in sorted(law.coefficients):
        held = law.coefficients[name]
        zero = name in divisors
        found.append(
            Parameter(
                name=name,
                group="law",
                value=held.value,
                unit=held.unit,
                low=-LAW_MAGNITUDE,
                high=LAW_MAGNITUDE,
                never_zero=zero,
                domain=(
                    f"a coefficient of the exported law, in {held.unit}: at most "
                    f"{LAW_MAGNITUDE:g} in size"
                    + (", and never 0: a term divides by it" if zero else "")
                ),
            )
        )
    for name in LOOP_INPUTS:
        stated = plant.parameters[name]
        found.append(
            Parameter(
                name=f"{PLANT_PREFIX}{name}",
                group="plant",
                value=stated.value,
                unit=stated.unit,
                low=stated.value / PLANT_SPAN,
                high=stated.value * PLANT_SPAN,
                never_zero=False,
                domain=(
                    f"a parameter of the plant, in {stated.unit}: from a tenth to ten times the "
                    f"plant file's {stated.value:g} (the file's own range is {stated.low:g} to "
                    f"{stated.high:g})"
                ),
            )
        )
    return tuple(found)


class Asked(Protocol):
    """One change as it was asked for: a name, a number, and a unit when one was given."""

    @property
    def name(self) -> str:
        """The parameter's name."""

    @property
    def value(self) -> float | int:
        """The value asked for."""

    @property
    def unit(self) -> str | None:
        """The unit given, or None for the parameter's own."""


class Change(_Frozen):
    """One changed parameter: what the export or the plant file held, and what was run."""

    name: ParameterName
    old: Quantity
    new: Quantity


def _changes(listed: Sequence[Parameter], asked: Sequence[Asked]) -> tuple[Change, ...]:
    """Each change held to the closed list, in the order of the names."""
    if not asked:
        msg = "a what-if changes at least one parameter"
        raise WhatIfRefusedError(NOT_A_CHANGE, msg)
    if len(asked) > MAX_CHANGES:
        msg = f"a what-if changes at most {MAX_CHANGES} parameters, and {len(asked)} were named"
        raise WhatIfRefusedError(NOT_A_CHANGE, msg)
    by_name = {parameter.name: parameter for parameter in listed}
    found: dict[str, Change] = {}
    for one in asked:
        if one.name in found:
            msg = f"{one.name} is changed twice"
            raise WhatIfRefusedError(NOT_A_CHANGE, msg, name=one.name)
        parameter = by_name.get(one.name)
        if parameter is None:
            msg = (
                f"{one.name[:80]!r} is not a parameter of this design's what-if (they are: "
                f"{', '.join(by_name)})"
            )
            raise WhatIfRefusedError(NOT_A_PARAMETER, msg, name=one.name[:80])
        if one.unit is not None and one.unit != parameter.unit:
            msg = (
                f"{one.name} is stated in {parameter.unit!r}; a change gives its value in that "
                f"unit, and {one.unit[:40]!r} is another (nothing is converted here)"
            )
            raise WhatIfRefusedError(NOT_THE_UNIT, msg, name=one.name)
        value = one.value
        if isinstance(value, bool) or not isinstance(value, int | float):
            msg = f"the value of {one.name} is a finite number"
            raise WhatIfRefusedError(NOT_A_CHANGE, msg, name=one.name)
        try:
            finite = math.isfinite(float(value))
        except OverflowError:
            finite = False
        if not finite:
            msg = f"the value of {one.name} is a finite number"
            raise WhatIfRefusedError(NOT_A_CHANGE, msg, name=one.name)
        if value == parameter.value:
            msg = (
                f"{one.name} is already {parameter.value!r} {parameter.unit}: the change "
                "changes nothing"
            )
            raise WhatIfRefusedError(CHANGES_NOTHING, msg, name=one.name)
        if not parameter.low <= value <= parameter.high or (parameter.never_zero and value == 0):
            msg = (
                f"{one.name} = {value!r} {parameter.unit} is outside its domain: {parameter.domain}"
            )
            raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg, name=one.name)
        found[one.name] = Change(
            name=one.name,
            old=Quantity(value=parameter.value, unit=parameter.unit),
            new=Quantity(value=value, unit=parameter.unit),
        )
    return tuple(found[name] for name in sorted(found))


# ── the plant's matrices and a segment's exact hold, restated ────────────────────────────────

Matrix = list[list[float]]


def continuous(values: Mapping[str, float]) -> tuple[Matrix, list[float]]:
    """The plant's ``A`` (4 by 4) and ``B`` (4), states ``[θ, θ̇, x, v]``, input the duty.

    Raises:
        WhatIfRefusedError: the values make no physical plant (a mass, a resistance or a motor
            constant that is not above 0, an inertia that is not positive, a number that is not
            finite).
    """
    try:
        c = plant_module.bodies(values)
        mo = plant_module.motor(values)
        positive = (
            c.body_mass,
            mo.resistance,
            mo.torque_constant,
            mo.back_emf_constant,
            c.wheel_radius,
        )
        r = c.wheel_radius
        drive = 2.0 * mo.torque_constant * mo.pack_voltage / mo.resistance
        damping = 2.0 * mo.torque_constant * mo.back_emf_constant / mo.resistance
        m00, m01, m11 = c.b + c.j, c.a - c.j, c.i_p + c.j
        det = m00 * m11 - m01 * m01
        if not all(math.isfinite(v) and v > 0 for v in (*positive, det, m00, m11)):
            raise ZeroDivisionError
        inverse = ((m11 / det, -m01 / det), (-m01 / det, m00 / det))
        # Generalised forces on (φ, θ), each a row over [θ, θ̇, x, v, u].
        force_phi = (0.0, damping, 0.0, -damping / r, drive)
        force_theta = (c.mgh, -damping, 0.0, damping / r, -drive)
        phi_dd = [
            inverse[0][0] * p + inverse[0][1] * t
            for p, t in zip(force_phi, force_theta, strict=True)
        ]
        theta_dd = [
            inverse[1][0] * p + inverse[1][1] * t
            for p, t in zip(force_phi, force_theta, strict=True)
        ]
    except (ZeroDivisionError, OverflowError, ValueError):
        msg = (
            "the plant these values make is not a physical one: a mass, a resistance, a motor "
            "constant or an inertia is not above 0, or a number is not finite"
        )
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg) from None
    a = [
        [0.0, 1.0, 0.0, 0.0],
        theta_dd[:4],
        [0.0, 0.0, 0.0, 1.0],
        [r * v for v in phi_dd[:4]],
    ]
    b = [0.0, theta_dd[4], 0.0, r * phi_dd[4]]
    if not all(math.isfinite(v) for row in a for v in row) or not all(map(math.isfinite, b)):
        msg = "the plant these values make has a number that is not finite"
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
    return a, b


def _product(left: Matrix, right: Matrix) -> Matrix:
    size = len(left)
    return [
        [sum(left[i][k] * right[k][j] for k in range(size)) for j in range(size)]
        for i in range(size)
    ]


def held(a: Matrix, b: Sequence[float], span: float) -> tuple[Matrix, list[float]]:
    """``e^{A·span}`` and ``∫₀^{span} e^{As} ds·B``, from one exponential of the block matrix.

    Raises:
        WhatIfRefusedError: the block is too large to be a plant's over a segment.
    """
    n = len(a)
    size = n + 1
    block = [[a[i][j] * span for j in range(n)] + [b[i] * span] for i in range(n)]
    block.append([0.0] * size)
    norm = max(sum(abs(block[i][j]) for i in range(size)) for j in range(size))
    halvings = 0
    while norm > 0.5 and halvings <= MAX_HALVINGS:
        norm /= 2.0
        halvings += 1
    if halvings > MAX_HALVINGS or not math.isfinite(norm):
        msg = "the plant's numbers are too large over one segment of a period to be held"
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
    scale = 2.0**halvings
    scaled = [[v / scale for v in row] for row in block]
    total = [[1.0 if i == j else 0.0 for j in range(size)] for i in range(size)]
    term = [row[:] for row in total]
    for k in range(1, TAYLOR_TERMS + 1):
        term = [[v / k for v in row] for row in _product(term, scaled)]
        total = [
            [t + v for t, v in zip(t_row, v_row, strict=True)]
            for t_row, v_row in zip(total, term, strict=True)
        ]
    for _ in range(halvings):
        total = _product(total, total)
    return [row[:n] for row in total[:n]], [row[n] for row in total[:n]]


# ── the cuts of a period and the timeline, restated ──────────────────────────────────────────


@dataclass(frozen=True)
class Timing:
    """One period's cuts: offsets from 0 to the period, and where the events fall among them."""

    offsets: tuple[float, ...]
    apply_cut: int
    snapshot_cut: int | None
    compute_periods: int
    sensor_periods: int


def split(delay: float, period: float) -> tuple[int, float]:
    """``delay`` as whole periods and the fraction of one left, in s."""
    whole = math.floor(delay / period + FRACTION_EPSILON)
    fraction = delay - whole * period
    if fraction < FRACTION_EPSILON * period:
        fraction = 0.0
    return whole, fraction


def output_points(period: float) -> int:
    """The equal parts a period is cut into: none further apart than the output spacing."""
    return max(1, math.ceil(period / OUTPUT_SPACING - INDEX_TOLERANCE))


def timing(period: float, sensor_delay: float, compute_delay: float) -> Timing:
    """The cuts of one period under the two delays, each fraction of a period kept exact."""
    eps = FRACTION_EPSILON * period
    compute_periods, compute_fraction = split(compute_delay, period)
    sensor_periods, sensor_fraction = split(sensor_delay, period)
    points = output_points(period)
    raw = [0.0, period, *(j * period / points for j in range(1, points))]
    if compute_fraction > 0.0:
        raw.append(compute_fraction)
    snapshot_at = period - sensor_fraction if sensor_fraction > 0.0 else None
    if snapshot_at is not None:
        raw.append(snapshot_at)
    groups: list[list[float]] = []
    for offset in sorted(raw):
        if groups and offset - groups[-1][0] <= eps:
            groups[-1].append(offset)
        else:
            groups.append([offset])
    offsets = tuple(g[0] for g in groups)

    def index(x: float) -> int:
        return min(range(len(offsets)), key=lambda i: abs(offsets[i] - x))

    return Timing(
        offsets=offsets,
        apply_cut=index(compute_fraction) if compute_fraction > 0.0 else 0,
        snapshot_cut=index(snapshot_at) if snapshot_at is not None else None,
        compute_periods=compute_periods,
        sensor_periods=sensor_periods,
    )


@dataclass(frozen=True)
class Updates:
    """The update the hold window starts at, the update of the push, and the updates watched."""

    window_first: int
    push: int
    observed: int


def updates(period: float) -> Updates:
    """The update indices of the hold window's first, of the push, and the observed count."""
    eps = INDEX_TOLERANCE
    return Updates(
        window_first=math.ceil((PUSH_TIME - HOLD_LENGTH) / period - eps),
        push=math.ceil(PUSH_TIME / period - eps),
        observed=math.ceil(OBSERVE / period - eps),
    )


def reference_position(t: float) -> float:
    """The reference's ground position at time ``t``, m: still, then a ramp, then the demand."""
    if t <= REST_TIME:
        return 0.0
    ramp = DEMAND_SPEED / RAMP_ACCELERATION
    s = t - REST_TIME
    if s <= ramp:
        return 0.5 * RAMP_ACCELERATION * s * s
    return 0.5 * RAMP_ACCELERATION * ramp * ramp + DEMAND_SPEED * (s - ramp)


def law_size(body: law_module.Body) -> int:
    """What the law costs an update: its lines, its terms, and each factor of each term.

    A term costs :data:`TERM_WEIGHT` (its variable is read by name each update), and each of
    its factors one more: a term is a product of up to four coefficients over up to four
    more, each a multiplication or a division of the update.
    """
    return len(body.lines) + sum(
        TERM_WEIGHT + len(term.coefficients) + len(term.per)
        for line in body.lines
        for term in line.terms
    )


def work(law: ExportedLaw) -> int:
    """What one run of ``law`` costs, known before any step (see :data:`MAX_WORK`)."""
    period = float(law.period.value)
    tm = timing(period, float(law.sensor_delay.value), float(law.compute_delay.value))
    u = updates(period)
    cuts = len(tm.offsets) - 1
    return (u.push + u.observed) * (law_size(law) + SEGMENT_WEIGHT * cuts) + SETUP_WEIGHT * cuts


# ── the run ──────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Stepped:
    """What one run gives: the state at each update, and the numbers read off it."""

    #: The time of each update and of the end, s; the tilt, rad; the ground speed, m/s; the
    #: duty applied from each update (the last one again at the end), a fraction of full scale.
    times: tuple[float, ...]
    tilt: tuple[float, ...]
    speed: tuple[float, ...]
    command: tuple[float, ...]
    #: The lowest sliding mean of the ground speed in the hold window, m/s; None if it fell first.
    steady_speed: float | None
    #: The largest tilt from the push on, deg; None if it fell before the push.
    peak_tilt: float | None
    #: When the tilt passed the fall angle, s from the start; None if it never did.
    fell_at: float | None
    #: Updates whose command was beyond the limit, counted until a fall.
    at_limit: int


def simulate(  # noqa: PLR0913, PLR0915 - one loop, its timing, its plant and its rounding
    law: law_module.Body,
    values: Mapping[str, float],
    *,
    period: float,
    sensor_delay: float,
    compute_delay: float,
    command_limit: float,
    full_scale: float,
    plant: Mapping[str, float],
    whole_counts: bool = True,
    pace: Callable[[], None] | None = None,
) -> Stepped:
    """Step the plant ``plant`` under ``law`` through the timeline, one update at a time.

    The order of every update is the evaluation's linear time run's: the reading taken
    ``sensor_delay`` earlier, the law's lines, the limit and the whole counts, the memory, then
    each segment of the period held exactly, the command landing ``compute_delay`` after the
    update. A tilt past the fall angle is frozen there. ``whole_counts`` false leaves the
    rounding out (the command is still limited): the smooth loop a row compares closely.

    ``pace``, when given, is called before each cut is set up and then once every
    :data:`PACE_UNITS` units of work or so, so a caller computing beside other work can stand
    aside or abandon the run (by raising); it changes no number of a run that finishes.

    Raises:
        WhatIfRefusedError: the plant is not a physical one, or a term divides by 0.
    """
    tm = timing(period, sensor_delay, compute_delay)
    u = updates(period)
    a, b = continuous(plant)
    radius = plant["wheel_radius"]
    lengths = [later - earlier for earlier, later in zip(tm.offsets, tm.offsets[1:], strict=False)]
    segments = []
    for length in lengths:
        # Each cut's set-up is a few thousand units of work: the pace is called before each.
        if pace is not None:
            pace()
        segments.append(held(a, b, length))
    # The pace is called once every this many updates: after about PACE_UNITS units of work,
    # whatever the law's size or the cuts of its period.
    every = max(1, PACE_UNITS // (law_size(law) + SEGMENT_WEIGHT * len(segments)))
    x = [0.0, 0.0, 0.0, 0.0]
    memory = {m.name: 0.0 for m in law.memory}
    commands: deque[float] = deque(maxlen=tm.compute_periods + 1)
    snaps: dict[int, list[float]] = {}
    active = 0.0
    fell = False
    frozen = [0.0, 0.0, 0.0, 0.0]
    fell_at: float | None = None
    peak = 0.0
    at_limit = 0
    times: list[float] = []
    tilt: list[float] = []
    speed: list[float] = []
    command: list[float] = []
    applied = 0.0
    total = u.push + u.observed
    for k in range(total):
        if pace is not None and k % every == 0:
            pace()
        after_push = k >= u.push
        if k == u.push:
            x[1] += PUSH_RATE
        if tm.snapshot_cut is None:
            snaps[k] = x[:]
        seen = snaps.get(k - tm.sensor_periods - (0 if tm.snapshot_cut is None else 1))
        if seen is None:
            seen = [0.0, 0.0, 0.0, 0.0]
        signals = {
            "tilt": seen[0],
            "tilt_rate": seen[1],
            "wheel_angle": (seen[2] - radius * seen[0]) / radius,
            "wheel_speed": (seen[3] - radius * seen[1]) / radius,
            "wheel_reference": reference_position(k * period) / radius,
        }
        try:
            duty, following = law_module.evaluate(
                law, values, period=period, state=memory, signals=signals
            )
        except law_module.LawRefused as exc:
            raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, str(exc)) from None
        if math.isnan(duty):
            # A command that is no number has no sign for the limit to hold it by: zero.
            applied = 0.0
        elif whole_counts:
            applied = law_module.counts(duty, command_limit, full_scale) / full_scale
        else:
            applied = min(max(duty, -command_limit), command_limit)
        if not fell and not abs(duty) <= command_limit:
            at_limit += 1
        memory = {m.name: (applied if m.applied else following[m.name]) for m in law.memory}
        commands.append(applied)
        times.append(k * period)
        tilt.append(x[0])
        speed.append(x[3])
        command.append(applied)
        for i, (phi, gamma) in enumerate(segments):
            if i == tm.apply_cut:
                at = len(commands) - 1 - tm.compute_periods
                active = commands[at] if at >= 0 else 0.0
            x = [
                phi[row][0] * x[0]
                + phi[row][1] * x[1]
                + phi[row][2] * x[2]
                + phi[row][3] * x[3]
                + gamma[row] * active
                for row in range(4)
            ]
            size = abs(x[0])
            if after_push:
                peak = max(peak, size if math.isfinite(size) else math.inf)
            if not size <= FELL_TILT and not fell:
                fell = True
                fell_at = k * period + tm.offsets[i + 1]
                frozen = [v if math.isfinite(v) else 0.0 for v in x]
            if fell:
                x = frozen[:]
            if tm.snapshot_cut == i + 1:
                snaps[k] = x[:]
        snaps.pop(k - tm.sensor_periods - 3, None)
    times.append(total * period)
    tilt.append(x[0])
    speed.append(x[3])
    command.append(applied)
    fell_before = fell_at is not None and fell_at <= u.push * period
    window = speed[u.window_first : u.push]
    steady: float | None = None
    if window and not fell_before:
        n = max(1, min(round(SPEED_AVERAGE / period), len(window)))
        steady = min(sum(window[i : i + n]) / n for i in range(len(window) - n + 1))
    return Stepped(
        times=tuple(times),
        tilt=tuple(tilt),
        speed=tuple(speed),
        command=tuple(command),
        steady_speed=steady,
        peak_tilt=None if fell_before else math.degrees(peak),
        fell_at=fell_at,
        at_limit=at_limit,
    )


# ── the record ───────────────────────────────────────────────────────────────────────────────


class Size(_Frozen):
    """A file's size."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["byte"]


class FileSource(_Frozen):
    """One file a what-if was run from, as its bytes were when it was read."""

    name: FileName
    size: Size
    sha256: Sha256


class ExportSource(FileSource):
    """The export's record: its file, the commit the law was read at, the sign-offs owed."""

    law_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,64}$")] | None
    sign_offs_owed: tuple[Annotated[str, Field(max_length=200)], ...]


class PlantSource(_Frozen):
    """The plant parameter file: its bytes' digest and the frozen plant that digest is."""

    size: Size
    sha256: Sha256
    status: Literal["frozen"]
    #: The frozen plant this digest is, by its version: no other plant is stepped.
    version: Annotated[str, Field(min_length=1, max_length=40)]


class Source(_Frozen):
    """What a what-if of a whole design was run from."""

    answer: FileSource
    export_record: ExportSource
    plant: PlantSource


class Code(_Frozen):
    """The code that computed a what-if: the model, its solver, its files and their digest."""

    name: Literal["whole_design_linear_time.v1"]
    solver: Literal["exact_hold_taylor.v1"]
    code_files: Annotated[tuple[Annotated[str, Field(max_length=200)], ...], Field(min_length=1)]
    code_sha256: Sha256
    settings: dict[ParameterName, Quantity]


class Column(_Frozen):
    """One axis or trace: its name, its one unit, and its samples."""

    name: ParameterName
    unit: UnitText
    values: Annotated[tuple[float, ...], Field(min_length=2, max_length=MAX_SAMPLES)]


class Numbers(_Frozen):
    """What was read off one run. A number a fall left without a meaning is None."""

    steady_speed: Quantity | None
    peak_tilt_after_push: Quantity | None
    fell_at: Quantity | None
    updates_beyond_the_limit: Quantity


class Base(_Frozen):
    """The run on the export's unchanged values, and what it rests on."""

    rests_on: Literal[
        "The base is computed here from the export's unchanged values; it is not a record of the "
        "run. The export records no time run, so there is no recorded base case and none was "
        "reproduced. What was held: the answer's bytes are the ones the export's record names by "
        "digest, the record says the export ended exported with a sampled law, and the plant file "
        "is a frozen plant the evaluation judges on, named here by its digest and its version: "
        "the evaluation's plant, not the run's own model of itself."
    ]
    traces: Annotated[tuple[Column, ...], Field(min_length=1, max_length=8)]
    numbers: Numbers


class WholeDesignWhatIf(_Frozen):
    """One what-if of a whole design: the sources, the changes, the code, the base, the run."""

    format: Literal["whatif_whole_design.v1"]
    label: Literal[
        "WHAT-IF: a harness model run again with changed parameters. "
        "Not a result of the design, and not a record of the run."
    ]
    source: Source
    model: Code
    changed: Annotated[tuple[Change, ...], Field(min_length=1, max_length=MAX_CHANGES)]
    #: Every parameter of the closed list as the what-if ran it.
    parameters: dict[ParameterName, Quantity]
    #: The loop quantities and the timeline the run used, none of them changeable here.
    fixed: dict[ParameterName, Quantity]
    base: Base
    axis: Literal["time"]
    x: Column
    traces: Annotated[tuple[Column, ...], Field(min_length=1, max_length=8)]
    numbers: Numbers

    @model_validator(mode="after")
    def _the_record_holds_together(self) -> WholeDesignWhatIf:
        names = [change.name for change in self.changed]
        if names != sorted(set(names)):
            msg = "the changed parameters are listed once each, in the order of their names"
            raise ValueError(msg)
        for change in self.changed:
            if change.old == change.new:
                msg = f"the changed parameter {change.name!r} is as it was"
                raise ValueError(msg)
            ran = self.parameters.get(change.name)
            if ran is None or ran.model_dump_json() != change.new.model_dump_json():
                msg = f"the parameters do not hold {change.name!r} as changed"
                raise ValueError(msg)
        values = self.x.values
        if any(later <= earlier for earlier, later in zip(values, values[1:], strict=False)):
            msg = "the x axis is not strictly increasing"
            raise ValueError(msg)
        ran_names = [trace.name for trace in self.traces]
        if len(set(ran_names)) != len(ran_names):
            msg = "two traces share a name"
            raise ValueError(msg)
        if [(t.name, t.unit) for t in self.base.traces] != [(t.name, t.unit) for t in self.traces]:
            msg = "the base and the what-if hold the same traces, in the same units and order"
            raise ValueError(msg)
        if any(len(t.values) != len(values) for t in (*self.traces, *self.base.traces)):
            msg = "a trace does not have one value per x"
            raise ValueError(msg)
        return self


def render(what_if: WholeDesignWhatIf) -> bytes:
    """The canonical bytes of ``what_if``: keys sorted, no spaces, one newline at the end."""
    dumped = what_if.model_dump(mode="json")
    text = json.dumps(dumped, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8") + b"\n"


def file_name(rendered: bytes) -> str:
    """The name a what-if of a whole design is written under: named by its own content."""
    return f"whole_design.{hashlib.sha256(rendered).hexdigest()[:16]}{SUFFIX}"


class WholeDesignFormatError(Exception):
    """Bytes that are not a what-if of a whole design in its canonical form."""


def parse_whole_design_what_if(data: bytes) -> WholeDesignWhatIf:
    """The what-if ``data`` holds, if it is one in its canonical form.

    Raises:
        WholeDesignFormatError: it is too large, does not validate (another format, a changed
            label, a changed statement of what the base rests on), or is not the canonical
            bytes of what it says.
    """
    if len(data) > MAX_WHAT_IF_BYTES:
        msg = f"a what-if of a whole design holds at most {MAX_WHAT_IF_BYTES} bytes"
        raise WholeDesignFormatError(msg)
    try:
        found = WholeDesignWhatIf.model_validate_json(data)
    except ValidationError as exc:
        msg = f"not a what-if of a whole design: {_problem(exc)}"
        raise WholeDesignFormatError(msg) from None
    if render(found) != data:
        msg = "not a what-if in its canonical form: its bytes are not the ones it renders to"
        raise WholeDesignFormatError(msg)
    return found


def _numbers(run: Stepped) -> Numbers:
    def of(value: float | None, name: str) -> Quantity | None:
        # To the decimals the model can bear, never to the last digit it computed.
        decimals, unit = DECIMALS[name]
        return None if value is None else Quantity(value=round(value, decimals), unit=unit)

    return Numbers(
        steady_speed=of(run.steady_speed, "steady_speed"),
        peak_tilt_after_push=of(run.peak_tilt, "peak_tilt_after_push"),
        fell_at=of(run.fell_at, "fell_at"),
        updates_beyond_the_limit=Quantity(value=run.at_limit, unit="count"),
    )


def _columns(run: Stepped, stride: int) -> tuple[Column, ...]:
    def thin(values: Sequence[float]) -> tuple[float, ...]:
        kept = list(values[:-1:stride])
        return (*kept, values[-1])

    return (
        Column(name="tilt", unit="rad", values=thin(run.tilt)),
        Column(name="ground_speed", unit="m/s", values=thin(run.speed)),
        Column(name="command", unit="1", values=thin(run.command)),
    )


@dataclass(frozen=True)
class Design:
    """An export read and held: the answer, its record, the plant, and what names them."""

    answer: ExportedAnswer
    record: ExportRecord
    plant: plant_module.PlantFile
    source: Source
    listed: tuple[Parameter, ...]


def read_design(
    answer: bytes,
    export_record: bytes,
    plant: bytes,
    *,
    answer_name: str,
    record_name: str,
) -> Design:
    """The design a what-if is run on: the export held to its record, and the plant.

    Raises:
        WhatIfRefusedError: see :func:`read_export` and :func:`read_plant`; or a file's name is
            not one a record can carry; or the record is the record of another answer's file.
    """
    read, record = read_export(answer, export_record)
    plant_file = read_plant(plant)
    if record.answer != answer_name:
        msg = (
            f"the export's record is the record of an answer named {record.answer!r}, and the "
            "answer given has another name"
        )
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg)
    plant_digest = hashlib.sha256(plant).hexdigest()
    version = plant_module.FROZEN_PLANTS.get(plant_digest)
    if version is None:
        msg = (
            f"the plant file is not a frozen plant: its digest {plant_digest} is none of the "
            "frozen plants' the evaluation judges on, so a what-if on it would be of a plant "
            "nobody froze"
        )
        raise WhatIfRefusedError(NOT_A_RECORD, msg)
    try:
        source = Source(
            answer=FileSource(
                name=answer_name,
                size=Size(value=len(answer), unit="byte"),
                sha256=record.answer_sha256,
            ),
            export_record=ExportSource(
                name=record_name,
                size=Size(value=len(export_record), unit="byte"),
                sha256=hashlib.sha256(export_record).hexdigest(),
                law_commit=record.law_commit,
                sign_offs_owed=record.sign_offs_owed,
            ),
            plant=PlantSource(
                size=Size(value=len(plant), unit="byte"),
                sha256=plant_digest,
                status="frozen",
                version=version,
            ),
        )
    except ValidationError:
        msg = (
            "a file's name is not one a what-if can name it by: it holds a separator or a "
            "control character, or is longer than 255 characters"
        )
        raise WhatIfRefusedError(NOT_THE_SEALED_BYTES, msg) from None
    return Design(read, record, plant_file, source, parameters(read, plant_file))


def run_whole_design(
    design: Design, asked: Sequence[Asked], *, pace: Callable[[], None] | None = None
) -> WholeDesignWhatIf:
    """The what-if of ``design`` with ``asked`` changed: the base, then the changed run.

    Raises:
        WhatIfRefusedError: a change is not one of the closed list's, the run would cost more
            than :data:`MAX_WORK`, or the changed values make no plant; its ``kind`` says
            which. Whatever ``pace`` raises (see :func:`simulate`) is raised as it is.
    """
    law = design.answer.controller
    changed = _changes(design.listed, asked)
    cost = work(law)
    if cost > MAX_WORK:
        msg = (
            f"one run of this law costs {cost:,} units of work (its updates times its size and "
            f"the cuts of a period), past the bound of {MAX_WORK:,}: refused before any step"
        )
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg)
    ran = {p.name: Quantity(value=p.value, unit=p.unit) for p in design.listed}
    ran |= {change.name: change.new for change in changed}
    period = float(law.period.value)

    def stepped(held_at: Mapping[str, Quantity]) -> Stepped:
        coefficients = {name: float(held_at[name].value) for name in law.coefficients}
        plant = plant_module.nominal(design.plant) | {
            name: float(held_at[f"{PLANT_PREFIX}{name}"].value) for name in LOOP_INPUTS
        }
        return simulate(
            law,
            coefficients,
            period=period,
            sensor_delay=float(law.sensor_delay.value),
            compute_delay=float(law.compute_delay.value),
            command_limit=float(law.command_limit.value),
            full_scale=float(design.answer.parameters.pwm_full_scale.value),
            plant=plant,
            pace=pace,
        )

    base = stepped({p.name: Quantity(value=p.value, unit=p.unit) for p in design.listed})
    what_if = stepped(ran)
    stride = max(1, math.ceil((len(base.times) - 1) / (MAX_SAMPLES - 1)))
    times = (*base.times[:-1:stride], base.times[-1])
    try:
        return WholeDesignWhatIf(
            format=FORMAT,
            label=LABEL,
            source=design.source,
            model=Code(
                name=MODEL,
                solver=SOLVER,
                code_files=CODE_FILES,
                code_sha256=CODE_SHA256,
                settings={
                    "taylor_terms": Quantity(value=TAYLOR_TERMS, unit="count"),
                    "output_spacing": Quantity(value=OUTPUT_SPACING, unit="s"),
                    "sample_stride": Quantity(value=stride, unit="count"),
                    **{
                        f"{name}_resolution": Quantity(value=10.0**-decimals, unit=unit)
                        for name, (decimals, unit) in DECIMALS.items()
                    },
                },
            ),
            changed=changed,
            parameters={name: ran[name] for name in sorted(ran)},
            fixed={
                "period": law.period,
                "sensor_delay": law.sensor_delay,
                "compute_delay": law.compute_delay,
                "command_limit": law.command_limit,
                "pwm_full_scale": design.answer.parameters.pwm_full_scale,
                "rest_time": Quantity(value=REST_TIME, unit="s"),
                "ramp_acceleration": Quantity(value=RAMP_ACCELERATION, unit="m/s**2"),
                "demand_speed": Quantity(value=DEMAND_SPEED, unit="m/s"),
                "push_time": Quantity(value=updates(period).push * period, unit="s"),
                "push_rate": Quantity(value=PUSH_RATE, unit="rad/s"),
                "fall_tilt": Quantity(value=FELL_TILT, unit="rad"),
            },
            base=Base(rests_on=RESTS_ON, traces=_columns(base, stride), numbers=_numbers(base)),
            axis="time",
            x=Column(name="time", unit="s", values=times),
            traces=_columns(what_if, stride),
            numbers=_numbers(what_if),
        )
    except ValidationError as exc:
        # A run whose numbers a record cannot hold (a response past a double): a refusal.
        msg = f"the run gave a number a record cannot hold: {_problem(exc)}"
        raise WhatIfRefusedError(OUTSIDE_THE_DOMAIN, msg) from None


def listing(design: Design) -> list[dict[str, Any]]:
    """The closed list as plain rows, each value with its unit and its domain in words."""
    return [
        {
            "name": p.name,
            "group": p.group,
            "value": p.value,
            "unit": p.unit,
            "low": p.low,
            "high": p.high,
            "never_zero": p.never_zero,
            "domain": p.domain,
        }
        for p in design.listed
    ]
