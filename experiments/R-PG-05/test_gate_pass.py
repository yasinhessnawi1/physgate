"""Tests of gate_pass.py: §3.1's hold, R1's admission, the seed, R6 and the anchor, on fixtures.

Run explicitly, one file at a time: ``uv run pytest -q experiments/R-PG-05/test_gate_pass.py``.
No corpus of any experiment is read: the sets are fixture5's invented design.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks  # noqa: E402
import fixture5  # noqa: E402
import gate_pass as gp  # noqa: E402

A, B, C = "a" * 64, "b" * 64, "c" * 64
TEST = "experiments/R-PG-05/test_gate_pass.py"


def fills(**corrected: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "Scripts filled": {"date": "2026-12-07", "gate_pass.py": A, "tally5.py": B}
    }
    if corrected:
        out["Scripts corrected"] = [
            {"date": "2026-12-08", "gate_pass.py": A, "tally5.py": C, "test": TEST, **corrected}
        ]
    return out


def yes(_: str) -> bool:
    return True


def no(_: str) -> bool:
    return False


# ---------------------------------------------------------------- §3.1


def test_this_checkout_holds_section_3_1() -> None:
    assert gp.hold_g()["section_3_1"] == "held"


@pytest.mark.parametrize("table", ["TREES", "BLOBS", "SHA256"])
def test_another_hash_refuses(monkeypatch: pytest.MonkeyPatch, table: str) -> None:
    held = dict(getattr(gp, table))
    first = next(iter(held))
    held[first] = "0" * len(held[first])
    monkeypatch.setattr(gp, table, held)
    with pytest.raises(gp.RefusedError):
        gp.hold_g()


def test_another_catalogue_count_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gp, "CATALOGUE", {**gp.CATALOGUE, "quantities": 64})
    with pytest.raises(gp.RefusedError):
        gp.hold_g()


def test_the_hashes_are_the_criteria_s() -> None:
    crit = (HERE / "CRITERIA.md").read_text()
    for value in [gp.G, *gp.TREES.values(), *gp.BLOBS.values(), *gp.SHA256.values()]:
        assert value in crit
    for key in ("catalogue_digest_with_laws", "catalogue_digest_alone"):
        assert str(gp.CATALOGUE[key]) in crit
    assert "| 63; 34; 13 |" in crit and "| 9: 9 `warn` |" in crit


# ---------------------------------------------------------------- R1


def test_the_filled_pair_is_admitted() -> None:
    got = gp.admit(fills(), {"gate_pass.py": A, "tally5.py": B}, no)
    assert got["under"] == "Scripts filled"


def test_a_corrected_pair_citing_a_tracked_test_is_admitted() -> None:
    got = gp.admit(fills(test=TEST), {"gate_pass.py": A, "tally5.py": C}, yes)
    assert got["under"] == "Scripts corrected" and got["test"] == TEST


@pytest.mark.parametrize(
    ("entry", "tracked"),
    [
        ({"test": TEST}, False),
        ({"test": "experiments/R-PG-05/notes.md"}, True),
        ({"test": None}, True),
        ({"date": "2026-12-06"}, True),
        ({"date": "soon"}, True),
    ],
    ids=["untracked", "not-a-test", "no-test", "dated-before", "undated"],
)
def test_a_correction_without_its_dated_test_is_refused(
    entry: dict[str, Any], tracked: bool
) -> None:
    with pytest.raises(gp.RefusedError):
        gp.admit(fills(**entry), {"gate_pass.py": A, "tally5.py": C}, yes if tracked else no)


def test_any_other_digest_or_no_fill_is_refused() -> None:
    with pytest.raises(gp.RefusedError):
        gp.admit(fills(), {"gate_pass.py": A, "tally5.py": C}, yes)
    with pytest.raises(gp.RefusedError):
        gp.admit({}, {"gate_pass.py": A, "tally5.py": B}, yes)


def test_the_cli_refuses_before_scripts_filled_is_committed() -> None:
    done = subprocess.run(
        [sys.executable, "-I", str(HERE / "gate_pass.py"), "anchor", "--into", "/nonexistent/x"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert "refused" in json.loads(done.stdout)


def test_preflight_admits_this_checkout_s_own_digests() -> None:
    mine = gp.script_digests()
    said = {"Scripts filled": {"date": "2026-12-07", **mine}}
    got = gp.preflight(fills=said, is_tracked=no)
    assert got["scripts"]["under"] == "Scripts filled" and got["section_3_1"] == "held"


# ---------------------------------------------------------------- the pass


@pytest.fixture(scope="module")
def sets(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, str]]:
    from physgate.evaluation.inject.corpus import load_corpus

    root = tmp_path_factory.mktemp("sets")
    w = fixture5.write_writer(root / "w")
    table, sheet = fixture5.write_inputs(root / "in")
    checks.record_passed(w, root / "passed", "base")
    checks.record_passed(w, root / "passed", "revisions")
    e = fixture5.write_injections(root / "e")
    found = checks.injections_row(
        "pt", 1, root / "passed", e, table, sheet, root / "sets" / "gen-v1-pt", root / "wk",
        root / "log",
    )  # fmt: skip
    assert found["holds"]
    return root / "sets", {"pt": load_corpus(root / "sets" / "gen-v1-pt").manifest_sha256}


ANCHOR_FILLED = {"date": "2026-12-07", "gate_pass.py": A, "tally5.py": B, "anchor_sha256": C}
FACTS = {"scripts": {"under": "fixture"}, "section_3_1": "held", "anchor_filled": ANCHOR_FILLED}


def test_the_pass_uses_seed_101_and_repeats_byte_for_byte(
    sets: tuple[Path, dict[str, str]], tmp_path: Path
) -> None:
    from physgate.evaluation.inject.runner import control_id, review_id

    root, filled = sets
    got = gp.run(root, filled, tmp_path / "one", FACTS)
    assert got["systems"]["pt"]["records"] == 41
    lines = [json.loads(x) for x in (tmp_path / "one" / "records.jsonl").read_text().splitlines()]
    ids = {(x["side"], x["artefact"]): x["subtask_id"] for x in lines}
    assert ids[("injected", "a01")] == review_id(101, "a01")
    assert ids[("twin", "a01")] == control_id(101, "a01")
    again = gp.again(root, filled, tmp_path / "one", tmp_path / "two", FACTS)
    assert again["holds"] and again["compared"] == 41
    said = json.loads((tmp_path / "one" / "pass.json").read_text())
    assert said["seed"] == 101 and said["scripts"] == {"under": "fixture"}


def test_the_pass_prints_nothing_per_item(
    sets: tuple[Path, dict[str, str]], tmp_path: Path
) -> None:
    root, filled = sets
    printed = json.dumps(gp.run(root, filled, tmp_path / "p", FACTS))
    assert "a01" not in printed and "electrical" not in printed


def test_a_set_not_at_its_filled_digest_or_an_existing_output_refuses(
    sets: tuple[Path, dict[str, str]], tmp_path: Path
) -> None:
    root, _ = sets
    with pytest.raises(gp.RefusedError):
        gp.run(root, {"pt": "0" * 64}, tmp_path / "p", FACTS)
    (tmp_path / "q").mkdir()
    with pytest.raises(gp.RefusedError):
        gp.run(root, {}, tmp_path / "q", FACTS)


@pytest.mark.parametrize(
    "anchor_filled",
    [None, {**ANCHOR_FILLED, "anchor_sha256": None}, {**ANCHOR_FILLED, "date": "soon"}],
    ids=["none", "no-anchor-digest", "undated"],
)
def test_the_pass_refuses_before_anchor_filled_is_on_record(
    sets: tuple[Path, dict[str, str]], tmp_path: Path, anchor_filled: dict[str, Any] | None
) -> None:
    """§3.3: "Anchor filled" comes after "Scripts filled" and before the gate pass of the sets."""
    root, filled = sets
    facts = {**FACTS, "anchor_filled": anchor_filled}
    with pytest.raises(gp.RefusedError, match="Anchor filled"):
        gp.run(root, filled, tmp_path / "p", facts)
    with pytest.raises(gp.RefusedError, match="Anchor filled"):
        gp.again(root, filled, tmp_path / "p", tmp_path / "q", facts)
    assert not (tmp_path / "p").exists() and not (tmp_path / "q").exists()


def test_preflight_carries_anchor_filled_from_the_fills() -> None:
    """The committed fills' "Anchor filled" reaches the pass, or ``None`` when it is not there."""
    mine = gp.script_digests()
    said = {"Scripts filled": {"date": "2026-12-07", **mine}}
    assert gp.preflight(fills=said, is_tracked=no)["anchor_filled"] is None
    entry = {"date": "2026-12-07", **mine, "anchor_sha256": C}
    got = gp.preflight(fills={**said, gp.ANCHOR_FILLED: entry}, is_tracked=no)
    assert gp.anchor_on_record(got) == entry


def test_the_anchor_needs_ten_per_class(sets: tuple[Path, dict[str, str]], tmp_path: Path) -> None:
    from physgate.evaluation.inject.exceptions import CorpusError

    root, _ = sets
    (root / "v1").symlink_to(root / "gen-v1-pt")
    with pytest.raises(CorpusError):
        gp.anchor(root, tmp_path / "a", FACTS, draws=20)


def test_the_anchor_prints_counts_only_and_names_the_scripts(
    sets: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _ = sets
    monkeypatch.setattr(gp, "ANCHOR_CORPORA", ("gen-v1-pt",))
    monkeypatch.setattr(gp, "ANCHOR_PER_CLASS", 5)
    facts = {"scripts": {"under": "fixture", **gp.script_digests()}, "section_3_1": "held"}
    out = gp.anchor(root, tmp_path / "a", facts, draws=20)
    counts = out["corpora"]["gen-v1-pt"]
    assert counts["twin_failures"]["k"] == 0 and counts["R_gate"]["k"] == 20
    assert out["scripts"]["tally5.py"] == gp.script_digests()["tally5.py"]
    printed = json.dumps(out)
    assert "a01" not in printed and "electrical." not in printed
    again = gp.anchor_again(root, tmp_path / "a", tmp_path / "b", facts)
    assert again["holds"] and again["compared"] == 41
