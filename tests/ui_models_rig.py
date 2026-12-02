"""3D views planted the way the converter writes them, for the converter's and the UI's tests.

A GLB file is made here by hand (:func:`glb_bytes`): a 12-byte header, a JSON chunk and a binary
chunk, as glTF 2.0 lays one out. :func:`stand_in` is a kernel that writes such a file where the
converter's script would, and answers as the script answers, so the converter runs whole with
no CAD kernel: what it holds the file to, where it writes and what its record says are the
converter's own. :func:`plant_model` puts a STEP file in a run's drawings folder and converts it
that way; :func:`plant_kit` does the same for a kit's model kept outside any run.

For the browser, a real model: the committed plate's STEP file with PMI, converted once by the
real kernel into ``unit/models3d/plate_model`` (its GLB file and record, committed beside each
other). :func:`model_runs` plants it in the run whose drawing the browser tests read as made,
and makes a kit's model of the same bytes beside the runs, for a server started with it.
"""

from __future__ import annotations

import json
import shutil
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any

from physgate.build.models3d.convert import Line, convert_step
from physgate.build.models3d.record import Source, read_record, render

#: A STEP file's bytes: the converter reads them only to hash them; the stand-in never parses them.
STEP = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
HERE = Path(__file__).resolve().parent
#: The plate's model, made by the real kernel from the committed plate's STEP file with PMI.
PLATE_MODEL = HERE / "unit" / "models3d" / "plate_model"
PLATE_STEP = HERE / "unit" / "drawings" / "pmi_files" / "plate.pmi.step"
#: The run whose drawing the browser tests read as made, and the kit's file beside the runs.
E2E_MODEL_RUN = "drive-off"
E2E_KIT = "plate-kit.glb"
#: The kit's published model, as a record names it.
KIT_SOURCE = Source(
    title="3D model of the assembled Balboa Balancing Robot",
    url="https://www.pololu.com/file/0J1309/balboa-balancing-robot-kit.step",
)


def _padded(data: bytes, pad: bytes) -> bytes:
    return data + pad * (-len(data) % 4)


def glb_bytes(scene: dict[str, Any] | None = None, binary: bytes = b"\0" * 36) -> bytes:
    """A GLB file of ``scene`` (by default one triangle, painted, named ``bracket``)."""
    held = scene if scene is not None else default_scene(len(binary))
    chunk = _padded(json.dumps(held, sort_keys=True).encode(), b" ")
    body = _padded(binary, b"\0")
    total = 12 + 8 + len(chunk) + (8 + len(body) if body else 0)
    out = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(chunk), 0x4E4F534A)
    out += chunk
    if body:
        out += struct.pack("<II", len(body), 0x004E4942) + body
    return out


def default_scene(binary: int) -> dict[str, Any]:
    """One mesh of one triangle, placed by one node, its material a known colour."""
    return {
        "asset": {"version": "2.0", "generator": "a test's hand"},
        "buffers": [{"byteLength": binary}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": binary}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 0, "componentType": 5125, "count": 3, "type": "SCALAR"},
        ],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1.0, 0.0, 0.0, 1.0]}}],
        "meshes": [
            {
                "name": "bracket",
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
            }
        ],
        "nodes": [{"mesh": 0, "name": "bracket"}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }


def stand_in(
    data: bytes = b"", *, kept: float | None = 0.02, calls: list[tuple[str, ...]] | None = None
) -> Callable[..., Any]:
    """A kernel that writes ``data`` (a default GLB file) where the script is told to write."""
    made = data or glb_bytes()

    def run(_tree: Path, _script: str, marker: str, *arguments: str, timeout_s: float) -> Any:  # noqa: ANN401 - JSON
        assert marker == "MODEL-3D"
        assert timeout_s > 0
        if calls is not None:
            calls.append(arguments)
        Path(arguments[1]).write_bytes(made)
        tried = [] if kept == 0.02 else [0.02]
        return {
            "kept": kept,
            "tried": tried,
            "bytes": len(made),
            "libraries": {"cadquery-ocp-novtk": "a test's"},
        }

    return run


def plant_model(run_dir: Path, part: str = "plate", *, data: bytes = b"") -> Line:
    """A STEP file in the part's drawings folder, converted beside it with the stand-in kernel."""
    folder = run_dir / "drawings" / part
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{part}.pmi.step").write_bytes(STEP)
    line = convert_step(
        Path("/nowhere"),
        folder / f"{part}.pmi.step",
        within=run_dir / "drawings",
        runner=stand_in(data),
    )
    assert line.change == "made", line
    return line


def plant_kit(folder: Path, *, data: bytes = b"") -> Path:
    """The kit's model in ``folder``, converted with its published source named; its GLB file."""
    folder.mkdir(parents=True, exist_ok=True)
    step = folder / "balboa-balancing-robot-kit.step"
    step.write_bytes(STEP)
    line = convert_step(Path("/nowhere"), step, source=KIT_SOURCE, runner=stand_in(data))
    assert line.change == "made", line
    return folder / "balboa-balancing-robot-kit.glb"


def plant_plate_model(run_dir: Path, part: str = "plate") -> Path:
    """The plate's real model and its STEP file, in the part's drawings folder."""
    folder = run_dir / "drawings" / part
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PLATE_STEP, folder / PLATE_STEP.name)
    for name in ("plate.pmi.glb", "plate.pmi.glb.json"):
        shutil.copyfile(PLATE_MODEL / name, folder / name)
    return folder


def plate_kit(folder: Path) -> Path:
    """A kit's model of the plate's bytes in ``folder``, its record naming a published source."""
    folder.mkdir(parents=True, exist_ok=True)
    record = read_record((PLATE_MODEL / "plate.pmi.glb.json").read_bytes())
    glb = folder / E2E_KIT
    shutil.copyfile(PLATE_MODEL / "plate.pmi.glb", glb)
    named = record.model_copy(
        update={"glb": record.glb.model_copy(update={"file": E2E_KIT}), "source": KIT_SOURCE}
    )
    (folder / f"{E2E_KIT}.json").write_bytes(render(named))
    return glb


def model_runs(runs: Path, out: Path) -> Path:
    """The plate's model in the run the browser reads as made; a kit's model beside the runs."""
    plant_plate_model(runs / E2E_MODEL_RUN)
    return plate_kit(out / "kit")
