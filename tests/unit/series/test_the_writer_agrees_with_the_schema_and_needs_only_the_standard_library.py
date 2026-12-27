"""The writer refuses what the schema refuses, writes what it admits, and runs on Python 3.9 alone.

The writer is a convenience and the schema is the authority, so two validators exist. They
are held together here: on every case below, generated and hand-written, the writer refuses
exactly when the schema does, except for the one question it cannot answer without the unit
registry: whether a unit is known at all. That one is asserted as the schema's alone, and the
writer's closed lists (the logarithmic units, and what the common units measure) are held to the
registry name by name, so the writer never refuses a unit the schema takes.
"""

from __future__ import annotations

import ast
import copy
import json
import math
import random
import re
import struct
from collections.abc import Callable
from typing import Any

import pytest

import physgate.series.writer as writer
from physgate import unit_spelling
from physgate.gate import units
from physgate.series import record as schema
from physgate.series.exceptions import RecordRefusedError
from physgate.series.record import parse_record
from physgate.series.writer import SeriesWriterError, build

PRODUCER: dict[str, object] = {
    "script": {"path": "modules/control/sim.py", "sha256": "0" * 64},
    "loaded": [],
}

Args = dict[str, Any]


def _base() -> Args:
    return {
        "record_id": "step_nominal",
        "title": "Fixture, not a simulation result",
        "axis": "time",
        "x": ("time", "s", [0.0, 0.01, 0.02]),
        "traces": [("position", "m", [0.0, 0.02, 0.05]), ("tilt", "rad", [0.0, -0.01, 0.0])],
        "inputs": {"seed": (7, "dimensionless")},
        "group": "step",
    }


def _as_record(args: Args) -> dict[str, Any]:
    """The record ``args`` describe, spelt without any check the writer makes."""

    def column(triple: Any) -> Any:
        if not isinstance(triple, tuple | list) or len(triple) != 3:
            return triple
        name, unit, values = triple
        return {"name": name, "unit": unit, "values": list(values)}

    inputs = args["inputs"] or {}
    return {
        "format": schema.FORMAT,
        "id": args["record_id"],
        "title": args["title"],
        "group": args["group"],
        "axis": args["axis"],
        "x": column(args["x"]),
        "traces": [column(t) for t in args["traces"]],
        "inputs": {k: {"value": v[0], "unit": v[1]} for k, v in inputs.items()},
        "producer": PRODUCER,
    }


def _writer_says(args: Args) -> bytes | None:
    try:
        return build(
            args["record_id"],
            title=args["title"],
            axis=args["axis"],
            x=args["x"],
            traces=args["traces"],
            inputs=args["inputs"],
            group=args["group"],
            producer=PRODUCER,
        )
    except SeriesWriterError:
        return None


def _schema_says(args: Args) -> bool:
    try:
        parse_record(json.dumps(_as_record(args), allow_nan=True).encode())
    except RecordRefusedError:
        return False
    return True


def _with(change: Callable[[Args], None]) -> Args:
    args = copy.deepcopy(_base())
    change(args)
    return args


def _sample(value: Any) -> Callable[[Args], None]:
    def change(args: Args) -> None:
        args["traces"][0][2][1] = value

    return change


CASES: dict[str, Callable[[Args], None]] = {
    "well formed": lambda a: None,
    "nan sample": _sample(math.nan),
    "infinite sample": _sample(math.inf),
    "boolean sample": _sample(True),
    "string sample": _sample("0.02"),
    "integer sample": _sample(1),
    "huge integer sample": _sample(10**400),
    "x repeats": lambda a: a.update(x=("time", "s", [0.0, 0.0, 0.02])),
    "x decreases": lambda a: a.update(x=("time", "s", [0.0, 0.02, 0.01])),
    "short trace": lambda a: a["traces"].__setitem__(0, ("position", "m", [0.0, 0.1])),
    "two traces one name": lambda a: a["traces"].__setitem__(1, ("position", "rad", [0, 0, 0])),
    "no traces": lambda a: a.update(traces=[]),
    "too many traces": lambda a: a.update(
        traces=[(f"t{n}", "m", [0.0, 0.0, 0.0]) for n in range(schema.MAX_TRACES + 1)]
    ),
    "bad id": lambda a: a.update(record_id="Step"),
    "bad group": lambda a: a.update(group="Step-1"),
    "bad trace name": lambda a: a["traces"].__setitem__(0, ("Pos", "m", [0, 0, 0])),
    "empty unit": lambda a: a["traces"].__setitem__(0, ("position", " ", [0, 0, 0])),
    "arithmetic in a unit": lambda a: a["traces"].__setitem__(0, ("position", "1000*m", [0, 0, 0])),
    "no samples": lambda a: a.update(x=("time", "s", []), traces=[("p", "m", [])]),
    "bad axis": lambda a: a.update(axis="space"),
    "empty title": lambda a: a.update(title=""),
    "long title": lambda a: a.update(title="t" * (schema.MAX_TITLE + 1)),
    "zero frequency": lambda a: a.update(axis="frequency", x=("w", "rad/s", [0.0, 1.0, 2.0])),
    "frequency axis": lambda a: a.update(axis="frequency", x=("w", "rad/s", [0.1, 1.0, 2.0])),
    "huge integer input": lambda a: a.update(inputs={"seed": (10**400, "dimensionless")}),
    "64-bit input": lambda a: a.update(inputs={"seed": (2**63 - 1, "dimensionless")}),
    "boolean input": lambda a: a.update(inputs={"seed": (True, "dimensionless")}),
    "nan input": lambda a: a.update(inputs={"seed": (math.nan, "dimensionless")}),
    "bad input name": lambda a: a.update(inputs={"Seed": (7, "dimensionless")}),
    "input without unit": lambda a: a.update(inputs={"seed": (7, "")}),
    "too many inputs": lambda a: a.update(
        inputs={f"i{n}": (n, "m") for n in range(schema.MAX_INPUTS + 1)}
    ),
    "no inputs": lambda a: a.update(inputs=None),
    "a logarithmic trace": lambda a: a["traces"].__setitem__(0, ("gain", "dB", [0, 0, 0])),
    "a logarithmic unit in a product": lambda a: a["traces"].__setitem__(
        0, ("slope", "dB/decade", [0, 0, 0])
    ),
    "a logarithmic input": lambda a: a.update(inputs={"margin": (6.0, "decibels")}),
    "a decibarn, which is no decibel": lambda a: a["traces"].__setitem__(0, ("p", "db", [0, 0, 0])),
    "a time axis in a length": lambda a: a.update(x=("time", "m", [0.0, 0.01, 0.02])),
    "a time axis in an angle": lambda a: a.update(x=("angle", "rad", [0.0, 0.01, 0.02])),
    "a time axis in a frequency": lambda a: a.update(x=("time", "Hz", [0.0, 0.01, 0.02])),
    "a time axis with no dimension": lambda a: a.update(x=("n", "dimensionless", [0, 1, 2])),
    "a time axis in minutes": lambda a: a.update(x=("time", "minute", [0.0, 0.01, 0.02])),
    "a time axis in one over hertz": lambda a: a.update(x=("time", "1/Hz", [0.0, 0.01, 0.02])),
    "a time axis in V*s/V": lambda a: a.update(x=("time", "V*s/V", [0.0, 0.01, 0.02])),
    "a time axis in a rare time": lambda a: a.update(x=("time", "fortnight", [0.0, 0.01, 0.02])),
    "a frequency axis in a time": lambda a: a.update(axis="frequency", x=("w", "s", [1, 2, 3])),
    "a frequency axis in an angle": lambda a: a.update(axis="frequency", x=("w", "deg", [1, 2, 3])),
    "a frequency axis in rpm": lambda a: a.update(axis="frequency", x=("w", "rpm", [1, 2, 3])),
    "a frequency axis in deg/s": lambda a: a.update(axis="frequency", x=("w", "deg/s", [1, 2, 3])),
}

#: What only the unit registry can answer, so only the schema asks it.
SCHEMA_ALONE: dict[str, Callable[[Args], None]] = {
    "a unit the registry does not know": lambda a: a["traces"].__setitem__(
        0, ("position", "furlong_bogus", [0, 0, 0])
    ),
    "raw sensor counts by a name the registry does not know": lambda a: a["traces"].__setitem__(
        0, ("raw", "LSB", [0, 0, 0])
    ),
    "a time axis in a unit the registry does not know": lambda a: a.update(
        x=("time", "ticks", [0.0, 0.01, 0.02])
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_writer_refuses_exactly_what_the_schema_refuses(case: str) -> None:
    args = _with(CASES[case])
    written = _writer_says(args)
    assert (written is not None) == _schema_says(args), case
    if written is not None:
        parse_record(written)


@pytest.mark.parametrize("case", sorted(SCHEMA_ALONE))
def test_what_only_the_registry_can_answer_is_left_to_the_schema(case: str) -> None:
    args = _with(SCHEMA_ALONE[case])
    assert _writer_says(args) is not None
    assert not _schema_says(args)


def _refusal(**changes: Any) -> str:
    args = copy.deepcopy(_base())
    args.update(changes)
    with pytest.raises(SeriesWriterError) as caught:
        build(args.pop("record_id"), producer=PRODUCER, **args)
    return str(caught.value)


def test_a_decibel_and_a_wrong_axis_are_refused_in_words_that_say_what_to_write() -> None:
    zeros = [0.0, 0.0, 0.0]
    said = _refusal(traces=[("loop_magnitude", "dB", zeros)])
    assert "'dB'" in said and "logarithmic" in said and "plain ratio (dimensionless)" in said
    said = _refusal(x=("angle", "rad", [0.0, 1.0, 2.0]))
    assert "a time axis is in a time (s, ms), and 'rad' is not" in said
    said = _refusal(axis="frequency", x=("w", "ms", [1.0, 2.0, 3.0]))
    assert "a frequency axis is in a reciprocal time (rad/s, Hz), and 'ms' is not" in said


def _parses_as_logarithmic(unit: str) -> bool:
    try:
        units.parse(1, unit)
    except units.UnitRefusedError as exc:
        return "is logarithmic" in str(exc)
    return False


def test_the_writer_s_logarithmic_units_are_exactly_the_registry_s() -> None:
    named = {
        name
        for name, definition in units.UREG._units.items()  # noqa: SLF001 - no public view
        if definition.converter is not None and definition.converter.is_logarithmic
    }
    assert len(named) >= 10, "the registry's logarithmic units were not found"
    # The registry reads a plural s on any name.
    known = {n + s for n in named for s in ("", "s") if _parses_as_logarithmic(n + s)}
    assert set(writer.LOGARITHMIC_UNITS) == known


def test_two_names_of_one_logarithmic_unit_cancel_where_the_registry_cancels_them() -> None:
    names = sorted(writer.LOGARITHMIC_UNITS)
    seen: set[bool] = set()
    for above in names:
        for below in names:
            for axis, unit in (
                (None, f"{above}/{below}"),
                (None, f"{above}**2/{below}"),
                ("time", f"s*{above}/{below}"),
                ("frequency", f"Hz*{above}/{below}"),
            ):
                args = copy.deepcopy(_base())
                if axis is None:
                    args["traces"][0] = ("ratio", unit, [0.0, 0.0, 0.0])
                else:
                    args.update(axis=axis, x=("x", unit, [1.0, 2.0, 3.0]))
                writes, takes = _writer_says(args) is not None, _schema_says(args)
                assert writes == takes, f"{unit!r}: writer {writes}, schema {takes}"
                seen.add(takes)
    assert seen == {True, False}


def test_what_the_writer_says_a_common_unit_measures_is_what_the_registry_says() -> None:
    base = ("[mass]", "[length]", "[time]", "[current]", "[temperature]")
    assert len(writer.UNIT_DIMENSIONS) >= 60
    for unit, powers in writer.UNIT_DIMENSIONS.items():
        says = {name: power for name, power in zip(base, powers, strict=True) if power}
        assert dict(units.parse(1, unit).dimensionality) == says, unit


@pytest.mark.parametrize("axis", ["time", "frequency"])
def test_the_writer_refuses_no_generated_unit_the_schema_takes_and_every_known_wrong_one(
    axis: str,
) -> None:
    rng = random.Random(27122026)
    common = sorted(writer.UNIT_DIMENSIONS)
    others = ["LSB", "fortnight", "kilohertz", "degF", "dB", "Np", "db", "ticks", "inch"]
    others += ["decibel", "dBs", "neper"]
    seen: set[tuple[bool, bool]] = set()
    for _ in range(1500):
        # Mostly times and angles, or an axis that holds would be too rare to prove anything.
        near = ["s", "ms", "Hz", "rad", "min", "rpm"]
        pool = rng.choice([near, common, common + others * 4])
        unit = rng.choice(["", "", "1/"]) + rng.choice(pool)
        for _ in range(rng.randint(0, 2)):
            unit += rng.choice(["*", "/", " / "]) + rng.choice(pool)
            unit += rng.choice(["", "", "**2", "^-1", "**-2"])
        args = copy.deepcopy(_base())
        args.update(axis=axis, x=("x", unit, [1.0, 2.0, 3.0]))
        writes, takes = _writer_says(args) is not None, _schema_says(args)
        assert writes or not takes, f"the writer refuses {unit!r}, and the schema takes it"
        named = set(re.findall(r"[A-Za-z_\u00b5\u03bc\u03a9]+", unit))
        if named <= set(common):
            assert writes == takes, f"{unit!r}: writer {writes}, schema {takes}"
        seen.add((writes, takes))
    assert seen == {(True, True), (False, False), (True, False)}


def test_generated_records_are_written_and_read_back_exactly() -> None:
    rng = random.Random(16102026)
    for _ in range(200):
        n = rng.randint(1, 300)
        times = sorted({rng.uniform(0, 10) for _ in range(n)})
        traces = [
            (f"t{k}", rng.choice(["m", "rad", "V", "m/s", "dimensionless"]),
             [rng.choice([rng.uniform(-1e3, 1e3), rng.randint(-5, 5), 0.0]) for _ in times])
            for k in range(rng.randint(1, 5))
        ]  # fmt: skip
        args = copy.deepcopy(_base())
        args.update(x=("time", "s", times), traces=traces)
        written = _writer_says(args)
        assert written is not None
        record = parse_record(written)
        for trace, (_, _, values) in zip(record.traces, traces, strict=True):
            assert [struct.pack("<d", v) for v in trace.values] == [
                struct.pack("<d", float(v)) for v in values
            ]


def test_the_writer_s_constants_are_the_schema_s() -> None:
    for name in (
        "FORMAT",
        "MAX_SAMPLES",
        "MAX_TRACES",
        "MAX_FILE_BYTES",
        "MAX_RECORDS_PER_SESSION",
        "MAX_SESSION_BYTES",
        "MAX_INPUTS",
        "MAX_LOADED",
        "MAX_TITLE",
        "MAX_PATH",
        "MAX_ROOTS",
        "MAX_INPUT_INTEGER",
        "NAME_PATTERN",
    ):
        assert getattr(writer, name) == getattr(schema, name), name
    assert unit_spelling.PATTERN == writer.UNIT_GRAMMAR_PATTERN
    assert schema.UNIT_GRAMMAR is unit_spelling.UNIT_SPELLING


ALLOWED_IMPORTS = {
    "__future__",
    "contextlib",
    "errno",
    "hashlib",
    "importlib",
    "json",
    "math",
    "os",
    "re",
    "stat",
    "sys",
    "sysconfig",
}


def test_the_writer_imports_only_the_standard_library_it_names() -> None:
    tree = ast.parse(writer.__loader__.get_source(writer.__name__) or "")  # type: ignore[union-attr]
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported, "the fence saw no import at all"
    assert imported <= ALLOWED_IMPORTS, imported - ALLOWED_IMPORTS


def test_the_writer_parses_as_python_3_9() -> None:
    source = writer.__loader__.get_source(writer.__name__) or ""  # type: ignore[union-attr]
    assert source
    ast.parse(source, feature_version=(3, 9))
    assert "strict=" not in source  # zip(..., strict=...) arrived in 3.10
