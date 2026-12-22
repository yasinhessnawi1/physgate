"""No route's answer carries the held-out tier: not a root, not a canary, not a root's digest.

A run that protects a held-out tier records its roots, the canary each held-out task carries and
each root's digest in ``run.json``. The UI keeps the tier out of every screen, and its server must
keep it out of every answer too: a canary a session can read from the loopback server may then
turn up in that session's stream, raising a false incident or telling it what to avoid, and a
root names where the tier lives.

The run here is made by the real loop with a tier of two roots, and escalated, so its queue holds
an item and every route over it has a record to serve. The config route is asked first and on its
own; then every GET route the command serves is asked (the table's and those its composition
root registers), and no answer may hold any of the tier's strings.
Every check first asserts the record it reads carries them, so a fixture that lost its tier would
fail rather than pass.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import pytest
from budget_rig import recorded_before_the_budget
from ui_concepts_rig import INTEGRATED_SET, build_sets
from ui_design_files_rig import plant_swept
from ui_drawings_rig import FIXTURE as DRAWN_FIXTURE
from ui_drawings_rig import PART as DRAWN_PART
from ui_drawings_rig import plant_drawing, record_sha256
from ui_guide_rig import PLATE_SHA256, plant_guide
from ui_library_rig import STANDARDS_CANDIDATE, build_library
from ui_models_rig import plant_kit, plant_model
from ui_rig import context_over, evaluation_rig, fake_ui, sealed_session, serving, swept
from ui_what_if_rig import export_beside

from physgate.orchestrator.events import SessionEnded, read_events
from physgate.orchestrator.protocols import QuantityRef
from physgate.orchestrator.run_config import load_run_config
from physgate.state.store import journal_records_after
from physgate.ui import engines, kit
from physgate.ui.routes import Route

#: The planted drawing's record by its sha256: the id a build file is saved by. Read once,
#: here, so no sweep counts this read among a route's opens.
DRAWN_SHA256 = record_sha256(DRAWN_FIXTURE)

#: The checkout itself, whose engine catalogue the sweep serves, so that route has a record too.
REPO = Path(__file__).resolve().parents[3]
RUN = "run-held"
PRICES = "2026-09-27"
#: The tier's fields in the record, each of which no answer may carry: with the run roots withheld
#: whole beside it, where the earlier runs on the tier lie.
TIER_FIELDS = ("held_out", "held_out_canaries", "held_out_sha256", "withheld_whole")
#: One canary per held-out task: 32 hexadecimal characters, as the record's type requires.
CANARIES = ("5e1d7a0c9b3f42e8a6c1d0f7b2e94a37", "c0ffee5a7d2b4e19a8f63c0d1e2b7a95")
#: Routes this run has no record for: it made no later decomposition round, and its sessions
#: sealed no simulation record, so an attempt's records and one record are both refused.
_RUN = "/api/runs/{root:index}/{name:name}"
NOT_RECORDED = {
    f"{_RUN}/trajectories/decomposition/{{round:round}}",
    f"{_RUN}/series/{{subtask:subtask}}/{{attempt:attempt}}",
    f"{_RUN}/series/{{subtask:subtask}}/{{attempt:attempt}}/{{record:record}}",
}


def _digest(name: str) -> str:
    return hashlib.sha256(f"held-out root {name}".encode()).hexdigest()


@dataclass(frozen=True)
class World:
    #: The root the run lies under.
    runs: Path
    #: The held-out tier's roots, beside the root.
    roots: tuple[Path, ...]
    #: The run roots withheld whole, where earlier runs on the tier lie.
    whole: tuple[Path, ...]
    #: The fixture build.
    ui: Path
    #: The fixture library, so the library's routes have a record to serve too.
    library: Path
    #: The kit's model, named at start, so the kit's routes serve a record too.
    kit: Path
    #: The folder of concept alternatives, so the concept routes have a record to serve too.
    concepts: Path


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> World:
    """One escalated run under a root, made with a held-out tier of two roots beside it."""
    # The trace route parses a time, and Python imports its parser on first use. Under a bytecode
    # cache outside the roots (a fresh ``PYTHONPYCACHEPREFIX``) that import is an open the guard
    # refuses, a 500 that says nothing of the tier; parsed once here, the sweep reads the answer.
    datetime.strptime("2026", "%Y")

    rig = evaluation_rig()
    base = tmp_path_factory.mktemp("held-world")
    tier = base / "tier"
    roots = tuple(tier / name for name in ("scenarios-7c1e", "answers-4b9d"))
    for root in roots:
        root.mkdir(parents=True)
        (root / "task.json").write_text("{}\n")
    cited = (
        QuantityRef(node_id="electrical.motor_driver", name="stall_current", value=3.4, unit="A"),
        QuantityRef(node_id="electrical.motor_driver", name="current_limit", value=2.5, unit="A"),
    )
    runs = base / "runs"
    whole = (base / "older-runs-3a8f",)
    # Three failed attempts and the queue: a run under the budget before runs recorded one.
    with recorded_before_the_budget():
        rig.fake_run(
            runs,
            RUN,
            rig.target_repo(base / RUN),
            gate=rig.Gate(fail_on={1, 2, 3}, cited=cited),
            overrides={
                "held_out": tuple(str(r) for r in roots),
                "held_out_canaries": CANARIES,
                "held_out_sha256": tuple(_digest(r.name) for r in roots),
                "withheld_whole": tuple(str(r) for r in whole),
            },
        )
    # A real drawing in the run's drawings folder, so the drawings routes have a record too.
    plant_drawing(runs / RUN)
    plant_model(runs / RUN, DRAWN_PART)
    # Real design files in the run's merged modules, so the design-files routes read records.
    plant_swept(runs / RUN)
    plant_guide(runs / RUN)
    # A whole-design export beside the run, so the what-if routes step a law and answer.
    export_beside(runs / RUN)
    return World(
        runs=runs,
        roots=roots,
        whole=whole,
        ui=fake_ui(base / "checkout"),
        library=build_library(base / "checkout").root,
        concepts=build_sets(base),
        kit=plant_kit(base / "kit"),
    )


def _tier_strings(world: World) -> list[str]:
    """Every string that names the tier, each asserted present in the run's record."""
    record = (world.runs / RUN / "run.json").read_text()
    names = [*CANARIES, *(_digest(r.name) for r in world.roots)]
    for root in (*world.roots, *world.whole):
        names += [str(root), os.path.realpath(root)]
    for name in names:
        assert name in record, f"the fixture's record no longer carries {name!r}"
    # A root's own name says where the tier lives as plainly as its whole path.
    return [*names, *(r.name for r in (*world.roots, *world.whole))]


def _serve(world: World, *targets: str) -> list[tuple[str, int, bytes]]:
    held_out = tuple(str(r) for r in world.roots)
    answers = []
    context = context_over(
        world.runs,
        ui_root=world.ui,
        held_out=held_out,
        library=world.library,
        concepts=world.concepts,
    )
    context = replace(
        context,
        engines=engines.load(REPO, context.allowlist),
        kit=kit.load(str(world.kit), held_out=held_out, answer_keys=(), harness=None),
    )
    with serving(context) as live:
        for target in targets:
            status, _, body = live.request("GET", target)
            answers.append((target, status, body))
    return answers


def test_the_config_route_serves_no_root_canary_or_digest_of_the_tier(
    world: World,
) -> None:
    leaks = _tier_strings(world)
    ((_, status, body),) = _serve(world, f"/api/runs/0/{RUN}/config")
    assert status == 200, body[:300]
    text = body.decode()
    assert [s for s in leaks if s in text] == []
    served = json.loads(body)
    assert [f for f in TIER_FIELDS if f in served["config"]] == []


def test_the_config_route_still_serves_the_rest_of_the_record_and_its_manifest_id(
    world: World,
) -> None:
    """Only the tier is withheld: every other field is the record's, and the id is the record's."""
    recorded = load_run_config(world.runs / RUN / "run.json")
    ((_, status, body),) = _serve(world, f"/api/runs/0/{RUN}/config")
    assert status == 200, body[:300]
    served = json.loads(body)
    whole = recorded.model_dump(mode="json")
    assert all(whole[f] for f in TIER_FIELDS), "the record carries no tier to withhold"
    assert served["config"] == {k: v for k, v in whole.items() if k not in TIER_FIELDS}
    assert served["manifest_id"] == recorded.sha256()


def _valid(world: World) -> dict[str, str]:
    run_dir = world.runs / RUN
    return {
        "index": "0",
        "name": RUN,
        "concept_set": INTEGRATED_SET,
        "asset": "app.js",
        "session": sealed_session(run_dir),
        "date": PRICES,
        "revision": "1",
        # The line a page follows the log from: the first, so the whole log is served.
        "seq": "0",
        "round": "2",
        "node": journal_records_after(run_dir / "store", 0)[-1].node_id,
        "library_file": "standards",
        # A what-if's changes, as one path segment: one coefficient of an exported law.
        "what_if_changes": "k_theta=-1.2",
        "role": "control",
        "candidate": STANDARDS_CANDIDATE,
        # The simulation routes: a subtask and an attempt the run's log names, and a record id a
        # control session records.
        "subtask": next(
            e.subtask_id
            for e in read_events(run_dir / "events.jsonl")
            if isinstance(e, SessionEnded)
        ),
        "attempt": "1",
        "record": "step_nominal",
        # The drawings routes: the part whose drawing the run's drawings folder holds.
        "part": DRAWN_PART,
        # The 3D views' route: the model the converter wrote beside that drawing's STEP file.
        "model_file": f"{DRAWN_PART}.pmi.glb",
        # A build file to save: the planted drawing's record, by the sha256 its screen shows.
        "sha256": DRAWN_SHA256,
        # The build guide's printed plate, which is both one of its files and one of its models.
        "guide_sha256": PLATE_SHA256,
    }


def _target(route: Route, valid: dict[str, str]) -> str:
    parts = [valid[kind] if kind else name for name, kind in route.segments]
    return "/" + "/".join(parts)


def test_no_get_route_serves_a_root_canary_or_digest_of_the_tier(
    world: World,
) -> None:
    leaks = _tier_strings(world)
    # Every route the command serves, the ones its composition root registers included.
    routes = swept()
    gets = [route for route in routes if route.method == "GET"]
    assert len(gets) == len(routes) - 1, "every route but the decision is a GET"
    valid = _valid(world)
    answers = _serve(world, *(_target(route, valid) for route in gets))
    statuses = {route.pattern: status for route, (_, status, _) in zip(gets, answers, strict=True)}
    # Every route answered with its record, so the sweep read what each route really serves.
    refused = {t: (s, b[:300]) for t, s, b in answers if s != 200}
    assert {p for p, s in statuses.items() if s != 200} == NOT_RECORDED, refused
    found = {
        target: [s for s in leaks if s in body.decode(errors="replace")]
        for target, _, body in answers
    }
    assert {t: f for t, f in found.items() if f} == {}
