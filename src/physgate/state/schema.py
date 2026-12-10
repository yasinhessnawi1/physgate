"""The shape of a graph node, validated at every boundary.

The architecture's node shape is the authority here, and it is stricter than the
guard the store comparison measured: that guard checked only that a unit string
was present, while the architecture's node carries a value, a unit, a source and
the role that wrote it. All four are mandatory, extras are refused, and the value
must be a number. Verified against the frozen workload before this was written:
across its five seeds there are exactly two quantity shapes, the full four on
every legal quantity and those minus the unit on every deliberately faulty one,
so the stricter model accepts every legal write and refuses every faulty one
exactly as the looser guard did.

Validation is strict rather than coercing, which was a deliberate choice and is
measured in the tests: in the coercing mode the string ``"2.4"``, the boolean
``True``, ``NaN`` and infinity are all accepted as the value of a quantity. Every
one of those would reach the physics gate as a number it could do arithmetic on,
and two of them are not numbers at all. An integer is still accepted, because
JSON has no way to say that ``2`` is a float.

A quantity a person declared (a part they own, a constraint on one they make) carries a
record of the decision that made it, :class:`Declared`, and the one source reserved for it.
The schema holds the two together and refuses a source that only reads like the reserved
one. Who may write such a quantity is not the schema's to say: it holds the shape, and the
store and the layers before it hold the writer.

A quantity a role's work assumed for an input the specification lacks carries the record of
the assumption, :class:`Assumed` (its basis, its reason, the test that will confirm it, and
what it affects), and the one source reserved for it, held together the same way. Whether a
run admits one is not the schema's to say either: the run's own switch and the loop's checks
hold that.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Annotated, Any, Final, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_serializer,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from physgate.state.exceptions import MalformedNodeIdError, MissingUnitError

#: A node id is a dotted identifier. The graph stores one file per node and
#: names that file after the id, so anything carrying a separator, a parent
#: reference or an absolute path would write outside the graph directory. Ids
#: come from agents, so this is untrusted input and the pattern is a whitelist
#: rather than a list of things to reject.
NODE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
NODE_ID_MAX_LENGTH = 128

NodeKind = Literal["component", "module", "requirement", "interface"]

#: The architecture enumerates the domain in exactly the notation it uses for
#: the kind, and the physics gate routes on it, so it is closed the same way.
DomainKind = Literal["mechanical", "electrical", "control", "firmware", "cross"]

NonEmptyStr = Annotated[str, StringConstraints(min_length=1)]


def _says_something(reason: str) -> str:
    if not reason.strip():
        msg = "a justification gives its reason; blank text is not one"
        raise ValueError(msg)
    return reason


#: Why a node was left as it is although a node constraining it changed: its
#: owner's explicit claim, which the propagation check records and never verifies.
Justification = Annotated[str, AfterValidator(_says_something)]
#: A node id used as a key: the same whitelist, and the same bound, as a node's own id.
NodeIdKey = Annotated[
    str, StringConstraints(pattern=NODE_ID_PATTERN.pattern, max_length=NODE_ID_MAX_LENGTH)
]


#: How a quantity is read off a simulation record: a closed set, each defined on the
#: record's own samples. A frequency record carries a loop's magnitude (a ratio) and phase
#: (in rad); a time record names the trace the value is read from.
FREQUENCY_EXTRACTORS = (
    "phase_margin",
    "gain_crossover_frequency",
    "gain_margin_upper",
    "gain_margin_lower",
    "stability_margin",
    "sensitivity_peak",
    "complementary_sensitivity_peak",
    "delay_margin",
)
TIME_EXTRACTORS = ("max", "min", "max_abs", "final")
Extractor = Literal[
    "phase_margin",
    "gain_crossover_frequency",
    "gain_margin_upper",
    "gain_margin_lower",
    "stability_margin",
    "sensitivity_peak",
    "complementary_sensitivity_peak",
    "delay_margin",
    "max",
    "min",
    "max_abs",
    "final",
]
#: A record's id and a trace's name, as the record format spells them.
SeriesName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class SeriesRef(BaseModel):
    """The simulation record a quantity was read from, and how it was read.

    Names only, never numbers: a record is evidence beside the run, not design state, and
    the graph holds only where to find it. Whether the quantity agrees with the record is
    checked before the attempt reaches the gate.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    record: SeriesName
    extract: Extractor
    #: The trace a time extractor reads; a frequency extractor reads the loop's own traces.
    trace: SeriesName | None = None

    @model_validator(mode="after")
    def _the_trace_fits_the_extractor(self) -> SeriesRef:
        if self.extract in TIME_EXTRACTORS and self.trace is None:
            msg = f"the extractor {self.extract!r} reads a named trace, and none is named"
            raise ValueError(msg)
        if self.extract in FREQUENCY_EXTRACTORS and self.trace is not None:
            msg = f"the extractor {self.extract!r} reads the loop's own traces; name none"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_an_absent_trace(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.trace is None:
            data.pop("trace", None)
        return data


#: The source of a quantity a person declared, and of no other quantity.
DECLARED_SOURCE = "declared by the person"

#: What a source may not fold to unless it is the reserved one itself: the reserved text and
#: the short forms a writer would reach for.
_IMITATIONS = frozenset({"declared", "userdeclared", "persondeclared", "declaredbytheperson"})
#: Characters that separate words without being letters: dashes, connectors such as the
#: underscore, and formatting marks that print as nothing.
_SEPARATORS = frozenset({"Pd", "Pc", "Cf"})


def _folded(source: str) -> str:
    """``source`` as a reader takes it in: compatibility forms, case and separators aside."""
    text = unicodedata.normalize("NFKC", source).casefold()
    return "".join(
        char for char in text if not (char.isspace() or unicodedata.category(char) in _SEPARATORS)
    )


def imitates_declared(source: str) -> bool:
    """True if ``source`` reads like the reserved source without being it."""
    return source != DECLARED_SOURCE and _folded(source) in _IMITATIONS


#: The source of a quantity a role's work assumed, and of no other quantity.
ASSUMED_SOURCE = "assumed, not given"
#: How a text a person or a session reads marks an assumed value after it.
ASSUMED_MARK = " (assumed, not given: not verified)"
#: The reserved text with every character that is not a letter or a digit taken out, as a reader
#: folds it: a source that folds to this without being the reserved text imitates it.
_ASSUMED_FOLDED = "assumednotgiven"


def imitates_assumed(source: str) -> bool:
    """True if ``source`` reads like the reserved assumed source without being it."""
    if source == ASSUMED_SOURCE:
        return False
    text = unicodedata.normalize("NFKC", source).casefold()
    return "".join(char for char in text if char.isalnum()) == _ASSUMED_FOLDED


#: Why an assumed value is defensible: a cited document that is not the specification, a value
#: on the safe side of every check it feeds, or a value to be measured at integration.
AssumptionBasis = Literal["source", "conservative_bound", "deferred_measurement"]
#: The most characters an assumption's reason or acceptance test holds: one line, read by a
#: reviewer and listed for a person.
ASSUMPTION_TEXT_MAX: Final = 500
#: The most entries an assumption's list of what it affects holds, and the longest one.
AFFECTS_MAX: Final = 32
AFFECTED_MAX_LENGTH: Final = 200


def _one_line(text: str) -> str:
    if not text.strip():
        msg = "an assumption's text says something; blank text is not one"
        raise ValueError(msg)
    if "\n" in text or "\r" in text:
        msg = "an assumption's text is one line"
        raise ValueError(msg)
    return text


_AssumptionText = Annotated[
    str,
    StringConstraints(min_length=1, max_length=ASSUMPTION_TEXT_MAX),
    AfterValidator(_one_line),
]
_Affected = Annotated[
    str,
    StringConstraints(min_length=1, max_length=AFFECTED_MAX_LENGTH),
    AfterValidator(_one_line),
]


class Assumed(BaseModel):
    """What a role's work assumed for an input the specification lacks: a record, not a claim.

    It says why the value is defensible (``basis``), in one line (``reason``: the source, why
    the bound is conservative, or what is to be measured), the test that will confirm or refute
    it (required for a deferred measurement), and what it feeds (criteria, rubric items or node
    ids, at least one). An assumption supplies an input; a person owns it, and nothing in a run
    marks it verified.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    basis: AssumptionBasis
    reason: _AssumptionText
    acceptance_test: _AssumptionText | None = None
    affects: Annotated[list[_Affected], Field(min_length=1, max_length=AFFECTS_MAX)]

    @model_validator(mode="after")
    def _a_deferred_measurement_names_its_test(self) -> Assumed:
        if self.basis == "deferred_measurement" and self.acceptance_test is None:
            msg = "an assumption deferred to a measurement names the test that will measure it"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_no_test(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.acceptance_test is None:
            data.pop("acceptance_test", None)
        return data


def _is_a_name(operator: str) -> str:
    if not operator.strip() or not operator.isprintable():
        msg = "the operator is a printable name, not blank"
        raise ValueError(msg)
    return operator


#: The most characters the store takes in the name of the operator who decided a declared value.
OPERATOR_MAX_LENGTH: Final = 64

#: An operator's name as the store holds it: printable, not blank, and no longer than
#: :data:`OPERATOR_MAX_LENGTH`. Whatever records that name before the store sees it uses this.
OperatorName = Annotated[
    str, StringConstraints(min_length=1, max_length=OPERATOR_MAX_LENGTH), AfterValidator(_is_a_name)
]
_OPERATOR_NAME: Final = TypeAdapter(OperatorName)


def operator_problem(name: str) -> str | None:
    """Why the store would refuse ``name`` as an operator's name, in plain words; ``None`` if not.

    The same rule the store applies to a declared quantity's operator, so a caller can refuse a
    name before anything is written that the store would refuse later.
    """
    if len(name) > OPERATOR_MAX_LENGTH:
        return (
            f"the name is {len(name)} characters long and the store takes at most "
            f"{OPERATOR_MAX_LENGTH} in an operator's name: give a shorter one"
        )
    try:
        _OPERATOR_NAME.validate_python(name)
    except ValidationError as exc:
        why = exc.errors()[0]["msg"].removeprefix("Value error, ")
        return f"the store would refuse the operator's name: {why}"
    return None


class Declared(BaseModel):
    """The decision behind a quantity a person declared: a record, not a claim.

    It names the approval-queue item the person decided, the digest of the decision's line
    as recorded, and who decided, so that the quantity can be rebuilt from that line and a
    quantity no line explains can be told apart.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: A queue item's id is plain identifiers joined by hyphens, never a path.
    item_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,300}$")]
    decision_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    operator: OperatorName


class Quantity(BaseModel):
    """One physical quantity: a number, its unit, where it came from, who wrote it.

    A bare number is not a quantity. Neither is a number with an empty unit. A quantity read
    off a simulation record names that record in ``series``; one that names none is dumped
    exactly as before the field existed, so no node, journal line or digest changes.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)

    value: float | int
    unit: NonEmptyStr
    source: NonEmptyStr
    written_by: NonEmptyStr
    series: SeriesRef | None = None
    #: The decision that made a quantity a person declared; absent on every other quantity
    #: and then left out of every dump, as ``series`` is. It is kept out of the JSON schema,
    #: and this class's docstring is left as it was, because the decomposition's answer is
    #: held to that schema: what every run sends stays byte for byte the same, and a plan
    #: is offered no way to declare for a person.
    declared: SkipJsonSchema[Declared | None] = None
    #: The assumption a role's work stated for an input the specification lacks; absent on
    #: every other quantity and then left out of every dump, and kept out of the JSON schema,
    #: as ``declared`` is, so what every run sends and records stays byte for byte the same.
    assumed: SkipJsonSchema[Assumed | None] = None

    @model_validator(mode="after")
    def _declared_and_its_source_go_together(self) -> Quantity:
        # The imitation first: with a record beside it, it is still an imitation.
        if imitates_declared(self.source):
            msg = (
                f"the source {self.source!r} imitates {DECLARED_SOURCE!r}, which is reserved "
                "for a quantity a person declared through a recorded decision"
            )
            raise ValueError(msg)
        if self.declared is None:
            if self.source == DECLARED_SOURCE:
                msg = f"a quantity of the source {DECLARED_SOURCE!r} names no decision"
                raise ValueError(msg)
            return self
        if self.source != DECLARED_SOURCE:
            msg = (
                "a quantity names the decision that declared it only under the source "
                f"{DECLARED_SOURCE!r}"
            )
            raise ValueError(msg)
        if self.series is not None:
            msg = "a declared quantity was stated by a person: it names no simulation record"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _assumed_and_its_source_go_together(self) -> Quantity:
        # The imitation first, as for a declared source.
        if imitates_assumed(self.source):
            msg = (
                f"the source imitates {ASSUMED_SOURCE!r}, which is reserved for a quantity that "
                "carries the record of its assumption"
            )
            raise ValueError(msg)
        if self.assumed is None:
            if self.source == ASSUMED_SOURCE:
                msg = f"a quantity of the source {ASSUMED_SOURCE!r} carries no assumption record"
                raise ValueError(msg)
            return self
        if self.source != ASSUMED_SOURCE:
            msg = f"an assumption record goes only with the source {ASSUMED_SOURCE!r}"
            raise ValueError(msg)
        # A declared one is refused above: each record holds its quantity to its own source.
        if self.series is not None:
            msg = (
                "an assumed quantity supplies an input: a value read off a simulation record is "
                "a result, never an assumption"
            )
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _omit_what_is_absent(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.series is None:
            data.pop("series", None)
        if self.declared is None:
            data.pop("declared", None)
        if self.assumed is None:
            data.pop("assumed", None)
        return data


class Node(BaseModel):
    """One node of the design-state graph."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    #: The pattern is the schema's only, for the plan's answer: the binary holds the model's
    #: interface nodes to it. A node's id is validated by :func:`validate_node_id`, which the
    #: store and the run's opening call, so a refusal keeps the reason each gives.
    id: Annotated[
        str,
        Field(
            max_length=NODE_ID_MAX_LENGTH, json_schema_extra={"pattern": NODE_ID_PATTERN.pattern}
        ),
    ]
    kind: NodeKind
    domain: DomainKind
    owner_role: NonEmptyStr
    quantities: dict[str, Quantity] = Field(default_factory=dict)
    requirements: list[str] = Field(default_factory=list)
    constrains: list[str] = Field(default_factory=list)
    model: str | None = None
    geometry_hash: NonEmptyStr
    updated: NonEmptyStr
    #: For a node other nodes constrain: which of their changes this node was
    #: deliberately left unchanged for, and why, keyed by the constraining node's
    #: id. A changed quantity must reach every node it constrains or be excused
    #: here, by that node's own owner (ARCH-082); an excuse written on the node
    #: that changed would be the changer excusing itself.
    no_change_justified: dict[NodeIdKey, Justification] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _a_declared_quantity_is_its_owner_s(self) -> Node:
        # A node is one writer's. A declared quantity under another name would give a node
        # two, and the name is what every reader of the node takes its writer from.
        for name, quantity in self.quantities.items():
            if quantity.declared is not None and quantity.written_by != self.owner_role:
                msg = (
                    f"the declared quantity {name!r} is written by the node's owner "
                    f"({self.owner_role!r}), not by {quantity.written_by!r}"
                )
                raise ValueError(msg)
        return self


def validate_node_id(node_id: object) -> str:
    """Return ``node_id`` if it is a legal identifier, else raise.

    Raises:
        MalformedNodeIdError: the id is not a string, is too long, or does not
            match the dotted-identifier pattern.
    """
    if not isinstance(node_id, str):
        msg = "node id is not a string"
        raise MalformedNodeIdError(msg, node_id=repr(node_id))
    if len(node_id) > NODE_ID_MAX_LENGTH:
        msg = "node id is too long"
        raise MalformedNodeIdError(msg, node_id=node_id[:64], length=str(len(node_id)))
    # The whole name: the pattern's ``$`` also matches before a final newline, and a
    # newline in a name would reach a file name and every log that prints it.
    if NODE_ID_PATTERN.fullmatch(node_id) is None:
        msg = "node id is not a dotted identifier"
        raise MalformedNodeIdError(msg, node_id=node_id)
    return node_id


#: What a refusal of a quantity a person declared for is called, wherever it is made: one a
#: revision adds or turns into a declared one (forged), and one the node holds as declared that
#: it changes or drops (fixed). Not the frozen workload's reasons: that holds no declared one.
REJECT_DECLARED_FORGED = "declared_forged"
REJECT_DECLARED_FIXED = "declared_fixed"


def declared_refusal(
    held: dict[str, Any], written: dict[str, Any]
) -> tuple[str, tuple[str, ...]] | None:
    """Why a revision writing ``written`` over the ``held`` quantities touches a declared one.

    ``(reason, the quantities' names)``: ``declared_fixed`` for a held declared quantity the
    revision changes in any field or drops, ``declared_forged`` for a declared one it adds or
    makes of a quantity that was not. ``None`` where every declared quantity stands as it did
    and none is new. Only ``Store.declare`` writes one.
    """
    fixed = tuple(
        name
        for name, quantity in held.items()
        if isinstance(quantity, dict)
        and quantity.get("declared") is not None
        and written.get(name) != quantity
    )
    if fixed:
        return REJECT_DECLARED_FIXED, fixed
    forged = tuple(
        name
        for name, quantity in written.items()
        if isinstance(quantity, dict)
        and quantity.get("declared") is not None
        and held.get(name) != quantity
    )
    return (REJECT_DECLARED_FORGED, forged) if forged else None


#: The fields of a node that holds a declared quantity that no role's write may change, beside
#: the declared quantities themselves: what the person's part was declared on. Its
#: ``constrains`` the owner may add to but never take from: the parts writer creates a
#: component's node with no edge, only the role that owns the node joins it to the module whose
#: relations read it, and an edge taken away would take the declared value out of them.
DECLARED_NODE_FIELDS: Final = ("kind", "domain")


def declared_node_refusal(
    held: Mapping[str, Any] | None, written: Mapping[str, Any]
) -> tuple[str, tuple[str, ...]] | None:
    """:func:`declared_refusal` for a whole node written over the ``held`` one (``None``: new).

    Its quantities first, as :func:`declared_refusal` reads them; then, where the held node holds
    a declared quantity, ``declared_fixed`` naming each of :data:`DECLARED_NODE_FIELDS` the
    revision changes and each edge of the held ``constrains`` the revision leaves out (an edge
    removed, or replaced by another). An edge added, or the same edges in another order, is the
    owner's to write. The hook, apply and the store each ask this, so a role is told the same at
    every layer.
    """
    quantities: dict[str, Any] = {} if held is None else dict(held.get("quantities") or {})
    found = declared_refusal(quantities, dict(written.get("quantities") or {}))
    if found is not None or held is None:
        return found
    if not any(isinstance(q, dict) and q.get("declared") is not None for q in quantities.values()):
        return None
    moved = tuple(field for field in DECLARED_NODE_FIELDS if written.get(field) != held.get(field))
    # Not a list (a malformed proposal the node check refuses later) keeps no edge.
    kept = written.get("constrains")
    kept = kept if isinstance(kept, list) else []
    edges = held.get("constrains") or ()
    taken = tuple(f"the edge to {edge}" for edge in edges if edge not in kept)
    return (REJECT_DECLARED_FIXED, moved + taken) if moved or taken else None


def forged_sources(payload: dict[str, Any]) -> tuple[str, ...]:
    """The quantities of ``payload`` that take the reserved source, or one that imitates it.

    Called where a quantity is already known to be malformed: a quantity that claims the
    reserved source without the decision behind it is forged, and is not a missing unit.
    """
    quantities = payload.get("quantities") or {}
    if not isinstance(quantities, dict):
        return ()
    found = []
    for name, entry in quantities.items():
        if not isinstance(entry, dict):
            continue
        source = entry.get("source")
        if not isinstance(source, str) or not (
            source == DECLARED_SOURCE or imitates_declared(source)
        ):
            continue
        try:
            Quantity.model_validate(entry)
        except Exception:  # noqa: BLE001 - any validation failure is the answer
            found.append(str(name))
    return tuple(found)


def declared_message(reason: str, names: tuple[str, ...]) -> str:
    """What a session reads when its write touches a declared quantity: it can repair it."""
    told = ", ".join(names)
    if reason == REJECT_DECLARED_FIXED:
        return (
            f"{told}: a declared part is fixed by a person. Write the node with each declared "
            "quantity exactly as it stands (value, unit, source and record), its kind and "
            "domain as they are and every edge in its constrains kept (you may add one), and "
            "keep to quantities of your own beside it."
        )
    return (
        f"{told}: a quantity is declared only by a person's recorded decision, never by a session. "
        "Write the quantity under your own source, or leave it out; declared parts are fixed by a "
        "person."
    )


def quantities_are_valid(payload: dict[str, Any], *, admitted: bool = True) -> bool:
    """True if every quantity in ``payload`` is a well-formed quantity.

    Separate from :class:`Node` because the store reports a quantity fault as a
    rejection with the frozen reason string, not as a raise. ``admitted`` is whether the
    write is a run's that admits assumptions: where it is not, a quantity carrying an
    assumption record is not well formed, as it was not before the record existed.
    """
    quantities = payload.get("quantities") or {}
    if not isinstance(quantities, dict):
        return False
    if not admitted and any(isinstance(q, dict) and "assumed" in q for q in quantities.values()):
        return False
    for entry in quantities.values():
        try:
            Quantity.model_validate(entry)
        except Exception:  # noqa: BLE001 - any validation failure is the answer
            return False
    return True


def validate_node(payload: dict[str, Any], *, admitted: bool = True) -> Node:
    """Validate a whole node payload.

    Raises:
        MalformedNodeIdError: the id is not a legal identifier.
        MissingUnitError: a quantity is not a well-formed quantity.
    """
    validate_node_id(payload.get("id"))
    if not quantities_are_valid(payload, admitted=admitted):
        msg = "a quantity is missing its unit, its number, or carries an unknown field"
        raise MissingUnitError(msg, node_id=str(payload.get("id")))
    return Node.model_validate(payload)
