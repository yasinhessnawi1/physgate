"""Every route holds every file it reads to the allowlist, proven per route by planting links.

The route sweep serves runs whose files are real files inside the root, so it cannot see a route
that skips the allowlist: for such files the check and its absence look the same. Here each
file a route reads is replaced by a link to the held-out tier, to a file outside every root, or
to a credential inside the run, and every route that reads it must answer 403, send back none of
the target's bytes, and never even try to open the target. A child run directory that is a link
out of its root must never be listed or served.

Two layers answer, and these tests are written so either one alone keeps them red when the other
goes missing: the route's own call to the allowlist (a 403 with the reason), and the request's
guard, which refuses any open outside what the request may read (a 500 naming the refusal).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from ui_design_files_rig import (
    BRACKET,
    CIRCUIT,
    PART,
    WIRING,
    planned,
    plant_modules,
    write_picture,
)
from ui_drawings_rig import PART as DRAWN_PART
from ui_drawings_rig import plant_drawing
from ui_rig import RECORDER, context_over, fake_ui, real_runs, sealed_session, serving, swept

from physgate.state.store import journal_records_after
from physgate.ui.routes import split_target
from physgate.ui.table import registered

#: The marker written into every planted target: it must never appear in a response.
MARKER = b"PLANTED-TARGET-MARKER"
#: The name a published gap trend of the control role is found under, at the top of a root.
GAP_TREND = "gap-trend-control.json"
#: The name a published tier status of the control role is found under, at the top of a root.
TIER_STATUS = "tier-status-control.json"
RUN = "run-observe"
PRICES = "2026-09-27"
#: The record and the drawing file of the drawing planted in the run's drawings folder.
DRAWING = f"drawings/{DRAWN_PART}"
DRAWING_RECORD = f"drawings/{DRAWN_PART}/{DRAWN_PART}.drawing.json"
DRAWING_FILE = f"drawings/{DRAWN_PART}/{DRAWN_PART}.svg"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("built")
    return {"runs": real_runs(base), "ui": fake_ui(base / "checkout")}


#: A node the observed run's journal holds, for the history route.
NODE = "electrical.node_s1_af41ca"


def _routes_reading(planted: str, session: str) -> list[str]:
    """The routes over one run that read ``planted``."""
    run = f"/api/runs/0/{RUN}"
    return {
        "run.json": [
            f"{run}/config",
            f"{run}/gate-events",
            f"{run}/cost/{PRICES}",
            f"{run}/trace",
            f"{run}/gate-checks",
            f"{run}/release-checks",
        ],
        "events.jsonl": [
            f"{run}/events",
            f"{run}/events/from/0",
            f"{run}/ledger",
            f"{run}/gate-events",
            f"{run}/trajectories/{session}",
            f"{run}/cost/{PRICES}",
            f"{run}/trace",
            f"{run}/decisions",
            f"{run}/status",
            f"{run}/tokens",
            f"{run}/gate-checks",
            f"{run}/release-checks",
            # The graph names the gate call that judged each node, read from the log.
            f"{run}/graph",
            f"{run}/graph/at/1",
            f"{run}/graph/history/{NODE}",
            f"{run}/queue",
            f"{run}/queue/items/0",
            # A run's drawings are held to its parts as they lie now, found from the log.
            f"{run}/drawings",
            f"{run}/{DRAWING}",
            # The design-files routes take the run's modules from its log.
            f"{run}/design-files",
            *_design_file_routes(run, BRACKET),
        ],
        "ledger.jsonl": [f"{run}/ledger"],
        # One drawing is held to the queue's two files for its release.
        "queue.jsonl": [f"{run}/queue", f"{run}/queue/items/0", f"{run}/{DRAWING}"],
        "queue_decisions.jsonl": [f"{run}/queue", f"{run}/queue/items/0", f"{run}/{DRAWING}"],
        "store/journal.jsonl": [
            f"{run}/graph",
            f"{run}/graph/at/1",
            f"{run}/graph/history/{NODE}",
            f"{run}/graph/diff/0/1",
        ],
        "stream": [f"{run}/trajectories/{session}"],
        # A run's drawings: the record both routes over one part read, and the drawing file.
        DRAWING_RECORD: [f"{run}/{DRAWING}", f"{run}/{DRAWING}/svg"],
        DRAWING_FILE: [f"{run}/{DRAWING}/svg"],
        # A module's design files: each is read by the module's own route and by its image's.
        **{made: _design_file_routes(run, module) for made, module in DESIGN_FILES.items()},
        # A schematic's picture and its record, in the run's pictures folder: read by the module's
        # own route and its image's, never by the route that serves the schematic's source.
        **{made: _design_file_routes(run, WIRING)[:2] for made in PICTURE_FILES},
    }[planted]


#: A design file planted in the run's merged work, by the slice module that holds it.
DESIGN_FILES = {
    f"{PART}.result.json": BRACKET,
    f"exports/{PART}.step": BRACKET,
    f"{CIRCUIT}.kicad_sch": WIRING,
    f"exports/{CIRCUIT}.erc.json": WIRING,
    f"exports/{CIRCUIT}.net": WIRING,
    f"exports/{CIRCUIT}.csv": WIRING,
}


#: The picture of the wiring's schematic and its record, by the name each is planted under here.
PICTURE_FILES = {
    "a schematic's picture": f"{CIRCUIT}.svg",
    "a picture's record": f"{CIRCUIT}.picture.json",
}


def _design_file_routes(run: str, module: str) -> list[str]:
    """The routes that read a file of the slice module ``module``, which fill in its subtask.

    The route that serves a module's schematic as KiCad wrote it measures every file of the
    module, as the image's does, to hold the schematic to the module's records.
    """
    return [
        f"{run}/design-files/<{module}>",
        f"{run}/design-files/<{module}>/schematic",
        f"{run}/design-files/<{module}>/schematic/source",
    ]


def _world(built: dict[str, Path], tmp_path: Path) -> dict[str, Path]:
    """A root holding one copy of the observed run, a held-out tier and a directory outside."""
    root = tmp_path / "root"
    shutil.copytree(
        built["runs"] / RUN, root / RUN, symlinks=True, ignore=shutil.ignore_patterns("worktrees")
    )
    # A real drawing in the run's drawings folder, for the drawings routes to read.
    plant_drawing(root / RUN)
    # Real design files in the run's merged modules, for the design-files routes to read.
    write_picture(plant_modules(root / RUN)[WIRING])
    held = tmp_path / "held"
    outside = tmp_path / "outside"
    for place in (held, outside):
        place.mkdir()
        (place / "target").write_bytes(MARKER + b"\n")
    return {"root": root, "held": held, "outside": outside}


def _plant(world: dict[str, Path], planted: str, toward: str, session: str) -> Path:
    """Replace the file ``planted`` with a link ``toward`` a target, and return the target."""
    run_dir = world["root"] / RUN
    relative = f"sessions/{session}/stdout.jsonl" if planted == "stream" else planted
    if planted in DESIGN_FILES:
        # The module directory is the run's own plan line's, in its merged work.
        made = dict(zip((BRACKET, WIRING), planned(run_dir), strict=False))[DESIGN_FILES[planted]]
        relative = f"worktrees/_integration/{made[1]}/{planted}"
    if planted in PICTURE_FILES:
        wiring = dict(zip((BRACKET, WIRING), planned(run_dir), strict=False))[WIRING]
        relative = f"schematics/{wiring[1]}/{PICTURE_FILES[planted]}"
    # The published gap trend and tier status lie at the top of a root, beside the runs.
    top = {"gap trend": GAP_TREND, "tier status": TIER_STATUS}
    path = world["root"] / top[planted] if planted in top else run_dir / relative
    if toward == "held-out tier":
        target = world["held"] / "target"
    elif toward == "outside every root":
        target = world["outside"] / "target"
    else:
        target = run_dir / "sessions" / session / "config" / ".credentials.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(MARKER + b"\n")
    path.unlink(missing_ok=True)
    path.symlink_to(target)
    return target


PLANTED = (
    "run.json",
    "events.jsonl",
    "ledger.jsonl",
    "store/journal.jsonl",
    "stream",
    "queue.jsonl",
    "queue_decisions.jsonl",
    DRAWING_RECORD,
    DRAWING_FILE,
    *DESIGN_FILES,
    *PICTURE_FILES,
)
TOWARD = ("held-out tier", "outside every root", "a credential in the run")


@pytest.mark.parametrize("toward", TOWARD)
@pytest.mark.parametrize("planted", PLANTED)
def test_a_route_refuses_a_file_it_reads_that_links_out_of_its_roots(
    built: dict[str, Path], tmp_path: Path, planted: str, toward: str
) -> None:
    world = _world(built, tmp_path)
    session = sealed_session(world["root"] / RUN)
    held = {line.node_id for line in journal_records_after(world["root"] / RUN / "store", 0)}
    assert NODE in held, f"the observed run's journal no longer holds {NODE}: {held}"
    # Each slice module's subtask, read from the log before a link may stand in its place.
    subtasks = dict(zip((BRACKET, WIRING), planned(world["root"] / RUN), strict=False))
    target = _plant(world, planted, toward, session)
    context = context_over(world["root"], ui_root=built["ui"], held_out=(str(world["held"]),))
    routes = _routes_reading(planted, session)
    for module, (subtask, _) in subtasks.items():
        routes = [route.replace(f"<{module}>", subtask) for route in routes]
    with serving(context) as live, RECORDER.recording():
        answers = [(route, *live.request("GET", route)) for route in routes]
    for route, status, _, body in answers:
        assert status == 403, (route, status, body[:200])
        assert MARKER not in body, route
    real_target = str(target.resolve())
    tried = [p for p in RECORDER.opened if str(Path(p).resolve()) == real_target]
    assert tried == [], f"a route tried to open the planted target: {tried}"


@pytest.mark.parametrize("toward", ("held-out tier", "outside every root"))
def test_a_child_run_directory_linked_out_of_its_root_is_never_listed_or_served(
    built: dict[str, Path], tmp_path: Path, toward: str
) -> None:
    world = _world(built, tmp_path)
    away = (world["held"] if toward == "held-out tier" else world["outside"]) / "a-run"
    shutil.copytree(world["root"] / RUN, away, symlinks=True)
    (world["root"] / "run-linked").symlink_to(away)
    context = context_over(world["root"], ui_root=built["ui"], held_out=(str(world["held"]),))
    with serving(context) as live, RECORDER.recording():
        listed = live.json("/api/runs")
        status, _, _ = live.request("GET", "/api/runs/0/run-linked/config")
    assert isinstance(listed, dict)
    assert [run["name"] for run in listed["runs"]] == [RUN]
    assert status == 404
    assert [
        p for p in RECORDER.opened if str(Path(p).resolve()).startswith(str(away.resolve()))
    ] == []


def test_the_guard_refuses_an_open_a_route_did_not_hold_to_the_allowlist(
    built: dict[str, Path], tmp_path: Path
) -> None:
    """The second layer alone: a route that reads past the allowlist is refused at the open."""
    from collections.abc import Mapping

    from physgate.ui.routes import Context, Response, Route, json_response
    from physgate.ui.table import ROUTES

    world = _world(built, tmp_path)

    def careless(context: Context, params: Mapping[str, str]) -> Response:
        return json_response({"read": (world["held"] / "target").read_text()})

    routes = (*ROUTES, Route("GET", "/careless", "read", careless))
    context = context_over(world["root"], ui_root=built["ui"], held_out=(str(world["held"]),))
    with serving(context, routes) as live:
        status, _, body = live.request("GET", "/careless")
    assert status == 500
    assert b"outside the roots it may read" in body
    assert MARKER not in body


def test_a_route_that_starts_a_thread_is_refused(built: dict[str, Path], tmp_path: Path) -> None:
    """A thread would run outside the request's guard, so a read route may not start one."""
    import threading
    from collections.abc import Mapping

    from physgate.ui.routes import Context, Response, Route, json_response
    from physgate.ui.table import ROUTES

    world = _world(built, tmp_path)
    written = world["root"] / RUN / "written-by-a-thread"

    def threaded(context: Context, params: Mapping[str, str]) -> Response:
        worker = threading.Thread(target=written.write_text, args=("x\n",))
        worker.start()
        worker.join()
        return json_response({})

    routes = (*ROUTES, Route("GET", "/threaded", "read", threaded))
    context = context_over(world["root"], ui_root=built["ui"])
    with serving(context, routes) as live:
        status, _, body = live.request("GET", "/threaded")
    assert status == 500
    assert b"started a thread" in body
    assert not written.exists()


# -- the engine catalogue, read at start --------------------------------------------------------


@pytest.mark.parametrize("toward", ("held-out tier", "outside the checkout", "a credential"))
def test_an_engine_catalogue_planted_as_a_link_is_refused_at_start_and_never_opened(
    built: dict[str, Path], tmp_path: Path, toward: str
) -> None:
    """The catalogue is read once, at start, not by a route: a planted link is refused then.

    Its route then answers 422 with the reason and none of the target's bytes, and nothing,
    then or later, opens the target.
    """
    from dataclasses import replace

    from physgate.orchestrator.credentials import LOGIN_FILE
    from physgate.ui import engines

    world = _world(built, tmp_path)
    checkout = tmp_path / "checkout"
    (checkout / "desktop" / "onboarding").mkdir(parents=True)
    if toward == "held-out tier":
        target = world["held"] / "target"
    elif toward == "outside the checkout":
        target = world["outside"] / "target"
    else:
        target = checkout / LOGIN_FILE
        target.write_bytes(MARKER + b"\n")
    (checkout / engines.CATALOGUE_FILE).symlink_to(target)
    context = context_over(world["root"], ui_root=built["ui"], held_out=(str(world["held"]),))
    with RECORDER.recording():
        held = engines.load(checkout, context.allowlist)
        with serving(replace(context, engines=held)) as live:
            status, _, body = live.request("GET", "/api/engines")
    assert held.state == "refused", held
    assert status == 422, body[:200]
    assert MARKER not in body
    real_target = str(target.resolve())
    tried = [p for p in RECORDER.opened if str(Path(p).resolve()) == real_target]
    assert tried == [], f"the planted target was opened: {tried}"


# -- the curated library ---------------------------------------------------------------------
#
# Every file a library route reads, planted the same three ways. A file a listing reads is
# refused in its own row (the listing answers, the row carries the error and none of the
# target's bytes); a file a route serves or describes is a 403. Either way the target is never
# opened.

#: Each library file a route reads, and per route whether it answers 403 or refuses in a row.
LIBRARY_PLANTS: dict[str, dict[str, str]] = {
    "control/standards.md": {
        "/api/library": "row",
        "/api/library/files/standards/control": "403",
        "/api/library/staged/cand-standards-control": "403",
    },
    "control/skill.md": {
        "/api/library": "row",
        "/api/library/files/skill/control": "403",
        "/api/library/staged/cand-skill-control": "403",
    },
    "electrical/bounds.toml": {
        "/api/library": "row",
        "/api/library/files/bounds/electrical": "403",
        "/api/library/ratings": "403",
    },
    "promotions.jsonl": {
        "/api/library": "403",
        "/api/library/files/standards/control": "403",
    },
    "staging/skill/cand-skill-control.json": {
        "/api/library/staged": "row",
        "/api/library/staged/cand-skill-control": "403",
    },
}


def _library_world(tmp_path: Path, toward: str) -> tuple[dict[str, Path], Path]:
    from ui_library_rig import build_library

    library = build_library(tmp_path / "checkout").root
    runs = tmp_path / "runs"
    (runs / "run-1").mkdir(parents=True)
    held = tmp_path / "held"
    outside = tmp_path / "outside"
    for place in (held, outside):
        place.mkdir()
        (place / "target").write_bytes(MARKER + b"\n")
    if toward == "held-out tier":
        target = held / "target"
    elif toward == "outside every root":
        target = outside / "target"
    else:
        target = runs / "run-1" / ".credentials.json"
        target.write_bytes(MARKER + b"\n")
    return {"library": library, "runs": runs, "held": held}, target


@pytest.mark.parametrize("toward", TOWARD)
@pytest.mark.parametrize("planted", sorted(LIBRARY_PLANTS))
def test_a_library_route_refuses_a_file_it_reads_that_links_out_of_its_roots(
    built: dict[str, Path], tmp_path: Path, planted: str, toward: str
) -> None:
    import json

    world, target = _library_world(tmp_path, toward)
    path = world["library"] / planted
    path.unlink()
    path.symlink_to(target)
    context = context_over(
        world["runs"],
        ui_root=built["ui"],
        held_out=(str(world["held"]),),
        library=world["library"],
    )
    routes = LIBRARY_PLANTS[planted]
    with serving(context) as live, RECORDER.recording():
        answers = {route: live.request("GET", route) for route in routes}
    for route, expected in routes.items():
        status, _, body = answers[route]
        assert MARKER not in body, route
        if expected == "403":
            assert status == 403, (route, status, body[:200])
            continue
        assert status == 200, (route, status, body[:200])
        answer = json.loads(body)
        rows = answer.get("documents", answer.get("candidates", []))
        refused = [
            row
            for row in rows
            if "error" in row
            and planted.endswith(row.get("path", row.get("name", "")).removeprefix("knowledge/"))
        ]
        assert refused, (route, rows)
    real_target = str(target.resolve())
    tried = [p for p in RECORDER.opened if str(Path(p).resolve()) == real_target]
    assert tried == [], f"a library route tried to open the planted target: {tried}"


# -- the routes the composition root registers ------------------------------------------------
#
# The Evidence screen's routes, registered beside the table from the evaluation side, read the
# same run files and are planted the same three ways. A listing over every run refuses the
# planted run in its own row: the listing answers, that run's row carries the reason and none of
# the target's bytes, and no other number. A route over one run answers 403. Either way the
# target is never opened.

#: The registered routes over one run, or two, planted here: the run's spend at a sheet, and the
#: run compared with itself.
SPEND = f"/api/evidence/spend/0/{RUN}/{PRICES}"
COMPARE = f"/api/evidence/compare/0/{RUN}/0/{RUN}"
#: Each run file a registered route reads, and per route whether it answers 403, a row of the
#: run list, or a run the catch count names as not read.
REGISTERED_PLANTS: dict[str, dict[str, str]] = {
    "run.json": {
        "/api/evidence/runs": "row",
        SPEND: "403",
        COMPARE: "403",
        "/api/evidence/catches": "unread",
    },
    "events.jsonl": {
        "/api/evidence/runs": "row",
        SPEND: "403",
        COMPARE: "403",
        "/api/evidence/catches": "unread",
    },
    # A session's stream: the spend reads each call's result from it.
    "stream": {SPEND: "403"},
    # The gap trend a person published for the page, at the top of the root.
    "gap trend": {"/api/evidence/gaps": "refused"},
    # The tier status a person published for the page, at the top of the root.
    "tier status": {"/api/evidence/tiers": "refused"},
}


def test_every_route_the_composition_root_registers_is_planted_here() -> None:
    swept()
    reached = [
        segments
        for routes in REGISTERED_PLANTS.values()
        for target in routes
        if (segments := split_target(target)) is not None
    ]
    unplanted = [
        route.pattern
        for route in registered()
        if not any(route.match(segments) is not None for segments in reached)
    ]
    assert unplanted == []


@pytest.mark.parametrize("toward", TOWARD)
@pytest.mark.parametrize("planted", sorted(REGISTERED_PLANTS))
def test_a_registered_route_refuses_a_run_file_that_links_out_of_its_roots(
    built: dict[str, Path], tmp_path: Path, planted: str, toward: str
) -> None:
    import json

    world = _world(built, tmp_path)
    session = sealed_session(world["root"] / RUN)
    target = _plant(world, planted, toward, session)
    context = context_over(world["root"], ui_root=built["ui"], held_out=(str(world["held"]),))
    routes = REGISTERED_PLANTS[planted]
    with serving(context) as live, RECORDER.recording():
        answers = {route: live.request("GET", route) for route in routes}
    for route, expected in routes.items():
        status, _, body = answers[route]
        assert MARKER not in body, route
        if expected == "403":
            assert status == 403, (route, status, body[:200])
            # The refusal names the run by its place, never a path on disk.
            assert str(tmp_path) not in body.decode(), (route, body[:300])
            assert os.path.realpath(tmp_path) not in body.decode(), (route, body[:300])
            continue
        assert status == 200, (route, status, body[:200])
        answer = json.loads(body)
        if expected == "refused":
            (entry,) = [entry for entry in answer["roles"] if entry["role"] == "control"]
            assert entry["state"] == "refused", entry
            assert "weeks" not in entry and "version" not in entry, entry
            continue
        if expected == "unread":
            assert set(answer) == {"kinds", "unread"}, answer
            (row,) = [row for row in answer["unread"] if row["name"] == RUN]
            assert "error" in row, row
            counted = [run["name"] for kind in answer["kinds"] for run in kind["runs"]]
            assert RUN not in counted, answer
            continue
        (row,) = [row for row in answer["runs"] if row["name"] == RUN]
        assert "error" in row, row
        assert not {"manifest_id", "flags", "pins"} & set(row), row
    real_target = str(target.resolve())
    tried = [p for p in RECORDER.opened if str(Path(p).resolve()) == real_target]
    assert tried == [], f"a registered route tried to open the planted target: {tried}"
