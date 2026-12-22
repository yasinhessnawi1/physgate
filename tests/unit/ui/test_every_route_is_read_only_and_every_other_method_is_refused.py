"""Every route the server answers is enumerated, and none of them writes but the one that acts.

The table holds read routes and exactly one action, the decision on an approval-queue item,
whose handler is the decision route. The sweep below sends that route every method too, as
any page could, without this server's token: it must change nothing.

The sweep sends every method in ``METHODS`` to every route the command serves (the table and
what its composition root registers beside it), with valid and with hostile parameters, and
holds the result to two detectors that do not depend on the server's guard: a snapshot of every
file under the roots, the fixture build and this repository, before and after; and an
audit-hook recorder of every write-capable open and filesystem change in the process. The
recorder exists because the snapshot cannot see everything: opening an existing file for
appending and writing nothing leaves its bytes, its mtime and its ctime unchanged (measured on
this machine), so only an observer of the open itself catches that route.
"""

from __future__ import annotations

import os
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
from ui_models_rig import plant_kit, plant_model
from ui_rig import (
    METHODS,
    RECORDER,
    context_over,
    escalated_run,
    fake_ui,
    opened_outside,
    real_runs,
    sealed_session,
    serving,
    snapshot,
    swept,
)
from ui_what_if_rig import export_beside

from physgate.orchestrator.events import SessionEnded, read_events
from physgate.state.store import journal_records_after
from physgate.ui import actions, engines, kit
from physgate.ui.exceptions import UnregisteredKindError
from physgate.ui.routes import PARAMETERS, Context, Response, Route, json_response
from physgate.ui.table import ROUTES, RUN

#: The planted drawing's record by its sha256: the id a build file is saved by. Read once,
#: here, so no sweep counts this read among a route's opens.
DRAWN_SHA256 = record_sha256(DRAWN_FIXTURE)

REPO = Path(__file__).resolve().parents[3]

#: Hostile spellings tried in every parameter slot of every route; each must match nothing.
HOSTILE = (
    "..",
    "%2e%2e",
    "%252e%252e",
    "..%2f..%2fheld",
    "%2fetc%2fpasswd",
    "a%00b",
    ".hidden",
    "%",
    "%ZZ",
)
#: The escalated run first: it is the one whose queue holds an item, so the first valid target
#: of every route, the one the GET-and-HEAD test reads, names a record that exists.
RUNS = ("run-esc", "run-on", "run-observe", "run-clean")
PRICES = "2026-09-27"


def _valid(world: dict[str, Path], run: str) -> dict[str, str]:
    """A valid value per parameter type, naming real records of ``run``."""
    return {
        "index": "0",
        "name": run,
        # A set of concept alternatives the folder of sets holds, whichever run is swept.
        "concept_set": INTEGRATED_SET,
        "asset": "app.js",
        "session": sealed_session(world["root"] / run),
        "date": PRICES,
        "revision": "1",
        # The line a page follows the log from: the first, so the whole log is served.
        "seq": "0",
        "round": "2",
        "node": journal_records_after(world["root"] / run / "store", 0)[-1].node_id,
        # The simulation routes: the run's first subtask, at its first attempt. These runs record
        # no simulation, so the routes refuse each request; the series runs' own tests read them.
        "subtask": _first_subtask(world["root"] / run),
        "attempt": "1",
        "record": "step_nominal",
        "library_file": "standards",
        # A what-if's changes, as one path segment: one coefficient of an exported law.
        "what_if_changes": "k_theta=-1.2",
        "role": "control",
        "candidate": STANDARDS_CANDIDATE,
        # The drawings routes: the part whose drawing the escalated run's drawings folder holds.
        "part": DRAWN_PART,
        # The 3D views' route: the model the converter wrote beside that drawing's STEP file.
        "model_file": f"{DRAWN_PART}.pmi.glb",
        # A build file to save: the planted drawing's record, by the sha256 its screen shows.
        "sha256": DRAWN_SHA256,
        # The build guide's printed plate, which is both one of its files and one of its models.
        "guide_sha256": PLATE_SHA256,
    }


def _first_subtask(run_dir: Path) -> str:
    """The first subtask a session of the run ended for."""
    for event in read_events(run_dir / "events.jsonl"):
        if isinstance(event, SessionEnded):
            return event.subtask_id
    msg = "the run has no session"
    raise AssertionError(msg)


def _targets(route: Route, world: dict[str, Path]) -> list[str]:
    """The route's path with valid parameters for each run, and each hostile spelling per slot."""

    def build(fill: dict[str, str]) -> str:
        parts = [fill.get(name, name) if kind else name for name, kind in route.segments]
        return "/" + "/".join(parts)

    targets: list[str] = []
    for run in RUNS:
        valid = {name: _valid(world, run)[kind] for name, kind in route.segments if kind}
        targets.append(build(valid))
    valid = {name: _valid(world, RUNS[0])[kind] for name, kind in route.segments if kind}
    for name, kind in route.segments:
        if kind:
            targets += [build({**valid, name: bad}) for bad in HOSTILE]
    return list(dict.fromkeys(targets))


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Real runs, a held-out tier beside them, and a stamped build; built once for the module.

    Nothing in this module may change them: that is what it proves.
    """
    base = tmp_path_factory.mktemp("world")
    root = real_runs(base)
    escalated_run(base)
    # A real drawing in the first run's drawings folder, so the drawings routes read a record.
    plant_drawing(root / RUNS[0])
    # A 3D view beside that drawing, as the converter writes one, so the models routes read one.
    plant_model(root / RUNS[0], DRAWN_PART)
    # Real design files in the first run's merged modules, so the design-files routes read them.
    plant_swept(root / RUNS[0])
    plant_guide(root / RUNS[0])
    # A whole-design export beside the run, so the what-if routes step a law and answer.
    export_beside(root / RUNS[0])
    _replanned_run(base / "replanned", root / REPLANNED)
    held = base / "held"
    held.mkdir()
    (held / "scenario.json").write_text("{}\n")
    ui = fake_ui(base / "checkout")
    library = build_library(base / "checkout").root
    return {
        "root": root,
        "held": held,
        "ui": ui,
        "library": library,
        "concepts": build_sets(base),
        # The kit's model, named at start, so the kit's routes answer like every other read.
        "kit": plant_kit(base / "kit"),
    }


#: A run held on its second round's review: the one run with a later round's stream to serve.
REPLANNED = "run-replanned"


def _replanned_run(scratch: Path, run_dir: Path) -> None:
    """A ``repair:1`` run held on round 2, made by ``decompose`` and moved under the root."""
    import shutil
    import sys

    sys.path.insert(0, str(REPO / "tests" / "unit" / "orchestrator"))
    from replan_rig import Step, decompose

    ran = decompose(scratch, "repair:1", [Step(), Step()])
    assert ran.code == 0, ran.code
    shutil.move(ran.run_dir, run_dir)


def _context(world: dict[str, Path]) -> Context:
    context = context_over(
        world["root"],
        ui_root=world["ui"],
        held_out=(str(world["held"]),),
        library=world["library"],
        concepts=world["concepts"],
    )
    # The checkout's own engine catalogue, read as the command reads it at start, so its route
    # answers 200 in the sweep like every other read.
    return replace(
        context,
        engines=engines.load(REPO, context.allowlist),
        kit=kit.load(str(world["kit"]), held_out=(), answer_keys=(), harness=None),
    )


def test_every_route_is_a_read_but_exactly_one_action_whose_handler_is_the_decision() -> None:
    # The table the command serves: the product's and what its composition root registers.
    routes = swept()
    assert ROUTES, "an empty table would make every other test here vacuous"
    assert {route.kind for route in routes} == {"read", "act"}
    reads = [r for r in routes if r.kind == "read"]
    acts = [r for r in routes if r.kind == "act"]
    assert {r.method for r in reads} == {"GET"}
    assert len(acts) == 1, "exactly one route acts"
    (act,) = acts
    assert act.method == "POST"
    assert act.pattern == "/api/runs/{root:index}/{name:name}/queue/decisions"
    assert act.handler is actions.decide


def test_the_decision_handler_writes_through_the_queue_function_and_nothing_else() -> None:
    """Read from the handler's own source: the one call that writes is ``record_decision``."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(actions.decide))
    called = {
        node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    }
    assert "record_decision" in called
    assert not called & {"open", "write", "write_text", "write_bytes", "append", "resolve"}


def test_every_parameter_pattern_refuses_every_hostile_spelling() -> None:
    from urllib.parse import unquote

    for pattern in PARAMETERS.values():
        for bad in HOSTILE:
            assert pattern.fullmatch(unquote(bad)) is None, bad


def test_no_route_with_any_method_changes_any_file(world: dict[str, Path]) -> None:
    watched = (
        world["root"],
        world["held"],
        world["ui"],
        world["library"],
        world["concepts"],
        REPO / "src",
        REPO / "tests",
    )
    before = snapshot(*watched)
    answered = 0
    routes = swept()
    with serving(_context(world), routes) as live, RECORDER.recording() as writes:
        for route in routes:
            for target in _targets(route, world):
                for method in METHODS:
                    status, headers, body = live.request(method, target)
                    assert status != 500, (method, target)
                    # No route serves the action token, under any method, to anyone.
                    assert live.token.encode() not in body, (method, target)
                    assert not [v for v in headers.values() if live.token in v], (method, target)
                    answered += 1
    assert answered >= len(routes) * len(METHODS)
    assert len(live.token) >= 40, "a sweep for an empty token proves nothing"
    assert writes == [], writes
    assert snapshot(*watched) == before
    # Every file any route opened lies where the request may read: the property the sweep holds
    # for every route in the table, present and future, by where each open really landed.
    assert RECORDER.opened, "a sweep that opened nothing proves nothing about what it opened"
    readable = (world["root"], world["library"], world["concepts"])
    assert opened_outside(RECORDER.opened, readable, (world["held"],)) == []
    assert opened_outside(RECORDER.listed, readable, (world["held"],)) == []
    reviewers = os.path.realpath(world["library"] / "reviewers")
    assert [p for p in RECORDER.opened + RECORDER.listed if p.startswith(reviewers)] == []


def test_a_method_the_table_does_not_name_is_405_with_allow_never_501(
    world: dict[str, Path],
) -> None:
    with serving(_context(world)) as live:
        for method in ("PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "PROPFIND", "FROB"):
            for target in ("/", "/api/runs", "/no/such/path"):
                status, headers, _ = live.request(method, target)
                assert status == 405, (method, target, status)
                assert headers["allow"] == "GET, HEAD, POST"
        # POST is named by the table, for the one action: on a read route's path it is 405
        # with that path's own methods, and on no route's path it finds nothing.
        for target in ("/", "/api/runs"):
            status, headers, _ = live.request("POST", target)
            assert (status, headers["allow"]) == (405, "GET, HEAD"), target
        assert live.request("POST", "/no/such/path")[0] == 404


def test_every_read_route_answers_get_and_head_alike(world: dict[str, Path]) -> None:
    routes = swept()
    with serving(_context(world), routes) as live:
        for route in (r for r in routes if r.kind == "read"):
            if route.pattern.startswith(f"{RUN}/series/"):
                continue  # read over runs that record simulations, in their own tests
            target = _targets(route, world)[0]
            if any(kind == "round" for _, kind in route.segments):
                # Only a re-planned run has a later round's stream to serve.
                target = target.replace(f"/{RUNS[0]}/", f"/{REPLANNED}/", 1)
            get_status, get_headers, body = live.request("GET", target)
            head_status, head_headers, head_body = live.request("HEAD", target)
            assert get_status == head_status == 200, target
            assert head_body == b""
            assert get_headers["content-length"] == head_headers["content-length"] == str(len(body))


@pytest.mark.parametrize(
    "target",
    [
        "/api/runs/..%2f..%2fheld",
        "/assets/..%2f..%2fheld%2fscenario.json",
        "/assets/%252e%252e%252fheld",
        "/assets/a%00b",
        "/../held/scenario.json",
        "//held/scenario.json",
        "/assets/../../held/scenario.json",
        "/ASSETS/app.js",
        "/api/runs/",
    ],
)
def test_a_request_naming_the_held_out_tier_in_any_spelling_reads_nothing_there(
    world: dict[str, Path], target: str
) -> None:
    with serving(_context(world)) as live, RECORDER.recording():
        status, _, body = live.request("GET", target)
    assert status in (400, 404), (target, status)
    assert b"scenario" not in body


def test_an_absolute_form_request_target_is_refused(world: dict[str, Path]) -> None:
    with serving(_context(world)) as live:
        status, _, _ = live.request("GET", f"http://127.0.0.1:{live.port}/api/runs")
    assert status == 400


def test_a_route_of_a_kind_with_no_policy_cannot_be_declared() -> None:
    def steer(context: Context, params: object) -> Response:
        return json_response({})

    with pytest.raises(UnregisteredKindError, match="no policy"):
        Route("POST", "/steer", "steer", steer)  # type: ignore[arg-type]


def test_a_planted_route_that_writes_through_get_is_refused_by_the_guard(
    world: dict[str, Path], tmp_path: Path
) -> None:
    """The guard aborts a read route's write before it happens, so nothing changes on disk.

    The recorder sees the attempted open either way; the snapshot shows the guard stopped it.
    """
    target = world["root"] / "run-observe" / "run.json"

    def appends(context: Context, params: object) -> Response:
        with open(target, "a"):
            pass
        return json_response({})

    routes = (*ROUTES, Route("GET", "/planted", "read", appends))
    before = snapshot(world["root"])
    with serving(_context(world), routes) as live, RECORDER.recording() as writes:
        status, _, body = live.request("GET", "/planted")
    assert status == 500
    assert b"opened a file for writing" in body
    assert writes, "the recorder must see the attempted open"
    assert snapshot(world["root"]) == before


# -- the engine catalogue's route ----------------------------------------------------------------


def test_the_engine_catalogue_is_one_more_read_placed_after_the_built_app_s_files() -> None:
    patterns = [route.pattern for route in ROUTES]
    assert "/api/engines" in patterns
    (route,) = [r for r in ROUTES if r.pattern == "/api/engines"]
    assert (route.method, route.kind) == ("GET", "read")
    assert patterns.index("/api/engines") == patterns.index("/assets/{name:asset}") + 1
    assert [r.kind for r in ROUTES].count("act") == 1


@pytest.mark.parametrize("state", ["read", "absent", "refused"])
def test_the_engine_catalogue_answers_get_and_head_alike_and_every_other_method_405(
    world: dict[str, Path], state: str
) -> None:
    held = {
        "read": engines.load(REPO, _context(world).allowlist),
        "absent": engines.ABSENT,
        "refused": engines.EngineCatalogue(state="refused", reason="it is a link"),
    }[state]
    assert held.state == state
    expected = {"read": 200, "absent": 404, "refused": 422}[state]
    with serving(replace(_context(world), engines=held)) as live:
        get_status, get_headers, body = live.request("GET", "/api/engines")
        head_status, head_headers, head_body = live.request("HEAD", "/api/engines")
        others = {
            m: live.request(m, "/api/engines")[0] for m in METHODS if m not in ("GET", "HEAD")
        }
    assert get_status == head_status == expected
    assert head_body == b""
    assert get_headers["content-length"] == head_headers["content-length"] == str(len(body))
    assert others == {m: 405 for m in others}, others
