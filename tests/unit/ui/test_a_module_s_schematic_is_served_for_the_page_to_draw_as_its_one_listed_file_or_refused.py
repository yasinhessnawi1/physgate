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

import hashlib
import json
import os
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

from physgate.ui import design_files, schematic_source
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
    assert answer["error"].startswith("the schematic is not served: it is not a KiCad schematic: ")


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


# -- what drawing a schematic would cost the page --------------------------------------------------


def _library_symbol(name: str, items: int) -> str:
    """A library symbol of ``items`` drawn lines, as KiCad writes one in ``lib_symbols``."""
    lines = " ".join(f"(polyline (pts (xy 0 {i}) (xy 1 {i})))" for i in range(items))
    return f'(symbol "{name}" (symbol "{name}_0_1" {lines}))'


def _placed(name: str, times: int) -> str:
    return " ".join(f'(symbol (lib_id "{name}") (at {i} 0 0) (unit 1))' for i in range(times))


#: Files the page would freeze on, each a KiCad schematic of plain shape, each under the byte cap:
#: one library symbol placed again and again (its drawing repeats per placement, its bytes do
#: not), and one text far longer than any a schematic carries.
TOO_MUCH_WORK = {
    "2800 lines placed 935 times": (
        f"(kicad_sch (version 20250114) (lib_symbols {_library_symbol('X:Heavy', 2800)})"
        f" {_placed('X:Heavy', 935)})\n"
    ).encode(),
    "900 lines placed 1674 times": (
        f"(kicad_sch (version 20250114) (lib_symbols {_library_symbol('X:Heavy', 900)})"
        f" {_placed('X:Heavy', 1674)})\n"
    ).encode(),
    "a text of 300000 characters": (
        '(kicad_sch (version 20250114) (text "' + "W" * 300_000 + '" (at 0 0 0)))\n'
    ).encode(),
}


def test_each_file_that_would_freeze_the_page_is_under_the_byte_cap_which_alone_lets_it_by() -> (
    None
):
    for data in TOO_MUCH_WORK.values():
        assert len(data) <= schematic_source.MAX_SCHEMATIC_BYTES
        assert files_read_as_a_schematic(data)


def files_read_as_a_schematic(data: bytes) -> bool:
    """Whether ``data`` reads as one s-expression headed ``kicad_sch``."""
    return design_files.read_lists(data)[:1] == ["kicad_sch"]


@pytest.mark.parametrize("holds", list(TOO_MUCH_WORK))
def test_a_schematic_that_would_take_the_page_too_long_to_draw_is_refused_whole(
    modules: dict[str, Planted], live: Live, holds: str
) -> None:
    _schematic(modules[WIRING]).write_bytes(TOO_MUCH_WORK[holds])
    answer = _refused(live, modules[WIRING])
    assert answer["error"].startswith(
        "the schematic is not served: it would take the page too long to draw: "
    )


@pytest.mark.parametrize("holds", list(TOO_MUCH_WORK))
def test_it_is_the_work_budget_alone_that_refuses_a_file_that_would_freeze_the_page(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch, holds: str
) -> None:
    """With the budget taken out, the same file is served: the row above fails without it."""
    _schematic(modules[WIRING]).write_bytes(TOO_MUCH_WORK[holds])
    monkeypatch.setattr(schematic_source, "MAX_DRAWN_ITEMS", 10**9)
    monkeypatch.setattr(schematic_source, "MAX_TEXT_CHARACTERS", 10**9)
    status, _, body = live.request("GET", _source(modules[WIRING]))
    assert status == 200
    assert body == TOO_MUCH_WORK[holds]


#: The show run's own schematic as the run left it, and the slice's: real files the budget is set
#: against, with room.
REAL_SCHEMATICS = (
    Path(__file__).resolve().parents[1] / "schematics" / "fixtures" / "sensor_connection.kicad_sch",
    Path(__file__).resolve().parent
    / "design_files_slice"
    / "sensor-wiring"
    / f"{CIRCUIT}.kicad_sch",
)


@pytest.mark.parametrize("path", REAL_SCHEMATICS, ids=lambda path: path.name)
def test_a_real_run_s_schematic_costs_a_fifth_of_the_budget_or_less(path: Path) -> None:
    work = schematic_source.drawing_work(design_files.read_lists(path.read_bytes()))
    # Measured: the show run's costs 200 items and 13 221 characters (every word and text of the
    # file, its ids and numbers too), the slice's 104 and 5 961.
    assert 0 < work.items <= schematic_source.MAX_DRAWN_ITEMS // 5
    assert 0 < work.characters <= schematic_source.MAX_TEXT_CHARACTERS // 5
    assert schematic_source.schematic_refusal(path.read_bytes()) is None


def test_a_placed_symbol_costs_its_library_symbol_s_drawing_each_time_it_is_placed() -> None:
    once = schematic_source.drawing_work(
        design_files.read_lists(
            f"(kicad_sch (lib_symbols {_library_symbol('X:A', 10)}) {_placed('X:A', 1)})".encode()
        )
    )
    thrice = schematic_source.drawing_work(
        design_files.read_lists(
            f"(kicad_sch (lib_symbols {_library_symbol('X:A', 10)}) {_placed('X:A', 3)})".encode()
        )
    )
    assert thrice.items - once.items == 2 * (once.items - 10)


def test_the_byte_cap_is_half_a_mebibyte_and_a_longer_file_is_refused_unread_as_a_schematic(
    modules: dict[str, Planted], live: Live
) -> None:
    assert schematic_source.MAX_SCHEMATIC_BYTES == 512 << 10
    _schematic(modules[WIRING]).write_bytes(
        b'(kicad_sch (comment "' + b"W" * (512 << 10) + b'"))\n'
    )
    answer = _refused(live, modules[WIRING])
    assert answer["error"] == f"the file is over {512 << 10} bytes"


# -- the route's two last guards --------------------------------------------------------------


def test_a_schematic_with_a_second_name_outside_the_roots_is_refused_and_never_sent(
    tmp_path: Path, modules: dict[str, Planted], live: Live
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "target.kicad_sch"
    target.write_bytes(b'(kicad_sch (comment "' + MARKER + b'"))\n')
    path = _schematic(modules[WIRING])
    path.unlink()
    os.link(target, path)
    with RECORDER.recording():
        answer = _refused(live, modules[WIRING], status=403)
    assert "more than one name" in answer["error"]


def test_a_schematic_whose_bytes_change_between_the_listing_and_the_read_is_refused(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bytes sent are held to the ones the listing measured, read once: a swap is refused."""
    swapped = b'(kicad_sch (version 20250114) (comment "' + MARKER + b'"))\n'
    reads = design_files._read

    def read(path: Path, most: int) -> bytes:
        return swapped if path.suffix == ".kicad_sch" else reads(path, most)

    monkeypatch.setattr(design_files, "_read", read)
    measured = hashlib.sha256(_schematic(modules[WIRING]).read_bytes()).hexdigest()
    assert hashlib.sha256(swapped).hexdigest() != measured
    answer = _refused(live, modules[WIRING])
    assert answer["error"] == "the schematic changed while it was being read"
