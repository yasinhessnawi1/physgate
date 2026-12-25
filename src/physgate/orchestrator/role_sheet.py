"""``physgate roles check``: which roles exist, what each may do, and whether each is ready.

A role is a row of the register, but what it amounts to is decided in several places: the hooks
and the merge check say what it may write, the loader what it reads, the promotion record which
version of that a person approved, the sign-off table what a person still signs. This gathers
the answers from those places and copies none of them into a file of its own.

A role is ready when every file its session always loads, and its reviewer's rubric, holds
exactly the bytes its last promotion recorded. A run does not hold the always-loaded files to
that: decomposition refuses one that is missing, a link or empty, and takes any other as it is.

It reads only: no file is written, no session started and no model asked. A rubric's text is
never shown, since whoever runs the command may be a session that no rubric is shown to.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, NamedTuple

from physgate import roles
from physgate.knowledge import loader
from physgate.knowledge.library import LibraryError, promoted_digests
from physgate.knowledge.promote import KNOWLEDGE_ROOT, PROMOTIONS_NAME
from physgate.orchestrator import sign_off
from physgate.orchestrator.run_config import harness_root
from physgate.reviewers.rubric import RubricError, load_rubric
from physgate.roles.register import read_register, register_sha256
from physgate.roles.role import CrossCuttingDuty, RegisteredRole, Role

#: The planner's reading and the plan's reviewer go by this name; no role may take it.
DESIGN = "design"

FileState = Literal["approved", "changed", "no approval on record", "missing", "link", "empty"]

#: What a domain role's session may write, and what enforces it. The domain is not among it.
DOMAIN_WRITES = (
    "nodes it owns, of any domain but cross (write hook); files in its module folder, and "
    "disputes of cross values (merge check). Its domain is a label; no check holds it to that "
    "domain"
)
#: What the owner of each cross-cutting duty may write, and what enforces it.
DUTY_WRITES: dict[CrossCuttingDuty, str] = {
    "cross_nodes": "cross nodes only (write hook); files in its module folder (merge check)",
    "completion": (
        "no graph node; the completion declaration (write hook); files in its module folder "
        "(merge check)"
    ),
}


class FileSheet(NamedTuple):
    """One always-loaded file: where it lies in the library, its state, and its size if read."""

    path: Path
    state: FileState
    size: int | None


class RoleSheet(NamedTuple):
    """What one block of the answer says."""

    heading: str
    #: Its summary, what it may write and the sign-off it owes, each a line.
    before: tuple[str, ...]
    files: tuple[FileSheet, ...]
    #: Why the rubric is refused, or ``None`` where it is the approved one.
    rubric_problem: str | None
    after: tuple[str, ...]

    @property
    def ready(self) -> bool:
        """Whether every file and the rubric are the approved versions."""
        return self.rubric_problem is None and all(f.state == "approved" for f in self.files)


def _file_sheet(library: Path, relative: Path, promoted: Mapping[str, str | None]) -> FileSheet:
    path = library / relative
    if path.is_symlink():
        return FileSheet(relative, "link", None)
    if not path.is_file():
        return FileSheet(relative, "missing", None)
    data = path.read_bytes()
    digest = promoted.get(relative.as_posix())
    state: FileState
    if not data.strip():
        state = "empty"
    elif digest is None:
        state = "no approval on record"
    elif digest != hashlib.sha256(data).hexdigest():
        state = "changed"
    else:
        state = "approved"
    return FileSheet(relative, state, len(data))


def _rubric_problem(library: Path, name: str) -> str | None:
    """Why ``name``'s rubric is refused, in words that hold none of its text, or ``None``."""
    try:
        load_rubric(library / KNOWLEDGE_ROOT, name)
    except RubricError as exc:
        # The message alone: the context can hold words found in the text.
        return str(exc)
    except UnicodeDecodeError:
        return "the rubric is not UTF-8 text"
    except OSError as exc:
        return f"the rubric cannot be read ({exc.strerror})"
    return None


def _writes(role: RegisteredRole) -> str:
    return DOMAIN_WRITES if isinstance(role, Role) else DUTY_WRITES[role.owns]


def _kind(role: RegisteredRole) -> str:
    if not isinstance(role, Role):
        return f"duty: {role.owns}, {role.architecture}"
    waiting = ", planning only: no session of it is dispatched" if role.planning_only else ""
    return f"domain: {role.domain}, {role.architecture}{waiting}"


def _signs(name: str) -> str:
    rule = sign_off.CURRENT.rule_of(name)
    return "owes no sign-off" if rule is None else f"a person signs its {rule.signs}"


def sheets(library: Path) -> tuple[RoleSheet, ...]:
    """A sheet per shipped role, in the register's order, then one for the planner's reading.

    ``library`` is the folder that holds ``knowledge/``.

    Raises:
        LibraryError: the approval record holds a line that is not a promotion.
        RoleRegisterError: the register file does not load.
    """
    promoted = promoted_digests(library / KNOWLEDGE_ROOT / PROMOTIONS_NAME)
    summaries = {entry.name: entry.summary for entry in read_register().roles}

    def files(name: str) -> tuple[FileSheet, ...]:
        return tuple(_file_sheet(library, path, promoted) for path in loader.always_loaded(name))

    return (
        *(
            RoleSheet(
                heading=f"{role.name} ({_kind(role)})",
                before=(summaries[role.name], f"writes: {_writes(role)}"),
                files=files(role.name),
                rubric_problem=_rubric_problem(library, role.name),
                after=(f"sign-off: {_signs(role.name)}",),
            )
            for role in roles.SHIPPED
        ),
        RoleSheet(
            heading=f"{DESIGN} (not a role)",
            before=("The planner's reading and the plan's reviewer.",),
            files=files(DESIGN),
            rubric_problem=_rubric_problem(library, DESIGN),
            after=(),
        ),
    )


def _text(sheet: RoleSheet) -> str:
    lines = [f"{sheet.heading}: {'ready' if sheet.ready else 'not ready'}"]
    lines.extend(f"  {line}" for line in sheet.before)
    label = "reads:"
    for file in sheet.files:
        size = "" if file.size is None else f"   {file.size} bytes"
        lines.append(f"  {label:<6} {file.path.as_posix():<35} {file.state}{size}")
        label = ""
    lines.append(f"  rubric: {sheet.rubric_problem or 'approved'}")
    lines.extend(f"  {line}" for line in sheet.after)
    return "\n".join(lines)


def add_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Register ``roles check`` on the top-level command."""
    command = subparsers.add_parser("roles", help="the roles a run may dispatch")
    actions = command.add_subparsers(dest="action", required=True)
    check = actions.add_parser(
        "check",
        help="show each role, and whether what it reads is what a person approved",
        description="Show each role of the register: what it may write, what its sessions read, "
        "its reviewer's rubric and the sign-off it owes. Exit status: 0 every file is its "
        "approved version, 1 one is not or the check could not be made. It changes nothing.",
    )
    check.add_argument(
        "--library",
        type=Path,
        help="the folder that holds knowledge/; by default the checkout this command runs from",
    )
    check.set_defaults(func=_check)


def _check(args: argparse.Namespace) -> int:
    library: Path | None = args.library or harness_root()
    if library is None:
        sys.stderr.write(
            "physgate roles check: this command does not run from a source checkout, so there is "
            "no library to check; name one with --library\n"
        )
        return 1
    try:
        found = sheets(library)
    except LibraryError as exc:
        where = ", ".join(f"{key} {value}" for key, value in exc.context.items())
        sys.stderr.write(f"physgate roles check: {exc} ({where})\n")
        return 1
    blocks = [_text(sheet) for sheet in found]
    blocks.append(f"register: physgate/roles/register.json, sha256 {register_sha256()}")
    sys.stdout.write("\n\n".join(blocks) + "\n")
    return 0 if all(sheet.ready for sheet in found) else 1
