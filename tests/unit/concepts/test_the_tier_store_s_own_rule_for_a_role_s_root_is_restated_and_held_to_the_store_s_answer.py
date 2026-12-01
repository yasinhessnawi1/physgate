"""The tier store's own rule for a role's root is restated, and held to the store's answer.

The package imports nothing of the tier store, so the rule the store knows its role roots by is
written out again in it: a part named as a role, then a part only a role's root holds, or a
directory that lists one. Here the two are asked the same question over a table of paths
generated from the names either rule reads and from trees on disk, and must answer alike on
every one. A rule that drifts from the other (a name added, a case no longer folded, a listing
no longer read, an unlistable directory no longer counted) answers differently on a row.

The refusal the command makes is wider than the rule, never narrower: every path the store's
rule names is refused.
"""

from __future__ import annotations

import itertools
import os
from pathlib import Path
from typing import get_args

import pytest

from physgate.evaluation.tiers.manifest import VERSION_NAME as STORE_VERSION_NAME
from physgate.evaluation.tiers.store import (
    TEMPORARY,
    WITHHELD,
    WORK,
    WORKING,
    make_role_root,
    role_roots,
)
from physgate.evaluation.tiers.task import Role

VERSION = "c" * 64
#: A part of a path: the roles in their own and another case, names near one, the names only a
#: role's root holds in their own and another case, the work root's, and plain ones.
PARTS = (
    "control",
    "Firmware",
    "WHOLE_RUN",
    "whole-run",
    "controls",
    VERSION,
    VERSION.upper(),
    "c" * 63,
    "withheld",
    "Withheld",
    "work",
    ".version-ab12",
    ".Version-ab12",
    ".version_ab12",
    "author.working",
    "Check.Working",
    "working",
    "notes",
)


def test_the_names_and_the_roles_are_the_tier_store_s_own() -> None:
    from physgate.concepts import brief

    assert get_args(Role) == brief.ROLES
    assert brief.VERSION_NAME.pattern == STORE_VERSION_NAME.pattern
    assert (brief.WITHHELD, brief.WORK) == (WITHHELD, WORK)
    assert (brief.TEMPORARY, brief.WORKING_SUFFIX) == (TEMPORARY, WORKING)


def _trees(top: Path) -> list[Path]:
    """Folders on disk, each a case the rule reads the disk for; the folders of every tree."""
    real = top / "real"
    for role in get_args(Role):
        make_role_root(real / role)
    (real / "control" / "work" / "check-1" / "tasks").mkdir(parents=True)
    (real / "firmware" / VERSION / "held_out").mkdir(parents=True)
    plain = top / "plain"
    (plain / "control" / "notes").mkdir(parents=True)
    (plain / "whole_run").mkdir()
    (plain / "firmware" / "work").mkdir(parents=True)
    marked = top / "marked"
    (marked / "control").mkdir(parents=True)
    (marked / "control" / "author.working").write_text("{}\n")
    (marked / "Firmware" / ".version-ab12").mkdir(parents=True)
    twice = top / "twice"
    make_role_root(twice / "control")
    (twice / "control" / "work" / "firmware" / "notes").mkdir(parents=True)
    (top / "none").mkdir()
    return sorted(path for path in top.rglob("*") if path.is_dir())


def _table(top: Path) -> list[Path]:
    folders = [top, *_trees(top)]
    tails = [(), ("brief.md",), ("t", "brief.md")]
    tails += [(part, "brief.md") for part in PARTS]
    table = [folder.joinpath(*tail) for folder in folders for tail in tails]
    # Paths nothing on disk backs: every pair and triple of parts, so every part follows each.
    for parts in itertools.chain(
        itertools.product(PARTS, repeat=2), itertools.product(PARTS[:6], PARTS, PARTS[8:11])
    ):
        table.append(top.joinpath("none", *parts, "brief.md"))
    return table


def _the_store_s(path: Path) -> bool:
    return bool(role_roots((str(path),)))


def _restated(path: Path) -> bool:
    from physgate.concepts.brief import in_a_role_root

    # The store judges an entry as resolved; the package judges the path as spelt and as resolved.
    return in_a_role_root(str(path.resolve(strict=False)))


def test_the_restated_rule_answers_as_the_store_s_does_on_every_path(tmp_path: Path) -> None:
    table = _table(tmp_path)
    differing = [str(path) for path in table if _restated(path) != _the_store_s(path)]
    assert differing == []
    named = sum(_the_store_s(path) for path in table)
    # Neither answer is the table's only one: it asks both ways, many times.
    assert named > 200 and len(table) - named > 200, (named, len(table))


@pytest.mark.skipif(os.geteuid() == 0, reason="the superuser lists every directory")
def test_a_role_s_folder_that_cannot_be_listed_is_a_role_s_root_to_both(tmp_path: Path) -> None:
    locked = tmp_path / "somewhere" / "control"
    locked.mkdir(parents=True)
    inside = locked / "notes" / "brief.md"
    assert not _the_store_s(inside) and not _restated(inside)
    locked.chmod(0)
    try:
        assert _the_store_s(inside) and _restated(inside)
        # A store none of whose folders can be listed is a store, to both.
        assert _the_store_s(locked.parent) and _restated(locked.parent)
    finally:
        locked.chmod(0o700)


def test_every_path_the_store_s_rule_names_is_refused_as_a_brief(tmp_path: Path) -> None:
    from physgate.concepts.brief import brief_refusal

    table = _table(tmp_path)
    passed = [str(path) for path in table if _the_store_s(path) and brief_refusal(path, []) is None]
    assert passed == []
    # And the refusal is not everything: a plain path is taken.
    assert brief_refusal(tmp_path / "none" / "notes" / "brief.md", []) is None
