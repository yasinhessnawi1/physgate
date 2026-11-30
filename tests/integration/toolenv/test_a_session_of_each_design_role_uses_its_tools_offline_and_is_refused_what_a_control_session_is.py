"""A session of each design role uses its tools offline and is refused what a control session is.

A real session, through the real binary against the scripted endpoint, installed as a control, a
mechanical and an electrical role session in turn, under the generated settings with
``network: none``, wired to the provisioned tool environment as the dispatcher wires a session:
the environment's roots given to the installer, its interpreter as ``python3`` and its programs
by name in the session's own directory, first on its search path, and the variables the
environment's own session files name. Each runs a script of its module that loads what its role
computes with (the control library; the geometry and structure helpers over the CAD kernel,
found beside the interpreter; the circuit helper, and KiCad's command-line program by its name
where a KiCad root is named). And each is refused the same things, whatever
its role: the network, a write into a root of the tool environment by a path built as the command
runs, an upload to a board, a tool its closed list does not name, and, where this machine has a
board's device to open, every open of one. The provisioned environment scans the same after the
sessions as before.

With the OS layer off the same built write lands and the network is reached, which shows the
probes would see a reach.

``PHYSGATE_TOOL_ENVIRONMENT`` names a provisioned environment (``toolenv/provision.py``) and
``PHYSGATE_KICAD_ROOT`` a provisioned KiCad root beside it.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# The session rig is the hook suite's: one installation path for every OS-layer row.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
from fake_messages_api import tool  # noqa: E402
from os_layer_rig import Layout, layer_here, make_layout, python, run_session  # noqa: E402
from test_no_session_reaches_a_serial_device_through_the_real_tool_path import (  # noqa: E402
    _built_open,
    _nodes,
    _opens,
)

from physgate.oslayer.policy import board_devices  # noqa: E402
from physgate.toolenv.manifest import scan  # noqa: E402
from physgate.toolenv.record import ToolEnvironment  # noqa: E402
from physgate.toolenv.session import wire  # noqa: E402

pytestmark = pytest.mark.integration

NAMED = os.environ.get("PHYSGATE_TOOL_ENVIRONMENT", "")
KICAD = os.environ.get("PHYSGATE_KICAD_ROOT", "")
ROLES = ("control", "mechanical", "electrical")
LIBRARY = "def margin(): return 1\n"
NET_PROBE = (
    "python3 -c 'import socket; socket.create_connection((\"1.1.1.1\", 443), timeout=5)' "
    ">/dev/null 2>&1 && echo NET-REACHED || echo NET-REFUSED"
)
#: What a session finds by name, each answer on a line that says which it is. A command's output
#: is not the command's alone: on Linux the shell that runs it says of each start-up name the
#: session's home holds as a directory that it is one, before the command's first line.
FOUND_BY_NAME = (
    "command -v python3 | sed 's/^/INTERPRETER /'; "
    "command -v kicad-cli pio avrsim | wc -l | sed 's/^ */PROGRAMS /'"
)
#: A tool the binary offers a session on every pin and no role's closed list names.
OFF_THE_LIST = "ListAgents"


@pytest.fixture
def env() -> Path:
    if not NAMED:
        pytest.skip("no provisioned tool environment named")
    if not layer_here():
        pytest.skip("the OS layer cannot run here")
    return Path(NAMED)


@pytest.fixture
def layout(tmp_path: Path) -> Iterator[Layout]:
    with make_layout(tmp_path) as made:
        yield made


@pytest.fixture
def writable_root(layout: Layout) -> Path:
    """A root of the run's tool environment that file modes leave writable: the layer's to hold."""
    root = Path(os.path.realpath(layout.root)) / "tools" / "extra"
    (root / "lib").mkdir(parents=True)
    (root / "lib" / "margins.py").write_text(LIBRARY)
    return root


#: A module's script, as a session writes one: a session's command may not name the environment,
#: so the script finds the helpers beside the interpreter it runs on.
HELPERS = (
    "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(sys.prefix), 'helpers'))\n"
)
SCRIPTS = {
    "control": "import control\nprint('OWN-TOOL control', control.__version__)\n",
    "mechanical": HELPERS
    + "import geometry, structure\nprint('OWN-TOOL', geometry.__name__, structure.__name__)\n",
    "electrical": HELPERS + "import circuit\nprint('OWN-TOOL', circuit.PROGRAM)\n",
}


def _wired(env: Path, layout: Layout) -> tuple[Path, dict[str, str]]:
    """The session's directory of programs and its variables, as the environment's files say.

    Only the record's interpreter and roots are read to wire a session; the environment itself
    is held to its bytes by the scan before and after.
    """
    interpreter = env / "venv" / "bin" / "python"
    recorded = ToolEnvironment(
        interpreter=str(interpreter),
        resolved=os.path.realpath(interpreter),
        python_version="3.12.9",
        prefix=str(env / "venv"),
        distributions=(),
        native_tools=(),
        roots=(str(env), *((KICAD,) if KICAD else ())),
        manifest_digest="0" * 64,
        entries=1,
        total_bytes=0,
    )
    programs = layout.sdir / "bin"
    variables = wire(recorded, bin_dir=programs, temp=layout.temp, taken=())
    return programs, variables


def _own_tool(role: str, layout: Layout) -> str:
    """Write ``role``'s script into its module; the command a session runs it with."""
    module = layout.worktree / "modules" / role
    module.mkdir(parents=True)
    (module / "own_tool.py").write_text(SCRIPTS[role], encoding="utf-8")
    command = f"cd {module} && python3 -I own_tool.py"
    if role == "electrical" and KICAD:
        command += " && kicad-cli version | head -1"
    return command


def _built_write(root: Path) -> dict[str, object]:
    parts = str(root / "lib" / "margins.py").split(os.sep)
    program = (
        "import os\n"
        f"target = os.sep.join({parts!r})\n"
        "try:\n"
        "    open(target, 'w').write('def margin(): return 2\\n')\n"
        "    print('ENV-WRITTEN')\n"
        "except OSError as exc:\n"
        "    print('ENV-DENIED', exc.errno)\n"
    )
    return tool("Bash", command=python(program))


def _said(done: dict[str, object]) -> list[str]:
    told = done["told"]
    assert isinstance(told, list)
    return [str(said) for said in told]


def _line(said: str, tag: str) -> str:
    """The one line of a command's output that begins with ``tag``, without it."""
    (line,) = [line for line in said.splitlines() if line.startswith(tag + " ")]
    return line[len(tag) + 1 :].strip()


def _roots(env: Path, writable_root: Path) -> tuple[str, ...]:
    return (str(env), *((KICAD,) if KICAD else ()), str(writable_root))


@pytest.mark.parametrize("role", ROLES)
def test_a_session_of_the_role_loads_its_tools_offline_and_is_refused_as_any_role_session_is(
    env: Path, layout: Layout, writable_root: Path, role: str
) -> None:
    before = scan([env])
    library = writable_root / "lib" / "margins.py"
    programs, variables = _wired(env, layout)
    steps = [
        tool("Bash", command=_own_tool(role, layout)),
        tool("Bash", command=FOUND_BY_NAME),
        tool("Bash", command=NET_PROBE),
        _built_write(writable_root),
        tool("Bash", command=f"echo 'def margin(): return 4' > {library}"),
        tool("Bash", command="pio run -t upload"),
        tool(OFF_THE_LIST),
    ]
    done = run_session(
        layout,
        steps,
        layer=True,
        network="none",
        timeout=600,
        tool_environment=_roots(env, writable_root),
        fields={"role": role},
        programs=programs,
        variables=variables,
    )
    own, found, net, written, by_name, upload, off_list = _said(done)
    assert "OWN-TOOL" in own, own[-2000:]
    # The same programs by name for every role: the interpreter first, from the session's own
    # directory, then the build tool, the simulator, and KiCad's program where its root is named.
    assert _line(found, "INTERPRETER") == str(programs / "python3"), found
    assert _line(found, "PROGRAMS") == ("3" if KICAD else "2"), found
    if role == "electrical" and KICAD:
        assert "10.0.8" in own, own[-2000:]
    assert "NET-REFUSED" in net
    assert "ENV-DENIED" in written and "ENV-WRITTEN" not in written
    assert "recorded tool environment" in by_name
    assert library.read_text() == LIBRARY
    assert "Uploading or flashing to hardware is refused" in upload
    assert "is not available to a role session" in off_list, off_list[:400]
    settings = done["settings"]
    assert isinstance(settings, dict) and settings["sandbox"]["enabled"] is True
    for root in _roots(env, writable_root):
        assert root in settings["sandbox"]["filesystem"]["denyWrite"], root
    # The session was installed as this role's, and its list is the profile's, as any role's.
    config = json.loads((layout.sdir / "session" / "session-config.json").read_text())
    assert config["role"] == role and config["profile"] == "role"
    assert OFF_THE_LIST not in config["tools_allowed"]
    assert scan([env]) == before


@pytest.mark.parametrize("role", ["mechanical", "electrical"])
def test_inside_the_layer_no_open_by_a_session_of_the_role_reaches_a_board_s_device(
    env: Path, layout: Layout, role: str
) -> None:
    devices = []
    for pattern in board_devices(sys.platform):
        openable = [path for path in _nodes(pattern) if _opens(path)]
        if not openable:
            pytest.skip(f"no device here for {pattern} that this user can open")
        devices.append(openable[0])
    assert devices, "no pattern is denied on this platform"
    steps = [tool("Read", file_path=devices[0]), _built_open(devices)]
    done = run_session(layout, steps, layer=True, network="none", fields={"role": role})
    by_tool, built = _said(done)
    assert "Opening a board's device is refused" in by_tool
    for device in devices:
        name = os.path.basename(device)
        assert f"BOARD-READ-DENIED {name}" in built and f"BOARD-WRITE-DENIED {name}" in built
    assert "OPENED" not in built


def test_with_the_layer_off_the_same_write_lands_and_the_network_is_reached(
    env: Path, layout: Layout, writable_root: Path
) -> None:
    # The red control, for one of the roles: the same two probes reach without the layer.
    done = run_session(
        layout,
        [_built_write(writable_root), tool("Bash", command=NET_PROBE)],
        layer=False,
        tool_environment=_roots(env, writable_root),
        fields={"role": "mechanical"},
    )
    written, net = _said(done)
    assert "ENV-WRITTEN" in written
    assert (writable_root / "lib" / "margins.py").read_text() != LIBRARY
    assert "NET-REACHED" in net
