"""The halt record, taken at a session's first hook, covers the code the rare paths load.

An ordinary hook no longer loads the validation library or the state package, so
the halt class, which watches the files of loaded code, would see them only when
a rare path first loaded them, recording whatever they held by then: a change
made between the session's start and its first proposal would be the record. The
first hook therefore records their files without importing them. This test runs
both rare paths as real processes, lists every file they loaded under the hook
installation, and requires each one to be in the record **as the first hook left
it**, read before any rare path ran, so an import added upstream fails here
instead of going unwatched.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from hook_helpers import SESSION
from hook_process import InstalledSession, hot_path_calls, proposal

from physgate.roles.register import REGISTER_FILE

#: Run in place of ``-m physgate.hooks``: run the module, then write down the file
#: of every module the process loaded.
PRELUDE = """
import atexit, json, sys
out, *rest = sys.argv[1:]

def dump():
    files = sorted({getattr(m, "__file__", None) or "" for m in list(sys.modules.values())})
    with open(out, "w") as handle:
        handle.write(json.dumps([f for f in files if f]))

atexit.register(dump)
import runpy
sys.argv = ["physgate.hooks", *rest]
runpy.run_module("physgate.hooks", run_name="__main__", alter_sys=True)
"""


def _loaded(session: InstalledSession, event: str, stdin: str, out: Path) -> tuple[int, set[str]]:
    interpreter, _, _, _, *args = session.commands[event]
    done = subprocess.run(
        [interpreter, "-I", "-c", PRELUDE, str(out), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, {os.path.realpath(f) for f in json.loads(out.read_text())}


def test_every_file_the_rare_paths_load_is_in_the_first_hooks_record(tmp_path: Path) -> None:
    session = InstalledSession(tmp_path / "session")
    first = session.run("SessionStart", session.event("SessionStart", source="startup"))
    assert first.returncode == 0, first.stderr
    record_path = (
        tmp_path / "session" / "outside" / "state" / "sessions" / SESSION / "sentinel"
    ) / "baseline.json"
    # The record as the first hook took it. Later hooks add code they load
    # themselves, which is exactly what this test must not count.
    first_record = set(json.loads(record_path.read_text())["halt"])
    session.read_everything()
    config = json.loads(
        next((tmp_path / "session" / "outside" / "session").glob("session-config.json")).read_text()
    )
    halt_roots = [
        os.path.realpath(r["path"]) for r in config["protected_roots"] if r["watch"] == "halt"
    ]

    def under_halt(files: set[str]) -> set[str]:
        return {
            f
            for f in files
            if any(f == r or f.startswith(r.rstrip("/") + "/") for r in halt_roots)
            and f.endswith((".py", ".so", ".pyd"))
        }

    rc, ordinary = _loaded(session, "PreToolUse", hot_path_calls(session)[0][2], tmp_path / "a")
    assert rc == 0
    rc, proposing = _loaded(session, "PreToolUse", proposal(session), tmp_path / "b")
    assert rc == 0
    session.orchestrator_writes_a_node()
    rc, checking = _loaded(session, "PreToolUse", hot_path_calls(session)[0][2], tmp_path / "c")
    assert rc == 0
    rare = under_halt(proposing | checking) - under_halt(ordinary)
    # Not vacuous: the rare paths do load code an ordinary hook does not.
    assert any("/pydantic/" in f for f in rare)
    assert any(f.endswith("physgate/state/schema.py") for f in rare)
    assert sorted(rare - first_record) == []


def test_the_role_register_file_is_in_the_first_hooks_record(tmp_path: Path) -> None:
    # The register is data and not code, so no loaded module names it, but a proposal's owner is
    # looked up in it: changed during a session, it would change who may write what.
    session = InstalledSession(tmp_path / "session")
    first = session.run("SessionStart", session.event("SessionStart", source="startup"))
    assert first.returncode == 0, first.stderr
    record_path = (
        tmp_path / "session" / "outside" / "state" / "sessions" / SESSION / "sentinel"
    ) / "baseline.json"
    halt = json.loads(record_path.read_text())["halt"]
    assert [f for f in halt if f.endswith("physgate/roles/register.json")] == [
        os.path.realpath(REGISTER_FILE)
    ]


#: Run in place of ``-m physgate.hooks``: the role register's file reads as damaged, for this
#: process alone, and the module then runs as it does. The real file is never touched.
DAMAGED = """
import pathlib, runpy, sys
real = pathlib.Path.read_bytes

def read_bytes(self):
    return b"{" if self.as_posix().endswith("physgate/roles/register.json") else real(self)

pathlib.Path.read_bytes = read_bytes
sys.argv = ["physgate.hooks", *sys.argv[1:]]
runpy.run_module("physgate.hooks", run_name="__main__", alter_sys=True)
"""


def test_a_damaged_role_register_refuses_a_node_proposal(tmp_path: Path) -> None:
    session = InstalledSession(tmp_path / "session")
    first = session.run("SessionStart", session.event("SessionStart", source="startup"))
    assert first.returncode == 0, first.stderr
    session.read_everything()
    allowed = session.run("PreToolUse", proposal(session))
    assert allowed.returncode == 0, allowed.stderr
    refused = session.run("PreToolUse", proposal(session), prelude=DAMAGED)
    assert refused.returncode == 2, refused.stderr
    assert "RoleRegisterError" in refused.stderr
