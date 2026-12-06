"""A run's merged firmware module, and its rebuilt image, for the operator UI's firmware tests.

The module is written here as a firmware session commits one: ``platformio.ini``, a README,
sources and headers under ``src`` (one in a folder of its own), scenarios, a tool, and a
simulation record that names the program it simulated by ``elf_sha256`` and words its criteria
as ``met`` and ``result``. Files no firmware screen lists lie beside them. ``plant_firmware``
puts it in the run's merged work under the directory the run's first plan line names, and makes
that plan line's role the firmware role, as a run that planned a firmware module records it.
The image is stand-in bytes: no toolchain is needed. ``write_image`` writes it with its record
into the run's folder of firmware images, as the command that builds it writes them.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ui_design_files_rig import MERGED_WORK, Planted, merge_commit, planned

#: The folder of a run its firmware images lie in, written here independently of the command.
IMAGES = "firmware"
#: The image a stand-in build made: an ELF and a HEX, as bytes.
ELF = b"\x7fELF\x01\x01\x01" + bytes(range(256)) * 4
HEX = b":100000000C945C000C9479000C9479000C94790095\n:00000001FF\n"
ELF_SHA256 = hashlib.sha256(ELF).hexdigest()
#: A result text longer than the screen sends whole.
LONG_RESULT = "1192 updates; period 159677..160344 cycles; " + "x" * 2500
#: The module's simulation record, as the session's script writes one.
SIMULATION: dict[str, Any] = {
    "avrsim": "avrsim 0.5.0 avr8js 0.21.1 node 24.22.1",
    "elf_sha256": ELF_SHA256,
    "criteria": {
        "3_update_rate": {"met": True, "result": LONG_RESULT},
        "7_pwm_frequency": {"met": False, "result": "PB5 19000.00 Hz, outside 20 kHz +- 1 %"},
        "13_tilt_stop_latency": {"met": "not evaluable", "result": "no marker was reached"},
    },
    "runs": {"nominal": {"elf_sha256": ELF_SHA256, "scenario": "scenarios/nominal.json"}},
}
SIMULATION_FILE = "avrsim_results.json"
#: The files a firmware screen lists, by their place in the module.
LISTED: dict[str, bytes] = {
    "platformio.ini": (
        b"[platformio]\nboard_dir = myboards\n\n"
        b"[env:balboa]\nplatform = platformio/atmelavr@5.3.0\nboard = a-star32U4\n"
        b"extra_scripts =\n    pre:scripts/version.py\n"
        b"    post:$PROJECT_DIR/extra.py, ../outside.py\n"
        b"board_build.ldscript = link/balboa.ld ; the linker script\n"
    ),
    "extra.py": b'Import("env")\n',
    "scripts/version.py": b'Import("env")\nenv.Append(CPPDEFINES=["VERSION=1"])\n',
    "link/balboa.ld": b"MEMORY { flash (rx) : ORIGIN = 0, LENGTH = 28K }\n",
    "myboards/balboa.json": b'{"name": "a board of the module"}\n',
    "boards/a-star.json": b'{"name": "a board in the boards folder"}\n',
    "lib/motors/library.json": b'{"name": "motors"}\n',
    "lib/motors/src/motors.cpp": b"void motors() {}\n",
    "README.md": b"# Firmware\n\nSimulated, not measured on a board.\n",
    SIMULATION_FILE: (json.dumps(SIMULATION, indent=1) + "\n").encode(),
    "src/main.cpp": b'#include "config.h"\nvoid setup() {}\nvoid loop() {}\n',
    "src/config.h": b"#define UPDATE_RATE 100\n",
    "src/drivers/motor.cpp": b"void motors_off() {}\n",
    "scenarios/nominal.json": b'{"avrsim_scenario": 1, "duration_s": 12}\n',
    "tools/fwsim.py": b'print("the scenarios, run")\n',
}
#: Files of the module no firmware screen lists: another ending, another folder, hidden.
UNLISTED: dict[str, bytes] = {
    "notes.txt": b"a note\n",
    "src/notes.txt": b"a note in the sources\n",
    "build/firmware.elf": b"an image built into the module\n",
    ".pio/build/balboa/firmware.elf": b"PlatformIO's own build folder\n",
    "scenarios/nominal.jsonl": b'{"a line": 1}\n',
    "link/notes.txt": b"a note beside the linker script\n",
}


def _set_role(run_dir: Path, subtask: str, role: str) -> None:
    """Make the plan line of ``subtask`` in the run's log name ``role``."""
    log = run_dir / "events.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    for line in lines:
        held = json.loads(line)
        if held.get("kind") == "subtask_planned" and held.get("subtask_id") == subtask:
            held["assigned_role"] = role
            line = json.dumps(held, separators=(",", ":"))
        out.append(line)
    log.write_text("\n".join(out) + "\n", encoding="utf-8")


def plant_firmware(run_dir: Path, *, role: str = "firmware") -> Planted:
    """The firmware module in the folder of the run's first planned module, planned as ``role``."""
    subtask, module_dir = planned(run_dir)[0]
    _set_role(run_dir, subtask, role)
    folder = run_dir.joinpath(*MERGED_WORK, *module_dir.split("/"))
    for place, data in {**LISTED, **UNLISTED}.items():
        path = folder.joinpath(*place.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return Planted(subtask, module_dir, folder)


def run_of(planted: Planted) -> Path:
    """The run directory the module was planted in."""
    return planted.folder.parents[len(MERGED_WORK) + planted.module_dir.count("/")]


def image_folder(planted: Planted) -> Path:
    """Where the run keeps the module's firmware image."""
    return run_of(planted).joinpath(IMAGES, *planted.module_dir.split("/"))


def image_record(
    planted: Planted,
    elf: bytes = ELF,
    hex_image: bytes = HEX,
    simulated: str | None = ELF_SHA256,
    commit: str | None = None,
) -> dict[str, Any]:
    """An image's record as the command writes one, written here field by field.

    Of the module's merge commit as the run's log names it, unless ``commit`` is given.
    """
    elf_sha = hashlib.sha256(elf).hexdigest()
    return {
        "schema": 1,
        "kind": "firmware_image",
        "module": planted.module_dir,
        "commit": merge_commit(planted) if commit is None else commit,
        "environment": "balboa",
        "toolchain": {
            "pio": "platformio 6.2.0",
            "avr_gcc": "avr-gcc (GCC) 7.3.0",
            "platformio": ["platformio/atmelavr@5.3.0", "pololu/Balboa32U4@1.1.2"],
        },
        "elf": {
            "file": "firmware.elf",
            "size": {"value": len(elf), "unit": "byte"},
            "sha256": elf_sha,
        },
        "hex": {
            "file": "firmware.hex",
            "size": {"value": len(hex_image), "unit": "byte"},
            "sha256": hashlib.sha256(hex_image).hexdigest(),
        },
        "simulated": {
            "records": [SIMULATION_FILE] if simulated is not None else [],
            "elf_sha256": simulated,
        },
        "matches_simulated": None if simulated is None else simulated == elf_sha,
        # Every file the merge committed: here, every file planted that is not hidden.
        "sources": [
            {
                "file": place,
                "size": {"value": len(data), "unit": "byte"},
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            for place, data in sorted({**LISTED, **UNLISTED}.items())
            if not place.startswith(".")
        ],
    }


def write_image(
    planted: Planted,
    elf: bytes = ELF,
    hex_image: bytes = HEX,
    record: dict[str, Any] | None = None,
) -> Path:
    """The image and its record in the run's folder of firmware images; the folder."""
    folder = image_folder(planted)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "firmware.elf").write_bytes(elf)
    (folder / "firmware.hex").write_bytes(hex_image)
    told = image_record(planted, elf, hex_image) if record is None else record
    (folder / "firmware.image.json").write_text(
        json.dumps(told, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return folder
