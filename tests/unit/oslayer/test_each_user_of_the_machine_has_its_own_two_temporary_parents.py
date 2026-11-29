"""Each user of the machine has its own two temporary parents: two accounts run the harness at once.

The parent of every session's own temporary directory and the parent of every harness process's are
named for the user that runs (``/var/tmp/pgs-<uid>``, ``/var/tmp/pgh-<uid>``): beside another
user's, never the same folder, and neither is made, entered or changed by the other. Each is still
held to be this user's alone (a folder at this user's name that another owns, that is open to
others or that is a link is refused, and nothing is made), and a session's own directory is still
short enough for Claude Code to take. The two parents as they were named before each user had its
own (``/var/tmp/pgs``, ``/var/tmp/pgh``) are never made or used.

Every parent here is a stand-in under the test's own directory: the module's own names are pointed
there. The other user is this one under another numeric id, as a test running as one user cannot
own a folder as another.
"""

from __future__ import annotations

import os
import secrets
import shutil
from pathlib import Path

import pytest

from physgate.hooks.settings import OS_LAYER_TEMP_LIMIT
from physgate.oslayer import harness_temp, session_temp


def _listing(top: Path) -> list[tuple[str, str]]:
    """Everything beneath ``top``, by its path and its bytes (a directory's are empty)."""
    return sorted(
        (str(p.relative_to(top)), "" if p.is_dir() else p.read_text()) for p in top.rglob("*")
    )


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where this test's two parents are named from, in place of ``/var/tmp``."""
    here = tmp_path.resolve()
    monkeypatch.setattr(session_temp, "SESSION_TEMPS", str(here / "pgs"))
    monkeypatch.setattr(harness_temp, "HARNESS_TEMPS", str(here / "pgh"))
    monkeypatch.setattr(harness_temp, "_OWN", {})
    return here


def _stand_in(place: Path) -> Path:
    """A folder of another's at ``place``, mode 700, holding one file of theirs."""
    place.mkdir(mode=0o700)
    (place / "theirs").mkdir(mode=0o700)
    (place / "theirs" / "output").write_text("another user's\n")
    return place


def test_two_users_parents_lie_side_by_side_each_named_for_its_user(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    me = os.getuid()
    other = me + 1
    assert session_temp.session_temps_root() == f"{base}/pgs-{me}"
    assert harness_temp.harness_temps_root() == f"{base}/pgh-{me}"
    theirs = [_stand_in(base / f"pgs-{other}"), _stand_in(base / f"pgh-{other}")]
    before = [_listing(p) for p in theirs]
    session = session_temp.make_session_temp()
    harness = harness_temp.harness_temp_dir()
    assert session.parent == base / f"pgs-{me}" and session.is_dir()
    assert harness.parent == base / f"pgh-{me}" and harness.is_dir()
    assert [_listing(p) for p in theirs] == before, "this user changed another user's parent"
    # The same code run as the other user names the other user's parents, never this one's.
    monkeypatch.setattr(os, "getuid", lambda: other)
    assert session_temp.session_temps_root() == f"{base}/pgs-{other}"
    assert harness_temp.harness_temps_root() == f"{base}/pgh-{other}"


def test_a_folder_at_this_user_s_name_that_another_owns_is_refused_and_nothing_is_made(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This user runs as ``other``; the folders at its names are owned by the test's own user.
    other = os.getuid() + 1
    session_place = base / f"pgs-{other}"
    harness_place = base / f"pgh-{other}"
    session_place.mkdir(mode=0o700)
    harness_place.mkdir(mode=0o700)
    monkeypatch.setattr(os, "getuid", lambda: other)
    with pytest.raises(OSError, match=rf"pgs-{other} is not a directory of this user's alone"):
        session_temp.make_session_temp()
    with pytest.raises(OSError, match=rf"pgh-{other} is not a directory of this user's alone"):
        harness_temp.harness_temp_dir()
    assert list(session_place.iterdir()) == [] and list(harness_place.iterdir()) == []


def test_a_folder_at_this_user_s_name_open_to_others_or_a_link_is_refused(
    base: Path,
) -> None:
    me = os.getuid()
    loose = base / f"pgs-{me}"
    loose.mkdir()
    loose.chmod(0o755)
    elsewhere = base / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    (base / f"pgh-{me}").symlink_to(elsewhere)
    with pytest.raises(OSError, match=rf"pgs-{me} is not a directory of this user's alone"):
        session_temp.make_session_temp()
    with pytest.raises(OSError, match=rf"pgh-{me} is not a directory of this user's alone"):
        harness_temp.harness_temp_dir()
    assert list(loose.iterdir()) == [] and list(elsewhere.iterdir()) == []


@pytest.mark.parametrize(
    ("parent", "digits"),
    [
        # As this user's parent really is on macOS for a three-digit id: 24 characters.
        ("/private/var/tmp/pgs-501", 7),
        # And for a four-digit id: one digit fewer.
        ("/private/var/tmp/pgs-5010", 6),
        # A short parent: at most ten.
        ("/nowhere/pgs-1001", 10),
        # A long one: at least four, and the installer refuses what is still too long.
        ("/nowhere/" + "p" * 40, 4),
    ],
)
def test_a_session_s_own_directory_is_named_within_what_claude_code_takes(
    parent: str, digits: int
) -> None:
    assert session_temp._child_digits(Path(parent)) == digits  # noqa: SLF001
    if digits < 10 and len(parent) < OS_LAYER_TEMP_LIMIT:
        assert len(parent) + 1 + digits == OS_LAYER_TEMP_LIMIT


def test_a_directory_made_beneath_a_parent_is_named_with_the_digits_that_fit(
    base: Path,
) -> None:
    parent = base / f"pgs-{os.getuid()}"
    made = session_temp.make_session_temp()
    room = OS_LAYER_TEMP_LIMIT - len(os.path.realpath(parent)) - 1
    assert len(made.name) == max(4, min(10, room)), made
    assert set(made.name) <= set("0123456789abcdef"), made


def test_a_parent_named_through_a_link_is_measured_where_it_really_is(
    base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As /var/tmp is /private/var/tmp on macOS: the parent's spelling is shorter than where it
    # is, and it is where it is that the session's directory is named by.
    real = base / ("a-directory-whose-name-is-long-" * 2)
    real.mkdir()
    (base / "v").symlink_to(real)
    monkeypatch.chdir(base)
    made = session_temp.make_session_temp("v/pgs")
    assert made.parent == real / "pgs", made
    assert len(made.name) == session_temp._child_digits(real / "pgs"), made  # noqa: SLF001


def test_this_machine_s_own_parent_leaves_room_for_a_directory_claude_code_takes() -> None:
    root = os.path.realpath(session_temp.session_temps_root())
    digits = session_temp._child_digits(Path(root))  # noqa: SLF001
    assert len(root) + 1 + digits <= OS_LAYER_TEMP_LIMIT, (root, digits)


def test_a_name_already_there_is_never_taken(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parent = base / f"pgs-{os.getuid()}"
    parent.mkdir(mode=0o700)
    digits = session_temp._child_digits(parent)  # noqa: SLF001
    taken = _stand_in(parent / ("a" * digits))
    before = _listing(taken)
    names = iter(["a" * 10, "b" * 10])
    monkeypatch.setattr(secrets, "token_hex", lambda _n: next(names))
    try:
        made: Path | None = session_temp.make_session_temp()
    except OSError:
        made = None
    assert made == parent / ("b" * digits)
    assert _listing(taken) == before


def test_the_parents_as_named_before_are_never_made_nor_used(base: Path) -> None:
    left = [_stand_in(base / "pgs"), _stand_in(base / "pgh")]
    before = [_listing(p) for p in left]
    session = session_temp.make_session_temp()
    harness = harness_temp.harness_temp_dir()
    assert session.parent != base / "pgs" and harness.parent != base / "pgh"
    assert [_listing(p) for p in left] == before, "a parent as named before was used"
    assert harness_temp.earlier_parents() == (str(base / "pgs"), str(base / "pgh"))
    for place in left:
        shutil.rmtree(place)
    session_temp.make_session_temp()
    assert not (base / "pgs").exists() and not (base / "pgh").exists()
    assert harness_temp.earlier_parents() == ()
