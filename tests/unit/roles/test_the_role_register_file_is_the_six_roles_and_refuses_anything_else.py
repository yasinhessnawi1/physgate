"""The role register is one file, read strictly, and it holds the six roles that ship.

``roles/register.json`` is the only place that says which roles exist. The hooks and the loop
both read it, so a file that is not exactly what its format allows stops the program: there is
no row in code to fall back to. The six rows are written out here as literals, not imported, so
that a change to the file shows as a failure of this test and not only as a new value on both
sides of a comparison.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from physgate import roles
from physgate.orchestrator.exceptions import RoleRegisterError
from physgate.roles.register import REGISTER_FILE, load_register, register_sha256
from physgate.roles.role import CrossCuttingRole, Role

#: The six rows as they were when each was a constant in a module of its own, in their order.
SIX = (
    Role(name="control", domain="control", architecture="ARCH-050", planning_only=False),
    Role(name="firmware", domain="firmware", architecture="ARCH-050", planning_only=False),
    CrossCuttingRole(name="sizing", architecture="ARCH-051", owns="cross_nodes"),
    CrossCuttingRole(name="integration", architecture="ARCH-051", owns="completion"),
    Role(name="mechanical", domain="mechanical", architecture="ARCH-050", planning_only=False),
    Role(name="electrical", domain="electrical", architecture="ARCH-050", planning_only=False),
)


def test_the_shipped_register_file_gives_the_six_rows_as_they_were() -> None:
    rows = load_register()
    assert rows == SIX
    # What each row writes down, byte for byte, in the same order of fields.
    assert [row.model_dump_json() for row in rows] == [row.model_dump_json() for row in SIX]


def test_the_digest_is_of_the_file_s_own_bytes(tmp_path: Path) -> None:
    assert register_sha256() == hashlib.sha256(REGISTER_FILE.read_bytes()).hexdigest()
    other = tmp_path / "register.json"
    other.write_bytes(REGISTER_FILE.read_bytes() + b"\n")
    assert register_sha256(other) != register_sha256()


def _changed(change: Callable[[dict[str, Any]], object]) -> bytes:
    """The shipped file's content with ``change`` made to it."""
    data = json.loads(REGISTER_FILE.read_bytes())
    change(data)
    return json.dumps(data).encode()


def _without(data: dict[str, Any], name: str) -> None:
    data["roles"] = [row for row in data["roles"] if row["name"] != name]


def test_a_copy_that_says_the_same_loads(tmp_path: Path) -> None:
    # So that each refusal below is of its one change, and not of a copy as such.
    path = tmp_path / "register.json"
    path.write_bytes(_changed(lambda _: None))
    assert load_register(path) == SIX


def _twice(line: bytes, again: bytes) -> bytes:
    data = REGISTER_FILE.read_bytes()
    assert data.count(line) == 1
    return data.replace(line, line + again)


#: Each file that is refused, and words of the reason given.
REFUSED: dict[str, tuple[Callable[[], bytes], str]] = {
    "an unknown field of a role": (
        lambda: _changed(lambda d: d["roles"][0].update(model="any")),
        "Extra inputs are not permitted",
    ),
    "an unknown field of the file": (
        lambda: _changed(lambda d: d.update(note="any")),
        "Extra inputs are not permitted",
    ),
    "another format": (
        lambda: _changed(lambda d: d.update(format="physgate.roles/2")),
        "physgate.roles/1",
    ),
    "a key of a role given twice": (
        lambda: _twice(b'"name": "control",', b' "name": "control",'),
        "given twice",
    ),
    "a key of the file given twice": (
        lambda: _twice(b'"format": "physgate.roles/1",', b' "format": "physgate.roles/1",'),
        "given twice",
    ),
    "planning_only left out": (
        lambda: _changed(lambda d: d["roles"][0].pop("planning_only")),
        "Field required",
    ),
    "a summary left out": (
        lambda: _changed(lambda d: d["roles"][2].pop("summary")),
        "Field required",
    ),
    "planning_only as text": (
        lambda: _changed(lambda d: d["roles"][0].update(planning_only="false")),
        "valid boolean",
    ),
    "a domain that is not one": (
        lambda: _changed(lambda d: d["roles"][0].update(domain="thermal")),
        "domain",
    ),
    "a kind that is not one": (
        lambda: _changed(lambda d: d["roles"][0].update(kind="other")),
        "kind",
    ),
    "a name that is a path": (
        lambda: _changed(lambda d: d["roles"][0].update(name="../x")),
        "name",
    ),
    "a line break in a summary": (
        lambda: _changed(lambda d: d["roles"][0].update(summary="one\ntwo")),
        "summary",
    ),
    "another line separator in a summary": (
        lambda: _changed(lambda d: d["roles"][0].update(summary="one\u2028two")),
        "summary",
    ),
    "an empty summary": (
        lambda: _changed(lambda d: d["roles"][0].update(summary="")),
        "summary",
    ),
    "a summary of 201 characters": (
        lambda: _changed(lambda d: d["roles"][0].update(summary="x" * 201)),
        "summary",
    ),
    "no roles": (lambda: _changed(lambda d: d.update(roles=[])), "at least 1 item"),
    "half a file": (lambda: b"{", "Expecting"),
    "a list": (lambda: b"[]", "object"),
    "bytes that are not text": (lambda: b"\xff\xfe\xfa", "decode"),
    "very deep nesting": (lambda: b"[" * 200_000, "recursion"),
    "no owner of the cross nodes": (
        lambda: _changed(lambda d: _without(d, "sizing")),
        "cross_nodes",
    ),
    "no owner of completion": (
        lambda: _changed(lambda d: _without(d, "integration")),
        "completion",
    ),
}


@pytest.mark.parametrize("case", REFUSED)
def test_any_other_file_is_refused_with_its_place_and_the_reason(case: str, tmp_path: Path) -> None:
    content, reason = REFUSED[case]
    path = tmp_path / "register.json"
    path.write_bytes(content())
    with pytest.raises(RoleRegisterError) as refused:
        load_register(path)
    assert refused.value.context["path"] == str(path)
    assert reason in refused.value.context["why"]


def test_a_summary_of_200_characters_loads(tmp_path: Path) -> None:
    path = tmp_path / "register.json"
    path.write_bytes(_changed(lambda d: d["roles"][0].update(summary="x" * 200)))
    assert load_register(path) == SIX


def test_no_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(RoleRegisterError) as refused:
        load_register(tmp_path / "register.json")
    assert refused.value.context["path"] == str(tmp_path / "register.json")


def test_the_role_package_holds_no_role_in_code() -> None:
    package = Path(roles.__file__).parent
    assert {path.name for path in package.glob("*.py")} == {
        "__init__.py",
        "register.py",
        "role.py",
    }


def test_each_named_role_is_the_file_s_row_itself() -> None:
    named = (
        roles.CONTROL,
        roles.FIRMWARE,
        roles.SIZING,
        roles.INTEGRATION,
        roles.MECHANICAL,
        roles.ELECTRICAL,
    )
    assert named == SIX
    assert all(one is row for one, row in zip(named, roles.SHIPPED, strict=True))
