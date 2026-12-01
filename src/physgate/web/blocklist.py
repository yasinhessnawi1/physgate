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
from collections.abc import Callable, Iterable, Iterator, Sequence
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
#: How many words of a search query are read as a URL of their own.
MAX_QUERY_WORDS = 64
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


def normalise_host(raw: str) -> str:
    """Not built yet: the host as given."""
    return raw


def normalise_path(raw: str) -> str:
    """Not built yet: the path as given."""
    return raw


def normalise_text(raw: str) -> str:
    """Not built yet: the text as given."""
    return raw


def normalise_url(raw: str) -> NormalisedUrl:
    """Not built yet: the URL as given, unread."""
    return NormalisedUrl(scheme="", host="", port=None, path=raw, query="", fragment="")


def classify_address(address: object) -> AddressClass | None:
    """Not built yet: every address is taken for public."""
    return None


def address_is_refused(address: object) -> bool:
    """Not built yet: no address is refused."""
    return False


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



class BlockPolicy:
    """Not built yet: holds the lists and refuses nothing."""

    def __init__(self, lists: Sequence[BlockList], endpoints: Iterable[str] = ()) -> None:
        """Keep the lists' digests."""
        self._digests = tuple((held.name, held.digest) for held in lists)
        self._endpoints = tuple(endpoints)

    @property
    def digests(self) -> tuple[tuple[str, str], ...]:
        """Each list's name and digest."""
        return self._digests

    def blocked_domains(self) -> tuple[str, ...]:
        """No host yet."""
        return ()

    def judge_url(self, raw: str) -> Verdict:
        """Not built yet: let through."""
        return Verdict(normalised=str(raw))

    def judge_authority(self, raw: str) -> Verdict:
        """Not built yet: let through."""
        return Verdict(normalised=str(raw))

    def judge_query(self, raw: str) -> Verdict:
        """Not built yet: let through."""
        return Verdict(normalised=str(raw))

    def judge_text(self, raw: str) -> Verdict:
        """Not built yet: let through."""
        return Verdict(normalised=str(raw))
