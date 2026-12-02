"""A run's 3D views are served only as the GLB files their records list; the kit's only as named.

A model is planted as the converter writes it (``ui_models_rig.plant_model``): a STEP file in a
part's drawings folder, the GLB file and its record beside it. The routes are asked over a live
server on loopback, so every row reads what a page would get, headers included.

Held: the listing names each record and whether its model is served; a model is served only as
a file a record lists, as the record's bytes, made from the STEP file that lies there now, and
self-contained; a link is never followed; and the kit's model is the one file named at start,
read once and held in memory, or nothing at all.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import replace
from pathlib import Path

import pytest
from ui_models_rig import STEP, glb_bytes, plant_kit, plant_model
from ui_rig import context_over, fake_ui, serving, write_run

from physgate.build.models3d.record import read_record, render
from physgate.ui import kit
from physgate.ui.exceptions import StartupRefusedError
from physgate.ui.routes import Context
from physgate.ui.server import SECURITY_HEADERS
from physgate.ui.table import ROUTES

RUN = "run-shaped"
BASE = f"/api/runs/0/{RUN}/models"
MODEL = f"{BASE}/plate/plate.pmi.glb"


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    root = tmp_path / "root"
    write_run(root / RUN, "r-1")
    plant_model(root / RUN)
    return {"root": root, "run": root / RUN, "ui": fake_ui(tmp_path / "checkout")}


def _context(world: dict[str, Path]) -> Context:
    return context_over(world["root"], ui_root=world["ui"])


def _ask(context: Context, *targets: str) -> list[tuple[int, dict[str, str], bytes]]:
    with serving(context) as live:
        return [live.request("GET", target) for target in targets]


def _folder(world: dict[str, Path]) -> Path:
    return world["run"] / "drawings" / "plate"


def test_the_table_reads_models_in_two_routes_and_the_kit_in_two() -> None:
    run = "/api/runs/{root:index}/{name:name}"
    found = [
        (r.method, r.pattern, r.kind) for r in ROUTES if "models" in r.pattern or "kit" in r.pattern
    ]
    assert found == [
        ("GET", f"{run}/models", "read"),
        ("GET", f"{run}/models/{{part:part}}/{{file:model_file}}", "read"),
        ("GET", "/api/kit-model", "read"),
        ("GET", "/api/kit-model/model.glb", "read"),
    ]


def test_the_listing_names_the_model_and_the_route_serves_its_bytes(
    world: dict[str, Path],
) -> None:
    (listed, served) = _ask(_context(world), BASE, MODEL)
    assert listed[0] == 200
    (row,) = json.loads(listed[2])["models"]
    assert (row["part"], row["file"], row["state"], row["reason"]) == (
        "plate",
        "plate.pmi.glb",
        "served",
        None,
    )
    assert row["record_file"] == "drawings/plate/plate.pmi.glb.json"
    assert row["record"]["parts"] == [{"colours": ["#ff0000"], "instances": 1, "name": "bracket"}]
    status, headers, body = served
    assert status == 200
    assert headers["content-type"] == "model/gltf-binary"
    assert body == (_folder(world) / "plate.pmi.glb").read_bytes()
    for name, value in SECURITY_HEADERS.items():
        assert headers[name.lower()] == value


def test_a_file_no_record_lists_is_not_served(world: dict[str, Path]) -> None:
    folder = _folder(world)
    (folder / "other.glb").write_bytes(glb_bytes())
    answers = _ask(
        _context(world),
        f"{BASE}/plate/other.glb",
        f"{BASE}/plate/plate.pmi.step",
        f"{BASE}/plate/plate.pmi.glb.json",
        f"{BASE}/plate/..%2fplate.pmi.glb",
        f"{BASE}/nopart/plate.pmi.glb",
    )
    assert [status for status, _, _ in answers] == [404, 404, 404, 404, 404]
    assert all(b"glTF" not in body for _, _, body in answers)


def test_a_record_that_names_another_file_does_not_serve_this_one(
    world: dict[str, Path],
) -> None:
    folder = _folder(world)
    (folder / "other.glb").write_bytes((folder / "plate.pmi.glb").read_bytes())
    (folder / "other.glb.json").write_bytes((folder / "plate.pmi.glb.json").read_bytes())
    ((status, _, body),) = _ask(_context(world), f"{BASE}/plate/other.glb")
    assert status == 422
    assert "does not list this file" in json.loads(body)["error"]


def test_bytes_that_are_not_the_record_s_are_refused_and_said_in_the_listing(
    world: dict[str, Path],
) -> None:
    glb = _folder(world) / "plate.pmi.glb"
    glb.write_bytes(glb_bytes(binary=b"\1" * 36))
    listed, served = _ask(_context(world), BASE, MODEL)
    (row,) = json.loads(listed[2])["models"]
    assert row["state"] == "refused"
    assert "not the one its record names" in row["reason"]
    assert served[0] == 422
    assert b"glTF" not in served[2]


def test_a_model_of_a_step_file_that_changed_since_is_not_served(
    world: dict[str, Path],
) -> None:
    (_folder(world) / "plate.pmi.step").write_bytes(STEP + b"/* drawn again */\n")
    listed, served = _ask(_context(world), BASE, MODEL)
    (row,) = json.loads(listed[2])["models"]
    assert row["state"] == "refused"
    assert "not the one this model was made from" in row["reason"]
    assert served[0] == 422


def test_a_file_that_reaches_outside_itself_is_refused_even_when_its_record_names_it(
    world: dict[str, Path],
) -> None:
    """Sealed again by its record, the digest passes: the GLB reader alone refuses it."""
    folder = _folder(world)
    hostile = glb_bytes({"asset": {"version": "2.0"}, "buffers": [{"uri": "https://x.example/"}]})
    (folder / "plate.pmi.glb").write_bytes(hostile)
    record = read_record((folder / "plate.pmi.glb.json").read_bytes())
    sealed = record.glb.model_copy(
        update={
            "sha256": hashlib.sha256(hostile).hexdigest(),
            "size": record.glb.size.model_copy(update={"value": len(hostile)}),
        }
    )
    (folder / "plate.pmi.glb.json").write_bytes(render(record.model_copy(update={"glb": sealed})))
    ((status, _, body),) = _ask(_context(world), MODEL)
    assert status == 422
    assert "named by an address" in json.loads(body)["error"]


def test_a_model_that_is_a_link_is_not_followed(world: dict[str, Path], tmp_path: Path) -> None:
    glb = _folder(world) / "plate.pmi.glb"
    outside = tmp_path / "outside.glb"
    outside.write_bytes(glb.read_bytes())
    glb.unlink()
    glb.symlink_to(outside)
    listed, served = _ask(_context(world), BASE, MODEL)
    assert served[0] in (403, 422)
    assert b"glTF" not in served[2]
    (row,) = json.loads(listed[2])["models"]
    assert row["state"] == "refused"


def test_a_run_with_no_drawings_lists_no_model(world: dict[str, Path]) -> None:
    write_run(world["root"] / "bare", "r-2")
    ((status, _, body),) = _ask(_context(world), "/api/runs/0/bare/models")
    assert status == 200
    assert json.loads(body) == {"folder": "drawings", "models": []}


def test_with_no_kit_named_the_kit_routes_answer_404(world: dict[str, Path]) -> None:
    answers = _ask(_context(world), "/api/kit-model", "/api/kit-model/model.glb")
    assert [status for status, _, _ in answers] == [404, 404]


def test_the_kit_named_at_start_is_served_from_memory_as_that_file_alone(
    world: dict[str, Path], tmp_path: Path
) -> None:
    glb = plant_kit(tmp_path / "assets" / "pololu")
    loaded = kit.load(str(glb), held_out=(), answer_keys=(), harness=None)
    # Read once: the file is gone from disk and the server still serves the bytes it read.
    held = glb.read_bytes()
    glb.unlink()
    context = replace(_context(world), kit=loaded)
    record, model, step = _ask(
        context,
        "/api/kit-model",
        "/api/kit-model/model.glb",
        "/api/kit-model/balboa-balancing-robot-kit.step",
    )
    assert record[0] == 200
    told = json.loads(record[2])
    assert told["file"] == "model.glb"
    assert told["record"]["source"]["url"].startswith("https://www.pololu.com/")
    assert (model[0], model[1]["content-type"], model[2]) == (200, "model/gltf-binary", held)
    assert step[0] == 404


def test_a_kit_model_that_fails_its_checks_refuses_the_start(tmp_path: Path) -> None:
    glb = plant_kit(tmp_path / "kit")
    for named, why in (
        ("kit/balboa-balancing-robot-kit.glb", "absolute path"),
        (str(tmp_path / "kit" / "balboa-balancing-robot-kit.step"), "GLB file"),
    ):
        with pytest.raises(StartupRefusedError, match=why):
            kit.load(named, held_out=(), answer_keys=(), harness=None)
    # Bytes that are not the record's.
    glb.write_bytes(glb_bytes(binary=b"\2" * 36))
    with pytest.raises(StartupRefusedError, match="not the bytes its record names"):
        kit.load(str(glb), held_out=(), answer_keys=(), harness=None)
    # A file that is a link.
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "k.glb").symlink_to(glb)
    with pytest.raises(StartupRefusedError, match="link"):
        kit.load(str(linked / "k.glb"), held_out=(), answer_keys=(), harness=None)
    # A folder held out is never read.
    other = plant_kit(tmp_path / "held")
    with pytest.raises(StartupRefusedError):
        kit.load(str(other), held_out=(str(tmp_path / "held"),), answer_keys=(), harness=None)


def test_the_page_never_names_a_machine_path(world: dict[str, Path]) -> None:
    (listed,) = _ask(_context(world), BASE)
    assert str(world["root"]).encode() not in listed[2]


def test_a_model_linked_to_another_file_of_the_same_run_is_not_followed(
    world: dict[str, Path],
) -> None:
    """Inside the root the allowlist passes the link: the route's own check alone refuses it."""
    glb = _folder(world) / "plate.pmi.glb"
    other = world["run"] / "drawings" / "other"
    other.mkdir()
    (other / "copy.glb").write_bytes(glb.read_bytes())
    glb.unlink()
    glb.symlink_to(other / "copy.glb")
    listed, served = _ask(_context(world), BASE, MODEL)
    assert served[0] == 422
    assert "link" in json.loads(served[2])["error"]
    row = next(r for r in json.loads(listed[2])["models"] if r["part"] == "plate")
    assert row["state"] == "refused"
    assert "link" in row["reason"]


def test_a_kit_file_that_is_a_link_is_refused_even_with_its_record_beside_it(
    tmp_path: Path,
) -> None:
    glb = plant_kit(tmp_path / "kit")
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "k.glb").symlink_to(glb)
    record = read_record((glb.parent / f"{glb.name}.json").read_bytes())
    named = record.model_copy(update={"glb": record.glb.model_copy(update={"file": "k.glb"})})
    (linked / "k.glb.json").write_bytes(render(named))
    with pytest.raises(StartupRefusedError, match="the kit model's file is a link"):
        kit.load(str(linked / "k.glb"), held_out=(), answer_keys=(), harness=None)


def test_a_kit_file_with_a_second_name_on_disk_is_refused(tmp_path: Path) -> None:
    glb = plant_kit(tmp_path / "kit")
    os.link(glb, tmp_path / "second-name.glb")
    with pytest.raises(StartupRefusedError, match="hard link"):
        kit.load(str(glb), held_out=(), answer_keys=(), harness=None)


def test_a_kit_model_that_is_not_there_turns_the_kit_off_with_a_warning(tmp_path: Path) -> None:
    gone = tmp_path / "no-such-folder" / "kit.glb"
    with pytest.raises(kit.KitAbsentError, match="folder"):
        kit.load(str(gone), held_out=(), answer_keys=(), harness=None)
    loaded, warning = kit.load_or_none(str(gone), held_out=(), answer_keys=(), harness=None)
    assert loaded is None
    assert warning is not None and "folder" in warning and "root" not in warning
    (tmp_path / "empty").mkdir()
    loaded, warning = kit.load_or_none(
        str(tmp_path / "empty" / "kit.glb"), held_out=(), answer_keys=(), harness=None
    )
    assert loaded is None and warning is not None and "holds no kit.glb" in warning
    assert kit.load_or_none(None, held_out=(), answer_keys=(), harness=None) == (None, None)
    # One that is there and fails a check still refuses the start.
    bad = plant_kit(tmp_path / "bad")
    bad.write_bytes(glb_bytes(binary=b"\3" * 36))
    with pytest.raises(StartupRefusedError, match="not the bytes"):
        kit.load_or_none(str(bad), held_out=(), answer_keys=(), harness=None)
