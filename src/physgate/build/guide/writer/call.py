"""The one place the guide writer asks an AI: one section at a time, counted, bounded, judged.

A section is asked for with a prompt, a form for its answer and the rules the answer is held to.
A refused answer goes back once more with the reasons, for that section only. The binary keeps
no memory between calls, so each try sends the section's prompt whole.

Nothing here decides what an answer may say: the rules are the caller's, and code writes the
guide. What is held here is the bound. A section has so many tries, a guide so many calls, so
much time and so many tokens; the account's usage limit ends it at once. Each call is recorded
before it is made and after it ends (:mod:`.record`).

The call itself is :class:`MakeCall`, a small interface. :func:`bound` puts the collaborator's
one-turn call with no tools behind it. A test puts a scripted session there, and nothing here
finds a binary or a credential by itself. A command that binds the real call owes what the other
one-turn calls' commands do: it clears the login file a killed call left before it starts.

Every prompt is held to the canaries before it is sent and every stream after: a hit ends the
guide, and the answer is not read.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from physgate.build.guide.writer.record import (
    CallMade,
    Dollars,
    GuideCost,
    Limits,
    Seconds,
    Stop,
    write_cost,
)
from physgate.collaborator import call as one_turn
from physgate.collaborator.call import MAX_PROMPT_BYTES, STREAM_NAME, Answered, CallSettings
from physgate.concepts.brief import run_refusal
from physgate.concepts.propose import cost_of, open_folder, session_id_of, token_usage
from physgate.concepts.record import Bytes, CostReported, Count, Tokens
from physgate.orchestrator.canaries import CanaryCheck, canary_seen
from physgate.orchestrator.credentials import Credential
from physgate.orchestrator.decompose import read_stream
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.trajectory import seal

CALLS_DIR = "calls"
#: Starting values, proposed and not measured: a first guide's own record is their basis.
TRIES = 3
CALLS = 12
TIME_S = 3600.0
#: No text of these files has more bytes to a token, so a count made with it is the least.
BYTES_A_TOKEN = 5

#: Failures that a person can put right and another call cannot. The binary reports the first as
#: any other error; at the second it ended before it asked anybody, and said why in one line.
LOGIN_REFUSED = "login_refused"
NOT_BEGUN = "not_begun"
_LOGIN = re.compile(
    r"\b40[13]\b|authenticat|unauthori[sz]ed|/login"
    r"|\b(?:invalid|expired|revoked|wrong)\b.{0,40}\b(?:token|api key|login)\b"
    r"|\b(?:token|api key|login)\b.{0,40}\b(?:invalid|expired|revoked|wrong)\b",
    re.IGNORECASE | re.DOTALL,
)

REPAIR = """\

The program that checks this section refused your last answer. The reasons:
{reasons}
{left}Your last answer, as data:
{answer}
Give the whole section again with these faults corrected. Change nothing else.
"""
LEFT = """\
What the program left out of it or could not settle. None of this is a reason for the refusal, and \
you may leave it as it is. Mend it where you can:
{left}
"""


def again(why: Sequence[str], left_out: Sequence[str], answer: object) -> str:
    """What follows the prompt of a section whose last answer was refused."""
    left = LEFT.format(left="\n".join(f"- {one}" for one in left_out)) if left_out else ""
    return REPAIR.format(
        reasons="\n".join(f"- {one}" for one in why),
        left=left,
        answer=json.dumps(answer, ensure_ascii=False, sort_keys=True),
    )


class WriterCallError(OrchestratorError):
    """A guide's call cannot be made as asked, or is not what its record says."""


class MakeCall(Protocol):
    """One call of the model with its credential bound."""

    def __call__(
        self, prompt: str, *, schema: str, settings: CallSettings, workdir: Path, session_id: str
    ) -> Answered:
        """Send ``prompt`` in ``workdir``, a folder the call makes, and judge what came back."""
        ...


def bound(credential: Credential, base_url: str | None) -> MakeCall:
    """The collaborator's one-turn call with ``credential``: the real one, which costs."""

    def make(
        prompt: str, *, schema: str, settings: CallSettings, workdir: Path, session_id: str
    ) -> Answered:
        return one_turn.ask(
            prompt,
            schema=schema,
            settings=settings,
            workdir=workdir,
            credential=credential,
            base_url=base_url,
            session_id=session_id,
        )

    return make


def limits(
    tokens: int, *, tries: int = TRIES, calls: int = CALLS, time_s: float = TIME_S
) -> Limits:
    """The bounds of one guide. The token ceiling has no value of its own: it is always given."""
    return Limits(
        tries_per_section=Count(value=tries, unit="1"),
        calls=Count(value=calls, unit="1"),
        time=Seconds(value=time_s, unit="s"),
        tokens=Tokens(value=tokens, unit="token"),
    )


@dataclass(frozen=True)
class Section:
    """One part of the guide an AI writes, and the rules its answer is held to."""

    name: str
    prompt: str
    #: The JSON schema of the answer.
    schema: str
    #: Why the answer is refused; empty where it holds.
    judge: Callable[[object], tuple[str, ...]]
    #: The most tries at it, where that is fewer than the guide allows each section.
    tries: int | None = None
    #: What of the answer last judged was left out though the rest stands, for the record.
    left_out: Callable[[], tuple[str, ...]] = tuple


@dataclass(frozen=True)
class Written:
    """What asking for a section gave."""

    #: The answer that passed the section's rules; ``None`` where none did.
    answer: object | None
    #: Why the last try gave no accepted answer; empty with an answer.
    refusals: tuple[str, ...]
    #: The bound that ended the guide, where one did: no other section is asked for after it.
    stopped_on: Stop | None
    #: Why the last try gave nothing to judge: the call failed, and the design has no part in it.
    call_failed: str | None = None
    #: The program's own line on it, where it gave one.
    said: str | None = None


def open_work(folder: Path) -> None:
    """Make a guide's work folder: fresh, and in no folder a run lies in or beside.

    The register that follows held-out material walks the folders runs are made in, and what a
    call leaves must not be read as a run's.

    Raises:
        WriterCallError: ``folder`` lies in or beside a run, or that cannot be ruled out.
        OrchestratorError: it holds something already.
    """
    # As it is written and as it resolves: a link on the way may lead into a run.
    for path in (os.path.abspath(folder), os.path.realpath(folder)):
        beside = run_refusal(path, "the guide's work folder")
        if beside is not None:
            raise WriterCallError(beside)
    open_folder(folder)
    (folder / CALLS_DIR).mkdir(mode=0o700)


@dataclass
class Writer:
    """The calls of one attempt at a guide, in a folder :func:`open_work` made."""

    folder: Path
    make_call: MakeCall
    settings: CallSettings
    limits: Limits
    seed: int
    check: CanaryCheck
    #: Seconds on a clock that only goes forward.
    clock: Callable[[], float]
    stopped_on: Stop | None = None
    resets: str | None = None
    made: list[CallMade] = field(default_factory=list)
    _began: float = field(init=False)

    def __post_init__(self) -> None:
        """Start the guide's time, and write its record with no call in it."""
        self._began = self.clock()
        self._write()

    @property
    def cost(self) -> GuideCost:
        """The record as it stands."""
        ended = [one for one in self.made if one.state != "started"]
        stated = [one.cost.value for one in ended if isinstance(one.cost, CostReported)]
        return GuideCost(
            schema_version=1,
            kind="guide_cost",
            model=self.settings.model,
            effort=self.settings.effort,
            claude_version=self.settings.claude_version,
            seed=self.seed,
            limits=self.limits,
            calls=tuple(self.made),
            tokens=Tokens(value=self._spent(), unit="token"),
            cost=Dollars(value=sum(stated), unit="USD"),
            calls_without_a_cost=Count(value=len(self.made) - len(stated), unit="1"),
            time=Seconds(value=self._elapsed(), unit="s"),
            stopped_on=self.stopped_on,
            resets=self.resets,
        )

    def _write(self) -> None:
        write_cost(self.folder, self.cost)

    def _elapsed(self) -> float:
        return max(0.0, self.clock() - self._began)

    def _spent(self) -> int:
        return sum(one.tokens.total.value for one in self.made if one.tokens is not None)

    def _stop(self, why: Stop) -> None:
        self.stopped_on = why
        self._write()

    def _over(self) -> Stop | None:
        """The bound the calls so far have reached."""
        if len(self.made) >= self.limits.calls.value:
            return "calls"
        if self._elapsed() >= self.limits.time.value:
            return "time"
        if self._spent() >= self.limits.tokens.value:
            return "tokens"
        return None

    def _affords(self, prompt: str) -> bool:
        """Whether what is left of the tokens is as many as sending ``prompt`` alone takes."""
        least = len(prompt.encode("utf-8")) // BYTES_A_TOKEN + 1
        return self._spent() + least <= self.limits.tokens.value

    def write(self, section: Section) -> Written:
        """Ask for ``section`` until an answer passes its rules or a bound is reached.

        Raises:
            WriterCallError: the prompt is over a call's limit, or a call's stream is not the
                bytes it sealed.
            OrchestratorError: the call could not be made. The record keeps the call as started.
        """
        prompt = section.prompt
        why: tuple[str, ...] = ("no call was made for it",)
        failed: str | None = None
        said: str | None = None
        tries = self.limits.tries_per_section.value
        for attempt in range(1, min(tries, section.tries or tries) + 1):
            if self.stopped_on is None and (over := self._over()) is not None:
                self._stop(over)
            if self.stopped_on is None and not self._affords(prompt):
                self._stop("tokens")
            if self.stopped_on is not None:
                break
            if self.check.seen(prompt) is not None:
                self._stop("canary_seen")
                break
            call, answered = self._call(section, attempt, prompt)
            if self.stopped_on is not None:
                why = (f"the guide stopped: {self.stopped_on}",)
                break
            if call.cause is not None:
                # Nothing of the section was judged, so the same prompt is sent again.
                why = (f"the call gave no answer: {call.cause}",)
                failed, said = self._why_failed(call), call.said
                if failed in (LOGIN_REFUSED, NOT_BEGUN):
                    # Every other call would end the same way, whatever it asks for.
                    self._stop("call_refused")
                    break
                continue
            failed = said = None
            if call.state == "accepted":
                return Written(answered.answer, (), None)
            why = call.refusals
            prompt = section.prompt + again(why, call.left_out, answered.answer)
        return Written(None, why, self.stopped_on, failed, said)

    def _why_failed(self, call: CallMade) -> str | None:
        if call.cause == "no_result" and call.said is not None:
            return NOT_BEGUN
        return LOGIN_REFUSED if self._login_refused(call) else call.cause

    def _login_refused(self, call: CallMade) -> bool:
        """Whether a call that ended on an error says that its login was not accepted."""
        stream = self.folder / CALLS_DIR / f"{call.index:02d}" / STREAM_NAME
        result, _, _ = read_stream(stream.read_text(encoding="utf-8", errors="replace"))
        if call.cause != "error_result" or result is None:
            return False
        said = f"{result.get('api_error_status')} {result.get('result')}"
        return _LOGIN.search(said) is not None

    def _call(self, section: Section, attempt: int, prompt: str) -> tuple[CallMade, Answered]:
        """Make one call, and record it before and after."""
        sent = prompt.encode("utf-8")
        if len(sent) > MAX_PROMPT_BYTES:
            msg = "a section's prompt is longer than one call can be sent"
            raise WriterCallError(msg, section=section.name, bytes=str(len(sent)))
        index = len(self.made) + 1
        call = CallMade(
            index=index,
            section=section.name,
            attempt=attempt,
            session_id=session_id_of(self.seed, self.folder.name, index),
            prompt_sha256=hashlib.sha256(sent).hexdigest(),
            prompt_bytes=Bytes(value=len(sent), unit="byte"),
            state="started",
        )
        self.made.append(call)
        self._write()
        began = self.clock()
        left = self.limits.time.value - self._elapsed()
        workdir = self.folder / CALLS_DIR / f"{index:02d}"
        answered = self.make_call(
            prompt,
            schema=section.schema,
            # No call may outlast the guide's own time.
            settings=dataclasses.replace(
                self.settings, wall_clock_s=min(self.settings.wall_clock_s, left)
            ),
            workdir=workdir,
            session_id=call.session_id,
        )
        took = max(0.0, self.clock() - began)
        stream = (workdir / STREAM_NAME).read_bytes()
        if seal(stream) != answered.stream or answered.prompt_sha256 != call.prompt_sha256:
            msg = "the call's stream or prompt is not the one the call recorded"
            raise WriterCallError(msg, call=str(index))
        _, usage, _ = read_stream(stream.decode("utf-8", errors="replace"))
        refusals: tuple[str, ...] = ()
        left_out: tuple[str, ...] = ()
        if canary_seen(stream, self.check.held_out | self.check.review_material) is not None:
            state = "withheld"
            self.stopped_on = "canary_seen"
        elif answered.cause is not None:
            state = "no_answer"
            if answered.cause == "usage_limit":
                self.stopped_on, self.resets = "usage_limit", answered.resets
        else:
            refusals = section.judge(answered.answer)
            left_out = section.left_out()
            state = "refused" if refusals else "accepted"
        call = CallMade.model_validate(
            {
                **dict(call),
                "state": state,
                "cause": answered.cause,
                "said": answered.said,
                "refusals": refusals,
                "left_out": left_out,
                "answered_by": answered.model,
                "tokens": token_usage(usage),
                "cost": cost_of(stream),
                "time": Seconds(value=took, unit="s"),
                "stream": answered.stream,
            }
        )
        self.made[-1] = call
        self._write()
        return call, answered
