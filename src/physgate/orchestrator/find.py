"""A part's find record: the candidate parts a role session found for it, held to a schema.

At level 5 every part no person has is both made and found (``autonomy``): its files are made and
gate-checked as any, and the role session writes one find record for it,
``.physgate/find/<node id>.json``. A record names the candidate parts, each with its part number,
maker, key ratings (each a value with its unit), price (a value with its currency), availability
and lead time, where those facts were read and on what date. No session reaches a supplier
through a tool of its own, so a record is the session's own research, its sources named; the
harness holds its form, never its truth.

The change check refuses a record that does not hold to :class:`FindRecord`, by its path and why
(:func:`parse`). Each record says what it is (``basis``, :data:`NOT_A_QUOTE`): the session's own
research with its sources named, never a supplier's quote.

Each evaluation run reads every find record on its run branch again and records the reading on its
log (:func:`recheck_records`, a ``finds_rechecked`` line, written by the run's driver at level 5
after each drive): per part, its part numbers, ratings, price, availability, source and date, and
what changed since the last reading (of this run, or of an earlier run named as its baseline). A
record that changed, went, cannot be read, or names a candidate that is discontinued or of
unknown availability is surfaced on the line, never kept silently. Since a part's price and
availability move, the reading is repeated on every run.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import PurePosixPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from physgate.orchestrator.common import first_problem
from physgate.orchestrator.events import FIND_BASIS, Event, FindReading, FindsRechecked

#: Where a role session writes its find records, one file per part, named by the part's node.
FIND_DIR = ".physgate/find"
#: The most bytes one find record may hold.
MAX_FIND_BYTES = 32_000
#: The most candidates a record may name.
MAX_CANDIDATES = 5
#: What every find record says it is, in its own ``basis`` field.
NOT_A_QUOTE = FIND_BASIS
#: The availabilities that surface a candidate at every reading: it cannot be had as found.
UNAVAILABLE = ("discontinued", "unknown")

_NODE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
_Text = Annotated[str, StringConstraints(min_length=1, max_length=200)]
_Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Rating(_Frozen):
    """One key rating of a candidate part, as a value with its unit."""

    value: float | int
    unit: Annotated[str, StringConstraints(min_length=1, max_length=32)]


class Price(_Frozen):
    """A candidate's unit price, as a value with its ISO currency."""

    value: Annotated[float, Field(ge=0)] | Annotated[int, Field(ge=0)]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class LeadTime(_Frozen):
    """How soon a candidate can be had."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["d", "week"]


class Candidate(_Frozen):
    """One part that could be bought for the design's part."""

    part: _Text
    part_number: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/+-]{0,63}$")]
    maker: _Text
    ratings: Annotated[dict[_Name, Rating], Field(min_length=1, max_length=12)]
    price: Price
    availability: Literal["in_stock", "lead_time", "unknown", "discontinued"]
    lead_time: LeadTime | None = None
    #: Where the facts were read: a datasheet, a catalogue page, or the session's own research.
    source: _Text
    read_on: date


class FindRecord(_Frozen):
    """A part's find record, as its role session wrote it."""

    node: Annotated[str, StringConstraints(pattern=_NODE.pattern)]
    #: What the record is: the session's own research, never a supplier's quote.
    basis: Literal["the session's own research, its sources named; not a supplier quote"]
    candidates: Annotated[tuple[Candidate, ...], Field(min_length=1, max_length=MAX_CANDIDATES)]


class FindRecordError(ValueError):
    """A find record that does not hold to :class:`FindRecord`."""


def is_find_path(path: str) -> bool:
    """Whether ``path``, relative to the repository, is a find record's: one file per node."""
    pure = PurePosixPath(path)
    return (
        str(pure.parent) == FIND_DIR
        and pure.suffix == ".json"
        and _NODE.fullmatch(pure.stem) is not None
    )


def parse(data: bytes, *, node: str) -> FindRecord:
    """The find record ``data`` holds for ``node``.

    Raises:
        FindRecordError: it is too large, not JSON, not of the schema, or names another node.
    """
    if len(data) > MAX_FIND_BYTES:
        msg = f"a find record holds at most {MAX_FIND_BYTES} bytes"
        raise FindRecordError(msg)
    try:
        record = FindRecord.model_validate_json(data)
    except ValidationError as exc:
        raise FindRecordError(first_problem(exc)) from None
    if record.node != node:
        msg = "a find record names the node its file is named by"
        raise FindRecordError(msg)
    return record


def _said(candidate: Candidate) -> dict[str, str]:
    lead = candidate.lead_time
    return {
        "availability": candidate.availability,
        "lead_time": "none" if lead is None else f"{lead.value} {lead.unit}",
        "price": f"{float(candidate.price.value)} {candidate.price.currency}",
        "maker": candidate.maker,
        "ratings": json.dumps({k: [v.value, v.unit] for k, v in sorted(candidate.ratings.items())}),
        "source": candidate.source,
        "read_on": candidate.read_on.isoformat(),
    }


def changes(before: FindRecord, now: FindRecord) -> tuple[str, ...]:
    """What changed in a part's find record between two runs, by part number and fact."""
    was = {c.part_number: _said(c) for c in before.candidates}
    is_ = {c.part_number: _said(c) for c in now.candidates}
    found: list[str] = []
    for number in sorted(set(was) | set(is_)):
        if number not in is_:
            found.append(f"{number}: no longer a candidate")
        elif number not in was:
            found.append(f"{number}: a new candidate")
        else:
            found += [
                f"{number}: {fact} {was[number][fact]} -> {is_[number][fact]}"
                for fact in sorted(was[number])
                if was[number][fact] != is_[number][fact]
            ]
    return tuple(found)


def recheck(
    before: Mapping[str, FindRecord], now: Mapping[str, FindRecord]
) -> dict[str, tuple[str, ...]]:
    """Every part's find record read again, by node: what changed, for each that did."""
    found: dict[str, tuple[str, ...]] = {}
    for node in sorted(set(before) | set(now)):
        if node not in now:
            found[node] = ("no record now",)
        elif node not in before:
            found[node] = ("a record first now",)
        elif changed := changes(before[node], now[node]):
            found[node] = changed
    return found


def _between(low: object, high: object, what: str) -> str:
    if low is not None and high is not None:
        return f"{low} to {high} {what}"
    if high is not None:
        return f"at most {high} {what}"
    return f"at least {low} {what}"


def _kind(schema: Mapping[str, object]) -> str:
    """One JSON Schema value of the find record's model, in words: its type and every bound."""
    if "$ref" in schema:
        return str(schema["$ref"]).rsplit("/", 1)[-1]
    if "anyOf" in schema:
        options = schema["anyOf"]
        assert isinstance(options, list)
        shown = [_kind(option) for option in options]
        return " or ".join(f"({one})" if "," in one else one for one in shown)
    if "const" in schema:
        return f"exactly {json.dumps(schema['const'])}"
    if "enum" in schema:
        values = schema["enum"]
        assert isinstance(values, list)
        return "one of " + ", ".join(json.dumps(value) for value in values)
    kind = schema.get("type")
    said: list[str] = []
    if kind == "string":
        said.append("a date, YYYY-MM-DD" if schema.get("format") == "date" else "a string")
        if "pattern" in schema:
            said.append(f"matching {schema['pattern']}")
        if "minLength" in schema or "maxLength" in schema:
            said.append(_between(schema.get("minLength"), schema.get("maxLength"), "characters"))
    elif kind in ("number", "integer"):
        said.append("a whole number" if kind == "integer" else "a number")
        if "minimum" in schema:
            said.append(f"at least {schema['minimum']}")
    elif kind == "array":
        items = schema.get("items")
        assert isinstance(items, dict)
        bounds = _between(schema.get("minItems"), schema.get("maxItems"), "items")
        said.append(f"a list of {bounds}, each {_kind(items)}")
    elif kind == "object":
        keyed = schema.get("patternProperties")
        assert isinstance(keyed, dict)
        ((names, value),) = keyed.items()
        bounds = _between(schema.get("minProperties"), schema.get("maxProperties"), "entries")
        said.append(f"an object of {bounds}, each key matching {names}, each value {_kind(value)}")
    elif kind == "null":
        said.append("null")
    return ", ".join(said)


def _shape(name: str, schema: Mapping[str, object]) -> list[str]:
    """One object of the model: each field, whether it is required, and what it holds."""
    properties = schema.get("properties")
    assert isinstance(properties, dict)
    required = schema.get("required", [])
    assert isinstance(required, list)
    closed = schema.get("additionalProperties") is False
    lines = [f"{name}{' (no other key)' if closed else ''}:"]
    for field, value in properties.items():
        needed = "required" if field in required else "optional"
        lines.append(f'- "{field}" ({needed}): {_kind(value)}')
    return lines


def find_rules() -> str:
    """Every constraint a find record is held to, in words, generated from :class:`FindRecord`.

    Read from the model's own JSON Schema, so what a session is told cannot drift from what the
    change check refuses: each field, whether it is required, its type, its pattern, its length or
    count bounds, its fixed value or its listed values, and that no other key is taken.
    """
    schema = FindRecord.model_json_schema()
    shapes = schema.get("$defs", {})
    assert isinstance(shapes, dict)
    lines = _shape("A find record", schema)
    for name in sorted(shapes):
        lines += _shape(name, shapes[name])
    return "\n".join(lines)


#: What a session of a run at level 5 with parts is told of its find records.
FIND_INSTRUCTION = (
    "\nEach part you size is both made and found, but one the parts record says the person has: "
    "that part is neither made nor found, its values are fixed, and it gets no find record. Make "
    "each other part's files as your specification asks. And for each other part, write a find "
    "record to "
    f"{FIND_DIR}/<node id>.json whole with the Write tool: "
    '{"node": "<node id>", "basis": "' + NOT_A_QUOTE + '", "candidates": [...]}, '
    'one to five candidates, each with "part", '
    '"part_number", "maker", "ratings" (each a {"value", "unit"} pair), "price" '
    '({"value", "currency"}), "availability" (in_stock, lead_time, unknown or discontinued), '
    '"lead_time" ({"value", "unit": "d" or "week"} or null), "source" (where you read the '
    'facts) and "read_on" (the date, YYYY-MM-DD). You reach no supplier: give what you know, '
    "and name its source. A find record is never a supplier quote, and says so in its basis.\n"
    "The change check refuses a record that breaks any of these rules, generated from its "
    f"schema; copy the basis exactly, and keep the file under {MAX_FIND_BYTES} bytes, its "
    '"node" the id its file is named by. A part number is the maker\'s own, with no space.\n'
    + find_rules()
    + "\n"
)


def facts_of(record: FindRecord) -> dict[str, dict[str, str]]:
    """What a reading keeps of a record: each candidate's facts, by its part number."""
    return {c.part_number: {"part": c.part, **_said(c)} for c in record.candidates}


def facts_changes(
    before: Mapping[str, Mapping[str, str]], now: Mapping[str, Mapping[str, str]]
) -> tuple[str, ...]:
    """What changed between two readings' facts, by part number and fact."""
    found: list[str] = []
    for number in sorted(set(before) | set(now)):
        if number not in now:
            found.append(f"{number}: no longer a candidate")
        elif number not in before:
            found.append(f"{number}: a new candidate")
        else:
            found += [
                f"{number}: {fact} {before[number].get(fact)} -> {now[number].get(fact)}"
                for fact in sorted(set(before[number]) | set(now[number]))
                if before[number].get(fact) != now[number].get(fact)
            ]
    return tuple(found)


def _unavailable(record: FindRecord) -> tuple[str, ...]:
    return tuple(c.part_number for c in record.candidates if c.availability in UNAVAILABLE)


def recheck_records(
    before: Mapping[str, FindReading],
    now: Mapping[str, bytes],
    expected: frozenset[str] = frozenset(),
) -> tuple[FindReading, ...]:
    """Every part's find record read again, against the last reading of each.

    ``now`` is each record's bytes by node; ``before`` the last reading of each. A record that
    does not hold to its form is ``unreadable``, never dropped; one the last reading had and the
    branch no longer holds is ``gone``; a part in ``expected`` (released to be found) with no record
    now nor before is ``missing``.
    """
    found: list[FindReading] = []
    for node in sorted(set(before) | set(now) | expected):
        data = now.get(node)
        if data is None:
            found.append(FindReading(node=node, status="gone" if node in before else "missing"))
            continue
        digest = hashlib.sha256(data).hexdigest()
        try:
            record = parse(data, node=node)
        except FindRecordError as exc:
            problem = str(exc)[:500] or "not a find record"
            found.append(
                FindReading(node=node, status="unreadable", sha256=digest, problem=problem)
            )
            continue
        facts = facts_of(record)
        last = before.get(node)
        changed = facts_changes(last.facts, facts) if last is not None else ()
        status: Literal["first", "same", "changed"] = (
            "first" if last is None else "changed" if changed else "same"
        )
        found.append(
            FindReading(
                node=node,
                status=status,
                sha256=digest,
                facts=facts,
                changes=changed,
                unavailable=_unavailable(record),
            )
        )
    return tuple(found)


def last_readings(events: Iterable[Event]) -> tuple[FindsRechecked | None, dict[str, FindReading]]:
    """The last reading of a run's find records, and each part's reading in it that still held."""
    lines = [e for e in events if isinstance(e, FindsRechecked)]
    if not lines:
        return None, {}
    last = lines[-1]
    return last, {r.node: r for r in last.finds if r.status != "gone"}


def rechecked(
    commit: str,
    before: Mapping[str, FindReading],
    now: Mapping[str, bytes],
    *,
    since_run: str | None = None,
    expected: frozenset[str] = frozenset(),
) -> dict[str, object]:
    """The fields of a ``finds_rechecked`` line for the records ``now`` at ``commit``."""
    readings = recheck_records(before, now, expected)
    return {
        "commit": commit,
        "since_run": since_run,
        "basis": FIND_BASIS,
        "finds": readings,
        "surfaced": tuple(r.node for r in readings if r.surfaced),
    }
