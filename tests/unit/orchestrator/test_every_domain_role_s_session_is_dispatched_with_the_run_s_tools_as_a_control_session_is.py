"""Every domain role's session is dispatched with the run's tools exactly as a control session is.

The dispatcher gives a session the run's recorded tool environment and tool servers, and nothing
of that is chosen by the session's role: the interpreter and each program of the environment by
name in the session's own directory, what the tools need in its temporary directory, the
environment's roots (read and run, written by none), the servers the OS layer contains, and the
directory of programs opened to the session's commands. What the installer is asked for a
mechanical, an electrical or a firmware session is what it is asked for a control session, but
for the role's name and the reading that name resolves to.

The installer is stood in for, so no session starts; the interpreter and the program are small
files that answer as the real ones do.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_a_run_s_tool_environment_is_measured_recorded_and_held_before_every_session import (
    PRESENT,
    _launch,
    _Rig,
    _value,
    _wired_environment,
)

from physgate.knowledge import loader
from physgate.orchestrator.tool_environment import measure_named
from physgate.toolenv.record import ToolEnvironment

DOMAIN_ROLES = ("control", "firmware", "mechanical", "electrical")
SERVERS = ("control", "mujoco")
#: The options whose values the session's role decides, and no other option's.
BY_ROLE = ("--role", "--reading", "--always-loaded")


class _Asked:
    """What the installer was asked for one role's session, with the run's own places named."""

    def __init__(self, rig: _Rig, role: str) -> None:
        rig.request = rig.request.model_copy(update={"assigned_role": role})
        assert "installer refused" in rig.attempt()
        [argv] = rig.installs
        sdir = Path(_value(argv, "--target")[0]).parent
        [temp] = _value(argv, "--os-layer-temp")
        worktree = _value(argv, "--worktree")[0]
        self.role = _value(argv, "--role")
        self.reading = [path.removeprefix(worktree + "/") for path in _value(argv, "--reading")]
        self.always = [
            path.removeprefix(worktree + "/") for path in _value(argv, "--always-loaded")
        ]
        rest: list[str] = []
        skip = False
        for arg in argv:
            if skip:
                skip = False
            elif arg in BY_ROLE:
                skip = True
            else:
                rest.append(
                    arg.replace(str(sdir), "<session>")
                    .replace(temp, "<temp>")
                    .replace(str(rig.run_dir), "<run>")
                )
        #: Every other word the installer was given, in order.
        self.rest = rest
        self.servers = _value(argv, "--tool-server")
        self.roots = _value(argv, "--tool-environment-root")
        self.readable = [
            p.replace(str(sdir), "<session>") for p in _value(argv, "--os-layer-readable")
        ]
        self.programs = dict(rig.programs)
        self.in_temp = dict(rig.in_temp)


def _asked(
    monkeypatch: pytest.MonkeyPatch, run_dir: Path, recorded: ToolEnvironment, role: str
) -> _Asked:
    servers = tuple(_launch(name) for name in SERVERS)
    rig = _Rig(monkeypatch, run_dir, recorded, layer=PRESENT, tool_servers=servers)
    return _Asked(rig, role)


@pytest.mark.parametrize("role", DOMAIN_ROLES)
def test_a_session_of_any_domain_role_is_installed_with_the_run_s_environment_and_servers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    named = _wired_environment(tmp_path)
    root = named["roots"][0]
    asked = _asked(monkeypatch, tmp_path / "run", measure_named(named, forbidden={}), role)
    assert asked.role == [role]
    assert asked.servers == list(SERVERS)
    assert asked.roots == [root]
    assert asked.readable == ["<session>/bin"]
    # The interpreter and the environment's program by name, as its own file says; what its
    # tools need in the session's temporary directory.
    assert asked.programs == {
        "python3": f'#!/bin/sh\nexec {named["interpreter"]} "$@"\n',
        "avr-size": f"{root}/bin/avr-gcc",
    }
    assert asked.in_temp == {"core": None, "core/lib": f"{root}/lib"}
    # And the reading is the role's own.
    given = loader.session_reading(role, Path(".physgate/specs/s1.md"), skills="on")
    assert asked.reading == [str(path) for path in given.required]
    assert asked.always == [str(path) for path in given.always_loaded]
    assert f"knowledge/{role}/standards.md" in asked.always


@pytest.mark.parametrize("role", ["firmware", "mechanical", "electrical"])
def test_the_installer_is_asked_for_a_role_what_it_is_asked_for_control_but_for_name_and_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    named = _wired_environment(tmp_path)
    recorded = measure_named(named, forbidden={})
    control = _asked(monkeypatch, tmp_path / "control-run", recorded, "control")
    other = _asked(monkeypatch, tmp_path / "other-run", recorded, role)
    assert "<session>/session" in control.rest and "<temp>" in control.rest  # not vacuous
    assert "--tool-server" in control.rest and "--tool-environment-root" in control.rest
    assert other.rest == control.rest
    assert role not in " ".join(other.rest) or role == "control"
    assert (other.programs, other.in_temp) == (control.programs, control.in_temp)
    assert other.role == [role] and control.role == ["control"]
    assert other.reading != control.reading and other.always != control.always
