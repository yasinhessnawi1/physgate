"""A finished run's ``firmware/`` folder changes nothing its export, seal, replay or scans say.

``python -m physgate.build.firmware RUN`` writes a folder inside a finished run's directory, as
the pictures' command does, and a run's directory is what the run's other readers hold to its
records. The folder may lie there only while each of them says exactly what it said without it.

The rows are the pictures folder's own (the module named below): the whole-design export, a
sealed series record, the run replayed and opened again, the exposure register's walk and the
harness checkout, each with its row where the folder is made to break the reader's own rule.
They are run here again, every one, with the folder this command lays out in place of that one:
its name, a module directory's folder, and an ELF, a HEX and the image's record as the command
writes them. The rows read the folder only through the names patched here, so a row that passed
for pictures and fails here is a reader that treats this folder otherwise.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

_SCHEMATICS = Path(__file__).resolve().parents[1] / "schematics"
if str(_SCHEMATICS) not in sys.path:
    sys.path.insert(0, str(_SCHEMATICS))

#: The pictures folder's rows, taken whole: every row of that module, and its one fixture.
rows = importlib.import_module(
    "test_a_run_s_schematics_folder_changes_nothing_its_export_seal_replay_resume_or_exposure_"
    "scan_says"
)
ROWS = sorted(name for name in vars(rows) if name.startswith("test_"))
globals().update({name: getattr(rows, name) for name in (*ROWS, "made")})

from physgate.build.firmware import record  # noqa: E402

FOLDER = record.IMAGES
MODULE = ("modules", "firmware")
#: What the command writes for a firmware module, sorted.
IMAGE_FILES = sorted([record.ELF_FILE, record.HEX_FILE, record.RECORD_FILE])
ELF = b"\x7fELF\x01\x01\x01" + bytes(range(256))
HEX = b":00000001FF\n"


def add_firmware(run: Path) -> Path:
    """Put a firmware images folder in ``run``: one module's folder, its ELF, HEX and record."""
    folder = run / FOLDER
    module = folder.joinpath(*MODULE)
    module.mkdir(parents=True)
    (module / record.ELF_FILE).write_bytes(ELF)
    (module / record.HEX_FILE).write_bytes(HEX)
    made_record = record.record_of(
        module="/".join(MODULE),
        commit="a" * 40,
        environment="balboa",
        toolchain=record.Toolchain(
            pio="platformio 6.2.0",
            avr_gcc="avr-gcc (GCC) 7.3.0",
            platformio=("platformio/atmelavr@5.3.0",),
        ),
        elf=ELF,
        hex_image=HEX,
        simulated=record.simulated_of({}),
        sources={"src/main.cpp": b"void setup() {}\n"},
    )
    (module / record.RECORD_FILE).write_bytes(record.render(made_record))
    return folder


@pytest.fixture(autouse=True)
def _the_firmware_folder(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every row of this module reads the firmware folder in place of the pictures folder."""
    monkeypatch.setattr(rows, "FOLDER", FOLDER)
    monkeypatch.setattr(rows, "MODULE", MODULE)
    monkeypatch.setattr(rows, "PICTURE_FILES", IMAGE_FILES)
    monkeypatch.setattr(rows, "add_schematics", add_firmware)
    yield


def test_the_rows_here_lay_out_the_firmware_folder_and_not_the_pictures(tmp_path: Path) -> None:
    assert len(ROWS) == 12, ROWS
    # Red if the patch stopped reaching the rows: they would test the pictures folder twice.
    run = tmp_path / "run"
    run.mkdir()
    folder = rows.add_schematics(run)
    assert folder == run / "firmware"
    assert sorted(p.name for p in folder.joinpath(*MODULE).iterdir()) == IMAGE_FILES
    assert not (run / "schematics").exists()
