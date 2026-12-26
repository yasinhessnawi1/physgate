"""A whole made-up run in a folder, and the answers an AI could give for its guide.

A plate laser cut from sheet with a hole in it, a foam block that stands on it, and the lamp's
wiring of :mod:`guide_writer_rig`. The event log is one the harness's own loop wrote over
stand-in ports, and the merged work is a real git repository.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

import guide_writer_rig as rig
from ui_rig import run_config

from physgate.build.guide.schema import BatteryPlug, DoList, Figure, Guide, Part
from physgate.build.guide.writer.work import Work
from physgate.orchestrator.events import read_events
from physgate.orchestrator.replay import replay
from physgate.orchestrator.run_config import write_run_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))

from loop_fakes import FakeDispatcher, FakeGate, Rig, plan  # noqa: E402

NOTES = "modules/mechanical/notes.md"
SIZES = "modules/mechanical/sizes.py"
SPOTS = "modules/mechanical/spots.csv"
WHERE = "modules/mechanical/where.py"
MAINS_NETLIST = rig.LAMP.replace(
    "  )\n  (nets\n", rig.comp("PS1", "Power module 230 VAC to 5 V", "lib:Thing") + "  )\n  (nets\n"
)


def plate_stl() -> bytes:
    """A square plate of 20 mm, 4 mm thick, with a round hole through it."""
    n = 48
    ring = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
    faces: list[tuple[tuple[float, float, float], ...]] = []

    def quad(a: Any, b: Any, c: Any, d: Any) -> None:  # noqa: ANN401
        faces.extend([(a, b, c), (a, c, d)])

    for i in range(n):
        (c, s), (e, f) = ring[i], ring[(i + 1) % n]
        near, far = 10 / max(abs(c), abs(s)), 10 / max(abs(e), abs(f))
        a, b, g, h = (
            (1.7 * c, 1.7 * s),
            (near * c, near * s),
            (far * e, far * f),
            (1.7 * e, 1.7 * f),
        )
        quad((*a, 2.0), (*b, 2.0), (*g, 2.0), (*h, 2.0))
        quad((*h, -2.0), (*g, -2.0), (*b, -2.0), (*a, -2.0))
        quad((*b, -2.0), (*g, -2.0), (*g, 2.0), (*b, 2.0))
        quad((*h, -2.0), (*a, -2.0), (*a, 2.0), (*h, 2.0))
    rows = [struct.pack("<12fH", 0, 0, 0, *p, *q, *r, 0) for p, q, r in faces]
    return b"\0" * 80 + struct.pack("<I", len(rows)) + b"".join(rows)


def files() -> dict[str, bytes]:
    """The run's committed files."""
    held = rig.files()
    for name in ("foot", "stand", "pair"):
        del held[f"modules/mechanical/{name}.result.json"]
    del held["modules/mechanical/where.tsv"]
    del held["modules/mechanical/find/mechanical.foot.json"]
    stl = plate_stl()
    record = json.loads(rig.geometry("plate"))
    record["exports"] += [
        {
            "file": "exports/plate.stl",
            "sha256": hashlib.sha256(stl).hexdigest(),
            "size": len(stl),
        }
    ]
    return {
        **held,
        "modules/mechanical/find/mechanical.stand.json": rig.record(
            "mechanical.plate", rig.offer("plate.step", "Plate, laser cut")
        ),
        "modules/mechanical/plate.result.json": json.dumps(record).encode(),
        "modules/mechanical/exports/plate.stl": stl,
        "modules/mechanical/exports/plate.step": rig.STEP,
        WHERE: b"PLACED = [('plate', 'plate', (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))]\n",
        SIZES: b"W = 6.0\nL = 8.0\nH = 2.0\nPLATE_THICK_MM = 4.0\nOVERALL_HEIGHT_MM = 6.0\n",
        SPOTS: b"what,x,y,z\nfoam block,5,5,3\n",
        NOTES: b"# Stand\nPress the block on for 30 s.\nThe plate is 4 mm thick.\n",
        "modules/firmware/platformio.ini": b"[env:board]\nboard = example\n",
        "modules/firmware/src/main.cpp": b"int main() { return 0; }\n",
        "modules/firmware/tools/check.py": b"print('no part of the program')\n",
    }


def work(changed: dict[str, bytes | None] | None = None) -> Work:
    """The same files in memory."""
    held = {**files(), **(changed or {})}
    without = [name for name, data in held.items() if data is None]
    base = {name: None for name in rig.files() if name not in held}
    return rig.work({**base, **held}, without=without)


def log_of(where: Path, *, finished: bool = True, commit: str = rig.COMMIT) -> bytes:
    """The event log of a run that finished, or whose design did not pass as a whole.

    The stand-in merger names a commit of its own; ``commit`` stands there instead.
    """
    given: dict[str, Any] = {} if finished else {"gate": FakeGate(integration_verdict="fail")}
    held = Rig(where, dispatcher=FakeDispatcher(trajectories=where / "sessions"), **given)
    loop = held.open()
    loop.start(plan("s1"))
    loop.run()
    loop.close()
    log = where / "events.jsonl"
    head = replay(read_events(log)).run_head
    assert head is not None
    return log.read_bytes().replace(head.encode(), commit.encode())


def head_of(run_dir: Path) -> str:
    """The commit the run's merged work is at."""
    merged = run_dir / "worktrees" / "_integration"
    asked = ["git", "-C", str(merged), "rev-parse", "HEAD"]
    return subprocess.run(asked, check=True, capture_output=True, text=True).stdout.strip()


def plant(root: Path, *, finished: bool = True, changed: dict[str, bytes] | None = None) -> Path:
    """The whole run in a folder of its own under ``root``."""
    run_dir = root / "runs" / "lamp"
    merged = run_dir / "worktrees" / "_integration"
    for name, data in {**files(), **(changed or {})}.items():
        path = merged / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
    for command in (("init", "-q"), ("add", "-A"), (*who, "commit", "-q", "-m", "work")):
        subprocess.run(["git", "-C", str(merged), *command], check=True, capture_output=True)
    log = log_of(root / "made", finished=finished, commit=head_of(run_dir))
    (run_dir / "events.jsonl").write_bytes(log)
    write_run_config(run_dir / "run.json", run_config("lamp"))
    return run_dir


# -- the answers ---------------------------------------------------------------------------------


def constant(name: str) -> dict[str, Any]:
    return {"value": None, "source": {"kind": "constant", "file": SIZES, "name": name}}


def places(**changed: Any) -> dict[str, Any]:  # noqa: ANN401
    block = {
        "name": "Foam block",
        "role": "bought",
        "category": "none",
        "drawing": "plain_block",
        "sizes": {"width": constant("W"), "length": constant("L"), "height": constant("H")},
    }
    numbers = ("PACK-7V4", "FUSE-2A", "CAP-100", "SCREW-M3")
    return {
        "poses": [
            {"file": WHERE, "name": "PLACED", "label": 0, "piece": 1, "position": [2], "turn": 3}
        ],
        "centres": {"spots": {"file": SPOTS, "label": "what", "centre": ["x", "y", "z"]}},
        "bought": [
            {"id": "block", "part": block, "at": {"kind": "rows", "of": "spots",
                                                  "named": "foam block"}},
            *({"id": f"p{at}", "part": one} for at, one in enumerate(numbers)),
        ],
        **changed,
    }  # fmt: skip


def action(do: str, part: str, *to: str, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"do": do, "part": part, "to": list(to), **more}


def step(*brings: str, actions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"brings": list(brings), "actions": actions or []}


def assembly(*steps: dict[str, Any]) -> dict[str, Any]:
    return {
        "steps": list(
            steps
            or (
                step("plate", actions=[action("lay_down", "plate")]),
                step("block", actions=[action("set_on", "block", "plate")]),
            )
        )
    }


def fact(
    name: str = "OVERALL_HEIGHT_MM", *, what: str = "height", at: str = SIZES, line: int = 5
) -> dict[str, Any]:
    """A figure of the run, by the constant that states it."""
    return {"what": what, "file": at, "line": line, "name": name}


def texts(**changed: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "title": "Lamp on a stand",
        "summary": "A small lamp that stands on a flat side.",
        "figures": [fact()],
        **changed,
    }


def why_it_stops(held: DoList | None) -> str:
    """What the steps at the end of a list that stop say, one after another."""
    assert held is not None
    assert held.steps[-1].stops
    return " ".join(one.text for one in held.steps if one.stops)


def settled(guide: Guide) -> Guide:
    """``guide`` as if its design recorded every place: none of its steps has a question."""
    return guide.model_copy(
        update={
            "unplaced": (),
            "assembly": tuple(
                one.model_copy(update={"text": ("Do it.",), "remarks": (), "stops": False})
                for one in guide.assembly
            ),
        }
    )


def measured_at_the_board(guide: Guide) -> Guide:
    """``guide`` as if its board were known to give no power: its lines are measured at the board.

    The lamp's board is a thing that nobody knows, so no tip of the meter is sent to it.
    """
    at, back = "\u201c5V\u201d of the arduino (U7)", "\u201cGND\u201d of the arduino (U7)"
    nets = tuple(
        one.model_copy(update={"at": one.at if one.name == "/PACK" else at, "returns_at": back})
        for one in guide.power_nets
    )
    return guide.model_copy(update={"power_nets": nets})


def battery_known(guide: Guide) -> Guide:
    """``guide`` as if its records settled how the battery is joined, and what it gives.

    Few designs record either, so a test that is about the first power has to say so.
    """

    def known(one: Part) -> Part:
        safety = one.safety
        if safety is None or safety.category not in ("battery", "lithium_battery"):
            return one
        gives = Figure(value=50.0, unit="A")
        return one.model_copy(update={"safety": safety.model_copy(update={"can_give": gives})})

    return guide.model_copy(
        update={
            "parts": tuple(map(known, guide.parts)),
            "battery_plug": BatteryPlug(name="Plug (J1)", pack="XT60-F", robot="XT60-M"),
        }
    )
