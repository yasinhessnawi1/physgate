"""The provisioned robot simulation, asked from a test through its own interpreter."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from avrsim_rig import EMPTY, environment

PRELUDE = """
import json, math, sys
sys.path.insert(0, sys.argv[1])
from body import read_robot
from machine import Machine, currents
from quantities import RobotError
FREE = {"left": 0.0, "right": 0.0}
SHORTED = {"left": 1.0, "right": 1.0}
def out(value):
    print(json.dumps(value))
"""


def python() -> str:
    return str(environment() / "venv" / "bin" / "python")


def ask(script: str, *arguments: str | Path) -> Any:
    """Run ``script`` after the prelude; ``sys.argv[2:]`` are its arguments; its JSON print."""
    done = subprocess.run(
        [python(), "-B", "-I", "-c", PRELUDE + script, str(environment() / "robotsim"),
         *map(str, arguments)],
        cwd="/", env=EMPTY, capture_output=True, text=True, timeout=300, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def loop(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    """Run the simulation's command line."""
    return subprocess.run(
        [python(), "-B", "-I", str(environment() / "robotsim" / "loop.py"), *map(str, arguments)],
        cwd="/", env=EMPTY, capture_output=True, text=True, timeout=900, check=False,
    )  # fmt: skip
