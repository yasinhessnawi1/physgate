"""The role register's file and its strict reader (ARCH-050/ARCH-051).

``register.json`` is the one place that says which roles exist. It lies inside the package, so
the hooks' installed copy and a run's recorded harness commit both cover it as they cover code,
and no run can bring a role of its own.

The reader refuses rather than repairs. Every field of a row is required, an unknown field, a
key given twice or another format string is an error, and a file that does not load stops
whatever asked: there is no row in code to fall back to. The format grows by a new format
string, never by an optional field, so a file never means less than it says.

A row holds only what code reads, and one line for people (``summary``). What a role may write,
what checks judge it, which model reviews it and whether it owes a sign-off are decided
elsewhere, and a field for one of them here would let a role choose it.

Rules about names, a second owner of a duty and the ``cross`` domain are the register's own
(:func:`physgate.roles.register_of`), since they also hold rows added later in a process.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from physgate.orchestrator.exceptions import RoleRegisterError
from physgate.roles.role import CrossCuttingDuty, CrossCuttingRole, RegisteredRole, Role
from physgate.state.schema import DomainKind

#: The shipped register, beside this module.
REGISTER_FILE = Path(__file__).with_name("register.json")

#: One line for a person, with no control character and no line or paragraph separator.
_Summary = Annotated[str, StringConstraints(pattern=r"^[^\p{Cc}\p{Zl}\p{Zp}]{1,200}$")]


class _Entry(BaseModel):
    """What both kinds of entry hold. The row itself refuses a bad name or reference."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    name: str
    architecture: str
    summary: _Summary


class DomainEntry(_Entry):
    """The entry of a role that works in one domain."""

    kind: Literal["domain"]
    domain: DomainKind
    planning_only: bool

    def row(self) -> Role:
        """The register's row for this entry."""
        return Role(
            name=self.name,
            domain=self.domain,
            architecture=self.architecture,
            planning_only=self.planning_only,
        )


class CrossCuttingEntry(_Entry):
    """The entry of a role that works across the domains and holds one duty."""

    kind: Literal["cross_cutting"]
    owns: CrossCuttingDuty

    def row(self) -> CrossCuttingRole:
        """The register's row for this entry."""
        return CrossCuttingRole(name=self.name, architecture=self.architecture, owns=self.owns)


class RegisterFile(BaseModel):
    """The whole file: its format, and its entries in the order the register keeps."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    format: Literal["physgate.roles/1"]
    roles: Annotated[
        tuple[Annotated[DomainEntry | CrossCuttingEntry, Field(discriminator="kind")], ...],
        Field(min_length=1),
    ]


def _each_key_once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object's members, refusing a key given twice: a reader would keep one and say nothing."""
    members: dict[str, Any] = {}
    for key, value in pairs:
        if key in members:
            msg = f"the key {key!r} is given twice in one object"
            raise ValueError(msg)
        members[key] = value
    return members


def read_register(path: Path = REGISTER_FILE) -> RegisterFile:
    """The register file at ``path``, held to its format.

    Raises:
        RoleRegisterError: it cannot be read, or is not exactly what the format allows; the
            context names the file and the reason.
    """
    try:
        data = path.read_bytes()
        # The model keeps the last of two equal keys without a word, so they are looked for first.
        json.loads(data, object_pairs_hook=_each_key_once)
        return RegisterFile.model_validate_json(data)
    except (OSError, ValueError, RecursionError) as exc:
        msg = "the role register file does not load"
        raise RoleRegisterError(msg, path=str(path), why=str(exc)) from exc


def load_register(path: Path = REGISTER_FILE) -> tuple[RegisteredRole, ...]:
    """The rows of the register file at ``path``, in its order.

    Raises:
        RoleRegisterError: the file does not load (:func:`read_register`), an entry is not a
            row the register takes, or a cross-cutting duty has no owner.
    """
    entries = read_register(path).roles
    try:
        rows: tuple[RegisteredRole, ...] = tuple(entry.row() for entry in entries)
    except ValueError as exc:
        msg = "the role register file holds an entry that is not a role"
        raise RoleRegisterError(msg, path=str(path), why=str(exc)) from exc
    owned = {row.owns for row in rows if isinstance(row, CrossCuttingRole)}
    unowned = [duty for duty in get_args(CrossCuttingDuty) if duty not in owned]
    if unowned:
        msg = "the role register file leaves a cross-cutting duty without an owner"
        raise RoleRegisterError(msg, path=str(path), why=f"no role owns {', '.join(unowned)}")
    return rows


def register_sha256(path: Path = REGISTER_FILE) -> str:
    """The digest of the register file's bytes, for a person to compare."""
    return hashlib.sha256(path.read_bytes()).hexdigest()
