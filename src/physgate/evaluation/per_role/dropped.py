"""What a trial spent on sessions that were dropped and run again, beside its own cost.

A session the account's usage limit, a refused credential or a machine fault ended before the
trial had an end is run again as if it had not run, so the trial's own cost never holds it. What
it spent is stated here, apart, and is added to no cost. The two arms drop different things:

- **raw**: each such session, whole, since a raw trial is one session and is run again whole;
- **harness**: each decomposition or run left behind for one made afresh. A harness run that is
  resumed drops nothing: every session of it, before the halt and after, is in the trial's own
  cost, and is not counted here a second time.

A session that was killed left no figure: it is counted, and its tokens are not known. A record
written before this was stated says nothing of it, which reads as not stated, never as zero.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated

from pydantic import Field, model_validator

from physgate.evaluation.tiers.base import _Frozen

Count = Annotated[int, Field(ge=0)]

#: What stands where a record says nothing of its dropped sessions.
NOT_STATED = "not stated"
#: What stands for the tokens of a session no record holds a figure of.
NOT_KNOWN = "not known"


class Dropped(_Frozen):
    """How much was dropped and run again, and what it spent as far as a record says."""

    #: How many: sessions of the raw arm, decompositions and runs left behind of the harness's.
    count: Count
    #: The tokens of those whose spend a record holds.
    tokens: Count
    #: How many of them have no figure: ``tokens`` leaves them out.
    not_known: Count

    @model_validator(mode="after")
    def _what_is_known_is_of_what_was_dropped(self) -> Dropped:
        if self.not_known > self.count or (self.tokens and self.not_known == self.count):
            msg = "dropped sessions say no more tokens than those with a figure spent"
            raise ValueError(msg)
        return self

    def words(self) -> str:
        """The tokens in words: what is known, and for how many nothing is."""
        if not self.not_known:
            return str(self.tokens)
        if self.not_known == self.count:
            return NOT_KNOWN
        return f"{self.tokens}, and {NOT_KNOWN} for {self.not_known} of them"


def dropped_of(spent: Iterable[object]) -> Dropped:
    """What was dropped, from each one's tokens as its ledger line holds them.

    Anything but a count (none recorded, or a spend that could not be read) is not known.
    """
    every = list(spent)
    known = [tokens for tokens in every if type(tokens) is int and tokens >= 0]
    return Dropped(count=len(every), tokens=sum(known), not_known=len(every) - len(known))


def summed(every: Iterable[Dropped | None]) -> Dropped | None:
    """The sum over trials; ``None``, not stated, where any one of them states nothing."""
    total = Dropped(count=0, tokens=0, not_known=0)
    for one in every:
        if one is None:
            return None
        total = Dropped(
            count=total.count + one.count,
            tokens=total.tokens + one.tokens,
            not_known=total.not_known + one.not_known,
        )
    return total
