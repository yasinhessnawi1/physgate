"""What lies out of place in a tier-set store stops every start, and the refusal's words are true.

- **A copy of a role's root:** no run withholds one, under whatever name it lies at the store's
  top, so it counts as work left; an unrelated folder there, which holds nothing only a role's
  root holds, does not.
- **A stray file:** any entry the harness did not put there counts, and the words say so. The one
  file whose name is shown is the one the macOS Finder leaves, whose name can hold nothing
  sealed: another entry's name can be a held-out task's id, so it is counted and never shown.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from exposure_fixtures import StandInStore, stand_in_store

from physgate.evaluation.tiers.store import leftover_refusal, leftovers

FINDER = ".DS_Store"


@pytest.fixture
def made(tmp_path: Path) -> StandInStore:
    return stand_in_store(tmp_path / "s")


@pytest.mark.parametrize("name", ["control.bak", "old-control", "CONTROL-2", "_firmware"])
def test_a_copy_of_a_role_s_root_under_another_name_is_work_left(tmp_path: Path, name: str) -> None:
    # A version not checked yet: a check record in the copy would be counted by its own rule.
    made = stand_in_store(tmp_path / "unchecked", checked=False)
    assert leftover_refusal(made.store) is None
    shutil.copytree(made.store / "control", made.store / name)
    refused = leftover_refusal(made.store)
    assert refused is not None and refused[0] == "work_left", "a copy no run withholds was passed"
    assert leftovers(made.store)["work_left"] == 1
    assert "a copy of a role's root" in refused[1], refused[1]
    # A session that withholds the whole store but its own work withholds the copy with it.
    assert leftover_refusal(made.store, out_of_place=False) is None


def test_a_folder_at_the_store_s_top_that_holds_nothing_of_a_role_is_not_counted(
    made: StandInStore,
) -> None:
    (made.store / "notes").mkdir()
    (made.store / "firmware").mkdir()
    assert leftover_refusal(made.store) is None


@pytest.mark.parametrize("where", ["", "work", "{version}", "{version}/visible", "a task"])
def test_the_file_the_finder_leaves_is_named_where_it_lies(made: StandInStore, where: str) -> None:
    role = made.store / "control"
    if where == "a task":
        place = role / made.version / "visible" / made.tasks["visible"][0].id
    else:
        place = role / where.format(version=made.version)
    place.mkdir(exist_ok=True)
    (place / FINDER).write_bytes(b"\0")
    refused = leftover_refusal(made.store)
    assert refused is not None and refused[0] == "work_left", "a stray file no longer refuses"
    assert str(place / FINDER) in refused[1], refused[1]
    (place / FINDER).unlink()
    assert leftover_refusal(made.store) is None


@pytest.mark.parametrize("where", ["", "work", "{version}"])
def test_another_entry_out_of_place_is_counted_and_its_name_is_not_shown(
    made: StandInStore, where: str
) -> None:
    place = made.store / "control" / where.format(version=made.version)
    place.mkdir(exist_ok=True)
    sealed = made.tasks["held_out"][0].id
    (place / sealed).mkdir()
    refused = leftover_refusal(made.store)
    assert refused is not None and refused[0] == "work_left"
    assert sealed not in refused[1], "a held-out task's id is in the refusal"
    assert "any other entry the harness did not put there" in refused[1], refused[1]
    assert FINDER not in refused[1], "a file that is not there is spoken of"


def test_a_finder_file_in_a_sealed_place_is_not_looked_for(made: StandInStore) -> None:
    role = made.store / "control"
    task = role / made.version / "held_out" / made.tasks["held_out"][0].id
    (task / FINDER).write_bytes(b"\0")
    (role / FINDER).write_bytes(b"\0")
    refused = leftover_refusal(made.store)
    assert refused is not None and task.name not in refused[1], refused
