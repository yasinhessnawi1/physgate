"""The provisioned robot simulation, asked from a test through its own interpreter."""

from __future__ import annotations

import json
import subprocess
import sys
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


#: A board that plays answers written beforehand and keeps what it was given: what a run makes of
#: an answer can then be asked for answers no firmware gives on demand. Its "firmware" is the plan.
PLAYER = r"""#!{python} -BI
import json, sys, time
plan = json.load(open(sys.argv[sys.argv.index("--elf") + 1]))
def say(record):
    sys.stdout.write(json.dumps(record) + "\n")
    sys.stdout.flush()
def misbehave(how):
    if how == "hang": time.sleep(20)
    if how == "garbage": print("no json", flush=True)
    if how == "no driver":
        say({{"type": "step", "resets": 0, "evidence_end": None, "imu_reads": 0}})
    if how == "nan": print('{{"type": "step", "driver": NaN}}', flush=True)
    if how == "endless":
        while True: sys.stdout.write("x" * (1 << 16))
    if how == "die": sys.stderr.write("it broke"); sys.exit(1)
def shares(**given):
    rest = 1 - sum(given.values())
    none = dict.fromkeys(("standby", "forward", "reverse", "brake", "unlisted"), 0)
    return {{**none, "off": rest, **given}}
if plan.get("header"): misbehave(plan["header"])
say({{"type": "header", "rig": {{"board": "played"}}}})
kept = open(plan["kept"], "w")
done, ended, resets = 0, None, []
for line in sys.stdin:
    kept.write(line)
    now = {{"a": {{"brake": 1}}, "b": {{"brake": 1}}, "watch": {{}}, "resets": 0, "ended": None}}
    for since, change in plan["from"]:
        if done >= since: now.update(change)
    if "misbehaves" in now: kept.close(); misbehave(now["misbehaves"])
    done += 1
    if now["resets"] > len(resets): resets.append({{"cycle": 16000 * done, "cause": "watchdog"}})
    ended = now["ended"] and {{"cycle": 16000 * done, "cause": now["ended"]}}
    say({{"type": "step", "step": done, "driver": {{c: shares(**now[c]) for c in "ab"}},
         "resets": now["resets"], "evidence_end": ended, "imu_reads": done // 5,
         "watch": {{"failed_checks": 0, "count_left": 0, "count_right": 0, **now["watch"]}}}})
    if ended and not plan.get("goes_on"): break
kept.close()
say({{"type": "end", "steps": done, "evidence_end": ended, "unmodelled": {{}},
     "timing_evaluable": True, "timing_not_evaluable_because": [],
     "behaviour_evaluable": True, "behaviour_not_evaluable_because": [], **plan.get("end", {{}}),
     "resets": [{{"cycle": 0, "cause": "power_on"}}, *resets]}})
"""

PLAY = """
import loop
from wiring import read_wiring
robot = read_robot(sys.argv[2])
rows = []
try:
    found = loop.simulate(robot, read_wiring(sys.argv[3], robot.motors), sys.argv[4],
                          record=rows.append, avrsim=sys.argv[5], **eval(sys.argv[6]))
except RobotError as error:
    found = {"refused": str(error)}
out({"measured": found, "rows": rows})
"""


def play(
    where: Path,
    robot: tuple[Path, Path],
    changes: list[tuple[int, dict[str, Any]]],
    asked: str,
    **plan: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Simulate ``robot`` on a board that brakes both motors but for ``changes``.

    Args:
        where: A folder of the test's own.
        robot: The description and the drawing (``write_robot``).
        changes: From which step on, what the board answers instead.
        asked: The run's keyword arguments, as Python writes them, the seconds among them.
        plan: What else the played board does.

    Returns:
        The measurements, the trace's rows, and what the board was given each step.
    """
    player = where / "player"
    player.write_text(PLAYER.format(python=sys.executable), encoding="utf-8")
    player.chmod(0o755)
    kept = where / "kept.jsonl"
    written = where / "plan.json"
    written.write_text(json.dumps({"from": changes, "kept": str(kept), **plan}), encoding="utf-8")
    found = ask(PLAY, *robot, written, player, f"dict({asked})")
    lines = kept.read_text(encoding="utf-8").splitlines() if kept.exists() else []
    return found["measured"], found["rows"], [json.loads(line) for line in lines]
