"""Make one set of concept alternatives: N decomposition calls, each judged as a run's plan is.

Every call goes through the run's own decomposition call, unchanged, and is judged by the run's
own plan validator inside it. Each call is sent the prompt a run's first call is sent for the
brief and the parameters, byte for byte, and after it one sentence written here, which names the
architectures of the earlier validated alternatives and asks for one that differs from each. The
first call, and any call with no validated alternative before it, is sent the run's prompt and
nothing more.

The added sentence is built only from names the validator already held to their patterns: module
names, the run's role names and interface node ids. No specification text and nothing else a
model wrote reaches a later prompt.

An answer the validator refuses is recorded as failed and left so: the call is not made again,
not even the once a run makes it after a schema refusal, since a second try is a repair. Exactly
one call is spent per alternative asked for, unless the set stops first.

Each call's stream is scanned for the canaries of the run's held-out tier and of the reviewers'
material, by the scan every session's stream gets, and so is the added sentence before it is
sent. A hit stops the set: nothing the call answered is recorded and no further call is spent.
So does the account's usage limit. The record is written after every call, whole, by rename.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from physgate.concepts.record import (
    ALTERNATIVES_DIR,
    RECORD_NAME,
    Alternative,
    Bytes,
    CanaryFinding,
    ConceptSet,
    Cost,
    CostNotReported,
    CostReported,
    Count,
    Coverage,
    CoverageNotShown,
    CoverageShown,
    Facts,
    Failed,
    InterfaceFact,
    Proposed,
    RequirementCoverage,
    StoppedOn,
    StreamPlace,
    Tokens,
    TokenUsage,
    set_bytes,
)
from physgate.orchestrator.canaries import CanaryCheck, canary_seen
from physgate.orchestrator.decompose import Outcome, prompt_a_run_sends, read_stream
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.plan import IntegratedPlan, Plan, plan_sha256
from physgate.orchestrator.protocols import MessageUsage
from physgate.orchestrator.run_config import RunConfig
from physgate.orchestrator.trajectory import seal

#: The stream's name in a call's folder, as the call writes it.
STREAM_NAME = "stdout.jsonl"
#: How the added sentence begins; the earlier alternatives follow, and a full stop.
DIFFER_HEAD = (
    "This plan is one of several alternatives for the same brief: give an architecture, the "
    "division into modules and the interface nodes between them, that differs from each "
    "earlier alternative, named here by its modules with their roles and its interface nodes"
)


class ConceptsError(OrchestratorError):
    """A set of concept alternatives cannot be made as asked."""


class MakeCall(Protocol):
    """The decomposition call with its configuration and credential bound."""

    def __call__(self, brief: str, *, workdir: Path, prompt: str, session_id: str) -> Outcome:
        """Make the call in ``workdir`` as ``session_id``, sent ``prompt``."""
        ...


@dataclass(frozen=True)
class SetRequest:
    """What one set is made from, every part of it explicit."""

    #: The set's folder: absent or empty when the command starts.
    folder: Path
    #: The brief as decoded once from the bytes ``brief_sha256`` names.
    brief: str
    brief_sha256: str
    params_sha256: str
    config: RunConfig
    #: The checkout the planner's library is read from, as a run reads it; ``None`` for none.
    library: Path | None
    count: int
    seed: int
    check: CanaryCheck


def session_id_of(seed: int, set_id: str, index: int) -> str:
    """The session id of the set's call number ``index``: made from the seed, never drawn."""
    digest = hashlib.sha256(f"{seed}:{set_id}:{index}".encode()).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def call_dir(folder: Path, index: int) -> Path:
    """The folder of the set's call number ``index``."""
    return folder / ALTERNATIVES_DIR / f"{index:02d}"


def architecture_of(plan: Plan) -> str:
    """One earlier plan's architecture as the added sentence names it: names only.

    Its modules in the plan's order, each with its role, then its interface nodes' ids in the
    plan's order. Every name is one the validator held to a pattern.
    """
    modules = ", ".join(f"{module.name} ({module.role})" for module in plan.modules)
    interfaces = ", ".join(node.id for node in plan.interface_nodes)
    return f"modules {modules}; interface nodes {interfaces}"


def added_sentence(earlier: Sequence[tuple[int, Plan]]) -> str:
    """The one sentence a call is sent after the run's prompt; empty with no earlier plan.

    ``earlier`` are the validated alternatives before the call, each by its place and plan.
    """
    if not earlier:
        return ""
    named = "; ".join(f"alternative {index}: {architecture_of(plan)}" for index, plan in earlier)
    return f"{DIFFER_HEAD}: {named}."


def prompt_of(base: str, sentence: str) -> str:
    """The prompt a call is sent: the run's prompt, then the added sentence on a line of its own."""
    return base if not sentence else f"{base}\n{sentence}\n"


def _count(value: int) -> Count:
    return Count(value=value, unit="1")


def _tokens(value: int) -> Tokens:
    return Tokens(value=value, unit="token")


def token_usage(usage: Sequence[MessageUsage]) -> TokenUsage:
    """The call's tokens: its messages' usage as the call recorded it, summed field by field."""
    given = sum(line.usage.input_tokens for line in usage)
    written = sum(line.usage.output_tokens for line in usage)
    read = sum(line.usage.cache_read_input_tokens for line in usage)
    created = sum(line.usage.cache_creation_input_tokens for line in usage)
    return TokenUsage(
        input=_tokens(given),
        output=_tokens(written),
        cache_read=_tokens(read),
        cache_creation=_tokens(created),
        total=_tokens(given + written + read + created),
    )


def cost_of(stream: bytes) -> Cost:
    """The cost the call's own result states, read from its stream; never worked out here.

    The binary's result gives the call's cost at list price in US dollars. A stream with no
    result, or a result with no such figure, is recorded as not reported.
    """
    result, _, _ = read_stream(stream.decode("utf-8", errors="replace"))
    stated = (result or {}).get("total_cost_usd")
    if isinstance(stated, bool) or not isinstance(stated, int | float) or not 0 <= stated < 1e9:
        return CostNotReported(state="not_reported")
    return CostReported(state="reported", value=float(stated), unit="USD")


def coverage_of(plan: Plan) -> Coverage:
    """The plan's requirement coverage, where its form allocates system requirements."""
    if not isinstance(plan, IntegratedPlan):
        return CoverageNotShown(state="not_shown", reason="no_integration_role")
    return CoverageShown(
        state="shown",
        requirements=tuple(
            RequirementCoverage(
                requirement=one.requirement,
                contributing=one.contributing,
                modules=tuple(dict.fromkeys(entry.module for entry in one.contributing)),
            )
            for one in plan.system_requirements
        ),
    )


def proposed_of(plan: Plan) -> Proposed:
    """What is recorded of a validated plan: the plan, its digest and the facts read from it."""
    by_role: dict[str, tuple[str, ...]] = {}
    for module in plan.modules:
        by_role[module.role] = (*by_role.get(module.role, ()), module.name)
    consumers = (
        {entry.interface: entry.consumers for entry in plan.interface_consumers}
        if isinstance(plan, IntegratedPlan)
        else None
    )
    interfaces = tuple(
        InterfaceFact(
            id=node.id,
            owner_role=node.owner_role,
            quantities=_count(len(node.quantities)),
            consumers=None if consumers is None else consumers.get(node.id, ()),
        )
        for node in plan.interface_nodes
    )
    coverage = coverage_of(plan)
    shown = coverage.requirements if isinstance(coverage, CoverageShown) else None
    return Proposed(
        plan=plan,
        plan_sha256=plan_sha256(plan),
        modules_by_role=dict(sorted(by_role.items())),
        interfaces=interfaces,
        coverage=coverage,
        facts=Facts(
            modules=_count(len(plan.modules)),
            roles_with_a_module=_count(len(by_role)),
            interfaces=_count(len(interfaces)),
            interface_quantities=_count(sum(one.quantities.value for one in interfaces)),
            system_requirements=None if shown is None else _count(len(shown)),
            contributing_criteria=(
                None if shown is None else _count(sum(len(one.contributing) for one in shown))
            ),
        ),
    )


def _finding(check: CanaryCheck, data: bytes) -> CanaryFinding:
    """What the stream's bytes show, the held-out tier first, as the check's own order is."""
    if canary_seen(data, check.held_out) is not None:
        return "held_out"
    if canary_seen(data, check.review_material) is not None:
        return "review_material"
    return "none_seen"


def _write(folder: Path, record: ConceptSet) -> None:
    """Write the record whole: beside its place first, then renamed into it."""
    part = folder / f".{RECORD_NAME}.part"
    with part.open("wb") as handle:
        handle.write(set_bytes(record))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(part, folder / RECORD_NAME)


def open_folder(folder: Path) -> None:
    """Make the set's folder, refused unless it is absent or empty: a set is written once.

    Raises:
        ConceptsError: the folder holds something already, or is no folder.
    """
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        msg = "the set's folder is named by a path that is a link or a file"
        raise ConceptsError(msg)
    if folder.is_dir() and any(folder.iterdir()):
        msg = "the set's folder holds something already; a set is written once, into a fresh one"
        raise ConceptsError(msg)
    folder.mkdir(parents=True, exist_ok=True)


def _one(
    request: SetRequest, make_call: MakeCall, index: int, base: str, sentence: str, named: list[int]
) -> Alternative:
    """Make the set's call number ``index`` and read what it left into its record."""
    workdir = call_dir(request.folder, index)
    outcome = make_call(
        request.brief,
        workdir=workdir,
        prompt=prompt_of(base, sentence),
        session_id=session_id_of(request.seed, request.folder.name, index),
    )
    if outcome.stream_seal is None or outcome.prompt_sha256 is None or outcome.prompt_bytes is None:
        msg = "the call returned without the seal of its stream or the digest of its prompt"
        raise ConceptsError(msg, alternative=str(index))
    data = (workdir / STREAM_NAME).read_bytes()
    if seal(data) != outcome.stream_seal:
        msg = "the call's stream is not the bytes the call sealed"
        raise ConceptsError(msg, alternative=str(index))
    finding = _finding(request.check, data)
    plan = outcome.plan if outcome.ok and finding == "none_seen" else None
    failed = finding == "none_seen" and plan is None
    return Alternative(
        index=index,
        session_id=outcome.session_id,
        status="withheld" if finding != "none_seen" else "failed" if failed else "proposed",
        prompt_sha256=outcome.prompt_sha256,
        prompt_bytes=Bytes(value=outcome.prompt_bytes, unit="byte"),
        added_sentence=sentence,
        differs_from=tuple(named),
        answered_by=outcome.model,
        turns=_count(outcome.num_turns),
        tokens=token_usage(outcome.usage),
        cost=cost_of(data),
        stream=StreamPlace(
            path=f"{ALTERNATIVES_DIR}/{index:02d}/{STREAM_NAME}", seal=outcome.stream_seal
        ),
        canary=finding,
        proposed=None if plan is None else proposed_of(plan),
        failed=(
            Failed(cause=outcome.cause or "no_structured_output", detail=outcome.detail)
            if failed
            else None
        ),
    )


def propose(request: SetRequest, make_call: MakeCall) -> ConceptSet:
    """Make the set: up to ``request.count`` calls, the record written after each; the record.

    The folder is one :func:`open_folder` made. The run's prompt is built once, before any
    call, and refused as a run's is where the planner's library cannot be read.

    A set never researches: its prompt is the one a run sends that does not, asking for no
    named parts, as its calls send the schema and read the answer of such a run.

    Raises:
        LibraryRefusedError: the planner's library is missing, a link, empty or over the ceiling.
        OrchestratorError: a call raised it; the record holds every call made before it.
    """
    config = request.config
    base = prompt_a_run_sends(
        request.brief,
        sorted(config.models.roles),
        parts=config.parts_on_hand == "on",
        research=False,
        skills=config.skills,
        library=request.library,
        token_ceiling=config.token_ceiling,
    )
    sent = base.encode("utf-8")
    made: list[Alternative] = []
    validated: list[tuple[int, Plan]] = []
    stopped: StoppedOn | None = None

    def record() -> ConceptSet:
        return ConceptSet(
            schema_version=1,
            kind="concept_alternatives",
            set_id=request.folder.name,
            brief_sha256=request.brief_sha256,
            params_sha256=request.params_sha256,
            model=config.models.decomposition,
            roles=tuple(sorted(config.models.roles)),
            parts=config.parts_on_hand == "on",
            seed=request.seed,
            claude_version=config.claude_version,
            harness=config.harness,
            run_prompt_sha256=hashlib.sha256(sent).hexdigest(),
            run_prompt_bytes=Bytes(value=len(sent), unit="byte"),
            asked=_count(request.count),
            stopped_on=stopped,
            alternatives=tuple(made),
        )

    for index in range(1, request.count + 1):
        sentence = added_sentence(validated)
        if request.check.seen(sentence) is not None:
            # Held to the canaries before it is sent, as a re-plan's findings are.
            stopped = "canary_seen"
            break
        one = _one(request, make_call, index, base, sentence, [at for at, _ in validated])
        made.append(one)
        if one.status == "withheld":
            stopped = "canary_seen"
        elif one.failed is not None and one.failed.cause == "usage_limit":
            stopped = "usage_limit"
        elif one.proposed is not None:
            validated.append((index, one.proposed.plan))
        _write(request.folder, record())
        if stopped is not None:
            break
    final = record()
    _write(request.folder, final)
    return final
