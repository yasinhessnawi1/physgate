"""One reading of a URL, a host, an address and a search text, and the block lists judged on it.

A session that may reach the web is held to a deny list in three places: before a fetch leaves
(on the URL the tool was given), at the recording proxy (on every tunnel and request), and after a
turn (on every result a search showed). A deny list is bypassed wherever two of those read one
spelling differently, or wherever this module reads a spelling differently from the program that
makes the request. So there is one reading, here, and it follows two rules:

* **A spelling this module cannot read in exactly one way is refused, never interpreted.** A
  backslash, a control or invisible character, userinfo, a scheme other than ``http`` and
  ``https``, a missing ``//``, a host written with compatibility characters, an escaped slash or
  an escaped percent sign in a path: each is refused with its own reason, because a second
  parser may read it otherwise.
* **Every judgement is total.** Each ``judge_*`` method returns a :class:`Verdict` for any
  input whatever, and anything that goes wrong inside is a refusal.

What is refused without any list: every IP literal in every spelling (dotted, one integer,
octal, hexadecimal, mixed, bracketed IPv6 and its IPv4-mapped forms), since only host names may
be fetched; and the names that mean this machine or its network (``localhost``, a name with no
dot, the local and internal suffixes). What a name *resolves to* is not knowable here:
:func:`classify_address` is the predicate the program that resolves names calls on each address.

The normal form (:attr:`NormalisedUrl.text`) is for comparing and recording. It is never the
URL to request: its query is sorted and its path is rewritten.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import tomllib
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, NoReturn, Self
from urllib.parse import unquote, unquote_to_bytes

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

#: The operator's list, beside this module: the entries that ship with the mechanism.
OPERATOR_LIST_FILE = Path(__file__).with_name("operator_block_list.toml")
#: The table of :data:`OPERATOR_LIST_FILE` that holds its entries.
OPERATOR_TABLE = "operator"

#: A URL longer than this is refused unread.
MAX_URL_LENGTH = 8192
#: A search query or a result's title longer than this is refused unread.
MAX_TEXT_LENGTH = 16384
#: How many times an escaped text is unescaped before it is refused as never settling.
MAX_DECODE_ROUNDS = 6
#: How deep a URL carried inside a wrapper's URL is followed before it is refused.
MAX_WRAP_DEPTH = 3
#: How many carried URLs or host names one wrapper URL may hold before it is refused.
MAX_CARRIED = 16
#: How many words of a search query may name an address before the query is refused unread.
MAX_QUERY_WORDS = 64
#: The shortest host refused whole (counted without its dots) that a query is also refused for
#: writing out as words. A shorter one reads as everyday words ("is gd", "s id"); written with
#: its dot it is still read as an address and refused.
MIN_WRITTEN_HOST = 7
#: The shortest search term a list may hold: a shorter one would refuse nearly every text.
MIN_TERM_LENGTH = 3

_SCHEMES = frozenset({"http", "https"})
_DEFAULT_PORTS = {"http": 80, "https": 443}
#: Names that mean this machine or the network it sits in, each with every name beneath it.
LOCAL_SUFFIXES = ("localhost", "local", "internal", "home.arpa", "localdomain")

_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):")
_PORT = re.compile(r"[0-9]{0,5}")
_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")
#: What the last label of an IPv4 literal looks like, in every base a URL parser reads.
_NUMBER = re.compile(r"[0-9]+|0x[0-9a-f]*")
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
#: Escapes a path may not hold: a slash, a backslash, a percent sign or a control.
_AMBIGUOUS_ESCAPE = re.compile(r"%(?:2F|5C|25|[01][0-9A-F]|7F)")
_UNRESERVED = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
_EMBEDDED_URL = re.compile(r"https?:/+")
_HOST_LIKE = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)+")
_CARRIED_END = re.compile(r"[\s\"'<>]")
_SEGMENT_BREAK = re.compile(r"[/?#&=]")
#: What parts one word of a query from the next, beside spaces: quotes, brackets, lists.
_QUERY_BREAK = re.compile(r"[\s\"'()\[\]{}<>,;|]+")
#: A search operator before a word (``site:``, ``inurl:``, ``-site:``, any other of the shape).
_QUERY_OPERATOR = re.compile(r"[a-z0-9_]*:")
#: Punctuation at the edge of a word of a query that is no part of an address.
_QUERY_EDGE = ".:!?*-+=~^/"
_REPOSITORY_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")

#: Characters a renderer does not show and a name mapping drops (default ignorable code points),
#: beyond the format, control, unassigned, private and separator categories.
_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
_HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zs", "Zl", "Zp"})


class Rule(StrEnum):
    """Why a URL, a host, a query or a title is refused."""

    NOT_TEXT = "not_text"
    TOO_LONG = "too_long"
    HIDDEN_CHARACTER = "hidden_character"
    BACKSLASH = "backslash"
    SCHEME = "scheme"
    AUTHORITY = "authority"
    USERINFO = "userinfo"
    PORT = "port"
    HOST_ENCODING = "host_encoding"
    HOST_DISGUISED = "host_disguised"
    HOST_SHAPE = "host_shape"
    IP_LITERAL = "ip_literal"
    LOCAL_NAME = "local_name"
    PATH_ENCODING = "path_encoding"
    PATH_AMBIGUOUS = "path_ambiguous"
    ENCODING_DEPTH = "encoding_depth"
    ENDPOINT_HOST = "endpoint_host"
    HOST = "host"
    PREFIX = "prefix"
    NAME = "name"
    WRAPS = "wraps"
    TERM = "term"
    INTERNAL = "internal"


#: The rules that name an entry of a list (or a run's own endpoint), not a spelling.
LIST_RULES = frozenset(
    {Rule.ENDPOINT_HOST, Rule.HOST, Rule.PREFIX, Rule.NAME, Rule.WRAPS, Rule.TERM}
)


class AddressClass(StrEnum):
    """Why an address a name resolved to is never connected to."""

    UNREADABLE = "unreadable"
    UNSPECIFIED = "unspecified"
    LOOPBACK = "loopback"
    PRIVATE = "private"
    SHARED = "shared"
    LINK_LOCAL = "link_local"
    METADATA = "metadata"
    MULTICAST = "multicast"
    RESERVED = "reserved"


class BlockListError(Exception):
    """A block list, or an endpoint a policy is built with, cannot be read."""

    def __init__(self, message: str, **context: str) -> None:
        """Store ``context`` alongside the message."""
        super().__init__(message)
        self.context: dict[str, str] = dict(context)


class UnreadableError(Exception):
    """A URL, a host or a text has no single reading, with the rule that says why."""

    def __init__(self, rule: Rule, detail: str) -> None:
        """Store the rule and a detail that quotes nothing of the input."""
        super().__init__(f"{rule.value}: {detail}")
        self.rule = rule
        self.detail = detail


@dataclass(frozen=True, slots=True)
class NormalisedUrl:
    """A URL in the one form every check compares."""

    scheme: str
    host: str
    port: int | None
    path: str
    query: str
    fragment: str

    @property
    def text(self) -> str:
        """The normal form as one string, without the fragment (it never leaves the client)."""
        port = "" if self.port is None else f":{self.port}"
        query = f"?{self.query}" if self.query else ""
        return f"{self.scheme}://{self.host}{port}{self.path}{query}"


@dataclass(frozen=True, slots=True)
class Verdict:
    """What a judgement found: the rule that refuses, the entry it matched and the list it is in."""

    rule: Rule | None = None
    entry: str = ""
    source: str = ""
    normalised: str = ""

    @property
    def refused(self) -> bool:
        """Whether the judged thing is refused."""
        return self.rule is not None


def _refuse(rule: Rule, detail: str) -> NoReturn:
    raise UnreadableError(rule, detail)


def _is_hidden(char: str) -> bool:
    """Whether a reader would not see this character, or a parser might drop it."""
    code = ord(char)
    if code < 0x21 or code == 0x7F:
        return True
    if code < 0x80:
        return False
    if unicodedata.category(char) in _HIDDEN_CATEGORIES:
        return True
    return any(low <= code <= high for low, high in _IGNORABLE_RANGES)


def _checked_text(raw: object, limit: int) -> str:
    if not isinstance(raw, str):
        _refuse(Rule.NOT_TEXT, "the value is not a string")
    if len(raw) > limit:
        _refuse(Rule.TOO_LONG, f"longer than {limit} characters")
    return raw


# ---------------------------------------------------------------------------
# The host
# ---------------------------------------------------------------------------


def _decode_host(text: str) -> str:
    """A host with its escapes undone once; a host that still holds one after that is refused."""
    if "%" not in text:
        return text
    if _BAD_ESCAPE.search(text):
        _refuse(Rule.HOST_ENCODING, "a percent sign in the host starts no escape")
    try:
        decoded = unquote_to_bytes(text).decode("utf-8")
    except UnicodeDecodeError:
        _refuse(Rule.HOST_ENCODING, "the host's escapes are not UTF-8")
    if "%" in decoded:
        _refuse(Rule.HOST_ENCODING, "the host is escaped twice")
    return decoded


def _is_plain(char: str) -> bool:
    """Whether a character outside ASCII is a letter, mark or digit already in its folded form.

    A character that any case mapping changes is not: the program that makes the request folds
    names with a table of its own, and where its folding gives plain ASCII (a capital sharp s
    becomes ``ss``) the name it asks for is one this module never compared.
    """
    if _is_hidden(char) or unicodedata.category(char)[0] not in "LMN":
        return False
    return char.lower() == char and char.casefold() == char and char.upper().lower() == char


def _to_punycode(host: str) -> str:
    """A host with letters outside ASCII, each such label in its ``xn--`` form.

    Only letters, marks and digits in their composed, folded form are taken. A compatibility
    character (full-width, mathematical, circled), a decomposed letter, a capital outside ASCII,
    an invisible character or a dot look-alike is how a name is disguised as another, and the
    program that makes the request may map it to plain ASCII where this module would not, so such
    a host is refused.
    """
    if unicodedata.normalize("NFKC", host) != host:
        _refuse(Rule.HOST_DISGUISED, "the host holds compatibility or decomposed characters")
    if not all(char.isascii() or _is_plain(char) for char in host):
        _refuse(Rule.HOST_DISGUISED, "the host holds a character that is no plain letter or digit")
    labels = [
        label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")
        for label in host.lower().split(".")
    ]
    return ".".join(labels)


def _check_encoded_label(label: str) -> None:
    """An ``xn--`` label must be the encoding this module would itself produce."""
    try:
        decoded = label[4:].encode("ascii").decode("punycode")
    except (UnicodeError, ValueError, OverflowError):
        _refuse(Rule.HOST_DISGUISED, "an encoded label of the host does not decode")
    if decoded.isascii() or "." in decoded or _to_punycode(decoded) != label:
        _refuse(Rule.HOST_DISGUISED, "an encoded label of the host is not in its plain form")


def normalise_host(raw: str) -> str:
    """The one form of a host name: ASCII, lower case, no trailing dot, no port.

    Raises:
        UnreadableError: the host has no single reading, is an IP literal in any spelling, or
            names this machine or its network.
    """
    decoded = _decode_host(_checked_text(raw, MAX_URL_LENGTH))
    if not decoded.isascii():
        decoded = _to_punycode(decoded)
    lowered = decoded.lower()
    name = lowered.removesuffix(".")
    labels = name.split(".")
    if len(name) > 253 or any(_LABEL.fullmatch(label) is None for label in labels):
        _refuse(Rule.HOST_SHAPE, "the host is not a name of plain labels")
    for label in labels:
        if label.startswith("xn--"):
            _check_encoded_label(label)
    if _NUMBER.fullmatch(labels[-1]):
        _refuse(Rule.IP_LITERAL, "the host is an address, and only names are fetched")
    if len(labels) == 1 or any(_within(name, suffix) for suffix in LOCAL_SUFFIXES):
        _refuse(Rule.LOCAL_NAME, "the host names this machine or its own network")
    return name


def _within(host: str, base: str) -> bool:
    """Whether ``host`` is ``base`` or a name beneath it, on a label boundary."""
    return host == base or host.endswith("." + base)


def _split_authority(authority: str) -> tuple[str, int | None]:
    """The host and the port of ``host[:port]``, each in its one form."""
    if "@" in authority:
        _refuse(Rule.USERINFO, "the address names a user before the host")
    if authority.startswith("["):
        _refuse(Rule.IP_LITERAL, "the host is a bracketed address, and only names are fetched")
    name, colon, digits = authority.partition(":")
    port: int | None = None
    if colon:
        if _PORT.fullmatch(digits) is None or int(digits or "0") > 65535:
            _refuse(Rule.PORT, "the port is not a number a port can be")
        port = int(digits) if digits else None
    return normalise_host(name), port


# ---------------------------------------------------------------------------
# The path and the query
# ---------------------------------------------------------------------------


def _plain_escape(match: re.Match[str]) -> str:
    """An escape of a character that needs none, undone; any other, in upper case."""
    char = chr(int(match[1], 16))
    return char if char in _UNRESERVED else f"%{match[1].upper()}"


def _in_ascii(text: str) -> str:
    """The text with every character outside ASCII escaped as its UTF-8 bytes."""
    if text.isascii():
        return text
    return "".join(
        char if char.isascii() else "".join(f"%{byte:02X}" for byte in char.encode("utf-8"))
        for char in text
    )


def normalise_path(raw: str) -> str:
    """The one form of a URL's path: needless escapes undone, dot segments and doubled slashes gone.

    An escaped slash, backslash, percent sign or control is refused: one server reads it as
    the character and another as text, so the path would have two readings.

    Raises:
        UnreadableError: the path has an escape that is none, or one that reads two ways.
    """
    text = _checked_text(raw, MAX_URL_LENGTH)
    if _BAD_ESCAPE.search(text):
        _refuse(Rule.PATH_ENCODING, "a percent sign in the path starts no escape")
    text = _in_ascii(_ESCAPE.sub(_plain_escape, text))
    if _AMBIGUOUS_ESCAPE.search(text):
        _refuse(Rule.PATH_AMBIGUOUS, "the path escapes a slash, a percent sign or a control")
    segments = text.split("/")
    kept: list[str] = []
    for segment in segments:
        if segment in ("", "."):
            continue
        if segment == "..":
            if kept:
                kept.pop()
            continue
        kept.append(segment)
    path = "/" + "/".join(kept)
    if kept and segments[-1] in ("", ".", ".."):
        path += "/"
    return path


def _normalise_query(raw: str) -> str:
    """A query with needless escapes undone and its parts in one order."""
    parts = [_in_ascii(_ESCAPE.sub(_plain_escape, part)) for part in raw.split("&") if part]
    return "&".join(sorted(parts))


def normalise_url(raw: str) -> NormalisedUrl:
    """The one form of a URL that every check compares.

    Raises:
        UnreadableError: the URL has no single reading; its ``rule`` says which spelling refused it.
    """
    text = _checked_text(raw, MAX_URL_LENGTH)
    if any(_is_hidden(char) for char in text):
        _refuse(Rule.HIDDEN_CHARACTER, "the URL holds a space, a control or an invisible character")
    if "\\" in text:
        _refuse(Rule.BACKSLASH, "the URL holds a backslash")
    match = _SCHEME.match(text)
    if match is None or match[1].lower() not in _SCHEMES:
        _refuse(Rule.SCHEME, "the URL's scheme is not http or https")
    scheme = match[1].lower()
    rest = text[match.end() :]
    if not rest.startswith("//"):
        _refuse(Rule.AUTHORITY, "the scheme is not followed by two slashes and a host")
    rest = rest[2:]
    cut = min((at for at in (rest.find(mark) for mark in "/?#") if at >= 0), default=len(rest))
    host, port = _split_authority(rest[:cut])
    if port == _DEFAULT_PORTS[scheme]:
        port = None
    before, _, fragment = rest[cut:].partition("#")
    path, _, query = before.partition("?")
    return NormalisedUrl(
        scheme=scheme,
        host=host,
        port=port,
        path=normalise_path(path or "/"),
        query=_normalise_query(query),
        fragment=fragment,
    )


# ---------------------------------------------------------------------------
# A search query, a title
# ---------------------------------------------------------------------------


def _words(text: str) -> tuple[str, ...]:
    """The words of a text: folded to one case and one width, invisible characters dropped."""
    folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text).casefold())
    words: list[str] = []
    word: list[str] = []
    for char in folded:
        if char.isalnum():
            word.append(char)
        elif (not char.isspace() and _is_hidden(char)) or unicodedata.category(char) == "Mn":
            continue
        elif word:
            words.append("".join(word))
            word = []
    if word:
        words.append("".join(word))
    return tuple(words)


def normalise_text(raw: str) -> str:
    """The one form of a search query or a title: its words in one case, one space between them.

    Raises:
        UnreadableError: the value is not a string, or is too long to read.
    """
    return " ".join(_words(_checked_text(raw, MAX_TEXT_LENGTH)))


def _holds(words: tuple[str, ...], term: tuple[str, ...]) -> bool:
    """Whether a text's words hold a term: as written, or as words that join into it exactly."""
    if " ".join(term) in " ".join(words):
        return True
    joined_term = "".join(term)
    for start in range(len(words)):
        joined = ""
        for word in words[start:]:
            joined += word
            if joined == joined_term:
                return True
            if len(joined) >= len(joined_term):
                break
    return False


def _has_run(words: tuple[str, ...], wanted: tuple[str, ...]) -> bool:
    """Whether ``wanted`` stands in ``words`` as whole words, one after another."""
    size = len(wanted)
    return any(words[at : at + size] == wanted for at in range(len(words) - size + 1))


def _shown(text: str) -> str:
    """A query as a search reads it: one width, one case, nothing invisible between letters."""
    seen = "".join(char for char in text if char.isspace() or not _is_hidden(char))
    return unicodedata.normalize("NFKC", seen).casefold()


def _as_url(piece: str) -> str:
    """A piece of a query that may name an address, as a URL, with no ``operator:`` before it."""
    bare = piece.strip(_QUERY_EDGE)
    while not _EMBEDDED_URL.match(bare):
        operator = _QUERY_OPERATOR.match(bare)
        if operator is None:
            return f"https://{bare}"
        bare = bare[operator.end() :].strip(_QUERY_EDGE)
    return bare


def _readings(text: str) -> tuple[str, ...]:
    """A text and each unescaping of it, until it settles; refused if it never does."""
    seen = [text]
    for _ in range(MAX_DECODE_ROUNDS):
        once = unquote(seen[-1], errors="replace")
        if once == seen[-1]:
            return tuple(seen)
        seen.append(once)
    _refuse(Rule.ENCODING_DEPTH, "the text is escaped more times than is read")


# ---------------------------------------------------------------------------
# An address a name resolved to
# ---------------------------------------------------------------------------

_METADATA = frozenset(
    ipaddress.ip_address(text)
    for text in (
        "169.254.169.254",
        "169.254.170.2",
        "100.100.100.200",
        "192.0.0.192",
        "168.63.129.16",
        "fd00:ec2::254",
        "fe80::a9fe:a9fe",
    )
)
_V4_CLASSES: tuple[tuple[ipaddress.IPv4Network, AddressClass], ...] = tuple(
    (ipaddress.IPv4Network(text), kind)
    for text, kind in (
        ("0.0.0.0/8", AddressClass.UNSPECIFIED),
        ("127.0.0.0/8", AddressClass.LOOPBACK),
        ("10.0.0.0/8", AddressClass.PRIVATE),
        ("172.16.0.0/12", AddressClass.PRIVATE),
        ("192.168.0.0/16", AddressClass.PRIVATE),
        ("100.64.0.0/10", AddressClass.SHARED),
        ("169.254.0.0/16", AddressClass.LINK_LOCAL),
        ("224.0.0.0/4", AddressClass.MULTICAST),
        ("192.0.0.0/24", AddressClass.RESERVED),
        ("192.0.2.0/24", AddressClass.RESERVED),
        ("192.88.99.0/24", AddressClass.RESERVED),
        ("198.18.0.0/15", AddressClass.RESERVED),
        ("198.51.100.0/24", AddressClass.RESERVED),
        ("203.0.113.0/24", AddressClass.RESERVED),
        ("240.0.0.0/4", AddressClass.RESERVED),
    )
)
_V6_CLASSES: tuple[tuple[ipaddress.IPv6Network, AddressClass], ...] = tuple(
    (ipaddress.IPv6Network(text), kind)
    for text, kind in (
        ("::/128", AddressClass.UNSPECIFIED),
        ("::1/128", AddressClass.LOOPBACK),
        ("fe80::/10", AddressClass.LINK_LOCAL),
        ("fc00::/7", AddressClass.PRIVATE),
        ("ff00::/8", AddressClass.MULTICAST),
        ("2001::/23", AddressClass.RESERVED),
        ("2001:db8::/32", AddressClass.RESERVED),
        ("3fff::/20", AddressClass.RESERVED),
    )
)
_V6_GLOBAL = ipaddress.IPv6Network("2000::/3")
_V6_MAPPED = ipaddress.IPv6Network("::ffff:0:0/96")
_V6_TRANSLATED = ipaddress.IPv6Network("64:ff9b::/96")
_V6_TUNNELLED = ipaddress.IPv6Network("2002::/16")


def _embedded_v4(address: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    """The IPv4 address an IPv6 address stands for, where its form carries one."""
    number = int(address)
    if address in _V6_MAPPED or address in _V6_TRANSLATED:
        return ipaddress.IPv4Address(number & 0xFFFFFFFF)
    if address in _V6_TUNNELLED:
        return ipaddress.IPv4Address((number >> 80) & 0xFFFFFFFF)
    return None


def _classify_v4(address: ipaddress.IPv4Address) -> AddressClass | None:
    for network, kind in _V4_CLASSES:
        if address in network:
            return kind
    return None


def _classify_v6(address: ipaddress.IPv6Address) -> AddressClass | None:
    for network, kind in _V6_CLASSES:
        if address in network:
            return kind
    if address not in _V6_GLOBAL:
        return AddressClass.RESERVED
    return None


def classify_address(address: object) -> AddressClass | None:
    """Why an address is never connected to, or ``None`` for a public unicast address.

    The predicate for whoever resolves a name: call it on **every** address the name resolved to,
    and on the address actually connected to, and refuse on any answer but ``None``. Takes the
    address as text (a scope after ``%`` is dropped) or as an ``ipaddress`` object. An IPv6 form
    that stands for an IPv4 address (mapped, translated, tunnelled) is judged as that address.
    Anything that is not one address in its usual spelling is ``UNREADABLE``, which is a refusal.
    """
    parsed: ipaddress.IPv4Address | ipaddress.IPv6Address
    if isinstance(address, ipaddress.IPv4Address | ipaddress.IPv6Address):
        parsed = address
    elif isinstance(address, str):
        try:
            parsed = ipaddress.ip_address(address.partition("%")[0])
        except ValueError:
            return AddressClass.UNREADABLE
    else:
        return AddressClass.UNREADABLE
    if parsed in _METADATA:
        return AddressClass.METADATA
    if isinstance(parsed, ipaddress.IPv4Address):
        return _classify_v4(parsed)
    embedded = _embedded_v4(parsed)
    if embedded is not None:
        return AddressClass.METADATA if embedded in _METADATA else _classify_v4(embedded)
    return _classify_v6(parsed)


def address_is_refused(address: object) -> bool:
    """Whether an address a name resolved to must not be connected to."""
    return classify_address(address) is not None


# ---------------------------------------------------------------------------
# The lists
# ---------------------------------------------------------------------------

EntryKind = Literal["host", "prefix", "name", "wraps", "term"]
_PLURALS = {"host": "hosts", "path": "paths", "term": "terms"}
_NEEDS: dict[str, frozenset[str]] = {
    "host": frozenset({"hosts"}),
    "prefix": frozenset({"hosts", "paths"}),
    "name": frozenset({"hosts", "repository_name"}),
    "wraps": frozenset({"hosts"}),
    "term": frozenset({"terms"}),
}


class BlockEntry(BaseModel):
    """One entry of a block list, each value already in the form it is compared in.

    ``host``: the hosts and every name beneath them, for any path. ``prefix``: those hosts, for a
    path that starts with one of ``paths``. ``name``: those hosts, for a path one of whose
    segments is the repository name. ``wraps``: hosts whose URLs carry another URL or a repository
    path, judged by what they carry. ``term``: words a search query, a title or a URL may not hold.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: EntryKind
    hosts: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    repository_name: str = ""
    terms: tuple[str, ...] = ()
    reason: str = Field(default="", max_length=400)

    @model_validator(mode="before")
    @classmethod
    def _one_or_many(cls, data: Any) -> Any:  # noqa: ANN401 - whatever the file's row holds
        if not isinstance(data, dict):
            return data
        row = dict(data)
        for one, many in _PLURALS.items():
            if one in row:
                if many in row:
                    msg = f"an entry gives both {one!r} and {many!r}"
                    raise ValueError(msg)
                row[many] = [row.pop(one)]
        return row

    @field_validator("hosts")
    @classmethod
    def _hosts_in_one_form(cls, hosts: tuple[str, ...]) -> tuple[str, ...]:
        try:
            return tuple(normalise_host(host) for host in hosts)
        except UnreadableError as error:
            msg = f"an entry's host is refused as written ({error.rule.value})"
            raise ValueError(msg) from error

    @field_validator("paths")
    @classmethod
    def _paths_in_one_form(cls, paths: tuple[str, ...]) -> tuple[str, ...]:
        normal: list[str] = []
        for path in paths:
            if not path.startswith("/"):
                msg = "an entry's path starts with a slash"
                raise ValueError(msg)
            try:
                text = normalise_path(path).casefold()
            except UnreadableError as error:
                msg = f"an entry's path is refused as written ({error.rule.value})"
                raise ValueError(msg) from error
            if text == "/":
                msg = "an entry's path names something beneath the host"
                raise ValueError(msg)
            normal.append(text)
        return tuple(normal)

    @field_validator("repository_name")
    @classmethod
    def _name_in_one_form(cls, name: str) -> str:
        if name and _REPOSITORY_NAME.fullmatch(name) is None:
            msg = "a repository name is letters, digits, dots, hyphens and underscores"
            raise ValueError(msg)
        return name.casefold().removesuffix(".git")

    @field_validator("terms")
    @classmethod
    def _terms_in_one_form(cls, terms: tuple[str, ...]) -> tuple[str, ...]:
        normal: list[str] = []
        for term in terms:
            try:
                text = normalise_text(term)
            except UnreadableError as error:
                msg = f"an entry's term is refused as written ({error.rule.value})"
                raise ValueError(msg) from error
            if len(text.replace(" ", "")) < MIN_TERM_LENGTH:
                msg = f"a term holds at least {MIN_TERM_LENGTH} letters or digits"
                raise ValueError(msg)
            normal.append(text)
        return tuple(normal)

    @model_validator(mode="after")
    def _holds_what_its_kind_needs(self) -> Self:
        given = {
            name for name in ("hosts", "paths", "repository_name", "terms") if getattr(self, name)
        }
        if given != _NEEDS[self.kind]:
            needed = ", ".join(sorted(_NEEDS[self.kind]))
            msg = f"a {self.kind!r} entry holds exactly: {needed}"
            raise ValueError(msg)
        return self


class BlockList(BaseModel):
    """A block list as read from its file: its name, its version, its digest and its entries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    version: int = Field(ge=1, strict=True)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    entries: tuple[BlockEntry, ...] = Field(min_length=1)


def read_block_list(data: bytes, table: str) -> BlockList:
    """A block list from the bytes of its file, whose digest is the SHA-256 of those bytes.

    The file holds ``version`` and one array of tables named ``table``, and nothing else. An
    unknown kind, an unknown key, a host this module refuses as written, an empty list: each
    refuses the whole file, because a list read in part is a list with a hole.

    Raises:
        BlockListError: the file is not a block list in this form.
    """
    try:
        document = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise BlockListError("the block list is not a TOML file", table=table) from error
    if set(document) != {"version", table}:
        raise BlockListError(
            "the block list holds exactly a version and its one table",
            table=table,
            found=", ".join(sorted(document)),
        )
    try:
        return BlockList(
            name=table,
            version=document["version"],
            digest=hashlib.sha256(data).hexdigest(),
            entries=document[table],
        )
    except ValidationError as error:
        first = error.errors(include_url=False, include_input=False, include_context=False)[0]
        raise BlockListError(
            "an entry of the block list is refused",
            table=table,
            where=".".join(str(part) for part in first["loc"]),
            why=str(first["msg"]),
        ) from error


def load_block_list(path: Path, table: str) -> BlockList:
    """The block list in a file (see :func:`read_block_list`).

    Raises:
        BlockListError: the file cannot be read, or is not a block list.
    """
    try:
        data = path.read_bytes()
    except OSError as error:
        raise BlockListError("the block list's file cannot be read", table=table) from error
    return read_block_list(data, table)


def load_operator_list() -> BlockList:
    """The operator's list that ships beside this module."""
    return load_block_list(OPERATOR_LIST_FILE, OPERATOR_TABLE)


# ---------------------------------------------------------------------------
# The judgement
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Row:
    """One comparable value of an entry, with the list it came from."""

    host: str
    value: str
    source: str

    @property
    def text(self) -> str:
        return f"{self.host}{self.value}" if self.value.startswith("/") else self.host


def _repository(segment: str) -> str:
    """A path segment as the repository it may name: no version after ``@``, no ``.git``."""
    return segment.partition("@")[0].removesuffix(".git")


def _starts_at(segments: list[str], at: int, wanted: list[str]) -> bool:
    """Whether the segments from ``at`` begin with ``wanted``, the last of it as a prefix."""
    if at + len(wanted) > len(segments):
        return False
    if segments[at : at + len(wanted) - 1] != wanted[:-1]:
        return False
    return segments[at + len(wanted) - 1].startswith(wanted[-1])


def _endpoint_host(endpoint: str) -> str | None:
    """The host of an endpoint a run talks to; ``None`` where every URL to it is refused anyway."""
    candidate = endpoint if "://" in endpoint else f"https://{endpoint}"
    try:
        return normalise_url(candidate).host
    except UnreadableError as error:
        if error.rule in (Rule.IP_LITERAL, Rule.LOCAL_NAME):
            return None
        raise BlockListError(
            "an endpoint the policy must refuse cannot be read", rule=error.rule.value
        ) from error


class BlockPolicy:
    """The block lists of a run and the run's own endpoints, judged on the one normal form.

    One object serves the three places a list is held: :meth:`judge_url` for a URL about to be
    fetched, a request inside a tunnel or a result a search showed; :meth:`judge_authority` for a
    tunnel's ``host:port``, where no path is known yet; :meth:`judge_query` for a search before it
    leaves and :meth:`judge_text` for a result's title; :meth:`blocked_domains` for the hosts a
    search provider is told to leave out.
    """

    def __init__(self, lists: Sequence[BlockList], endpoints: Iterable[str] = ()) -> None:
        """Build the policy.

        Args:
            lists: every list that holds for the run.
            endpoints: URLs or hosts the run itself talks to (its model endpoint), refused to the
                session with every name beneath them. An address or a local name is left out,
                since every URL to one is refused already.

        Raises:
            BlockListError: an endpoint cannot be read.
        """
        self._digests = tuple((held.name, held.digest) for held in lists)
        self._endpoints = tuple(
            sorted({host for host in map(_endpoint_host, endpoints) if host is not None})
        )
        hosts: list[_Row] = []
        prefixes: list[_Row] = []
        names: list[_Row] = []
        wrappers: list[_Row] = []
        terms: list[tuple[tuple[str, ...], str]] = []
        for held in lists:
            for entry in held.entries:
                for host in entry.hosts:
                    if entry.kind == "host":
                        hosts.append(_Row(host, "", held.name))
                    elif entry.kind == "wraps":
                        wrappers.append(_Row(host, "", held.name))
                    elif entry.kind == "name":
                        names.append(_Row(host, entry.repository_name, held.name))
                    prefixes.extend(_Row(host, path, held.name) for path in entry.paths)
                terms.extend((tuple(term.split(" ")), held.name) for term in entry.terms)
        written = [
            (_words(host), Verdict(Rule.ENDPOINT_HOST, host, "run")) for host in self._endpoints
        ]
        written += [
            (_words(row.host), Verdict(Rule.HOST, row.text, row.source))
            for row in hosts
            if len(row.host.replace(".", "")) >= MIN_WRITTEN_HOST
        ]
        written += [
            (_words(row.host + row.value), Verdict(Rule.PREFIX, row.text, row.source))
            for row in prefixes
        ]
        self._written = tuple(written)
        #: The last segment of each listed path, as a search writes it: an owner, a paper's number.
        #: A query that holds one of these and a listed repository name names that repository.
        owners = {" ".join(_words(row.value.rpartition("/")[2])) for row in prefixes}
        self._owners = tuple(sorted(owner for owner in owners if len(owner) >= MIN_TERM_LENGTH))
        self._hosts = tuple(hosts)
        self._prefixes = tuple(prefixes)
        self._names = tuple(names)
        self._wrappers = tuple(wrappers)
        self._terms = tuple(terms)

    @property
    def digests(self) -> tuple[tuple[str, str], ...]:
        """Each list's name and the SHA-256 of its file, in the order given."""
        return self._digests

    def blocked_domains(self) -> tuple[str, ...]:
        """Every host refused whole, sorted: what a search provider is told to leave out."""
        return tuple(sorted({row.host for row in self._hosts} | set(self._endpoints)))

    # -- the four judgements, each total ----------------------------------

    def judge_url(self, raw: str) -> Verdict:
        """Whether a URL may be fetched, or may stand among a search's results."""
        return self._total(lambda: self._judge_url(raw, 0))

    def judge_authority(self, raw: str) -> Verdict:
        """Whether a tunnel to ``host[:port]`` may be opened; paths are judged per request."""
        return self._total(lambda: self._judge_authority(raw))

    def judge_query(self, raw: str) -> Verdict:
        """Whether a search query may leave: it holds no term, and names nothing a list refuses."""
        return self._total(lambda: self._judge_query(raw))

    def judge_text(self, raw: str) -> Verdict:
        """Whether a result's title (or any shown text) holds a term."""
        return self._total(lambda: self._judge_words(_words(_checked_text(raw, MAX_TEXT_LENGTH))))

    @staticmethod
    def _total(judge: Callable[[], Verdict]) -> Verdict:
        try:
            verdict = judge()
        except UnreadableError as error:
            return Verdict(rule=error.rule, entry=error.detail)
        except Exception:  # noqa: BLE001 - whatever fails inside a judgement is a refusal
            return Verdict(rule=Rule.INTERNAL, entry="the judgement itself failed")
        return verdict

    # -- the parts ---------------------------------------------------------

    def _judge_authority(self, raw: str) -> Verdict:
        text = _checked_text(raw, MAX_URL_LENGTH)
        host, port = _split_authority(text)
        normal = host if port is None else f"{host}:{port}"
        return self._judge_host(host) or Verdict(normalised=normal)

    def _judge_host(self, host: str) -> Verdict | None:
        for endpoint in self._endpoints:
            if _within(host, endpoint):
                return Verdict(Rule.ENDPOINT_HOST, endpoint, "run", host)
        for row in self._hosts:
            if _within(host, row.host):
                return Verdict(Rule.HOST, row.text, row.source, host)
        return None

    def _judge_url(self, raw: str, depth: int) -> Verdict:
        url = normalise_url(raw)
        path = url.path.casefold()
        beyond = tuple(text.casefold() for text in _readings(f"{url.query}#{url.fragment}"))
        found = (
            self._judge_host(url.host)
            or self._judge_prefix(url.host, path, beyond)
            or self._judge_name(url.host, path, beyond)
            or self._judge_carried(url, depth)
            or self._judge_words_of(f"{url.text}#{url.fragment}")
        )
        if found is None:
            return Verdict(normalised=url.text)
        return Verdict(found.rule, found.entry, found.source, url.text)

    def _judge_prefix(self, host: str, path: str, beyond: tuple[str, ...]) -> Verdict | None:
        for row in self._prefixes:
            if not _within(host, row.host):
                continue
            if path.startswith(row.value):
                return Verdict(Rule.PREFIX, row.text, row.source)
            last = row.value.rpartition("/")[2]
            if len(last) >= MIN_TERM_LENGTH and any(last in text for text in beyond):
                return Verdict(Rule.PREFIX, row.text, row.source)
        return None

    def _judge_name(self, host: str, path: str, beyond: tuple[str, ...]) -> Verdict | None:
        segments = {_repository(segment) for segment in path.split("/")}
        for row in self._names:
            if not _within(host, row.host):
                continue
            if row.value in segments or any(row.value in text for text in beyond):
                return Verdict(Rule.NAME, f"{row.host} {row.value}", row.source)
        return None

    def _judge_carried(self, url: NormalisedUrl, depth: int) -> Verdict | None:
        wrapper = next((row for row in self._wrappers if _within(url.host, row.host)), None)
        if wrapper is None:
            return None
        if depth >= MAX_WRAP_DEPTH:
            return Verdict(Rule.WRAPS, f"{wrapper.host}: wrapped too deep", wrapper.source)
        for reading in _readings(f"{url.path}?{url.query}#{url.fragment}"):
            inner = self._judge_reading(reading.casefold(), depth)
            if inner is not None:
                entry = f"{wrapper.host}: {inner.rule}: {inner.entry}"
                return Verdict(Rule.WRAPS, entry, inner.source or wrapper.source)
        return None

    def _judge_reading(self, text: str, depth: int) -> Verdict | None:
        """What one reading of a wrapper's URL carries: a URL, a host, a repository path."""
        starts = [match.end() for match in _EMBEDDED_URL.finditer(text)]
        segments = [segment for segment in _SEGMENT_BREAK.split(text) if segment]
        named = [at for at, segment in enumerate(segments) if _HOST_LIKE.fullmatch(segment)]
        if len(starts) > MAX_CARRIED or len(named) > MAX_CARRIED:
            return Verdict(Rule.TOO_LONG, "more carried addresses than are read")
        for start in starts:
            carried = _CARRIED_END.split(text[start:], maxsplit=1)[0]
            inner = self._judge_inner(f"https://{carried}", depth + 1)
            if inner.refused:
                return inner
        for at in named:
            rest = "/".join(segments[at:])
            inner = self._judge_inner(f"https://{rest}", depth + 1)
            if inner.rule in LIST_RULES:
                return inner
        for row in self._prefixes:
            wanted = row.value.strip("/").split("/")
            if any(_starts_at(segments, at, wanted) for at in range(len(segments))):
                return Verdict(Rule.PREFIX, row.text, row.source)
        names = {_repository(segment) for segment in segments}
        for row in self._names:
            if row.value in names:
                return Verdict(Rule.NAME, f"{row.host} {row.value}", row.source)
        return None

    def _judge_inner(self, raw: str, depth: int) -> Verdict:
        return self._total(lambda: self._judge_url(raw, depth))

    def _judge_query(self, raw: str) -> Verdict:
        text = _checked_text(raw, MAX_TEXT_LENGTH)
        words = _words(text)
        normal = " ".join(words)
        named = [piece for piece in _QUERY_BREAK.split(_shown(text)) if "." in piece]
        if len(named) > MAX_QUERY_WORDS:
            return Verdict(Rule.TOO_LONG, "more addresses in the query than are read", "", normal)
        for piece in named:
            found = self._judge_inner(_as_url(piece), 0)
            if found.rule in LIST_RULES:
                return Verdict(found.rule, found.entry, found.source, normal)
        found = self._judge_written(words) or self._judge_words(words)
        return Verdict(found.rule, found.entry, found.source, normal)

    def _judge_written(self, words: tuple[str, ...]) -> Verdict | None:
        """An entry written out in a query as words: a search reads ``a.b/c`` as ``a b c``."""
        for wanted, verdict in self._written:
            if _has_run(words, wanted):
                return verdict
        text = " ".join(words)
        for row in self._names:
            if row.value not in text:
                continue
            if _has_run(words, _words(row.host)) or any(owner in text for owner in self._owners):
                return Verdict(Rule.NAME, f"{row.host} {row.value}", row.source)
        return None

    def _judge_words_of(self, text: str) -> Verdict | None:
        """A term held by a URL, in any unescaping of it."""
        for reading in _readings(text):
            found = self._judge_words(_words(reading))
            if found.refused:
                return found
        return None

    def _judge_words(self, words: tuple[str, ...]) -> Verdict:
        for term, source in self._terms:
            if _holds(words, term):
                return Verdict(Rule.TERM, " ".join(term), source, " ".join(words))
        return Verdict(normalised=" ".join(words))
