"""A module's schematic is served for the page to draw as its one listed file, or refused.

The Design files view draws a module's schematic in the page from the ``.kicad_sch`` file the run
left in its merged work. The route that serves it names the file by the run and the module's
subtask id alone. The schematic here is the real slice's, planted in the merged work of a run the
real loop made, under the module directory that run's own plan line names; the route is asked
over a live server on loopback, so every row reads the answer a page would get, headers included.

Held: the bytes served are the file's own, as text; a module with no schematic or with two is
refused; a file a record names by other bytes is refused, as is one that is not a KiCad schematic,
one too large, and one reached through a link; and no request can name a path. Each guard's row
is shown to fail with the guard taken out.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from ui_design_files_rig import (
    BRACKET,
    CIRCUIT,
    WIRING,
    Planted,
    plant_modules,
    record_exports,
)
from ui_rig import RECORDER, Live, context_over, evaluation_rig, fake_ui, serving

from physgate.ui import schematic_source
from physgate.ui.table import ROUTES

RUN = "run-made"
BASE = f"/api/runs/0/{RUN}/design-files"
#: What a hostile or outside file carries, which no answer may send back.
MARKER = b"HOSTILE-MARKER-7e02"


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One run made by the real loop with stand-in sessions and no model; never changed."""
    base = tmp_path_factory.mktemp("made")
    rig = evaluation_rig()
    return Path(rig.fake_run(base / "runs", RUN, rig.target_repo(base)))


@pytest.fixture
def run_dir(made: Path, tmp_path: Path) -> Path:
    """A copy of the run under ``tmp_path/root``, without its worktrees."""
    run = tmp_path / "root" / RUN
    shutil.copytree(made, run, symlinks=True, ignore=shutil.ignore_patterns("worktrees"))
    return run


@pytest.fixture
def modules(run_dir: Path) -> dict[str, Planted]:
    """The slice's two modules in the run's merged work."""
    return plant_modules(run_dir)


@pytest.fixture
def live(tmp_path: Path, run_dir: Path, modules: dict[str, Planted]) -> Iterator[Live]:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        yield server


def _source(planted: Planted) -> str:
    return f"{BASE}/{planted.subtask}/schematic/source"


def _schematic(planted: Planted) -> Path:
    return planted.folder / f"{CIRCUIT}.kicad_sch"


def _refused(live: Live, planted: Planted, status: int = 422) -> dict[str, str]:
    """The route's refusal of the module's schematic: its status, and nothing of the file."""
    got, _, body = live.request("GET", _source(planted))
    assert got == status, body[:300]
    assert MARKER not in body
    assert b"(kicad_sch" not in body
    answer = json.loads(body)
    assert isinstance(answer, dict)
    return answer


def test_the_schematic_is_served_as_the_file_s_own_bytes_as_text(
    modules: dict[str, Planted], live: Live
) -> None:
    status, headers, body = live.request("GET", _source(modules[WIRING]))
    assert status == 200, body[:300]
    assert body == _schematic(modules[WIRING]).read_bytes()
    told = {name.lower(): value for name, value in headers.items()}
    assert told["content-type"] == "text/plain; charset=utf-8"
    assert told["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in told["content-security-policy"]
    assert told["cross-origin-resource-policy"] == "same-origin"
    assert "access-control-allow-origin" not in told


def test_a_module_with_no_schematic_and_a_module_the_run_does_not_plan_are_not_found(
    modules: dict[str, Planted], live: Live
) -> None:
    status, _, body = live.request("GET", _source(modules[BRACKET]))
    assert status == 404, body[:300]
    assert json.loads(body)["error"] == "the module holds no schematic"
    status, _, _ = live.request("GET", f"{BASE}/no-such-module/schematic/source")
    assert status == 404


@pytest.mark.parametrize(
    "target",
    [
        "/api/runs/0/run-made/design-files/..%2F..%2Fetc/schematic/source",
        "/api/runs/0/run-made/design-files/.hidden/schematic/source",
        "/api/runs/0/run-made/design-files/%2E%2E/schematic/source",
        "/api/runs/0/run-made/design-files/{subtask}/schematic/source/sensor_wiring.kicad_sch",
        "/api/runs/0/run-made/design-files/{subtask}/schematic/sensor_wiring.kicad_sch",
        "/api/runs/0/..%2Frun-made/design-files/{subtask}/schematic/source",
    ],
)
def test_no_request_names_a_file_by_a_path(
    modules: dict[str, Planted], live: Live, target: str
) -> None:
    with RECORDER.recording():
        status, _, body = live.request("GET", target.format(subtask=modules[WIRING].subtask))
    assert status == 404, body[:300]
    assert b"(kicad_sch" not in body
    assert [p for p in RECORDER.opened if p.endswith(".kicad_sch")] == []


def test_a_module_that_holds_two_schematics_is_refused_for_there_is_no_one_file(
    modules: dict[str, Planted], live: Live
) -> None:
    shutil.copy(_schematic(modules[WIRING]), modules[WIRING].folder / "second.kicad_sch")
    answer = _refused(live, modules[WIRING])
    assert answer["error"] == (
        "the module holds more than one schematic, so no one file is its schematic"
    )


def test_a_schematic_a_record_names_by_other_bytes_is_refused_as_changed(
    modules: dict[str, Planted], live: Live
) -> None:
    record_exports(modules[WIRING].folder, (f"{CIRCUIT}.kicad_sch",))
    # Named by its own bytes, it is served.
    status, _, body = live.request("GET", _source(modules[WIRING]))
    assert status == 200, body[:300]
    path = _schematic(modules[WIRING])
    path.write_bytes(path.read_bytes().replace(b'(paper "A4")', b'(paper "A3")'))
    answer = _refused(live, modules[WIRING])
    assert answer["error"] == (
        "the schematic is not served: its bytes are not the ones a record of the module names"
    )
    assert answer["file"] == f"worktrees/_integration/{modules[WIRING].module_dir}/{path.name}"


#: Files a module could hold under the schematic's name that are not a KiCad schematic.
NOT_A_SCHEMATIC = {
    "a page": b"<html><script>window.pwned=1</script>" + MARKER + b"</html>\n",
    "a board": b'(kicad_pcb (version 20240108) (generator "' + MARKER + b'"))\n',
    "two lists": b'(kicad_sch (version 20250114))\n(kicad_sch (comment "' + MARKER + b'"))\n',
    "an unclosed list": b'(kicad_sch (version 20250114) (comment "' + MARKER + b'")\n',
    "a NUL byte": b'(kicad_sch (version 20250114) (comment "\x00' + MARKER + b'"))\n',
    "not UTF-8": b'(kicad_sch (version 20250114) (comment "\xff' + MARKER + b'"))\n',
}


@pytest.mark.parametrize("holds", list(NOT_A_SCHEMATIC))
def test_a_file_that_is_not_a_kicad_schematic_is_refused_whole(
    modules: dict[str, Planted], live: Live, holds: str
) -> None:
    _schematic(modules[WIRING]).write_bytes(NOT_A_SCHEMATIC[holds])
    answer = _refused(live, modules[WIRING])
    assert answer["error"].startswith("the file is not a KiCad schematic, so it is not served: ")


@pytest.mark.parametrize("holds", list(NOT_A_SCHEMATIC))
def test_it_is_the_schematic_check_alone_that_refuses_a_file_that_is_not_one(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch, holds: str
) -> None:
    """With the check taken out, the same file is served: the rows above fail without it."""
    _schematic(modules[WIRING]).write_bytes(NOT_A_SCHEMATIC[holds])
    monkeypatch.setattr(schematic_source, "schematic_refusal", lambda data: None)
    status, _, body = live.request("GET", _source(modules[WIRING]))
    assert status == 200
    assert body == NOT_A_SCHEMATIC[holds]


def test_a_schematic_over_the_bound_is_refused_and_not_sent(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = _schematic(modules[WIRING]).stat().st_size
    monkeypatch.setattr(schematic_source, "MAX_SCHEMATIC_BYTES", size - 1)
    answer = _refused(live, modules[WIRING])
    assert answer["error"] == f"the file is over {size - 1} bytes"
    monkeypatch.setattr(schematic_source, "MAX_SCHEMATIC_BYTES", size)
    status, _, _ = live.request("GET", _source(modules[WIRING]))
    assert status == 200


def test_a_schematic_that_is_a_link_inside_the_run_is_refused_and_never_followed(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    kept = run_dir / "kept"
    kept.mkdir()
    path = _schematic(modules[WIRING])
    shutil.move(path, kept / "moved.kicad_sch")
    path.symlink_to(kept / "moved.kicad_sch")
    with RECORDER.recording():
        answer = _refused(live, modules[WIRING])
    assert answer["error"] == (
        "the schematic is not served: a link in a module's folder is not followed"
    )
    assert [p for p in RECORDER.opened if "/kept/" in p] == []


def test_a_schematic_that_links_out_of_the_roots_is_refused_by_the_allowlist_and_never_opened(
    tmp_path: Path, modules: dict[str, Planted], live: Live
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "target.kicad_sch"
    target.write_bytes(b'(kicad_sch (comment "' + MARKER + b'"))\n')
    path = _schematic(modules[WIRING])
    path.unlink()
    path.symlink_to(target)
    with RECORDER.recording():
        _refused(live, modules[WIRING], status=403)
    real = str(target.resolve())
    assert [p for p in RECORDER.opened if str(Path(p).resolve()) == real] == []
