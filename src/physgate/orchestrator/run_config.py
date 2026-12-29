"""A run's configuration: every input that decides what the run does, written once.

Nothing here has a default. A seed, a model string, a bound or the gate mode read
from a default inside a function is an input nobody chose and nobody recorded, so
a run that lacks one does not start. The file is written once, before the first
action, and a resumed run refuses to continue under a configuration that is not
byte-for-byte the recorded one (ARCH-145: any run is reproducible from its
recorded configuration).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

import physgate
from physgate.flags import (
    Assumptions,
    DesignReview,
    Hooks,
    OsLayerAbsent,
    PartsOnHand,
    QueueDecisions,
    ReviewCompaction,
    Reviewers,
    Skills,
    replans,
)
from physgate.orchestrator.binaries import ClaudeBinary
from physgate.orchestrator.budget import MAX_MODULE_RESTARTS, MAX_REPAIR_BUDGET
from physgate.orchestrator.common import (
    AuthMode,
    GateMode,
    ModelString,
    NonEmptyStr,
    first_problem,
    model_named,
)
from physgate.orchestrator.credentials import Credential, fingerprint
from physgate.orchestrator.escalation import REGISTER, BackendName
from physgate.orchestrator.exceptions import EscalationBackendError, GitError, RunConfigError
from physgate.orchestrator.git import GitBinary, git
from physgate.orchestrator.plan import set_plan_scale
from physgate.orchestrator.role_python import RolePython
from physgate.oslayer.probe import Absent, OsLayerState, Present
from physgate.toolenv.record import ToolEnvironment

if TYPE_CHECKING:
    from physgate.orchestrator.events import Event


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


#: The key of the design reviewer among the reviewer pins: it reviews the plan, not a role's work,
#: and no role may take its name.
DESIGN_REVIEWER = "design"


class ModelStrings(_Frozen):
    """Every model a run may call, by what calls it."""

    decomposition: ModelString
    roles: dict[NonEmptyStr, ModelString]
    reviewers: dict[NonEmptyStr, ModelString]

    @property
    def design_reviewer(self) -> str | None:
        """The model the design reviewer is pinned to, or ``None`` for a run that pins none."""
        return self.reviewers.get(DESIGN_REVIEWER)

    @model_validator(mode="after")
    def _the_design_reviewer_is_not_the_decomposition_s_model(self) -> ModelStrings:
        # The design reviewer judges the plan, so the decomposition is its implementer:
        # a judge on the model it judges is the self-preference reviewers are paired on
        # another model to avoid (ARCH-060). Refused here, before any call is made.
        if self.design_reviewer is not None and model_named(self.design_reviewer) == model_named(
            self.decomposition
        ):
            msg = "the design reviewer may not run on the decomposition's model"
            raise ValueError(msg)
        return self


class RunBounds(_Frozen):
    """The limits a session runs under. Required, like the seed; none has a default.

    Values proposed when the orchestrator was designed: on the scripted endpoint
    0 retries, 120 s, 20 turns and no infrastructure retries; for a real model 0
    retries, 1800 s, 150 turns and delays of 60 s then 300 s. The retry count of
    0 is measured (the binary's own retries hid requests from the count and held
    one session open for minutes). **The real-model wall clock, turn limit and
    retry delays are judgement** until a real run's recorded durations replace
    them. An experiment that reads these numbers freezes its own values.
    """

    binary_max_retries: Annotated[int, Field(ge=0)]
    session_wall_clock_s: Annotated[float, Field(gt=0)]
    session_max_turns: Annotated[int, Field(ge=1)]
    infra_retry_delays_s: tuple[Annotated[float, Field(ge=0)], ...]


#: The endpoint the run's model calls go to: ``default`` for the binary's own, or
#: an http(s) URL with no credentials, query or fragment in it.
Endpoint = Annotated[
    str, StringConstraints(pattern=r"^(default|https?://[^/?#@\s]+(/[^?#@\s]*)?)$")
]


#: An http(s) URL, taken apart without a network library (the orchestrator imports
#: none): scheme, optional userinfo (dropped), host, optional port, optional path,
#: then anything from ``?`` or ``#`` on (dropped).
_URL = re.compile(
    r"^(?P<scheme>https?)://(?:[^@/?#]*@)?"
    r"(?P<host>\[[0-9A-Fa-f:.]+\]|[^:/?#@\[\]\s]+)"
    r"(?::(?P<port>[0-9]{1,5}))?(?P<path>/[^?#\s]*)?(?:[?#]\S*)?$",
    re.IGNORECASE,
)


def endpoint_of(base_url: str | None) -> str:
    """The endpoint a run records for ``ANTHROPIC_BASE_URL``: never the secret, always the place.

    Which provider answered (the default, a proxy, the scripted local endpoint)
    decides what a run's numbers mean, so it is recorded like a model string.
    Userinfo, query and fragment are dropped, since a key can travel in any of
    them; an unset or empty value is ``default``.

    Raises:
        RunConfigError: the value is not an http(s) URL with a host.
    """
    if not base_url:
        return "default"
    found = _URL.fullmatch(base_url)
    if not found:
        msg = "ANTHROPIC_BASE_URL is not an http(s) URL with a host"
        raise RunConfigError(msg)
    port = f":{found['port']}" if found["port"] else ""
    path = (found["path"] or "").rstrip("/")
    return f"{found['scheme'].lower()}://{found['host'].lower()}{port}{path}"


def require_endpoint(config: RunConfig, base_url: str | None) -> None:
    """Refuse to drive a run against an endpoint other than the one it recorded.

    Raises:
        RunConfigError: the endpoint differs, or the value is not a URL.
    """
    now = endpoint_of(base_url)
    if now != config.endpoint:
        msg = "the endpoint differs from the one this run recorded"
        raise RunConfigError(msg, recorded=config.endpoint, now=now)


Sha1 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
#: An absolute path, as a run parameter names one.
AbsolutePath = Annotated[str, StringConstraints(pattern=r"^/.+")]
#: A held-out task's canary: 32 hexadecimal characters that reveal nothing about the task.
Canary = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
#: Whether role sessions' shell commands may reach the network.
Network = Literal["open", "none"]


def network_enforced(network: str, layer: Present | Absent) -> bool | None:
    """For ``none``: whether the OS layer ``layer`` describes can enforce it. ``None`` otherwise.

    Only the OS layer refuses a shell remote hosts; where it is absent, ``none`` is recorded as
    not enforceable here, never dropped silently.
    """
    return isinstance(layer, Present) if network == "none" else None


def os_layer_refusal(config: RunConfig, layer: Present | Absent | None) -> str | None:
    """Why ``config``'s role sessions may not run where the OS layer is ``layer``, or ``None``.

    The one check, asked at a new run's configuration and again at every run and resume with
    the layer measured there (``None``: not recorded, which is refused like absent, so a missing
    check never reads as a present layer). Without the layer a role session's shell is bounded
    by the text hooks alone, and with it the outbox, the held-out tier and the answer keys. A run
    that acts on queue decisions is refused whatever it allows: only the layer keeps a session's
    own shell from the decisions file (ARCH-133). Any other run is refused unless its parameters
    allow the absence, for development (ARCH-091).
    """
    if isinstance(layer, Present):
        return None
    found = "not recorded" if layer is None else f"absent: {layer.reason}"
    if config.queue_decisions == "act":
        return f"a run that acts on queue decisions runs only inside the OS layer, here {found}"
    if config.os_layer_absent == "refuse":
        return (
            "a run runs only inside the OS layer unless its parameters allow the layer's absence "
            f"(os_layer_absent: allow, for development only), here {found}"
        )
    return None


#: The effort levels the pinned binary's ``--effort`` accepts. The binary sends
#: the level it resolves in every request (``output_config.effort``); left
#: unset it takes a default from a model catalog that can change without the
#: binary's version changing, so a run names its level and passes it.
Effort = Literal["low", "medium", "high", "xhigh", "max"]


class RunAccount(_Frozen):
    """The account a run's model calls draw on: the name the run gives it, and a fingerprint.

    Runs may be spread over several accounts, each with its own usage limits. The name is the
    run's parameter; the fingerprint is measured from the credential the run was configured
    with, so a run resumed on another account's credential is refused rather than continued on
    limits it never recorded.
    """

    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
    token_sha256_prefix: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{12}$")]


class HarnessState(_Frozen):
    """The source checkout the orchestrator ran from, as it was when the run was recorded.

    A number is only as reproducible as the code that produced it: the commit, whether
    the tree held anything uncommitted, and a digest of what it held. ``commit`` is
    ``None`` only when there is no git checkout at all, which is never clean.
    """

    commit: Sha1 | None
    clean: bool
    #: A digest of the uncommitted changes (the diff against the commit and every
    #: untracked file not ignored, by path and content); ``None`` on a clean tree.
    uncommitted_sha256: Sha256 | None

    @model_validator(mode="after")
    def _clean_means_nothing_uncommitted(self) -> HarnessState:
        if self.commit is None and (self.clean or self.uncommitted_sha256 is not None):
            msg = "a harness with no checkout is recorded as not clean, with no digest"
            raise ValueError(msg)
        if self.commit is not None and self.clean != (self.uncommitted_sha256 is None):
            msg = "a clean tree has no uncommitted digest, and a dirty one has one"
            raise ValueError(msg)
        return self


#: The patch a dirty checkout's digest is taken over has no colour, the ``a/`` and ``b/`` path
#: prefixes and no external diff or textconv program, whatever the checkout's own config says
#: about those (other diff settings, such as the context lines, still apply). On a checkout that
#: sets none of them the patch is byte for byte git's default, so recorded digests are unchanged.
_CHECKOUT_DIFF_FLAGS = (
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--src-prefix=a/",
    "--dst-prefix=b/",
)


def harness_root() -> Path | None:
    """The source checkout this orchestrator runs from, or ``None`` if it runs from none.

    Read from where the running package itself lives, so it names the checkout whose
    gate, curated library and experiments this run is judged by.
    """
    root = Path(physgate.__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").exists() else None


def harness_state(root: Path | None) -> HarnessState:
    """What the checkout at ``root`` is now: its commit, and anything not committed.

    ``root`` is ``None`` when the orchestrator does not run from a source checkout.

    Raises:
        RunConfigError: git failed on a checkout that exists.
    """
    try:
        inside = root is not None and git(root, "rev-parse", "--is-inside-work-tree", check=False)
    except OSError as exc:  # no git on this machine: the checkout cannot be read at all
        msg = "git is not available to read the harness checkout"
        raise RunConfigError(msg, root=str(root), reason=str(exc)) from None
    if root is None or not inside:
        return HarnessState(commit=None, clean=False, uncommitted_sha256=None)
    try:
        commit = git(root, "rev-parse", "HEAD").strip()
        diff = git(root, "diff", "--binary", *_CHECKOUT_DIFF_FLAGS, "HEAD")
        untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    except GitError as exc:
        msg = "the harness checkout could not be read"
        raise RunConfigError(msg, root=str(root), reason=str(exc)) from None
    digest = hashlib.sha256(diff.encode())
    files = sorted(name for name in untracked if name)
    for name in files:
        digest.update(b"\0" + name.encode() + b"\0")
        digest.update(hashlib.sha256((root / name).read_bytes()).digest())
    clean = not diff and not files
    return HarnessState(
        commit=commit, clean=clean, uncommitted_sha256=None if clean else digest.hexdigest()
    )


#: How a role session's reasoning appears in its trajectory (``--thinking-display``).
ThinkingDisplay = Literal["summarized", "omitted"]


class ToolServers(_Frozen):
    """The tool servers a run's sessions are offered, as the register named them at the start."""

    #: The servers each profile's sessions are offered, by their names in the register: the
    #: role profile's (every role, sizing and integration among them) and the raw agent's.
    profiles: dict[Literal["role", "baseline"], tuple[str, ...]]
    #: The most one answer of a server may hold, in tokens, as every session is told
    #: (``MAX_MCP_OUTPUT_TOKENS``). Left unset, a remote flag of the binary could move it.
    max_output_tokens: int = Field(gt=0)
    #: The register's digest: every tool, argument and launch the run was configured with.
    register_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


#: What a run recorded before each of these fields existed reads as, and what a run at that
#: value leaves out of its recorded form, so every earlier run's digest still names it.
BEFORE_THE_SWITCH: dict[str, str | bool] = {
    "reviewers": "paired",
    "skills": "on",
    "hooks": "on",
    "ablation": False,
}

#: The plan review's own bounds: each ``None`` for the run's own value, which is what a parameters
#: file that names none and a run recorded before the fields existed read as, and what a run at
#: that value leaves out of its recorded form, so every earlier digest still names it.
PLAN_REVIEW_RUN_WIDE: tuple[str, ...] = ("plan_review_effort", "plan_review_max_output_tokens")


def plan_review_bounds_named(params: Mapping[str, object]) -> dict[str, object]:
    """``params`` with each plan-review bound it does not name set to the run's own (``None``).

    The one place a new run's parameters are read as leaving the plan review's bounds the run's;
    any value a file does name is left for the configuration's validation to judge.
    """
    return {**dict.fromkeys(PLAN_REVIEW_RUN_WIDE), **params}


#: The most times a run may have one review resumed after its verdict was refused.
MAX_REVIEW_REPAIR_RESUMES = 3

#: How many times a review whose verdict was refused is resumed, the same session told why:
#: ``None`` for none, which a parameters file that names none and a run recorded before the field
#: existed read as, and what a run at that value leaves out of its recorded form.
REVIEW_REPAIR_RESUMES = "review_repair_resumes"


def review_repairs_named(params: Mapping[str, object]) -> dict[str, object]:
    """``params`` with the review's repair resumes set to none (``None``) where it names none.

    Any value a file does name is left for the configuration's validation to judge.
    """
    return {REVIEW_REPAIR_RESUMES: None, **params}


#: Whether a rejected first sizing pass holds every later dispatch so a person may restart it:
#: ``hold``, or ``None`` for today's rule, which a parameters file that names none and a run
#: recorded before the field existed read as, and what a run at that value leaves out of its
#: recorded form.
SIZING_RESTART = "sizing_restart"


def sizing_restart_named(params: Mapping[str, object]) -> dict[str, object]:
    """``params`` with the sizing hold set to none (``None``) where it names none.

    Any value a file does name is left for the configuration's validation to judge.
    """
    return {SIZING_RESTART: None, **params}


#: What a session's account the binary's totals do not bear out does to the run: ``halt``, an
#: incident a person resolves at a terminal, or ``record``, a line with the figures and the
#: difference counted as its own token line, and the run goes on. ``halt`` is what a parameters
#: file that names none and a run recorded before the field existed read as, and what a run at
#: that value leaves out of its recorded form.
ACCOUNTING_MISMATCH = "accounting_mismatch"
#: The most a review's required reading may be, in estimated tokens, before its session is
#: spawned: ``None`` for no bound. A parameters file that names none and a run recorded before
#: the field existed read as ``None``, which a run leaves out of its recorded form.
REVIEW_INPUT_BOUND = "review_input_bound"
#: How a review requires the earlier sessions of an attempt that a session ended for
#: infrastructure: ``markers``, each earlier session shown whole and required only as the scan's
#: marker excerpts, the last session in full; or ``None``, every session required in full. A
#: parameters file that names none and a run recorded before the field existed read as ``None``,
#: which a run leaves out of its recorded form.
REVIEW_EARLIER_SESSIONS = "review_earlier_sessions"
#: What a role's own attempt session that met its turn limit or its wall clock comes to:
#: ``attempt``, its attempt is spent; or ``None``, it is infrastructure and is run again. A
#: parameters file that names none and a run recorded before the field existed read as ``None``,
#: which a run leaves out of its recorded form.
SESSION_LIMIT_END = "session_limit_end"
#: The one value a run may name for it.
SessionLimitEnd = Literal["attempt"]


def limits_named(params: Mapping[str, object]) -> dict[str, object]:
    """``params`` with the accounting rule, the review's bound and reading, and the limit's end.

    Where a file names none of them: ``halt``, no bound, every session required in full, and a
    session at its limit run again, as every run before the fields existed. Any value a file does
    name is left for the configuration's validation to judge.
    """
    return {
        ACCOUNTING_MISMATCH: "halt",
        REVIEW_INPUT_BOUND: None,
        REVIEW_EARLIER_SESSIONS: None,
        SESSION_LIMIT_END: None,
        **params,
    }


#: The most a run may name for each of the harness's own limits: high enough that a run measures
#: the model's and the machine's limits rather than the harness's (four times the plan's sizes,
#: the exports' caps and a tool server's answer; ten attempts; four restarts; two retries), and
#: still bounded, so every schema that holds a run's records stays finite.
MAX_DECOMPOSITION_RETRIES = 2
MAX_SCALE = 4
MAX_ASSUMPTIONS_PER_CHANGE = 64
MAX_REGENERATION_TIMEOUT_S = 1_800
MAX_REGENERATION_TOTAL_S = 3_600
MAX_REGENERATION_SETS = 16
MAX_TOOL_ANSWER_TOKENS = 100_000
MAX_STALL_REFUSALS = 1_000


class RunLimits(_Frozen):
    """The limits the harness set itself, each a run parameter at the value the code held.

    Every default is the constant a run started before the field existed ran under, so such a
    run, and a run that names none, records nothing here and replays as it did. A run that names
    any records all of them.
    """

    #: Implementation attempts per subtask before the subtask is decided (ARCH-030).
    repair_budget: Annotated[int, Field(ge=1, le=MAX_REPAIR_BUDGET)] = 5
    #: Restarts of one module in one run. ``None`` keeps the earlier rule: two in a run a person
    #: may restart, never in a measured run. A number allows that many, a measured run included,
    #: each restart free to re-plan its module.
    module_restarts: Annotated[int, Field(ge=1, le=MAX_MODULE_RESTARTS)] | None = None
    #: How many times the decomposition's call is made again after a refused answer.
    decomposition_retries: Annotated[int, Field(ge=1, le=MAX_DECOMPOSITION_RETRIES)] = 1
    #: Which refusals are retried: ``schema``, an answer its schema refused, or ``any``, an
    #: answer refused by its schema, by the plan's start check or by the library.
    decomposition_retry_on: Literal["schema", "any"] = "schema"
    #: The plan's sizes (a specification's characters, system requirements, components), as a
    #: multiple of the code's.
    plan_scale: Annotated[int, Field(ge=1, le=MAX_SCALE)] = 1
    #: The most assumptions one attempt may state.
    assumptions_per_change: Annotated[int, Field(ge=1, le=MAX_ASSUMPTIONS_PER_CHANGE)] = 16
    #: A committed line longer than a review packet's part: ``refuse`` the attempt, or ``split``
    #: it for display across the part's lines, the file unchanged.
    long_lines: Literal["refuse", "split"] = "refuse"
    #: The exports' byte and file caps, as a multiple of the code's.
    export_scale: Annotated[int, Field(ge=1, le=MAX_SCALE)] = 1
    #: The most seconds one regeneration of an export set may be given.
    regeneration_timeout_s: Annotated[int, Field(ge=1, le=MAX_REGENERATION_TIMEOUT_S)] = 600
    #: The seconds all of one change check's regenerations share.
    regeneration_total_s: Annotated[int, Field(ge=1, le=MAX_REGENERATION_TOTAL_S)] = 900
    #: The most export sets one change check makes again.
    regeneration_sets: Annotated[int, Field(ge=1, le=MAX_REGENERATION_SETS)] = 8
    #: The most one answer of a tool server may hold, in tokens (``MAX_MCP_OUTPUT_TOKENS``).
    tool_answer_tokens: Annotated[int, Field(ge=1, le=MAX_TOOL_ANSWER_TOKENS)] = 25_000
    #: How many tool results in a row a role session's hooks may refuse before the orchestrator
    #: stops the session as infrastructure, ``stalled_on_refusals``. Before this limit existed no
    #: session was stopped for it; a run recorded then is held to this default when it resumes,
    #: and a session that never refuses that many in a row ends as it did.
    stall_refusals: Annotated[int, Field(ge=1, le=MAX_STALL_REFUSALS)] = 20


#: The harness's limits and the autonomy level, by their names in a parameters file.
LIMITS = "limits"
AUTONOMY = "autonomy"

#: ``level4``: a person, or an AI in a person's place under a written delegation, decides each
#: queue item. ``level5``: every point a person decides at level 4 is a fixed rule of the
#: harness, each application of one an event on the run's record, and no item ever waits.
Autonomy = Literal["level4", "level5"]


def autonomy_named(params: Mapping[str, object]) -> dict[str, object]:
    """``params`` with today's limits and ``level4`` where a file names neither.

    Any value a file does name is left for the configuration's validation to judge.
    """
    return {LIMITS: {}, AUTONOMY: "level4", **params}


def restarts_per_module(config: RunConfig) -> int | None:
    """The restarts of one module a run under ``config`` allows, or ``None`` for none.

    A run that names ``module_restarts`` allows that many wherever :func:`allows_restarts` holds;
    one that names none keeps the earlier allowance of two.
    """
    if not allows_restarts(config):
        return None
    named = config.limits.module_restarts
    return EARLIER_RESTARTS if named is None else named


#: The restarts per module a run that names none allows, where it allows any.
EARLIER_RESTARTS = 2


def allows_restarts(config: RunConfig) -> bool:
    """Whether a run under ``config`` allows a module that did not merge to be restarted.

    Only a run that acts on decisions, since at level 4 a restart is a person's act, and one with
    reviewers, since nothing else would judge the changed work. A run that names no
    ``module_restarts`` is never a measured one either: not reportable, not an ablation, with no
    held-out tier; one that names them is allowed restarts in a measured run.
    """
    measured = config.reportable or config.ablation or bool(config.held_out)
    if config.limits.module_restarts is not None:
        measured = False
    unjudged = bool(config.held_out_canaries) or config.reviewers == "off"
    return config.queue_decisions == "act" and not measured and not unjudged


#: The values of each switch that something implements, by the flag's name: the rest of what
#: the register names is refused at a run's configuration. Each reads as the first for a run
#: recorded before the switch existed.
BUILT: dict[str, tuple[str, ...]] = {
    "reviewers": ("paired", "generalist", "off"),
    "skills": ("on", "off"),
    "hooks": ("on", "off"),
}

#: The values a run takes only as an ablation run, by the flag's name: each removes a component
#: of the harness, so the product never sets one and no reportable number is measured under one.
ABLATION_ONLY: dict[str, tuple[str, ...]] = {
    "reviewers": ("generalist", "off"),
    "skills": ("off",),
    "hooks": ("off",),
}


class RunConfig(_Frozen):
    """Everything a run is reproduced from."""

    run_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
    seed: int
    brief_sha256: Sha256
    gate_mode: GateMode
    models: ModelStrings
    bounds: RunBounds
    token_ceiling: Annotated[int, Field(gt=0)]
    claude_version: NonEmptyStr
    target_head: Sha1
    endpoint: Endpoint
    auth: AuthMode
    #: Whether this run's numbers may be reported. A reportable run starts only from
    #: a clean checkout with a commit, so every number it produces names the code.
    reportable: bool
    harness: HarnessState
    #: Passed to every invocation as ``--effort``.
    effort: Effort
    #: Passed to every invocation as ``CLAUDE_CODE_MAX_OUTPUT_TOKENS``: the request's
    #: ``max_tokens``, otherwise a catalog default like the effort level.
    max_output_tokens: Annotated[int, Field(gt=0)]
    #: The effort level the plan's review alone runs at, in place of ``effort``; every other
    #: session keeps the run's. ``None`` for the run's own, which a parameters file that names
    #: none reads as, and which a run recorded before the field existed ran with.
    plan_review_effort: Effort | None
    #: The output-token limit the plan's review alone runs under, in place of
    #: ``max_output_tokens``; every other session keeps the run's. ``None`` for the run's own,
    #: which a parameters file that names none reads as, and which a run recorded before the
    #: field existed ran with. Only held positive: no model's own maximum is known here.
    plan_review_max_output_tokens: Annotated[int, Field(gt=0)] | None
    #: How many times one of the run's reviews is resumed, the same session told the check's own
    #: reason, when its verdict was refused (the binary's cap on refused answers, or the check
    #: after the session): ``1`` to ``3``, or ``None`` for none. The resumed answer is judged
    #: whole and afresh, and the review's line counts the resume. ``None`` is what a parameters
    #: file that names none reads as, and what a run recorded before the field existed ran with.
    review_repair_resumes: Annotated[int, Field(ge=1, le=MAX_REVIEW_REPAIR_RESUMES)] | None
    #: ``hold``: once sizing's first pass ends rejected while nothing after it has run, every later
    #: dispatch is held and the run ends owing its restart, which a person may then take; once the
    #: module's restart allowance is spent the run goes on as before. Only in a run that allows
    #: restarts. ``None`` for none: sizing's passes are never restarted and nothing is held, which
    #: is what a parameters file that names none reads as, and what a run recorded before the
    #: field existed ran with.
    sizing_restart: Literal["hold"] | None
    #: A session's account that the binary's totals do not bear out, after every reading the
    #: account takes (``accounting.reconcile``): ``halt``, an ``account_unreconciled`` incident a
    #: person resolves at a terminal; ``record``, a line with the figures, the difference counted
    #: as a token line of its own, and the run goes on, a review keeping its verdict. A role
    #: session, whose shell could write its own stream, is recorded only where its stream
    #: explains the difference; any other still halts. A stream something else wrote halts in
    #: both. ``halt`` is what a parameters file that names none
    #: reads as, and what a run recorded before the field existed ran with.
    accounting_mismatch: Literal["halt", "record"]
    #: The most a review's required reading may be, in tokens estimated from its bytes, before
    #: its session is spawned: a packet over it is no review, ``input_over_bound``, and spends
    #: nothing. ``None`` for no bound, which a parameters file that names none reads as, and
    #: which a run recorded before the field existed ran with.
    review_input_bound: Annotated[int, Field(gt=0)] | None
    #: ``markers``: where a session of an attempt ended for infrastructure and a fresh one
    #: carried on in the same worktree, the review requires the last session in full and each
    #: earlier one only as the scan's marker excerpts, every session still shown whole. ``None``
    #: requires every session in full, which a parameters file that names none reads as, and
    #: which a run recorded before the field existed ran with.
    review_earlier_sessions: Literal["markers"] | None
    #: ``attempt``: a role's own attempt session that met its turn limit or its wall clock spent
    #: its attempt, which is rejected for it; nothing it left goes to the gate or a reviewer, and
    #: the next attempt is told so. ``None``: such a session is infrastructure and the same attempt
    #: is run again, which a parameters file that names none reads as, and which a run recorded
    #: before the field existed ran with. A planner's or a reviewer's session is never read by it.
    session_limit_end: SessionLimitEnd | None
    #: The limits the harness set itself (:class:`RunLimits`), each at the code's earlier value
    #: unless named, which a parameters file that names none reads as, and which a run recorded
    #: before the field existed ran with.
    limits: RunLimits
    #: ``level4`` or ``level5`` (:data:`Autonomy`). ``level4`` is what a parameters file that
    #: names none reads as, and what a run recorded before the field existed ran with.
    autonomy: Autonomy
    #: Passed to every role session as ``--thinking-display``. ``summarized`` puts a
    #: summary of the session's reasoning into its trajectory, which its reviewer reads;
    #: the binary's own default leaves the reasoning out. A run recorded before this
    #: field existed ran with the default, and reads as ``omitted``.
    thinking_display: ThinkingDisplay
    #: The interpreter role sessions find as ``python3``, as measured when the run was
    #: configured (``role_python.measure``), or ``None`` for none: the parameters name a
    #: path or null. A run recorded before the field existed named none, and reads so.
    role_python: RolePython | None
    #: The git binary every harness git command ran, as resolved when the run was configured
    #: (``git.harness_git``): its absolute path and its version. Recorded, not held to: a
    #: resume runs whatever git the resuming process resolves, at 2.42 or later. A run recorded
    #: before the field existed names none, and reads so.
    git_binary: GitBinary | None

    #: The escalation backend that answers "does this subtask go to the approval queue"
    #: (ARCH-131), by its register name (ARCH-132). Required, like the gate mode, and never
    #: taken from the environment. ``None`` only on a run recorded before the field existed,
    #: whose loop asked no interface; no loop drives such a run.
    escalation_backend: BackendName | None

    #: Whether the run acts on a person's queue decisions (ARCH-133), a flag of the register.
    #: Required, never taken from the environment. A run recorded before the field existed
    #: acted on none, and reads as ``record``; the evaluation harness runs with ``record``.
    queue_decisions: QueueDecisions

    #: Whether role sessions may run where the OS layer is absent (ARCH-091), a flag of the
    #: register: ``allow`` for development only, never in a reportable run. Required, never
    #: taken from the environment. A run recorded before the field existed named no allowance,
    #: and reads as ``refuse``: resumed where the layer is absent, it is refused.
    os_layer_absent: OsLayerAbsent

    #: Whether the plan is reviewed after the one call and before anything is dispatched
    #: (ARCH-060), a flag of the register. Required, never taken from the environment. A run
    #: recorded before the field existed reviewed none, and reads as ``off``.
    design_review: DesignReview

    #: Whether the run asks which parts a person has or can make before anything is dispatched
    #: (ARCH-122), a flag of the register. Required, never taken from the environment. A run
    #: recorded before the field existed asked nothing, and reads as ``off``.
    parts_on_hand: PartsOnHand
    #: Whether a paired reviewer's session may compact its conversation when the review outgrows
    #: its model's context window (ARCH-060), a flag of the register. Required, never taken from
    #: the environment. A run recorded before the field existed ran every reviewer with
    #: compaction switched off, and reads as ``off``.
    review_compaction: ReviewCompaction
    #: Who reviews a role's work (ARCH-140), a flag of the register. Required, never taken from
    #: the environment. A run recorded before the field existed was reviewed by the paired
    #: specialists, and reads as ``paired``.
    reviewers: Reviewers
    #: Whether a role session is given its role's skill file (ARCH-140), a flag of the register.
    #: Required, never taken from the environment. A run recorded before the field existed gave
    #: it, and reads as ``on``.
    skills: Skills
    #: Whether a role session's hooks enforce the design discipline (ARCH-140), a flag of the
    #: register. Required, never taken from the environment. A run recorded before the field
    #: existed enforced it, and reads as ``on``.
    hooks: Hooks
    #: Whether a role's work may state an assumption for an input the issued specification lacks
    #: (ARCH-153), a flag of the register. Required, never taken from the environment. A run
    #: recorded before the field existed admitted none, and reads as ``off``.
    assumptions: Assumptions
    #: Whether this is an ablation run: a recorded run kind beside the reportable run, held to
    #: every rule a reportable run is held to and never reportable (ARCH-140). Required. A run
    #: recorded before the field existed was none, and reads as ``False``.
    ablation: bool

    #: The OS layer's state where the run was configured: present, with its mechanism,
    #: or absent, with the reason. Measured, never taken from the parameters; every run
    #: and resume measures it again and records whether it still holds. ``None`` only on
    #: a run recorded before the field existed.
    os_layer: OsLayerState | None

    #: The held-out tier's roots: every role and reviewer session of the run is installed
    #: with each, so none of them reads or writes it (ARCH-141). A required parameter, empty
    #: for a run that measures nothing held out; a run recorded before the field existed
    #: protected none, and reads so.
    held_out: tuple[AbsolutePath, ...]
    #: Opaque tokens, one carried by each held-out task. Found in a session's stream, one
    #: proves the session displayed held-out material verbatim; not found, it proves
    #: nothing (a split, encoded or unprinted read shows none). Tokens only: they say
    #: nothing of a task.
    held_out_canaries: tuple[Canary, ...]
    #: Each held-out root's digest, in the order of ``held_out``, as recorded when the tier
    #: was written: what the tier is held to before the run starts, recomputed from the bytes
    #: on disk then, never from anything the tier carries. One per root, or none at all for a
    #: run recorded before the field existed.
    held_out_sha256: tuple[Sha256, ...]
    #: Roots withheld from every session of the run whole, by rule: whatever lies in them, now or
    #: made later, is refused to every read and write on every layer, but for a role session's
    #: own worktree where the run's directory lies in one. A measured run on a tier-set store
    #: names here the store's run roots, where the earlier runs on it lie, each with the brief it
    #: was given, its plan and its answer; the evaluation holds it to exactly those. No digest:
    #: every run made there changes what such a root holds. A required parameter, empty for a run
    #: that names none; a run recorded before the field existed named none, and reads so.
    withheld_whole: tuple[AbsolutePath, ...]
    #: ``none`` refuses every role session's shell commands every remote host, through the
    #: OS layer, and every service on the machine's loopback. ``open`` leaves the
    #: network as the layer finds it. Where the layer is absent nothing enforces ``none``:
    #: the session's shell stays online, and ``network_enforced`` records it.
    network: Network
    #: Measured, never taken from the parameters: for ``none``, whether the OS layer where
    #: the run was configured enforces it (``False`` records "network: none requested, not
    #: enforceable here"). ``None`` for ``open``, and for a run recorded before the field
    #: existed or whose OS layer was not measured.
    network_enforced: bool | None
    #: The tool environment role sessions compute and build with, as measured when the run was
    #: configured (``toolenv.record.measure``): the interpreter, every distribution and native
    #: tool with its version, the roots, and one digest over every file. The parameters name
    #: the interpreter, the roots and the tools, or nothing. Held to this record before every
    #: session. ``None`` for a run that names none, which is what a run recorded before the
    #: field existed did, and reads so.
    tool_environment: ToolEnvironment | None
    #: The tool servers its sessions are offered, recorded when the run names a tool
    #: environment and taken from the register, never from the parameters. ``None`` for a run
    #: that names none, which is what a run recorded before the field existed did.
    tool_servers: ToolServers | None
    #: Whether the sessions' settings deny the binary's search tool, read from the harness's
    #: deny lists when the run is configured, never from the parameters. Denied, the binary
    #: offers every tool directly; offered, it holds tools back behind the search step and, on
    #: 2.1.322, sends that step's beta flag, so the defaults a run's manifest carries follow it.
    #: ``offered`` for a run recorded before the field existed, which is what its sessions had.
    tool_search: Literal["offered", "denied"]
    #: Whether its sessions' Python writes bytecode caches, read from the environment every
    #: session of either arm is spawned with (``invocation.session_python_bytecode``) when the run
    #: is configured, never from the parameters: ``not_written`` while each is told to write none.
    #: ``written`` for a run recorded before the field existed, which is what its sessions did.
    python_bytecode: Literal["written", "not_written"]
    #: The Claude Code binary the run executes, measured when it is configured and again each
    #: time it is driven: the same version string can name other bytes on another platform, or
    #: after a replacement. ``None`` only on a run recorded before the field existed.
    binary: ClaudeBinary | None
    #: The account the run's model calls draw on, by its name and the fingerprint of the
    #: credential it was configured with. ``None`` only on a run recorded before the field
    #: existed.
    account: RunAccount | None

    @model_validator(mode="after")
    def _the_binding_is_a_backend_that_ships(self) -> RunConfig:
        if self.escalation_backend is None:
            return self
        try:
            row = REGISTER.row(self.escalation_backend)
        except EscalationBackendError:
            msg = "the escalation backend register has no row for this name"
            raise ValueError(msg) from None
        if row.status != "ships":
            msg = f"the escalation backend {row.name!r} is {row.status} and cannot be bound"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _one_interpreter_is_the_sessions_python(self) -> RunConfig:
        # Both would be put on a session's path as its Python; two that differ leave it to
        # the order of two lines which one a session's records were computed with.
        if (
            self.tool_environment is not None
            and self.role_python is not None
            and self.role_python.path != self.tool_environment.interpreter
        ):
            msg = (
                "role_python names an interpreter other than the tool environment's; a run "
                "that names a tool environment names its interpreter there, or the same one"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _tool_servers_start_from_the_tool_environment(self) -> RunConfig:
        if self.tool_servers is not None and self.tool_environment is None:
            msg = "tool_servers are started from the run's tool environment, and it names none"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _each_root_withheld_whole_is_named_once(self) -> RunConfig:
        if len(set(self.withheld_whole)) != len(self.withheld_whole):
            msg = "withheld_whole names a root twice"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _every_held_out_root_has_its_digest(self) -> RunConfig:
        if len(self.held_out_sha256) != len(self.held_out):
            msg = "held_out_sha256 records one digest per held-out root, in the same order"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_network_is_recorded_as_enforced_or_not(self) -> RunConfig:
        measured = None if self.os_layer is None else network_enforced(self.network, self.os_layer)
        if self.network_enforced != measured:
            msg = (
                "network_enforced must say whether the OS layer recorded enforces network "
                f"'{self.network}': {measured} here"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _asking_about_parts_needs_decisions_that_act(self) -> RunConfig:
        # A run that asks holds every dispatch until a person has decided each part, and what
        # they state is written into the graph from their decisions. A run that only records
        # decisions takes none, so it would hold for ever, or go on without what was asked.
        if self.parts_on_hand == "on" and self.queue_decisions != "act":
            msg = (
                "parts_on_hand: on holds the run until a person decides each part, so the run "
                "acts on decisions: it needs queue_decisions: act, here "
                f"{self.queue_decisions}"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _acting_on_decisions_needs_the_os_layer(self) -> RunConfig:
        # Only the OS layer keeps a role session's own shell from the decisions file; the hook
        # layer judges words. A run whose decisions act would otherwise act on a line a session
        # could have written itself (ARCH-133). Held here for that run alone: a run recorded
        # before the allowance existed reads as refusing it, and still loads where its layer was
        # absent; the command asks the same check of every new run, and every run and resume.
        if self.queue_decisions == "act" and (why := os_layer_refusal(self, self.os_layer)):
            raise ValueError(why)
        return self

    @model_validator(mode="after")
    def _a_reviewed_plan_names_its_reviewer(self) -> RunConfig:
        if self.design_review != "off" and self.models.design_reviewer is None:
            msg = "a run that reviews its plan pins a design reviewer: models.reviewers.design"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _plan_review_bounds_need_a_plan_review(self) -> RunConfig:
        # A bound on a review that never runs would be recorded as a choice that changed nothing.
        named = [
            name
            for name in ("plan_review_effort", "plan_review_max_output_tokens")
            if getattr(self, name) is not None
        ]
        if named and self.design_review == "off":
            msg = (
                f"{' and '.join(named)} bound the plan's review, and design_review: off reviews "
                "no plan; leave them out, or review the plan"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _repair_resumes_need_a_review(self) -> RunConfig:
        # A resume of a review that never runs would be recorded as a choice that changed nothing.
        if (
            self.review_repair_resumes is not None
            and self.reviewers == "off"
            and self.design_review == "off"
        ):
            msg = (
                "review_repair_resumes resumes a review, and this run reviews nothing "
                "(reviewers: off, design_review: off); leave it out"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_sizing_hold_needs_restarts(self) -> RunConfig:
        # A hold that waits for a restart the run cannot take would end the run for nothing.
        if self.sizing_restart == "hold" and not allows_restarts(self):
            msg = (
                "sizing_restart: hold ends the run so a person may restart sizing's first pass, "
                "and this run allows no restart: only a run that acts on decisions "
                "(queue_decisions: act), is not measured (not reportable, not an ablation, no "
                "held-out tier) and has reviewers takes one; leave it out"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _restarts_named_need_a_judge_and_decisions(self) -> RunConfig:
        # A restart allowance the run cannot take would be recorded as a choice that did nothing.
        if self.limits.module_restarts is not None and not allows_restarts(self):
            msg = (
                "limits.module_restarts allows restarts, and this run takes none: a restart is "
                "taken only in a run that acts on decisions (queue_decisions: act) and has "
                "reviewers to judge the restarted work; leave it out"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _decomposition_retries_are_not_built(self) -> RunConfig:
        # The decomposition retries its call once, on a schema refusal, as before: a run that
        # names more would record a choice that changes nothing it does.
        today = RunLimits()
        named = (self.limits.decomposition_retries, self.limits.decomposition_retry_on)
        if named != (today.decomposition_retries, today.decomposition_retry_on):
            msg = (
                "limits.decomposition_retries and decomposition_retry_on are not built: the "
                "decomposition retries once, on a schema refusal; leave them out"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _level5_acts_on_its_rules(self) -> RunConfig:
        # At level 5 each point a person decides is a rule whose decision acts, so the run acts on
        # decisions; a run that only records them would wait on every item for ever.
        if self.autonomy == "level5" and self.queue_decisions != "act":
            msg = (
                "autonomy: level5 decides every queue item by a rule that acts, so the run acts "
                f"on decisions: it needs queue_decisions: act, here {self.queue_decisions}"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _the_tool_answer_is_the_limit_named(self) -> RunConfig:
        tokens = self.limits.tool_answer_tokens
        if self.tool_servers is not None and self.tool_servers.max_output_tokens != tokens:
            msg = (
                "tool_servers.max_output_tokens records the run's limits.tool_answer_tokens "
                f"({tokens}), and names {self.tool_servers.max_output_tokens}"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _repair_is_an_experiment_arm(self) -> RunConfig:
        # A re-plan is a second decomposition call, which the one-call rule allows in no run but
        # an experiment's arm, and an experiment's runs are reportable.
        if replans(self.design_review) and not self.reportable:
            msg = (
                f"design_review: {self.design_review} re-plans a rejected plan, an experiment arm "
                "that only a reportable run names"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _an_assumption_is_judged(self) -> RunConfig:
        # A stated assumption is admitted only because a reviewer accepts or rejects it: with no
        # reviewer, or in an ablation run that measures a harness without one, nobody would.
        if self.assumptions == "on" and self.reviewers == "off":
            msg = (
                "assumptions: on admits an assumption only as a reviewer judges it, and "
                "reviewers: off invokes none"
            )
            raise ValueError(msg)
        if self.assumptions == "on" and self.ablation:
            msg = (
                "assumptions: on is the product's, never an ablation run's: an ablation measures "
                "the harness as every measured run takes it, with assumptions: off"
            )
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_run_is_one_kind(self) -> RunConfig:
        if self.ablation and self.reportable:
            msg = "an ablation run is never reportable: a run names one kind or neither"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _an_arm_that_is_not_built_is_refused(self) -> RunConfig:
        # The register names every value of a switch; a run takes one only once something
        # implements it, so no run records an arm that changed nothing it did.
        for name, built in BUILT.items():
            value = getattr(self, name)
            if value not in built:
                msg = f"{name}: {value} is not built; this run takes {name}: {' or '.join(built)}"
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _an_ablation_arm_is_taken_only_by_an_ablation_run(self) -> RunConfig:
        for name, arms in ABLATION_ONLY.items():
            value = getattr(self, name)
            if value in arms and not self.ablation:
                msg = (
                    f"{name}: {value} is an ablation arm: only an ablation run takes it, and this "
                    "run is not one (ablation: false)"
                )
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_measured_run_needs_a_clean_commit(self) -> RunConfig:
        kind = "a reportable run" if self.reportable else "an ablation run"
        measured = self.reportable or self.ablation
        if measured and (self.harness.commit is None or not self.harness.clean):
            msg = f"{kind} starts only from a clean checkout with a commit"
            raise ValueError(msg)
        return self

    def canonical_bytes(self) -> bytes:
        """The recorded form: stable key order, so equal configs are equal bytes.

        ``thinking_display`` is left out when it is ``omitted``, what every run before the field
        existed ran with, and ``role_python``, ``git_binary``, ``escalation_backend`` and
        ``os_layer`` when they are ``None``, ``held_out``, ``held_out_canaries``,
        ``held_out_sha256`` and ``withheld_whole`` when empty, ``network`` when ``open``,
        ``network_enforced`` when ``None``, ``queue_decisions`` when ``record``, ``os_layer_absent``
        when ``refuse``, ``design_review`` when ``off``, ``parts_on_hand`` and ``review_compaction``
        when ``off``, ``reviewers`` when ``paired``, ``skills`` and ``hooks`` when ``on``,
        ``ablation`` when ``False``, ``assumptions`` when ``off``, ``tool_environment`` and
        ``tool_servers`` when ``None``,
        ``tool_search`` when ``offered``, ``python_bytecode`` when ``written``, ``binary`` and
        ``account`` when ``None``, and ``plan_review_effort`` and ``plan_review_max_output_tokens``
        when ``None`` (the run's own values), ``review_repair_resumes``, ``sizing_restart``,
        ``review_input_bound``, ``review_earlier_sessions`` and ``session_limit_end`` when
        ``None``, and ``accounting_mismatch`` when ``halt``, so their recorded digests still name
        them. A run that names a binding always records it, so the binding is part of its manifest
        id.
        """
        exclude = set()
        if self.thinking_display == "omitted":
            exclude.add("thinking_display")
        if self.role_python is None:
            exclude.add("role_python")
        if self.git_binary is None:
            exclude.add("git_binary")
        if self.escalation_backend is None:
            exclude.add("escalation_backend")
        if self.os_layer is None:
            exclude.add("os_layer")
        if not self.held_out:
            exclude.add("held_out")
        if not self.held_out_canaries:
            exclude.add("held_out_canaries")
        if not self.held_out_sha256:
            exclude.add("held_out_sha256")
        if not self.withheld_whole:
            exclude.add("withheld_whole")
        if self.network == "open":
            exclude.add("network")
        if self.network_enforced is None:
            exclude.add("network_enforced")
        if self.queue_decisions == "record":
            exclude.add("queue_decisions")
        if self.os_layer_absent == "refuse":
            exclude.add("os_layer_absent")
        if self.binary is None:
            exclude.add("binary")
        if self.account is None:
            exclude.add("account")
        if self.design_review == "off":
            exclude.add("design_review")
        if self.tool_environment is None:
            exclude.add("tool_environment")
        if self.tool_servers is None:
            exclude.add("tool_servers")
        if self.tool_search == "offered":
            exclude.add("tool_search")
        if self.python_bytecode == "written":
            exclude.add("python_bytecode")
        if self.parts_on_hand == "off":
            exclude.add("parts_on_hand")
        if self.review_compaction == "off":
            exclude.add("review_compaction")
        if self.assumptions == "off":
            exclude.add("assumptions")
        exclude |= {
            name for name, before in BEFORE_THE_SWITCH.items() if getattr(self, name) == before
        }
        exclude |= {name for name in PLAN_REVIEW_RUN_WIDE if getattr(self, name) is None}
        if self.review_repair_resumes is None:
            exclude.add(REVIEW_REPAIR_RESUMES)
        if self.sizing_restart is None:
            exclude.add(SIZING_RESTART)
        if self.accounting_mismatch == "halt":
            exclude.add(ACCOUNTING_MISMATCH)
        if self.review_input_bound is None:
            exclude.add(REVIEW_INPUT_BOUND)
        if self.review_earlier_sessions is None:
            exclude.add(REVIEW_EARLIER_SESSIONS)
        if self.session_limit_end is None:
            exclude.add(SESSION_LIMIT_END)
        if self.limits == RunLimits():
            exclude.add(LIMITS)
        if self.autonomy == "level4":
            exclude.add(AUTONOMY)
        return self.model_dump_json(indent=None, exclude=exclude or None).encode() + b"\n"

    def sha256(self) -> str:
        """Digest of the recorded form, carried on the run's first event."""
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


def require_reportable(harness: HarnessState, *, reportable: bool) -> None:
    """Refuse a reportable run from a checkout that is dirty or has no commit.

    Called before the configuration is built, so the refusal says what is wrong
    with the checkout rather than which field failed validation.

    Raises:
        RunConfigError: the run is reportable and the checkout cannot back its numbers.
    """
    if not reportable:
        return
    if harness.commit is None:
        msg = "a reportable run needs the harness to run from a git checkout with a commit"
        raise RunConfigError(msg)
    if not harness.clean:
        msg = "a reportable run starts only from a clean checkout; commit the changes first"
        raise RunConfigError(msg, uncommitted_sha256=str(harness.uncommitted_sha256))


def require_harness(config: RunConfig, now: HarnessState) -> None:
    """Refuse to drive a run on code other than the code it recorded.

    Raises:
        RunConfigError: the checkout's commit, cleanliness or uncommitted changes differ.
    """
    if now != config.harness:
        mine, theirs = now.model_dump(), config.harness.model_dump()
        changed = sorted(key for key in theirs if theirs[key] != mine[key])
        msg = "the harness checkout differs from the one this run recorded"
        raise RunConfigError(msg, changed=",".join(changed))


def account_in_effect(config: RunConfig, events: Sequence[Event]) -> str | None:
    """The fingerprint of the secret the run draws on now.

    The last one a person's word put in place of a refused credential (a ``Resumed`` line's
    ``credential_replaced``), else the one it was configured with; ``None`` for a run recorded
    before the account was.
    """
    if config.account is None:
        return None
    from physgate.orchestrator.events import Resumed  # the event log's model, beside its reader

    replaced = [e.credential_replaced for e in events if isinstance(e, Resumed)]
    words = [r for r in replaced if r is not None]
    return words[-1].now if words else config.account.token_sha256_prefix


def require_same_account(
    config: RunConfig, credential: Credential, *, in_effect: str | None = None
) -> None:
    """Refuse to drive a run on a credential other than the one it draws on.

    That is the one it was configured with, or ``in_effect`` where a person's word replaced a
    refused one since (:func:`account_in_effect`). A run recorded before the account was
    recorded has nothing to hold it to, and is driven.

    Raises:
        RunConfigError: the credential's fingerprint differs from the one in effect.
    """
    if config.account is None:
        return
    held = in_effect or config.account.token_sha256_prefix
    now = fingerprint(credential)
    if now != held:
        msg = (
            f"the credential is not the one account {config.account.name!r} was recorded with "
            "(or that a person's word put in place of a refused one); a run continues on the "
            "account it started on, unless it halted on a refused credential and a person says "
            "it was replaced (resume --credential-replaced)"
        )
        raise RunConfigError(msg, account=config.account.name, recorded=held, now=now)


def write_run_config(path: Path, config: RunConfig) -> None:
    """Write ``config`` to ``path``, once, synced.

    Raises:
        RunConfigError: a configuration is already recorded there.
    """
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        msg = "a run configuration is already recorded; a run's configuration is written once"
        raise RunConfigError(msg, path=str(path)) from None
    try:
        os.write(fd, config.canonical_bytes())
        os.fsync(fd)
    finally:
        os.close(fd)


def load_run_config(path: Path) -> RunConfig:
    """Read the recorded configuration back.

    Raises:
        RunConfigError: there is none, or it is not a valid configuration.
    """
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        msg = "no run configuration is recorded"
        raise RunConfigError(msg, path=str(path)) from None
    try:
        recorded = json.loads(raw)
    except ValueError:  # not JSON, or not UTF-8: left to the validation below to refuse
        recorded = None
    if isinstance(recorded, dict) and "thinking_display" not in recorded:
        # Recorded before the field existed: the binary's default, which is ``omitted``.
        recorded = {**recorded, "thinking_display": "omitted"}
        raw = json.dumps(recorded).encode()
    if isinstance(recorded, dict) and "role_python" not in recorded:
        # Recorded before the field existed: no interpreter was named.
        recorded = {**recorded, "role_python": None}
        raw = json.dumps(recorded).encode()
    if isinstance(recorded, dict) and "git_binary" not in recorded:
        # Recorded before the field existed: the git it ran was not recorded.
        recorded = {**recorded, "git_binary": None}
        raw = json.dumps(recorded).encode()
    if isinstance(recorded, dict) and "escalation_backend" not in recorded:
        # Recorded before the field existed: the loop asked no escalation interface.
        recorded = {**recorded, "escalation_backend": None}
        raw = json.dumps(recorded).encode()
    if isinstance(recorded, dict) and "os_layer" not in recorded:
        # Recorded before the field existed: the OS layer's state was not recorded.
        recorded = {**recorded, "os_layer": None}
        raw = json.dumps(recorded).encode()
    before: object
    for name, before in (
        ("held_out", []),
        ("held_out_canaries", []),
        ("held_out_sha256", []),
        ("withheld_whole", []),
        ("network", "open"),
        ("network_enforced", None),
        # Recorded before the field existed: nothing in the run acted on a decision.
        ("queue_decisions", "record"),
        # Recorded before the field existed: no allowance was named.
        ("os_layer_absent", "refuse"),
        # Recorded before the fields existed: the binary's bytes and the account went unrecorded.
        ("binary", None),
        ("account", None),
        # Recorded before the field existed: no plan was reviewed.
        ("design_review", "off"),
        # Recorded before the field existed: no tool environment was named.
        ("tool_environment", None),
        # Recorded before the field existed: no session was offered a tool server.
        ("tool_servers", None),
        # Recorded before the field existed: the sessions' settings left the search tool offered.
        ("tool_search", "offered"),
        # Recorded before the field existed: the sessions' Python wrote its bytecode caches.
        ("python_bytecode", "written"),
        # Recorded before the field existed: nothing was asked about parts.
        ("parts_on_hand", "off"),
        # Recorded before the field existed: every reviewer ran with compaction switched off.
        ("review_compaction", "off"),
        # Recorded before the field existed: no assumption was admitted.
        ("assumptions", "off"),
        # Recorded before the fields existed: the plan's review ran at the run's own bounds.
        *((name, None) for name in PLAN_REVIEW_RUN_WIDE),
        # Recorded before the field existed: no review was resumed.
        (REVIEW_REPAIR_RESUMES, None),
        # Recorded before the field existed: no first sizing pass held the run for its restart.
        (SIZING_RESTART, None),
        # Recorded before the fields existed: an unreconciled account halted, no review's reading
        # was bounded, and every session of an attempt was required in full.
        (ACCOUNTING_MISMATCH, "halt"),
        (REVIEW_INPUT_BOUND, None),
        (REVIEW_EARLIER_SESSIONS, None),
        # Recorded before the field existed: a session at its limit was run again.
        (SESSION_LIMIT_END, None),
        # Recorded before the fields existed: the harness's limits were its constants, and a
        # person, or one in a person's place, decided.
        (LIMITS, {}),
        (AUTONOMY, "level4"),
        # Recorded before the switches existed: paired reviewers, the skill file and the design
        # discipline were all there, and no run was an ablation.
        *BEFORE_THE_SWITCH.items(),
    ):
        if isinstance(recorded, dict) and name not in recorded:
            # Recorded before the field existed: nothing was held out, the network was open
            # and so nothing was asked of the OS layer about it.
            recorded = {**recorded, name: before}
            raw = json.dumps(recorded).encode()
    try:
        config = RunConfig.model_validate_json(raw)
    except ValidationError as exc:
        msg = "the recorded run configuration is not valid"
        raise RunConfigError(msg, path=str(path), reason=first_problem(exc)) from None
    # Every plan this process reads or writes for the run from now is held to the run's own sizes.
    set_plan_scale(config.limits.plan_scale)
    return config


def require_recorded(path: Path, config: RunConfig) -> RunConfig:
    """Return the recorded configuration if ``config`` is exactly it.

    What a resume calls before anything else: a run continued under different
    inputs is a different run wearing the first one's name.

    Raises:
        RunConfigError: nothing is recorded, or ``config`` differs from it; the
            message names every field that differs.
    """
    recorded = load_run_config(path)
    if recorded.canonical_bytes() != config.canonical_bytes():
        mine, theirs = config.model_dump(), recorded.model_dump()
        changed = sorted(key for key in theirs if theirs[key] != mine.get(key))
        msg = "the configuration differs from the one this run recorded"
        raise RunConfigError(msg, path=str(path), changed=",".join(changed))
    return recorded
