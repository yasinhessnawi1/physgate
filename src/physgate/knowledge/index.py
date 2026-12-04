"""The knowledge index: which named parts and standards the curated content covers, and where.

ARCH-021 has research triggered when a plan names a component or a standard the knowledge
layer does not cover. Whether a name is covered is decided by code, never by a model: a
person's curated file lists every covered name, the file and section of the knowledge
content that covers it, and the sha256 of each file it points into; this module loads that
file strictly and answers, for one name as a plan wrote it, which entry covers it, if any.

The index file (TOML) holds:

- ``version``: the form's version. Only :data:`INDEX_VERSION` is read.
- ``[files]``: each knowledge file an entry points into, by its path relative to the
  knowledge root, mapped to the sha256 of its bytes. A file whose bytes no longer have that
  digest makes the whole index refused: an entry written against other text may describe
  what the text no longer says, so it is never trusted as covering anything.
- ``[[entry]]``: one per covered name, with ``kind`` (``component`` or ``standard``),
  ``name``, ``aliases`` (other spellings, each explicit), ``covers`` (what of it the content
  covers, in a sentence) and ``at``, each place a file and a section heading in it.

Refused at load, each with its reason: an unknown key or version; a path that is not one of
the files a role session always loads (a standards or skill file of a role, or the cross
standards), or that is a link or missing; a file listed with no entry pointing into it, or an
entry pointing into a file not listed; a digest that does not match; a section heading that is
not in its file exactly once; a section that mentions none of the entry's spellings; two
spellings, in one entry or in two, that read as one name; a spelling that reads as nothing or
as a list of names. A reviewer's rubric and a staged candidate are never indexed.

How a name is read (:func:`normalise`), each rule a row of the test table:

1. Unicode NFKC, then case folded.
2. A space, hyphen, dash or underscore is a separator, and a run of them counts once.
3. Between a letter and a digit a separator means nothing: ``MPU-6000`` is ``MPU6000``, and a
   unit written after its number is one name either way (``2300 mAh`` is ``2300mAh``).
4. Between two digits a separator is kept, as one hyphen: ``ISO 75-2`` is never ``ISO 752``.
5. Between two letters a separator is kept, as one space: ``MISRA C`` is ``MISRA-C``, never
   ``MISRAC``.
6. Any other character (``/ : . ( ) +`` and the rest) is kept as written, and a separator
   beside one means nothing: ``ISO / IEC`` is ``ISO/IEC``.

How a name is matched (:meth:`KnowledgeIndex.match`): equal after reading, to an entry's name
or one of its aliases. For a standard only, the series rule as well: a designation is read as
a body and number, then its parts (each ``-`` and digits at the end) and then a year (``:``
and four digits at the very end). A standard's spelling written without parts covers every
part of that standard, and one written without a year covers every year; a spelling with
parts or a year covers only those. A component's spelling covers exactly itself: an ordering
code, a package or grade suffix (``-Q1``, ``DSGR``) or a maker's name is an alias the index
lists, never a rule, since the suffixed part may differ from the plain one. Nothing is
matched by likeness. A name that matches nothing is not covered; a name the reading cannot
take as exactly one designation is ambiguous, and an ambiguous name is never covered.

Nothing here is written by a session: the index lives under the knowledge root, which only a
person's promotion writes (ARCH-100). This module only reads it.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.knowledge import loader
from physgate.knowledge.exceptions import KnowledgeError, RoleNameError

#: The one version of the index's form this module reads.
INDEX_VERSION = 1

#: The longest spelling of a name, in characters.
SPELLING_MAX_CHARS = 80
#: The longest statement of what an entry covers, in characters.
COVERS_MAX_CHARS = 400
#: The longest section heading, in characters.
SECTION_MAX_CHARS = 200

#: What an entry names: a part, or a published standard (or handbook) by its designation.
Kind = Literal["component", "standard"]

#: Characters that separate the words of a name, and nothing else.
SEPARATORS = frozenset(" \t\n\r\f\v-_\u00a0\u2010\u2011\u2012\u2013\u2014\u2015\u2212")
#: Characters and words that join two names into one string: a string holding one is a list.
LIST_MARKS = frozenset({",", ";", "&", "|"})
LIST_WORDS = frozenset({"and", "or"})

_YEAR = re.compile(r"^(?P<rest>.*[^:]):(?P<year>(?:19|20)[0-9]{2})$")
_PARTS = re.compile(r"^(?P<base>.*?[0-9])(?P<parts>(?:-[0-9]+)+)$")
_HEADING = re.compile(r"^(?P<marks>#{1,6})[ \t]+(?P<text>.*?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ \t]{0,3}(?:```|~~~)")

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Spelling = Annotated[str, StringConstraints(min_length=1, max_length=SPELLING_MAX_CHARS)]
RelativeFile = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*/[a-z]+\.md$")]


class KnowledgeIndexError(KnowledgeError):
    """The knowledge index cannot be loaded: unreadable, malformed, unsafe or stale."""


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Place(_Strict):
    """Where an entry's name is covered: a knowledge file and a section heading in it."""

    file: RelativeFile
    #: The heading's text exactly as written after its ``#`` marks.
    section: Annotated[str, StringConstraints(min_length=1, max_length=SECTION_MAX_CHARS)]


class Entry(_Strict):
    """One covered name: its kind, its spellings, what is covered and where."""

    kind: Kind
    name: Spelling
    aliases: tuple[Spelling, ...] = ()
    covers: Annotated[str, StringConstraints(min_length=1, max_length=COVERS_MAX_CHARS)]
    at: Annotated[tuple[Place, ...], Field(min_length=1)]

    @property
    def spellings(self) -> tuple[str, ...]:
        """The name, then each alias, as written."""
        return (self.name, *self.aliases)


class IndexDocument(_Strict):
    """The index file's form, as written."""

    version: int
    files: dict[RelativeFile, Sha256]
    entry: Annotated[tuple[Entry, ...], Field(min_length=1)]


@dataclass(frozen=True)
class Designation:
    """A read name split for the series rule: what precedes the parts, the parts, the year."""

    base: str
    parts: tuple[str, ...]
    year: str | None


def normalise(text: str) -> str:
    """``text`` read by the rules in this module's docstring; empty when nothing is left."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    out: list[str] = []
    pending = False
    for char in folded:
        if char in SEPARATORS:
            pending = bool(out)
            continue
        if pending:
            out.append(_joint(out[-1], char))
            pending = False
        out.append(char)
    return "".join(out)


def _joint(before: str, after: str) -> str:
    """What a separator between ``before`` and ``after`` is kept as: nothing, ``-`` or a space."""
    if before.isdecimal() and after.isdecimal():
        return "-"
    if before.isalpha() and after.isalpha():
        return " "
    return ""


def designation(key: str) -> Designation:
    """A read name split into its base, its parts and its year, for the series rule."""
    year: str | None = None
    rest = key
    found = _YEAR.fullmatch(key)
    if found is not None:
        rest, year = found["rest"], found["year"]
    parts: tuple[str, ...] = ()
    split = _PARTS.fullmatch(rest)
    if split is not None:
        rest = split["base"]
        parts = tuple(split["parts"].lstrip("-").split("-"))
    return Designation(base=rest, parts=parts, year=year)


def list_like(text: str) -> bool:
    """Whether ``text`` holds a mark or a word that joins two names into one string.

    Read from the text as written (in its Unicode form, case folded), not from its read form,
    where a word after a number has lost the space before it.
    """
    folded = unicodedata.normalize("NFKC", text).casefold()
    if LIST_MARKS.intersection(folded):
        return True
    return bool(LIST_WORDS.intersection(re.split(r"[\W_]+", folded)))


Verdict = Literal["covered", "not_covered", "ambiguous"]
#: How a verdict was reached, one fixed word per way.
Rule = Literal["spelling", "series", "none", "empty", "list", "tie"]


@dataclass(frozen=True)
class Match:
    """What the index says of one name as written."""

    name: str
    key: str
    verdict: Verdict
    rule: Rule
    #: The covering entry's own name, when exactly one entry covers the name.
    entry: str | None = None
    kind: Kind | None = None
    places: tuple[Place, ...] = ()

    def places_read_by(self, readable: Collection[str]) -> tuple[Place, ...]:
        """The covering places that lie in one of ``readable``'s files (relative paths)."""
        return tuple(place for place in self.places if place.file in readable)


@dataclass(frozen=True)
class _Pattern:
    entry: Entry
    key: str
    designation: Designation


@dataclass(frozen=True)
class KnowledgeIndex:
    """A loaded, checked index, with the digest of the bytes it was loaded from."""

    digest: str
    version: int
    entries: tuple[Entry, ...]
    _patterns: tuple[_Pattern, ...]

    def match(self, name: str) -> Match:
        """What the index says of ``name``: covered by one entry, not covered, or ambiguous."""
        key = normalise(name)
        if not key:
            return Match(name=name, key=key, verdict="ambiguous", rule="empty")
        if list_like(name):
            return Match(name=name, key=key, verdict="ambiguous", rule="list")
        for pattern in self._patterns:
            if pattern.key == key:
                return _covered(name, key, "spelling", pattern.entry)
        read = designation(key)
        best: list[tuple[int, Entry]] = []
        for pattern in self._patterns:
            rank = _series_rank(pattern, read)
            if rank is not None:
                best.append((rank, pattern.entry))
        if not best:
            return Match(name=name, key=key, verdict="not_covered", rule="none")
        top = max(rank for rank, _ in best)
        winners = {id(entry): entry for rank, entry in best if rank == top}
        if len(winners) > 1:
            return Match(name=name, key=key, verdict="ambiguous", rule="tie")
        (entry,) = winners.values()
        return _covered(name, key, "series", entry)


def _covered(name: str, key: str, rule: Rule, entry: Entry) -> Match:
    return Match(
        name=name,
        key=key,
        verdict="covered",
        rule=rule,
        entry=entry.name,
        kind=entry.kind,
        places=entry.at,
    )


def _series_rank(pattern: _Pattern, read: Designation) -> int | None:
    """How specifically a standard's spelling covers ``read`` by the series rule, or None."""
    if pattern.entry.kind != "standard":
        return None
    own = pattern.designation
    if own.base != read.base:
        return None
    if own.parts and own.parts != read.parts:
        return None
    if own.year is not None and own.year != read.year:
        return None
    return (1 if own.parts else 0) + (1 if own.year is not None else 0)


def digest_of(data: bytes) -> str:
    """The sha256 of ``data``, in lower-case hex."""
    return hashlib.sha256(data).hexdigest()


def load_index(path: Path, knowledge_root: Path) -> KnowledgeIndex:
    """Read the index at ``path`` and check it against the files under ``knowledge_root``.

    Raises:
        KnowledgeIndexError: the file is missing, a link, not TOML, not the form, of another
            version, or names a file, digest, section or spelling the rules refuse.
    """
    if path.is_symlink() or not path.is_file():
        msg = "there is no knowledge index to check a plan's names against"
        raise KnowledgeIndexError(msg, path=str(path))
    data = path.read_bytes()
    try:
        raw = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        msg = "the knowledge index is not a UTF-8 TOML file"
        raise KnowledgeIndexError(msg, path=str(path), error=str(exc)) from exc
    version = raw.get("version")
    if type(version) is not int or version != INDEX_VERSION:
        msg = "the knowledge index is of a version this code does not read"
        raise KnowledgeIndexError(msg, version=repr(version), read=str(INDEX_VERSION))
    try:
        # Through JSON, as the other strict forms are read: an array becomes a tuple, and a
        # TOML date or time, which no field of the form is, is refused on the way.
        document = IndexDocument.model_validate_json(json.dumps(raw))
    except (TypeError, ValidationError) as exc:
        msg = "the knowledge index is not in the index's form"
        raise KnowledgeIndexError(msg, path=str(path), error=str(exc)) from exc
    _check_pointers(document)
    texts = _checked_files(document.files, knowledge_root)
    for entry in document.entry:
        for place in entry.at:
            _check_place(entry, place, texts[place.file])
    patterns = _patterns(document.entry)
    return KnowledgeIndex(
        digest=digest_of(data),
        version=document.version,
        entries=document.entry,
        _patterns=patterns,
    )


def _checked_files(files: Mapping[str, str], knowledge_root: Path) -> dict[str, str]:
    """Each listed file's text, after checking it is a session's file and has its digest."""
    texts: dict[str, str] = {}
    for relative, expected in sorted(files.items()):
        _check_indexable(relative)
        source = knowledge_root / relative
        if any(p.is_symlink() for p in (source, source.parent)) or not source.is_file():
            msg = "a file the knowledge index points into is missing, a link or not a file"
            raise KnowledgeIndexError(msg, file=relative)
        data = source.read_bytes()
        if digest_of(data) != expected:
            msg = (
                "a file the knowledge index points into has changed since the index was "
                "written; every entry pointing into it may be stale, so the index is refused"
            )
            raise KnowledgeIndexError(msg, file=relative, expected=expected, found=digest_of(data))
        try:
            texts[relative] = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            msg = "a file the knowledge index points into is not UTF-8"
            raise KnowledgeIndexError(msg, file=relative) from exc
    return texts


def _check_indexable(relative: str) -> None:
    """Refuse a path that is not one a role session always loads (ARCH-023)."""
    path = PurePosixPath(relative)
    role = path.parts[0]
    try:
        loaded = {p.as_posix() for p in loader.always_loaded(role, root=Path())}
    except RoleNameError as exc:
        msg = "the knowledge index points into a directory that is no role's"
        raise KnowledgeIndexError(msg, file=relative) from exc
    if relative not in loaded:
        msg = "the knowledge index points only into files a role session always loads"
        raise KnowledgeIndexError(msg, file=relative)


def _check_pointers(document: IndexDocument) -> None:
    """Every place's file is listed with its digest, and every listed file is pointed into."""
    named = {place.file for entry in document.entry for place in entry.at}
    unlisted = sorted(named - document.files.keys())
    if unlisted:
        msg = "an entry points into a file the index lists no digest for"
        raise KnowledgeIndexError(msg, file=unlisted[0])
    unused = sorted(document.files.keys() - named)
    if unused:
        msg = "the index lists a file no entry points into"
        raise KnowledgeIndexError(msg, file=unused[0])


def sections(text: str) -> dict[str, list[str]]:
    """Each heading's text mapped to the text under it, once per time it occurs.

    A section runs from its heading to the next heading of the same or a higher level.
    Lines inside a fenced code block are never headings.
    """
    lines = text.splitlines()
    headings: list[tuple[int, int, str]] = []
    fenced = False
    for number, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
            continue
        found = None if fenced else _HEADING.fullmatch(line)
        if found is not None:
            headings.append((number, len(found["marks"]), found["text"]))
    out: dict[str, list[str]] = {}
    for position, (number, level, heading) in enumerate(headings):
        end = len(lines)
        for later, later_level, _ in headings[position + 1 :]:
            if later_level <= level:
                end = later
                break
        out.setdefault(heading, []).append("\n".join(lines[number + 1 : end]))
    return out


def _check_place(entry: Entry, place: Place, text: str) -> None:
    """The place's heading is in its file once, and its section mentions the entry."""
    bodies = sections(text).get(place.section, [])
    if len(bodies) != 1:
        msg = "an entry names a section heading that is not in its file exactly once"
        raise KnowledgeIndexError(
            msg, entry=entry.name, file=place.file, section=place.section, found=str(len(bodies))
        )
    # Read as names are read, so a name broken over two lines of the text is still found.
    body = normalise(place.section + "\n" + bodies[0])
    if not any(normalise(spelling) in body for spelling in entry.spellings):
        msg = "an entry names a section that mentions none of its spellings"
        raise KnowledgeIndexError(msg, entry=entry.name, file=place.file, section=place.section)


def _patterns(entries: tuple[Entry, ...]) -> tuple[_Pattern, ...]:
    """Every spelling of every entry, read; refused where two read as one or one reads badly."""
    seen: dict[str, str] = {}
    patterns: list[_Pattern] = []
    for entry in entries:
        for spelling in entry.spellings:
            key = normalise(spelling)
            if not key:
                msg = "an index spelling reads as nothing"
                raise KnowledgeIndexError(msg, entry=entry.name, spelling=spelling)
            if list_like(spelling):
                msg = "an index spelling reads as a list of names; list each as its own spelling"
                raise KnowledgeIndexError(msg, entry=entry.name, spelling=spelling)
            if key in seen:
                msg = "two spellings in the index read as one name"
                raise KnowledgeIndexError(msg, entry=entry.name, spelling=spelling, also=seen[key])
            seen[key] = entry.name
            patterns.append(_Pattern(entry=entry, key=key, designation=designation(key)))
    return tuple(patterns)
