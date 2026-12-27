"""Write one simulation run's output as a series record, from a role session's own script.

This file is copied, byte for byte, into every run at ``.physgate/lib/series_writer.py``,
where a role session's scripts import it. It runs on the session's interpreter, which may
be as old as Python 3.9 and has only the standard library: nothing here imports anything
else, and a test holds it to that.

**It is a convenience, not the authority.** When the session ends, the orchestrator reads
every record from the session's outbox and validates it against the record schema; that
check decides. This file only spares a role the refusal: it writes the format exactly, and
refuses early what the schema would refuse, with one exception. Whether a unit is one the
physics gate's registry knows is the schema's question alone, and so is what an axis in a unit
this file has no entry for measures. A record written here in a unit the registry does not know
(``LSB``, ``ticks``) is refused when the session ends, and the attempt with it, and it cannot be
taken back: write raw counts in ``count`` and a plain number in ``dimensionless``.

**What it records about the code.** The record names the script that ran (the program's
``__main__``) and every file of code the process had loaded from outside the interpreter's
own installation, each with the digest of its bytes now. The interpreter's own site hook
(``sitecustomize`` loaded from its standard library, which Ubuntu links to ``/etc``) is part
of that installation and is not named. Paths inside the worktree are written relative to it;
anything else is written as it is, absolute, and the orchestrator refuses a record whose
code ran from anywhere but the module and the interpreter's own installation. Write the
record after the simulation, from the script that ran it.

**What it claims.** The record names what this process reports of itself, and this process is
the session's: what it names is not shown to be what ran, and the harness does not run the
script again. No record is written here while a compiled file lies where the interpreter reads
one in place of a worktree module's source, which catches such a file left there by accident (a
script run with ``-E``); a process that runs other code can also leave this check out.

**On a run's tool environment.** Where the session's environment names the run's recorded
tool environment (``PHYSGATE_SERIES_ENVIRONMENT``: its roots and its digest), every file of
code under those roots is named once, by the environment's digest, and nothing else is left
out: the running interpreter's own places are named file by file like any other code, since
a session can make them its own (a virtual environment, ``PYTHONHOME``). The orchestrator
then seals the record only on the run's own environment.

Use, from a script under the module directory::

    import os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    while not os.path.isfile(os.path.join(here, ".physgate", "lib", "series_writer.py")):
        here = os.path.dirname(here)
    sys.path.insert(0, os.path.join(here, ".physgate", "lib"))
    import series_writer

    series_writer.record(
        "step_nominal",
        title="Position step, nominal case",
        axis="time",
        x=("time", "s", times),
        traces=[("position", "m", xs), ("tilt", "rad", thetas)],
        inputs={"seed": (7, "dimensionless"), "step": (0.1, "m")},
        group="step",
    )

The record lands in ``.physgate/series/<id>.json``. Each id is written once: a second record
under an id already used, from this command or an earlier one, is refused, and the script
records the run under a new id. Nothing in the outbox is read back.

**The extractors.** A quantity read off a record is checked against the record by the
functions at the end of this file, the very ones the orchestrator runs, so a role computes the
value it reports exactly as the check will: ``series_writer.extract("phase_margin", omega=ws,
magnitude=mags, phase=phases)`` on a loop's frequency response (angular frequency in rad/s,
magnitude as a ratio, phase in rad), or ``series_writer.extract("max_abs", values=thetas)`` on a
time trace. Report what this returns on the samples you recorded: a value computed another
way, or on a finer grid than the one recorded, can differ by more than three significant
figures, and is then refused.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import importlib.machinery
import importlib.util
import json
import math
import os
import re
import stat
import sys
import sysconfig

#: The format marker, the bounds and the name and unit spellings: the record schema's own,
#: held equal to it by a test.
FORMAT = "series.v1"
MAX_SAMPLES = 100_000
MAX_TRACES = 32
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_RECORDS_PER_SESSION = 256
MAX_SESSION_BYTES = 64 * 1024 * 1024
MAX_INPUTS = 64
MAX_LOADED = 256
MAX_TITLE = 200
MAX_PATH = 512
MAX_ROOTS = 16
MAX_INPUT_INTEGER = 2**63 - 1
NAME_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"
_UNIT_FACTOR = r"[A-Za-z_\u00b5\u03bc\u03a9]+(?:(?:\*\*|\^)-?[0-9]{1,2})?"
_UNIT_DENOMINATOR = rf"\([ ]*{_UNIT_FACTOR}(?:[ ]*\*[ ]*{_UNIT_FACTOR})*[ ]*\)"
_UNIT_TERM = rf"[ ]*\*[ ]*{_UNIT_FACTOR}|[ ]*/[ ]*(?:{_UNIT_FACTOR}|{_UNIT_DENOMINATOR})"
UNIT_GRAMMAR_PATTERN = rf"(?:1|{_UNIT_FACTOR})(?:{_UNIT_TERM})*"

#: Where records go, relative to the worktree.
OUTBOX = os.path.join(".physgate", "series")

#: The variable through which the orchestrator tells a session's scripts the run's tool
#: environment: its roots and its manifest digest, as JSON.
ENVIRONMENT_VARIABLE = "PHYSGATE_SERIES_ENVIRONMENT"

_NAME = re.compile(NAME_PATTERN)
_UNIT = re.compile(UNIT_GRAMMAR_PATTERN)

#: Every name the registry reads as a logarithmic unit, plurals included, by the unit it names: a
#: test holds the names equal to the registry's. The case counts: ``db`` is a decibarn there.
LOGARITHMIC_UNITS = {
    name + plural: names[0]
    for names in (
        ("dB", "decibel"),
        ("dBm", "decibelmilliwatt"),
        ("dBu", "decibelmicrowatt"),
        ("dBW", "decibelwatt"),
        ("Np", "neper"),
        ("decade",),
        ("oct", "octave"),
    )
    for name in names
    for plural in ("", "s")
}


def _dimensions() -> dict[str, tuple[int, int, int, int, int]]:
    table = {
        (0, 0, 1, 0, 0): "s sec second seconds ms millisecond milliseconds us \u00b5s \u03bcs "
        "microsecond microseconds ns nanosecond nanoseconds min minute minutes h hr hour hours "
        "d day days",
        (0, 0, -1, 0, 0): "Hz hertz mHz kHz MHz GHz rpm",
        (0, 0, 0, 0, 0): "dimensionless rad radian radians mrad deg degree degrees revolution "
        "revolutions turn turns cycle cycles count counts percent",
        (0, 1, 0, 0, 0): "m meter meters metre metres mm millimeter millimeters cm km um "
        "\u00b5m \u03bcm",
        (1, 0, 0, 0, 0): "kg kilogram g gram grams",
        (0, 0, 0, 1, 0): "A ampere amperes amp mA",
        (0, 0, 0, 0, 1): "K kelvin degC",
        (1, 1, -2, 0, 0): "N newton newtons",
        (1, 2, -2, 0, 0): "J joule joules",
        (1, 2, -3, 0, 0): "W watt watts",
        (1, 2, -3, -1, 0): "V volt volts mV",
        (1, 2, -3, -2, 0): "ohm \u03a9",
        (1, -1, -2, 0, 0): "Pa",
    }
    return {name: powers for powers, names in table.items() for name in names.split(" ")}


#: What the units a script commonly writes measure, as powers of mass, length, time, current and
#: temperature: a test holds each to the registry. A unit that is not here is not judged here.
UNIT_DIMENSIONS = _dimensions()


# The spelling a refused unit has in the unit grammar: the end of ``physgate.unit_spelling``,
# byte for byte (a test holds it), as this file imports nothing from physgate.
_SPELLING_TOKEN = re.compile(r"[ ]*([A-Za-z_\u00b5\u03bc\u03a9]+|[0-9]+|\*\*|[-^*/()])")


def accepted_spelling(unit: str, longest: int) -> str | None:
    """The spelling the unit grammar takes for ``unit``, read as the registry reads it, or None.

    The unit is read with brackets nested, a power on a bracket and a quotient in one: named
    units (the grammar's letters), the number 1, ``*``, ``/``, and a power ``**`` or ``^`` of a
    whole number, with the registry's precedence. Anything else (another number, a fraction, a
    power of a power, a letter the grammar does not take) has no spelling. The spelling is a
    product of the units named, each once, in the order they first appear: those with a
    positive power first, joined by ``*`` (``1`` where there is none), then each with a negative
    power after a ``/``. None where a power is over 99 or the spelling over ``longest``.
    """
    if len(unit) > 2 * longest:
        return None
    tokens: list[str] = []
    at, end = 0, len(unit.rstrip(" "))
    while at < end:
        found = _SPELLING_TOKEN.match(unit, at)
        if found is None:
            return None
        tokens.append(found.group(1))
        at = found.end()
    try:
        powers, at = _spelling_product(tokens, 0)
    except ValueError:
        return None
    if at != len(tokens) or any(abs(power) > 99 for power in powers.values()):
        return None
    above = [n if p == 1 else f"{n}**{p}" for n, p in powers.items() if p > 0]
    below = [n if p == -1 else f"{n}**{-p}" for n, p in powers.items() if p < 0]
    spelling = "*".join(above) or "1"
    for factor in below:
        spelling += "/" + factor
    return spelling if len(spelling) <= longest else None


def _spelling_product(tokens: list[str], at: int) -> tuple[dict[str, int], int]:
    """Terms joined by ``*`` and ``/`` from ``tokens[at]``: their powers, and where they end."""
    powers, at = _spelling_term(tokens, at)
    while at < len(tokens) and tokens[at] in ("*", "/"):
        sign = 1 if tokens[at] == "*" else -1
        more, at = _spelling_term(tokens, at + 1)
        for name, power in more.items():
            powers[name] = powers.get(name, 0) + sign * power
    return {name: power for name, power in powers.items() if power != 0}, at


def _spelling_term(tokens: list[str], at: int) -> tuple[dict[str, int], int]:
    """A named unit, 1 or a bracket, with its power, from ``tokens[at]``.

    Raises:
        ValueError: the tokens hold no such term there.
    """
    if at >= len(tokens):
        raise ValueError(at)
    token = tokens[at]
    if token == "(":
        powers, at = _spelling_product(tokens, at + 1)
        if at >= len(tokens) or tokens[at] != ")":
            raise ValueError(at)
        at += 1
    elif token == "1":
        powers, at = {}, at + 1
    elif token[0] not in "0123456789-^*/()":
        powers, at = {token: 1}, at + 1
    else:
        raise ValueError(at)
    if at < len(tokens) and tokens[at] in ("**", "^"):
        sign = -1 if at + 1 < len(tokens) and tokens[at + 1] == "-" else 1
        at += 2 if sign == -1 else 1
        if at >= len(tokens) or not tokens[at].isdigit() or len(tokens[at]) > 2:
            raise ValueError(at)
        exponent = sign * int(tokens[at])
        powers, at = {name: power * exponent for name, power in powers.items()}, at + 1
    return powers, at


#: One factor of an accepted spelling: whether it is divided by, its name and its power.
_SPELT_FACTOR = re.compile(r"(/)?([A-Za-z_\u00b5\u03bc\u03a9]+)(?:\*\*([0-9]+))?")


class SeriesWriterError(ValueError):
    """The record cannot be written as given; the message says why."""


def worktree() -> str:
    """The worktree this writer serves: two levels above ``.physgate/lib``.

    Raises:
        SeriesWriterError: this file is not at ``.physgate/lib/series_writer.py``.
    """
    here = os.path.dirname(os.path.realpath(__file__))
    lib, physgate_dir = os.path.basename(here), os.path.basename(os.path.dirname(here))
    if lib != "lib" or physgate_dir != ".physgate":
        msg = "the series writer runs from .physgate/lib in a worktree, and this copy does not"
        raise SeriesWriterError(msg)
    return os.path.dirname(os.path.dirname(here))


def _name(value: object, what: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        msg = f"{what} {value!r} is not a lower-case name of letters, digits and underscores"
        raise SeriesWriterError(msg)
    return value


def _unit(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        msg = f"{what} has no unit; every axis carries one"
        raise SeriesWriterError(msg)
    if len(value) > 64 or not _UNIT.fullmatch(value):
        spelling = accepted_spelling(value, 64)
        msg = (
            f"{what} has the unit {value!r}, which is not a product of named units with small "
            "integer powers (for example m, rad/s, kg*m/s**2, 1/(rad*s)), in at most 64 "
            "characters" + ("" if spelling is None else f"; write it as {spelling}")
        )
        raise SeriesWriterError(msg)
    logarithmic: dict[str, int] = {}
    for name, power in _unit_powers(value):
        if name in LOGARITHMIC_UNITS:
            # Two names of one unit cancel, as they do in the registry.
            unit = LOGARITHMIC_UNITS[name]
            logarithmic[unit] = logarithmic.get(unit, 0) + power
    if any(logarithmic.values()):
        msg = (
            f"{what} has the unit {value!r}, which is logarithmic, and no conversion of one is "
            "right for both an amplitude and a power: write the magnitude as a plain ratio "
            "(dimensionless)"
        )
        raise SeriesWriterError(msg)
    return value


def _unit_powers(unit: str) -> list[tuple[str, int]]:
    """Each unit named in ``unit`` with its power, one that cancels left out.

    Empty for a unit whose accepted spelling is too long: the schema alone judges it.
    """
    found = _SPELT_FACTOR.findall(accepted_spelling(unit, 64) or "")
    return [(name, int(power or 1) * (-1 if below else 1)) for below, name, power in found]


def _require_axis_unit(axis: str, unit: str) -> None:
    """Refuse an x unit known to measure something else than ``axis`` does.

    Only where every unit it names is in :data:`UNIT_DIMENSIONS`; any other is the schema's to
    judge, so no unit the schema would take is refused here.

    Raises:
        SeriesWriterError: the unit is no time on a time axis, or no reciprocal time on a
            frequency axis.
    """
    powers = [0, 0, 0, 0, 0]
    if accepted_spelling(unit, 64) is None:
        return
    for name, power in _unit_powers(unit):
        if name not in UNIT_DIMENSIONS:
            return
        for n, dimension in enumerate(UNIT_DIMENSIONS[name]):
            powers[n] += power * dimension
    if powers != [0, 0, 1 if axis == "time" else -1, 0, 0]:
        what = "a time (s, ms)" if axis == "time" else "a reciprocal time (rad/s, Hz)"
        msg = f"a {axis} axis is in {what}, and {unit!r} is not"
        raise SeriesWriterError(msg)


def _number(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        msg = f"{what} is not a number"
        raise SeriesWriterError(msg)
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        msg = f"{what} is not a finite number"
        raise SeriesWriterError(msg)
    return number


def _column(column: object, what: str) -> dict[str, object]:
    if not isinstance(column, (tuple, list)) or len(column) != 3:
        msg = f"{what} is a (name, unit, values) triple"
        raise SeriesWriterError(msg)
    name, unit, values = column
    _name(name, f"{what}'s name")
    _unit(unit, what)
    if isinstance(values, (str, bytes)) or not hasattr(values, "__len__"):
        msg = f"{what}'s values are a sequence of numbers"
        raise SeriesWriterError(msg)
    if not 1 <= len(values) <= MAX_SAMPLES:
        msg = f"{what} holds between 1 and {MAX_SAMPLES} samples"
        raise SeriesWriterError(msg)
    numbers = [_number(v, f"{what}'s sample {n}") for n, v in enumerate(values)]
    return {"name": name, "unit": unit, "values": numbers}


def _input(name: object, given: object) -> dict[str, object]:
    _name(name, "an input")
    if not isinstance(given, (tuple, list)) or len(given) != 2:
        msg = f"the input {name!r} is a (value, unit) pair"
        raise SeriesWriterError(msg)
    value, unit = given
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        msg = f"the input {name!r} is not a number"
        raise SeriesWriterError(msg)
    if isinstance(value, int) and abs(value) > MAX_INPUT_INTEGER:
        msg = f"the input {name!r} is an integer larger than {MAX_INPUT_INTEGER}"
        raise SeriesWriterError(msg)
    if isinstance(value, float):
        _number(value, f"the input {name!r}")
    return {"value": value, "unit": _unit(unit, f"the input {name!r}")}


def build(
    record_id: str,
    *,
    title: str,
    axis: str,
    x: object,
    traces: object,
    inputs: object,
    group: object,
    producer: dict[str, object],
) -> bytes:
    """The bytes of a record, or the reason it cannot be one. Pure: it writes nothing.

    Raises:
        SeriesWriterError: an argument is not one the record format admits.
    """
    _name(record_id, "the record id")
    if not isinstance(title, str) or not 1 <= len(title) <= MAX_TITLE:
        msg = f"a title is between 1 and {MAX_TITLE} characters"
        raise SeriesWriterError(msg)
    if axis not in ("time", "frequency"):
        msg = "the axis is 'time' or 'frequency'"
        raise SeriesWriterError(msg)
    if group is not None:
        _name(group, "the group")
    x_column = _column(x, "the x axis")
    _require_axis_unit(axis, str(x_column["unit"]))
    x_values: list[float] = x_column["values"]  # type: ignore[assignment]
    for n in range(1, len(x_values)):
        if x_values[n] <= x_values[n - 1]:
            msg = "the x axis does not strictly increase"
            raise SeriesWriterError(msg)
    if axis == "frequency" and x_values[0] <= 0:
        msg = "a frequency axis holds only positive frequencies"
        raise SeriesWriterError(msg)
    if isinstance(traces, (str, bytes)) or not isinstance(traces, (tuple, list)):
        msg = "the traces are a list of (name, unit, values) triples"
        raise SeriesWriterError(msg)
    if not 1 <= len(traces) <= MAX_TRACES:
        msg = f"a record holds between 1 and {MAX_TRACES} traces"
        raise SeriesWriterError(msg)
    columns = [_column(trace, f"the trace {n}") for n, trace in enumerate(traces)]
    names = [c["name"] for c in columns]
    if len(set(names)) != len(names):
        msg = "two traces share a name"
        raise SeriesWriterError(msg)
    for column in columns:
        if len(column["values"]) != len(x_values):  # type: ignore[arg-type]
            msg = f"the trace {column['name']!r} does not have one value per x"
            raise SeriesWriterError(msg)
    given = {} if inputs is None else inputs
    if not isinstance(given, dict) or len(given) > MAX_INPUTS:
        msg = f"the inputs are a mapping of at most {MAX_INPUTS} (value, unit) pairs"
        raise SeriesWriterError(msg)
    record: dict[str, object] = {
        "format": FORMAT,
        "id": record_id,
        "title": title,
        "group": group,
        "axis": axis,
        "x": x_column,
        "traces": columns,
        "inputs": {name: _input(name, pair) for name, pair in given.items()},
        "producer": producer,
    }
    data = json.dumps(record, allow_nan=False, ensure_ascii=True).encode("ascii")
    if len(data) > MAX_FILE_BYTES:
        msg = f"the record is {len(data)} bytes; a record holds at most {MAX_FILE_BYTES}"
        raise SeriesWriterError(msg)
    return data


def _interpreter_roots() -> list[str]:
    roots = {sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix}
    paths = sysconfig.get_paths()
    for key in ("stdlib", "platstdlib", "purelib", "platlib"):
        if key in paths:
            roots.add(paths[key])
    return sorted({os.path.realpath(root) for root in roots if root})


def _standard_library() -> set[str]:
    """The interpreter's standard-library directories, as its paths spell them and as they are."""
    paths = sysconfig.get_paths()
    found = {paths[key] for key in ("stdlib", "platstdlib") if paths.get(key)}
    return {spelling for d in found for spelling in (os.path.abspath(d), os.path.realpath(d))}


def _own_site_hook(name: str, found: str, standard_library: set[str]) -> bool:
    """Whether ``found`` is the interpreter's own site hook, loaded from its standard library.

    A distribution may keep that file outside the installation and link it in: Debian and
    Ubuntu link ``<stdlib>/sitecustomize.py`` to ``/etc/python3.X/sitecustomize.py``, which
    then runs in every process. It is judged by the place it was loaded from, not by where
    the link leads; the same module found anywhere else is named like any other code.
    """
    return name == "sitecustomize" and os.path.dirname(os.path.abspath(found)) in standard_library


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


#: How a file of code is opened to be digested: never through a link at its last step, and
#: without waiting on a pipe or a device, so that what is digested is the regular file the
#: descriptor holds, judged on that descriptor and not on the path a second time.
_READ_CODE = (
    os.O_RDONLY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_CLOEXEC", 0)
)


def _digest(path: str) -> str | None:
    """The digest of the regular file at ``path``, or ``None`` if there is none there now."""
    try:
        fd = os.open(path, _READ_CODE)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return None  # a link where the file was: not the file that was loaded
        raise
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return None
        return hashlib.sha256(handle.read()).hexdigest()


def _shown(path: str, base: str) -> str:
    return os.path.relpath(path, base).replace(os.sep, "/") if _under(path, base) else path


_DIGEST = re.compile(r"[0-9a-f]{64}")


def _environment_refused(why: str) -> SeriesWriterError:
    return SeriesWriterError(
        f"the tool environment this session was told ({ENVIRONMENT_VARIABLE}) {why}, so no "
        "record can name it"
    )


def _plain_root(root: object) -> bool:
    return (
        isinstance(root, str)
        and 0 < len(root) <= MAX_PATH
        and root.startswith("/")
        and not root.startswith("//")
        and "\0" not in root
        and ".." not in root.split("/")
        and os.path.normpath(root) == root
    )


def told_environment() -> dict[str, object] | None:
    """The run's tool environment as the session was told it, or ``None`` if it was told none.

    Raises:
        SeriesWriterError: it was told in a form a record cannot name, or the process may run
            cached bytecode from outside the environment (a cache prefix), which Python runs in
            place of a source file whose stamp it matches.
    """
    given = os.environ.get(ENVIRONMENT_VARIABLE)
    if given is None:
        return None
    try:
        told = json.loads(given)
    except ValueError:
        raise _environment_refused("is not JSON") from None
    if not isinstance(told, dict) or set(told) != {"roots", "sha256"}:
        raise _environment_refused("does not name exactly its roots and its digest")
    roots, digest = told["roots"], told["sha256"]
    if (
        not isinstance(roots, list)
        or not 1 <= len(roots) <= MAX_ROOTS
        or not all(_plain_root(root) for root in roots)
    ):
        msg = f"does not name between 1 and {MAX_ROOTS} roots by absolute, plain paths"
        raise _environment_refused(msg)
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise _environment_refused("does not name its digest as 64 hexadecimal digits")
    if getattr(sys, "pycache_prefix", None):
        msg = (
            "is not named from this process: its bytecode cache is kept elsewhere "
            f"({sys.pycache_prefix}), and a cached file there runs in place of the "
            "environment's source"
        )
        raise _environment_refused(msg)
    return {"roots": roots, "sha256": digest}


def _compiled_in_place(base: str) -> str | None:
    """Why no record is written from this process for the code it loaded from the worktree.

    ``None`` where nothing here says so. The interpreter runs a module's compiled file in place
    of its source whenever the file's header names the source's time and size, and it reads such
    a file even where it is told to write none; so the source's bytes, which the record names,
    may not be the code that ran.
    Every module loaded from the worktree by a loader must have been loaded by the source loader
    (one with no loader is an object the script made itself, and the script is named), and no
    compiled file may lie where the interpreter reads one for it: its cache
    (``importlib.util.cache_from_source``, which follows a cache prefix where one is set) or a
    ``.pyc`` beside the source. This file itself is left out: it cannot judge its own compiled
    form, and a cache of it is one of the files the orchestrator looks for when the session
    ends. The check is made now, in this process, and says nothing of a compiled file that was
    there at import and is gone.
    """
    own = os.path.realpath(__file__)
    for module in list(sys.modules.values()):
        found = getattr(module, "__file__", None)
        if not isinstance(found, str):
            continue
        path = os.path.realpath(found)
        if path == own or not _under(path, base):
            continue
        shown = _shown(path, base)
        spec = getattr(module, "__spec__", None)
        loader = getattr(spec, "loader", None) or getattr(module, "__loader__", None)
        # A module object with no loader was made by the script itself, which the record names.
        if loader is not None and not isinstance(loader, importlib.machinery.SourceFileLoader):
            return f"{shown} was not loaded from its source, so its source is not the code that ran"
        stem, suffix = os.path.splitext(path)
        places = [stem + ".pyc"]
        if suffix == ".py":
            places.insert(0, importlib.util.cache_from_source(path))
        for place in places:
            if os.path.lexists(place):
                return (
                    f"compiled code lies at {_shown(place, base)}, where the interpreter reads it "
                    f"in place of {shown}'s source, so that source may not be the code that ran; "
                    "remove that compiled file and run the script again with the plain python3 "
                    "the session is given, or python3 -B, and not with -E or -I, which ignore "
                    "the variable that keeps it from writing compiled files"
                )
    return None


def producer(base: str) -> dict[str, object]:
    """The code that is producing a record now: the running script, and what it loaded.

    Where the session was told the run's tool environment, every file under its roots is named
    once, by the environment's digest, and every other file outside the worktree by its path:
    the running interpreter's own places are then not left out, since a session can make them
    its own (a virtual environment, ``PYTHONHOME``). Where it was told none, the interpreter's
    own installation is left out, as it always was.

    Raises:
        SeriesWriterError: there is no script (an interactive session or ``-c``), more files
            of code are loaded than a record may name, the environment was told in a form
            a record cannot name, or code it loaded from the worktree may not be its source
            (:func:`_compiled_in_place`).
    """
    main = getattr(sys.modules.get("__main__"), "__file__", None)
    if not main:
        msg = "a record is written from a script file, and this process runs none"
        raise SeriesWriterError(msg)
    script = os.path.realpath(main)
    environment = told_environment()
    if environment is None:
        roots = _interpreter_roots()
        standard_library = _standard_library()
    else:
        named_roots: list[str] = environment["roots"]  # type: ignore[assignment]
        roots = sorted({os.path.realpath(root) for root in named_roots})
        # The site hook is left out only as the environment's own: loaded from a standard
        # library that itself lies in the environment's roots.
        standard_library = {
            d for d in _standard_library() if any(_under(os.path.realpath(d), r) for r in roots)
        }
    loaded = set()
    for name, module in list(sys.modules.items()):
        found = getattr(module, "__file__", None)
        if not isinstance(found, str) or _own_site_hook(name, found, standard_library):
            continue
        path = os.path.realpath(found)
        if path == script or any(_under(path, root) for root in roots):
            continue
        loaded.add(path)
    compiled = _compiled_in_place(base)
    if compiled is not None:
        raise SeriesWriterError(f"no record is written from this process: {compiled}")
    script_digest = _digest(script)
    if script_digest is None:
        msg = f"the script {script} is not a regular file now, so its code cannot be named"
        raise SeriesWriterError(msg)
    digests = {path: _digest(path) for path in sorted(loaded)}
    named = [{"path": _shown(p, base), "sha256": d} for p, d in digests.items() if d is not None]
    if len(named) > MAX_LOADED:
        msg = f"the process loaded {len(named)} files of code; a record names at most {MAX_LOADED}"
        raise SeriesWriterError(msg)
    produced: dict[str, object] = {
        "script": {"path": _shown(script, base), "sha256": script_digest},
        "loaded": named,
    }
    if environment is not None:
        produced["environment"] = environment
    return produced


#: How a record is opened: made new, in the outbox itself, never through a link. A name already
#: there is never written through, whoever put it there.
_CREATE = (
    os.O_WRONLY
    | os.O_CREAT
    | os.O_EXCL
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_CLOEXEC", 0)
)


def _write_all(fd: int, data: bytes) -> None:
    """Write ``data`` to ``fd`` and sync it, then close it."""
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


#: How a directory on the way to the outbox is held: as itself, never through a link.
_DIRECTORY = os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
#: How the outbox itself is held, to make a record in it by name. Seatbelt refuses opening it
#: to read (it is read-denied whole) but grants a search-only descriptor, which is all a
#: name made in it needs (``O_SEARCH``, Darwin's ``O_EXEC | O_DIRECTORY``; measured on
#: Claude Code 2.1.301). Elsewhere a path-only descriptor where there is one, else a plain one.
_DARWIN_O_EXEC = 0x40000000


def _outbox_mode() -> int:
    if sys.platform == "darwin":
        return _DIRECTORY | _DARWIN_O_EXEC
    return _DIRECTORY | getattr(os, "O_PATH", os.O_RDONLY)


def _open_dir(name: str, parent: int, mode: int) -> int:
    """Make the directory ``name`` in ``parent`` if it is missing, and hold it.

    Made and then opened by name in ``parent``'s descriptor, never through a link: if the name
    is a link, or anything but a directory, by the time it is opened, the open fails and nothing
    is written. An existing directory is taken as found, without looking at it, since the
    outbox may not be looked at.
    """
    with contextlib.suppress(FileExistsError):
        os.mkdir(name, 0o755, dir_fd=parent)
    try:
        return os.open(name, mode, dir_fd=parent)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            msg = (
                f"{name} in the worktree's .physgate is not a directory of its own (a link or a "
                "file is there): no record is written through it"
            )
            raise SeriesWriterError(msg) from None
        raise


def _open_outbox(base: str) -> int:
    """Hold the outbox, reached from the worktree one directory at a time, never by a link."""
    worktree_fd = os.open(base, os.O_RDONLY | _DIRECTORY)
    try:
        physgate_fd = _open_dir(".physgate", worktree_fd, os.O_RDONLY | _DIRECTORY)
    finally:
        os.close(worktree_fd)
    try:
        return _open_dir(os.path.basename(OUTBOX), physgate_fd, _outbox_mode())
    finally:
        os.close(physgate_fd)


def _taken(record_id: str) -> SeriesWriterError:
    return SeriesWriterError(
        f"the record {record_id!r} is already in the outbox, and a record is never written "
        "over: record this run under a new id"
    )


def _open_new(outbox: int, record_id: str) -> int:
    """Make the record's file, new and empty, in the held outbox; return it open for writing.

    Every check after this is made on the descriptor, never on the name again.

    Raises:
        SeriesWriterError: something is already at its name, or the file made there has a
            second name somewhere (another name could read what is written into it).
    """
    try:
        fd = os.open(record_id + ".json", _CREATE, 0o644, dir_fd=outbox)
    except FileExistsError:
        raise _taken(record_id) from None
    try:
        try:
            made = os.fstat(fd)
        except PermissionError:
            if sys.platform != "darwin":
                raise
            # Seatbelt denies the outbox whole, the metadata of an entry included, even
            # through the descriptor that made it. There nothing can add a name to an entry
            # either: linking one out, or opening it, is refused to every process of the
            # session (measured on Claude Code 2.1.301, from the writing command and from a
            # process that outlived an earlier one).
            return fd
        if not stat.S_ISREG(made.st_mode) or made.st_nlink != 1:
            msg = (
                f"the file made for the record {record_id!r} has {made.st_nlink} names, and "
                "another name could read what is written: nothing was written, and the record "
                "is refused when the session ends; record this run under a new id"
            )
            raise SeriesWriterError(msg)
    except BaseException:
        os.close(fd)
        raise
    return fd


def record(
    record_id: str,
    *,
    title: str,
    axis: str,
    x: object,
    traces: object,
    inputs: object = None,
    group: object = None,
) -> str:
    """Write one record into the worktree's outbox; return its path.

    The outbox is written blind: nothing in it is listed, looked at or read back, because a
    role session's shell may not read it. The record's file is made new in the outbox, empty,
    and checked to have no other name before anything is written into it; only then are the
    bytes written and synced. A record cut short is refused when the session ends. An id is
    written once: a name already in the outbox is never written through or replaced.

    The session's bounds on the count and the bytes of its records
    (:data:`MAX_RECORDS_PER_SESSION`, :data:`MAX_SESSION_BYTES`) are the collector's alone to
    hold, and a record beyond them is set aside there.

    Raises:
        SeriesWriterError: the record is not one the format admits, or its id is taken.
    """
    base = worktree()
    data = build(
        record_id,
        title=title,
        axis=axis,
        x=x,
        traces=traces,
        inputs=inputs,
        group=group,
        producer=producer(base),
    )
    outbox = _open_outbox(base)
    try:
        fd = _open_new(outbox, record_id)
    finally:
        os.close(outbox)
    _write_all(fd, data)
    return os.path.join(base, OUTBOX, record_id + ".json")


# ── extractors: reading a quantity off a record's own samples ─────────────────────────────

FREQUENCY_EXTRACTORS = (
    "phase_margin",
    "gain_crossover_frequency",
    "gain_margin_upper",
    "gain_margin_lower",
    "stability_margin",
    "sensitivity_peak",
    "complementary_sensitivity_peak",
    "delay_margin",
)
TIME_EXTRACTORS = ("max", "min", "max_abs", "final")


def _unwrapped(phase: list[float]) -> list[float]:
    out = [phase[0]]
    for value in phase[1:]:
        step = value - out[-1]
        step -= 2 * math.pi * round(step / (2 * math.pi))
        out.append(out[-1] + step)
    return out


def _wrapped(angle: float) -> float:
    """``angle`` in (-pi, pi]."""
    folded = math.fmod(angle + math.pi, 2 * math.pi)
    if folded <= 0:
        folded += 2 * math.pi
    return folded - math.pi


def _gain_crossings(
    omega: list[float], magnitude: list[float], phase: list[float]
) -> list[tuple[float, float]]:
    """Every (angular frequency, phase margin) where the loop's magnitude crosses one.

    Between two samples the crossing is interpolated linearly in log frequency, its place set
    by the log of the magnitude, and the unwrapped phase is interpolated at that place; a
    sample at exactly one is a crossing of its own.
    """
    phases = _unwrapped(phase)
    logs = [math.log(m) for m in magnitude]
    found: list[tuple[float, float]] = []
    for k in range(len(omega)):
        a = logs[k]
        if a == 0:
            found.append((omega[k], _wrapped(math.pi + phases[k])))
            continue
        if k + 1 < len(omega):
            b = logs[k + 1]
            if b != 0 and a * b < 0:
                t = a / (a - b)
                lw = math.log(omega[k]) + t * (math.log(omega[k + 1]) - math.log(omega[k]))
                at = phases[k] + t * (phases[k + 1] - phases[k])
                found.append((math.exp(lw), _wrapped(math.pi + at)))
    return found


def _phase_crossing_gain_margins(magnitude: list[float], phase: list[float]) -> list[float]:
    """Every gain margin: one over the magnitude where the unwrapped phase crosses an odd pi."""
    phases = _unwrapped(phase)
    logs = [math.log(m) for m in magnitude]
    margins: list[float] = []
    for k in range(len(phases) - 1):
        lo, hi = sorted((phases[k], phases[k + 1]))
        first = math.ceil((lo - math.pi) / (2 * math.pi))
        last = math.floor((hi - math.pi) / (2 * math.pi))
        for n in range(first, last + 1):
            target = math.pi + 2 * math.pi * n
            if phases[k + 1] == phases[k]:
                continue
            if target == phases[k + 1] and k + 2 < len(phases):
                continue  # counted at the next segment's start
            t = (target - phases[k]) / (phases[k + 1] - phases[k])
            margins.append(1.0 / math.exp(logs[k] + t * (logs[k + 1] - logs[k])))
    return margins


def _need(found: list[float], what: str) -> list[float]:
    if not found:
        msg = f"the record shows no {what} on its grid, so the value cannot be read off it"
        raise SeriesWriterError(msg)
    return found


def extract(
    name: str,
    *,
    omega: object = None,
    magnitude: object = None,
    phase: object = None,
    values: object = None,
) -> float:
    """The value the extractor ``name`` reads off a record's samples.

    Frequency extractors take ``omega`` (rad/s), ``magnitude`` (a ratio) and ``phase`` (rad);
    time extractors take a trace's ``values``.

    Raises:
        SeriesWriterError: the extractor is not one of the set, its samples are missing or
            not finite, or what it reads is not on the record's grid.
    """
    if name in TIME_EXTRACTORS:
        trace = [_number(v, "a sample") for v in _sequence(values, "values")]
        if name == "max":
            return max(trace)
        if name == "min":
            return min(trace)
        if name == "max_abs":
            return max(abs(v) for v in trace)
        return trace[-1]
    if name not in FREQUENCY_EXTRACTORS:
        msg = f"{name!r} is not an extractor"
        raise SeriesWriterError(msg)
    ws = [_number(v, "a frequency") for v in _sequence(omega, "omega")]
    ms = [_number(v, "a magnitude") for v in _sequence(magnitude, "magnitude")]
    ps = [_number(v, "a phase") for v in _sequence(phase, "phase")]
    if not len(ws) == len(ms) == len(ps):
        msg = "omega, magnitude and phase have one value each per sample"
        raise SeriesWriterError(msg)
    if any(w <= 0 for w in ws) or any(m <= 0 for m in ms):
        msg = "frequencies and magnitudes are positive"
        raise SeriesWriterError(msg)
    if name in ("stability_margin", "sensitivity_peak", "complementary_sensitivity_peak"):
        # Indexed rather than zipped: zip's strict check arrived after Python 3.9.
        distances = [
            math.hypot(1 + ms[k] * math.cos(ps[k]), ms[k] * math.sin(ps[k])) for k in range(len(ms))
        ]
        if name == "stability_margin":
            return min(distances)
        if name == "sensitivity_peak":
            return max(1 / d for d in distances)
        return max(ms[k] / distances[k] for k in range(len(ms)))
    if name in ("gain_margin_upper", "gain_margin_lower"):
        margins = _phase_crossing_gain_margins(ms, ps)
        if name == "gain_margin_upper":
            return min(_need([g for g in margins if g > 1], "phase crossing above unit gain"))
        return max(_need([g for g in margins if g < 1], "phase crossing below unit gain"))
    crossings = _gain_crossings(ws, ms, ps)
    if not crossings:
        _need([], "gain crossover")
    worst = min(crossings, key=lambda c: c[1])
    if name == "phase_margin":
        return worst[1]
    if name == "gain_crossover_frequency":
        return worst[0]
    return min(pm / w for w, pm in crossings)


def _sequence(value: object, what: str) -> list[object]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)) or not value:
        msg = f"{what} is a non-empty list of numbers"
        raise SeriesWriterError(msg)
    return list(value)
