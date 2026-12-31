"""The bound on a law's exact numbers, held before anything is decided on them.

What :func:`~physgate.evaluation.whole.law.decide` and
:func:`~physgate.evaluation.whole.law.held_report` decide is solved in rational arithmetic, whose
time grows with the length of the numbers, and a small valid law can make them very long: a chain
of lines that each divide by a coefficient of 1e-300. So whoever asks for either holds the law
to two limits first.

**The length of the rows** (:data:`MAX_EXACT_BITS`): the numbers the exact decision is solved with.

**The work of making them** (:data:`MAX_EXACT_WORK`). In an earlier version of the answer's form a
number may be written with thousands of digits, since only the size of the answer bounds it, and a
chain that divides by one makes numbers of a million bits before any row can be measured, or in a
line that no row reads. So the rows are made with the work counted, and the count is held before
each step. It is a count and not a time, so a law has the same verdict on every machine.

Measured on a laptop, making the rows once: a law of full size with fifteen-digit numbers takes a
third of a second, and the slowest laws found (one divisor of 8,000 to 16,000 digits, in a chain
or on the reference, whose row is zero) are refused after four to five seconds, where making them
took up to 25 s and more. The decision and the scorer's report each make the rows again, so a law
just inside the bound costs that time three times.

On the length: 8 states and 31 lines of fifteen-digit numbers, eight or nine terms a line of two
coefficients each and no divisor, reach 1,542 bits and are decided in a quarter of a second;
twenty lines that divide four times by 1e-300 reach 80,000. The bound is not far from every law
of the closed form, though: 8 states and 31 lines of fourteen terms, each with two divisors of
fifteen digits, reach 8,221 bits, take 15 s and are refused.

**What neither limit holds** is the time of the solution itself. What keeps it short is a rule of
the answer's reader: a number of an answer in the present form has at most 40 significant digits
(:data:`~physgate.evaluation.whole.answer.MAX_SIGNIFICANT_DIGITS`), and a longer one is refused
before this module sees it. Measured on a laptop, one decision on random laws of 8 states, dense,
that divide by up to four different coefficients in each term, all inside both limits: up to 5.3 s
with fifteen digits, 17.2 s with 40 (a chain of lines, its numbers from 1e-100 to 1e6), and 42.1 s
with 100, which only an earlier form can write. These are the slowest laws found and not a proven
worst case: the time of a decision has no bound of its own. The size of a number is not limited by
its digits, so 1e-300 is a short number with a long exact form, and the limit on the rows is what
stops many of those.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from typing import Any

from physgate.evaluation.whole import law as law_module

#: The longest numerator or denominator, in bits, that a row of a law may hold.
MAX_EXACT_BITS = 8192
#: The most steps on two numbers the making of a law's rows can take: each term's scale takes one
#: for each factor, and each place of its row (the memory, the inputs) a product and a sum.
MOST_STEPS = (
    law_module.MAX_LINES
    * law_module.MAX_TERMS
    * (2 * law_module.MAX_FACTORS + 2 * (law_module.MAX_MEMORY + len(law_module.LOOP_SIGNALS)))
)
#: The most work the making of a law's rows may take: over its steps, the sum of the products of
#: the two operands' lengths in bits, numerator and denominator together. It is what the most
#: steps come to with every number at :data:`MAX_EXACT_BITS`, so a law with no number past that
#: length, on the way or in a row, is never refused for its work, and one whose long numbers
#: cancel or are read by nothing is refused only where making them is slow.
MAX_EXACT_WORK = MOST_STEPS * (2 * MAX_EXACT_BITS) ** 2
#: The refusal of a law past either: the name an answer too large to analyse is refused by.
EXACT_NUMBERS_TOO_LONG = "work_bound"


class _Work:
    """The work done so far on one law's rows, held to :data:`MAX_EXACT_WORK`."""

    def __init__(self) -> None:
        self.done = 0

    def add(self, a: Fraction, b: Fraction) -> None:
        """Count one step on ``a`` and ``b``, and refuse the law before a step past the bound."""
        self.done += _length(a) * _length(b)
        if self.done > MAX_EXACT_WORK:
            msg = (
                "the law's exact numbers grow too long to be worked out: making its rows takes "
                f"more work than the bound of {MAX_EXACT_WORK:.1e} (a sum of products of lengths "
                "in bits), and nothing was solved"
            )
            raise law_module.LawRefused(EXACT_NUMBERS_TOO_LONG, msg)


def _length(x: Fraction) -> int:
    return x.numerator.bit_length() + x.denominator.bit_length()


class _Counted:
    """An exact number whose every step is counted: what the law's rows are made of here.

    It has the operations the making of the rows uses and no other. An integer operand (the zero
    and the one the rows start from) costs nothing.
    """

    __slots__ = ("value", "work")

    def __init__(self, value: Fraction, work: _Work) -> None:
        self.value = value
        self.work = work

    def _other(self, other: _Counted | int) -> Fraction:
        if isinstance(other, int):
            return Fraction(other)
        self.work.add(self.value, other.value)
        return other.value

    def __add__(self, other: _Counted | int) -> _Counted:
        return _Counted(self.value + self._other(other), self.work)

    def __mul__(self, other: _Counted | int) -> _Counted:
        return _Counted(self.value * self._other(other), self.work)

    def __truediv__(self, other: _Counted) -> _Counted:
        return _Counted(self.value / self._other(other), self.work)

    def __eq__(self, other: object) -> bool:
        return self.value == (other.value if isinstance(other, _Counted) else other)

    __hash__ = None  # type: ignore[assignment]


def hold_exact_size(
    body: law_module.Body,
    values: Mapping[str, float],
    *,
    period: float,
    written: law_module.Written | None = None,
) -> None:
    """Refuse a law whose exact rows are too long, or take too much work to make.

    The rows are the ones the exact decision is made on: each memory state's next value and the
    command, over the memory and the inputs, in the law's numbers as written where they are held.
    The work is that of every line, whether a row reads it or not, since the decision makes them
    all again.

    Raises:
        LawRefused: ``work_bound``; or, as the decision itself would, ``zero_divisor`` or
            ``written_numbers_do_not_match``.
    """
    exact = law_module.exact
    numbers = {name: exact(value) for name, value in values.items()}
    numbers[law_module.PERIOD] = exact(period)
    if written is not None:
        law_module.check_written(body, values, period, written)
        numbers.update(written.coefficients)
    work = _Work()

    def number(li: int, ti: int, term: law_module.Term) -> _Counted:
        at = None if written is None else written.number(body.lines[li].name, ti)
        return _Counted(exact(term.sign) * (exact(term.number) if at is None else at), work)

    counted: Any = {name: _Counted(value, work) for name, value in numbers.items()}
    make: Any = law_module._rows  # noqa: SLF001 - the very rows of the decision, counted
    rows, command, _ = make(body, counted, number)
    longest = max(
        max(x.value.numerator.bit_length(), x.value.denominator.bit_length())
        for row in (*rows, command)
        for x in row
    )
    if longest > MAX_EXACT_BITS:
        msg = (
            f"the law's exact numbers reach {longest:,} bits, past the bound of "
            f"{MAX_EXACT_BITS:,}; the law is too large to decide exactly, and nothing was solved"
        )
        raise law_module.LawRefused(EXACT_NUMBERS_TOO_LONG, msg)
