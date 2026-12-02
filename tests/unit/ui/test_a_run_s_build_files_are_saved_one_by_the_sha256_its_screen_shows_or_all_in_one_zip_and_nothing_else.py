"""A run's build files are saved one at a time by the sha256 a screen shows, or all in one zip.

The files are real ones: a drawing of layout 2 (its record, its sheet and its STEP file), and
the two modules a scripted run of the real loop merged (the bracket's result record with its
STEP and STL; the wiring's schematic with its rules-check report, netlist and parts list), with
KiCad's own picture of the schematic, planted in a run the real loop made. Every row asks a live
server on loopback, as a page would, headers included.

What is held: the set offered is exactly what the drawings and design-files screens list with
their bytes, read from those screens' own answers here; a file is addressed by the run and its
sha256, never by a path; what is sent is the bytes that sha256 names, as an attachment under a
plain name; a name never served (a credential, the environment file, the server's output, a
session's stream, a session's or the hook layer's folder) is not sent even where a screen lists
it; a link and a file of two names are never read; another site's page is refused; and the zip
is made in memory, of exactly the set, or refused whole when it would be over its cap.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import shutil
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ui_design_files_rig import (
    BRACKET,
    CIRCUIT,
    WIRING,
    Planted,
    plant_modules,
    write_picture,
)
from ui_rig import RECORDER, Live, context_over, evaluation_rig, fake_ui, serving, snapshot

import physgate.ui.downloads as downloads
from physgate.build.manual.record import MANUAL_FILE, RECORD_FILE
from physgate.ui.routes import PARAMETERS, Response
from physgate.ui.table import ROUTES

REPO = Path(__file__).resolve().parents[3]
LAYOUT_2 = REPO / "tests" / "unit" / "drawings" / "plate_drawing_layout_2"
PART = "plate"
RUN = "run-made"
API = f"/api/runs/0/{RUN}"
ALL = f"{API}/build-files/all"
SAME = {"Sec-Fetch-Site": "same-origin"}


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
    """The slice's two modules in the run's merged work, the schematic's picture, a drawing."""
    held = plant_modules(run_dir)
    write_picture(held[WIRING])
    folder = run_dir / "drawings" / PART
    folder.mkdir(parents=True)
    for one in LAYOUT_2.iterdir():
        shutil.copyfile(one, folder / one.name)
    return held


@pytest.fixture
def live(tmp_path: Path, run_dir: Path, modules: dict[str, Planted]) -> Iterator[Live]:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as server:
        yield server


def _json(live: Live, target: str) -> Any:  # noqa: ANN401 - a route's JSON answer
    status, _, body = live.request("GET", target)
    assert status == 200, (target, status, body[:300])
    return json.loads(body)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _listed(live: Live) -> dict[str, str]:
    """What the two screens list with its bytes, from their own answers: place in run, sha256.

    Written from the screens' JSON, independently of the downloads module's own walk.
    """
    found: dict[str, str] = {}
    for row in _json(live, f"{API}/drawings")["drawings"]:
        shown = _json(live, f"{API}/drawings/{row['part']}")
        found[shown["record_file"]] = shown["record_sha256"]
        if shown["sheet"]["state"] == "served":
            found[f"drawings/{row['part']}/{shown['sheet']['file']}"] = shown["sheet"]["sha256"]
        pmi = shown["record"].get("pmi")
        if pmi is not None:
            found[f"drawings/{row['part']}/{pmi['file']['file']}"] = pmi["file"]["sha256"]
    for module in _json(live, f"{API}/design-files")["modules"]:
        shown = _json(live, f"{API}/design-files/{module['subtask']}")
        folder = shown["folder"]
        for row in shown["files"]:
            if row["sha256"] is not None:
                found[f"{folder}/{row['file']}"] = row["sha256"]
        for part in shown["parts"]:
            if part["state"] == "read":
                found[f"{folder}/{part['record_file']}"] = part["record_sha256"]
        for circuit in shown["circuits"]:
            if circuit["image"]["state"] == "served":
                found[circuit["image"]["file"]] = circuit["image"]["sha256"]
    return found


def _zip(live: Live) -> dict[str, bytes]:
    status, headers, body = live.request("GET", ALL, headers=SAME)
    assert status == 200, body[:300]
    assert headers["content-type"] == "application/zip"
    assert headers["content-disposition"] == f'attachment; filename="{RUN}-build-files.zip"'
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        assert archive.testzip() is None
        return {info.filename: archive.read(info) for info in archive.infolist()}


# -- one file, by the sha256 its screen shows --------------------------------------------------


def test_every_file_the_screens_list_is_saved_by_its_sha256_as_the_bytes_it_names(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    listed = _listed(live)
    # Every kind the brief names is among them, so the set is not vacuous.
    wanted = {
        f"drawings/{PART}/{PART}.drawing.json",
        f"drawings/{PART}/{PART}.svg",
        f"drawings/{PART}/{PART}.pmi.step",
        f"{modules[WIRING].folder.relative_to(run_dir).as_posix()}/{CIRCUIT}.kicad_sch",
        f"{modules[WIRING].folder.relative_to(run_dir).as_posix()}/exports/{CIRCUIT}.net",
        f"{modules[WIRING].folder.relative_to(run_dir).as_posix()}/exports/{CIRCUIT}.csv",
        f"schematics/{modules[WIRING].module_dir}/{CIRCUIT}.svg",
        f"{modules[BRACKET].folder.relative_to(run_dir).as_posix()}/sensor_bracket.result.json",
        f"{modules[BRACKET].folder.relative_to(run_dir).as_posix()}/exports/sensor_bracket.step",
    }
    assert wanted <= set(listed), sorted(wanted - set(listed))
    types = {
        ".json": "application/json",
        ".svg": "image/svg+xml",
        ".step": "model/step",
        ".stl": "model/stl",
        ".csv": "text/csv; charset=utf-8",
        ".net": "text/plain; charset=utf-8",
        ".kicad_sch": "text/plain; charset=utf-8",
    }
    for relative, sha256 in listed.items():
        status, headers, body = live.request("GET", f"{API}/build-files/{sha256}", headers=SAME)
        assert status == 200, (relative, body[:300])
        assert body == (run_dir / relative).read_bytes(), relative
        assert _sha256(body) == sha256
        name = relative.rpartition("/")[2]
        assert headers["content-disposition"] == f'attachment; filename="{name}"'
        ending = next(e for e in types if name.endswith(e))
        assert headers["content-type"] == types[ending], relative
        assert headers["cache-control"] == "no-store"
        assert headers["x-content-type-options"] == "nosniff"


def test_a_sha256_no_listed_file_has_is_not_found_whatever_file_of_the_run_it_is(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    # The run's own records lie in the run, and no screen offers them as build files.
    for name in ("events.jsonl", "run.json"):
        sha256 = _sha256((run_dir / name).read_bytes())
        status, _, body = live.request("GET", f"{API}/build-files/{sha256}", headers=SAME)
        assert status == 404, (name, body)
        assert (run_dir / name).read_bytes()[:40] not in body
    assert live.request("GET", f"{API}/build-files/{'0' * 64}", headers=SAME)[0] == 404
    # A path is never an id: the parameter takes lowercase hex of one length alone.
    for bad in ("drawings%2Fplate%2Fplate.svg", "..", "A" * 64, "0" * 63, "run.json"):
        assert live.request("GET", f"{API}/build-files/{bad}", headers=SAME)[0] == 404, bad
    assert PARAMETERS["sha256"].pattern == r"^[0-9a-f]{64}$"


def test_a_file_changed_since_it_was_listed_is_no_longer_offered_by_its_old_sha256(
    modules: dict[str, Planted], live: Live
) -> None:
    net = modules[WIRING].folder / "exports" / f"{CIRCUIT}.net"
    old = _sha256(net.read_bytes())
    assert live.request("GET", f"{API}/build-files/{old}", headers=SAME)[0] == 200
    net.write_bytes(net.read_bytes() + b"\n")
    assert live.request("GET", f"{API}/build-files/{old}", headers=SAME)[0] == 404
    # Read once and held to its id: bytes other than the ones listed are refused.
    found = downloads.BuildFile(old, f"exports/{CIRCUIT}.net", net)
    with pytest.raises(downloads.DownloadRefusedError, match="changed since"):
        downloads.take(found)


# -- the zip -------------------------------------------------------------------------------------


def test_the_zip_holds_exactly_the_listed_files_each_as_its_bytes_made_in_memory(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    listed = _listed(live)
    before = snapshot(run_dir.parent)
    with RECORDER.recording() as writes:
        members = _zip(live)
    # Nothing was written anywhere: no temporary file, nothing beside the run.
    assert writes == []
    assert snapshot(run_dir.parent) == before
    assert set(members) == {f"{RUN}/{relative}" for relative in listed}
    for relative, sha256 in listed.items():
        assert _sha256(members[f"{RUN}/{relative}"]) == sha256, relative
    # The same files give the same bytes.
    assert live.request("GET", ALL, headers=SAME)[2] == live.request("GET", ALL, headers=SAME)[2]


def test_a_zip_over_its_cap_is_refused_whole_and_one_file_over_its_cap_is_refused(
    modules: dict[str, Planted], live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = _listed(live)
    monkeypatch.setattr(downloads, "MAX_ZIP_BYTES", 1000)
    status, headers, body = live.request("GET", ALL, headers=SAME)
    assert status == 422 and "no zip is made" in json.loads(body)["error"]
    assert "content-disposition" not in headers
    monkeypatch.setattr(downloads, "MAX_FILE_BYTES", 10)
    sha256 = next(iter(listed.values()))
    status, _, body = live.request("GET", f"{API}/build-files/{sha256}", headers=SAME)
    assert status == 422 and "over 10 bytes" in json.loads(body)["error"]


def test_a_run_whose_screens_offer_no_build_file_has_no_zip(run_dir: Path, tmp_path: Path) -> None:
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as live:
        assert live.request("GET", ALL, headers=SAME)[0] == 404


# -- never served -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "relative",
    [
        ".env",
        "worktrees/_integration/m/exports/.env.local",
        "worktrees/_integration/m/exports/.credentials.json",
        "worktrees/_integration/m/exports/key",
        "worktrees/_integration/m/exports/KEY-HELPER.sh",
        "worktrees/_integration/m/exports/ui.out",
        "sessions/s1.jsonl",
        "worktrees/_integration/m/exports/stream.jsonl",
        "sessions/s1/notes.txt",
        "worktrees/_integration/m/state/sessions/s1/sentinel/baseline.json",
        "drawings/plate/.hidden.svg",
    ],
)
def test_a_name_never_served_is_refused_wherever_it_lies(relative: str) -> None:
    assert downloads.refusal(relative) is not None


def test_ordinary_build_files_are_not_refused_by_name() -> None:
    for relative in (
        "drawings/plate/plate.drawing.json",
        "worktrees/_integration/modules/s1/exports/sensor_wiring.csv",
        "schematics/modules/s2/sensor_wiring.svg",
    ):
        assert downloads.refusal(relative) is None, relative


@pytest.mark.parametrize("name", ["ui.out", "s1.jsonl", "key", "key-helper.sh", ".env"])
def test_a_never_served_name_a_screen_lists_in_a_module_is_not_saved_nor_zipped(
    modules: dict[str, Planted], live: Live, name: str
) -> None:
    secret = b"SECRET-NEVER-SERVED-" + name.encode()
    (modules[WIRING].folder / "exports" / name).write_bytes(secret)
    sha256 = _sha256(secret)
    status, _, body = live.request("GET", f"{API}/build-files/{sha256}", headers=SAME)
    assert status == 404, (name, body)
    assert secret not in body
    members = _zip(live)
    assert not [m for m in members if m.endswith(f"/{name}")]
    assert all(secret not in data for data in members.values())


@pytest.mark.parametrize(
    "name", ["ui.out", ".env", "key", "key-helper.sh", ".credentials.json", "s1.jsonl", "UI.OUT"]
)
def test_a_never_shown_name_is_absent_from_every_listing_not_a_link_that_answers_404(
    modules: dict[str, Planted], live: Live, name: str
) -> None:
    """Neither the design-files screen nor the build-files list names it at all."""
    (modules[WIRING].folder / "exports" / name).write_bytes(b"listed " + name.encode())
    shown = _json(live, f"{API}/design-files/{modules[WIRING].subtask}")
    assert [row["file"] for row in shown["files"] if row["file"].endswith(name)] == []
    listed = _json(live, f"{API}/build-files")["files"]
    assert [one for one in listed if one["file"].endswith(name)] == []
    # The module's own files are still listed beside it.
    assert f"exports/{CIRCUIT}.csv" in {row["file"] for row in shown["files"]}


def test_a_link_in_a_module_is_never_read_nor_saved(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    os.symlink(run_dir / "run.json", modules[WIRING].folder / "exports" / "linked.csv")
    target = _sha256((run_dir / "run.json").read_bytes())
    assert live.request("GET", f"{API}/build-files/{target}", headers=SAME)[0] == 404
    assert not [m for m in _zip(live) if m.endswith("linked.csv")]


def test_a_link_swapped_in_after_the_listing_is_not_followed_at_the_open(tmp_path: Path) -> None:
    real = tmp_path / "real.csv"
    real.write_bytes(b"a,b\n")
    link = tmp_path / "swapped.csv"
    os.symlink(real, link)
    # The same bytes, so only the open itself can tell a link from the file.
    found = downloads.BuildFile(_sha256(b"a,b\n"), "exports/swapped.csv", link)
    with pytest.raises(downloads.DownloadRefusedError, match="cannot be opened"):
        downloads.take(found)


def test_a_file_with_a_second_name_on_disk_is_never_read_nor_saved(
    tmp_path: Path, modules: dict[str, Planted], live: Live
) -> None:
    csv = modules[WIRING].folder / "exports" / f"{CIRCUIT}.csv"
    sha256 = _sha256(csv.read_bytes())
    os.link(csv, tmp_path / "second-name.csv")
    assert live.request("GET", f"{API}/build-files/{sha256}", headers=SAME)[0] == 404
    # Given one by hand, the open refuses it too: its descriptor counts two names.
    found = downloads.BuildFile(sha256, f"exports/{CIRCUIT}.csv", csv)
    with pytest.raises(downloads.DownloadRefusedError, match="one name on disk"):
        downloads.take(found)


# -- asked for from this server's own page ---------------------------------------------------------


def test_another_site_s_page_and_a_typed_address_are_refused_and_this_page_is_answered(
    modules: dict[str, Planted], live: Live
) -> None:
    sha256 = next(iter(_listed(live).values()))
    for target in (ALL, f"{API}/build-files/{sha256}"):
        for site in ("cross-site", "same-site", "none"):
            status, headers, _ = live.request("GET", target, headers={"Sec-Fetch-Site": site})
            assert status == 403, (target, site)
            assert "content-disposition" not in headers
        other = {"Origin": "http://evil.example", "Sec-Fetch-Site": "same-origin"}
        assert live.request("GET", target, headers=other)[0] == 403
        assert live.request("GET", target, headers=SAME)[0] == 200
        # Every other method is refused: a download acts on nothing.
        assert live.request("POST", target, headers=SAME)[0] == 405


def test_the_two_routes_are_reads_held_to_this_server_s_own_page_before_the_one_that_acts() -> None:
    run = "/api/runs/{root:index}/{name:name}"
    wanted = [
        f"{run}/build-files",
        f"{run}/build-files/all",
        f"{run}/build-files/{{file:sha256}}",
    ]
    patterns = [route.pattern for route in ROUTES]
    first = patterns.index(wanted[0])
    assert patterns[first : first + 3] == wanted
    listed, *held = ROUTES[first : first + 3]
    # The list is a read like the screens'; the two downloads are held to this server's page.
    assert (listed.method, listed.kind, listed.own_page_only) == ("GET", "read", False)
    assert {(r.method, r.kind, r.own_page_only) for r in held} == {("GET", "read", True)}
    assert [r.handler.__module__ for r in ROUTES[first : first + 3]] == [
        "physgate.ui.downloads"
    ] * 3
    assert ROUTES[-1].kind == "act"


# -- names and the module's reach --------------------------------------------------------------


def test_a_download_name_is_a_plain_file_name_and_a_header_cannot_be_written_through_it() -> None:
    assert downloads.download_name("drawings/plate/plate.svg") == "plate.svg"
    assert downloads.download_name('a/x"\r\nSet-Cookie: y.csv') == "x___Set-Cookie__y.csv"
    assert downloads.download_name("a/..") == "build-file"
    with pytest.raises(ValueError, match="plain file name"):
        Response(200, b"", "text/plain", 'x"\r\nSet-Cookie: y')
    with pytest.raises(ValueError, match="plain file name"):
        Response(200, b"", "text/plain", ".env")


def test_the_downloads_module_imports_no_tool_that_writes_a_file_or_starts_one() -> None:
    source = Path(downloads.__file__).read_text()
    imported = {
        alias.name if isinstance(node, ast.Import) else node.module or ""
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    }
    assert not imported & {"tempfile", "shutil", "subprocess", "socket", "importlib"}
    # The zip is written into a buffer in memory: the only thing a ZipFile is given.
    assert "zipfile.ZipFile(buffer," in source and "io.BytesIO()" in source


def test_a_run_of_the_longest_name_a_request_may_give_still_has_its_zip_named(
    run_dir: Path, modules: dict[str, Planted], tmp_path: Path
) -> None:
    longest = "r" * 128
    assert PARAMETERS["name"].fullmatch(longest) is not None
    run_dir.rename(run_dir.parent / longest)
    context = context_over(run_dir.parent, ui_root=fake_ui(tmp_path / "checkout"))
    with serving(context, ROUTES) as live:
        status, headers, body = live.request(
            "GET", f"/api/runs/0/{longest}/build-files/all", headers=SAME
        )
    assert status == 200, body[:300]
    short = "r" * downloads.MAX_TOP
    assert headers["content-disposition"] == f'attachment; filename="{short}-build-files.zip"'
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        assert {name.split("/")[0] for name in archive.namelist()} == {short}


# -- the assembly manual, in the run's own manual folder -------------------------------------


def _plant_manual(run_dir: Path) -> dict[str, bytes]:
    folder = run_dir / "manual"
    folder.mkdir()
    made = {
        MANUAL_FILE: b"# Assembly manual\n\nAssembled by rule; not validated by a build.\n",
        RECORD_FILE: b'{"schema": 1, "inputs": []}\n',
    }
    for name, data in made.items():
        (folder / name).write_bytes(data)
    return made


def test_the_manual_s_document_and_inputs_record_are_listed_saved_and_zipped(
    run_dir: Path, modules: dict[str, Planted], live: Live
) -> None:
    made = _plant_manual(run_dir)
    # Nothing else in the folder is offered.
    (run_dir / "manual" / "notes.txt").write_bytes(b"a person's notes")
    listed = {one["file"]: one for one in _json(live, f"{API}/build-files")["files"]}
    manual = {file: one for file, one in listed.items() if one["kind"] == "manual"}
    assert set(manual) == {f"manual/{MANUAL_FILE}", f"manual/{RECORD_FILE}"}
    for name, data in made.items():
        entry = manual[f"manual/{name}"]
        assert entry["sha256"] == _sha256(data)
        status, headers, body = live.request(
            "GET", f"{API}/build-files/{entry['sha256']}", headers=SAME
        )
        assert (status, body) == (200, data)
        assert headers["content-disposition"] == f'attachment; filename="{name}"'
        wanted = "text/markdown; charset=utf-8" if name == MANUAL_FILE else "application/json"
        assert headers["content-type"] == wanted
    members = _zip(live)
    for name, data in made.items():
        assert members[f"{RUN}/manual/{name}"] == data
    assert not [m for m in members if m.endswith("notes.txt")]
    # Every other kind the list names is one the screens show.
    assert {one["kind"] for one in listed.values()} == {"drawing", "module", "picture", "manual"}
    assert {f for f, one in listed.items() if one["kind"] != "manual"} == set(_listed(live))


def test_a_manual_folder_or_file_that_is_a_link_is_never_listed_or_saved(
    run_dir: Path, modules: dict[str, Planted], live: Live, tmp_path: Path
) -> None:
    elsewhere = run_dir / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / MANUAL_FILE).write_bytes(b"not the manual")
    os.symlink(elsewhere, run_dir / "manual")
    assert [f for f in _json(live, f"{API}/build-files")["files"] if f["kind"] == "manual"] == []
    (run_dir / "manual").unlink()
    (run_dir / "manual").mkdir()
    os.symlink(elsewhere / MANUAL_FILE, run_dir / "manual" / MANUAL_FILE)
    assert [f for f in _json(live, f"{API}/build-files")["files"] if f["kind"] == "manual"] == []
    sha256 = _sha256(b"not the manual")
    assert live.request("GET", f"{API}/build-files/{sha256}", headers=SAME)[0] == 404


def test_the_manual_s_names_are_the_ones_the_manual_package_writes() -> None:
    assert downloads.MANUAL_FILES == (MANUAL_FILE, RECORD_FILE)
    assert downloads.MANUAL_DIR == "manual"
