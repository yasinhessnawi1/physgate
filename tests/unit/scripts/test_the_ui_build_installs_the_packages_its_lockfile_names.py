"""A pull can add a UI package. The build installs it first, and installs nothing otherwise."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "build-ui.sh"


def _build(root: Path, installed: str | None, install_exit: int = 0) -> tuple[int, list[str]]:
    """Run the script in a made-up checkout with stand-ins for pnpm and uv; what it called."""
    (root / "scripts").mkdir()
    shutil.copy(SCRIPT, root / "scripts" / "build-ui.sh")
    (root / "ui").mkdir()
    (root / "ui" / "pnpm-lock.yaml").write_text("three: 0.176.0\n")
    if installed is not None:
        kept = root / "ui" / "node_modules" / ".pnpm"
        kept.mkdir(parents=True)
        (kept / "lock.yaml").write_text(installed)
    calls = root / "calls"
    tools = root / "tools"
    tools.mkdir()
    for name in ("pnpm", "uv"):
        tool = tools / name
        tool.write_text(
            f'#!/bin/sh\necho "{name} $*" >> "{calls}"\n'
            f'[ "$1" != install ] || exit {install_exit}\n'
        )
        tool.chmod(0o755)
    done = subprocess.run(
        ["bash", str(root / "scripts" / "build-ui.sh")],
        env={**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return done.returncode, calls.read_text().splitlines()


INSTALL = "pnpm install --frozen-lockfile"
BUILD = ["pnpm run build", "uv run python -m physgate.ui.assets stamp ui"]


@pytest.mark.parametrize("installed", [None, "", "three: 0.175.0\n"])
def test_missing_or_older_packages_are_installed_before_the_build(
    tmp_path: Path, installed: str | None
) -> None:
    assert _build(tmp_path, installed) == (0, [INSTALL, *BUILD])


def test_packages_that_match_the_lockfile_are_not_installed_again(tmp_path: Path) -> None:
    assert _build(tmp_path, "three: 0.176.0\n") == (0, BUILD)


def test_an_install_that_fails_ends_the_build(tmp_path: Path) -> None:
    assert _build(tmp_path, None, install_exit=3) == (3, [INSTALL])
