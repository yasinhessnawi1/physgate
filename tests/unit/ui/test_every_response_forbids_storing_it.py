"""Every answer the server gives says it must not be stored, the operator's page included.

The operator's page is opened at an address whose fragment carries the action token. A
browser that kept the page in its disk cache would keep that address with it, where another
process of the same user could read the token and act. So every response, the page, every
route, every method and every refusal, carries ``Cache-Control: no-store``, and this test holds
the server to that for a read-only server and for an operator's.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from ui_concepts_rig import INTEGRATED_SET, build_sets
from ui_design_files_rig import plant_swept
from ui_drawings_rig import FIXTURE as DRAWN_FIXTURE
from ui_drawings_rig import PART as DRAWN_PART
from ui_drawings_rig import plant_drawing, record_sha256
from ui_guide_rig import PLATE_SHA256, plant_guide
from ui_library_rig import STANDARDS_CANDIDATE, build_library
from ui_models_rig import plant_model
from ui_rig import (
    METHODS,
    context_over,
    escalated_run,
    fake_ui,
    real_runs,
    sealed_session,
    serving,
    swept,
)

from physgate.orchestrator.events import SessionEnded, read_events
from physgate.state.store import journal_records_after
from physgate.ui.routes import Context

#: The planted drawing's record by its sha256: the id a build file is saved by. Read once,
#: here, so no sweep counts this read among a route's opens.
DRAWN_SHA256 = record_sha256(DRAWN_FIXTURE)

RUN = "run-esc"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Real runs, one of them escalated, and a stamped build; built once for the module."""
    base = tmp_path_factory.mktemp("world")
    root = real_runs(base)
    escalated_run(base)
    plant_drawing(root / RUN)
    plant_model(root / RUN, DRAWN_PART)
    # Real design files in the run's merged modules, so the design-files routes read records.
    plant_swept(root / RUN)
    plant_guide(root / RUN)
    ui = fake_ui(base / "checkout")
    library = build_library(base / "checkout").root
    return {"root": root, "ui": ui, "library": library, "concepts": build_sets(base)}


def _targets(world: dict[str, Path]) -> list[str]:
    """The page, every route filled with the escalated run's real values, and three misses."""
    run = world["root"] / RUN
    valid = {
        "index": "0",
        "name": RUN,
        "concept_set": INTEGRATED_SET,
        "asset": "app.js",
        "session": sealed_session(run),
        "date": "2026-09-27",
        "revision": "1",
        # The line a page follows the log from: the first, so the whole log is served.
        "seq": "0",
        "round": "2",
        "node": journal_records_after(run / "store", 0)[-1].node_id,
        # The simulation routes: a subtask and an attempt the run's log names.
        "subtask": next(
            e.subtask_id for e in read_events(run / "events.jsonl") if isinstance(e, SessionEnded)
        ),
        "attempt": "1",
        # A record id a control session records; this run recorded none, so it is refused.
        "record": "step_nominal",
        "library_file": "standards",
        # A what-if's changes, as one path segment: one coefficient of an exported law.
        "what_if_changes": "k_theta=-1.2",
        "role": "control",
        "candidate": STANDARDS_CANDIDATE,
        # The drawings routes: the part whose drawing the run's drawings folder holds.
        "part": DRAWN_PART,
        # The 3D views' route: the model the converter wrote beside that drawing's STEP file.
        "model_file": f"{DRAWN_PART}.pmi.glb",
        # A build file to save: the planted drawing's record, by the sha256 its screen shows.
        "sha256": DRAWN_SHA256,
        # The build guide's own files: the made-up guide's printed plate.
        "guide_sha256": PLATE_SHA256,
    }
    targets = ["/", "/no/such/route", "/api/runs/0/..%2f/ledger", "/?query=1"]
    # Every route the command serves, the ones its composition root registers included.
    for route in swept():
        parts = [valid[kind] if kind else name for name, kind in route.segments]
        targets.append("/" + "/".join(parts))
    return list(dict.fromkeys(targets))


def _contexts(world: dict[str, Path]) -> list[Context]:
    plain = context_over(
        world["root"], ui_root=world["ui"], library=world["library"], concepts=world["concepts"]
    )
    return [plain, replace(plain, operator="Ada Lovelace")]


def test_every_method_on_every_route_answers_no_store(world: dict[str, Path]) -> None:
    targets = _targets(world)
    assert len(targets) > len(swept()), "the sweep must reach every route"
    seen = 0
    for context in _contexts(world):
        with serving(context) as live:
            for target in targets:
                for method in METHODS:
                    status, headers, _ = live.request(method, target)
                    assert headers.get("cache-control") == "no-store", (
                        f"{method} {target} answered {status} without no-store: {headers}"
                    )
                    seen += 1
    assert seen == 2 * len(targets) * len(METHODS)


def test_a_refused_host_or_origin_is_answered_no_store_too(world: dict[str, Path]) -> None:
    for context in _contexts(world):
        with serving(context) as live:
            for host, headers in (
                ("evil.example", {}),
                (None, {"Origin": "http://evil.example"}),
            ):
                status, answered, _ = live.request("GET", "/", host=host, headers=headers)
                assert status == 403
                assert answered.get("cache-control") == "no-store"


def test_the_engine_catalogue_answers_no_store_whether_read_absent_or_refused(
    world: dict[str, Path],
) -> None:
    from physgate.ui import engines

    plain = context_over(world["root"], ui_root=world["ui"])
    repo = Path(__file__).resolve().parents[3]
    states = (
        engines.load(repo, plain.allowlist),
        engines.ABSENT,
        engines.EngineCatalogue(state="refused", reason="it is a link"),
    )
    assert [held.state for held in states] == ["read", "absent", "refused"]
    seen = 0
    for held in states:
        with serving(replace(plain, engines=held)) as live:
            for method in METHODS:
                status, headers, _ = live.request(method, "/api/engines")
                assert headers.get("cache-control") == "no-store", (held.state, method, status)
                seen += 1
    assert seen == 3 * len(METHODS)
