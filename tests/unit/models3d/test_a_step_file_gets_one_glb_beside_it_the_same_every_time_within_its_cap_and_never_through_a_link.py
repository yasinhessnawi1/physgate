"""A STEP file gets one GLB file beside it: the same every time, capped, never through a link.

Beside it, with its record; never outside the STEP file's folder.

The converter runs whole over a stand-in kernel that writes a GLB file where the kernel's script
would (``ui_models_rig.stand_in``), so what is held here is the converter's own: where it writes,
what it holds the kernel's file to, what its record names, and what it refuses. The kernel's
script itself is run on a real tool environment by the integration row beside this.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from ui_models_rig import PLATE_MODEL, PLATE_STEP, STEP, glb_bytes, stand_in

from physgate.build.drawings.kernel import KernelError
from physgate.build.models3d import convert
from physgate.build.models3d.convert import convert_run, convert_step, exit_status, main
from physgate.build.models3d.glb import GlbError, read_glb
from physgate.build.models3d.record import read_record

TREE = Path("/nowhere")


def _run(tmp_path: Path, *parts: str) -> Path:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text("{}\n")
    for part in parts:
        folder = run_dir / "drawings" / part
        folder.mkdir(parents=True)
        (folder / f"{part}.pmi.step").write_bytes(STEP)
        (folder / f"{part}.drawing.json").write_text('{"kind": "drawing"}\n')
    return run_dir


def _files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def test_a_step_file_gets_its_glb_and_record_beside_it_and_nothing_else_changes(
    tmp_path: Path,
) -> None:
    run_dir = _run(tmp_path, "bracket")
    folder = run_dir / "drawings" / "bracket"
    before = _files(folder)
    outcome = convert_run(TREE, run_dir, runner=stand_in())
    assert [(line.part, line.step, line.change, line.glb) for line in outcome.lines] == [
        ("bracket", "bracket.pmi.step", "made", "bracket.pmi.glb")
    ]
    assert exit_status(outcome) == 0
    after = _files(folder)
    # The drawing's own files are the same bytes; two files are added, and no hidden one is left.
    assert {k: v for k, v in after.items() if k in before} == before
    assert sorted(set(after) - set(before)) == ["bracket.pmi.glb", "bracket.pmi.glb.json"]
    record = read_record(after["bracket.pmi.glb.json"])
    assert record.step.sha256 == hashlib.sha256(STEP).hexdigest()
    assert record.step.size.value == len(STEP)
    assert record.glb.sha256 == hashlib.sha256(after["bracket.pmi.glb"]).hexdigest()
    assert [(p.name, p.colours, p.instances) for p in record.parts] == [
        ("bracket", ("#ff0000",), 1)
    ]
    assert record.triangles.value == 1
    assert record.tessellation.linear_deflection.value == 0.02
    assert sorted(os.listdir(run_dir)) == ["drawings", "run.json"]


def test_the_same_step_file_gives_the_same_bytes_and_is_not_made_again(tmp_path: Path) -> None:
    first, second = _run(tmp_path / "a", "bracket"), _run(tmp_path / "b", "bracket")
    calls: list[tuple[str, ...]] = []
    for run_dir in (first, second):
        convert_run(TREE, run_dir, runner=stand_in(calls=calls))
    assert _files(first / "drawings" / "bracket") == _files(second / "drawings" / "bracket")
    # The kernel is told the same deflections and the same cap each time, and one thread's mesh.
    assert [c[2:] for c in calls] == [c[2:] for c in calls[:1]] * 2
    assert json.loads(calls[0][2]) == list(convert.LADDER_MM)
    assert "SetParallel(False)" in convert.SCRIPT
    assert "BRepMesh_IncrementalMesh(shape, float(linear), False, angular, False)" in convert.SCRIPT
    again = convert_run(TREE, first, runner=stand_in(calls=calls))
    assert [line.change for line in again.lines] == ["unchanged"]
    assert len(calls) == 2


def test_a_changed_step_file_is_made_again(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, "bracket")
    convert_run(TREE, run_dir, runner=stand_in())
    (run_dir / "drawings" / "bracket" / "bracket.pmi.step").write_bytes(STEP + b"/* again */\n")
    again = convert_run(TREE, run_dir, runner=stand_in())
    assert [line.change for line in again.lines] == ["made"]


def test_a_model_over_its_cap_at_the_coarsest_deflection_is_refused_and_nothing_is_left(
    tmp_path: Path,
) -> None:
    run_dir = _run(tmp_path, "bracket")
    folder = run_dir / "drawings" / "bracket"
    before = _files(folder)
    outcome = convert_run(TREE, run_dir, runner=stand_in(kept=None))
    (line,) = outcome.lines
    assert line.change == "not made"
    assert "over its cap" in (line.reason or "")
    assert _files(folder) == before
    assert exit_status(outcome) == 1


def test_a_file_the_kernel_wrote_over_the_cap_is_refused_even_when_it_says_it_kept_one(
    tmp_path: Path,
) -> None:
    run_dir = _run(tmp_path, "bracket")
    big = glb_bytes(binary=b"\0" * 4096)
    outcome = convert_run(TREE, run_dir, cap=1024, runner=stand_in(big))
    (line,) = outcome.lines
    assert line.change == "not made"
    assert "over its cap of 1024 bytes" in (line.reason or "")
    assert sorted(p.name for p in (run_dir / "drawings" / "bracket").iterdir()) == [
        "bracket.drawing.json",
        "bracket.pmi.step",
    ]


def test_a_file_the_kernel_wrote_that_reaches_outside_itself_is_refused(tmp_path: Path) -> None:
    """A buffer named by an address would make the viewer fetch it: the file is not kept."""
    run_dir = _run(tmp_path, "bracket")
    scene = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": 36, "uri": "https://example.org/mesh.bin"}],
    }
    outcome = convert_run(TREE, run_dir, runner=stand_in(glb_bytes(scene)))
    (line,) = outcome.lines
    assert line.change == "not made"
    assert "named by an address" in (line.reason or "")
    assert not (run_dir / "drawings" / "bracket" / "bracket.pmi.glb").exists()


@pytest.mark.parametrize(
    ("scene", "why"),
    [
        (
            {"asset": {"version": "2.0"}, "extensionsRequired": ["KHR_draco_mesh_compression"]},
            "requires",
        ),
        ({"asset": {"version": "2.0"}, "images": [{"bufferView": 0}]}, "holds images"),
        ({"asset": {"version": "1.0"}}, "glTF 2.0"),
    ],
)
def test_the_glb_reader_refuses_what_a_viewer_would_fetch_or_decode(
    scene: dict[str, object], why: str
) -> None:
    with pytest.raises(GlbError, match=why):
        read_glb(glb_bytes(scene))
    with pytest.raises(GlbError, match="does not start"):
        read_glb(b"GLTF" + glb_bytes()[4:])
    with pytest.raises(GlbError, match="header says"):
        read_glb(glb_bytes() + b"\0\0\0\0")


def test_a_step_file_that_is_a_link_is_refused_and_not_followed(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, "bracket")
    outside = tmp_path / "outside.step"
    outside.write_bytes(STEP)
    step = run_dir / "drawings" / "bracket" / "bracket.pmi.step"
    step.unlink()
    step.symlink_to(outside)
    calls: list[tuple[str, ...]] = []
    (line,) = convert_run(TREE, run_dir, runner=stand_in(calls=calls)).lines
    assert line.change == "not made"
    assert "is a link" in (line.reason or "")
    assert calls == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["outside.step", "run"]


def test_a_part_folder_that_is_a_link_is_not_entered(tmp_path: Path) -> None:
    run_dir = _run(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "x.step").write_bytes(STEP)
    (run_dir / "drawings").mkdir()
    (run_dir / "drawings" / "bracket").symlink_to(elsewhere)
    outcome = convert_run(TREE, run_dir, runner=stand_in())
    assert outcome.lines == ()
    assert exit_status(outcome) == 1
    assert sorted(p.name for p in elsewhere.iterdir()) == ["x.step"]


def test_a_step_file_outside_the_drawings_folder_is_refused(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, "bracket")
    stray = run_dir / "stray"
    stray.mkdir()
    (stray / "x.step").write_bytes(STEP)
    line = convert_step(TREE, stray / "x.step", within=run_dir / "drawings", runner=stand_in())
    assert line.change == "not made"
    assert "does not lie in a part's folder" in (line.reason or "")
    assert sorted(p.name for p in stray.iterdir()) == ["x.step"]


def test_a_glb_name_that_is_a_link_is_not_written_over(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, "bracket")
    target = tmp_path / "target"
    target.write_bytes(b"kept")
    (run_dir / "drawings" / "bracket" / "bracket.pmi.glb").symlink_to(target)
    (line,) = convert_run(TREE, run_dir, runner=stand_in()).lines
    assert line.change == "not made"
    assert target.read_bytes() == b"kept"


def test_the_superseded_drawings_are_not_converted(tmp_path: Path) -> None:
    run_dir = _run(tmp_path, "bracket")
    older = run_dir / "drawings" / "_superseded" / "bracket.1a2b3c"
    older.mkdir(parents=True)
    (older / "bracket.pmi.step").write_bytes(STEP)
    outcome = convert_run(TREE, run_dir, runner=stand_in())
    assert [line.part for line in outcome.lines] == ["bracket"]
    assert sorted(p.name for p in older.iterdir()) == ["bracket.pmi.step"]


def test_the_command_refuses_what_is_not_a_run_and_says_its_lines_as_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = tmp_path / "env"
    (tree / "venv" / "bin").mkdir(parents=True)
    (tree / "venv" / "bin" / "python").write_text("")
    (tree / "helpers").mkdir()
    (tree / "helpers" / "geometry.py").write_text("")
    (tree / "provisioned.json").write_text("{}")
    not_a_run = tmp_path / "plain"
    not_a_run.mkdir()
    assert main([str(not_a_run), "--tool-environment", str(tree)]) == 2
    assert "not a run's directory" in capsys.readouterr().err
    assert main([str(not_a_run)]) == 2
    run_dir = _run(tmp_path, "bracket")
    monkeypatch.setattr(convert, "run_script", stand_in())
    monkeypatch.setattr(
        convert,
        "convert_run",
        lambda tree, run, cap: convert_run(tree, run, cap=cap, runner=stand_in()),
    )
    assert main([str(run_dir), "--tool-environment", str(tree), "--json"]) == 0
    told = json.loads(capsys.readouterr().out)
    assert told["models"][0]["glb"] == "bracket.pmi.glb"
    assert told["models"][0]["size"]["unit"] == "byte"
    assert main([str(run_dir), "--tool-environment", str(tree), "--cap-bytes", "0"]) == 2


def test_the_committed_plate_model_is_its_record_s_bytes_of_the_committed_step_file() -> None:
    """The browser tests' real model: made once by the kernel, and held here to its record."""
    record = read_record((PLATE_MODEL / "plate.pmi.glb.json").read_bytes())
    glb = (PLATE_MODEL / "plate.pmi.glb").read_bytes()
    assert record.glb.sha256 == hashlib.sha256(glb).hexdigest()
    assert record.step.file == PLATE_STEP.name
    assert record.step.sha256 == hashlib.sha256(PLATE_STEP.read_bytes()).hexdigest()
    facts = read_glb(glb)
    assert facts.triangles == record.triangles.value > 100
    assert [p.name for p in facts.parts] == [p.name for p in record.parts] == ["plate"]


def test_the_kernel_is_held_to_a_sized_ladder_five_minutes_and_a_memory_limit(
    tmp_path: Path,
) -> None:
    """A STEP file can cost the kernel time and memory: each is bounded, the mesh by its size."""
    run_dir = _run(tmp_path, "bracket")
    seen: list[float] = []
    calls: list[tuple[str, ...]] = []
    made = stand_in(calls=calls)

    def timed(*arguments: object, timeout_s: float) -> object:
        seen.append(timeout_s)
        return made(*arguments, timeout_s=timeout_s)

    convert_run(TREE, run_dir, runner=timed)
    assert seen == [convert.TIMEOUT_S] and convert.TIMEOUT_S <= 300
    (arguments,) = calls
    assert float(arguments[5]) == convert.RELATIVE_DEFLECTION > 0
    assert int(arguments[6]) == convert.MEMORY_LIMIT_BYTES
    # The script sizes each rung to the shapes' diagonal and sets the limit where it holds.
    assert "max(float(rung), round(diagonal * relative, 6))" in convert.SCRIPT
    assert "resource.setrlimit(resource.RLIMIT_AS, (memory, memory))" in convert.SCRIPT


@pytest.mark.parametrize(
    "name",
    ["Micro Motor 50-1.step", "motor(1).step", "-motor.step", "m\u00f8tor.step", "motor\n.step"],
)
def test_a_step_file_whose_name_the_record_cannot_hold_is_refused_before_the_kernel_runs(
    tmp_path: Path, name: str
) -> None:
    folder = Path(os.path.realpath(tmp_path)) / "kit"
    folder.mkdir()
    (folder / name).write_bytes(STEP)
    calls: list[object] = []

    def kernel(*arguments: object, timeout_s: float) -> object:
        calls.append((arguments, timeout_s))
        raise KernelError("the kernel ran")

    line = convert_step(TREE, folder / name, runner=kernel)
    assert (line.change, line.glb, calls) == ("not made", None, [])
    assert "is not a plain name" in (line.reason or "")
    assert "\n" not in (line.reason or "")
    assert [one.name for one in folder.iterdir()] == [name]


def test_a_published_model_with_a_plain_name_is_made_as_it_was(tmp_path: Path) -> None:
    folder = Path(os.path.realpath(tmp_path)) / "kit"
    folder.mkdir()
    (folder / "Micro_Motor.50-1.STEP").write_bytes(STEP)
    line = convert_step(TREE, folder / "Micro_Motor.50-1.STEP", runner=stand_in())
    assert (line.change, line.glb) == ("made", "Micro_Motor.50-1.glb")
