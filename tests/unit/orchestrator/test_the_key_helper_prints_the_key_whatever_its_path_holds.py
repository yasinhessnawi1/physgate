"""The helper that hands a session its key works in any run directory, whatever its path holds.

The helper is a shell script that names the key's file. A path with an apostrophe (a volume named
after a person) used to end the quotes around it, so the script printed nothing and the person was
told of a refused credential that was fine.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from physgate.orchestrator.credentials import remove_secrets, write_key_helper

KEY = "made-up-key-not-a-credential"


@pytest.mark.parametrize("name", ["plain", "o'neil run", 'a $(touch planted) `b` \\ "c"'])
def test_the_helper_prints_the_key(tmp_path: Path, name: str) -> None:
    session = tmp_path / name
    (session / "state").mkdir(parents=True)
    helper = write_key_helper(session / "state", KEY, place="role_session")
    try:
        done = subprocess.run([str(helper)], cwd=tmp_path, capture_output=True, text=True)
        assert (done.returncode, done.stdout, done.stderr) == (0, KEY, "")
        assert not (tmp_path / "planted").exists()
    finally:
        remove_secrets(session / "state", session / "config")
