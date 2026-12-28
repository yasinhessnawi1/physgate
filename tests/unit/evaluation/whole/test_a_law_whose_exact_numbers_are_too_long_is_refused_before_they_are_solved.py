"""A law whose exact numbers grow past a stated length is refused before the exact decision.

The part of the verdict that is decided in rational arithmetic takes time that grows with the
length of the numbers, and a small valid law can make them very long: a chain of lines, each
divided by a coefficient of 1e-300. The length is measured on the law's own rows, before
anything is solved, and a law past the bound is refused by name. A law of full size whose terms
divide by nothing is far from it; one with two long divisors in every term can pass it.

A number may be written with thousands of digits, and then making the rows is itself slow, so
the work of making them is counted and bounded too, in lines that no row reads as well.
"""

from __future__ import annotations

import importlib
import json
import random
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from physgate.evaluation.whole import exact_size as size_module
from physgate.evaluation.whole import law as law_module
from physgate.evaluation.whole.answer import SampledLaw

export_helpers: Any = importlib.import_module(
    "test_a_recorded_design_s_law_is_exported_when_it_reproduces_its_own_vectors"
)
PERIOD = 0.01


def _body(memory: list[dict[str, Any]], lines: list[dict[str, Any]]) -> law_module.Body:
    return law_module.Body.model_validate_json(
        json.dumps({"memory": memory, "lines": lines, "command": "command"})
    )


def _chain(depth: int, states: int, factors: int = 4) -> law_module.Body:
    """``depth`` lines, each the one before it divided ``factors`` times by ``small``."""
    per = ["small"] * factors
    lines: list[dict[str, Any]] = [
        {
            "name": "l0",
            "unit": "rad",
            "terms": [
                {"sign": 1, "per": per, "of": "tilt"},
                *({"sign": 1, "of": f"previous.s{i}"} for i in range(states)),
            ],
        }
    ]
    for i in range(1, depth):
        term = {"sign": 1, "per": per, "of": f"line.l{i - 1}"}
        lines.append({"name": f"l{i}", "unit": "rad", "terms": [term]})
    command = [
        {"sign": 1, "coefficients": ["gain"], "of": f"line.l{depth - 1}"},
        {"sign": 1, "coefficients": ["gain"], "of": "wheel_angle"},
    ]
    lines.append({"name": "command", "unit": "1", "terms": command})
    memory = [{"name": f"s{i}", "unit": "rad", "next": f"l{depth - 1 - i}"} for i in range(states)]
    return _body(memory, lines)


def _large_plain_law() -> tuple[law_module.Body, dict[str, float]]:
    """As many states and lines as a law may have, dense, each number of fifteen digits."""
    draw = random.Random(7)
    values = {f"c{i}": round(draw.uniform(0.1, 0.99), 15) for i in range(30)}
    values["gain"] = 1.66430000000001

    def some() -> str:
        return f"c{draw.randrange(30)}"

    states = law_module.MAX_MEMORY
    depth = law_module.MAX_LINES - 1
    lines = []
    for i in range(depth):
        terms = [
            {"sign": 1, "coefficients": [some(), some()], "of": f"previous.s{j}"}
            for j in range(states)
        ]
        if i:
            terms.append({"sign": 1, "coefficients": [some()], "of": f"line.l{i - 1}"})
        terms.append({"sign": 1, "coefficients": [some()], "of": "tilt"})
        lines.append({"name": f"l{i}", "unit": "rad", "terms": terms})
    command = [
        {"sign": 1, "coefficients": ["gain"], "of": f"line.l{depth - 1}"},
        {"sign": 1, "coefficients": ["gain"], "of": "wheel_angle"},
    ]
    lines.append({"name": "command", "unit": "1", "terms": command})
    memory = [{"name": f"s{j}", "unit": "rad", "next": f"l{depth - 1 - j}"} for j in range(states)]
    return _body(memory, lines), values


@pytest.fixture
def unsolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing is solved: a law that reaches the elimination fails the test."""

    def solve(rows: list[list[Fraction]]) -> Any:  # noqa: ANN401 - never returns
        pytest.fail("the exact conditions were solved")

    monkeypatch.setattr(law_module, "_echelon", solve)


def test_a_chain_of_tiny_divisors_is_refused_by_name_and_the_bound_is_said() -> None:
    with pytest.raises(law_module.LawRefused) as refused:
        size_module.hold_exact_size(_chain(28, 8), {"small": 1e-300, "gain": 1.6643}, period=PERIOD)
    assert refused.value.code == size_module.EXACT_NUMBERS_TOO_LONG == "work_bound"
    assert f"{size_module.MAX_EXACT_BITS:,}" in refused.value.detail


def test_an_answer_s_law_is_held_to_the_bound_before_its_decision_is_made(unsolved: None) -> None:
    controller = SampledLaw.model_validate(
        {
            "structure": "sampled_law",
            **_chain(28, 8).model_dump(exclude_defaults=True),
            "coefficients": {
                "small": {"value": 1e-300, "unit": "1"},
                "gain": {"value": 1.6643, "unit": "1/rad"},
            },
            "period": {"value": PERIOD, "unit": "s"},
            "command_limit": {"value": 0.6, "unit": "1"},
            "sensor_delay": {"value": 0.005, "unit": "s"},
            "compute_delay": {"value": 0.002, "unit": "s"},
        }
    )
    with pytest.raises(law_module.LawRefused, match="work_bound"):
        controller.decision()


def test_a_large_law_that_divides_by_nothing_is_far_from_the_bound() -> None:
    body, values = _large_plain_law()
    assert _refusal(body, values) is None
    assert _longest(body, values) * 4 < size_module.MAX_EXACT_BITS


def _digits(count: int) -> str:
    """A number between 0 and 1 written with ``count`` digits, the last of them not zero."""
    draw = random.Random(count)
    return "0." + "".join(str(draw.randrange(1, 10)) for _ in range(count - 1)) + "7"


def _as_written(
    body: law_module.Body,
    coefficients: dict[str, str],
    numbers: dict[tuple[str, int], str] | None = None,
) -> tuple[law_module.Body, dict[str, float], law_module.Written]:
    """The law with its numbers as a text writes them, and as the floats it is validated with."""
    places = {(line.name, at): "1" for line in body.lines for at in range(len(line.terms))}
    given = {**places, **(numbers or {})}
    document = body.model_dump(mode="json")
    for line in document["lines"]:
        for at, term in enumerate(line["terms"]):
            term["number"] = float(given[line["name"], at])
    written = law_module.Written(
        {
            name: Fraction(Decimal(text))
            for name, text in {**coefficients, law_module.PERIOD: str(PERIOD)}.items()
        },
        {place: Fraction(Decimal(text)) for place, text in given.items()},
    )
    return (
        _body(document["memory"], document["lines"]),
        {name: float(text) for name, text in coefficients.items()},
        written,
    )


def _detail(
    law: tuple[law_module.Body, dict[str, float], law_module.Written | None],
) -> str | None:
    """What the law is told where it is refused for its size, or ``None`` where it is not."""
    body, values, written = law
    try:
        size_module.hold_exact_size(body, values, period=PERIOD, written=written)
    except law_module.LawRefused as exc:
        assert exc.code == "work_bound"
        return exc.detail
    return None


def _command(*terms: dict[str, Any]) -> dict[str, Any]:
    return {"name": "command", "unit": "1", "terms": list(terms)}


def _long_line(of: str, *, depth: int) -> law_module.Body:
    """``depth`` lines that each divide by ``long``, on ``of``, and a command that reads none."""
    per = ["long"] * 4
    lines: list[dict[str, Any]] = []
    for i in range(depth):
        read = "wheel_reference" if of == "wheel_reference" else f"line.l{i - 1}" if i else of
        terms = [{"sign": 1, "per": per, "of": read}] * (16 if of == "wheel_reference" else 1)
        lines.append({"name": f"l{i}", "unit": "rad", "terms": terms})
    return _body([], [*lines, _command({"sign": 1, "coefficients": ["gain"], "of": "tilt"})])


@pytest.mark.parametrize("of", ["tilt", "wheel_reference"])
def test_long_digits_in_lines_no_row_reads_are_refused_for_the_work_of_making_them(
    of: str,
) -> None:
    """The rows are short (one is all zero), and the decision would make the lines all again."""
    law = _as_written(_long_line(of, depth=31), {"long": _digits(8000), "gain": "1.6643"})
    detail = _detail(law)
    assert detail is not None
    assert "more work than the bound" in detail


def test_long_digits_in_a_chain_the_command_reads_are_refused_before_the_chain_is_made() -> None:
    law = _as_written(_chain(30, 8), {"small": _digits(4500), "gain": "1.6643"})
    detail = _detail(law)
    assert detail is not None
    assert "more work than the bound" in detail


def test_long_numbers_that_no_row_reads_are_no_refusal_where_making_them_is_quick() -> None:
    law = _as_written(_long_line("tilt", depth=8), {"long": _digits(400), "gain": "1.6643"})
    assert _detail(law) is None


def test_terms_that_cancel_are_no_refusal_though_their_numbers_are_past_the_bound() -> None:
    long = {"per": ["small"] * 4, "coefficients": ["gain"]}
    lines = [
        {"name": "l0", "unit": "rad", "terms": [{"sign": 1, "per": ["small"] * 4, "of": "tilt"}]},
        _command(
            {"sign": 1, **long, "of": "line.l0"},
            {"sign": -1, **long, "of": "line.l0"},
            {"sign": 1, "coefficients": ["gain"], "of": "tilt"},
        ),
    ]
    values = {"small": _digits(400), "gain": "1.6643"}
    assert _detail(_as_written(_body([], lines), values)) is None
    lines[1]["terms"].pop(1)
    alone = _detail(_as_written(_body([], lines), values))
    assert alone is not None
    assert "past the bound of 8,192" in alone


def test_the_numbers_are_measured_as_written_and_not_as_floats() -> None:
    """A coefficient, and a term's own number: each short as a float, and long in the text."""
    body = _body([], [_command({"sign": 1, "coefficients": ["gain"], "of": "tilt"})])
    short = "1.6643"
    for law in (
        _as_written(body, {"gain": _digits(3000)}),
        _as_written(body, {"gain": short}, {("command", 0): _digits(3000)}),
    ):
        assert _detail((law[0], law[1], None)) is None
        detail = _detail(law)
        assert detail is not None
        assert "past the bound of 8,192" in detail
    assert _detail(_as_written(body, {"gain": short})) is None


def test_a_long_number_in_a_memory_row_alone_is_refused() -> None:
    lines = [
        {"name": "l0", "unit": "rad", "terms": [{"sign": 1, "per": ["long"], "of": "tilt"}]},
        _command({"sign": 1, "coefficients": ["gain"], "of": "tilt"}),
    ]
    values = {"long": _digits(3000), "gain": "1.6643"}
    assert _detail(_as_written(_body([], lines), values)) is None
    held = _body([{"name": "s0", "unit": "rad", "next": "l0"}], lines)
    detail = _detail(_as_written(held, values))
    assert detail is not None
    assert "past the bound of 8,192" in detail


def test_the_work_is_every_step_s_two_lengths_multiplied_and_held_to_the_last_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``3 / 5 * tilt``, counted by hand, a length being the numerator's and denominator's bits.

    The scale: 1 (2 bits) times 3 (3 bits) is 6, and 3 by 5 (4 bits) is 12. The row over the four
    inputs: 3/5 (5 bits) times 1, 0, 0 and 0 is 10 and three times 5; and the sums from zero (1
    bit) are 5 and three times 1. That is 51.
    """
    term = {"sign": 1, "coefficients": ["gain"], "per": ["by"], "of": "tilt"}
    body, values = _body([], [_command(term)]), {"gain": 3.0, "by": 5.0}
    monkeypatch.setattr(size_module, "MAX_EXACT_WORK", 51)
    assert _refusal(body, values) is None
    monkeypatch.setattr(size_module, "MAX_EXACT_WORK", 50)
    assert _refusal(body, values) == "work_bound"


def test_the_work_bound_is_what_the_most_steps_take_with_every_number_at_the_length_bound() -> None:
    """So a law with no number past the length bound is never refused for its work."""
    steps = 32 * 16 * (4 + 4 + 2 * (8 + 4))
    assert steps * (2 * 8192) ** 2 == size_module.MAX_EXACT_WORK


def _refusal(body: law_module.Body, values: dict[str, float]) -> str | None:
    """The code the law is refused by for its size, or ``None`` where it may be decided."""
    try:
        size_module.hold_exact_size(body, values, period=PERIOD)
    except law_module.LawRefused as exc:
        return exc.code
    return None


def _longest(body: law_module.Body, values: dict[str, float]) -> int:
    """The longest numerator or denominator of the law's exact rows, in bits."""
    exact = {name: law_module.exact(value) for name, value in values.items()}
    exact[law_module.PERIOD] = law_module.exact(PERIOD)
    rows, command, _ = law_module._rows(
        body, exact, lambda _li, _ti, term: law_module.exact(term.sign * term.number)
    )
    numbers = [x for row in (*rows, command) for x in row]
    return max(max(abs(x.numerator).bit_length(), x.denominator.bit_length()) for x in numbers)


@pytest.mark.parametrize(
    ("small", "where"), [(1e-9, "a numerator"), (1e6, "a denominator")], ids=["long", "short"]
)
def test_the_bound_is_the_longest_number_a_law_may_have_and_not_one_bit_more(
    monkeypatch: pytest.MonkeyPatch, small: float, where: str
) -> None:
    body, values = _chain(3, 2), {"small": small, "gain": 1.6643}
    longest = _longest(body, values)
    assert longest > 100, where
    monkeypatch.setattr(size_module, "MAX_EXACT_BITS", longest)
    assert _refusal(body, values) is None
    monkeypatch.setattr(size_module, "MAX_EXACT_BITS", longest - 1)
    assert _refusal(body, values) == "work_bound"


def test_the_command_s_own_numbers_are_measured_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """A law with no memory has no other row."""
    body, values = _chain(3, 0), {"small": 1e-9, "gain": 1.6643}
    monkeypatch.setattr(size_module, "MAX_EXACT_BITS", _longest(body, values) - 1)
    assert _refusal(body, values) == "work_bound"


def test_the_recorded_design_s_law_is_refused_an_export_past_the_bound_and_never_crashes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(size_module, "MAX_EXACT_BITS", 8)
    record, out, _, _ = export_helpers._export(tmp_path)
    assert (record.status, record.law_reason) == ("law_unverified", "work_bound")
    export_helpers._nothing_written(out)
