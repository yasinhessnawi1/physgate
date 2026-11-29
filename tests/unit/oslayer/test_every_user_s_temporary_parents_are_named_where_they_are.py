"""Every user's two temporary parents on the machine are named, each where it is.

Each user of the machine has its own two parents (``/var/tmp/pgs-<uid>``, ``/var/tmp/pgh-<uid>``).
Every session is refused every user's, so they are listed: each directory beside the two stems
whose name is exactly a stem's, a hyphen and decimal digits. Listed by reading the directory the
stems lie in, never by a pattern a rule would match later; a link or a file at such a name is not
one (nothing is followed), and neither is any other name. One this user cannot list is named all
the same: it is there.

Every parent here is a stand-in under the test's own directory.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from physgate.oslayer import harness_temp, session_temp


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """In place of ``/var/tmp``: the directory the two stems lie in."""
    place = Path(os.path.realpath(tmp_path)) / "var-tmp"
    place.mkdir()
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(place / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(place / "pgh"))
    return place


def test_every_user_s_parents_that_are_there_are_named(base: Path) -> None:
    me = os.getuid()
    for name in (f"pgs-{me}", f"pgh-{me}", "pgs-502", "pgh-502", "pgs-0", "pgh-70000"):
        (base / name).mkdir()
    assert harness_temp.every_users_parents() == tuple(
        sorted(
            str(base / name)
            for name in (f"pgs-{me}", f"pgh-{me}", "pgs-502", "pgh-502", "pgs-0", "pgh-70000")
        )
    )


def test_none_that_is_there_names_none(base: Path) -> None:
    assert harness_temp.every_users_parents() == ()
    (base / "other").mkdir()
    (base / "pgs").mkdir()
    assert harness_temp.every_users_parents() == ()


@pytest.mark.parametrize(
    "name",
    [
        "pgs-12a",
        "pgs-",
        "pgsx-501",
        "pgs-501x",
        "xpgs-501",
        "pgs--501",
        "pgs-501-1",
        "pgs-5 1",
        "pgs-501\n",
        "pgs-٥٠١",
        "pgs-５０１",
        "pgs_501",
        "PGS-501",
        "pgh-12a",
        "pgh-",
        "pghx-501",
        "pgi-501",
    ],
)
def test_a_name_that_is_not_a_stem_a_hyphen_and_decimal_digits_is_not_one(
    base: Path, name: str
) -> None:
    (base / name).mkdir()
    (base / "pgs-502").mkdir()
    assert harness_temp.every_users_parents() == (str(base / "pgs-502"),)


def test_a_link_at_such_a_name_is_not_one_and_is_not_followed(base: Path) -> None:
    elsewhere = base.parent / "elsewhere"
    elsewhere.mkdir()
    (base / "pgs-502").symlink_to(elsewhere)
    (base / "pgh-502").symlink_to(base / "missing")
    (base / "pgh-503").mkdir()
    named = harness_temp.every_users_parents()
    assert named == (str(base / "pgh-503"),)
    assert str(elsewhere) not in named


def test_a_file_at_such_a_name_is_not_one(base: Path) -> None:
    (base / "pgs-502").write_text("a file\n")
    (base / "pgh-502").mkdir()
    assert harness_temp.every_users_parents() == (str(base / "pgh-502"),)


def test_one_this_user_cannot_list_is_named_all_the_same(base: Path) -> None:
    closed = base / "pgh-502"
    closed.mkdir()
    closed.chmod(0)
    try:
        assert harness_temp.every_users_parents() == (str(closed),)
    finally:
        closed.chmod(0o700)


def test_each_is_named_where_the_stems_directory_really_is(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As /var is /private/var on macOS: the stems name a link to the directory.
    link = base.parent / "var-link"
    link.symlink_to(base)
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(link / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(link / "pgh"))
    (base / "pgs-502").mkdir()
    (base / "pgh-502").mkdir()
    assert harness_temp.every_users_parents() == (str(base / "pgh-502"), str(base / "pgs-502"))


def test_a_directory_of_the_stems_that_is_not_there_names_none(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(base / "missing" / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(base / "missing" / "pgh"))
    assert harness_temp.every_users_parents() == ()


def test_one_stem_s_directory_that_is_not_there_leaves_the_other_s_read(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(base / "missing" / "pgs"))
    (base / "pgh-502").mkdir()
    assert harness_temp.every_users_parents() == (str(base / "pgh-502"),)


def test_the_two_stems_in_two_directories_are_each_read_in_its_own(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = base.parent / "var-other"
    other.mkdir()
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(other / "pgh"))
    for place in (base, other):
        (place / "pgs-502").mkdir()
        (place / "pgh-502").mkdir()
    assert harness_temp.every_users_parents() == tuple(
        sorted((str(base / "pgs-502"), str(other / "pgh-502")))
    )
