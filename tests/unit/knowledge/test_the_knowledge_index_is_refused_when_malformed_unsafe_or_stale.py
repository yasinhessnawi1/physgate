"""The knowledge index loads only whole, in its form, over files a session reads, and current.

Each row copies the fixture tree and its index into a fresh directory, changes one thing, and
expects the load refused with the reason for that one thing. The digests are rewritten after a
change to a knowledge file unless the row is about a stale digest, so each row plants exactly one
fault. A stale entry is the reason the digests exist: an entry written against text that has since
changed may describe what the text no longer says, so a single changed byte refuses the index.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from physgate.knowledge.index import KnowledgeIndexError, digest_of, load_index, sections

FIXTURE = Path(__file__).resolve().parent / "index_fixture"
DRIVER_SECTION = "1. A motor's stall current is checked against the driver"


def _copy(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "knowledge"
    shutil.copytree(FIXTURE / "knowledge", root)
    index = tmp_path / "index.toml"
    shutil.copyfile(FIXTURE / "index.toml", index)
    return index, root


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"the row's text to change is not in {path.name} exactly once"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _redigest(index: Path, root: Path) -> None:
    """Every listed file's digest rewritten to its bytes now."""
    text = index.read_text(encoding="utf-8")

    def current(found: re.Match[str]) -> str:
        return f'"{found[1]}" = "{digest_of((root / found[1]).read_bytes())}"'

    index.write_text(re.sub(r'"([a-z/_.]+\.md)" = "[0-9a-f]{64}"', current, text), encoding="utf-8")


def _refused(index: Path, root: Path, reason: str) -> None:
    with pytest.raises(KnowledgeIndexError, match=reason):
        load_index(index, root)


def test_the_fixture_index_loads_as_it_is(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    loaded = load_index(index, root)
    assert [e.name for e in loaded.entries][:2] == ["DRV8838", "50:1 Micro Metal Gearmotor HPCB 6V"]


def test_a_missing_index_is_refused(tmp_path: Path) -> None:
    _refused(tmp_path / "index.toml", tmp_path, "no knowledge index")


def test_an_index_that_is_a_link_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    link = tmp_path / "linked.toml"
    link.symlink_to(index)
    _refused(link, root, "no knowledge index")


def test_an_index_that_is_not_toml_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    index.write_text("version = 1\n[[entry]\n", encoding="utf-8")
    _refused(index, root, "not a UTF-8 TOML file")


@pytest.mark.parametrize(
    "version", ["version = 2", "version = 0", "version = true", 'version = "1"']
)
def test_an_index_of_another_version_is_refused(tmp_path: Path, version: str) -> None:
    index, root = _copy(tmp_path)
    _edit(index, "version = 1", version)
    _refused(index, root, "version this code does not read")


def test_an_index_without_a_version_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    _edit(index, "version = 1\n", "")
    _refused(index, root, "version this code does not read")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # An unknown key at the top, in an entry, and in a place.
        ("version = 1\n", 'version = 1\nwritten_by = "someone"\n'),
        ('name = "DRV8838"\n', 'name = "DRV8838"\nfamily = true\n'),
        (
            f'section = "{DRIVER_SECTION}" }}]\n\n[[entry]]\nkind = "component"\nname = "50:1',
            f'section = "{DRIVER_SECTION}", line = 3 }}]\n\n[[entry]]\nkind = "component"\n'
            'name = "50:1',
        ),
        # A kind that is neither, a missing field, an empty list of places.
        ('kind = "component"\nname = "DRV8838"', 'kind = "module"\nname = "DRV8838"'),
        ('covers = "The cell\'s discharge temperatures."\n', ""),
        (
            'at = [{ file = "electrical/standards.md", section = "3. Cells" }]',
            "at = []",
        ),
        # A digest that is not a sha256, and a value of a type no field has.
        (
            '"cross/standards.md" = "',
            '"cross/standards.md" = "0',
        ),
        ('covers = "Rule 21.3 only."', "covers = 2026-12-01"),
    ],
)
def test_an_index_not_in_the_form_is_refused(tmp_path: Path, old: str, new: str) -> None:
    index, root = _copy(tmp_path)
    _edit(index, old, new)
    _refused(index, root, "not in the index's form")


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        # A rubric only reviewers read, a staged candidate, a bounds table, a file no role loads.
        ("reviewers/standards.md", "no role's"),
        ("staging/standards.md", "no role's"),
        ("cross/skill.md", "only into files a role session always loads"),
        ("electrical/notes.md", "only into files a role session always loads"),
        ("electrical/bounds.toml", "not in the index's form"),
        ("../electrical/standards.md", "not in the index's form"),
        ("/electrical/standards.md", "not in the index's form"),
        ("Electrical/standards.md", "not in the index's form"),
    ],
)
def test_an_entry_pointing_outside_what_a_session_always_loads_is_refused(
    tmp_path: Path, path: str, reason: str
) -> None:
    index, root = _copy(tmp_path)
    target = root / path.lstrip("/").replace("../", "")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_text("# A file\n\n## 3. Cells\n\nThe NH15-2300.\n", encoding="utf-8")
    _edit(
        index,
        '{ file = "electrical/standards.md", section = "3. Cells" }',
        f'{{ file = "{path}", section = "3. Cells" }}',
    )
    _edit(index, "[files]\n", f'[files]\n"{path}" = "{digest_of(target.read_bytes())}"\n')
    _refused(index, root, reason)


def test_a_listed_file_that_is_a_link_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    real = tmp_path / "elsewhere.md"
    shutil.move(root / "firmware" / "skill.md", real)
    (root / "firmware" / "skill.md").symlink_to(real)
    _refused(index, root, "missing, a link or not a file")


def test_a_listed_file_in_a_linked_directory_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    real = tmp_path / "elsewhere"
    shutil.move(root / "mechanical", real)
    (root / "mechanical").symlink_to(real)
    _refused(index, root, "missing, a link or not a file")


def test_a_listed_file_that_is_missing_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    (root / "electrical" / "skill.md").unlink()
    _refused(index, root, "missing, a link or not a file")


@pytest.mark.parametrize(
    "change",
    [
        lambda text: text.replace("1.8 A peak", "2.8 A peak"),
        lambda text: text + "\n",
        lambda text: text.replace("\n", "\r\n"),
    ],
    ids=["a figure", "a trailing line end", "the line ends"],
)
def test_a_file_changed_since_the_index_was_written_refuses_the_index(
    tmp_path: Path, change: Callable[[str], str]
) -> None:
    index, root = _copy(tmp_path)
    target = root / "electrical" / "standards.md"
    target.write_bytes(change(target.read_text(encoding="utf-8")).encode("utf-8"))
    _refused(index, root, "has changed since the index was written")


def test_an_entry_pointing_into_a_file_with_no_digest_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    _edit(index, '"mechanical/standards.md" = ', '"mechanical/skill.md" = ')
    (root / "mechanical" / "skill.md").write_text("# Skill\n", encoding="utf-8")
    _refused(index, root, "lists no digest")


def test_a_listed_file_no_entry_points_into_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    (root / "control").mkdir()
    (root / "control" / "standards.md").write_text("# Control\n", encoding="utf-8")
    _edit(index, "[files]\n", '[files]\n"control/standards.md" = "' + "0" * 64 + '"\n')
    _redigest(index, root)
    _refused(index, root, "lists a file no entry points into")


def test_a_section_heading_not_in_its_file_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    _edit(index, 'section = "3. Cells"', 'section = "3. Batteries"')
    _refused(index, root, "not in its file exactly once")


def test_a_section_heading_written_twice_in_its_file_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    _edit(
        root / "electrical" / "standards.md",
        "## 4. Safety",
        "## 3. Cells\n\nAgain.\n\n## 4. Safety",
    )
    _redigest(index, root)
    _refused(index, root, "not in its file exactly once")


def test_a_heading_inside_a_fenced_block_is_no_section(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    fenced = "5. A heading inside a fence is no heading"
    assert fenced not in sections((root / "electrical" / "standards.md").read_text("utf-8"))
    _edit(index, 'section = "4. Safety"', f'section = "{fenced}"')
    _refused(index, root, "not in its file exactly once")


def test_a_section_that_mentions_none_of_the_entry_s_spellings_is_refused(tmp_path: Path) -> None:
    index, root = _copy(tmp_path)
    _edit(index, 'section = "3. Cells"', 'section = "2. The board is not its chip"')
    _refused(index, root, "mentions none of its spellings")


def test_a_section_holds_its_lower_headings_and_ends_at_the_next_of_its_level(
    tmp_path: Path,
) -> None:
    index, root = _copy(tmp_path)
    # The cell is named only under a lower heading inside the board's section: the board's
    # section holds it, so an entry pointing there loads (the row above shows the next heading
    # of the same level ends a section).
    _edit(root / "electrical" / "standards.md", "The NH15-2300 is", "The cell is")
    _edit(
        root / "electrical" / "standards.md",
        "## 3. Cells",
        "### 2.1 Its cell\n\nThe NH15-2300.\n\n## 3. Cells",
    )
    _edit(index, 'section = "3. Cells"', 'section = "2. The board is not its chip"')
    _redigest(index, root)
    try:
        loaded = load_index(index, root)
    except KnowledgeIndexError as refused:
        raise AssertionError(f"a lower heading ended the board's section: {refused}") from None
    assert loaded.match("NH15-2300").verdict == "covered"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # Two entries, and one entry, giving spellings that read as one name.
        ('name = "MP4423H"', 'name = "MP4423H"\naliases = ["drv-8838"]'),
        (
            'aliases = ["TI DRV8838", "DRV8838DSGR"]',
            'aliases = ["TI DRV8838", "DRV8838DSGR", "DRV 8838"]',
        ),
    ],
)
def test_two_spellings_that_read_as_one_name_are_refused(
    tmp_path: Path, old: str, new: str
) -> None:
    index, root = _copy(tmp_path)
    _edit(index, old, new)
    _refused(index, root, "read as one name")


@pytest.mark.parametrize(
    ("alias", "reason"),
    [
        ("- -", "reads as nothing"),
        ("DRV8838, DRV8837", "reads as a list"),
        ("DRV8838 or DRV8837", "reads as a list"),
    ],
)
def test_a_spelling_that_reads_as_nothing_or_as_a_list_is_refused(
    tmp_path: Path, alias: str, reason: str
) -> None:
    index, root = _copy(tmp_path)
    _edit(index, '"DRV8838DSGR"]', f'"DRV8838DSGR", "{alias}"]')
    _refused(index, root, reason)
