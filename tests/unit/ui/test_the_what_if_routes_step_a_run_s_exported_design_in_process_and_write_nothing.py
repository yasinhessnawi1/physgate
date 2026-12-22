"""The what-if routes step a run's exported design in the server's process, and write nothing.

Two reads over a run whose whole-design export lies beside it: the form (the closed list of
parameters, each with its unit and its domain) and one what-if (the export's law stepped once
as exported and once changed). The run and its export are the real ones of ``ui_what_if_rig``:
a recorded run's log, and the exporter's own answer and record for that design's law.

What is held: the answer is the bytes the package's own command writes for the same export and
the same changes, always labelled, the base said to be computed and not recorded; every refusal
is answered with its kind and never as a failure of the server; an export that is not the
run's, is reached through a link, or does not match its record is not shown as the run's
design; one what-if is computed at a time; the whole request runs under the guard's read rule,
so a what-if that tried to write would be stopped at the write; and after every request the
run, its export and everything else beneath the root is byte for byte what it was.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ui_rig import Live, context_over, fake_ui, real_runs, serving, snapshot
from ui_what_if_rig import EXPORT, export_folder, exported_run, place_export

from physgate.evaluation.whole.whatif import cli, whole_design
from physgate.ui import whatif as ui_whatif
from physgate.ui.readers import EVENTS
from physgate.ui.routes import PARAMETERS
from physgate.ui.table import ROUTES, RUN
from physgate.whatif.exceptions import (
    CHANGES_NOTHING,
    NOT_A_CHANGE,
    NOT_A_PARAMETER,
    NOT_A_RECORD,
    NOT_THE_SEALED_BYTES,
    OUTSIDE_THE_DOMAIN,
    WhatIfRefusedError,
)

RUN_NAME = "run-exported"
FORM = f"/api/runs/0/{RUN_NAME}/what-if"


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[Live, Path]]:
    base = Path(os.path.realpath(tmp_path))
    root = base / "runs"
    root.mkdir()
    exported_run(root, RUN_NAME)
    with serving(context_over(root, ui_root=fake_ui(base / "checkout"))) as live:
        yield live, root


def _get(live: Live, target: str) -> tuple[int, Any]:
    status, headers, body = live.request("GET", target)
    assert headers["content-type"].startswith("application/json"), target
    return status, json.loads(body)


# ── the form ─────────────────────────────────────────────────────────────────────────────────


def test_the_form_lists_each_parameter_with_its_value_its_unit_and_its_domain(
    world: tuple[Live, Path],
) -> None:
    live, _ = world
    status, form = _get(live, FORM)
    assert status == 200
    assert form["export"] is True and "refused" not in form
    assert form["label"] == whole_design.LABEL
    assert form["rests_on"] == whole_design.RESTS_ON
    assert form["model"] == whole_design.MODEL
    assert form["most_changes"] == {"value": whole_design.MAX_CHANGES, "unit": "count"}
    listed = {p["name"]: p for p in form["parameters"]}
    assert [n for n, p in listed.items() if p["group"] == "law"] == [
        "k_phi", "k_rate", "k_theta", "k_u", "k_w", "leak",
    ]  # fmt: skip
    assert (listed["k_theta"]["value"], listed["k_theta"]["unit"]) == (-1.03529, "1/rad")
    assert (listed["plant_wheel_radius"]["value"], listed["plant_wheel_radius"]["unit"]) == (
        0.04,
        "m",
    )
    for row in form["parameters"]:
        assert row["unit"] and row["domain"] and row["low"] < row["high"], row["name"]
    source = form["source"]
    assert source["answer"]["name"] == ui_whatif.ANSWER_NAME
    assert (source["plant"]["status"], source["plant"]["version"]) == ("frozen", "v0")
    assert form["plant"] == ui_whatif.PLANT.format(version="v0")
    assert "frozen plant v0" in form["plant"] and "not this run's own model" in form["plant"]
    assert "nominal lane" in form["lane"]
    for given in ("0.0001 m/s", "0.1 deg", "0.01 s"):
        assert given in form["figures"]
    assert form["lane"] == ui_whatif.LANE
    assert form["figures"] == ui_whatif.FIGURES
    # The export owes a person's sign-off on its control module, and the form carries that on.
    assert source["export_record"]["sign_offs_owed"] == ["c1"]


def test_a_run_with_no_export_beside_it_has_no_form_and_says_why(tmp_path: Path) -> None:
    base = Path(os.path.realpath(tmp_path))
    root = real_runs(base)
    with serving(context_over(root, ui_root=fake_ui(base / "checkout"))) as live:
        status, form = _get(live, "/api/runs/0/run-clean/what-if")
        assert (status, form) == (200, {"export": False, "why": ui_whatif.NO_EXPORT})
        status, told = _get(live, "/api/runs/0/run-clean/what-if/k_theta=-1.2")
        assert status == 404 and told["error"] == ui_whatif.NO_EXPORT
        status, _ = _get(live, "/api/runs/0/no-such-run/what-if")
        assert status == 404


# ── one what-if ──────────────────────────────────────────────────────────────────────────────


def test_a_what_if_is_answered_as_the_bytes_the_command_writes_for_the_same_changes(
    world: tuple[Live, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    live, root = world
    status, _, body = live.request("GET", f"{FORM}/k_theta=-1.2,plant_wheel_radius=0.045")
    assert status == 200
    made = whole_design.parse_whole_design_what_if(body)
    assert made.label == whole_design.LABEL
    assert made.base.rests_on == whole_design.RESTS_ON
    assert [(c.name, c.old.value, c.new.value) for c in made.changed] == [
        ("k_theta", -1.03529, -1.2),
        ("plant_wheel_radius", 0.04, 0.045),
    ]
    assert made.traces != made.base.traces
    out = tmp_path / "written"
    answer = export_folder(root / RUN_NAME) / ui_whatif.ANSWER_NAME
    assert (
        cli.main(
            [
                str(answer),
                "--set",
                "plant_wheel_radius=0.045",
                "--set",
                "k_theta=-1.2",
                "--out",
                str(out),
            ]
        )  # fmt: skip
        == 0
    )
    capsys.readouterr()
    (written,) = sorted(out.iterdir())
    assert written.read_bytes() == body
    # Asked again, the same bytes.
    assert live.request("GET", f"{FORM}/k_theta=-1.2,plant_wheel_radius=0.045")[2] == body
    # An integer stays the integer it was written as.
    status, _, whole = live.request("GET", f"{FORM}/plant_cell_count=7")
    assert status == 200
    assert whole_design.parse_whole_design_what_if(whole).changed[0].new.value == 7


@pytest.mark.parametrize(
    ("changes", "kind"),
    [
        ("k_theta=-1.2,k_theta=-1.3", NOT_A_CHANGE),
        ("k_theta=1e999", NOT_A_CHANGE),
        ("nope=1", NOT_A_PARAMETER),
        ("period=0.02", NOT_A_PARAMETER),
        ("plant_gearbox_friction=0.02", NOT_A_PARAMETER),
        ("k_theta=-1.03529", CHANGES_NOTHING),
        ("k_theta=3e6", OUTSIDE_THE_DOMAIN),
        ("plant_wheel_radius=0.5", OUTSIDE_THE_DOMAIN),
        ("plant_motor_no_load_current=1.5", OUTSIDE_THE_DOMAIN),
    ],
)
def test_a_change_the_model_refuses_is_answered_with_its_kind_never_as_a_failure(
    world: tuple[Live, Path], changes: str, kind: str
) -> None:
    live, _ = world
    status, told = _get(live, f"{FORM}/{changes}")
    assert status == 422
    assert told["kind"] == kind and told["error"]


@pytest.mark.parametrize(
    "changes",
    [
        "k_theta", "k_theta=", "k_theta=abc", "k_theta=nan", "k_theta=-inf", "K_THETA=1",
        "k_theta=1[1%2Frad]", "k_theta=1;k_w=2", "k_theta=1,", ",k_theta=1", "k_theta=0x10",
        "k_theta=1%00", "k_theta=" + "9" * 19, "..", "%2e%2e",
        ",".join(f"p{n}=1" for n in range(whole_design.MAX_CHANGES + 1)),
    ],
)  # fmt: skip
def test_a_segment_that_is_not_one_to_eight_names_and_numbers_reaches_no_route(
    world: tuple[Live, Path], changes: str
) -> None:
    live, _ = world
    status, told = _get(live, f"{FORM}/{changes}")
    assert (status, told) == (404, {"error": "no route serves this path"})


def test_the_path_takes_exactly_as_many_changes_as_the_model_does() -> None:
    pattern = PARAMETERS["what_if_changes"]
    most = ",".join(f"p{n}=1" for n in range(whole_design.MAX_CHANGES))
    assert pattern.fullmatch(most) is not None
    assert pattern.fullmatch(most + ",q=1") is None
    assert ui_whatif.CHANGES is pattern
    for spelt in ("k=-1.2", "k=+.5e-3", "k=1.", "k=7", "plant_wheel_radius=4.5E-2"):
        assert pattern.fullmatch(spelt) is not None, spelt


def test_a_law_whose_run_would_cost_more_than_the_bound_is_refused_before_any_step(
    world: tuple[Live, Path],
) -> None:
    live, root = world
    folder = export_folder(root / RUN_NAME)
    answer = json.loads((folder / ui_whatif.ANSWER_NAME).read_bytes())
    controller = answer["controller"]
    controller["period"]["value"] = 0.001
    controller["lines"] = [
        {"name": f"filler_{n}", "unit": "rad", "terms": [{"sign": 1, "of": "tilt"}] * 12}
        for n in range(26)
    ] + controller["lines"]
    raw = json.dumps(answer).encode()
    record = json.loads((folder / ui_whatif.RECORD_NAME).read_bytes())
    import hashlib  # noqa: PLC0415

    record["answer_sha256"] = hashlib.sha256(raw).hexdigest()
    (folder / ui_whatif.ANSWER_NAME).write_bytes(raw)
    (folder / ui_whatif.RECORD_NAME).write_text(json.dumps(record))
    status, told = _get(live, f"{FORM}/k_theta=-1.2")
    assert (status, told["kind"]) == (422, OUTSIDE_THE_DOMAIN)
    assert "refused before any step" in told["error"]


# ── an export that is not shown as the run's design ──────────────────────────────────────────


def _both(live: Live) -> tuple[Any, tuple[int, Any]]:
    status, form = _get(live, FORM)
    assert status == 200
    return form, _get(live, f"{FORM}/k_theta=-1.2")


def test_an_answer_that_is_not_the_bytes_its_record_names_is_refused(
    world: tuple[Live, Path],
) -> None:
    live, root = world
    answer = export_folder(root / RUN_NAME) / ui_whatif.ANSWER_NAME
    answer.write_bytes(answer.read_bytes().replace(b"-1.03529", b"-9.03529"))
    form, (status, told) = _both(live)
    assert form["export"] is True and form["refused"]["kind"] == NOT_THE_SEALED_BYTES
    assert "parameters" not in form
    assert (status, told["kind"]) == (422, NOT_THE_SEALED_BYTES)


def test_an_export_whose_record_does_not_say_exported_is_refused(world: tuple[Live, Path]) -> None:
    live, root = world
    (export_folder(root / RUN_NAME) / ui_whatif.RECORD_NAME).write_text('{"status": "unfinished"}')
    form, (status, told) = _both(live)
    assert form["refused"]["kind"] == NOT_A_RECORD
    assert (status, told["kind"]) == (422, NOT_A_RECORD)


def test_another_run_s_export_placed_beside_a_run_is_not_shown_as_that_run_s(
    world: tuple[Live, Path],
) -> None:
    live, root = world
    folder = export_folder(root / RUN_NAME)
    shutil.rmtree(folder)
    place_export(root / RUN_NAME, law_commit="0" * 40)
    form, (status, told) = _both(live)
    assert form["refused"]["kind"] == NOT_THE_SEALED_BYTES
    assert "not this run's" in form["refused"]["error"]
    assert (status, told["kind"]) == (422, NOT_THE_SEALED_BYTES)


def test_an_export_folder_that_is_a_link_is_no_export_of_the_run(world: tuple[Live, Path]) -> None:
    live, root = world
    folder = export_folder(root / RUN_NAME)
    elsewhere = root / "kept-elsewhere"
    folder.rename(elsewhere)
    folder.symlink_to(elsewhere, target_is_directory=True)
    form, (status, told) = _both(live)
    assert form == {"export": False, "why": ui_whatif.NO_EXPORT}
    assert status == 404 and told["error"] == ui_whatif.NO_EXPORT


def test_an_answer_reached_through_a_link_is_refused_and_one_outside_the_root_never_read(
    world: tuple[Live, Path], tmp_path: Path
) -> None:
    live, root = world
    folder = export_folder(root / RUN_NAME)
    answer = folder / ui_whatif.ANSWER_NAME
    # A link to a copy inside the root: refused as a link.
    inside = root / "copy.json"
    inside.write_bytes(answer.read_bytes())
    answer.unlink()
    answer.symlink_to(inside)
    status, told = _get(live, FORM)
    assert status == 403 and "link" in told["error"]
    assert _get(live, f"{FORM}/k_theta=-1.2")[0] == 403
    # A link out of the root: refused by the allowlist, and nothing of the file is said.
    outside = Path(os.path.realpath(tmp_path)) / "outside.json"
    outside.write_bytes((EXPORT / ui_whatif.ANSWER_NAME).read_bytes())
    answer.unlink()
    answer.symlink_to(outside)
    for target in (FORM, f"{FORM}/k_theta=-1.2"):
        status, told = _get(live, target)
        assert status == 403, target
        assert "outside.json" not in json.dumps(told)


def test_an_export_beside_a_run_that_never_merged_is_not_that_run_s(
    world: tuple[Live, Path],
) -> None:
    """A record naming no commit beside a run whose log records no merge: nothing ties them."""
    live, root = world
    run = root / RUN_NAME
    log = run / EVENTS
    lines = log.read_text(encoding="utf-8").splitlines(keepends=True)
    first_merge = next(i for i, line in enumerate(lines) if '"merge_commit"' in line)
    # The log as it stood before its first merge: a run that has merged nothing yet.
    log.write_text("".join(lines[:first_merge]), encoding="utf-8")
    folder = export_folder(run)
    record = json.loads((folder / ui_whatif.RECORD_NAME).read_bytes())
    for commit in (record["law_commit"], None):
        record["law_commit"] = commit
        (folder / ui_whatif.RECORD_NAME).write_text(json.dumps(record))
        form, (status, told) = _both(live)
        assert form["refused"]["kind"] == NOT_THE_SEALED_BYTES, commit
        assert "not this run's" in form["refused"]["error"]
        assert (status, told["kind"]) == (422, NOT_THE_SEALED_BYTES)


@pytest.mark.parametrize("name", [ui_whatif.ANSWER_NAME, ui_whatif.RECORD_NAME])
def test_a_directory_where_a_file_of_the_export_should_be_is_refused_never_a_failure(
    world: tuple[Live, Path], name: str
) -> None:
    live, root = world
    path = export_folder(root / RUN_NAME) / name
    path.unlink()
    path.mkdir()
    for target in (FORM, f"{FORM}/k_theta=-1.2"):
        status, told = _get(live, target)
        assert status == 422, (target, told)
        assert "not a file" in told["error"]


def test_a_read_that_fails_part_way_is_a_refusal_never_a_failure(
    world: tuple[Live, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    live, _ = world
    real = os.read

    def fails(fd: int, n: int) -> bytes:
        if n in (whole_design.MAX_ANSWER_BYTES + 1, whole_design.MAX_EXPORT_RECORD_BYTES + 1):
            raise IsADirectoryError(21, "Is a directory")
        return real(fd, n)

    monkeypatch.setattr(os, "read", fails)
    status, told = _get(live, FORM)
    assert status == 422 and "could not be read" in told["error"]


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none", "anything"])
def test_a_what_if_is_computed_only_for_this_server_s_own_page(
    world: tuple[Live, Path], site: str
) -> None:
    """A browser says which site asked; another site's page, or no page, starts no what-if."""
    live, _ = world
    target = f"{FORM}/k_theta=-1.2"
    status, _, body = live.request("GET", target, headers={"Sec-Fetch-Site": site})
    assert status == 403, body
    assert json.loads(body) == {"error": "this is asked for only from this server's own page"}
    # Refused before anything is computed: the turn was never taken.
    assert not ui_whatif._computing.locked()  # noqa: SLF001
    # This server's own page, and a client that is no browser's page, are answered.
    assert live.request("GET", target, headers={"Sec-Fetch-Site": "same-origin"})[0] == 200
    assert live.request("GET", target)[0] == 200
    # The form computes nothing: it is a read like any other, whoever asks.
    assert live.request("GET", FORM, headers={"Sec-Fetch-Site": site})[0] == 200
    # Another origin is refused for every route, as it always was.
    other = {"Origin": "http://evil.example", "Sec-Fetch-Site": "same-origin"}
    assert live.request("GET", target, headers=other)[0] == 403


def test_only_the_route_that_computes_and_the_downloads_are_held_to_this_server_s_own_page() -> (
    None
):
    held = [route.pattern for route in ROUTES if route.own_page_only]
    # The downloads are held to the same rule: a page of another site may not save them.
    assert held == [
        f"{RUN}/what-if/{{changes:what_if_changes}}",
        f"{RUN}/build-files/all",
        f"{RUN}/build-files/{{file:sha256}}",
        f"{RUN}/build-guide/files/{{file:guide_sha256}}",
    ]


def test_another_request_is_answered_while_a_what_if_is_part_way_through_its_computation(
    world: tuple[Live, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A what-if holds its own request's thread, never the server.

    Its pace is stopped part way, and the run list, the form and a second what-if are
    answered meanwhile.
    """
    live, _ = world
    inside, go_on = threading.Event(), threading.Event()
    real = ui_whatif.paced

    def held() -> Any:
        pace = real()

        def stop_once() -> None:
            if not inside.is_set():
                inside.set()
                assert go_on.wait(10)
            pace()

        return stop_once

    monkeypatch.setattr(ui_whatif, "paced", held)
    answered: list[tuple[int, Any]] = []
    first = threading.Thread(target=lambda: answered.append(_get(live, f"{FORM}/k_theta=-1.2")))
    first.start()
    try:
        assert inside.wait(10), "the what-if never started computing"
        assert ui_whatif._computing.locked()  # noqa: SLF001
        assert live.request("GET", "/api/runs")[0] == 200
        assert _get(live, FORM)[0] == 200
        assert _get(live, f"{FORM}/k_theta=-1.3") == (
            503,
            {"error": ui_whatif.BUSY, "kind": "busy"},
        )
    finally:
        go_on.set()
        first.join(10)
    assert [status for status, _ in answered] == [200]
    assert not ui_whatif._computing.locked()  # noqa: SLF001


def test_a_paced_what_if_sleeps_each_slice_and_is_abandoned_past_its_deadline() -> None:
    clock = [100.0]
    slept: list[float] = []
    pace = ui_whatif.paced(clock=lambda: clock[0], rest=slept.append)
    clock[0] += ui_whatif.PACE_SLICE / 2
    pace()
    assert slept == []
    clock[0] += ui_whatif.PACE_SLICE
    pace()
    assert slept == [ui_whatif.PACE_REST]
    pace()
    assert slept == [ui_whatif.PACE_REST]
    clock[0] = 100.0 + ui_whatif.DEADLINE + 0.001
    with pytest.raises(WhatIfRefusedError) as refused:
        pace()
    assert refused.value.kind == OUTSIDE_THE_DOMAIN
    assert f"within {ui_whatif.DEADLINE:g} s" in str(refused.value)


def test_a_what_if_past_its_deadline_is_refused_and_gives_back_its_turn(
    world: tuple[Live, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    live, _ = world
    real = ui_whatif.paced
    monkeypatch.setattr(ui_whatif, "paced", lambda: real(-1.0))
    status, told = _get(live, f"{FORM}/k_theta=-1.3")
    assert (status, told["kind"]) == (422, OUTSIDE_THE_DOMAIN)
    assert "abandoned" in told["error"]
    assert not ui_whatif._computing.locked()  # noqa: SLF001
    monkeypatch.setattr(ui_whatif, "paced", real)
    assert _get(live, f"{FORM}/k_theta=-1.3")[0] == 200


def test_an_export_folder_with_no_record_is_refused_never_a_failure(
    world: tuple[Live, Path],
) -> None:
    live, root = world
    (export_folder(root / RUN_NAME) / ui_whatif.RECORD_NAME).unlink()
    status, told = _get(live, FORM)
    assert status == 422 and "record" in told["error"]


# ── nothing written, one at a time, under the read rule ──────────────────────────────────────


def test_no_request_changes_a_byte_beneath_the_root_or_names_a_place_on_the_machine(
    world: tuple[Live, Path],
) -> None:
    live, root = world
    before = snapshot(root)
    said = b""
    for target in (
        FORM,
        f"{FORM}/k_theta=-1.2",
        f"{FORM}/k_theta=0.001",
        f"{FORM}/nope=1",
        f"{FORM}/k_theta=3e6",
        f"{FORM}/not a change",
    ):
        said += live.request("GET", target.replace(" ", "%20"))[2]
    assert snapshot(root) == before
    assert str(root).encode() not in said
    assert str(root.parent).encode() not in said
    assert b"/Users/" not in said and b"/private/" not in said and b"/tmp/" not in said


def test_a_second_what_if_while_one_is_computed_is_told_the_server_is_busy(
    world: tuple[Live, Path],
) -> None:
    live, _ = world
    assert ui_whatif._computing.acquire(blocking=False)  # noqa: SLF001 - one is being computed
    try:
        status, told = _get(live, f"{FORM}/k_theta=-1.2")
        assert (status, told) == (503, {"error": ui_whatif.BUSY, "kind": "busy"})
        # The form computes nothing, so it still answers.
        assert _get(live, FORM)[0] == 200
    finally:
        if ui_whatif._computing.locked():  # noqa: SLF001
            ui_whatif._computing.release()  # noqa: SLF001
    assert _get(live, f"{FORM}/k_theta=-1.2")[0] == 200
    # A refused what-if gives the turn back too.
    assert _get(live, f"{FORM}/k_theta=3e6")[0] == 422
    assert _get(live, f"{FORM}/k_theta=-1.2")[0] == 200


def test_a_what_if_that_tried_to_write_or_start_a_process_would_be_stopped_by_the_read_rule(
    world: tuple[Live, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    live, root = world
    target = root / RUN_NAME / "written-by-a-what-if.json"
    real = whole_design.run_whole_design

    def writes(design: Any, asked: Any, **more: Any) -> Any:
        target.write_text("{}")
        return real(design, asked, **more)

    monkeypatch.setattr(whole_design, "run_whole_design", writes)
    status, told = _get(live, f"{FORM}/k_theta=-1.2")
    assert status == 500 and "writing" in told["error"]
    assert not target.exists()

    def spawns(design: Any, asked: Any, **more: Any) -> Any:
        import subprocess  # noqa: PLC0415

        subprocess.run(["true"], check=False)  # noqa: S603, S607
        return real(design, asked, **more)

    monkeypatch.setattr(whole_design, "run_whole_design", spawns)
    status, told = _get(live, f"{FORM}/k_theta=-1.2")
    assert status == 500 and "process" in told["error"]
    # The turn was given back each time.
    monkeypatch.setattr(whole_design, "run_whole_design", real)
    assert _get(live, f"{FORM}/k_theta=-1.2")[0] == 200


def test_both_routes_are_reads_of_the_product_s_own_table() -> None:
    wanted = [f"{RUN}/what-if", f"{RUN}/what-if/{{changes:what_if_changes}}"]
    patterns = [route.pattern for route in ROUTES]
    first = patterns.index(wanted[0])
    assert patterns[first : first + 2] == wanted
    assert {(r.method, r.kind) for r in ROUTES[first : first + 2]} == {("GET", "read")}
    assert [r.handler.__module__ for r in ROUTES[first : first + 2]] == ["physgate.ui.whatif"] * 2
    # The table still acts in exactly one place, and that is not here.
    acting = [route.pattern for route in ROUTES if route.kind != "read"]
    assert acting == [f"{RUN}/queue/decisions"]


def test_the_module_the_server_loads_opens_nothing_writes_nothing_and_starts_nothing() -> None:
    import ast  # noqa: PLC0415

    source = Path(whole_design.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {
        "__future__", "hashlib", "json", "math", "collections", "dataclasses", "pathlib",
        "typing", "pydantic", "physgate",
    }  # fmt: skip
    calls = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    named = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "open" not in named
    # (``replace`` is left out: the one here is a byte string's, on line endings.)
    assert not calls & {"write_bytes", "write_text", "mkdir", "unlink", "rename", "open", "touch"}
    # Its reads: the frozen plant's file and its own source for the code digest, at load.
    assert source.count(".read_bytes()") == 2
