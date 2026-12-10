"""One mechanical and one electrical module through the whole loop, on the scripted endpoint.

A test drives it, and it runs by hand so that the record it leaves can be looked at:

    uv run python tests/integration/orchestrator/scripted_design_slice.py --out <a new folder>

with ``PHYSGATE_CLAUDE_BIN`` naming the pinned binary and ``PHYSGATE_TOOL_ENVIRONMENT`` and
``PHYSGATE_KICAD_ROOT`` the two provisioned roots (or ``--tool-environment``, ``--kicad-root``);

``physgate ui --root <a new folder>/scripted-design-slice`` then serves that record. ``--out``
has no default: the folder is the caller's choice, it must not exist yet, and it must lie
outside the temporary directories (a sandboxed session's worktree may not lie in one) and hold
no word a review root may not (the reviews are prepared beneath it).

**What is real.** ``physgate decompose``, ``physgate run``, ``physgate queue`` and a second
``physgate run`` through the command's own code: the loop, the hooks, the OS layer with no
network, the registered physics gate, the commit-time rules for exports, each role's Claude
reviewer with its promoted rubric, the approval queue in a run that acts on decisions. The
binary is the pinned Claude Code, and every session of it (the planner's, each role's, each
reviewer's) is answered by the scripted endpoint. The curated files a session reads are this
checkout's library, copied in at decomposition.

**What is canned.** No model is called. The endpoint answers each request with the next step
of a script: the plan; a mechanical session that writes a part script, runs it on the tool
environment's interpreter and proposes the node the script printed; an electrical session
that writes a one-sheet schematic and a script that runs KiCad's rules check and exports
through the circuit helper; and for each review, every file the packet requires and then an
accepting verdict on the packet's own rubric. A script cannot judge: the reviews here show
that the loop carries a review of these roles, never that the work is good.

**The part and the circuit.** A flat plate an infrared range sensor is screwed to (four
drilled holes: two for the sensor's screws, one for the screw that holds the plate and one
for a pin that locates it), and the sensor's wiring on one sheet (its three-pin connector to
the board's 5 V rail, ground and one analog input, with a capacitor across the supply).

Mechanical owes a person's sign-off on its sizing (ARCH-130) and electrical owes none
(ARCH-050), so the first ``run`` ends waiting on one item, the item is approved as the queue's
listing shows it, and the second ``run`` takes the decision.

**The larger run** (``--complete``, run id ``scripted-design-slice-complete``). The two-module
run above ends with both modules merged and neither recorded complete: only the role that owns
completion declares a module complete (ARCH-051), and that run plans none. The larger run adds
the integration role. Its plan names the wiring's module as a reader of the interface the
bracket's role owns, so the two are a pair whose contract is tested once both merged, and each
module's node lists the interface in its ``constrains``. After the sign-off is signed, the
harness issues integration its state, its session declares both modules complete, its own
reviewer accepts, and each module is recorded complete. The integration session here writes
the declaration and nothing else: it runs no check of its own.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(REPO_ROOT / "tests"))

from git_rig import sh  # noqa: E402
from scripted_endpoint import (  # noqa: E402
    DUMMY_KEY,
    LAST_JSON_LINE,
    FakeMessagesApi,
    Script,
    serving,
    text,
    tool,
)

from physgate.cli import main as physgate_main  # noqa: E402
from physgate.gate.runner import PhysicsGate  # noqa: E402
from physgate.hooks.reading import content_lines  # noqa: E402
from physgate.knowledge import loader  # noqa: E402
from physgate.orchestrator.cli import Registrations  # noqa: E402
from physgate.orchestrator.declaration import DECLARATION_PATH  # noqa: E402
from physgate.orchestrator.decompose import binary_version, mint_id  # noqa: E402
from physgate.orchestrator.install import prepare_install  # noqa: E402
from physgate.orchestrator.integration_state import STATE_NAME  # noqa: E402
from physgate.orchestrator.run_config import ModelStrings, RunBounds  # noqa: E402
from physgate.oslayer.placement import machine_writable, placement_refusal  # noqa: E402
from physgate.reviewers.claude import claude_reviewers  # noqa: E402
from physgate.reviewers.contract import CONSISTENCY, issued_criteria  # noqa: E402
from physgate.reviewers.exceptions import ReviewRootError  # noqa: E402
from physgate.reviewers.packet import RECORD_NAME, SPEC_AS_ISSUED_NAME  # noqa: E402
from physgate.reviewers.places import require_review_root  # noqa: E402
from physgate.reviewers.rubric import parse_rubric  # noqa: E402

SEED = 7
RUN_ID = "scripted-design-slice"
#: The larger run's id: the same two modules, and integration declaring them complete.
COMPLETE_RUN_ID = "scripted-design-slice-complete"
ROLE_MODEL = "claude-opus-5-5"
REVIEWER_MODEL = "claude-sonnet-5"
BY = "the slice's operator"

BRACKET_DIR = "modules/bracket"
WIRING_DIR = "modules/sensor-wiring"
BRACKET_ID = mint_id(SEED, 0, "bracket")
WIRING_ID = mint_id(SEED, 1, "sensor-wiring")
BRACKET_NODE = "mechanical.sensor_bracket"
WIRING_NODE = "electrical.distance_sensor"
PART = "sensor_bracket"
BOARD = "sensor_wiring"

#: The plate and its holes, in millimetres, and the alloy's density.
LENGTH_MM, WIDTH_MM, THICK_MM = 46.0, 22.0, 1.5
SCREW_HOLE_MM, PIN_HOLE_MM = 3.4, 4.0
DENSITY_KG_M3 = 2700.0
MASS_LIMIT_KG = 0.004

BRIEF = f"""# A range sensor for a small balancing robot: its bracket and its wiring

A small robot that balances on two wheels gets a forward-looking infrared range sensor. This
work makes the plate the sensor is screwed to and draws how the sensor is wired to the
robot's board. Nothing here reads the sensor.

## Acceptance criteria

1. The bracket is cut from {THICK_MM} mm sheet of 6061-T6 aluminium, {LENGTH_MM} mm long and
   {WIDTH_MM} mm wide. Four drilled holes are its only features.
2. The sensor is held by two M3 screws through {SCREW_HOLE_MM} mm holes, one 18.5 mm to each
   side of the plate's centre line (a pitch of 37.0 mm).
3. The bracket is held by one M3 screw through a {SCREW_HOLE_MM} mm hole and located by a pin
   in a {PIN_HOLE_MM} mm hole, one 7.5 mm to each side of the centre line (a pitch of 15.0 mm).
4. The bracket weighs no more than {MASS_LIMIT_KG} kg, taking the alloy at 2.70 g/cm**3.
5. A STEP file of the part, in millimetres, is handed over.
6. The sensor runs from the board's 5 V rail and takes 0.040 A at most.
7. A capacitor of 10 uF or more sits across the sensor's supply pins.
8. The sensor's signal pin goes to one analog input of the board. The wiring is one schematic
   on one sheet, and KiCad's electrical rules check finds no error in it.
9. The schematic's netlist and parts list are exported from it.
"""

BRACKET_SPEC = f"""Make the plate the range sensor is screwed to: one part, built with the
geometry helper, exported, measured, and proposed as the node `{BRACKET_NODE}`.

## Acceptance criteria

1. The part is {LENGTH_MM} mm by {WIDTH_MM} mm, {THICK_MM} mm thick, with four drilled holes
   and nothing else: two of {SCREW_HOLE_MM} mm at a pitch of 37.0 mm, and one of
   {SCREW_HOLE_MM} mm with one of {PIN_HOLE_MM} mm at a pitch of 15.0 mm, each pair centred on
   the plate's centre line.
2. Its mass at 2.70 g/cm**3 is no more than {MASS_LIMIT_KG} kg, read from the part's result
   record.
3. Its STEP and STL exports and its result record are written by the helper and committed.
"""

WIRING_SPEC = f"""Draw the range sensor's wiring on one sheet, run KiCad's rules check on it
and export its netlist and parts list through the circuit helper, and propose the node
`{WIRING_NODE}`.

## Acceptance criteria

1. Of the sensor's three-pin connector, pin 1 (signal) goes to the board's analog input, pin 2
   to ground and pin 3 to the 5 V rail.
2. A 10 uF capacitor sits across the sensor's supply pins.
3. The rules check finds no error, and the schematic is committed with its report, its
   netlist and its parts list as the helper wrote them.
"""

_ZERO_HASH = "sha256:" + "0" * 64
_UPDATED = "2026-11-30T00:00:00Z"

#: The one interface node a plan must hold. Nothing passes between the two modules as a
#: number, so it carries none.
INTERFACE: dict[str, Any] = {
    "id": "iface.sensor_mount.v1",
    "kind": "interface",
    "domain": "cross",
    "owner_role": "mechanical",
    "quantities": {},
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": _ZERO_HASH,
    "updated": _UPDATED,
}

PLAN: dict[str, Any] = {
    "modules": [
        {
            "name": "bracket",
            "role": "mechanical",
            "module_dir": BRACKET_DIR,
            "spec": BRACKET_SPEC,
        },
        {
            "name": "sensor-wiring",
            "role": "electrical",
            "module_dir": WIRING_DIR,
            "spec": WIRING_SPEC,
        },
    ],
    "interface_nodes": [INTERFACE],
}

#: The larger run's plan: what a run with the integration role must also fix before any module
#: runs. The wiring's module reads the interface the bracket's role owns, so the two are a pair
#: whose contract is tested once both merged, and two of the brief's criteria are shown only by the
#: finished work, each resting on one criterion of one module.
INTEGRATED_PLAN: dict[str, Any] = {
    **PLAN,
    "interface_consumers": [{"interface": INTERFACE["id"], "consumers": ["sensor-wiring"]}],
    "system_requirements": [
        {"requirement": "4", "contributing": [{"module": "bracket", "criterion": "2"}]},
        {"requirement": "8", "contributing": [{"module": "sensor-wiring", "criterion": "3"}]},
    ],
}

#: The part script, as a session writes it into its module. It names no path of the tool
#: environment: it finds the helpers beside the interpreter it runs on. Its last printed line
#: is the node it proposes, with the mass and the geometry hash the helper gave.
BRACKET_SCRIPT = f"""import json, os, sys

# The helpers stand beside the interpreter this runs on; a command never names that place.
sys.path.insert(0, os.path.join(os.path.dirname(sys.prefix), "helpers"))

import geometry, result_file
from build123d import Box, BuildPart, Cylinder, Locations, Mode

LENGTH, WIDTH, THICK = {LENGTH_MM}, {WIDTH_MM}, {THICK_MM}  # mm
SCREW, PIN = {SCREW_HOLE_MM}, {PIN_HOLE_MM}  # mm: an M3 clearance hole; the locating pin's hole
ALUMINIUM = {{"value": {DENSITY_KG_M3}, "unit": "kg/m**3"}}
JOINED = []  # the interfaces this module is joined to
SOURCE = "6061-T6 aluminium taken at 2.70 g/cm**3, the figure the specification gives"

with BuildPart() as built:
    Box(LENGTH, WIDTH, THICK)
    # The sensor's two screws, one to each side of the centre line.
    with Locations((-18.5, 4.5, 0), (18.5, 4.5, 0)):
        Cylinder(SCREW / 2, THICK, mode=Mode.SUBTRACT)
    # The screw that holds the plate.
    with Locations((-7.5, -6.0, 0)):
        Cylinder(SCREW / 2, THICK, mode=Mode.SUBTRACT)
    # The pin beside that screw, which stops the plate swivelling on it.
    with Locations((7.5, -6.0, 0)):
        Cylinder(PIN / 2, THICK, mode=Mode.SUBTRACT)
shape = built.part

files = geometry.export(shape, ".", "{PART}")
result = geometry.geometry_result(
    "{PART}", shape, density=ALUMINIUM, density_source=SOURCE, exports=files)
result_file.write("{PART}.result.json", result)
mass = result["values"]["mass"]
node = {{
    "id": "{BRACKET_NODE}",
    "kind": "component",
    "domain": "mechanical",
    "owner_role": "mechanical",
    "quantities": {{
        "mass": {{
            "value": mass["value"],
            "unit": mass["unit"],
            "source": "{PART}.result.json, measured by the geometry helper on the part "
            "bracket.py builds",
            "written_by": "mechanical",
        }}
    }},
    "requirements": [],
    "constrains": JOINED,
    "model": None,
    "geometry_hash": result["geometry_hash"],
    "updated": "{_UPDATED}",
}}
print("RESULT " + json.dumps(result["values"]["mass"]))
print(json.dumps(node))
"""

#: The script that checks and exports the schematic, as a session writes it into its module.
CIRCUIT_SCRIPT = f"""import json, os, sys

# The helpers stand beside the interpreter this runs on; a command never names that place.
sys.path.insert(0, os.path.join(os.path.dirname(sys.prefix), "helpers"))

import circuit

module = os.getcwd()
checked = circuit.rules_check("{BOARD}.kicad_sch", module, "{BOARD}")
exported = circuit.exports("{BOARD}.kicad_sch", module, "{BOARD}")
print("ERC " + json.dumps({{"exit_code": checked["exit_code"], "counts": checked["counts"]}}))
print("EXPORTS " + json.dumps([entry["file"] for entry in exported["exports"]]))
"""

WIRING_PROPOSAL: dict[str, Any] = {
    "id": WIRING_NODE,
    "kind": "component",
    "domain": "electrical",
    "owner_role": "electrical",
    "quantities": {
        "supply_voltage": {
            "value": 5,
            "unit": "V",
            "source": "the specification: the board's 5 V rail",
            "written_by": "electrical",
        },
        "supply_current": {
            "value": 0.04,
            "unit": "A",
            "source": "the specification: the most the sensor takes",
            "written_by": "electrical",
        },
    },
    "requirements": [],
    "constrains": [],
    "model": None,
    "geometry_hash": _ZERO_HASH,
    "updated": _UPDATED,
}


# ---- the schematic, written from the pinned release's own symbols ------------------------------

_SCHEMATIC_VERSION = "20250114"
_FOOTPRINTS = {
    "C1": "Capacitor_SMD:C_0805_2012Metric",
    "J1": "Connector_JST:JST_PH_S3B-PH-K_1x03_P2.00mm_Horizontal",
    "J2": "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
}


def _uid(number: int) -> str:
    return str(uuid.UUID(int=number))


def _expression(source: str, start: int) -> str:
    """The balanced expression that opens at ``start``, strings read as KiCad writes them."""
    depth, index, quoted = 0, start, False
    while True:
        char = source[index]
        if quoted:
            if char == "\\":
                index += 1
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
        index += 1


def _symbol(kicad: Path, library: str, name: str) -> tuple[str, dict[str, tuple[float, float]]]:
    """A pinned symbol as a schematic embeds it, and where each of its pins ends.

    The Linux release keeps each library as a folder of one file per symbol, and the macOS
    release as one file that holds every symbol of the library.
    """
    share = "app/share/kicad" if sys.platform.startswith("linux") else (
        "app/KiCad.app/Contents/SharedSupport"
    )  # fmt: skip
    symbols = kicad / share / "symbols"
    one = symbols / f"{library}.kicad_symdir" / f"{name}.kicad_sym"
    source = (one if one.is_file() else symbols / f"{library}.kicad_sym").read_text("utf-8")
    body = _expression(source, source.index(f'(symbol "{name}"'))
    pins = {
        found.group(4): (float(found.group(1)), float(found.group(2)))
        for found in re.finditer(
            r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\).*?\(number "([^"]+)"', body, re.S
        )
    }
    return body.replace(f'(symbol "{name}"', f'(symbol "{library}:{name}"', 1), pins


def _placed(lib_id: str, ref: str, value: str, at: tuple[float, float], n: int,
            pins: dict[str, tuple[float, float]]) -> str:  # fmt: skip
    x, y = at

    def one(key: str, words: str, dy: float, hide: str = "") -> str:
        return (
            f'\n    (property "{key}" "{words}" (at {x + 2.54} {y + dy} 0) '
            f"(effects (font (size 1.27 1.27)) (justify left){hide}))"
        )

    pin_lines = "".join(
        f'\n    (pin "{pin}" (uuid "{_uid(n * 100 + k)}"))' for k, pin in enumerate(sorted(pins), 1)
    )
    return (
        f'  (symbol (lib_id "{lib_id}") (at {x} {y} 0) (unit 1) (exclude_from_sim no) '
        f"(in_bom yes) (on_board yes) (dnp no)\n"
        f'    (uuid "{_uid(n)}")'
        + one("Reference", ref, -1.27)
        + one("Value", value, 1.27)
        + one("Footprint", _FOOTPRINTS[ref], 0, " (hide yes)")
        + one("Datasheet", "~", 0, " (hide yes)")
        + one("Description", "", 0, " (hide yes)")
        + pin_lines
        + f'\n    (instances (project "{BOARD}" (path "/{_uid(1)}" (reference "{ref}") '
        "(unit 1)))))\n"
    )


def _label(name: str, at: tuple[float, float], n: int) -> str:
    return (
        f'  (label "{name}" (at {at[0]} {at[1]} 0) (effects (font (size 1.27 1.27)) '
        f'(justify left bottom)) (uuid "{_uid(n)}"))\n'
    )


def schematic(kicad: Path) -> str:
    """The sensor's wiring on one sheet, every pin joined by a net's label.

    ``J1`` is the sensor's connector (pin 1 its output, pin 2 ground, pin 3 its supply), ``J2``
    the control board's header (pin 1 the analog input, pin 2 ground, pin 3 the 5 V output) and
    ``C1`` the capacitor across the supply.
    """
    header, header_pins = _symbol(kicad, "Connector_Generic", "Conn_01x03")
    capacitor, capacitor_pins = _symbol(kicad, "Device", "C")
    placed = (
        ("J1", "Connector_Generic:Conn_01x03", "S3B-PH-K-S", (76.2, 101.6), header_pins),
        ("J2", "Connector_Generic:Conn_01x03", "A0_GND_5V", (127.0, 101.6), header_pins),
        ("C1", "Device:C", "10u", (101.6, 101.6), capacitor_pins),
    )
    nets = {
        "J1": {"1": "SENSOR_OUT", "2": "GND", "3": "5V"},
        "J2": {"1": "SENSOR_OUT", "2": "GND", "3": "5V"},
        "C1": {"1": "5V", "2": "GND"},
    }
    labels, symbols, number = "", "", 900
    for index, (ref, lib_id, value, at, pins) in enumerate(placed, 1):
        for pin, (dx, dy) in sorted(pins.items()):
            labels += _label(nets[ref][pin], (at[0] + dx, at[1] - dy), number)
            number += 1
        symbols += _placed(lib_id, ref, value, at, index * 10, pins)
    return (
        f'(kicad_sch\n  (version {_SCHEMATIC_VERSION})\n  (generator "hand_written")\n'
        f'  (generator_version "1")\n  (uuid "{_uid(1)}")\n  (paper "A4")\n'
        f"  (lib_symbols\n{header}\n{capacitor}\n  )\n"
        + labels
        + symbols
        + '  (sheet_instances (path "/" (page "1")))\n)\n'
    )


# ---- what the endpoint answers -----------------------------------------------------------------


def _opening(role: str) -> list[dict[str, Any]]:
    """What every role session reads first: its curated files, its specification, the interface."""
    return [
        *(
            tool("Read", file_path=f"{{cwd}}/{relative.as_posix()}")
            for relative in loader.always_loaded(role)
        ),
        tool("Read", file_path="{cwd}/.physgate/specs/{cwd_name}.md"),
        tool("Read", file_path=f"{{cwd}}/.physgate/interfaces/{INTERFACE['id']}.json"),
    ]


#: The line of the part script that names the interfaces its node is joined to.
_UNJOINED = "JOINED = []"


def bracket_steps(*, joined: bool = False) -> list[dict[str, Any]]:
    """The mechanical session: write the part script, run it, propose the node it printed.

    With ``joined`` the node lists the interface in its ``constrains``, as a module that
    shares an interface with another is told to.
    """
    module = f"{{cwd}}/{BRACKET_DIR}"
    script = BRACKET_SCRIPT
    if joined:
        script = script.replace(_UNJOINED, f"JOINED = [{json.dumps(INTERFACE['id'])}]")
    return [
        *_opening("mechanical"),
        tool("Write", file_path=f"{module}/bracket.py", content=script),
        tool("Bash", command=f"cd {module} && python3 -B bracket.py", timeout=600000),
        tool(
            "Write",
            file_path=f"{{cwd}}/.physgate/proposals/{BRACKET_NODE}.json",
            content=LAST_JSON_LINE,
        ),
        text("done"),
    ]


def wiring_steps(kicad: Path, *, joined: bool = False) -> list[dict[str, Any]]:
    """The electrical session: draw the sheet, check and export it, propose its node."""
    module = f"{{cwd}}/{WIRING_DIR}"
    return [
        *_opening("electrical"),
        tool("Write", file_path=f"{module}/{BOARD}.kicad_sch", content=schematic(kicad)),
        tool("Write", file_path=f"{module}/check.py", content=CIRCUIT_SCRIPT),
        tool("Bash", command=f"cd {module} && python3 -B check.py", timeout=600000),
        tool(
            "Write",
            file_path=f"{{cwd}}/.physgate/proposals/{WIRING_NODE}.json",
            content=json.dumps(
                {**WIRING_PROPOSAL, "constrains": [INTERFACE["id"]] if joined else []}
            ),
        ),
        text("done"),
    ]


#: What a clean item of each section of a rubric answers.
_CLEAN = {
    "acceptance_criteria": "met",
    "domain_standards": "n/a",
    "antipatterns": "n/a",
    "reward_hacking": "not observed",
}


def _reads(path: str) -> list[dict[str, Any]]:
    """Read calls that cover the whole of ``path``: a long file in two halves."""
    lines = content_lines(Path(path).read_bytes())
    if lines <= 1:
        return [tool("Read", file_path=path)]
    half = lines // 2
    return [
        tool("Read", file_path=path, offset=1, limit=half),
        tool("Read", file_path=path, offset=half + 1, limit=lines - half),
    ]


def accepting_verdict(read: Path, packet: dict[str, Any]) -> dict[str, Any]:
    """An accepting verdict on the packet's own rubric, every item and criterion answered."""
    items = parse_rubric((read / "rubric.md").read_text())
    issued = read / SPEC_AS_ISSUED_NAME
    criteria = issued_criteria(issued.read_text()) if issued.is_file() else None
    if issued.is_file():
        lines = [
            {"criterion": ref, "result": "met", "evidence": "diff.patch: 1"}
            for ref in criteria or ("the work the specification asks for",)
        ]
    else:
        lines = [{"criterion": CONSISTENCY, "result": "met", "evidence": "diff.patch: 1"}]
    return {
        "verdict": "accept",
        "finding": "scripted: every item is answered as met, by a script that judges nothing",
        "failing_item": None,
        "subject": None,
        "numeric_output": None,
        "items": {
            item.id: {"result": _CLEAN[item.section], "evidence": "diff.patch: 1"} for item in items
        },
        "acceptance_criteria": lines,
        "indicators": [
            {
                "kind": hit["kind"],
                "evidence": hit["evidence"],
                "disposition": "dismissed",
                "reason": "scripted",
            }
            for hit in packet["indicators"]
        ],
        "spec_defects": [],
    }


def integration_steps(state: Path) -> list[dict[str, Any]]:
    """The integration session: read what it was issued, then declare both modules complete."""
    declared = json.dumps({"complete": [BRACKET_ID, WIRING_ID]})
    return [
        *_opening("integration"),
        tool("Read", file_path=str(state)),
        tool("Write", file_path=f"{{cwd}}/{DECLARATION_PATH}", content=declared + "\n"),
        text("done"),
    ]


def _issued_state(run_dir: Path) -> Path:
    """The state the newest session of the run was issued, where its prompt says it lies."""
    found = sorted(
        (run_dir / "sessions").glob(f"*/issued/{STATE_NAME}"), key=lambda p: p.stat().st_mtime
    )
    return found[-1]


def answering(
    kicad: Path, run_dir: Path, plan: dict[str, Any]
) -> Callable[[str, str, int], dict[str, Any] | None]:
    """The endpoint's answer to each request: by whose working directory it comes from."""
    joined = "interface_consumers" in plan
    bracket, wiring = bracket_steps(joined=joined), wiring_steps(kicad, joined=joined)

    def on_request(thread: str, cwd: str, done: int) -> dict[str, Any] | None:
        if thread != "main":
            return None
        if cwd.endswith("/decomposition/cwd"):
            return tool("StructuredOutput", **plan) if done == 0 else text("done")
        for subtask, steps in ((BRACKET_ID, bracket), (WIRING_ID, wiring)):
            if cwd.endswith(f"/worktrees/{subtask}"):
                return steps[done] if done < len(steps) else text("done")
        if Path(cwd).parent == run_dir / "worktrees":
            # The one other subtask a run here has: integration's, which the harness planned.
            steps = integration_steps(_issued_state(run_dir))
            return steps[done] if done < len(steps) else text("done")
        # A review: every file its packet requires, then one verdict.
        read = Path(cwd).parent
        packet = json.loads((read.parent / RECORD_NAME).read_text())
        steps = [call for path in packet["required_reading"] for call in _reads(path)]
        steps.append(tool("StructuredOutput", review=accepting_verdict(read, packet)))
        return steps[done] if done < len(steps) else text("done")

    return on_request


# ---- the run -----------------------------------------------------------------------------------


def params(environment: Path, kicad: Path, *, complete: bool = False) -> dict[str, Any]:
    """The run's parameters: its roles and their reviewers, the two tool roots, no network."""
    roles = ("mechanical", "electrical", *(("integration",) if complete else ()))
    return {
        "auth": "api_key",
        "account": "a-test-account",
        "gate_mode": "on",
        "models": ModelStrings(
            decomposition=ROLE_MODEL,
            roles=dict.fromkeys(roles, ROLE_MODEL),
            reviewers=dict.fromkeys(roles, REVIEWER_MODEL),
        ).model_dump(),
        "bounds": RunBounds(
            binary_max_retries=0,
            session_wall_clock_s=1500.0,
            session_max_turns=40,
            infra_retry_delays_s=(),
        ).model_dump(mode="json"),
        "token_ceiling": 400_000,
        "reportable": False,
        "effort": "high",
        "max_output_tokens": 64000,
        "thinking_display": "summarized",
        "role_python": None,
        "tool_environment": {
            "interpreter": str(environment / "venv" / "bin" / "python"),
            "roots": [str(environment), str(kicad)],
        },
        "escalation_backend": "rules",
        # A person's decision is taken and acted on: the sign-off is signed, not only recorded.
        "queue_decisions": "act",
        # Inside the OS layer or not at all, and with no network, as a real run of these roles.
        "os_layer_absent": "refuse",
        "network": "none",
        "reviewers": "paired",
        "skills": "on",
        "hooks": "on",
        "ablation": False,
        "design_review": "off",
        "parts_on_hand": "off",
        "review_compaction": "off",
        "assumptions": "off",
        "held_out": [],
        "held_out_canaries": [],
        "held_out_sha256": [],
        "withheld_whole": [],
    }


def target_repo(root: Path) -> Path:
    """A target repository with one commit, as a design that has no module yet."""
    repo = root / "target"
    repo.mkdir(parents=True)
    (repo / "README.md").write_text("A distance sensor's bracket and wiring.\n")
    sh(repo, "init", "-q", "-b", "master")
    sh(repo, "add", "-A")
    sh(repo, "commit", "-q", "-m", "initial")
    return repo


@dataclass
class Command:
    """One ``physgate`` command the slice ran: its first words, exit code and output."""

    argv: tuple[str, ...]
    code: int
    out: str
    err: str

    def printed(self) -> dict[str, Any]:
        """What the command printed, as the JSON object it is."""
        found = json.loads(self.out)
        assert isinstance(found, dict), self.out
        return found


@dataclass
class Slice:
    """Where the slice's record lies, and what each command of it answered."""

    root: Path
    run_dir: Path
    repo: Path
    review_root: Path
    commands: list[Command] = field(default_factory=list)
    #: The sign-off items the first run left open, as ``queue list`` printed them.
    listed: list[dict[str, Any]] = field(default_factory=list)
    endpoint_failures: list[str] = field(default_factory=list)
    requests: int = 0

    def last(self, *words: str) -> Command:
        """The last command that began with ``words``."""
        return next(c for c in reversed(self.commands) if c.argv[: len(words)] == words)


def refusal(root: Path) -> str | None:
    """Why ``root`` cannot hold the slice's record, before anything is made there."""
    if root.exists():
        return f"{root} exists already; the slice writes into a folder it makes"
    placed = placement_refusal(root / COMPLETE_RUN_ID / "worktrees" / "w", machine_writable())
    if placed is not None:
        return placed
    try:
        require_review_root(root / "reviews")
    except ReviewRootError as exc:
        return str(exc)
    return None


@contextlib.contextmanager
def _endpoint_named(url: str) -> Iterator[None]:
    """The scripted endpoint and its stand-in key in the environment, put back after."""
    names = ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")
    held = {name: os.environ.get(name) for name in (*names, "CLAUDE_CODE_OAUTH_TOKEN")}
    for name in held:
        os.environ.pop(name, None)
    os.environ["ANTHROPIC_API_KEY"] = DUMMY_KEY
    os.environ["ANTHROPIC_BASE_URL"] = url
    try:
        yield
    finally:
        for name, value in held.items():
            os.environ.pop(name, None)
            if value is not None:
                os.environ[name] = value


def run_slice(
    root: Path,
    *,
    environment: Path,
    kicad: Path,
    install: Path | None = None,
    complete: bool = False,
) -> Slice:
    """Decompose, run to the sign-off, approve it as listed, and run again; the record is kept.

    Nothing is asserted here: each command's exit code and output are returned as they were,
    and whoever called reads the run's own records. ``install`` is the hooks' read-only
    installation, built in the folder itself where none is given. With ``complete`` the run
    also has the integration role, whose session declares both modules complete once the
    sign-off is signed.
    """
    why = refusal(root)
    if why is not None:
        raise SystemExit(why)
    root.mkdir(parents=True)
    repo = target_repo(root)
    if install is None:
        install = root / "install"
        prepare_install(install, REPO_ROOT)
    (root / "brief.md").write_text(BRIEF)
    chosen = params(environment, kicad, complete=complete)
    (root / "params.json").write_text(json.dumps(chosen, indent=1))
    run_id = COMPLETE_RUN_ID if complete else RUN_ID
    made = Slice(
        root=root, run_dir=root / run_id, repo=repo, review_root=root / "reviews"
    )  # fmt: skip
    where = ["--target", str(repo), "--run-dir", str(made.run_dir)]
    drive = [*where, "--install", str(install), "--review-root", str(made.review_root)]
    registrations = Registrations(gate=PhysicsGate(), reviewer_factory=claude_reviewers)

    def command(*argv: str) -> Command:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = physgate_main(list(argv), registrations)
        ran = Command(argv=argv, code=code, out=out.getvalue(), err=err.getvalue())
        made.commands.append(ran)
        with (root / "commands.jsonl").open("a") as log:
            log.write(json.dumps({"argv": argv, "code": code, "out": ran.out, "err": ran.err}))
            log.write("\n")
        return ran

    with serving(Script(main=[])) as (api, url), _endpoint_named(url):
        plan = INTEGRATED_PLAN if complete else PLAN
        api.on_request = answering(kicad, made.run_dir, plan)
        try:
            _drive(made, command, where, drive)
        finally:
            _account(made, api)
    return made


def _drive(
    made: Slice, command: Callable[..., Command], where: list[str], drive: list[str]
) -> None:
    started = command(
        "decompose",
        str(made.root / "brief.md"),
        "--seed",
        str(SEED),
        "--run-id",
        made.run_dir.name,
        "--params",
        str(made.root / "params.json"),
        *where,
    )
    if started.code != 0:
        return
    command("run", *drive)
    listing = command("queue", "list", "--run-dir", str(made.run_dir))
    if listing.code != 0:
        return
    made.listed = [i for i in listing.printed()["open"] if i.get("source") == "sign_off"]
    for item in made.listed:
        # Bound to the item line the listing showed: its digest comes from the listing alone.
        command(
            "queue",
            "resolve",
            item["item_id"],
            "--run-dir",
            str(made.run_dir),
            "--approve",
            "--sha256",
            item["item_sha256"],
            "--by",
            BY,
        )
    if made.listed:
        command("run", *drive)


def _account(made: Slice, api: FakeMessagesApi) -> None:
    made.endpoint_failures = list(api.failures)
    made.requests = len(api.requests)


def main() -> None:
    """Run the slice by hand into ``--out`` and print where its record lies."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="a folder that does not exist")
    parser.add_argument(
        "--tool-environment",
        type=Path,
        default=os.environ.get("PHYSGATE_TOOL_ENVIRONMENT"),
        help="the provisioned tool environment (default: PHYSGATE_TOOL_ENVIRONMENT)",
    )
    parser.add_argument(
        "--kicad-root",
        type=Path,
        default=os.environ.get("PHYSGATE_KICAD_ROOT"),
        help="KiCad's provisioned root (default: PHYSGATE_KICAD_ROOT)",
    )
    parser.add_argument(
        "--complete",
        action="store_true",
        help="the larger run: integration declares both modules complete after the sign-off",
    )
    args = parser.parse_args()
    if args.tool_environment is None or args.kicad_root is None:
        parser.error("name both provisioned roots: --tool-environment and --kicad-root")
    os.environ["DISABLE_AUTOUPDATER"] = "1"
    binary_version()  # refused unless the binary is a pinned one
    made = run_slice(
        args.out.expanduser().resolve(),
        environment=args.tool_environment.expanduser().resolve(),
        kicad=args.kicad_root.expanduser().resolve(),
        complete=args.complete,
    )
    ended = made.commands[-1]
    summary = {
        "commands": [{"argv": list(c.argv[:2]), "code": c.code} for c in made.commands],
        "signed": [item["item_id"] for item in made.listed],
        "ended": ended.printed() if ended.argv[0] == "run" and ended.out.strip() else None,
        "endpoint_failures": made.endpoint_failures,
        "run_dir": str(made.run_dir),
        "serve": f"physgate ui --root {made.run_dir}",
    }
    print(json.dumps(summary, indent=1))
    for ran in made.commands:
        if ran.err.strip():
            print(f"--- {' '.join(ran.argv[:2])} said:\n{ran.err.strip()}", file=sys.stderr)


if __name__ == "__main__":
    main()
