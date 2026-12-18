"""Sizing, a reader of its interface, and a person's item between them, on the real loop.

Sizing's opening pass produces one interface, which the decomposition wrote with the plan's
estimate; control reads it, and sizing reads control's, so the two read each other and control is
never held on sizing. Sizing's node holds another value than the estimate, so its change check
follows the interface (the real derivation, into a real store) and its merge revises it. A second
producer, where a row asks for one, is a firmware module whose interface is fixed at
decomposition. The loop, replay, queue and store are the real ones; sessions, reviews, the change
check's git and the merge are the stand-ins every loop row uses.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from loop_fakes import FakeChanges, FakeDispatcher, FakeReviewer, KilledError, Rig
from test_a_blocked_review_is_a_review_that_goes_to_a_person import blocked_review
from test_a_pairs_contract_is_tested_once_both_its_modules_merged_and_blocks_nothing import (
    INTEG,
    StoreGraph,
    entry,
    hooked,
    side,
)
from test_a_queue_decision_acts_at_a_boundary import _layer, decide

from physgate.contracts.pairs import ContractPair
from physgate.orchestrator.events import Event, Followable
from physgate.orchestrator.follow import follow
from physgate.orchestrator.plan import InterfaceConsumers, SystemRequirement
from physgate.orchestrator.ports import ChangeCheck, SessionRequest
from physgate.orchestrator.record import DecompositionSummary
from physgate.orchestrator.run_config import ModelStrings
from physgate.oslayer.probe import Present
from physgate.series.seal import SessionSeries
from physgate.state.store import Store, journal_records_after, payload_digest

SIZING, CONTROL, FIRMWARE = "sz-6a7b8c", "drive-0a1b2c", "fw-3d4e5f"
#: Sizing's interface, which follows its opening pass; control's and firmware's, which are fixed.
OUT, BACK, BUS = "sizing.out", "control.out", "firmware.out"
#: The plan's estimate of sizing's value, and what sizing's opening pass computes.
ESTIMATE, SIZED = 12, 11.5
ROLE_OF = {
    SIZING: ("sizing", "sz"),
    CONTROL: ("control", "drive"),
    FIRMWARE: ("firmware", "fw"),
}
NAMES = ("control", "firmware", "sizing", "integration")
#: What a person writes when approving an attempt whose review could not decide a check.
NOTE = "the check is decided by the plant model's own linearisation"
ACTS = {
    "queue_decisions": "act",
    "os_layer": Present(mechanism="seatbelt", claude_version="2.1.301"),
}


def made(
    node_id: str, role: str, *on: str, kind: str = "component", **values: tuple[float, str]
) -> dict[str, Any]:
    """A node of ``role`` constraining ``on``; each quantity as ``(value, unit)``."""
    return {
        "id": node_id,
        "kind": kind,
        "domain": "cross" if kind == "interface" or role == "sizing" else role,
        "owner_role": role,
        "quantities": {
            name: {"value": value, "unit": unit, "source": "brief", "written_by": role}
            for name, (value, unit) in values.items()
        },
        "requirements": [],
        "constrains": list(on),
        "model": None,
        "geometry_hash": "sha256:0",
        "updated": "2026-10-26T00:00:00Z",
    }


def planned(interface: str) -> dict[str, Any]:
    """The interface as the decomposition wrote it."""
    return {
        OUT: made(OUT, "sizing", kind="interface", v=(ESTIMATE, "V")),
        BACK: made(BACK, "control", kind="interface", period=(10, "ms")),
        BUS: made(BUS, "firmware", kind="interface", i=(2, "A")),
    }[interface]


@dataclass
class Following(FakeChanges):
    """The stand-in change check, following an interface as the real one does."""

    root: Path = Path("store")
    writes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def check(
        self,
        subtask_id: str,
        attempt_commit: str,
        role: str,
        *,
        series: SessionSeries | None = None,
        follows: int | None = None,
        find_nodes: frozenset[str] = frozenset(),
    ) -> ChangeCheck:
        found = super().check(subtask_id, attempt_commit, role, series=series)
        if follows is None:
            return found
        heads = {line.node_id: line.payload for line in journal_records_after(self.root, 0)}
        nodes = {p["id"]: json.loads(json.dumps(p)) for p in self.writes.get(subtask_id, ())}
        derived = follow(heads[OUT], nodes, role, follows)
        return found.model_copy(update={"followed": (derived,) if derived is not None else ()})


@dataclass
class FollowingGraph(StoreGraph):
    """The graph port over a real store, which writes a followed revision through the store."""

    def follow(self, payload: dict[str, Any], role: str, joined: tuple[str, ...]) -> int:
        store = Store(self.root)
        written = store.follow_interface(payload, role, joined)
        store.close()
        assert written.accepted, written.reason
        return int(written.revision or 0)


@dataclass
class Case:
    """One run: who is in the plan, what sizing computes, and how each review ends."""

    tmp_path: Path
    #: Whether firmware, a second producer control reads from, is in the plan.
    two: bool = False
    #: The value sizing's opening pass computes for its interface's quantity.
    sized: float = SIZED
    #: Whether sizing's first review blocks, so that its attempt waits for a person.
    blocked: bool = True
    #: Control's reviews, in order; a review past the list passes.
    control: Sequence[str] = ("fail",)
    #: Firmware's reviews, in order, likewise; and sizing's, where its first does not block.
    firmware: Sequence[str] = ()
    sizing: Sequence[str] = ()
    #: Whether the run acts on a person's decisions, or only records them.
    acts: bool = True
    rig: Rig = field(init=False)

    def __post_init__(self) -> None:
        root = self.tmp_path / "store"
        root.mkdir(parents=True)
        store = Store(root)
        for interface in self.interfaces():
            assert store.write_node(planned(interface), planned(interface)["owner_role"]).accepted
        store.close()
        writes = {
            SIZING: [made("sz.main", "sizing", OUT, BACK, v=(self.sized, "V"), period=(10, "ms"))],
            CONTROL: [
                made(
                    "drive.main",
                    "control",
                    *self.interfaces(),
                    v=(self.sized, "V"),
                    period=(10, "ms"),
                    i=(2, "A"),
                )
            ],
            FIRMWARE: [made("fw.main", "firmware", BUS, i=(2, "A"))],
        }
        (self.tmp_path / "run").mkdir()
        self.rig = Rig(
            self.tmp_path / "run",
            diff=FollowingGraph(root=root, writes=writes),
            changes=Following(root=root, writes=writes),
            dispatcher=FakeDispatcher(trajectories=self.tmp_path / "run" / "sessions"),
            reviewer=Reviews(
                blocked=self.blocked,
                ends={
                    CONTROL: list(self.control),
                    FIRMWARE: list(self.firmware),
                    SIZING: list(self.sizing),
                },
            ),
            config_overrides={
                **(ACTS if self.acts else {}),
                "models": ModelStrings(
                    decomposition="claude-sonnet-5",
                    roles=dict.fromkeys(NAMES, "claude-sonnet-5"),
                    reviewers=dict.fromkeys(NAMES, "claude-opus-5-5"),
                ),
            },
        )

    def order(self) -> tuple[str, ...]:
        return (SIZING, FIRMWARE, CONTROL) if self.two else (SIZING, CONTROL)

    def interfaces(self) -> tuple[str, ...]:
        return (BACK, BUS, OUT) if self.two else (BACK, OUT)

    def pairs(self) -> tuple[ContractPair, ...]:
        reads = [(CONTROL, SIZING, BACK), (SIZING, CONTROL, OUT)]
        if self.two:
            reads.append((FIRMWARE, CONTROL, BUS))
        reads.sort(key=lambda r: (ROLE_OF[r[0]][1], ROLE_OF[r[1]][1]))
        return tuple(
            ContractPair(
                producer=side(p, ROLE_OF[p][0]),
                consumer=side(c, ROLE_OF[c][0]),
                interfaces=(interface,),
            )
            for p, c, interface in reads
        )

    def begin(self, loop: Any) -> None:  # noqa: ANN401 - the loop
        plan = [entry(s, *ROLE_OF[s]) for s in self.order()]
        plan.append(entry(INTEG, "integration", "integration"))
        readers: dict[str, set[str]] = {}
        for pair in self.pairs():
            readers.setdefault(pair.interfaces[0], set()).add(pair.consumer.module)
        requirement = (
            '{"requirement": "1", "contributing": [{"module": "drive", "criterion": "1"}]}'
        )
        root = loop.run_dir.parent / "store"
        summary = DecompositionSummary(
            session_id="decomposition",
            model="claude-sonnet-5",
            num_turns=1,
            subtasks=len(plan),
            interface_nodes=self.interfaces(),
            spec_commit="e" * 40,
            head_revision=journal_records_after(root, 0)[-1].rev,
            interface_consumers=tuple(
                InterfaceConsumers(interface=i, consumers=tuple(sorted(readers[i])))
                for i in self.interfaces()
                if i in readers
            ),
            system_requirements=(SystemRequirement.model_validate_json(requirement),),
            contract_pairs=self.pairs(),
            followable=Followable(
                role="sizing", payload_sha256={OUT: payload_digest(planned(OUT))}
            ),
        )
        loop.record.start(plan, decomposed=summary)

    # --- processes ---------------------------------------------------------------------------

    def first(
        self,
        monkeypatch: pytest.MonkeyPatch,
        kill: Callable[[Event, list[Event]], bool] | None = None,
    ) -> str:
        """The first process, until it stops or is killed: the step, or ``killed``."""
        loop = self.rig.open()
        hooked(monkeypatch, loop, declared=self.order(), kill=kill)
        self.begin(loop)
        _layer(loop)
        try:
            return str(loop.run().kind)
        except KilledError:
            return "killed"
        finally:
            loop.close()

    def again(self, monkeypatch: pytest.MonkeyPatch) -> str:
        """A fresh process takes the run over: the step it stops at."""
        loop = self.rig.open()
        hooked(monkeypatch, loop, declared=self.order())
        _layer(loop)
        try:
            return str(loop.resume().kind)
        finally:
            loop.close()

    def approve_during(self, call: int) -> None:
        """A person approves sizing's item while the ``call``-th session runs."""
        run_dir = self.rig.run_dir

        def approve() -> None:
            decide(run_dir, "approve", NOTE)

        self.rig.dispatcher.during[call] = approve

    def requests(self, subtask: str) -> list[SessionRequest]:
        return [r for r in self.rig.dispatcher.requests if r.subtask_id == subtask]

    def rows(self) -> list[dict[str, Any]]:
        log = self.rig.run_dir / "events.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()]

    def contract(self, interface: str = OUT) -> str:
        """The interface's contract file as the store holds the node now."""
        from physgate.orchestrator.decompose import contracts_of
        from physgate.state.schema import Node

        heads = {
            line.node_id: line.payload for line in journal_records_after(self.tmp_path / "store", 0)
        }
        (text,) = contracts_of([Node.model_validate(heads[interface])]).values()
        return text


@dataclass
class Reviews(FakeReviewer):
    """Sizing's first review blocks where asked; each module's end as listed; every other passes."""

    blocked: bool = True
    ends: dict[str, list[str]] = field(default_factory=dict)

    def review(self, artefact: Any) -> Any:  # noqa: ANN401 - the port's own types
        mine = [a for a in self.seen if a.subtask_id == artefact.subtask_id]
        n = len(self.seen) + 1
        if artefact.subtask_id == SIZING and self.blocked and not mine:
            self.results[n] = blocked_review()
        elif len(mine) < len(self.ends.get(artefact.subtask_id, ())):
            self.verdicts[:] = ["pass"] * (n - 1) + [self.ends[artefact.subtask_id][len(mine)]]
        else:
            self.verdicts[:] = ["pass"] * n
        return super().review(artefact)
