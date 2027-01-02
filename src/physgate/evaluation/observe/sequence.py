"""A run's sequences as a rerun compares them, and the first place two runs part.

What "reproduces" means is set by what is controllable, and stated here in code.
The binary exposes no seed and no temperature, so there are two levels:

- **exact**, for a run whose model calls went to a scripted endpoint on this
  machine (a loopback address) or to no endpoint at all. Every record must match
  after a normalisation of exactly the fields that differ between two runs of
  one brief and seed by construction, measured, not assumed:

  - *mapped:* the run id and the run directory to placeholders; each session id
    to its order of first appearance; each commit id to its git tree, since a
    commit id carries its commit time;
  - *dropped:* ``ts`` on every line; the ``seconds`` a worktree removal and the
    installation check took; a token line's ``message_id``; the scratch
    ``graph_root`` of a proposal check; a review's usage ``message_id``s; a
    trajectory's seal, whose stream carries uuids and durations by design; the flag
    cache a session's binary held, which the provider's side changes between sessions; a
    spawned process's pid and start time, and its role prompt's digest and length (the prompt
    can name the session's own directory, and a run recorded before them has none); the
    escalation decision's latency; when a proposed plan's call and that plan's review began
    and ended, and the seal of the call's stream on the review's line; and the first
    line's configuration digest, which is replaced by comparing the two configurations
    with the run id mapped.

  Then these must be equal: the configuration, every event line field by field,
  the ledger, the approval queue and its decisions, the graph journal raw, and
  the tree of every commit on the run's branches and in its store repository.

- **decisions**, for a run on a real model. Its prompt differs between reruns
  (the binary's own context names the run's branch, a short commit id and the
  date) and it has no seed, so what must match is the sequence of decisions
  only: the verdict of the plan's review, and of the gate on the declared parts;
  each planned subtask; per attempt the gate verdict and failing check, or
  why the gate was skipped, the review verdict, how the attempt ended, and the
  escalation decision's answer, confidence, backend and route; the
  integration gate; and a halt. Tokens, trees, trajectories and durations are
  reported as measured differences and never scored.

The lists below are data. Adding a field to them after comparisons exist changes
what those comparisons meant, so it is a decision, not an edit. The decisions so far:

- **31.12.2026**, two changes, approved by the project's owner. *The exact
  comparison leaves out the clock times of a proposed plan and of its review, and
  the seal on the review's line.* No two runs share them, so a run whose plan was
  reviewed was never reproduced. *The verdict of the plan's review and that of the
  parts gate are steps of the decision sequence.* Where the two only observe,
  nothing after them shows how they came out, so a rerun in which one failed that
  had passed was called reproduced. A comparison reported before that day was made
  without the two steps and is not made again.
- **31.12.2026**, approved by the project's owner. *A rerun that stopped for a
  person, or halted, is judged on the steps both runs hold* (:func:`parted_before_stop`).
  It was refused as not ended, also where it had already decided otherwise, so the
  difference was reported nowhere.
- **02.01.2027**, two changes, approved by the project's owner. *Between two ended
  runs on a real model a pause is no difference* (:func:`scored_steps`): a halt on the
  account's usage limit, on a refused credential or on a failed machine that a resume
  took on, the failed sessions it was written for, and the steps the resume took again
  from the attempt's checkpoint. None of them says what was decided, and a rerun that
  had only waited was never reproduced. An incident, and every stop the record does not
  clearly give one of those three reasons for, is still a difference. What was left out
  is said beside the verdict. The exact level leaves out no stop. *The run's own id at
  the head of a queue item's id is replaced* (:func:`item_ids_replaced`) where the
  decisions of two ended runs are compared, as the exact records have it replaced: no
  two runs share it, so a run that raised an item was never reproduced. A comparison
  reported before that day is not made again.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from physgate.evaluation.observe.exceptions import ManifestError
from physgate.lines import split_lines
from physgate.orchestrator.exceptions import GitError
from physgate.orchestrator.git import git
from physgate.orchestrator.run_config import RunConfig

Level = Literal["exact", "decisions"]
#: Where a position in a record stands in the run: event line, subtask, attempt, stage.
Position = tuple[int | None, str | None, int | None, str | None]

#: Dropped before an exact comparison: on every line, and per event kind.
DROPPED_EVERYWHERE: frozenset[str] = frozenset({"ts"})
DROPPED: dict[str, frozenset[str]] = {
    "worktree_removed": frozenset({"seconds"}),
    # A run recorded before its installation's packages were has no list, and its rerun has one.
    # Two installations with other packages still part: at the manifest digest every environment
    # line carries, which covers each package's own record of its name and version.
    "install_checked": frozenset({"seconds", "packages"}),
    "tokens_used": frozenset({"message_id"}),
    "proposals_checked": frozenset({"graph_root"}),
    # The flag cache a session's binary held: the provider's side changes it between sessions
    # minutes apart (measured), so it is recorded and counted, and compared nowhere.
    "session_ended": frozenset({"trajectory_seal", "flag_cache"}),
    # The fingerprint of the graph journal: a run recorded before it was has none, and its rerun
    # has one. The journal itself is compared, line by line, as a record of its own.
    "decomposed": frozenset({"flag_cache", "journal_sha256"}),
    "write_done": frozenset({"journal_sha256"}),
    "parts_write_done": frozenset({"journal_sha256"}),
    "leftover_read": frozenset({"trajectory_seal"}),
    # When the plan's call, and the plan's review, began and ended, on the wall clock; and the
    # seal of the call's stream, which carries ids and durations as a trajectory's does. The
    # plan's digest, the review's result and why there is none are compared.
    "plan_proposed": frozenset({"started", "ended"}),
    "design_review_ran": frozenset({"started", "ended", "stream_seal"}),
    # The restart allowance is written by code from the configuration, as its digest is: a run
    # recorded before the allowance existed and its rerun today differ there and nowhere else.
    "run_started": frozenset({"config_sha256", "restarts"}),
    # A spawned process's pid and start time are the machine's, never the same twice. A role
    # session's prompt digest and length: the prompt names the session's own directory where
    # it is given an issued state, which no mapping reaches inside a digest; and a run recorded
    # before they were has none, so leaving them out compares what every comparison did before.
    "session_spawned": frozenset({"pid", "started", "prompt_sha256", "prompt_bytes"}),
}
#: Dropped at a path inside a line, per event kind; ``*`` stands for every item of
#: a list. A review's message ids are random on any real API, like a token line's.
DROPPED_AT: dict[str, tuple[tuple[str, ...], ...]] = {
    "review_ran": (
        ("result", "usage", "*", "message_id"),
        ("result", "managed", "*", "flag_cache"),
    ),
    "review_unavailable": (("managed", "*", "flag_cache"),),
    # How long the escalation backend took is measured on the wall clock, never the same
    # twice; what it answered, and how that routed, are compared.
    "escalation_decided": (("decision", "latency_ms"),),
}

#: The records of an exact comparison, in the order a divergence is looked for.
RECORDS: tuple[str, ...] = (
    "config",
    "events",
    "ledger",
    "queue",
    "queue_decisions",
    "journal",
    "git",
)

#: A field one line has and the other does not, as a divergence shows it.
_ABSENT = "<absent>"
_FIRST = ("kind", "step")
_COMMIT = re.compile(r"\b[0-9a-f]{40}\b")
_LOOPBACK = re.compile(r"^https?://(127\.\d+\.\d+\.\d+|localhost|\[::1\])(:\d+)?(/.*)?$")


#: The steps that say a run stopped or a session failed, and not what was decided: a pause, a
#: fault of the machine, an incident. One run can hold them and the other not with every
#: decision the same.
STOPS: frozenset[str] = frozenset({"infrastructure", "incident", "halted"})
#: The steps an attempt takes before it ends. A resume takes them again from the attempt's
#: checkpoint, and an attempt that has not ended has not yet decided by them.
IN_ATTEMPT: frozenset[str] = frozenset(
    {"declared", "disputed", "gate", "gate_skipped", "arbitrated", "review"}
)
#: The lines that end an attempt: its merge, its rejection, and for one that ended without
#: either (a blocked review, a review with no verdict, a dispute for a person) what follows it.
_ENDS_ATTEMPT: frozenset[str] = frozenset(
    {
        "merged",
        "attempt_rejected",
        "escalation_decided",
        "escalated",
        "follow_up_ended",
        "sign_off_fix_ended",
        "subtask_rejected",
    }
)
#: The results on the whole design, at most one a run: the gate's, or why it did not run.
_INTEGRATION: frozenset[str] = frozenset({"integration_gate", "integration_skipped"})
#: The steps compared module by module once a person has decided something: an attempt's own, and
#: how it ended.
_OF_AN_ATTEMPT: frozenset[str] = IN_ATTEMPT | {"merged", "rejected", "escalation"}
#: A sign-off's raise, and the raise of one a halt lost: two lines for one thing.
_RAISES: frozenset[str] = frozenset({"sign_offs_raised", "sign_off_raised_again"})


#: What a pause that is no difference was for: the account's usage limit, a credential the API
#: refused, or a machine that failed.
PauseKind = Literal["usage_limit", "credential_refused", "machine"]
#: The halts whose reason alone says which, each with the cause of the session's end it follows.
_PAUSED_FOR: dict[str, tuple[PauseKind, str]] = {
    "usage_limit": ("usage_limit", "usage_limit"),
    "credential_refused": ("credential_refused", "credential_refused"),
    "os_layer_unavailable": ("machine", "sandbox_unavailable"),
}
#: The causes that clearly name a failed machine, where the retries of a session ran out. Every
#: other cause is the session's own (its turns, its time, its prompt, its refused calls) or does
#: not say whose it was: no result, an unexpected exit, and an API error, which is logged alike
#: for a service that was down, a request refused for what it held and an answer cut at the cap.
_MACHINE_CAUSES: frozenset[str] = frozenset({"sandbox_unavailable", "disk_full"})
#: The words of a halt whose retries ran out, a role session's and a review's: the one place the
#: log names what ended a review.
_RETRIES_RAN_OUT = re.compile(
    r"subtask \S+ attempt \d+: (?P<review>review session \S+ ended with )?(?P<cause>[a-z_]+) "
    r"after \d+ infrastructure retries(?: of its review; resume \(its review is still owed\))?"
)
#: How the last try of such a review ends its own line, after the words on how it ended.
_OWED_AGAIN = "; the run halts infrastructure_exhausted, the review owed again at its resume"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Pause(_Frozen):
    """A pause a run was taken on from, left out of the comparison of its decisions."""

    kind: PauseKind
    #: The cause as the log names it.
    cause: str
    #: The sequence number of the halt's line.
    seq: Annotated[int, Field(ge=0)]
    subtask_id: str
    #: How many decision steps the resume took again from the attempt's checkpoint, which are
    #: left out with it as they stood before the pause.
    taken_again: Annotated[int, Field(ge=0)]


class Divergence(_Frozen):
    """The first place two runs' records part, and where in the run it was."""

    record: str
    #: The line's position in its record.
    index: Annotated[int, Field(ge=0)]
    #: The event line the position stands for: for the event log its own sequence
    #: number, for a decision the line that made it.
    seq: Annotated[int, Field(ge=0)] | None
    #: The first field that differs, as a dotted path; ``None`` when one run has no
    #: line at this position.
    field: str | None
    recorded: str | None
    rerun: str | None
    subtask_id: str | None
    attempt: Annotated[int, Field(ge=1)] | None
    #: The stage the attempt was in when the lines parted.
    stage: str | None


def level_of(config: RunConfig) -> Level:
    """How a run is compared: exactly when no real model answered it."""
    return "exact" if _LOOPBACK.fullmatch(config.endpoint) else "decisions"


def _text_lines(data: bytes, path: Path) -> list[str]:
    """The lines of ``data``, a record's bytes read from ``path``, which a refusal names."""
    try:
        return split_lines(data.decode("utf-8"))
    except UnicodeDecodeError as exc:
        msg = "a record is not text"
        raise ManifestError(msg, path=str(path), detail=str(exc)) from None


def _lines(path: Path, *, torn_tail: bool = False) -> list[dict[str, Any]]:
    """The record at ``path`` as its lines; one that is not there has none.

    With ``torn_tail`` what follows the last newline is left out: a write a kill cut short.

    Raises:
        ManifestError: the record is not text, or a line of it is not a JSON object.
    """
    if not path.exists():
        return []
    data = path.read_bytes()
    if torn_tail:
        data = data[: data.rfind(b"\n") + 1]
    out: list[dict[str, Any]] = []
    for raw in _text_lines(data, path):
        if raw.strip():
            try:
                line = json.loads(raw)
            except ValueError as exc:
                msg = "a record holds a line that is not JSON"
                raise ManifestError(msg, path=str(path), detail=str(exc)) from None
            if not isinstance(line, dict):
                msg = "a record holds a line that is not an object"
                raise ManifestError(msg, path=str(path))
            out.append(line)
    return out


def _walk(value: Any) -> Iterator[tuple[str, Any]]:  # noqa: ANN401 - JSON of any shape
    if isinstance(value, dict):
        for key, item in value.items():
            yield key, item
            yield from _walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item)


class RunView:
    """A run as an exact comparison reads it: its records with the measured normalisation."""

    def __init__(self, run_dir: Path) -> None:
        """Read the run's identity, its sessions in order and its commits' trees."""
        self.run_dir = Path(run_dir).resolve()
        try:
            self.config: dict[str, Any] = json.loads((self.run_dir / "run.json").read_text())
        except FileNotFoundError:
            msg = "the run directory holds no configuration"
            raise ManifestError(msg, run_dir=str(self.run_dir)) from None
        self.run_id: str = self.config["run_id"]
        self.events = log_lines(self.run_dir)
        self.sessions: dict[str, str] = {}
        for line in self.events:
            for key, value in _walk(line):
                # A review that never got a session names none: a null is no name to replace.
                if key not in ("session_id", "attribution") or not isinstance(value, str):
                    continue
                sid = value.split(":", 1)[1] if key == "attribution" else value
                if sid not in self.sessions:
                    self.sessions[sid] = f"<session {len(self.sessions) + 1}>"
        self.trees: dict[str, str] = {}
        for repo in self._repositories():
            # The repository names its tips (every ref and every worktree's HEAD, as
            # ``--all`` reads them); the history from them is walked in the clean object
            # store, so a ``shallow`` or graft file in the repository cannot cut it short.
            tips = git(repo, "rev-list", "--all", "--no-walk=unsorted")
            if not tips.strip():
                continue
            walked = git(repo, "log", "--format=%H %T", "--stdin", stdin=tips, objects_only=True)
            for row in walked.splitlines():
                commit, tree = row.split()
                self.trees[commit] = tree
        self._names: dict[str, str] = {
            str(self.run_dir): "<run-dir>",
            **self.sessions,
            self.run_id: "<run>",
        }
        longest_first = sorted(self._names, key=len, reverse=True)
        self._pattern = re.compile("|".join([*map(re.escape, longest_first), _COMMIT.pattern]))

    def _repositories(self) -> list[Path]:
        return [
            repo
            for repo in (self.run_dir / "worktrees" / "_integration", self.run_dir / "store")
            if (repo / ".git").exists()
        ]

    def text(self, value: str) -> str:
        """``value`` with the run's own identifiers replaced by what they stand for.

        One pass, the longest name first, so a placeholder already written is never
        rewritten: a run id such as ``run-d`` occurs inside ``<run-dir>``.
        """

        def swap(found: re.Match[str]) -> str:
            name = found[0]
            if name in self._names:
                return self._names[name]
            return f"<tree {self.trees[name]}>" if name in self.trees else name

        return self._pattern.sub(swap, value)

    def value(self, value: Any) -> Any:  # noqa: ANN401 - JSON of any shape
        """``value`` normalised throughout."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, dict):
            return {self.text(k): self.value(v) for k, v in value.items()}
        return value

    def line(self, line: dict[str, Any]) -> dict[str, Any]:
        """One line with the dropped fields removed and the rest normalised."""
        kind = str(line.get("kind"))
        dropped = DROPPED_EVERYWHERE | DROPPED.get(kind, frozenset())
        kept: Any = {k: v for k, v in line.items() if k not in dropped}
        for path in DROPPED_AT.get(kind, ()):
            kept = _drop_at(kept, path)
        normalised: dict[str, Any] = self.value(kept)
        return normalised

    def git_trees(self) -> list[dict[str, Any]]:
        """Every branch of the run, and the store repository, as the trees of its commits."""
        out = []
        repos = self._repositories()
        integration = self.run_dir / "worktrees" / "_integration"
        if integration in repos:
            prefix = f"refs/heads/physgate/{self.run_id}/"
            listed = git(integration, "for-each-ref", "--format=%(refname) %(objectname)", prefix)
            tips = dict(line.split(" ", 1) for line in listed.splitlines() if line)
            for ref in sorted(tips):
                # Graph order: commits of one second would otherwise order by chance. The
                # ref is resolved in the repository and its history walked in the clean store.
                trees = git(
                    integration, "log", "--topo-order", "--format=%T", tips[ref], objects_only=True
                ).split()
                out.append({"ref": self.text(ref), "trees": trees})
        store = self.run_dir / "store"
        if store in repos:
            try:
                head = git(store, "rev-parse", "--verify", "HEAD").strip()
                trees = git(
                    store, "log", "--topo-order", "--format=%T", head, objects_only=True
                ).split()
                out.append({"ref": "store", "trees": trees})
            except GitError:  # a store repository with no commit yet
                out.append({"ref": "store", "trees": []})
        return out

    def records(self) -> dict[str, list[dict[str, Any]]]:
        """The records of an exact comparison, normalised, by name."""
        journal = self.run_dir / "store" / "journal.jsonl"
        return {
            "config": [self.value(self.config)],
            "events": [self.line(e) for e in self.events],
            "ledger": [self.line(e) for e in _lines(self.run_dir / "ledger.jsonl")],
            "queue": [self.line(e) for e in _lines(self.run_dir / "queue.jsonl")],
            "queue_decisions": [
                self.line(e) for e in _lines(self.run_dir / "queue_decisions.jsonl")
            ],
            "journal": [
                {"raw": raw}
                for raw in (_text_lines(journal.read_bytes(), journal) if journal.exists() else [])
            ],
            "git": self.git_trees(),
        }


def _drop_at(value: Any, path: tuple[str, ...]) -> Any:  # noqa: ANN401 - JSON of any shape
    """``value`` without the field at ``path``; a missing step leaves it as it is."""
    if not path:
        return value
    head, rest = path[0], path[1:]
    if head == "*":
        return [_drop_at(item, rest) for item in value] if isinstance(value, list) else value
    if not isinstance(value, dict) or head not in value:
        return value
    if not rest:
        return {k: v for k, v in value.items() if k != head}
    return {**value, head: _drop_at(value[head], rest)}


def _flat(value: Any, prefix: str = "") -> dict[str, Any]:  # noqa: ANN401 - JSON of any shape
    if isinstance(value, dict) and value:
        out: dict[str, Any] = {}
        for key, item in value.items():
            out.update(_flat(item, f"{prefix}.{key}" if prefix else key))
        return out
    if isinstance(value, list) and value:
        out = {}
        for i, item in enumerate(value):
            out.update(_flat(item, f"{prefix}[{i}]"))
        return out
    return {prefix: value}


def first_divergence(
    record: str,
    recorded: Sequence[dict[str, Any]],
    rerun: Sequence[dict[str, Any]],
    where: Callable[[int], Position] | None = None,
) -> Divergence | None:
    """The first line at which two runs' records differ, and its first differing field.

    ``where`` names the event line, subtask, attempt and stage a position stands for.
    """
    for index in range(max(len(recorded), len(rerun))):
        mine = recorded[index] if index < len(recorded) else None
        theirs = rerun[index] if index < len(rerun) else None
        if mine == theirs:
            continue
        field = None
        if mine is not None and theirs is not None:
            fm, ft = _flat(mine), _flat(theirs)
            # What a line is comes first: a different kind or step says more than any field.
            keys = sorted(fm.keys() | ft.keys(), key=lambda k: (k not in _FIRST, k))
            field = next(k for k in keys if fm.get(k, _ABSENT) != ft.get(k, _ABSENT))
        seq, subtask, attempt, stage = where(index) if where else (None, None, None, None)
        return Divergence(
            record=record,
            index=index,
            seq=seq,
            field=field,
            recorded=None if mine is None else json.dumps(_pick(mine, field), sort_keys=True),
            rerun=None if theirs is None else json.dumps(_pick(theirs, field), sort_keys=True),
            subtask_id=subtask,
            attempt=attempt,
            stage=stage,
        )
    return None


def _pick(line: dict[str, Any], field: str | None) -> Any:  # noqa: ANN401 - JSON of any shape
    return line if field is None else _flat(line).get(field, _ABSENT)


def event_position(
    events: Sequence[dict[str, Any]], seqs: Sequence[int] | None = None
) -> Callable[[int], Position]:
    """For a position in a record drawn from ``events``: its line, subtask, attempt and stage.

    ``seqs`` maps each position to the event line it came from; by default a
    position is the line itself.
    """
    by_seq = {line.get("seq"): i for i, line in enumerate(events)}

    def where(index: int) -> Position:
        if seqs is not None:
            if index >= len(seqs):
                return None, None, None, None
            index = by_seq[seqs[index]]
        if index >= len(events):
            return None, None, None, None
        line = events[index]
        subtask, attempt = line.get("subtask_id"), line.get("attempt")
        stage = None
        for earlier in events[: index + 1]:
            if (
                earlier.get("kind") == "stage_entered"
                and earlier.get("subtask_id") == subtask
                and earlier.get("attempt") == attempt
            ):
                stage = earlier.get("stage")
        seq = line.get("seq")
        return (
            seq if isinstance(seq, int) else None,
            subtask if isinstance(subtask, str) else None,
            attempt if isinstance(attempt, int) else None,
            stage if isinstance(stage, str) else None,
        )

    return where


def decisions(events: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The run's decisions in log order, each with the sequence number that made it."""
    out: list[dict[str, Any]] = []
    for e in events:
        kind, at = e.get("kind"), {"subtask_id": e.get("subtask_id"), "attempt": e.get("attempt")}
        step: dict[str, Any] | None = None
        if kind == "design_review_ran":
            # One step per round; a review that came to no verdict says so with a null.
            result = e.get("result")
            step = {"step": "plan_review", "verdict": result["verdict"] if result else None}
        elif kind == "parts_gate_ran" and e["result"] is not None:
            # As the gate's other two steps; with the gate off there is no verdict and no step.
            result = e["result"]
            step = {"step": "parts_gate", "verdict": result["verdict"]}
            step["failing_check"] = result["failing_check"]
        elif kind == "subtask_planned":
            step = {"step": "planned", "subtask_id": e["subtask_id"]}
        elif kind == "gate_ran":
            result = e["result"]
            step = {"step": "gate", **at, "verdict": result["verdict"]}
            step["failing_check"] = result["failing_check"]
        elif kind == "gate_skipped":
            step = {"step": "gate_skipped", **at, "reason": e["reason"]}
        elif kind == "review_ran":
            step = {"step": "review", **at, "verdict": e["result"]["verdict"]}
        elif kind == "merged":
            step = {"step": "merged", **at}
        elif kind == "dispute_recorded":
            # Which quantity, never the value or the reason: those are the session's.
            position = e["position"]
            step = {"step": "disputed", **at, "node": position["node_id"]}
            step["quantity"] = position["name"]
        elif kind == "arbitration_decided":
            conflict = e["conflict"]
            step = {"step": "arbitrated", **at, "node": conflict["node_id"]}
            step |= {"quantity": conflict["quantity"], "level": e["level"]}
        elif kind == "attempt_rejected":
            step = {"step": "rejected", **at, "finding_key": e["finding_key"]}
        elif kind == "escalation_decided":
            # What was answered and how it routed; never how long it took, which no two
            # runs share.
            decision = e["decision"]
            step = {"step": "escalation", **at, "answer": decision["answer"]}
            step |= {"confidence": decision["confidence"], "backend": decision["backend_id"]}
            step["routed"] = decision["basis"] is not None
        elif kind == "escalated":
            step = {"step": "escalated", "subtask_id": e["subtask_id"]}
        elif kind == "attempt_returned":
            step = {"step": "returned", **at, "item_id": e["item_id"]}
        elif kind == "subtask_reopened" and "cause" in e:
            # Code's reopen after sizing's closing pass: its cause and edges, no decision.
            step = {"step": "reopened", **at, "cause": e["cause"], "owed": e["owed"]}
        elif kind == "subtask_reopened":
            step = {"step": "reopened", **at, "item_id": e["item_id"]}
        elif kind == "follow_up_ended":
            step = {"step": "follow_up_ended", **at, "why": e["why"]}
        elif kind == "session_ended" and e["outcome"] == "infrastructure":
            step = {"step": "infrastructure", **at, "cause": e["cause"]}
        elif kind == "incident":
            step = {"step": "incident", "subtask_id": e["subtask_id"], "cause": e["cause"]}
        elif kind == "integration_gate_ran":
            result = e["result"]
            step = {"step": "integration_gate", "verdict": result["verdict"]}
            step["failing_check"] = result["failing_check"]
        elif kind == "integration_gate_skipped":
            step = {"step": "integration_skipped", "reason": e["reason"]}
        elif kind == "integration_escalated":
            step = {"step": "integration_escalated"}
        elif kind == "halted":
            step = {"step": "halted", "reason": e["reason"]}
        elif kind == "completion_declared":
            # The modules declared, never the digest of the file's bytes: the decision is the list.
            step = {"step": "declared", **at, "modules": e["modules"]}
        elif kind == "module_completed":
            step = {"step": "completed", **at, "declared_by": e["declared_by"]}
        elif kind == "contract_pairs_planned":
            step = {"step": "contract_pairs", "pairs": e["pairs"]}
        elif kind == "contract_tested":
            # The pair, its verdict and whether it is the pair's first; never the commit, the
            # revision or the definition's digest, which no two reruns share.
            result = e["result"]
            step = {"step": "contract", "pair": result["pair"], "verdict": result["outcome"]}
            step["first"] = e["first"]
        elif kind == "contract_ruled":
            # The clause and its level; never the values or revisions, which no two reruns share.
            conflict = e["conflict"]
            step = {"step": "contract_ruled", "interface": conflict["interface"]}
            step |= {"quantity": conflict["quantity"], "level": e["level"]}
        elif kind == "contract_item_raised":
            step = {"step": "contract_item", "item_id": e["item_id"]}
        elif kind == "sign_offs_raised":
            # Each item and its module; never the values' digest or the revisions it binds.
            raised = [{"item_id": i["item_id"], "module": i["module"]} for i in e["raised"]]
            step = {"step": "sign_offs_raised", **at, "raised": raised}
        elif kind == "sign_off_raised_again":
            item = e["raised"]
            step = {"step": "sign_off_raised_again", **at, "found": e["found"]}
            step |= {"item_id": item["item_id"], "module": item["module"]}
        elif kind == "no_follow_up_owed":
            step = {"step": "no_follow_up_owed"}
        elif kind == "sign_off_fix_ended":
            step = {"step": "sign_off_fix_ended", **at, "why": e["why"]}
        elif kind == "design_pairs_planned":
            # Which module builds what another designs, and each naming the other way round.
            step = {"step": "design_pairs", "pairs": e["pairs"], "mutual": e.get("mutual", [])}
            if e.get("misordered"):
                step["misordered"] = e["misordered"]
        elif kind == "builder_held":
            # Why it is held, the item a person can act on and the chain, as the line says.
            step = {"step": "builder_held", "subtask_id": e["subtask_id"]}
            step |= {"designer": e["designer"], "nodes": e["nodes"], "why": e["why"]}
            step |= {"item_id": e.get("item_id"), "chain": e.get("chain")}
        elif kind == "builder_released":
            step = {"step": "builder_released", "subtask_id": e["subtask_id"]}
            step |= {"designer": e["designer"], "nodes": e["nodes"]}
        if step is not None:
            out.append({**step, "seq": e["seq"]})
    return out


def log_lines(run_dir: Path) -> list[dict[str, Any]]:
    """The run's event log as its lines, in order; a run with no log has none.

    A last line with no newline is a write a kill cut short. It is left out, as every reader of
    the log leaves it out.
    """
    return _lines(Path(run_dir) / "events.jsonl", torn_tail=True)


def settled_steps(
    events: Sequence[dict[str, Any]], *, ended: bool
) -> list[tuple[int, dict[str, Any]]]:
    """The run's decisions without what a stop left behind, each with its place in ``decisions``.

    Left out are the stops themselves (:data:`STOPS`) and the steps of an attempt that a resume
    took again from its checkpoint, which the log then holds twice. Of a run that has not
    ``ended``, so are the steps of an attempt still open. The run id at the head of a queue item's
    id is replaced, since no two runs share it.
    """
    steps = decisions(events)
    at = {step["seq"]: i for i, step in enumerate(steps)}
    gone = {i for i, step in enumerate(steps) if step["step"] in STOPS}
    under_way: dict[Any, list[int]] = {}
    for line in events:
        kind, subtask = line.get("kind"), line.get("subtask_id")
        if kind in _ENDS_ATTEMPT:
            under_way.pop(subtask, None)
        elif kind == "resumed" and line.get("point") != "diff":
            gone.update(under_way.pop(subtask, ()))
        place = at.get(line.get("seq"))
        if place is not None and steps[place]["step"] in IN_ATTEMPT:
            under_way.setdefault(subtask, []).append(place)
    if not ended:
        gone.update(i for places in under_way.values() for i in places)
    own = f"{events[0].get('run_id')}-" if events else ""
    return [(i, _without_run_id(step, own)) for i, step in enumerate(steps) if i not in gone]


def _without_run_id(value: Any, own: str) -> Any:  # noqa: ANN401 - JSON of any shape
    """``value`` with the run's own id at the head of a string replaced by a placeholder."""
    if isinstance(value, str):
        return f"<run>-{value[len(own) :]}" if own and value.startswith(own) else value
    if isinstance(value, list):
        return [_without_run_id(item, own) for item in value]
    if isinstance(value, dict):
        return {k: _without_run_id(v, own) for k, v in value.items()}
    return value


def item_ids_replaced(
    steps: Sequence[dict[str, Any]], events: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """``steps`` with the run's own id at the head of each queue item's id a placeholder.

    The item's id and nothing else: a module's name may begin as the run's id does, and both runs
    have that name alike. The rest of the item's id stays, and so does another run's.
    """
    own = f"{events[0].get('run_id')}-" if events else ""

    def swap(value: Any) -> Any:  # noqa: ANN401 - JSON of any shape
        if isinstance(value, dict):
            return {
                k: _without_run_id(v, own) if k == "item_id" else swap(v) for k, v in value.items()
            }
        return [swap(item) for item in value] if isinstance(value, list) else value

    return [swap(step) for step in steps]


def _ended_alike(tries: Sequence[dict[str, Any]]) -> bool:
    """Whether every try of a review that halted its run ended in the same words as the last."""
    said = [str(line.get("detail")) for line in tries]
    if not said or not said[-1].endswith(_OWED_AGAIN):
        return False
    last = said[-1].removesuffix(_OWED_AGAIN)
    return all(other == last for other in said[:-1])


def _paused_for(
    halted: dict[str, Any], tries: Sequence[dict[str, Any]]
) -> tuple[PauseKind, str] | None:
    """What a halt's line says it paused for, and the cause; ``None`` where it is no such pause.

    An incident is none. Neither is a halt whose retries ran out on a cause that is the session's
    own, or that does not clearly say the machine failed. A review's halt names the cause of its
    last try alone, and its tries are no decision steps, so one of ``tries``, the review's since
    the run was last taken on, that ended otherwise leaves it in doubt.
    """
    if halted.get("reason") != "infrastructure_exhausted":
        return _PAUSED_FOR.get(str(halted.get("reason")))
    said = _RETRIES_RAN_OUT.fullmatch(str(halted.get("detail")))
    if said is None or said["cause"] not in _MACHINE_CAUSES:
        return None
    if said["review"] is not None and not _ended_alike(tries):
        return None
    return "machine", said["cause"]


def scored_steps(
    events: Sequence[dict[str, Any]], level: Level
) -> tuple[list[tuple[int, dict[str, Any]]], tuple[Pause, ...]]:
    """The steps an ended run is compared on, each with its place in ``decisions``; its pauses.

    Every item's id is as :func:`item_ids_replaced` has it. At the exact level that is all. At the
    decisions level a pause (:func:`_paused_for`) that a resume took on is left out: its halt, the
    failed sessions right before it that ended for the same cause, and the steps the attempt had
    taken, where the resume took them again. What a resume took again after any other stop stays,
    and so does a failed session that the loop tried again with no halt: the run did not pause.
    """
    steps = item_ids_replaced(decisions(events), events)
    if level == "exact":
        return list(enumerate(steps)), ()
    at = {step["seq"]: i for i, step in enumerate(steps)}
    gone: set[int] = set()
    pauses: list[Pause] = []
    attempt_steps: dict[Any, list[int]] = {}
    failed: list[dict[str, Any]] = []
    tries: list[dict[str, Any]] = []
    halt: dict[str, Any] | None = None
    for line in events:
        kind, subtask = line.get("kind"), line.get("subtask_id")
        if kind in _ENDS_ATTEMPT:
            attempt_steps.pop(subtask, None)
        elif kind == "session_ended":
            failed = [*failed, line] if line.get("cause") is not None else []
        elif kind == "review_unavailable":
            tries.append(line)
        elif kind == "halted":
            halt = line
        elif kind == "resumed":
            again = [] if line.get("point") == "diff" else attempt_steps.pop(subtask, [])
            here = (subtask, line.get("attempt"))
            reviewed = [t for t in tries if (t["subtask_id"], t["attempt"]) == here]
            paused = None if halt is None else _paused_for(halt, reviewed)
            if halt is not None and paused is not None:
                of = (*here, paused[1])
                ended = [
                    at[e["seq"]]
                    for e in failed
                    if (e["subtask_id"], e["attempt"], e["cause"]) == of
                ]
                gone.update((at[halt["seq"]], *ended, *again))
                pauses.append(
                    Pause(
                        kind=paused[0],
                        cause=paused[1],
                        seq=halt["seq"],
                        subtask_id=line["subtask_id"],
                        taken_again=len(again),
                    )
                )
            halt, failed, tries = None, [], []
        place = at.get(line.get("seq"))
        if place is not None and steps[place]["step"] in IN_ATTEMPT:
            attempt_steps.setdefault(subtask, []).append(place)
    return [(i, step) for i, step in enumerate(steps) if i not in gone], tuple(pauses)


def same_beside_stops(
    recorded: Sequence[dict[str, Any]], rerun: Sequence[dict[str, Any]]
) -> bool | None:
    """Whether two runs that ended decided the same, their stops and what those repeated aside.

    ``None`` where neither stopped, and there is nothing to set aside. Every stop is set aside
    here, an incident among them, and everything a resume took again. The ids of queue items are
    compared as the comparison of two ended runs compares them (:func:`item_ids_replaced`).
    """
    sides = (recorded, rerun)
    if not any(e.get("kind") == "resumed" for side in sides for e in side) and not any(
        step["step"] in STOPS for side in sides for step in decisions(side)
    ):
        return None
    kept = []
    for side in sides:
        steps = item_ids_replaced(decisions(side), side)
        kept.append([_bare(steps[i]) for i, _ in settled_steps(side, ended=True)])
    mine, theirs = kept
    return mine == theirs


def answered_otherwise(
    recorded: Sequence[dict[str, Any]], rerun: Sequence[dict[str, Any]]
) -> tuple[str, ...]:
    """The queue items a person answered in both runs and not alike, by their ids.

    What a person answers is given to a run and not decided by it, so it is no step. An item only
    one of the two was asked, or has an answer to, is not named.
    """
    answers = []
    for log in (recorded, rerun):
        own = f"{log[0].get('run_id')}-" if log else ""
        # A held decision is taken twice, and the line that confirms it says the same again.
        answers.append(
            {
                _without_run_id(e["item_id"], own): (e.get("verb"), e.get("position"))
                for e in log
                if e.get("kind") == "decision_taken"
            }
        )
    mine, theirs = answers
    return tuple(item for item in mine if item in theirs and mine[item] != theirs[item])


def parted_before_stop(
    recorded: Sequence[dict[str, Any]], rerun: Sequence[dict[str, Any]]
) -> tuple[Divergence | None, int]:
    """Where a rerun that stopped had already decided otherwise, and how many steps were compared.

    Only steps that both runs hold are compared, and only whole ones (:func:`settled_steps`). One
    process takes one attempt at a time, in an order the plan and the decisions so far give. So,
    as in the comparison of two whole runs, the steps are compared in their order, and an order
    that differs is a difference.

    That holds until a person decides something. What the loop does next then depends on when the
    person did, and a rerun that still waits for that word goes on with another module first. From
    the first decision taken in either run on, each module's attempts are compared with the same
    module's alone, and their order among the modules is not.

    A result on the design as it stands (a contract's test and its rulings, the integration gate)
    depends on what had merged by then. It is compared where both runs had merged the same
    attempts in the same order, and nowhere else. The other steps that are no attempt's (a module
    sent to a person, reopened, returned, held or completed, a follow-up ended, a sign-off or a
    contract's item raised) follow from what the person answered and when, and are not compared
    from there on.
    """
    sides = []
    raises = {s["step"] for log in (recorded, rerun) for s in decisions(log)} & _RAISES
    for log in (recorded, rerun):
        steps = settled_steps(log, ended=False)
        if "sign_off_raised_again" in raises:
            # A halt lost a raise, and the resume made it on another line, at another place.
            steps = [(i, s) for i, s in steps if s["step"] not in _RAISES]
        first = next((e["seq"] for e in log if e.get("kind") == "decision_taken"), None)
        sides.append((steps, first))
    (mine, mine_asked), (theirs, theirs_asked) = sides
    compared = 0
    for (i, a), (_, b) in zip(mine, theirs, strict=False):
        if (mine_asked is not None and a["seq"] > mine_asked) or (
            theirs_asked is not None and b["seq"] > theirs_asked
        ):
            break
        compared += 1
        if _bare(a) != _bare(b):
            return _parted(recorded, i, a, b), compared
    else:
        return None, compared
    parted = []
    compared_in_order = compared
    for module in dict.fromkeys(a.get("subtask_id") for _, a in mine[compared_in_order:]):
        rows = (_attempts_of(module, side[compared_in_order:]) for side in (mine, theirs))
        for (i, a), (_, b) in zip(*rows, strict=False):
            compared += 1
            if _bare(a) != _bare(b):
                parted.append((i, a, b))
                break
    found, others = (_on_the_design(side, compared_in_order) for side in (mine, theirs))
    for key, (i, a) in found.items():
        if key in others:
            compared += 1
            if _bare(a) != _bare(others[key][1]):
                parted.append((i, a, others[key][1]))
    if not parted:
        return None, compared
    return _parted(recorded, *min(parted, key=lambda found: found[0])), compared


def _attempts_of(
    module: str | None, steps: Sequence[tuple[int, dict[str, Any]]]
) -> list[tuple[int, dict[str, Any]]]:
    """The steps of one module's attempts; a step that names no module is in no attempt."""
    return [
        (i, s)
        for i, s in steps
        if module is not None and s.get("subtask_id") == module and s["step"] in _OF_AN_ATTEMPT
    ]


def _on_the_design(
    steps: Sequence[tuple[int, dict[str, Any]]], start: int
) -> dict[tuple[Any, ...], tuple[int, dict[str, Any]]]:
    """The results on the design from place ``start`` on, by what each is of and what had merged.

    A contract's rulings are written straight after its test, so each is known by the pair tested
    last and its place among that test's rulings.
    """
    found: dict[tuple[Any, ...], tuple[int, dict[str, Any]]] = {}
    merged: tuple[tuple[str, int], ...] = ()
    pair, rulings = "", 0
    for place, (i, step) in enumerate(steps):
        kind = step["step"]
        if kind == "merged":
            merged = (*merged, (step["subtask_id"], step["attempt"]))
            continue
        if kind == "contract":
            pair, rulings = json.dumps(step["pair"], sort_keys=True), 0
            of: tuple[Any, ...] = (kind, pair)
        elif kind == "contract_ruled":
            rulings += 1
            of = (kind, pair, rulings)
        elif kind in _INTEGRATION:
            of = ("integration",)
        else:
            continue
        if place >= start:
            found[(*of, merged)] = (i, step)
    return found


def _bare(step: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in step.items() if k != "seq"}


def _parted(
    recorded: Sequence[dict[str, Any]], index: int, mine: dict[str, Any], theirs: dict[str, Any]
) -> Divergence | None:
    """The difference between two steps, at the recorded run's place ``index``."""
    where = event_position(recorded, [mine["seq"]])
    found = first_divergence("decisions", [_bare(mine)], [_bare(theirs)], where)
    return None if found is None else found.model_copy(update={"index": index})
