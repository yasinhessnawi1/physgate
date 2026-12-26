"""The hooks' installation is the locked one, and a build that fails leaves nothing in the way.

What runs in every hook is the installation's packages, so they are the versions the lock file
names, held to its hashes: the project's own version ranges let an installer take whatever is
newest on the day. A build that fails, or is stopped, removes what it made, so the next command
builds again instead of refusing a half-made directory for good. And a file in the source that git
ignores, which no build puts in an installation, is named as what it is, since building again
changes nothing.

The installer is a stand-in here, first on the search path: it writes down each command it is given
and lays out what the real one would. One test asks the real one to read the lock; the integration
tests run the rest of it.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from physgate.orchestrator import install
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.git import harness_git
from physgate.orchestrator.install import (
    build_record_path,
    prepare_install,
    require_current,
)

ROOT = Path(__file__).resolve().parents[3]
LOCKED = (
    "pydantic==2.13.5 --hash=sha256:00\n"
    "elsewhere==1.0 ; sys_platform == 'nowhere' --hash=sha256:00\n"
)

STAND_IN = r"""#!{python}
import json, os, pathlib, shutil, sys
here = pathlib.Path(__file__).parent
argv = sys.argv[1:]
with (here / "calls.jsonl").open("a") as log:
    log.write(json.dumps(argv) + "\n")
cwd = pathlib.Path.cwd()
if any((place / "pyproject.toml").exists() for place in (cwd, *cwd.parents)):
    sys.exit("the settings of a project where the command was given were read")
def stated(site, name, version):
    (site / f"{{name}}-{{version}}.dist-info").mkdir()
    said = f"Name: {{name}}\nVersion: {{version}}\n"
    (site / f"{{name}}-{{version}}.dist-info" / "METADATA").write_text(said)
fail = here / "fail"
step = argv[0] if argv[0] != "pip" else ("packages" if "-r" in argv else "project")
if step == "export":
    pathlib.Path(argv[argv.index("--output-file") + 1]).write_text({locked!r})
elif step == "venv":
    (pathlib.Path(argv[-1]) / "bin").mkdir(parents=True)
    (pathlib.Path(argv[-1]) / "bin" / "python").write_text("")
else:
    dest = pathlib.Path(argv[argv.index("--python") + 1]).parents[1]
    site = dest / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    if step == "packages":
        shutil.copy(argv[argv.index("-r") + 1], here / "given.txt")
        (site / "pydantic.py").write_text("")
        os.chmod(site / "pydantic.py", 0o444)
        for name, version in json.loads((here / "installs.json").read_text()):
            stated(site, name, version)
    else:
        package = pathlib.Path(argv[-1]) / "src" / "physgate"
        ignored = shutil.ignore_patterns("__pycache__", ".DS_Store")
        shutil.copytree(package, site / "physgate", ignore=ignored)
        stated(site, "physgate", "0.0.0")
if fail.exists() and fail.read_text() == step:
    if step == "packages":
        os.chmod(site, 0o555)
    sys.exit("no network")
"""


def installs(tools: Path, *packages: tuple[str, str]) -> None:
    """What the stand-in installer puts in for the lock, whatever the lock asks for."""
    (tools / "installs.json").write_text(json.dumps(packages))


@pytest.fixture
def tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_dir = tmp_path / "tools"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text(STAND_IN.format(python=sys.executable, locked=LOCKED))
    uv.chmod(0o755)
    installs(bin_dir, ("pydantic", "2.13.5"))
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return bin_dir


@pytest.fixture
def source(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    (root / "src" / "physgate" / "gate").mkdir(parents=True)
    (root / "src" / "physgate" / "__init__.py").write_text("")
    (root / "src" / "physgate" / "gate" / "runner.py").write_text("RUN = 1\n")
    (root / ".gitignore").write_text(".DS_Store\n")
    subprocess.run([harness_git().path, "init", "-q", str(root)], check=True)
    return root


def _calls(tools: Path) -> list[list[str]]:
    return [json.loads(line) for line in (tools / "calls.jsonl").read_text().splitlines()]


def _writable_again(dest: Path) -> None:
    for directory, _dirs, _files in os.walk(dest):
        os.chmod(directory, 0o755)


def test_the_packages_are_the_lock_s_held_to_its_hashes_and_the_project_brings_none(
    tmp_path: Path, tools: Path, source: Path
) -> None:
    dest = tmp_path / "install"
    assert prepare_install(dest, source) == dest / "bin" / "physgate"
    calls = _calls(tools)
    (export,) = [c for c in calls if c[0] == "export"]
    # The lock as it stands, refused where the project file asks for more than it holds, and
    # without the tools only a developer needs.
    assert "--frozen" not in export
    assert {"--locked", "--no-dev", "--no-emit-project"} <= set(export)
    assert export[export.index("--project") + 1] == str(source)
    packages, project = (c for c in calls if c[0] == "pip")
    assert "--require-hashes" in packages and str(source) not in packages
    assert (tools / "given.txt").read_text() == LOCKED
    assert "--no-deps" in project and project[-1] == str(source)
    for each in (packages, project):
        assert each[each.index("--link-mode") + 1] == "copy" and "--no-cache" in each
        assert each[each.index("--python") + 1] == str(dest / "bin" / "python")
    require_current(dest, source)
    _writable_again(dest)


@pytest.mark.parametrize("step", ["export", "venv", "packages", "project"])
def test_a_build_that_fails_is_removed_and_the_next_command_builds(
    tmp_path: Path, tools: Path, source: Path, step: str
) -> None:
    dest = tmp_path / "install"
    (tools / "fail").write_text(step)
    with pytest.raises(InvocationError, match="building the hook installation failed") as caught:
        prepare_install(dest, source)
    assert "no network" in caught.value.context["stderr"]
    assert not dest.exists() and not build_record_path(dest).exists()
    (tools / "fail").unlink()
    prepare_install(dest, source)
    require_current(dest, source)
    _writable_again(dest)


@pytest.mark.parametrize(
    ("packages", "said"),
    [
        ((), {"missing": "pydantic 2.13.5"}),
        ((("pydantic", "2.13.5"), ("pint", "0.26.1")), {"extra": "pint 0.26.1"}),
        ((("pydantic", "2.13.6"),), {"other_version": "pydantic 2.13.6, not 2.13.5"}),
        ((("pydantic", "2.13.5"), ("elsewhere", "1.0")), {"extra": "elsewhere 1.0"}),
    ],
    ids=["missing", "extra", "another version", "one for another platform"],
)
def test_a_build_whose_packages_are_not_the_locked_ones_is_refused_and_removed(
    tmp_path: Path,
    tools: Path,
    source: Path,
    packages: tuple[tuple[str, str], ...],
    said: dict[str, str],
) -> None:
    dest = tmp_path / "install"
    installs(tools, *packages)
    with pytest.raises(InvocationError, match="not the ones the lock file names") as caught:
        prepare_install(dest, source)
    assert caught.value.context == {"path": str(dest), **said}
    assert not dest.exists() and not build_record_path(dest).exists()


def test_a_build_stopped_at_its_last_step_is_removed_with_its_record(
    tmp_path: Path, tools: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "install"
    real = install.write_build_record

    def stopped(where: Path) -> None:
        real(where)
        raise KeyboardInterrupt

    monkeypatch.setattr(install, "write_build_record", stopped)
    with pytest.raises(KeyboardInterrupt):
        prepare_install(dest, source)
    assert not dest.exists() and not build_record_path(dest).exists()


def test_a_build_is_the_same_wherever_the_command_is_given_and_however_its_places_are_named(
    tmp_path: Path, tools: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The installer reads the settings of a project it is started in, which the lock's hashes
    # do not go with.
    (source / "pyproject.toml").write_text("[tool.uv]\nconstraint-dependencies = ['a<=1']\n")
    monkeypatch.chdir(source)
    prepare_install(Path("../install"), Path("."))
    require_current(tmp_path / "install", source)
    _writable_again(tmp_path / "install")


@pytest.mark.parametrize("drifted", [False, True], ids=["as locked", "a package not locked"])
def test_a_package_the_project_names_and_the_lock_lacks_stops_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drifted: bool
) -> None:
    # The real installer reads the lock here, with no network, nothing in its cache and no
    # interpreter that it could find by itself; the steps after it are not run.
    installer = shutil.which("uv")
    assert installer is not None
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/uv").symlink_to(installer)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setenv("HOME", str(tmp_path))
    root, dest = tmp_path / "project", tmp_path / "install"
    root.mkdir()
    for name in ("pyproject.toml", "uv.lock", "README.md", "LICENSE"):
        shutil.copy(ROOT / name, root / name)
    if drifted:
        project = root / "pyproject.toml"
        named = 'dependencies = [\n  "pydantic'
        assert named in project.read_text()
        given = named.replace("[\n", '[\n  "a-package-not-locked>=1",\n')
        project.write_text(project.read_text().replace(named, given))
    real, asked = subprocess.run, []

    def only_the_lock(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:  # noqa: ANN401
        asked.append(argv[1])
        if argv[1] != "export":
            return subprocess.CompletedProcess(argv, 1, "", "the lock was read")
        env = {**kwargs.pop("env"), "UV_CACHE_DIR": str(tmp_path / "cache"), "UV_OFFLINE": "1"}
        done: subprocess.CompletedProcess[str] = real(argv, env=env, **kwargs)
        return done

    monkeypatch.setattr(subprocess, "run", only_the_lock)
    with pytest.raises(InvocationError, match="building the hook installation failed") as caught:
        prepare_install(dest, root)
    if drifted:
        assert asked == ["export"], "a lock without a package the project names was taken"
    else:
        assert asked == ["export", "venv"], caught.value.context["stderr"]
    assert (root / "uv.lock").read_bytes() == (ROOT / "uv.lock").read_bytes()


def test_an_installation_already_there_is_refused_and_left_as_it_is(
    tmp_path: Path, tools: Path, source: Path
) -> None:
    dest = tmp_path / "install"
    dest.mkdir()
    (dest / "kept").write_text("another's")
    with pytest.raises(InvocationError, match="already exists"):
        prepare_install(dest, source)
    assert (dest / "kept").read_text() == "another's"
    assert not (tools / "calls.jsonl").exists()


def test_a_half_made_installation_says_that_it_must_be_removed(
    tmp_path: Path, source: Path
) -> None:
    # A build killed outright removes nothing: the next command finds its directory.
    dest = tmp_path / "install"
    (dest / "bin").mkdir(parents=True)
    with pytest.raises(InvocationError, match="no single copy of the package.*remove"):
        require_current(dest, source)
    copied = dest / "lib/python3.12/site-packages/physgate"
    copied.mkdir(parents=True)
    (copied / "__init__.py").write_text("")
    with pytest.raises(InvocationError, match="not the source as it is now.*cut off.*remove") as at:
        require_current(dest, source)
    assert at.value.context["differs"] == "gate/runner.py"
    shutil.copytree(source / "src" / "physgate", copied, dirs_exist_ok=True)
    with pytest.raises(InvocationError, match="no manifest.*remove"):
        require_current(dest, source)
    (dest / install.MANIFEST_NAME).write_text(json.dumps(install.install_manifest(dest)))
    with pytest.raises(InvocationError, match="no record of its build.*remove"):
        require_current(dest, source)


def test_a_source_file_git_ignores_is_named_to_be_removed_and_not_to_build_again(
    tmp_path: Path, tools: Path, source: Path
) -> None:
    dest = tmp_path / "install"
    prepare_install(dest, source)
    stray = source / "src" / "physgate" / "gate" / ".DS_Store"
    stray.write_text("")
    with pytest.raises(InvocationError, match="remove them from the source") as caught:
        require_current(dest, source)
    assert caught.value.context["stray"] == "gate/.DS_Store"
    assert "build a new one" not in str(caught.value)
    # A new build is refused the same way, and leaves nothing.
    with pytest.raises(InvocationError, match="remove them from the source"):
        prepare_install(tmp_path / "second", source)
    assert not (tmp_path / "second").exists()
    stray.unlink()
    require_current(dest, source)
    _writable_again(dest)


@pytest.mark.parametrize("checkout", [True, False])
def test_a_changed_or_new_source_file_still_asks_for_a_new_build(
    tmp_path: Path, tools: Path, source: Path, checkout: bool
) -> None:
    dest = tmp_path / "install"
    prepare_install(dest, source)
    if not checkout:  # no git to ask: refused all the same
        shutil.rmtree(source / ".git")
    (source / "src" / "physgate" / "gate" / "new.py").write_text("")
    with pytest.raises(InvocationError, match="not the source as it is now") as caught:
        require_current(dest, source)
    assert caught.value.context["differs"] == "gate/new.py"
    # A build that was finished was not cut off: the words do not say so.
    assert "cut off" not in str(caught.value)
    assert "stray" not in caught.value.context
    _writable_again(dest)


def test_a_stray_file_beside_a_changed_one_hides_neither(
    tmp_path: Path, tools: Path, source: Path
) -> None:
    dest = tmp_path / "install"
    prepare_install(dest, source)
    (source / "src" / "physgate" / "gate" / ".DS_Store").write_text("")
    (source / "src" / "physgate" / "gate" / "runner.py").write_text("RUN = 2\n")
    with pytest.raises(InvocationError, match="remove them from the source") as caught:
        require_current(dest, source)
    assert caught.value.context["stray"] == "gate/.DS_Store"
    assert caught.value.context["differs"] == "gate/runner.py"
    _writable_again(dest)


def test_what_a_build_made_is_read_only(tmp_path: Path, tools: Path, source: Path) -> None:
    dest = tmp_path / "install"
    prepare_install(dest, source)
    for path in [dest, *dest.rglob("*")]:
        assert not path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH), path
    _writable_again(dest)
