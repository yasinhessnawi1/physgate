"""The interview's record: one file of lines, appended and never rewritten, chained by digest.

``conversation.jsonl`` holds everything that happened in one interview, in order: what the
person wrote (``human``), what the model answered and what became of it (``collaborator``), and
what the harness itself did (``deterministic``). Each line carries its number and the sha256 of
the line before it, so a line taken out, put in or changed breaks every line after it.

The record is a file a later reader replays, so it is read as strictly as it is written
(:func:`read_record`): every line is the closed form :class:`Line`, numbered from 1 without a
gap, chained to the one before, and one the writer could have written given every line before
it. That last holds a line to its context and not only to its own fields: the first line opens
the interview and no other does; a person's line names the person the interview was opened for;
a message's digest is the digest of its words; and a quote an accepted answer carries is, word
for word, in the message it names. A file that is not UTF-8, not JSON, not this form, or cut
short in its last line is refused whole (:class:`RecordError`): an interview is never taken up
again, so there is no half-written line to forgive.

**The quote check** (:func:`quote_refusal`). An answer of the model that quotes the person names,
for each quote, the number of the person's message and that message's sha256, and gives the
words. The words must be in that message exactly as written, character for character, and must
not begin or end inside a word or a number (``5 A`` is no quote of ``0.5 A``, nor ``200 rpm`` of
``1 200 rpm``). A record of an earlier version may hold a quote that cut a number of the second
kind, and is still read. The check reads the record from the file each time
(:func:`check_quotes`), never from what the process remembers. Its refusal names the quote by
its place and never repeats the model's words.

**What the chain cannot show.** Nothing here signs a line, so the chain shows a change only to
whoever does not also rewrite every line after it: someone who can write the file can write a
whole new chain. And the last line is named by no line after it, so a change to it alone, that
leaves it a line the writer could have written, is not seen until another line follows. What is
acted on is therefore never the last line alone: a brief is frozen and a start is asked for only
by the digest of bytes that are read again and held to it.

**A record cut short.** Whole lines cut from the end leave a chain that holds. So every end of an
interview but an error writes a closing line (:data:`CLOSING`), after which no line is written,
and a reader of an interview that is over reads it with :func:`read_ended_record`, which refuses
a record whose last line is not one: the interview did not end, or the record was cut short.
While the interview goes on its own command reads it with :func:`read_record`.

An append is written through to the disk before it returns (``fsync``), and the file is opened
without following a link at its name.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from physgate.briefs.check import refused_character
from physgate.briefs.wording import NUMBER
from physgate.orchestrator.common import Timestamp

RECORD_NAME = "conversation.jsonl"
SCHEMA_VERSION: Literal[1] = 1
#: What the first line names as the line before it.
FIRST = "0" * 64

Actor = Literal["human", "collaborator", "deterministic"]
#: What each actor may be recorded as doing. The collaborator's are the answers the model may
#: give (held equal to the action list by a test) and ``no_answer``, a call that gave none.
ACTIONS: Mapping[str, tuple[str, ...]] = {
    "human": ("message", "confirm", "start", "end"),
    "collaborator": ("ask", "draft", "propose_brief", "request_start", "no_answer"),
    "deterministic": (
        "open",
        "write_proposal",
        "freeze",
        "start",
        "not_sent",
        "stop_on_canary",
        "end",
    ),
}
#: The harness's lines that end an interview: one of them is its record's last line, and no line
#: follows it.
CLOSING = ("end", "stop_on_canary")
#: The answers that carry quotes of the person.
QUOTING = ("draft", "propose_brief")
Outcome = Literal["recorded", "accepted", "carried_out", "refused", "failed"]

#: The longest message of the person's, and the longest quote of one, in characters.
MAX_MESSAGE = 4_000
MAX_QUOTE = 2_000
#: The most quotes one answer carries.
MAX_QUOTES = 64
#: The longest reason and the longest argument a line records, in characters.
MAX_REASON = 4_000
MAX_ARGUMENT = 32_000

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class RecordError(Exception):
    """The record is not one this package wrote, or a line does not follow from the others."""

    def __init__(self, message: str, **context: str) -> None:
        """Store ``context`` alongside the message."""
        super().__init__(message)
        self.context: dict[str, str] = dict(context)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Quote(_Frozen):
    """Words of the person's: the number of their message, its sha256, and the words."""

    turn: int = Field(ge=1)
    sha256: Sha256
    text: str = Field(min_length=1, max_length=MAX_QUOTE)


class Quantity(_Frozen):
    """A number with its unit: no line records a bare number."""

    value: int = Field(ge=0)
    unit: str = Field(min_length=1, max_length=16)


class StreamRef(_Frozen):
    """A call's stream beneath the interview's folder, and its seal taken when the call ended."""

    path: str = Field(pattern=r"^calls/[0-9]{4}/stdout\.jsonl$")
    sha256: Sha256
    length: Quantity


class Line(_Frozen):
    """One line of the record."""

    schema_version: Literal[1]
    seq: int = Field(ge=1)
    prev: Sha256
    at: Timestamp
    actor: Actor
    #: The person, on a line of theirs.
    operator: str | None = None
    #: The model that answered, its session and the binary's version, on a line of the model's.
    model: str | None = None
    session_id: str | None = None
    claude_version: str | None = None
    action: str
    arguments: dict[str, Annotated[str, StringConstraints(max_length=MAX_ARGUMENT)] | Quantity]
    quotes: tuple[Quote, ...] = Field(default=(), max_length=MAX_QUOTES)
    outcome: Outcome
    reason: str = Field(default="", max_length=MAX_REASON)
    stream: StreamRef | None = None
    prompt_sha256: Sha256 | None = None

    @model_validator(mode="after")
    def _one_actor_s_line(self) -> Line:
        if self.action not in ACTIONS[self.actor]:
            msg = f"{self.actor} is never recorded as doing {self.action!r}"
            raise ValueError(msg)
        of_the_model = (self.model, self.session_id, self.claude_version, self.prompt_sha256)
        if self.actor == "collaborator":
            if any(not field for field in of_the_model) or self.stream is None:
                msg = "a line of the model's names its model, session, version, prompt and stream"
                raise ValueError(msg)
            if self.outcome not in ("accepted", "refused", "failed"):
                msg = "an answer is accepted, refused or failed"
                raise ValueError(msg)
            if self.action == "no_answer" and self.outcome != "failed":
                msg = "a call that gave no answer failed"
                raise ValueError(msg)
        elif any(field is not None for field in of_the_model) or self.stream is not None:
            msg = "only a line of the model's names a model, a session or a stream"
            raise ValueError(msg)
        if (self.actor == "human") != (self.operator is not None):
            msg = "a person's line, and no other, names the person"
            raise ValueError(msg)
        if self.actor == "human" and self.outcome != "recorded":
            msg = "what a person wrote is recorded, never judged"
            raise ValueError(msg)
        if self.quotes and not (
            self.actor == "collaborator" and self.action in QUOTING and self.outcome == "accepted"
        ):
            msg = "only an accepted answer that quotes the person carries quotes"
            raise ValueError(msg)
        if self.actor == "human" and self.action == "message":
            text, digest = self.arguments.get("text"), self.arguments.get("text_sha256")
            if not isinstance(text, str) or set(self.arguments) != {"text", "text_sha256"}:
                msg = "a message records its words and their digest"
                raise ValueError(msg)
            if len(text) > MAX_MESSAGE or digest != sha256_of(text):
                msg = "a message's digest is the digest of its words"
                raise ValueError(msg)
        return self


def sha256_of(text: str) -> str:
    """The sha256 of ``text`` as UTF-8, in lowercase hex."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def messages(lines: Sequence[Line]) -> dict[int, str]:
    """The person's messages, by their number in the record."""
    return {
        line.seq: str(line.arguments["text"])
        for line in lines
        if line.actor == "human" and line.action == "message"
    }


#: A word of a message: a number with its decimals, or a run of letters and digits.
_WORD = re.compile(r"\d+(?:[.,]\d+)*|\w+")
#: A number of a message, whole: its minus, its thousands set apart, its power, its fraction.
_NUMBER = re.compile(NUMBER)


def _inside_a_word(message: str, start: int, end: int, *, whole_numbers: bool) -> bool:
    """Whether ``message[start:end]`` begins or ends inside a word or a number of ``message``."""
    patterns = (_WORD, _NUMBER) if whole_numbers else (_WORD,)
    return any(
        word.start() < start < word.end() or word.start() < end < word.end()
        for pattern in patterns
        for word in pattern.finditer(message)
    )


def quote_refusal(
    lines: Sequence[Line], quotes: Sequence[Quote], *, whole_numbers: bool = True
) -> str | None:
    """Why a quote is not the person's words as ``lines`` record them, or ``None``.

    Each quote names a message of the person's by its number and its sha256, and its words are
    in that message exactly, as whole words. The refusal names the quote by its place.

    A quote may cut no number, however the number is written: ``200 rpm`` is no quote of
    ``1 200 rpm``, nor ``20 °C`` of ``-20 °C``. Only a reader of a record leaves that out
    (``whole_numbers=False``): earlier versions took such a quote, and a record that holds one is
    still a record they wrote.
    """
    said = messages(lines)
    for at, quote in enumerate(quotes, start=1):
        message = said.get(quote.turn)
        if message is None:
            return f"quote {at} names turn {quote.turn}, which is no message of the person's"
        if quote.sha256 != sha256_of(message):
            return f"quote {at} gives another sha256 than the message at turn {quote.turn} has"
        if not any(char.isalnum() for char in quote.text):
            return f"quote {at} holds no word"
        start = message.find(quote.text)
        whole = False
        while start != -1 and not whole:
            end = start + len(quote.text)
            whole = not _inside_a_word(message, start, end, whole_numbers=whole_numbers)
            start = message.find(quote.text, start + 1)
        if not whole:
            return (
                f"quote {at} is not in the message at turn {quote.turn} word for word, as "
                "whole words"
            )
    return None


def check_quotes(path: Path, quotes: Sequence[Quote]) -> str | None:
    """:func:`quote_refusal` against the record as the file at ``path`` holds it now.

    Raises:
        RecordError: the file is not a record.
    """
    return quote_refusal(read_record(path), quotes)


def _follows(line: Line, before: Sequence[Line]) -> str | None:
    """Why ``line`` is not one the writer could have written after ``before``, or ``None``."""
    opening = line.actor == "deterministic" and line.action == "open"
    if opening != (not before):
        return "the first line, and no other, opens the interview"
    if not before:
        return None
    last = before[-1]
    if last.actor == "deterministic" and last.action in CLOSING:
        return "no line follows the line that ended the interview"
    if line.actor == "human" and line.operator != before[0].arguments.get("operator"):
        return "a person's line names another person than the interview was opened for"
    if line.quotes:
        return quote_refusal(before, line.quotes, whole_numbers=False)
    return None


def _parse(raw: bytes, at: int) -> Line:
    try:
        json.loads(raw.decode("utf-8"))
        return Line.model_validate_json(raw)
    except UnicodeDecodeError:
        why = "is not UTF-8"
    except RecursionError:
        why = "is nested too deeply to read"
    except ValidationError as exc:
        problems = exc.errors()
        where = ".".join(str(part) for part in problems[0]["loc"]) if problems else ""
        kind = problems[0]["type"] if problems else "its form"
        why = f"is not a line of this record ({where or 'its form'}: {kind})"
    except ValueError:
        why = "is not JSON"
    msg = f"line {at} of the record {why}"
    raise RecordError(msg, line=str(at))


def _read(path: Path) -> tuple[tuple[Line, ...], str]:
    """The record's lines, and the digest the next line chains to."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        msg = "the record cannot be opened, or a link stands at its name"
        raise RecordError(msg, path=str(path), error=type(exc).__name__) from exc
    with os.fdopen(fd, "rb") as handle:
        data = handle.read()
    if data and not data.endswith(b"\n"):
        msg = "the record's last line is cut short"
        raise RecordError(msg, path=str(path))
    lines: list[Line] = []
    prev = FIRST
    for at, raw in enumerate(data.split(b"\n")[:-1], start=1):
        line = _parse(raw, at)
        if line.seq != at or line.prev != prev:
            msg = f"line {at} of the record does not follow the line before it"
            raise RecordError(msg, line=str(at))
        why = _follows(line, lines)
        if why is not None:
            msg = f"line {at} of the record is not one its writer wrote: {why}"
            raise RecordError(msg, line=str(at))
        lines.append(line)
        prev = hashlib.sha256(raw).hexdigest()
    return tuple(lines), prev


def read_record(path: Path) -> tuple[Line, ...]:
    """Every line of the record at ``path``, each held to its form, its chain and its context.

    Raises:
        RecordError: the file cannot be read, or holds anything the writer could not have
            written: see the module's own words.
    """
    return _read(path)[0]


def read_ended_record(path: Path) -> tuple[Line, ...]:
    """:func:`read_record`, for an interview that is over: its last line is its closing line.

    Raises:
        RecordError: as :func:`read_record`; or the last line is not one that ends an
            interview (:data:`CLOSING`), so the interview did not end or the record was cut
            short, whole lines and all.
    """
    lines = read_record(path)
    last = lines[-1] if lines else None
    if last is None or last.actor != "deterministic" or last.action not in CLOSING:
        msg = (
            "the record does not end with the line that ends an interview: the interview did "
            "not end, or the record was cut short"
        )
        raise RecordError(msg, path=str(path))
    return lines


def append(
    path: Path, *, at: str, actor: Actor, action: str, outcome: Outcome, **fields: Any
) -> Line:  # noqa: ANN401 - the line's own fields, validated whole below
    """Append one line to the record at ``path`` and return it; the file is read first.

    The line's number and the digest it chains to are taken from the file as it stands, read
    and held to its form whole, so nothing of the record lives only in this process. The line
    is validated in its context before a byte is written, and written through to the disk.

    Raises:
        RecordError: the file is not a record, or the line could not follow it.
    """
    before, prev = _read(path) if os.path.lexists(path) else ((), FIRST)
    try:
        line = Line(
            schema_version=SCHEMA_VERSION,
            seq=len(before) + 1,
            prev=prev,
            at=at,
            actor=actor,
            action=action,
            outcome=outcome,
            **fields,
        )
    except ValidationError as exc:
        problems = exc.errors()
        msg = f"a line that is not of this record's form was not written ({problems[0]['type']})"
        raise RecordError(msg, action=action) from exc
    for name, value in line.arguments.items():
        refused = refused_character(value) if isinstance(value, str) else None
        if refused is not None:
            msg = f"a line whose {name} holds a refused character was not written"
            raise RecordError(msg, action=action)
    why = _follows(line, before) or quote_refusal(before, line.quotes)
    if why is not None:
        msg = f"a line that does not follow the record was not written: {why}"
        raise RecordError(msg, action=action)
    raw = json.dumps(line.model_dump(mode="json"), sort_keys=True).encode("ascii") + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        written = 0
        while written < len(raw):
            written += os.write(fd, raw[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    return line


def write_whole(path: Path, data: bytes) -> None:
    """Write ``data`` beside ``path`` and rename it into place, through no link, synced first.

    The file is made under a name of its own in the same folder, owner-only, and renamed over
    ``path`` only once every byte is on the disk: a reader sees the whole file or none of it.
    """
    part = path.with_name(f".{path.name}.part")
    with contextlib.suppress(FileNotFoundError):
        os.unlink(part)
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        written = 0
        while written < len(data):
            written += os.write(fd, data[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(part, path)
