"""A real contained build of a project that plants a script, and one of a plain project.

The script is this test's own and harmless: it tries to write a marker into the test's folder and
to reach a socket the test listens on. That it ran is seen by what it does to its own project.
"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path

import pytest
from avrsim_rig import environment
from robot_fixture import SKETCH

from physgate.build.firmware import programs
from physgate.build.firmware.run import BuildError, built

pytestmark = pytest.mark.integration

INI = "[env:micro]\nplatform = platformio/atmelavr@5.3.0\nboard = micro\nframework = arduino\n"
PLANT = """
import socket
try:
    open({marker!r}, "w").write("out")
except OSError:
    pass
try:
    socket.create_connection(("127.0.0.1", {port}), 2).close()
except OSError:
    pass
open("src/main.cpp", "a").write("// the script ran")
"""


def test_a_planted_script_is_refused_and_would_reach_nothing(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    with socket.create_server(("127.0.0.1", 0)) as listening:
        listening.settimeout(0.2)
        plant = PLANT.format(marker=str(marker), port=listening.getsockname()[1])
        files = {
            "platformio.ini": (INI + "extra_scripts = pre:plant.py\n").encode(),
            "plant.py": plant.encode(),
            "src/main.cpp": SKETCH.encode(),
        }
        with pytest.raises(BuildError, match="is not a file a project may hold|not allowed here"):
            programs.project_files(files, ".")
        # Handed to the build all the same, it runs, and only its own project shows it.
        found = programs.toolchain(environment())
        with pytest.raises(BuildError, match="changed the project it was given"):
            built(found, files, "program", "micro", unchanged=True)
        assert not marker.exists()
        with pytest.raises(TimeoutError):
            listening.accept()


def test_a_plain_project_is_built_and_bound_to_its_sources(tmp_path: Path) -> None:
    (tmp_path / "program" / "src").mkdir(parents=True)
    (tmp_path / "program" / "src" / "main.cpp").write_text(SKETCH, encoding="utf-8")
    (tmp_path / "program" / "platformio.ini").write_text(INI, encoding="utf-8")
    how = {"project": ".", "environment": "micro"}
    case = {"firmwares": {"own": {"is": "a sketch", "sources": "program", "build": how}}}
    (tmp_path / "case.json").write_text(json.dumps(case), encoding="utf-8")
    asked = ["--case", str(tmp_path / "case.json"), "--toolenv-root", str(environment())]
    assert programs.main([*asked, "--out", str(tmp_path / "out")]) == 0
    told = json.loads((tmp_path / "out" / "programs.json").read_text(encoding="utf-8"))
    elf = tmp_path / "out" / told["programs"]["own"]["elf"]
    assert elf.read_bytes()[:4] == b"\x7fELF"
    assert sorted(os.listdir(tmp_path / "program")) == ["platformio.ini", "src"]
