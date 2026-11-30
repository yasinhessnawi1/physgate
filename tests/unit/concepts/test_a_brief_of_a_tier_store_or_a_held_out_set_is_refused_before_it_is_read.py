"""A brief of a tier store or a held-out set is refused before it is read, and no call is made.

A set leaves no run configuration, so the exposure register would never learn that a tier's
brief had been shown to a model. The command therefore refuses such a brief by its path, as
spelt and as resolved: one that reaches a root the parameters name as held out or withheld
whole, one inside an evaluation corpus, and one beneath a folder named as only a tier store
names its folders. The names are the store's own, held equal here.

Refused means: exit 2, nothing spawned, no folder made, and the brief never opened (the row
gives a path that cannot be opened at all, and the refusal is the same).
"""

from __future__ import annotations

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
from physgate.evaluation.tiers.store import PROTECTED, TEMPORARY, WITHHELD, WORKING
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


def test_a_store_s_work_root_is_known_only_where_the_parameters_name_it(tmp_path: Path) -> None:
    # The stated limit: a folder called work is any folder's name, so the path alone says nothing.
    brief = _brief(tmp_path / "store" / "control" / "work" / "task-1" / "brief.md")
    assert brief_refusal(brief, []) is None
    assert brief_refusal(brief, [str(tmp_path / "store" / "control" / "work")]) is not None
