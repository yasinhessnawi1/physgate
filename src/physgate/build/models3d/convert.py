"""``python -m physgate.build.models3d``: a GLB file beside each STEP file, for a 3D view.

**What is converted.** Given a finished run's directory: every STEP file (``*.step`` or ``*.stp``)
directly in a part's folder of the run's ``drawings`` folder, the files the drawing run wrote
(``drawings/<part>/<part>.pmi.step``). The older drawings kept under ``_superseded`` are not. Given
``--step FILE`` instead: that one file, as for a kit's published model kept outside any run.

**Where it is written, and nothing else.** ``<name>.glb`` beside ``<name>.step``, and its record
``<name>.glb.json`` (:mod:`.record`) after it: inside the STEP file's own folder and nowhere else.
A STEP file that is a link, or whose folder is reached through one, is refused and never followed;
so is a part folder outside the run's drawings folder, and a GLB or record name that is a link.
Each file is written under a hidden name of its own in the folder and renamed into place, so the
folder never holds half a file; the record goes last, so a process stopped between the two leaves
a record that names other bytes, which the screen says. Nothing is written into a drawing's record,
its sheet, the drawings index, a module or any record of the run: a drawing's release is bound to
its record's bytes, and none of those bytes change.

**Made by the CAD kernel, the same bytes every time.** The STEP file is read with its names and
colours by the provisioned tool environment's own kernel (:mod:`physgate.build.drawings.kernel`,
the one way this package starts a process), meshed one shape at a time on one thread at a fixed
deflection, and written as binary glTF in metres, Y up, as glTF has it. The same STEP file gives
the same GLB bytes. A mesh over the cap is made again coarser, down a fixed ladder of deflections
whose every rung is at least a ten-thousandth of the shapes' bounding-box diagonal, so a part metres
across is never meshed as finely as a bracket; one still over the cap at the coarsest is refused,
with its size. The kernel's process is killed after :data:`TIMEOUT_S` and, on Linux, held to
:data:`MEMORY_LIMIT_BYTES`. The result is then held to what the screen may be handed
(:func:`.glb.read_glb`): self-contained, no image, no required extension.

**After the run is over.** Refused while a command is driving the run (it holds the run
directory's lock), as the drawings and the schematic pictures are.

Exit status: 0 every STEP file has its GLB file, 1 one was not made or there was none to make, 2
refused. A view made after the run, not something the run produced.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from physgate.build.drawings.kernel import (
    ENVIRONMENT_VARIABLE,
    KernelError,
    interpreter_and_helpers,
    run_script,
)
from physgate.build.drawings.stale import RunError, part_folders
from physgate.build.models3d.glb import MAX_GLB_BYTES, GlbError, read_glb
from physgate.build.models3d.record import (
    GLB_SUFFIX,
    KIND,
    MAX_STEP_BYTES,
    PLAIN_NAME,
    RECORD_SUFFIX,
    SCHEMA,
    SHOWN,
    Bytes,
    Count,
    FileEntry,
    Millimetres,
    ModelRecord,
    ModelRecordError,
    PartLine,
    Radians,
    Source,
    Tessellation,
    read_record,
    render,
)
from physgate.build.schematics.run import driven

#: The folder of a run its drawings lie in, one folder per part.
DRAWINGS = "drawings"
#: What makes a directory a run's.
RUN_CONFIG = "run.json"
#: The suffixes of a STEP file, in any letter case.
STEP_SUFFIXES = (".step", ".stp")
#: The linear deflections tried in turn, finest first, in millimetres: the first whose file is
#: within the cap is kept. A fine one for a bracket, a coarse one for a whole robot.
LADDER_MM = (0.02, 0.1, 0.5, 2.0)
#: Each rung is at least this part of the shapes' bounding-box diagonal, so the first mesh is
#: sized to the part: a bracket or a robot keeps the rungs above (their diagonal is under 200 mm),
#: and a shape metres across starts coarse, rather than meshing to a fiftieth of a millimetre a
#: surface whose triangles grow with its area (a 10 m sphere passed 750 MB and two minutes).
RELATIVE_DEFLECTION = 1e-4
#: The angular deflection, in radians.
ANGULAR_RAD = 0.35
#: How long one conversion may take, in seconds: the kernel's process is killed past it.
TIMEOUT_S = 300.0
#: The most memory the kernel's process may map, where the platform holds a process to it
#: (Linux; macOS does not enforce the limit, so there the sized ladder is the bound).
MEMORY_LIMIT_BYTES = 4 * 1024 * 1024 * 1024
#: The line the kernel's script answers on.
MARKER = "MODEL-3D"

EXIT_MADE = 0
EXIT_NOT_ALL = 1
EXIT_REFUSED = 2

#: The script the kernel runs: ``sys.argv`` is the helpers' directory, the STEP file, the GLB
#: file to write, the ladder as JSON, the angular deflection, the cap in bytes, the part of the
#: diagonal a rung is at least, and the memory limit in bytes.
SCRIPT = """
import json, os, sys
os.nice(10)
sys.path.insert(0, sys.argv[1])
step, out, ladder = sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
angular, cap = float(sys.argv[5]), int(sys.argv[6])
relative, memory = float(sys.argv[7]), int(sys.argv[8])
if sys.platform.startswith("linux"):
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
import geometry
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.collections import IndexedDataMap_TCollection_AsciiString_TCollection_AsciiString as Meta
from OCP.collections import Sequence_TDF_Label
from OCP.IFSelect import IFSelect_RetDone
from OCP.Message import Message_ProgressRange
from OCP.RWGltf import RWGltf_CafWriter
from OCP.RWMesh import RWMesh_CoordinateSystem
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool

doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
XCAFApp_Application.GetApplication_s().NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
reader = STEPCAFControl_Reader()
reader.SetColorMode(True)
reader.SetNameMode(True)
reader.SetLayerMode(False)
if reader.ReadFile(step) != IFSelect_RetDone or not reader.Transfer(doc):
    sys.exit("the STEP file could not be read by the kernel")
tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
labels = Sequence_TDF_Label()
tool.GetFreeShapes(labels)
shapes = [tool.GetShape_s(labels.Value(i)) for i in range(1, labels.Length() + 1)]
if not shapes:
    sys.exit("the STEP file holds no shape")
box = Bnd_Box()
for shape in shapes:
    BRepBndLib.Add_s(shape, box)
if box.IsVoid():
    sys.exit("the STEP file's shapes have no extent")
low, high = box.CornerMin(), box.CornerMax()
diagonal = low.Distance(high)
sized = []
for rung in ladder:
    linear = max(float(rung), round(diagonal * relative, 6))
    if linear not in sized:
        sized.append(linear)
ladder = sized
tried, kept, size = [], None, 0
for linear in ladder:
    for shape in shapes:
        BRepTools.Clean_s(shape)
        BRepMesh_IncrementalMesh(shape, float(linear), False, angular, False)
    writer = RWGltf_CafWriter(TCollection_AsciiString(out), True)
    writer.SetParallel(False)
    converter = writer.ChangeCoordinateSystemConverter()
    converter.SetInputLengthUnit(0.001)
    converter.SetInputCoordinateSystem(RWMesh_CoordinateSystem.RWMesh_CoordinateSystem_Zup)
    if not writer.Perform(doc, Meta(), Message_ProgressRange()):
        sys.exit("the kernel could not write the GLB file")
    size = os.path.getsize(out)
    if size <= cap:
        kept = linear
        break
    tried.append(linear)
told = {"kept": kept, "tried": tried, "bytes": size, "libraries": geometry.library_versions()}
print("MODEL-3D " + json.dumps(told, sort_keys=True))
"""

#: How a script is run on the kernel: :func:`physgate.build.drawings.kernel.run_script`, or a
#: stand-in a test hands in.
Runner = Callable[..., Any]
Change = Literal["made", "unchanged", "not made"]


class ModelError(RuntimeError):
    """One STEP file that is not converted: why, in words."""


class RefusedError(RuntimeError):
    """The whole call is refused: why, in words."""


@dataclass(frozen=True)
class Line:
    """What became of one STEP file."""

    part: str
    step: str
    change: Change
    glb: str | None
    size: int | None
    reason: str | None


@dataclass(frozen=True)
class Outcome:
    """What one call did: a line per STEP file, and whether the run's lock could be asked."""

    lines: tuple[Line, ...]
    lock_asked: bool


def _names(step: Path) -> tuple[str, str]:
    """The GLB file's and its record's names, from the STEP file's.

    Raises:
        ModelError: the file is not named as a STEP file.
    """
    lowered = step.name.lower()
    suffix = next((s for s in STEP_SUFFIXES if lowered.endswith(s)), None)
    stem = step.name[: -len(suffix)] if suffix is not None else ""
    if suffix is None or not stem or stem.startswith("."):
        msg = f"{step.name} is not named as a STEP file (.step or .stp)"
        raise ModelError(msg)
    return stem + GLB_SUFFIX, stem + RECORD_SUFFIX


def fenced(step: Path, within: Path | None = None) -> tuple[Path, str, str]:
    """The STEP file's folder and the names written there, once nothing leads out of it.

    ``within`` is the folder the STEP file's folder must lie directly in (a run's drawings
    folder), or ``None`` for a file given alone.

    Raises:
        ModelError: the file or its folder is a link, it is not a regular file, its folder is
            not its own real path or not directly in ``within``, a name is not one the record
            can hold, or a name to be written is a link or not a file.
    """
    step = step.absolute()
    folder = step.parent
    if os.path.islink(step):
        msg = f"{step.name} is a link, and a link is not followed"
        raise ModelError(msg)
    if folder.resolve() != folder:
        msg = f"the folder of {step.name} is reached through a link, and a link is not followed"
        raise ModelError(msg)
    if within is not None and folder.parent != within:
        msg = f"{step.name} does not lie in a part's folder of the drawings folder"
        raise ModelError(msg)
    if not step.is_file():
        msg = f"{step.name} is not a file"
        raise ModelError(msg)
    glb, record = _names(step)
    for name in (step.name, glb, record):
        if re.fullmatch(PLAIN_NAME, name) is None:
            msg = (
                f"{name!r} is not a plain name (letters, digits, '.', '_' and '-', at most 256, "
                "the first a letter, a digit or '_'), and the model's record holds no other: "
                "give the STEP file a plain name"
            )
            raise ModelError(msg)
    for name in (glb, record):
        target = folder / name
        if os.path.islink(target) or (target.exists() and not target.is_file()):
            msg = f"{name} beside it is a link or not a file, and is not written over"
            raise ModelError(msg)
    return folder, glb, record


def _digest(path: Path, most: int) -> tuple[str, int]:
    """The sha256 and size of the file at ``path``, read once and refused over ``most`` bytes."""
    digest, size = hashlib.sha256(), 0
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1 << 20):
                size += len(chunk)
                if size > most:
                    msg = f"{path.name} is over {most} bytes"
                    raise ModelError(msg)
                digest.update(chunk)
    except OSError as exc:
        msg = f"{path.name} cannot be read: {exc.strerror}"
        raise ModelError(msg) from None
    return digest.hexdigest(), size


def _read_bounded(path: Path, most: int) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(most + 1)
    if len(data) > most:
        msg = f"the GLB file is over its cap of {most} bytes at the coarsest deflection"
        raise ModelError(msg)
    return data


def _unchanged(
    folder: Path,
    names: tuple[str, str],
    step_sha256: str,
    cap: int,
    source: Source | None,
) -> ModelRecord | None:
    """The record already beside the STEP file, when it is of these bytes made the same way."""
    glb, record = (folder / name for name in names)
    try:
        held = read_record(record.read_bytes())
        found, _ = _digest(glb, MAX_GLB_BYTES)
    except (OSError, ModelRecordError, ModelError):
        return None
    same = (
        held.step.sha256 == step_sha256
        and held.glb.file == names[0]
        and held.glb.sha256 == found
        and held.cap.value == cap
        and held.source == source
        and held.tessellation.angular_deflection.value == ANGULAR_RAD
    )
    return held if same else None


def _place(folder: Path, name: str, data: bytes) -> None:
    """Write ``data`` as ``name`` in ``folder``: under a hidden name of its own, then renamed."""
    temporary = folder / f".{name}.{secrets.token_hex(6)}.tmp"
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(temporary, folder / name)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def _record_of(  # noqa: PLR0913 - each is one field the record is made of
    step: tuple[str, str, int],
    glb: tuple[str, bytes],
    told: dict[str, Any],
    cap: int,
    source: Source | None,
) -> ModelRecord:
    """The record of a GLB file just made, once its bytes are a file the screen may draw.

    Raises:
        ModelError: the kernel's answer is not one this script prints, or the bytes are not
            a self-contained GLB file.
    """
    try:
        facts = read_glb(glb[1])
    except GlbError as exc:
        msg = f"the kernel's GLB file is not one the screen may draw: {exc}"
        raise ModelError(msg) from None
    kept, tried, libraries = told.get("kept"), told.get("tried"), told.get("libraries")
    if not isinstance(kept, int | float) or not isinstance(tried, list):
        msg = "the kernel's script answered with no deflection"
        raise ModelError(msg)
    return ModelRecord.model_validate(
        {
            "kind": KIND,
            "schema": SCHEMA,
            "shown": SHOWN,
            "step": FileEntry(file=step[0], sha256=step[1], size=Bytes(value=step[2], unit="byte")),
            "glb": FileEntry(
                file=glb[0],
                sha256=hashlib.sha256(glb[1]).hexdigest(),
                size=Bytes(value=len(glb[1]), unit="byte"),
            ),
            "tessellation": Tessellation(
                linear_deflection=Millimetres(value=float(kept), unit="mm"),
                angular_deflection=Radians(value=ANGULAR_RAD, unit="rad"),
                tried=tuple(Millimetres(value=float(t), unit="mm") for t in tried),
            ),
            "cap": Bytes(value=cap, unit="byte"),
            "triangles": Count(value=facts.triangles, unit="triangle"),
            "parts": tuple(
                PartLine(name=p.name[:256], colours=p.colours, instances=p.instances)
                for p in facts.parts
            ),
            "more_parts": facts.more_parts,
            "libraries": {str(k): str(v) for k, v in (libraries or {}).items()},
            "source": source,
        }
    )


def convert_step(  # noqa: PLR0913 - each is one named input of a conversion
    tree: Path,
    step: Path,
    *,
    within: Path | None = None,
    cap: int = MAX_GLB_BYTES,
    source: Source | None = None,
    runner: Runner = run_script,
    timeout_s: float = TIMEOUT_S,
) -> Line:
    """Make the GLB file and its record beside ``step``, or say why not.

    ``tree`` is the provisioned tool environment; ``within`` as :func:`fenced`; ``cap`` the
    most bytes the GLB file may have (at most :data:`.glb.MAX_GLB_BYTES`); ``source`` where a
    STEP file that is no run's came from. ``runner`` is the kernel's :func:`run_script`.
    """
    part = step.parent.name
    try:
        folder, glb_name, record_name = fenced(step, within)
        if not 0 < cap <= MAX_GLB_BYTES:
            msg = f"the cap is a number of bytes from 1 to {MAX_GLB_BYTES}"
            raise ModelError(msg)
        step_sha256, step_size = _digest(folder / step.name, MAX_STEP_BYTES)
        held = _unchanged(folder, (glb_name, record_name), step_sha256, cap, source)
        if held is not None:
            return Line(part, step.name, "unchanged", glb_name, held.glb.size.value, None)
        temporary = folder / f".{glb_name}.{secrets.token_hex(6)}.tmp"
        try:
            told = runner(
                tree,
                SCRIPT,
                MARKER,
                str(folder / step.name),
                str(temporary),
                json.dumps(list(LADDER_MM)),
                repr(ANGULAR_RAD),
                str(cap),
                repr(RELATIVE_DEFLECTION),
                str(MEMORY_LIMIT_BYTES),
                timeout_s=timeout_s,
            )
            if not isinstance(told, dict):
                msg = "the kernel's script answered with no object"
                raise ModelError(msg)
            if told.get("kept") is None:
                tried = told.get("tried")
                coarsest = tried[-1] if isinstance(tried, list) and tried else LADDER_MM[-1]
                msg = (
                    f"the GLB file is {told.get('bytes')} bytes at the coarsest deflection "
                    f"({coarsest} mm), over its cap of {cap} bytes"
                )
                raise ModelError(msg)
            data = _read_bounded(temporary, cap)
            record = _record_of(
                (step.name, step_sha256, step_size), (glb_name, data), told, cap, source
            )
            os.replace(temporary, folder / glb_name)
        finally:
            if os.path.lexists(temporary):
                os.unlink(temporary)
        _place(folder, record_name, render(record))
    except (ModelError, KernelError) as exc:
        return Line(part, step.name, "not made", None, None, str(exc))
    except OSError as exc:
        return Line(part, step.name, "not made", None, None, f"a file cannot be written: {exc}")
    return Line(part, step.name, "made", glb_name, len(data), None)


def steps_of(drawings: Path) -> list[Path]:
    """Every STEP file directly in a part's folder of ``drawings``, by part and then by name.

    Raises:
        RefusedError: the drawings folder is a link or no directory.
    """
    try:
        parts = part_folders(drawings)
    except RunError as exc:
        raise RefusedError(str(exc)) from None
    found: list[Path] = []
    for part in parts:
        folder = drawings / part
        with os.scandir(folder) as entries:
            names = sorted(e.name for e in entries if not e.name.startswith("."))
        found += [folder / name for name in names if name.lower().endswith(STEP_SUFFIXES)]
    return found


def convert_run(
    tree: Path, run_dir: Path, *, cap: int = MAX_GLB_BYTES, runner: Runner = run_script
) -> Outcome:
    """Make the GLB file of every STEP file the run's drawings hold.

    Raises:
        RefusedError: ``run_dir`` is not a run's directory, a command is driving the run, or
            its drawings folder is a link or no directory.
    """
    run_dir = run_dir.absolute()
    if run_dir.resolve() != run_dir:
        msg = f"{run_dir} is reached through a link: name the run's own directory"
        raise RefusedError(msg)
    if not (run_dir / RUN_CONFIG).is_file():
        msg = f"{run_dir} holds no {RUN_CONFIG}: it is not a run's directory"
        raise RefusedError(msg)
    driving = driven(run_dir)
    if driving is True:
        msg = (
            "a command is driving this run now, or writing its build guide (it holds the run "
            "directory's lock): its "
            "models are made after it is over"
        )
        raise RefusedError(msg)
    drawings = run_dir / DRAWINGS
    if os.path.islink(drawings):
        msg = "the run's drawings folder is a link, and a link is not followed"
        raise RefusedError(msg)
    found = steps_of(drawings) if drawings.exists() else []
    lines = tuple(
        convert_step(tree, step, within=drawings, cap=cap, runner=runner) for step in found
    )
    return Outcome(lines, lock_asked=driving is not None)


def exit_status(outcome: Outcome) -> int:
    """0 every STEP file has its GLB file, else 1; none to convert is 1, since none was made."""
    made = all(line.change != "not made" for line in outcome.lines)
    return EXIT_MADE if outcome.lines and made else EXIT_NOT_ALL


DESCRIPTION = (
    "Make a GLB file, for the operator UI's 3D view, beside every STEP file directly in a part's "
    f"folder of a finished run's {DRAWINGS} folder (or beside the one STEP file --step names). "
    "Read by the provisioned tool environment's CAD kernel with its names and colours, meshed "
    "on one thread at a fixed deflection, so the same STEP file gives the same bytes; made "
    "coarser down a ladder sized to the part when over the cap, and refused when still over it; "
    "killed after 300 s. Written "
    "as <name>.glb with its record <name>.glb.json beside the STEP file and nowhere else; a link "
    "is never followed. Refused while a command is driving the run. Exit status: 0 every STEP "
    "file has its GLB file, 1 one was not made or there was none, 2 refused. A view made after "
    "the run, not something the run produced, and not a file to make a part from."
)


def _refuse(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m physgate.build.models3d", description=DESCRIPTION
    )
    parser.add_argument("run", type=Path, nargs="?", help="the finished run's directory")
    parser.add_argument("--step", type=Path, default=None, help="one STEP file, instead of a run")
    parser.add_argument("--title", default=None, help="with --step: the published model's title")
    parser.add_argument("--source-url", default=None, help="with --step: where it is published")
    parser.add_argument(
        "--tool-environment",
        type=Path,
        default=None,
        help=f"the provisioned tool environment (default: the {ENVIRONMENT_VARIABLE} variable)",
    )
    parser.add_argument(
        "--cap-bytes",
        type=int,
        default=MAX_GLB_BYTES,
        help=f"the most bytes one GLB file may have (default and most: {MAX_GLB_BYTES})",
    )
    parser.add_argument("--json", action="store_true", help="print the same as data")
    return parser


def _source(args: argparse.Namespace) -> Source | None:
    if args.title is None and args.source_url is None:
        return None
    try:
        return Source(title=args.title or "", url=args.source_url or "")
    except ValueError:
        msg = "--title and --source-url go together: a title, and an https address"
        raise RefusedError(msg) from None


def _outcome(args: argparse.Namespace, tree: Path) -> Outcome:
    if (args.run is None) == (args.step is None):
        msg = "name a finished run's directory, or one STEP file with --step"
        raise RefusedError(msg)
    if not 0 < args.cap_bytes <= MAX_GLB_BYTES:
        msg = f"--cap-bytes is a number of bytes from 1 to {MAX_GLB_BYTES}"
        raise RefusedError(msg)
    if args.step is None:
        if args.title is not None or args.source_url is not None:
            msg = "--title and --source-url name a published model given with --step"
            raise RefusedError(msg)
        return convert_run(tree, args.run, cap=args.cap_bytes)
    line = convert_step(tree, args.step, cap=args.cap_bytes, source=_source(args))
    return Outcome((line,), lock_asked=True)


def main(argv: list[str]) -> int:
    """The command: ``argv`` is everything after the module's name."""
    args = _parser().parse_args(argv)
    named: Path | None = args.tool_environment
    if named is None and os.environ.get(ENVIRONMENT_VARIABLE):
        named = Path(os.environ[ENVIRONMENT_VARIABLE])
    if named is None:
        return _refuse(f"name the tool environment: --tool-environment or {ENVIRONMENT_VARIABLE}")
    try:
        interpreter_and_helpers(named)
        outcome = _outcome(args, named)
    except (RefusedError, KernelError) as exc:
        return _refuse(str(exc))
    status = exit_status(outcome)
    rows = [
        {
            "part": line.part,
            "step": line.step,
            "change": line.change,
            "glb": line.glb,
            "size": None if line.size is None else {"value": line.size, "unit": "byte"},
            "reason": line.reason,
        }
        for line in outcome.lines
    ]
    if args.json:
        told = {"lock_asked": outcome.lock_asked, "exit_status": status, "models": rows}
        print(json.dumps(told, indent=1, sort_keys=True))
        return status
    print("3D views (GLB files) of STEP files, made after the run by the CAD kernel")
    if not outcome.lock_asked:
        print("lock: this filesystem refuses the run directory's lock; converted as they lay")
    for line in outcome.lines:
        tail = f": {line.reason}" if line.reason else f" ({line.size} bytes)"
        print(f"{line.part}/{line.step}: {line.change}{tail}")
    if not outcome.lines:
        print("no STEP file in a part's folder of the drawings folder: nothing to convert")
    return status
