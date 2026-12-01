"""``physgate drawing make`` writes its three files into ``--out`` and nowhere else.

Each file is written under a temporary name of its own in ``--out`` and then renamed over its
final name, so a file already there is replaced and never written through. A final name that is
a symbolic link, or is there and is not a regular file, and an ``--out`` that is a link or is
not a directory, are refused before the kernel is asked: exit 2, one sentence, nothing written.
What cannot be done ends the same way, never in a traceback: a kernel's answer that is not JSON,
an answer with no geometry hash, a module directory that cannot be made.

The kernel here is a stand-in: a tool environment whose interpreter prints the committed
projection of the chassis plate (or what a row needs it to print), so no row needs the kernel.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from drawing_helpers import (
    LAYOUT_2,
    LAYOUT_2_FILES,
    kernel_said,
    module_with_step,
    stand_in_tree,
)

from physgate.build.drawings.check import EXIT_PASSES, EXIT_REFUSED
from physgate.build.drawings.check_pmi import MAX_STEP_BYTES
from physgate.build.drawings.record import MAX_RECORD_BYTES
from physgate.cli import main

WRITTEN = LAYOUT_2_FILES
VICTIM = b"a file outside --out, which make must never write\n"


def _part(root: Path) -> Path:
    return module_with_step(root, b"ISO-10303-21; the plate", b"ISO-10303-21; the plate")


def _make(root: Path, out: Path, said: str | None = None) -> int:
    tree = stand_in_tree(root, kernel_said() if said is None else said)
    part = _part(root)
    return main(["drawing", "make", str(part), "--out", str(out), "--tool-environment", str(tree)])


def _refusal(capsys: pytest.CaptureFixture[str]) -> str:
    """The refusal's sentence: JSON on the error stream, one line, no traceback."""
    out, err = capsys.readouterr()
    assert "Traceback" not in err and "Traceback" not in out
    error = json.loads(err)["error"]
    assert isinstance(error, str) and error and "\n" not in error
    return error


def _names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


# --- what make writes -------------------------------------------------------------------------


def test_make_writes_its_five_files_and_nothing_else_into_out(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "drawings"
    assert _make(tmp_path, out) == EXIT_PASSES
    assert _names(out) == sorted(WRITTEN)
    # The sheet, the projection, the features and the STEP file are the bytes the real kernel's
    # answers gave on a tool environment; the record differs only in the STEP file it names.
    for name in WRITTEN:
        if name != "plate.drawing.json":
            assert (out / name).read_bytes() == (LAYOUT_2 / name).read_bytes(), name
    capsys.readouterr()


def test_make_replaces_the_files_a_drawing_made_before_left_and_leaves_nothing_else(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "drawings"
    out.mkdir()
    for name in WRITTEN:
        (out / name).write_text("an older drawing\n", encoding="utf-8")
    assert _make(tmp_path, out) == EXIT_PASSES
    assert _names(out) == sorted(WRITTEN)
    assert (out / "plate.svg").read_bytes() == (LAYOUT_2 / "plate.svg").read_bytes()
    assert (out / "plate.projection.json").read_bytes() == (
        LAYOUT_2 / "plate.projection.json"
    ).read_bytes()
    capsys.readouterr()


# --- links and what is not a file -------------------------------------------------------------


@pytest.mark.parametrize("name", WRITTEN)
def test_make_refuses_a_link_in_out_named_as_one_of_its_files_and_writes_nothing_through_it(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, name: str
) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_bytes(VICTIM)
    out = tmp_path / "drawings"
    out.mkdir()
    (out / name).symlink_to(victim)
    assert _make(tmp_path, out) == EXIT_REFUSED
    error = _refusal(capsys)
    assert name in error and "link" in error
    assert victim.read_bytes() == VICTIM
    assert (out / name).is_symlink() and (out / name).resolve() == victim.resolve()
    assert _names(out) == [name]


def test_make_refuses_a_directory_where_one_of_its_files_goes(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "drawings"
    (out / "plate.svg").mkdir(parents=True)
    assert _make(tmp_path, out) == EXIT_REFUSED
    assert "plate.svg" in _refusal(capsys)
    assert _names(out) == ["plate.svg"] and not any((out / "plate.svg").iterdir())


def test_make_refuses_an_out_that_is_a_link(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    out = tmp_path / "drawings"
    out.symlink_to(elsewhere, target_is_directory=True)
    assert _make(tmp_path, out) == EXIT_REFUSED
    assert "link" in _refusal(capsys)
    assert _names(elsewhere) == []


def test_make_refuses_an_out_that_is_a_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "drawings"
    out.write_bytes(VICTIM)
    assert _make(tmp_path, out) == EXIT_REFUSED
    assert "not a directory" in _refusal(capsys)
    assert out.read_bytes() == VICTIM


# --- what cannot be done ends in a sentence ---------------------------------------------------


def test_make_refuses_a_projection_the_kernel_did_not_print_as_json(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    out = tmp_path / "drawings"
    assert _make(tmp_path, out, said="PROJECTION {not json") == EXIT_REFUSED
    assert "not JSON" in _refusal(capsys)
    assert not out.exists()


def test_example_part_refuses_a_kernel_answer_without_a_geometry_hash(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tree = stand_in_tree(tmp_path, "EXAMPLE-PART {}")
    argv = ["drawing", "example-part", str(tmp_path / "module"), "--tool-environment", str(tree)]
    assert main(argv) == EXIT_REFUSED
    assert "geometry hash" in _refusal(capsys)


def test_example_part_refuses_a_module_directory_that_cannot_be_made(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    tree = stand_in_tree(tmp_path, 'EXAMPLE-PART {"geometry_hash": "sha256:' + "0" * 64 + '"}')
    a_file = tmp_path / "a-file"
    a_file.write_bytes(VICTIM)
    module = a_file / "module"
    argv = ["drawing", "example-part", str(module), "--tool-environment", str(tree)]
    assert main(argv) == EXIT_REFUSED
    assert "cannot be made" in _refusal(capsys)
    assert a_file.read_bytes() == VICTIM


# --- the part's own files are never read through a link, and only up to a limit ----------------

SECRET = b"a file of the operator's, outside the module\n"


def _made(root: Path, out: Path, part: Path) -> int:
    tree = stand_in_tree(root, kernel_said())
    return main(["drawing", "make", str(part), "--out", str(out), "--tool-environment", str(tree)])


def test_make_refuses_a_step_file_that_is_a_link_and_says_nothing_of_what_it_points_at(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    outside = tmp_path / "outside.step"
    outside.write_bytes(SECRET)
    part = _part(tmp_path)
    step = part.parent / "exports" / "plate.step"
    step.unlink()
    step.symlink_to(outside)
    out = tmp_path / "drawings"
    assert _made(tmp_path, out, part) == EXIT_REFUSED
    error = _refusal(capsys)
    assert "exports/plate.step is not read" in error and "symbolic link" in error
    # Nothing of the file the link names: not its digest, which would tell one file from another.
    assert hashlib.sha256(SECRET).hexdigest() not in error
    assert not out.exists()


def test_make_refuses_a_step_file_behind_a_folder_that_is_a_link(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "plate.step").write_bytes(SECRET)
    part = _part(tmp_path)
    exports = part.parent / "exports"
    (exports / "plate.step").unlink()
    exports.rmdir()
    exports.symlink_to(elsewhere, target_is_directory=True)
    out = tmp_path / "drawings"
    assert _made(tmp_path, out, part) == EXIT_REFUSED
    error = _refusal(capsys)
    assert "exports on its path is a symbolic link or no directory" in error
    assert hashlib.sha256(SECRET).hexdigest() not in error
    assert not out.exists()


def test_make_refuses_a_pipe_where_the_step_file_is_named_and_does_not_wait_on_it(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    part = _part(tmp_path)
    step = part.parent / "exports" / "plate.step"
    step.unlink()
    os.mkfifo(step)
    out = tmp_path / "drawings"
    # A read of the pipe would never end: the row returning at all is the pipe not opened.
    assert _made(tmp_path, out, part) == EXIT_REFUSED
    error = _refusal(capsys)
    assert "exports/plate.step is not read" in error and "no regular file" in error
    assert not out.exists()


def test_make_refuses_a_step_file_over_its_limit_before_reading_it(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert MAX_STEP_BYTES == 64 << 20
    part = _part(tmp_path)
    step = part.parent / "exports" / "plate.step"
    with step.open("r+b") as held:
        held.truncate(MAX_STEP_BYTES + 1)
    out = tmp_path / "drawings"
    assert _made(tmp_path, out, part) == EXIT_REFUSED
    error = _refusal(capsys)
    assert f"exports/plate.step is over {MAX_STEP_BYTES} bytes and is not read" in error
    assert not out.exists()


def test_the_same_module_with_nothing_planted_is_made(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    # The same module with nothing planted is made: the checks above refuse only what they name.
    out = tmp_path / "drawings"
    assert _made(tmp_path, out, _part(tmp_path)) == EXIT_PASSES
    capsys.readouterr()


@pytest.mark.parametrize("planted", ["link", "pipe", "oversize"])
def test_make_refuses_a_part_record_or_a_declaration_that_is_a_link_a_pipe_or_over_its_limit(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, planted: str
) -> None:
    for number, name in enumerate(("plate.result.json", "plate.fits.json")):
        root = tmp_path / str(number)
        root.mkdir()
        part = _part(root)
        target = part.parent / name
        outside = root / "outside.json"
        outside.write_bytes(part.read_bytes() if name == "plate.result.json" else b'{"schema": 1}')
        target.unlink(missing_ok=True)
        if planted == "link":
            target.symlink_to(outside)
        elif planted == "pipe":
            os.mkfifo(target)
        else:
            with target.open("wb") as held:
                held.truncate(MAX_RECORD_BYTES + 1)
        out = root / "drawings"
        assert _made(root, out, part) == EXIT_REFUSED, name
        error = _refusal(capsys)
        assert "is not a file" in error or f"is over {MAX_RECORD_BYTES} bytes" in error, error
        assert not out.exists()
