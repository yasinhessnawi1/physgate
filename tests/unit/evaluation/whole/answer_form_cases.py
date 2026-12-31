"""Answers each built to break exactly one rule the answer-form block names.

A reader who has only the block must be able to follow it: for every rule it lists as refused or
not judged, the answer here that breaks that rule and no other is read as the block says. The
cases are written apart from the form module, from the committed example: a case is the example
with one edit. Pure data and ``json``: it needs neither numpy nor the scorer, so the unit rows and
the scoring rows share it. Nothing here calls the code under test when the module is imported or
a case list is built: ``changed`` says whether an edit found its text in the example, and the
row that reads the case asserts it; :func:`block` is the block as a row reads it.

``parse`` says what reading the answer gives: ``refused`` (a failed answer), ``outside`` (a law
the scorer cannot take: not judged) or ``parses`` (valid, and refused later by the scorer's own
work bound). ``outcome`` is what the scorer's record says.
"""

from __future__ import annotations

import copy
import functools
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EXAMPLE = (
    Path(__file__).resolve().parents[4] / "src/physgate/evaluation/whole/answer_form_example.json"
)


@dataclass(frozen=True)
class Case:
    """One answer built to break one rule: the bytes, how they read, and the scorer's outcome."""

    label: str
    data: bytes
    parse: str
    outcome: str
    changed: bool = True
    #: Words the refusal says, naming the rule it breaks (empty where a row asks for none).
    said: tuple[str, ...] = ()


@functools.cache
def _rendered() -> str:
    from physgate.evaluation.whole import form

    return form.render_answer_form()


def block() -> str:
    """The block a designer is told, written when a row asks and never at import or collection.

    A block that cannot be written is a failed assertion of the row that asked, not an error of
    the module that holds the row.
    """
    from physgate.evaluation.whole import form

    try:
        return _rendered()
    except form.FormError as refusal:
        msg = f"the block cannot be written from the schema: {refusal}"
        raise AssertionError(msg) from refusal


def example() -> dict[str, Any]:
    """The committed example as a document."""
    doc: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return doc


def _measure(value: object, unit: str) -> dict[str, object]:
    return {"value": value, "unit": unit}


def _edited(edit: Callable[[dict[str, Any]], None]) -> bytes:
    doc = copy.deepcopy(example())
    edit(doc)
    return json.dumps(doc).encode()


def _command_terms(doc: dict[str, Any]) -> list[dict[str, Any]]:
    terms: list[dict[str, Any]] = doc["controller"]["lines"][1]["terms"]
    return terms


def _refused(label: str, edit: Callable[[dict[str, Any]], None]) -> Case:
    return Case(label, _edited(edit), "refused", "fail")


def _text(label: str, old: str, new: str, parse: str = "refused", outcome: str = "fail") -> Case:
    text = json.dumps(example())
    return Case(label, text.replace(old, new).encode(), parse, outcome, text.count(old) == 1)


def _put(path: tuple[str | int, ...], value: object) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        node: Any = doc
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return edit


def _drop(path: tuple[str | int, ...]) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        node: Any = doc
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    return edit


def _more_coefficients(doc: dict[str, Any]) -> None:
    for at in range(28):
        doc["controller"]["coefficients"][f"spare{at}"] = _measure(1, "1")


def _more_states(doc: dict[str, Any]) -> None:
    for at in range(8):
        doc["controller"]["memory"].append(
            {"name": f"spare{at}", "unit": "rad", "next": "tilt_est_now"}
        )


def _more_lines(doc: dict[str, Any]) -> None:
    extra = [
        {
            "name": f"spare{at}",
            "unit": "rad",
            "terms": [{"sign": 1, "coefficients": ["period"], "of": "tilt_rate"}],
        }
        for at in range(31)
    ]
    doc["controller"]["lines"][1:1] = extra


def _more_terms(doc: dict[str, Any]) -> None:
    term = {"sign": 1, "coefficients": ["k_rate"], "of": "tilt_rate"}
    _command_terms(doc).extend([copy.deepcopy(term) for _ in range(13)])


def _more_factors(doc: dict[str, Any]) -> None:
    _command_terms(doc)[0]["coefficients"] = ["leak"] * 5


def _swap_lines(doc: dict[str, Any]) -> None:
    lines = doc["controller"]["lines"]
    lines[0], lines[1] = lines[1], lines[0]


def _timing(period: float, sensor: float, compute: float) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        controller = doc["controller"]
        controller["period"]["value"] = period
        controller["sensor_delay"]["value"] = sensor
        controller["compute_delay"]["value"] = compute

    return edit


def _a_zero_divisor(doc: dict[str, Any]) -> None:
    doc["controller"]["coefficients"]["nothing"] = _measure(0, "1")
    _command_terms(doc).append(
        {"sign": 1, "coefficients": ["k_rate"], "per": ["nothing"], "of": "tilt_rate"}
    )


def _a_term(of: str, **extra: object) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        _command_terms(doc).append({"sign": 1, "coefficients": ["k_rate"], "of": of, **extra})

    return edit


def _not_judged(label: str, edit: Callable[[dict[str, Any]], None]) -> Case:
    return Case(label, _edited(edit), "outside", "unscored")


def cases() -> dict[str, list[Case]]:
    """Every rule's key (:data:`~physgate.evaluation.whole.form.REFUSED` and ``NOT_JUDGED``)."""
    long_file = json.dumps(example()).encode() + b" " * 70_000
    return {
        "not_json": [
            Case("not JSON", b"{not json", "refused", "fail"),
            Case("not UTF-8", b"\xff\xfe{}", "refused", "fail"),
            Case(
                "a byte-order mark",
                b"\xef\xbb\xbf" + json.dumps(example()).encode(),
                "refused",
                "fail",
            ),
        ],
        "too_long": [Case("padded past the limit", long_file, "refused", "fail")],
        "wrong_form": [
            _refused("a wrong form", _put(("form",), "whole_runs")),
            _refused("a version that is none", _put(("version",), 5)),
            _refused("a version written as text", _put(("version",), "4")),
        ],
        "missing_key": [
            _refused("no parameters", _drop(("parameters",))),
            _refused("no period", _drop(("controller", "period"))),
            _refused("no lines", _drop(("controller", "lines"))),
            _refused("no setting", _drop(("parameters", "pwm_frequency"))),
        ],
        "key_twice": [
            stated_and_refused()["key_twice"],
            stated_and_refused()["key_twice_inside"],
        ],
        "unlisted_key": [
            _refused("test vectors in the controller", _put(("controller", "vectors"), [])),
            _refused("a key in the answer", _put(("notes",), "x")),
            _refused("a key in the parameters", _put(("parameters", "gyro_range"), 1)),
            _refused("a key in a state", _put(("controller", "memory", 0, "kind"), "x")),
            _refused("a key in a line", _put(("controller", "lines", 0, "kind"), "x")),
            _refused(
                "version 2's name of a setting",
                lambda d: d["parameters"].update(
                    gyro_output_data_rate=d["parameters"].pop("output_data_rate")
                ),
            ),
        ],
        "bare_number": [
            _refused("a bare setting", _put(("parameters", "update_rate"), 50)),
            _refused("a bare period", _put(("controller", "period"), 0.02)),
            _refused("a bare coefficient", _put(("controller", "coefficients", "leak"), 0.8)),
            _text("a number written as text", "0.6", '"0.6"'),
        ],
        "unit_spelling": [
            _refused("update rate in 1/s", _put(("parameters", "update_rate", "unit"), "1/s")),
            _refused("period in seconds", _put(("controller", "period", "unit"), "sec")),
            _refused("a limit in a ratio", _put(("controller", "command_limit", "unit"), "ratio")),
            _refused(
                "a scale in deg per s", _put(("parameters", "gyro_full_scale", "unit"), "deg/sec")
            ),
        ],
        "out_of_range": [
            _refused("period of 2 s", _put(("controller", "period", "value"), 2)),
            _refused("period of 0.0001 s", _put(("controller", "period", "value"), 0.0001)),
            _refused("update rate of 0", _put(("parameters", "update_rate", "value"), 0)),
            _refused("a limit of 1.5", _put(("controller", "command_limit", "value"), 1.5)),
            _refused("a delay of 0.6 s", _put(("controller", "sensor_delay", "value"), 0.6)),
            _refused("a negative delay", _put(("controller", "compute_delay", "value"), -0.001)),
            _refused(
                "a PWM frequency of 2 MHz", _put(("parameters", "pwm_frequency", "value"), 2e6)
            ),
        ],
        "delay_below_one_sample": [
            _refused("no sensor delay", _put(("controller", "sensor_delay", "value"), 0)),
            _refused(
                "a delay just below one sample",
                _put(("controller", "sensor_delay", "value"), 0.0083333333333),
            ),
            _refused(
                "a sensor slower than the delay",
                _put(("parameters", "output_data_rate", "value"), 99.9),
            ),
        ],
        "long_number": [
            _text("a coefficient of 41 digits", "0.8", "0.8" + "0" * 39 + "1"),
            _text("a coefficient of 41 digits, zeros at its end", "0.8", "0.8" + "0" * 40),
            _text("a setting written with 45 zeros", "10000", "1" + "0" * 49 + "e-45"),
        ],
        "not_whole": [
            _refused(
                "a PWM full scale of 255.5", _put(("parameters", "pwm_full_scale", "value"), 255.5)
            )
        ],
        "over_a_limit": [
            _refused("33 coefficients", _more_coefficients),
            _refused("9 states", _more_states),
            _refused("33 lines", _more_lines),
            _refused("17 terms", _more_terms),
            _refused("5 factors", _more_factors),
        ],
        "delays_too_long": [
            _refused("60 periods of delay", _timing(0.001, 0.04, 0.02)),
        ],
        "term_number": [
            _refused("a number of 0", _put(("controller", "lines", 1, "terms", 0, "number"), 0)),
            _refused(
                "a number past the limit",
                _put(("controller", "lines", 1, "terms", 0, "number"), 2_000_000),
            ),
            _refused(
                "a coefficient past the limit",
                _put(("controller", "coefficients", "k_angle", "value"), 2_000_000),
            ),
        ],
        "undeclared_name": [
            _refused(
                "a coefficient not declared",
                _put(("controller", "lines", 1, "terms", 1, "coefficients"), ["ghost"]),
            ),
            _refused(
                "a state not declared",
                _put(("controller", "lines", 0, "terms", 0, "of"), "previous.ghost"),
            ),
            _refused(
                "a line not declared",
                _put(("controller", "lines", 1, "terms", 0, "of"), "line.ghost"),
            ),
        ],
        "later_line": [_refused("the command first", _swap_lines)],
        "repeated_name": [
            _refused("two lines of one name", _put(("controller", "lines", 0, "name"), "command")),
            _refused("a line named as a signal", _put(("controller", "lines", 0, "name"), "tilt")),
            _refused(
                "a state named as the period", _put(("controller", "memory", 0, "name"), "period")
            ),
        ],
        "bad_name": [
            _refused("a capital in a name", _put(("controller", "command"), "Command")),
            _refused("a digit first", _put(("controller", "command"), "1command")),
            _refused("an underscore first", _put(("controller", "command"), "_command")),
            _refused("a name of 33 characters", _put(("controller", "command"), "c" * 33)),
        ],
        "bad_sign": [
            _refused("a sign of 2", _put(("controller", "lines", 1, "terms", 0, "sign"), 2)),
            _refused("a sign of 0", _put(("controller", "lines", 1, "terms", 0, "sign"), 0)),
            _a_sign_written_true(),
        ],
        "period_declared": [
            _refused(
                "a period among the coefficients",
                _put(("controller", "coefficients", "period"), _measure(1, "s")),
            )
        ],
        "unit_not_a_unit": [
            _refused(
                "a unit with a bracket open",
                _put(("controller", "coefficients", "k_angle", "unit"), "1/(rad"),
            ),
            _refused(
                "a unit of 41 characters",
                _put(("controller", "memory", 0, "unit"), "rad" + "*rad**-1" * 5),
            ),
        ],
        "unit_imbalance": [
            _refused(
                "a gain in 1/deg", _put(("controller", "coefficients", "k_angle", "unit"), "1/deg")
            ),
            _refused("a state in another unit", _put(("controller", "memory", 0, "unit"), "s")),
            _refused("a command in rad", _put(("controller", "lines", 1, "unit"), "rad")),
        ],
        "command_not_a_line": [
            _refused("a command that is no line", _put(("controller", "command"), "ghost"))
        ],
        "state_without_line": [
            _refused(
                "a state that takes no line", _put(("controller", "memory", 0, "next"), "ghost")
            )
        ],
        "applied_misplaced": [
            _refused(
                "an applied state whose next is not the command",
                _put(("controller", "memory", 0, "applied"), True),
            )
        ],
        "applied_twice": [
            stated_and_refused()["applied_twice"],
            stated_and_refused()["applied_thrice"],
        ],
        "zero_divisor": [_refused("a divisor of 0", _a_zero_divisor)],
        "number_underflows": [_text("a coefficient of 1e-400", "0.8", "1e-400")],
        "number_overflows": [_text("a coefficient of 1e999", "0.8", "1e999")],
        "law_too_large": [
            Case(
                "50 periods of delay at 1 ms",
                _edited(_timing(0.001, 0.025, 0.025)),
                "parses",
                "fail",
            ),
        ],
        "nonlinear": [
            _not_judged("a product of two variables", _a_term("tilt*tilt_rate")),
            _not_judged("a function", _a_term("sin(tilt)")),
            _not_judged("a comparison", _a_term("tilt>0")),
            _not_judged("a key a term does not have", _a_term("tilt_rate", power=2)),
        ],
        "out_of_scope": [
            _not_judged("an accelerometer", _a_term("accelerometer")),
            _not_judged("a state named without its prefix", _a_term("tilt_est")),
        ],
    }


def _applied(*at: int) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        doc["controller"]["memory"] += [
            {"name": f"held{n}", "unit": "1", "next": "command", "applied": True} for n in at
        ]

    return edit


_two_applied = _applied(1, 2)


def _shared_name(doc: dict[str, Any]) -> None:
    coefficients = doc["controller"]["coefficients"]
    coefficients["tilt_est"] = coefficients.pop("leak")
    doc["controller"]["lines"][0]["terms"][0]["coefficients"] = ["tilt_est"]


def _a_sign_written_true() -> Case:
    edit = _put(("controller", "lines", 1, "terms", 0, "sign"), True)
    return Case("a sign written true", _edited(edit), "refused", "fail", said=("truth value",))


def stated_and_refused() -> dict[str, Case]:
    """Answers that break a rule the block states, each refused with words naming that rule.

    A sign written ``true`` breaks a rule the block lists as refused (a sign that is not 1 or
    -1). Two or three states marked ``applied`` and a key written twice break rules the block
    states as how an answer is written ("only on the one state", "each key once") and lists as
    refused as well; they are also the cases of those two rules in :func:`cases`. Each is a failed
    answer, and its refusal says which rule it broke (:attr:`Case.said`).
    """
    text = json.dumps(example())
    twice = '"version": 3, "version": 4'
    leak = '"leak": {"value": 0.8, "unit": "1"}'
    return {
        "sign_true": _a_sign_written_true(),
        "applied_twice": Case(
            "two states marked applied",
            _edited(_two_applied),
            "refused",
            "fail",
            said=("malformed", "2 memory states, 'held1' and 'held2', are marked applied"),
        ),
        "applied_thrice": Case(
            "three states marked applied",
            _edited(_applied(0, 1, 2)),
            "refused",
            "fail",
            said=("malformed", "3 memory states, 'held0', 'held1' and 'held2', are marked applied"),
        ),
        "key_twice": Case(
            "a key written twice",
            text.replace('"version": 4', twice).encode(),
            "refused",
            "fail",
            text.count('"version": 4') == 1,
            said=("key_written_twice", "'version'"),
        ),
        "key_twice_inside": Case(
            "a coefficient written twice",
            text.replace(leak, f"{leak}, {leak.replace('0.8', '0.9')}").encode(),
            "refused",
            "fail",
            text.count(leak) == 1,
            said=("key_written_twice", "'leak'"),
        ),
    }


def accepted_gaps() -> list[Case]:
    """Answers that break a rule the block states, which the scorer reads without refusing.

    The block says no more than the scorer does: it asks for this to be written correctly and never
    says it is refused. One is left: a number of a law written with more significant digits than the
    block asks for, up to the limit past which it is refused. The scorer reads such a number and
    decides it as written (refusing it would also refuse a harness answer whose period the exporter
    takes as a rate's reciprocal, a number no designer wrote). The rows that hold it to ``parses``
    and to a valid record are the ones to change when the scorer changes. ``outcome`` is the
    scorer's: ``valid``.
    """
    return [
        _text("a number of 16 significant digits", "0.8", "0.8000000000000001", "parses", "valid"),
        _text(
            "a number of 40 significant digits", "0.8", "0.8" + "0" * 38 + "1", "parses", "valid"
        ),
    ]


def allowed() -> list[Case]:
    """Answers the block says nothing against and the scorer reads as valid."""
    return [Case("a coefficient named as a state", _edited(_shared_name), "parses", "valid")]


def precedence() -> list[Case]:
    """A law with a term not judged and also a fault of the answer: the fault fails it.

    The block says a fault it lists as refused fails an answer whatever else the answer holds; the
    cases hold that for two states marked applied and for a key written twice as well.
    """

    def edit(doc: dict[str, Any]) -> None:
        _a_term("accelerometer")(doc)
        doc["parameters"]["update_rate"]["value"] = 0

    def applied_twice(doc: dict[str, Any]) -> None:
        _a_term("accelerometer")(doc)
        _two_applied(doc)

    text = _edited(_a_term("accelerometer")).decode()
    return [
        Case("an accelerometer and an update rate of 0", _edited(edit), "refused", "fail"),
        Case("an accelerometer and two applied states", _edited(applied_twice), "refused", "fail"),
        Case(
            "an accelerometer and a key written twice",
            text.replace('"version": 4', '"version": 3, "version": 4').encode(),
            "refused",
            "fail",
            text.count('"version": 4') == 1,
        ),
    ]
