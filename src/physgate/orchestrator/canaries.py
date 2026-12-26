"""Whether a session's stream shows a canary: verbatim, or in a form a read can show it in.

A canary marks material no session may read (the held-out tier, reviewer rubrics). The
hooks refuse every read of that material they can judge; a read whose path is built
while the command runs is judged by nothing, and shows the canary in the session's own
stream, as a tool's output. Not always verbatim: a read printed in two halves, in
upper case, reversed, as hex or as base64, wrapped or not, shows the content with no
verbatim canary (measured on the real binary). Each of those forms is looked for, and
so is any run of :data:`PART` of a canary's characters, which a partial read shows.

**The limit, stated:** a read that shows less than :data:`PART` characters of a canary
(or a part of one encoded), or that uses the material without printing it (a count, a
comparison, a value carried into a computation), shows no canary in any form looked
for. So a hit proves the session displayed the marked material; no hit proves
nothing, and is never evidence of no exposure.
"""

from __future__ import annotations

import base64
import functools
import json
import json.encoder
import re
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from physgate.orchestrator.default_ignorable import RANGES as DEFAULT_IGNORABLE

#: The shortest run of a canary's characters taken as the canary shown. A canary is 32
#: random hex characters; a given 16-character run of one turns up by chance about once
#: in 10**19 positions. So a canary printed in two halves, or a partial read that shows
#: at least this much of it, is found.
PART = 16

_SQUEEZE = re.compile(r"\\[nrt]|\s")

#: The JSON escapes a raw line can hold: a surrogate pair, a ``\\u`` escape, a short escape.
_JSON_ESCAPE = re.compile(
    r"\\(?:u([dD][89abAB][0-9a-fA-F]{2})\\u([dD][c-fC-F][0-9a-fA-F]{2})"
    r"|u([0-9a-fA-F]{4})|([bfnrt\"\\\\/]))"
)
_SHORT = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "/": "/"}


@functools.cache
def _unseen() -> dict[int, None]:
    """Every code point that shows nothing, as a table that removes it.

    The controls, the format characters and surrogates (by category, from the interpreter's
    ``unicodedata``), and the Default_Ignorable_Code_Point set (generated from the same Unicode
    version's data).
    """
    drop: dict[int, None] = {cp: None for lo, hi in DEFAULT_IGNORABLE for cp in range(lo, hi + 1)}
    for cp in range(sys.maxunicode + 1):
        if unicodedata.category(chr(cp)) in ("Cc", "Cf", "Cs"):
            drop[cp] = None
    return drop


def unseen_removed(text: str) -> str:
    """``text`` without any code point that shows nothing: what it reads as."""
    return text.translate(_unseen())


def _escaped_one(m: re.Match[str]) -> str:
    """The character one JSON escape stands for."""
    if m.group(1):
        high, low = int(m.group(1), 16), int(m.group(2), 16)
        return chr(0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00))
    if m.group(3):
        return chr(int(m.group(3), 16))
    return _SHORT[m.group(4)]


def _unescaped(raw: str) -> str:
    return _JSON_ESCAPE.sub(_escaped_one, raw)


def _values(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _values(item)


def _keys(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


class _DuplicateKeyError(ValueError):
    """A JSON object names one key twice: a decoder keeps only the last value."""


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise _DuplicateKeyError
    return dict(pairs)


def _event(raw: str) -> object:
    return json.loads(raw, object_pairs_hook=_no_duplicates)


def line_text(line: bytes) -> str | None:
    """One stream line as both scans read it, or ``None`` if it cannot be read at all.

    Decoded strictly as UTF-8, never by a guess at another encoding: a line that is not UTF-8
    cannot be read. Read twice, so no one reading alone can find it clean: raw, its escapes
    undone; and, when it decodes as JSON, as its string values joined, then its keys. A line
    whose JSON names a key twice cannot be read, since a decoder keeps only the last value.
    Every code point that shows nothing is removed, so a value split by one reads as itself.
    """
    try:
        raw = line.decode("utf-8")
    except UnicodeDecodeError:
        return None
    as_raw = unseen_removed(_unescaped(raw))
    try:
        event = _event(raw)
    except _DuplicateKeyError:
        return None
    except (ValueError, RecursionError):
        return as_raw
    if not isinstance(event, (dict, list, str)):
        return as_raw
    values = unseen_removed("".join(_values(event)))
    return f"{values} {unseen_removed(''.join(_keys(event)))} {as_raw}"


def _redacted(value: object, secret: str, mark: str) -> tuple[object, bool]:
    if isinstance(value, str):
        seen = unseen_removed(value)
        return (seen.replace(secret, mark), True) if secret in seen else (value, False)
    if isinstance(value, dict):
        out: dict[str, object] = {}
        hit = False
        for key, item in value.items():
            new_key, key_hit = _redacted(str(key), secret, mark)
            new_item, item_hit = _redacted(item, secret, mark)
            out[str(new_key)] = new_item
            hit = hit or key_hit or item_hit
        return out, hit
    if isinstance(value, list):
        items = [_redacted(item, secret, mark) for item in value]
        return [i for i, _ in items], any(h for _, h in items)
    return value, False


def redact_line(line: bytes, secret: str, mark: str) -> bytes:
    """``line`` with ``secret`` gone wherever :func:`line_text` reads the line as holding it.

    A line that does not hold it keeps its bytes. One that does is rewritten, re-serialised with
    every non-ASCII character escaped, when single strings of its event hold the secret; it is
    replaced whole by ``mark`` when it cannot be read, does not decode as an event, holds the
    secret only across two of its strings, or cannot be rewritten for any reason at all.
    """
    if not line.strip():
        return line
    whole = mark.encode()
    try:
        text = line_text(line)
        if text is None:
            return whole
        if secret not in text:
            # The last reading: the bytes themselves. A line kept must not hold it there either.
            return whole if _raw_holds(line, secret) else line
        rewritten, hit = _redacted(_event(line.decode("utf-8")), secret, mark)
        if not hit:
            return whole
        out = json.dumps(rewritten, ensure_ascii=True, separators=(",", ":")).encode()
        again = line_text(out)
        clean = again is not None and secret not in again and not _raw_holds(out, secret)
    except Exception:  # noqa: BLE001 - any failure fails closed: the whole line goes
        return whole
    return out if clean else whole


def _raw_holds(line: bytes, secret: str) -> bool:
    """Whether the line's bytes hold the secret as written, or as JSON would escape it."""
    escape = (json.encoder.encode_basestring, json.encoder.encode_basestring_ascii)
    forms = {secret, *(form(secret)[1:-1] for form in escape)}
    return any(form.encode() in line for form in forms)


def redact_text(data: bytes, secret: str, mark: str) -> bytes:
    """A whole stream with ``secret`` gone, line by line, across lines and across pieces.

    Each line as :func:`redact_line` leaves it; then the stream is read as one text, every line's
    reading joined without its line break, and each line a remaining occurrence touches is
    replaced by ``mark``. If an occurrence cannot be placed on lines, the whole stream is. Last,
    the pieces the model's words were streamed in (:func:`_streamed_blocks`) are read joined, and
    every piece an occurrence touches is replaced too; if that fails, the whole stream is.
    """
    out = [redact_line(line, secret, mark) for line in data.split(b"\n")]
    for _ in range(len(out) + 1):
        readings = [(line_text(line) or "") if line.strip() else "" for line in out]
        joined = "".join(readings)
        at = joined.find(secret)
        if at < 0:
            break
        start, placed = 0, False
        for i, reading in enumerate(readings):
            end = start + len(reading)
            if reading and start < at + len(secret) and end > at:
                out[i], placed = mark.encode(), True
            start = end
        if not placed:
            return mark.encode()
    else:
        return mark.encode()
    try:
        for pieces in _streamed_blocks(out):
            for i in _pieces_showing(pieces, secret):
                out[i] = mark.encode()
    except Exception:  # noqa: BLE001 - any failure fails closed: the whole stream goes
        return mark.encode()
    return b"\n".join(out)


def _streamed_blocks(lines: list[bytes]) -> list[list[tuple[int, str]]]:
    """Each content block's text as it was streamed: its pieces in order, each with its line.

    A session's stream holds what the model writes twice: whole, in the message's own event, and
    in pieces of a few characters, each in a ``content_block_delta`` event of its own. A piece
    belongs to a session, the tool call it answers beneath (another agent's messages may lie
    between), the message begun last there, the block's index and the kind of its delta.
    """
    blocks: dict[str, list[tuple[int, str]]] = {}
    begun: dict[str, int] = {}
    for i, line in enumerate(lines):
        if b"content_block_delta" not in line and b"message_start" not in line:
            continue
        try:
            read = _event(line.decode("utf-8"))
        except (ValueError, RecursionError):
            continue  # not an event: the passes before this one have read it as it stands
        event = read.get("event") if isinstance(read, dict) else None
        if not isinstance(read, dict) or not isinstance(event, dict):
            continue
        speaker = repr((read.get("session_id"), read.get("parent_tool_use_id")))
        delta = event.get("delta")
        if event.get("type") == "message_start":
            begun[speaker] = i
        elif event.get("type") == "content_block_delta" and isinstance(delta, dict):
            key = repr((speaker, begun.get(speaker), event.get("index"), delta.get("type")))
            text = "".join(_values({k: v for k, v in delta.items() if k != "type"}))
            blocks.setdefault(key, []).append((i, text))
    return list(blocks.values())


def _pieces_showing(pieces: list[tuple[int, str]], secret: str) -> set[int]:
    """The lines of the ``pieces`` that show ``secret`` when joined, as written or unescaped.

    A tool's input is streamed as JSON text, so it is read with its escapes undone too; an
    escape may itself be cut in two, so it is undone in the joined text and each character is
    traced back to what it was written as.
    """
    joined = "".join(text for _, text in pieces)
    shown: list[tuple[int, int]] = []
    if secret in unseen_removed(joined):
        shown += _spans([(c, i, i + 1) for i, c in enumerate(joined)], secret)
    if secret in unseen_removed(_unescaped(joined)):
        read: list[tuple[str, int, int]] = []
        at = 0
        for m in _JSON_ESCAPE.finditer(joined):
            read += [(joined[i], i, i + 1) for i in range(at, m.start())]
            read.append((_escaped_one(m), m.start(), m.end()))
            at = m.end()
        read += [(joined[i], i, i + 1) for i in range(at, len(joined))]
        shown += _spans(read, secret)
    found: set[int] = set()
    start = 0
    for line, text in pieces:
        end = start + len(text)
        if any(start < last and end > first for first, last in shown):
            found.add(line)
        start = end
    return found


def _spans(read: list[tuple[str, int, int]], secret: str) -> list[tuple[int, int]]:
    """Where each occurrence of ``secret`` in ``read`` was written: its first and last place.

    ``read`` is one character a time, with where it was written; what shows nothing is passed
    over, as everywhere here.
    """
    seen = [one for one in read if ord(one[0]) not in _unseen()]
    text = "".join(c for c, _, _ in seen)
    spans: list[tuple[int, int]] = []
    at = text.find(secret)
    while at >= 0:
        spans.append((seen[at][1], seen[at + len(secret) - 1][2]))
        at = text.find(secret, at + 1)
    return spans


def _base64_cores(canary: str) -> list[str]:
    """The base64 runs a canary always becomes, wherever it falls in the encoded bytes.

    Base64 encodes three bytes as four characters, so the canary's encoding depends on
    its offset modulo three; the groups at its two ends also hold neighbouring bytes,
    and are dropped.
    """
    cores = []
    for offset in range(3):
        encoded = base64.b64encode(b"\0" * offset + canary.encode()).decode()
        cores.append(encoded[4 if offset else 0 : -4])
    return cores


def canary_seen(data: bytes, live: frozenset[str]) -> str | None:
    """The first of ``live`` that ``data`` shows, in any form looked for, if any.

    ``data`` is a session's stream as the runtime wrote it: JSON lines, in which a tool's
    output is a JSON string, so a line break in the output is a backslash and an ``n``.
    """
    if not live:
        return None
    # Each line read as its decoded text, every code point that shows nothing removed: a canary
    # split by one, however the line writes it, is the canary shown. A line that cannot be read
    # at all counts as showing the canary: nothing is known of what it shows.
    texts: list[str] = []
    for line in data.split(b"\n"):
        if not line.strip():
            continue
        read = line_text(line)
        if read is None:
            return sorted(live)[0]
        texts.append(read)
    # Joined as the redaction joins them: a value split across lines is read whole too.
    text = "".join(texts)
    squeezed = _SQUEEZE.sub("", text)
    lowered = (text.lower(), squeezed.lower())
    for canary in sorted(live):
        plain = canary.lower()
        forms = (plain, plain[::-1], canary.encode().hex())
        if any(form in view for form in forms for view in lowered):
            return canary
        if any(core in view for core in _base64_cores(canary) for view in (text, squeezed)):
            return canary
        runs = {plain[i : i + PART] for i in range(len(plain) - PART + 1)}
        if any(run in view for run in runs for view in lowered):
            return canary
    return None


@dataclass(frozen=True)
class CanaryCheck:
    """Whether a text shows a held-out canary or a rubric's, in any form looked for.

    The text a person or a reviewer wrote for a role session (a note, a quoted verdict) is held
    to the same canaries as a session's own stream, with the same limit: a hit proves the text
    shows the marked material, and no hit proves nothing.
    """

    held_out: frozenset[str]
    review_material: frozenset[str]

    def seen(self, text: str) -> Literal["held_out", "review_material"] | None:
        """The held-out tier first, since its exposure is the one that is counted (ARCH-141)."""
        data = text.encode()
        if canary_seen(data, self.held_out) is not None:
            return "held_out"
        if canary_seen(data, self.review_material) is not None:
            return "review_material"
        return None
