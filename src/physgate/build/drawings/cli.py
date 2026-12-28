"""``physgate drawing``: one drawing made from one part, checked, and stale when the part changes.

- ``drawing example-part MODULE [--length MM]``: the chassis fixture's plate written into a
  module directory by the tool environment's geometry helper, as a part script records a part.
- ``drawing make PART_RECORD --out DIR``: the drawing of the part whose record is
  ``PART_RECORD`` (``<part>.result.json``), from the STEP file the record names, by the CAD
  kernel's own projection; written into ``DIR`` as ``<part>.svg``, ``<part>.drawing.json`` and
  ``<part>.projection.json``, each under a temporary name of its own in ``DIR`` and then renamed
  over its final name, so a file already there is replaced and never written through. A ``DIR``
  that is a symbolic link or not a directory, or a final name there that is a link or not a
  regular file, is refused before the kernel is asked. Nothing is written into the module.
  No file of the part is read through a symbolic link, and none that is not a regular file:
  the part's record and the role's declaration are read up to 8 MiB each
  (``MAX_RECORD_BYTES``), the STEP file up to 64 MiB (``MAX_STEP_BYTES``), and a folder on the
  STEP file's path that is a link is refused like the file itself.
- ``drawing check DRAWING_RECORD PART_RECORD``: the rules, one verdict per line; reads four
  files, runs nothing and needs no kernel.

- ``drawing run``, ``drawing stale`` and ``drawing release``: each belongs to a module of this
  package that :data:`EXTENSIONS` names. Until that module is in this version the command refuses,
  saying it is not built. Once it is, every argument after the command's name is handed to the
  module's ``main(argv)``, which owns its options, its help and its exit status. The list is fixed
  here, so a command is never found by looking for files.

The first two run the kernel, which lives in a provisioned tool environment
(``toolenv/provision.py``): ``--tool-environment`` names it, or the variable of the same name.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from physgate.build.drawings import features, fits, pmi, position
from physgate.build.drawings.check import (
    CHECKS,
    EXIT_FAILS,
    EXIT_PASSES,
    EXIT_REFUSED,
    EXIT_STALE,
    RECORDED_NOT_CHECKED,
    Finding,
    check_drawing,
    exit_status,
)
from physgate.build.drawings.check_features import DIMENSIONED, STEPPED, FeaturesError
from physgate.build.drawings.check_fits import fits_file
from physgate.build.drawings.check_pmi import LIMIT as PMI_LIMIT
from physgate.build.drawings.check_pmi import MAX_STEP_BYTES
from physgate.build.drawings.kernel import (
    ENVIRONMENT_VARIABLE,
    KernelError,
    example_part,
    project,
)
from physgate.build.drawings.position import PositionToleranceError
from physgate.build.drawings.record import (
    GENERATOR_VERSION_V2,
    RecordError,
    entry_of,
    load_part,
    parse_projection,
    render,
)
from physgate.build.drawings.sheet import (
    COLUMNS,
    LEFT_OUT,
    LEFT_OUT_V2,
    NOT_HELD,
    RELEASE_WORDS,
    RULE,
    SHOWN,
    SHOWN_V2,
    compose_v2,
    hole_row,
    require_the_part_s_shape,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

    from physgate.build.drawings.record import Datum, FitTable, Hole

#: The plate's lengths the example part may be given, in millimetres: room for its four holes,
#: and one sheet at the scales tried.
LENGTH_RANGE_MM = (20.0, 400.0)
EXAMPLE_LENGTH_MM = 110.0
#: The commands that belong to another module of this package: the command's name, the module,
#: and its one line of help. The module's ``main(argv)`` is given every argument after the name.
EXTENSIONS: tuple[tuple[str, str, str], ...] = (
    ("run", "run", "the drawings of a finished run's parts; refuses while its module is not built"),
    ("stale", "stale", "which drawings are stale; refuses while its module is not built"),
    ("release", "release", "a drawing's release; refuses while its module is not built"),
)

#: The example plate's declaration of its holes: none has a function a fit serves.
NO_FUNCTION = '{"holes": [], "schema": 1}\n'

DESCRIPTION = (
    "One drawing from one part, checked, and stale when the part changes. make: the standard "
    "views (front, top, side from the left, isometric) projected by the CAD kernel's own "
    "hidden-line projection, placed first-angle on one A3 sheet as SVG, with the overall "
    "dimensions and a title block that carries the part's name, the units, the scale and the "
    "part's geometry hash; datum A, the part's largest planar face, marked; each hole in a "
    "table with its diameter, its position from the datum's corner, its depth, its ISO 286 fit "
    "for the function the part's role declared in <part>.fits.json beside the part's record "
    "(or the words no fit declared) and its position tolerance; a STEP AP242 file with that "
    "manufacturing information on the model's faces; a record beside them, every number a "
    "value with its unit. A part with a face that is neither a plane nor a whole cylinder, "
    "a hole not square to the datum, or two holes on one axis is refused whole, as is a part "
    "whose STEP file is a symbolic link, lies behind one, is no regular file or is over 64 MiB: "
    f"{STEPPED}. {DIMENSIONED[0].upper()}{DIMENSIONED[1:]}: a part with a step, a pocket, a "
    "notch or a boss is drawn, and its sheet and record name what is given no dimension; the "
    "origin of the hole positions is a corner of the part's box, marked on the sheet, which on "
    "such a part need not be a point of it. A fit is looked up at the diameter the role "
    "declared, and the sheet shows the measured diameter beside it. check: the "
    "drawing's hash against the part's current one (else STALE), every view present and drawn, "
    f"every title block field present and as recorded, and {RULE}; the datum and the holes "
    "against the part's faces as read back, each fit against the fit table, each position "
    "tolerance against its rule, and the STEP file against the record. A drawing is made again "
    f"from the part, never patched. The fit table's values: {fits.EDITION_LIMIT}; "
    f"{fits.LIMIT}. {position.LIMIT} {PMI_LIMIT} {RELEASE_WORDS}. {NOT_HELD} "
    f"This is {SHOWN_V2}; {LEFT_OUT_V2}. "
    "A drawing of the first layout, with the views and overall dimensions alone, is still "
    f"checked: {LEFT_OUT}."
)
#: What check holds a drawing to, and what it does not: it asks no kernel.
CHECK_HOLDS = (
    "check reads the drawing's record, the SVG, the projection, the features file and the STEP "
    "file with manufacturing information beside it, the part's record and the role's "
    "declaration of the holes beside that, and runs nothing. "
    "It catches a part that changed (STALE), an SVG edited "
    "without its record, a missing view or title field, and a dimension that does not match the "
    "part; and it holds every field of the drawing's record to the SVG, the projection file or "
    "the part's record, except what is "
    f"recorded and not checked: {RECORDED_NOT_CHECKED}. It draws the sheet again from the "
    "record and the projection file and holds the SVG to it byte for byte, so a hole table, a "
    "note or a mark that says anything the record does not fails the file line even where the "
    "record's digest of the SVG was written again. It does not project the views again, so it "
    "does not catch a projection file and its record edited together and their digests written "
    "again, a view of another part with the same numbers of lines, or a label or a title that "
    "says another projection than the lines are drawn in. No file is read through a symbolic "
    "link, and each only up to a limit: 8 MiB for a record, a declaration, a projection or an "
    "SVG, 64 MiB for a STEP file."
)


def add_parser(subparsers: Any) -> None:  # noqa: ANN401 - argparse's private subparsers type
    """Register ``drawing example-part``, ``drawing make`` and ``drawing check``."""
    drawing = subparsers.add_parser(
        "drawing", help="one drawing from one part, checked, stale when the part changes"
    )
    actions = drawing.add_subparsers(dest="drawing_action", required=True)

    example = actions.add_parser(
        "example-part",
        help="write the chassis fixture's plate into a module directory (needs the kernel)",
        description=(
            "Write the chassis fixture's plate (60 by 3 mm, four 3.2 mm holes, its length as "
            "given) into MODULE: plate.result.json and exports/plate.step and .stl, by the tool "
            "environment's geometry helper, and plate.fits.json, which declares no function "
            "for its holes. Run it again with another length to change the "
            f"part. A fixture for showing the drawing, not a design. This is {SHOWN}."
        ),
    )
    example.add_argument("module", type=Path, help="the module directory to write the part into")
    example.add_argument(
        "--length",
        type=float,
        default=EXAMPLE_LENGTH_MM,
        help=f"the plate's length in mm (default {EXAMPLE_LENGTH_MM:g})",
    )
    _tree_option(example)
    example.set_defaults(func=_example)

    make = actions.add_parser(
        "make",
        help="make the drawing of a part from its record (needs the kernel)",
        description=DESCRIPTION,
    )
    make.add_argument("part", type=Path, help="the part's record, <part>.result.json")
    make.add_argument("--out", type=Path, required=True, help="the directory to write into")
    _tree_option(make)
    make.set_defaults(func=_make)

    check = actions.add_parser(
        "check",
        help="check a drawing against the part's record (reads only; no kernel)",
        description=(
            f"{DESCRIPTION} {CHECK_HOLDS} Exit status: 0 every check passes, 3 the drawing is "
            "stale (make it "
            "again; the other lines say what no longer agrees), 1 it is not stale and a check "
            "fails, 2 refused."
        ),
    )
    check.add_argument("drawing", type=Path, help="the drawing's record, <part>.drawing.json")
    check.add_argument("part", type=Path, help="the part's record, <part>.result.json")
    check.add_argument("--json", action="store_true", help="print the same as data")
    check.set_defaults(func=_check)

    for command, module, said in EXTENSIONS:
        # No help of its own and every argument kept: the module's own parser answers --help.
        extension = actions.add_parser(command, help=said, add_help=False, prefix_chars="\0")
        extension.add_argument("rest", nargs=argparse.REMAINDER)
        extension.set_defaults(func=_extension(command, module))


def _tree_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--tool-environment",
        type=Path,
        default=None,
        help=(
            "the provisioned tool environment the CAD kernel lives in "
            f"(default: the {ENVIRONMENT_VARIABLE} variable)"
        ),
    )


def _refuse(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return EXIT_REFUSED


# Each command's module is imported by its own name, written out: a name put together at run time
# could be any module's. Only the module's own absence is "not built"; a module that is there
# and lacks something else is a fault, and it is raised.


def _run_module() -> ModuleType | None:
    """The module of ``drawing run``, or None while it is not in this version."""
    try:
        import physgate.build.drawings.run as found  # type: ignore[import-not-found, import-untyped, unused-ignore]  # noqa: PLC0415
    except ModuleNotFoundError as exc:
        if exc.name != "physgate.build.drawings.run":
            raise
        return None
    module: ModuleType = found
    return module


def _stale_module() -> ModuleType | None:
    """The module of ``drawing stale``, or None while it is not in this version."""
    try:
        import physgate.build.drawings.stale as found  # type: ignore[import-not-found, import-untyped, unused-ignore]  # noqa: PLC0415
    except ModuleNotFoundError as exc:
        if exc.name != "physgate.build.drawings.stale":
            raise
        return None
    module: ModuleType = found
    return module


def _release_module() -> ModuleType | None:
    """The module of ``drawing release``, or None while it is not in this version."""
    try:
        import physgate.build.drawings.release as found  # type: ignore[import-not-found, import-untyped, unused-ignore]  # noqa: PLC0415
    except ModuleNotFoundError as exc:
        if exc.name != "physgate.build.drawings.release":
            raise
        return None
    module: ModuleType = found
    return module


#: How each command's module is imported.
_MODULES: dict[str, Callable[[], ModuleType | None]] = {
    "run": _run_module,
    "stale": _stale_module,
    "release": _release_module,
}


def _extension(command: str, module: str) -> Callable[[argparse.Namespace], int]:
    """The command ``command``: its module's ``main`` on what follows it, or a refusal."""

    def run(args: argparse.Namespace) -> int:
        found = _MODULES[module]()
        if found is None:
            return _refuse(f"physgate drawing {command} is not built in this version")
        status: int = found.main(list(args.rest))
        return status

    return run


def _tree(args: argparse.Namespace) -> Path | None:
    named: Path | None = args.tool_environment
    if named is None:
        found = os.environ.get(ENVIRONMENT_VARIABLE, "")
        named = Path(found) if found else None
    return None if named is None else named.resolve()


def _example(args: argparse.Namespace) -> int:
    tree = _tree(args)
    if tree is None:
        return _refuse(f"name the tool environment: --tool-environment or {ENVIRONMENT_VARIABLE}")
    low, high = LENGTH_RANGE_MM
    if not low <= args.length <= high:
        return _refuse(f"the plate's length is from {low:g} to {high:g} mm, not {args.length:g}")
    try:
        geometry_hash = example_part(tree, args.module, args.length)
    except KernelError as exc:
        return _refuse(str(exc))
    except OSError as exc:
        return _refuse(f"the part cannot be written into {args.module}: {exc.strerror or exc}")
    try:
        # The fixture's holes are given no function: its role's declaration says so, as a
        # part's must, so the plate's drawing is whole.
        fits_file(args.module / "plate.result.json", "plate").write_text(
            NO_FUNCTION, encoding="utf-8", newline="\n"
        )
    except OSError as exc:
        return _refuse(f"the part cannot be written into {args.module}: {exc.strerror or exc}")
    print(f"physgate drawing example-part: {SHOWN}.")
    print(f"part: plate, {args.length:g} by 60 by 3 mm, written into {args.module}")
    print(f"geometry hash: {geometry_hash}")
    return EXIT_PASSES


def _declared(
    part_path: Path, name: str, datum: Datum, holes: tuple[Hole, ...]
) -> tuple[tuple[Hole, ...], FitTable | None, str | None]:
    """The holes as the role declared them, the fit table to name, and the generator's version.

    With no ``<part>.fits.json`` beside the part's record the holes are left as the geometry
    gives them and no version is given: the drawing is still made, and its ``fits`` line fails,
    naming the absence.
    """
    path = fits_file(part_path, name)
    if not path.is_symlink() and not path.exists():
        return holes, None, None
    declared = fits.load_part_fits(path)
    filled, table = fits.fill_holes(holes, datum, declared, fits.shipped_table())
    return filled, table, fits.generator_version(declared)


def _make(args: argparse.Namespace) -> int:  # noqa: PLR0911 - one refusal after another
    tree = _tree(args)
    if tree is None:
        return _refuse(f"name the tool environment: --tool-environment or {ENVIRONMENT_VARIABLE}")
    part_path: Path = args.part
    out: Path = args.out
    try:
        part = load_part(part_path)
        name = part.part
        written = (
            f"{name}.projection.json",
            features.features_file(name),
            pmi.file_name(name),
            f"{name}.svg",
            f"{name}.drawing.json",
        )
        unwritable = _unwritable(out, written)
        if unwritable is not None:
            return _refuse(unwritable)
        step = part.step()
        step_path, read = _step_bytes(part_path.parent, step.file)
        held = entry_of(read, step.file)
        if held != step:
            return _refuse(
                f"{step.file} is not the file the part's record names: its sha256 is "
                f"{held.sha256}, and the record names {step.sha256}"
            )
        projection = parse_projection(project(tree, step_path))
        # Before anything more is asked of the kernel about a shape that is not the part's.
        require_the_part_s_shape(projection, part)
        found = features.measure(tree, step_path)
        told = features.text(found).encode("utf-8")
        datum, bare = features.datum_and_holes(found)
        left = features.not_dimensioned(found)
        holes, table, version = _declared(part_path, name, datum, bare)
        with tempfile.TemporaryDirectory(prefix="physgate-drawing-") as scratch:
            with_pmi = pmi.write_pmi(
                tree,
                step_path,
                Path(scratch),
                part=name,
                geometry_hash=part.geometry_hash,
                datum=datum,
                holes=holes,
            )
            model = (Path(scratch) / with_pmi.file.file).read_bytes()
        made = compose_v2(
            projection,
            part,
            step,
            features=entry_of(told, features.features_file(name)),
            datum=datum,
            holes=holes,
            fit_table=table,
            pmi=with_pmi,
            not_dimensioned=left,
            version=version or GENERATOR_VERSION_V2,
        )
    except OSError as exc:
        return _refuse(f"the part's STEP file cannot be read: {exc.strerror}")
    except (RecordError, KernelError, FeaturesError, fits.FitError, PositionToleranceError) as exc:
        return _refuse(str(exc))
    except pmi.PmiError as exc:
        return _refuse(f"no STEP file with manufacturing information can be written: {exc}")
    files = (
        made.projection.encode("utf-8"),
        told,
        model,
        made.svg.encode("utf-8"),
        render(made.record).encode("utf-8"),
    )
    try:
        _write(out, dict(zip(written, files, strict=True)))
    except OSError as exc:
        return _refuse(f"the drawing cannot be written into {out}: {exc.strerror or exc}")
    record = made.record
    print(f"physgate drawing make: {SHOWN_V2}.")
    print(f"part: {name}, drawn from {step.file}")
    print(f"geometry hash: {record.geometry_hash}")
    print(f"views: {', '.join(v.name for v in record.views)}; scale {record.scale.shown_as}")
    print("overall: " + ", ".join(f"{q} {m.value:.1f} mm" for q, m in record.overall.items()))
    print(f"datum {datum.letter}: the {datum.chosen_by}; holes: {len(holes)}")
    if left:
        print(f"this part has features this version does not dimension: {'; '.join(left)}")
    for hole in holes:
        row = hole_row(hole, table, datum, projection.box_mm)
        print("  " + "; ".join(row[column] for column, _head, _at in COLUMNS))
    if holes and version is None:
        print(
            f"no {fits_file(part_path, name).name} is beside the part's record: no hole has a "
            "declared function, a fit or a position tolerance, and the fits line of check fails"
        )
    print(f"STEP AP242 with manufacturing information: {out / with_pmi.file.file}")
    print(f"written: {out / (name + '.svg')}, {out / (name + '.drawing.json')}")
    print(LEFT_OUT_V2[0].upper() + LEFT_OUT_V2[1:] + ".")
    return EXIT_PASSES


def _step_bytes(module: Path, named: str) -> tuple[Path, bytes]:
    """The part's STEP file ``named`` under ``module``: where it is, and its bytes.

    A part's files are written by a session, so the path is taken as written and never
    followed: each folder on the way must be a real directory and the file itself a regular
    file, neither a symbolic link (a link could name any file the operator can read, or a
    device that never ends), nor a pipe or a device; and it is read only when it is at most
    :data:`MAX_STEP_BYTES`. The path returned is the one that was checked, link for link, and
    it is the one the kernel is handed.

    Raises:
        RecordError: a step of the path is a link or no directory, the file is a link or no
            regular file, or it is over the limit.
    """
    here = module
    steps = named.split("/")
    for step in steps[:-1]:
        here = here / step
        if step in ("", ".", "..") or here.is_symlink() or not here.is_dir():
            msg = (
                f"the part's STEP file {named} is not read: {step or 'an empty step'} on its "
                "path is a symbolic link or no directory, and a part's file is never read "
                "through a link"
            )
            raise RecordError(msg)
    path = here / steps[-1]
    if path.is_symlink() or not path.is_file():
        msg = (
            f"the part's STEP file {named} is not read: it is a symbolic link or no regular "
            "file (a pipe, a device, a directory, or not there), and a part's file is never "
            "read through a link"
        )
        raise RecordError(msg)
    if path.stat().st_size > MAX_STEP_BYTES:
        msg = f"the part's STEP file {named} is over {MAX_STEP_BYTES} bytes and is not read"
        raise RecordError(msg)
    return path, path.read_bytes()


def _unwritable(out: Path, names: tuple[str, ...]) -> str | None:
    """Why ``make`` will not write ``names`` into ``out``, or None when it will."""
    if out.is_symlink():
        return f"--out {out} is a symbolic link: name the directory itself"
    if out.exists() and not out.is_dir():
        return f"--out {out} is not a directory"
    for name in names:
        target = out / name
        if target.is_symlink():
            return f"{target} is a symbolic link: make replaces only files it wrote, never a link"
        if target.exists() and not target.is_file():
            return f"{target} is there and is not a regular file: make does not replace it"
    return None


def _write(out: Path, files: dict[str, bytes]) -> None:
    """Write each file under a temporary name of its own in ``out``, then rename it over its name.

    The temporary name is new (opened exclusively, never through a link), and a rename replaces
    whatever is at the final name rather than writing through it.
    """
    out.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    for name, data in files.items():
        temporary = out / f".{name}.{secrets.token_hex(8)}.tmp"
        descriptor = os.open(temporary, flags, 0o666)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
            os.replace(temporary, out / name)
        finally:
            temporary.unlink(missing_ok=True)


def _check(args: argparse.Namespace) -> int:
    try:
        findings = check_drawing(args.drawing, args.part)
    except RecordError as exc:
        return _refuse(str(exc))
    status = exit_status(findings)
    shown, left_out = _words(findings)
    if args.json:
        data = {
            "shown": shown,
            "left_out": left_out,
            "drawing": str(args.drawing),
            "part": str(args.part),
            "checks": [
                {"check": f.check, "verdict": f.verdict, "message": f.message} for f in findings
            ],
            "exit_status": status,
        }
        print(json.dumps(data, indent=1))
    else:
        print(_table(args.drawing, args.part, findings, status))
    return status


SUMMARY = {
    EXIT_PASSES: "every check passes",
    EXIT_FAILS: "a check fails",
    EXIT_STALE: "the drawing is STALE: the part changed after it was made; make it again",
}


def _words(findings: tuple[Finding, ...]) -> tuple[str, str]:
    """What is shown and what is left out, for the layout the findings are of.

    A drawing with a datum line is of the layout that holds the datum, the holes, the fits and
    the STEP file; the first layout's words would deny what such a drawing carries.
    """
    if any(finding.check == "datum" for finding in findings):
        return SHOWN_V2, LEFT_OUT_V2
    return SHOWN, LEFT_OUT


def _table(drawing: Path, part: Path, findings: tuple[Finding, ...], status: int) -> str:
    width = max(len(name) for name in (*CHECKS, *(f.check for f in findings)))
    shown, left_out = _words(findings)
    out = [
        f"physgate drawing check: {shown}.",
        f"drawing: {drawing}",
        f"part's record (the part's current state): {part}",
        "",
    ]
    out += [f"{f.check.ljust(width)}  {f.verdict.upper().ljust(6)}  {f.message}" for f in findings]
    out += ["", f"{len(findings)} checks: {SUMMARY[status]}."]
    out.append(left_out[0].upper() + left_out[1:] + ".")
    return "\n".join(out)
