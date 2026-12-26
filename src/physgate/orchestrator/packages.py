"""The software packages of the hooks' installation, read from it and held to the lock.

What stood in an installation is read from the installation itself: every distribution leaves
its name and version in a ``.dist-info`` directory. A build is held to the lock file by that
list, and a run records it once, so a reader of the run knows the version of every package its
hooks ran on, and a resume on other packages is refused.

A lock entry may carry a condition on the platform. One that does not apply here is not missing;
one this module cannot read refuses the build, since guessing would excuse a missing package.
"""

from __future__ import annotations

import ast
import operator
import os
import platform
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from email.parser import HeaderParser
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from physgate.orchestrator.exceptions import InvocationError

#: The project's own distribution: recorded like every other, and no entry of its own lock.
PROJECT = "physgate"

#: One requirement of the exported lock: a name, one exact version, and perhaps a condition.
_LOCKED = re.compile(
    r"(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?==(?P<version>[^\s;*]+)"
    r"(\s*;\s*(?P<marker>.+))?"
)
_NUMBERS = re.compile(r"\d+(\.\d+)*")
#: A version as the packaging standard lets it be spelled, capitals and leading zeros included.
_SPELLED = re.compile(
    r"v?((?P<epoch>[0-9]+)!)?(?P<release>[0-9]+(\.[0-9]+)*)"
    r"([-_.]?(?P<pre>alpha|beta|preview|pre|rc|a|b|c)[-_.]?(?P<pre_n>[0-9]*))?"
    r"(-(?P<dash_n>[0-9]+)|[-_.]?(?P<post>post|rev|r)[-_.]?(?P<post_n>[0-9]*))?"
    r"([-_.]?(?P<dev>dev)[-_.]?(?P<dev_n>[0-9]*))?"
    r"(\+(?P<local>[a-z0-9]+([-_.][a-z0-9]+)*))?"
)
_PRE = {"alpha": "a", "beta": "b", "c": "rc", "pre": "rc", "preview": "rc"}
_VERSIONS = frozenset({"python_version", "python_full_version", "implementation_version"})
_ORDER: dict[type[ast.cmpop], Callable[[tuple[int, ...], tuple[int, ...]], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


class InstalledPackage(BaseModel):
    """One distribution of an installation: its name, as every index writes it, and its version."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
    version: Annotated[str, StringConstraints(pattern=r"^\S+$")]


def _plain(name: str) -> str:
    """``name`` in the one spelling that ``A_b``, ``a.b`` and ``a-b`` share."""
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_packages(dest: Path) -> tuple[InstalledPackage, ...]:
    """Every distribution installed in ``dest``, by name, as its own metadata states it.

    Raises:
        InvocationError: a distribution does not say its name and version, two have one name,
            or the project is not among them.
    """
    found: dict[str, InstalledPackage] = {}
    for place in sorted(Path(dest).glob("lib/python*/site-packages/*")):
        if place.suffix not in (".dist-info", ".egg-info"):
            continue
        try:
            said = HeaderParser().parsestr((place / "METADATA").read_text("utf-8", "replace"))
            package = InstalledPackage(name=_plain(said["Name"]), version=said["Version"])
        except (OSError, TypeError, ValueError):
            msg = "a package in the installation does not say its name and version"
            raise InvocationError(msg, path=str(dest), package=place.name) from None
        if package.name in found:
            msg = "the installation holds one package twice"
            raise InvocationError(msg, path=str(dest), package=package.name)
        found[package.name] = package
    if PROJECT not in found:
        msg = "the installation does not say which version of this project it holds"
        raise InvocationError(msg, path=str(dest))
    return tuple(found[name] for name in sorted(found))


def locked_packages(exported: str) -> dict[str, str]:
    """The version of every package the exported lock asks for on this platform, by name.

    Raises:
        InvocationError: an entry names no exact version, or carries a condition not read here.
    """
    asked: dict[str, str] = {}
    for line in exported.replace("\\\n", " ").splitlines():
        entry = line.split(" --hash=", 1)[0].strip()
        if not entry or entry.startswith("#"):
            continue
        read = _LOCKED.fullmatch(entry)
        if read is None:
            msg = "the lock file names a package without one exact version"
            raise InvocationError(msg, entry=entry)
        if read["marker"] is None or marker_applies(read["marker"]):
            asked[_plain(read["name"])] = read["version"]
    return asked


def require_locked_packages(
    dest: Path, installed: Iterable[InstalledPackage], locked: Mapping[str, str]
) -> None:
    """Refuse a build whose packages are not the locked ones; the project itself is left out.

    A package may spell its version otherwise than the lock does (2024.07.04 for 2024.7.4): one
    version is compared, not one text.

    Raises:
        InvocationError: a package is missing, is not in the lock, or is of another version.
    """
    here = {one.name: one.version for one in installed if one.name != PROJECT}
    differs = _differences(here, locked, same=_same_version)
    if differs:
        msg = "the packages of the hook installation are not the ones the lock file names"
        raise InvocationError(msg, path=str(dest), **differs)


def require_recorded_packages(
    dest: Path, installed: Iterable[InstalledPackage], recorded: Iterable[InstalledPackage]
) -> None:
    """Refuse an installation that holds other packages than the run recorded when it started.

    Both sides are what the packages state of themselves, so the very text is compared.

    Raises:
        InvocationError: a package is missing, was not there, or is of another version.
    """
    differs = _differences(
        {one.name: one.version for one in installed}, {one.name: one.version for one in recorded}
    )
    if differs:
        msg = (
            "the installation does not hold the packages this run recorded when it started; "
            "use an installation that does, or start a new run"
        )
        raise InvocationError(msg, path=str(dest), **differs)


def _same_version(one: str, other: str) -> bool:
    return _version(one) == _version(other)


def _version(spelled: str) -> tuple[object, ...]:
    """What ``spelled`` names, alike for every spelling of one version.

    A text the standard does not read as a version is only ever itself.
    """
    read = _SPELLED.fullmatch(spelled.lower())
    if read is None:
        return (spelled,)
    post = read["dash_n"] if read["post"] is None else read["post_n"]
    return (
        int(read["epoch"] or 0),
        _numbers(read["release"]),
        read["pre"] and (_PRE.get(read["pre"], read["pre"]), int(read["pre_n"] or 0)),
        None if post is None else int(post or 0),
        read["dev"] and int(read["dev_n"] or 0),
        [int(p) if p.isdigit() else p for p in re.split(r"[-_.]", read["local"] or "")],
    )


def _differences(
    here: Mapping[str, str],
    asked: Mapping[str, str],
    *,
    same: Callable[[str, str], bool] = operator.eq,
) -> dict[str, str]:
    said = {
        "missing": [f"{name} {asked[name]}" for name in sorted(set(asked) - set(here))],
        "extra": [f"{name} {here[name]}" for name in sorted(set(here) - set(asked))],
        "other_version": [
            f"{name} {here[name]}, not {asked[name]}"
            for name in sorted(set(here) & set(asked))
            if not same(here[name], asked[name])
        ],
    }
    return {kind: "; ".join(names) for kind, names in said.items() if names}


def _platform() -> dict[str, str]:
    """What a condition may ask about, of the interpreter every build is made with: this one."""
    about = sys.implementation.version
    level = "" if about.releaselevel == "final" else f"{about.releaselevel[0]}{about.serial}"
    return {
        "os_name": os.name,
        "sys_platform": sys.platform,
        "platform_machine": platform.machine(),
        "platform_python_implementation": platform.python_implementation(),
        "platform_release": platform.release(),
        "platform_system": platform.system(),
        "platform_version": platform.version(),
        "python_version": ".".join(platform.python_version_tuple()[:2]),
        "python_full_version": platform.python_version(),
        "implementation_name": sys.implementation.name,
        "implementation_version": f"{about.major}.{about.minor}.{about.micro}{level}",
    }


def marker_applies(marker: str) -> bool:
    """Whether a lock entry's condition holds on this platform.

    A condition is written as Python writes a comparison, so it is read as one and never run.

    Raises:
        InvocationError: the condition is not one this function reads.
    """
    try:
        return _holds(ast.parse(marker, mode="eval").body, _platform())
    except (KeyError, SyntaxError, ValueError):
        msg = "the lock file holds a condition on a package that is not understood here"
        raise InvocationError(msg, condition=marker) from None


def _holds(node: ast.expr, here: Mapping[str, str]) -> bool:
    if isinstance(node, ast.BoolOp):
        # Every part is read, so one that is not understood is never passed over.
        parts = [_holds(part, here) for part in node.values]
        return all(parts) if isinstance(node.op, ast.And) else any(parts)
    if not isinstance(node, ast.Compare) or len(node.ops) != 1:
        raise ValueError(ast.dump(node))
    sides = (node.left, node.comparators[0])
    left, right = (_value(side, here) for side in sides)
    how = node.ops[0]
    if isinstance(how, ast.In):
        return left in right
    if isinstance(how, ast.NotIn):
        return left not in right
    if any(isinstance(side, ast.Name) and side.id in _VERSIONS for side in sides):
        return _ORDER[type(how)](_numbers(left), _numbers(right))
    if isinstance(how, ast.Eq):
        return left == right
    if isinstance(how, ast.NotEq):
        return left != right
    raise ValueError(ast.dump(node))


def _value(side: ast.expr, here: Mapping[str, str]) -> str:
    if isinstance(side, ast.Constant) and isinstance(side.value, str):
        return side.value
    if isinstance(side, ast.Name) and side.id in here:
        return here[side.id]
    raise ValueError(ast.dump(side))


def _numbers(version: str) -> tuple[int, ...]:
    """``version`` as numbers, trailing zeros left out, so that 3.12 and 3.12.0 are one."""
    if _NUMBERS.fullmatch(version) is None:
        raise ValueError(version)
    numbers = [int(part) for part in version.split(".")]
    while numbers and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)
