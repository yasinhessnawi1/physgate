"""``python -m physgate.build.guide``: hold a run's guide to its rules, and add makers' models.

``check <run>`` reads the run's build guide and prints what the rules found, as the operator UI
would find it.

``components <run> FILE...`` adds the makers' own 3D models. A guide names each maker's STEP file
by its sha256 and the page it is published on, and never carries it: a maker may publish a file
to download and not give terms to pass it on. A person downloads the files and names them here.
Each is recognised by its bytes alone, whatever it is called; copied into the guide's
``components`` folder under the name the guide gives it; and converted there by the CAD kernel,
as every model is (:mod:`physgate.build.models3d.convert`). A file the guide does not name is
said to be unknown and copied nowhere. Nothing is downloaded. Without a file, the guide still
works: the app draws that part from its datasheet.

Exit status: 0 done, 1 a rule failed or a file was not added, 2 refused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

from physgate.build.drawings.kernel import (
    ENVIRONMENT_VARIABLE,
    KernelError,
    interpreter_and_helpers,
    run_script,
)
from physgate.build.guide.folder import (
    COMPONENTS,
    GUIDE_DIR,
    GUIDE_FILE,
    MERGED_WORK,
    GuideFileError,
    Read,
    There,
    guide_of,
    load,
)
from physgate.build.guide.schema import MAX_GUIDE_BYTES, MakerModel
from physgate.build.models3d.convert import Runner, convert_step
from physgate.build.models3d.record import MAX_STEP_BYTES, RECORD_SUFFIX, Source
from physgate.build.schematics.run import driven

EXIT_DONE = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2
#: The most bytes a component's GLB file may have: a guide shows many parts at once.
COMPONENT_CAP_BYTES = 3 * 1024 * 1024


class RefusedError(RuntimeError):
    """The whole call is refused: why, in words."""


def folder_of(run: Path) -> Path:
    """The run's guide folder.

    Raises:
        RefusedError: the run, or its guide folder, is not there or is reached through a link.
    """
    # ``..`` is taken out of the path by its words, which is right unless a link stands before it.
    plain = Path(os.path.abspath(run))
    folder = plain / GUIDE_DIR
    if folder.resolve() != folder or run.resolve() != plain:
        msg = "the run's guide folder is reached through a link, and a link is not followed"
        raise RefusedError(msg)
    if not (folder / GUIDE_FILE).is_file():
        msg = f"the run holds no {GUIDE_DIR}/{GUIDE_FILE}"
        raise RefusedError(msg)
    return folder


def reader(folder: Path) -> Read:
    """Reads the files of ``folder``, never through a link."""

    def read(name: str, most: int) -> bytes | None:
        path = folder / name
        if path.resolve() != path or os.path.islink(path):
            msg = "a link is not followed"
            raise GuideFileError(msg)
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            data = handle.read(most + 1)
        if len(data) > most:
            msg = f"the file is over {most} bytes"
            raise GuideFileError(msg)
        return data

    return read


def merged(folder: Path) -> There:
    """Whether a file is in the merged work of the run whose guide folder is ``folder``."""
    work = folder.parent.joinpath(*MERGED_WORK)

    def there(name: str) -> bool:
        path = work / name
        return path.is_file() and path.resolve() == path

    return there


def _place(folder: Path, name: str, data: bytes) -> None:
    temporary = folder / f".{name}.{secrets.token_hex(6)}.tmp"
    try:
        temporary.write_bytes(data)
        os.replace(temporary, folder / name)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def add(
    tree: Path, folder: Path, given: list[Path], *, runner: Runner = run_script
) -> list[tuple[str, bool, str]]:
    """Add each file the guide names; a line for each: what it is, whether it is there, and why.

    Raises:
        RefusedError: the guide cannot be read, or its ``components`` folder is a link.
    """
    data = reader(folder)(GUIDE_FILE, MAX_GUIDE_BYTES)
    guide, reasons = guide_of(data or b"")
    if guide is None:
        raise RefusedError("; ".join(reasons))
    wanted: dict[str, MakerModel] = {
        part.maker.step_sha256: part.maker for part in guide.parts if part.maker is not None
    }
    target = folder / COMPONENTS
    if os.path.islink(target):
        msg = f"the {COMPONENTS} folder is a link, and a link is not followed"
        raise RefusedError(msg)
    lines: list[tuple[str, bool, str]] = []
    for path in given:
        if not path.is_file() or path.stat().st_size > MAX_STEP_BYTES:
            lines.append((path.name, False, "it is not a file of a size that is read"))
            continue
        step = path.read_bytes()
        maker = wanted.get(hashlib.sha256(step).hexdigest())
        if maker is None:
            lines.append((path.name, False, "the guide names no file with these bytes"))
            continue
        target.mkdir(exist_ok=True)
        _place(target, maker.file, step)
        try:
            line = convert_step(
                tree,
                target / maker.file,
                within=folder,
                cap=COMPONENT_CAP_BYTES,
                source=Source(title=maker.source.title, url=maker.source.url),
                runner=runner,
            )
        finally:
            # A file nothing was made from is not left behind as if it had been added.
            if not _made(target, maker):
                (target / maker.file).unlink(missing_ok=True)
        made = line.change != "not made"
        lines.append((maker.file, made, line.reason or f"{line.change}, {line.size} bytes"))
    return lines


def _made(target: Path, maker: MakerModel) -> bool:
    """Whether the maker's file is there with the record of the model made from it."""
    stem = maker.file.removesuffix(".step")
    return (target / maker.file).is_file() and (target / f"{stem}{RECORD_SUFFIX}").is_file()


def missing(folder: Path) -> list[MakerModel]:
    """The makers' models the guide names that are not there yet."""
    guide, _ = guide_of(reader(folder)(GUIDE_FILE, MAX_GUIDE_BYTES) or b"")
    if guide is None:
        return []
    return [
        part.maker
        for part in guide.parts
        if part.maker is not None and not _made(folder / COMPONENTS, part.maker)
    ]


def _check(folder: Path) -> int:
    loaded = load(reader(folder), merged(folder))
    if loaded is None:
        return EXIT_REFUSED
    for line in loaded.checked.ran:
        print(f"checked {line}")
    for reason in loaded.checked.reasons:
        print(f"refused: {reason}")
    drawn = 0 if loaded.guide is None else len(loaded.guide.parts) - len(loaded.models)
    if loaded.checked.passed:
        print(f"passed: {len(loaded.models)} parts have a model file, {drawn} are drawn by the app")
    return EXIT_DONE if loaded.checked.passed else EXIT_FAILED


def _components(folder: Path, args: argparse.Namespace) -> int:
    named: Path | None = args.tool_environment
    if named is None and os.environ.get(ENVIRONMENT_VARIABLE):
        named = Path(os.environ[ENVIRONMENT_VARIABLE])
    if args.files and named is None:
        msg = f"name the tool environment: --tool-environment or {ENVIRONMENT_VARIABLE}"
        raise RefusedError(msg)
    lines: list[tuple[str, bool, str]] = []
    if args.files and named is not None:
        if driven(folder.parent) is True:
            msg = "a command is driving this run now: its models are added after it is over"
            raise RefusedError(msg)
        interpreter_and_helpers(named)
        lines = add(named, folder, args.files)
    for name, made, why in lines:
        print(f"{'added' if made else 'not added'}: {name}: {why}")
    for maker in missing(folder):
        print(f"not there: {maker.file}: {maker.source.title}, {maker.source.url}")
    return EXIT_DONE if all(made for _, made, _ in lines) else EXIT_FAILED


def main(argv: list[str]) -> int:
    """The command: ``argv`` is everything after the module's name."""
    parser = argparse.ArgumentParser(
        prog="python -m physgate.build.guide",
        description="Hold a run's build guide to its rules, or add the makers' 3D models to it.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    checks = commands.add_parser("check", help="hold the run's guide to every rule")
    checks.add_argument("run", type=Path)
    adds = commands.add_parser(
        "components", help="add makers' STEP files a person downloaded; none named lists them"
    )
    adds.add_argument("run", type=Path)
    adds.add_argument("files", type=Path, nargs="*", help="the makers' STEP files")
    adds.add_argument(
        "--tool-environment",
        type=Path,
        default=None,
        help=f"the provisioned tool environment (default: the {ENVIRONMENT_VARIABLE} variable)",
    )
    args = parser.parse_args(argv)
    try:
        folder = folder_of(args.run)
        return _check(folder) if args.command == "check" else _components(folder, args)
    except (RefusedError, GuideFileError, KernelError) as exc:
        print(json.dumps({"error": str(exc)}, sort_keys=True), file=sys.stderr)
        return EXIT_REFUSED
