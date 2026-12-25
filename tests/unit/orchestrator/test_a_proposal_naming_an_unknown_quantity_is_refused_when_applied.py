"""The orchestrator's second line: a quantity named by a misspelling of a relation's is refused.

The hook refuses it as the session writes it; the orchestrator refuses it again when it reads
the attempt's proposals from the commit, with a role the session could not choose, so a file
that reached the commit by any other route is refused all the same. Every other uncatalogued
name is read and written, and the gate records it as unchecked. The store itself does not
refuse such names: a corpus written straight into a store is unaffected.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from physgate.orchestrator.apply import ProposalRefusedError, read_proposals

_ENV = {
    "PATH": "/usr/bin:/bin",
    "HOME": os.devnull,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        env=_ENV,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, content in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _node(name: str) -> dict[str, Any]:
    return {
        "id": "electrical.driver",
        "kind": "component",
        "domain": "electrical",
        "owner_role": "electrical",
        "quantities": {
            name: {"value": 1, "unit": "A", "source": "datasheet", "written_by": "electrical"}
        },
        "requirements": [],
        "constrains": [],
        "model": None,
        "geometry_hash": "sha256:" + "0" * 64,
        "updated": "2026-10-19T00:00:00Z",
        "no_change_justified": {},
    }


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    base = _commit(repo, {"m.txt": "one\n"}, "one")
    (tmp_path / "graph").mkdir()
    return repo, base


def test_a_proposal_with_a_catalogued_name_is_read(repo: tuple[Path, str], tmp_path: Path) -> None:
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node("current_limit"))}, "proposal")
    (found,) = read_proposals(root, base, commit, tmp_path / "graph", role="electrical")
    assert found["id"] == "electrical.driver"


def test_a_proposal_naming_an_uncatalogued_quantity_that_shadows_none_is_read(
    repo: tuple[Path, str], tmp_path: Path
) -> None:
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node("logic_voltage"))}, "proposal")
    (found,) = read_proposals(root, base, commit, tmp_path / "graph", role="electrical")
    assert "logic_voltage" in found["quantities"]


@pytest.mark.parametrize(
    ("name", "shadowed"),
    [
        ("currentlimit", "current_limit"),
        ("stall_currnt", "stall_current"),
        ("mess", "mass"),
        ("moss", "mass"),
        ("mask", "mass"),
    ],
)
def test_a_proposal_naming_a_near_spelling_of_a_relation_s_quantity_is_refused(
    repo: tuple[Path, str], tmp_path: Path, name: str, shadowed: str
) -> None:
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node(name))}, "proposal")
    with pytest.raises(ProposalRefusedError, match=f"{name} shadows {shadowed}"):
        read_proposals(root, base, commit, tmp_path / "graph", role="electrical")


def test_a_proposal_naming_a_misspelt_relation_quantity_is_refused_naming_both(
    repo: tuple[Path, str], tmp_path: Path
) -> None:
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node("supported_mas"))}, "proposal")
    with pytest.raises(ProposalRefusedError, match="supported_mas") as caught:
        read_proposals(root, base, commit, tmp_path / "graph", role="electrical")
    assert "shadows supported_mass" in str(caught.value)  # the relation's quantity, named
    assert caught.value.subject == "electrical.driver"


@pytest.mark.parametrize(
    "name", ["motor_current", "standby_current", "idle_current", "max", "dry_mass"]
)
def test_a_different_name_is_read_and_written(
    repo: tuple[Path, str], tmp_path: Path, name: str
) -> None:
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node(name))}, "proposal")
    (found,) = read_proposals(root, base, commit, tmp_path / "graph", role="electrical")
    assert name in found["quantities"]


@pytest.mark.parametrize(
    ("name", "shadowed"),
    [("Stall_Current", "stall_current"), ("STALL_CURRENT", "stall_current"), ("MASS", "mass")],
)
def test_a_relation_s_quantity_in_capitals_is_refused(
    repo: tuple[Path, str], tmp_path: Path, name: str, shadowed: str
) -> None:
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node(name))}, "proposal")
    # The nearest names help the session only if they are found in spite of the capitals.
    told = rf"{name} shadows {shadowed} \(nearest [^)]*{shadowed}"
    with pytest.raises(ProposalRefusedError, match=told):
        read_proposals(root, base, commit, tmp_path / "graph", role="electrical")


@pytest.mark.parametrize("where", ["name", "edge"])
def test_a_proposal_holding_half_a_character_is_refused(
    repo: tuple[Path, str], tmp_path: Path, where: str
) -> None:
    """The store would write it, and no reader could take the journal back."""
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    payload = _node("logic_\ud800" if where == "name" else "logic_voltage")
    if where == "edge":
        payload["constrains"] = ["electrical.\ud800"]
    text = json.dumps(payload)
    assert "\\ud800" in text  # an escape: the file itself is plain ASCII
    commit = _commit(root, {path: text}, "proposal")
    with pytest.raises(ProposalRefusedError, match="lone surrogate"):
        read_proposals(root, base, commit, tmp_path / "graph", role="electrical")


def _nested(depth: int) -> bytes:
    text = json.dumps(_node("logic_voltage") | {"model": "HERE"})
    return text.replace('"HERE"', "[" * depth + "]" * depth).encode()


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b'{"id": "electrical.driver", "model": "\xff"}', id="bytes that are no UTF-8"),
        pytest.param(b'{"id": "electrical.driver", "model": ' + b"9" * 5000 + b"}", id="digits"),
        pytest.param(_nested(200_000), id="nested past the reader"),
        pytest.param(b"{", id="no JSON"),
    ],
)
def test_a_proposal_no_reader_can_take_in_is_refused_and_ends_nothing(
    repo: tuple[Path, str], tmp_path: Path, content: bytes
) -> None:
    """A session writes these bytes, so they are its refusal, never an error out of the run."""
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    (root / path).parent.mkdir(parents=True)
    (root / path).write_bytes(content)
    commit = _commit(root, {"other.txt": "two\n"}, "proposal")
    try:
        read_proposals(root, base, commit, tmp_path / "graph", role="electrical")
    except (ValueError, RecursionError) as exc:
        pytest.fail(f"{type(exc).__name__} came out of the reader")
    except ProposalRefusedError as exc:
        assert str(exc).startswith(f"{path} is not JSON")
        assert exc.subject == path
    else:
        pytest.fail("the proposal was read")


def test_a_nesting_the_reader_takes_and_the_writer_does_not_is_refused(
    repo: tuple[Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # How deep each goes differs between machines, so the writer's end is played here.
    from physgate.orchestrator import apply

    def too_deep(payload: object) -> bool:
        raise RecursionError

    monkeypatch.setattr(apply, "_holds_half_a_character", too_deep)
    root, base = repo
    path = ".physgate/proposals/electrical.driver.json"
    commit = _commit(root, {path: json.dumps(_node("logic_voltage"))}, "proposal")
    with pytest.raises(ProposalRefusedError, match="is not JSON"):
        read_proposals(root, base, commit, tmp_path / "graph", role="electrical")
