"""Stand-ins for a baseline round: a tier-set store, harness runs on its tasks, and a raw arm.

The store is written by the real split from a pool of fixture tasks, each with a brief of its
own, so every run's task is found by its brief. Each harness run is laid out as the loop and
the hook installer leave one: its configuration, an event log that ended, and a role session's
generated settings. The raw arm stand-in leaves what :func:`.arms.raw.run_raw` leaves (its
record, its stream, its generated settings and its answer), with every pin taken from the
setup it is given, so a pair differs only where a row makes it differ.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PER_ROLE_TESTS = Path(__file__).resolve().parents[1] / "per_role"
if str(PER_ROLE_TESTS) not in sys.path:
    sys.path.insert(0, str(PER_ROLE_TESTS))

from task_fixtures import controller, own_task, write_task_dir  # noqa: E402

from physgate.evaluation.baseline.runner import RunSet, setup_from_run  # noqa: E402
from physgate.evaluation.per_role.arms.raw import (  # noqa: E402
    RawSetup,
    held_out_but,
    held_out_seen,
    pins,
)
from physgate.evaluation.tiers.heldout import tier_digest  # noqa: E402
from physgate.evaluation.tiers.issued import issued_sha256  # noqa: E402
from physgate.evaluation.tiers.store import (  # noqa: E402
    withheld_root,
    work_root,
    write_version,
)
from physgate.evaluation.tiers.task import Role, Task, canonical_json, parse_task  # noqa: E402
from physgate.hooks import withheld  # noqa: E402
from physgate.hooks.settings import CONFIG_NAME, PROFILE_TOOLS  # noqa: E402
from physgate.orchestrator.binaries import measure  # noqa: E402
from physgate.orchestrator.credentials import Credential  # noqa: E402
from physgate.orchestrator.events import (  # noqa: E402
    EventLog,
    IntegrationGateSkipped,
    RunStarted,
    TokensUsed,
)
from physgate.orchestrator.protocols import Usage  # noqa: E402
from physgate.orchestrator.review_root_record import record_review_root  # noqa: E402
from physgate.orchestrator.run_config import HarnessState, RunConfig  # noqa: E402
from physgate.orchestrator.tool_environment import wire_session  # noqa: E402
from physgate.oslayer.probe import Present  # noqa: E402
from physgate.toolenv.record import ToolEnvironment  # noqa: E402
from physgate.toolenv.session import SESSION_FILE  # noqa: E402

EXAMPLES = Path(__file__).parents[4] / "src/physgate/orchestrator/examples"
MODEL = "claude-opus-5-5"
LAYER = Present(mechanism="bubblewrap", claude_version="2.1.301")
TIERS = ("visible", "validation", "held_out")
SCORED = {"passed": True, "flags": {"no_gain_crossover": True}, "specs": []}
PRICES = "2026-10-16"
#: The stand-in for the session binary: a file of the suite's own, measured as the command
#: measures the binary it runs, so the harness runs record the build the raw session is given.
BINARY = Path(__file__).resolve()
BUILT = measure(str(BINARY))
#: The checkout every stand-in harness run recorded, and the round's sessions run from.
CHECKOUT = HarnessState(commit="c" * 40, clean=True, uncommitted_sha256=None)
#: The pins a stand-in check record names.
CHECK_PINS = {
    "model": "claude-sonnet-5",
    "implementer_model": MODEL,
    "claude_version": "2.1.301",
    "effort": "high",
    "max_output_tokens": 64000,
    "endpoint": "given",
    "commit": "0" * 40,
    "clean": True,
}


@dataclass(frozen=True)
class StandInStore:
    """A store with one version of the control role's tiers, and what the fixture put in it."""

    store: Path
    version: str
    #: Each tier's tasks, read back from the fixture's own version.
    tasks: dict[str, list[Task]]
    #: The canaries of the version's protected tiers, which a run on the store looks for.
    canaries: tuple[str, ...]
    #: The roots a run on the store withholds.
    held_out: tuple[str, ...]


def marker(i: int) -> str:
    """The string fixture task ``i`` carries in every field but its brief (``marked`` stores)."""
    return f"zqmark{i:02d}zq"


def _marked(i: int) -> dict[str, Any]:
    """Task ``i``'s fields other than its brief, each carrying :func:`marker`."""
    task = own_task()
    for spec in task["specs"]:
        spec["name"] = f"{marker(i)}_{spec['name']}"
        spec["composes"] = [f"{marker(i)}_{req}" for req in spec["composes"]]
    return {"id": f"control.{marker(i)}", "specs": task["specs"]}


def stand_in_store(
    root: Path,
    *,
    marked: bool = False,
    changes: dict[str, Any] | None = None,
    checked: bool = True,
    flagged: Sequence[int] = (),
    practice: bool = False,
) -> StandInStore:
    """Twenty-four fixture tasks, each with its own brief, split into one version.

    ``marked``: every field of task ``i`` but its brief carries :func:`marker` ``(i)``, so
    what of a task reached a place can be found by a plain search. ``changes``: fields every
    task is given in place of its own (a task the schema admits, though its role may not).
    ``checked``: the version's blind check is recorded beside it, as a check that answered
    leaves it, flagging the held-out tasks at the places ``flagged`` gives (none by default);
    without it the version has no check record. ``practice``: the version is marked a practice
    one, as the practice store's is.
    """
    store = root.resolve() / "store"
    pool = store / "control" / "withheld" / "pool"
    for i in range(24):
        fields = _marked(i) if marked else {"id": f"control.t{i:02d}"}
        fields = {**fields, **(changes or {})}
        slow = f"{marker(i)}_settling" if marked else "settling"
        write_task_dir(
            pool / str(fields["id"]),
            own_task(**fields, brief=f"Stabilise plant number {i}. Answer here."),
            {"good": (controller(), None), "bad_slow": (controller(), slow)},
        )
    chosen = sorted(p for p in pool.iterdir() if p.is_dir())
    manifest, _ = write_version(
        store / "control",
        chosen,
        role="control",
        seed=5,
        model="claude-sonnet-5",
        runtime="2.1.301",
        provenance=canonical_json({"sessions": [{"session_id": "s-1", "end": "ended"}]}),
        retire=pool,
        generated="2026-11-08",
        practice=practice,
    )
    directory = store / "control" / manifest.version
    tasks = {
        tier: [
            parse_task((d / "task.json").read_bytes())
            for d in sorted((directory / tier).iterdir())
            if d.is_dir()
        ]
        for tier in TIERS
    }
    canaries = tuple(
        c
        for tier in TIERS[1:]
        for c in json.loads((directory / tier / "canaries.json").read_text())
    )
    held_out = (
        str(withheld_root(store, "control")),
        str(work_root(store, "control")),
        *(str(directory / tier) for tier in TIERS[1:]),
    )
    if checked:
        record_check(store, manifest.version, [tasks["held_out"][i].id for i in flagged])
    return StandInStore(store, manifest.version, tasks, canaries, held_out)


def record_check(
    store: Path,
    version: str,
    flagged: Sequence[str],
    *,
    by_hand: bool = False,
    **changes: Any,  # noqa: ANN401
) -> Any:  # noqa: ANN401
    """Record the version's blind check as a check that answered does: ``flagged`` by id.

    ``changes``: fields of the record given in place of the check's own. ``by_hand``: its bytes
    put in place as a person who can write the role's root could, past the writer and its look
    for a result. Returns the record.
    """
    from physgate.evaluation.tiers.checks import check_path, make_check, write_check
    from physgate.evaluation.tiers.manifest import read_version
    from physgate.evaluation.tiers.task import canonical_json, id_digest

    manifest = read_version(store / "control" / version)
    tasks = manifest.held_out.count
    fields: dict[str, Any] = {
        "role": "control",
        "version": version,
        "tier": "held_out",
        "tier_sha256": manifest.held_out.sha256,
        "source": "check",
        "checked": "2026-11-19T20:49:00Z",
        "pins": CHECK_PINS,
        "kept": {"session_id": "s-1", "stream_sha256": None, "bound_by": "ran"},
        "session": {"end": "ended", "tokens": 1000, "cap": 500000, "wall_clock_s": 1.5},
        "tasks": tasks,
        "all_yes": tasks - len(flagged),
        "flagged": [id_digest(task) for task in flagged],
        "answer_sha256": "a" * 64,
        **changes,
    }
    record = make_check(**fields)
    if by_hand:
        check_path(store, "control", version).write_bytes(
            canonical_json(record.model_dump(mode="json"))
        )
    else:
        write_check(store, "control", record)
    return record


def copied(made: StandInStore, copy: Path) -> StandInStore:
    """``made``'s store copied to ``copy``, so a row's round leaves its records there."""
    shutil.copytree(made.store, copy, symlinks=True)
    old, new = str(made.store), str(copy)
    return StandInStore(
        copy,
        made.version,
        made.tasks,
        made.canaries,
        tuple(h.replace(old, new) for h in made.held_out),
    )


def config(task: Task, made: StandInStore, **changes: Any) -> RunConfig:  # noqa: ANN401
    """A reportable harness run's configuration, given ``task``'s brief, withholding the store."""
    params = json.loads((EXAMPLES / "params.subscription.json").read_text())
    params.update(
        run_id="r",
        seed=1,
        brief_sha256=issued_sha256(task),
        target_head="b" * 40,
        claude_version="2.1.301",
        endpoint="default",
        reportable=True,
        harness=CHECKOUT.model_dump(mode="json"),
        git_binary=None,
        # As the command records them: the bytes it measured, and the account by its name and
        # the fingerprint of the credential it was given.
        binary=BUILT.model_dump(),
        account={"name": params["account"], "token_sha256_prefix": "e" * 12},
        os_layer=LAYER.model_dump(),
        network="none",
        network_enforced=True,
        tool_servers=None,
        tool_search="denied",
        python_bytecode="not_written",
        held_out=list(made.held_out),
        held_out_sha256=[tier_digest(Path(root)) for root in made.held_out],
        held_out_canaries=list(made.canaries),
    )
    params["models"]["roles"]["control"] = MODEL
    params.update(changes)
    return RunConfig.model_validate_json(json.dumps(params))


def harness_run(
    root: Path, task: Task, made: StandInStore, *, ended: bool = True, **changes: Any
) -> Path:
    """A harness run on ``task`` that spent 1000 tokens and, unless ``ended`` is false, ended."""
    run_dir = root / f"run-{hashlib.sha256(task.id.encode()).hexdigest()[:8]}"
    while run_dir.exists():
        run_dir = run_dir.with_name(run_dir.name + "x")
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(config(task, made, **changes).model_dump_json())
    # As the command records it before anything runs: the run reviews inside its own directory.
    record_review_root(run_dir, run_dir / "review")
    log = EventLog(run_dir / "events.jsonl", run_id="r", gate_mode="on")
    log.append(RunStarted(**log.envelope(), config_sha256="0" * 64))
    usage = Usage(
        input_tokens=100,
        output_tokens=200,
        cache_read_input_tokens=600,
        cache_creation_input_tokens=100,
    )
    log.append(
        TokensUsed(**log.envelope(), attribution="session:role-1", message_id="m1", usage=usage)
    )
    if ended:
        log.append(IntegrationGateSkipped(**log.envelope(), reason="nothing_planned", subtasks=()))
    log.close()
    settings = run_dir / "sessions" / "role-1" / "session"
    settings.mkdir(parents=True)
    body = {"profile": "role", "role": "control", "tools_allowed": list(PROFILE_TOOLS["role"])}
    (settings / CONFIG_NAME).write_text(json.dumps(body))
    return run_dir


def harness_run_spending(
    root: Path, task: Task, made: StandInStore, tokens: int, *, ended: bool = True
) -> Path:
    """A harness run on ``task`` that spent ``tokens`` tokens in all, as :func:`harness_run`'s."""
    run_dir = harness_run(root, task, made, ended=False)
    log = EventLog(run_dir / "events.jsonl", run_id="r", gate_mode="on")
    usage = Usage(
        input_tokens=tokens - 1000,
        output_tokens=0,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
    )
    log.append(
        TokensUsed(**log.envelope(), attribution="session:role-1", message_id="m2", usage=usage)
    )
    if ended:
        log.append(IntegrationGateSkipped(**log.envelope(), reason="nothing_planned", subtasks=()))
    log.close()
    return run_dir


@dataclass(frozen=True)
class RoundPlace:
    """One place of a stand-in harness round: the draw it kept, and what came before it."""

    run_dir: Path
    trial: int
    task: Task
    tier: str = "visible"
    #: Draws the round excluded and superseded before the one it kept, in order.
    earlier: tuple[Path, ...] = ()
    #: The round kept the draw as excluded (a second exclusion is kept as the record).
    excluded: bool = False
    #: The ablation arm the place is of, or ``None`` for the harness as measured.
    arm: str | None = None
    #: Not yet assembled: the round has the place left.
    left: bool = False


def harness_record(place: RoundPlace) -> dict[str, Any]:
    """The record a harness round assembled for ``place``: a pass, or the exclusion it kept."""
    from physgate.evaluation.per_role.assemble import ExcludedTrial
    from physgate.evaluation.per_role.report import TrialRecord

    common: dict[str, Any] = {
        "suite": f"control_{place.tier}",
        "task": place.task.id,
        "arm": "harness",
        "trial": place.trial,
    }
    if place.arm is not None:
        common["ablation"] = "reviewers=off"
    if place.excluded:
        excluded = ExcludedTrial.model_validate_json(
            json.dumps({**common, "reason": "score: not a bool"})
        )
        return excluded.model_dump(mode="json")
    record = TrialRecord.model_validate_json(
        json.dumps(
            {
                **common,
                "outcome": "pass",
                "cost": {"tokens": 1000, "usd": "0", "basis": "list_price", "lower_bound": False},
                "wall_clock_s": 1.0,
                "gate": {"checks_run": 0, "artefacts_caught": 0, "caught_after_reviewer_passed": 0},
                "review": {"reviews": 0, "failed": 0, "blocked": 0},
                "control": {"no_gain_crossover": False},
            }
        )
    )
    return record.model_dump(mode="json")


def harness_round_of(
    made: StandInStore,
    places: Sequence[RoundPlace],
    *,
    round_id: str = "a1b2c3d4e5f60718",
    started: str = "2026-11-28T10:00:00Z",
    version: str | None = None,
    shakedown: bool = False,
) -> Path:
    """A harness round's directory beneath the withheld root, its ledger as the driver writes it.

    Its first line names the version it ran on (``made``'s unless ``version`` is given), whether
    it is a shakedown, and when it started. Every place is placed, each earlier draw excluded and
    superseded, and each place not left assembled; a round with no place left has ended, its
    combined run set written. Its directory.
    """
    from physgate.orchestrator.run_config import load_run_config

    place_dir = withheld_root(made.store, "control") / "harness" / round_id
    place_dir.mkdir(mode=0o700, parents=True)
    order = []
    for index, place in enumerate(places):
        brief = load_run_config(place.run_dir / "run.json").brief_sha256
        line: dict[str, Any] = {
            "index": index,
            "tier": place.tier,
            "brief_sha256": brief,
            "trial": place.trial,
            "seed": place.trial + 1,
        }
        if place.arm is not None:
            line["arm"] = place.arm
        order.append(line)
    inputs: dict[str, Any] = {"version": made.version if version is None else version}
    if shakedown:
        inputs["shakedown"] = True
    lines: list[dict[str, Any]] = [
        {
            "kind": "round",
            "format": 1,
            "round": round_id,
            "inputs": inputs,
            "order": order,
            "started": started,
        }
    ]
    for index, place in enumerate(places):
        arm = {} if place.arm is None else {"arm": place.arm}
        draws = (*place.earlier, place.run_dir)
        for attempt, draw in enumerate(draws, 1):
            real = os.path.realpath(draw)
            run_id = f"{round_id}-{index:04d}-{attempt}"
            lines.append(
                {
                    "kind": "placed",
                    "index": index,
                    "attempt": attempt,
                    "run_id": run_id,
                    "run_dir": real,
                    "seed": place.trial + 1,
                    **arm,
                }
            )
            if draw != place.run_dir:
                lines.append(
                    {
                        "kind": "excluded",
                        "index": index,
                        "attempt": attempt,
                        "run_id": run_id,
                        "run_dir": real,
                        "reason": "score: not a bool",
                        **arm,
                    }
                )
            elif not place.left:
                record = harness_record(place)
                lines.append(
                    {
                        "kind": "assembled",
                        "index": index,
                        "attempt": attempt,
                        "run_id": run_id,
                        "run_dir": real,
                        "outcome": record.get("outcome", "excluded"),
                        "record": record,
                        "harness_total": None,
                        **arm,
                    }
                )
    if not any(place.left for place in places):
        combined = [
            {"run_dir": os.path.realpath(p.run_dir), "trial": p.trial}
            for tier in TIERS
            for p in places
            if p.tier == tier and p.arm is None
        ]
        runs = RunSet.model_validate_json(json.dumps({"format": 1, "trials": combined}))
        (place_dir / "all.runs.json").write_text(runs.model_dump_json())
        lines.append({"kind": "ended", "register_after": None})
    (place_dir / "ledger.jsonl").write_bytes(b"".join(canonical_json(x) for x in lines))
    return place_dir


def run_set(*runs: tuple[Path, int]) -> RunSet:
    """The run set naming each harness run by its directory and trial number."""
    trials = [{"run_dir": str(r), "trial": t} for r, t in runs]
    return RunSet.model_validate_json(json.dumps({"format": 1, "trials": trials}))


def setup_for(config: RunConfig, role: Role) -> RawSetup:
    """The raw arm's setup from the harness run's record, on a machine like the run's."""
    return setup_from_run(
        config,
        role,
        binary=str(BINARY),
        credential=Credential(mode="subscription", secret="not-a-token"),
        install_bin=Path("/nowhere/bin/physgate"),
        os_layer=LAYER,
        role_python=None,
        base_url=None,
        harness=CHECKOUT,
    )


#: The programs a control role's recorded tool environment gives its sessions by name: the
#: wiring writes a link to each in the session's own ``bin``.
TOOL_PROGRAMS = ("avrsim", "pio", "platformio")


def stand_in_tools(root: Path) -> ToolEnvironment:
    """A recorded tool environment at ``root`` (made if not there), with its session file.

    Its file names :data:`TOOL_PROGRAMS`, so a session wired to it has a link to each in its own
    ``bin`` and a launcher for the interpreter, as the real wiring makes them
    (:func:`physgate.toolenv.session.wire`).
    """
    root = Path(os.path.realpath(root))
    if not (root / SESSION_FILE).exists():
        (root / "bin").mkdir(parents=True)
        for program in ("python3", *TOOL_PROGRAMS):
            (root / "bin" / program).write_text("#!/bin/sh\n")
            (root / "bin" / program).chmod(0o755)
        wiring = {"programs": {name: f"bin/{name}" for name in TOOL_PROGRAMS}}
        (root / SESSION_FILE).write_text(json.dumps(wiring))
    return ToolEnvironment(
        interpreter=str(root / "bin" / "python3"),
        resolved=str(root / "bin" / "python3"),
        python_version="3.12.9",
        prefix=str(root),
        distributions=(),
        native_tools=(),
        roots=(str(root),),
        manifest_digest="0" * 64,
        entries=1,
        total_bytes=0,
    )


def installed_held_out(setup: RawSetup, work: Path) -> tuple[str, ...]:
    """The held-out roots a raw session working in ``work`` is installed with, as the arm says.

    The run's roots with the session's own place taken out where one is carved, and the places
    withheld from it besides (:func:`physgate.evaluation.per_role.arms.raw._install`): what its
    sentinel's withheld-file tripwire surveys.
    """
    held = setup.held_out
    if setup.held_out_carved is not None:
        held = held_out_but(setup.held_out, Path(setup.held_out_carved))
    return (*held, *setup.held_out_also)


def steps(lines: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """A raw round's ledger lines without the witnesses it keeps beside an entry's steps.

    Three lines say nothing of what step an entry stands at, and have rows of their own: that a
    session left its hold (``released``), that a killed session's stream was read whole
    (``left_read``), and that the check after a trial's move read clean with every held-out
    root there (``left_surveyed`` with ``after: move``). The last is kept in the list where
    the entry stands stopped on its pair or its pins, where the rows that read it look for it.
    """
    kept: list[dict[str, Any]] = []
    for line in lines:
        kind = line.get("kind")
        if kind in ("released", "left_read"):
            continue
        if kind == "left_surveyed" and line.get("after") == "move":
            on_its_pair = any(
                x.get("index") == line.get("index")
                and x.get("kind") == "stopped"
                and x.get("because") in ("pair", "pins")
                for x in kept
            )
            if not on_its_pair:
                continue
        kept.append(line)
    return kept


def leaves_its_hold(setup: RawSetup) -> None:
    """What the raw arm does once its session is spawned, before it lets it run: tell the caller.

    A stand-in that leaves anything of a session behind calls this first, as the real arm does
    (``RawSetup.before_release``): a round keeps on its ledger that a session left its hold.
    """
    told = getattr(setup, "before_release", None)
    if told is not None:
        told()


@dataclass
class StandInArm:
    """The raw arm, leaving what it leaves; a row changes one thing it does.

    As a real raw session's, its place is wired to a recorded tool environment (outside the
    place) by the real wiring, so the session's ``bin`` holds a link to each program; and at its
    start the withheld-file tripwire's survey of the roots it is installed with is taken, as its
    sentinel's first check takes it (:attr:`surveyed`).
    """

    #: Per call (from 1): a result the session ended on instead of answering.
    ended: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: Per call: a model that answered instead of the pinned one.
    answered: dict[int, str] = field(default_factory=dict)
    #: Per call: a held-out canary seen in the stream.
    seen: set[int] = field(default_factory=set)
    #: Per call: an error the arm raises.
    raises: dict[int, Exception] = field(default_factory=dict)
    calls: list[tuple[str, int, Path]] = field(default_factory=list)
    #: Called with the session's place and the harness's directory once the session has
    #: ended and before the arm writes its own files: what a session could have left.
    left: Callable[[Path, Path], None] | None = None
    #: Per call: the tokens of responses cut short that the binary's totals left out.
    cut_off: dict[int, int] = field(default_factory=dict)
    #: Per call: the account's usage limit ended the session, as a live stream says it: the
    #: refusal event's reset instant (epoch seconds), or ``None`` for a stream that gave none
    #: and a result whose reset does not parse.
    limited: dict[int, int | None] = field(default_factory=dict)
    #: Per call: a limited session's stream gives its reset only as the result's wall-clock text,
    #: with no refusal event.
    text_only: set[int] = field(default_factory=set)
    #: Per call: the session's credential was refused (HTTP 401).
    refused: set[int] = field(default_factory=set)
    #: Per call: a session the limit or a refused credential ended wrote its answer first.
    answered_first: set[int] = field(default_factory=set)
    #: Per call: the arm itself stopped the session: its own end's name (``wall_clock``,
    #: ``budget_exhausted``) and what the stream said after the model's first answer. No result
    #: is written but one these lines hold, as a client that is stopped writes none.
    stopped: dict[int, tuple[str, list[dict[str, Any]]]] = field(default_factory=dict)
    #: Per call: the check after the session's end refused it.
    end_refused: set[int] = field(default_factory=set)
    #: Per call: messages the client wrote itself (an API error's notice, the usage limit's),
    #: between the model's first message and its second.
    notices: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    #: Per call: no model's message at all; the stream holds the client's notices alone.
    unanswered: set[int] = field(default_factory=set)
    #: Per call: what the tripwire found over the roots the session is installed with, at its
    #: start, each problem as its path and what was found there.
    surveyed: list[list[tuple[str, str]]] = field(default_factory=list)
    #: Where the recorded tool environment lies; ``None``: the process's own (``_shared_tools``).
    tools: Path | None = None

    def __call__(
        self, task: Task, setup: RawSetup, work: Path, *, cap: int, harness: Path | None = None
    ) -> dict[str, Any]:
        self.calls.append((task.id, cap, work))
        n = len(self.calls)
        if n in self.raises:
            raise self.raises[n]
        # As the real arm: the place, the session's directory and its stream are there before
        # the process is spawned, and the caller is told while the process is still held. A
        # runner killed right after its word leaves a place with an empty stream, never one
        # that holds nothing of a session.
        work.mkdir(parents=True)
        session = work / "session"
        session.mkdir()
        (session / "stdout.jsonl").touch()
        leaves_its_hold(setup)
        self.surveyed.append(withheld.survey_found(installed_held_out(setup, work))[1])
        (session / "session").mkdir(parents=True)
        # Wired as the raw arm wires its session (``_session``): the programs' links in its own
        # ``bin``, what the environment's file asks for in a temporary directory of its own.
        temp = work.parent / "temp"
        temp.mkdir()
        try:
            wire_session(self._tools(), bin_dir=session / "bin", temp=temp, taken=("PATH",))
        finally:
            shutil.rmtree(temp)
        installed = {"profile": "baseline", "role": None}
        installed["tools_allowed"] = list(PROFILE_TOOLS["baseline"])  # type: ignore[assignment]
        (session / "session" / CONFIG_NAME).write_text(json.dumps(installed))
        model = self.answered.get(n, setup.model)
        usage = {
            "input_tokens": 300,
            "output_tokens": 100,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        }
        result = self.ended.get(n, {"is_error": False, "terminal_reason": "completed"})
        content = f"tool output {task.canary}" if n in self.seen else "tool output"
        said: list[dict[str, Any]] = [
            {"type": "assistant", "message": {"id": "m", "model": model, "usage": usage}},
            {"type": "user", "message": {"content": content}},
        ]
        if n in self.notices:
            after = {"type": "assistant", "message": {"id": "m2", "model": model, "usage": usage}}
            said = [*said, *self.notices[n], after]
        if n in self.unanswered:
            said = list(self.notices.get(n, []))
        lines = said
        if n in self.limited:
            lines += limit_lines(None if n in self.text_only else self.limited[n])
            result = limit_result(self.limited[n])
        if n in self.refused:
            result = {"is_error": True, "terminal_reason": "api_error", "api_error_status": 401}
        if n in self.stopped:
            own = {"session_id": f"s-{n}"}
            lines += [{**x, **own} if x["type"] == "result" else x for x in self.stopped[n][1]]
        else:
            lines.append({"type": "result", "session_id": f"s-{n}", **result})
        stream = session / "stdout.jsonl"
        stream.write_text("".join(json.dumps(line) + "\n" for line in lines))
        kept = work if harness is None else harness
        if self.left is not None:
            self.left(work, kept)
        machine = any(
            n in ended for ended in (self.ended, self.limited, self.refused, self.stopped)
        )
        answered = not machine or n in self.answered_first
        if answered:
            (kept / "answer").mkdir()
            (kept / "answer" / task.answer.path).write_text(json.dumps(controller()))
        record: dict[str, Any] = {
            "session_id": f"s-{n}",
            "end": self.stopped[n][0] if n in self.stopped else "ended",
            "exit_code": 1 if machine else 0,
            "left_running": [],
            "wall_clock_s": 12.0,
            "tokens": 400,
            "tokens_not_in_binary_totals": self.cut_off.get(n, 0),
            "cap": cap,
            "answered_by": [] if n in self.unanswered else [model],
            "held_out_seen": held_out_seen(stream, setup.held_out_canaries),
            "watch_failure": None,
            "sentinel_after_stop": "a protected path changed" if n in self.end_refused else None,
            "withheld_halt": False,
            "task": task.id,
            "answer": "found" if answered else "no_answer",
            "pins": pins(task, setup),
        }
        (kept / "raw.json").write_text(json.dumps(record))
        return record

    def _tools(self) -> ToolEnvironment:
        if self.tools is None:
            self.tools = _shared_tools()
        return stand_in_tools(self.tools)


_TOOLS: list[Path] = []


def _shared_tools() -> Path:
    """The process's stand-in tool environment: outside every store, as a provisioned one lies.

    One per process, kept until it exits, so a link a session's place holds to it leads to it
    wherever a row copies that place.
    """
    if not _TOOLS:
        made = Path(tempfile.mkdtemp(prefix="stand-in-toolenv-"))
        atexit.register(shutil.rmtree, made, True)
        _TOOLS.append(made / "env")
    return _TOOLS[0]


#: A session window's reset in the stand-in refusal: 1:20pm in Oslo on 13 November 2026.
RESET_EPOCH = 1794572400
RESET_STAMP = "2026-11-13T12:20:00.000000Z"
#: The result's text, as a live run's stream gave it when its account reached the limit.
LIMIT_TEXT = "You've hit your session limit · resets 1:20pm (Europe/Oslo)"
#: A result text whose reset does not parse: the reset is then not read.
UNREAD_TEXT = "You've hit your session limit · resets soon"


def limit_lines(reset: int | None) -> list[dict[str, Any]]:
    """The refusal event and the assistant line a live stream gave as the limit ended it."""
    info: dict[str, Any] = {
        "status": "rejected",
        "rateLimitType": "five_hour",
        "unifiedWindows": {"five_hour": {"utilization": 1, "resetsAt": RESET_EPOCH}},
    }
    if reset is not None:
        info["resetsAt"] = reset
    said = {"id": "msg_1", "model": "<synthetic>", "role": "assistant", "content": []}
    return [
        *([{"type": "rate_limit_event", "rate_limit_info": info}] if reset is not None else []),
        {"type": "assistant", "message": said, "error": "rate_limit", "request_id": "req_1"},
    ]


def limit_result(reset: int | None) -> dict[str, Any]:
    """The result a live stream gave as the limit ended the session."""
    text = LIMIT_TEXT if reset is not None else UNREAD_TEXT
    return {"is_error": True, "terminal_reason": "api_error", "result": text}
