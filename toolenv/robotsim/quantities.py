"""Quantities of a robot's description: each a value with its unit and where it comes from.

A quantity is ``{"value": ..., "unit": ..., "source": "..."}`` when the design states it, or
``{"value": ..., "unit": ..., "assumed": true, "range": [low, high], "why": "..."}`` when nobody
does. Which way a part turns or sits is a word in place of a number, and an assumed one carries
``options``, the settings it may have, in place of a range. There is no third kind: a value with
neither is refused, so an assumption can never pass for a measurement, and every assumed one
says what it is to be swept over. A list of numbers cannot be swept and so cannot be assumed.

It imports nothing of the harness.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Any, NoReturn

#: The most bytes a description, a parts list or a netlist may hold.
MAX_BYTES = 8 << 20
#: The most bytes of one file, and the most files of one folder, that are hashed.
MAX_HASHED_BYTES = 64 << 20
MAX_HASHED_FILES = 5000

#: Each unit a description may use: its dimension and its size in SI.
UNITS: dict[str, tuple[str, float]] = {
    "m": ("length", 1.0),
    "mm": ("length", 1e-3),
    "kg": ("mass", 1.0),
    "g": ("mass", 1e-3),
    "kg*m**2": ("inertia", 1.0),
    "V": ("voltage", 1.0),
    "A": ("current", 1.0),
    "ohm": ("resistance", 1.0),
    "N*m/A": ("torque constant", 1.0),
    "V*s/rad": ("back-EMF constant", 1.0),
    "N*m": ("torque", 1.0),
    "N": ("force", 1.0),
    "rad": ("angle", 1.0),
    "deg": ("angle", math.pi / 180),
    "rad/s": ("angular rate", 1.0),
    "deg/s": ("angular rate", math.pi / 180),
    "m/s": ("speed", 1.0),
    "m/s**2": ("acceleration", 1.0),
    "s": ("time", 1.0),
    "ms": ("time", 1e-3),
    "1": ("number", 1.0),
}


class RobotError(Exception):
    """Something given to the simulation is refused."""


def read_text(path: str, what: str) -> str:
    """A file's text, bounded."""
    try:
        with open(path, "rb") as file:
            data = file.read(MAX_BYTES + 1)
    except OSError as error:
        raise RobotError(f"the {what} cannot be read: {error.strerror}") from None
    if len(data) > MAX_BYTES:
        raise RobotError(f"the {what} is larger than {MAX_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise RobotError(f"the {what} is not UTF-8 text") from None


def digest(path: str, what: str) -> str:
    """The SHA-256 of a regular file, bounded; a pipe or a broken link is refused."""
    if not os.path.isfile(path):
        raise RobotError(f"{what} is no regular file")
    found, read = hashlib.sha256(), 0
    with open(path, "rb") as file:
        while piece := file.read(1 << 20):
            read += len(piece)
            if read > MAX_HASHED_BYTES:
                raise RobotError(f"{what} is larger than {MAX_HASHED_BYTES} bytes")
            found.update(piece)
    return found.hexdigest()


def digests_under(folder: str, where: str, *, links: bool = False) -> dict[str, str]:
    """Every file in or under ``folder`` by its digest; refused where one could go missing.

    With ``links`` what a link leads to is hashed as if it lay there; without, a link is refused.
    """

    def refuse(error: OSError) -> NoReturn:
        raise RobotError(f"{where} cannot be read: {error.strerror}")

    if not links and os.path.islink(folder):
        raise RobotError(f"{where} is a link")
    found = {}
    for here, inner, names in os.walk(folder, onerror=refuse, followlinks=links):
        for name in sorted([*inner, *names]):
            path = os.path.join(here, name)
            inside = os.path.relpath(path, folder)
            if not links and os.path.islink(path):
                raise RobotError(f"{where}: {inside} is a link")
            if len(found) >= MAX_HASHED_FILES:
                raise RobotError(f"{where} holds more than {MAX_HASHED_FILES} files")
            if name in names:
                found[inside] = digest(path, f"{where}: {inside}")
    if not found:
        raise RobotError(f"{where} holds no files")
    return dict(sorted(found.items()))


def read_json(path: str, what: str) -> Any:
    """A JSON file's value, bounded, with no name given twice."""

    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        found = dict(pairs)
        if len(found) != len(pairs):
            raise RobotError(f"the {what} gives one name twice")
        return found

    try:
        return json.loads(read_text(path, what), object_pairs_hook=once)
    except ValueError:
        raise RobotError(f"the {what} is not JSON") from None


def is_number(value: Any) -> bool:
    """Whether ``value`` is a finite number (a truth value is not one)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def fields(
    value: Any, where: str, required: tuple[str, ...], optional: tuple[str, ...] = ()
) -> dict[str, Any]:
    """``value`` as an object with exactly these fields."""
    if not isinstance(value, dict):
        raise RobotError(f"{where} is not an object")
    for name in value:
        if name not in required and name not in optional:
            raise RobotError(f"{where}.{name} is not a field this reads")
    for name in required:
        if name not in value:
            raise RobotError(f"{where}.{name} is missing")
    return value


class Reader:
    """Reads the quantities of one description and keeps a list of what was assumed."""

    def __init__(self, overrides: dict[str, float | str] | None = None) -> None:
        """Read with ``overrides``: other values for what is assumed, by its place in it.

        A number must lie in the range the description gives, in the description's own unit; a
        word must be one of its options.
        """
        self.overrides = dict(overrides or {})
        self.assumed: list[dict[str, Any]] = []

    def _origin(self, given: dict[str, Any], where: str, numeric: bool) -> None:
        stated = "source" in given
        if stated == ("assumed" in given):
            raise RobotError(f"{where} must give its source or say it is assumed, one of the two")
        if stated:
            if not isinstance(given["source"], str) or not given["source"].strip():
                raise RobotError(f"{where}.source is empty")
            for name in ("range", "options", "why"):
                if name in given:
                    raise RobotError(f"{where}.{name} belongs to an assumed value only")
            return
        if given["assumed"] is not True:
            raise RobotError(f"{where}.assumed is not true")
        if not isinstance(given.get("why"), str) or not given["why"].strip():
            raise RobotError(f"{where} is assumed and does not say why")
        if numeric and "range" not in given:
            raise RobotError(f"{where} is assumed and gives no range to sweep")

    def number(
        self, given: Any, where: str, dimension: str, *, low: float = 0.0, above: bool = False
    ) -> float:
        """A single number in SI, at least ``low`` (more than it with ``above``)."""
        fields(given, where, ("value", "unit"), ("source", "assumed", "range", "why"))
        scale = self._unit(given, where, dimension)
        self._origin(given, where, numeric=True)
        value = given["value"]
        if not is_number(value):
            raise RobotError(f"{where}.value is not a number")
        if "assumed" in given:
            ends = given["range"]
            if not (isinstance(ends, list) and len(ends) == 2 and all(map(is_number, ends))):
                raise RobotError(f"{where}.range is not [low, high]")
            if where in self.overrides:
                value = self.overrides.pop(where)
                if not is_number(value):
                    raise RobotError(f"{where} is {value}, not a number")
            if not ends[0] <= value <= ends[1]:
                raise RobotError(f"{where} is {value}, outside its range {ends}")
            self.assumed.append(
                {
                    "what": where,
                    "value": value,
                    "unit": given["unit"],
                    "range": ends,
                    "why": given["why"],
                }
            )
        elif where in self.overrides:
            raise RobotError(f"{where} is stated by the design and is not swept")
        found = value * scale
        if found < low or (above and found <= low):
            raise RobotError(f"{where} is {value} {given['unit']}, out of bounds")
        return float(found)

    def numbers(self, given: Any, where: str, dimension: str, shape: tuple[int, ...]) -> Any:
        """A list of numbers of ``shape`` in SI; a 0 in ``shape`` is any length."""
        fields(given, where, ("value", "unit"), ("source", "assumed", "range", "why"))
        if "assumed" in given:
            raise RobotError(f"{where} is assumed, and a list cannot be swept: state it")
        scale = self._unit(given, where, dimension)
        self._origin(given, where, numeric=False)

        def read(value: Any, left: tuple[int, ...]) -> Any:
            if not left:
                if not is_number(value):
                    raise RobotError(f"{where}.value holds something that is not a number")
                return float(value * scale)
            if not isinstance(value, list) or (left[0] and len(value) != left[0]):
                raise RobotError(f"{where}.value has the wrong shape")
            return [read(inner, left[1:]) for inner in value]

        return read(given["value"], shape)

    def choice(self, given: Any, where: str, allowed: tuple[str, ...]) -> str:
        """One of the words in ``allowed``, stated, or assumed with the settings it may have."""
        fields(given, where, ("value",), ("source", "assumed", "options", "why"))
        self._origin(given, where, numeric=False)
        value = given["value"]
        if "assumed" in given:
            options = given.get("options")
            if not isinstance(options, list):
                raise RobotError(f"{where} is assumed and gives no options to run")
            for option in options:
                if option not in allowed:
                    raise RobotError(f"{where}.options holds {option}, not one of {_few(allowed)}")
            if len(options) < 2 or len(set(options)) != len(options):
                raise RobotError(f"{where}.options are not two settings at least, each once")
            if value not in options:
                raise RobotError(f"{where}.value is not one of its options")
            if where in self.overrides:
                value = self.overrides.pop(where)
                if value not in options:
                    raise RobotError(
                        f"{where} is {value}, not one of its options: {'; '.join(options)}"
                    )
            self.assumed.append(
                {"what": where, "value": value, "options": options, "why": given["why"]}
            )
        elif where in self.overrides:
            raise RobotError(f"{where} is stated by the design and is not swept")
        if value not in allowed:
            raise RobotError(f"{where}.value is not one of {_few(allowed)}")
        return str(value)

    def text(self, given: Any, where: str) -> str:
        """A few words the design states, never assumed."""
        fields(given, where, ("value", "source"))
        self._origin(given, where, numeric=False)
        if not isinstance(given["value"], str) or not given["value"].strip():
            raise RobotError(f"{where}.value is empty")
        return str(given["value"])

    def _unit(self, given: dict[str, Any], where: str, dimension: str) -> float:
        unit = given["unit"]
        if not isinstance(unit, str) or unit not in UNITS or UNITS[unit][0] != dimension:
            raise RobotError(f"{where}.unit is not a unit of {dimension}")
        return UNITS[unit][1]

    def finish(self) -> None:
        """Refuse an override that named nothing assumed in the description."""
        if self.overrides:
            raise RobotError(f"nothing assumed is called {', '.join(sorted(self.overrides))}")


def _few(words: tuple[str, ...]) -> str:
    return "; ".join(words)


def beside(path: str, name: Any, where: str) -> str:
    """The file ``name`` in or under the folder that holds ``path``."""
    if not isinstance(name, str) or not name or os.path.isabs(name) or ".." in name.split("/"):
        raise RobotError(f"{where} is not the name of a file beside the description")
    return os.path.join(os.path.dirname(os.path.abspath(path)), name)
