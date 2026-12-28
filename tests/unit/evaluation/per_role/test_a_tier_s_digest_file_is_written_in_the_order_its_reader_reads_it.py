"""A tier's digest file lists its files in the order the reader that holds the tier to it does.

Both list every file by its path as plain text. Sorted part by part instead, the folder ``plant``
comes before the folder ``plant-b``; as text ``plant-b/...`` comes before ``plant/...``. A split
that put both in one protected tier wrote a list its own reader refused as changed, so a sound
version could not be cut. A tier both orders agree on has the bytes and the digest it had, and a
list with a changed, a missing or an added file is refused as before. Every tier here is made up.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from task_fixtures import controller, own_task, write_task_dir

from physgate.evaluation.tiers.authoring import CANARIES_NAME, SUMS_NAME, sha256sums
from physgate.evaluation.tiers.heldout import tier_digest
from physgate.evaluation.tiers.manifest import TierSetError, read_version, tier_record
from physgate.evaluation.tiers.store import write_version
from physgate.evaluation.tiers.task import canonical_json

#: Names both orders sort alike, and names they sort apart.
AGREED = ("alpha/task.json", "beta/references/good/answer.json", "beta/task.json")
APART = {
    "a dash": ("plant/task.json", "plant-b/task.json"),
    "a dot": ("plant/task.json", "plant.b/task.json"),
    "a folder and a file": ("one/good/answer.json", "one/good.json"),
}


def _by_parts(root: Path) -> str:
    """The list as it was written before: the paths sorted part by part."""
    return (
        "\n".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}"
            for p in sorted(root.rglob("*"))
            if p.is_file() and p.name not in (SUMS_NAME, CANARIES_NAME)
        )
        + "\n"
    )


def _tier(root: Path, names: tuple[str, ...]) -> Path:
    tier = root.resolve() / "validation"
    for name in names:
        path = tier / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"what {name} holds")
    (tier / CANARIES_NAME).write_text("[]\n")
    return tier


def _reads(tier: Path) -> str:
    try:
        return tier_record(tier, protected=True).sha256
    except TierSetError as exc:
        return str(exc.context["refused_because"])


@pytest.mark.parametrize("names", APART.values(), ids=APART.keys())
def test_a_tier_whose_names_share_a_beginning_reads_as_the_list_it_was_written_with(
    tmp_path: Path, names: tuple[str, ...]
) -> None:
    tier = _tier(tmp_path, names)
    (tier / SUMS_NAME).write_text(_by_parts(tier))
    assert _reads(tier) == "tier_changed", "the two orders do not differ on these names"
    (tier / SUMS_NAME).write_text(sha256sums(tier))
    assert _reads(tier) == tier_digest(tier)
    assert hashlib.sha256(sha256sums(tier).encode()).hexdigest() == tier_digest(tier)


def test_a_tier_both_orders_agree_on_keeps_its_bytes_and_its_digest(tmp_path: Path) -> None:
    tier = _tier(tmp_path, AGREED)
    assert sha256sums(tier) == _by_parts(tier)
    (tier / SUMS_NAME).write_text(_by_parts(tier))
    assert _reads(tier) == hashlib.sha256(_by_parts(tier).encode()).hexdigest()


@pytest.mark.parametrize("what", ["changed", "missing", "added"])
@pytest.mark.parametrize("names", [AGREED, APART["a dash"]], ids=["agreed", "apart"])
def test_a_list_that_is_not_the_tier_s_files_is_still_refused(
    tmp_path: Path, names: tuple[str, ...], what: str
) -> None:
    tier = _tier(tmp_path, names)
    (tier / SUMS_NAME).write_text(sha256sums(tier))
    assert _reads(tier) != "tier_changed"
    if what == "changed":
        (tier / names[0]).write_text("something else")
    elif what == "missing":
        (tier / names[0]).unlink()
    else:
        (tier / names[0]).with_name("more.json").write_text("one more")
    assert _reads(tier) == "tier_changed"


def test_a_version_is_cut_where_one_task_s_id_begins_with_another_s(tmp_path: Path) -> None:
    store = tmp_path.resolve() / "store"
    pool = store / "control" / "withheld" / "pool"
    ids = [f"control.t{i:02d}{end}" for i in range(12) for end in ("", "-b")]
    for task_id in ids:
        write_task_dir(
            pool / task_id,
            own_task(id=task_id, brief=f"Stabilise the plant {task_id[8:]}. Answer here."),
            {"good": (controller(), None), "bad_slow": (controller(), "settling")},
        )
    manifest, _ = write_version(
        store / "control",
        sorted(p for p in pool.iterdir() if p.is_dir()),
        role="control",
        seed=5,
        model="claude-sonnet-5",
        runtime="2.1.301",
        provenance=canonical_json({"sessions": [{"session_id": "s-1", "end": "ended"}]}),
        retire=pool,
        generated="2026-11-08",
    )
    version = store / "control" / manifest.version
    assert read_version(version) == manifest
    apart = [
        tier
        for tier in ("validation", "held_out")
        if _by_parts(version / tier) != sha256sums(version / tier)
    ]
    assert apart, "no protected tier of this split holds two such ids"
    assert json.loads((version / "tierset.json").read_text())["version"] == manifest.version
