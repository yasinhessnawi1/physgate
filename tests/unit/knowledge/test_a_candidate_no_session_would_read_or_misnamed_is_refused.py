"""Two staged candidates a promotion refuses: one no session would read, and one misnamed.

A session is given the standards of ``cross``, the domain every role reads, and no skill file of
it. A skill or an antipattern promoted there would reach no one, though the person was told it was
promoted. And a staged file that names another candidate than its own file name would put a
candidate in the record that nobody promoted: the person typed the file's name.

Both are refused with nothing written and the file left staged. A standards candidate for
``cross``, and a rubric, are promoted as before.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from physgate.knowledge import staging
from physgate.knowledge.loader import CROSS, always_loaded
from physgate.knowledge.promote import PromotionError, _apply, find_staged
from physgate.knowledge.staging import Kind

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reviewers"))
from rubric_fixture import PLACEHOLDER  # noqa: E402


def _stage(root: Path, kind: Kind, domain: str, *, replaces: bool = False) -> Path:
    where = staging.RUBRIC_STAGING_ROOT if kind == "rubric" else staging.STAGING_ROOT
    text = PLACEHOLDER if kind == "rubric" else "# A text\n"
    return staging.append(
        kind, text, "e-1", domain=domain, staging_root=root / where, replaces=replaces
    )


def _promote(root: Path, candidate_id: str) -> Path:
    return _apply(
        candidate_id,
        by="a person",
        staging_root=root / staging.STAGING_ROOT,
        knowledge_root=root / "knowledge",
        promotions_path=root / "knowledge" / "promotions.jsonl",
        rubric_staging_root=root / staging.RUBRIC_STAGING_ROOT,
    )


def _written(root: Path) -> list[Path]:
    """Every file of the library but what is staged."""
    return [p for p in (root / "knowledge").rglob("*") if p.is_file() and "staging" not in p.parts]


def _refused(root: Path, candidate_id: str) -> str:
    try:
        _promote(root, candidate_id)
    except PromotionError as exc:
        assert _written(root) == []
        return str(exc)
    pytest.fail(f"it was promoted: {_written(root)}")


@pytest.mark.parametrize(
    ("kind", "replaces"), [("skill", False), ("skill", True), ("antipattern", False)]
)
def test_a_skill_or_an_antipattern_for_every_role_is_refused_and_pointed_to_the_standards(
    tmp_path: Path, kind: Kind, replaces: bool
) -> None:
    staged = _stage(tmp_path, kind, CROSS, replaces=replaces)
    assert "standards candidate for cross" in _refused(tmp_path, staged.stem)
    assert staged.exists()


@pytest.mark.parametrize("kind", ["standards", "skill", "antipattern"])
@pytest.mark.parametrize("domain", [CROSS, "control"])
def test_what_a_promotion_writes_is_a_file_some_session_is_given(
    tmp_path: Path, kind: Kind, domain: str
) -> None:
    staged = _stage(tmp_path, kind, domain)
    if domain == CROSS and kind != "standards":
        _refused(tmp_path, staged.stem)
        return
    try:
        written = _promote(tmp_path, staged.stem)
    except PromotionError as exc:
        pytest.fail(f"a candidate a session would read was refused: {exc}")
    assert written.relative_to(tmp_path) in always_loaded("control")


@pytest.mark.parametrize("kind", ["standards", "skill", "antipattern", "rubric"])
def test_a_file_that_names_another_candidate_than_its_name_is_refused(
    tmp_path: Path, kind: Kind
) -> None:
    staged = _stage(tmp_path, kind, "control")
    renamed = staged.rename(staged.with_name("b" * 32 + ".json"))
    assert "another id" in _refused(tmp_path, renamed.stem)
    assert renamed.exists()
    held = json.loads(renamed.read_text())
    renamed.write_text(json.dumps({**held, "candidate_id": renamed.stem}))
    _promote(tmp_path, renamed.stem)
    (line,) = (tmp_path / "knowledge" / "promotions.jsonl").read_text().splitlines()
    assert json.loads(line)["candidate_id"] == renamed.stem


def test_the_finder_a_reader_uses_refuses_them_as_the_write_does(tmp_path: Path) -> None:
    roots = (tmp_path / staging.STAGING_ROOT, tmp_path / staging.RUBRIC_STAGING_ROOT)
    for_every_role = _stage(tmp_path, "skill", CROSS)
    with pytest.raises(PromotionError, match="no session is given"):
        find_staged(for_every_role.stem, *roots)
    own = _stage(tmp_path, "skill", "control")
    copied = own.with_name("copied.json")
    copied.write_bytes(own.read_bytes())
    with pytest.raises(PromotionError, match="another id"):
        find_staged("copied", *roots)
    found = find_staged(own.stem, *roots)
    assert found is not None and found[0] == "skill"
