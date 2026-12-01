"""The record of one set of concept alternatives: ``concepts.json``, closed and versioned.

One set is one brief, one parameters file and N decomposition calls, each asked for a plan
whose architecture differs from the ones before it. The record holds, per alternative, the plan
exactly as the plan validator passed it, with its digest, and facts read from that plan or
reported by the call: the modules by role, the interfaces, which system requirement each module
criterion contributes to, the tokens and the cost. An alternative whose answer the validator
refused is recorded as failed, with the cause and the validator's own words, and no plan.

Nothing here is a judgement and nothing here is prose a model wrote about a plan: an alternative
is compared with another by counts, coverage, tokens and cost alone. The plan itself carries the
specifications the model wrote, as every recorded plan does.

Every quantity is a value with its unit: a count is ``{value, unit: "1"}``, tokens are
``{value, unit: "token"}``, a cost is ``{value, unit: "USD"}``. An alternative's place in the
set, the seed and the schema's version are names, not quantities, and stay whole numbers.

A set is not a run. It is shown, never measured: no number in it is a result.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from physgate.orchestrator.plan import (
    Contribution,
    IntegratedPartsPlan,
    IntegratedPlan,
    ModuleName,
    PartsPlan,
    Plan,
    plan_sha256,
)
from physgate.orchestrator.run_config import HarnessState
from physgate.orchestrator.trajectory import Seal

#: The record's file in a set's folder. A set's folder never holds a run's configuration.
RECORD_NAME = "concepts.json"
#: The version of this schema. A reader refuses any other.
SCHEMA_VERSION = 1
#: The folder in a set's folder where each alternative's call ran, one folder per alternative.
ALTERNATIVES_DIR = "alternatives"
#: The most alternatives one set asks for.
MOST_ALTERNATIVES = 9
#: What a set's seed is, said in the record beside it: the calls' session ids are made from it,
#: and nothing else is. The same seed makes no call answer the same way twice.
SEED_MEANING: Final = "names sessions; not a reproducibility seed"

#: Why a decomposition call gave no plan, in the call's own names for it: the call's list,
#: restated here so that reading a record loads none of the code that makes a call, and held
#: equal to the call's list by a test.
FailureCause = Literal[
    "no_structured_output",
    "invalid_plan",
    "model_mismatch",
    "api_error",
    "credential_refused",
    "sandbox_unavailable",
    "schema_refused",
    "managed_settings_changed",
    "wall_clock",
    "turn_limit",
    "no_result",
    "unexpected_exit",
    "writes_lost",
    "refused",
    "malformed_output",
    "context_exceeded",
    "usage_limit",
    "budget_exhausted",
    "harness_stopped",
]

Text = Annotated[str, StringConstraints(min_length=1)]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
#: A set's name: its folder's, in the form a run's name takes.
SetId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
#: A call's stream beneath the set's folder, as written with forward slashes: the one place a
#: call of a set writes it, so never an absolute path and never one that leaves the folder.
RelativePath = Annotated[str, StringConstraints(pattern=r"^alternatives/[0-9]{2}/stdout\.jsonl$")]
#: What the plan validator passed, in its own form: most specific first, so a plan is read back
#: as the form it was recorded in and a field of another form is refused.
ValidatedPlan = IntegratedPartsPlan | IntegratedPlan | PartsPlan | Plan


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)


class Count(_Closed):
    """A whole number of things, unit ``1``."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["1"]


class Tokens(_Closed):
    """A number of tokens."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["token"]


class Bytes(_Closed):
    """A length in bytes."""

    value: Annotated[int, Field(ge=0)]
    unit: Literal["byte"]


class TokenUsage(_Closed):
    """The tokens of one call, summed over its messages as the call's own record counts them."""

    input: Tokens
    output: Tokens
    cache_read: Tokens
    cache_creation: Tokens
    total: Tokens

    @model_validator(mode="after")
    def _the_total_is_the_sum(self) -> TokenUsage:
        parts = (self.input, self.output, self.cache_read, self.cache_creation)
        if self.total.value != sum(part.value for part in parts):
            msg = "total is the sum of input, output, cache_read and cache_creation"
            raise ValueError(msg)
        return self


class CostReported(_Closed):
    """The cost the call's own result stated, at list price, in US dollars."""

    state: Literal["reported"]
    value: Annotated[float, Field(ge=0)]
    unit: Literal["USD"]


class CostNotReported(_Closed):
    """The call's stream held no result that stated a cost. Never read as zero."""

    state: Literal["not_reported"]


Cost = Annotated[CostReported | CostNotReported, Field(discriminator="state")]


class StreamPlace(_Closed):
    """Where a call's stream lies beneath the set's folder, and the seal the call took of it."""

    path: RelativePath
    seal: Seal


class InterfaceFact(_Closed):
    """One interface node of a plan: its id, the role that produces it, and its size.

    ``consumers`` are the modules the plan says read it, by name, where the plan's form lists
    them (a plan made with the integration role); ``None`` where the form has no such list.
    """

    id: Text
    owner_role: Text
    quantities: Count
    consumers: tuple[ModuleName, ...] | None


class RequirementCoverage(_Closed):
    """One system requirement of a plan and every module criterion the plan says serves it."""

    requirement: Text
    contributing: tuple[Contribution, ...]
    modules: tuple[ModuleName, ...]


class CoverageShown(_Closed):
    """The requirement coverage a plan made with the integration role states."""

    state: Literal["shown"]
    requirements: tuple[RequirementCoverage, ...]


class CoverageNotShown(_Closed):
    """No coverage: the parameters name no integration role, so the plan's form allocates none."""

    state: Literal["not_shown"]
    reason: Literal["no_integration_role"]


Coverage = Annotated[CoverageShown | CoverageNotShown, Field(discriminator="state")]


class Facts(_Closed):
    """What one plan measures as: counts read from the plan, nothing else.

    ``system_requirements`` and ``contributing_criteria`` are ``None`` where coverage is not
    shown, never zero.
    """

    modules: Count
    roles_with_a_module: Count
    interfaces: Count
    interface_quantities: Count
    system_requirements: Count | None
    contributing_criteria: Count | None


class Proposed(_Closed):
    """What a validated alternative holds: the plan, its digest and the facts read from it."""

    plan: ValidatedPlan
    plan_sha256: Sha256
    #: Each role that has a module, with its modules' names in the plan's order.
    modules_by_role: dict[Text, tuple[ModuleName, ...]]
    interfaces: tuple[InterfaceFact, ...]
    coverage: Coverage
    facts: Facts

    @model_validator(mode="after")
    def _the_digest_is_the_plan_s(self) -> Proposed:
        if self.plan_sha256 != plan_sha256(self.plan):
            msg = "plan_sha256 is the digest of the plan recorded beside it"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _coverage_follows_the_plan_s_form(self) -> Proposed:
        integrated = isinstance(self.plan, IntegratedPlan)
        if integrated != isinstance(self.coverage, CoverageShown):
            msg = "coverage is shown for a plan made with the integration role, and only for one"
            raise ValueError(msg)
        return self


class Failed(_Closed):
    """Why an alternative has no plan: the call's cause and the validator's or the call's words.

    Recorded as it ended. A failed answer is never repaired, asked for again or counted as an
    alternative to differ from.
    """

    cause: FailureCause
    detail: str


#: What a canary check of a text or a stream found: nothing looked for, or which marked material.
CanaryFinding = Literal["none_seen", "held_out", "review_material"]


class Alternative(_Closed):
    """One call of the set: what it was sent, what it cost, and its plan or why it has none.

    A set that holds fewer alternatives than it was asked for and names no stop was not
    finished: the command ended before its next call was recorded.
    """

    #: Its place in the set, from 1, in the order the calls were made.
    index: Annotated[int, Field(ge=1, le=MOST_ALTERNATIVES)]
    session_id: Text
    #: ``proposed``: the validator passed its plan. ``failed``: the call gave no plan the
    #: validator passes. ``withheld``: its stream showed marked material, so nothing the call
    #: answered is recorded here, a plan included.
    status: Literal["proposed", "failed", "withheld"]
    #: The digest and length of the prompt as the call sent it: the prompt a run's first call
    #: is sent (the set's ``run_prompt_sha256``), then ``added_sentence``.
    prompt_sha256: Sha256
    prompt_bytes: Bytes
    #: The one sentence added after the run's prompt, written by this command from the names in
    #: the earlier validated plans; empty for a call with no earlier plan to differ from.
    added_sentence: str
    #: The earlier alternatives, by their places, whose architectures the added sentence named.
    differs_from: tuple[Annotated[int, Field(ge=1)], ...]
    #: The model that answered, as the call's messages named it; ``None`` where none did.
    answered_by: str | None
    turns: Count
    tokens: TokenUsage
    cost: Cost
    stream: StreamPlace
    #: What the canary check found in the call's stream.
    canary: CanaryFinding
    proposed: Proposed | None
    failed: Failed | None

    @model_validator(mode="after")
    def _it_holds_a_plan_or_a_failure_never_both(self) -> Alternative:
        if (self.status == "proposed") != (self.proposed is not None):
            msg = "a proposed alternative holds its plan, and no other one holds any"
            raise ValueError(msg)
        if (self.status == "failed") != (self.failed is not None):
            msg = "a failed alternative says why it failed, and no other one says anything"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_stream_that_showed_a_canary_is_withheld(self) -> Alternative:
        if (self.status == "withheld") != (self.canary != "none_seen"):
            msg = "an alternative is withheld exactly when its stream showed marked material"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_sentence_is_added_only_to_differ(self) -> Alternative:
        if bool(self.added_sentence) != bool(self.differs_from):
            msg = "a sentence is added exactly when there is an earlier alternative to differ from"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _it_differs_only_from_earlier_ones(self) -> Alternative:
        if any(other >= self.index for other in self.differs_from):
            msg = "an alternative is asked to differ only from alternatives before it"
            raise ValueError(msg)
        return self


#: Why a set stopped before every call it was asked for was made; ``None`` for a set that made
#: them all. A canary seen (in a call's stream, or in the sentence the next call would have been
#: sent), or the account's usage limit: no further call is spent after either.
StoppedOn = Literal["canary_seen", "usage_limit"]


class ConceptSet(_Closed):
    """One set of concept alternatives for one brief: the whole of ``concepts.json``."""

    schema_version: Literal[1]
    kind: Literal["concept_alternatives"]
    set_id: SetId
    #: The digest of the brief's bytes and of the parameters file's bytes, as read once.
    brief_sha256: Sha256
    params_sha256: Sha256
    #: The pinned model string every call of the set asked for.
    model: Text
    #: The roles the parameters name, sorted: the roles a plan may give a module to, and
    #: whether the plan's form allocates system requirements.
    roles: tuple[Text, ...]
    #: Whether the calls asked for the plan's form that lists components.
    parts: bool
    #: An explicit parameter of the command, recorded. The calls' session ids are made from it.
    seed: int
    #: What the seed is, in words, for a reader of the record alone. A record written before
    #: the field existed reads back with it; no other words are taken.
    seed_meaning: Literal["names sessions; not a reproducibility seed"] = SEED_MEANING
    #: The version of the binary the calls ran, and the checkout this command ran from.
    claude_version: Text
    harness: HarnessState
    #: The digest and length of the prompt a run's first call is sent for this brief and these
    #: parameters: the part every call's prompt of the set begins with, byte for byte.
    run_prompt_sha256: Sha256
    run_prompt_bytes: Bytes
    #: How many alternatives the command was asked for.
    asked: Count
    stopped_on: StoppedOn | None
    alternatives: tuple[Alternative, ...]

    @model_validator(mode="after")
    def _the_alternatives_are_numbered_in_order(self) -> ConceptSet:
        if [one.index for one in self.alternatives] != list(range(1, len(self.alternatives) + 1)):
            msg = "the alternatives are numbered from 1 in the order their calls were made"
            raise ValueError(msg)
        if len(self.alternatives) > self.asked.value:
            msg = "a set holds no more alternatives than it was asked for"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _each_differs_only_from_validated_ones(self) -> ConceptSet:
        proposed = {one.index for one in self.alternatives if one.status == "proposed"}
        for one in self.alternatives:
            if not set(one.differs_from) <= proposed:
                msg = "an alternative is asked to differ only from alternatives that validated"
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _each_stream_lies_in_its_own_folder(self) -> ConceptSet:
        for one in self.alternatives:
            parts = PurePosixPath(one.stream.path).parts
            if parts[:2] != (ALTERNATIVES_DIR, f"{one.index:02d}"):
                msg = "an alternative's stream lies in its own folder beneath the set's"
                raise ValueError(msg)
        return self


def read_set(folder: Path) -> ConceptSet:
    """The set recorded in ``folder``, read whole and held to the schema.

    Raises:
        OSError: the folder holds no record that can be read.
        pydantic.ValidationError: the record is not one this schema's version wrote: a field
            it does not know, a field missing, another version.
    """
    return ConceptSet.model_validate_json((folder / RECORD_NAME).read_bytes())


def set_bytes(record: ConceptSet) -> bytes:
    """The record as it is written: indented JSON, its keys in the schema's order, one newline."""
    return (record.model_dump_json(indent=1) + "\n").encode()
