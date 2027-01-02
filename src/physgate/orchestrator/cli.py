"""``physgate decompose`` and ``physgate queue``: starting a run, and deciding for it.

``decompose`` builds the run's configuration from explicit inputs (the seed on
the command line, the brief's digest, the target repository's head, and a
parameters file holding the auth mode, model strings, bounds, gate mode and token
ceiling), makes the run's one model call and starts the run from its plan.
Nothing it records has a default. The auth mode names where the secret comes
from (``CLAUDE_CODE_OAUTH_TOKEN`` for ``subscription``, ``ANTHROPIC_API_KEY``
for ``api_key``); the secret is read from the environment and never written into
any record. The endpoint (``ANTHROPIC_BASE_URL``, or the binary's default)
is recorded without any credential in it, and ``run`` and ``resume`` refuse a
different one.

``queue list`` prints the open approval items; ``queue resolve`` records a
person's decision on one; ``queue review`` prints what the decisions left standing
in the design, and who took each.
"""

from __future__ import annotations

import argparse
import functools
import getpass
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import ValidationError

import physgate
from physgate.evaluation.inject.runner import CONFIG_NAME as INSTRUMENT_CONFIG_NAME
from physgate.evaluation.inject.runner import CONTROLS_DIRNAME as INSTRUMENT_CONTROLS_DIRNAME
from physgate.evaluation.inject.runner import InstrumentConfig
from physgate.gate.exceptions import GateError
from physgate.hooks.journal_view import heads
from physgate.hooks.settings import session_tool_search
from physgate.knowledge.library import LibraryError, read_library, skill_files
from physgate.knowledge.promote import KNOWLEDGE_ROOT, PROMOTIONS_NAME, canaries
from physgate.orchestrator import assumptions as assumed
from physgate.orchestrator import binaries
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.apply import GitChangeChecker, StoreKeeper
from physgate.orchestrator.canaries import CanaryCheck
from physgate.orchestrator.catches import catches, parse_time
from physgate.orchestrator.common import first_problem, render_jsonl, utc_now
from physgate.orchestrator.credentials import (
    SECRET_VARIABLE,
    Credential,
    credential_for,
    fingerprint,
)
from physgate.orchestrator.decompose import (
    Outcome,
    binary_version,
    call,
    open_decomposition,
    require_no_skill_file,
)
from physgate.orchestrator.decomposition_review import stop_left_review
from physgate.orchestrator.design_rounds import decompose_in_rounds, rounds_on_the_limit
from physgate.orchestrator.design_wait import held_builders
from physgate.orchestrator.dispatch import ClaudeDispatcher, probe_interpreter
from physgate.orchestrator.events import (
    LIMIT_CAUSE,
    CredentialReplaced,
    Envelope,
    EnvironmentRecorded,
    Event,
    InstallChecked,
    OsLayerChecked,
    Resumed,
    RunStarted,
    SubtaskPlanned,
    SubtaskRestarted,
    first_install,
    planned_subtasks,
    read_events,
)
from physgate.orchestrator.exceptions import (
    DecompositionError,
    InvocationError,
    LimitNotResetError,
    OrchestratorError,
    QueueError,
    ReviewerNotRegisteredError,
    RunConfigError,
    RunStateError,
)
from physgate.orchestrator.gate_events import GateEvent, gate_events, recorded_gate_events
from physgate.orchestrator.git import harness_git, head_of
from physgate.orchestrator.incident import resolve
from physgate.orchestrator.install import (
    manifest_entries,
    prepare_install,
    require_current,
    require_recorded_manifest,
)
from physgate.orchestrator.invocation import (
    claude_binary,
    session_python_bytecode,
    session_search_path,
)
from physgate.orchestrator.loop import Loop, escalation_for, refuse_unregistered, require_gate
from physgate.orchestrator.merge import GitMerger, RunGit, require_nothing_ignored
from physgate.orchestrator.packages import (
    InstalledPackage,
    installed_packages,
    require_recorded_packages,
)
from physgate.orchestrator.plan import set_plan_scale
from physgate.orchestrator.protocols import Gate, PlanReviewer, Reviewer
from physgate.orchestrator.queue import (
    POSITIONS,
    PartsBody,
    PersonDecision,
    ShownItem,
    events_of_run,
    queue_listing,
    read_queue,
    record_decision,
    statuses_now,
)
from physgate.orchestrator.queue_review import review_json, review_run, review_text
from physgate.orchestrator.queue_words import with_what_each_decision_does
from physgate.orchestrator.record import ReviewInstall
from physgate.orchestrator.replan import Called, invoke, replan_role
from physgate.orchestrator.replay import recorded_ledger, replay
from physgate.orchestrator.requirements import RunFacts, refusals, warnings
from physgate.orchestrator.restart import GitSpecs, finish_move, restart_role
from physgate.orchestrator.review_root_record import (
    record_review_root,
    require_recorded_review_root,
)
from physgate.orchestrator.role_python import RolePython
from physgate.orchestrator.role_python import measure as measure_role_python
from physgate.orchestrator.run_config import (
    SESSION_LIMIT_END,
    Network,
    RunConfig,
    RunLimits,
    SessionLimitEnd,
    account_in_effect,
    autonomy_named,
    endpoint_of,
    harness_root,
    harness_state,
    limits_named,
    load_run_config,
    network_enforced,
    os_layer_refusal,
    plan_review_bounds_named,
    require_endpoint,
    require_harness,
    require_reportable,
    require_same_account,
    review_repairs_named,
    sizing_restart_named,
)
from physgate.orchestrator.stop_signals import (
    RunDrivenError,
    driving,
    driving_alone,
    on_stop_signals,
    remove_left_credentials,
)
from physgate.orchestrator.tool_environment import (
    forbidden_places,
    measure_named,
    recorded_servers,
    server_launches,
)
from physgate.orchestrator.waiting import (
    EXIT_WAITING_FOR_LIMIT,
    WAITING_FOR_LIMIT,
    limit_wait,
    limit_words,
    printed_step,
)
from physgate.oslayer.listeners import loopback_listeners
from physgate.oslayer.policy import NETWORK_UNENFORCED
from physgate.oslayer.probe import Absent, Present, judge_here
from physgate.reviewers.claude import ReviewerSetup, claude_reviewers, design_reviewer
from physgate.reviewers.exceptions import ReviewError
from physgate.reviewers.places import require_review_root, review_root_path
from physgate.roles import require_registered
from physgate.series.collect import series_library
from physgate.state.exceptions import DesignStateError, RecordMovedError

#: Example parameters files, one per auth mode.
EXAMPLES = Path(__file__).resolve().parent / "examples"

#: One worktree removal's bound. One removal on the server's network volume was
#: measured at 266 s; past this it is recorded as timed out and left, and the run
#: goes on.
REMOVAL_TIMEOUT_S = 300.0

RUN_GUIDANCE = (
    "Put the run directory on a local disk where the machine has one: removing a worktree on "
    "a network volume was measured at up to 266 s, and the first hook of a session costs more "
    "there. The run records the filesystem its session state lives on; nothing enforces this."
)


#: Builds a driven run's reviewers from its setup, once the run's facts are known.
ReviewerFactory = Callable[[ReviewerSetup], Mapping[str, Reviewer]]
#: Builds a run's design reviewer from its setup and configuration, or ``None`` if it pins none.
PlanReviewerFactory = Callable[[ReviewerSetup, RunConfig], PlanReviewer | None]


@dataclass(frozen=True)
class Registrations:
    """The gate and the reviewers a run may use.

    There is no pass-through default: with none registered, a run in a gate mode
    that needs a gate, or with a role that has no reviewer, refuses to start. The
    reviewers are given built, or as a factory the run calls with its own setup
    (its binary, credential, installation and review root); the factory is used
    only when none are given built.
    """

    gate: Gate | None = None
    reviewers: Mapping[str, Reviewer] = field(default_factory=dict)
    reviewer_factory: ReviewerFactory | None = None
    #: The design reviewer of a run that reviews its plan, built by ``decompose`` before the call.
    plan_reviewer_factory: PlanReviewerFactory | None = None


def default_registrations() -> Registrations:
    """The registrations the ``physgate`` command runs with.

    The physics gate and a paired Claude reviewer per role, each registered here as
    a plain import a reader can follow. Built only when a run is driven: the gate
    loads its bounds table and its unit and symbolic tools, which no other command
    needs; the reviewers are built by the run itself, which loads each role's
    promoted rubric before anything is dispatched.

    Raises:
        BoundsTableError: the gate's bounds table does not load; no gate is built.
    """
    from physgate.gate.runner import PhysicsGate

    return Registrations(
        gate=PhysicsGate(),
        reviewer_factory=claude_reviewers,
        plan_reviewer_factory=design_reviewer,
    )


def _add_build_guide(command: argparse.ArgumentParser, usual: str) -> None:
    """The options on the build guide that is made once a run has ended complete.

    Only parsed here: the top-level command acts on them, after this command is done.
    """
    command.add_argument(
        "--build-guide",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "when the run has ended complete, write its build guide with a process of its own, "
            "which changes nothing of the run. It uses the run's AI account: one real guide took "
            "4 calls and 2.98 USD. Made once for a run, never for one that is measured, and kept "
            f"as the run's choice for later commands. {usual}"
        ),
    )
    command.add_argument(
        "--build-guide-tokens",
        type=_more_than_none,
        metavar="N",
        help="no further call is made for that guide once its calls have used N tokens, kept for "
        "later commands as the choice is (default: 1000000)",
    )


def _more_than_none(text: str) -> int:
    value = int(text)
    if value < 1:
        msg = "it is more than none"
        raise argparse.ArgumentTypeError(msg)
    return value


def add_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    registrations: Registrations | None = None,
) -> None:
    """Register the orchestrator's commands on the top-level command."""
    for name, resume, text in (
        ("run", False, "drive a decomposed run's plan until it is done or halts"),
        ("resume", True, "take over a run a previous process left, then drive it"),
    ):
        command = subparsers.add_parser(name, help=text, description=f"{text}. {RUN_GUIDANCE}")
        command.add_argument("--run-dir", required=True, type=Path)
        command.add_argument("--target", required=True, type=Path, help="the target repository")
        command.add_argument(
            "--install",
            required=True,
            type=Path,
            help="the hooks' read-only installation; built there if it does not exist",
        )
        command.add_argument(
            "--review-root",
            required=True,
            type=Path,
            help=(
                "where reviews are prepared (by convention ~/review-scratch): outside every "
                "checkout, and named so that no path in it says what is measured"
            ),
        )
        _add_build_guide(command, "On, unless --no-build-guide is given.")
        if resume:
            command.add_argument(
                "--quarantine",
                metavar="SESSION_ID",
                help=(
                    "set aside the gone stream of one leftover session, recorded as unscanned "
                    "and halting the run as an incident; refused if its stream is there"
                ),
            )
            command.add_argument(
                "--quarantine-why", help="why the stream is gone (required with --quarantine)"
            )
            command.add_argument(
                "--confirm",
                metavar="ITEM_ID",
                action="append",
                default=[],
                help=(
                    "confirm a queue decision held because it was written while a session ran "
                    "without the OS layer; recorded with your OS user, and refused for an item "
                    "whose decision is not held"
                ),
            )
            command.add_argument(
                "--limit-reset",
                action="store_true",
                help=(
                    "say that the account's usage limit has reset, for a run waiting on a limit "
                    "whose reset time could not be read; recorded with your OS user, and no "
                    "use before a reset time that was read"
                ),
            )
            command.add_argument(
                "--credential-replaced",
                dest="credential_replaced",
                action="store_true",
                help=(
                    "say that the credential a run halted on was refused and has been replaced "
                    "with another secret; recorded with both fingerprints and your OS user, and "
                    "refused for a run halted on anything else"
                ),
            )
        command.set_defaults(
            func=functools.partial(_drive, resume=resume, registrations=registrations)
        )

    d = subparsers.add_parser("decompose", help="make the run's one model call and start it")
    d.add_argument("brief", type=Path)
    d.add_argument("--seed", required=True, type=int)
    d.add_argument("--run-id", required=True)
    d.add_argument(
        "--params",
        required=True,
        type=Path,
        help=(
            "auth mode, models, bounds, gate mode, ceiling; examples for both auth modes are "
            f"in {EXAMPLES}"
        ),
    )
    d.add_argument(
        "--session-limit-end",
        dest="session_limit_end",
        choices=get_args(SessionLimitEnd),
        help=(
            "attempt: a role session that met its own turn limit or wall clock spends its "
            "attempt, whatever the parameters say; left out, the parameters say it"
        ),
    )
    d.add_argument("--target", required=True, type=Path, help="the target repository")
    d.add_argument("--run-dir", required=True, type=Path)
    d.add_argument(
        "--install",
        type=Path,
        help=(
            "the hooks' read-only installation the plan's review runs under, built there if it "
            "does not exist; required when the parameters review the plan"
        ),
    )
    d.add_argument(
        "--review-root",
        type=Path,
        help=(
            "where the plan's review is prepared, as for run; required when the parameters "
            "review the plan"
        ),
    )
    d.set_defaults(func=functools.partial(_decompose, registrations=registrations))

    q = subparsers.add_parser("queue", help="the approval queue")
    actions = q.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="print the open items")
    listing.add_argument("--run-dir", required=True, type=Path)
    listing.set_defaults(func=_queue_list)
    review = actions.add_parser(
        "review",
        help="print what the decisions left standing in the design, and who took each",
        description=(
            "Print what a run's queue decisions left standing in its design: first the few points "
            "to look at, each with who decided it (a rule or a person), then how many decisions "
            "are not among them and why. Work merged over its review is always listed. It says "
            "what stands, not whether it is right, and names what no decision covers. Read from "
            "the run's records, without writing."
        ),
    )
    review.add_argument("--run-dir", required=True, type=Path)
    review.add_argument("--json", action="store_true", help="print it as one JSON object")
    review.set_defaults(func=_queue_review)
    resolve = actions.add_parser(
        "resolve",
        help="record a decision on one item",
        description=(
            "Record a decision on one item. --approve, --reject or --choose binds it to the item "
            "line whose digest `queue list` printed (--sha256), and a run that acts on decisions "
            "takes it and does what the item says. --choose domain binds only where every "
            "transcript the listing showed held its seal; --decision records free text, which "
            "binds to nothing and never acts."
        ),
    )
    resolve.add_argument("item")
    resolve.add_argument("--run-dir", required=True, type=Path)
    form = resolve.add_mutually_exclusive_group(required=True)
    form.add_argument("--decision", help="free text, recorded only")
    form.add_argument("--approve", action="store_true", help="approve the item as shown")
    form.add_argument("--reject", action="store_true", help="reject the item as shown")
    form.add_argument(
        "--choose",
        choices=[p for kind in POSITIONS.values() for p in kind],
        help="choose a position an arbitration or a failed contract's item offers",
    )
    resolve.add_argument("--note", help="why; required to reject")
    resolve.add_argument(
        "--declare",
        action="append",
        metavar="NAME=VALUE:UNIT",
        help=(
            "with --choose have or make: a value the part has, once per value; the value ends "
            "at the first colon, so a unit may hold what it likes after it"
        ),
    )
    resolve.add_argument(
        "--text",
        action="append",
        help="with --choose make: a constraint the made part must meet that no quantity says",
    )
    resolve.add_argument(
        "--sha256", help="the item line's digest as `queue list` printed it; required with a verb"
    )
    resolve.add_argument("--by", required=True)
    resolve.set_defaults(func=_queue_resolve)
    parts = actions.add_parser(
        "parts",
        help="decide every open part at once",
        description=(
            "Choose find on every open part's item, each on the view its own line gives, as the "
            "person named by --by: the parts are sourced and sized as before. A part already "
            "decided stays as it was decided, and an item of another kind is left alone."
        ),
    )
    parts.add_argument("--run-dir", required=True, type=Path)
    parts.add_argument("--find-remaining", required=True, action="store_true")
    parts.add_argument("--by", required=True)
    parts.set_defaults(func=_queue_parts)

    incident = subparsers.add_parser("incident", help="an incident that halted a run")
    incident_actions = incident.add_subparsers(dest="action", required=True)
    settle = incident_actions.add_parser(
        "resolve",
        help=(
            "resolve a managed-settings, unreconciled-account or lost-start incident at a "
            "terminal, so the run can resume"
        ),
        description=(
            "Resolve the halt of a run whose session, review or left-over session received other "
            "policy limits than the run's, where nothing else differs. Shows the change by key "
            "and value, asks you to type yes, and records who resolved it, why, and both digests; "
            "the run's resume then accepts it, and every later session is held to the new limits. "
            "A review that ran under them runs again. Resolves too the halt of a run on one "
            "session's account that its binary's totals did not bear out: shows the figures, "
            "asks you to type yes, and records the difference as its own token line and who "
            "resolved it and why. Releases too a run stopped before a session's first hook, only "
            "where that session ran under the sandbox and left nothing: its attempt starts again. "
            "Refused unless run at a terminal."
        ),
    )
    settle.add_argument("--run-dir", required=True, type=Path)
    settle.add_argument("--by", required=True, help="who resolves it")
    settle.add_argument("--reason", required=True, help="why the run may go on")
    settle.set_defaults(func=_incident_resolve)
    _add_restart_role(subparsers)
    _add_autopilot(subparsers, registrations)

    g = subparsers.add_parser(
        "gate-events",
        help="print one line per gate check the run recorded, for catch accounting",
    )
    g.add_argument("--run-dir", required=True, type=Path)
    g.set_defaults(func=_gate_events)

    ledger = subparsers.add_parser(
        "ledger", help="print the task ledger as recorded, held to the run-event log"
    )
    ledger.add_argument("--run-dir", required=True, type=Path)
    ledger.set_defaults(func=_ledger)

    kept = subparsers.add_parser(
        "assumptions",
        help="print each assumption a merged attempt stated and its review accepted",
        description=(
            "Print, one JSON line each and sorted by node and quantity, every assumption a merged "
            "attempt stated and its review accepted, the latest attempt's where a quantity was "
            "assumed twice: the values a person owns and integration is to confirm. Read from the "
            "run-event log, without writing. A run that admits no assumption prints nothing."
        ),
    )
    kept.add_argument("--run-dir", required=True, type=Path)
    kept.set_defaults(func=_assumptions)

    c = subparsers.add_parser(
        "catches",
        help="count the blocking gate failures on work a reviewer had passed, per check",
        description=(
            "Count, per gate mode and per check, the blocking gate failures and the distinct "
            "artefacts caught, and of those the ones a reviewer had passed (ARCH-083), over "
            "one or more runs and an optional window. Prints one JSON line per row; a run with "
            "no gate events prints nothing."
        ),
    )
    c.add_argument("--run-dir", required=True, type=Path, action="append", dest="run_dirs")
    c.add_argument("--since", help="UTC date or time the window starts at, included")
    c.add_argument("--until", help="UTC date or time the window ends at, excluded")
    c.set_defaults(func=_catches)


def module_dirs_of(events: Sequence[Event]) -> dict[str, str]:
    """Each live subtask's module directory, in the order the record holds them.

    From :func:`planned_subtasks`, the one list of every subtask a log plans. A successor a
    restart planned is in its predecessor's directory and takes its place in the order, and the
    predecessor is left out: the first subtask of a directory names its module, to the change
    check as on the record (``RunState.modules``), so a completion declaration both accept names
    a restarted module by its successor.
    """
    directories = {e.subtask_id: e.module_dir for e in planned_subtasks(events)}
    order: list[str] = []
    for event in events:
        if isinstance(event, SubtaskPlanned):
            order.append(event.subtask_id)
        elif isinstance(event, SubtaskRestarted):
            replaced = {event.subtask_id: event.successor}
            replaced |= {one.subtask_id: one.successor for one in event.superseded}
            order = [replaced.get(subtask_id, subtask_id) for subtask_id in order]
    return {subtask_id: directories[subtask_id] for subtask_id in order}


def _add_restart_role(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register ``restart-role``: its body is :mod:`physgate.orchestrator.restart`."""
    r = subparsers.add_parser(
        "restart-role",
        help="restart a module that ended without a merge, with a person's change",
        description=(
            "Restart a module of a run that ended without a merge, while no command drives the "
            "run. Its successor takes its place with a fresh repair budget and its "
            "specification followed by your change; sizing's closing pass and integration's "
            "subtask are issued again. Give --dry-run first: it prints what the restart would "
            "do and a digest, which the real command names with --sha256. Then resume the run. "
            "A module that merged is never restarted here. With --replan, in a run that is not "
            "measured, the module's specification is first written again by one model call: "
            "--replan --brief BRIEF --dry-run shows it and a digest, --replan --brief BRIEF "
            "--sha256 <that digest> makes the call and prints the answer and a second digest, and "
            "--replan --sha256 <the second digest> restarts the module under the answer. The call "
            "is made once per restart, whatever it answers."
        ),
    )
    r.add_argument("--run-dir", required=True, type=Path)
    r.add_argument("--target", required=True, type=Path, help="the target repository")
    which = r.add_mutually_exclusive_group(required=True)
    which.add_argument("--subtask", help="the subtask to restart")
    which.add_argument("--role", help="the role whose one domain subtask to restart")
    text = r.add_mutually_exclusive_group(required=True)
    text.add_argument("--note", help="the change, in words")
    text.add_argument("--note-file", type=Path, help="a UTF-8 file holding the change")
    r.add_argument("--by", required=True, help="who restarts it")
    r.add_argument("--dry-run", action="store_true", help="print what it would do, and its digest")
    r.add_argument("--sha256", help="the digest the dry run printed")
    r.add_argument(
        "--replan",
        action="store_true",
        help="write the module's specification again by one model call, then restart under it",
    )
    r.add_argument(
        "--brief", type=Path, help="with --replan: the run's brief, for the call (by its digest)"
    )
    r.set_defaults(func=_restart_role)


def _restart_role(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.resolve()
    try:
        note = args.note if args.note is not None else args.note_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return _fail("the change's file cannot be read as UTF-8 text", error=str(exc))
    if args.brief is not None and not args.replan:
        return _fail("--brief is given only with --replan, for its call")
    if args.replan and args.brief is not None:
        return _replan_role(args, run_dir, note)
    try:
        done = restart_role(
            run_dir,
            store_for=lambda config: GitSpecs(
                RunGit(repo=args.target.resolve(), run_dir=run_dir, run_id=config.run_id)
            ),
            subtask=args.subtask,
            role=args.role,
            note=note,
            by=args.by,
            os_user=getpass.getuser(),
            material=material_check(load_run_config(run_dir / "run.json")),
            dry_run=args.dry_run,
            sha256=args.sha256,
            replan=args.replan,
        )
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    shown = {**done.proposal.covered(), "sha256": done.proposal.sha256}
    if done.line is None:
        owed = {} if done.pending is None else {"move_owed": done.pending}
        _print({"would_restart": shown, **owed})
    else:
        _print({"restarted": shown, "commit": done.line.commit, "next": "physgate resume"})
    return 0


def _replan_caller(
    environ: Mapping[str, str], run_dir: Path
) -> Callable[[RunConfig], Callable[[str, Path, str], Called]]:
    """What makes a re-plan's one call, its credential read only once every check passed.

    The call is part of the run in ``run_dir``, so it is held to what a resume is held to: the
    endpoint, the harness checkout, the binary's bytes and the account the run recorded. Refused
    before the call's directory is made, so a refusal does not spend the re-plan.
    """

    def caller(config: RunConfig) -> Callable[[str, Path, str], Called]:
        # Read only here, once every check before the call passed: a dry run reads none.
        credential = credential_for(config.auth, environ)
        base_url = environ.get("ANTHROPIC_BASE_URL")
        require_endpoint(config, base_url)
        require_harness(config, harness_state(_harness_root()))
        if config.binary is not None:
            binaries.require_same(config.binary, binaries.measure(claude_binary()))
        in_effect = account_in_effect(config, read_events(run_dir / "events.jsonl"))
        require_same_account(config, credential, in_effect=in_effect)
        return lambda prompt, workdir, session_id: invoke(
            prompt,
            config=config,
            workdir=workdir,
            base_url=base_url,
            credential=credential,
            session_id=session_id,
        )

    return caller


def _add_autopilot(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    registrations: Registrations | None = None,
) -> None:
    """Register ``autopilot``: its body is :mod:`physgate.orchestrator.autopilot`."""
    a = subparsers.add_parser(
        "autopilot",
        help="drive a run to its end: wait out the usage limit, and at level 5 apply the rules",
        description=(
            "Drive a run with resume until nothing is left to wait for or decide. Where a drive "
            "waits for the account's usage limit, sleep to its reset and drive again. At level 5, "
            "decide every open item by its rule and restart, with a re-plan, every module a rule "
            "ended, then drive again. The arguments after -- are resume's."
        ),
    )
    a.add_argument("--run-dir", required=True, type=Path)
    a.add_argument("--target", required=True, type=Path, help="the target repository")
    a.add_argument("--brief", type=Path, help="the run's brief, for a re-plan's call (level 5)")
    a.add_argument(
        "--max-drives",
        type=int,
        default=None,
        help="the most drives of resume this command makes before it stops (default 1000)",
    )
    a.add_argument(
        "--finds-since",
        type=Path,
        default=None,
        help="an earlier run of the same brief, whose find records the first reading is held to",
    )
    a.add_argument(
        "--parts-sheet",
        type=Path,
        default=None,
        help=(
            "the run's parts sheet (level 5): a part an entry lists as on hand is had, with the "
            "values the entry states; every other part is made and found"
        ),
    )
    _add_build_guide(a, "Off here, unless --build-guide is given.")
    a.add_argument("rest", nargs=argparse.REMAINDER, help="-- then resume's own arguments")
    a.set_defaults(func=functools.partial(_autopilot, registrations=registrations))


def _own_commands(registrations: Registrations | None) -> Callable[[Sequence[str]], int]:
    """The orchestrator's own commands as one entry: each drive's ``resume`` goes through it.

    Built from this module's parsers alone, so the driver reaches nothing the top-level command
    also wires (the evaluation's tiers among them).
    """

    def main(argv: Sequence[str]) -> int:
        parser = argparse.ArgumentParser(prog="physgate")
        add_parsers(parser.add_subparsers(dest="command", required=True), registrations)
        args = parser.parse_args(list(argv))
        result: int = args.func(args)
        return result

    return main


def _autopilot(args: argparse.Namespace, registrations: Registrations | None = None) -> int:
    from physgate.orchestrator.autopilot import autopilot  # noqa: PLC0415

    try:
        return autopilot(args, _own_commands(registrations))
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)


def _replan_role(args: argparse.Namespace, run_dir: Path, note: str) -> int:
    """``restart-role --replan --brief``: show the re-plan, or make its one call and print it."""
    try:
        brief = args.brief.read_bytes()
    except OSError as exc:
        return _fail("the brief cannot be read", error=str(exc))

    caller = _replan_caller(os.environ, run_dir)

    try:
        if not args.dry_run:
            # A call a kill left may hold its credential still: removed before this one is made.
            remove_left_credentials(run_dir)
        with on_stop_signals():
            done = replan_role(
                run_dir,
                store_for=lambda config: GitSpecs(
                    RunGit(repo=args.target.resolve(), run_dir=run_dir, run_id=config.run_id)
                ),
                subtask=args.subtask,
                role=args.role,
                note=note,
                by=args.by,
                brief=brief,
                material=material_check(load_run_config(run_dir / "run.json")),
                dry_run=args.dry_run,
                sha256=args.sha256,
                caller=caller,
            )
    except (OrchestratorError, UnicodeDecodeError) as exc:
        context = exc.context if isinstance(exc, OrchestratorError) else {}
        return _fail(str(exc), **context)
    shown = {**done.bound.covered(), "sha256": done.bound.sha256}
    line = done.line
    if line is None:
        _print({"would_replan": shown})
        return 0
    made = {
        "subtask": line.subtask_id,
        "number": line.number,
        "session_id": line.session_id,
        "seq": line.seq,
    }
    if done.restart is None:
        _print(
            {
                "replan_spent": {**made, "cause": line.cause, "detail": line.detail},
                "next": "restart-role without --replan: this restart's call is spent",
            }
        )
        return 1
    _print(
        {
            "replanned": {**made, "spec_sha256": line.spec_sha256},
            "spec": line.spec,
            "difference": done.difference,
            "would_restart": {**done.restart.covered(), "sha256": done.restart.sha256},
            "next": "restart-role --replan --sha256 <this sha256>, with the same note and name",
        }
    )
    return 0


def _gate_events(args: argparse.Namespace) -> int:
    """Print every gate check the run recorded, one JSON line each, in log order.

    Every line carries the run's manifest id (``RunConfig.sha256()``), the same
    digest ``run``/``resume`` print, so a reader can tie a line back to the run
    it came from.
    """
    run_dir = args.run_dir.resolve()
    try:
        found = recorded_gate_events(run_dir / "events.jsonl", run_dir / "run.json")
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    sys.stdout.write(render_jsonl(found))
    return 0


def _ledger(args: argparse.Namespace) -> int:
    """Print the task ledger as recorded, one JSON line each, held to the event log.

    Read without writing: a ledger the event log does not imply is refused, not shown.
    """
    run_dir = args.run_dir.resolve()
    try:
        lines = recorded_ledger(run_dir / "events.jsonl", run_dir / "ledger.jsonl")
    except (OrchestratorError, DesignStateError) as exc:
        return _fail(str(exc), **exc.context)
    sys.stdout.write(render_jsonl(lines))
    return 0


def _assumptions(args: argparse.Namespace) -> int:
    """Print each assumed value the run's merged graph holds and how it got there, as JSON lines.

    The values from the run's graph store, read without writing to it; how each got there from
    its event log (:func:`~physgate.orchestrator.assumptions.kept`).
    """
    run_dir = args.run_dir.resolve()
    path = run_dir / "events.jsonl"
    if not path.is_file():
        return _fail("no run-event log in the run directory", run_dir=str(args.run_dir))
    store = run_dir / "store"
    if not store.is_dir():
        print(json.dumps({"limit": NO_STORE}, sort_keys=True))
        return 0
    graph = {node_id: head[2] for node_id, head in heads(str(store)).items()}
    try:
        listed = assumed.kept(graph, read_events(path))
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    for one in listed:
        row = {
            "assumption": one.assumption.id,
            "value": one.assumption.value,
            "unit": one.assumption.unit,
            **one.assumption.assumed.model_dump(mode="json"),
            "how": one.how,
            "review_reason": one.reason,
        }
        print(json.dumps(row, sort_keys=True))
    if listed:
        # A gate line records a law's inputs only where the law failed, and a pass as a count:
        # which checks read an assumed value cannot be told from the record, so it is not shown.
        print(json.dumps({"limit": GATE_READS_UNKNOWN}, sort_keys=True))
    return 0


#: Why a run directory with no graph store lists nothing.
NO_STORE = "the run directory holds no graph store, so no merged value can be listed"
#: What the list of a run's assumptions cannot say, as its last line says it.
GATE_READS_UNKNOWN = "the gate's records do not say which checks read an assumed value"


def _catches(args: argparse.Namespace) -> int:
    """Print the catch count over every run named, in the window, one JSON line per row.

    A row is aggregated over every run named, per gate mode and check, so unlike
    ``gate-events`` it names no single run's manifest id: an artefact is already
    kept distinct by its own run id (``artefact()`` in ``catches.py``), and a row
    spanning several runs has no one id to attribute to.

    A run directory is a driven run's, an injected-error instrument run's, or that run's
    ``controls`` directory: each run's events are stamped with its own manifest id
    (:func:`_manifest_id`) before they are counted.
    """
    try:
        since = parse_time(args.since) if args.since else None
        until = parse_time(args.until) if args.until else None
    except ValueError as exc:
        return _fail(f"the window is not a UTC date or time: {exc}")
    found: list[GateEvent] = []
    for run_dir in args.run_dirs:
        resolved = run_dir.resolve()
        path = resolved / "events.jsonl"
        if not path.is_file():
            return _fail("no run-event log in the run directory", run_dir=str(run_dir))
        try:
            log = read_events(path)
            found.extend(gate_events(log, _manifest_id(resolved, log)))
        except OrchestratorError as exc:
            return _fail(str(exc), **exc.context)
    for row in catches(found, since=since, until=until):
        print(row.model_dump_json())
    return 0


def _manifest_id(run_dir: Path, log: list[Event]) -> str:
    """The manifest id a run directory's gate events are stamped with.

    A driven run's is its recorded configuration's (``RunConfig.sha256()``). The
    injected-error instrument records ``instrument.json`` in place of ``run.json``, and its
    id is that file's digest, which its log's first line carries; the controls log, in the
    ``controls`` directory beneath it, starts under the same file. The id is held to the log
    it stamps, so a configuration changed after the run is refused, never read as its own.

    Raises:
        RunConfigError: there is no configuration, there are both kinds, the instrument's is
            not one, or it is not the one the log's first line names.
    """
    driven, instrument = run_dir / "run.json", run_dir / INSTRUMENT_CONFIG_NAME
    if run_dir.name == INSTRUMENT_CONTROLS_DIRNAME and not instrument.exists():
        instrument = run_dir.parent / INSTRUMENT_CONFIG_NAME
    if not instrument.is_file():
        return load_run_config(driven).sha256()
    if driven.exists():
        msg = "the run directory holds both a run configuration and an instrument configuration"
        raise RunConfigError(msg, run_dir=str(run_dir))
    raw = instrument.read_bytes()
    try:
        InstrumentConfig.model_validate_json(raw)
    except ValidationError as exc:
        msg = "the instrument configuration is not one the instrument could have written"
        raise RunConfigError(msg, path=str(instrument), reason=first_problem(exc)) from None
    manifest_id = hashlib.sha256(raw).hexdigest()
    started = log[0] if log else None
    if not isinstance(started, RunStarted) or started.config_sha256 != manifest_id:
        msg = "the log's first line does not name the instrument configuration recorded beside it"
        raise RunConfigError(msg, path=str(instrument), manifest_id=manifest_id)
    return manifest_id


def _print(payload: dict[str, object]) -> None:
    print(json.dumps(payload, indent=1, sort_keys=True))


def _say_os_layer(state: Present | Absent, network: Network, *, allowed: bool = False) -> None:
    """Say, where a person sees it, when the OS layer is absent, and whether sessions run anyway.

    ``allowed``: the run's parameters allow role sessions without the layer, for development,
    and nothing else refuses it. And say when the run asks for ``network: none``, which only the
    OS layer can enforce.
    """
    if isinstance(state, Absent):
        what = "no OS protection" if state.no_os_protection else "the OS layer is absent"
        then = (
            "role sessions' shell commands run without it, allowed for development "
            "(os_layer_absent: allow)"
            if allowed
            else "role sessions do not run without it"
        )
        print(f"physgate: {what}: {state.reason}; {then}", file=sys.stderr)
    if network_enforced(network, state) is False:
        print(
            f"physgate: {NETWORK_UNENFORCED}; role sessions' shell commands stay online",
            file=sys.stderr,
        )


def _os_layer_checked(
    envelope: Envelope,
    config: RunConfig,
    layer: Present | Absent,
    listening: Callable[[], tuple[int, ...] | None] = loopback_listeners,
) -> OsLayerChecked:
    """The run's record of the OS layer where this process runs its sessions.

    It says whether the layer is the one the run recorded, and whether the run's
    ``network: none``, if it asks for that, is enforced here. For such a run it also
    records the services listening on the machine's loopback, which the layer keeps an
    offline session from.
    """
    found = listening() if config.network == "none" else None
    _say_listeners(config.network, found)
    return OsLayerChecked(
        **envelope,
        state=layer,
        as_recorded=None if config.os_layer is None else config.os_layer == layer,
        absent_allowed=None
        if isinstance(layer, Present)
        else os_layer_refusal(config, layer) is None,
        network_enforced=network_enforced(config.network, layer),
        loopback_listeners=found,
        loopback_listeners_read=None if config.network != "none" else found is not None,
    )


def _say_listeners(network: Network, found: tuple[int, ...] | None) -> None:
    """Say, for an offline run, what listens on the machine's loopback, or that it is unread."""
    if network != "none":
        return
    if found is None:
        print(
            "physgate: the services listening on this machine's loopback could not be read",
            file=sys.stderr,
        )
    elif found:
        print(
            f"physgate: {len(found)} services listen on this machine's loopback "
            f"(ports {', '.join(map(str, found))}); offline sessions are kept from them by "
            "the OS layer, with local binding off",
            file=sys.stderr,
        )


def _stop_left_review(run_dir: Path) -> int | None:
    """Stop the design review session a killed ``decompose`` left on ``run_dir``, and say so.

    First, whatever the command goes on to do with the directory: a ``decompose`` still refuses
    it, and a ``run`` of a directory with no opening still finds no run in it. A review whose
    streams showed held-out material refuses the command here, this time and every later one:
    the exit status to return, or ``None`` to go on.
    """
    # Every credential this command could hold: a run with no opening names no mode yet.
    held = (os.environ.get(name, "") for name in SECRET_VARIABLE.values())
    left = stop_left_review(run_dir, secrets=tuple(secret for secret in held if secret))
    if left.said is not None:
        print(f"physgate: {left.said}", file=sys.stderr)
    if left.exposed:
        return _fail(
            "a design review a killed decompose left in this run directory showed held-out "
            "material; nothing runs in it",
            run_dir=str(run_dir),
        )
    return None


def _fail(message: str, **context: str) -> int:
    print(json.dumps({"error": message, **context}, sort_keys=True), file=sys.stderr)
    return 2


def _config(args: argparse.Namespace, credential: Credential | None) -> RunConfig:
    # A plan-review bound the file does not name is the run's own, and so are repair resumes; a
    # file that names no sizing hold holds nothing, and one that names no accounting rule halts.
    params = autonomy_named(
        limits_named(
            sizing_restart_named(
                review_repairs_named(plan_review_bounds_named(json.loads(args.params.read_text())))
            )
        )
    )
    ends = getattr(args, "session_limit_end", None)
    if ends is not None:
        params = {**params, SESSION_LIMIT_END: ends}  # a harness round's own word for its trials
    # The git every harness git command will run, first: below 2.42 git ignores the attribute
    # source the harness sets, and the run is refused here. Measured, never chosen.
    found_git = harness_git()
    # Measured, never chosen: a parameters file that names the harness is overruled.
    harness = harness_state(_harness_root())
    require_reportable(harness, reportable=params.get("reportable") is True)
    layer = judge_here(
        claude_version=binary_version(), search_path=session_search_path(claude_binary())
    )
    # Measured, never chosen: the bytes the run executes.
    binary = binaries.measure(claude_binary())
    if params.get("role_python") is not None:
        # Measured, never taken from the parameters: only the path is theirs to name.
        named = params["role_python"]
        if not isinstance(named, str):
            msg = "role_python names the role sessions' interpreter by its path, or is null"
            raise RunConfigError(msg)
        measured = measure_role_python(named, probe=probe_interpreter, harness=_harness_root())
        params = {**params, "role_python": measured}
    if params.get("tool_environment") is not None:
        # Measured, never taken from the parameters: only the interpreter's path, the roots
        # and the native tools' paths are theirs to name.
        measured_tools = measure_named(
            params["tool_environment"],
            forbidden=forbidden_places(
                harness=_harness_root(),
                install=None,
                run_dir=args.run_dir.resolve(),
                target=args.target.resolve(),
            ),
        )
        params = {**params, "tool_environment": measured_tools.model_dump(mode="json")}
    fields = {
        **params,
        "run_id": args.run_id,
        "seed": args.seed,
        "brief_sha256": hashlib.sha256(args.brief.read_bytes()).hexdigest(),
        "target_head": head_of(args.target.resolve(), "HEAD"),
        "claude_version": binary_version(),
        "endpoint": endpoint_of(os.environ.get("ANTHROPIC_BASE_URL")),
        "harness": harness.model_dump(),
        "git_binary": found_git.model_dump(),
        # Measured, never chosen: whether the OS layer runs here for this binary.
        "os_layer": layer.model_dump(),
        # And so whether it enforces the network the parameters ask for.
        "network_enforced": network_enforced(str(params.get("network")), layer),
        # Taken from the register, never from the parameters: the servers a run naming a tool
        # environment offers its sessions, the bound on one answer, and the register's digest.
        "tool_servers": (
            recorded_servers(
                RunLimits.model_validate(params["limits"]).tool_answer_tokens
            ).model_dump(mode="json")
            if params.get("tool_environment") is not None
            else None
        ),
        "binary": binary.model_dump(),
        # Read from the deny the sessions' settings carry, never from the parameters.
        "tool_search": session_tool_search(),
        # Read from what every session is spawned with, never from the parameters.
        "python_bytecode": session_python_bytecode(),
    }
    if "account" in params:
        # Runs may be spread over several accounts: the parameters name the one this run draws
        # on, and the fingerprint recorded with the name is measured from its credential, never
        # taken from the parameters. Anything but a name is left for the validation to refuse.
        named = params["account"]
        fields["account"] = (
            {"name": named, "token_sha256_prefix": fingerprint(credential)}
            if isinstance(named, str) and credential is not None
            else (None if named is None else "")
        )
    if isinstance(fields.get("role_python"), RolePython):
        fields["role_python"] = fields["role_python"].model_dump()
    config = RunConfig.model_validate_json(json.dumps(fields))
    # The plan this run asks for, and every record of it, is held to the run's own sizes.
    set_plan_scale(config.limits.plan_scale)
    if config.escalation_backend is None:
        # A null binding is how a run recorded before the binding existed reads back; a new
        # run names one, or it would be recorded as a run no loop drives.
        msg = "a new run names its escalation backend; none is not a binding"
        raise RunConfigError(msg)
    if config.account is None:
        # A null account is how a run recorded before the field existed reads back.
        msg = "a new run names the account it draws on"
        raise RunConfigError(msg)
    return config


def _harness_root() -> Path | None:
    """The source checkout this orchestrator runs from, or ``None`` if it runs from none."""
    return harness_root()


def _library_root() -> Path | None:
    """Where the curated library is copied from: the checkout this orchestrator runs from.

    Its own function so a test can name a fixture library; nothing a run is given
    on its command line or in its parameters can point it elsewhere.
    """
    return harness_root()


def _install_bin(
    install: Path, run_dir: Path | None = None
) -> tuple[Path, Literal["checked", "built"], float]:
    """The installation's binary: checked against its build, and the run's record, or built.

    Returns the binary, which of the two was done, and how many seconds it took.
    """
    started = time.monotonic()
    if not install.exists():
        return prepare_install(install, _project_root()), "built", time.monotonic() - started
    require_current(install, _project_root())
    if run_dir is not None:
        require_recorded_manifest(install, _recorded_manifest(run_dir, install))
    return install / "bin" / "physgate", "checked", time.monotonic() - started


def _reviewer_setup(
    args: argparse.Namespace,
    config: RunConfig,
    credential: Credential,
    review_root: Path,
    install_bin: Path,
) -> ReviewerSetup:
    """What a run's reviewers are built from, their rubrics read from the source checkout.

    Raises:
        ReviewerNotRegisteredError: there is no checkout to read the rubrics from.
    """
    library = _library_root()
    if library is None:
        msg = "the reviewers' rubrics are read from a source checkout, and there is none"
        raise ReviewerNotRegisteredError(msg)
    return ReviewerSetup.of_run(
        config,
        review_root=review_root,
        repo=args.target.resolve(),
        install_bin=install_bin,
        binary=claude_binary(),
        base_url=os.environ.get("ANTHROPIC_BASE_URL"),
        credential=credential,
        library=library,
    )


def _plan_reviewer(
    args: argparse.Namespace,
    config: RunConfig,
    credential: Credential,
    registrations: Registrations | None,
) -> tuple[PlanReviewer, ReviewInstall] | None:
    """The design reviewer of a run that reviews its plan, and its installation; ``None`` if not.

    Built before the call is spent: a review that could not run would leave the call's tokens
    spent on a run that never starts. The installation is checked against its build, or built,
    as a run's is.

    Raises:
        RunConfigError: the run reviews its plan and names no installation or review root.
        ReviewerNotRegisteredError: no design reviewer is registered, or there is no checkout
            to read its rubric from.
        ReviewRootError: the review root is not one a reviewer may read beneath.
    """
    if config.design_review == "off":
        return None
    if args.install is None or args.review_root is None:
        msg = (
            "a run that reviews its plan names the installation and the place its review "
            "runs under: --install and --review-root"
        )
        raise RunConfigError(msg, design_review=config.design_review)
    review_root = require_review_root(args.review_root)
    install = args.install.resolve()
    install_bin, action, seconds = _install_bin(install)
    setup = _reviewer_setup(args, config, credential, review_root, install_bin)
    factory = design_reviewer if registrations is None else registrations.plan_reviewer_factory
    reviewer = factory(setup, config) if factory is not None else None
    if reviewer is None:
        msg = "a run that reviews its plan needs its design reviewer, and none is registered"
        raise ReviewerNotRegisteredError(msg)
    checked = ReviewInstall(
        path=str(install),
        action=action,
        seconds=seconds,
        entries=manifest_entries(install),
        packages=installed_packages(install),
    )
    return reviewer, checked


def _decompose(args: argparse.Namespace, *, registrations: Registrations | None = None) -> int:
    # A directory another command is driving or decomposing is refused first, by name, before
    # anything of it is removed or stopped: the plan's review this command would stop as what a
    # killed decompose left is, there, a live decompose's own. Then, a decomposition killed
    # outright having left its calls' and its review's credential files: those no process runs
    # as any more are removed, before anything else, any other refusal included, as ``run`` does.
    # A directory not yet made holds nothing to stop or remove: the command stops no review in
    # it, and locks it once it has made it.
    review_root = getattr(args, "review_root", None)
    swept = None if review_root is None else review_root_path(review_root)
    try:
        # Its call and its plan's review put a credential on disk too: a stop signal removes it.
        with driving_alone(args.run_dir.resolve(), swept) as there, on_stop_signals():
            return _decompose_run(args, registrations=registrations, was_there=there)
    except RunDrivenError as exc:
        return _fail(str(exc), **exc.context)


def _decompose_run(
    args: argparse.Namespace, *, registrations: Registrations | None, was_there: bool = True
) -> int:
    try:
        # The credential first, from the mode the parameters name: a run whose mode
        # has no secret in the environment is refused before anything else happens.
        mode = json.loads(args.params.read_text()).get("auth")
        known = isinstance(mode, str) and mode in SECRET_VARIABLE
        credential = credential_for(mode, os.environ) if known else None
        config = _config(args, credential)
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    except ValidationError as exc:
        return _fail(
            "the run parameters are not a complete configuration", reason=first_problem(exc)
        )
    if credential is None:  # the configuration validated, so the mode is a known one
        return _fail("the run parameters name no auth mode")
    assert config.os_layer is not None  # measured above, for every new run
    why = os_layer_refusal(config, config.os_layer)
    _say_os_layer(config.os_layer, config.network, allowed=why is None)
    if why is not None:
        return _fail(why)
    facts = RunFacts(
        config=config,
        os_layer=config.os_layer,
        shell_sessions=True,
        new_run=True,
        run_dir=args.run_dir.resolve(),
        # Where the plan's review would run, as every reader takes it, when one is named.
        review_root=None if args.review_root is None else review_root_path(args.review_root),
    )
    refused = refusals(facts)
    if refused:
        return _fail("the run may not start", requirements="; ".join(refused))
    # Looked at before anything of this run is there; said right before its first model call, once
    # nothing refuses it any more, and only once however many calls it makes.
    untold = iter(warnings(facts))

    def told_then_called(*of: Any, **given: Any) -> Outcome:  # noqa: ANN401
        for said in untold:
            print(f"physgate: warning: {said}", file=sys.stderr, flush=True)
        return call(
            *of,
            config=config,
            base_url=os.environ.get("ANTHROPIC_BASE_URL"),
            credential=credential,
            **given,
        )

    if config.reportable:
        # A run whose numbers may be reported runs only the build listed for its version and
        # this machine's platform, so its numbers name the bytes that produced them.
        assert config.binary is not None  # measured above, for every new run
        try:
            binaries.require_listed(config.claude_version, config.binary)
        except OrchestratorError as exc:
            return _fail(str(exc), **exc.context)
    run_dir = args.run_dir.resolve()
    # A directory that was not there when the command began holds no review a killed decompose
    # left: one in it now is a live decompose's, made since, and is not this command's to stop.
    if was_there and (left_exposed := _stop_left_review(run_dir)) is not None:
        return left_exposed
    try:
        # Every role the run can plan must be in the role register and have its curated
        # content, before the one model call is spent: without either it could never be
        # dispatched.
        require_registered(config.models.roles)
        curated = read_library(_library_root(), config.models.roles)
        if config.skills == "off":
            # A target the arm could not keep its skill files out of, refused before the call too.
            require_no_skill_file(args.target.resolve(), config.target_head, skill_files(curated))
        # And a target whose ignore rules would keep the harness's own files out of its commits.
        left_out = skill_files(curated) if config.skills == "off" else {}
        library = (curated.keys() | series_library().keys()) - left_out.keys()
        require_nothing_ignored(args.target.resolve(), config.target_head, library)
    except (LibraryError, OrchestratorError) as exc:
        return _fail(str(exc), **exc.context)
    try:
        # Refused unless fresh and holding only its own; then the parameters, which name the
        # held-out canaries, recorded first with the target (where its clone lies in the run
        # directory, it is the decomposition's own).
        named = None if args.review_root is None else review_root_path(args.review_root)
        open_decomposition(
            run_dir, params=args.params, target=args.target, brief=args.brief, review_root=named
        )
        # Held while the calls and the review run: no other command's sweep takes a planner that
        # runs for one a kill left, nor removes a login file written before its call starts. A
        # directory that was there when the command began is held alone already.
        with driving(run_dir):
            reviewing = _plan_reviewer(args, config, credential, registrations)
            # The root the reviewer runs under, as every reader takes it: recorded before the
            # review runs, so a later command looks for this run's reviews where they are.
            review_root = (
                review_root_path(args.review_root)
                if reviewing is not None and args.review_root is not None
                else None
            )
            if review_root is not None:
                record_review_root(run_dir, review_root)
            # Decoded once, from the bytes the run's digest names: the call and the review read
            # alike.
            brief = args.brief.read_bytes().decode("utf-8")
            made = decompose_in_rounds(
                brief,
                config=config,
                run_dir=run_dir,
                target_repo=args.target.resolve(),
                library=_library_root(),
                reviewing=reviewing,
                check=material_check(config),
                make_call=told_then_called,
                # The reviewer's own root, as it takes it: a review's record names its session
                # there.
                review_root=review_root,
            )
    except (OrchestratorError, ReviewError) as exc:
        # Rounds that ended void on the account's usage limit wait for its reset, as a run halted
        # on it does: the decomposition is made again after it, into a fresh directory.
        on_limit = rounds_on_the_limit(run_dir) if isinstance(exc, DecompositionError) else None
        if on_limit is not None:
            return _waiting({"error": str(exc), **exc.context, **limit_words(*on_limit)})
        return _fail(str(exc), **exc.context)
    record, reviewed = made.record, made.reviewed
    subtasks = [line.id for line in record.ledger.read_all()]
    halt = record.state.halted
    record.close()
    printed: dict[str, object] = {
        "run_id": config.run_id,
        "decomposed": made.ok,
        "cause": made.cause,
        "detail": made.detail,
        "subtasks": subtasks,
    }
    if reviewed is not None:
        # Said only for a run that reviews its plan, so what any other run prints is unchanged.
        printed["plan_review"] = (
            reviewed.result.verdict
            if reviewed.result is not None
            else reviewed.unavailable.cause
            if reviewed.unavailable is not None
            else "held_out_exposed"
        )
    if made.cause == LIMIT_CAUSE and halt is not None:
        # A call stopped by the account's usage limit: the words and the exit of a run halted on
        # it, so a script waits for the reset and decomposes again, into a fresh directory.
        _print(printed | limit_words(halt.ts, halt.usage_limit))
        return EXIT_WAITING_FOR_LIMIT
    _print(printed)
    # A review whose stream showed held-out material, or whose account halts the run, halted it:
    # nothing will be dispatched.
    halted_on_review = reviewed is not None and (
        reviewed.exposed
        or (reviewed.unreconciled is not None and config.accounting_mismatch == "halt")
    )
    return 0 if made.ok and not halted_on_review else 1


def _project_root() -> Path:
    """The source checkout the installation is built from."""
    root = Path(physgate.__file__).resolve().parents[2]
    if not (root / "pyproject.toml").exists():
        msg = "no source checkout to build the hooks' installation from; build it first"
        raise InvocationError(msg, looked_in=str(root))
    return root


def _recorded_manifest(run_dir: Path, install: Path) -> str | None:
    """The manifest digest this run first recorded for ``install``, if it recorded one."""
    for event in read_events(run_dir / "events.jsonl"):
        if (
            isinstance(event, EnvironmentRecorded)
            and event.facts.path == str(install)
            and event.facts.manifest_sha256 is not None
        ):
            return event.facts.manifest_sha256
    return None


def _packages_to_record(run_dir: Path, install: Path) -> tuple[InstalledPackage, ...] | None:
    """The installation's packages, for the run's first installation line; ``None`` after it.

    Where that line already lists them, the installation is held to the list, wherever it lies.
    A run whose first line lists none was recorded before the list existed: it is held to none,
    and gains none, since what its earlier sessions ran on is not known.

    Raises:
        InvocationError: the installation holds other packages than the run recorded.
    """
    first = first_install(read_events(run_dir / "events.jsonl"))
    if first is None:
        return installed_packages(install)
    if first.packages is not None:
        require_recorded_packages(install, installed_packages(install), first.packages)
    return None


def _quarantine_request(args: argparse.Namespace) -> tuple[str, str, str] | None:
    """The operator's ``--quarantine`` as (session id, who, why); who is the OS user."""
    session = getattr(args, "quarantine", None)
    why = (getattr(args, "quarantine_why", None) or "").strip()
    if session is None:
        return None
    if not why:
        msg = "--quarantine needs --quarantine-why: who set it aside is recorded with why"
        raise RunStateError(msg, session_id=session)
    return session, getpass.getuser(), why


def material_check(config: RunConfig) -> CanaryCheck:
    """What the loop holds a person's words to before they reach a role session (ARCH-133).

    The run's held-out canaries, and every canary the harness's rubric promotions recorded:
    the same sets a session's own stream is held to.
    """
    harness = harness_root()
    rubric = canaries(harness / KNOWLEDGE_ROOT / PROMOTIONS_NAME) if harness else frozenset()
    return CanaryCheck(held_out=frozenset(config.held_out_canaries), review_material=rubric)


def _confirm_request(args: argparse.Namespace) -> tuple[tuple[str, ...], str | None]:
    """The operator's ``--confirm`` items, and who confirms them: the OS user, or no one.

    A command-line flag only, never read from a file a session could write: what it confirms
    is a decision a session's own shell may have written (ARCH-133).
    """
    confirm = tuple(getattr(args, "confirm", None) or ())
    return confirm, getpass.getuser() if confirm else None


def _waiting(said: Mapping[str, object]) -> int:
    print(json.dumps(said, sort_keys=True), file=sys.stderr)
    return EXIT_WAITING_FOR_LIMIT


def _drive(args: argparse.Namespace, *, resume: bool, registrations: Registrations | None) -> int:
    """``run`` and ``resume``, as the run's one driver, under the stop-signal guard.

    A run that another command is driving is refused first, by name, before anything of it is
    removed, stopped or written: the sessions a resume finds running are stopped as a dead
    driver's leftovers, and here they are a live driver's own. Then, a run killed mid-session
    having left its sessions' credential files: those of the sessions no longer running, its
    reviewers' included, are removed, before anything else, any other refusal included
    (``stop_signals``).
    """
    run_dir = args.run_dir.resolve()
    review_root = getattr(args, "review_root", None)
    swept = None if review_root is None else review_root_path(review_root)
    try:
        # Held alone for as long as this command drives the run: no second driver takes its
        # sessions for leftovers, and no other command's sweep removes a file.
        with driving_alone(run_dir, swept) as there, on_stop_signals():
            return _drive_run(args, resume=resume, registrations=registrations, was_there=there)
    except RunDrivenError as exc:
        return _fail(str(exc), **exc.context)


def _drive_run(
    args: argparse.Namespace,
    *,
    resume: bool,
    registrations: Registrations | None,
    was_there: bool = True,
) -> int:
    limit_reset = bool(getattr(args, "limit_reset", False))
    replaced_word = bool(getattr(args, "credential_replaced", False))
    if resume:
        # A run waiting for the account's usage limit, resumed before it may go on: refused before
        # anything is built, stopped, written or started, with the instant to try again after.
        waiting = limit_wait(args.run_dir.resolve(), utc_now(), limit_reset=limit_reset)
        if waiting is not None:
            return _waiting(waiting)
    if registrations is None:
        try:
            registrations = default_registrations()
        except GateError as exc:  # a gate that cannot be built stops the run here
            return _fail(str(exc), **exc.context)
    run_dir = args.run_dir.resolve()
    try:
        # The root the run recorded, before anything is stopped or spawned: beneath another, none
        # of its reviews would be found.
        require_recorded_review_root(run_dir, args.review_root)
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    # As a decompose: nothing was left in a directory that was not there when this began.
    if was_there and (left_exposed := _stop_left_review(run_dir)) is not None:
        return left_exposed
    try:
        config = load_run_config(run_dir / "run.json")
        # The recorded mode decides which secret the run needs; a resume cannot change it.
        credential = credential_for(config.auth, os.environ)
        # The gate and the reviewers first: without them nothing else is worth building.
        require_gate(config, registrations.gate)
        # Where reviews are prepared: refused before any is, if a reviewer reading a path
        # beneath it could tell what it is reading, or it sits inside a checkout.
        review_root = require_review_root(args.review_root)
        install = args.install.resolve()
        reviewers = registrations.reviewers
        if not reviewers and registrations.reviewer_factory is not None:
            setup = _reviewer_setup(
                args, config, credential, review_root, install / "bin" / "physgate"
            )
            reviewers = registrations.reviewer_factory(setup)
        refuse_unregistered(config, registrations.gate, reviewers)
        # The binding the run recorded, through the register, before anything is built.
        escalation = escalation_for(config)
        # The same provider, or the run's numbers would mean something else.
        require_endpoint(config, os.environ.get("ANTHROPIC_BASE_URL"))
        # A git at 2.42 or later, before the first guard that runs git: the floor alone. The
        # recorded binary is not held to; a run or resume uses whichever git this process
        # resolves.
        harness_git()
        # The same code: a run continued on other code is two runs under one name.
        require_harness(config, harness_state(_harness_root()))
        # The same binary, by its bytes, and the same account: a run continued on another
        # build or on another account's limits is not the run that was recorded.
        if config.binary is not None:
            binaries.require_same(config.binary, binaries.measure(claude_binary()))
        if not (run_dir / "events.jsonl").exists():
            if replaced_word:
                msg = "a credential is replaced only for a run halted on a refused credential"
                raise RunStateError(msg, run_dir=str(run_dir))
            require_same_account(config, credential)
            msg = "the run was never started; decompose it first"
            raise RunStateError(msg, run_dir=str(run_dir))
        run = RunGit(repo=args.target.resolve(), run_dir=run_dir, run_id=config.run_id)
        # Before anything reads or moves a branch: another repository may hold one of this name.
        run.require_own_target()
        replaced = _credential_replaced(run_dir, config, credential, word=replaced_word)
        if replaced is None:
            in_effect = account_in_effect(config, read_events(run_dir / "events.jsonl"))
            require_same_account(config, credential, in_effect=in_effect)
        install_bin, action, checked_in = _install_bin(install, run_dir)
        packages = _packages_to_record(run_dir, install)
        finish_move(GitSpecs(run), run_dir)  # a restart a killed process recorded and did not move
        store_root = run_dir / "store"
        keeper = StoreKeeper(run, store_root, assumptions=config.assumptions == "on")
        quarantine = _quarantine_request(args)
        dispatcher = ClaudeDispatcher(
            config=config,
            run=run,
            store_root=store_root,
            install_bin=install_bin,
            binary=claude_binary(),
            base_url=os.environ.get("ANTHROPIC_BASE_URL"),
            credential=credential,
            review_root=review_root,
            quarantine=quarantine,
            # Each role session's tool servers, as the run recorded them; offered only where
            # the OS layer contains them.
            tool_servers=server_launches(config),
        )
        loop = Loop(
            config=config,
            run_dir=run_dir,
            gate=registrations.gate,
            reviewers=reviewers,
            dispatcher=dispatcher,
            changes=GitChangeChecker(
                run,
                store_root,
                module_dirs_of(read_events(run_dir / "events.jsonl")),
                environment=dispatcher.held_tool_environment,
                withheld=dispatcher.regeneration_withheld,
                assumptions=config.assumptions == "on",
                limits=config.limits,
                finds=config.autonomy == "level5",
            ),
            merger=GitMerger(run, removal_timeout_s=REMOVAL_TIMEOUT_S),
            graph=keeper,
            escalation=escalation,
            material=material_check(config),
        )
    except (OrchestratorError, ReviewError) as exc:
        return _fail(str(exc), **exc.context)
    layer = dispatcher.os_layer()
    # Said here; refused by the loop, which records the layer's line first.
    _say_os_layer(layer, config.network, allowed=os_layer_refusal(config, layer) is None)
    refused = refusals(
        RunFacts(
            config=config,
            os_layer=layer,
            shell_sessions=True,
            run_dir=run_dir,
            review_root=review_root,
        )
    )
    if refused:
        loop.close()
        keeper.close()
        return _fail("the run may not continue", requirements="; ".join(refused))
    try:
        # Recorded before anything runs under it: a run opened before the record existed is
        # driven as it always was, and every later command is held to the root it names now.
        record_review_root(run_dir, review_root)
        # The check ran before the log was open; it is recorded now, before any spawn.
        loop.record.emit(
            InstallChecked(
                **loop.record.envelope(),
                path=str(install),
                action=action,
                seconds=checked_in,
                entries=manifest_entries(install),
                packages=packages,
            )
        )
        loop.record.emit(_os_layer_checked(loop.record.envelope(), config, layer))
        confirm, confirmed_by = _confirm_request(args)
        word = getpass.getuser() if limit_reset else None
        step = (
            loop.resume(
                confirm=confirm,
                confirmed_by=confirmed_by,
                limit_reset_by=word,
                credential_replaced=replaced,
            )
            if resume
            else loop.run()
        )
        account = TokenAccount.from_events(loop.log.events)
        account.assert_no_routing()
    except LimitNotResetError as exc:
        return _waiting({"error": str(exc), "step": WAITING_FOR_LIMIT, **exc.context})
    except (OrchestratorError, RecordMovedError) as exc:
        # A record no longer the file its writer holds is written no more: the run stops here,
        # and its next command finds it as it was left.
        return _fail(str(exc), **exc.context)
    finally:
        loop.close()
        keeper.close()
    printed, status = printed_step(step.kind, loop.state)
    _print(
        {
            "run_id": config.run_id,
            # Every number printed here names the record it came from: the run
            # configuration's digest, which the run's first line also carries.
            "manifest_id": config.sha256(),
            # A run halted on the account's usage limit prints ``waiting_for_limit``, its reset and
            # the instant to resume after; every other step prints as it always has.
            **printed,
            "subtasks": {k: v.status for k, v in loop.state.subtasks.items()},
            # Each builder held while the module whose design it implements has not merged, and
            # why; left out where none is, so every other run prints as it always has.
            **held_builders(loop.state),
            "open_queue_items": [item.item_id for item in loop.queue.open_items()],
            "tokens": {k: v.total() for k, v in account.by_kind().items()},
            # Both fingerprints, where a person's word replaced a refused credential: left out
            # otherwise, so every other run prints as it always has.
            **_replacement_said(loop.log.events, replaced),
        }
    )
    return status


def _credential_replaced(
    run_dir: Path, config: RunConfig, credential: Credential, *, word: bool
) -> CredentialReplaced | None:
    """The replacement a person's word makes, or ``None`` where no word is given or needed.

    Only for a run that stands halted on a refused credential, read from its own log; with the
    word, the run goes on on the secret given now, both fingerprints recorded. The same secret
    as before needs no word, and none is recorded.

    Raises:
        RunStateError: the word given for a run that does not stand halted on a refused
            credential.
    """
    if not word:
        return None
    events = read_events(run_dir / "events.jsonl")
    halted = replay(events).halted
    if halted is None or halted.reason != "credential_refused":
        msg = "a credential is replaced only for a run halted on a refused credential"
        raise RunStateError(msg, run_dir=str(run_dir))
    was = account_in_effect(config, events)
    now = fingerprint(credential)
    if was is None or was == now:
        return None
    return CredentialReplaced(was=was, now=now, by=getpass.getuser())


def _replacement_said(
    events: Sequence[Event], replaced: CredentialReplaced | None
) -> dict[str, object]:
    """What the resume prints of a replaced credential: both fingerprints, once recorded."""
    if replaced is None:
        return {}
    recorded = any(isinstance(e, Resumed) and e.credential_replaced == replaced for e in events)
    if not recorded:
        return {}
    return {"credential_replaced": replaced.model_dump(mode="json")}


def _incident_resolve(args: argparse.Namespace) -> int:
    try:
        resolved = resolve(args.run_dir, by=args.by, reason=args.reason)
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    _print({"resolved": resolved.model_dump(mode="json")})
    return 0


def _queue_list(args: argparse.Namespace) -> int:
    try:
        listing = queue_listing(args.run_dir.resolve())
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    _print(with_what_each_decision_does(listing, args.run_dir.resolve()))
    return 0


def _queue_review(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.resolve()
    try:
        # The log first: whatever it names was in the queue before, so a run that is going on
        # meanwhile only adds items to the queue that the log read here does not name.
        events = events_of_run(run_dir)
        if not events:
            return _fail("no run-event log in the run directory", run_dir=str(args.run_dir))
        found = review_run(events, read_queue(run_dir))
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    if args.json:
        _print(review_json(found))
    else:
        print(review_text(found))
    return 0


_WHOLE_NUMBER = re.compile(r"[+-]?[0-9]+")


def _parts_body(declared: list[str] | None, texts: list[str] | None) -> PartsBody | None:
    """What ``--declare`` and ``--text`` state of a part, held to the one body's rules.

    ``None`` where neither is given. Each ``--declare`` is ``name=value:unit``: the name ends at
    the first equals sign and the value at the next colon, so a unit holds whatever follows.

    Raises:
        QueueError: a declaration is not of that form, repeats a name, or states a value that
            is not a number; the body's own rules are the function's, and refuse the rest.
    """
    if not declared and not texts:
        return None
    stated: dict[str, dict[str, object]] = {}
    for entry in declared or ():
        name, equals, rest = entry.partition("=")
        number, colon, unit = rest.partition(":")
        if not equals or not colon:
            msg = "a declaration is name=value:unit"
            raise QueueError(msg, declare=entry[:80])
        if name in stated:
            msg = "a declaration names each quantity once"
            raise QueueError(msg, name=name[:80])
        try:
            value: int | float = int(number) if _WHOLE_NUMBER.fullmatch(number) else float(number)
        except ValueError:
            msg = "a declaration's value is a number"
            raise QueueError(msg, declare=entry[:80]) from None
        stated[name] = {"value": value, "unit": unit}
    try:
        return PartsBody.model_validate({"declared": stated, "texts": tuple(texts or ())})
    except ValidationError as exc:
        msg = "the values the part is declared with are not ones the queue can record"
        raise QueueError(msg, reason=first_problem(exc)) from None


def _queue_parts(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.resolve()
    decided: list[dict[str, object]] = []
    try:
        view = read_queue(run_dir)
        for item in view.open_items():
            if item.source != "parts":
                continue
            digest = view.digests[item.item_id]
            record = record_decision(
                run_dir,
                item.item_id,
                person=PersonDecision(verb="choose", note=None, position="find"),
                resolved_by=args.by,
                shown=ShownItem(
                    item_sha256=digest, trajectories=statuses_now(run_dir, item.item_id)
                ),
            )
            decided.append(record.model_dump())
    except (OrchestratorError, ValidationError) as exc:
        if isinstance(exc, ValidationError):
            return _fail("the decision is not one the queue can record", reason=first_problem(exc))
        return _fail(str(exc), **exc.context)
    _print({"resolved": decided})
    return 0


def _queue_resolve(args: argparse.Namespace) -> int:
    run_dir = args.run_dir.resolve()
    try:
        if args.decision is not None:
            if args.sha256 is not None or args.note is not None:
                msg = "free text binds to nothing: give a verb to bind it, or leave out the rest"
                raise QueueError(msg, item=args.item)
            record = record_decision(
                run_dir, args.item, decision=args.decision, resolved_by=args.by
            )
        else:
            if args.sha256 is None:
                msg = "a decision with a verb names the item line it was taken on: give --sha256"
                raise QueueError(msg, item=args.item)
            try:
                person = PersonDecision(
                    verb="choose" if args.choose else "approve" if args.approve else "reject",
                    note=args.note,
                    position=args.choose,
                    parts=_parts_body(args.declare, args.text),
                )
                shown = ShownItem(
                    item_sha256=args.sha256, trajectories=statuses_now(run_dir, args.item)
                )
            except ValidationError as exc:
                msg = "the decision is not one the queue can record"
                raise QueueError(msg, reason=first_problem(exc)) from None
            record = record_decision(
                run_dir, args.item, person=person, resolved_by=args.by, shown=shown
            )
    except OrchestratorError as exc:
        return _fail(str(exc), **exc.context)
    _print({"resolved": record.model_dump()})
    return 0
