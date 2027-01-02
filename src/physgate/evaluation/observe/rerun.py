"""A rerun of a recorded run, and the comparison that says whether it reproduced.

A rerun is the recorded run made again from its own record: the same brief (held
to its recorded digest), the same seed and parameters, on the same harness
commit, against the same target head and endpoint, under a new run id. It goes
through the orchestrator's own commands, ``decompose`` then ``run``, so nothing
about how a run is made is reimplemented here. Anything the rerun cannot hold
equal is refused before a model is called: a rerun on other code, another
binary, another endpoint or other tools is a second run, not a rerun.

The comparison is ``compare_runs``, at the level ``sequence.level_of`` sets from
the recorded endpoint. Both levels are always computed and reported; the
verdict is the one the level names.

**A run a second process took over** (a ``resumed`` line in either log) cannot
match a run that was never interrupted line for line, since only one of them
holds the lines the resume wrote. At the exact level it is judged by its own
rule, ``exact_to_resume``: the ledger, the queue and its decisions, the graph
journal, every git tree and the decision sequence exactly; the event log exactly
up to the first ``resumed`` line, whose position must be the log's first
divergence. Anything that parts earlier fails.

**At the decisions level a pause is no difference** between two ended runs: a halt on the
account's usage limit, on a refused credential or on a failed machine that a resume took on, with
what the resume took again (``sequence.scored_steps``). Each one left out is named in the
comparison and said beside the verdict. Any other stop is a difference.

**A run that has not ended is compared with no other** (``cost.require_ended``): one
that paused on the account's usage limit, waits for a person or was stopped midway
lacks steps it has yet to take, and each would read as a difference.

**But a rerun that stopped after it had decided otherwise did not reproduce the run**, and
nothing it does later changes that. Where it stopped for a person, or halted, it is judged by a
rule of its own, ``decisions_to_stop``: on the decision steps that both runs hold whole, at
either level (``sequence.parted_before_stop``). A step that differs there is a difference, with
the rerun's stop said beside it. Where none does there is no verdict. The exact records are not
compared, since the lines the rerun has yet to write would part them all. The recorded run must
have ended, always.

A rerun that is already on disk is compared by ``on_disk.compare_on_disk``.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from physgate.evaluation.observe.cost import PLAN_MADE_AGAIN, StoppedOn, require_ended
from physgate.evaluation.observe.exceptions import NotEndedError, RerunError
from physgate.evaluation.observe.manifest import read_manifest
from physgate.evaluation.observe.sequence import (
    RECORDS,
    Divergence,
    Level,
    Pause,
    PauseKind,
    RunView,
    answered_otherwise,
    decisions,
    event_position,
    first_divergence,
    level_of,
    log_lines,
    parted_before_stop,
    same_beside_stops,
    scored_steps,
)
from physgate.orchestrator.cli import Registrations, _harness_root
from physgate.orchestrator.dispatch import probe_interpreter
from physgate.orchestrator.events import RestartReplanned, SubtaskRestarted, read_events
from physgate.orchestrator.exceptions import OrchestratorError
from physgate.orchestrator.git import head_of
from physgate.orchestrator.role_python import require_same
from physgate.orchestrator.run_config import (
    RunConfig,
    harness_state,
    require_endpoint,
    require_harness,
)
from physgate.orchestrator.tool_environment import forbidden_places, hold_before_session
from physgate.orchestrator.waiting import EXIT_WAITING_FOR_LIMIT
from physgate.oslayer.harness_temp import harness_temp_dir

#: The configuration fields ``decompose`` measures or is given on its command line;
#: every other field is a parameter, passed as the recorded run had it.
MEASURED = frozenset(
    {
        "run_id",
        "seed",
        "brief_sha256",
        "target_head",
        "claude_version",
        "endpoint",
        "harness",
        "git_binary",
        "os_layer",
        "binary",
    }
)

#: The account a rerun names when the recorded run predates the field and named none.
UNRECORDED_ACCOUNT = "not-recorded"


#: How a rerun gets its verdict once it has ended, said where it has none yet.
ONCE_ENDED = (
    "Once it has ended, `physgate rerun <recorded> --compare-only <rerun>` compares it with the "
    "recorded run, with no model call"
)
#: Said of a run that stopped for a person. Where the run it was made from did not, the stop is
#: itself where the two part, and trying again until one passes would hide it.
KEPT = (
    "It is kept and is not replaced by another try: it stopped where a person is needed, which "
    "can itself be where it parts from the recorded run"
)
#: Said of a rerun that wrote that it stopped: it was compared as far as it came.
NOTHING_DIFFERS = "No decision step that both runs hold differs, so there is no verdict"
#: By what the rerun stopped on. Another try is offered only where the account's usage limit
#: stopped it, which says nothing of what the rerun decided.
RERUN_ADVICE: Mapping[str, str] = {
    "usage_limit": (
        f"{NOTHING_DIFFERS}. {ONCE_ENDED}. For a run on a real model the pause is then left out "
        "and said beside the verdict. For one on a scripted endpoint it counts as a difference: "
        "for a verdict with no pause in it, make the rerun again under a new run id"
    ),
    "plan_usage_limit": "For its verdict, make the rerun again under a new run id",
    "person": f"{NOTHING_DIFFERS}. {KEPT}. {ONCE_ENDED}",
    "fault": (
        f"{NOTHING_DIFFERS}. {ONCE_ENDED}. The halt then counts as a difference, but for a run on "
        "a real model whose record says that the credential was refused or the machine failed: "
        "there it is left out and said beside the verdict"
    ),
    "midway": ONCE_ENDED,
}
#: What a rerun can have stopped on and still be judged on what it did: it wrote that it stopped.
#: One stopped midway may still be going, and a plan the limit stopped is made again.
JUDGED_STOPS: frozenset[StoppedOn] = frozenset({"usage_limit", "person", "fault"})
#: How a pause that was left out is said, by what it was for.
PAUSED_FOR: Mapping[PauseKind, str] = {
    "usage_limit": "the account's usage limit",
    "credential_refused": "a refused credential",
    "machine": "a failed machine",
}
#: How a comparison is judged: exactly; exactly up to where a second process took
#: the run over; on its decisions alone; or, for a rerun that stopped and has not ended, on the
#: decisions both runs hold.
Rule = Literal["exact", "exact_to_resume", "decisions", "decisions_to_stop"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Comparison(_Frozen):
    """Two runs' records side by side: where each parts, and whether that is a reproduction."""

    recorded_manifest_id: str
    rerun_manifest_id: str
    recorded_run_id: str
    rerun_run_id: str
    level: Level
    #: Per record of the exact level, its first divergence, or ``None``. Empty for a rerun that
    #: has not ended: the lines it has yet to write are no difference.
    exact: dict[str, Divergence | None]
    #: The first divergence in the decision sequence, or ``None``.
    decisions: Divergence | None
    decisions_compared: int
    #: The position of the first ``resumed`` line in either run's log; ``None`` when
    #: neither run was taken over by a second process.
    resumed_at: Annotated[int, Field(ge=0)] | None
    #: What a rerun that has not ended stopped on; ``None`` for one that has ended.
    stopped_on: StoppedOn | None = None
    #: The pauses left out of the comparison of two ended runs' decisions, each run's own. Always
    #: empty at the exact level, which leaves none out.
    pauses_recorded: tuple[Pause, ...] = ()
    pauses_rerun: tuple[Pause, ...] = ()
    #: Whether two ended runs took the same decision steps with every stop, and what a resume
    #: took again, left out, and at the exact level whether every record but the event log is the
    #: same too; ``None`` where neither stopped, or the rerun has not ended. It is said beside the
    #: verdict and decides nothing.
    same_beside_stops: bool | None = None
    #: The queue items a person answered in both runs and not alike, the run's own id left out of
    #: theirs. It is said beside the verdict and decides nothing.
    answered_otherwise: tuple[str, ...] = ()
    #: What neither record, or only one, holds, so that it could not be held equal. Found only
    #: for a rerun read from disk.
    not_recorded: tuple[str, ...] = ()
    #: What the two records hold otherwise that no rerun is held to. As above.
    measured_otherwise: tuple[str, ...] = ()

    @property
    def rerun_ended(self) -> bool:
        """Whether the rerun has ended."""
        return self.stopped_on is None

    @property
    def notes(self) -> tuple[str, ...]:
        """What a reader of the verdict has to know beside it, in plain words."""
        said = []
        if self.stopped_on is not None:
            said.append(
                "the rerun has not ended: it was judged on the decision steps that both runs hold "
                "whole, and it had decided otherwise before it stopped"
            )
        if self.pauses_recorded or self.pauses_rerun:
            named = "; ".join(
                _said_of(pause, run)
                for run, pauses in (
                    ("the recorded run", self.pauses_recorded),
                    ("the rerun", self.pauses_rerun),
                )
                for pause in pauses
            )
            said.append(f"left out of the comparison, as no difference: {named}")
        if self.same_beside_stops and not self.reproduced:
            covers = (
                "this is said of the decision steps alone"
                if self.level == "decisions"
                else "the ledger, the queue, the journal and the git trees are the same too, and "
                "the event logs are not compared past the first line that differs"
            )
            said.append(
                "the two runs took the same decision steps but for where one of them stopped or "
                "had a session fail, or for what it took again after that, which the rule that "
                f"judged them counts as a difference; {covers}"
            )
        if self.answered_otherwise:
            said.append(
                f"a person answered {', '.join(self.answered_otherwise)} otherwise in the two "
                "runs: what differs after that can follow from the answer"
            )
        if self.not_recorded:
            said.append(
                f"the records do not hold {', '.join(self.not_recorded)}: whether the two runs "
                "had the same could not be checked"
            )
        if self.measured_otherwise:
            said.append(
                f"the two records differ in {', '.join(self.measured_otherwise)}, which a rerun "
                "measures again and is not held to"
            )
        return tuple(said)

    @property
    def rule(self) -> Rule:
        """Which rule the verdict is given by."""
        if self.stopped_on is not None:
            return "decisions_to_stop"
        if self.level == "decisions":
            return "decisions"
        return "exact" if self.resumed_at is None else "exact_to_resume"

    @property
    def reproduced(self) -> bool:
        """Whether the rerun reproduced the run, by its rule.

        Under ``exact_to_resume`` every record but the event log must match, and so
        must the decisions; the log must match up to the first ``resumed`` line, and
        its first divergence, if it has one, must be that line. A divergence earlier
        in the log fails, and so does one after it that the log's first divergence
        hides from nothing else: the other records still have to match.
        """
        if self.rule in ("decisions", "decisions_to_stop"):
            return self.decisions is None
        if self.decisions is not None:
            return False
        if any(d is not None for name, d in self.exact.items() if name != "events"):
            return False
        events = self.exact["events"]
        if events is None:
            return True
        return self.rule == "exact_to_resume" and events.index == self.resumed_at

    @property
    def first(self) -> Divergence | None:
        """The divergence that decides the verdict, if there is one."""
        if self.level == "exact" and self.stopped_on is None:
            found = next((self.exact[r] for r in RECORDS if self.exact[r] is not None), None)
            return found or self.decisions
        return self.decisions


def _said_of(pause: Pause, run: str) -> str:
    """One pause in plain words: whose, what for, where, and what was taken again after it."""
    what = PAUSED_FOR[pause.kind]
    if pause.kind == "machine":
        what = f"{what} ({pause.cause})"
    again = pause.taken_again
    steps = f", with {again} decision step{'s' * (again != 1)} taken again after it"
    return (
        f"a pause of {run} on {what}, in {pause.subtask_id} at event line {pause.seq}"
        f"{steps if again else ''}"
    )


def compare_runs(recorded: Path, rerun: Path) -> Comparison:
    """Compare a rerun's records with the recorded run's.

    Raises:
        NotEndedError: the recorded run has not ended; or the rerun has not, and it did not
            stop for a person or halt, or no step that both hold differs.
        ManifestError: either directory does not hold a complete run.
    """
    require_ended(recorded)
    try:
        require_ended(rerun)
    except NotEndedError as exc:
        return _compare_stopped(recorded, rerun, exc)
    mine, theirs = read_manifest(recorded), read_manifest(rerun)
    a, b = RunView(recorded), RunView(rerun)
    ra, rb = a.records(), b.records()
    exact: dict[str, Divergence | None] = {}
    for name in RECORDS:
        where = event_position(ra["events"]) if name == "events" else None
        exact[name] = first_divergence(name, ra[name], rb[name], where)
    level = level_of(mine.config)
    (da, paused), (db, paused_again) = (scored_steps(v.events, level) for v in (a, b))
    parted = first_divergence(
        "decisions",
        [{k: v for k, v in d.items() if k != "seq"} for _, d in da],
        [{k: v for k, v in d.items() if k != "seq"} for _, d in db],
        event_position(a.events, [d["seq"] for _, d in da]),
    )
    if parted is not None:
        # Its place among all the decisions of the recorded run, those left out among them.
        places = [*(i for i, _ in da), len(decisions(a.events))]
        parted = parted.model_copy(update={"index": places[parted.index]})
    same = same_beside_stops(a.events, b.events)
    if same and level == "exact":
        # The exact rule holds the other records too, and a stop explains none of them.
        same = all(found is None for name, found in exact.items() if name != "events")
    resumes = [
        next((i for i, e in enumerate(view.events) if e.get("kind") == "resumed"), None)
        for view in (a, b)
    ]
    return Comparison(
        resumed_at=min((i for i in resumes if i is not None), default=None),
        recorded_manifest_id=mine.manifest_id,
        rerun_manifest_id=theirs.manifest_id,
        recorded_run_id=mine.config.run_id,
        rerun_run_id=theirs.config.run_id,
        level=level,
        exact=exact,
        decisions=parted,
        decisions_compared=max(len(da), len(db)),
        pauses_recorded=paused,
        pauses_rerun=paused_again,
        same_beside_stops=same,
        answered_otherwise=answered_otherwise(a.events, b.events),
    )


def _compare_stopped(recorded: Path, rerun: Path, refused: NotEndedError) -> Comparison:
    """Compare a rerun that has not ended, as ``refused`` says, on the steps both runs hold.

    Raises:
        NotEndedError: it did not stop for a person or halt, or nothing that both hold differs.
    """
    stopped_on = next((s for s in get_args(StoppedOn) if s == refused.context["stopped_on"]), None)
    if stopped_on not in JUDGED_STOPS:
        raise refused
    mine, theirs = log_lines(recorded), log_lines(rerun)
    parted, compared = parted_before_stop(mine, theirs)
    if parted is None:
        raise refused
    a, b = read_manifest(recorded), read_manifest(rerun)
    resumes = (i for log in (mine, theirs) for i, e in enumerate(log) if e["kind"] == "resumed")
    return Comparison(
        resumed_at=min(resumes, default=None),
        recorded_manifest_id=a.manifest_id,
        rerun_manifest_id=b.manifest_id,
        recorded_run_id=a.config.run_id,
        rerun_run_id=b.config.run_id,
        level=level_of(a.config),
        exact={},
        decisions=parted,
        decisions_compared=compared,
        stopped_on=stopped_on,
        answered_otherwise=answered_otherwise(mine, theirs),
    )


@dataclass(frozen=True)
class RerunPlan:
    """What a rerun is driven with: the recorded run's inputs under a new run id."""

    recorded: RunConfig
    brief: Path
    run_id: str
    run_dir: Path
    target: Path
    install: Path
    #: Where the rerun's reviews are prepared.
    review_root: Path

    def params(self) -> dict[str, Any]:
        """The parameters file ``decompose`` takes, as the recorded run had it."""
        dumped: dict[str, Any] = self.recorded.model_dump(mode="json", exclude=set(MEASURED))
        # The account is a parameter by its name alone: its fingerprint is measured from the
        # credential the rerun is given, as the binary's bytes are measured.
        account = self.recorded.account
        dumped["account"] = UNRECORDED_ACCOUNT if account is None else account.name
        # So are the tools: the interpreter, the roots and the native tools by their paths, and
        # the role interpreter by its own. What they are is measured again.
        tools, python = self.recorded.tool_environment, self.recorded.role_python
        dumped["tool_environment"] = (
            None
            if tools is None
            else {
                "interpreter": tools.interpreter,
                "roots": list(tools.roots),
                "native": {tool.name: tool.path for tool in tools.native_tools},
            }
        )
        dumped["role_python"] = None if python is None else python.path
        return dumped


#: Drives a rerun to its end; the default goes through the ``physgate`` command.
Driver = Callable[[RerunPlan], None]


def through_the_command(registrations: Registrations | None = None) -> Driver:
    """A driver that runs ``physgate decompose`` then ``physgate run``, as a person would."""

    def drive(plan: RerunPlan) -> None:
        from physgate.cli import main
        from physgate.orchestrator.decompose import binary_version

        try:
            now = binary_version()
        except OrchestratorError as exc:
            raise RerunError(str(exc), **exc.context) from None
        if now != plan.recorded.claude_version:
            msg = "the binary is not the version the recorded run used"
            raise RerunError(msg, recorded=plan.recorded.claude_version, now=now)
        with tempfile.TemporaryDirectory(dir=harness_temp_dir()) as scratch:
            params = Path(scratch) / "params.json"
            params.write_text(json.dumps(plan.params()))
            steps = (
                (
                    "decompose",
                    [
                        "decompose",
                        str(plan.brief),
                        "--seed",
                        str(plan.recorded.seed),
                        "--run-id",
                        plan.run_id,
                        "--params",
                        str(params),
                        "--target",
                        str(plan.target),
                        "--run-dir",
                        str(plan.run_dir),
                        # A run that reviews its plan reviews it at decompose, under the
                        # installation and in the place the run itself is driven with.
                        *(
                            ["--install", str(plan.install), "--review-root", str(plan.review_root)]
                            if plan.params().get("design_review", "off") != "off"
                            else []
                        ),
                    ],
                ),
                (
                    "run",
                    [
                        "run",
                        "--run-dir",
                        str(plan.run_dir),
                        "--target",
                        str(plan.target),
                        "--install",
                        str(plan.install),
                        "--review-root",
                        str(plan.review_root),
                    ],
                ),
            )
            for name, argv in steps:
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = main(argv, registrations)
                if code == 2:  # a refusal: the rerun did not happen as recorded
                    msg = "the orchestrator refused the rerun"
                    raise RerunError(msg, step=name, detail=err.getvalue().strip())
                if name == "decompose" and code == EXIT_WAITING_FOR_LIMIT:
                    # Rounds of a reviewed plan that ended on the limit leave no run to ask.
                    raise NotEndedError(
                        PLAN_MADE_AGAIN,
                        run_dir=str(plan.run_dir),
                        run_id=plan.run_id,
                        stopped_on="plan_usage_limit",
                        detail=err.getvalue().strip(),
                    )
                if name == "decompose" and code != 0:
                    return  # decomposition failed; the comparison says where

    return drive


def rerun(
    recorded_dir: Path,
    *,
    brief: Path,
    run_id: str,
    run_dir: Path,
    target: Path,
    install: Path,
    review_root: Path,
    driver: Driver | None = None,
    advice: Mapping[str, str] = RERUN_ADVICE,
) -> Comparison:
    """Make the recorded run again under ``run_id`` and compare the two.

    ``advice`` is what the refusal of a rerun that stopped short adds, by what it stopped on.

    Raises:
        RerunError: the brief, the harness, the target head, the endpoint, the tool
            environment or the role interpreter is not what the run recorded, the run id
            is the recorded one, or the orchestrator refused the rerun.
        NotEndedError: the recorded run has not ended, which is found before anything is made,
            or the rerun stopped short of its end with nothing decided otherwise.
        ManifestError: the recorded run is not a complete run.
    """
    config = read_manifest(recorded_dir).config
    if run_id == config.run_id:
        msg = "a rerun needs a run id of its own"
        raise RerunError(msg, run_id=run_id)
    if restarted(Path(recorded_dir) / "events.jsonl"):
        # A person's restart is an input no rerun is given: what it changed cannot be made again.
        msg = "a run a person restarted a module of is not made again by a rerun"
        raise RerunError(msg, run_id=config.run_id)
    require_ended(recorded_dir)
    digest = hashlib.sha256(Path(brief).read_bytes()).hexdigest()
    if digest != config.brief_sha256:
        msg = "the brief is not the one the recorded run was decomposed from"
        raise RerunError(msg, recorded=config.brief_sha256, now=digest)
    head = head_of(Path(target).resolve(), "HEAD")
    if head != config.target_head:
        msg = "the target's head is not the one the recorded run started from"
        raise RerunError(msg, recorded=config.target_head, now=head)
    try:
        require_harness(config, harness_state(_harness_root()))
        require_endpoint(config, os.environ.get("ANTHROPIC_BASE_URL"))
    except OrchestratorError as exc:
        raise RerunError(str(exc), **exc.context) from None
    plan = RerunPlan(
        recorded=config,
        brief=Path(brief).resolve(),
        run_id=run_id,
        run_dir=Path(run_dir).resolve(),
        target=Path(target).resolve(),
        install=Path(install).resolve(),
        review_root=Path(review_root).expanduser().resolve(),
    )
    _hold_tools(plan)
    (driver or through_the_command())(plan)
    try:
        return compare_runs(recorded_dir, plan.run_dir)
    except NotEndedError as exc:
        # The recorded run had ended before the rerun was made, so it is the rerun that has not.
        raise advised(exc, advice) from None


def advised(refused: NotEndedError, advice: Mapping[str, str]) -> NotEndedError:
    """The refusal of a run that stopped short, with what ``advice`` says of what stopped it."""
    return NotEndedError(f"{refused}. {advice[refused.context['stopped_on']]}", **refused.context)


def _hold_tools(plan: RerunPlan) -> None:
    """Hold what the recorded run's tools measure as now to what it recorded, before any call.

    Raises:
        RerunError: the tool environment or the role interpreter is refused now, or is another.
    """
    tools, python = plan.recorded.tool_environment, plan.recorded.role_python
    harness = _harness_root()
    try:
        if tools is not None:
            hold_before_session(
                tools,
                None,
                forbidden=forbidden_places(
                    harness=harness,
                    install=plan.install,
                    run_dir=plan.run_dir,
                    target=plan.target,
                ),
            )
        if python is not None:
            require_same(python, probe=probe_interpreter, harness=harness, install=plan.install)
    except OrchestratorError as exc:
        raise RerunError(str(exc), **exc.context) from None


def restarted(log: Path) -> bool:
    """Whether the run's log holds a person's restart of a module, or a restart's re-plan.

    A re-plan is a model call no rerun makes, whether or not a restart followed it.
    """
    if not log.is_file():
        return False
    return any(isinstance(e, SubtaskRestarted | RestartReplanned) for e in read_events(log))
