"""The two arms held equal: the raw arm's record against the harness run's, both read from disk.

The comparison is fair only if the raw arm differs from the harness arm in the harness
alone. So nothing here takes a pin from the caller: the harness run's configuration, event
log and role sessions' generated settings are read from its run directory, and the raw
arm's record, stream and generated settings from its own. Every difference is named.

**Nothing passes unclassed.** Every field of the harness run's recorded configuration is in
:data:`RUN_FIELDS` with how it bears on the raw arm, and every pin the raw arm records is
in :data:`RAW_PINS`. A field or a pin added later without a decision here is itself named
as a difference, so a new switch of the harness (an advisor, a tool environment) cannot be
compared as equal by being overlooked.

**The harness run must be one a baseline may be held to:** a run that is not reportable,
or whose checkout was not clean, is named as a difference whatever the raw arm did. The
fields recorded and not compared are listed in :data:`RUN_FIELDS`, each with its reason.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import BaseModel, ValidationError

from physgate.evaluation.observe.compare import normal_tool_environment
from physgate.evaluation.per_role.arms.raw import canaries_sha256, raw_bound_values
from physgate.evaluation.per_role.exceptions import PerRoleError
from physgate.evaluation.tiers.issued import given_the_brief_alone, issued_sha256
from physgate.evaluation.tiers.task import Task
from physgate.hooks.settings import CONFIG_NAME
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.dispatch import read_captured
from physgate.orchestrator.events import (
    Event,
    LeftoverRead,
    SessionEnded,
    SessionSpawned,
    TokensUsed,
    parse_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError
from physgate.orchestrator.managed import answering_models
from physgate.orchestrator.replay import RunState, replay
from physgate.orchestrator.run_config import RunConfig, load_run_config
from physgate.orchestrator.session_ends import open_sessions
from physgate.orchestrator.session_files import FileRefused, read_beneath
from physgate.toolenv.record import ToolEnvironment

#: How each field of a harness run's recorded configuration bears on the raw arm, by its
#: path: every field of a model nested in the configuration has a decision of its own, so a
#: field added inside one (an advisor among the models, a new bound) is named like one
#: added at the top.
#:
#: - ``compared``: the raw arm records the same pin, and it must be equal (a nested field
#:   of a compared model is compared with it);
#: - ``nested``: a model whose fields are each decided by their own path;
#: - ``harness``: a part of the harness the raw arm is measured without;
#: - ``intended``: the raw arm differs on purpose, as its own code says;
#: - ``identity``: names the run, says nothing about how it answered;
#: - ``required``: the harness run must hold it, or it is no arm to compare against, and
#:   the pair is named whatever the raw arm did;
#: - ``not_compared``: recorded by the harness run and not held against the raw arm, each
#:   with its reason beside it.
RunFieldClass = Literal[
    "compared", "nested", "harness", "intended", "identity", "required", "not_compared"
]
RUN_FIELDS: dict[str, RunFieldClass] = {
    "auth": "compared",
    "brief_sha256": "compared",
    "claude_version": "compared",
    "effort": "compared",
    "endpoint": "compared",
    "held_out": "compared",
    # The run roots withheld whole from every session of the run, earlier runs' places: the raw
    # session is given the same, and records them as it ran.
    "withheld_whole": "compared",
    # Compared as digests: the raw arm records its canaries' digest, never the canaries.
    "held_out_canaries": "compared",
    "max_output_tokens": "compared",
    # The model a role session of the task's role is pinned to: the raw arm's ``model``.
    "models": "nested",
    "models.roles": "compared",
    "models.decomposition": "harness",
    "models.reviewers": "harness",
    "network": "compared",
    "os_layer": "compared",
    "os_layer.state": "compared",
    "os_layer.mechanism": "compared",
    "os_layer.claude_version": "compared",
    "os_layer.reason": "compared",
    "os_layer.no_os_protection": "compared",
    "role_python": "compared",
    "role_python.path": "compared",
    "role_python.resolved": "compared",
    "role_python.version": "compared",
    "role_python.prefix": "compared",
    "role_python.distributions": "compared",
    "thinking_display": "compared",
    "gate_mode": "harness",
    "escalation_backend": "harness",
    "queue_decisions": "harness",
    # Whether the plan is reviewed before anything is dispatched; the raw arm has no plan.
    "design_review": "harness",
    # Whether a person is asked which parts they have; the raw arm has no plan to ask about.
    "parts_on_hand": "harness",
    # Whether a paired reviewer may compact its conversation; the raw arm has no reviewer.
    "review_compaction": "harness",
    # Whether the role's work may state an assumption; the raw arm has no reviewer to judge one.
    "assumptions": "harness",
    # Who reviews a role's work, whether a role session is given its skill file, and whether
    # its hooks enforce the design discipline: the raw arm has no reviewer, library or hooks
    # of the harness's.
    "reviewers": "harness",
    "skills": "harness",
    "hooks": "harness",
    # The plan review's own effort and output limit: the raw arm has no plan to review.
    "plan_review_effort": "harness",
    "plan_review_max_output_tokens": "harness",
    # The review's repair resume: the raw arm has no review to resume.
    "review_repair_resumes": "harness",
    # Whether a rejected first sizing pass holds the run for a restart: the raw arm has no plan.
    "sizing_restart": "harness",
    # What an account the totals do not bear out does to the run: the raw arm keeps its own
    # reading of the totals, and records a refusal without halting.
    "accounting_mismatch": "harness",
    # The bound on a review's reading and how it reads earlier sessions: the raw arm has no review.
    "review_input_bound": "harness",
    "review_earlier_sessions": "harness",
    # Whether a role session at its own limit spent its attempt: the raw arm has no attempts. Its
    # session at a limit is its own end, but one the usage limit, a refused credential or a
    # machine fault had ended by its clock, by the raw round's own recorded rule.
    "session_limit_end": "harness",
    # The harness's own limits and its autonomy level: the raw arm has neither.
    "limits": "harness",
    "limits.repair_budget": "harness",
    "limits.module_restarts": "harness",
    "limits.decomposition_retries": "harness",
    "limits.decomposition_retry_on": "harness",
    "limits.plan_scale": "harness",
    "limits.assumptions_per_change": "harness",
    "limits.long_lines": "harness",
    "limits.export_scale": "harness",
    "limits.regeneration_timeout_s": "harness",
    "limits.regeneration_total_s": "harness",
    "limits.regeneration_sets": "harness",
    "limits.tool_answer_tokens": "harness",
    "limits.stall_refusals": "harness",
    "autonomy": "harness",
    # The binary's retries must be equal: retries in the binary hide requests from the raw
    # arm's cap. The turn and wall-clock bounds are compared at the harness's times its
    # repair budget, the raw arm's intended difference (its own module says why, and that
    # it is an assumption).
    "bounds": "compared",
    "bounds.binary_max_retries": "compared",
    # The delays between the loop's own retries of a session the infrastructure ended. The
    # raw session makes no such retry: a trial the machine ended is run once more whole, by
    # the runner, after the harness run's own recorded delay.
    "bounds.infra_retry_delays_s": "not_compared",
    "bounds.session_max_turns": "compared",
    "bounds.session_wall_clock_s": "compared",
    # The hook layer's ceiling on what a session loads always; the raw agent loads nothing
    # always, so its ceiling is set where it never binds.
    "token_ceiling": "intended",
    "run_id": "identity",
    "seed": "identity",
    "target_head": "identity",
    # A reportable run starts from a clean checkout with a commit; a development run's
    # numbers are no baseline's.
    "harness": "required",
    "harness.clean": "required",
    # The record's own schema holds it ``None`` exactly when the checkout is clean, which
    # ``harness.clean`` requires; it has no check of its own to add.
    "harness.uncommitted_sha256": "not_compared",
    # Held against the checkout the raw arm ran from, which its record carries (``harness``).
    "harness.commit": "compared",
    "reportable": "required",
    # An ablation run is never reportable, and a run that is not reportable is named already.
    "ablation": "not_compared",
    # The git the harness's own commands ran; the raw arm runs none of them.
    "git_binary": "not_compared",
    "git_binary.path": "not_compared",
    "git_binary.version": "not_compared",
    # The tier's digests as the harness run recorded them before it started; the raw arm
    # records the roots it withheld (``held_out``), not their digests.
    "held_out_sha256": "not_compared",
    # Measured from ``network`` and ``os_layer``, which are both compared.
    "network_enforced": "not_compared",
    # Whether the run may go on where the OS layer is absent; the layer each arm ran
    # with is compared (``os_layer``), and a reportable run allows no absence.
    "os_layer_absent": "not_compared",
    # Both arms compute and build with the same tools and are offered the same servers: the
    # raw arm is given the tool environment and the tool-server record the harness run
    # recorded, and records both as it ran them. The environment is compared in the normal
    # form two runs are held to (paths relative to the root that holds them, the manifest's
    # digest, the counts, the interpreter's and every tool's version): the same environment
    # at another root is the same environment, since absolute paths are not identity. The
    # server record names no path and is compared whole: the register's digest and the names
    # each profile's sessions are offered.
    "tool_environment": "compared",
    "tool_environment.interpreter": "compared",
    "tool_environment.resolved": "compared",
    "tool_environment.python_version": "compared",
    "tool_environment.prefix": "compared",
    "tool_environment.distributions": "compared",
    "tool_environment.distributions.name": "compared",
    "tool_environment.distributions.version": "compared",
    "tool_environment.native_tools": "compared",
    "tool_environment.native_tools.name": "compared",
    "tool_environment.native_tools.path": "compared",
    "tool_environment.native_tools.resolved": "compared",
    "tool_environment.native_tools.version": "compared",
    "tool_environment.roots": "compared",
    "tool_environment.manifest_digest": "compared",
    "tool_environment.entries": "compared",
    "tool_environment.total_bytes": "compared",
    "tool_servers": "compared",
    "tool_servers.profiles": "compared",
    "tool_servers.max_output_tokens": "compared",
    "tool_servers.register_sha256": "compared",
    # Whether the binary's search tool was denied, which decides whether a server's tools are
    # offered up front or held back behind it. Each arm reads it from the deny lists it was
    # installed from, at its own time: a harness run recorded while the tool was offered is no
    # pair for a raw arm whose sessions were denied it.
    "tool_search": "compared",
    # Whether the sessions' Python wrote bytecode caches. Both arms' sessions are spawned with
    # the same environment builder, and each records what it told its sessions: a harness run
    # whose sessions wrote them is no pair for a raw arm whose sessions wrote none.
    "python_bytecode": "compared",
    # The bytes the harness run executed, by digest and platform build. The raw arm records
    # its binary's version, which is compared, and not the digest of its bytes.
    "binary": "not_compared",
    "binary.sha256": "not_compared",
    "binary.platform": "not_compared",
    # The account the harness run's calls drew on; the raw arm records none.
    "account": "not_compared",
    "account.name": "not_compared",
    "account.token_sha256_prefix": "not_compared",
}

#: Every pin the raw arm's record carries. Each is compared below; one the record lacks,
#: or one it carries that is not here, is named.
RAW_PINS = frozenset(
    {
        "advisor",
        "answer",
        "auth",
        "bounds",
        "brief_sha256",
        "claude_version",
        "effort",
        "endpoint",
        "held_out",
        # The trial's own directory, made new inside the store's work root after the harness
        # run ended, and taken out of the held-out roots for the raw session alone: the
        # harness run has none to hold it against, and ``held_out`` is compared whole.
        "held_out_carved",
        # A baseline round's own directory, made after the harness run ended and withheld from
        # the raw session alone, for the same reason.
        "held_out_also",
        "held_out_canaries_sha256",
        "max_output_tokens",
        # The run roots withheld whole from it, as the harness run recorded them.
        "withheld_whole",
        "model",
        "network",
        "os_layer",
        "python_bytecode",
        "role_python",
        "thinking_display",
        "tool_environment",
        "tool_search",
        "tool_servers",
        # The harness checkout the raw arm ran from, its commit and whether clean: held to the
        # harness run's own (``harness``), so a baseline is held to one commit with its pair.
        "harness",
    }
)

#: What a raw arm's record written before each of these pins existed reads as: the raw arm
#: was given no tool environment and no tool servers then, its settings denied the binary's
#: search tool to no profile, and its session's Python wrote bytecode. Read so, never rewritten.
BEFORE_THE_PIN: dict[str, Any] = {
    "tool_environment": None,
    "tool_servers": None,
    "tool_search": "offered",
    # Its sessions' Python wrote bytecode caches, as every session did before the pin.
    "python_bytecode": "written",
    # Left out of a record whose harness run withheld no root whole, as every one before it.
    "withheld_whole": [],
    # Recorded nowhere before the pin: no checkout this code can be held to.
    "harness": None,
}


def run_field_paths(model: type[BaseModel] = RunConfig, prefix: str = "") -> set[str]:
    """Every field of ``model`` by its path, and every field of every model nested in it.

    A model is nested where a field's type names it: alone, optional, in a union or in a
    container.
    """
    found = set()
    for name, field in model.model_fields.items():
        found.add(prefix + name)
        for inner in _models_in(field.annotation):
            found |= run_field_paths(inner, f"{prefix}{name}.")
    return found


def _models_in(annotation: object) -> list[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    return [model for arg in get_args(annotation) for model in _models_in(arg)]


class ComparisonError(PerRoleError):
    """The two arms cannot be compared from what they recorded."""


#: The steps a run stands at, replayed from its log, once the loop has nothing left to do:
#: every session and every review it started has ended, and each stream was scanned as it did.
ENDED_STEPS = frozenset({"done", "unrun", "halted", "escalated"})


def next_step(events: Sequence[Event]) -> str:
    """What the loop would do next with the run, replayed from its log as the loop replays it.

    Raises:
        CorruptEventLogError: the log does not replay as a run.
    """
    return replay(events).next_step().kind


def harness_total(run_dir: Path) -> int:
    """Every token the harness run spent, each message once: roles, reviewers, decomposition.

    The raw arm's cap is this total, so a total that undercounts makes the baseline quietly
    weaker. It is refused, never returned, when the log cannot show every token:

    - a line was cut off at the log's end;
    - a message's usage was read from a session a killed orchestrator left behind, with no
      result to check it against (``partial``), or such a session was read incomplete;
    - a session was spawned and nothing on the run's records ends it: a role session's end line
      or a leftover's read, a review's verdict, why it has none, or the halt written with its
      tokens, or, for the plan's review, its spawn's record removed (``session_ends``);
    - the log is empty, or the run has not ended: its last step, replayed from the log as
      the loop takes it, is not done, unrun, halted or escalated (``unrun`` is a run that ended
      with a module that never ran). A run killed during a review,
      during its decomposition or between sessions spawned nothing left open, and is
      refused here;
    - the run halted where a resume continues it (the infrastructure's retries ran out, the
      credential was refused, the OS layer would not start, or a person resolved the
      incident it halted on): a resume continues the same attempt and spends more;
    - the run halted on an incident and stands at that halt: what it spent is what the fault
      cost it (a session refused at every call spends until its own bounds end it), which is no
      budget a plain agent's session is held to;
    - the run had no role session: it ended at its decomposition (the call failed, or its plan
      was refused), so what it spent is the call's alone, and a raw session held to it would be
      held to no harness's work on the task.

    Raises:
        ComparisonError: the run's token account is not complete.
    """
    log = run_dir / "events.jsonl"
    data = log.read_bytes()
    if not data:
        msg = "the run's event log is empty; it shows no token the run spent"
        raise ComparisonError(msg, log=str(log))
    if not data.endswith(b"\n"):
        msg = "the run's event log ends in a cut-off line; its last tokens are not counted"
        raise ComparisonError(msg, log=str(log))
    events = parse_events(data, log=str(log))
    for event in events:
        if isinstance(event, TokensUsed) and event.partial:
            msg = "a message's usage in the run is partial; the run's total is a lower bound"
            raise ComparisonError(msg, seq=str(event.seq), attribution=event.attribution)
        if isinstance(event, LeftoverRead) and not event.complete:
            msg = "a session the run read at a resume was incomplete; its tokens are uncounted"
            raise ComparisonError(msg, seq=str(event.seq), session_id=event.session_id)
    # A role session by its end line, a module review by what the loop writes once it is back,
    # the plan's review by its spawn's record beside the decomposition (``session_ends``).
    left = open_sessions(events, run_dir)
    if left:
        msg = "a session of the run was spawned and never ended; its tokens are uncounted"
        raise ComparisonError(msg, sessions=",".join(str(s) for s in left))
    try:
        state = replay(events)
    except CorruptEventLogError as exc:
        msg = "the run's event log does not replay as a run"
        raise ComparisonError(msg, log=str(log), reason=str(exc)) from None
    step = state.next_step().kind
    if step not in ENDED_STEPS:
        msg = "the run has not ended; what it would still have spent is uncounted"
        raise ComparisonError(msg, log=str(log), next_step=step)
    if step == "halted" and state.halt_resumable():
        msg = "the run halted for a resume; what the resume would spend is uncounted"
        raise ComparisonError(msg, log=str(log))
    if halted_on_an_incident(state):
        msg = (
            "the run halted on an incident: what it spent is what the fault cost it, no budget a "
            "plain agent's session is held to, and no raw session is capped at it"
        )
        raise ComparisonError(msg, log=str(log))
    if not _ran_a_role_session(events):
        msg = (
            "the run had no role session (it ended at its decomposition): its spend is no "
            "harness's work on the task, and no raw session is capped at it"
        )
        raise ComparisonError(msg, log=str(log))
    return TokenAccount.from_events(events).total().total()


def halted_on_an_incident(state: RunState) -> bool:
    """Whether the run stands at a halt on an incident, which no resume has cleared."""
    halt = state.halted
    return state.next_step().kind == "halted" and halt is not None and halt.reason == "incident"


def _ran_a_role_session(events: Sequence[Event]) -> bool:
    """Whether the log records a role session: spawned, ended, read at a resume, or spending.

    A real run's role session is spawned before anything else of it is written; a log made over
    stand-in sessions that report no spawn records their ends and their tokens without one.
    """
    return any(
        isinstance(e, SessionSpawned | SessionEnded | LeftoverRead)
        or (isinstance(e, TokensUsed) and e.attribution.startswith("session:"))
        for e in events
    )


#: The most a generated session configuration or a raw arm's record is read to: far past what
#: the installer or the arm writes.
MAX_RECORD_BYTES = 1 << 20


def _read(anchor: Path, names: tuple[str, ...]) -> bytes:
    """A file a session could have reached, as the harness reads every one (``read_beneath``).

    Raises:
        OSError: the file is absent, not a regular file of its own, or larger than the bound.
    """
    try:
        return read_beneath(anchor, names, limit=MAX_RECORD_BYTES)
    except FileRefused as refused:
        raise OSError(str(refused)) from None


def _tools(anchor: Path, names: tuple[str, ...]) -> tuple[str, str | None, list[str]]:
    """A generated session configuration's profile, role and tool list, as it was installed.

    The file is ``anchor/names...``, read from the harness's own ``anchor`` with no link
    followed below it (:func:`_read`).

    Raises:
        ComparisonError: the file cannot be read, or does not have the installer's shape.
    """
    config_file = anchor.joinpath(*names)
    try:
        config = json.loads(_read(anchor, names))
        profile, role, tools = config["profile"], config["role"], config["tools_allowed"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        msg = "a session's generated configuration could not be read"
        raise ComparisonError(msg, file=str(config_file), error=repr(exc)) from None
    if not (
        isinstance(profile, str)
        and (role is None or isinstance(role, str))
        and isinstance(tools, list)
        and all(isinstance(t, str) for t in tools)
    ):
        msg = "a session's generated configuration does not have the installer's shape"
        raise ComparisonError(msg, file=str(config_file))
    return profile, role, sorted(tools)


def _harness_tools(run_dir: Path, role: str) -> list[list[str]]:
    """The tool list of every role session of ``role`` the run installed, one per session."""
    lists = []
    sessions = run_dir / "sessions"
    for config_file in sorted(sessions.glob(f"*/session/{CONFIG_NAME}")):
        names = (config_file.parent.parent.name, "session", CONFIG_NAME)
        profile, session_role, tools = _tools(sessions, names)
        if profile == "role" and session_role == role:
            lists.append(tools)
    return lists


def _expected(config: RunConfig, role: str, task: Task) -> dict[str, Any]:
    """Each raw pin as the harness run recorded it."""
    return {
        # No session of either arm is given an advisor today, and no run records one. The
        # field census names the run field that will record it until it is compared here.
        "advisor": None,
        "answer": task.answer.model_dump(mode="json"),
        "auth": config.auth,
        # Every bound the run recorded, each as the raw session runs it.
        "bounds": raw_bound_values(config.bounds),
        "brief_sha256": config.brief_sha256,
        "claude_version": config.claude_version,
        "effort": config.effort,
        "endpoint": config.endpoint,
        "held_out": sorted(config.held_out),
        "held_out_canaries_sha256": canaries_sha256(config.held_out_canaries),
        "max_output_tokens": config.max_output_tokens,
        "model": config.models.roles.get(role),
        "network": config.network,
        "os_layer": None if config.os_layer is None else config.os_layer.model_dump(mode="json"),
        "python_bytecode": config.python_bytecode,
        "role_python": (
            None if config.role_python is None else config.role_python.model_dump(mode="json")
        ),
        "thinking_display": config.thinking_display,
        "tool_environment": (
            None
            if config.tool_environment is None
            else config.tool_environment.model_dump(mode="json")
        ),
        "tool_servers": (
            None if config.tool_servers is None else config.tool_servers.model_dump(mode="json")
        ),
        "tool_search": config.tool_search,
        "withheld_whole": sorted(config.withheld_whole),
    }


def _same(name: str, want: Any, got: Any) -> bool:  # noqa: ANN401 - each pin's own type
    """Whether the raw arm's pin ``got`` is the harness run's ``want``.

    A tool environment is held to the form two runs are (:func:`normal_tool_environment`); a
    raw record that does not read as an environment is no environment the harness ran.
    """
    if name != "tool_environment" or want is None or got is None:
        return bool(want == got)
    try:
        theirs = ToolEnvironment.model_validate_json(json.dumps(got))
    except (ValidationError, TypeError, ValueError):
        return False
    mine = ToolEnvironment.model_validate_json(json.dumps(want))
    return normal_tool_environment(mine) == normal_tool_environment(theirs)


def _held(name: str, value: Any) -> Any:  # noqa: ANN401 - a pin as either arm recorded it
    """A pin as it is held equal: without the nested fields its run field's decision leaves out.

    A nested field classed otherwise than ``compared`` (the retry delays) is dropped from both
    sides; one no decision names is kept, so it still shows as a difference.
    """
    if not isinstance(value, dict):
        return value
    return {
        key: inner
        for key, inner in value.items()
        if RUN_FIELDS.get(f"{name}.{key}", "compared") == "compared"
    }


def differences(
    run_dir: Path,
    raw_dir: Path,
    *,
    role: str,
    task: Task,
    record_dir: Path | None = None,
    cap: int | None = None,
) -> list[str]:
    """Each way the raw arm differs from the harness run on ``task`` but the harness itself.

    ``run_dir`` is the harness run's directory; ``raw_dir`` is where the raw arm ran on
    the same task and trial (its stream and its generated settings, and its ``raw.json`` unless
    ``record_dir`` names the directory the harness wrote that in). ``cap`` is the cap the raw
    arm was to run under, where the round took it by its rule (:mod:`.baseline.caps`); left
    out, it is the harness run's own total.
    An empty list is the only fair pair.

    Raises:
        ComparisonError: either arm's records cannot be read, or the harness run's token
            account is not complete (:func:`harness_total`).
    """
    config = load_run_config(run_dir / "run.json")
    kept = raw_dir if record_dir is None else record_dir
    try:
        record: dict[str, Any] = json.loads(_read(kept.parent, (kept.name, "raw.json")))
        pins: dict[str, Any] = {**BEFORE_THE_PIN, **record["pins"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        msg = "the raw arm's record could not be read"
        raise ComparisonError(msg, raw_dir=str(raw_dir), error=repr(exc)) from None
    found = [
        f"run.json field {name!r}: no decision says how it bears on the raw arm"
        for name in sorted(run_field_paths(RunConfig) - set(RUN_FIELDS))
    ]
    found += [
        f"{name}: the raw arm recorded a pin no comparison knows"
        for name in sorted(set(pins) - RAW_PINS)
    ]
    found += [
        f"{name}: the raw arm's record does not carry this pin"
        for name in sorted(RAW_PINS - set(pins))
    ]
    found += [
        f"{name}: the harness ran with {want!r}, the raw arm with {pins[name]!r}"
        for name, want in _expected(config, role, task).items()
        if name in pins and not _same(name, _held(name, want), _held(name, pins[name]))
    ]
    if not config.reportable:
        found.append("reportable: the harness run is not reportable; no baseline is held to it")
    if config.ablation:
        found.append("ablation: the harness run is an ablation run; no baseline is held to it")
    if not config.harness.clean:
        found.append("harness: the harness run's checkout was not clean")
    checkout = {"commit": config.harness.commit, "clean": config.harness.clean}
    if pins["harness"] != checkout:
        found.append(
            f"harness: the harness ran from {checkout!r}, the raw arm from {pins['harness']!r}"
        )
    if given_the_brief_alone(config.brief_sha256, [task]):
        found.append("brief: the harness run was given this task's brief without its values")
    elif issued_sha256(task) != config.brief_sha256:
        found.append("brief: the harness run was not given this task's brief")
    if record.get("task") != task.id:
        found.append(f"task: the raw arm's record is of {record.get('task')!r}, not {task.id!r}")
    # The model that answered, read from the stream itself: an endpoint that answers as
    # another model is caught here whatever the record and the configuration say. Read as the
    # record reads it: the binary's own messages (an error's notice) are no model's, and a
    # session no model answered is named as one answered by any model but the pinned one is.
    pinned = config.models.roles.get(role)
    answered = answering_models(read_captured(raw_dir / "session" / "stdout.jsonl").answered)
    if answered != [pinned]:
        found.append(
            f"answered_by: the harness pinned {pinned!r}, the raw arm was answered by {answered!r}"
        )
    raw_profile, _, raw_tools = _tools(
        raw_dir.parent, (raw_dir.name, "session", "session", CONFIG_NAME)
    )
    if raw_profile != "baseline":
        found.append(f"profile: the raw arm was installed as {raw_profile!r}, not 'baseline'")
    harness_lists = _harness_tools(run_dir, role)
    if not harness_lists:
        found.append(f"tools: no {role} session of the harness run left its installed tool list")
    elif any(tools != harness_lists[0] for tools in harness_lists):
        found.append(f"tools: the harness run's {role} sessions were given different tools")
    elif raw_tools != harness_lists[0]:
        found.append(
            f"tools: the harness ran with {harness_lists[0]!r}, the raw arm with {raw_tools!r}"
        )
    total = harness_total(run_dir) if cap is None else cap
    if record.get("cap") != total:
        found.append(
            f"cap: the harness spent {total} tokens, the raw arm was capped at {record.get('cap')}"
        )
    return found
