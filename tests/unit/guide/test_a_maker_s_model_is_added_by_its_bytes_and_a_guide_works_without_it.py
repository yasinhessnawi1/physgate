"""The makers' 3D models: added from files a person has, recognised by bytes, never required.

The converter runs whole over the model rig's stand-in kernel, so what is held here is the
command's own: which files it takes, where it puts them, and what the guide then shows.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from ui_guide_rig import MAKER_STEP, plant_guide
from ui_models_rig import glb_bytes, stand_in

from physgate.build.drawings.kernel import KernelError
from physgate.build.guide.components import RefusedError, add, main, merged, missing, reader
from physgate.build.guide.folder import Loaded, load

TREE = Path("/nowhere")


def _loaded(folder: Path) -> Loaded:
    loaded = load(reader(folder), merged(folder))
    assert loaded is not None
    return loaded


def _given(tmp_path: Path, data: bytes = MAKER_STEP) -> Path:
    path = tmp_path / "downloaded as anything.stp"
    path.write_bytes(data)
    return path


def test_a_file_the_guide_names_is_added_and_then_shown(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path / "run")
    assert [maker.file for maker in missing(folder)] == ["sensor.step"]
    assert "sensor" not in _loaded(folder).models
    ((name, made, _),) = add(TREE, folder, [_given(tmp_path)], runner=stand_in())
    assert (name, made) == ("sensor.step", True)
    assert sorted(p.name for p in (folder / "components").iterdir()) == [
        "sensor.glb",
        "sensor.glb.json",
        "sensor.step",
    ]
    assert missing(folder) == []
    assert _loaded(folder).models["sensor"] == glb_bytes()
    record = json.loads((folder / "components" / "sensor.glb.json").read_text())
    assert record["source"]["title"] == "Sensor 3D model"


def test_a_file_the_guide_does_not_name_is_copied_nowhere(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path / "run")
    ((name, made, why),) = add(
        TREE, folder, [_given(tmp_path, MAKER_STEP + b"/* another */")], runner=stand_in()
    )
    assert (name, made) == ("downloaded as anything.stp", False)
    assert why == "the guide names no file with these bytes"
    assert not (folder / "components").exists()


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("sensor.step", "it is not the maker's file the guide names"),
        ("sensor.glb", "its GLB file is not the one its record names"),
    ],
)
def test_a_model_that_is_there_and_is_not_the_named_one_refuses_the_guide(
    name: str, words: str, tmp_path: Path
) -> None:
    folder = plant_guide(tmp_path / "run")
    add(TREE, folder, [_given(tmp_path)], runner=stand_in())
    path = folder / "components" / name
    path.write_bytes(path.read_bytes() + b"x")
    loaded = _loaded(folder)
    assert loaded.guide is None
    assert loaded.checked.reasons == (f"the maker's model of sensor: {words}",)


def test_a_file_nothing_could_be_made_from_is_still_said_to_be_missing(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path / "run")

    def broken(*_: object, **__: object) -> dict[str, object]:
        msg = "the kernel fell over"
        raise KernelError(msg)

    ((name, made, why),) = add(TREE, folder, [_given(tmp_path)], runner=broken)
    assert (name, made) == ("sensor.step", False)
    assert "the kernel fell over" in why
    assert list((folder / "components").iterdir()) == []
    assert [maker.file for maker in missing(folder)] == ["sensor.step"]


def test_a_maker_s_file_without_its_model_is_still_said_to_be_missing(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path / "run")
    (folder / "components").mkdir(exist_ok=True)
    (folder / "components" / "sensor.step").write_bytes(b"left by a try that was cut off")
    assert [maker.file for maker in missing(folder)] == ["sensor.step"]


def test_a_failed_second_try_takes_nothing_from_the_first(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path / "run")
    add(TREE, folder, [_given(tmp_path)], runner=stand_in())
    (folder / "components" / "sensor.step").unlink()
    assert [maker.file for maker in missing(folder)] == ["sensor.step"]
    add(TREE, folder, [_given(tmp_path)], runner=stand_in())
    assert missing(folder) == []


def test_a_components_folder_that_is_a_link_is_refused(tmp_path: Path) -> None:
    folder = plant_guide(tmp_path / "run")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (folder / "components").symlink_to(elsewhere)
    with pytest.raises(RefusedError, match="link"):
        add(TREE, folder, [_given(tmp_path)], runner=stand_in())
    assert list(elsewhere.iterdir()) == []


def test_the_command_lists_what_is_not_there_and_where_it_is_published(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PHYSGATE_TOOL_ENVIRONMENT", raising=False)
    plant_guide(tmp_path / "run")
    assert main(["components", str(tmp_path / "run")]) == 0
    assert "not there: sensor.step: Sensor 3D model, https://maker.example/part" in (
        capsys.readouterr().out
    )
    assert main(["components", str(tmp_path / "run"), str(_given(tmp_path))]) == 2
