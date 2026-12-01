"""A brief of a tier store or a held-out set is refused before it is read, and no call is made.

A set leaves no run configuration, so the exposure register would never learn that a tier's
brief had been shown to a model. The command therefore refuses such a brief by its path, as
spelt and as resolved: one that reaches a root the parameters name as held out or withheld
whole, one inside an evaluation corpus, one beneath a folder named as only a tier store names
its folders, one anywhere in a role's root (its work root, where the blind check's copy of the
held-out tasks and the baseline trials lie, included), and one in or beside a run's folder.
The names are the store's own, held equal here. Where the disk cannot be asked, it is refused.

Refused means: exit 2, nothing spawned, no folder made, and the brief never opened (the row
gives a path that cannot be opened at all, and the refusal is the same).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from concepts_command_rig import params_of, run_command
from concepts_rig import BRIEF, FIRST, stream

from physgate.concepts.brief import (
    STORE_NAMES,
    TEMPORARY_PREFIX,
    VERSION_NAME,
    WORKING_SUFFIX,
    brief_refusal,
)
from physgate.evaluation.tiers.manifest import VERSION_NAME as STORE_VERSION_NAME
from physgate.evaluation.tiers.store import (
    PROTECTED,
    TEMPORARY,
    WITHHELD,
    WORKING,
    make_role_root,
)
from physgate.orchestrator.decompose import REGISTER_RECORDS
from physgate.ui.paths import CORPUS_DIR

VERSION = "c" * 64


def test_the_names_are_the_tier_store_s_own() -> None:
    assert VERSION_NAME.pattern == STORE_VERSION_NAME.pattern
    assert frozenset({*PROTECTED, WITHHELD}) == STORE_NAMES
    # Parts are compared with a hyphen read as an underscore, so the prefix is held so too.
    assert TEMPORARY.replace("-", "_") == TEMPORARY_PREFIX and WORKING == WORKING_SUFFIX
    assert CORPUS_DIR == "corpora"


def _brief(at: Path) -> Path:
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text(BRIEF)
    return at


@pytest.mark.parametrize(
    "beneath",
    [
        f"store/control/{VERSION}/held_out/task-1/brief.md",
        f"store/control/{VERSION}/validation/task-1/brief.md",
        f"store/control/{VERSION}/visible/task-1/brief.md",
        "store/control/withheld/pool/task-1/brief.md",
        "store/control/.version-ab12/visible/task-1/brief.md",
        "store/control/author.working/task-1/brief.md",
        "store/control/Check.Working/brief.md",
        # A version's folder and a store's work in progress, refused by their own names where
        # no folder named as a role is above them to refuse them as a role root's.
        f"anywhere/{VERSION}/visible/task-1/brief.md",
        f"anywhere/{VERSION.upper()}/brief.md",
        "anywhere/author.working/task-1/brief.md",
        "anywhere/Check.Working/brief.md",
        "anywhere/held-out/brief.md",
        "anywhere/Held_Out/brief.md",
        "checkout/corpora/injected/brief.md",
        "checkout/Corpora/brief.md",
    ],
)
def test_a_brief_beneath_a_folder_a_tier_store_names_is_refused_and_nothing_is_spent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    beneath: str,
) -> None:
    ran = run_command(
        tmp_path, monkeypatch, capsys, stream(FIRST), brief=_brief(tmp_path / beneath)
    )
    assert ran.code == 2
    assert "the brief lies" in ran.error["error"]
    assert ran.binary.spawns == [] and not ran.folder.exists()
    assert ran.out == ""


@pytest.mark.parametrize("key", ["held_out", "withheld_whole"])
def test_a_brief_under_a_root_the_parameters_name_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    root = tmp_path / "set-apart"
    brief = _brief(root / "tasks" / "brief.md")
    named: dict[str, Any] = {key: [str(root)]}
    if key == "held_out":
        named["held_out_sha256"] = ["0" * 64]
    ran = run_command(
        tmp_path, monkeypatch, capsys, stream(FIRST), brief=brief, params=params_of(**named)
    )
    assert ran.code == 2 and "reaches a root" in ran.error["error"]
    assert ran.binary.spawns == [] and not ran.folder.exists()


def test_a_link_into_a_tier_is_the_tier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real = _brief(tmp_path / "store" / "control" / VERSION / "held_out" / "t" / "brief.md")
    link = tmp_path / "briefs" / "plain.md"
    link.parent.mkdir()
    link.symlink_to(real)
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), brief=link)
    assert ran.code == 2 and ran.binary.spawns == []
    root = tmp_path / "set-apart"
    inside = _brief(root / "brief.md")
    other = tmp_path / "briefs" / "other.md"
    other.symlink_to(inside)
    assert brief_refusal(other, [str(root)]) is not None
    assert brief_refusal(other, []) is None


def test_the_refusal_comes_before_the_brief_is_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # No file is there to open: a command that read first would say it could not read it.
    missing = tmp_path / "store" / "control" / VERSION / "held_out" / "t" / "brief.md"
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), brief=missing)
    assert ran.code == 2 and "the brief lies" in ran.error["error"]
    unreadable = run_command(
        tmp_path, monkeypatch, capsys, stream(FIRST), brief=tmp_path / "briefs" / "none.md"
    )
    assert unreadable.code == 2 and "cannot be read" in unreadable.error["error"]


def test_a_brief_that_belongs_to_no_tier_is_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "set-apart"
    root.mkdir()
    brief = _brief(tmp_path / "briefs" / "product.md")
    assert brief_refusal(brief, [str(root)]) is None
    ran = run_command(
        tmp_path,
        monkeypatch,
        capsys,
        stream(FIRST),
        brief=brief,
        params=params_of(held_out=[str(root)], held_out_sha256=["0" * 64]),
    )
    assert ran.code == 0, ran.err
    assert len(ran.binary.spawns) == 1


@pytest.mark.parametrize(
    "beneath",
    [
        "control/work/check-1/tasks/t1/brief.md",
        "control/work/baseline-r1-x/place/session/brief.md",
        "firmware/work/brief.md",
        "whole_run/brief.md",
        "cased/Control/notes/brief.md",
    ],
    ids=[
        "the blind check's copy",
        "a baseline trial's place",
        "the work root itself",
        "the role's root itself",
        "the role's name in another case",
    ],
)
def test_a_brief_anywhere_in_a_role_s_root_is_refused_its_work_root_too_and_nothing_is_spent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    beneath: str,
) -> None:
    # A role's root as the store makes one: the withheld root and the work root, nothing else.
    for role in ("control", "firmware", "whole_run", "cased/Control"):
        make_role_root(tmp_path / "store" / role)
    brief = _brief(tmp_path / "store" / beneath)
    assert brief_refusal(brief, []) is not None
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), brief=brief)
    assert ran.code == 2 and "the brief lies" in ran.error["error"]
    assert ran.binary.spawns == [] and not ran.folder.exists()


def test_a_role_s_work_root_is_refused_by_its_names_whatever_the_disk_holds(tmp_path: Path) -> None:
    # No store on disk at all: a part named as a role, then one named as its work root.
    for spelt in ("firmware/work/brief.md", "Whole_Run/Work/t/brief.md"):
        assert brief_refusal(tmp_path / "anywhere" / spelt, []) is not None, spelt
    # Either name alone is any folder's, and a role with a plain folder in it is no root.
    for spelt in ("work/brief.md", "control/brief.md", "control/notes/work/brief.md"):
        assert brief_refusal(_brief(tmp_path / "plain" / spelt), []) is None, spelt


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser lists every directory")
def test_a_folder_named_as_a_role_that_cannot_be_listed_is_taken_for_a_role_s_root(
    tmp_path: Path,
) -> None:
    locked = tmp_path / "somewhere" / "control"
    locked.mkdir(parents=True)
    brief = locked / "notes" / "brief.md"
    assert brief_refusal(brief, []) is None
    locked.chmod(0)
    try:
        assert brief_refusal(brief, []) is not None
    finally:
        locked.chmod(0o700)


def test_a_link_that_lies_in_a_tier_is_refused_though_it_resolves_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The path as typed is judged too: resolved alone, this one is a plain file's.
    plain = _brief(tmp_path / "briefs" / "plain.md")
    link = tmp_path / "store" / "control" / VERSION / "held_out" / "t" / "brief.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(plain)
    assert brief_refusal(plain, []) is None
    assert brief_refusal(link, []) is not None
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), brief=link)
    assert ran.code == 2 and ran.binary.spawns == []


@pytest.mark.parametrize("record", sorted(REGISTER_RECORDS))
def test_a_brief_inside_a_run_s_a_trial_s_or_a_decomposition_s_folder_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    record: str,
) -> None:
    run = tmp_path / "runs" / "r1-0001-1"
    brief = _brief(run / "target" / "docs" / "brief.md")
    assert brief_refusal(brief, []) is None
    (run / record).write_text("{}\n")
    assert brief_refusal(brief, []) is not None
    assert brief_refusal(_brief(run / "brief.md"), []) is not None
    ran = run_command(tmp_path, monkeypatch, capsys, stream(FIRST), brief=brief)
    assert ran.code == 2 and "the brief lies inside a run's" in ran.error["error"]
    assert ran.binary.spawns == [] and not ran.folder.exists()


def test_a_brief_in_a_folder_that_runs_are_made_in_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    brief = _brief(root / "brief.md")
    (root / "notes").mkdir()
    assert brief_refusal(brief, []) is None
    (root / "r1-0001-1").mkdir()
    (root / "r1-0001-1" / "run.json").write_text("{}\n")
    assert brief_refusal(brief, []) is not None
    # A run two folders away says nothing of this one: only the brief's own folder is looked in.
    assert brief_refusal(_brief(tmp_path / "briefs" / "brief.md"), []) is None


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser looks into every directory")
def test_a_folder_beside_the_brief_that_cannot_be_looked_into_refuses_it(tmp_path: Path) -> None:
    brief = _brief(tmp_path / "desk" / "brief.md")
    closed = tmp_path / "desk" / "closed"
    closed.mkdir()
    assert brief_refusal(brief, []) is None
    closed.chmod(0)
    try:
        assert brief_refusal(brief, []) is not None
    finally:
        closed.chmod(0o700)
