"""The operator UI's read routes over one run: each a direct call into the reader the CLI uses.

No record format is parsed here. Every file a handler reads is first made real and held to
the allowlist, then handed to the package's own reader for that format:

- the run configuration: ``load_run_config``, with its digest as the manifest id, and the
  attempts per subtask the run ran under, from the event log's first line, read by
  ``parse_events`` (:func:`run_budget`); every field but the held-out tier's
  (``HELD_OUT_FIELDS``), which no answer carries;
- the event log: ``read_events``, whole or from a line on (``events_from``), for a page that
  follows a running run's log;
- the task ledger: ``recorded_ledger``, read without writing and held to the log's projection,
  exactly what ``physgate ledger`` prints;
- the gate events: ``recorded_gate_events``, exactly what ``physgate gate-events`` prints;
- the graph: ``GraphView.read``, the gate's own read-only view of the journal, and beside it the
  gate call that judged each node as the graph holds it: ``node_gates``, from the event log, with
  the gate's checks at the parts' release, which are no gate events: ``release_checks``, and the
  stated parts that call left in doubt: ``left_open``;
- a session's trajectory: ``read_sealed``, held to the seal its session's end recorded;
- the cost: ``price_events`` at a recorded price sheet, without the manifest's git checks,
  since the server starts no process, with each call's result in the run directory read
  as ``physgate cost`` reads it (``run_calls``);
- the trace: ``read_traces``, exactly what ``physgate trace`` prints;
- the run's decisions: ``decisions``, the sequence a rerun is compared by;
- where the run stands: ``replay(...).next_step()``, the loop's own answer, with the halt an
  incident owes, and each module's completion or the precondition registry's open entries
  (``open_preconditions``) with their own reasons;
- the tokens: ``TokenAccount``, per attribution, per kind and in total;
- the gate checks with what each said: ``recorded_gate_checks``, the same events
  ``physgate gate-events`` prints, each beside its record's bound, message and details;
- the graph at a revision, one node's history and the change list between two revisions:
  ``graph_at``, ``node_history`` and ``journal_diff``, read from the journal without opening a
  store, the change list through the store's own selection;
- the approval queue: ``queue_listing``, what ``physgate queue list`` prints less the plain-words
  ``what_each_decision_does`` the command adds to each open item, read without writing;
  and one item as a person is shown it, ``item_view``, with its line's digest
  and every trajectory held to its seal, which is what a decision on it sends back.

A trajectory's path is never taken from the record. The record is written on the machine
that ran the session, and a forged log could name any file in the run directory, a running
session's credential among them. The path is built from the session id, the one way the
dispatcher names it.

The record lists and the ledger are sent as JSON lines, byte for byte what the command line
prints; the rest as JSON.
"""

from __future__ import annotations

import errno
import json
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from physgate import roles
from physgate.evaluation.observe.calls import run_calls, stream_seals, unnamed_plan_calls
from physgate.evaluation.observe.cost import KNOWN_SHEETS, load_price_sheet, price_events
from physgate.evaluation.observe.manifest import manifest_id_of
from physgate.evaluation.observe.sequence import decisions as decision_sequence
from physgate.evaluation.observe.trace import read_traces
from physgate.evaluation.whole.whatif import whole_design as whole_design
from physgate.gate.graph import GraphView
from physgate.orchestrator.accounting import TokenAccount
from physgate.orchestrator.change_sets import change_history, stated_by, stated_writes
from physgate.orchestrator.closing_wait import closing_waits
from physgate.orchestrator.common import render_jsonl, utc_now
from physgate.orchestrator.completion import open_preconditions
from physgate.orchestrator.design_wait import held_builders, misordered_words
from physgate.orchestrator.events import (
    Event,
    Halted,
    Incident,
    InfraRetryScheduled,
    IntegrationGateRan,
    PartsGateRan,
    RunStarted,
    SessionEnded,
    SessionSpawned,
    parse_events,
    read_events,
)
from physgate.orchestrator.exceptions import CorruptEventLogError, RunConfigError
from physgate.orchestrator.gate_events import (
    GateCheck,
    left_open,
    node_gates,
    recorded_gate_checks,
    recorded_gate_events,
    recorded_release_checks,
    release_checks,
)
from physgate.orchestrator.queue import (
    DECOMPOSITION_STREAM,
    item_view,
    queue_files,
    queue_listing,
    read_stream,
    recorded_seal,
    round_stream,
    stream_parts,
)
from physgate.orchestrator.replay import RunState, recorded_ledger, replay
from physgate.orchestrator.restart_rules import complete_except
from physgate.orchestrator.run_config import RunBounds, load_run_config
from physgate.orchestrator.trajectory import read_sealed
from physgate.orchestrator.wait_cycle import never_ran_at
from physgate.state.schema import validate_node
from physgate.state.store import (
    JOURNAL_NAME,
    JournalLine,
    RevisionNotFoundError,
    graph_at,
    journal_diff,
    journal_records_after,
    node_history,
)
from physgate.ui.exceptions import NotFoundError, PathRefusedError
from physgate.ui.routes import Context, Response, json_response, run_directories

# ``whole_design`` above is the what-if routes' model of a run's exported design: the
# evaluation's, since it runs only on the evaluation's frozen plant. The what-if routes reach it
# through this module alone, which already reads the evaluation's records.

#: How the run's files are named in its directory.
EVENTS = "events.jsonl"
LEDGER = "ledger.jsonl"
RUN_CONFIG = "run.json"
STORE = "store"
SESSIONS = "sessions"
STREAM = "stdout.jsonl"

#: The media type of a body that is one JSON record per line.
JSON_LINES = "application/x-ndjson; charset=utf-8"

#: A session id as the event log's own model accepts it.
SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def run_dir_of(context: Context, params: Mapping[str, str]) -> Path:
    """The run directory a request names by its root's position and its name."""
    wanted = (int(params["root"]), params["name"])
    for position, name, path in run_directories(context.allowlist):
        if (position, name) == wanted:
            return path
    msg = "no run of that name under that root"
    raise NotFoundError(msg, root=params["root"], name=params["name"])


def _file(context: Context, run_dir: Path, *parts: str) -> Path:
    return context.allowlist.resolve(run_dir.joinpath(*parts))


def _log(context: Context, run_dir: Path) -> list[Event]:
    """The run's event log, read back whole.

    A run has none between the writing of its configuration and its first line, and a folder that
    was only copied for its design may never have one: that is a file that is not there, and no
    fault of the server's.

    Raises:
        NotFoundError: the run has no event log.
    """
    path = _file(context, run_dir, EVENTS)
    if not path.is_file():
        msg = "the run has no event log"
        raise NotFoundError(msg, name=run_dir.name)
    return read_events(path)


def _lines(body: str) -> Response:
    return Response(200, body.encode(), JSON_LINES)


#: The record's fields that name the held-out tier: its roots, the canary each held-out task
#: carries, each root's digest, and the run roots withheld whole beside it, where the earlier runs
#: on the tier lie. The UI shows nothing of the tier, and no answer carries them:
#: a canary a session could read from this server might then appear in its stream, raising a
#: false incident or telling it what to avoid, and a root names where the tier lives. Left out,
#: not counted: no screen draws a count, and a count would still tell a reader that a tier exists.
HELD_OUT_FIELDS = frozenset({"held_out", "held_out_canaries", "held_out_sha256", "withheld_whole"})


def run_budget(log: Path) -> int | None:
    """The repair budget the run at ``log`` ran under, from its first line; ``None`` before one.

    Only the first line is read, by the package's own parser: the run's opening line names the
    budget, or names none and the run ran under three (ARCH-030).

    ``None`` too where the first line is not a record this package could have written: the
    log's own routes say so, and the configuration is still served.
    """
    if not log.is_file():
        return None
    with log.open("rb") as handle:
        first = handle.readline()
    if not first.endswith(b"\n"):
        return None
    try:
        opening = parse_events(first, log=str(log))
    except CorruptEventLogError:
        # The log's own routes say why it cannot be read; the configuration is still served.
        return None
    return opening[0].budget if opening and isinstance(opening[0], RunStarted) else None


def config(context: Context, params: Mapping[str, str]) -> Response:
    """The run's recorded configuration less the held-out tier, its manifest id, and the attempts.

    The attempts are the repair budget the run ran under, as its event log's first line records
    it (:func:`run_budget`), sent beside the configuration, so a screen that says "attempt 2 of
    5" reads the 5 from the run's own record; ``None`` before the run wrote its first line. The
    manifest id is the digest of the whole record, as every event carries it; the tier's fields
    are left out of the answer only (``HELD_OUT_FIELDS``).
    """
    run_dir = run_dir_of(context, params)
    recorded = load_run_config(_file(context, run_dir, RUN_CONFIG))
    return json_response(
        {
            "manifest_id": recorded.sha256(),
            "config": recorded.model_dump(mode="json", exclude=set(HELD_OUT_FIELDS)),
            "repair_budget": run_budget(_file(context, run_dir, EVENTS)),
        }
    )


def events(context: Context, params: Mapping[str, str]) -> Response:
    """The run's event log, one record per line, as the package reads it back."""
    run_dir = run_dir_of(context, params)
    return _lines(render_jsonl(_log(context, run_dir)))


def events_from(context: Context, params: Mapping[str, str]) -> Response:
    """The run's event log from line ``seq`` on, with how many whole lines it holds.

    For a page that follows a running run's log: it asks again from the last line it holds, which
    comes back too, so it can tell, byte for byte, that the log is the one it read before. The
    log is read through the same reader as the whole-log route, which stops before a final line
    the writer has not ended yet, and the lines are rendered as that route renders them, so the
    answer's ``lines`` are always the end of what that route serves at the same moment: never a
    half-written line, never anything it leaves out. A line past the log's end is no refusal:
    the answer holds no line and the count, and a page holding more lines than the count knows
    the log is not the one it read.

    The whole log is read on every request: a reader that started at a byte offset would take
    the lines after it without the checks that hold each line to the ones before it.
    """
    run_dir = run_dir_of(context, params)
    held = _log(context, run_dir)
    first = int(params["seq"])
    return json_response({"count": len(held), "from": first, "lines": render_jsonl(held[first:])})


def ledger(context: Context, params: Mapping[str, str]) -> Response:
    """The task ledger, byte for byte what ``physgate ledger`` prints."""
    run_dir = run_dir_of(context, params)
    held = recorded_ledger(_file(context, run_dir, EVENTS), _file(context, run_dir, LEDGER))
    return _lines(render_jsonl(held))


def gate_events(context: Context, params: Mapping[str, str]) -> Response:
    """The gate events, byte for byte what ``physgate gate-events`` prints."""
    run_dir = run_dir_of(context, params)
    found = recorded_gate_events(
        _file(context, run_dir, EVENTS), _file(context, run_dir, RUN_CONFIG)
    )
    return _lines(render_jsonl(found))


def _judged(
    context: Context, run_dir: Path, design: Mapping[str, int], head: int
) -> dict[str, object]:
    """The gate call that judged each node as this design holds it, and the release's checks.

    ``judged`` is by node (``node_gates``). ``release_checks`` is the checks of the gate's calls
    at the parts' release, which the gate checks' own route leaves out because they are no gate
    events: a node judged by one of those calls is read from them. ``left_open`` is the parts whose
    stated values the last of those calls judged and left in doubt (``left_open``), by node id.

    A graph is shown whether or not its run's log can be read: without one, no node is said to be
    judged, and the page reads the gate's records as they stand. The run's configuration is read
    only where the log holds a call at the release, and without it none is shown.
    """
    try:
        log = _log(context, run_dir)
    except (NotFoundError, CorruptEventLogError, OSError):
        return {"judged": {}, "left_open": [], "release_checks": []}
    listed: list[GateCheck] = []
    if any(isinstance(event, PartsGateRan) for event in log):
        try:
            recorded = load_run_config(_file(context, run_dir, RUN_CONFIG))
        except (RunConfigError, PathRefusedError, OSError):
            # The page says itself that the configuration cannot be read, or is refused.
            pass
        else:
            listed = release_checks(log, recorded.sha256())
    return {
        "judged": {
            node_id: gate.model_dump(mode="json")
            for node_id, gate in node_gates(log, design, head).items()
        },
        "left_open": list(left_open(log, design, head)),
        "release_checks": [check.model_dump(mode="json") for check in listed],
    }


def graph(context: Context, params: Mapping[str, str]) -> Response:
    """Every node at its latest revision, with its revision, from the run's journal."""
    run_dir = run_dir_of(context, params)
    store = _file(context, run_dir, STORE)
    _file(context, run_dir, STORE, JOURNAL_NAME)
    view = GraphView.read(store, 0)
    head = max(view.revisions.values(), default=0)
    return json_response(
        {
            "head_revision": head,
            **_judged(context, run_dir, view.revisions, head),
            "nodes": {
                node_id: {"revision": view.revisions[node_id], "node": node.model_dump(mode="json")}
                for node_id, node in sorted(view.nodes.items())
            },
        }
    )


#: The trajectory route's name for the decomposition's stream: replay refuses a session line naming
#: this id, so no session of a run is ever named it.
DECOMPOSITION = "decomposition"


def trajectory(context: Context, params: Mapping[str, str]) -> Response:
    """A session's captured stream, held to the seal its end recorded; or the decomposition's."""
    run_dir = run_dir_of(context, params)
    session_id = params["session"]
    if session_id == DECOMPOSITION:
        return decomposition_stream(context, params)
    ended = [
        event
        for event in _log(context, run_dir)
        if isinstance(event, SessionEnded) and event.session_id == session_id
    ]
    sealed = next((event for event in ended if event.trajectory_seal is not None), None)
    if sealed is None or sealed.trajectory_seal is None:
        msg = "the run records no sealed trajectory for that session"
        raise NotFoundError(msg, session=session_id)
    path = _file(context, run_dir, SESSIONS, session_id, STREAM)
    return Response(200, read_sealed(path, sealed.trajectory_seal), JSON_LINES)


def decomposition_stream(context: Context, params: Mapping[str, str]) -> Response:
    """The decomposition's captured stream, held to the seal the plan's review recorded."""
    return _round_stream(context, params, DECOMPOSITION_STREAM)


def decomposition_round_stream(context: Context, params: Mapping[str, str]) -> Response:
    """A later round's captured stream, held to the seal its round's review recorded."""
    return _round_stream(context, params, round_stream(int(params["round"])))


def _round_stream(context: Context, params: Mapping[str, str], stream: str) -> Response:
    run_dir = run_dir_of(context, params)
    sealed = recorded_seal(list(_log(context, run_dir)), stream)
    if sealed is None:
        msg = "the run records no sealed stream of that round of its decomposition"
        raise NotFoundError(msg, run=params["name"])
    path = _file(context, run_dir, *stream_parts(stream))
    return Response(200, read_sealed(path, sealed), JSON_LINES)


def prices(context: Context, params: Mapping[str, str]) -> Response:
    """The dates of the recorded price sheets a cost can be read at."""
    return json_response({"prices": sorted(KNOWN_SHEETS)})


def cost(context: Context, params: Mapping[str, str]) -> Response:
    """The run's cost at the price sheet of the date named, as ``physgate cost`` prices it."""
    run_dir = run_dir_of(context, params)
    log = _log(context, run_dir)
    recorded = load_run_config(_file(context, run_dir, RUN_CONFIG))
    # Each call's result, read through the allowlist like every other file and held to
    # its session's seal: the reviews' lie under a review root the run does not record,
    # so they are read as unread.
    attributions = TokenAccount.from_events(log).by_attribution()
    calls = run_calls(
        run_dir, attributions, resolve=context.allowlist.resolve, seals=stream_seals(log)
    )
    line = price_events(
        recorded,
        manifest_id_of(run_dir, log),
        log,
        load_price_sheet(params["date"]),
        calls=calls,
        unnamed=unnamed_plan_calls(run_dir, log, attributions, context.allowlist.resolve),
    )
    return json_response(line.model_dump(mode="json"))


class _Record(Protocol):
    """A record the package's readers return: it serialises itself as the CLI prints it."""

    def model_dump_json(self) -> str: ...


def _model(model: _Record) -> object:
    """A model as the command line prints it: its JSON, read back."""
    return json.loads(model.model_dump_json())


def _line(event: _Record) -> dict[str, Any]:
    """An event as its log line holds it, which is the form the decision sequence reads."""
    line: dict[str, Any] = json.loads(event.model_dump_json())
    return line


def trace(context: Context, params: Mapping[str, str]) -> Response:
    """The run's trace, exactly what ``physgate trace`` prints."""
    run_dir = run_dir_of(context, params)
    _file(context, run_dir, EVENTS)
    _file(context, run_dir, RUN_CONFIG)
    return json_response(_model(read_traces(run_dir)))


def decisions(context: Context, params: Mapping[str, str]) -> Response:
    """The run's decisions in log order, each with the sequence number that made it."""
    run_dir = run_dir_of(context, params)
    log = _log(context, run_dir)
    return json_response({"decisions": decision_sequence([_line(e) for e in log])})


def _completion(state: RunState) -> dict[str, object]:
    """Each plan module's completion, and whether the run has a subtask that declares it.

    A module is ``complete`` once its line is on the record; else ``sign_off_owed`` while its
    sign-off is open (ARCH-130), whatever else is, since a person's signature is what it waits
    for first and integration is told to leave it out; else ``withheld`` while the merged
    declaration names it and a registered precondition is open, ``owed`` while none is, and
    ``not_declared`` otherwise. Every module not complete carries the registry's open entries with
    their own reasons. Sizing's module is told by the role name the register gives sizing.
    """
    integration = state.completion_subtask
    declared: tuple[str, ...] = ()
    if integration is not None and state.subtasks[integration].status == "done":
        line = state.subtasks[integration].attempts[-1].declaration
        declared = () if line is None else line.modules
    modules: list[dict[str, object]] = []
    for module in state.modules():
        still = () if module in state.completed else open_preconditions(state, module)
        word = "not_declared" if module not in declared else "withheld" if still else "owed"
        if any(name == "sign_off" for name, _ in still):
            word = "sign_off_owed"
        modules.append(
            {
                "subtask_id": module,
                "sizing": state.subtasks[module].plan.assigned_role == roles.SIZING.name,
                "state": "complete" if module in state.completed else word,
                "open": [{"name": name, "reason": why} for name, why in still],
            }
        )
    return {"owner": integration is not None, "modules": modules}


def sign_offs_open_to_decide(state: RunState) -> list[str]:
    """The modules whose sign-off is owed and whose latest item a person may still decide.

    In plan order. Undecided, or held and not yet confirmed: a decision there can still sign the
    module. One whose latest item was decided (a reject, recorded only or ordering the fix that
    then ended unmerged) is owed with nothing left in the run that can sign it. None where the
    run only records its decisions: no decision acts there, so none can sign a module.
    """
    if not state.acts:
        return []
    return [
        module
        for module in state.sign_offs_open()
        if (items := state.sign_offs_of(module)) and state.undecided(items[-1].item_id)
    ]


def ended_on_failed_gate(state: RunState) -> bool:
    """The run ended because its whole design failed the gate, and nothing open in it can act.

    A decision on the failure's own item is recorded only, whichever it is, so the run is over
    before that item is decided and after. False while a person may still sign a module, or
    decide a failed contract's item: a decision there acts.
    """
    ran = state.integration
    return (
        state.next_step().kind == "escalated"
        and isinstance(ran, IntegrationGateRan)
        and ran.result.verdict == "fail"
        and ran.result.mode == "on"
        and not sign_offs_open_to_decide(state)
        and not (state.acts and any(state.undecided(item) for item in state.contract_items))
    )


def _silence_bound(last: object, bounds: RunBounds) -> float | None:
    """The longest a living run goes without a line after ``last``, in seconds, or ``None``.

    After a session's spawn, the run's session wall clock: the session is stopped there, and its
    end written. After a retry's schedule, the delay it recorded: the run then spawns again. After
    any other line, ``None``: the work that follows may be a stage with no bound of its own (the
    physics gate, the OS layer's start, a contract test), so nothing is claimed of its silence.
    """
    if isinstance(last, SessionSpawned):
        return bounds.session_wall_clock_s
    if isinstance(last, InfraRetryScheduled):
        return last.delay_s
    return None


def _incident_of(log: Sequence[Event], halt_seq: int) -> dict[str, str] | None:
    """The cause and detail of the last incident before the halt at ``halt_seq``, if any."""
    for event in reversed(log):
        if event.seq < halt_seq and isinstance(event, Incident):
            return {"cause": event.cause, "detail": event.detail}
    return None


def _halt_served(log: Sequence[Event], halted: Halted) -> dict[str, object]:
    """The halt as the status route serves it, with the incident it rests on where one is named."""
    served: dict[str, object] = {
        "seq": halted.seq,
        "reason": halted.reason,
        "detail": halted.detail,
    }
    # What the incident says (what is held on what, for a wait with nothing to decide): the halt's
    # own detail names only its cause. Left out where there is none, so a halt keeps its shape.
    incident = _incident_of(log, halted.seq) if halted.reason == "incident" else None
    if incident is not None:
        served["incident"] = incident
    return served


def status(context: Context, params: Mapping[str, str]) -> Response:
    """Where the run stands: the loop's next step, a halt owed or taken, and each completion.

    Also whether the run acts on a person's decisions, the modules whose sign-off is owed, in
    plan order, each subtask that waits for sizing's closing pass, and each contract item a reopen
    superseded with the item whose decision reopened its module, as replay holds them; and when
    the log last wrote, this server's clock, and the longest a living run goes without a line
    after that one (:func:`_silence_bound`). A page tells from the three a run whose process
    appears gone, and never reads its own clock for it.
    """
    run_dir = run_dir_of(context, params)
    log = _log(context, run_dir)
    state = replay(log)
    bounds = load_run_config(_file(context, run_dir, RUN_CONFIG)).bounds
    last = log[-1] if log else None
    step = state.next_step()
    halted, owed = state.halted, state.owed_halt()
    return json_response(
        {
            "next_step": {
                "kind": step.kind,
                "subtask_id": step.subtask_id,
                "attempt": step.attempt,
                "point": step.point,
            },
            "halted": None if halted is None else _halt_served(log, halted),
            "owed_halt": None
            if owed is None
            else {"cause": owed.cause, "subtask_id": owed.subtask_id, "detail": owed.detail},
            "completion": _completion(state),
            # Whether a person's decision acts in this run: in one that records decisions only,
            # an escalated end waits on no one, and the modules whose sign-off is owed are named.
            "acts": state.acts,
            "sign_offs_owed": state.sign_offs_open(),
            # Of those, each whose latest item is still open to a person's decision: in a run that
            # acts, one whose latest item was decided can be signed by nothing left in the run.
            "sign_offs_open_to_decide": sign_offs_open_to_decide(state),
            # Whether an escalated end is for those sign-offs alone: false where the integration
            # call failed and its item is open to a person as well.
            "ends_on_sign_offs_alone": state.ends_on_sign_offs_alone(),
            # Whether it ended for the failed gate with nothing open that can act: it waits on none.
            "ended_on_failed_gate": ended_on_failed_gate(state),
            "waiting": [s for s in state.order if state.subtasks[s].status == "waiting"],
            # Each subtask that never ran, or whose ordered retry never ran, where the run ended as
            # ``unrun`` or escalated for a sign-off owed: why, and the readers that merged without
            # it. Empty for every other run, a run still going included.
            "never_ran": never_ran_at(state, step.kind),
            # Each builder held while the module whose design it implements has not merged.
            "held": held_builders(state).get("held", []),
            # Each closing pass held while a domain module has neither merged nor ended without
            # a merge, with the modules it waits for.
            "closing_waits": closing_waits(state).get("closing_waits", []),
            # Each builder the plan lists before the designer whose design it may build, as a
            # plain sentence: nothing is held for it, so a person is told to check the order.
            "misordered": misordered_words(state),
            "superseded": dict(state.superseded),
            # Each module a person restarted, by the subtask that took its place ("restarted as").
            "restarted": {
                s: sub.successor for s, sub in state.subtasks.items() if sub.successor is not None
            },
            # Each module that did not merge in a run that ended without its integration call,
            # where the run allows restarts: why, and whether it can be restarted. Else empty.
            "complete_except": complete_except(state),
            "last_line_at": None if last is None else last.ts,
            # This server's clock, in the log's own fixed-width form: a page measures the silence
            # against it, never against its own clock, and GET and HEAD answer the same length.
            "server_now": utc_now().strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "silence_bound_s": _silence_bound(last, bounds),
        }
    )


def tokens(context: Context, params: Mapping[str, str]) -> Response:
    """The token account: per attribution, per kind of spender, and the run's total.

    Beside them, per attribution, the usage of responses the binary cut short: those its totals
    leave out, in none of these figures and with their billing unknown; and those its totals
    count, in these figures as in the totals, listed so that what they streamed is seen to be in
    no figure.
    """
    run_dir = run_dir_of(context, params)
    account = TokenAccount.from_events(_log(context, run_dir))

    def dumped(by: Mapping[str, _Record]) -> dict[str, object]:
        return {key: _model(usage) for key, usage in by.items()}

    return json_response(
        {
            "by_attribution": dumped(account.by_attribution()),
            "by_kind": dumped(account.by_kind()),
            "total": _model(account.total()),
            "not_in_binary_totals_billing_unknown": dumped(account.abandoned()),
            "cut_short_in_binary_totals": dumped(account.cut_in_binary_totals()),
        }
    )


def gate_checks(context: Context, params: Mapping[str, str]) -> Response:
    """Every gate event with its record's bound, message and details, one per line."""
    run_dir = run_dir_of(context, params)
    found = recorded_gate_checks(
        _file(context, run_dir, EVENTS), _file(context, run_dir, RUN_CONFIG)
    )
    return _lines(render_jsonl(found))


def release_checks_alone(context: Context, params: Mapping[str, str]) -> Response:
    """Every check of the gate's calls at the parts' release, one per line, and nothing else.

    They are no gate events, so the gate checks' route leaves them out and no count reads them.
    The Gate checks page shows them in a group of their own.
    """
    run_dir = run_dir_of(context, params)
    found = recorded_release_checks(
        _file(context, run_dir, EVENTS), _file(context, run_dir, RUN_CONFIG)
    )
    return _lines(render_jsonl(found))


def _journal(context: Context, run_dir: Path) -> Path:
    """The run's graph directory, with its journal held to the allowlist first."""
    store = _file(context, run_dir, STORE)
    _file(context, run_dir, STORE, JOURNAL_NAME)
    return store


def _revision(params: Mapping[str, str], name: str) -> int:
    return int(params[name])


def _node_of(line: JournalLine) -> object:
    return validate_node(line.payload).model_dump(mode="json")


def graph_at_revision(context: Context, params: Mapping[str, str]) -> Response:
    """Every node as it stood at a journal revision, each with the revision it was written at."""
    run_dir = run_dir_of(context, params)
    store = _journal(context, run_dir)
    revision = _revision(params, "revision")
    try:
        at = graph_at(store, revision)
    except RevisionNotFoundError as exc:
        raise NotFoundError(str(exc), **exc.context) from None
    return json_response(
        {
            "revision": revision,
            "head_revision": len(journal_records_after(store, 0)),
            **_judged(
                context, run_dir, {node_id: line.rev for node_id, line in at.items()}, revision
            ),
            "nodes": {
                node_id: {"revision": line.rev, "node": _node_of(line)}
                for node_id, line in at.items()
            },
        }
    )


def history(context: Context, params: Mapping[str, str]) -> Response:
    """One node's every revision, oldest first, each with who wrote it.

    A revision at or below the head decomposition recorded is the given design's. One whose
    values a part's decision stated, before any attempt, is a ``person``'s, or a ``rule``'s where
    a rule of the run decided and no person signed. Any other belongs to the merged attempt whose
    writes the event log names.
    """
    run_dir = run_dir_of(context, params)
    store = _journal(context, run_dir)
    node_id = params["node"]
    lines = node_history(store, node_id)
    if not lines:
        msg = "the run's journal holds no such node"
        raise NotFoundError(msg, node=node_id)
    log = _log(context, run_dir)
    baseline, change_sets = change_history(log)
    stated, by = stated_writes(log), stated_by(log)
    writer: dict[int, object] = {
        line.rev: by.get(line.rev) for line in lines if stated.get(line.rev) == node_id
    }
    writer |= {
        revision: {"subtask_id": change.subtask_id, "attempt": change.attempt}
        for change in change_sets
        for revision in change.revisions
    }
    return json_response(
        {
            "node_id": node_id,
            "baseline": baseline,
            "history": [
                {
                    "revision": line.rev,
                    "op": line.op,
                    "version": line.version,
                    "written_by": "decomposition" if line.rev <= baseline else writer.get(line.rev),
                    "node": _node_of(line),
                }
                for line in lines
            ],
        }
    )


def diff(context: Context, params: Mapping[str, str]) -> Response:
    """The store's change list between two revisions, and each changed node at both."""
    run_dir = run_dir_of(context, params)
    store = _journal(context, run_dir)
    since, until = _revision(params, "from"), _revision(params, "to")
    if since > until:
        msg = "a diff runs from an earlier revision to a later one"
        raise NotFoundError(msg, revision_from=str(since), revision_to=str(until))
    try:
        changes = journal_diff(store, since, until)
        before, after = graph_at(store, since), graph_at(store, until)
    except RevisionNotFoundError as exc:
        raise NotFoundError(str(exc), **exc.context) from None
    changed = sorted({change.node_id for change in changes})

    def at(found: Mapping[str, JournalLine], node_id: str) -> object:
        line = found.get(node_id)
        return None if line is None else {"revision": line.rev, "node": _node_of(line)}

    return json_response(
        {
            "from": since,
            "to": until,
            "changes": [
                {
                    "revision": change.revision,
                    "node_id": change.node_id,
                    "version": change.version,
                    "op": change.op,
                }
                for change in changes
            ],
            "nodes": {
                node_id: {"before": at(before, node_id), "after": at(after, node_id)}
                for node_id in changed
            },
        }
    )


def _queue_files(context: Context, run_dir: Path) -> None:
    """Hold the queue's files and the event log to the allowlist before anything reads them."""
    for path in queue_files(run_dir):
        context.allowlist.resolve(path)


def _streams(context: Context, run_dir: Path) -> Callable[[str], bytes | None]:
    """A session's stream by its id, held to the allowlist before it is read.

    A trajectory's path is built from the session id its link names, never taken as recorded.
    A stream the allowlist refuses (a link out of the run, a second name) is not read; it is
    reported as tampered, which is what the decision's own check finds as well.
    """

    def stream(session_id: str) -> bytes | None:
        try:
            path = _file(context, run_dir, *stream_parts(session_id))
        except PathRefusedError as exc:
            raise OSError(errno.EPERM, str(exc)) from None
        return read_stream(path)

    return stream


def queue(context: Context, params: Mapping[str, str]) -> Response:
    """The open items and every decision with its mark, as ``physgate queue list`` prints them.

    The command adds ``what_each_decision_does`` to each open item that states a consequence; the
    page says the same sentences from the item's own record, so the route sends none.

    Each open item's trajectory statuses are read through the allowlist, as the item view's are.
    """
    run_dir = run_dir_of(context, params)
    _queue_files(context, run_dir)
    return json_response(queue_listing(run_dir, read_stream=_streams(context, run_dir)))


def queue_item(context: Context, params: Mapping[str, str]) -> Response:
    """One item as a person is shown it: open or not, its digest, each trajectory's seal status.

    The view is stamped in the server's register under a new id, sent with it: a decision taken on
    it sends the id back, and its review time runs from this stamp (ARCH-130).
    """
    run_dir = run_dir_of(context, params)
    _queue_files(context, run_dir)
    view = item_view(run_dir, int(params["position"]), read_stream=_streams(context, run_dir))
    if view is None:
        msg = "the run's queue holds no item at that position"
        raise NotFoundError(msg, position=params["position"])
    view_id = context.views.shown(run_dir, view.item.item_id, view.item_sha256)
    return json_response({**view.model_dump(mode="json"), "view_id": view_id})
