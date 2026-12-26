"""What stands in the hooks' installation is read from it, and held to what the lock asks for.

Each distribution leaves its name and version beside its code; those are read, never the lock's
word for them. The lock's entries are read with their conditions: one that does not apply on this
platform is not missing, and one that cannot be read here is refused, never passed over.
"""

from __future__ import annotations

import platform
import sys
from pathlib import Path

import pytest
from packaging.markers import Marker
from packaging.version import Version

import physgate
from physgate.orchestrator.exceptions import InvocationError
from physgate.orchestrator.packages import (
    InstalledPackage,
    installed_packages,
    locked_packages,
    marker_applies,
    require_locked_packages,
    require_recorded_packages,
)

SITE = "lib/python3.12/site-packages"


def put(dest: Path, name: str, version: str, *, folder: str | None = None) -> Path:
    place = dest / SITE / (folder or f"{name}-{version}.dist-info")
    place.mkdir(parents=True)
    said = f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n\nName: in the text\n"
    (place / "METADATA").write_text(said)
    return place


def listed(**versions: str) -> tuple[InstalledPackage, ...]:
    return tuple(
        InstalledPackage(name=name.replace("_", "-"), version=version)
        for name, version in versions.items()
    )


def test_every_distribution_is_listed_by_name_with_the_version_it_states(tmp_path: Path) -> None:
    put(tmp_path, "Pint", "0.26.1")
    put(tmp_path, "physgate", "0.0.0")
    # The metadata is what is read, not the name of its folder.
    put(tmp_path, "pydantic_core", "2.46.5", folder="pydantic_core-9.9.dist-info")
    (tmp_path / SITE / "pint").mkdir()
    assert installed_packages(tmp_path) == listed(
        physgate="0.0.0", pint="0.26.1", pydantic_core="2.46.5"
    )


def test_the_suite_s_own_environment_is_read_whole() -> None:
    # Real metadata, as the installer lays it out.
    dest = Path(sys.prefix)
    assert Path(physgate.__file__).exists()
    found = {one.name for one in installed_packages(dest)}
    assert {"physgate", "pint", "pydantic", "pydantic-core", "typing-extensions"} <= found
    assert len(found) == len(list(dest.glob(f"{SITE}/*.dist-info")))


@pytest.mark.parametrize("said", [None, "Name: b\n\n", "Version: 1\n\n", "Name: b\nVersion: \n\n"])
def test_a_distribution_that_does_not_say_what_it_is_is_refused(
    tmp_path: Path, said: str | None
) -> None:
    put(tmp_path, "physgate", "0.0.0")
    place = put(tmp_path, "b", "1")
    (place / "METADATA").unlink()
    if said is not None:
        (place / "METADATA").write_text(said)
    with pytest.raises(InvocationError, match="does not say its name and version") as caught:
        installed_packages(tmp_path)
    assert caught.value.context["package"] == "b-1.dist-info"


def test_one_package_twice_or_no_project_is_refused(tmp_path: Path) -> None:
    put(tmp_path, "typing_extensions", "4.16.0")
    with pytest.raises(InvocationError, match="which version of this project"):
        installed_packages(tmp_path)
    put(tmp_path, "physgate", "0.0.0")
    put(tmp_path, "typing-extensions", "4.15.0")
    with pytest.raises(InvocationError, match="one package twice"):
        installed_packages(tmp_path)


def test_the_lock_is_read_with_its_conditions_hashes_and_comments() -> None:
    exported = (
        "# made by the installer\n"
        "Pint==0.26.1 \\\n    --hash=sha256:00 \\\n    --hash=sha256:01\n"
        "    # via physgate\n"
        "typing_extensions[a]==4.16.0 --hash=sha256:00\n"
        f"here==1.0 ; sys_platform == '{sys.platform}' \\\n    --hash=sha256:00\n"
        "elsewhere==2.0 ; sys_platform == 'nowhere' \\\n    --hash=sha256:00\n"
    )
    assert locked_packages(exported) == {
        "pint": "0.26.1",
        "typing-extensions": "4.16.0",
        "here": "1.0",
    }


@pytest.mark.parametrize("entry", ["pint>=0.26", "pint==0.*", "pint @ https://x/pint.whl", "-e ."])
def test_an_entry_without_one_exact_version_is_refused(entry: str) -> None:
    with pytest.raises(InvocationError, match="without one exact version") as caught:
        locked_packages(f"a==1\n{entry}\n")
    assert caught.value.context["entry"] == entry


@pytest.mark.parametrize(
    "marker",
    [
        "sys_platform == 'win32'",
        "sys_platform != 'win32'",
        "'win' not in sys_platform and os_name == 'posix'",
        "sys_platform in 'linux darwin'",
        "python_version >= '3.9'",
        "python_version < '3.9'",
        "python_version > '3.12'",
        "python_version < '3.12'",
        "python_version <= '3.12'",
        "python_full_version >= '3.12'",
        "python_full_version < '3.100.0'",
        "'3.9' <= python_full_version",
        "python_version == '3.12.0'",
        "platform_python_implementation == 'CPython' or sys_platform == 'win32'",
        "(sys_platform == 'win32' or os_name == 'nt') and python_version >= '3'",
        "sys_platform == 'win32' or os_name == 'posix' and python_version < '3'",
        "implementation_name == 'pypy'",
        f"platform_machine == '{platform.machine()}' and platform_system != 'Windows'",
    ],
)
def test_a_condition_is_read_as_the_packaging_standard_reads_it(marker: str) -> None:
    assert marker_applies(marker) is Marker(marker).evaluate()


@pytest.mark.parametrize(
    "marker",
    [
        "python_version ~= '3.12'",
        "python_version == '3.*'",
        "python_version is '3.12'",
        "sys_platform < 'win32'",
        "'3' < python_version < '4'",
        "extra == 'dev'",
        "unknown == 'x'",
        "sys_platform",
        "not sys_platform == 'win32'",
        # Even where the part that is understood would settle it.
        "sys_platform == 'nowhere' and unknown == 'x'",
        "__import__('os') == 'x'",
    ],
)
def test_a_condition_not_understood_refuses_and_never_excuses_a_package(marker: str) -> None:
    with pytest.raises(InvocationError, match="condition on a package") as caught:
        locked_packages(f"a==1 ; {marker}\n")
    assert caught.value.context["condition"] == marker


def test_the_locked_packages_and_the_project_beside_them_are_accepted(tmp_path: Path) -> None:
    require_locked_packages(tmp_path, listed(physgate="0.0.0", a="1", b="2"), {"a": "1", "b": "2"})


@pytest.mark.parametrize(
    ("installed", "said"),
    [
        (listed(physgate="0", a="1"), {"missing": "b 2"}),
        (listed(physgate="0", a="1", b="2", c="3"), {"extra": "c 3"}),
        (listed(physgate="0", a="1", b="2.1"), {"other_version": "b 2.1, not 2"}),
    ],
)
def test_a_package_missing_extra_or_of_another_version_is_named(
    tmp_path: Path, installed: tuple[InstalledPackage, ...], said: dict[str, str]
) -> None:
    with pytest.raises(InvocationError, match="not the ones the lock file names") as caught:
        require_locked_packages(tmp_path, installed, {"a": "1", "b": "2"})
    assert caught.value.context == {"path": str(tmp_path), **said}


#: One version in two spellings: the lock's, and one a package's metadata may state.
SAME_VERSION = [
    ("2024.7.4", "2024.07.04"),
    ("1.0", "1.0.0"),
    ("1.0", "v1.0"),
    ("1.0", "0!1.0"),
    ("1.0rc1", "1.0-RC.1"),
    ("1.0rc1", "1.0c1"),
    ("1.0a0", "1.0.alpha"),
    ("1.0b2", "1.0_beta_02"),
    ("1.0.post1", "1.0-1"),
    ("1.0.post1", "1.0.rev1"),
    ("1.0.dev3", "1.0-dev03"),
    ("1.0+cpu.1", "1.0+CPU-01"),
]
#: Two versions, however alike they look.
OTHER_VERSION = [
    ("2024.7.4", "2024.7.40"),
    ("1.0", "10"),
    ("1.0", "1.0.1"),
    ("1.0", "1!1.0"),
    ("1.0", "1.0rc1"),
    ("1.0", "1.0.post0"),
    ("1.0", "1.0.dev0"),
    ("1.0", "1.0+cpu"),
    ("1.0.1", "1.0-1"),
    ("1.0a1", "1.0b1"),
    ("1.0a1", "1.0a2"),
    ("1.0.post1", "1.0.post2"),
    ("1.0.dev1", "1.0.dev2"),
    ("1.0.post1", "1.0.dev1"),
    ("1.0rc1", "1.0rc1.dev1"),
    ("1.0+cpu", "1.0+cu121"),
]


def refused_by_the_lock(
    dest: Path, installed: tuple[InstalledPackage, ...], locked: dict[str, str]
) -> str | None:
    """What the comparison with the lock says of another version; ``None`` where it accepts."""
    try:
        require_locked_packages(dest, installed, locked)
    except InvocationError as refusal:
        return str(refusal.context["other_version"])
    return None


@pytest.mark.parametrize(("locked", "stated"), SAME_VERSION)
def test_one_version_in_another_spelling_is_the_locked_one(
    tmp_path: Path, locked: str, stated: str
) -> None:
    assert Version(locked) == Version(stated)
    put(tmp_path, "physgate", "0.0.0")
    put(tmp_path, "a", stated)
    installed = installed_packages(tmp_path)
    assert refused_by_the_lock(tmp_path, installed, {"a": locked}) is None
    # The record keeps the spelling the package states, and a run is held to that very text.
    assert {one.name: one.version for one in installed}["a"] == stated
    with pytest.raises(InvocationError, match="this run recorded when it started"):
        require_recorded_packages(tmp_path, installed, listed(physgate="0.0.0", a=locked))


@pytest.mark.parametrize(("locked", "stated"), OTHER_VERSION)
def test_another_version_is_refused_however_alike_it_looks(
    tmp_path: Path, locked: str, stated: str
) -> None:
    assert Version(locked) != Version(stated)
    with pytest.raises(InvocationError, match="not the ones the lock file names") as caught:
        require_locked_packages(tmp_path, listed(physgate="0", a=stated), {"a": locked})
    assert caught.value.context["other_version"] == f"a {stated}, not {locked}"


def test_a_version_outside_the_standard_is_only_its_own_text(tmp_path: Path) -> None:
    require_locked_packages(tmp_path, listed(physgate="0", a="2004d-x"), {"a": "2004d-x"})
    with pytest.raises(InvocationError, match="not the ones the lock file names"):
        require_locked_packages(tmp_path, listed(physgate="0", a="2004D-x"), {"a": "2004d-x"})
    with pytest.raises(InvocationError, match="not the ones the lock file names"):
        require_locked_packages(tmp_path, listed(physgate="0", a="2004e-x"), {"a": "2004d-x"})


def test_what_a_run_recorded_is_held_to_the_project_s_version_too(tmp_path: Path) -> None:
    recorded = listed(physgate="0", a="1")
    require_recorded_packages(tmp_path, recorded, recorded)
    for other, said in (
        (listed(physgate="1", a="1"), {"other_version": "physgate 1, not 0"}),
        (listed(physgate="0"), {"missing": "a 1"}),
        (listed(physgate="0", a="1", b="2"), {"extra": "b 2"}),
    ):
        with pytest.raises(InvocationError, match="this run recorded when it started") as caught:
            require_recorded_packages(tmp_path, other, recorded)
        assert caught.value.context == {"path": str(tmp_path), **said}
