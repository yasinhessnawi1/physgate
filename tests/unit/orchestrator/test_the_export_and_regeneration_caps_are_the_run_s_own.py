"""The export caps and the regeneration bounds are the run's own (``limits``).

A run that names none holds an export to 2,000,000 bytes, a module's to 16,000,000 bytes and 64
files, one regeneration to 600 s, a check's to 900 s and 8 sets, as before. One that names an
export scale of four holds them to four times as much; one that names the regeneration bounds is
given them, up to 1,800 s, 3,600 s and 16 sets.
"""

from __future__ import annotations

from pathlib import Path

from test_an_export_is_committed_only_in_its_module_s_exports_folder_within_its_caps import (
    EXPORTS,
    FILE_CAP,
    MODULE,
    TOO_BIG,
    _git,
    _step,
    _write,
)

from physgate.orchestrator import derived
from physgate.orchestrator.exports import MAX_MODULE_EXPORTS, cap_of
from physgate.orchestrator.merge import write_scope_violations
from physgate.orchestrator.run_config import RunLimits


def _commit(tmp_path: Path, files: dict[str, bytes | None]) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "run")
    _write(repo, {f"{MODULE}/chassis.py": b"length = 110\n"})
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _write(repo, files)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "attempt")
    return repo, base, _git(repo, "rev-parse", "HEAD")


def test_an_export_past_today_s_cap_is_in_scope_under_a_scale_of_four(tmp_path: Path) -> None:
    big = _step(FILE_CAP + 1)
    repo, base, commit = _commit(tmp_path, {f"{EXPORTS}/plate.step": big})
    assert write_scope_violations(repo, base, commit, MODULE) == [
        f"{EXPORTS}/plate.step ({TOO_BIG})"
    ]
    assert write_scope_violations(repo, base, commit, MODULE, export_scale=4) == []
    assert cap_of("m/exports/a.step", 4) == 4 * FILE_CAP


def test_a_module_s_file_count_cap_scales_too(tmp_path: Path) -> None:
    tiny = _step()
    files: dict[str, bytes | None] = {
        f"{EXPORTS}/p{n:03d}.step": tiny for n in range(MAX_MODULE_EXPORTS + 1)
    }
    repo, base, commit = _commit(tmp_path, files)
    assert write_scope_violations(repo, base, commit, MODULE) != []
    assert write_scope_violations(repo, base, commit, MODULE, export_scale=4) == []


def test_today_s_regeneration_bounds_are_the_code_s_and_a_run_may_name_more() -> None:
    assert derived.Regeneration().resolved() == (600, 900.0, 8)
    assert derived.Regeneration(1_800, 3_600.0, 16).resolved() == (1_800, 3_600.0, 16)
    limits = RunLimits(
        regeneration_timeout_s=1_800, regeneration_total_s=3_600, regeneration_sets=16
    )
    assert (limits.regeneration_timeout_s, limits.regeneration_total_s) == (1_800, 3_600)
    assert limits.regeneration_sets == 16
    # A recipe may name a timeout up to the largest a run may give; the run's bound is applied.
    field = derived.Derivation.model_fields["timeout_s"]
    assert any(getattr(m, "le", None) == 1_800 for m in field.metadata)


def test_a_check_out_of_time_says_the_run_s_own_deadline() -> None:
    refusal = derived._out_of_time("m/board.kicad_sch", 3_600.0)  # noqa: SLF001 - its words
    assert "deadline of 3600 s" in refusal.reason
    assert "deadline of 900 s" in derived._out_of_time("m/board.kicad_sch").reason  # noqa: SLF001


def _record(tmp_path: Path, timeout_s: int) -> object:
    import json
    from types import SimpleNamespace

    root = tmp_path / f"root-{timeout_s}"
    root.mkdir()
    entry = {
        "source": ".kicad_sch",
        "products": [".net"],
        "argv": ["{interpreter}", "-I", "{root}/regen.py", "{source}"],
        "timeout_s": timeout_s,
    }
    (root / derived.DERIVED_FILE).write_text(json.dumps({"derivations": [entry]}))
    return SimpleNamespace(roots=(str(root),))


def test_a_recipe_past_the_run_s_own_timeout_is_refused_as_before(tmp_path: Path) -> None:
    import pytest

    at_600 = derived.read_derivations(_record(tmp_path, 600))  # type: ignore[arg-type]
    assert at_600[0].derivation.timeout_s == 600
    # A run that names no bound refuses 601 with the words it always had.
    with pytest.raises(derived.DerivedError, match="less than or equal to 600"):
        derived.read_derivations(_record(tmp_path, 601))  # type: ignore[arg-type]
    # A run that names 1,800 takes it, and refuses past it.
    named = derived.read_derivations(_record(tmp_path, 1_800), timeout_s=1_800)  # type: ignore[arg-type]
    assert named[0].derivation.timeout_s == 1_800
    with pytest.raises(derived.DerivedError, match="less than or equal to 1200"):
        derived.read_derivations(_record(tmp_path, 1_201), timeout_s=1_200)  # type: ignore[arg-type]
