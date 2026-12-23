"""The build guide's routes: none, refused with its reasons, or shown; its files by sha256 alone."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from ui_guide_rig import (
    FILES,
    MAKER_STEP,
    known_first,
    pieces,
    plant_first_guide,
    plant_guide,
    plant_new_guide,
    unfinished_guide_data,
)
from ui_models_rig import glb_bytes, stand_in
from ui_rig import context_over, fake_ui, serving, write_run

from physgate.build.guide import check
from physgate.build.guide.components import add
from physgate.ui.routes import Context
from physgate.ui.table import ROUTES

RUN = "run-stand"
BASE = f"/api/runs/0/{RUN}/build-guide"


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Path]:
    root = tmp_path / "root"
    write_run(root / RUN, "r-1")
    return {"root": root, "run": root / RUN, "ui": fake_ui(tmp_path / "checkout")}


def _context(world: dict[str, Path]) -> Context:
    return context_over(world["root"], ui_root=world["ui"])


def _ask(world: dict[str, Path], *targets: str) -> list[tuple[int, dict[str, str], bytes]]:
    with serving(_context(world)) as live:
        return [live.request("GET", target) for target in targets]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


PLATE = _sha(FILES["parts/plate.glb"][0])
PROGRAM = _sha(FILES["programs/check.ino"][0])


def test_the_table_reads_a_guide_in_three_routes() -> None:
    run = "/api/runs/{root:index}/{name:name}/build-guide"
    found = [(r.method, r.pattern, r.kind, r.own_page_only) for r in ROUTES if run in r.pattern]
    assert found == [
        ("GET", run, "read", False),
        ("GET", f"{run}/shapes/{{file:guide_sha256}}", "read", False),
        ("GET", f"{run}/files/{{file:guide_sha256}}", "read", True),
    ]


def test_a_run_without_a_guide_says_so(world: dict[str, Path]) -> None:
    ((status, _, body), model) = _ask(world, BASE, f"{BASE}/shapes/{PLATE}")
    assert (status, json.loads(body)) == (200, {"state": "none"})
    assert model[0] == 404


def test_a_guide_that_passes_is_served_with_its_models_and_files(world: dict[str, Path]) -> None:
    plant_guide(world["run"])
    answer, shape, program, as_file = _ask(
        world,
        BASE,
        f"{BASE}/shapes/{PLATE}",
        f"{BASE}/files/{PROGRAM}",
        f"{BASE}/shapes/{PROGRAM}",
    )
    told = json.loads(answer[2])
    assert told["state"] == "shown"
    assert told["models"] == {"plate": {"sha256": PLATE}}
    assert told["guide"]["title"] == "Build a small stand"
    assert str(world["root"]).encode() not in answer[2]
    assert (shape[0], shape[1]["content-type"]) == (200, "model/gltf-binary")
    assert shape[2] == FILES["parts/plate.glb"][0]
    assert program[0] == 200
    assert program[1]["content-disposition"] == 'attachment; filename="check.ino"'
    assert program[2] == FILES["programs/check.ino"][0]
    # A program is no 3D model, whatever address it is asked for at.
    assert as_file[0] == 404


def test_a_maker_s_model_a_person_added_is_served_as_that_part(
    world: dict[str, Path], tmp_path: Path
) -> None:
    folder = plant_guide(world["run"])
    given = tmp_path / "sensor-download.step"
    given.write_bytes(MAKER_STEP)
    add(Path("/nowhere"), folder, [given], runner=stand_in())
    answer, shape = _ask(world, BASE, f"{BASE}/shapes/{_sha(glb_bytes())}")
    assert json.loads(answer[2])["models"]["sensor"] == {"sha256": _sha(glb_bytes())}
    assert (shape[0], shape[2]) == (200, glb_bytes())


def _miscounted(guide: dict[str, Any]) -> None:
    guide["parts"][1]["count"] = pieces(5)


def test_a_guide_that_fails_a_rule_is_refused_and_serves_none_of_its_files(
    world: dict[str, Path],
) -> None:
    plant_guide(world["run"], _miscounted)
    answer, shape, program = _ask(world, BASE, f"{BASE}/shapes/{PLATE}", f"{BASE}/files/{PROGRAM}")
    told = json.loads(answer[2])
    assert set(told) == {"state", "reasons"}
    assert told["state"] == "refused"
    assert "the parts list says 5 of screw, and 2 are placed" in told["reasons"]
    assert (shape[0], program[0]) == (404, 404)


def test_a_file_changed_after_a_pass_is_refused_at_the_next_request(
    world: dict[str, Path],
) -> None:
    folder = plant_guide(world["run"])
    with serving(_context(world)) as live:
        assert json.loads(live.request("GET", BASE)[2])["state"] == "shown"
        (folder / "programs" / "check.ino").write_bytes(b"// another\n")
        told = json.loads(live.request("GET", BASE)[2])
        assert told["state"] == "refused"
        assert live.request("GET", f"{BASE}/files/{PROGRAM}")[0] == 404


@pytest.mark.parametrize("linked", ["build_guide", "build_guide/guide.json", "build_guide/print"])
def test_a_link_in_the_guide_s_folder_is_not_followed(linked: str, world: dict[str, Path]) -> None:
    """Even to a file of the same run, which the allowlist alone would pass."""
    plant_guide(world["run"])
    there, kept = world["run"] / linked, world["run"] / "kept"
    there.rename(kept)
    there.symlink_to(kept)
    ((_, _, body),) = _ask(world, BASE)
    told = json.loads(body)
    assert told["state"] == "refused"
    assert "link" in told["reasons"][0]


def test_a_file_is_answered_to_this_server_s_own_page_only(world: dict[str, Path]) -> None:
    plant_guide(world["run"])
    with serving(_context(world)) as live:
        answer = live.request(
            "GET", f"{BASE}/files/{PROGRAM}", headers={"Sec-Fetch-Site": "cross-site"}
        )
    assert answer[0] == 403


@pytest.mark.parametrize(
    ("kept", "plant"),
    [
        ("build-guide.json", plant_first_guide),
        ("build-guide-new.json", plant_new_guide),
        ("build-guide-unfinished.json", lambda run: plant_new_guide(run, unfinished_guide_data())),
    ],
)
def test_the_page_s_own_tests_read_the_answer_this_route_gives(
    kept: str,
    plant: Callable[[Path], Path],
    world: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An old guide, a new one, and one of a run that did not finish."""
    monkeypatch.setattr(check, "FIRST_GUIDES", known_first(plant(world["run"])))
    ((_, _, body),) = _ask(world, BASE)
    served = Path(__file__).resolve().parents[3] / "ui" / "src" / "api" / "served" / kept
    assert json.loads(body)["state"] == "shown"
    assert json.loads(body) == json.loads(served.read_text(encoding="utf-8"))
