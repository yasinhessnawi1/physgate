"""The bound on a law's exact numbers, held before anything is decided on them.

What :func:`~physgate.evaluation.whole.law.decide` and
:func:`~physgate.evaluation.whole.law.held_report` decide is solved in rational arithmetic, whose
time grows with the length of the numbers, and a small valid law can make them very long: a chain
of lines that each divide by a coefficient of 1e-300. So whoever asks for either holds the law
to a length first. Making the numbers is cheap (under half a second for the largest laws an
answer can hold); solving with them is not.

Measured on a laptop: 8 states and 31 lines of fifteen-digit numbers, eight or nine terms a line
of two coefficients each and no divisor, reach 1,542 bits and are decided in a quarter of a
second; twenty lines that divide four times by 1e-300 reach 80,000. The bound is not far from
every law of the closed form, though: 8 states and 31 lines of fourteen terms, each with two
divisors of fifteen digits, reach 8,221 bits, take 15 s and are refused.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction

from physgate.evaluation.whole import law as law_module

#: The longest numerator or denominator, in bits, that a row of a law may hold.
MAX_EXACT_BITS = 8192
#: The refusal of a law past it: the name an answer too large to analyse is refused by.
EXACT_NUMBERS_TOO_LONG = "work_bound"


def hold_exact_size(
    body: law_module.Body,
    values: Mapping[str, float],
    *,
    period: float,
    written: law_module.Written | None = None,
) -> None:
    """Refuse a law whose exact rows hold a number longer than :data:`MAX_EXACT_BITS`.

    The rows are the ones the exact decision is made on: each memory state's next value and the
    command, over the memory and the inputs, in the law's numbers as written where they are held.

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

    def number(li: int, ti: int, term: law_module.Term) -> Fraction:
        at = None if written is None else written.number(body.lines[li].name, ti)
        return exact(term.sign) * (exact(term.number) if at is None else at)

    rows, command, _ = law_module._rows(body, numbers, number)  # noqa: SLF001
    longest = max(
        max(x.numerator.bit_length(), x.denominator.bit_length())
        for row in (*rows, command)
        for x in row
    )
    if longest > MAX_EXACT_BITS:
        msg = (
            f"the law's exact numbers reach {longest:,} bits, past the bound of "
            f"{MAX_EXACT_BITS:,}; the law is too large to decide exactly, and nothing was solved"
        )
        raise law_module.LawRefused(EXACT_NUMBERS_TOO_LONG, msg)
